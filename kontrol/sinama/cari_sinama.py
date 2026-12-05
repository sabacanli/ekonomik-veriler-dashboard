#!/usr/bin/env python3
"""cari acik/evds_fetch.py 'yalnız tamamlanmış çeyrek' sınaması. Ağ kullanılmaz: daha önce
alınmış gerçek aylık EVDS yanıtı (yalnız veri) okunur; çıktılar geçici klasöre yazılır."""
import contextlib, copy, importlib.util, io, json, shutil, sys, tempfile, time, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
from _ortak import KOK, KAYIT      # noqa: E402
SCR = KAYIT
spec = importlib.util.spec_from_file_location("evds_fetch", KOK / "cari acik" / "evds_fetch.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import pandas as pd      # noqa: E402
import requests          # noqa: E402

ITEMS = json.loads((SCR / "cari_aylik_items.json").read_text(encoding="utf-8"))
CEYREK_ITEMS = json.loads((SCR / "cari_ceyrek_items.json").read_text(encoding="utf-8"))
MEVCUT = pd.read_excel(KOK / "cari acik" / "cari_acik_son.xlsx")
K1, K2, K3 = "TP_ODEAYRSUNUM6_Q1", "TP_ODEAYRSUNUM6_Q101", "TP_ODEAYRSUNUM6_Q210"
sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


class Yanit:
    def __init__(self, govde, kod=200):
        self._g, self.status_code = govde, kod

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code} sınama")

    def json(self):
        return self._g


def kos(ad, items=None, onceki="gercek", tarih="2026-12-05", yanit=None):
    print(f"\n■ {ad}")
    d = Path(tempfile.mkdtemp(prefix="cari_"))
    if isinstance(onceki, str) and onceki == "gercek":
        shutil.copy(KOK / "cari acik" / "cari_acik_son.xlsx", d / "cari_acik_son.xlsx")
    elif onceki is not None:
        onceki.to_excel(d / "cari_acik_son.xlsx", index=False)
    once = {f.name: f.read_bytes() for f in d.iterdir()}
    sayac = {"istek": 0, "uyku": [], "url": ""}

    def get(url, headers=None, timeout=None, **kw):
        sayac["istek"] += 1
        sayac["url"] = url
        assert "frequency" not in url, "çeyreklik toplam EVDS'den istenmemeli"
        if yanit is not None:
            if isinstance(yanit, Exception):
                raise yanit
            return yanit
        return Yanit({"items": ITEMS if items is None else items})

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
    son_durum = {f.name: f.read_bytes() for f in d.iterdir() if not f.name.startswith("cari_acik_2")}
    degisti = son_durum != once
    yeni = pd.read_excel(d / "cari_acik_son.xlsx") if (d / "cari_acik_son.xlsx").exists() else None
    csv_var = (d / "cari_acik_son.csv").exists()
    shutil.rmtree(d, ignore_errors=True)
    for s in metin.splitlines():
        if s.startswith("HATA") or "UYARI" in s or "yarım" in s:
            print("      " + s.strip()[:220])
    return kod, metin, yeni, degisti, sayac, csv_var


def red(ad, aranan, **kw):
    kod, metin, yeni, degisti, sayac, _ = kos(ad, **kw)
    sina(kod == 1 and not degisti, "çıkış 1, hiçbir dosya değişmedi", f"kod {kod}, değişti {degisti}")
    sina(aranan in metin, f"hata nedeni söyleniyor ('{aranan}')", metin[-250:])
    return sayac


def ayni(yeni, eski):
    if yeni is None or list(yeni.columns) != list(eski.columns) or len(yeni) != len(eski):
        return False
    return (yeni["Tarih"] == eski["Tarih"]).all() and all(((yeni[c] - eski[c]).abs() < 1e-6).all() for c in eski.columns[1:])


