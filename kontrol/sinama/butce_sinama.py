#!/usr/bin/env python3
"""butce_fetch.py 'ya hep ya hiç' sınaması. Ağ kullanılmaz: yerel ham HMB dosyası ile daha önce
indirilmiş Muhasebat ağacı/tablosu okunur; çıktılar geçici klasöre yazılır — depodaki dosyalara dokunulmaz."""
import contextlib, importlib.util, io, re, shutil, sys, tempfile, time, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
from _ortak import KOK, KAYIT      # noqa: E402
SCR = KAYIT
spec = importlib.util.spec_from_file_location("butce_fetch", KOK / "butce" / "butce_fetch.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import pandas as pd      # noqa: E402
import requests          # noqa: E402

HAM = (SCR / "butce_kaynak.xls").read_bytes()      # HMB kaynak dosyası (depoda izlenmez; 05.12.2026 kopyası)
AGAC = (SCR / "muh" / "agac.html").read_text(encoding="utf-8")
MUH = {2026: (SCR / "muh" / "denge_2026.xls").read_bytes(), 2025: (SCR / "muh" / "denge_2025.xls").read_bytes()}
MUH_KIMLIK = {"4026": 2026, "3932": 2025}
_x = pd.ExcelFile(io.BytesIO(HAM), engine="xlrd")
SAYFA = {sn: pd.read_excel(_x, sheet_name=sn, header=None) for sn in _x.sheet_names}
MEVCUT = pd.read_excel(KOK / "butce" / "butce.xlsx", sheet_name="Aylik")
HMB_URL = "https://ms.hmb.gov.tr/uploads/2026/11/Merkezi-Yonetim-Butce-Dengesi-ve-Finansmani-sinama.xls"
sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


class SahteXls:
    def __init__(self, sayfalar):
        self.sayfalar, self.sheet_names = sayfalar, list(sayfalar)


class Yanit:
    def __init__(self, govde=None, icerik=b""):
        self._g, self.content, self.status_code = govde, icerik, 200

    def json(self):
        return self._g

    def raise_for_status(self):
        pass


def kos(ad, boz=None, onceki="gercek", agac=None, muh_aylar=None, ag_hatasi=None, tarih="2026-12-05"):
    """→ (çıkış kodu, çıktı, yeni tablo ya da None, dosyalar değişti mi, istek sayacı)"""
    print(f"\n■ {ad}")
    d = Path(tempfile.mkdtemp(prefix="butce_"))
    if isinstance(onceki, str) and onceki == "gercek":
        shutil.copy(KOK / "butce" / "butce.xlsx", d / "butce.xlsx")
    elif onceki is not None:
        onceki.to_excel(d / "butce.xlsx", sheet_name="Aylik", index=False)
    (d / "butce_kaynak.xls").write_bytes(b"ONCEKI HAM DOSYA")
    once = {f.name: f.read_bytes() for f in d.iterdir()}
    sayfalar = {k: v.copy() for k, v in SAYFA.items()}
    if boz:
        sayfalar = boz(sayfalar) or sayfalar
    sayac = {"istek": 0, "uyku": []}

    def get(url, params=None, **kw):
        sayac["istek"] += 1
        if ag_hatasi and ag_hatasi(url):
            raise requests.exceptions.ConnectionError("sınama: bağlantı yok")
        if url == mod.HMB_PAGE_API:
            return Yanit([{"content": {"rendered": f'<a href="{HMB_URL}">x</a>'}}])
        if url == HMB_URL:
            return Yanit(icerik=HAM)
        if url == mod.MUH_PAGE_API:
            return Yanit([{"content": {"rendered": agac if agac is not None else AGAC}}])
        if url == mod.MUH_FILES_API:
            y = MUH_KIMLIK[str(params["id"])]
            return Yanit({"content": f'<a href="https://ms.hmb.gov.tr/uploads/x/Merkezi-Yonetim-Konsolide-Butce-Denge-Tablosu-Onceki-Yilla-Karsilastirmali-a.xls">o</a>'
                                     f'<a href="https://ms.hmb.gov.tr/uploads/x/Merkezi-Yonetim-Konsolide-Butce-Denge-Tablosu-{y}.xls">d</a>'})
        m = re.search(r"Denge-Tablosu-(\d{4})\.xls$", url)
        if m:
            return Yanit(icerik=MUH[int(m.group(1))])
        raise AssertionError("beklenmeyen adres: " + url)

    eski = (mod.SCRIPT_DIR, requests.get, pd.ExcelFile, pd.read_excel, time.sleep, mod.bugun, mod.muhasebat_aylar)
    mod.SCRIPT_DIR, requests.get, time.sleep = d, get, (lambda sn: sayac["uyku"].append(sn))
    mod.bugun = lambda: pd.Timestamp(tarih)
    if muh_aylar is not None:
        mod.muhasebat_aylar = muh_aylar
    gercek_excel, gercek_oku = pd.ExcelFile, pd.read_excel
    pd.ExcelFile = lambda kaynak, *a, **k: SahteXls(sayfalar) if isinstance(kaynak, io.BytesIO) else gercek_excel(kaynak, *a, **k)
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
        mod.SCRIPT_DIR, requests.get, pd.ExcelFile, pd.read_excel, time.sleep, mod.bugun, mod.muhasebat_aylar = eski
    metin = tampon.getvalue()
    degisti = {f.name: f.read_bytes() for f in d.iterdir()} != once
    yeni = pd.read_excel(d / "butce.xlsx", sheet_name="Aylik") if (d / "butce.xlsx").exists() else None
    shutil.rmtree(d, ignore_errors=True)
    for s in metin.splitlines():
        if s.startswith("HATA") or "UYARI" in s or "tamamlanan" in s:
            print("      " + s.strip()[:230])
    return kod, metin, yeni, degisti, sayac


def red(ad, aranan, **kw):
    kod, metin, yeni, degisti, _ = kos(ad, **kw)
    sina(kod == 1 and not degisti, "çıkış 1, hiçbir dosya değişmedi", f"kod {kod}, değişti {degisti}")
    sina(aranan in metin, f"hata nedeni söyleniyor ('{aranan}')", metin[-250:])


def hucre(df, etiket, ay):
    i = next(i for i in range(len(df)) if mod.norm(df.iloc[i, 1]) == etiket)
    h = next(r for r in range(12) if any(mod.norm(v) == "Oca" for v in df.iloc[r].tolist()))
    c = next(c for c in range(df.shape[1]) if mod.norm(df.iloc[h, c]) == ay)
    return i, c, h


def ayni(yeni, eski):
    o = yeni.merge(eski, on="tarih", suffixes=("", "_e"))
    kol = [c for c in eski.columns if c != "tarih"]
    return len(o) == len(eski) == len(yeni) and all(((o[c] - o[c + "_e"]).abs().fillna(0) < 1e-6).all() and (o[c].isna() == o[c + "_e"].isna()).all() for c in kol)


GERCEK_MUH = mod.muhasebat_ayristir(MUH[2026], 2026)
print(f"hazırlık: Muhasebat 2026 tablosunda {len(GERCEK_MUH)} ay; yayındaki butce.xlsx {len(MEVCUT)} ay, son {str(MEVCUT.tarih.max())[:7]}")


def muh_ile(aylar_2026):
    return lambda year: aylar_2026 if year == 2026 else {}


def kasim(olcek=1.02):
    d = {k: v * olcek for k, v in GERCEK_MUH[10].items()}
    return {**GERCEK_MUH, 11: d}


# A) olağan koşu → yayındaki dosyayla aynı
kod, metin, yeni, degisti, sayac = kos("A  olağan koşu (HMB 10 ay + Muhasebat 10 ay)")
sina(kod == 0 and yeni is not None and ayni(yeni, MEVCUT), "çıkış 0; tablo yayındaki dosyayla birebir aynı", f"kod {kod}")
sina("tamamlanan" not in metin and "UYARI" not in metin, "uyarı yok, eklenen ay yok")

# B) Muhasebat'ta yeni ay (Kasım) → eklenir, vergi kırılımı boş
kod, metin, yeni_b, degisti, _ = kos("B  Muhasebat'ta Kasım var, HMB'de yok → eklenir", muh_aylar=muh_ile(kasim()), tarih="2026-12-16")
son = yeni_b.iloc[-1] if yeni_b is not None else None
sina(kod == 0 and len(yeni_b) == len(MEVCUT) + 1 and str(son["tarih"])[:7] == "2026-11", "251 ay, son ay 2026-11", f"kod {kod}")
sina(son is not None and pd.isna(son["dolaysiz_vergi"]) and pd.notna(son["denge"]) and pd.notna(son["vergi"]), "Kasım: denge/vergi dolu, vergi kırılımı boş (HMB yenilenince dolar)")

# C) önceki dosyada Kasım var; bu koşuda Muhasebat'a ulaşılamıyor → ay düşmez (eski davranış: düşerdi)
red("C  Muhasebat'a ulaşılamıyor, önceki dosyada Kasım var", "önceki dosyadan", onceki=yeni_b, tarih="2026-12-17",
    ag_hatasi=lambda u: "muhasebat" in u)
# D) aynı durum, Muhasebat ağacı tanınmıyor (sessiz boş dönüş)
red("D  Muhasebat ağacı değişmiş (yıl düğümü bulunamıyor), önceki dosyada Kasım var", "önceki dosyadan", onceki=yeni_b,
    tarih="2026-12-17", agac="<ul><li>bambaşka bir sayfa</li></ul>")
# E) Muhasebat'a ulaşılamıyor ama önceki dosya da HMB kadar → uyarıyla yazılır
kod, metin, yeni, degisti, sayac = kos("E  Muhasebat'a ulaşılamıyor, önceki dosya HMB ile aynı ayda → yazılır", ag_hatasi=lambda u: "muhasebat" in u)
sina(kod == 0 and ayni(yeni, MEVCUT) and "Muhasebat tamamlama atlandı" in metin, "çıkış 0, tablo aynı, uyarı yazıldı", f"kod {kod}")
sina(sayac["uyku"] == [5, 10], "Muhasebat isteği 3 kez denendi", str(sayac))

# F) yeni yıl düğümü 'Bütçe Dengesi' dalı olmadan açılmış → geçen yılın tablosuna taşmaz
yeni_dugum = ('<li class="menu-item-has-children"><a href="#" data-name="2027 Merkezi Yönetim Konsolide Bütçe İstatistikleri" data-id="4100">2027</a>'
              '<ul class="sub-menu"><li><a href="#" data-name="Bütçe Gider Tabloları" data-id="4101">x</a></li></ul></li>')
k = AGAC.index('<li class="menu-item-has-children"><a href="#" data-name="2026 Merkezi Yönetim')
AGAC27 = AGAC[:k] + yeni_dugum + AGAC[k:]
print("\n■ F  ağaçta 2027 düğümü var ama 'Bütçe Dengesi' dalı yok")
eski_kalip = re.search(r'data-name="2027 Merkezi Yönetim[^"]*".*?data-name="Bütçe Dengesi" data-id="(\d+)"', AGAC27, re.S)
sina(eski_kalip is not None and eski_kalip.group(1) == "4026", "eski kalıp 2026'nın tablosuna taşıyordu (hata gerçekti)", str(eski_kalip and eski_kalip.group(1)))
dal = mod.muhasebat_dali(AGAC27, 2027)
sina(dal is not None and "Bütçe Dengesi" not in dal and "4026" not in dal, "yeni: 2027 dalı kendi sınırında kalıyor")
sina('data-id="4026"' in mod.muhasebat_dali(AGAC27, 2026) and 'data-id="3932"' not in mod.muhasebat_dali(AGAC27, 2026), "2026 dalı yalnız kendi tablosunu içeriyor")
sina(mod.muhasebat_dali(AGAC27, 2031) is None, "olmayan yıl → None")
kod, metin, yeni, degisti, _ = kos("F2 Ocak 2027 koşusu: 2027 düğümü dalsız → 2027 ayı EKLENMEZ", agac=AGAC27, tarih="2027-01-20")
sina(kod == 0 and yeni is not None and int(yeni["yil"].max()) == 2026 and ayni(yeni, MEVCUT), "çıkış 0, tabloda 2027 ayı yok", f"kod {kod}")

# G) yanlış yılın tablosu gelirse (başlık denetimi)
print("\n■ G  Muhasebat tablosunun başlığındaki yıl")
try:
    mod.muhasebat_ayristir(MUH[2026], 2027); hata = None
except ValueError as e:
    hata = str(e)
sina(hata is not None and "2027 yılına ait değil" in hata, "2026 tablosu 2027 diye kabul edilmiyor", str(hata))
sina(len(mod.muhasebat_ayristir(MUH[2025], 2025)) == 12, "2025 tablosu 2025 olarak okunuyor (12 ay)")

# H) HMB başlığında / etiketinde dipnot işareti → yine okunur (eskiden yıl ya da kalem sessizce düşerdi)
def h_(s):
    i, c, h = hucre(s["2023"], "MERKEZİ YÖNETİM BÜTÇE GELİRLERİ", "Oca")
    s["2023"].iloc[h, c] = "Oca (3)"
    i, c2, h = hucre(s["2024"], "Vergi Gelirleri", "Ağu")
    s["2024"].iloc[h, c2] = "Ağu (8) "
    s["2024"].iloc[i, 1] = "Vergi Gelirleri (2)"
    i, c3, h = hucre(s["2026"], "MERKEZİ YÖNETİM BÜTÇE DENGESİ", "Oca")
    s["2026"].iloc[i, 1] = "MERKEZİ YÖNETİM BÜTÇE DENGESİ  (*)"
    tc = next(c for c in range(s["2022"].shape[1]) if mod.norm(s["2022"].iloc[3, c]) == "TOPLAM")
    s["2022"].iloc[3, tc] = "TOPLAM (9)"
kod, metin, yeni, degisti, _ = kos("H  HMB'de dipnotlu ay başlığı ve satır etiketi", h_)
sina(kod == 0 and ayni(yeni, MEVCUT), "çıkış 0, tablo birebir aynı (hiçbir ay / kalem düşmedi)", f"kod {kod}")

# I) tanınmayan ay başlığı
def i_(s):
    i, c, h = hucre(s["2024"], "MERKEZİ YÖNETİM BÜTÇE GELİRLERİ", "Ağu")
    s["2024"].iloc[h, c] = "August"
red("I  2024'te Ağustos başlığı tanınmıyor", "2024: aylar kesintili", boz=i_)

# J) başlık satırı yok
def j_(s):
    i, c, h = hucre(s["2021"], "MERKEZİ YÖNETİM BÜTÇE GELİRLERİ", "Oca")
    s["2021"].iloc[h, c] = "Jan"
red("J  2021 sayfasında 'Oca' başlığı tanınmıyor", "2021: ay başlık satırı bulunamadı", boz=j_)

# K) kalem satırı tanınmıyor
def k_(s):
    i, c, h = hucre(s["2026"], "Faiz Giderleri", "Oca")
    s["2026"].iloc[i, 1] = "Faiz Harcamaları"
red("K  2026'da 'Faiz Giderleri' satırı tanınmıyor", "boş kalem faiz_gideri", boz=k_)

# L) özdeşlik bozuk (son ayda gider hücresi yanlış)
def l_(s):
    i, c, h = hucre(s["2026"], "MERKEZİ YÖNETİM BÜTÇE HARCAMALARI", "Eki")
    s["2026"].iloc[i, c] = float(s["2026"].iloc[i, c]) + 5000
red("L  son ayda gider hücresi tutarsız", "2026-10: gelir − gider ≠ denge", boz=l_)

# M) aynı kalem iki satırda
def m_(s):
    i, c, h = hucre(s["2025"], "Dolaylı Vergiler", "Oca")
    s["2025"].iloc[i, 1] = "Dolaysız Vergiler"
red("M  2025'te 'Dolaysız Vergiler' iki satırda", "aynı kalem birden çok satırda", boz=m_)

# N) Muhasebat ileri tarihli ay veriyor (içinde bulunulan ay)
aralik = {**kasim(), 12: {k: v * 1.05 for k, v in GERCEK_MUH[10].items()}}
red("N  Muhasebat içinde bulunulan ayı (Aralık) veriyor", "ileri veri", muh_aylar=muh_ile(aralik), tarih="2026-12-16")

# O) Muhasebat'ta arada ay eksik (Kasım yok, Aralık var)
arasiz = {m: d for m, d in aralik.items() if m != 11}
red("O  Muhasebat'ta Kasım yok ama Aralık var", "aylık dizi kesintili", muh_aylar=muh_ile(arasiz), tarih="2027-01-20")

# P) Muhasebat ayında özdeşlik tutmuyor → tamamlama atlanır; önceki dosyada o ay yoksa HMB ile yazılır
print("\n■ P  Muhasebat tablosunda bozuk ay")
import xlrd      # noqa: E402
gercek_ayristir = mod.muhasebat_ayristir
df_m = pd.read_excel(xlrd.open_workbook(file_contents=MUH[2026]), engine="xlrd", sheet_name=0, header=None)
sat = next(i for i in range(len(df_m)) if mod.norm(df_m.iloc[i, 1]) == "Bütçe Dengesi")
bozuk = df_m.copy(); bozuk.iloc[sat, 11] = float(bozuk.iloc[sat, 11]) + 9e6
eski_oku = pd.read_excel
pd.read_excel = lambda *a, **k: bozuk
try:
    try:
        mod.muhasebat_ayristir(MUH[2026], 2026); hata = None
    except ValueError as e:
        hata = str(e)
finally:
    pd.read_excel = eski_oku
sina(hata is not None and "gelir − gider ≠ denge" in hata, "özdeşliği tutmayan Muhasebat ayı reddediliyor", str(hata))

# R) HMB dosyası indirilemiyor → çıkış 1, 3 deneme
kod, metin, yeni, degisti, sayac = kos("R  HMB dosyası indirilemiyor", ag_hatasi=lambda u: u == HMB_URL)
sina(kod == 1 and not degisti and sayac["uyku"] == [5, 10], "çıkış 1, dosyalar durur, 3 deneme", f"kod {kod} {sayac}")

# S) ilk kurulum (önceki dosya yok)
kod, metin, yeni, degisti, _ = kos("S  önceki dosya yok (ilk kurulum) → yazılır", onceki=None)
sina(kod == 0 and yeni is not None and ayni(yeni, MEVCUT), "çıkış 0, 250 ay")

# T) ay sayısı azalıyor (kaynak en eski yılı atmış gibi)
def t_(s):
    s.pop("2006")
red("T  HMB dosyasında 2006 sayfası yok (ay sayısı azalır)", "önceki dosyada 250 ay vardı", boz=t_)

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
