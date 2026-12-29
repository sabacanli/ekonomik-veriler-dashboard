#!/usr/bin/env python3
"""Hazine getiri eğrisi ve özel sektör ihraçlarının eğriye farkı (kullanıcı isteği, 29.12.2026).

Soru: "Aynı kurum daha önce kaç maliyetten çıkıyordu, şimdi kaçtan çıkıyor; benzer kurumlar kaçtan çıkıyor?" İskontolu, tek kuponlu,
3 ya da 6 ayda bir kuponlu kâğıtların açıklanan oranları doğrudan karşılaştırılamaz. Çözüm üç adım:
  1) her ihraç yıllık bileşik getiriye çevrilir (bilesik),
  2) ihraç günündeki Hazine eğrisinden aynı vadenin bileşik getirisi okunur (hazine),
  3) ikisi de aynı vadede tek ödemeli basit faize çevrilir (basit, hazine_basit),
  4) fark = ihracın basit karşılığı − Hazine'nin basit karşılığı (yüzde puan).
Fark basit faizle gösterilir (kullanıcı kararı, 29.12.2026): aynı basit fark kısa vadede bileşikte büyük görünür, bu da farklı
vadeli ihraçların karşılaştırmasını bozar. Bir yıldan uzun vadede basit karşılık yıllık bileşiğin kendisidir (yılda bir ödeme).
Değişken faizliler (TLREF + ek getiri) bu hesaba girmez; onlarda ek getirinin kendisi izlenir.

Eğrinin kaynağı: TCMB'nin her gün yayımladığı "Devlet İç Borçlanma Senetlerinin Gösterge Niteliğindeki Değerleri" (EVDS veri
grubu bie_pydibs; seri kodu TP.<ISIN>; 100 TL nominalin işlemiş faiz dahil değeri, hafta sonları dahil her gün). TL cinsi sabit
kuponlu ve kuponsuz senetlerin değerinden bileşik getiri çözülür; kupon tarihleri itfadan geriye 182 gün aralıkla sayılır
(hesap-tahvil.html ile aynı kural). Tek günlük sıçramalar (gösterge değerde nadiren görülür, ör. 26.03.2024) her kıymetin
kendi getirisinde ±2 günlük ortanca ile ayıklanır. Vadesine 14 günden az kalan kıymet eğriye girmez.

  ost/hazine_egri.json    ham gösterge değerler (kıymet tanımı + günlük değer); itfa olan kıymet silinmez
  python3 ost/egri.py            yaşayan kıymetlerin son günlerini çek (EVDS_API_KEY gerekir); ya hep ya hiç
  python3 ost/egri.py --kuru     çek, denetle, yazma
  python3 ost/egri.py --bastan   bütün geçmişi yeniden çek (kıymet listesi hazine ihale dosyasından; pandas gerekir)

Kıymet listesi site/data/tahvil.json'dan (site_export.build_tahvil: vadesi gelmemiş sabit kuponlu ve kuponsuz DİBS) tamamlanır.
Bu modülün hesap işlevlerini ost_cek.py (paket) ve haber_topla.py (bülten) kullanır; onlar ağa çıkmaz.
"""
import datetime as dt
import json
import os
import re
import statistics
import sys
import time
from pathlib import Path

DIZIN = Path(__file__).resolve().parent
KOK = DIZIN.parent
EGRI = DIZIN / "hazine_egri.json"
TAHVIL = KOK / "site" / "data" / "tahvil.json"
EVDS = "https://evds3.tcmb.gov.tr/igmevdsms-dis/series={}&startDate={}&endDate={}&type=json"
KEY = os.environ.get("EVDS_API_KEY")
TR = dt.timezone(dt.timedelta(hours=3))
BAS = dt.date(2024, 1, 1)             # ihraç defteri 2024 başından beri
KUPON_GUN = 182                       # DİBS kuponları sabit gün aralığıyla ödenir
EN_AZ_KALAN = 14                      # vadesine bundan az kalan kıymet eğriye girmez (getirisi oynak)
ORTANCA = 2                           # ± gün: tek günlük sıçramayı ayıklayan pencere
GERIYE = 7                            # ihraç gününde eğri yoksa en çok bu kadar gün geriye bakılır
KISA_PAY = 15                         # ihraç vadesi en kısa Hazine noktasından bu kadar gün kısaysa "kısa" işareti
TAZE = 6                              # yaşayan kıymetin son değeri en çok bu kadar gün eski olabilir
GERI_CEK = 14                         # her koşuda son bu kadar gün yeniden çekilir (düzeltmeler)
D = dt.date.fromisoformat


