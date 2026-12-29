#!/usr/bin/env python3
"""Günün Rakamları zinciri sınaması. Ağ kullanılmaz; depodaki dosyalara dokunulmaz.
  1. bar_gunu / arada_kayip / faiz_kapanisa_cevir (kayıp gün denetimi)
  2. piyasa_fetch.main: eksik gösterge listesi, bayat satır, hiç veri yoksa dosya yazılmaz
  3. haber_topla.piyasa_bolumu: yalnız bugünün dosyası
  4. bulten_gonder: eksik gösterge yoksa not çıkmaz; varsa tablonun altına düşülür
  5. saglik_kontrol: tablo yok / eksik / değişim boş uyarıları
"""
import contextlib
import copy
import datetime as dt
import importlib.util
import io
import json
import shutil
import sys
import tempfile
from pathlib import Path

from _ortak import KOK, KAYIT      # noqa: E402
S = KAYIT
sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


def yukle(ad, yol):
    spec = importlib.util.spec_from_file_location(ad, yol)
    m = importlib.util.module_from_spec(spec)
    sys.modules[ad] = m
    spec.loader.exec_module(m)
    return m


sys.path.insert(0, str(KOK / "haberler"))
pf = yukle("piyasa_fetch_yeni", KOK / "piyasa" / "piyasa_fetch.py")
pf_eski = yukle("piyasa_fetch_eski", S / "once_piyasa" / "piyasa_fetch.py")
G = dt.date

print("■ 1  tarih okuma ve kayıp gün denetimi")
b = G(2026, 12, 4)
sina(pf.bar_gunu("04.12 01:00", b) == G(2026, 12, 4) and pf.bar_gunu("03.12 kapanış", b) == G(2026, 12, 3)
     and pf.bar_gunu("02-12", b) == G(2026, 12, 2) and pf.bar_gunu(None, b) is None and pf.bar_gunu("kapanış", b) is None,
     "bar_gunu: 'GG.AA SS:DD', 'GG.AA kapanış', 'GG-AA', boş")
sina(pf.bar_gunu("31.12 kapanış", G(2027, 1, 2)) == G(2026, 12, 31) and pf.bar_gunu("30.11 18:10", b) == G(2026, 11, 30),
     "bar_gunu: yılbaşı geçişi ve önceki ay")


def satir(deger, degisim, zaman, ad="2 yıllık gösterge tahvil"):
    return {"ad": ad, "deger": deger, "degisim": degisim, "degisim_pct": 0.0, "zaman": zaman, "ondalik": 2, "kaynak": "TradingView"}


def cevir(s, D, gun, kosular=None):
    """kosular: koşu yapılmış günler kümesi (None → denetim yok, eski davranış)."""
    kayit = (lambda g: g in kosular) if kosular is not None else None
    with contextlib.redirect_stdout(io.StringIO()) as cikti:
        ok = pf.faiz_kapanisa_cevir(s, D, gun, kayit=kayit)
    return ok, cikti.getvalue()


# Hafta: Pzt 30.11, Sal 01.12, Çar 02.12, Per 03.12, Cum 04.12, Cmt 05.12, Paz 06.12, Pzt 07.12
PZT, SAL, CAR, PER, CUM, CMT, PAZ, PZT2 = (G(2026, 11, 30) + dt.timedelta(days=i) for i in range(8))
ONCEKI_CUM = G(2026, 11, 27)
HER_GUN = {ONCEKI_CUM + dt.timedelta(days=i) for i in range(-10, 12)}

# olağan Perşembe: defterde Salı'ya kadar var, Çarşamba sabahı koşu yapılmış
D = [(ONCEKI_CUM, 38.00), (PZT, 38.10), (SAL, 38.20)]
s = satir(38.45, 0.0, "03.12 07:10")
ok, _ = cevir(s, D, PER, HER_GUN)
sina(ok and s["deger"] == 38.45 and s["degisim"] == 0.25 and s["zaman"] == "02.12 kapanış", "olağan sabah: Çarşamba kapanışı, Salı'ya göre +0,25", str(s))

# aynı girdi, denetim kapalı (kayit=None) → eski sürümle aynı sonuç
s1, s2 = satir(38.45, 0.0, "03.12 07:10"), satir(38.45, 0.0, "03.12 07:10")
pf.faiz_kapanisa_cevir(s1, D, PER)
pf_eski.faiz_kapanisa_cevir(s2, D, PER)
sina(s1 == s2, "denetim verilmezse sonuç yamadan önceki sürümle aynı", f"{s1} ↔ {s2}")

