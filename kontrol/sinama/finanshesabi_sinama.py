#!/usr/bin/env python3
"""cari acik/finans_hesabi_fetch.py 'ya hep ya hiç' sınaması. Ağ kullanılmaz: yapay aylık EVDS yanıtı
kurulur; çıktılar geçici klasöre yazılır."""
import contextlib, copy, datetime as dt, importlib.util, io, sys, tempfile, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
from _ortak import KOK      # noqa: E402
spec = importlib.util.spec_from_file_location("finans_hesabi_fetch", KOK / "cari acik" / "finans_hesabi_fetch.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import pandas as pd      # noqa: E402

sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


def kayit(t, i):
    d = {"cari": -3000 + i, "nhn": -500, "pv_toplam": 1200, "pv_hukumet": 0, "pv_banka": 200, "pv_diger": 1000, "mevduat": 50,
         "gayrimenkul": 150, "kripto": (-80 if t >= pd.Timestamp(2021, 1, 1) else None), "bk_kul": 3000, "bk_odeme": 2000,
         "ds_kul": 2500, "ds_odeme": 1250}
    it = {"Tarih": f"{t.year}-{t.month}"}
    for k, ad in mod.SERI.items():
        it[k.replace(".", "_")] = d[ad]
    return it


AYLAR = pd.date_range("2010-01-01", "2026-10-01", freq="MS")
ITEMS = [kayit(t, i) for i, t in enumerate(AYLAR)]
K = {ad: k.replace(".", "_") for k, ad in mod.SERI.items()}


def kos(ad, items=None, tarih="2026-12-24", onceki=None):
    print(f"\n{ad}")
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "finans_hesabi.xlsx"
        if onceki is not None:
            with pd.ExcelWriter(out) as w:
                onceki.to_excel(w, sheet_name="Aylik", index=False)
        mod.OUT = out; mod.KEY = "sınama"
        mod.fetch = lambda *a, **k: copy.deepcopy(ITEMS if items is None else items)
        mod.bugun_tarih = lambda: dt.date.fromisoformat(tarih)
        once = out.read_bytes() if out.exists() else None
        buf = io.StringIO(); kod = 0
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            try:
                mod.main()
            except SystemExit as e:
                kod = e.code or 0
            except Exception as e:
                kod = 1; print(f"HATA: {e}")
        yeni = pd.read_excel(out, sheet_name="Aylik") if out.exists() else None
        degisti = (out.read_bytes() if out.exists() else None) != once
        return kod, buf.getvalue(), yeni, degisti


def red(ad, ibare, **kw):
    onceki = kw.pop("onceki", TEMIZ)
    kod, metin, yeni, degisti = kos(ad, onceki=onceki, **kw)
    sina(kod == 1 and ibare in metin, f"reddedildi ('{ibare}')", metin[-200:])
    sina(not degisti, "önceki dosya değişmedi")


def degis(ay, **alan):
    x = copy.deepcopy(ITEMS)
    for it in x:
        if it["Tarih"] == ay:
            for a, v in alan.items():
                it[K[a]] = v
    return x


# A) temiz koşu
kod, metin, TEMIZ, degisti = kos("A  temiz yanıt")
sina(kod == 0 and "BAŞARILI" in metin, "çıkış 0", metin[-200:])
sina(TEMIZ is not None and len(TEMIZ) == len(AYLAR) and str(TEMIZ["tarih"].iloc[-1])[:7] == "2026-10", "202 ay, son ay 10.2026")
sina(TEMIZ["kripto"].iloc[0] == 0 and TEMIZ["kripto"].iloc[-1] == -80, "kripto 2021 öncesi 0, sonrası veri")
sina("bankalar %150" in metin and "diğer sektörler %200" in metin, "çevirme oranı özeti (150 / 200)", metin[-300:])
# B) boş hücre
red("B  son ayda cari boş", "boş hücre", items=degis("2026-10", cari=None))
red("B2 2022'de kripto boş", "boş hücre", items=degis("2022-5", kripto=None))
# C) eksik ay
red("C  aradan bir ay eksik", "aylık dizi kesintili", items=[i for i in ITEMS if i["Tarih"] != "2025-3"])
# D) özdeşlik
red("D  portföy toplamı kesimlerle tutmuyor", "portföy varlık edinimi", items=degis("2026-9", pv_toplam=5000))
# E) işaret
red("E  geri ödeme eksi işaretli", "eksi değer", items=degis("2026-8", bk_odeme=-2000))
# F) ileri tarih / eski veri
red("F  içinde bulunulan ayın verisi var", "ileri veri", tarih="2026-10-20")
red("F2 son ay çok eski", "çok eski", tarih="2027-06-01")
# G) geriye gitmez
red("G  yeni veri önceki dosyadan eski", "önceki dosyadan", items=ITEMS[:-1], tarih="2026-12-24")
# H) sonda tümüyle boş ay yok sayılır
bos = {"Tarih": "2026-11", **{k.replace(".", "_"): None for k in mod.SERI}}
kod, metin, yeni, degisti = kos("H  sonda tümüyle boş Kasım kaydı", items=ITEMS + [bos], onceki=TEMIZ)
sina(kod == 0 and len(yeni) == len(AYLAR), "çıkış 0, boş ay alınmadı", metin[-200:])
# I) bozuk tarih, kısa dizi
red("I  çeyreklik tarih biçimi", "beklenmeyen tarih biçimi", items=[{**ITEMS[0], "Tarih": "2026-Q3"}])
red("I2 yalnız 24 ay geliyor", "yalnız 24 ay", items=ITEMS[-24:], onceki=None)

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
