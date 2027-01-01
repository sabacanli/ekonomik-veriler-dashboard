#!/usr/bin/env python3
"""Resmî Gazete Takibi — her günün Resmî Gazete'sinden finans ve bankacılık sektörünü ilgilendiren kararları çıkarır.

Kullanıcı isteği (16.12.2026): "günlük resmi gazeteye bakıp ... her gün gece 1'de bize üye olanlara update geçelim ... geçmişe
çok referans verilerek numaraları belirtiliyor yasaların; hangi yasaya refer ettiğini rakamlarla değil, açık açık yazarak belirt."

Akış (ya hep ya hiç: bir sayının bütün ilgili kararları işlenmeden o sayı yazılmaz)
  1. Yayımlanmış ama işlenmemiş sayıları bul: yarının/bugünün olağan sayısı + bugünün/dünün mükerrer sayıları.
  2. Sayının fihristini oku (resmigazete.gov.tr/eskiler/YYYY/AA/YYYYAAGG[Mn].htm); İlân Bölümü alınmaz.
  3. Eleme: başlıklar modele verilir, finans/bankacılıkla ilgili olanlar seçilir (anahtar sözcük tabanı her zaman eklenir).
  4. Seçilen her kararın metni okunur (htm ya da pdf); model, metnin ATIF yaptığı mevzuatı ve maddeleri listeler.
  5. Atıf yapılan mevzuatın GÜNCEL metni mevzuat.gov.tr'den bulunur, yalnız atıf yapılan maddeler ayıklanır.
  6. Model kararı özetler ve her atfı açık adıyla, ilgili maddenin ne dediğini anlatarak yazar.
  7. Mekanik denetim: özetteki her sayı kaynak metinlerde geçmeli; alıntılar karar metninde birebir bulunmalı.
     Denetimden geçmeyen kararın özeti YAYIMLANMAZ — yalnız resmî başlığı ve bağlantısı verilir ("özet üretilemedi").
  8. site/data/resmi-gazete/<kimlik>.json + site/data/resmi-gazete.json (dizin) + resmigazete/durum.json yazılır.

Ortam
  ANTHROPIC_API_KEY   yoksa hiçbir sayı işlenmez (çıkış kodu 0; durum dosyasına not düşer)
  RG_MODEL            özet modeli (varsayılan claude-opus-5-5)        RG_ELEME_MODEL  eleme/atıf modeli (varsayılan claude-haiku-5-5)
  RG_USD_SINIR        tek koşunun harcama tavanı (varsayılan 1.5 USD)

Kullanım
  python3 resmigazete/rg.py                 yayımlanmış, işlenmemiş sayıları işle
  python3 resmigazete/rg.py --tarih 2026-12-16 [--yeniden]     belirli günü işle
  python3 resmigazete/rg.py --kuru          modele gitmeden: hangi sayılar var, fihrist ne diyor, tabana göre hangileri seçilir
"""
import argparse
import datetime as dt
import html as H
import json
import os
import re
import sys
import time
from html.parser import HTMLParser
from pathlib import Path

DIZIN = Path(__file__).resolve().parent
KOK = DIZIN.parent
VERI = KOK / "site" / "data" / "resmi-gazete"
DIZIN_JSON = KOK / "site" / "data" / "resmi-gazete.json"
DURUM = DIZIN / "durum.json"
KULLANIM = DIZIN / "kullanim.json"
TR = dt.timezone(dt.timedelta(hours=3))
RG = "https://www.resmigazete.gov.tr"
MZ = "https://www.mevzuat.gov.tr"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
MODEL = os.environ.get("RG_MODEL", "").strip() or "claude-opus-5-5"
ELEME_MODEL = os.environ.get("RG_ELEME_MODEL", "").strip() or "claude-haiku-5-5"
FIYAT = {"claude-opus-5-5": (4, 20), "claude-opus-5": (5, 25), "claude-sonnet-5-5": (2, 10), "claude-haiku-5-5": (1, 5)}   # USD / milyon belirteç
USD_SINIR = float(os.environ.get("RG_USD_SINIR", "").strip() or 1.5)
MAKS_KARAR = 12          # bir sayıdan en çok bu kadar karar özetlenir (maliyet sigortası); fazlası yalnız başlıkla verilir
BELGE_KR = 60_000        # modele verilen en çok karar metni
MADDE_KR = 5_000         # atıf yapılan tek maddeden modele verilen en çok metin
ATIF_KR = 28_000         # bir karar için atıf metinlerinin toplam üst sınırı
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]

# Anahtar sözcük tabanı: model eleme yapsa da başlığında bunlardan biri geçen karar HER ZAMAN okunur.
TABAN = re.compile(
    r"banka|bankac|finans|sermaye piyasas|sigorta|reasürans|emeklilik|kredi|mevduat|katılım fon|zorunlu karşılık|merkez bankas|"
    r"döviz|kambiyo|türk parası|faiz|reeskont|hazine|borçlanma|kira sertifika|tahvil|bono|menkul k|yatırım fon|portföy|"
    r"ödeme (hizmet|kuruluş|sistem)|elektronik para|kripto|finansal kiralama|faktoring|tasarruf finansman|varlık yönetim|"
    r"tmsf|tasarruf mevduatı sigorta|bddk|spk\b|seddk|masak|suç gelir|stopaj|tevkifat|bsmv|banka ve sigorta muameleleri|"
    r"kaynak kullanımını destekleme|kkdf|gelir vergisi|kurumlar vergisi|damga vergisi|harçlar|enflasyon düzeltme|"
    r"finansal rapor|muhasebe standart|bağımsız denetim|kur korumalı|altın|kıymetli maden|borsa|takas|rehin|ipotek|konut finans|"
    r"tüketici kredi|kredi kart|banka kart|dış finansman|kamu finansman|bütçe kanun|yeniden değerleme oran", re.I)


def simdi():
    if os.environ.get("RG_SIMDI"):                       # yalnız sınamalar (saati sabitler)
        return dt.datetime.fromisoformat(os.environ["RG_SIMDI"]).astimezone(TR)
    return dt.datetime.now(TR)


def tarih_yazi(iso):
    y, a, g = (int(x) for x in iso[:10].split("-"))
    return f"{g} {AYLAR[a - 1]} {y}"


def oku_json(p, yoksa):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return yoksa