# Çarşamba koşusu atlanmış: defter Pazartesi'de kalmış, Perşembe sabahı Çarşamba kapanışı geliyor
D = [(ONCEKI_CUM, 38.00), (PZT, 38.10)]
s = satir(38.45, 0.0, "03.12 07:10")
ok, cikti = cevir(s, D, PER, HER_GUN - {CAR})
sina(ok and s["deger"] == 38.45 and s["degisim"] is None and s["degisim_pct"] is None and s["zaman"] == "02.12 kapanış"
     and "01.12 kapanışı yok" in cikti, "atlanan koşudan sonra: kapanış doğru, değişim BOŞ (iki günlük fark yazılmaz)", f"{s} · {cikti}")
s_eski = satir(38.45, 0.0, "03.12 07:10")
pf_eski.faiz_kapanisa_cevir(s_eski, D, PER)
sina(s_eski["degisim"] == 0.35, "(eski sürüm aynı durumda iki günlük farkı +0,35 'günlük değişim' diye yazıyordu)", str(s_eski))

# Pazartesi tatil: Salı sabahı (yeni mum, işlem yok) → Cuma kapanışı, değişim 0 — eskisi gibi
D = [(G(2026, 11, 26), 37.90), (ONCEKI_CUM, 38.00)]
s = satir(38.00, 0.0, "01.12 07:10")
ok, _ = cevir(s, D, SAL, HER_GUN)
sina(ok and s["degisim"] == 0.0 and s["deger"] == 38.00, "tek günlük tatilin ertesi sabahı: davranış değişmedi (değişim 0)", str(s))

# Pazartesi tatil, Çarşamba sabahı: Salı kapanışı, defterde Pazartesi yok ama Salı sabahı koşu yapılmış → tatil, fark günlük değişim
s = satir(38.30, 0.0, "02.12 07:10")
ok, _ = cevir(s, D, CAR, HER_GUN)
sina(ok and s["degisim"] == 0.30 and s["zaman"] == "01.12 kapanış", "tatilden sonraki ikinci sabah: Salı − Cuma = +0,30 (tatil günü kayıp sayılmaz)", str(s))

# Cuma koşusu atlanmış, Cumartesi sabahı: bar Cuma (bitmiş), defter Çarşamba'da
D = [(SAL, 38.20), (CAR, 38.45)]
s = satir(38.60, 0.05, "04.12 18:00")
ok, _ = cevir(s, D, CMT, HER_GUN - {CUM})
sina(ok and s["deger"] == 38.60 and s["degisim"] is None and s["zaman"] == "04.12 kapanış", "Cuma koşusu atlanmış, Cumartesi: Perşembe kapanışı kayıp → değişim boş", str(s))

# hafta sonu koşuları atlanmış, Pazartesi sabahı: defter Perşembe'de, Cuma koşusu yapılmış → olağan
D = [(CAR, 38.45), (PER, 38.50)]
s = satir(38.60, 0.0, "07.12 07:10")
ok, _ = cevir(s, D, PZT2, HER_GUN - {CMT, PAZ})
sina(ok and s["degisim"] == 0.10 and s["zaman"] == "04.12 kapanış", "hafta sonu koşuları atlanmış, Pazartesi: Cuma − Perşembe = +0,10", str(s))

# Cuma kapanışı defterde yok, Cumartesi koşusu atlanmış ama Pazar koşusu yapılmış (Cuma tatil değil; kapanış Pazar'da yazılırdı)
D = [(CAR, 38.45), (PER, 38.50)]
s = satir(38.70, 0.0, "08.12 07:10")          # Salı 08.12 sabahı: Pazartesi kapanışı
ok, _ = cevir(s, D, G(2026, 12, 8), HER_GUN - {CMT})
sina(ok and s["degisim"] == 0.20, "Cuma defterde yok ama Pazar koşusu yapılmış → Cuma tatil sayılır, fark yazılır", str(s))
s = satir(38.70, 0.0, "08.12 07:10")
ok, _ = cevir(s, D, G(2026, 12, 8), HER_GUN - {CMT, PAZ, PZT2})
sina(ok and s["degisim"] is None, "Cuma defterde yok, Cmt/Paz/Pzt koşuları da yok → kayıp, değişim boş", str(s))

# birinci dal: bu kapanış defterde var (günün ikinci koşusu) ama bir önceki kapanış kayıp
D = [(PZT, 38.10), (CAR, 38.45)]
s = satir(38.50, 0.05, "03.12 12:00")
ok, _ = cevir(s, D, PER, HER_GUN - {CAR})
sina(ok and s["degisim"] is None and s["zaman"] == "02.12 kapanış", "günün ikinci koşusu: önceki kapanış kayıpsa değişim yine boş", str(s))

