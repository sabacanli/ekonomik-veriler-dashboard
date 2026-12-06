#!/usr/bin/env python3
"""veri_cek.py sınaması: sahte betiklerle çalıştırma, neden seçimi, zaman aşımı, durum kaydı.
Depodaki site/data/kosu.json'a dokunulmaz (--kayit ile geçici dosya)."""
import contextlib, io, json, os, shutil, sys, tempfile, time
from pathlib import Path

from _ortak import KOK, KAYIT      # noqa: E402
sys.path.insert(0, str(KOK))
import veri_cek as vc      # noqa: E402

sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


d = Path(tempfile.mkdtemp(prefix="vc_"))
BETIK = {
    "iyi.py": 'print("  ✓ 622 hafta yazıldı")\n',
    "hata.py": 'import sys\nprint("EVDS çekiliyor…")\nprint("HATA: EVDS boş yanıt verdi (TP.AB.A01, 01-01-2026 → 05-12-2026) — dosya YAZILMADI, önceki veri duruyor", file=sys.stderr)\nsys.exit(1)\n',
    "istisna.py": 'print("başladı")\nd = {}\nprint(d["yok"])\n',
    "yavas.py": 'import time\nprint("bekliyor", flush=True)\ntime.sleep(30)\n',
    "cikis.py": 'import sys\nsys.exit("API anahtarı bulunamadı")\n',
    "eksik.py": 'import sys\nprint("EKSİK VERİ — dosya YAZILMADI: TÜFE Endeksli indirilemedi (3 deneme)")\nsys.exit(1)\n',
    "sessiz.py": 'import sys\nsys.exit(3)\n',
}
for ad, icerik in BETIK.items():
    (d / ad).write_text(icerik, encoding="utf-8")
KAYIT = d / "kosu.json"
GERCEK_KAYIT = KOK / "site" / "data" / "kosu.json"
gercek_once = GERCEK_KAYIT.read_bytes() if GERCEK_KAYIT.exists() else None


def kos(moduller, *arg, actions=False, sure=3):
    eski = (vc.MODULLER, vc.SURE, os.environ.get("GITHUB_ACTIONS"))
    vc.MODULLER, vc.SURE = [(ad, str(d / yol)) for ad, yol in moduller], sure
    os.environ.pop("GITHUB_ACTIONS", None)
    if actions:
        os.environ["GITHUB_ACTIONS"] = "true"
    tampon, t0 = io.StringIO(), time.time()
    try:
        with contextlib.redirect_stdout(tampon):
            kod = vc.main(["--kayit", str(KAYIT), *arg])
    finally:
        vc.MODULLER, vc.SURE = eski[0], eski[1]
        os.environ.pop("GITHUB_ACTIONS", None)
        if eski[2]:
            os.environ["GITHUB_ACTIONS"] = eski[2]
    K = json.loads(KAYIT.read_text(encoding="utf-8")) if KAYIT.exists() else {}
    return kod, tampon.getvalue(), K, time.time() - t0


print("■ 1  neden seçimi")
N = vc.neden_bul
sina(N("a\nHATA: x — dosya YAZILMADI, önceki veri duruyor\nTraceback…\nValueError: y", 1).startswith("HATA: x"), "betiğin kendi HATA satırı önceliklidir")
sina(N("başladı\nTraceback (most recent call last):\n  File x\nKeyError: 'yok'", 1) == "KeyError: 'yok'", "yoksa istisna satırı")
sina(N("bir\niki\n\n", 2) == "iki", "yoksa son dolu satır")
sina(N("", 3) == "çıkış kodu 3, çıktı yok", "çıktı yoksa çıkış kodu")
sina(N("GERİYE GİDEN VERİ — dosya YAZILMADI: Kuponsuz 94 → 60 satır", 1).startswith("GERİYE GİDEN"), "Hazine'nin 'geriye giden veri' satırı tanınır")

print("\n■ 2  bulut koşusu: bir betik düşer, kalanlar çalışır")
LISTE = [("İyi Modül", "iyi.py"), ("Boş Yanıt", "hata.py"), ("İstisna", "istisna.py"), ("Yavaş", "yavas.py"), ("Anahtar Yok", "cikis.py"),
         ("Hazine Eksik", "eksik.py"), ("Sessiz", "sessiz.py"), ("Dosyası Yok", "yok.py"), ("Son İyi", "iyi.py")]
