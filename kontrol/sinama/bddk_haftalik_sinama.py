#!/usr/bin/env python3
"""Haftalık BDDK zinciri sınaması.
  1. bddk_analiz.dogrula: eldeki gerçek dosya çiftleri (yayındaki hafta + bir önceki) geçer; bozulmuş kopyalar yakalanır.
  2. bddk_yayinla: tutmayan çiftle bddk_data'ya dokunulmaz; tutan çiftte önce kopya sonra silme.
Depodaki bddk_data ve site/data'ya dokunulmaz (her şey geçici klasörde; git ve site_export çağrıları sahte)."""
import datetime as dt
import shutil
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
from _ortak import KOK, KAYIT      # noqa: E402
sys.path.insert(0, str(KOK))
import pandas as pd            # noqa: E402
import bddk_analiz as ba       # noqa: E402
import bddk_yayinla as by      # noqa: E402

sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


def hata(fn, *a, **k):
    """fn hata verirse iletisini, vermezse None döndürür."""
    try:
        fn(*a, **k)
    except (Exception, SystemExit) as e:
        return f"{type(e).__name__}: {e}"
    return None


# Gerçek çiftler: yayındaki son çekim (dondurulmuş bddk_data) + bir önceki haftanın çekimi (kayıt). Çekim klasörünün
# kendisi (bddk veri çekme) depoda izlenmez. Sıra dosya adındaki çekim zamanına göredir.
SRC = (KAYIT / "bddk_onceki", KOK / "bddk_data")
cekim = lambda p: p.name.split("_")[3:5]
tl_hepsi = sorted((p for k in SRC for p in k.glob("bddk_krediler_TL_*.xls*")), key=cekim)
usd_hepsi = sorted((p for k in SRC for p in k.glob("bddk_krediler_USD_*.xls*")), key=cekim)


def esi(f):
    gun = f.name.split("_")[3]
    aday = [u for u in usd_hepsi if u.name.split("_")[3] == gun]
    return min(aday, key=lambda u: abs(u.stat().st_mtime - f.stat().st_mtime)) if aday else None


print("■ 1  gerçek dosya çiftleri")
gecen, kalan, okunamayan = 0, [], 0
for f in tl_hepsi:
    u = esi(f)
    if u is None:
        continue
    try:
        T, U = ba._parse_blocks(f), ba._parse_blocks(u)
    except Exception:
        okunamayan += 1          # eski 61 kolonlu dosyalar: _parse_blocks zaten reddediyor
        continue
    h = hata(ba.dogrula, T, U)
    if h:
        kalan.append((f.name, h[:200]))
    else:
        gecen += 1
sina(gecen == 2 and not kalan and not okunamayan, f"{gecen} gerçek çiftin hepsi doğrulamadan geçti", str(kalan[:2]))

TL_SON, USD_SON = tl_hepsi[-1], usd_hepsi[-1]
T0, U0 = ba._parse_blocks(TL_SON), ba._parse_blocks(USD_SON)
oz = ba.dogrula(T0, U0)
sina(oz["hafta"] == 53 and 30 < oz["kur"] < 80 and oz["son"] == T0["sektor"][0].iloc[-1], "özet: 53 hafta, son hafta ve TL÷USD oranı", str(oz))


def kopya(B):
    return {g: b.copy() for g, b in B.items()}


def boz(fn, hedef="TL"):
    """Son gerçek çiftin kopyasını bozar, dogrula'nın iletisini döndürür (geçerse None)."""
    T, U = kopya(T0), kopya(U0)
    fn(T if hedef == "TL" else U)
    return hata(ba.dogrula, T, U)


print("\n■ 2  bozulmuş çiftler yakalanır")
C = ba._col
h = boz(lambda B: B.pop("katilim"))
sina(h and "Katılım bloğu yok" in h, "bir grup bloğu eksik (çekimde grup seçilememiş)", h)
h = boz(lambda B: B.pop("kamu"), "USD")
sina(h and "USD dosyasında Kamu bloğu yok" in h, "USD dosyasında grup eksik", h)
h = boz(lambda B: B.__setitem__("yerli", B["yerli"].iloc[:-1].reset_index(drop=True)))
sina(h and "TL/Yerli Özel haftaları" in h and "52 hafta" in h, "bir grubun son haftası eksik (grup bir hafta geride)", h)
h = boz(lambda B: B.update({g: b.iloc[:-1].reset_index(drop=True) for g, b in B.items()}), "USD")
sina(h and "USD/Sektör haftaları" in h, "USD dosyası bir hafta geride", h)
h = boz(lambda B: B.update({g: b.iloc[30:].reset_index(drop=True) for g, b in B.items()}))
sina(h and "bir yıl önceki hafta dosyada yok" in h, "dosya yalnız 23 haftalık (yıllık değişim yanlış haftaya göre çıkardı)", h)


