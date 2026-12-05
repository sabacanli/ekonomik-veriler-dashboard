#!/usr/bin/env python3
"""nakit_fetch.py 'ya hep ya hiç' sınaması. Ağ kullanılmaz: depodaki ham HMB dosyası okunur,
sayfalar bellekte bozulur. Çıktılar geçici klasöre yazılır — depodaki dosyalara dokunulmaz."""
import contextlib, importlib.util, io, shutil, sys, tempfile, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
from _ortak import KOK, KAYIT      # noqa: E402
YOL = KOK / "hazine nakit" / "nakit_fetch.py"
spec = importlib.util.spec_from_file_location("nakit_fetch", YOL)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import pandas as pd      # noqa: E402
import requests          # noqa: E402

HAM = (KAYIT / "nakit_kaynak.xls").read_bytes()      # HMB kaynak dosyası (depoda izlenmez; 05.12.2026 kopyası)
_x = pd.ExcelFile(io.BytesIO(HAM), engine="xlrd")
SAYFA = {sn: pd.read_excel(_x, sheet_name=sn, header=None) for sn in _x.sheet_names}
sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


class SahteXls:
    def __init__(self, sayfalar):
        self.sayfalar = sayfalar
        self.sheet_names = list(sayfalar)


def kos(ad, boz=None, onceki="gercek", indir=None):
    """Sahte ağ + (bozulmuş) sayfalarla main() çalıştırır → (çıkış kodu, çıktı, yeni tablo ya da None, dosyalar değişti mi)"""
    print(f"\n■ {ad}")
    d = Path(tempfile.mkdtemp(prefix="nakit_"))
    if isinstance(onceki, str) and onceki == "gercek":
        shutil.copy(KOK / "hazine nakit" / "nakit.xlsx", d / "nakit.xlsx")
    elif onceki is not None:
        onceki.to_excel(d / "nakit.xlsx", sheet_name="Aylik", index=False)
    (d / "nakit_kaynak.xls").write_bytes(b"ONCEKI HAM DOSYA")
    once = {f.name: f.read_bytes() for f in d.iterdir()}
    sayfalar = {k: v.copy() for k, v in SAYFA.items()}
    if boz:
        sayfalar = boz(sayfalar) or sayfalar

    class Yanit:
        status_code, content = 200, HAM

        def raise_for_status(self):
            pass

    eski = (mod.SCRIPT_DIR, mod.discover_url, requests.get, pd.ExcelFile, pd.read_excel)
    mod.SCRIPT_DIR = d
    mod.discover_url = lambda: "https://ms.hmb.gov.tr/uploads/2026/11/Hazine-Nakit-Gerceklesmeleri-sinama.xls"
    requests.get = indir or (lambda *a, **k: Yanit())
    gercek_excel = pd.ExcelFile
    pd.ExcelFile = lambda kaynak, *a, **k: SahteXls(sayfalar) if isinstance(kaynak, io.BytesIO) else gercek_excel(kaynak, *a, **k)
    gercek_oku = pd.read_excel
    pd.read_excel = lambda kaynak, *a, **k: kaynak.sayfalar[k["sheet_name"]] if isinstance(kaynak, SahteXls) else gercek_oku(kaynak, *a, **k)
    tampon, kod = io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(tampon):
            try:
                mod.main()
            except Exception as e:      # __main__ bloğunun yaptığı
                print(f"HATA: {e}")
                kod = 1
    finally:
        mod.SCRIPT_DIR, mod.discover_url, requests.get, pd.ExcelFile, pd.read_excel = eski
    metin = tampon.getvalue()
    degisti = {f.name: f.read_bytes() for f in d.iterdir()} != once
    yeni = pd.read_excel(d / "nakit.xlsx", sheet_name="Aylik") if (d / "nakit.xlsx").exists() else None
    shutil.rmtree(d, ignore_errors=True)
    for s in metin.splitlines():
        if s.startswith("HATA") or "UYARI" in s:
            print("      " + s.strip()[:230])
    return kod, metin, yeni, degisti


def red(ad, boz, aranan, **kw):
    kod, metin, yeni, degisti = kos(ad, boz, **kw)
    sina(kod == 1 and not degisti, "çıkış 1, hiçbir dosya değişmedi", f"kod {kod}, değişti {degisti}")
    sina(aranan in metin, f"hata nedeni söyleniyor ('{aranan}')", metin[-250:])