def bugun_tarih():
    return dt.datetime.now(TR).date()


# ───────────────────────── hesap: Hazine eğrisi ─────────────────────────
def nakit_akisi(k):
    """Kıymet tanımı → [(tarih, tutar)] (100 nominal). Kupon dönemsel orandır; tarihler itfadan geriye 182 gün."""
    itfa = D(k["itfa"])
    if k["tur"] == "kuponsuz" or not k.get("kupon"):
        return [(itfa, 100.0)]
    L, t = [(itfa, 100.0 + k["kupon"])], itfa
    for _ in range(80):
        t = t - dt.timedelta(days=KUPON_GUN)
        L.append((t, k["kupon"]))
    return L


def getiri_coz(akis, gun, fiyat):
    """Kirli fiyattan yıllık bileşik getiri (%): fiyat = Σ nakit / (1 + y)^(gün/365). Çözülemezse None."""
    cf = [((t - gun).days, a) for t, a in akis if t > gun]
    if not cf or not fiyat or fiyat <= 0:
        return None
    f = lambda y: sum(a / (1 + y) ** (g / 365) for g, a in cf) - fiyat
    alt, ust = -0.5, 5.0
    if f(alt) < 0 or f(ust) > 0:
        return None
    for _ in range(50):
        orta = (alt + ust) / 2
        if f(orta) > 0:
            alt = orta
        else:
            ust = orta
    return orta * 100


def egri_kur(veri):
    """Ham dosya → {gün (ISO): [(kalan gün, bileşik getiri %)], kalan güne göre sıralı}. Her kıymetin getirisi ±ORTANCA günlük
    ortancayla yumuşatılır (pencerede en az bir değer yeter); vadesine EN_AZ_KALAN günden az kalan nokta alınmaz."""
    E = {}
    for isin, k in (veri.get("kiymet") or {}).items():
        F = (veri.get("fiyat") or {}).get(isin)
        if not F or not F.get("d"):
            continue
        akis, itfa, bas = nakit_akisi(k), D(k["itfa"]), D(F["bas"])
        y = [getiri_coz(akis, bas + dt.timedelta(days=i), p) if p is not None else None for i, p in enumerate(F["d"])]
        for i in range(len(y)):
            g = bas + dt.timedelta(days=i)
            kalan = (itfa - g).days
            if kalan < EN_AZ_KALAN or y[i] is None:
                continue
            pencere = [v for v in y[max(0, i - ORTANCA):i + ORTANCA + 1] if v is not None]
            E.setdefault(g.isoformat(), []).append((kalan, round(statistics.median(pencere), 3)))
    for g in E:
        E[g].sort()
    return E


def hazine_getirisi(egri, gun, vade_gun):
    """İhraç günü (ISO) ve vade (gün) → (bileşik getiri %, not, eğri günü). Eğri o gün yoksa en çok GERIYE gün öncesine bakılır
    ("geçici": valörü henüz gelmemiş ihraç son eğriyle hesaplanır, eğri gelince düzelir). Komşu iki kıymet arasında doğrusal;
    en kısa noktanın altında ve en uzun noktanın üstünde düz uzatılır ("kısa" / "uzun")."""
    g0 = D(gun)
    for geri in range(GERIYE + 1):
        g = (g0 - dt.timedelta(days=geri)).isoformat()
        P = egri.get(g)
        if P:
            break
    else:
        return None, None, None
    notu = "geçici" if geri else ""
    if vade_gun <= P[0][0]:
        return P[0][1], ("kısa" if vade_gun < P[0][0] - KISA_PAY else notu), g
    if vade_gun >= P[-1][0]:
        return P[-1][1], ("uzun" if vade_gun > P[-1][0] + 180 else notu), g
    for (a1, b1), (a2, b2) in zip(P, P[1:]):
        if a1 <= vade_gun <= a2:
            return (b1 if a2 == a1 else b1 + (b2 - b1) * (vade_gun - a1) / (a2 - a1)), notu, g
    return None, None, None


# ───────────────────────── hesap: ihracın bileşik getirisi ─────────────────────────
DONEM = {"3 Ayda Bir": 91.25, "6 Ayda Bir": 182.5, "Aylık": 30.4, "Yılda Bir": 365.0}
FARK_DISI = ("Yapılandırılmış", "Sermaye Benzeri", "Paya Dönüştürülebilir")      # oranı düz borçlanma maliyeti olmayan türler


