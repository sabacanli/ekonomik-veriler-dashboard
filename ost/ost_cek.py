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
def yayin_kaydi(k):
    """Sayfaya giden kayıt. Bazı ihraççılar ek getiriyi yüzde yerine baz puan yazar (KAP'ta "325" = %3,25; "100" = %1,00):
    30'un üstündeki ek getiri baz puan sayılıp 100'e bölünür ve "ek_bp" ile işaretlenir. Defterdeki ham değer değişmez."""
    if k.get("ek_getiri") is not None and k["ek_getiri"] >= 30:
        return {**k, "ek_getiri": round(k["ek_getiri"] / 100, 4), "ek_bp": True}
    return k


def paket_kur(defter, bugun):
    """Vadesi gelenleri 'itfa' bölümüne taşır; site paketini döndürür."""
    acik, itfa = {}, dict(defter.get("itfa", {}))
    for isin, k in defter.get("kiymetler", {}).items():
        if k["vade"] <= bugun:                    # itfa günü geldi: listeden düşer
            itfa[isin] = k
        else:
            acik[isin] = k
    defter["kiymetler"], defter["itfa"] = acik, itfa           # itfa olanlar silinmez: sayfanın "İtfa olanlar" sekmesi ve ihraççı geçmişi (kullanıcı isteği)
    L = sorted((yayin_kaydi(k) for k in acik.values()), key=lambda k: (k["bildirim_tarihi"] or "", k["bildirim"] or 0), reverse=True)
    try_toplam = sum(k["tutar"] or 0 for k in L if k["para"] == "TRY")
    hafta = (dt.date.fromisoformat(bugun) - dt.timedelta(days=7)).isoformat()
    yeni = [k for k in L if (k["bildirim_tarihi"] or "") > hafta]
    ay30 = (dt.date.fromisoformat(bugun) + dt.timedelta(days=30)).isoformat()
    yakin = [k for k in L if k["vade"] <= ay30]
    mlr = lambda v: f"{v / 1e9:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".")      # 1234.5 → "1.234,5"
    ozet = (f"Vadesi gelmemiş <b>{len(L)}</b> özel sektör tahvili, bonosu ve kira sertifikası, <b>{len({k.get('fon_kullanici') or k['ihracci'] for k in L})}</b> ihraççı; "
            f"TL cinsi toplam nominal <b>{mlr(try_toplam)} milyar TL</b>. Son 7 günde <b>{len(yeni)}</b> yeni ihraç"
            + (f" ({mlr(sum(k['tutar'] or 0 for k in yeni if k['para'] == 'TRY'))} milyar TL)" if yeni else "")
            + f"; önümüzdeki 30 günde <b>{len(yakin)}</b> kıymet itfa oluyor.")
    return {"updated": simdi().strftime("%d.%m.%Y %H:%M"), "bas": defter.get("bas"), "son_gun": defter.get("son_gun"), "ozet_html": ozet,
            "kiymetler": L, "itfa": sorted((yayin_kaydi(k) for k in itfa.values()), key=lambda k: (k["vade"], k["bildirim"] or 0), reverse=True)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bas", help="taramanın başlayacağı gün (YYYY-AA-GG); verilmezse son taranan günden")
    ap.add_argument("--son", help="taramanın biteceği gün; verilmezse bugün")
    ap.add_argument("--hizli", action="store_true", help="geçmiş taraması: özeti açıkça kupon/itfa/onay olan bildirimlerin ayrıntısı okunmaz")
    ap.add_argument("--paket", action="store_true", help="ağa çıkma; yalnız paketi yeniden kur")
    ap.add_argument("--yeniden-bak", dest="yeniden_bak", action="store_true", help="alınmayan bildirimleri yeniden dene (--paket ile)")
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
                if no in gorulen or (a.hizli and ATLA.search(x.get("summary") or "")):
                    continue
                k, neden = coz(istek(f"notification/attachment-detail/{no}"))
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