def ekle(*aylar):
    """Gerçek yanıtın sonuna yeni ay kayıtları ekler: (tarih, cari, finans, nhn)"""
    x = copy.deepcopy(ITEMS)
    for t, a, b, c in aylar:
        x.append({"Tarih": t, K1: None if a is None else f"{a:.8f}", K2: None if b is None else f"{b:.8f}", K3: None if c is None else f"{c:.8f}", "UNIXTIME": {"$numberLong": "0"}})
    return x


print(f"gerçek aylık yanıt: {len(ITEMS)} ay, son {ITEMS[-1]['Tarih']}; depodaki dosya {len(MEVCUT)} çeyrek, son {MEVCUT['Tarih'].iloc[-1]}")

# A) bugünkü veri → depodaki dosyayla aynı
kod, metin, yeni, degisti, sayac, csv_var = kos("A  bugünkü veri (Eylül'e kadar)")
sina(kod == 0 and ayni(yeni, MEVCUT) and csv_var, "çıkış 0; 63 çeyrek, depodaki dosyayla birebir aynı", f"kod {kod}")
sina("yarım" not in metin and sayac["istek"] == 1, "yarım çeyrek yok, tek istek")
e = {i["Tarih"]: i for i in CEYREK_ITEMS}
sina(all(abs(float(e[r["Tarih"]][K1]) - r["Cari Islemler Hesabi"]) < 0.5 and abs(float(e[r["Tarih"]][K2]) - r["Finans Hesabi"]) < 0.5
         and abs(float(e[r["Tarih"]][K3]) - r["Net Hata ve Noksan"]) < 0.5 for _, r in yeni.iterrows()), "EVDS'nin kendi çeyreklik toplamıyla 63 çeyrekte aynı")

# B) Ekim verisi geldi (Aralık ortası) → çeyrek tablosu DEĞİŞMEZ (eskiden 2026-Q4 = yalnız Ekim yazılırdı)
kod, metin, yeni, degisti, _, _ = kos("B  Ekim verisi yayımlandı (Aralık ortası)", items=ekle(("2026-10", 1450.0, 2100.0, 300.0)), tarih="2026-12-15")
sina(kod == 0 and ayni(yeni, MEVCUT), "çıkış 0; son çeyrek hâlâ 2026-Q3 (7.499), tablo aynı", f"kod {kod}, son {None if yeni is None else yeni['Tarih'].iloc[-1]}")
sina("2026-Q4 (1 ay)" in metin, "günlükte 'yarım çeyrek yazılmadı: 2026-Q4 (1 ay)'")
eski_hesap = MEVCUT["Cari Islemler Hesabi"].tolist() + [1450.0]
print(f"      (eski sürüm olsaydı: 'Son dönem (2026-Q4) 1.450 milyon USD', son dört çeyrek {sum(eski_hesap[-4:]) / 1000:,.1f} milyar USD — gerçek 12 aylık {sum(MEVCUT['Cari Islemler Hesabi'].tolist()[-4:]) / 1000:,.1f})")

# C) Ekim + Kasım
kod, metin, yeni, degisti, _, _ = kos("C  Ekim ve Kasım yayımlandı (Ocak ortası)", items=ekle(("2026-10", 1450.0, 2100.0, 300.0), ("2026-11", -3200.0, -2500.0, 500.0)), tarih="2027-01-15")
sina(kod == 0 and ayni(yeni, MEVCUT) and "2026-Q4 (2 ay)" in metin, "tablo aynı, 2026-Q4 (2 ay) yazılmadı", f"kod {kod}")

# D) çeyrek tamamlandı → yeni çeyrek üç ayın toplamı
kod, metin, yeni, degisti, _, _ = kos("D  Aralık da yayımlandı (Şubat ortası) → 2026-Q4 yazılır",
                                      items=ekle(("2026-10", 1450.0, 2100.0, 300.0), ("2026-11", -3200.0, -2500.0, 500.0), ("2026-12", -6100.0, -7000.0, -400.0)), tarih="2027-02-15")
