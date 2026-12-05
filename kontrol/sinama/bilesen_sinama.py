#!/usr/bin/env python3
"""cari acik/cari_bilesen_fetch.py 'ya hep ya hiç' sınaması. Gerçek EVDS yanıtları bir kez alınıp
scratch'e konur (yalnız veri); sonra ağ sahtelenir. Çıktı geçici dosyaya yazılır."""
import contextlib, copy, datetime as dt, importlib.util, io, json, os, re, shutil, sys, tempfile, time, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
from _ortak import KOK, KAYIT      # noqa: E402
SCR = KAYIT
spec = importlib.util.spec_from_file_location("bilesen", KOK / "cari acik" / "cari_bilesen_fetch.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import pandas as pd      # noqa: E402
import requests          # noqa: E402

GERCEK = KOK / "cari acik" / "cari_bilesen.xlsx"
ONBELLEK = SCR / "bilesen_yanitlar.json"


def anahtar(url):
    m = re.search(r"series=([^&]+)&startDate=\d\d-\d\d-(\d{4})", url)
    return f"{m.group(1)}|{m.group(2)}"


if not ONBELLEK.exists():
    assert os.environ.get("EVDS_API_KEY"), "EVDS_API_KEY ortamda yok"
    kayit, gercek_get = {}, requests.get

    def kaydet(url, **kw):
        r = gercek_get(url, **kw)
        r.raise_for_status()
        kayit[anahtar(url)] = r.json().get("items") or []
        return r

    mod.KEY, requests.get = os.environ["EVDS_API_KEY"], kaydet
    d0 = Path(tempfile.mkdtemp(prefix="bil0_"))
    shutil.copy(GERCEK, d0 / "cari_bilesen.xlsx")
    mod.OUT = d0 / "cari_bilesen.xlsx"
    with contextlib.redirect_stdout(io.StringIO()):
        mod.main()
    requests.get = gercek_get
    shutil.rmtree(d0, ignore_errors=True)
    ONBELLEK.write_text(json.dumps(kayit), encoding="utf-8")
YANIT = json.loads(ONBELLEK.read_text(encoding="utf-8"))
AYLIK_K = next(k for k in YANIT if "HARICCARIACIK" in k)
GSYH_K = next(k for k in YANIT if "GSYIH" in k)
MEVCUT_A = pd.read_excel(GERCEK, sheet_name="Aylik")
MEVCUT_C = pd.read_excel(GERCEK, sheet_name="Ceyrek")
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
        return {"items": self._i} if self._i is not None else {"hata": "x"}


def kos(ad, boz=None, tarih="2026-12-05", onceki=True, eski_surum=False):
    """boz: {anahtar: items} sözlüğünü değiştirir. → (kod, çıktı, (aylık, çeyrek) ya da None, değişti mi, sayaç)"""
    print(f"\n■ {ad}")
    d = Path(tempfile.mkdtemp(prefix="bil_"))
    out = d / "cari_bilesen.xlsx"
    if onceki is True:
        shutil.copy(GERCEK, out)
    elif onceki is not None and onceki is not False:
        with pd.ExcelWriter(out) as w:
            onceki[0].to_excel(w, sheet_name="Aylik", index=False); onceki[1].to_excel(w, sheet_name="Ceyrek", index=False)
    once = out.read_bytes() if out.exists() else None
    yanit = copy.deepcopy(YANIT)
    if boz:
        boz(yanit)
    sayac = {"istek": 0, "uyku": []}

    def get(url, headers=None, timeout=None, **kw):
        sayac["istek"] += 1
        assert "key" not in url.lower().split("series=")[0]
        k = anahtar(url)
        return Yanit(yanit.get(k, []))

    eski = (mod.OUT, requests.get, time.sleep, mod.bugun_tarih, mod.KEY)
    mod.OUT, requests.get, time.sleep, mod.KEY = out, get, (lambda s: sayac["uyku"].append(s)), "sinama"
    mod.bugun_tarih = lambda: dt.date.fromisoformat(tarih)
    tampon, kod = io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(tampon):
            try:
                mod.main()
            except Exception as e:
                print(f"HATA: {e}")
                kod = 1
    finally:
        mod.OUT, requests.get, time.sleep, mod.bugun_tarih, mod.KEY = eski
    metin = tampon.getvalue()
    degisti = (out.read_bytes() if out.exists() else None) != once
    yeni = (pd.read_excel(out, sheet_name="Aylik"), pd.read_excel(out, sheet_name="Ceyrek")) if out.exists() else None
    shutil.rmtree(d, ignore_errors=True)
    for s in metin.splitlines():
        if s.startswith("HATA") or "UYARI" in s:
            print("      " + s.strip()[:230])
    return kod, metin, yeni, degisti, sayac


def red(ad, aranan, **kw):
    kod, metin, yeni, degisti, sayac = kos(ad, **kw)
    sina(kod == 1 and not degisti, "çıkış 1, dosya değişmedi", f"kod {kod}, değişti {degisti}")
    sina(aranan in metin, f"hata nedeni söyleniyor ('{aranan}')", metin[-250:])
    return sayac


def ayni(y, e):
    if y is None or list(y.columns) != list(e.columns) or len(y) != len(e):
        return False
    for c in e.columns:
        if "tarih" in c:
            if not (pd.to_datetime(y[c]).fillna(pd.Timestamp(0)) == pd.to_datetime(e[c]).fillna(pd.Timestamp(0))).all():
                return False
        elif not ((y[c] - e[c]).abs().fillna(0) < 1e-9).all() or not (y[c].isna() == e[c].isna()).all():
            return False
    return True


print(f"kayıtlı yanıtlar: {len(YANIT)} istek; depodaki dosya {len(MEVCUT_A)} ay / {len(MEVCUT_C)} çeyrek")

kod, metin, yeni, degisti, sayac = kos("A  bugünkü veri")
sina(kod == 0 and yeni is not None and ayni(yeni[0], MEVCUT_A) and ayni(yeni[1], MEVCUT_C), "çıkış 0; iki sayfa da depodaki dosyayla birebir aynı", f"kod {kod}")
print(f"      istek sayısı {sayac['istek']}")

# B) 2026 kur penceresi boş (200, kayıt yok) — eski sürümde oran sessizce yanlış çıkardı
def b_(y):
    y["TP.DK.USD.A|2026"] = []
s = red("B  2026 USD/TL penceresi boş dönüyor", "EVDS boş yanıt verdi (TP.DK.USD.A, 01-01-2026", boz=b_)
sina(s["uyku"] == [5, 10], "3 deneme")
L = MEVCUT_A.iloc[-1]
g25 = MEVCUT_C[pd.to_datetime(MEVCUT_C.tarih) == "2025-12-31"]["gsyh_4c_usd"].iloc[0]
print(f"      (eski sürüm olsaydı: Eylül 2026 cari/GSYH %{L['cari_12'] / g25 * 100:.2f} — doğrusu %{L['cari_gsyh']:.2f}; payda 2025 sonunun GSYH'si olurdu)")

def c_(y):
    y["TP.DK.USD.A|2019"] = []
red("C  2019 USD/TL penceresi boş dönüyor", "EVDS boş yanıt verdi (TP.DK.USD.A, 01-01-2019", boz=c_)

def d_(y):
    y["TP.DK.USD.A|2026"] = [i for i in y["TP.DK.USD.A|2026"] if not (i["Tarih"][3:5] in ("07", "08") or (i["Tarih"][3:5] == "09" and int(i["Tarih"][:2]) > 10))]
red("D  2026 kur penceresi yarım geliyor (3. çeyrekte birkaç gün)", "kur gözlemi eksik çeyrek: 2026Q3", boz=d_)

def e_(y):
    y[AYLIK_K][-1]["TP_HARICCARIACIK_K7"] = None
red("E  son ayda enerji dengesi boş", "boş hücre: 09.2026 (enerji)", boz=e_)

def f_(y):
    y[AYLIK_K] = []
red("F  aylık seriler boş dönüyor", "EVDS boş yanıt verdi (TP.HARICCARIACIK", boz=f_)

def g_(y):
    y[GSYH_K] = []
red("G  GSYH serisi boş dönüyor", "EVDS boş yanıt verdi (TP.GSYIH20", boz=g_)

def h_(y):
    y[GSYH_K] = [i for i in y[GSYH_K] if i["Tarih"] != "2025-Q2"]
red("H  GSYH'de 2025-Q2 yok", "GSYH çeyrekleri kesintili", boz=h_)

def i_(y):
    y[AYLIK_K] = [i for i in y[AYLIK_K] if i["Tarih"] != "2026-4"]
red("I  aylık seride Nisan 2026 yok", "aylık dizi kesintili (eksik: 04.2026)", boz=i_)

def j_(y):
    y[AYLIK_K][-1]["TP_HARICCARIACIK_K10"] = str(float(y[AYLIK_K][-1]["TP_HARICCARIACIK_K10"]) + 250)
red("J  son ayda bileşenler toplamı cari dengeyi tutmuyor", "cari ≠ altın + enerji + diğer: 09.2026", boz=j_)

def k_(y):
    y[AYLIK_K] = y[AYLIK_K][:-1]
red("K  kaynak bir ay geride, önceki dosyada Eylül var", "önceki dosyadan (09.2026) eski", boz=k_)

def l_(y):
    y[GSYH_K] = y[GSYH_K][:-1]
red("L  GSYH bir çeyrek geride, önceki dosyada 2026-Q3 var", "son GSYH çeyreği", boz=l_)

def m_(y):
    y[GSYH_K] = y[GSYH_K][:-3]
red("M  GSYH üç çeyrek geride (önceki dosya yok) → payda çok eski", "GSYH dönemi çok eski", boz=m_, onceki=None)

# N) yeni yılın ilk günleri: 2027 kur penceresi henüz boş → olağan
kod, metin, yeni, degisti, _ = kos("N  3 Ocak 2027: 2027 kur penceresi henüz boş → yazılır", tarih="2027-01-03")
sina(kod == 0 and ayni(yeni[0], MEVCUT_A) and ayni(yeni[1], MEVCUT_C), "çıkış 0, tablolar aynı", f"kod {kod}")
# O) 20 Ocak'ta hâlâ boşsa hata
red("O  20 Ocak 2027: 2027 kur penceresi hâlâ boş", "EVDS boş yanıt verdi (TP.DK.USD.A, 01-01-2027", tarih="2027-01-20")

def p_(y):
    y[AYLIK_K].append({"Tarih": "2026-10", "TP_HARICCARIACIK_K1": "1450", "TP_HARICCARIACIK_K4": "-900", "TP_HARICCARIACIK_K7": "-4200", "TP_HARICCARIACIK_K10": "6550"})
kod, metin, yeni, degisti, _ = kos("P  Ekim verisi yayımlandı → yazılır", boz=p_, tarih="2026-12-15")
sina(kod == 0 and len(yeni[0]) == len(MEVCUT_A) + 1 and abs(yeni[0].iloc[-1]["cari_12"] - (MEVCUT_A["cari"].iloc[-11:].sum() + 1.45)) < 1e-9
     and str(yeni[0].iloc[-1]["gsyh_tarih"])[:10] == "2026-09-30", "çıkış 0; 226 ay, 12 aylık toplam doğru, GSYH dönemi 2026-Q3", f"kod {kod}")
red("R  içinde bulunulan ayın verisi var", "ileri veri", boz=p_, tarih="2026-10-25")

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
