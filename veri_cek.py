#!/usr/bin/env python3
"""Veri çekim betiklerini sırayla çalıştırır — bulut ve yerel koşuların ORTAK listesi.

Çağıranlar:
  bulut  .github/workflows/veri-guncelle.yml   →  python veri_cek.py
  yerel  veri_guncelle_yerel.sh                →  python3 veri_cek.py --gunluk <dosya>

Neden var (05.12.2026): liste eskiden iki yerde (workflow içindeki bash + yerel zsh betiği) elle eş tutuluyordu ve bir
betiğin düşmesi yalnız Actions günlüğünde bir uyarı satırı olarak kalıyordu. Çekim betikleri "ya hep ya hiç" çalışır:
kaynak okunamaz ya da gelen veri denetimden geçemezse dosya YAZILMAZ, önceki veri yerinde kalır. Bu doğru ama sessizdir;
bu betik her koşunun sonucunu site/data/kosu.json'a işler (kontrol/kosu_durumu.py), sabah kontrolcüsü de oradan okuyup
hangi serinin kaç koşudur yerinde saydığını söyler.

Bir betik düşerse kalanlar çalışır; bu betik her durumda 0 ile biter (yeni betik eklerken yalnız MODULLER'e satır ekleyin).
BDDK haftalık verisi burada yoktur: yalnız yerel bilgisayardan çekilebilir (bddk_otomatik.sh).
"""
import argparse
import importlib.util
import os
import re
import subprocess
import sys
import time
from pathlib import Path

KOK = Path(__file__).resolve().parent
SURE = 600      # saniye; bir betik bundan uzun sürerse durdurulur

MODULLER = [
    ("TCMB Haftalık Stok", "tcmb haftalık stok/tcmb_data.py"),
    ("Net Rezerv", "net rezerv/net_rezerv_fetch.py"),
    ("Rezerv Likidite (URDL)", "net rezerv/likidite_fetch.py"),
    ("Altın Fiyatı", "net rezerv/altin_fiyat_fetch.py"),
    ("TCMB Kendi Altını (Haftalık Vaziyet)", "net rezerv/altin_miktar_fetch.py"),
    ("Enflasyon", "enflasyon/enflasyon_fetch.py"),
    ("Kredi/Mevduat", "kredi mevduat/kredi_mevduat_fetch.py"),
    ("Yabancı Para (DTH)", "yabanci para hareketi/dth_fetch.py"),
    ("YP Mevduat Stoku", "yabanci para hareketi/dth_stok_fetch.py"),
    ("Dolarizasyon — BDDK Mevduat", "dolarizasyon/bddk_mevduat_cek.py"),
    ("Dolarizasyon — TCMB Bileşim ve Kur", "dolarizasyon/tcmb_bilesim_fetch.py"),
    ("Dolarizasyon — Fon Dağılımı", "dolarizasyon/fon_dagilim_cek.py"),
    ("Cari Denge", "cari acik/evds_fetch.py"),
    ("Ödemeler Dengesi", "cari acik/odemeler_dengesi_fetch.py"),
    ("Cari Bileşenleri", "cari acik/cari_bilesen_fetch.py"),
    ("Kısa Vadeli Dış Borç", "cari acik/dis_borc_fetch.py"),                                # TCMB aylık, kalan vadeye göre
    ("Finans Hesabı Kalemleri", "cari acik/finans_hesabi_fetch.py"),                        # TCMB aylık: yurt dışı varlık edinimi, net hata noksan, kredi çevirme
    ("Reel Ekonomi", "reel ekonomi/reel_fetch.py"),                                         # TÜİK + TCMB aylık (EVDS)
    ("Takipteki Alacaklar", "bddk haftalik/takip_cek.py"),                                  # BDDK haftalık (JSON servisi)
    ("Ülke Karşılaştırma", "dunya/dunya_fetch.py"),                                         # IMF + Dünya Bankası + TradingView (anahtarsız)
    ("Makro Görünüm Serileri", "makro/makro_fetch.py"),                                     # EVDS (TR) + FRED (ABD, anahtarsız): bültendeki makro tablolar
    ("Bütçe", "butce/butce_fetch.py"),
    ("Hazine Nakit", "hazine nakit/nakit_fetch.py"),
    ("Hazine Getiri Eğrisi", "ost/egri.py"),                                                # TCMB günlük DİBS gösterge değerleri (EVDS): ÖST ihraçlarının Hazine farkı
    ("İç Borç Stoku", "ic borc/ic_borc_fetch.py"),                                          # HMB DİBS listesi; aylık yenilenir
    ("DİBS Sahipliği", "ic borc/sahiplik_fetch.py"),                                        # TCMB haftalık (EVDS): kimin elinde
    ("Hazine Borçlanma Stratejisi", "hazine ihale /borclanma programi/program_cek.py"),      # aylık; yeni baskı yoksa bir şey indirmez
    ("Hazine İhale — çek", "hazine ihale /hazine_ihale_cek.py"),
    ("Hazine İhale — analiz", "hazine ihale /hazine_analiz.py"),
    ("Hazine İhale — ödeme", "hazine ihale /hazine_odeme.py"),
    ("TCMB Doğrudan Alım", "tcmb dogrudan alım/guncelle.py"),
    ("Analitik Bilanço Aktif", "tcmb dogrudan alım/analitik_fetch.py"),
    ("Para Politikası", "tcmb faiz/tcmb_faiz_fetch.py"),
    ("Euro Kuru", "tcmb faiz/eur_fetch.py"),                                                # kredi büyümesinde kur sepeti
    ("Carry Trade", "carry/carry_fetch.py"),
]