def hucre(df, satir_etiketi, ay):
    """(satır, sütun) — normalize edilmiş satır etiketi ve ay başlığına göre"""
    i = next(i for i in range(len(df)) if mod.norm(df.iloc[i, 1]) == satir_etiketi)
    h = next(r for r in range(12) if any(mod.norm(v) == "Ocak" for v in df.iloc[r].tolist()))
    c = next(c for c in range(df.shape[1]) if mod.norm(df.iloc[h, c]) == ay)
    return i, c, h


# A) olağan koşu: 262 ay, delik yok
kod, metin, yeni, degisti = kos("A  olağan koşu (gerçek ham dosya)")
sina(kod == 0 and yeni is not None, "çıkış 0, dosya yazıldı", metin[-200:])
t = pd.to_datetime(yeni["tarih"])
tam = pd.date_range(t.min(), t.max(), freq="MS")
sina(len(yeni) == len(tam) == 262, "262 ay, kesintisiz (2005-01 → 2026-10)", f"{len(yeni)} / {len(tam)}")
sina(all(pd.Timestamp(a) in set(t) for a in ("2022-01-01", "2023-01-01", "2023-02-01", "2023-05-01", "2024-08-01")), "dipnotlu aylar (Ocak 2022/2023, Şubat/Mayıs 2023, Ağustos 2024) geldi")
eski = pd.read_excel(KOK / "hazine nakit" / "nakit.xlsx", sheet_name="Aylik")
ortak = yeni.merge(eski, on="tarih", suffixes=("", "_e"))
sayisal = [c for c in eski.columns if c not in ("tarih",)]
fark = max(float((ortak[c].fillna(-9e9) - ortak[c + "_e"].fillna(-9e9)).abs().max()) for c in sayisal)
sina(len(ortak) == len(eski) and fark == 0, "önceden yayımlanan ayların hepsi aynı değerlerle duruyor", f"ortak {len(ortak)}/{len(eski)}, en büyük fark {fark}")
sina(list(yeni.columns) == list(eski.columns), "sütunlar aynı", str(list(yeni.columns)))
y24 = yeni[yeni.yil == 2024]
sina(len(y24) == 12 and abs(y24["nakit_denge"].sum() - (-2105713.0)) < 5e5, "2024: 12 ay", f"{len(y24)} ay, toplam {y24['nakit_denge'].sum():,.0f}")
print(f"      2024 yıl sonu kümülatif nakit dengesi: {y24['nakit_denge'].sum()/1000:,.1f} milyar TL (eski dosyada 11 ayla {eski[eski.yil == 2024]['nakit_denge'].sum()/1000:,.1f})")
sina("nakit_kaynak" not in metin or True, "—")
sonuc.pop()

# B) başlık satırı bulunamayan yıl (eski sessiz atlama) → artık hata
def b(s):
    i, c, h = hucre(s["2023"], "GELİRLER", "Ocak")
    s["2023"].iloc[h, c] = "January"
red("B  2023 sayfasında 'Ocak' başlığı tanınmıyor", b, "ay başlık satırı bulunamadı")

# C) bir ay başlığı tanınmıyor (eski sessiz sütun atlama) → kesinti + TOPLAM tutmaz
def c_(s):
    i, c, h = hucre(s["2024"], "GELİRLER", "Ağustos")
    s["2024"].iloc[h, c] = "Ağustos*"
red("C  2024'te Ağustos başlığı tanınmıyor", c_, "2024: aylar kesintili")

# D) son yılın ortasında bir ay başlığı tanınmıyor
def d_(s):
    i, c, h = hucre(s["2026"], "GELİRLER", "Mart")
    s["2026"].iloc[h, c] = "Mart ¹"
red("D  2026'da Mart başlığı tanınmıyor", d_, "2026: aylar kesintili")

# E) son yılın SON ayı tanınmıyor: aylar kesintisiz görünür ama TOPLAM tutmaz ve önceki dosyadan geriye gider
def e_(s):
    i, c, h = hucre(s["2026"], "GELİRLER", "Ekim")
    s["2026"].iloc[h, c] = "Ekim (g)x"
