#!/usr/bin/env python3
"""tcmb dogrudan alım/analitik_fetch.py 'ya hep ya hiç' sınaması. Gerçek EVDS yanıtları bir kez
alınıp kontrol/sinama/veri altına konur (yalnız veri); sonra ağ sahtelenir. Çıktı geçici dosyaya yazılır."""
import contextlib, copy, datetime as dt, importlib.util, io, json, os, re, shutil, sys, tempfile, time, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
from _ortak import KOK, KAYIT      # noqa: E402
SCR = KAYIT
spec = importlib.util.spec_from_file_location("analitik", KOK / "tcmb dogrudan alım" / "analitik_fetch.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import pandas as pd      # noqa: E402
import requests          # noqa: E402

GERCEK = KOK / "tcmb dogrudan alım" / "analitik_aktif.csv"
ONBELLEK = SCR / "analitik_yanitlar.json"
if not ONBELLEK.exists():
    assert os.environ.get("EVDS_API_KEY"), "EVDS_API_KEY ortamda yok"
    mod.KEY = os.environ["EVDS_API_KEY"]
    with contextlib.redirect_stdout(io.StringIO()):
        ONBELLEK.write_text(json.dumps({str(y): mod.fetch(f"01-01-{y}", f"31-12-{y}") for y in range(2016, 2027)}), encoding="utf-8")
YANIT = json.loads(ONBELLEK.read_text(encoding="utf-8"))
MEVCUT = pd.read_csv(GERCEK, parse_dates=["tarih"])
K = "TP_AB_A01"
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


def kos(ad, boz=None, tarih="2026-12-05", onceki=True, hata=False, suz=True):
    print(f"\n■ {ad}")
    d = Path(tempfile.mkdtemp(prefix="ana_"))
    out = d / "analitik_aktif.csv"
    if onceki is True:
        shutil.copy(GERCEK, out)
    elif onceki is not None and onceki is not False:
        onceki.to_csv(out, index=False, date_format="%Y-%m-%d")
    once = out.read_bytes() if out.exists() else None
    yanit = copy.deepcopy(YANIT)
    if boz:
        boz(yanit)
    sayac = {"istek": 0, "uyku": [], "yil": []}
    son = pd.Timestamp(tarih)

    def get(url, headers=None, timeout=None, **kw):
        sayac["istek"] += 1
        if hata:
            raise requests.exceptions.ConnectionError("sınama")
        y = re.search(r"startDate=\d\d-\d\d-(\d{4})", url).group(1)
        sayac["yil"].append(y)
        items = yanit.get(y, [])
        if suz:
            items = [i for i in items if pd.to_datetime(i["Tarih"], format="%d-%m-%Y", errors="coerce") is pd.NaT
                     or pd.to_datetime(i["Tarih"], format="%d-%m-%Y", errors="coerce") <= son]
        return Yanit(items)

    eski = (mod.OUT, requests.get, time.sleep, mod.bugun, mod.KEY)
    mod.OUT, requests.get, time.sleep, mod.KEY = out, get, (lambda s: sayac["uyku"].append(s)), "sinama"
    mod.bugun = lambda: dt.date.fromisoformat(tarih)
    tampon = io.StringIO()
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(tampon):
            kod = mod.main()
    finally:
        mod.OUT, requests.get, time.sleep, mod.bugun, mod.KEY = eski
    metin = tampon.getvalue()
    degisti = (out.read_bytes() if out.exists() else None) != once
    yeni = pd.read_csv(out, parse_dates=["tarih"]) if out.exists() else None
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
    return y is not None and len(y) == len(e) and (y["tarih"] == e["tarih"]).all() and ((y["aktif_bin_tl"] - e["aktif_bin_tl"]).abs() < 1e-3).all()


# kayıt, depodaki dosyadan yeni gün içerebilir: karşılaştırma tabanı = kayıttan kurulan tam seri
TAM = pd.DataFrame([{"tarih": pd.to_datetime(i["Tarih"], format="%d-%m-%Y"), "aktif_bin_tl": float(i[K])} for y in sorted(YANIT) for i in YANIT[y] if i.get(K) not in (None, "")])
print(f"kayıtlı yanıtlar: {len(YANIT)} yıl, {len(TAM)} dolu gözlem (son {TAM.tarih.max().date()}); depodaki dosya {len(MEVCUT)} gözlem (son {MEVCUT.tarih.max().date()})")
sina(ayni(TAM[TAM.tarih <= MEVCUT.tarih.max()].reset_index(drop=True), MEVCUT), "depodaki dosya, kaynağın bugünkü verisiyle birebir aynı (11 yıl)")

kod, metin, yeni, degisti, sayac = kos("A  bugünkü veri (son iki yıl yeniden çekilir)")
sina(kod == 0 and ayni(yeni, TAM) and sayac["yil"] == ["2025", "2026"], "çıkış 0; seri tam; yalnız 2025 ve 2026 çekildi", f"kod {kod} {sayac['yil']}")

def b_(y):
    y["2025"] = []
s = red("B  2025 penceresi boş dönüyor (eskiden 2025 dosyadan düşer, çıkış 0 olurdu)", "EVDS boş yanıt verdi (TP.AB.A01, 01-01-2025", boz=b_)
sina(s["uyku"] == [5, 10], "3 deneme, 5 ve 10 sn bekleme", str(s))

def c_(y):
    y["2026"] = []
red("C  2026 penceresi boş dönüyor (eskiden seri 2025 sonunda biterdi)", "EVDS boş yanıt verdi (TP.AB.A01, 01-01-2026", boz=c_)

def d_(y):
    for it in y["2026"]:
        it[K] = None
red("D  2026 penceresinde bütün değerler boş", "2026 penceresinde hiç dolu gözlem yok", boz=d_)

def e_(y):
    y["2026"] = [i for i in y["2026"] if i["Tarih"][3:5] not in ("05", "06")]
red("E  2026 penceresi kırpık (Mayıs–Haziran yok)", "günlük boşluk", boz=e_)

def f_(y):
    y["2026"] = [i for i in y["2026"] if pd.to_datetime(i["Tarih"], format="%d-%m-%Y") <= pd.Timestamp("2026-11-10")]
red("F  kaynak üç haftadır yeni gün vermiyor (önceki dosya yok)", "seri bayat", boz=f_, onceki=False)
def g_(y):
    y["2026"] = [i for i in y["2026"] if pd.to_datetime(i["Tarih"], format="%d-%m-%Y") <= pd.Timestamp("2026-12-01")]
red("G  kaynak iki gün geride, önceki dosyada o günler var", "önceki dosyadan", boz=g_)

def h_(y):
    y["2026"][20]["Tarih"] = "2026/01/29"
red("H  bir kaydın tarih biçimi farklı (eskiden sessizce atılırdı)", "tarihi çözülemeyen kayıt", boz=h_)
red("I  bağlantı hatası", "EVDS verisi çekilemedi", hata=True)

def j_(y):
    y["2026"][-3][K] = "0"
red("J  bir günde değer sıfır", "artı olmayan değer", boz=j_)

kod, metin, yeni, degisti, sayac = kos("K  önceki dosya yok (ilk kurulum) → 2016'dan itibaren hepsi çekilir", onceki=False)
sina(kod == 0 and ayni(yeni, TAM) and len(sayac["yil"]) == 11, "çıkış 0; 11 yıl çekildi, seri tam", f"kod {kod} {sayac['yil']}")

def l_(y):
    for t in pd.bdate_range(TAM.tarih.max() + pd.Timedelta(days=1), "2026-12-31"):
        y["2026"].append({"Tarih": t.strftime("%d-%m-%Y"), K: YANIT["2026"][-1][K] or "11738270000"})
kod, metin, yeni, degisti, sayac = kos("L  3 Ocak 2027: 2027 penceresi henüz boş → yazılır", boz=l_, tarih="2027-01-03")
sina(kod == 0 and yeni is not None and str(yeni.tarih.max())[:10] == "2026-12-31" and sayac["yil"][:2] == ["2026", "2027"], "çıkış 0; seri 31.12.2026'da bitiyor", f"kod {kod} {sayac['yil']}")
red("M  20 Ocak 2027: 2027 penceresi hâlâ boş", "EVDS boş yanıt verdi (TP.AB.A01, 01-01-2027", boz=l_, tarih="2027-01-20")

def n_(y):
    y["2026"].append({"Tarih": "09-12-2026", K: "11800000000"})
red("N  ileri tarihli gün", "ileri tarihli gün var", boz=n_, suz=False)
kod, metin, yeni, degisti, _ = kos("O  yeni gün geldi → yazılır", boz=n_, tarih="2026-12-10")
sina(kod == 0 and yeni is not None and len(yeni) == len(TAM) + 1 and yeni["aktif_bin_tl"].iloc[-1] == 11800000000, "çıkış 0; bir gün eklendi", f"kod {kod}")

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