def yaz_json(p, v):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(v, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ───────────────────────── ağ ─────────────────────────
_oturum = None


def oturum():
    global _oturum
    if _oturum is None:
        import requests
        _oturum = requests.Session()
        _oturum.headers.update({"User-Agent": UA, "Accept-Language": "tr-TR,tr;q=0.9"})
    return _oturum


def getir(url, ikili=False, deneme=3, bekle=2.0):
    """→ (durum kodu, içerik). 404 hemen döner; geçici hatada yeniden dener. Ulaşılamazsa (0, None)."""
    for i in range(deneme):
        try:
            r = oturum().get(url, timeout=40)
            if r.status_code == 200:
                return 200, (r.content if ikili else r)
            if r.status_code in (403, 404, 410):
                return r.status_code, None
        except Exception as e:
            if i == deneme - 1:
                print(f"    ~ ulaşılamadı ({type(e).__name__}): {url[:90]}")
        time.sleep(bekle * (i + 1))
    return 0, None


def coz(icerik):
    """Resmî Gazete sayfaları windows-1254'tür; başlıktaki bildirime bakılır, yoksa 1254 varsayılır."""
    m = re.search(rb'charset=["\']?([\w-]+)', icerik[:4000])
    kod = (m.group(1).decode("ascii", "ignore") if m else "windows-1254").lower()
    if kod in ("iso-8859-9", "latin5"):
        kod = "windows-1254"
    try:
        return icerik.decode(kod, errors="replace")
    except LookupError:
        return icerik.decode("windows-1254", errors="replace")


def duz_metin(htm):
    t = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", htm)
    t = re.sub(r"(?is)<!--.*?-->", " ", t)
    t = re.sub(r"\s+", " ", t)                 # kaynak HTML'deki satır sonları paragraf içindedir; satırı yalnız blok etiketleri böler
    t = re.sub(r"(?i)<(br|/p|/div|/tr|/h\d|/li|/table)\b[^>]*>", "\n", t)
    t = re.sub(r"(?i)</t[dh]>", " \t ", t)
    t = H.unescape(re.sub(r"<[^>]+>", " ", t))
    t = t.replace("\xa0", " ").replace("­", "")
    t = re.sub(r"[ \r\f\v]+", " ", t)
    t = re.sub(r" ?\t ?", " | ", t)
    t = re.sub(r"(\| ?)+\n", "\n", t)
    t = re.sub(r"\n[ |]*\n+", "\n", t)
    return t.strip()


def pdf_metin(ikili):
    try:
        import fitz
    except ImportError:
        return ""
    try:
        d = fitz.open(stream=ikili, filetype="pdf")
        return "\n".join(s.get_text() for s in d).strip()
    except Exception:
        return ""


def metin_okunur_mu(t):
    """PDF'ten çıkan metin gerçekten yazı mı? Resmî Gazete PDF'lerinin bir kısmı taranmış görüntüdür ya da yazı tipi eşlemesi
    bozuktur (17.12.2026: TCMB reeskont tebliği 114 denetim karakteri olarak çıktı) — o zaman sayfa görüntüsü modele okutulur."""
    t = t or ""
    harf = sum(1 for c in t if c.isalpha())
    return len(t) >= 120 and harf >= 0.55 * len(t.replace(" ", "").replace("\n", "") or "x") and bool(re.search(r"[a-zçğıöşü]{4,}", t))


def pdf_metni_eksik(ikili):
    """PDF'in metin katmanı yalnız kabuğu mu içeriyor? 31.12.2026 sayısındaki Cumhurbaşkanı kararlarında başlık, karar sayısı,
    tarih ve imza metin olarak, kararın GÖVDESİ ise resim olarak gömülüydü: ~200 karakterlik katman "okunur" sayıldı, görüntüden
    okuma devreye girmedi, model yalnız başlığı gördü — sekiz karar ya özetsiz kaldı ya da "metinde maddeler yer almıyor" diyen
    içi boş özetle yayımlandı. Ölçüt: bir sayfadaki resimler sayfanın en az %4'ünü kaplıyorsa (bayrak tek başına %1'dir; 24.12.2026'da
    tek paragraflık gövde resmi %6 idi) ve o sayfadaki yazı 1.500 karakterin altındaysa gövde resimdedir; karar sayfa görüntüsünden
    okutulur. Yanlış alarmın bedeli yalnız bir görüntü okumasıdır, kaçırmanın bedeli içi boş özettir."""
    try:
        import fitz
        d = fitz.open(stream=ikili, filetype="pdf")
        for s in d:
            alan = (s.rect.width * s.rect.height) or 1
            resim = sum(max(0, b["bbox"][2] - b["bbox"][0]) * max(0, b["bbox"][3] - b["bbox"][1]) for b in s.get_image_info())
            if resim / alan >= 0.04 and len(s.get_text().strip()) < 1500:
                return True
    except Exception:
        return False
    return False


# Özetin kendisi "metni göremedim" diyorsa yayımlanmaz (31.12.2026: "yeni oran verilen metinde yer almıyor" başlığı siteye ve e-postaya girdi)
BOS_OZET = re.compile(r"(metin|belge|karar)\w*\s+(yer alm[aı]|bulunm[aı])|verilen (metin|belge)|yer almadığından|aktarılamadı|verilemedi|"
                      r"metne ulaşılamadı", re.I)

PDF_SAYFA = 6           # görüntüden okutulacak en çok sayfa


def pdf_goruntuler(ikili, dpi=130):
    """PDF'in ilk sayfaları → PNG baytları (model görüntüden okusun diye)."""
    try:
        import fitz
        d = fitz.open(stream=ikili, filetype="pdf")
        return [d[i].get_pixmap(dpi=dpi).tobytes("png") for i in range(min(len(d), PDF_SAYFA))], len(d)
    except Exception:
        return [], 0


# ───────────────────────── fihrist ─────────────────────────
class _Fihrist(HTMLParser):
    """Günlük fihrist sayfası: büyük harfli satırlar bölüm/tür başlığı, bağlantılar karar."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parcalar = []          # ("metin", s) | ("bag", href, s)
        self._href = None
        self._tampon = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self._bitir()
            self._href = dict(attrs).get("href") or ""
        elif tag in ("p", "br", "tr", "td", "div", "table"):
            self._bitir()

    def handle_endtag(self, tag):
        if tag == "a":
            s = re.sub(r"\s+", " ", "".join(self._tampon)).strip()
            if self._href is not None:
                self.parcalar.append(("bag", self._href, s))
            self._href, self._tampon = None, []
        elif tag in ("p", "tr", "td", "div", "table"):
            self._bitir()

    def handle_data(self, data):
        self._tampon.append(data)

    def _bitir(self):
        if self._href is None:
            s = re.sub(r"\s+", " ", "".join(self._tampon)).strip()
            if s:
                self.parcalar.append(("metin", s))
            self._tampon = []


def kimlik_url(kimlik):
    """'2026-12-16' ya da '2026-12-16M1' → fihrist adresi ve dosya öneki."""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(M\d)?", kimlik)
    y, a, g, mk = m.groups()
    on = f"{y}{a}{g}{mk or ''}"
    return f"{RG}/eskiler/{y}/{a}/{on}.htm", f"{RG}/eskiler/{y}/{a}/", on


def fihrist_coz(htm, kimlik):
    """→ {"sayi", "baslik", "kararlar": [{no, bolum, tur, ad, url}]}. Sayfa beklenen günün değilse ValueError."""
    url, kok, on = kimlik_url(kimlik)
    p = _Fihrist()
    p.feed(htm)
    p._bitir()
    ust = " ".join(s for t, *r in p.parcalar[:12] for s in r[-1:] if t == "metin")
    m = re.search(r"(\d{1,2})\s+([A-Za-zÇĞİÖŞÜçğıöşü]+)\s+(\d{4})\s+Tarihli ve\s+(\d{4,6})\s+Sayılı Resmî Gazete(?:\s*\(?\s*((?:\d+\.\s*)?Mükerrer)\)?)?", ust)
    if not m:
        raise ValueError("fihrist başlığı okunamadı")
    g, ay, y, sayi, mk = m.groups()
    beklenen = kimlik[:10]
    if ay not in AYLAR or f"{int(y):04d}-{AYLAR.index(ay) + 1:02d}-{int(g):02d}" != beklenen:
        raise ValueError(f"fihrist başka bir günün ({g} {ay} {y}); beklenen {beklenen}")
    bolum = tur = ""
    kararlar, gorulen = [], set()
    for parca in p.parcalar:
        if parca[0] == "metin":
            s = parca[1].strip(" –-")
            if re.fullmatch(r"[A-ZÇĞİÖŞÜÂÎÛ0-9 ,.\-/()’']{4,90}", s) and "RESMÎ GAZETE" not in s and s != "MEVZUAT":
                if "BÖLÜM" in s:
                    bolum, tur = s.title().replace("I", "ı").replace("İ", "i") if False else s, ""
                else:
                    tur = s
            continue
        _, href, ad = parca
        ad = ad.strip(" –-—")
        if "ilanlar/" in href or "main.aspx" in href or "İLÂN" in bolum or "İLAN" in bolum:
            continue
        mm = re.search(rf"({re.escape(on)}-(\d+))\.(htm|html|pdf)$", href.split("?")[0], re.I)
        if not mm or not ad or mm.group(1) in gorulen:
            continue
        gorulen.add(mm.group(1))
        kararlar.append({"no": int(mm.group(2)), "bolum": bolum, "tur": tur, "ad": ad, "url": kok + mm.group(1) + "." + mm.group(3).lower()})
    return {"sayi": sayi, "mukerrer": (mk or "").strip() or None, "kararlar": kararlar, "url": url}


def yayin_yok_mu(htm):
    """Resmî tatilde fihrist adresi açılır ama sayı yoktur: "… uyarınca bugün Resmî Gazete yayımlanmamaktadır." (01.01.2027: sayfa 200
    döndüğü için bütün gece yarım saatte bir boş koşu çalıştı, sabah kontrolü de "son sayılar işlenmemiş" dedi.)"""
    duz = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", htm or ""))
    return bool(re.search(r"Resm[îi] Gazete yay[ıi]mlanmamaktad[ıi]r", duz))


def yayimlandi_mi(kimlik):
    """→ fihrist (dict) | None. Sayfa yoksa ya da başka günü gösteriyorsa None. O gün Resmî Gazete çıkmıyorsa {"yayin_yok": True}."""
    url, _, _ = kimlik_url(kimlik)
    kod, ikili = getir(url, ikili=True, deneme=2)
    if kod != 200 or not ikili:
        return None
    if yayin_yok_mu(coz(ikili)):
        return {"yayin_yok": True}
    try:
        return fihrist_coz(coz(ikili), kimlik)
    except ValueError as e:
        print(f"    ~ {kimlik}: {e}")
        return None


def adaylar(an=None):
    """İşlenebilecek sayı kimlikleri, eskiden yeniye: dünün ve bugünün mükerrerleri, bugünün ve yarının olağan sayısı."""
    an = an or simdi()
    bugun, dun, yarin = an.date(), an.date() - dt.timedelta(days=1), an.date() + dt.timedelta(days=1)
    out = [dun.isoformat() + f"M{i}" for i in range(1, 6)] + [bugun.isoformat()] + [bugun.isoformat() + f"M{i}" for i in range(1, 6)]
    if an.hour >= 20:                      # ertesi günün sayısı gece yarısına doğru yayımlanır
        out.append(yarin.isoformat())
    bas = oku_json(DIZIN / "ayar.json", {}).get("baslangic", "")            # bundan eski sayılar aranmaz
    return [k for k in [dun.isoformat()] + out if k[:10] >= bas]


# ───────────────────────── mevzuat.gov.tr ─────────────────────────
MZ_TUR = {"kanun": 1, "khk": 4, "cbk": 19, "yonetmelik": 7, "teblig": 9, "tuzuk": 2, "cb_karari": 20, "cb_yonetmeligi": 21}
_mz_hazir = False


def mz_ara(ifade, yer="Baslik"):
    """mevzuat.gov.tr'nin herkese açık arama ucu → kayıt listesi (boş olabilir)."""
    global _mz_hazir
    if not _mz_hazir:
        getir(MZ + "/", deneme=2)
        _mz_hazir = True
    govde = {"draw": 1, "columns": [{"data": None, "name": "", "searchable": True, "orderable": False, "search": {"value": "", "regex": False}}] * 3,
             "order": [], "start": 0, "length": 25, "search": {"value": "", "regex": False},
             "parameters": {"AranacakIfade": ifade, "AranacakYer": yer, "TamCumle": False, "MevzuatTur": 0, "GenelArama": False}}
    for i in range(2):
        try:
            r = oturum().post(MZ + "/anasayfa/MevzuatDatatable", data=json.dumps(govde), timeout=40,
                              headers={"Content-Type": "application/json; charset=utf-8", "X-Requested-With": "XMLHttpRequest", "Referer": MZ + "/"})
            if r.status_code == 200:
                v = r.json()
                return v.get("data") or v.get("Data") or []
        except Exception:
            pass
        time.sleep(2 * (i + 1))
    return []


def _ad_temiz(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", str(s or ""))).strip()


def sade(s):
    s = _ad_temiz(s).replace("İ", "i").replace("I", "ı").lower()
    s = s.replace("â", "a").replace("î", "i").replace("û", "u")
    return re.sub(r"[^a-zçğıöşü0-9]+", " ", s).strip()


def mz_bul(atif):
    """Atıf kaydı → mevzuat.gov.tr kaydı {no, tur, tertip, ad, rg_tarih, rg_sayi, url} | None."""
    tur, no, ad = atif.get("tur"), str(atif.get("no") or "").strip(), _ad_temiz(atif.get("ad"))
    rg_sayi = re.sub(r"\D", "", str(atif.get("rg_sayi") or ""))
    aday = []
    if tur in ("kanun", "khk", "cbk") and no.isdigit():
        for k in mz_ara(ad or no) + (mz_ara(no, "Tumu") if not ad else []):
            if str(k.get("mevzuatNo")) == no and int(k.get("mevzuatTur") or 0) == MZ_TUR[tur]:
                aday.append(k)
        if not aday:                       # arama bulamadıysa doğrudan adresi dene (kanunlarda numara = mevzuat numarası)
            for tertip in (5, 4, 3):
                metin = mz_metin(MZ_TUR[tur], no, tertip)
                if metin and len(metin) > 400:
                    return {"no": no, "tur": MZ_TUR[tur], "tertip": tertip, "ad": ad, "rg_tarih": "", "rg_sayi": "",
                            "url": f"{MZ}/mevzuat?MevzuatNo={no}&MevzuatTur={MZ_TUR[tur]}&MevzuatTertip={tertip}", "_metin": metin}
            return None
    elif ad:
        hedef = sade(ad)
        for k in mz_ara(ad):
            sayi = re.sub(r"\D.*", "", str(k.get("resmiGazeteSayisi") or ""))
            adk = sade(k.get("mevAdi"))
            if rg_sayi and sayi == rg_sayi:
                aday.insert(0, k)
            elif not rg_sayi and (adk == hedef or adk.startswith(hedef) or hedef.startswith(adk)):
                aday.append(k)
        if rg_sayi and not any(re.sub(r"\D.*", "", str(k.get("resmiGazeteSayisi") or "")) == rg_sayi for k in aday):
            aday = []                      # Resmî Gazete sayısı tutmuyorsa başka bir mevzuattır: tahmin etme
    if not aday:
        return None
    k = aday[0]
    return {"no": str(k.get("mevzuatNo")), "tur": int(k.get("mevzuatTur") or 0), "tertip": int(k.get("mevzuatTertip") or 5),
            "ad": _ad_temiz(k.get("mevAdi")), "rg_tarih": str(k.get("resmiGazeteTarihi") or ""), "rg_sayi": str(k.get("resmiGazeteSayisi") or ""),
            "url": f"{MZ}/mevzuat?MevzuatNo={k.get('mevzuatNo')}&MevzuatTur={k.get('mevzuatTur')}&MevzuatTertip={k.get('mevzuatTertip')}"}


_mz_onbellek = {}


def mz_metin(tur, no, tertip):
    a = (tur, str(no), tertip)
    if a not in _mz_onbellek:
        kod, r = getir(f"{MZ}/anasayfa/MevzuatFihristDetayIframe?MevzuatTur={tur}&MevzuatNo={no}&MevzuatTertip={tertip}", deneme=2)
        _mz_onbellek[a] = duz_metin(r.text) if kod == 200 and r is not None else ""
    return _mz_onbellek[a]


MADDE_BASI = re.compile(r"(?:(GEÇİCİ|Geçici|EK|Ek|MÜKERRER|Mükerrer)\s+)?(?:MADDE|Madde)\s+(\d+)\s*(?:/\s*([A-ZÇĞİÖŞÜ]))?\s*[–\-—]")


def madde_anahtar(s):
    """'geçici 16 ncı', 'Ek Madde 2', '93', 'mükerrer 298', '13/A' → 'geçici 16' / 'ek 2' / '93' / 'mükerrer 298' / '13/a'."""
    s = sade(str(s))
    m = re.search(r"(geçici|ek|mükerrer)?\s*(?:madde\s*)?(\d+)\s*([a-zçğıöşü])?\b", s)
    if not m:
        return ""
    on, n, harf = m.groups()
    harf = harf if harf and re.search(rf"{n}\s*/?\s*{harf}\b", s) and len(s) <= 14 else None
    return (f"{on} " if on else "") + n + (f"/{harf}" if harf else "")


def maddeleri_bol(metin):
    """Konsolide metin → {'93': '...', 'geçici 16': '...'}. Aynı madde birden çok kez görünürse en uzunu alınır."""
    yer = [(m.start(), (f"{sade(m.group(1))} " if m.group(1) else "") + m.group(2) + (f"/{m.group(3).lower()}" if m.group(3) else "")) for m in MADDE_BASI.finditer(metin)]
    out = {}
    for i, (bas, anahtar) in enumerate(yer):
        son = yer[i + 1][0] if i + 1 < len(yer) else min(len(metin), bas + 3 * MADDE_KR)
        onceki = metin.rfind("\n", 0, max(0, bas - 1))                     # madde başlığı bir önceki satırdadır
        onceki2 = metin.rfind("\n", 0, max(0, onceki))
        kenar = metin[onceki2 + 1:bas].strip() if 0 <= bas - onceki2 <= 160 else ""
        govde = (kenar + "\n" if kenar and not MADDE_BASI.search(kenar) else "") + metin[bas:son].strip()
        if len(govde) > len(out.get(anahtar, "")):
            out[anahtar] = govde
    return out


# ───────────────────────── model ─────────────────────────
class Model:
    def __init__(self):
        import anthropic
        self.a = anthropic
        self.c = anthropic.Anthropic(max_retries=4, timeout=240)
        self.say = {}            # model → [çağrı, girdi, çıktı]

    def usd(self):
        t = 0.0
        for m, (_, g, c) in self.say.items():
            f = FIYAT.get(m)
            if f:
                t += (g * f[0] + c * f[1]) / 1e6
        return round(t, 3)

    def sor(self, model, sistem, kullanici, sema, efor="medium", azami=8000):
        if self.usd() >= USD_SINIR:
            raise RuntimeError(f"koşunun harcama tavanı aşıldı ({self.usd()} USD; tavan {USD_SINIR} USD)")
        istek = dict(model=model, max_tokens=azami, system=[{"type": "text", "text": sistem, "cache_control": {"type": "ephemeral"}}],
                     messages=[{"role": "user", "content": kullanici}],
                     output_config={"effort": efor, "format": {"type": "json_schema", "schema": sema}})
        try:
            try:      # güvenlik sınıflandırıcısı isteği geri çevirirse sunucu önerilen yedek modelde yeniden dener (duzenleme/guncelle.py düzeni)
                r = self.c.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **istek)
            except (self.a.BadRequestError, TypeError):
                r = self.c.messages.create(**istek)
        except self.a.BadRequestError:
            istek["output_config"] = {"format": {"type": "json_schema", "schema": sema}}      # efor desteklemeyen model
            r = self.c.messages.create(**istek)
        except self.a.NotFoundError:
            if model == MODEL:
                raise
            return self.sor(MODEL, sistem, kullanici, sema, efor, azami)                      # eleme modeli bu hesapta yoksa özet modeliyle
        s = self.say.setdefault(model, [0, 0, 0])
        u = r.usage
        s[0] += 1
        s[1] += (u.input_tokens or 0) + (getattr(u, "cache_creation_input_tokens", 0) or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0)
        s[2] += u.output_tokens or 0
        if r.stop_reason in ("refusal", "max_tokens"):
            return None, r.stop_reason
        metin = next((b.text for b in r.content if b.type == "text"), "")
        try:
            return json.loads(metin), ""
        except json.JSONDecodeError:
            return None, "yanıt JSON değil"


OKU_SISTEM = ("Sana Resmî Gazete'de yayımlanmış bir kararın sayfa görüntüleri verilir. Görüntüdeki metni olduğu gibi, eksiksiz ve "
              "değiştirmeden yazıya dök: hiçbir şey ekleme, özetleme, yorumlama; sayıları ve tarihleri görüntüdeki gibi yaz. Tablo varsa "
              "satır satır, hücreleri ' | ' ile ayırarak yaz. Sayfa üstündeki gazete başlığını (tarih, 'Resmî Gazete', sayı) atla. "
              "Okunamayan yer olursa [okunamadı] yaz. Yalnız metni döndür.")


def goruntuden_oku(model, pngler):
    """Sayfa görüntüleri → düz metin (model yazıya döker). Okunamazsa ''."""
    import base64
    if model.usd() >= USD_SINIR or not pngler:
        return ""
    icerik = [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(p).decode()}} for p in pngler]
    icerik.append({"type": "text", "text": "Bu sayfalardaki karar metnini yazıya dök."})
    try:
        r = model.c.messages.create(model=MODEL, max_tokens=8000, system=OKU_SISTEM, messages=[{"role": "user", "content": icerik}])
    except Exception as e:
        print(f"    ~ görüntüden okuma başarısız ({type(e).__name__})")
        return ""
    s_ = model.say.setdefault(MODEL, [0, 0, 0])
    s_[0] += 1
    s_[1] += (r.usage.input_tokens or 0)
    s_[2] += (r.usage.output_tokens or 0)
    if r.stop_reason in ("refusal", "max_tokens"):
        return ""
    return next((b.text for b in r.content if b.type == "text"), "").strip()


