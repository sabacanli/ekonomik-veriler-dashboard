#!/usr/bin/env python3
"""yabanci para hareketi/dth_fetch.py 'ya hep ya hiç' sınaması. Gerçek EVDS yanıtı bir kez alınıp
scratch'e konur (yalnız veri); sonra ağ sahtelenir. Çıktı geçici dosyaya yazılır."""
import contextlib, copy, importlib.util, io, json, os, shutil, sys, tempfile, time, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
from _ortak import KOK, KAYIT      # noqa: E402
SCR = KAYIT
spec = importlib.util.spec_from_file_location("dth", KOK / "yabanci para hareketi" / "dth_fetch.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import pandas as pd      # noqa: E402
import requests          # noqa: E402

GERCEK = KOK / "yabanci para hareketi" / "dth.xlsx"
ONBELLEK = SCR / "dth_items.json"
if not ONBELLEK.exists():
    assert os.environ.get("EVDS_API_KEY"), "EVDS_API_KEY ortamda yok"
    mod.API_KEY = os.environ["EVDS_API_KEY"]
    with contextlib.redirect_stdout(io.StringIO()):
        ONBELLEK.write_text(json.dumps(mod.fetch_items()), encoding="utf-8")
ITEMS = json.loads(ONBELLEK.read_text(encoding="utf-8"))
MEVCUT = pd.read_excel(GERCEK, sheet_name="Haftalik")
K = "TP_HPBITABLO5_"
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
    d = Path(tempfile.mkdtemp(prefix="dth_"))
    out = d / "dth.xlsx"
    if onceki:
        shutil.copy(GERCEK, out)
    once = out.read_bytes() if out.exists() else None
    sayac = {"istek": 0, "uyku": []}

    def get(url, headers=None, timeout=None, **kw):
        sayac["istek"] += 1
        if isinstance(yanit, Exception):
            raise yanit
        return yanit if yanit is not None else Yanit({"items": ITEMS if items is None else items})

    eski = (mod.OUT, requests.get, time.sleep, mod.bugun)
    mod.OUT, requests.get, time.sleep, mod.bugun = out, get, (lambda s: sayac["uyku"].append(s)), (lambda: pd.Timestamp(tarih))
    tampon, kod = io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(tampon):
            try:
                mod.main()
            except Exception as e:
                print(f"HATA: {e}")
                kod = 1
    finally:
        mod.OUT, requests.get, time.sleep, mod.bugun = eski
    metin = tampon.getvalue()
    degisti = (out.read_bytes() if out.exists() else None) != once
    yeni = pd.read_excel(out, sheet_name="Haftalik") if out.exists() else None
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
    return y is not None and list(y.columns) == list(e.columns) and len(y) == len(e) and (pd.to_datetime(y["tarih"]) == pd.to_datetime(e["tarih"])).all() \
        and all(((y[c] - e[c]).abs() < 1e-6).all() for c in e.columns if c != "tarih")


print(f"gerçek yanıt: {len(ITEMS)} kayıt, son {ITEMS[-1]['Tarih']}; depodaki dosya {len(MEVCUT)} hafta")
kod, metin, yeni, degisti, sayac = kos("A  bugünkü veri")
sina(kod == 0 and ayni(yeni, MEVCUT), "çıkış 0; tablo depodaki dosyayla birebir aynı (622 hafta)", f"kod {kod}")

x = copy.deepcopy(ITEMS); x[-1][K + "4"] = None
red("B  son haftada euro mevduat boş (eskiden döviz toplamı eksik para birimiyle yazılırdı)", "boş hücre: 27.11.2026 (gk_eur)", items=x)
x = copy.deepcopy(ITEMS)
for it in x:
    it.pop(K + "3", None)
red("C  dolar mevduat serisi hiç gelmiyor", "boş hücre", items=x)
x = copy.deepcopy(ITEMS); x[-1][K + "7"] = str(float(x[-1][K + "7"]) + 300)
red("D  son haftada toplam ≠ gerçek + tüzel (eskiden yalnız ekrana yazılırdı, dosya yine kaydedilirdi)", "toplam ≠ gerçek + tüzel: 27.11.2026", items=x)
x = copy.deepcopy(ITEMS); x[-2][K + "6"] = str(float(x[-2][K + "6"]) - 80)
red("E  bir önceki haftada gerçek kişiler kırılımı tutmuyor", "gerçek kişiler ≠ USD + EUR + diğer + kıymetli maden: 20.11.2026", items=x)
red("F  aradan bir hafta eksik", "haftalık dizi kesintili", items=[i for i in ITEMS if i["Tarih"] != "13-11-2026"])
x = copy.deepcopy(ITEMS); x[-4][K + "1"] = None
red("G  üç hafta önce toplam boş (eskiden o hafta sessizce atılırdı)", "boş hücre", items=x)
s = red("H  EVDS boş yanıt veriyor", "yanıtta kayıt yok", yanit=Yanit({"items": []}))
sina(s["istek"] == 3 and s["uyku"] == [5, 10], "3 deneme, 5 ve 10 sn bekleme", str(s))
red("I  bağlantı hatası", "EVDS verisi çekilemedi", yanit=requests.exceptions.ConnectionError("sınama"))
red("J  kaynak bir hafta geride, önceki dosyada o hafta var", "önceki dosyadan", items=ITEMS[:len(ITEMS) - 1 - sum(1 for i in ITEMS[-3:] if i.get(K + "1") in (None, ""))])
x = copy.deepcopy(ITEMS); x[10]["Tarih"] = "2015/03/13"
red("K  bir kaydın tarih biçimi farklı", "tarihi çözülemeyen 1 kayıt", items=x)
bos_hafta = {"Tarih": "04-12-2026", **{k: None for k in ITEMS[-1] if k.startswith(K)}}
dolu_son = [i for i in ITEMS if i.get(K + "1") not in (None, "")]
kod, metin, yeni, degisti, _ = kos("L  sonda tümüyle boş hafta (henüz yayımlanmamış) → yok sayılır", items=dolu_son + [bos_hafta])
sina(kod == 0 and ayni(yeni, MEVCUT), "çıkış 0, tablo aynı", f"kod {kod}")
yeni_hafta = copy.deepcopy(dolu_son[-1]); yeni_hafta["Tarih"] = "04-12-2026"
kod, metin, yeni, degisti, _ = kos("M  yeni hafta yayımlandı → yazılır", items=dolu_son + [yeni_hafta], tarih="2026-12-10")
sina(kod == 0 and yeni is not None and len(yeni) == len(MEVCUT) + 1 and str(yeni["tarih"].max())[:10] == "2026-12-04", "çıkış 0; 623 hafta", f"kod {kod}")
red("N  ileri tarihli hafta", "ileri tarihli hafta", items=dolu_son + [yeni_hafta], tarih="2026-12-01")
kod, metin, yeni, degisti, _ = kos("O  önceki dosya yok (ilk kurulum)", onceki=False)
sina(kod == 0 and ayni(yeni, MEVCUT), "çıkış 0")

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