red("E  2026'da Ekim (son ay) başlığı tanınmıyor", e_, "TOPLAM sütununu tutmuyor")

# F) aynı durum, TOPLAM sütunu da yok → 'geriye gitmez' denetimi yakalar
def f_(s):
    i, c, h = hucre(s["2026"], "GELİRLER", "Ekim")
    s["2026"].iloc[h, c] = "Ekim (g)x"
    tc = next(c2 for c2 in range(s["2026"].shape[1]) if mod.norm(s["2026"].iloc[h, c2]) == "TOPLAM")
    s["2026"].iloc[h, tc] = "GENEL"
red("F  son ay tanınmıyor ve TOPLAM başlığı da değişmiş", f_, "TOPLAM sütununda")

# G) bir kalemin satır etiketi değişmiş (GİDERLER yok)
def g_(s):
    i, c, h = hucre(s["2025"], "GİDERLER", "Ocak")
    s["2025"].iloc[i, 1] = "2. HARCAMALAR"
red("G  2025'te GİDERLER satırı tanınmıyor", g_, "boş kalem gider")

# H) bir hücre boş (son ayda faiz ödemesi)
def h_(s):
    i, c, h = hucre(s["2026"], "FAİZ ÖDEMELERİ", "Ekim")
    s["2026"].iloc[i, c] = float("nan")
red("H  son ayda faiz ödemesi hücresi boş", h_, "2026-10: boş kalem faiz_odemesi")

# I) sütun kayması: iki ayın gelirleri yer değiştirmiş → kimlik tutmaz
def i_(s):
    i, c1, h = hucre(s["2021"], "GELİRLER", "Mart")
    i, c2, h = hucre(s["2021"], "GELİRLER", "Nisan")
    a, b2 = s["2021"].iloc[i, c1], s["2021"].iloc[i, c2]
    s["2021"].iloc[i, c1], s["2021"].iloc[i, c2] = b2, a
red("I  2021'de Mart ve Nisan gelirleri yer değiştirmiş", i_, "≠ nakit dengesi")

# J) bir yıl sayfası hiç yok
def j_(s):
    s.pop("2019")
red("J  2019 sayfası dosyada yok", j_, "yıl sayfaları kesintili")

# K) geçmiş bir yıl yarım (2020'nin son üç ayı boş)
def k_(s):
    for ay in ("Ekim", "Kasım", "Aralık"):
        i, c, h = hucre(s["2020"], "GELİRLER", ay)
        s["2020"].iloc[i, c] = float("nan")
red("K  2020'nin son üç ayında gelir boş", k_, "2020")

# L) kaynak bir ay geride (Ekim sütunu henüz yok; TOPLAM da 9 aylık) → önceki dosya 10 ay içeriyor: geriye gitmez
def l_(s):
    df = s["2026"]
    i, c, h = hucre(df, "GELİRLER", "Ekim")
    tc = next(c2 for c2 in range(df.shape[1]) if mod.norm(df.iloc[h, c2]) == "TOPLAM")
    for r in range(len(df)):
        v, tv = df.iloc[r, c], df.iloc[r, tc]
        if isinstance(v, (int, float)) and pd.notna(v) and isinstance(tv, (int, float)) and pd.notna(tv):
            df.iloc[r, tc] = tv - v
    s["2026"] = df.drop(columns=[c])
    s["2026"].columns = range(s["2026"].shape[1])
onceki_tam = None
kod, metin, yeni_tam, _ = kos("—  (hazırlık: düzeltilmiş tam tablo)")
red("L  kaynak bir ay geride geldi, önceki dosyada o ay var", l_, "önceki dosyadan", onceki=yeni_tam)

# M) aynı durum ama önceki dosya yok (ilk kurulum) → yazılır
kod, metin, yeni, degisti = kos("M  kaynak 9 aylık, önceki dosya yok (ilk kurulum) — yazılır", l_, onceki=None)
sina(kod == 0 and yeni is not None and len(yeni) == 261, "çıkış 0, 261 ay", f"kod {kod}")

