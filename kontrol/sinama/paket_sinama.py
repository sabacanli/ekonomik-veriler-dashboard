#!/usr/bin/env python3
"""site_export paket kurucuları — 'yarım sayfa yayımlanmaz' sınaması.
Her senaryoda bir girdi bozulur; kurucu hata vermeli ve paketi YAZMAMALI. Paketler geçici klasöre yazılır."""
import contextlib, io, json, shutil, sys, tempfile
from pathlib import Path

from _ortak import KOK, KAYIT      # noqa: E402
sys.path.insert(0, str(KOK))
import site_export as s      # noqa: E402
import pandas as pd          # noqa: E402

sonuc = []
gercek_excel, gercek_csv, gercek_oku = pd.read_excel, pd.read_csv, Path.read_text


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


def kos(ad, kurucu, paket, aranan=None, excel=None, csv=None, oku=None):
    """excel/csv/oku: (yol, *a, **k) → None dönerse gerçek okuyucu çalışır; istisna fırlatabilir ya da veri döndürebilir."""
    print(f"\n■ {ad}")
    d = Path(tempfile.mkdtemp(prefix="paket_"))
    for f in ("tcmb_faiz.json", "mevduat.json"):      # bazı kurucuların okuduğu paketler
        if (KOK / "site" / "data" / f).exists():
            shutil.copy(KOK / "site" / "data" / f, d / f)

    def sar(gercek, kanca):
        def fn(yol, *a, **k):
            if kanca:
                r = kanca(yol, *a, **k)
                if r is not None:
                    return r
            return gercek(yol, *a, **k)
        return fn

    def oku_sar(self, *a, **k):
        if oku:
            r = oku(self)
            if r is not None:
                return r
        return gercek_oku(self, *a, **k)

    once = (d / paket).read_bytes() if (d / paket).exists() else None
    eski_data = s.DATA
    s.DATA, pd.read_excel, pd.read_csv, Path.read_text = d, sar(gercek_excel, excel), sar(gercek_csv, csv), oku_sar
    tampon, hata = io.StringIO(), None
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(tampon):
            getattr(s, kurucu)()
    except Exception as e:
        hata = e
    finally:
        s.DATA, pd.read_excel, pd.read_csv, Path.read_text = eski_data, gercek_excel, gercek_csv, gercek_oku
    yazildi = ((d / paket).read_bytes() if (d / paket).exists() else None) != once
    icerik = json.loads((d / paket).read_text(encoding="utf-8")) if yazildi else None
    shutil.rmtree(d, ignore_errors=True)
    if aranan is None:
        sina(hata is None and yazildi, "olağan girdiyle paket yazıldı", f"{type(hata).__name__}: {hata}")
    else:
        print(f"      {type(hata).__name__ if hata else 'hata yok'}: {str(hata)[:200]}")
        sina(hata is not None and not yazildi, "kurucu hata verdi, paket YAZILMADI", f"yazıldı={yazildi}")
        sina(aranan in str(hata), f"neden söyleniyor ('{aranan}')", str(hata)[:200])
    return icerik


def patlat(parca):
    def kanca(yol, *a, **k):
        if parca in str(yol):
            raise RuntimeError(f"sınama: {parca} okunamadı")
    return kanca


def sayfa_patlat(dosya, sayfa):
    def kanca(yol, *a, **k):
        if dosya in str(yol) and k.get("sheet_name") == sayfa:
            raise ValueError(f"Worksheet named '{sayfa}' not found")
    return kanca


# ── yabancı menkul kıymet stoku ──
P = kos("stok 1  olağan", "build_tcmb_stok", "tcmb_stok.json")
YAYIN = json.loads((KOK / "site" / "data" / "tcmb_stok.json").read_text(encoding="utf-8"))
sina(P is not None and P["stok"] == YAYIN["stok"] and P["ozet_html"] == YAYIN["ozet_html"], "stok ve özet yayındakiyle birebir aynı")


def dibs_eski(yol, *a, **k):
    if "raw_DIBS_Stok" in str(yol):
        df = gercek_csv(yol, *a, **k)
        return df.iloc[:-1]


kos("stok 2  DİBS stoku bir hafta geride (eskiden iki farklı haftanın stoku toplanırdı)", "build_tcmb_stok", "tcmb_stok.json", "farklı haftalara ait", csv=dibs_eski)


def dibs_bos(yol, *a, **k):
    if "raw_DIBS_Stok" in str(yol):
        return gercek_csv(yol, *a, **k).iloc[:0]


kos("stok 3  DİBS stoku boş (eskiden sıfır sayılır, 'DİBS 0 milyon USD' yazılırdı)", "build_tcmb_stok", "tcmb_stok.json", "eksik ya da farklı haftalara ait", csv=dibs_bos)

# ── rezerv ──
kos("rezerv 1  olağan", "build_rezerv", "rezerv.json")
kos("rezerv 2  likidite.xlsx okunamıyor (eskiden swap hariç rakamlar sessizce düşerdi)", "build_rezerv", "rezerv.json", "swap hariç seri üretilemedi", excel=patlat("likidite.xlsx"))


def swapsiz(yol, *a, **k):
    if "net_rezerv.xlsx" in str(yol) and k.get("sheet_name") == "Gunluk":
        return gercek_excel(yol, *a, **k).drop(columns=["net_swap_doviz"])


kos("rezerv 3  net_swap_doviz kolonu yok (eskiden altın swapını iki kez sayan eski formüle dönülürdü)", "build_rezerv", "rezerv.json", "net_swap_doviz kolonu yok", excel=swapsiz)

