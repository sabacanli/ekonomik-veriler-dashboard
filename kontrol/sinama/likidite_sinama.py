#!/usr/bin/env python3
"""net rezerv/likidite_fetch.py 'ya hep ya hiç' sınaması. Ağ kullanılmaz: likidite_kayit.py'nin
kaydettiği gerçek yanıtlar (TCMB sayfası, URDL zip, EVDS aylık) okunur; tablo bellekte bozulup yeniden paketlenir."""
import base64, contextlib, importlib.util, io, json, shutil, sys, tempfile, warnings, zipfile
from pathlib import Path

warnings.filterwarnings("ignore")
from _ortak import KOK, KAYIT      # noqa: E402
SCR = KAYIT
spec = importlib.util.spec_from_file_location("lik", KOK / "net rezerv" / "likidite_fetch.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
import pandas as pd      # noqa: E402
import requests          # noqa: E402

Y = json.loads((SCR / "likidite_yanitlar.json").read_text(encoding="utf-8"))
SAYFA, ZIP, EVDS = (base64.b64decode(Y[k]["govde"]) for k in ("sayfa", "zip", "evds"))
GERCEK = KOK / "net rezerv" / "likidite.xlsx"
MEVCUT = pd.read_excel(GERCEK)
_z = zipfile.ZipFile(io.BytesIO(ZIP))
XAD = next(n for n in _z.namelist() if n.lower().endswith(".xlsx"))
TABLO = pd.read_excel(io.BytesIO(_z.read(XAD)), header=None)
sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


def paketle(df):
    b = io.BytesIO()
    df.to_excel(b, header=False, index=False)
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as f:
        f.writestr(XAD, b.getvalue())
    return z.getvalue()


def satir_no(onek):
    return next(i for i in range(len(TABLO)) if isinstance(TABLO.iloc[i, 1], str) and TABLO.iloc[i, 1].strip().startswith(onek))


class Yanit:
    def __init__(self, govde, durum=200):
        self.content, self.status_code = govde, durum
        self.text = govde.decode("utf-8", "replace")

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code}")

    def json(self):
        return json.loads(self.content)


def kos(ad, boz=None, tarih="2026-12-05", onceki=True, zip_durum=200, evds=True):
    """boz: tabloyu (DataFrame kopyası) değiştirir."""
    print(f"\n■ {ad}")
    d = Path(tempfile.mkdtemp(prefix="lik_"))
    out = d / "likidite.xlsx"
    if onceki is True:
        shutil.copy(GERCEK, out)
    elif onceki is not None and onceki is not False:
        onceki.to_excel(out, index=False)
    once = out.read_bytes() if out.exists() else None
    t = TABLO.copy()
    if boz:
        t = boz(t) if boz(t) is not None else t
    govde = ZIP if boz is None else paketle(t)

    def get(url, headers=None, timeout=None, **kw):
        if "evds" in url:
            if not evds:
                raise requests.exceptions.ConnectionError("sınama")
            return Yanit(EVDS)
        if ".zip" in url:
            return Yanit(govde, zip_durum)
        return Yanit(SAYFA)

    eski = (mod.OUT, requests.get, mod.bugun)
    mod.OUT, requests.get, mod.bugun = out, get, (lambda: pd.Timestamp(tarih))
    tampon, kod = io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(tampon):
            try:
                mod.main()
            except Exception as e:
                print(f"HATA: {type(e).__name__}: {e}")
                kod = 1
    finally:
        mod.OUT, requests.get, mod.bugun = eski
    metin = tampon.getvalue()
    degisti = (out.read_bytes() if out.exists() else None) != once
    yeni = pd.read_excel(out) if out.exists() else None
    shutil.rmtree(d, ignore_errors=True)
    for s in metin.splitlines():
        if s.startswith("HATA") or "UYARI" in s or s.strip().startswith("~"):
            print("      " + s.strip()[:230])
    return kod, metin, yeni, degisti


def red(ad, aranan, **kw):
    kod, metin, yeni, degisti = kos(ad, **kw)
    sina(kod == 1 and not degisti, "çıkış 1, dosya değişmedi", f"kod {kod}, değişti {degisti}")
    sina(aranan in metin, f"hata nedeni söyleniyor ('{aranan}')", metin[-260:])


def ayni(y, e):
    return y is not None and list(y.columns) == list(e.columns) and len(y) == len(e) and (pd.to_datetime(y["tarih"]) == pd.to_datetime(e["tarih"])).all() \
        and all(((y[c] - e[c]).abs() < 1e-6).all() for c in e.columns if c != "tarih")


import os      # noqa: E402
os.environ["EVDS_API_KEY"] = "sinama"
print(f"kayıtlı tablo: {TABLO.shape}, sütunlar {[str(v)[:10] for v in TABLO.iloc[8, 2:].tolist()]}; depodaki dosya {len(MEVCUT)} kayıt")
kod, metin, yeni, degisti = kos("A  bugünkü dosya")
sina(kod == 0 and ayni(yeni, MEVCUT), "çıkış 0; dosya depodakiyle birebir aynı (97 kayıt)", f"kod {kod}")