def faiz_sinifi(k):
    f = (k.get("faiz_turu") or "").lower()
    if "değişken" in f or k.get("referans"):
        return "Değişken"
    return "İskontolu" if "skonto" in f else "Sabit" if "sabit" in f else "Diğer"


def bilesik(k):
    """İhraç kaydı → yıllık bileşik getiri (%), hesaplanamıyorsa None.
      iskontolu      : (1 / fiyat)^(365 / gün) − 1
      tek kuponlu    : (1 + oran × gün/365)^(365 / gün) − 1                      (oran: ilan edilen yıllık basit)
      çok kuponlu    : (1 + oran × dönem/365)^(365 / dönem) − 1, dönem = gün / kupon sayısı   (itibari değerden satış)
    Değişken faizliler, TL dışı ihraçlar, itibari değerden farklı fiyatla satılan kuponlular ve düz borçlanma olmayan türler girmez."""
    gun, oran, fiyat = k.get("gun"), k.get("oran"), k.get("fiyat")
    if (k.get("para") or "TRY") != "TRY" or not gun or not (5 <= gun <= 3700) or any(t in (k.get("tur") or "") for t in FARK_DISI):
        return None
    sinif = faiz_sinifi(k)
    if sinif == "İskontolu":
        if not fiyat or not (0.3 <= fiyat < 1):
            return None
        y = (1 / fiyat) ** (365 / gun) - 1
    elif sinif == "Sabit":
        if oran is None or not (0 < oran < 200) or (fiyat is not None and abs(fiyat - 1) > 1e-6):
            return None
        n = k.get("kupon_sayisi") or 1
        donem = gun if (n <= 1 or k.get("kupon_sikligi") == "Tek Kupon") else gun / n
        y = (1 + oran / 100 * donem / 365) ** (365 / donem) - 1
    else:
        return None
    return y * 100 if -0.5 < y < 5 else None


def basit_karsilik(y, gun):
    """Yıllık bileşik getiri (%) → aynı vadede tek ödemeli yıllık basit faiz (%): ((1 + y)^(gün/365) − 1) × 365/gün.
    Bir yıldan uzun vadede yıllık bileşiğin kendisi (yılda bir ödemeli kâğıdın basit oranı)."""
    if gun >= 365:
        return y
    return ((1 + y / 100) ** (gun / 365) - 1) * 365 / gun * 100


def fark_alanlari(k, egri):
    """İhraç kaydı → {"bilesik", "hazine", "basit", "hazine_basit", "fark"[, "fark_not"]} ya da {} (hesaplanamıyorsa).
    bilesik / hazine: yıllık bileşik; basit / hazine_basit: aynı vadede basit karşılıkları; fark = basit − hazine_basit.
    İhraç günü: valör (baslangic)."""
    y = bilesik(k)
    gun = k.get("baslangic") or k.get("bildirim_tarihi")
    if y is None or not gun or not egri:
        return {}
    try:
        h, notu, _ = hazine_getirisi(egri, gun, k["gun"])
    except ValueError:
        return {}
    if h is None:
        return {}
    b, hb = basit_karsilik(y, k["gun"]), basit_karsilik(h, k["gun"])
    out = {"bilesik": round(y, 2), "hazine": round(h, 2), "basit": round(b, 2), "hazine_basit": round(hb, 2), "fark": round(b - hb, 2)}
    if notu:
        out["fark_not"] = notu
    return out


# ───────────────────────── kurum adı ve kesim ─────────────────────────
_KATLA = str.maketrans("İIŞĞÜÖÇÂÎÛ", "IISGUOCAIU")


def firma_anahtari(ad):
    """Aynı kurumun farklı yazımlarını ("ANONİM ŞİRKETİ" / "A.Ş.", büyük-küçük harf, MAMÜLLERİ / MAMULLERİ) birleştiren anahtar."""
    s = (ad or "").replace("i", "İ").replace("ı", "I").upper().translate(_KATLA)
    s = re.sub(r"ANONIM SIRKETI|ANONIM ORTAKLIGI", "AS", s)
    s = re.sub(r"\bA\.?\s?S\.?(?=\s|$)|\bA\.?\s?O\.?(?=\s|$)|\bT\.?\s?A\.?\s?S\.?(?=\s|$)", "AS", s)
    return re.sub(r"[^A-Z0-9]+", " ", s).strip()


