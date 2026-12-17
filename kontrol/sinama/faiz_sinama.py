#!/usr/bin/env python3
"""tcmb faiz/tcmb_faiz_fetch.py 'ya hep ya hiç' sınaması. Ağ kullanılmaz: faiz_kayit.py'nin
kaydettiği gerçek EVDS yanıtları (yalnız veri) okunur; çıktı geçici dosyaya yazılır. Karşılaştırma tabanı: aynı
yanıtlarla ESKİ sürümün ürettiği dosya (faiz_eski_surum.xlsx)."""
import contextlib, copy, datetime as dt, importlib.util, io, json, re, shutil, sys, tempfile, time, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
from _ortak import KOK, KAYIT      # noqa: E402
SCR = KAYIT
spec = importlib.util.spec_from_file_location("faiz", KOK / "tcmb faiz" / "tcmb_faiz_fetch.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import pandas as pd      # noqa: E402
import requests          # noqa: E402

YANIT = json.loads((SCR / "faiz_yanitlar.json").read_text(encoding="utf-8"))
ESKI = SCR / "faiz_eski_surum.xlsx"
SAYFA = ["Gunluk", "Aylik", "Haftalik", "Ceyrek"]
MEVCUT = {s: pd.read_excel(ESKI, sheet_name=s) for s in SAYFA}
GK = next(k for k in YANIT if k.startswith("TP.BISTTLREF")).split("|")[0]      # günlük serilerin anahtar öneki
AK = next(k for k in YANIT if k.startswith("TP.BISPOLFAIZ"))
HK = next(k for k in YANIT if k.startswith("TP.HPBITABLO"))
CK = next(k for k in YANIT if k.startswith("TP.GSYIH"))
P = "TP.PY.P02.1H"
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


def kos(ad, boz=None, tarih="2026-12-05", onceki=True, hata=None, suz=True):
    """boz: yanıt sözlüğünü değiştirir. hata: bu önekle başlayan seri isteği bağlantı hatası verir."""
    print(f"\n■ {ad}")
    d = Path(tempfile.mkdtemp(prefix="faiz_"))
    out = d / "tcmb_faiz.xlsx"
    if onceki:
        shutil.copy(ESKI, out)
    once = out.read_bytes() if out.exists() else None
    yanit = copy.deepcopy(YANIT)
    if boz:
        boz(yanit)
    sayac = {"istek": 0, "uyku": []}
    son = pd.Timestamp(tarih)

    def get(url, headers=None, timeout=None, **kw):
        sayac["istek"] += 1
        m = re.search(r"series=([^&]+)&startDate=\d\d-\d\d-(\d{4})", url)
        if hata and m.group(1).startswith(hata):
            raise requests.exceptions.ConnectionError("sınama")
        items = yanit.get(f"{m.group(1)}|{m.group(2)}", [])
        if suz and m.group(1) in (GK, P):      # günlük pencereler: sınama gününden sonraki kayıtlar henüz yok
            items = [i for i in items if pd.to_datetime(i["Tarih"], format="%d-%m-%Y", errors="coerce") is pd.NaT
                     or pd.to_datetime(i["Tarih"], format="%d-%m-%Y", errors="coerce") <= son]
        return Yanit(items)

    eski = (mod.OUT, requests.get, time.sleep, mod.bugun, mod.KEY)
    mod.OUT, requests.get, time.sleep, mod.KEY = out, get, (lambda s: sayac["uyku"].append(s)), "sinama"
    mod.bugun = lambda: dt.date.fromisoformat(tarih)
    tampon, kod = io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(tampon):
            try:
                mod.main()
            except Exception as e:
                print(f"HATA: {e}")
                kod = 1
    finally:
        mod.OUT, requests.get, time.sleep, mod.bugun, mod.KEY = eski
    metin = tampon.getvalue()
    degisti = (out.read_bytes() if out.exists() else None) != once
    yeni = {s: pd.read_excel(out, sheet_name=s) for s in SAYFA} if out.exists() else None
    artik = [p.name for p in d.iterdir() if p.name != "tcmb_faiz.xlsx"]
    shutil.rmtree(d, ignore_errors=True)
    for s in metin.splitlines():
        if s.startswith("HATA") or "UYARI" in s:
            print("      " + s.strip()[:240])
    if artik:
        print("      ARTIK DOSYA:", artik)
        sonuc.append(False)
    return kod, metin, yeni, degisti, sayac


def red(ad, aranan, **kw):
    kod, metin, yeni, degisti, sayac = kos(ad, **kw)
    sina(kod == 1 and not degisti, "çıkış 1, dosya değişmedi", f"kod {kod}, değişti {degisti}")
    sina(aranan in metin, f"hata nedeni söyleniyor ('{aranan}')", metin[-300:])
    return sayac


def ayni1(y, e):
    if list(y.columns) != list(e.columns) or len(y) != len(e):
        return False
    for c in e.columns:
        if c == "tarih":
            if not (pd.to_datetime(y[c]) == pd.to_datetime(e[c])).all():
                return False
        elif not ((y[c] - e[c]).abs().fillna(0) < 1e-9).all() or not (y[c].isna() == e[c].isna()).all():
            return False
    return True


def ayni(yeni):
    return yeni is not None and all(ayni1(yeni[s], MEVCUT[s]) for s in SAYFA)


def sil(y, k, alan, kosul=lambda t: True, bicim="%d-%m-%Y"):
    for it in y[k]:
        if kosul(pd.to_datetime(it["Tarih"], format=bicim)):
            it[alan] = None


print("kayıtlı yanıtlar:", len(YANIT), "istek; eski sürüm dosyası:", ", ".join(f"{s} {len(MEVCUT[s])}" for s in SAYFA))

kod, metin, yeni, degisti, sayac = kos("A  bugünkü veri")
sina(kod == 0 and ayni(yeni), "çıkış 0; dört sayfa da eski sürümün aynı yanıtlarla ürettiği dosyayla birebir aynı", f"kod {kod}")
sina("günlük kotasyon 1238 gün" in metin and "58 ay sonu aynı" in metin, "kotasyon 1238 gün, BIS ile 58 ay sonu aynı", [s for s in metin.splitlines() if "politika" in s])

def b_(y):
    y[f"{GK}|2026"] = []
s = red("B  2026 günlük penceresi boş dönüyor (eskiden tablo 2025 sonunda biter, çıkış 0 olurdu)", "EVDS boş yanıt verdi (TP.BISTTLREF.ORAN…, 01-01-2026", boz=b_)
sina(s["uyku"] == [5, 10], "3 deneme, 5 ve 10 sn bekleme", str(s))

def c_(y):
    y[f"{GK}|2023"] = []
red("C  2023 günlük penceresi boş dönüyor (eskiden grafikte bir yıllık delik olurdu)", "EVDS boş yanıt verdi (TP.BISTTLREF.ORAN…, 01-01-2023", boz=c_)

def d_(y):
    y[f"{P}|2026"] = []
red("D  2026 kotasyon penceresi boş dönüyor", "EVDS boş yanıt verdi (TP.PY.P02.1H, 01-01-2026", boz=d_)
k25 = [float(i["TP_PY_P02_1H"]) for i in YANIT[f"{P}|2025"] if i.get("TP_PY_P02_1H") not in (None, "")][-1]
print(f"      (eski sürüm olsaydı: 2026'nın bütün günlerine 2025'in son kotasyonu taşınır, sitede politika faizi "
      f"%{MEVCUT['Gunluk']['politika'].iloc[-1]:g} yerine %{k25:g} ve 'günlük kaynak' diye görünürdü)")

red("E  kotasyon isteği bağlantı hatası veriyor (eskiden ~1 ay gecikmeli BIS değerine düşülürdü)", "EVDS verisi çekilemedi", hata=P)

def f_(y):
    sil(y, f"{P}|2026", "TP_PY_P02_1H", lambda t: t >= pd.Timestamp("2026-11-20"))
red("F  kotasyon 20 Kasım'dan beri boş (eskiden son değer süresiz taşınırdı)", "günlük kotasyon eksik/bayat: 27.11.2026", boz=f_)

def g_(y):
    sil(y, f"{P}|2026", "TP_PY_P02_1H", lambda t: t == pd.Timestamp("2026-12-02"))
kod, metin, yeni, degisti, _ = kos("G  kotasyon tek gün boş → bir önceki günden taşınır, yazılır", boz=g_)
sina(kod == 0 and ayni(yeni), "çıkış 0, tablo aynı", f"kod {kod}")

def h_(y):
    for it in y[f"{P}|2025"]:
        if it["Tarih"].endswith("-06-2025") and it.get("TP_PY_P02_1H"):
            it["TP_PY_P02_1H"] = "44.5"
red("H  kotasyon Haziran 2025 sonunda BIS ile tutmuyor", "BIS serisinden farklı", boz=h_)

def i_(y):
    sil(y, f"{GK}|2026", "TP_DK_USD_A", lambda t: t >= pd.Timestamp("2026-11-20"))
red("I  USD/TL 20 Kasım'dan beri gelmiyor (eskiden kredi büyümesi ve TL payı donmuş kurla hesaplanırdı)", "usd serisi art arda", boz=i_)

def j_(y):
    for k in list(y):
        if k.startswith(GK):
            sil(y, k, "TP_APIFON4")
red("J  AOFM serisi hiç gelmiyor", "aofm serisi hiç gelmedi", boz=j_)

def k_(y):
    sil(y, f"{GK}|2026", "TP_BISTTLREF_ORAN", lambda t: t >= pd.Timestamp("2026-12-01"))
kod, metin, yeni, degisti, _ = kos("K  TLREF son dört gündür boş → olağan gecikme sayılır, yazılır", boz=k_)
sina(kod == 0 and yeni is not None and len(yeni["Gunluk"]) == len(MEVCUT["Gunluk"]), "çıkış 0", f"kod {kod}")

def l_(y):
    y[f"{GK}|2026"] = [i for i in y[f"{GK}|2026"] if i["Tarih"][3:5] not in ("08",) and not (i["Tarih"][3:5] == "09" and int(i["Tarih"][:2]) < 10)]
red("L  2026 penceresi kırpık dönüyor (Ağustos – Eylül başı yok)", "günlük boşluk", boz=l_)

def m_(y):
    y[f"{GK}|2026"] = [i for i in y[f"{GK}|2026"] if pd.to_datetime(i["Tarih"], format="%d-%m-%Y") <= pd.Timestamp("2026-11-13")]
    y[f"{P}|2026"] = [i for i in y[f"{P}|2026"] if pd.to_datetime(i["Tarih"], format="%d-%m-%Y") <= pd.Timestamp("2026-11-13")]
red("M  kaynak üç haftadır yeni gün vermiyor (önceki dosya yok)", "günlük seriler bayat", boz=m_, onceki=False)

def n_(y):
    y[f"{GK}|2026"] = y[f"{GK}|2026"][:-1]
    y[f"{P}|2026"] = y[f"{P}|2026"][:-1]
red("N  kaynak bir gün geride, önceki dosyada o gün var", "önceki dosyadan", boz=n_)

def o_(y):
    y[f"{GK}|2026"][7]["Tarih"] = "2026/01/12"
red("O  bir kaydın tarih biçimi farklı (eskiden sessizce atılırdı)", "tarihi çözülemeyen kayıt", boz=o_)

def p_(y):
    y[AK] = []
red("P  aylık seriler boş dönüyor", "EVDS boş yanıt verdi (TP.BISPOLFAIZ.TUR…", boz=p_)

def r_(y):
    sil(y, AK, "TP_ENFBEK_PKA12ENF", lambda t: t >= pd.Timestamp("2026-07-01"), bicim="%Y-%m")
red("R  piyasa beklentisi Temmuz'dan beri gelmiyor (eskiden Haziran değeri güncel diye yazılırdı)", "bek_piyasa serisi bayat", boz=r_)

def s_(y):
    y[AK] = [i for i in y[AK] if i["Tarih"] != "2026-5"]
red("S  aylık dizide Mayıs 2026 yok", "aylık dizi kesintili (eksik: 05.2026)", boz=s_)

def t_(y):
    sil(y, AK, "TP_RK_T1_Y", lambda t: t == pd.Timestamp("2026-03-01"), bicim="%Y-%m")
red("T  REDK Mart 2026 boş", "redk serisinde ara boşluk: 03.2026", boz=t_)

def u_(y):
    y[HK][-1]["TP_HPBITABLO4_1"] = None
red("U  son haftada YP mevduat boş (yarım hafta)", "yarım hafta: 27.11.2026 (mevduat_yp_usd)", boz=u_)

def v_(y):
    y[HK] = [i for i in y[HK] if i["Tarih"] != "06-11-2026"]
red("V  haftalık dizide bir hafta yok", "haftalık dizi kesintili", boz=v_)

def w_(y):
    y[HK] = []
red("W  haftalık tablo boş dönüyor", "EVDS boş yanıt verdi (TP.HPBITABLO6.1…", boz=w_)

def x_(y):
    y[CK] = [i for i in y[CK] if i["Tarih"] != "2025-Q4"]
red("X  GSYH'de 2025-Q4 yok", "çeyreklik dizi kesintili (eksik: 2025-Q4)", boz=x_)

def y_(y):
    y[CK][-1]["TP_GSYIH20_CY_P51G"] = None
red("Y  son çeyrekte yatırım boş", "çeyreklik tabloda boş hücre: 2026-Q3 (yatirim)", boz=y_)

def z_(y):
    y[CK] = y[CK][:-1]
red("Z  GSYH bir çeyrek geride, önceki dosyada 2026-Q3 var", "Ceyrek: yeni tablonun son verisi", boz=z_)

def yilsonu_(y):
    """Kayıt 4 Aralık'ta bitiyor; yıl sonuna dek iş günlerini (son günün değerleriyle) ve haftaları ekle."""
    for t in pd.bdate_range("2026-12-07", "2026-12-31"):
        g_ = copy.deepcopy(YANIT[f"{GK}|2026"][-2]); g_["Tarih"] = t.strftime("%d-%m-%Y"); y[f"{GK}|2026"].append(g_)
        p_ = copy.deepcopy(YANIT[f"{P}|2026"][-1]); p_["Tarih"] = t.strftime("%d-%m-%Y"); y[f"{P}|2026"].append(p_)
    for t in ("04-12-2026", "11-12-2026", "18-12-2026", "25-12-2026"):
        y[HK].append({**copy.deepcopy(YANIT[HK][-1]), "Tarih": t})
kod, metin, yeni, degisti, _ = kos("AA 3 Ocak 2027: 2027 pencereleri henüz boş → yazılır", boz=yilsonu_, tarih="2027-01-03")
sina(kod == 0 and yeni is not None and str(yeni["Gunluk"]["tarih"].max())[:10] == "2026-12-31" and len(yeni["Gunluk"]) == len(MEVCUT["Gunluk"]) + 19,
     "çıkış 0; günlük tablo 31.12.2026'da bitiyor", f"kod {kod}")
red("AB 20 Ocak 2027: 2027 penceresi hâlâ boş", "EVDS boş yanıt verdi (TP.BISTTLREF.ORAN…, 01-01-2027", boz=yilsonu_, tarih="2027-01-20")
kod, metin, yeni, degisti, _ = kos("AC önceki dosya yok (ilk kurulum)", onceki=False)
sina(kod == 0 and ayni(yeni), "çıkış 0")

def ad_(y):
    son_g = copy.deepcopy(y[f"{GK}|2026"][-2]); son_g["Tarih"] = "07-12-2026"; y[f"{GK}|2026"].append(son_g)
    son_p = copy.deepcopy(y[f"{P}|2026"][-1]); son_p["Tarih"] = "07-12-2026"; son_p["TP_PY_P02_1H"] = "34.5"; y[f"{P}|2026"].append(son_p)
kod, metin, yeni, degisti, _ = kos("AD yeni gün (7 Aralık) ve faiz kararı (%34,5) → yazılır", boz=ad_, tarih="2026-12-08")
sina(kod == 0 and yeni is not None and len(yeni["Gunluk"]) == len(MEVCUT["Gunluk"]) + 1 and yeni["Gunluk"]["politika"].iloc[-1] == 34.5
     and yeni["Gunluk"]["politika"].iloc[-2] == 36.0, "çıkış 0; bir gün eklendi, politika faizi %34,5 (önceki gün %36)", f"kod {kod}")
red("AE ileri tarihli gün", "ileri tarihli gün var", boz=ad_, tarih="2026-12-05", suz=False)
# sınama günü süzgecinden kaçsın diye yalnız tablo tarihini ileri al
def af_(y):
    for it in y[HK][-1:]:
        it["Tarih"] = "04-12-2026"
    y[HK].insert(-1, {**copy.deepcopy(y[HK][-2]), "Tarih": "27-11-2026"})
kod, metin, yeni, degisti, _ = kos("AF yeni hafta (4 Aralık) yayımlandı → yazılır", boz=af_, tarih="2026-12-10")
sina(kod == 0 and yeni is not None and len(yeni["Haftalik"]) == len(MEVCUT["Haftalik"]) + 1, "çıkış 0; bir hafta eklendi", f"kod {kod}")

def ag_(y):
    sil(y, AK, "TP_BISPOLFAIZ_TUR", bicim="%Y-%m")
red("AG BIS aylık serisi hiç gelmiyor (kotasyon doğrulanamaz)", "politika serisi hiç gelmedi", boz=ag_)

# ── Net fonlamanın bileşimi (17.12.2026): parçalar toplamı ve fonlama − sterilizasyon = net denetimi ──
print("\n■ FB  fonlama bileşimi")
_gun = pd.to_datetime(["2026-12-14", "2026-12-15", "2026-12-16"])
_gl = pd.DataFrame({"tarih": _gun, "net_fonlama": [-170.9342, -354.3275, -540.4723]})
def _bil(degis=None, son=3):
    f = pd.DataFrame({"tarih": _gun, "fon_toplam": [436469.0, 382119.0, 186361.0], "fon_ihale": [0.0, 0.0, 0.0], "fon_repo": [436469.0, 382119.0, 186361.0],
                      "fon_depo": [0.0, 0.0, 0.0], "fon_glp": [None, None, None], "ster_toplam": [607403.2, 736446.6, 726833.3],
                      "ster_ihale": [606725.0, 735844.0, 725887.0], "ster_kot": [678.2, 602.6, 946.3], "ster_lik": [0.0, 0.0, 0.0]}).iloc[:son].copy()
    if degis:
        degis(f)
    eski = mod.yil_yil
    mod.yil_yil = lambda *a, **k: [f]
    try:
        return mod.fonlama_bilesimi(dt.date(2026, 12, 17), _gl), ""
    except ValueError as e:
        return None, str(e)
    finally:
        mod.yil_yil = eski
_b, _h = _bil()
sina(_b is not None and round(float(_b["fon_repo"].iloc[-1]), 1) == 186.4 and round(float(_b["ster_ihale"].iloc[-1]), 1) == 725.9 and float(_b["fon_glp"].iloc[-1]) == 0.0,
     "bileşim milyar TL'ye çevrilir, boş araç 0 sayılır", _h)
sina(_bil(lambda f: f.__setitem__("ster_toplam", f["ster_toplam"] + 5000))[0] is None, "fonlama − sterilizasyon ≠ net ise reddedilir")
sina("parçaları toplamı" in _bil(lambda f: (f.__setitem__("fon_repo", f["fon_repo"] - 9000)))[1], "parçalar toplamı tutmuyorsa reddedilir")
sina("geride" in _bil(son=2)[1] or "eksik" in _bil(son=2)[1], "son günü eksik bileşim reddedilir", _bil(son=2)[1])

# ── Gecelik repo işlem hacmi (17.12.2026) ──
_glh = pd.DataFrame({"tarih": _gun, "on_repo": [38.99, 38.99, 38.99]})
def _hac(deger, son=3):
    h = pd.DataFrame({"tarih": _gun, "repo_hacim": deger}).iloc[:son].copy()
    eski = mod.yil_yil
    mod.yil_yil = lambda *a, **k: [h]
    try:
        return mod.repo_hacmi(dt.date(2026, 12, 17), _glh), ""
    except ValueError as e:
        return None, str(e)
    finally:
        mod.yil_yil = eski
_h1 = _hac([1588403e6, 1530397e6, 1383114e6])[0]
sina(_h1 is not None and round(float(_h1["repo_hacim"].iloc[-1]), 1) == 1383.1, "işlem hacmi milyar TL'ye çevrilir")
sina(_hac([1588403e6, 1530397e6, 1383114e6], son=2)[0] is None, "son günü eksik işlem hacmi reddedilir")
sina(_hac([1588403e6, -5.0, 1383114e6])[0] is None, "negatif işlem hacmi reddedilir")

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
