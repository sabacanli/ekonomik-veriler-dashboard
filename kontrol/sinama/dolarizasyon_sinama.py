#!/usr/bin/env python3
"""Dolarizasyon sayfası sınaması (ağsız, anahtarsız): fiyat etkisinden arındırma hesabı (kurgu veriyle, elle hesaplanmış
sonuçlarla), BDDK mevduat tablosunun denetimi ve veri dosyaları yokken paketin sessizce kurulmaması."""
import contextlib, datetime as dt, importlib.util, io, sys
from pathlib import Path

from _ortak import KOK      # noqa: E402
sys.path.insert(0, str(KOK))
import site_export as s      # noqa: E402
import pandas as pd          # noqa: E402

sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


def yukle(ad, yol):
    spec = importlib.util.spec_from_file_location(ad, KOK / "dolarizasyon" / yol)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


T = pd.Timestamp
# TCMB bileşimi: iki Cuma. 02.01: euro 60.000, altın 80.000; 09.01: euro 90.000, altın 40.000 (milyon USD)
h = pd.DataFrame({"gk_eur": [20000.0, 30000.0], "tk_eur": [40000.0, 60000.0], "gk_km": [50000.0, 25000.0], "tk_km": [30000.0, 15000.0]},
                 index=[T("2026-01-02"), T("2026-01-09")])
gunler = pd.date_range("2025-12-29", "2026-01-23", freq="B")
duz = lambda v: pd.Series(v, index=gunler, dtype=float)


def hesap(yp, eurusd, altin, on=""):
    b = pd.DataFrame({k: v for k, v in yp.items()})
    return s._dolar_arindir(b, h, eurusd, altin, on)


print("A  fiyat değişmezse arındırılmış değişim ham değişime eşittir")
b = {"yp_usd": pd.Series([250000.0, 251000.0, 250400.0], index=[T("2026-01-12"), T("2026-01-13"), T("2026-01-14")])}
a = hesap(b, duz(1.10), duz(4000.0))
sina(list(a["ham"]) == [1000.0, -600.0] and list(a["arin"]) == [1000.0, -600.0] and list(a["etki"]) == [0.0, 0.0], "ham = arındırılmış, etki 0", str(a))
sina(list(a.index) == [T("2026-01-13"), T("2026-01-14")] and list(a["gun"]) == [1, 1], "ilk gözlem hariç, gün aralığı 1")

print("B  yalnız euro paritesi değişir, işlem yok → arındırılmış değişim sıfır")
e = duz(1.10); e[T("2026-01-13"):] = 1.10 * 1.01          # 13.01'de parite %1 yükseldi
b = {"yp_usd": pd.Series([250000.0, 250600.0], index=[T("2026-01-12"), T("2026-01-13")])}      # 60.000 × %1 = 600
a = hesap(b, e, duz(4000.0))
sina(abs(a["etki"].iloc[0] - 600.0) < 1e-6 and abs(a["arin"].iloc[0]) < 1e-6, "etki 600 (02.01 bileşimi: 12.01'den en az 7 gün önceki Cuma)", str(a))

print("C  yalnız altın fiyatı değişir → etki = altın stoku × fiyat değişimi")
g = duz(4000.0); g[T("2026-01-13"):] = 4000.0 * 0.98
a = hesap({"yp_usd": pd.Series([250000.0, 249000.0], index=[T("2026-01-12"), T("2026-01-13")])}, duz(1.10), g)
sina(abs(a["etki"].iloc[0] + 1600.0) < 1e-6 and abs(a["arin"].iloc[0] - 600.0) < 1e-6, "etki −1.600; ham −1.000 → arındırılmış +600", str(a))

print("D  bileşim gerçek zamanlı: 16.01'den itibaren 09.01 haftası kullanılır, 15.01'e kadar 02.01")
e = duz(1.10); e[T("2026-01-15"):] = 1.10 * 1.01; e[T("2026-01-19"):] = 1.10 * 1.01 * 1.01
idx = [T("2026-01-14"), T("2026-01-15"), T("2026-01-16"), T("2026-01-19")]
a = hesap({"yp_usd": pd.Series([250000.0] * 4, index=idx)}, e, duz(4000.0))
sina(abs(a["etki"].iloc[0] - 600.0) < 1e-6, "14→15.01: 02.01 bileşimi (euro 60.000) → 600", str(a["etki"].tolist()))
sina(abs(a["etki"].iloc[2] - 90000.0 * 1.01 * 0.01) < 1e-6, "16→19.01: 09.01 bileşimi, stok o tarihten beri fiyatla taşınmış (90.000 × 1,01 × %1 = 909)", str(a["etki"].tolist()))
sina(a["gun"].tolist() == [1, 1, 3], "hafta sonu aralığı 3 gün")

print("E  gerçek / tüzel kırılımı kendi stokunu kullanır; toplam = gerçek + tüzel")
e = duz(1.10); e[T("2026-01-13"):] = 1.10 * 1.02
g = duz(4000.0); g[T("2026-01-13"):] = 4000.0 * 1.01
ix = [T("2026-01-12"), T("2026-01-13")]
b = {"yp_usd": pd.Series([250000.0, 252500.0], index=ix), "gk_yp_usd": pd.Series([150000.0, 151000.0], index=ix),
     "tk_yp_usd": pd.Series([100000.0, 101500.0], index=ix)}