ELEME_SEMA = {"type": "object", "additionalProperties": False, "required": ["ilgili"],
              "properties": {"ilgili": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["no", "neden"],
                                                                 "properties": {"no": {"type": "integer"}, "neden": {"type": "string"}}}}}}

ELEME_SISTEM = """Türkiye'de finans sektörü için Resmî Gazete izleyen bir editörsün. Sana bir günün Resmî Gazete fihristi (karar numarası, tür, başlık) verilecek.
Görevin: Türkiye'de FİNANS VE BANKACILIK SEKTÖRÜNÜ doğrudan ilgilendiren kararları seçmek.

SEÇ (ilgili):
- Bankalar, katılım bankaları, finansal kiralama/faktoring/finansman/tasarruf finansman şirketleri, varlık yönetim şirketleri, ödeme ve elektronik para kuruluşları, kripto varlık hizmet sağlayıcıları ile ilgili her düzenleme ve kurul kararı (BDDK, TMSF, TCMB).
- TCMB tebliğ ve kararları: zorunlu karşılık, reeskont ve avans faizi, kredi/mevduat/kart faiz ve ücret kuralları, döviz ve kambiyo, ihracat bedelleri, ödeme sistemleri.
- Sermaye piyasası: SPK tebliğ ve kararları, borsa, fonlar, halka arz, aracı kurumlar, kira sertifikası.
- Sigorta, reasürans ve bireysel emeklilik düzenlemeleri (SEDDK, Hazine ve Maliye Bakanlığı).
- Kambiyo mevzuatı, Türk Parası Kıymetini Koruma kararları, döviz ve altın işlemleri.
- Finansal araçların ve finansal işlemlerin vergilendirilmesi: mevduat/fon/tahvil stopajı, BSMV, KKDF, kambiyo muamele vergisi, finansal kazançlara ilişkin gelir/kurumlar vergisi hükümleri.
- Hazine borçlanması, kamu finansmanı, dış finansman, Hazine garantileri, kredi garanti düzenlemeleri, devlet destekli kredi/faiz desteği programları.
- Finansal raporlama, muhasebe ve bağımsız denetim standartları (finansal kuruluşları etkileyenler), MASAK ve suç gelirlerinin aklanması yükümlülükleri.
- Finans sektörünü etkileyen kanunlar ve Cumhurbaşkanı kararları (ör. tüketici kredisi, kredi kartı, icra-iflas ve teminat hükümleri, konkordato, rehin, ipotek).

SEÇME (ilgisiz):
- Atama, görevlendirme, kadro, üniversite/okul yönetmelikleri, savunma, sağlık, tarım, ormancılık, ulaştırma, kültür, spor düzenlemeleri.
- Genel tüketim vergileri (ÖTV, KDV oranları), gümrük ve dış ticaret tebliğleri, ithalat gözetimi, anti-damping — finansal işlem/araç vergilendirmesi değilse.
- İdari para cezası tutarlarının yıllık güncellenmesi gibi finans dışı alanların parasal sınır tebliğleri.
- Kamulaştırma, acele kamulaştırma, milletlerarası anlaşma onayı (finansman/kredi anlaşması DEĞİLSE), mahkeme kararları (finans mevzuatını iptal etmiyorsa).
- İlânlar ve günlük kur listesi.

Kararsız kaldığın, başlığından finansla ilgili olabileceği anlaşılan kararı SEÇ (metni sonra okunacak). Yanıtta yalnız seçtiğin kararların numarasını ve bir cümlelik nedenini ver."""