# önceki kapanış hiç yok → dokunulmaz (eski davranış)
s = satir(38.50, 0.05, "03.12 12:00")
ok, _ = cevir(s, [], PER, HER_GUN)
sina(not ok and s["degisim"] == 0.05 and s["zaman"] == "03.12 12:00", "defter boşsa satıra dokunulmaz (eski davranış)")

print("\n■ 2  piyasa_fetch.main")
d = Path(tempfile.mkdtemp(prefix="pz_"))
BUGUN = dt.datetime.now(pf.TR).date()


def gun_metni(geri, saat=" 01:00"):
    return (BUGUN - dt.timedelta(days=geri)).strftime("%d.%m") + saat


def tv_tam():
    out = {}
    for ad, _tv, _y, ond, tur, _b in pf.SATIRLAR:
        out[ad] = {"deger": round(40.1234, ond), "degisim": 0.0 if tur == "faiz" else 0.1234, "degisim_pct": 0.31, "hafta_pct": 1.0,
                   "ay_pct": 2.0, "ytd_pct": 3.0, "zaman": gun_metni(0), "kaynak": "TradingView"}
        if tur == "faiz":
            out[ad]["hafta_puan"] = 0.2
    return out


TLREF = {"deger": 38.99, "degisim": 0.0, "degisim_pct": None, "hafta_pct": 0.0, "hafta_puan": 0.0, "ay_pct": 0.0, "ytd_pct": 0.0,
         "zaman": (BUGUN - dt.timedelta(days=1)).strftime("%d-%m"), "kaynak": "TCMB EVDS"}


def kos(tv, tlref=TLREF, yf=None, actions=False):
    out = d / "piyasa.json"
    haber = d / "haber"
    haber.mkdir(exist_ok=True)
    pf.OUT, pf.DEFTER, pf.HABER = out, d / "defter_yok.json", haber
    pf.BASE = d
    pf.tradingview = (lambda: (_ for _ in ()).throw(RuntimeError("bağlantı yok"))) if tv is None else (lambda: copy.deepcopy(tv))
    pf.yfinance_yedek = lambda eksik: copy.deepcopy(yf or {})
    pf.tlref = lambda: copy.deepcopy(tlref)
    import os
    os.environ.pop("GITHUB_ACTIONS", None)
    if actions:
        os.environ["GITHUB_ACTIONS"] = "true"
    tampon, hata_t, kod = io.StringIO(), io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(hata_t):
            pf.main()
    except SystemExit as e:
        kod = e.code
    finally:
        os.environ.pop("GITHUB_ACTIONS", None)
    P = json.loads(out.read_text(encoding="utf-8")) if out.exists() else None
    return kod, tampon.getvalue() + hata_t.getvalue(), P


kod, metin, P = kos(tv_tam())
sina(kod == 0 and P and sorted(P) == ["satirlar", "updated"] and len(P["satirlar"]) == 11 and "BAŞARILI" in metin,
     "tam çekim: 11 satır, dosyada 'eksik' anahtarı yok (olağan günde dosya biçimi değişmedi)", f"{kod} {P and sorted(P)}")
sina([s["ad"] for s in P["satirlar"]][3] == "TLREF (gecelik)", "TLREF dördüncü satırda (sıra değişmedi)")

eksik_tv = {k: v for k, v in tv_tam().items() if "tahvil" not in k or "ABD" in k}
kod, metin, P = kos(eksik_tv, actions=True)
sina(kod == 0 and P["eksik"] == ["2 yıllık gösterge tahvil", "5 yıllık tahvil", "10 yıllık tahvil"] and len(P["satirlar"]) == 8
     and "::warning::günün rakamlarında 3 gösterge alınamadı" in metin, "Türkiye tahvil faizleri gelmedi: tablo 8 satır + 'eksik' listesi + uyarı", f"{P.get('eksik')} · {metin[-200:]}")

kod, metin, P = kos(tv_tam(), tlref=None)
sina(kod == 0 and P["eksik"] == ["TLREF (gecelik)"] and len(P["satirlar"]) == 10, "TLREF alınamadı: 'eksik' listesinde", str(P.get("eksik")))

bayat = tv_tam()
bayat["Brent petrol"]["zaman"] = gun_metni(20)
bayat["BIST 100"]["zaman"] = gun_metni(9, " 18:10")          # bayram tatili: 9 gün önceki kapanış olağan
kod, metin, P = kos(bayat)
eski_gun = (BUGUN - dt.timedelta(days=20)).strftime("%d.%m.%Y")
sina(kod == 0 and P["eksik"] == [f"Brent petrol (son veri {eski_gun})"] and "Brent petrol" not in [s["ad"] for s in P["satirlar"]]
     and "BIST 100" in [s["ad"] for s in P["satirlar"]], "20 gün önceki satır tabloya konmaz; 9 gün önceki (uzun tatil) kalır", str(P.get("eksik")))