L = yeni.iloc[-1] if yeni is not None else None
sina(kod == 0 and len(yeni) == 64 and L["Tarih"] == "2026-Q4" and abs(L["Cari Islemler Hesabi"] - (-7850.0)) < 1e-6 and abs(L["Finans Hesabi"] - (-7400.0)) < 1e-6
     and abs(L["Net Hata ve Noksan"] - 400.0) < 1e-6, "64 çeyrek; 2026-Q4 = üç ayın toplamı (−7.850 / −7.400 / 400)", str(None if L is None else L.tolist()))
sina(ayni(yeni.iloc[:-1], MEVCUT), "önceki 63 çeyrek aynı")
yeni_d = yeni

# E) son ayda yalnız bir seri dolu (kısmi yayın)
red("E  Ekim'de cari dolu, net hata ve noksan boş", "boş hücre: 10.2026", items=ekle(("2026-10", 1450.0, 2100.0, None)), tarih="2026-12-15")
# F) arada ay eksik
red("F  Ağustos 2026 kaydı yok", "aylık dizi kesintili (eksik: 08.2026)", items=[i for i in ITEMS if i["Tarih"] != "2026-8"])
# G) arada boş hücre
x = copy.deepcopy(ITEMS); x[100][K2] = None
red("G  eski bir ayda finans hesabı boş", "boş hücre", items=x)
# H) boş yanıt (3 deneme)
s = red("H  EVDS boş yanıt veriyor", "yanıtta kayıt yok", yanit=Yanit({"items": []}))
sina(s["istek"] == 3 and s["uyku"] == [5, 10], "3 deneme, 5 ve 10 sn bekleme", str(s))
red("H2 EVDS 'items' alanı olmayan yanıt veriyor", "yanıtta kayıt yok", yanit=Yanit({"hata": "x"}))
red("H3 bağlantı hatası", "EVDS verisi alınamadı", yanit=requests.exceptions.ConnectionError("sınama"))
# I) yanıt çeyreklik biçimde gelirse (yarım çeyrek riski) → reddedilir
red("I  yanıt çeyreklik biçimde ('2026-Q3')", "beklenmeyen tarih biçimi", items=CEYREK_ITEMS)
# J) sonda tümüyle boş ay (henüz yayımlanmamış) → yok sayılır
kod, metin, yeni, degisti, _, _ = kos("J  sonda tümüyle boş Ekim kaydı", items=ekle(("2026-10", None, None, None)), tarih="2026-12-15")
sina(kod == 0 and ayni(yeni, MEVCUT), "çıkış 0, tablo aynı", f"kod {kod}")
# K) ileri tarihli ay
red("K  içinde bulunulan ayın verisi var", "ileri veri", items=ekle(("2026-10", 1.0, 1.0, 1.0), ("2026-11", 1.0, 1.0, 1.0), ("2026-12", 1.0, 1.0, 1.0)), tarih="2026-12-20")
# L) önceki dosyada daha yeni çeyrek var → geriye gitmez
red("L  önceki dosyada 2026-Q4 var, yeni veri Eylül'de bitiyor", "önceki dosyadakinden eski", onceki=yeni_d)
# M) yıl başı: pencere bir yıl kayar, tablo 4 çeyrek kısalır → olağan, yazılır
kod, metin, yeni, degisti, _, _ = kos("M  yıl başında pencere kayıyor (2012'den başlar)", items=[i for i in ITEMS if int(i["Tarih"][:4]) >= 2012], tarih="2027-01-05")
sina(kod == 0 and len(yeni) == 59 and yeni["Tarih"].iloc[0] == "2012-Q1" and yeni["Tarih"].iloc[-1] == "2026-Q3", "çıkış 0; 59 çeyrek (2012-Q1 → 2026-Q3)", f"kod {kod}")
# N) ilk kurulum
kod, metin, yeni, degisti, _, _ = kos("N  önceki dosya yok", onceki=None)
sina(kod == 0 and ayni(yeni, MEVCUT), "çıkış 0, 63 çeyrek")
# O) aynı ay iki kez
red("O  aynı ay iki kez geliyor", "aynı ay birden çok kez", items=ITEMS + [copy.deepcopy(ITEMS[-1])])

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
