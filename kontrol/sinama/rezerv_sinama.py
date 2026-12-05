#!/usr/bin/env python3
"""net rezerv/net_rezerv_fetch.py 'ya hep ya hiç' sınaması. Ağ kullanılmaz: daha önce kaydedilmiş
gerçek EVDS yanıtları (yalnız veri) okunur; çıktı geçici dosyaya yazılır."""
import contextlib, copy, importlib.util, io, json, re, shutil, sys, tempfile, time, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
from _ortak import KOK, KAYIT      # noqa: E402
SCR = KAYIT
spec = importlib.util.spec_from_file_location("nr", KOK / "net rezerv" / "net_rezerv_fetch.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import pandas as pd      # noqa: E402
import requests          # noqa: E402

KAYIT = json.loads((SCR / "rezerv_yanitlar.json").read_text(encoding="utf-8"))
YANIT = {"G2022": KAYIT["G|01-01-2022|31-12-2022"], "G2023": KAYIT["G|01-01-2023|31-12-2023"], "G2024": KAYIT["G|01-01-2024|31-12-2024"],
         "G2025": KAYIT["G|01-01-2025|31-12-2025"], "G2026": KAYIT["G|01-01-2026|05-12-2026"], "H": KAYIT["H|01-01-2022"]}
GERCEK = KOK / "net rezerv" / "net_rezerv.xlsx"
MEVCUT_G = pd.read_excel(GERCEK, sheet_name="Gunluk")
MEVCUT_H = pd.read_excel(GERCEK, sheet_name="Haftalik")
sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


class Yanit:
    def __init__(self, items):
        self._i, self.status_code = items, 200

    def raise_for_status(self):
        pass

    def json(self):
        return {"items": self._i}


def kos(ad, boz=None, tarih="2026-12-05", onceki=True):
    print(f"\n■ {ad}")
    d = Path(tempfile.mkdtemp(prefix="rez_"))
    out = d / "net_rezerv.xlsx"
    if onceki is True:
        shutil.copy(GERCEK, out)
    once = out.read_bytes() if out.exists() else None
    yanit = copy.deepcopy(YANIT)
    if boz:
        boz(yanit)
    sayac = {"istek": 0, "uyku": [], "pencere": []}

    def get(url, headers=None, timeout=None, **kw):
        sayac["istek"] += 1
        m = re.search(r"series=([^&]+)&startDate=\d\d-\d\d-(\d{4})&endDate=(\d\d-\d\d-\d{4})", url)
        if "TP.AB.C1" in m.group(1):
            return Yanit(yanit.get("H", []))
        sayac["pencere"].append(m.group(2))
        son = pd.Timestamp(tarih)
        return Yanit([i for i in yanit.get("G" + m.group(2), []) if pd.to_datetime(i["Tarih"], format="%d-%m-%Y", errors="coerce") is pd.NaT
                      or pd.to_datetime(i["Tarih"], format="%d-%m-%Y", errors="coerce") <= son])

    eski = (mod.OUT, requests.get, time.sleep, mod.bugun_ts, mod.API_KEY)
    mod.OUT, requests.get, time.sleep, mod.API_KEY = out, get, (lambda s: sayac["uyku"].append(s)), "sinama"
    mod.bugun_ts = lambda: pd.Timestamp(tarih)
    tampon, kod = io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(tampon):
            try:
                mod.main()
            except Exception as e:
                print(f"HATA: {e}")
                kod = 1
    finally:
        mod.OUT, requests.get, time.sleep, mod.bugun_ts, mod.API_KEY = eski
    metin = tampon.getvalue()
    degisti = (out.read_bytes() if out.exists() else None) != once
    yeni = (pd.read_excel(out, sheet_name="Gunluk"), pd.read_excel(out, sheet_name="Haftalik")) if out.exists() else None
    shutil.rmtree(d, ignore_errors=True)
    for s in metin.splitlines():
        if s.startswith("HATA") or "UYARI" in s:
            print("      " + s.strip()[:230])
    return kod, metin, yeni, degisti, sayac


def red(ad, aranan, **kw):
    kod, metin, yeni, degisti, sayac = kos(ad, **kw)
    sina(kod == 1 and not degisti, "çıkış 1, dosya değişmedi", f"kod {kod}, değişti {degisti}")
    sina(aranan in metin, f"hata nedeni söyleniyor ('{aranan}')", metin[-260:])
    return sayac


def ayni(y, e):
    if y is None or list(y.columns) != list(e.columns) or len(y) != len(e):
        return False
    for c in e.columns:
        if c == "tarih":
            if not (pd.to_datetime(y[c]) == pd.to_datetime(e[c])).all():
                return False
        elif not ((y[c] - e[c]).abs().fillna(0) < 1e-6).all() or not (y[c].isna() == e[c].isna()).all():
            return False
    return True


def sil(y, pencere, alan, kosul=lambda t: True):
    for it in y[pencere]:
        if kosul(pd.to_datetime(it["Tarih"], format="%d-%m-%Y")):
            it[alan] = None


print(f"kayıtlı yanıtlar: {', '.join(f'{k} {len(v)}' for k, v in YANIT.items())}; depodaki dosya {len(MEVCUT_G)} gün / {len(MEVCUT_H)} hafta")

kod, metin, yeni, degisti, sayac = kos("A  bugünkü veri")
sina(kod == 0 and yeni is not None and ayni(yeni[0], MEVCUT_G) and ayni(yeni[1], MEVCUT_H), "çıkış 0; günlük ve haftalık sayfalar depodaki dosyayla birebir aynı", f"kod {kod}")
sina(sayac["pencere"] == ["2022", "2023", "2024", "2025", "2026"], "beş yıllık pencere (en büyüğü 262 kayıt — sınırdan uzak)", str(sayac["pencere"]))

def b_(y):
    y["G2026"] = []
s = red("B  2026 penceresi boş dönüyor (eskiden veri 2025 sonunda biter, çıkış 0 olurdu)", "EVDS boş yanıt verdi (TP.AB.A02…, 01-01-2026", boz=b_)
sina(s["uyku"] == [5, 10], "3 deneme")

def c_(y):
    y["G2023"] = []
red("C  2023 penceresi boş dönüyor", "EVDS boş yanıt verdi (TP.AB.A02…, 01-01-2023", boz=c_)

def d_(y):
    for p in ("G2022", "G2023", "G2024", "G2025", "G2026"):
        sil(y, p, "TP_SWAPTEKTAR_SWAPXSATIMSTOKUSDTUTAR")
red("D  altın swap satım stoku serisi hiç gelmiyor (eskiden 0 sayılırdı)", "swap_satim_altin", boz=d_)
e = MEVCUT_G.iloc[-1]
print(f"      (eski sürüm olsaydı: yurt içi döviz swap stoku {e['net_swap_doviz'] / 1000:,.1f} yerine {(e['net_swap_doviz'] - e['swap_satim_altin']) / 1000:,.1f} milyar USD çıkardı)")

def e_(y):
    sil(y, "G2026", "TP_SWAPTEKTAR_SWAPASTOKUSDTUTAR", lambda t: t >= pd.Timestamp("2026-11-10"))
red("E  altın swap piyasası stoku 10 Kasım'dan beri gelmiyor (eskiden son değer süresiz taşınırdı)", "swap_alim_altin_piyasa", boz=e_)

def f_(y):
    sil(y, "G2026", "TP_DK_USD_A_YTL", lambda t: t >= pd.Timestamp("2026-11-20"))
red("F  kur 20 Kasım'dan beri gelmiyor", "usdtry", boz=f_)

def g_(y):
    sil(y, "G2026", "TP_SWAPTEKTAR_TOTALSTOKALIMYONLU", lambda t: t == pd.Timestamp("2026-12-02"))
kod, metin, yeni, degisti, _ = kos("G  swap alım stoku tek gün boş → bir önceki günden taşınır, yazılır", boz=g_)
sina(kod == 0 and yeni is not None and len(yeni[0]) == len(MEVCUT_G), "çıkış 0, gün sayısı aynı", f"kod {kod}")

def h_(y):
    for it in y["H"]:
        if pd.to_datetime(it["Tarih"], format="%d-%m-%Y") >= pd.Timestamp("2026-11-01"):
            it["TP_AB_N06"] = None
red("H  resmî NUR (N06) Kasım başından beri gelmiyor (çapa bayat)", "resmî NUR çapası çok eski", boz=h_)

def i_(y):
    for it in y["H"]:
        it["TP_AB_N06"] = None
red("I  resmî NUR serisi hiç gelmiyor", "resmî NUR", boz=i_)

def j_(y):
    y["H"] = []
red("J  resmî haftalık tablo boş dönüyor", "EVDS boş yanıt verdi (TP.AB.C1", boz=j_)

def k_(y):
    y["H"][-1]["TP_AB_C2"] = None
red("K  son haftada döviz rezervi boş (yarım hafta)", "yarım hafta", boz=k_)

def l_(y):
    y["H"][-1]["TP_AB_TOPLAM"] = str(float(y["H"][-1]["TP_AB_TOPLAM"]) + 4000)
red("L  son haftada toplam ≠ altın + döviz", "toplam ≠ altın + döviz", boz=l_)

def m_(y):
    y["G2025"] = [i for i in y["G2025"] if not ("-03-2025" in i["Tarih"] or "-04-2025" in i["Tarih"])]
red("M  2025 penceresi kırpık dönüyor (Mart–Nisan yok)", "günlük boşluk", boz=m_)

def n_(y):
    y["G2026"][5]["Tarih"] = "2026/01/08"
red("N  bir kaydın tarih biçimi farklı (eskiden sessizce atılırdı)", "tarihi çözülemeyen 1 kayıt", boz=n_)

def o_(y):
    y["G2026"] = y["G2026"][:-3]
red("O  kaynak üç gün geride, önceki dosyada o günler var", "önceki dosyadan", boz=o_)

kod, metin, yeni, degisti, sayac = kos("P  3 Ocak 2027: 2027 penceresi henüz boş → yazılır", tarih="2027-01-03")
sina(kod == 0 and yeni is not None and ayni(yeni[0], MEVCUT_G), "çıkış 0, tablo aynı; altı pencere denendi", f"kod {kod} {sayac['pencere']}")
red("R  20 Ocak 2027: 2027 penceresi hâlâ boş", "EVDS boş yanıt verdi (TP.AB.A02…, 01-01-2027", tarih="2027-01-20")
kod, metin, yeni, degisti, _ = kos("S  önceki dosya yok (ilk kurulum)", onceki=False)
sina(kod == 0 and ayni(yeni[0], MEVCUT_G), "çıkış 0")

def t_(y):
    sil(y, "G2026", "TP_AB_A13", lambda t: t == pd.Timestamp("2026-12-03"))
kod, metin, yeni, degisti, _ = kos("T  son günde kamu mevduatı boş (yarım bilanço günü) ve önceki dosyada o gün var", boz=t_)
sina(kod == 1 and not degisti and "önceki dosyadan" in metin, "çıkış 1 (yarım gün yazılmaz; önceki dosya durur)", f"kod {kod}")

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