def kesim(k):
    """Kurumun türü (benzer kurum karşılaştırması). Kira sertifikalarında kurum, fon kullanıcısıdır."""
    a = firma_anahtari(k.get("fon_kullanici") or k.get("ihracci"))
    if "Varlığa Dayalı" in (k.get("tur") or "") or "Varlık Teminatlı" in (k.get("tur") or ""):
        return "Varlığa dayalı (VDMK)"
    if "KATILIM BANK" in a:
        return "Katılım bankaları"
    if re.search(r"\bBANK|BANKASI|BANKA\b", a):
        return "Bankalar"
    if "FAKTORING" in a or "FACTORING" in a:
        return "Faktoring"
    if re.search(r"FINANSAL KIRALAMA|LEASING|FILO|ARAC KIRALAMA|OTO KIRALAMA|OPERASYONEL KIRALAMA|BORLEASE", a):
        return "Finansal kiralama ve filo"
    if "VARLIK YONETIM" in a:
        return "Varlık yönetim"
    if re.search(r"FINANSMAN|TUKETICI FINANS", a) and "MENKUL" not in a:
        return "Finansman şirketleri"
    if re.search(r"MENKUL DEGERLER|MENKUL KIYMETLER", a):
        return "Aracı kurumlar"
    return "Reel sektör ve diğer"


# ───────────────────────── dosya ─────────────────────────
def oku(yol=None):
    try:
        return json.loads((yol or EGRI).read_text(encoding="utf-8"))
    except Exception:
        return None


def yaz(veri, yol=None):
    """Her kıymet bir satır (git farkı okunur kalsın)."""
    K, F = veri["kiymet"], veri["fiyat"]
    sira = sorted(K, key=lambda i: (K[i]["itfa"], i))
    j = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    s = ('{"guncelleme":' + j(veri["guncelleme"]) + ',"kaynak":' + j(veri["kaynak"]) + ',\n"kiymet":{\n'
         + ",\n".join(j(i) + ":" + j(K[i]) for i in sira) + '\n},\n"fiyat":{\n'
         + ",\n".join(j(i) + ":" + j(F[i]) for i in sira if i in F) + "\n}}\n")
    (yol or EGRI).write_text(s, encoding="utf-8")


def son_gun(veri):
    """Dosyadaki en yeni gözlem günü (date) ya da None."""
    son = None
    for F in (veri or {}).get("fiyat", {}).values():
        d = F["d"]
        n = len(d)
        while n and d[n - 1] is None:
            n -= 1
        if n:
            g = D(F["bas"]) + dt.timedelta(days=n - 1)
            son = g if son is None or g > son else son
    return son


_ONBELLEK = {}


def egri_yukle(yol=None):
    """Depodaki ham dosyadan eğri (yoksa / bozuksa boş sözlük). Aynı dosya değişmedikçe bir kez kurulur."""
    yol = yol or EGRI
    try:
        damga = (str(yol), yol.stat().st_mtime_ns)
    except OSError:
        return {}
    if damga not in _ONBELLEK:
        _ONBELLEK.clear()
        try:
            _ONBELLEK[damga] = egri_kur(json.loads(yol.read_text(encoding="utf-8")))
        except Exception:
            _ONBELLEK[damga] = {}
    return _ONBELLEK[damga]


# ───────────────────────── çekim ─────────────────────────
def evds(kodlar, bas, son, deneme=4):
    """Birkaç seriyi tek istekte çeker → {kod: [(date, değer)]}. Yanıt bozuksa ValueError."""
    import requests
    url = EVDS.format("-".join(kodlar), bas.strftime("%d-%m-%Y"), son.strftime("%d-%m-%Y"))
    hata = None
    for i in range(deneme):
        try:
            r = requests.get(url, headers={"key": KEY}, timeout=60)
            if r.status_code == 200 and r.content[:1] == b"{":
                out = {k: [] for k in kodlar}
                for x in r.json().get("items") or []:
                    try:
                        g = dt.datetime.strptime(x["Tarih"], "%d-%m-%Y").date()
                    except (KeyError, ValueError):
                        continue
                    for k in kodlar:
                        v = x.get(k.replace(".", "_"))
                        if v not in (None, ""):
                            out[k].append((g, float(v)))
                return out
            hata = f"HTTP {r.status_code}"
        except Exception as e:      # noqa: BLE001
            hata = type(e).__name__
        time.sleep(2 * (i + 1))
    raise ValueError(f"EVDS yanıt vermedi ({hata})")


