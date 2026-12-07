#!/usr/bin/env python3
"""site_export.build_home — 'kartı üretilemeyen modül ana sayfadan sessizce düşmez' sınaması.

Paketler geçici bir klasöre yazılır (site_export.DATA oraya çevrilir); depodaki site/data'ya dokunulmaz.
Girdi Excel'leri depodan yalnız OKUNUR. Ağ kullanılmaz.
"""
import contextlib, hashlib, inspect, io, json, re, shutil, sys, tempfile
from pathlib import Path

from _ortak import KOK, KAYIT      # noqa: E402
sys.path.insert(0, str(KOK))
import site_export as s          # noqa: E402
import pandas as pd              # noqa: E402

GERCEK = KOK / "site" / "data"
OKUNAN = ["home.json", "carry.json", "bankacilik.json", "banka_kar.json", "banka_turev.json", "duzenleme.json",
          "piyasa_defter.json", "ppk_metin.json", "atolye.json", "ic_borc.json"]
sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


def imza(html):          # bültenin kart imzası (haberler/haber_topla.py → veri_bolumu) ile aynı
    return hashlib.sha1(re.sub(r"<[^>]+>", "", html or "").strip().encode("utf-8")).hexdigest()[:12]


def kos(ad, hazirla=None, onceki="gercek"):
    """Geçici DATA klasöründe build_home çalıştırır → (yeni home.json, çıktı metni, klasör)"""
    print(f"\n■ {ad}")
    d = Path(tempfile.mkdtemp(prefix="home_"))
    for f in OKUNAN:
        if (GERCEK / f).exists():
            shutil.copy(GERCEK / f, d / f)
    if onceki == "yok":
        (d / "home.json").unlink()
    elif onceki == "bozuk":
        (d / "home.json").write_text("{bozuk json", encoding="utf-8")
    elif isinstance(onceki, dict):
        (d / "home.json").write_text(json.dumps(onceki, ensure_ascii=False), encoding="utf-8")
    eski_data, yamalar = s.DATA, []
    s.DATA = d

    def yama(nesne, ozellik, yeni):
        yamalar.append((nesne, ozellik, getattr(nesne, ozellik)))
        setattr(nesne, ozellik, yeni)

    tampon, hata = io.StringIO(), None
    try:
        if hazirla:
            hazirla(d, yama)
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(tampon):
            s.build_home()
    except Exception as e:      # build_home hiçbir senaryoda düşmemeli
        hata = e
    finally:
        for nesne, ozellik, eski in reversed(yamalar):
            setattr(nesne, ozellik, eski)
        s.DATA = eski_data
    try:
        H = json.loads((d / "home.json").read_text(encoding="utf-8"))
    except Exception:
        H = None
    shutil.rmtree(d, ignore_errors=True)
    if hata:
        print(f"   !! build_home istisna fırlattı: {type(hata).__name__}: {hata}")
    return H, tampon.getvalue(), hata


ONCEKI = json.loads((GERCEK / "home.json").read_text(encoding="utf-8"))
ONCE = {c["link"]: c for c in ONCEKI["cards"]}
SIRA = [c["link"] for c in ONCEKI["cards"]]
print(f"yayındaki home.json: {len(SIRA)} kart")


def patlat(*a, **k):
    raise RuntimeError("sınama: kaynak okunamadı")


def bagla(H):
    return [c["link"] for c in (H or {}).get("cards", [])]


# A) olağan koşu
H, cikti, hata = kos("A  olağan koşu: bütün kartlar üretilir, sorun işareti yok")
sina(hata is None and H is not None, "paket yazıldı")
sina(bagla(H) == SIRA, "kart listesi ve sırası yayındakiyle aynı", f"{bagla(H)}")
sina("sorun" not in (H or {}) or not H["sorun"], "'sorun' işareti yok", str((H or {}).get("sorun")))
sina("üretilemedi" not in cikti, "günlükte uyarı yok", cikti[-200:])
OLAGAN = {c["link"]: c for c in (H or {}).get("cards", [])}

