#!/usr/bin/env python3
"""cari acik/odemeler_dengesi_fetch.py 'ya hep ya hiç' sınaması. Gerçek EVDS yanıtı bir kez alınıp
scratch'e konur (yalnız veri); sonra ağ sahtelenir. Çıktılar geçici klasöre yazılır."""
import contextlib, copy, importlib.util, io, json, os, shutil, sys, tempfile, time, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
from _ortak import KOK, KAYIT      # noqa: E402
SCR = KAYIT
spec = importlib.util.spec_from_file_location("odm", KOK / "cari acik" / "odemeler_dengesi_fetch.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import pandas as pd      # noqa: E402
import requests          # noqa: E402

ONBELLEK = SCR / "odemeler_items.json"
if not ONBELLEK.exists():
    assert os.environ.get("EVDS_API_KEY"), "EVDS_API_KEY ortamda yok"
    mod.API_KEY = os.environ["EVDS_API_KEY"]
    ONBELLEK.write_text(json.dumps(mod.fetch_monthly_data()), encoding="utf-8")
ITEMS = json.loads(ONBELLEK.read_text(encoding="utf-8"))
HAM = pd.read_excel(KOK / "cari acik" / "odemeler_dengesi_raw.xlsx")
TABLO = pd.read_excel(KOK / "cari acik" / "odemeler_dengesi_tablo.xlsx")
DOSYA = ["odemeler_dengesi_raw.xlsx", "odemeler_dengesi_tablo.xlsx"]
K = "TP_ODEAYRSUNUM6_"
sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


class Yanit:
    def __init__(self, govde):
        self._g, self.status_code = govde, 200

    def raise_for_status(self):
        pass

    def json(self):
        return self._g


def kos(ad, items=None, tarih="2026-12-05", yanit=None, onceki=True):
    print(f"\n■ {ad}")
    d = Path(tempfile.mkdtemp(prefix="odm_"))
    if onceki:
        for f in DOSYA:
            shutil.copy(KOK / "cari acik" / f, d / f)
    once = {f.name: f.read_bytes() for f in d.iterdir()}
    sayac = {"istek": 0, "uyku": []}

    def get(url, headers=None, timeout=None, **kw):
        sayac["istek"] += 1
        if isinstance(yanit, Exception):
            raise yanit
        return yanit if yanit is not None else Yanit({"items": ITEMS if items is None else items})

    eski = (mod.OUT_DIR, requests.get, time.sleep, mod.bugun)
    mod.OUT_DIR, requests.get, time.sleep, mod.bugun = d, get, (lambda s: sayac["uyku"].append(s)), (lambda: pd.Timestamp(tarih))
    tampon, kod = io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(tampon):
            try:
                mod.main()
            except Exception as e:
                print(f"HATA: {e}")
                kod = 1
    finally:
        mod.OUT_DIR, requests.get, time.sleep, mod.bugun = eski
    metin = tampon.getvalue()
    degisti = {f.name: f.read_bytes() for f in d.iterdir()} != once
    yeni = (pd.read_excel(d / DOSYA[0]), pd.read_excel(d / DOSYA[1])) if (d / DOSYA[0]).exists() else (None, None)
    shutil.rmtree(d, ignore_errors=True)
    for s in metin.splitlines():
        if s.startswith("HATA") or "UYARI" in s:
            print("      " + s.strip()[:220])
    return kod, metin, yeni, degisti, sayac


def red(ad, aranan, **kw):
    kod, metin, yeni, degisti, sayac = kos(ad, **kw)
    sina(kod == 1 and not degisti, "çıkış 1, hiçbir dosya değişmedi", f"kod {kod}, değişti {degisti}")
    sina(aranan in metin, f"hata nedeni söyleniyor ('{aranan}')", metin[-250:])
    return sayac


def ayni_tablo(y, e):
    if y is None or list(y.columns) != list(e.columns) or len(y) != len(e):
        return False
    return all((y[c].astype(str) == e[c].astype(str)).all() if c == "Kalem" else ((y[c] - e[c]).abs() < 1e-6).all() for c in e.columns)


def ayni_ham(y, e):
    kol = [c for c in e.columns if c not in ("Tarih", "Tarih_dt")]
    return y is not None and len(y) == len(e) and list(y["Tarih"]) == list(e["Tarih"]) and all(((y[c] - e[c]).abs() < 1e-6).all() for c in kol) \
        and (pd.to_datetime(y["Tarih_dt"]) == pd.to_datetime(e["Tarih_dt"])).all() and list(y.columns) == list(e.columns)


print(f"gerçek yanıt: {len(ITEMS)} ay, son {ITEMS[-1]['Tarih']}; depodaki ham dosya {len(HAM)} ay")

kod, metin, (ham, tablo), degisti, sayac = kos("A  bugünkü veri")
sina(kod == 0 and ayni_ham(ham, HAM), "çıkış 0; ham tablo depodakiyle aynı (201 ay, sütunlar dahil)", f"kod {kod}")
sina(ayni_tablo(tablo, TABLO), "özet tablo depodakiyle birebir aynı (18 satır × 6 sütun)")

x = copy.deepcopy(ITEMS); x[-1][K + "Q18"] = None
red("B  son ayda altın ihracatı boş (eskiden 0 yazılırdı)", "boş hücre: 09.2026 (Altın İhracatı)", items=x)
x = copy.deepcopy(ITEMS); x[-1].pop(K + "Q92")
red("C  son ayda ikincil gelir serisi hiç yok", "boş hücre: 09.2026 (İkincil Gelir Dengesi)", items=x)
x = copy.deepcopy(ITEMS)
for it in x:
    it.pop(K + "Q43", None)
red("D  seyahat gideri serisi hiçbir ayda gelmiyor", "boş hücre", items=x)
red("E  Mart 2026 kaydı yok (eskiden '12 aylık' 13 aya yayılırdı)", "aylık dizi kesintili (eksik: 03.2026)", items=[i for i in ITEMS if i["Tarih"] != "2026-3"])
x = copy.deepcopy(ITEMS); x[-1][K + "Q4"] = str(float(x[-1][K + "Q4"]) + 500)
red("F  son ayda dış ticaret dengesi öbür kalemlerle tutmuyor", "özdeşlik tutmuyor", items=x)
x = copy.deepcopy(ITEMS); x[-3][K + "Q21"] = str(float(x[-3][K + "Q21"]) - 90)
red("G  iki ay önce hizmet geliri tutarsız", "özdeşlik tutmuyor (hizmetler = gelir − gider): 07.2026", items=x)
s = red("H  EVDS boş yanıt veriyor", "yanıtta kayıt yok", yanit=Yanit({"items": []}))
sina(s["istek"] == 3 and s["uyku"] == [5, 10], "3 deneme")
red("I  bağlantı hatası", "EVDS verisi alınamadı", yanit=requests.exceptions.ConnectionError("sınama"))
red("J  kaynak bir ay geride (Ağustos'ta bitiyor), önceki dosyada Eylül var", "önceki dosyadan", items=ITEMS[:-1])
kod, metin, (ham, tablo), degisti, _ = kos("K  sonda tümüyle boş Ekim kaydı (henüz yayımlanmamış) → yok sayılır",
                                           items=ITEMS + [{"Tarih": "2026-10", **{k: None for k in ITEMS[-1] if k.startswith(K)}}], tarih="2026-12-10")
sina(kod == 0 and ayni_ham(ham, HAM) and ayni_tablo(tablo, TABLO), "çıkış 0, tablolar aynı", f"kod {kod}")
yeni_ay = copy.deepcopy(ITEMS[-1]); yeni_ay["Tarih"] = "2026-10"
kod, metin, (ham, tablo), degisti, _ = kos("L  Ekim verisi yayımlandı → yazılır", items=ITEMS + [yeni_ay], tarih="2026-12-15")
sina(kod == 0 and ham is not None and len(ham) == len(HAM) + 1 and "İlk 10 Ay (Cari)" in tablo.columns and not tablo.drop(columns=["Kalem", "_level"]).isna().any().any(),
     "çıkış 0; 202 ay, 'İlk 10 Ay' sütunları, boş hücre yok", f"kod {kod}")
red("M  içinde bulunulan ayın verisi var", "ileri veri", items=ITEMS + [yeni_ay], tarih="2026-10-20")
red("N  yanıt çeyreklik biçimde", "beklenmeyen tarih biçimi", items=[{**ITEMS[0], "Tarih": "2010-Q1"}] + ITEMS[1:])
kod, metin, (ham, tablo), degisti, _ = kos("O  önceki dosya yok (ilk kurulum)", onceki=False)
sina(kod == 0 and ayni_ham(ham, HAM), "çıkış 0")

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