def tanim_listesi(veri, tahvil_yolu=None):
    """Dosyadaki kıymet tanımları + tahvil.json'daki vadesi gelmemiş sabit kuponlu / kuponsuz DİBS (yeni ihraçlar)."""
    K = {i: dict(k) for i, k in (veri or {}).get("kiymet", {}).items()}
    try:
        T = json.loads((tahvil_yolu or TAHVIL).read_text(encoding="utf-8")).get("kiymetler") or []
    except Exception:
        T = []
    for x in T:
        isin = (x.get("isin") or "").strip("* ")
        if not re.fullmatch(r"TR[TB]\d{6}T\d{2}", isin) or x.get("tur") not in ("kuponlu", "kuponsuz") or not x.get("itfa"):
            continue
        yeni = {"tur": x["tur"], "itfa": x["itfa"], "kupon": float(x.get("kupon") or 0) if x["tur"] == "kuponlu" else 0.0, "ihrac": x.get("ihrac")}
        if isin in K:
            K[isin].setdefault("ihrac", yeni["ihrac"])
        else:
            K[isin] = yeni
    return K


def birlestir(F, gozlem):
    """Kıymetin saklı dizisine yeni gözlemleri işler (aynı gün: yenisi geçerli). → {"bas", "d"}"""
    if not gozlem:
        return F
    m = {}
    if F and F.get("d"):
        b = D(F["bas"])
        m = {b + dt.timedelta(days=i): v for i, v in enumerate(F["d"]) if v is not None}
    m.update(dict(gozlem))
    ilk, son = min(m), max(m)
    return {"bas": ilk.isoformat(), "d": [m.get(ilk + dt.timedelta(days=i)) for i in range((son - ilk).days + 1)]}


def denetle(K, F, bugun):
    """Yazmadan önce: yaşayan her kıymetin taze değeri var mı, değerler akla yatkın mı, eğri kuruluyor mu? → sorun listesi."""
    s = []
    for isin, k in K.items():
        f = F.get(isin)
        yeni_ihrac = k.get("ihrac") and D(k["ihrac"]) > bugun - dt.timedelta(days=10)
        if not f or not f.get("d"):
            if D(k["itfa"]) > bugun and not yeni_ihrac:
                s.append(f"{isin}: hiç değer yok")
            continue
        d = [v for v in f["d"] if v is not None]
        if any(not (5 < v < 400) for v in d):
            s.append(f"{isin}: akıl dışı değer")
        son = D(f["bas"]) + dt.timedelta(days=len(f["d"]) - 1)
        if son > bugun + dt.timedelta(days=1):
            s.append(f"{isin}: ileri tarihli değer ({son})")
        if D(k["itfa"]) > bugun + dt.timedelta(days=1) and son < bugun - dt.timedelta(days=TAZE) and not yeni_ihrac:
            s.append(f"{isin}: son değer bayat ({son})")
    E = egri_kur({"kiymet": K, "fiyat": F})
    son_egri = max(E) if E else None
    if not son_egri or len(E[son_egri]) < 8:
        s.append(f"son günün eğrisinde yeterli nokta yok ({len(E.get(son_egri, [])) if son_egri else 0})")
    elif any(not (5 < y < 150) for _, y in E[son_egri]):
        s.append("son günün eğrisinde akıl dışı getiri")
    return s


def bastan_tanimlar():
    """Hazine ihale dosyasından 2024 başından beri yaşamış bütün sabit kuponlu / kuponsuz TL senetler (yalnız --bastan)."""
    import contextlib
    import io
    import numpy as np
    import pandas as pd
    sys.path.insert(0, str(KOK))
    with contextlib.redirect_stdout(io.StringIO()):
        import site_export as s
    _, df = s._hazine_yukle()
    G = "Genel Bilgiler / "
    df = df.copy()
    df["_itfa"], df["_valor"] = s._hazine_tarih(df[G + "İtfa Tarihi"]), s._hazine_tarih(df[G + "Valör Tarihi"])
    tur = df[G + "Senet Türü"].astype(str)
    df["_tur"] = np.where(tur.str.contains("Sabit Faizli Kuponlu"), "kuponlu", np.where(tur.str.contains("Kuponsuz"), "kuponsuz", ""))
    d = df[(df["_tur"] != "") & (df["_itfa"] >= pd.Timestamp(BAS))]
    K = {}
    for isin, g in d.groupby(G + "ISIN Kodu"):
        L = g.sort_values("_valor").iloc[0]
        kupon = pd.to_numeric(L[G + "Kupon Oranı (%)"], errors="coerce")
        K[isin.strip("* ")] = {"tur": L["_tur"], "itfa": str(L["_itfa"].date()), "kupon": 0.0 if pd.isna(kupon) or L["_tur"] == "kuponsuz" else float(kupon),
                               "ihrac": None if pd.isna(L["_valor"]) else str(L["_valor"].date())}
    return K