ATIF_SEMA = {"type": "object", "additionalProperties": False, "required": ["ilgili_mi", "kurum", "atiflar"],
             "properties": {
                 "ilgili_mi": {"type": "boolean", "description": "Metin okununca finans/bankacılık sektörünü gerçekten ilgilendiriyor mu"},
                 "kurum": {"type": "string", "description": "Kararı çıkaran kurum (ör. Türkiye Cumhuriyet Merkez Bankası, BDDK, SPK, Hazine ve Maliye Bakanlığı, Cumhurbaşkanlığı)"},
                 "atiflar": {"type": "array", "items": {
                     "type": "object", "additionalProperties": False, "required": ["tur", "no", "ad", "rg_tarih", "rg_sayi", "maddeler"],
                     "properties": {
                         "tur": {"type": "string", "enum": ["kanun", "khk", "cbk", "yonetmelik", "teblig", "karar", "diger"]},
                         "no": {"type": "string", "description": "Kanun/KHK/CBK numarası (yalnız rakam); yoksa boş"},
                         "ad": {"type": "string", "description": "Mevzuatın metinde geçen TAM adı; metinde ad yoksa boş bırak"},
                         "rg_tarih": {"type": "string", "description": "Yayımlandığı Resmî Gazete tarihi GG/AA/YYYY; metinde yoksa boş"},
                         "rg_sayi": {"type": "string", "description": "Yayımlandığı Resmî Gazete sayısı; metinde yoksa boş"},
                         "maddeler": {"type": "array", "items": {"type": "string"}, "description": "Atıf yapılan maddeler: '93', 'geçici 16', 'ek 2', 'mükerrer 298', '13/A'"}}}}}}

