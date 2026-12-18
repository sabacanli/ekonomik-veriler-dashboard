"""
BDDK verilerini buluta yayınlar.
================================
'bddk veri çekme' klasöründeki en güncel TL ve USD Excel'lerini repodaki
'bddk_data/' klasörüne kopyalar, ardından git commit + push yapar.
Böylece Streamlit Cloud sürümü (iş arkadaşları) en güncel BDDK verisini görür.

YALNIZCA YERELDE çalıştırılır (git kimliği + push erişimi gerekir).
Scraping'in kendisi burada YAPILMAZ; önce dashboard'daki 'TL/USD Çek'
butonlarıyla (Selenium) veri çekilmiş olmalı.

Sıra "önce denetle, en son yaz" (05.12.2026): eskiden geçen haftanın dosyaları silinir, yenileri hiç okunmadan
kopyalanırdı — çekim bir grubu seçememişse, USD seçimi tutmamışsa ya da dosyalardan biri eksikse yayındaki hafta
gider, yerine yarım veri gelirdi. Artık:
  1. Çift tam mı (bir TL + bir USD), okunuyor mu, bddk_analiz.dogrula'dan geçiyor mu, tablo kuruluyor mu?
  2. Son hafta yayındaki haftadan eski mi? (geriye gidiş yayımlanmaz)
  3. Tutuyorsa yeni çift bddk_data'ya konur, eskiler ANCAK ondan sonra silinir.
Herhangi biri tutmazsa "HATA: … bddk_data'ya DOKUNULMADI" yazar ve 1 ile çıkar; yayındaki hafta yerinde kalır.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "bddk veri çekme"
DST = ROOT / "bddk_data"
PAKET = ROOT / "site" / "data" / "bddk.json"


def latest(pattern, n=1):
    files = sorted(SRC.glob(pattern), key=lambda x: x.stat().st_mtime, reverse=True)
    return files[:n]


def sec():
    """Yayımlanacak çift: en yeni TL ve en yeni USD dosyası. Biri yoksa yayın yapılmaz (tek dosyayla sayfa kurulamaz)."""
    tl, usd = latest("bddk_krediler_TL_*.xls*"), latest("bddk_krediler_USD_*.xls*")
    if not tl or not usd:
        eksik = " ve ".join(ad for ad, f in (("TL", tl), ("USD", usd)) if not f)
        raise SystemExit(f"HATA: 'bddk veri çekme' klasöründe {eksik} dosyası yok — önce 'TL/USD Çek' ile veri çekin. "
                         "bddk_data'ya DOKUNULMADI, yayındaki hafta duruyor.")
    return tl[0], usd[0]


def denetle(tl, usd):
    """Dosya çifti yayımlanabilir mi? Değilse SystemExit — bddk_data'ya dokunulmadan. Dönüş: dogrula() özeti."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    import bddk_analiz as ba
    import bddk_hafta as bh
    try:
        tl_b, usd_b = ba._parse_blocks(tl), ba._parse_blocks(usd)
        ozet = ba.dogrula(tl_b, usd_b)
        ba.tahvil_tam(tl_b, usd_b)
        t1, t2, _, _ = ba.hesapla(tl_b, usd_b)
        if not t1 or not t2:
            raise ValueError("özet tablo boş çıktı")
    except Exception as e:
        raise SystemExit(f"HATA: çekilen BDDK dosyaları yayımlanamaz ({tl.name}, {usd.name}) — {type(e).__name__}: {e}. "
                         "bddk_data'ya DOKUNULMADI, yayındaki hafta duruyor.")
    yeni = ozet["son"].date()
    yayinda = [h for h in (bh.son_hafta(f) for f in (bh.en_yeni(DST, "TL"), bh.en_yeni(DST, "USD")) if f) if h]
    if yayinda and yeni < max(yayinda):
        raise SystemExit(f"HATA: çekilen dosyaların son haftası ({yeni.strftime('%d.%m.%Y')}) yayındaki haftadan "
                         f"({max(yayinda).strftime('%d.%m.%Y')}) ESKİ — geriye gidiş yayımlanmaz. bddk_data'ya DOKUNULMADI.")
    return ozet


def yerlestir(tl, usd):
    """Yeni çifti bddk_data'ya koyar, eskileri ancak ondan sonra siler. Kopya yarıda kalırsa eski çift yerinde durur."""
    DST.mkdir(exist_ok=True)
    gecici, konan = [], []
    try:
        for f in (tl, usd):
            g = DST / f".kopya_{f.name}"          # nokta ile başlar: bddk_*.xls* kalıbına uymaz, yarım dosya okunmaz
            gecici.append(g)
            shutil.copy2(f, g)
            if g.stat().st_size != f.stat().st_size:
                raise OSError(f"{f.name} eksik kopyalandı")
        for f, g in zip((tl, usd), gecici):
            hedef = DST / f.name
            yeni_mi = not hedef.exists()
            os.replace(g, hedef)
            if yeni_mi:
                konan.append(hedef)
            print(f"  kopyalandı: {f.name}")
    except Exception as e:
        for p in gecici + konan:
            p.unlink(missing_ok=True)
        raise SystemExit(f"HATA: dosyalar bddk_data'ya kopyalanamadı ({type(e).__name__}: {e}) — yayındaki hafta duruyor.")
    for old in DST.glob("bddk_*.xls*"):          # eski yayınları temizle (repoda yalnız son hafta tutulur)
        if old.name not in (tl.name, usd.name):
            old.unlink()
    print("2 dosya bddk_data/ klasörüne yayınlandı.")