# B) Hazine kartı üretilemiyor → önceki kart, aynı yerde
eski_hz = dict(ONCE["hazine.html"], html="ÖNCEKİ KOŞUNUN HAZİNE METNİ <b>3.046,7</b>")
onceki_B = {"updated": "x", "cards": [eski_hz if c["link"] == "hazine.html" else c for c in ONCEKI["cards"]]}
H, cikti, hata = kos("B  Hazine kartı üretilemiyor (_hazine_yukle hata veriyor)", lambda d, yama: yama(s, "_hazine_yukle", patlat), onceki=onceki_B)
sina(hata is None and H is not None, "paket yazıldı")
sina(bagla(H) == SIRA, "kart sayısı ve sırası değişmedi", f"{len(bagla(H))} kart; eksik: {[x for x in SIRA if x not in bagla(H)]}")
hz = next((c for c in (H or {}).get("cards", []) if c["link"] == "hazine.html"), None)
sina(hz is not None and hz["html"] == eski_hz["html"], "Hazine kartı ÖNCEKİ metniyle duruyor", str(hz)[:120])
sina(hz is not None and imza(hz["html"]) == imza(eski_hz["html"]), "bülten imzası değişmedi (yanlış 'yeni veri' çıkmaz)")
sina((H or {}).get("sorun") == ["hazine.html"], "pakette sorun = ['hazine.html']", str((H or {}).get("sorun")))
sina("hazine.html" in cikti and "önceki kart korundu" in cikti, "günlükte açık uyarı var", cikti[-300:])
sina(all((OLAGAN.get(l) or {}).get("html") == c["html"] for l, c in ((c["link"], c) for c in (H or {}).get("cards", [])) if l != "hazine.html"),
     "öbür kartlar olağan koşudakiyle aynı")

# C) önceki home.json yok + Hazine üretilemiyor → kart yok ama işaretli, betik düşmez
H, cikti, hata = kos("C  önceki paket yok, Hazine üretilemiyor", lambda d, yama: yama(s, "_hazine_yukle", patlat), onceki="yok")
sina(hata is None and H is not None, "paket yazıldı")
sina("hazine.html" not in bagla(H) and len(bagla(H)) == len(SIRA) - 1, "Hazine kartı yok, öbürleri tam", f"{len(bagla(H))} kart")
sina((H or {}).get("sorun") == ["hazine.html"], "pakette sorun = ['hazine.html']", str((H or {}).get("sorun")))
sina("kart ÇIKMADI" in cikti, "günlük kartın çıkmadığını söylüyor", cikti[-300:])

# D) önceki home.json bozuk → koşu sürer
H, cikti, hata = kos("D  önceki paket bozuk JSON, Hazine üretilemiyor", lambda d, yama: yama(s, "_hazine_yukle", patlat), onceki="bozuk")
sina(hata is None and H is not None and len(bagla(H)) == len(SIRA) - 1 and (H or {}).get("sorun") == ["hazine.html"], "paket yazıldı, Hazine işaretli", str((H or {}).get("sorun")))

# E) JSON paketinden okunan kart: carry.json yok
H, cikti, hata = kos("E  carry.json okunamıyor", lambda d, yama: (d / "carry.json").unlink())
sina(bagla(H) == SIRA and (H or {}).get("sorun") == ["carry-trade.html"], "Carry kartı korundu ve işaretlendi", f"{(H or {}).get('sorun')} · {len(bagla(H))} kart")
sina(next((c["html"] for c in (H or {}).get("cards", []) if c["link"] == "carry-trade.html"), None) == ONCE["carry-trade.html"]["html"], "Carry kartı önceki metinle")

# F) BDDK: klasörde okunabilir dosya yok (istisna değil, 'veri yok' dalı)
import bddk_analiz as ba         # noqa: E402
H, cikti, hata = kos("F  BDDK verisi yok (load_latest boş dönüyor)", lambda d, yama: yama(ba, "load_latest", lambda *a, **k: (None, None, None)))
sina(bagla(H) == SIRA and (H or {}).get("sorun") == ["bddk.html"], "BDDK kartı korundu ve işaretlendi", f"{(H or {}).get('sorun')} · {len(bagla(H))} kart")