_ONCELIK = re.compile(r"HATA|EKSİK VERİ|GERİYE GİDEN|YAZILMADI")                      # betiklerin kendi hata satırları
_ISTISNA = re.compile(r"^[A-Za-z_][\w.]*(Error|Exception|Exit|Interrupt|Warning)\b")   # traceback'in son satırı


def neden_bul(cikti, kod):
    """Betiğin çıktısından başarısızlık nedenini seçer: önce betiğin kendi hata satırı, yoksa istisna satırı, yoksa son satır."""
    satirlar = [x.strip() for x in (cikti or "").splitlines() if x.strip()]
    for kalip in (_ONCELIK, _ISTISNA):
        for x in reversed(satirlar):
            if kalip.search(x):
                return x
    return satirlar[-1] if satirlar else f"çıkış kodu {kod}, çıktı yok"


def calistir(yol):
    """Betiği depo kökünden çalıştırır → (başarılı mı, çıktı, neden)."""
    ortam = dict(os.environ, PYTHONUNBUFFERED="1")      # çıktı ve hata satırları yazıldıkları sırayla gelsin
    try:
        r = subprocess.run([sys.executable, yol], cwd=KOK, env=ortam, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                           text=True, errors="replace", timeout=SURE)
    except subprocess.TimeoutExpired as e:
        cikti = e.output if isinstance(e.output, str) else (e.output or b"").decode("utf-8", "replace")
        return False, cikti, f"zaman aşımı ({SURE} sn) — betik durduruldu"
    except Exception as e:      # betik hiç başlatılamadı
        return False, "", f"{type(e).__name__}: {e}"
    if r.returncode == 0:
        return True, r.stdout or "", ""
    return False, r.stdout or "", neden_bul(r.stdout, r.returncode)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Veri çekim betiklerini sırayla çalıştırır")
    ap.add_argument("--gunluk", help="betik çıktıları bu dosyaya eklenir; ekrana yalnız OK/FAIL satırları yazılır (yerel koşu)")
    ap.add_argument("--yalniz", help="yalnız adında bu metin geçen modüller (virgülle ayrılmış)")
    ap.add_argument("--kayit", help=argparse.SUPPRESS)      # durum dosyasının yeri (yalnız sınamalar için)
    a = ap.parse_args(argv)
    kayit_dosyasi = Path(a.kayit) if a.kayit else None
    moduller = MODULLER
    if a.yalniz:
        kucuk = lambda m: m.replace("İ", "i").replace("I", "i").replace("ı", "i").lower()      # Türkçe İ/I harfleri: "İhale" = "ihale"
        aranan = [kucuk(x.strip()) for x in a.yalniz.split(",") if x.strip()]
        moduller = [(ad, yol) for ad, yol in MODULLER if any(x in kucuk(ad) for x in aranan)]
        if not moduller:
            print(f"'{a.yalniz}' ile eşleşen modül yok. Modüller: " + ", ".join(ad for ad, _ in MODULLER))
            return 0
    spec = importlib.util.spec_from_file_location("kosu_durumu", KOK / "kontrol" / "kosu_durumu.py")
    kd = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kd)
    actions = bool(os.environ.get("GITHUB_ACTIONS"))
    basarisiz = {}
    for ad, yol in moduller:
        t0 = time.time()
        if not a.gunluk:
            print(f"──────── {ad} ────────", flush=True)
        ok, cikti, neden = calistir(yol)
        sure = time.time() - t0
        if a.gunluk:
            with open(a.gunluk, "a", encoding="utf-8") as g:
                g.write(f"──────── {ad} ({yol}) ────────\n{cikti.rstrip()}\n" + ("" if ok else f"✗ {neden}\n"))
        elif cikti.strip():
            print(cikti.rstrip(), flush=True)
        if ok:
            print(f"OK: {ad}" if a.gunluk else f"✓ {ad} güncellendi ({sure:.0f} sn)", flush=True)
        else:
            basarisiz[ad] = neden
            kisa = kd.temizle(neden)
            if a.gunluk:
                print(f"FAIL: {ad} — {kisa}", flush=True)
            elif actions:
                print(f"::warning::{ad} güncellenemedi (atlandı; önceki veri duruyor) — {kisa}", flush=True)
            else:
                print(f"✗ {ad} güncellenemedi (atlandı; önceki veri duruyor) — {kisa}", flush=True)
    try:
        kd.guncelle("cekim", [ad for ad, _ in moduller], basarisiz, dosya=kayit_dosyasi)
        kayit = kd.oku(kayit_dosyasi)["cekim"]
    except Exception as e:      # kayıt tutulamadı diye koşu durmaz
        print(f"~ koşu durumu kaydedilemedi ({type(e).__name__}: {e})", flush=True)
        kayit = {}
    print("", flush=True)
    if basarisiz:
        print("Başarısız modüller: " + " | ".join(f"{ad} ({kayit.get(ad, {}).get('kosu', 1)}. koşu)" for ad in basarisiz), flush=True)
    else:
        print(f"Başarısız modül yok — {len(moduller)} modülün hepsi çalıştı.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