# N) önceki dosya bozuk → denetim atlanır, uyarı verilir, yazılır
import numpy as np      # noqa: E402
kod, metin, yeni, degisti = kos("N  önceki dosya okunamıyor — uyarıyla yazılır", onceki=pd.DataFrame({"x": [1]}))
sina(kod == 0 and yeni is not None and len(yeni) == 262 and "geriye gitme denetimi atlandı" in metin, "çıkış 0, 262 ay, uyarı var", f"kod {kod}")

# O) yeni ay eklenmiş (Kasım 2026) → yazılır
def o_(s):
    df = s["2026"]
    i, c, h = hucre(df, "GELİRLER", "Ekim")
    tc = next(c2 for c2 in range(df.shape[1]) if mod.norm(df.iloc[h, c2]) == "TOPLAM")
    yeni_sutun = df[c].copy()
    yeni_sutun.iloc[h] = "Kasım (g)"
    df.insert(tc, "yeni", yeni_sutun)
    df.columns = range(df.shape[1])
    for r in range(len(df)):
        v, tv = df.iloc[r, tc], df.iloc[r, tc + 1]
        if isinstance(v, (int, float)) and pd.notna(v) and isinstance(tv, (int, float)) and pd.notna(tv):
            df.iloc[r, tc + 1] = tv + v
    s["2026"] = df
kod, metin, yeni, degisti = kos("O  kaynakta yeni ay var (Kasım 2026, dipnotlu başlık) — yazılır", o_, onceki=yeni_tam)
sina(kod == 0 and yeni is not None and len(yeni) == 263 and str(yeni["tarih"].max())[:7] == "2026-11", "çıkış 0, 263 ay, son ay 2026-11", f"kod {kod}, {None if yeni is None else len(yeni)}")

# P) indirme hatası (HTTP 503) → çıkış 1, dosyalar durur
class Hata503:
    status_code, content = 503, b"<html>Service Unavailable</html>"

    def raise_for_status(self):
        raise requests.exceptions.HTTPError("503 sınama")
red("P  dosya indirilemiyor (HTTP 503)", None, "503", indir=lambda *a, **k: Hata503())

# R) yeni yıl: 2027 sayfası açılmış, yalnız Ocak var → yazılır, 2026 12 ay olmalı (şu an 10 ay: hata beklenir)
def r_(s):
    df = s["2026"].copy()
    i, c, h = hucre(df, "GELİRLER", "Şubat")
    tc = next(c2 for c2 in range(df.shape[1]) if mod.norm(df.iloc[h, c2]) == "TOPLAM")
    oc = hucre(df, "GELİRLER", "Ocak")[1]
    kalan = [0, 1, oc, tc]
    y = df[kalan].copy(); y.columns = range(4)
    for r in range(len(y)):
        if isinstance(y.iloc[r, 2], (int, float)) and pd.notna(y.iloc[r, 2]):
            y.iloc[r, 3] = y.iloc[r, 2]
    return {"2027": y, **s}
red("R  2027 sayfası açılmış ama 2026 hâlâ 10 ay (geçmiş yıl yarım)", r_, "12 ay olmayan geçmiş yıl: 2026 (10 ay)")

# S) 2027 sayfası açılmış ama henüz boş şablon (başlık var, sayı yok) → 2026 son yıl sayılır, yazılır
def s_(s):
    y = s["2026"].copy()
    h = hucre(y, "GELİRLER", "Ocak")[2]
    for r in range(len(y)):
        for c in range(2, y.shape[1]):
            if r != h:
                y.iloc[r, c] = float("nan")
    return {"2027": y, **s}
kod, metin, yeni, degisti = kos("S  2027 sayfası boş şablon olarak açılmış — yazılır", s_, onceki=yeni_tam)
sina(kod == 0 and yeni is not None and len(yeni) == 262 and int(yeni["yil"].max()) == 2026, "çıkış 0, 262 ay, son yıl 2026", f"kod {kod}")

# T) aradaki bir yılın sayfası tümüyle boş → hata
def t_(s):
    y = s["2015"]
    h = hucre(y, "GELİRLER", "Ocak")[2]
    for r in range(len(y)):
        for c in range(2, y.shape[1]):
            if r != h:
                y.iloc[r, c] = float("nan")
red("T  2015 sayfasında hiç sayı yok", t_, "12 ay olmayan geçmiş yıl: 2015 (0 ay)")

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