ATIF_SISTEM = """Sana Resmî Gazete'de yayımlanmış bir kararın metni verilecek. İki iş yap:
1. Metin, Türkiye'de finans ve bankacılık sektörünü (bankalar, finansal kuruluşlar, sermaye piyasası, sigorta/emeklilik, ödeme sistemleri, kambiyo, finansal araçların vergilendirilmesi, Hazine borçlanması ve kamu finansmanı) gerçekten ilgilendiriyor mu? (ilgili_mi)
2. Metnin ATIF YAPTIĞI ya da DEĞİŞTİRDİĞİ bütün mevzuatı listele: kanunlar (numarasıyla), kanun hükmünde kararnameler, Cumhurbaşkanlığı kararnameleri, yönetmelikler, tebliğler, kararlar.
   - Her mevzuat için metinde geçen numarayı, tam adı, yayımlandığı Resmî Gazete tarih ve sayısını (metinde yazıyorsa) ve atıf yapılan maddeleri yaz.
   - "Aynı Tebliğin 5 inci maddesi", "anılan Kanunun geçici 3 üncü maddesi" gibi ifadelerde maddeyi, kastedilen mevzuatın kaydına ekle.
   - Değiştirilen yönetmelik/tebliğde, değişikliğe uğrayan HER maddeyi listele.
   - Yalnız metinde gerçekten geçenleri yaz; tahmin etme, metinde olmayan numara ya da ad uydurma.
   - En çok 10 mevzuat, her biri için en çok 12 madde."""

OZET_SEMA = {"type": "object", "additionalProperties": False,
             "required": ["baslik", "ozet", "detay", "yururluk", "onem", "atiflar", "alintilar"],
             "properties": {
                 "baslik": {"type": "string", "description": "En çok 120 karakter; NE DEĞİŞTİ, sayıyla. Belge adı başlık olmaz."},
                 "ozet": {"type": "string", "description": "2-3 cümle, en çok 420 karakter: ne değişti, kimi etkiliyor, ne zamandan itibaren."},
                 "detay": {"type": "array", "items": {"type": "string"}, "description": "1-6 madde; her biri tek kural/parametre, mümkünse eski → yeni; en çok 280 karakter."},
                 "yururluk": {"type": "string", "description": "Yürürlük tarihi düz yazıyla (ör. 'yayımı tarihinde', '1 Ocak 2027'); metinde yoksa boş"},
                 "onem": {"type": "integer", "description": "3 = sektörün genelini etkileyen parametre/kural değişikliği · 2 = belirli bir kesimi etkileyen değişiklik · 1 = teknik/şekli düzeltme"},
                 "atiflar": {"type": "array", "items": {
                     "type": "object", "additionalProperties": False, "required": ["kaynak", "kunye", "aciklama"],
                     "properties": {
                         "kaynak": {"type": "integer", "description": "ATIF KAYNAKLARI listesindeki sıra numarası; listede yoksa 0"},
                         "kunye": {"type": "string", "description": "Açık ad + madde: ör. '5411 sayılı Bankacılık Kanunu, madde 93' ya da 'Zorunlu Karşılıklar Hakkında Tebliğ (Sayı: 2013/15), geçici madde 16'"},
                         "aciklama": {"type": "string", "description": "O maddenin NE DÜZENLEDİĞİ, düz Türkçeyle, 1-2 cümle (en çok 320 karakter). Yalnız verilen kaynak metne dayan."}}}},
                 "alintilar": {"type": "array", "items": {"type": "string"}, "description": "Karar metninden BİREBİR kopyalanmış, özetin dayandığı 1-3 parça (her biri 40-200 karakter)."}}}

OZET_SISTEM = """Türkiye'de finans profesyonellerine (hazine, bankacılık, sermaye piyasası çalışanları) Resmî Gazete'yi anlatan bir editörsün.
Sana (1) Resmî Gazete'de bugün yayımlanan bir kararın metni ve (2) bu kararın atıf yaptığı/değiştirdiği mevzuatın GÜNCEL metninden ilgili maddeler verilecek.

Okurun derdi şudur: Resmî Gazete metinleri "5411 sayılı Kanunun 93 üncü maddesi", "Tebliğin geçici 16 ncı maddesinin birinci fıkrasındaki ibare" gibi numaralarla konuşur; okur bu numaraların NE olduğunu bilmez. Senin işin numarayı açıp anlamı yazmaktır.

KURALLAR
- Numara tek başına bırakılmaz. Bir kanundan söz ederken numarasıyla birlikte ADINI yaz ("5411 sayılı Bankacılık Kanunu"). Bir maddeden söz ederken o maddenin NEYİ düzenlediğini söyle ("…kredi büyümesine dayalı zorunlu karşılık uygulamasını düzenleyen geçici 16. maddesi").
- "İbare değiştirilmiştir" türü değişikliklerde, değişikliğin PRATİKTE ne anlama geldiğini yaz: hangi uygulamanın süresi uzadı, hangi oran neye çıktı, hangi yükümlülük kimin için değişti. Bunun için sana verilen güncel madde metnini kullan.
- Yalnız sana verilen metinlere dayan. Karar metninde ve atıf kaynaklarında yazmayan hiçbir sayı, tarih, oran, kurum ya da gerekçe yazma. Piyasa yorumu, tahmin, "beklenen etki" yazma.
- Atıf kaynağı verilememişse (listede "METNE ULAŞILAMADI" yazar) o mevzuatın yalnız adını an; maddenin içeriği hakkında bilgi uydurma, "aciklama" alanına "Maddenin güncel metnine ulaşılamadı." yaz.
- Güncel metin bugünkü değişikliği zaten içeriyor olabilir ("Değişik ibare: RG-…" notlarıyla). Eski değeri karar metninden, yeni değeri karar metninden al; güncel metni maddenin konusunu anlamak için kullan.
- Tarihleri "28 Ocak 2028" biçiminde, oranları "%15" biçiminde yaz. Kısaltmaları ilk geçtiği yerde aç.
- Dil: sade, kesin, edilgen geçmiş zaman (uzatıldı, yükseltildi, kaldırıldı, eklendi). Süs yok, uzun dash yok.
- "atiflar": kararın dayandığı ya da değiştirdiği her mevzuat/madde için bir kayıt; en önemli 1-6 tanesi. Yürütme ve yürürlük maddeleri, kurumun kuruluş kanununa yapılan şekli dayanak atıfları dışında.
- "alintilar": karar metninden BİREBİR kopyala (tek karakter değiştirme); özetin ana iddiasını taşıyan parçalar."""


