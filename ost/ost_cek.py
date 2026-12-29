#!/usr/bin/env python3
"""Özel Sektör Tahvilleri — KAP'taki ihraç bildirimlerinden vadesi gelmemiş özel sektör borçlanma araçlarının listesi.

Kullanıcı isteği (16.12.2026): "KAP'ı kullanarak her gün akşam bir koşu; yeni ihraç ÖST'leri çek; 'Özel Sektör Tahvilleri'
sekmesi; orada sakla; itfa tarihi gelince listeden otomatik sil." Yapay zekâ kullanılmaz (ücret yok): bildirimler KAP'ta
yapılandırılmış alanlarla gelir.

Kaynak: KAP "Pay Dışında Sermaye Piyasası Aracı İşlemlerine İlişkin Bildirim (Faiz İçeren)" bildirimleri; yalnız
Bildirim Konusu = "Satışın Tamamlanması" ve yurt içi ihraçlar alınır; "(Faizsiz)" bildirimlerinden kira sertifikaları da alınır.
Yurt dışı ihraçlar (eurobond/MTN) kapsam dışıdır. İtfa olan kıymet silinmez, "itfa" bölümüne taşınır.

Akış: ya hep ya hiç — bir günün bildirim listesi ve ayrıntıları eksiksiz okunmadan o gün "tarandı" sayılmaz; dosya en sonda yazılır.
  ost/ost.json            bütün kayıtlar (ISIN anahtarlı; vadesi geçenler "itfa" bölümüne taşınır) + son taranan gün
  site/data/ost.json      sayfanın paketi: vadesi gelmemiş kıymetler + itfa olanlar + özet

  python3 ost/ost_cek.py                 son taranan günden bugüne
  python3 ost/ost_cek.py --bas 2025-01-01 [--hizli]   geçmişi tara (--hizli: özeti açıkça kupon/itfa/onay olan bildirimlerin ayrıntısı okunmaz)
  python3 ost/ost_cek.py --paket         ağa çıkmadan yalnız site paketini yeniden kur (vadesi gelenleri düşürür)
"""
import argparse
import datetime as dt
import html as H
import json
import os
import re
import sys
import time
from pathlib import Path

DIZIN = Path(__file__).resolve().parent
KOK = DIZIN.parent
sys.path.insert(0, str(DIZIN))
import egri as EG  # noqa: E402  (Hazine eğrisine fark, kurum adı ve kesim — ağa çıkmaz)
DEFTER = DIZIN / "ost.json"
PAKET = KOK / "site" / "data" / "ost.json"
TR = dt.timezone(dt.timedelta(hours=3))
API = "https://www.kap.org.tr/tr/api"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
BEKLE = float(os.environ.get("OST_BEKLE", "2.0"))      # KAP sık istekte HTTP 429 döndürür (geçmiş taramasında düşürülebilir)
KONULAR = {"Pay Dışında Sermaye Piyasası Aracı İşlemlerine İlişkin Bildirim (Faiz İçeren)": "faizli",
           "Pay Dışında Sermaye Piyasası Aracı İşlemlerine İlişkin Bildirim (Faizsiz)": "kira"}      # kira sertifikaları (kullanıcı isteği, 16.12.2026)
PENCERE = 4                       # gün; liste ucu en çok 2000 kayıt döndürür (günde ~150 bildirim)
LISTE_SINIR = 2000
ATLA = re.compile(r"kupon|itfa|ödeme|odeme|faiz oran|getiri oran|kira oran|k[aâ]r pay|tavan|başvuru|basvuru|derecelendirme|yurt ?dışı|yurtdışı|mtn", re.I)
TURLER = {"özel sektör tahvili": "Tahvil", "tahvil": "Tahvil", "finansman bonosu": "Finansman Bonosu", "bono": "Finansman Bonosu",
          "banka bonosu": "Finansman Bonosu", "yapılandırılmış borçlanma aracı": "Yapılandırılmış Borçlanma Aracı"}


def simdi():
    if os.environ.get("OST_SIMDI"):                  # yalnız sınamalar
        return dt.datetime.fromisoformat(os.environ["OST_SIMDI"]).astimezone(TR)
    return dt.datetime.now(TR)


def oku(p, yoksa):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return yoksa


def yaz(p, v, sik=False):
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    Path(p).write_text(json.dumps(v, ensure_ascii=False, indent=None if sik else 1, separators=(",", ":") if sik else None) + "\n", encoding="utf-8")


