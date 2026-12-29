#!/usr/bin/env python3
"""Makro Görünüm ek serileri sınaması (ağsız, anahtarsız; veri sınamanın içinde kurulur).
(A) çekim: bölüm bölüm ya hep ya hiç, eksik ay boş gözlemle tamamlanır, bilinen bozuk gözlem boş yazılır, bayat / akıl dışı /
geriye giden seri yazılmaz; (B) paket: yıllık değişim ve 12 aylık toplam, penceresinde boş olan değer boş; (C) kayıtlar."""
import contextlib, datetime as dt, io, json, sys, tempfile
from pathlib import Path

from _ortak import KOK      # noqa: E402
sys.path.insert(0, str(KOK))
sys.path.insert(0, str(KOK / "makro"))
sys.path.insert(0, str(KOK / "haberler"))
import site_export as s      # noqa: E402
import makro_fetch as f      # noqa: E402
import haber_topla as ht     # noqa: E402

sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


BUGUN = dt.date(2026, 12, 29)
gecici = Path(tempfile.mkdtemp(prefix="makro_sinama_"))
f.OUT = gecici / "makro.json"
f.KEY = "sınama"
f.bugun_tarih = lambda: BUGUN
f.time.sleep = lambda *_: None


def aylar(son_yil, son_ay, n):
    k = son_yil * 12 + son_ay - 1
    return [dt.date((k - i) // 12, (k - i) % 12 + 1, 1) for i in range(n - 1, -1, -1)]


def uret(ad, siklik, alt, ust, son=None, kaydir=0):
    """Tanıma uyan, aralık içinde, düzgün artan yapay seri → kaynak biçiminde [(tarih metni, değer)]."""
    orta = (alt + ust) / 2 if ust < 1e5 else alt * 1.5
    if siklik == "gunluk":
        g = [BUGUN - dt.timedelta(days=i + kaydir) for i in range(400, 0, -1)]
        return [(x.isoformat(), 4.0) for x in g]
    if siklik == "ceyrek":
        t = [x for x in aylar(2026, 7, 60) if x.month in (1, 4, 7, 10)]
        return [(x.isoformat(), orta + i * 0.1) for i, x in enumerate(t)]
    t = aylar(*(son or (2026, 11)), 59)
    return [(x.isoformat(), orta * (1 + i / 100)) for i, x in enumerate(t)]


def kaynak(bozuk=None, eksik=None, ozel=None):
    """evds/fred sahteleri. bozuk: bu koddaki istek hata verir; eksik: {kod: atılacak tarih}; ozel: {kod: seri}."""
    tanim = {kod: (ad, sk, alt, ust) for b in f.BOLUMLER.values() for ad, (kod, sk, alt, ust, _) in b.items()}

    def cek(kod, *_):
        if bozuk and kod in bozuk:
            raise ValueError("boş yanıt")
        if ozel and kod in ozel:
            return ozel[kod]
        ad, sk, alt, ust = tanim[kod]
        v = uret(ad, sk, alt, ust)
        return [x for x in v if not (eksik and x[0] == eksik.get(kod))]
    f.evds, f.fred = cek, cek


def kos(*arg):
    cikti = io.StringIO()
    sys.argv = ["makro_fetch.py", *arg]
    with contextlib.redirect_stdout(cikti), contextlib.redirect_stderr(cikti):
        try:
            f.main()
            kod = 0
        except SystemExit as e:
            kod = e.code or 0
    return kod, cikti.getvalue()


print("■ A  Çekim")
kaynak(bozuk={"UNRATE"})
kod, metin = kos()
sina(kod == 1 and not f.OUT.exists() and "hiç çekilemedi" in metin, "ilk koşuda bir bölüm düşerse dosya yazılmaz", metin[-200:])
kaynak()
kod, metin = kos("--kuru")
sina(kod == 0 and not f.OUT.exists(), "kuru koşu dosya yazmaz")
kod, metin = kos()
D = json.loads(f.OUT.read_text(encoding="utf-8")) if f.OUT.exists() else {}
sina(kod == 0 and set(D) == {"tr", "abd", "guncelleme"} and set(D["tr"]) == set(f.TR) and set(D["abd"]) == set(f.ABD), "iki bölüm de yazıldı, seri adları tanımla aynı", metin[-300:])
sina(all(len(x["t"]) == len(x["d"]) for b in ("tr", "abd") for x in D[b].values()), "her seride tarih ve değer sayısı eşit")
sina(D["tr"]["dis_borc"]["t"][-1] == "2026-07-01" and D["abd"]["fed_ust"]["t"][-1] == "2026-12-28", "çeyrek, çeyreğin ilk ayıyla; günlük seri günüyle yazılır")
once = f.OUT.read_bytes()
kaynak(bozuk={"TP.IHRACATBEC.9999"})
kod, metin = kos()
D2 = json.loads(f.OUT.read_text(encoding="utf-8"))
sina(kod == 1 and D2["tr"] == D["tr"] and "çekilemeyen bölüm: tr" in metin, "düşen bölüm önceki hâliyle kalır, çıkış 1", metin[-200:])
kaynak(bozuk={"TP.IHRACATBEC.9999", "UNRATE"})
kod, metin = kos()
sina(kod == 1 and json.loads(f.OUT.read_text(encoding="utf-8")) == D2, "iki bölüm de düşerse dosyaya dokunulmaz")
kaynak(eksik={"CPIAUCNS": "2025-10-01"})
kod, metin = kos("--yalniz", "abd")
E = json.loads(f.OUT.read_text(encoding="utf-8"))["abd"]["tufe"]
sina(kod == 0 and E["d"][E["t"].index("2025-10-01")] is None and len(E["t"]) == 59, "kaynağın yayımlamadığı ay boş gözlemle tamamlanır")
kaynak(eksik={"CPIAUCNS": "2026-11-01"})
kod, metin = kos("--yalniz", "abd")
sina(kod == 1 and "geri" in metin or "eski" in metin, "son ayı eksik gelen seri önceki dosyadan geriye gitmez", metin[-200:])
ih = uret("ihracat", "aylik", 5e6, 60e6)
ih_bozuk = [(t, 259937.8 if t == "2024-10-01" else v) for t, v in ih]
kaynak(ozel={"TP.IHRACATBEC.9999": ih_bozuk})
kod, metin = kos("--yalniz", "tr")
I = json.loads(f.OUT.read_text(encoding="utf-8"))["tr"]["ihracat"]
sina(kod == 0 and I["d"][I["t"].index("2024-10-01")] is None, "bilinen bozuk gözlem (Ekim 2024 ihracatı) boş yazılır", metin[-200:])
kaynak(ozel={"TP.IHRACATBEC.9999": [(t, 259937.8 if t == "2025-03-01" else v) for t, v in ih]})
kod, metin = kos("--yalniz", "tr")
sina(kod == 1 and "akıl dışı" in metin, "listede olmayan aralık dışı değer hatadır")
kaynak(ozel={"TP.ITHALATBEC.9999": uret("ithalat", "aylik", 8e6, 80e6, son=(2026, 6))})
kod, metin = kos("--yalniz", "tr")
sina(kod == 1 and "bayat" in metin, "bayat seri yazılmaz")
kaynak(ozel={"DFEDTARU": [(BUGUN + dt.timedelta(days=3)).isoformat() and ((BUGUN - dt.timedelta(days=i)).isoformat(), 4.0) for i in range(400, -4, -1)]})
kod, metin = kos("--yalniz", "abd")
sina(kod == 1 and "ileri tarihli" in metin, "ileri tarihli veri yazılmaz")
f.KEY = None
kaynak()
kod, metin = kos("--yalniz", "tr")
sina(kod == 1 and "EVDS_API_KEY" in metin, "anahtar yoksa Türkiye bölümü çekilmez")
f.KEY = "sınama"
sina(f.donem("2026-Q3", "ceyrek") == dt.date(2026, 7, 1) and f.donem("2026-11", "aylik") == dt.date(2026, 11, 1) and f.donem("2026-07-01", "ceyrek") == dt.date(2026, 7, 1),
     "EVDS ve FRED tarih biçimleri aynı döneme çevrilir")

print("■ B  Paket")
(gecici / "makro").mkdir()
(gecici / "data").mkdir()
s.BASE, s.DATA = gecici, gecici / "data"
T = [x.isoformat() for x in aylar(2026, 11, 36)]
sabit = lambda v, t=T: {"t": t, "d": [v] * len(t)}
Q = [x.isoformat() for x in aylar(2026, 7, 36) if x.month in (1, 4, 7, 10)]
HAM = {"guncelleme": "29.12.2026 10:00",
       "tr": {"cekirdek_c": {"t": T, "d": [100 * 1.02 ** i for i in range(36)]}, "yiufe": {"t": T, "d": [100 * 1.01 ** i for i in range(36)]},
              "ihracat": {"t": T, "d": [20e6 if t != "2024-10-01" else None for t in T]}, "ithalat": sabit(30e6), "turizm": sabit(5e6, T[:-2]),
              "dis_borc": {"t": Q, "d": [500000 + 1000 * i for i in range(len(Q))]}},
       "abd": {"tufe": {"t": T, "d": [300 * 1.003 ** i if t != "2025-10-01" else None for i, t in enumerate(T)]}, "cekirdek": sabit(300), "pce": sabit(130), "cekirdek_pce": sabit(130),
               "issizlik": sabit(4.1), "perakende": sabit(700000), "istihdam": {"t": T, "d": [159000 + 100 * i for i in range(36)]},
               "gsyh_ceyreklik": {"t": Q, "d": [2.0] * len(Q)}, "gsyh_yillik": {"t": Q, "d": [2.5] * len(Q)},
               "fed_ust": {"t": [(BUGUN - dt.timedelta(days=i)).isoformat() for i in range(30, 0, -1)], "d": [4.25] * 30}}}
CIKTI = gecici / "data" / "makro.json"


def kur(ham):
    (gecici / "makro" / "makro.json").write_text(json.dumps(ham), encoding="utf-8")
    if CIKTI.exists():
        CIKTI.unlink()
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            s.build_makro()
    except Exception as e:      # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"
    return (json.loads(CIKTI.read_text(encoding="utf-8")) if CIKTI.exists() else None), None


P, hata = kur(HAM)
sina(P is not None, "paket kuruldu", hata or "")
A, B = P["tr"]["aylik"], P["abd"]["aylik"]
sina(all(len(v) == len(A["tarih"]) for v in A.values()) and all(len(v) == len(B["tarih"]) for v in B.values()), "bütün diziler tarih dizisiyle aynı uzunlukta")
sina(A["cekirdek_c_yillik"][-1] == round((1.02 ** 12 - 1) * 100, 2) and A["cekirdek_c_yillik"][11] is None, "yıllık değişim 12 ay öncesine göre; ilk 12 ay boş")
sina(A["yiufe_aylik"][-1] == 1.0, "aylık değişim bir ay öncesine göre")
i24 = A["tarih"].index("2024-10-01")
sina(A["ithalat_12"][-1] == 360.0 and A["ihracat_12"][-1] == 240.0, "12 aylık toplam milyar dolara çevrilir")
sina(all(v is None for v in A["ihracat_12"][i24:i24 + 12]) and A["ihracat_12"][i24 + 12] == 240.0, "bozuk ayı içeren 12 aylık toplamlar boş, sonrası dolu")
sina(A["dt_denge_12"][-1] == -120.0 and all(v is None for v in A["dt_denge_12"][i24:i24 + 12]), "dış ticaret dengesi = ihracat − ithalat; eksik pencerede boş")
sina(A["turizm_12"][-1] is None and A["turizm_12"][-3] == 60.0, "geç yayımlanan seride son aylar boş, son dolu değer yerinde")
sina(P["tr"]["ceyrek"]["donem"][-1] == "2026-Ç3" and P["tr"]["ceyrek"]["dis_borc"][-1] == round((500000 + 1000 * (len(Q) - 1)) / 1000, 1), "brüt dış borç çeyrek etiketiyle, milyar dolar")
ib = B["tarih"].index("2025-10-01")
sina(B["tufe_yillik"][ib] is None and B["tufe_yillik"][ib + 12] is None and B["tufe_yillik"][-1] is not None, "yayımlanmayan aya dayanan yıllık değişimler boş")
sina(B["istihdam_degisim"][-1] == 100 and B["issizlik"][-1] == 4.1 and P["abd"]["gunluk"]["fed_ust"][-1] == 4.25, "ABD: istihdam aylık fark, işsizlik ve Fed faizi düzey")
bozuk = json.loads(json.dumps(HAM)); bozuk["abd"]["gsyh_yillik"]["t"] = Q[1:] + ["2026-10-01"]
P2, hata = kur(bozuk)
sina(P2 is None and hata and "çeyrek" in hata, "ABD GSYH serileri tutmazsa paket yazılmaz", str(hata))
bozuk = json.loads(json.dumps(HAM)); bozuk["tr"]["ithalat"]["d"] = bozuk["tr"]["ithalat"]["d"][:-1]
P2, hata = kur(bozuk)
sina(P2 is None and hata and "bozuk" in hata, "tarih ve değer sayısı tutmayan seride paket yazılmaz", str(hata))
(gecici / "makro" / "makro.json").unlink()
with contextlib.redirect_stdout(io.StringIO()):
    s.build_makro()
sina(not CIKTI.exists(), "ham dosya yoksa paket kurulmaz, hata da vermez")

print("■ C  Tablo ve kayıtlar")
kur(HAM)
(gecici / "data" / "kat.json").write_text(json.dumps({"seriler": []}), encoding="utf-8")
M = ht.makro_bolumu(dt.datetime(2026, 12, 29, 7, 50, tzinfo=ht.TR), gecici / "data", gecici / "data" / "kat.json", liste=ht.MAKRO_ABD, en_az=ht.MAKRO_ABD_EN_AZ)
R = {r["ad"]: r for r in (M or {}).get("satirlar", [])}
sina(len(R) == len(ht.MAKRO_ABD), "ABD tablosunun bütün satırları paketten okunur", str(sorted(R)))
sina(R.get("Fed faizi, üst bant", {}).get("son") == 4.25 and R.get("GSYH, yıllık", {}).get("donem") == "2026 Ç3" and R.get("GSYH, yıllık", {}).get("ay") is None, "ABD: Fed faizi ve çeyreklik GSYH satırı")
kaynak_metin = (KOK / "site_export.py").read_text(encoding="utf-8")
kimlik = [k for _, _, k, _ in ht.MAKRO_SATIR if k]
sina(all(f'_at("{k}"' in kaynak_metin for k in kimlik), "Türkiye tablosundaki bütün seri kimlikleri atölye kataloğunda tanımlı", str([k for k in kimlik if f'_at("{k}"' not in kaynak_metin]))
sina(all(k in kimlik for k in ("cekirdek_c_yillik", "yiufe_yillik", "ihracat_12ay", "ithalat_12ay", "dis_ticaret_dengesi_12ay", "turizm_12ay", "dis_borc_brut")), "yedi ek seri Türkiye tablosunda")
sina('("makro", build_makro)' in kaynak_metin and kaynak_metin.index('("makro", build_makro)') < kaynak_metin.index('("atolye", build_atolye)'), "makro paketi atölyeden önce kurulur")
sina("makro/makro_fetch.py" in (KOK / "veri_cek.py").read_text(encoding="utf-8"), "çekim betiği veri koşusu listesinde")
sina('"makro/makro.json"' in (KOK / "kontrol" / "veri_gonder.sh").read_text(encoding="utf-8"), "ham dosya buluttan gönderilenler arasında")
sina('"makro":' in (KOK / "kontrol" / "saglik_kontrol.py").read_text(encoding="utf-8"), "paket sağlık denetiminin sayfa adlarında")

kalan = sonuc.count(False)
print(f"\nSONUÇ: {'hepsi geçti' if not kalan else str(kalan) + ' DENETİM KALDI'} ({len(sonuc)} denetim)")
sys.exit(1 if kalan else 0)