def main():
    kuru, bastan = "--kuru" in sys.argv, "--bastan" in sys.argv
    if not KEY:
        print("  ✗ EVDS_API_KEY yok — Hazine eğrisi çekilmedi.")
        return 1
    bugun = bugun_tarih()
    eski = oku()
    if eski is None and not bastan:
        print("  ✗ ost/hazine_egri.json yok ya da okunamıyor — ilk kurulum için: python3 ost/egri.py --bastan")
        return 1
    K = tanim_listesi(None if bastan else eski)
    if bastan:
        for i, k in bastan_tanimlar().items():
            K.setdefault(i, k)
    F = {} if bastan else {i: dict(f) for i, f in eski["fiyat"].items()}
    onceki_son = None if bastan else son_gun(eski)
    hedef = [i for i, k in K.items() if bastan or D(k["itfa"]) >= (onceki_son or BAS) - dt.timedelta(days=GERI_CEK)]
    try:
        for n in range(0, len(hedef), 6):
            grup = hedef[n:n + 6]
            araliklar = []
            if bastan:
                y = BAS.year
                while y <= bugun.year:
                    araliklar.append((max(BAS, dt.date(y, 1, 1)), min(bugun, dt.date(y, 12, 31))))
                    y += 1
            else:
                araliklar.append(((onceki_son or BAS) - dt.timedelta(days=GERI_CEK), bugun))
            for bas, son in araliklar:
                try:
                    R = evds(["TP." + i for i in grup], bas, son)
                except ValueError:
                    R = {}
                    for i in grup:             # toplu istek düştüyse tek tek: yeni ihraç edilmiş kıymetin serisi henüz açılmamış olabilir
                        try:
                            R.update(evds(["TP." + i], bas, son, deneme=2))
                        except ValueError:
                            yeni_ihrac = K[i].get("ihrac") and D(K[i]["ihrac"]) > bugun - dt.timedelta(days=10)
                            if not yeni_ihrac:
                                raise
                            print(f"  ~ {i}: seri henüz yok (yeni ihraç)")
                for i in grup:
                    F[i] = birlestir(F.get(i), R.get("TP." + i) or [])
                time.sleep(0.4)
    except ValueError as e:
        print(f"  ✗ Hazine eğrisi çekilemedi: {e} — dosyaya dokunulmadı.")
        return 1
    F = {i: f for i, f in F.items() if f}
    sorun = denetle(K, F, bugun)
    yeni = {"guncelleme": dt.datetime.now(TR).strftime("%d.%m.%Y %H:%M"),
            "kaynak": "TCMB EVDS — Devlet İç Borçlanma Senetlerinin Gösterge Niteliğindeki Değerleri (bie_pydibs)", "kiymet": K, "fiyat": F}
    yeni_son = son_gun(yeni)
    if onceki_son and (yeni_son is None or yeni_son < onceki_son):
        sorun.append(f"veri geriye gidiyor ({onceki_son} → {yeni_son})")
    if eski and not bastan:
        for i, f in eski["fiyat"].items():
            if i not in F or sum(v is not None for v in F[i]["d"]) < sum(v is not None for v in f["d"]):
                sorun.append(f"{i}: gözlem sayısı azaldı")
    if sorun:
        print("  ✗ Hazine eğrisi denetimden geçmedi — dosyaya dokunulmadı:")
        for x in sorun[:12]:
            print("     ·", x)
        return 1
    E = egri_kur(yeni)
    g = max(E)
    nokta = lambda gun: next((f"{y:.2f}".replace(".", ",") for a, y in E[g] if a >= gun), "—")
    print(f"  ✓ Hazine eğrisi: {len(K)} kıymet · son gün {D(g):%d.%m.%Y} · {len(E[g])} nokta · 3 ay %{nokta(91)} · 1 yıl %{nokta(365)} · 2 yıl %{nokta(730)}")
    if kuru:
        print("  (kuru koşu — yazılmadı)")
        return 0
    if eski and not bastan and eski["kiymet"] == K and eski["fiyat"] == F:
        print("  yeni değer yok — dosyaya dokunulmadı")
        return 0
    yaz(yeni)
    return 0


if __name__ == "__main__":
    sys.exit(main())