def istek(yol, veri=None, deneme=5):
    import requests
    bas = {"User-Agent": UA, "Accept": "application/json, text/plain, */*", "Referer": "https://www.kap.org.tr/tr/bildirim-sorgu", "Origin": "https://www.kap.org.tr"}
    hata = ""
    for i in range(deneme):
        try:
            r = requests.post(f"{API}/{yol}", json=veri, headers=bas, timeout=90) if veri is not None else requests.get(f"{API}/{yol}", headers=bas, timeout=90)
            if r.status_code == 200:
                time.sleep(BEKLE)
                return r.json()
            hata = f"HTTP {r.status_code}"
            if r.status_code == 429:
                print(f"    ~ KAP hız sınırı (429) — {45 * (i + 1)} sn bekleniyor", flush=True)
                time.sleep(45 * (i + 1))
                continue
        except Exception as e:
            hata = f"{type(e).__name__}: {str(e)[:80]}"
        time.sleep(5 * (i + 1))
    raise RuntimeError(f"KAP isteği başarısız ({yol}): {hata}")


def liste(bas, son):
    """[bas, son] aralığındaki (ISO gün) ilgili bildirimler. Liste sınırına dayanırsa aralık ikiye bölünür."""
    g = {"fromDate": bas, "toDate": son, "memberType": "", "mkkMemberOidList": [], "inactiveMkkMemberOidList": [], "disclosureClass": "ODA",
         "subjectList": [], "isLate": "", "mainSector": "", "sector": "", "subSector": "", "marketOid": "", "index": "", "bdkReview": "",
         "bdkMemberOidList": [], "year": "", "term": "", "ruleType": "", "period": "", "fromSrc": False, "srcCategory": "", "discIndex": []}
    r = istek("disclosure/members/byCriteria", g) or []
    if len(r) >= LISTE_SINIR:
        if bas == son:
            raise RuntimeError(f"{bas}: tek günde liste sınırı ({LISTE_SINIR}) doldu — eksik okunmuş olabilir")
        a, b = dt.date.fromisoformat(bas), dt.date.fromisoformat(son)
        orta = a + (b - a) // 2
        return liste(bas, orta.isoformat()) + liste((orta + dt.timedelta(days=1)).isoformat(), son)
    return [x for x in r if (x.get("subject") or "").strip() in KONULAR]


# ───────────────────────── bildirim gövdesi ─────────────────────────
def _hucre(s):
    s = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", s)
    s = H.unescape(re.sub(r"<[^>]+>", " ", s)).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def satirlar(govde):
    """disclosureBody (HTML parçaları) → tablo satırları: [[hücre, hücre, …], …] (boş hücreler atılır)."""
    htm = " ".join(govde) if isinstance(govde, list) else str(govde or "")
    out = []
    for tr in re.findall(r"(?is)<tr\b[^>]*>(.*?)</tr>", htm):
        if re.search(r"(?i)<tr\b", tr):                      # iç içe tablo: dıştaki satır atlanır, içtekiler kendi başına yakalanır
            tr = re.split(r"(?i)<tr\b[^>]*>", tr)[-1]
        h = [_hucre(x) for x in re.findall(r"(?is)<t[dh]\b[^>]*>(.*?)</t[dh]>", tr)]
        h = [x for x in h if x]
        if h:
            out.append(h)
    return out