# ── cari ──
kos("cari 1  olağan", "build_cari", "cari.json")
kos("cari 2  ödemeler dengesi tablosu okunamıyor", "build_cari", "cari.json", "ödemeler dengesi tablosu okunamadı", excel=patlat("odemeler_dengesi_tablo"))
kos("cari 3  bileşen dosyası okunamıyor", "build_cari", "cari.json", "cari bileşenleri üretilemedi", excel=patlat("cari_bilesen"))

# ── TCMB doğrudan alım ──
P = kos("alım 1  olağan", "build_tcmb_alim", "tcmb_alim.json")
# karşılaştırma: düzeltmeden önceki yayın (27afefb sürümündeki site/data/tcmb_alim.json; aylık işlem sayıları)
YAYIN = json.loads((KAYIT / "tcmb_alim_27afefb.json").read_text(encoding="utf-8"))
if P:
    fark = [(a, e, y) for a, e, y in zip(P["aylik"]["ay"], YAYIN["aylik"]["islem"], P["aylik"]["islem"]) if e != y]
    sina(len(fark) == 14 and all(y > e for _, e, y in fark) and fark[0][0] == "2009-12-01" and fark[-1][0] == "2011-05-01"
         and sum(1 for _, e, _y in fark if e == 0) == 13,
         "işlem sayısı yalnız ihale numarası boş olan 14 ayda değişti (2009-12…2010-12: 0 → gerçek sayı; 2011-05: 5 → 8)", str(fark))
    print("      örnek:", ", ".join(f"{a[:7]}: {e}→{y}" for a, e, y in fark[:4]))
    P2, Y2 = dict(P), dict(YAYIN)
    for x in (P2, Y2):
        x.pop("updated", None); x["aylik"] = dict(x["aylik"], islem=None)
    # Haftalık alım tutarı (mlr TL, tek hane) kesirlerin toplamından yuvarlanır; tam ,x5'e denk gelen bir haftada son hane
    # toplama sırasına göre değişir (pandas 2: 2,5 · pandas 3: 2,6). Bu tek hanelik ortam farkı sınamada hoş görülür.
    hp, hy = P2["api"]["alim_hafta"]["nom"], Y2["api"]["alim_hafta"]["nom"]
    oynak = [i for i, (a, b) in enumerate(zip(hp, hy)) if a != b]
    sina(len(hp) == len(hy) and len(oynak) <= 2 and all(abs(hp[i] - hy[i]) < 0.11 for i in oynak),
         "haftalık alım tutarları yayındakiyle aynı (en çok iki haftada son hane yuvarlaması)", str([(i, hp[i], hy[i]) for i in oynak][:5]))
    for x in (P2, Y2):
        x["api"] = dict(x["api"], alim_hafta=dict(x["api"]["alim_hafta"], nom=None))
    sina(P2 == Y2, "paketin geri kalanı yayındakiyle birebir aynı")
    sina("Diğer" not in set(P["islemler"]["tur"]), "tür kırılımında 'Diğer' yok")
kos("alım 2  Hazine dosyasında TÜFE sayfası yok (27.11–04.12 olayı)", "build_tcmb_alim", "tcmb_alim.json", "sayfası okunamadı",
    excel=sayfa_patlat("hazine_ihale_verileri", "TL Cinsi TUFE Endeksli Senetler"))
kos("alım 3  analitik bilanço dosyası okunamıyor (eskiden üç grafik sessizce gizlenirdi)", "build_tcmb_alim", "tcmb_alim.json", "analitik_aktif.csv okunamadı", csv=patlat("analitik_aktif"))


def oku_patlat(parca):
    def kanca(yol):
        if parca in str(yol):
            raise OSError(f"sınama: {parca} okunamadı")
    return kanca


kos("alım 4  resmî referans dosyası okunamıyor", "build_tcmb_alim", "tcmb_alim.json", "resmi_referans.json okunamadı", oku=oku_patlat("resmi_referans"))
kos("alım 5  borçlanma programı okunamıyor (kira sertifikaları yanlış sınıflanırdı)", "build_tcmb_alim", "tcmb_alim.json", "borçlanma programı okunamadı", oku=oku_patlat("program.json"))

# ── para politikası ──
kos("faiz 1  olağan", "build_tcmb_faiz", "tcmb_faiz.json")


def kotasyonsuz(yol, *a, **k):
    if "tcmb_faiz.xlsx" in str(yol) and k.get("sheet_name") == "Gunluk":
        df = gercek_excel(yol, *a, **k)
        df["politika_g"] = float("nan")
        return df


kos("faiz 2  günlük kotasyon sütunu boş (eskiden BIS aylık değeri güncelmiş gibi basılırdı)", "build_tcmb_faiz", "tcmb_faiz.json", "günlük seriden okunamadı", excel=kotasyonsuz)

# ── düzenleme çizelgesi ──
P = kos("düzenleme 1  olağan", "build_duzenleme", "duzenleme.json")
sina(P is not None and P["kapsam"]["olay"] == json.loads((KOK / "site" / "data" / "duzenleme.json").read_text(encoding="utf-8"))["kapsam"]["olay"], "olay sayısı yayındakiyle aynı")
yil = sorted((KOK / "duzenleme" / "olaylar").glob("*.json"))[1].name
kos(f"düzenleme 2  {yil} okunamıyor (eskiden o yılın kararları çizelgeden sessizce düşerdi)", "build_duzenleme", "duzenleme.json", f"{yil} okunamadı", oku=oku_patlat(f"olaylar/{yil}"))

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
