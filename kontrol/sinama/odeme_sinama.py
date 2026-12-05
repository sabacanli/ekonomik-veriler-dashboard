"""Sınama: hazine ihale /hazine_odeme.py — indirme yeniden denemesi ve adres bulunamayınca çıkış kodu.
Betik geçici klasördeki kopyasından yüklenir (depodaki klasöre dosya yazılmaz). Son bölüm (canlı) --canli ile çalışır."""
import importlib.util
import io
import shutil
import subprocess
import sys
import tempfile
import urllib.error
from pathlib import Path

from _ortak import KOK, KAYIT      # noqa: E402
S = KAYIT
KAYNAK = KOK / "hazine ihale "
gecen = kalan = 0


def kontrol(ad, kosul, ek=""):
    global gecen, kalan
    if kosul:
        gecen += 1
        print(f"  ✓ {ad}")
    else:
        kalan += 1
        print(f"  ✗ {ad} {ek}")


def yukle(klasor):
    spec = importlib.util.spec_from_file_location("hazine_odeme_sinama", klasor / "hazine_odeme.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


d = Path(tempfile.mkdtemp(prefix="odeme_"))
shutil.copy2(KAYNAK / "hazine_odeme.py", d / "hazine_odeme.py")
m = yukle(d)
uykular = []
m.time.sleep = lambda s: uykular.append(s)


class _Yanit(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


def sahte(sonuclar):
    """sonuclar: sırayla dönecek değerler; istisna ise yükseltilir, bytes ise yanıt olur."""
    kuyruk = list(sonuclar)
    cagri = []

    def ac(url, timeout=None):
        cagri.append((url, timeout))
        x = kuyruk.pop(0)
        if isinstance(x, Exception):
            raise x
        return _Yanit(x)

    m.urllib.request.urlopen = ac
    return cagri


URL = "https://ornek.invalid/dosyalar/Odeme-abc123.xls"
print("1) İndirme yeniden denemesi")
uykular.clear()
c = sahte([urllib.error.URLError("zaman aşımı"), TimeoutError("zaman aşımı"), b"ICERIK-123"])
yol = m.download(URL)
kontrol("iki hatadan sonra üçüncü denemede indi", Path(yol).read_bytes() == b"ICERIK-123" and len(c) == 3)
kontrol("dosya betiğin klasörüne, adresteki adla yazıldı", Path(yol) == d / "Odeme-abc123.xls", yol)
kontrol("her istekte zaman sınırı var (30 sn)", all(t == 30 for _, t in c), str(c))
kontrol("denemeler arasında 5 ve 10 sn beklendi", uykular == [5, 10], str(uykular))
Path(yol).unlink()

uykular.clear()
c = sahte([urllib.error.URLError("zaman aşımı")] * 3)
try:
    m.download(URL)
    kontrol("üç deneme de düşünce hata yükseltildi", False)
except urllib.error.URLError:
    kontrol("üç deneme de düşünce hata yükseltildi", len(c) == 3)
kontrol("yarım/boş dosya bırakılmadı", not (d / "Odeme-abc123.xls").exists())

c = sahte([b"", b"", b""])
try:
    m.download(URL)
    kontrol("boş dosya gelince hata", False)
except ValueError as e:
    kontrol("boş dosya gelince hata", "boş dosya" in str(e) and len(c) == 3)
kontrol("boş dosya yazılmadı", not (d / "Odeme-abc123.xls").exists())

c = sahte([b"TEK-SEFERDE"])
uykular.clear()
yol = m.download(URL)
kontrol("ilk denemede inen dosya beklemeden yazıldı", Path(yol).read_bytes() == b"TEK-SEFERDE" and len(c) == 1 and not uykular)

print("2) Adresler bulunamayınca")
m.load_urls = lambda: {}
kontrol("write_odeme_sheets False döndü (dosyaya dokunmadan)", m.write_odeme_sheets(str(d / "olmayan.xlsx")) is False)
m.load_urls = lambda: {"Merkezi Yonetim Ic Borc Odemeleri": "https://ornek.invalid/a.xls"}
kontrol("yalnız biri varsa da False", m.write_odeme_sheets(str(d / "olmayan.xlsx")) is False)

d2 = Path(tempfile.mkdtemp(prefix="odeme2_"))
shutil.copy2(KAYNAK / "hazine_odeme.py", d2 / "hazine_odeme.py")
(d2 / "hazine_ihale_cek.py").write_text("def load_urls():\n    return {}\n", encoding="utf-8")
shutil.copy2(KAYNAK / "hazine_ihale_verileri.xlsx", d2 / "hazine_ihale_verileri.xlsx")
once = (d2 / "hazine_ihale_verileri.xlsx").read_bytes()
r = subprocess.run([sys.executable, str(d2 / "hazine_odeme.py")], capture_output=True, text=True)
kontrol("tek başına çalışınca 1 ile çıktı", r.returncode == 1, f"(kod {r.returncode}) {r.stdout[-200:]} {r.stderr[-200:]}")
kontrol("neden yazıldı (HATA … YAZILMADI)", "HATA" in r.stdout and "YAZILMADI" in r.stdout, r.stdout[-200:])
kontrol("çalışma kitabına dokunulmadı", (d2 / "hazine_ihale_verileri.xlsx").read_bytes() == once)
sys.path.insert(0, str(KOK))
import veri_cek      # noqa: E402

kontrol("veri_cek.neden_bul HATA satırını seçti", "adresleri bulunamadı" in veri_cek.neden_bul(r.stdout + r.stderr, 1), veri_cek.neden_bul(r.stdout + r.stderr, 1))

if "--canli" in sys.argv:
    print("3) Canlı: gerçek HMB dosyalarıyla ödeme sayfaları eskisiyle aynı çıkıyor mu")
    import openpyxl

    d3 = Path(tempfile.mkdtemp(prefix="odeme3_"))
    for ad in ("hazine_odeme.py", "hazine_ihale_cek.py", "urls.json", "hazine_ihale_verileri.xlsx"):
        shutil.copy2(KAYNAK / ad, d3 / ad)

    def sayfalar(yol):
        wb = openpyxl.load_workbook(yol)
        return {ad: [[c.value for c in row] for row in wb[ad].iter_rows()] for ad in ("İç Borç Ödemeleri", "Ödeme Analizi") if ad in wb.sheetnames}

    eski = sayfalar(d3 / "hazine_ihale_verileri.xlsx")
    kontrol("eldeki dosyada iki ödeme sayfası var (eski betikle üretilmiş)", len(eski) == 2, str(list(eski)))
    r = subprocess.run([sys.executable, str(d3 / "hazine_odeme.py")], capture_output=True, text=True)
    print("     " + "\n     ".join((r.stdout + r.stderr).strip().splitlines()[-8:]))
    kontrol("canlı koşu 0 ile bitti", r.returncode == 0, f"(kod {r.returncode})")
    yeni = sayfalar(d3 / "hazine_ihale_verileri.xlsx")
    kontrol("iki ödeme sayfası da yazıldı", len(yeni) == 2)
    kontrol("hücreler eski betiğin çıktısıyla birebir aynı", yeni == eski,
            str([ad for ad in eski if yeni.get(ad) != eski[ad]]))
    shutil.rmtree(d3, ignore_errors=True)

shutil.rmtree(d, ignore_errors=True)
shutil.rmtree(d2, ignore_errors=True)
print(f"\nSONUÇ: {'hepsi geçti' if not kalan else str(kalan) + ' DENETİM KALDI'} ({gecen + kalan} denetim)")
sys.exit(1 if kalan else 0)