def hafta_sil(B):
    for g in list(B):
        B[g] = B[g].drop(index=40).reset_index(drop=True)


h = boz(hafta_sil)
sina(h and "haftalar ardışık değil" in h and "14" in h, "aradan bir hafta eksik", h)


def karistir(B):          # tanınmayan bir grup bloğu sektöre karışmış: aynı haftalar iki kez
    B["sektor"] = pd.concat([B["sektor"], B["kamu"]]).sort_values(0).reset_index(drop=True)


h = boz(karistir)
sina(h and "aynı hafta iki kez" in h, "sektör tablosuna başka bir blok karışmış", h)


# son haftayı bugünden dört hafta ileriye taşıyacak kadar gün (tam hafta; sınama hangi gün çalışırsa çalışsın ileride kalır)
KAYMA = max(0, (pd.Timestamp.today().normalize() - T0["sektor"][0].iloc[-1]).days // 7 * 7) + 28


def gelecek(B):
    for g in list(B):
        B[g] = B[g].copy()
        B[g][0] = B[g][0] + pd.Timedelta(days=KAYMA)


T, U = kopya(T0), kopya(U0)
gelecek(T), gelecek(U)
h = hata(ba.dogrula, T, U)
sina(h and "son hafta gelecekte" in h, "son hafta gelecekte", h)


def nan_son(B):
    B["sektor"].iloc[-1, C("kredi_toplam", ba.TP)] = float("nan")


h = boz(nan_son)
sina(h and "TL/Sektör/kredi_toplam son iki haftada boş (TP)" in h, "son haftada boş hücre", h)


def nan_grup(B):
    B["yabanci"].iloc[-2, C("mevduat", ba.TOPLAM)] = float("nan")


h = boz(nan_grup, "USD")
sina(h and "USD/Yabancı/mevduat son iki haftada boş (TOPLAM)" in h, "bir grubun önceki haftasında boş hücre", h)


def kaydir(B):            # kolon kayması: konut TP yerine taşıt TP
    B["sektor"][C("konut", ba.TP)] = B["sektor"][C("tasit", ba.TP)]


h = boz(kaydir)
sina(h and "TL/Sektör/konut: TP + YP = TOPLAM tutmuyor" in h, "kolon kayması (TP + YP ≠ TOPLAM)", h)


def grup_cift(B):         # 'Yerli Özel' bloğuna Kamu verisi gelmiş (tıklama tutmamış, sayfa önceki grubu göstermiş)
    B["yerli"] = B["kamu"].copy()


h = boz(grup_cift)
sina(h and "mevduatta dört grubun toplamı sektörle tutmuyor" in h, "bir grup bloğu başka grubun verisiyle gelmiş", h)


def grup_sektor(B):       # 'Katılım' bloğuna sektörün kendisi gelmiş
    B["katilim"] = B["sektor"].copy()


h = boz(grup_sektor, "USD")
sina(h and "USD: mevduatta dört grubun toplamı" in h, "bir grup bloğu sektörün kendisiyle gelmiş", h)

T, U = kopya(T0), kopya(T0)          # USD seçimi tutmamış: iki dosya da TL
h = hata(ba.dogrula, T, U)
sina(h and "aynı para biriminde" in h and "USD seçimi tutmamış" in h, "USD dosyası aslında TL (para birimi seçimi tutmamış)", h)


def kur_boz(B):           # USD dosyasında bir büyük kalem başka kaleme ait
    for g in list(B):
        for p in (ba.TP, ba.YP, ba.TOPLAM):
            B[g][C("mevduat", p)] = B[g][C("mevduat", p)] * 1.06


h = boz(kur_boz, "USD")
sina(h and "TL ÷ USD oranı kalemler arasında tutmuyor" in h, "TL ÷ USD oranı kalemler arasında tutmuyor", h)

print("\n■ 3  başlık denetimi (_parse_blocks)")
d = Path(tempfile.mkdtemp(prefix="bddk_h_"))
ham = pd.read_excel(TL_SON, header=None)
# Dondurulmuş gerçek dosyalar 18.12.2026 öncesi düzendedir (devlet tahvilinin tek kalemi): ham dosyada sonraki kalemler
# 6 kolon soldadır. C ayrıştırılmış bloklar içindir, HC ham dosya için.
HC = lambda it, p: ba._col(it, p) - (6 if ba.ITEMS.index(it) > ba.ITEMS.index("devlet_tahvil_itfa") else 0)


def yaz(df, ad):
    p = d / ad
    df.to_excel(p, header=False, index=False)
    return p


sina(hata(ba._parse_blocks, yaz(ham, "bddk_krediler_TL_ayni.xlsx")) is None, "yeniden yazılan gerçek dosya okunuyor")
x = ham.copy()
x.iloc[0, HC("konut", ba.TP)], x.iloc[0, HC("tasit", ba.TP)] = x.iloc[0, HC("tasit", ba.TP)], x.iloc[0, HC("konut", ba.TP)]
h = hata(ba._parse_blocks, yaz(x, "bddk_krediler_TL_yanlis_kalem.xlsx"))
sina(h and "başlık satırı beklenen kalemlerle tutmuyor" in h and "konut kolonunda" in h, "yanlış kalem seçilmiş (kolon sayısı tutuyor, başlık tutmuyor)", h)
x = ham.copy()
x.iloc[0, HC("mevduat", ba.TP)] = float("nan")
h = hata(ba._parse_blocks, yaz(x, "bddk_krediler_TL_bos_baslik.xlsx"))
sina(h and "mevduat kolonunda 'boş başlık'" in h, "başlığı boş kolon", h)
x = ham.iloc[:, :61]
h = hata(ba._parse_blocks, yaz(x, "bddk_krediler_TL_eksik_kolon.xlsx"))
sina(h and "kolon var" in h, "eksik kolon (eski denetim duruyor)", h)

print("\n■ 4  bddk_yayinla: denetim ve yerleştirme")
# Bu bölümün dosyaları eski düzendedir; devlet tahvili denetimi (tahvil_tam) 6. bölümde yeni düzenli çiftle sınanır.
gercek_tahvil_tam, ba.tahvil_tam = ba.tahvil_tam, lambda *a: None


def ortam(tl=None, usd=None, yayinda=(TL_SON, USD_SON)):
    """Geçici SRC + DST kurar; bddk_yayinla'yı oraya yönlendirir."""
    kok = Path(tempfile.mkdtemp(prefix="bddk_y_", dir=d))
    src, dst = kok / "cek", kok / "bddk_data"
    src.mkdir(), dst.mkdir()
    for f in yayinda:
        shutil.copy2(f, dst / f.name)
    for f in (tl, usd):
        if f is not None:
            shutil.copy2(f, src / f.name)
    by.SRC, by.DST = src, dst
    return src, dst


def icerik(dst):
    return sorted((p.name, p.stat().st_size) for p in dst.iterdir())


ONCEKI_TL = [f for f in tl_hepsi if f.name.split("_")[3] == "20261127"][-1]
ONCEKI_USD = [f for f in usd_hepsi if f.name.split("_")[3] == "20261127"][-1]

# 4a: tutan çift — önce kopya, sonra silme
src, dst = ortam(TL_SON, USD_SON, yayinda=(ONCEKI_TL, ONCEKI_USD))
tl, usd = by.sec()
oz = by.denetle(tl, usd)
by.yerlestir(tl, usd)
sina(icerik(dst) == sorted((f.name, f.stat().st_size) for f in (TL_SON, USD_SON)), "tutan çift: yeni iki dosya yerinde, eski hafta silindi", str(icerik(dst)))
sina(oz["son"].strftime("%d.%m.%Y") == "27.11.2026", "denetim özeti: son hafta 27.11.2026", str(oz))

# 4b: aynı çift ikinci kez (push yinelemesi): dosyalar silinmez
by.yerlestir(*by.sec())
sina(len(icerik(dst)) == 2, "aynı çift yeniden yayımlanınca dosyalar yerinde kalır")

# 4c: yalnız TL var
src, dst = ortam(TL_SON, None)
once = icerik(dst)
h = hata(by.sec)
sina(h and "USD dosyası yok" in h and "DOKUNULMADI" in h and icerik(dst) == once, "USD dosyası yoksa yayın yok, bddk_data aynı", h)

# 4d: geriye gidiş
src, dst = ortam(ONCEKI_TL, ONCEKI_USD, yayinda=(TL_SON, USD_SON))
once = icerik(dst)
h = hata(lambda: by.denetle(*by.sec()))
sina(h and "ESKİ" in h and "20.11.2026" in h and "27.11.2026" in h and icerik(dst) == once, "eski haftalı çift yayımlanmaz (geriye gidiş)", h)

# 4e: TL yeni, USD eski hafta (USD çekimi tutmamış, eski dosya en yeni USD olarak duruyor)
src, dst = ortam(TL_SON, ONCEKI_USD, yayinda=(ONCEKI_TL, ONCEKI_USD))
once = icerik(dst)
h = hata(lambda: by.denetle(*by.sec()))
sina(h and "yayımlanamaz" in h and "USD/Sektör haftaları" in h and icerik(dst) == once, "TL yeni, USD eski hafta: yayın yok, bddk_data aynı", h)

# 4f: bozuk Excel
src, dst = ortam(TL_SON, USD_SON)
(src / USD_SON.name).write_bytes(b"bu bir excel degil")
once = icerik(dst)
h = hata(lambda: by.denetle(*by.sec()))
sina(h and "yayımlanamaz" in h and "DOKUNULMADI" in h and icerik(dst) == once, "bozuk dosya: yayın yok, bddk_data aynı", h)

# 4g: bir grubu eksik çekilmiş dosya (dosya düzeyinde: Katılım ayraç satırı ve bloğu yok)
src, dst = ortam(TL_SON, USD_SON, yayinda=(ONCEKI_TL, ONCEKI_USD))
i = ham.index[ham[0].astype(str).str.strip() == "Katılım"][0]
ham.iloc[:i].to_excel(src / TL_SON.name, header=False, index=False)
once = icerik(dst)
h = hata(lambda: by.denetle(*by.sec()))
sina(h and "Katılım bloğu yok" in h and icerik(dst) == once, "bir grubu eksik çekilmiş dosya: yayın yok, bddk_data aynı", h)

# 4h: kopya yarıda kalırsa eski çift durur
src, dst = ortam(TL_SON, USD_SON, yayinda=(ONCEKI_TL, ONCEKI_USD))
once = icerik(dst)
gercek_kopya, sayac = shutil.copy2, {"n": 0}


def bozuk_kopya(a, b):
    sayac["n"] += 1
    if sayac["n"] == 2:
        raise OSError("disk dolu")
    return gercek_kopya(a, b)


by.shutil.copy2 = bozuk_kopya
try:
    h = hata(lambda: by.yerlestir(*by.sec()))
finally:
    by.shutil.copy2 = gercek_kopya
sina(h and "kopyalanamadı" in h and icerik(dst) == once, "kopya yarıda kalırsa eski çift yerinde, artık dosya yok", f"{h} · {icerik(dst)}")

ba.tahvil_tam = gercek_tahvil_tam

print("\n■ 6  devlet tahvilleri: üç portföyün toplamı (18.12.2026)")
YT = next((KAYIT / "bddk_yeni").glob("bddk_krediler_TL_*.xlsx"))
YU = next((KAYIT / "bddk_yeni").glob("bddk_krediler_USD_*.xlsx"))
TY, UY = ba._parse_blocks(YT), ba._parse_blocks(YU)
sina(hata(ba.dogrula, TY, UY) is None and hata(ba.tahvil_tam, TY, UY) is None, "yeni düzenli gerçek çift: doğrulama ve tahvil denetimi geçiyor",
     str(hata(ba.dogrula, TY, UY) or hata(ba.tahvil_tam, TY, UY)))
y1 = ba.hesapla(TY, UY)[0]
dt_tl = next(r for r in y1 if r["label"] == "Devlet Tahvilleri")
dt_usd = next(r for r in y1 if r["label"] == "Devlet Tahvilleri (USD)")
sek = TY["sektor"]
parca = [float(sek[C(it, ba.TP)].iloc[-1]) for it in ba.DT_UC]
sina([round(x) for x in parca] == [315317, 2573802, 1655964] and abs(dt_tl["toplam"] - sum(parca)) < 1e-6 and round(dt_tl["toplam"]) == 4545083,
     "TL devlet tahvilleri = üç kalemin toplamı (11.12.2026: 4.545.083 milyon TL)", f"{parca} → {dt_tl['toplam']}")
onceki = sum(float(sek[C(it, ba.TP)].iloc[-2]) for it in ba.DT_UC)
sina(abs(dt_tl["hafta"] - (sum(parca) / onceki - 1) * 100) < 1e-9 and round(dt_tl["hafta"], 2) == 1.67, "haftalık değişim toplam üzerinden (%1,67)", str(dt_tl["hafta"]))
sina(round(dt_usd["toplam"]) == 6194 and all(dt_tl[g] is not None for g in ("kamu", "yerli", "yabanci")), "USD satırı ve grup kırılımı toplamdan", str(dt_usd))
e1 = ba.hesapla(T0, U0)[0]
sina(not any(r["label"].startswith("Devlet Tahvilleri") for r in e1) and len(e1) == len(y1) - 2,
     "eski düzenli dosyada (tek kalem) 'Devlet Tahvilleri' satırı KURULMAZ — eksik toplam yazılmaz")
h = hata(ba.tahvil_tam, T0, U0)
sina(h and "devlet_tahvil_dkg" in h and "eski düzenle" in h, "eski düzenli dosya tahvil denetiminden geçmez", h)
src, dst = ortam(TL_SON, USD_SON, yayinda=(ONCEKI_TL, ONCEKI_USD))
once = icerik(dst)
h = hata(lambda: by.denetle(*by.sec()))
sina(h and "eski düzenle" in h and "DOKUNULMADI" in h and icerik(dst) == once, "eski düzenli çift yayımlanmaz, bddk_data aynı", h)
bozuk = {g: b.copy() for g, b in TY.items()}
bozuk["sektor"][C("devlet_tahvil_itfa", ba.TOPLAM)] = bozuk["sektor"][C("kredi_toplam", ba.TOPLAM)]
h = hata(ba.tahvil_tam, bozuk, UY)
sina(h and "tutarsız" in h, "kaymış kalem (toplam, menkul değerleri aşıyor) yakalanır", h)
cek_kaynak = (KOK / "bddk haftalik" / "cek.py").read_text(encoding="utf-8")
sina(all(f'("{k}", "- Devlet Tahvilleri (Bilgi için)")' in cek_kaynak for k in ("5874", "5876", "5878"))
     and "bddk haftalik/cek.py" in (KOK / "bddk_otomatik.sh").read_text(encoding="utf-8")
     and "enhanced_manual_scraper.py\"" not in (KOK / "bddk_otomatik.sh").read_text(encoding="utf-8"),
     "çekim betiği üç devlet tahvili kalemini de ister; yerel yedek aynı betiği kullanır")

print("\n■ 5  site paketi ve ana sayfa kartı aynı denetimi kullanır")
kaynak = (KOK / "site_export.py").read_text(encoding="utf-8")
sina(kaynak.count("ba.dogrula(tl_b, usd_b)") == 2, "build_bddk ve ana sayfa BDDK kartı dogrula çağırıyor")
yay = (KOK / "bddk_yayinla.py").read_text(encoding="utf-8")
sina(yay.index("ozet = denetle(tl, usd)") < yay.index("yerlestir(tl, usd)\n\n    # Statik") and "old.unlink()" in yay.split("def yerlestir")[1].split("os.replace")[1],
     "yayın betiğinde sıra: denetle → kopyala → sil")
gercek = sorted(p.name for p in (KOK / "bddk_data").glob("bddk_*"))
sina(gercek == sorted([TL_SON.name, USD_SON.name]), "depodaki bddk_data'ya dokunulmadı", str(gercek))

shutil.rmtree(d, ignore_errors=True)
print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