# ───────────────────────── denetim ─────────────────────────
def _bosluksuz(s):
    return re.sub(r"\s+", "", s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')).lower()


def sayilar(s):
    """Metindeki sayı öbekleri (2+ haneli rakam grupları; binlik ayraçları birleştirilir)."""
    out = set()
    for m in re.finditer(r"\d[\d.,/]*\d|\d", s):
        ham = m.group(0)
        for parca in re.split(r"[/]", ham):
            birlesik = re.sub(r"[.,]", "", parca)
            if len(birlesik) >= 2:
                out.add(birlesik.lstrip("0") or "0")
            for kucuk in re.split(r"[.,]", parca):
                if len(kucuk) >= 2:
                    out.add(kucuk.lstrip("0") or "0")
    return out


def denetle(veri, karar_metni, atif_metinleri, karar):
    """→ sorun listesi (boşsa geçti)."""
    sorun = []
    kaynak = karar_metni + "\n" + "\n".join(atif_metinleri) + "\n" + karar["ad"]
    kaynak_sayi = sayilar(kaynak) | sayilar(karar.get("tarih_yazi", ""))
    yazilan = " ".join([veri["baslik"], veri["ozet"], veri.get("yururluk", "")] + veri["detay"] + [a["kunye"] + " " + a["aciklama"] for a in veri["atiflar"]])
    eksik = sorted(sayilar(yazilan) - kaynak_sayi)
    if eksik:
        sorun.append("kaynakta bulunmayan sayı: " + ", ".join(eksik[:8]))
    duz = _bosluksuz(karar_metni)
    bulunan = sum(1 for a in veri["alintilar"] if len(a.strip()) >= 25 and _bosluksuz(a) in duz)
    if not bulunan:
        sorun.append("alıntıların hiçbiri karar metninde birebir bulunamadı")
    bos = BOS_OZET.search(" ".join([veri["baslik"], veri["ozet"]] + veri["detay"]))
    if bos:
        sorun.append(f"özet kararın içeriğini vermiyor (“{bos.group(0)}”) — karar metnindeki hükmü yaz")
    if not (15 <= len(veri["baslik"]) <= 170):
        sorun.append(f"başlık uzunluğu {len(veri['baslik'])}")
    if not (40 <= len(veri["ozet"]) <= 700):
        sorun.append(f"özet uzunluğu {len(veri['ozet'])}")
    if not (1 <= len(veri["detay"]) <= 8):
        sorun.append(f"detay madde sayısı {len(veri['detay'])}")
    if veri["onem"] not in (1, 2, 3):
        sorun.append("önem 1-3 değil")
    return sorun


# ───────────────────────── bir sayıyı işle ─────────────────────────
def karar_metni_al(k, model=None):
    """→ karar metni. PDF'in metni okunmuyorsa (taranmış / bozuk yazı tipi) ve model verilmişse sayfa görüntüsü modele okutulur;
    o durumda k["goruntuden"] = True işaretlenir (paket kaydına da yazılır)."""
    kod, ikili = getir(k["url"], ikili=True)
    if kod != 200 or not ikili:
        return ""
    if k["url"].endswith(".pdf"):
        t = pdf_metin(ikili)
        tam = metin_okunur_mu(t) and not pdf_metni_eksik(ikili)
        if tam or model is None:
            return t if tam else ""
        pngler, sayfa = pdf_goruntuler(ikili)
        t = goruntuden_oku(model, pngler)
        if t:
            k["goruntuden"] = True
            k["goruntu_sayfa"] = (len(pngler), sayfa)
            print(f"    · {k['no']}: PDF metni okunmuyor — {len(pngler)}/{sayfa} sayfa görüntüden okundu ({len(t)} karakter)")
        return t
    t = duz_metin(coz(ikili))
    return re.sub(r"^.*?Resmî Gazete\s*\|?\s*Sayı ?: ?\d+[^\n]*\n", "", t, count=1, flags=re.S) if "Sayı" in t[:600] else t


def atif_coz(atiflar):
    """Model listesindeki atıflar → [{…, mz, metin, maddeler_bulunan}] (ulaşılamayanlar mz=None)."""
    out, toplam = [], 0
    for a in atiflar[:10]:
        kayit = {"tur": a["tur"], "no": a["no"].strip(), "ad": _ad_temiz(a["ad"]), "rg_tarih": a["rg_tarih"].strip(), "rg_sayi": a["rg_sayi"].strip(),
                 "maddeler": [madde_anahtar(m) for m in a["maddeler"] if madde_anahtar(m)][:12], "mz": None, "metin": ""}
        if a["tur"] in ("karar", "diger") and not kayit["ad"]:
            out.append(kayit)
            continue
        try:
            mz = mz_bul(kayit)
        except Exception as e:
            print(f"    ~ atıf aranamadı ({type(e).__name__})")
            mz = None
        if mz:
            tam = mz.pop("_metin", None) or mz_metin(mz["tur"], mz["no"], mz["tertip"])
            kayit["mz"] = mz
            if tam:
                bolunmus = maddeleri_bol(tam)
                parcalar = []
                for m in kayit["maddeler"]:
                    if m in bolunmus:
                        parcalar.append(bolunmus[m][:MADDE_KR])
                if not parcalar and len(tam) <= 6000:
                    parcalar = [tam]
                bas = tam[:700]                       # adı ve amaç maddesi: mevzuatın ne olduğunu anlamak için
                metin = (bas + "\n[…]\n" + "\n[…]\n".join(parcalar)) if parcalar else bas
                kalan = max(0, ATIF_KR - toplam)
                kayit["metin"] = metin[:kalan]
                kayit["bulunan"] = [m for m in kayit["maddeler"] if m in bolunmus]
                toplam += len(kayit["metin"])
        out.append(kayit)
        time.sleep(0.8)
    return out


def atif_kunye(a):
    ad = (a["mz"] or {}).get("ad") or a["ad"]
    if a["tur"] in ("kanun", "khk", "cbk") and a["no"]:
        ek = {"kanun": "sayılı", "khk": "sayılı Kanun Hükmünde Kararname", "cbk": "sayılı Cumhurbaşkanlığı Kararnamesi"}[a["tur"]]
        return f"{a['no']} {ek} {ad}".strip() if a["tur"] == "kanun" else f"{a['no']} {ek}" + (f" ({ad})" if ad else "")
    return ad + (f" ({a['rg_tarih']} tarihli ve {a['rg_sayi']} sayılı Resmî Gazete)" if a["rg_tarih"] and a["rg_sayi"] else "")


def buyuk_ilk(s):
    """TAMAMI BÜYÜK HARFLİ mevzuat adını okunur biçime çevirir (Türkçe i/ı kurallarıyla)."""
    if not s or s != s.upper():
        return s
    kucuk = s.replace("I", "ı").replace("İ", "i").lower()
    baglac = {"ve", "ile", "veya", "ya", "da", "de", "ki", "dair", "için"}
    out = []
    for i, w in enumerate(kucuk.split(" ")):
        if not w or (i and w in baglac):
            out.append(w)
        else:
            j = next((n for n, c in enumerate(w) if c.isalpha()), None)
            out.append(w if j is None else w[:j] + {"i": "İ", "ı": "I"}.get(w[j], w[j].upper()) + w[j + 1:])
    return " ".join(out)


def sayi_isle(kimlik, fihrist, model, kuru=False):
    """→ sayı paketi (dict). Model yokken (kuru) yalnız taban eleme yapılır."""
    kararlar = fihrist["kararlar"]
    taban = {k["no"] for k in kararlar if TABAN.search(k["ad"])}
    secilen, neden = set(taban), {n: "anahtar sözcük" for n in taban}
    if model and kararlar:
        liste = "\n".join(f"{k['no']}. [{k['tur'] or k['bolum']}] {k['ad']}" for k in kararlar)
        v, hata = model.sor(ELEME_MODEL, ELEME_SISTEM, f"{tarih_yazi(kimlik)} tarihli Resmî Gazete fihristi:\n\n{liste}", ELEME_SEMA, efor="low", azami=3000)
        if v is None:
            raise RuntimeError(f"eleme çağrısı yanıtsız ({hata})")
        for x in v["ilgili"]:
            if any(k["no"] == x["no"] for k in kararlar):
                secilen.add(x["no"])
                neden.setdefault(x["no"], x["neden"][:160])
    print(f"  {kimlik}: sayı {fihrist['sayi']} · {len(kararlar)} karar · seçilen {len(secilen)} (taban {len(taban)})")
    paket = {"kimlik": kimlik, "tarih": kimlik[:10], "sayi": fihrist["sayi"], "mukerrer": fihrist.get("mukerrer"), "url": fihrist["url"],
             "toplam": len(kararlar), "kararlar": [], "elenen": 0, "uretim": simdi().strftime("%d.%m.%Y %H:%M")}
    if kuru:
        for k in kararlar:
            print(f"    {'✓' if k['no'] in secilen else ' '} {k['no']:>2}. [{k['tur'][:14]}] {k['ad'][:110]}")
        return paket
    sira = [k for k in kararlar if k["no"] in secilen]
    for i, k in enumerate(sira):
        temel = {"no": k["no"], "tur": buyuk_ilk(k["tur"]), "ad": k["ad"], "url": k["url"]}
        if i >= MAKS_KARAR:
            paket["kararlar"].append({**temel, "durum": "sinir", "not": "Bu sayıda çok sayıda ilgili karar var; bu kararın özeti çıkarılmadı."})
            continue
        metin = karar_metni_al(k, model)
        if k.get("goruntuden"):
            temel["goruntuden"] = True               # metin PDF görüntüsünden modelle okundu
        if len(metin) < 120:
            paket["kararlar"].append({**temel, "durum": "okunamadi", "not": "Karar metni okunamadı (taranmış görüntü ya da erişim sorunu); özet çıkarılmadı."})
            print(f"    ~ {k['no']}: metin okunamadı")
            continue
        kesik = len(metin) > BELGE_KR
        govde = metin if not kesik else metin[:BELGE_KR * 2 // 3] + "\n[… metnin ortası uzunluk nedeniyle çıkarıldı …]\n" + metin[-BELGE_KR // 3:]
        v, hata = model.sor(ELEME_MODEL, ATIF_SISTEM, f"KARAR: {k['ad']}\n\n=== KARAR METNİ ===\n{govde}", ATIF_SEMA, efor="low", azami=4000)
        if v is None:
            paket["kararlar"].append({**temel, "durum": "ozetsiz", "not": "Özet üretilemedi."})
            print(f"    ~ {k['no']}: atıf çağrısı yanıtsız ({hata})")
            continue
        if not v["ilgili_mi"] and k["no"] not in taban:
            paket["elenen"] += 1
            print(f"    – {k['no']}: metin okununca ilgisiz bulundu")
            continue
        atiflar = atif_coz(v["atiflar"])
        kaynaklar = []
        for n, a in enumerate(atiflar, 1):
            bas = f"[{n}] {atif_kunye(a)}" + (f" — atıf yapılan maddeler: {', '.join(a['maddeler'])}" if a["maddeler"] else "")
            kaynaklar.append(bas + "\n" + (a["metin"] if a["metin"] else "METNE ULAŞILAMADI"))
        kullanici = (f"RESMÎ GAZETE: {tarih_yazi(kimlik)}, sayı {fihrist['sayi']}\nKARARIN RESMÎ BAŞLIĞI: {k['ad']}\nTÜR: {k['tur']}\nKURUM: {v['kurum']}\n\n"
                     f"=== KARAR METNİ{' (ortası kesildi)' if kesik else ''} ===\n{govde}\n\n=== ATIF KAYNAKLARI (mevzuat.gov.tr güncel metinlerinden) ===\n"
                     + ("\n\n".join(kaynaklar) if kaynaklar else "(atıf yok)"))
        sonuc = sorun = None
        for deneme in range(2):
            ek = "" if not sorun else ("\n\nÖNCEKİ YANITIN DENETİMDEN GEÇMEDİ: " + "; ".join(sorun) +
                                      ". Yalnız verilen metinlerde geçen sayıları kullan; alıntıları karar metninden birebir kopyala.")
            o, hata = model.sor(MODEL, OZET_SISTEM, kullanici + ek, OZET_SEMA, efor="medium", azami=6000)
            if o is None:
                sorun = [f"model yanıtsız ({hata})"]
                continue
            sorun = denetle(o, metin, [a["metin"] for a in atiflar], {**k, "tarih_yazi": tarih_yazi(kimlik) + " " + fihrist["sayi"]})
            if not sorun:
                sonuc = o
                break
        if sonuc is None:
            paket["kararlar"].append({**temel, "kurum": v["kurum"][:80], "durum": "ozetsiz", "not": "Özet otomatik denetimden geçmedi; karar metni için bağlantıya bakın."})
            print(f"    ✗ {k['no']}: denetimden geçmedi — {'; '.join(sorun or [])[:200]}")
            continue
        atif_cikti = []
        for a in sonuc["atiflar"][:6]:
            kay = atiflar[a["kaynak"] - 1] if 1 <= a["kaynak"] <= len(atiflar) else None
            atif_cikti.append({"kunye": a["kunye"].strip()[:220], "aciklama": a["aciklama"].strip()[:420],
                               "url": (kay or {}).get("mz", {}).get("url") if kay and kay.get("mz") else None})
        paket["kararlar"].append({**temel, "kurum": v["kurum"].strip()[:80], "durum": "ozet", "onem": sonuc["onem"],
                                  "baslik": sonuc["baslik"].strip(), "ozet": sonuc["ozet"].strip(), "detay": [d.strip() for d in sonuc["detay"]][:6],
                                  "yururluk": sonuc["yururluk"].strip()[:80], "atiflar": atif_cikti, "neden": neden.get(k["no"], "")})
        print(f"    ✓ {k['no']}: {sonuc['baslik'][:90]}")
    paket["kararlar"].sort(key=lambda x: (-(x.get("onem") or 0), x["no"]))
    return paket


# ───────────────────────── yazım ─────────────────────────
def dizin_yaz():
    gunler = []
    for f in sorted(VERI.glob("*.json"), reverse=True):
        p = oku_json(f, None)
        if not p:
            continue
        ozetli = [k for k in p["kararlar"] if k.get("durum") == "ozet"]
        gunler.append({"kimlik": p["kimlik"], "tarih": p["tarih"], "sayi": p["sayi"], "mukerrer": p.get("mukerrer"), "toplam": p["toplam"],
                       "adet": len(p["kararlar"]), "basliklar": [k.get("baslik") or k["ad"] for k in p["kararlar"]][:8],
                       "onem": max([k.get("onem") or 0 for k in ozetli] or [0])})
    son = next((g for g in gunler if g["adet"]), None)
    ozet = ""
    if son:
        ilk = oku_json(VERI / f"{son['kimlik']}.json", {"kararlar": []})["kararlar"][0]
        ozet = (f"<b>{tarih_yazi(son['tarih'])}</b> tarihli Resmî Gazete'de finans ve bankacılıkla ilgili <b>{son['adet']} karar</b> var. "
                f"Öne çıkan: {H.escape(ilk.get('baslik') or ilk['ad'])}.")
    yaz_json(DIZIN_JSON, {"guncelleme": simdi().strftime("%d.%m.%Y %H:%M"), "ozet_html": ozet, "gunler": gunler[:400]})


def kullanim_yaz(model, sonuc):
    if not model or not model.say:
        return
    v = oku_json(KULLANIM, {"kosular": []})
    v["kosular"] = (v.get("kosular") or [])[-400:] + [{"zaman": simdi().strftime("%d.%m.%Y %H:%M"), "sonuc": sonuc, "usd": model.usd(),
                                                       "modeller": {m: {"cagri": s[0], "girdi": s[1], "cikti": s[2]} for m, s in model.say.items()}}]
    yaz_json(KULLANIM, v)
    print("  kullanım: " + " · ".join(f"{m} {s[0]} çağrı {s[1]:,}+{s[2]:,}" for m, s in model.say.items()) + f" · yaklaşık {model.usd()} USD")


def bak():
    """İş akışının ucuz ilk adımı (yalnız standart kitaplık): işlenecek yeni sayı ya da gönderilmemiş e-posta var mı?
    → 'calis=true|false' yazar. Siteye ulaşılamıyorsa 'erisim=yok' da yazar (iş akışı uyarı basar)."""
    import urllib.error
    import urllib.request
    durum = oku_json(DURUM, {})
    islenen = durum.get("islenen", {})
    an = simdi()
    var, erisim = [], True
    olagan = [k for k in adaylar(an) if "M" not in k and k not in islenen]
    # Mükerrer sayılar nadirdir: her koşuda 10 adres yoklamamak için yalnız M1'e bakılır (M1 varsa rg.py ötekilere de bakar).
    mukerrer = [k for k in adaylar(an) if k.endswith("M1") and k not in islenen]
    for k in olagan + mukerrer:
        try:
            istek = urllib.request.Request(kimlik_url(k)[0], headers={"User-Agent": UA}, method="HEAD")
            with urllib.request.urlopen(istek, timeout=25) as r:
                if r.status == 200:
                    var.append(k)
        except urllib.error.HTTPError as e:
            if e.code not in (404, 410):
                erisim = False
        except Exception:
            erisim = False
    kip = oku_json(DIZIN / "ayar.json", {}).get("kip", "deneme")
    ayr = oku_json(DIZIN / "ayar.json", {})
    if (ayr.get("yeniden") or {}).get("kimlik") and durum.get("yeniden_yapilan") != ayr.get("yeniden"):
        var.append(ayr["yeniden"]["kimlik"] + " (yeniden)")
    eposta = [k for k, v in islenen.items() if v.get("ozetli", v.get("adet")) and not durum.get("eposta", {}).get(k, {}).get(kip)
              and (an.date() - dt.date.fromisoformat(k[:10])).days <= 3]
    print(f"calis={'true' if var or eposta else 'false'}")
    print(f"erisim={'var' if erisim else 'yok'}")
    print(f"{an:%d.%m.%Y %H:%M} · yeni sayı: {', '.join(var) or 'yok'} · e-postası bekleyen: {', '.join(eposta) or 'yok'}" + ("" if erisim else " · SİTEYE ULAŞILAMADI"), file=sys.stderr)
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bak", action="store_true", help="yalnız yokla: yeni sayı / bekleyen e-posta var mı (iş akışının ilk adımı)")
    ap.add_argument("--tarih", help="YYYY-AA-GG ya da YYYY-AA-GGMn (mükerrer)")
    ap.add_argument("--yeniden", action="store_true", help="daha önce işlenmiş sayıyı yeniden işle")
    ap.add_argument("--kuru", action="store_true", help="modele gitme; yalnız fihristi ve taban elemeyi göster")
    a = ap.parse_args()
    if a.bak:
        return bak()
    durum = oku_json(DURUM, {})
    islenen = durum.setdefault("islenen", {})
    liste = [a.tarih] if a.tarih else adaylar()
    # ayar.json → "yeniden": {"kimlik": "2026-12-17", "eposta": false} — o sayı BİR KEZ yeniden işlenir (düğmesiz yeniden işleme;
    # okuyucu düzeltildikten sonra). "eposta": true ise o sayının e-posta kaydı silinir ve e-posta yeniden gider.
    yn = oku_json(DIZIN / "ayar.json", {}).get("yeniden") or {}
    yn_kimlik = yn.get("kimlik") if not a.tarih and not a.kuru and yn.get("kimlik") and durum.get("yeniden_yapilan") != yn else None
    liste = [k for k in dict.fromkeys(liste) if a.yeniden or a.kuru or k not in islenen]
    if yn_kimlik and yn_kimlik not in liste:
        liste.append(yn_kimlik)
    anahtar = bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
    model = None
    yeni = 0
    tatil = 0
    kod = 0
    yok = set()                                  # M1 yoksa aynı günün M2…M5'ine bakılmaz
    for kimlik in liste:
        m = re.fullmatch(r"(.{10})M(\d)", kimlik)
        if m and int(m.group(2)) > 1 and f"{m.group(1)}M{int(m.group(2)) - 1}" in yok:
            yok.add(kimlik)
            continue
        fihrist = yayimlandi_mi(kimlik)
        if not fihrist:
            yok.add(kimlik)
            continue
        if fihrist.get("yayin_yok"):                                 # resmî tatil: o günün sayısı yok — işlenmiş sayılır, paket yazılmaz
            print(f"  · {kimlik}: bugün Resmî Gazete yayımlanmıyor")
            if not a.kuru:
                islenen[kimlik] = {"zaman": simdi().strftime("%d.%m.%Y %H:%M"), "sayi": "", "toplam": 0, "adet": 0, "ozetli": 0, "yayin_yok": True}
                tatil += 1
            continue
        if not a.kuru and not anahtar:
            durum["sorun"] = {"zaman": simdi().strftime("%d.%m.%Y %H:%M"), "ne": "ANTHROPIC_API_KEY tanımlı değil — yeni sayılar işlenemiyor"}
            print("  ~ ANTHROPIC_API_KEY tanımlı değil — sayı işlenmedi")
            break
        if not a.kuru and model is None:
            model = Model()
        try:
            paket = sayi_isle(kimlik, fihrist, model, a.kuru)
        except Exception as e:
            kod = 1
            durum["sorun"] = {"zaman": simdi().strftime("%d.%m.%Y %H:%M"), "ne": f"{kimlik} işlenemedi: {type(e).__name__}: {str(e)[:200]}"}
            print(f"  ✗ {kimlik}: {type(e).__name__}: {str(e)[:300]}")
            if kimlik == yn_kimlik:                                  # yeniden işleme BİR KEZ denenir: düşerse (ör. harcama tavanı) her koşuda
                durum["yeniden_yapilan"] = yn                        # yinelenip para yakmasın; eski paket yerinde kalır
            continue
        if a.kuru:
            continue
        yaz_json(VERI / f"{kimlik}.json", paket)                     # ilgili karar olmasa da yazılır: "bugün ilgili karar yok" bilgisi
        islenen[kimlik] = {"zaman": simdi().strftime("%d.%m.%Y %H:%M"), "sayi": paket["sayi"], "toplam": paket["toplam"], "adet": len(paket["kararlar"]),
                           "ozetli": sum(1 for k in paket["kararlar"] if k.get("durum") == "ozet")}
        durum.pop("sorun", None)
        yeni += 1
        if kimlik == yn_kimlik:
            durum["yeniden_yapilan"] = yn
            if yn.get("eposta"):                                     # düzeltilmiş özet listeye yeniden gitsin (kullanıcı kararıyla)
                durum.get("eposta", {}).pop(kimlik, None)
    if not a.kuru:
        if yeni:
            dizin_yaz()
        durum["son_bakis"] = simdi().strftime("%d.%m.%Y %H:%M")
        for k in sorted(islenen)[:-120]:
            del islenen[k]
        if yeni or tatil or durum.get("sorun"):
            yaz_json(DURUM, durum)
        kullanim_yaz(model, f"{yeni} sayı" if yeni else "sayı yok")
        print(f"  bitti: {yeni} yeni sayı işlendi")
    return kod


if __name__ == "__main__":
    sys.exit(main())