def b_(t):
    t.iloc[satir_no("II.3. Diğer"), 1] = "II.3 Diğer kalemler"
red("B  II.3 satırının etiketi değişmiş (eskiden swap toplamı yalnız II.2 ile yazılır, doğru haftanın üstüne binerdi)", "'II.3. Diğer…' kalemi tabloda 0 kez bulundu", boz=b_)
e = MEVCUT.iloc[-1]
print(f"      (eski sürüm olsaydı: 27.11.2026 swap toplamı {e['swap_toplam']:,.0f} yerine {e['swap_forward']:,.0f} mn USD yazılırdı)")

def c_(t):
    t.iloc[satir_no("II.2. Yurt içi para karşılığında"), 1] = "II.2 Forward ve future pozisyonu"
red("C  II.2 satırının etiketi değişmiş", "'II.2. Yurt içi para karşılığında…' kalemi tabloda 0 kez bulundu", boz=c_)

def d_(t):
    t = t.astype(object)
    t.iloc[satir_no("I.A.4 Altın"), 6] = "86.332"
    return t
red("D  son haftada altın hücresi metin (eskiden o hücre sessizce atlanırdı)", "'I.A.4 Altın…' kalemi 27.11.2026 için sayı değil", boz=d_)

def e_(t):
    t = t.astype(object)
    t.iloc[satir_no("I.A. Resmi rezerv"), 5] = float("nan")
    return t
red("E  20 Kasım'da resmî rezerv hücresi boş", "'I.A. Resmi rezerv…' kalemi 20.11.2026 için sayı değil", boz=e_)

def f_(t):
    t = t.astype(object)
    t.iloc[8, 6] = "27 Kasım 2026 (geçici)"
    return t
red("F  son sütunun başlığı tarihe çevrilemiyor (eskiden o hafta sessizce atlanırdı)", "başlık hücresi tarihe çevrilemedi", boz=f_)

def g_(t):
    i = satir_no("II.3. Diğer")
    return pd.concat([t.iloc[:i + 1], t.iloc[[i]], t.iloc[i + 1:]], ignore_index=True)
red("G  II.3 satırı iki kez geçiyor", "'II.3. Diğer…' kalemi tabloda 2 kez bulundu", boz=g_)

def h_(t):
    t = t.astype(object)
    t.iloc[satir_no("I.A.1 Döviz varlıkları"), 6] = 52727
    return t
red("H  son haftada I.A alt kalemleri toplamı tutmuyor", "I.A ≠ I.A.1 + I.A.2 + I.A.3 + I.A.4 + I.A.5 (27.11.2026", boz=h_)

def i_(t):
    t.iloc[satir_no("I.A.3 SDR"), 1] = "I.A.3 Özel çekme hakları"
kod, metin, yeni, degisti = kos("I  doğrulama satırının (SDR) etiketi değişmiş → çekim durmaz, uyarı yazılır", boz=i_)
sina(kod == 0 and ayni(yeni, MEVCUT) and "I.A özdeşliği denetlenemedi" in metin, "çıkış 0, dosya aynı, uyarı var", f"kod {kod}")

def j_(t):
    return t.iloc[:, :5]
red("J  kaynak dosya eski (son iki hafta yok), elimizde daha yenisi var", "elimizdeki son kayıttan (27.11.2026) eski", boz=j_)
red("K  kaynak dosya bayat (önceki dosya yok; 40 gün sonra hâlâ aynı tablo)", "kaynak dosya bayat", tarih="2027-01-06", onceki=False)
red("L  ileri tarihli sütun", "ileri tarihli sütun var", tarih="2026-11-25")
red("M  zip isteği 500 veriyor", "500", zip_durum=500)
kod, metin, yeni, degisti = kos("N  EVDS aylık tablo alınamıyor → haftalık akış aynen çalışır", evds=False)
sina(kod == 0 and ayni(yeni, MEVCUT) and "EVDS aylık geçmiş alınamadı" in metin, "çıkış 0, dosya aynı", f"kod {kod}")
kod, metin, yeni, degisti = kos("O  önceki dosya yok (ilk kurulum) → haftalık tablo + EVDS aylık geçmiş", onceki=False)
sina(kod == 0 and yeni is not None and len(yeni) == 5 + 58 and not yeni.isna().any().any(), "çıkış 0; 5 sütun + 58 ay sonu, boş hücre yok", f"kod {kod} {None if yeni is None else len(yeni)}")

def p_(t):
    t = t.astype(object)
    t[7] = t[6]
    t.iloc[8, 7] = pd.Timestamp("2026-12-04").to_pydatetime()
    return t
kod, metin, yeni, degisti = kos("P  yeni hafta (4 Aralık) yayımlandı → yazılır", boz=p_, tarih="2026-12-10")
sina(kod == 0 and yeni is not None and len(yeni) == len(MEVCUT) + 1 and str(yeni["tarih"].max())[:10] == "2026-12-04", "çıkış 0; bir hafta eklendi", f"kod {kod}")

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