once = (d / "piyasa.json").read_bytes()
kod, metin, P2 = kos(None, tlref=None)
sina(kod == 1 and "dosya YAZILMADI" in metin and (d / "piyasa.json").read_bytes() == once, "hiç veri alınamadı: çıkış 1, dosya YAZILMADI", f"{kod} {metin[-160:]}")

kod, metin, P = kos(None, yf={"USD/TRY": {"deger": 50.9, "degisim": 0.1, "degisim_pct": 0.2, "hafta_pct": None, "ay_pct": None, "ytd_pct": None,
                                        "zaman": gun_metni(1, " kapanış"), "kaynak": "Yahoo Finance"}})
sina(kod == 0 and len(P["satirlar"]) == 2 and len(P["eksik"]) == 9, "TradingView düştü, yalnız yedekten 1 satır + TLREF: 9 gösterge 'eksik' listesinde", str(P.get("eksik")))

print("\n■ 3  haber_topla.piyasa_bolumu: yalnız bugünün dosyası")
import haber_topla as ht      # noqa: E402
gercek_yol = ht.PIYASA_JSON
ht.PIYASA_JSON = d / "pb.json"


def pb(icerik, bugun=None):
    if icerik is None:
        ht.PIYASA_JSON.unlink(missing_ok=True)
    else:
        ht.PIYASA_JSON.write_text(json.dumps(icerik, ensure_ascii=False), encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()) as c:
        r = ht.piyasa_bolumu(bugun)
    return r, c.getvalue()


bugun_tr = dt.datetime.now(ht.TR).date()
r, _ = pb({"updated": bugun_tr.strftime("%d.%m.%Y") + " 07:50", "satirlar": [{"ad": "USD/TRY"}]})
sina(r and r["satirlar"], "bugün çekilmiş dosya kabul edilir")
r, c = pb({"updated": (bugun_tr - dt.timedelta(days=1)).strftime("%d.%m.%Y") + " 07:50", "satirlar": [{"ad": "USD/TRY"}]})
sina(r is None and "bugün çekilememiş" in c, "dünün dosyası kabul EDİLMEZ (tablo konmaz)", c)
r, _ = pb({"satirlar": [{"ad": "USD/TRY"}]})
sina(r is None, "tarihi olmayan dosya kabul edilmez")
r, _ = pb(None)
sina(r is None, "dosya yoksa tablo yok (eski davranış)")
r, _ = pb({"updated": "04.12.2026 07:50", "satirlar": [{"ad": "USD/TRY"}]}, G(2026, 12, 4))
sina(r is not None, "tarih karşılaştırması TR gününe göre")
ht.PIYASA_JSON = gercek_yol

print("\n■ 4  bülten çıktısı")
bg = yukle("bulten_yeni", KOK / "haberler" / "bulten_gonder.py")
HABER = KOK / "site" / "data" / "haber"
gunler = sorted(p for p in HABER.glob("2026-1[12]-*.json"))[-12:]
NOT = "Alınamayan göstergeler"
temiz = sum(1 for p in gunler if NOT not in bg.html_yap(json.loads(p.read_text(encoding="utf-8")))
            and NOT not in bg.metin_yap(json.loads(p.read_text(encoding="utf-8"))))
sina(temiz == len(gunler) == 12, f"eksik göstergesi olmayan son 12 günlük bültende not çıkmıyor ({temiz}/{len(gunler)})")
haftalar = sorted(HABER.glob("hafta-*.json"))[-4:]
temiz = sum(1 for p in haftalar if NOT not in bg.html_hafta(json.loads(p.read_text(encoding="utf-8")))
            and NOT not in bg.metin_hafta(json.loads(p.read_text(encoding="utf-8"))))
sina(temiz == len(haftalar) == 4, f"son 4 Haftaya Bakış bülteninde de not çıkmıyor ({temiz}/{len(haftalar)})")

D = json.loads(gunler[-1].read_text(encoding="utf-8"))
D["piyasa"]["eksik"] = ["2 yıllık gösterge tahvil", "5 yıllık tahvil"]
h, m = bg.html_yap(copy.deepcopy(D)), bg.metin_yap(copy.deepcopy(D))
sina("Yahoo Finance. Alınamayan göstergeler: 2 yıllık gösterge tahvil, 5 yıllık tahvil.</div>" in h, "günlük HTML: tablonun altında not")
sina("  Alınamayan göstergeler: 2 yıllık gösterge tahvil, 5 yıllık tahvil." in m, "günlük düz metin: not")
D2 = json.loads(gunler[-1].read_text(encoding="utf-8"))
for s in D2["piyasa"]["satirlar"]:
    if s["ad"] == "2 yıllık gösterge tahvil":
        s["degisim"], s["degisim_pct"] = None, None