t, gk, tk = hesap(b, e, g), hesap(b, e, g, "gk_"), hesap(b, e, g, "tk_")
sina(abs(gk["etki"].iloc[0] - (20000 * 0.02 + 50000 * 0.01)) < 1e-6, "gerçek kişi etkisi 900", str(gk))
sina(abs(tk["etki"].iloc[0] - (40000 * 0.02 + 30000 * 0.01)) < 1e-6, "tüzel kişi etkisi 1.100", str(tk))
sina(abs(t["arin"].iloc[0] - gk["arin"].iloc[0] - tk["arin"].iloc[0]) < 1e-6 and abs(t["arin"].iloc[0] - 500.0) < 1e-6, "toplam +500 = gerçek +100 + tüzel +400")

print("F  bileşimi henüz bilinmeyen dönem hesaplanmaz (uydurma yok)")
ix = [T("2026-01-05"), T("2026-01-06"), T("2026-01-12"), T("2026-01-13")]
a = hesap({"yp_usd": pd.Series([250000.0, 250100.0, 250200.0, 250300.0], index=ix)}, duz(1.10), duz(4000.0))
sina(list(a.index) == [T("2026-01-13")], "02.01 bileşimi ancak 09.01'den sonraki gözlemlerde kullanılır", str(list(a.index)))

print("G  BDDK mevduat tablosu denetimi")
M = yukle("bm", "bddk_mevduat_cek.py")
M.bugun = lambda: dt.date(2026, 12, 23)
def tablo():
    gun = {}
    for i in range(150):
        t = dt.date(2026, 12, 18) - dt.timedelta(days=7 * i)
        gun[t.isoformat()] = {"tp": 20e6, "yp": 12e6, "yp_usd": 250000.0, "gk_tp": 12e6, "gk_yp": 8e6, "gk_yp_usd": 150000.0,
                              "tk_tp": 8e6, "tk_yp": 4e6, "tk_yp_usd": 100000.0, "k": "h"}
    return gun
def red(ad, boz, ibare):
    g = tablo(); boz(g)
    try:
        M.denetle(g); sina(False, ad, "hata vermedi")
    except ValueError as ex:
        sina(ibare in str(ex), ad, str(ex))
try:
    M.denetle(tablo()); sina(True, "sağlam tablo geçer")
except Exception as ex:
    sina(False, "sağlam tablo geçer", str(ex))
red("toplam ≠ gerçek + tüzel → ret", lambda g: g["2026-12-18"].update(gk_yp_usd=120000.0), "toplam ≠")
red("eksik alan → ret", lambda g: g["2026-12-18"].pop("tk_tp"), "eksik alan")
red("akıl dışı düzey (TL sütunu USD yerine) → ret", lambda g: g["2026-12-11"].update(yp_usd=12e6, gk_yp_usd=8e6, tk_yp_usd=4e6), "akıl dışı")
red("bayat tablo → ret", lambda g: [g.pop(k) for k in sorted(g)[-3:]], "bayat")
red("kısa tablo → ret", lambda g: [g.pop(k) for k in sorted(g)[:80]], "yalnız")
sina(M.son_cuma(dt.date(2026, 12, 23)) == dt.date(2026, 12, 18) and M.son_cuma(dt.date(2026, 12, 18)) == dt.date(2026, 12, 18), "son Cuma hesabı")

print("H  fon dağılımı: sınıflar ayrık, ana alanlar yerinde")
F = yukle("fd", "fon_dagilim_cek.py")
kume = [set(F.DOVIZ_BORC), set(F.DOVIZ_MEVDUAT), set(F.YABANCI_HISSE), set(F.ALTIN)]
sina(sum(len(k) for k in kume) == len(set().union(*kume)), "bir varlık türü iki sınıfta sayılmaz")
sina({"kba", "osdb"} <= kume[0] and {"vmd", "khd"} <= kume[1] and {"yhs", "ybyf"} <= kume[2] and "km" in kume[3], "eurobond, döviz mevduat, yabancı hisse, kıymetli maden yerinde")
sina(not ({"vmtl", "khtl", "tr", "hs", "dt", "ost"} & set().union(*kume)), "TL varlıklar (TL mevduat, repo, hisse, tahvil) döviz sayılmaz")

print("I  veri dosyaları yokken paket kurulmaz, hata da vermez")
if not (KOK / "dolarizasyon" / "tcmb_bilesim.xlsx").exists():
    cikti = io.StringIO()
    onceki = s.dump
    yazilan = []
    s.dump = lambda ad, o: yazilan.append(ad)
    try:
        with contextlib.redirect_stdout(cikti):
            r = s.build_dolarizasyon()
        sina(r is None and not yazilan and "kurulmadı" in cikti.getvalue(), "sessizce atlanır, dosya yazılmaz", cikti.getvalue())
    except Exception as ex:
        sina(False, "sessizce atlanır", f"{type(ex).__name__}: {ex}")
    s.dump = onceki
else:
    sina(True, "(veri var — bu denetim dondurulmuş ağaçta çalışır)")
import re
nav = (KOK / "site" / "assets" / "app.js").read_text(encoding="utf-8")
sina(re.search(r'group: "Dış Denge ve Döviz", items: \[[^\]]*dolarizasyon\.html', nav, re.S), "sayfa 'Dış Denge ve Döviz' grubunda")
sayfa = (KOK / "site" / "dolarizasyon.html").read_text(encoding="utf-8")
sina(sayfa.count("ahmin") >= 6 and "resmî veri değildir" in sayfa, "sayfada 'tahmin' etiketi ve 'resmî veri değildir' notu duruyor")
sina("fonun adına değil portföyüne" in sayfa and "birebir tutmaz" in sayfa, "fon tanımı ve başka kaynaklarla fark notu duruyor")

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