kod, metin, K, sure = kos(LISTE, actions=True)
C = K.get("cekim", {})
sina(kod == 0, "çıkış 0 (çekim hatası koşuyu durdurmaz)", f"kod {kod}")
sina(metin.count("güncellendi") == 2 and "✓ Son İyi güncellendi" in metin, "düşenlerden sonraki modül de çalıştı")
sina(sorted(C) == sorted(["Boş Yanıt", "İstisna", "Yavaş", "Anahtar Yok", "Hazine Eksik", "Sessiz", "Dosyası Yok"]), "yedi başarısız modül kayıtta, başarılılar yok", str(sorted(C)))
sina(C.get("Boş Yanıt", {}).get("neden", "").startswith("HATA: EVDS boş yanıt verdi (TP.AB.A01"), "neden: betiğin kendi hata satırı", str(C.get("Boş Yanıt")))
sina(C.get("İstisna", {}).get("neden") == "KeyError: 'yok'", "neden: istisna satırı", str(C.get("İstisna")))
sina("zaman aşımı (3 sn)" in C.get("Yavaş", {}).get("neden", "") and sure < 25, "zaman aşımı: betik durduruldu, koşu beklemedi", f"{sure:.0f} sn · {C.get('Yavaş')}")
sina(C.get("Anahtar Yok", {}).get("neden") == "API anahtarı bulunamadı", "neden: sys.exit iletisi", str(C.get("Anahtar Yok")))
sina(C.get("Hazine Eksik", {}).get("neden", "").startswith("EKSİK VERİ"), "neden: EKSİK VERİ satırı", str(C.get("Hazine Eksik")))
sina(C.get("Sessiz", {}).get("neden") == "çıkış kodu 3, çıktı yok", "neden: çıktı yoksa çıkış kodu", str(C.get("Sessiz")))
sina("can't open file" in C.get("Dosyası Yok", {}).get("neden", "") and str(d) not in json.dumps(K, ensure_ascii=False), "eksik betik kayıtta; geçici klasör yolu kayda girmedi", str(C.get("Dosyası Yok")))
sina(metin.count("::warning::") == 7 and "::warning::Boş Yanıt güncellenemedi (atlandı; önceki veri duruyor) — HATA: EVDS boş yanıt" in metin, "Actions uyarı satırları nedeniyle birlikte")
sina("Başarısız modüller: Boş Yanıt (1. koşu)" in metin, "özet satırı", metin[-300:])
sina(all(v["kosu"] == 1 and v["ortam"] == "bulut" for v in C.values()), "sayaç 1, ortam bulut")
sina("EVDS çekiliyor…" in metin and "622 hafta yazıldı" in metin, "betiklerin çıktısı günlüğe yazıldı")

print("\n■ 3  ikinci koşu: biri düzeldi, biri sürüyor")
kod, metin, K, _ = kos([("İyi Modül", "iyi.py"), ("Boş Yanıt", "iyi.py"), ("İstisna", "istisna.py")])
C = K["cekim"]
sina("Boş Yanıt" not in C and C["İstisna"]["kosu"] == 2 and C["İstisna"]["ortam"] == "yerel", "düzelenin kaydı silindi; sürenin sayacı 2", str(C.get("İstisna")))
sina("Yavaş" in C and C["Yavaş"]["kosu"] == 1, "bu koşuda çalışmayan modülün kaydına dokunulmadı")
sina("::warning::" not in metin and "✗ İstisna güncellenemedi" in metin, "Actions dışında düz uyarı satırı")

print("\n■ 4  yerel koşu (--gunluk): ekranda kısa satırlar, ayrıntı dosyada")
log = d / "detay.log"
kod, metin, K, _ = kos([("İyi Modül", "iyi.py"), ("Boş Yanıt", "hata.py")], "--gunluk", str(log))
L = log.read_text(encoding="utf-8")
sina(metin.strip().splitlines()[:2] == ["OK: İyi Modül", "FAIL: Boş Yanıt — HATA: EVDS boş yanıt verdi (TP.AB.A01, 01-01-2026 → 05-12-2026) — dosya YAZILMADI, önceki veri duruyor"], "ekranda OK / FAIL satırları", metin[:300])
sina("622 hafta yazıldı" in L and "EVDS çekiliyor…" in L and "622 hafta" not in metin, "betik çıktıları yalnız günlük dosyasında")

print("\n■ 5  --yalniz: seçilen modüller")
kod, metin, K, _ = kos([("İyi Modül", "iyi.py"), ("Boş Yanıt", "iyi.py"), ("İstisna", "iyi.py")], "--yalniz", "istisna")
sina(metin.count("güncellendi") == 1 and "İstisna" not in K["cekim"] and "Yavaş" in K["cekim"], "yalnız seçilen çalıştı ve kaydı güncellendi", str(sorted(K["cekim"])))
once = KAYIT.read_bytes()
kod, metin, K, _ = kos([("İyi Modül", "iyi.py")], "--yalniz", "böyle bir modül yok")
sina(kod == 0 and "eşleşen modül yok" in metin and KAYIT.read_bytes() == once, "eşleşme yoksa hiçbir şey çalışmaz, kayıt değişmez")
kod, metin, K, _ = kos([("Hazine İhale — çek", "iyi.py"), ("Bütçe", "iyi.py")], "--yalniz", "IHALE")
sina(metin.count("güncellendi") == 1 and "Hazine İhale — çek güncellendi" in metin, "Türkçe büyük/küçük harf: 'IHALE' = 'İhale'", metin[:200])

print("\n■ 6  gerçek liste")
eksik = [yol for _, yol in vc.MODULLER if not (KOK / yol).exists()]
sina(len(vc.MODULLER) == 19 and not eksik and len({a for a, _ in vc.MODULLER}) == 19, "19 modül, hepsinin betiği depoda, adlar yinelemesiz", str(eksik))
sina(("Hazine Borçlanma Stratejisi", "hazine ihale /borclanma programi/program_cek.py") in vc.MODULLER,
     "aylık İç Borçlanma Stratejisi çekimi listede (06.12.2026: elle kopyalanırken iki baskı aylarca eksik kalmıştı)")
import re      # noqa: E402
yml = (KOK / ".github" / "workflows" / "veri-guncelle.yml").read_text(encoding="utf-8")
sh = (KOK / "veri_guncelle_yerel.sh").read_text(encoding="utf-8")
eski_liste = re.findall(r'calistir "([^"]+)"\s+"([^"]+)"', sh) or re.findall(r'calistir "([^"]+)"\s+"([^"]+)"', yml)
if eski_liste:
    sina(eski_liste == vc.MODULLER, "liste eski bash listesiyle (ad, betik, sıra) birebir aynı", str([x for x in eski_liste if x not in vc.MODULLER]))
sina((GERCEK_KAYIT.read_bytes() if GERCEK_KAYIT.exists() else None) == gercek_once, "depodaki kosu.json'a dokunulmadı")

shutil.rmtree(d, ignore_errors=True)
print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