h2, m2 = bg.html_yap(copy.deepcopy(D2)), bg.metin_yap(copy.deepcopy(D2))
sina("2 yıllık gösterge tahvil: " in m2 and "(gün —" in [x for x in m2.splitlines() if "2 yıllık gösterge tahvil" in x][0], "değişimi boş faiz satırı düz metinde '—'", [x for x in m2.splitlines() if "2 yıllık" in x][0])
D3 = json.loads(gunler[-1].read_text(encoding="utf-8"))
D3["piyasa"] = None
h3, m3 = bg.html_yap(copy.deepcopy(D3)), bg.metin_yap(copy.deepcopy(D3))
sina("Günün Rakamları" not in h3 and "GÜNÜN RAKAMLARI" not in m3 and "Günün Öne Çıkanları" in h3, "rakam yoksa tablo bölümü hiç yok, bültenin kalanı duruyor")
H = json.loads(haftalar[-1].read_text(encoding="utf-8"))
H["piyasa"]["eksik"] = ["Brent petrol"]
sina("Yahoo Finance. Alınamayan göstergeler: Brent petrol.</div>" in bg.html_hafta(copy.deepcopy(H)) and "  Alınamayan göstergeler: Brent petrol." in bg.metin_hafta(copy.deepcopy(H)),
     "Haftaya Bakış: HTML ve düz metinde not")

print("\n■ 5  sabah kontrolcüsü")
sk = yukle("saglik_yeni", KOK / "kontrol" / "saglik_kontrol.py")
gercek_al, gercek_git = sk.al, sk.git
HOME_METIN = (KOK / "site" / "data" / "home.json").read_text(encoding="utf-8")


class GitYok:          # kontrolcünün git çağrıları: depo yokmuş gibi (bu bölümün konusu yalnız Günün Rakamları)
    returncode, stdout, stderr = 1, "", ""


def sahte_al(gun):
    """Ağ yok: bugünkü gündem senaryodan, ana sayfa paketi depodaki dosyadan gelir; başka adres istenirse hata."""
    def al(url, zaman=30):
        if "/data/haber/" in url:
            return json.dumps(gun, ensure_ascii=False)
        if url.endswith("/data/home.json"):
            return HOME_METIN
        raise OSError(f"sınamada beklenmeyen adres: {url}")
    return al
N = dt.datetime(2026, 12, 4, 9, 43, tzinfo=sk.TR)
BASE_GUN = json.loads((HABER / "2026-12-04.json").read_text(encoding="utf-8"))


def denet(piyasa):
    g = copy.deepcopy(BASE_GUN)
    g["piyasa"] = piyasa
    sk.BULGU.clear() if hasattr(sk, "BULGU") else None
    kayit = []
    sk.ekle = lambda duzey, baslik, ayrinti="", oneri="": kayit.append((duzey, baslik, ayrinti))
    sk.al, sk.git = sahte_al(g), (lambda *a: GitYok())
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            sk.kontrol_site(N)
    finally:
        sk.al, sk.git = gercek_al, gercek_git
    return [k for k in kayit if "Günün Rakamları" in k[1]]


r = denet(copy.deepcopy(BASE_GUN["piyasa"]))
sina(r == [], "olağan gün: rakam tablosu için uyarı yok", str(r))
r = denet(None)
sina(len(r) == 1 and r[0][0] == "uyari" and "tablosu yok" in r[0][1], "tablo yoksa uyarı", str(r))
p = copy.deepcopy(BASE_GUN["piyasa"])
p["eksik"] = ["5 yıllık tahvil"]
r = denet(p)
sina(len(r) == 1 and "1 gösterge eksik" in r[0][1] and "5 yıllık tahvil" in r[0][2], "eksik gösterge uyarısı", str(r))
p = copy.deepcopy(BASE_GUN["piyasa"])
for s in p["satirlar"]:
    if s["ad"] in ("2 yıllık gösterge tahvil", "10 yıllık tahvil"):
        s["degisim"] = None
r = denet(p)
sina(len(r) == 1 and "2 faiz satırında değişim yazılamadı" in r[0][1], "değişimi boş faiz satırı uyarısı", str(r))

shutil.rmtree(d, ignore_errors=True)
print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