# G) Yabancı menkul kıymet kartı: hareket dosyası okunamıyor → yarım kart değil, önceki kart
gercek_oku = pd.read_excel


def hareketsiz(yol, *a, **k):
    if "hareket" in str(yol):
        raise RuntimeError("sınama: hareket.xlsx okunamadı")
    return gercek_oku(yol, *a, **k)


H, cikti, hata = kos("G  hareket.xlsx okunamıyor (kartın ikinci yarısı)", lambda d, yama: yama(pd, "read_excel", hareketsiz))
st = next((c for c in (H or {}).get("cards", []) if c["link"] == "tcmb-stok.html"), None)
sina(st is not None and st["html"] == ONCE["tcmb-stok.html"]["html"], "kart yarım yazılmadı, önceki metin duruyor", str(st)[:160])
sina("tcmb-stok.html" in ((H or {}).get("sorun") or []), "tcmb-stok.html işaretlendi", str((H or {}).get("sorun")))

# H) stok serileri hiç yok ('veri yok' dalı)
def stoksuz(yol, *a, **k):
    raise RuntimeError("sınama: csv okunamadı")


H, cikti, hata = kos("H  stok CSV'leri okunamıyor", lambda d, yama: yama(pd, "read_csv", stoksuz))
sina(bagla(H) == SIRA and "tcmb-stok.html" in ((H or {}).get("sorun") or []), "kart korundu ve işaretlendi", f"{(H or {}).get('sorun')} · {len(bagla(H))} kart")

# I) birden çok kart aynı anda üretilemiyor → sıra bozulmaz
def cok(d, yama):
    yama(s, "_hazine_yukle", patlat); yama(s, "_rezerv_hesapla", patlat); yama(s, "_tcmb_faiz_hesapla", patlat)
    (d / "duzenleme.json").write_text("{", encoding="utf-8")


H, cikti, hata = kos("I  dört kart birden üretilemiyor", cok)
sina(bagla(H) == SIRA, "kart sırası aynı", f"{bagla(H)}")
sina(sorted((H or {}).get("sorun") or []) == sorted(["hazine.html", "net-rezerv.html", "tcmb-faiz.html", "duzenlemeler.html"]), "dördü de işaretli", str((H or {}).get("sorun")))

# J) bütün Excel'ler okunamıyor → yine paket yazılır, kartlar önceki hâliyle
H, cikti, hata = kos("J  hiçbir Excel okunamıyor", lambda d, yama: yama(pd, "read_excel", patlat))
sina(hata is None and bagla(H) == SIRA, "betik düşmedi, 21 kart yerinde", f"{len(bagla(H))} kart")
sina(len((H or {}).get("sorun") or []) >= 10, "üretilemeyenler işaretli", str((H or {}).get("sorun")))

# K) sorun işareti kalıcı değil: sonraki olağan koşuda silinir
onceki_K = dict(ONCEKI, sorun=["hazine.html"])
H, cikti, hata = kos("K  önceki pakette sorun işareti var, bu koşu olağan", onceki=onceki_K)
sina("sorun" not in (H or {}) or not H["sorun"], "işaret temizlendi", str((H or {}).get("sorun")))

# L) ana sayfa paketi en son kurulur (öbür paketlerin taze dosyalarını okur)
kaynak = inspect.getsource(s.main)
adlar = re.findall(r'\("(\w+)",\s*build_\w+\)', kaynak)
print("\n■ L  main() sırası:", ", ".join(adlar))
sina(adlar and adlar[-1] == "home", "home paketi listenin sonunda", f"son: {adlar[-1] if adlar else '?'}")
sina(len(adlar) == len(set(adlar)) and len(adlar) >= 20, "liste eksiksiz ve yinelemesiz", str(len(adlar)))

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