def main():
    if not SRC.exists():
        print("HATA: 'bddk veri çekme' klasörü bulunamadı.", file=sys.stderr)
        sys.exit(1)

    # Önce denetle: tutmayan çiftle ne depoya ne siteye dokunulur.
    tl, usd = sec()
    ozet = denetle(tl, usd)
    hafta = ozet["son"].strftime("%d.%m.%Y")
    print(f"Denetim tamam: {tl.name} + {usd.name} — son hafta {hafta}, {ozet['hafta']} hafta, TL÷USD oranı {ozet['kur']:.2f}")

    # Bulutla senkronla: export bulutun taze verisi ÜZERİNE yapılır, commit
    # temiz uygulanır (yerel commit sonrası pull'da site/data çakışması yaşanmaz).
    # Yarım kalmış bir rebase varsa (önceki koşu çakışmayla kesildiyse) temizle.
    subprocess.run(["git", "rebase", "--abort"], cwd=ROOT, capture_output=True)
    on_pull = subprocess.run(["git", "pull", "--rebase", "origin", "main"], cwd=ROOT)
    if on_pull.returncode != 0:
        subprocess.run(["git", "rebase", "--abort"], cwd=ROOT, capture_output=True)
        print("UYARI: ön senkron başarısız — mevcut yerel tabanla devam.", file=sys.stderr)

    yerlestir(tl, usd)

    # Statik sitenin veri paketlerini de yenile (site/data/*.json). Bir paket üretilemezse site_export 1 ile biter ama
    # öbür paketler yazılmıştır; burada asıl bakılan BDDK paketinin yeni haftayı gerçekten içerip içermediğidir.
    exp = subprocess.run([sys.executable, str(ROOT / "site_export.py")], cwd=ROOT)
    try:
        paket_son = json.loads(PAKET.read_text(encoding="utf-8")).get("son")
    except Exception:
        paket_son = None
    site_tamam = paket_son == hafta
    if not site_tamam:
        print(f"HATA: site paketi (bddk.json) yeni haftayı içermiyor (pakette {paket_son or 'okunamadı'}, dosyalarda {hafta}) — "
              "BDDK sayfası önceki haftayla kalır; ayrıntı yukarıdaki çıktıda ve site/data/kosu.json'da.", file=sys.stderr)
    elif exp.returncode != 0:
        print("UYARI: site_export.py başka bazı paketleri üretemedi (BDDK paketi tamam) — o sayfalar önceki hâliyle kalır.",
              file=sys.stderr)

    # git add + commit + push
    def git(*args, check=True):
        return subprocess.run(["git", *args], cwd=ROOT, check=check)

    git("add", "bddk_data", "site")
    commit = subprocess.run(
        ["git", "commit", "-m", "BDDK verisi guncellendi (buluta yayin)"],
        cwd=ROOT,
    )
    if commit.returncode != 0:
        print("Not: yeni değişiklik yok (veri zaten güncel).")
    # Bulut (GitHub Actions) bu arada commit atmış olabilir — önce senkronla.
    # Ağ, uyanma sonrası geç gelebilir: pull + push başarısızsa bekleyip yeniden dene.
    for deneme in range(1, 6):
        pull = subprocess.run(["git", "pull", "--rebase", "origin", "main"], cwd=ROOT)
        if pull.returncode != 0:
            # Çakışan rebase repoyu kilitlemesin — temizle, sonraki denemede yeniden dene
            subprocess.run(["git", "rebase", "--abort"], cwd=ROOT, capture_output=True)
        push = subprocess.run(["git", "push", "origin", "main"], cwd=ROOT)
        if push.returncode == 0:
            if site_tamam:
                print(f"BAŞARILI: BDDK verileri buluta yayınlandı (hafta {hafta}).")
                return
            print("HATA: dosyalar buluta gönderildi ama site sayfası yeni haftaya geçmedi (yukarıdaki hata).", file=sys.stderr)
            sys.exit(1)
        print(f"UYARI: push başarısız (deneme {deneme}/5) — 30 sn sonra tekrar.", file=sys.stderr)
        time.sleep(30)
    print("HATA: git push 5 denemede de başarısız. Elle 'git push' gerekebilir.", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()