def sayi(s):
    """'10.025.000.000' → 10025000000.0 · '0,5' → 0.5 · '1,000,000,000' → 1e9 · boş/okunamaz → None"""
    s = (s or "").strip().replace("%", "").replace(" ", "")
    if not re.fullmatch(r"-?[\d.,]+", s) or not re.search(r"\d", s):
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif s.count(",") > 1 or (s.count(",") == 1 and re.fullmatch(r"-?\d{1,3},\d{3}", s) and False):
        s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    elif s.count(".") > 1 or re.fullmatch(r"-?\d{1,3}\.\d{3}", s):
        s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def tarih(s):
    m = re.search(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", s or "")
    if not m:
        return None
    try:
        return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
    except ValueError:
        return None


def coz(ayrinti):
    """attachment-detail yanıtı → kayıt (dict) | None (ihraç tamamlanma bildirimi değil / yurt dışı / alanlar eksik).
    Dönen ikinci değer: neden alınmadığı (kayıt None ise)."""
    d = ayrinti[0] if isinstance(ayrinti, list) else ayrinti
    temel = d["disclosure"]["disclosureBasic"]
    S = satirlar(d.get("disclosureBody"))
    A = {}                                        # etiket → ilk değer (iki hücreli satırlar)
    for h in S:
        if len(h) >= 2 and h[0] not in A:
            A[h[0].rstrip(" :")] = h[1]

    def al(*adlar):
        for a in adlar:
            for k, v in A.items():
                if k.lower().startswith(a.lower()):
                    return v
        return ""
    if "satışın tamamlanması" not in al("Bildirim Konusu").lower():
        return None, "satış tamamlanma bildirimi değil"
    if "dışı" in al("Yurt İçi / Yurt Dışı").lower() or (al("İhracın Gerçekleşeceği") and "türkiye" not in al("İhracın Gerçekleşeceği").lower()):
        return None, "yurt dışı ihraç"
    isin = re.sub(r"\s+", "", al("ISIN Kodu")).upper()
    vade = tarih(al("Vade Tarihi"))
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{10}", isin) or not vade:
        return None, f"ISIN ya da vade okunamadı ({isin or '—'} / {al('Vade Tarihi') or '—'})"
    tur_ham = al("Türü").strip()
    kira = "kira sertifika" in (tur_ham + " " + al("İhraç Tavanı Kıymet Türü") + " " + (temel.get("title") or "")).lower() or "(Faizsiz)" in (temel.get("title") or "")
    tur = "Kira Sertifikası" if kira else TURLER.get(tur_ham.lower(), tur_ham or "Borçlanma Aracı")
    # kupon planı: ilk hücresi sıra numarası, ikinci hücresi tarih olan satırlar; oran sütunları başlık satırından bulunur
    bas = next((h for h in S if h and h[0].startswith("Kupon Sıra No")), None)
    basit = None
    kuponlar = []
    if bas:
        try:
            j = next(i for i, x in enumerate(bas) if "Yıllık Basit" in x)
        except StopIteration:
            j = None
        for h in S:
            if re.fullmatch(r"\d{1,3}", h[0]) and len(h) >= 2 and tarih(h[1]):
                kuponlar.append(tarih(h[1]))
                # plan satırında boş hücreler atıldığı için oran sütunu konumla değil, tarihlerden sonraki ilk sayılarla bulunur
                sayilar = [sayi(x) for x in h[1:] if not tarih(x) and sayi(x) is not None]
                # dönemsel, yıllık basit, yıllık bileşik üçlüsü tam ise (dönemsel ≤ basit ≤ bileşik); iki sayı "dönemsel + ödeme tutarı" olabilir
                if basit is None and len(sayilar) >= 3 and sayilar[0] <= sayilar[1] <= sayilar[2] < 500:
                    basit = sayilar[1]
    faiz_turu = al("Faiz Oranı Türü", "Kar Payı/Getiri Oranı Türü", "Kâr Payı/Getiri Oranı Türü").strip()
    etiketli = next((sayi(v) for k_, v in A.items() if "Yıllık Basit" in k_ and sayi(v) is not None), None)      # iki hücreli satırdaki açık oran
    iskontolu = "iskonto" in (al("Kupon Ödeme Sıklığı") + " " + faiz_turu + " " + al("Kupon Sayısı")).replace("İ", "i").lower() or al("Kupon Sayısı").strip() in ("0", "")
    oran = etiketli if etiketli is not None else basit
    ref = al("Değişken Faiz Referansı", "Değişken Getiri Referansı").strip().upper()
    ek = sayi(al("Ek Getiri"))
    rating = ""
    for i, h in enumerate(S):
        if h[0].startswith("Derecelendirme Notunu Veren Kuruluş") and i + 1 < len(S) and len(S[i + 1]) >= 2:
            rating = f"{S[i + 1][1].split(' - ')[0].strip()} ({S[i + 1][0].strip()})"
            break
    kayit = {
        "isin": isin, "ihracci": re.sub(r"\s+", " ", temel.get("companyTitle") or "").strip(), "kod": (temel.get("stockCode") or "").split(",")[0].strip(),
        "tur": tur, "alt_tur": tur_ham if kira else "", "fon_kullanici": re.sub(r"\s+", " ", al("Fon Kullanıcısı")).strip() if kira else "", "vade": vade, "baslangic": tarih(al("Vade Başlangıç Tarihi")), "gun": int(sayi(al("Vade (Gün Sayısı)")) or 0) or None,
        "tutar": sayi(al("Satışı Gerçekleştirilen Nominal Tutar")), "para": (al("Döviz Cinsi") or al("Para Birimi") or "TRY").strip().upper()[:3],
        "faiz_turu": faiz_turu or ("İskontolu" if iskontolu else ""), "referans": ref, "ek_getiri": ek, "oran": oran,
        "kupon_sayisi": int(sayi(al("Kupon Sayısı")) or 0), "kupon_sikligi": al("Kupon Ödeme Sıklığı").strip(), "ilk_kupon": kuponlar[0] if kuponlar else None,
        "satis": al("Satış Şekli").strip(), "fiyat": sayi(al("İhraç Fiyatı")), "derece": rating,
        "bildirim": temel.get("disclosureIndex"), "bildirim_tarihi": _yayin(temel.get("publishDate")),
    }
    # İhraççı "vade başlangıç" alanına yanlışlıkla vade tarihini yazabiliyor: gün sayısından geri hesaplanır, o da yoksa boş bırakılır
    if kayit["baslangic"] and kayit["baslangic"] >= vade:
        kayit["baslangic"] = (dt.date.fromisoformat(vade) - dt.timedelta(days=kayit["gun"])).isoformat() if kayit["gun"] else None
    return kayit, ""


# ───────────────────────── ödenmeyen kupon / anapara ─────────────────────────
# KAP'ın aynı bildirim şablonunda "Bildirim Konusu" = "Anapara'nın Ödenememesi" / "Kupon'un Ödenememesi" / "Yeniden Yapılandırma"
# seçenekleri ve "Ödeme Yapılamama Nedeni" alanı vardır; ödeme planı tablosunun son sütunu "Ödemesi Gerçekleştirildi mi?" (Evet/Hayır).
# Kullanıcı isteği (17.12.2026): bunlar ayrı bir sekmede izlenir. Kayıt ISIN başınadır; aynı ISIN'in sonraki bildirimi tabloyu
# günceller (sonradan ödenirse durum değişir).
SORUN_OZET = re.compile(r"gerçekleşmeyen|gerçekleşmemiş|gerçekleştirileme|gerçekleşeme|yapılama|yapılmama|yapılmayan|ödeneme|ödenmeme|ödenmeyen"
                        r"|temerr|ertele|yapılandır(?!ılmış)|vade uzat|konkordato|iflas", re.I)
SORUN_KONU = re.compile(r"ödeneme|ödenmeme|yapılandırma", re.I)


def odeme_tablosu(S):
    """Tablo satırları → [{ne, tarih, tutar, odendi}] — yalnız 'Ödemesi Gerçekleştirildi mi?' sütunu Evet/Hayır olan plan satırları."""
    out = []
    for h in S:
        if len(h) < 4 or h[-1].strip().lower() not in ("evet", "hayır"):
            continue
        anapara = h[0].lower().startswith("anapara")
        if not (anapara or re.fullmatch(r"\d{1,3}", h[0])) or not tarih(h[1]):
            continue
        sayilar = [sayi(x) for x in h[2:-1] if not tarih(x) and sayi(x) is not None]
        # Boş hücreler atıldığı için sütun konumu güvenilmez: ödeme tutarı son sayıdır (döviz kuru TL kıymette boştur), dönemsel oran ilk sayı.
        # Ödenmeyen satıra bazı ihraççılar tutar yerine 0 yazar → None; sorun_isle anaparada nominali, kuponda oran × nominali kullanır.
        out.append({"ne": "Anapara" if anapara else f"{h[0]}. kupon", "tarih": tarih(h[1]), "tutar": (sayilar[-1] or None) if sayilar else None,
                    "oran": sayilar[0] if len(sayilar) >= 2 and 0 < sayilar[0] < 100 else None, "odendi": h[-1].strip().lower() == "evet"})
    return out


def sorun_coz(ayrinti):
    """attachment-detail → {isin, …, sorun: bool, konu, neden, tablo} | None (ISIN okunamadı). Her bildirim için çalışır;
    'sorun' yalnız ödenememe / yeniden yapılandırma bildiriminde True."""
    d = ayrinti[0] if isinstance(ayrinti, list) else ayrinti
    temel = d["disclosure"]["disclosureBasic"]
    S = satirlar(d.get("disclosureBody"))
    A = {}
    for h in S:
        if len(h) >= 2 and h[0].rstrip(" :") not in A:
            A[h[0].rstrip(" :")] = h[1]
    al = lambda ad: next((v for k, v in A.items() if k.lower().startswith(ad.lower())), "")
    isin = re.sub(r"\s+", "", al("ISIN Kodu")).upper()
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{10}", isin):
        return None
    konu, neden = al("Bildirim Konusu").strip(), re.sub(r"\s+", " ", al("Ödeme Yapılamama Nedeni")).strip()
    baslik = temel.get("title") or ""
    kira = "(Faizsiz)" in baslik or "kira sertifika" in (al("Türü") + " " + al("İhraç Tavanı Kıymet Türü")).lower()
    return {"isin": isin, "ihracci": re.sub(r"\s+", " ", temel.get("companyTitle") or "").strip(),
            "firma": re.sub(r"\s+", " ", al("Fon Kullanıcısı")).strip() if kira else "",
            "tur": "Kira Sertifikası" if kira else TURLER.get(al("Türü").strip().lower(), al("Türü").strip() or "Borçlanma Aracı"),
            "vade": tarih(al("Vade Tarihi")), "para": (al("Döviz Cinsi") or al("Para Birimi") or "TRY").strip().upper()[:3],
            "nominal": sayi(al("Satışı Gerçekleştirilen Nominal Tutar")),
            "bildirim": temel.get("disclosureIndex"), "tarih": _yayin(temel.get("publishDate")),
            "konu": konu, "neden": neden, "sorun": bool(neden) or bool(SORUN_KONU.search(konu)), "tablo": odeme_tablosu(S)}


def sorun_isle(defter, b):
    """Bir bildirimi (sorun_coz çıktısı) ISIN'in ödeme sorunu kaydına işler. Sorun bildirimi değilse ve ISIN izlenmiyorsa dokunmaz.
    → True: kayıt değişti."""
    if not b:
        return False
    nominal = b.get("nominal") or ((defter.get("kiymetler", {}).get(b["isin"]) or defter.get("itfa", {}).get(b["isin"]) or {}).get("tutar"))

    def kalemler():
        out = []
        for r in b["tablo"]:
            if r["odendi"] or r["tarih"] > (b["tarih"] or ""):
                continue
            k_ = {"ne": r["ne"], "tarih": r["tarih"], "tutar": r["tutar"]}
            if k_["tutar"] is None and nominal:                    # tutar yazılmamış: anapara = nominal, kupon = dönemsel oran × nominal
                t = nominal if r["ne"] == "Anapara" else (round(nominal * r["oran"] / 100, 2) if r.get("oran") else None)
                if t:
                    k_["tutar"], k_["tahmini"] = t, True
            out.append(k_)
        return out
    D = defter.setdefault("sorun", {})
    k = D.get(b["isin"])
    if k is None:
        if not b["sorun"]:
            return False
        k = D[b["isin"]] = {"isin": b["isin"], "olaylar": [], "acik": [], "son": 0}
    for a in ("ihracci", "firma", "tur", "vade", "para", "nominal"):
        if b.get(a) or a not in k:
            k[a] = b.get(a)
    if b["sorun"] and b["bildirim"] not in {o["bildirim"] for o in k["olaylar"]}:
        # eklendi: olayın deftere girdiği akşam — sabah bülteni "dünkü ödenmeyenler"i buna göre seçer (ihraçlardaki kuralın aynısı)
        aksam = (simdi() - dt.timedelta(hours=6)).date().isoformat()
        yakin = (b["tarih"] or "") >= (dt.date.fromisoformat(aksam) - dt.timedelta(days=4)).isoformat()
        k["olaylar"].append({"bildirim": b["bildirim"], "tarih": b["tarih"], "eklendi": aksam if yakin else b["tarih"], "konu": b["konu"], "neden": b["neden"][:600],
                             "kalemler": kalemler()})
        k["olaylar"].sort(key=lambda o: o["bildirim"])
    if b["bildirim"] >= k["son"]:                                   # en yeni bildirimin tablosu geçerli durumdur
        k["son"], k["son_tarih"] = b["bildirim"], b["tarih"]
        if b["tablo"]:
            k["acik"] = kalemler()
        k["yapilandirma"] = k.get("yapilandirma") or ("yapılandırma" in b["konu"].lower())
    k["durum"] = "Ödenmedi" if k["acik"] else ("Yeniden yapılandırıldı" if k.get("yapilandirma") else "Sonradan ödendi")
    return True


def _yayin(s):
    m = re.match(r"(\d{4})\.(\d{2})\.(\d{2})", s or "")
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None


def denetle(k):
    """Kayıt mantıklı mı? → sorun listesi."""
    s = []
    if k["tutar"] is None or k["tutar"] <= 0:
        s.append("tutar yok")
    if k["baslangic"] and k["vade"] <= k["baslangic"]:
        s.append("vade başlangıçtan önce")
    if not k["ihracci"]:
        s.append("ihraççı yok")
    if not ("2015-01-01" <= k["vade"] <= "2100-01-01"):
        s.append("vade aralık dışı")
    return s


# ───────────────────────── defter ve paket ─────────────────────────
def firma_adlari(kayitlar):
    """Aynı kurumun farklı yazımları tek ada bağlanır ("... ANONİM ŞİRKETİ" / "... A.Ş.", büyük-küçük harf): anahtar → en sık
    kullanılan yazım (eşitlikte en son bildirimdeki). Kira sertifikalarında kurum, fon kullanıcısıdır."""
    say = {}
    for k in sorted(kayitlar, key=lambda k: (k.get("bildirim_tarihi") or "", k.get("bildirim") or 0)):
        ad = (k.get("fon_kullanici") or k.get("ihracci") or "").strip()
        if ad:
            s = say.setdefault(EG.firma_anahtari(ad), {})
            s[ad] = s.get(ad, 0) + 1
    return {a: max(reversed(list(s)), key=lambda ad: s[ad]) for a, s in say.items()}


def yayin_kaydi(k, egri=None, adlar=None):
    """Sayfaya giden kayıt. Bazı ihraççılar ek getiriyi yüzde yerine baz puan yazar (KAP'ta "325" = %3,25; "100" = %1,00):
    30'un üstündeki ek getiri baz puan sayılıp 100'e bölünür ve "ek_bp" ile işaretlenir. Defterdeki ham değer değişmez.
    Eklenen alanlar (29.12.2026): firma (kurumun tek yazımı), kesim (kurum türü) ve sabit faizli / iskontolu ihraçlarda
    bilesik, hazine, basit, hazine_basit, fark (ost/egri.py: yıllık bileşik getiriler, aynı vadede basit karşılıkları ve basit fark)."""
    out = dict(k)
    if k.get("ek_getiri") is not None and k["ek_getiri"] >= 30:
        out.update(ek_getiri=round(k["ek_getiri"] / 100, 4), ek_bp=True)
    ad = (k.get("fon_kullanici") or k.get("ihracci") or "").strip()
    out["firma"] = (adlar or {}).get(EG.firma_anahtari(ad), ad)
    out["kesim"] = EG.kesim(k)
    out.update(EG.fark_alanlari(k, egri))
    return out


def sorun_paketi(defter):
    """Ödeme sorunu kayıtları → sayfa listesi (en yeni olay başta). Kıymetin türü / firması ihraç kaydından tamamlanır."""
    out = []
    for isin, k in (defter.get("sorun") or {}).items():
        if not k.get("olaylar"):
            continue
        ihrac = defter.get("kiymetler", {}).get(isin) or defter.get("itfa", {}).get(isin) or {}
        out.append({"isin": isin, "ihracci": k.get("ihracci") or ihrac.get("ihracci"), "firma": k.get("firma") or ihrac.get("fon_kullanici") or "",
                    "tur": ihrac.get("tur") or k.get("tur"), "vade": k.get("vade") or ihrac.get("vade"), "para": k.get("para") or "TRY",
                    "nominal": ihrac.get("tutar") or k.get("nominal"), "durum": k["durum"], "acik": k["acik"],
                    "acik_tutar": sum(r["tutar"] or 0 for r in k["acik"]), "ilk": k["olaylar"][0]["tarih"], "son_olay": k["olaylar"][-1]["tarih"],
                    "son_bildirim": k.get("son"), "son_tarih": k.get("son_tarih"), "olaylar": k["olaylar"]})
    return sorted(out, key=lambda x: (x["son_olay"] or "", x["isin"]), reverse=True)


def paket_kur(defter, bugun):
    """Vadesi gelenleri 'itfa' bölümüne taşır; site paketini döndürür."""
    acik, itfa = {}, dict(defter.get("itfa", {}))
    for isin, k in defter.get("kiymetler", {}).items():
        if k["vade"] <= bugun:                    # itfa günü geldi: listeden düşer
            itfa[isin] = k
        else:
            acik[isin] = k
    defter["kiymetler"], defter["itfa"] = acik, itfa           # itfa olanlar silinmez: sayfanın "İtfa olanlar" sekmesi ve ihraççı geçmişi (kullanıcı isteği)
    egri, adlar = EG.egri_yukle(), firma_adlari(list(acik.values()) + list(itfa.values()))
    L = sorted((yayin_kaydi(k, egri, adlar) for k in acik.values()), key=lambda k: (k["bildirim_tarihi"] or "", k["bildirim"] or 0), reverse=True)
    try_toplam = sum(k["tutar"] or 0 for k in L if k["para"] == "TRY")
    hafta = (dt.date.fromisoformat(bugun) - dt.timedelta(days=7)).isoformat()
    yeni = [k for k in L if (k["bildirim_tarihi"] or "") > hafta]
    ay30 = (dt.date.fromisoformat(bugun) + dt.timedelta(days=30)).isoformat()
    yakin = [k for k in L if k["vade"] <= ay30]
    mlr = lambda v: f"{v / 1e9:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")      # 1234.5 → "1.234,5"
    ozet = (f"Vadesi gelmemiş <b>{len(L)}</b> özel sektör tahvili, bonosu ve kira sertifikası, <b>{len({k['firma'] for k in L})}</b> ihraççı; "
            f"TL cinsi toplam nominal <b>{mlr(try_toplam)} milyar TL</b>. Son 7 günde <b>{len(yeni)}</b> yeni ihraç"
            + (f" ({mlr(sum(k['tutar'] or 0 for k in yeni if k['para'] == 'TRY'))} milyar TL)" if yeni else "")
            + f"; önümüzdeki 30 günde <b>{len(yakin)}</b> kıymet itfa oluyor.")
    return {"updated": simdi().strftime("%d.%m.%Y %H:%M"), "bas": defter.get("bas"), "son_gun": defter.get("son_gun"), "ozet_html": ozet,
            "egri_gun": max(egri) if egri else None,
            "egri_son": [[g, y] for g, y in egri[max(egri)]] if egri else [],      # son günün Hazine eğrisi (kalan gün, yıllık bileşik %): sayfadaki "Kurum eğrileri" grafiği
            "sorun": sorun_paketi(defter), "kiymetler": L, "itfa": sorted((yayin_kaydi(k, egri, adlar) for k in itfa.values()), key=lambda k: (k["vade"], k["bildirim"] or 0), reverse=True)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bas", help="taramanın başlayacağı gün (YYYY-AA-GG); verilmezse son taranan günden")
    ap.add_argument("--son", help="taramanın biteceği gün; verilmezse bugün")
    ap.add_argument("--hizli", action="store_true", help="geçmiş taraması: özeti açıkça kupon/itfa/onay olan bildirimlerin ayrıntısı okunmaz")
    ap.add_argument("--paket", action="store_true", help="ağa çıkma; yalnız paketi yeniden kur")
    ap.add_argument("--yeniden-bak", dest="yeniden_bak", action="store_true", help="alınmayan bildirimleri yeniden dene (--paket ile)")
    ap.add_argument("--bildirimler", help="JSON dosyası (bildirim numaraları): yalnız ödeme sorunu izlemesine işlenir (geçmişi doldurmak için)")
    ap.add_argument("--yokla", action="store_true", help="yalnız erişimi dene: bugünün bildirim listesini say, hiçbir şey yazma")
    a = ap.parse_args()
    bugun = simdi().date().isoformat()
    if a.yokla:
        print(f"  KAP erişimi tamam: bugün {len(liste(bugun, bugun))} ilgili bildirim")
        return 0
    defter = oku(DEFTER, {"kiymetler": {}, "itfa": {}, "gorulen": [], "son_gun": None, "bas": None, "alinmayan": []})
    if not a.paket:
        son = a.son or bugun
        bas = a.bas or defter.get("son_gun") or (simdi().date() - dt.timedelta(days=3)).isoformat()   # son taranan gün yeniden okunur (gün içinde eklenenler)
        gorulen = set(defter.get("gorulen", []))
        g = dt.date.fromisoformat(bas)
        bit = dt.date.fromisoformat(son)
        yeni = 0
        while g <= bit:
            u = min(g + dt.timedelta(days=PENCERE - 1), bit)
            L = liste(g.isoformat(), u.isoformat())
            eklenen, alinmayan = {}, []
            for x in sorted(L, key=lambda x: x["disclosureIndex"]):
                no = x["disclosureIndex"]
                oz = x.get("summary") or ""
                if no in gorulen or (a.hizli and ATLA.search(oz) and not SORUN_OZET.search(oz)):
                    continue
                det = istek(f"notification/attachment-detail/{no}")
                try:
                    sorun_isle(defter, sorun_coz(det))             # ödenmeyen kupon / anapara izlemesi (her bildirimde)
                except Exception as e:
                    print(f"    ~ {no}: ödeme durumu okunamadı ({type(e).__name__})")
                k, neden = coz(det)
                if k is None:
                    if neden.startswith("ISIN"):
                        alinmayan.append({"bildirim": no, "ihracci": x.get("kapTitle"), "neden": neden, "tarih": (x.get("publishDate") or "")[:10]})
                    gorulen.add(no)
                    continue
                sorun = denetle(k)
                if sorun:
                    alinmayan.append({"bildirim": no, "ihracci": k["ihracci"], "neden": "; ".join(sorun), "tarih": (x.get("publishDate") or "")[:10]})
                else:
                    eklenen[k["isin"]] = k
                gorulen.add(no)
            # pencere eksiksiz okundu: deftere işle ve yaz (uzun geçmiş taraması yarıda kesilirse kaldığı yerden sürer)
            for isin, k in eklenen.items():
                if isin not in defter["kiymetler"] and isin not in defter.get("itfa", {}):
                    yeni += 1
                onceki = defter["kiymetler"].get(isin) or defter.get("itfa", {}).get(isin) or {}
                # eklendi: kaydın deftere girdiği akşam — sabah bülteni "dünkü ihraçlar"ı buna göre seçer (gece yarısından sonra
                # biten koşu önceki akşama yazılır; geçmiş taramasında bildirim günü)
                aksam = (simdi() - dt.timedelta(hours=6)).date().isoformat()
                k["eklendi"] = onceki.get("eklendi") or (aksam if (k["bildirim_tarihi"] or "") >= (dt.date.fromisoformat(aksam) - dt.timedelta(days=4)).isoformat() else k["bildirim_tarihi"])
                defter["kiymetler"][isin] = k               # aynı ISIN'e ikinci bildirim (düzeltme / ek satış): sonuncusu geçerli
            defter["alinmayan"] = (defter.get("alinmayan", []) + alinmayan)[-3000:]
            defter["son_gun"] = u.isoformat()
            defter["bas"] = min(defter.get("bas") or bas, bas)
            defter["gorulen"] = sorted(gorulen)[-6000:]
            paket_kur(defter, bugun)
            yaz(DEFTER, defter)
            print(f"  {g:%d.%m.%Y}–{u:%d.%m.%Y}: {len(L)} bildirim · {len(eklenen)} ihraç · alınmayan {len(alinmayan)}", flush=True)
            g = u + dt.timedelta(days=1)
        print(f"  tarama bitti: {yeni} yeni kıymet")
    if a.bildirimler:
        nolar = sorted(json.loads(Path(a.bildirimler).read_text()))
        islenen = set(defter.get("sorun_gorulen", []))
        for i, no in enumerate(n for n in nolar if n not in islenen):
            try:
                sorun_isle(defter, sorun_coz(istek(f"notification/attachment-detail/{no}")))
            except Exception as e:
                print(f"    ~ {no}: okunamadı ({type(e).__name__}: {str(e)[:80]})", flush=True)
                continue
            islenen.add(no)
            if i % 20 == 19:
                defter["sorun_gorulen"] = sorted(islenen)
                yaz(DEFTER, defter)
                print(f"  {i + 1} bildirim işlendi · {len(defter.get('sorun', {}))} kıymet", flush=True)
            time.sleep(BEKLE)
        defter["sorun_gorulen"] = sorted(islenen)
        print(f"  ödeme sorunu izlemesi: {len(defter.get('sorun', {}))} kıymet")
    if a.yeniden_bak:                 # daha önce alınmayan bildirimleri (okuyucu düzeltildikten sonra) yeniden dene
        kalan = []
        for x in defter.get("alinmayan", []):
            k, neden = coz(istek(f"notification/attachment-detail/{x['bildirim']}"))
            if k is not None and not denetle(k):
                hedef = "itfa" if k["vade"] <= bugun else "kiymetler"
                defter.setdefault(hedef, {}).setdefault(k["isin"], k)
            else:
                kalan.append(x)
        print(f"  yeniden bakıldı: {len(defter.get('alinmayan', [])) - len(kalan)} kayıt kurtarıldı, {len(kalan)} hâlâ alınmıyor")
        defter["alinmayan"] = kalan
    paket = paket_kur(defter, bugun)
    if defter != oku(DEFTER, None):
        yaz(DEFTER, defter)
    eski = oku(PAKET, {})
    if {k: v for k, v in eski.items() if k != "updated"} != {k: v for k, v in paket.items() if k != "updated"}:      # yalnız saat damgası değişecekse dosyaya dokunma
        yaz(PAKET, paket, sik=True)
    print(f"  paket: {len(paket['kiymetler'])} açık kıymet · itfa olan {len(paket['itfa'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
