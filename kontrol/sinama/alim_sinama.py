"""Sınama: tcmb dogrudan alım/guncelle.py — "ya hep ya hiç" denetimi. Ağa çıkılmaz: TCMB sayfasının 05.12.2026'da
kaydedilen gerçek hâli (alim_sayfa.html) ve ondan türetilen bozuk hâller kullanılır. Her durum geçici bir klasörde koşar."""
import hashlib
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import openpyxl
from bs4 import BeautifulSoup

from _ortak import BURASI, KOK, KAYIT      # noqa: E402
S = KAYIT
YENI = KOK / "tcmb dogrudan alım" / "guncelle.py"
ESKI = S / "once_alim" / "guncelle.py"
# eldeki dosya: depodaki son işlenmiş sürüm (dondurulmuş ağaçta; her durum kendi kopyasıyla çalışır)
ELDEKI = KOK / "tcmb dogrudan alım" / "tcmb_dogrudan_alim.xlsx"
GERCEK = S / "alim_sayfa.html"
PY = sys.executable
gecen = kalan = 0


def kontrol(ad, kosul, ek=""):
    global gecen, kalan
    if kosul:
        gecen += 1
        print(f"  ✓ {ad}")
    else:
        kalan += 1
        print(f"  ✗ {ad} {ek}")


# ── gerçek sayfayı satırlara ayır ──
soup = BeautifulSoup(GERCEK.read_text(encoding="utf-8"), "html.parser")
tablolar = soup.find_all("table")
ana = max(tablolar, key=lambda t: len(t.find_all("tr")))
SATIR = [[re.sub(r"\s+", " ", c.get_text(strip=True)) for c in tr.find_all(["th", "td"])] for tr in ana.find_all("tr")]
BASLIK, VERI = SATIR[:6], SATIR[6:]
assert len(VERI) == 2062 and VERI[-1][0] == "3793", (len(VERI), VERI[-1][:2])


def html_yap(satirlar, ek_tablo=True):
    g = ["<html><body>"]
    if ek_tablo:
        g.append("<table><tr><td>GELENEKSEL</td><td>TRADITIONAL (Dutch)</td></tr><tr><td>MİKTAR</td><td>QUANTITY AUCTION</td></tr></table>")
    g.append("<table>")
    for s in satirlar:
        g.append("<tr>" + "".join(f"<td>{h}</td>" for h in s) + "</tr>")
    g.append("</table></body></html>")
    return "\n".join(g)


def ozet(yol):
    return hashlib.sha256(Path(yol).read_bytes()).hexdigest() if Path(yol).exists() else None


def kos(html, betik=YENI, kod=200, eldeki=ELDEKI, bugun="-", ek=()):
    """Döner: (çıkış kodu, çıktı, klasör, dosya yolu, önceki özet)."""
    d = Path(tempfile.mkdtemp(prefix="alim_"))
    shutil.copy2(betik, d / "guncelle.py")
    hedef = d / "tcmb_dogrudan_alim.xlsx"
    if eldeki == "bozuk":
        hedef.write_bytes(b"bu bir excel dosyasi degil")
    elif eldeki is not None:
        shutil.copy2(eldeki, hedef)
    once = ozet(hedef)
    if html is None:
        hy = "-"
    elif isinstance(html, Path):
        hy = str(html)
    else:
        hy = str(d / "sayfa.html")
        Path(hy).write_text(html, encoding="utf-8")
    r = subprocess.run([PY, str(BURASI / "alim_kos.py"), str(d / "guncelle.py"), hy, str(kod), bugun, *ek],
                       capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr, d, hedef, once


def veri_satir(yol):
    wb = openpyxl.load_workbook(yol, read_only=True, data_only=True)
    s = [r for r in wb["Doğrudan Alım İşlemleri"].iter_rows(min_row=2, values_only=True) if any(v is not None for v in r)]
    wb.close()
    return s


def tum_hucre(yol):
    wb = openpyxl.load_workbook(yol)      # formüller metin olarak
    return {ws.title: [[c.value for c in row] for row in ws.iter_rows()] for ws in wb.worksheets}


def reddedildi(ad, sonuc, aranan):
    kodu, cikti, d, hedef, once = sonuc
    kontrol(f"{ad}: betik 1 ile çıktı", kodu == 1, f"(kod {kodu}) {cikti[-300:]}")
    kontrol(f"{ad}: neden yazıldı ('{aranan}')", aranan in cikti and "YAZILMADI" in cikti, cikti[-300:])
    kontrol(f"{ad}: dosyaya dokunulmadı", ozet(hedef) == once)
    kontrol(f"{ad}: geçici dosya kalmadı", not list(d.glob(".yeni_*")))
    shutil.rmtree(d, ignore_errors=True)


print("1) Gerçek sayfa — olağan koşu")
k, c, d, hedef, once = kos(GERCEK)
kontrol("betik 0 ile bitti", k == 0, c[-400:])
kontrol("denetim satırı yazıldı", "Denetim tamam: 2062 işlem (eldeki dosyada 2062), son işlem 04.12.2026" in c, c[-400:])
kontrol("dosya yeniden yazıldı", ozet(hedef) != once)
kontrol("2062 işlem satırı", len(veri_satir(hedef)) == 2062)
kontrol("geçici dosya kalmadı", not list(d.glob(".yeni_*")))
yeni_hucre = tum_hucre(hedef)
k2, c2, d2, hedef2, _ = kos(GERCEK, betik=ESKI)
kontrol("eski betik aynı sayfada 0 ile bitti", k2 == 0, c2[-300:])
eski_hucre = tum_hucre(hedef2)
kontrol("sayfa adları eski betikle aynı", list(yeni_hucre) == list(eski_hucre), f"{list(yeni_hucre)} / {list(eski_hucre)}")
fark = [ad for ad in eski_hucre if yeni_hucre.get(ad) != eski_hucre[ad]]
kontrol("bütün sayfaların hücreleri eski betiğin çıktısıyla birebir aynı (8 sayfa)", not fark and len(eski_hucre) == 8, f"farklı: {fark}")
shutil.rmtree(d, ignore_errors=True)
shutil.rmtree(d2, ignore_errors=True)

print("2) Yapay sayfa gerçek sayfayla aynı sonucu veriyor (sınama düzeneğinin sağlaması)")
k, c, d, hedef, _ = kos(html_yap(BASLIK + VERI))
kontrol("0 ile bitti, 2062 işlem", k == 0 and len(veri_satir(hedef)) == 2062, c[-300:])
kontrol("hücreler gerçek sayfadakiyle aynı", tum_hucre(hedef) == yeni_hucre)
shutil.rmtree(d, ignore_errors=True)

print("3) Yarım / bozuk sayfa — dosyaya dokunulmaz")
reddedildi("son 300 satır gelmemiş", kos(html_yap(BASLIK + VERI[:-300])), "GERİYE GİDEN")
reddedildi("tek satır eksik", kos(html_yap(BASLIK + VERI[:-1])), "GERİYE GİDEN")
reddedildi("yalnız en eski 500 satır", kos(html_yap(BASLIK + VERI[:500])), "GERİYE GİDEN")
reddedildi("tablo yok (bakım sayfası)", kos("<html><body><p>Bakım çalışması</p></body></html>"), "tablo bulunamadı")
k, c, d, hedef, once = kos(html_yap(BASLIK + VERI), kod=503)
kontrol("HTTP 503: betik 1 ile çıktı", k == 1, c[-200:])
kontrol("HTTP 503: dosyaya dokunulmadı", ozet(hedef) == once)
shutil.rmtree(d, ignore_errors=True)
reddedildi("yalnız açıklama tablosu var", kos(html_yap([], ek_tablo=True)), "başlık satırı")
reddedildi("başlık var, hiç işlem satırı yok", kos(html_yap(BASLIK)), "hiç işlem satırı yok")

print("4) Sütun düzeni değişmiş")
sil6 = [s[:6] + s[7:] for s in BASLIK + VERI]
reddedildi("bir sütun kalkmış (hepsi sola kaymış)", kos(html_yap(sil6)), "sütun düzeni değişmiş")
ekle3 = [s[:3] + ["YENİ" if i < 6 else "x"] + s[3:] for i, s in enumerate(BASLIK + VERI)]
reddedildi("araya sütun girmiş", kos(html_yap(ekle3)), "sütun düzeni değişmiş")
yer = [list(s) for s in BASLIK]
yer[0][6], yer[0][7] = yer[0][7], yer[0][6]
reddedildi("teklif ve kazanan sütunları yer değiştirmiş (yalnız başlıkta görünür)", kos(html_yap(yer + VERI)), "sütun düzeni değişmiş")
yer = [list(s) for s in BASLIK]
yer[1][9:15] = ["BİLEŞİK"] * 3 + ["BASİT"] * 3
reddedildi("basit ve bileşik faiz yer değiştirmiş", kos(html_yap(yer + VERI)), "sütun düzeni değişmiş")
yer = [list(s) for s in BASLIK]
yer[2][8] = "BRÜT"
reddedildi("net tutar sütunu başka bir şeye dönmüş", kos(html_yap(yer + VERI)), "sütun düzeni değişmiş")
yer = [list(s) for s in BASLIK]
yer[1][2] = "Yöntem"
yer[1][0] = "İhale No"
k, c, d, hedef, _ = kos(html_yap(yer + VERI))
kontrol("başlıkta yalnız harf büyüklüğü/yıldız değişmiş: kabul edildi", k == 0 and len(veri_satir(hedef)) == 2062, c[-300:])
shutil.rmtree(d, ignore_errors=True)

print("5) Tek tek satır bozuklukları")


def bozuk(i, sutun, deger):
    v = [list(s) for s in VERI]
    v[i][sutun] = deger
    return html_yap(BASLIK + v)


reddedildi("bir satırda işlem tarihi bozuk", kos(bozuk(1500, 1, "32.13.2026")), "işlem tarihi okunamadı")
reddedildi("bir satırda işlem tarihi boş", kos(bozuk(-1, 1, "")), "işlem tarihi okunamadı")
reddedildi("bir satırda valör bozuk", kos(bozuk(10, 3, "2026-12-07")), "valör okunamadı")
reddedildi("bir satırda vade boş", kos(bozuk(2000, 4, "-")), "vade okunamadı")
reddedildi("bir satırda ISIN yerinde sayı var", kos(bozuk(700, 5, "558,000")), "ISIN beklenen biçimde değil")
reddedildi("bir satırda nominal tutar yazı", kos(bozuk(900, 7, "iptal")), "kazanan nominal tutar sayı değil")
k, c, d, hedef, _ = kos(bozuk(-1, 7, "-"))
kontrol("nominal tutar çizgi (iptal edilmiş ihale): kabul edildi", k == 0 and len(veri_satir(hedef)) == 2062, c[-300:])
shutil.rmtree(d, ignore_errors=True)
reddedildi("son satır iki kez gelmiş", kos(html_yap(BASLIK + VERI + [VERI[-1]])), "İhale No birden çok satırda")
reddedildi("tablo baştan sona iki kez gelmiş", kos(html_yap(BASLIK + VERI + VERI)), "İhale No birden çok satırda")
gelecek = list(VERI[-1])
gelecek[0], gelecek[1], gelecek[3] = "3794", "01.01.2031", "02.01.2031"
reddedildi("gelecek tarihli işlem", kos(html_yap(BASLIK + VERI + [gelecek])), "gelecekte")

print("6) Yeni işlemler — yazılır")
yeni3 = []
for n in range(3):
    s = list(VERI[-1])
    s[0], s[1], s[3] = str(3794 + n), "07.12.2026", "08.12.2026"
    yeni3.append(s)
k, c, d, hedef, once = kos(html_yap(BASLIK + VERI + yeni3), bugun="07.12.2026")
kontrol("0 ile bitti", k == 0, c[-300:])
kontrol("2065 işlem yazıldı", len(veri_satir(hedef)) == 2065)
kontrol("denetim satırı eski ve yeni sayıyı gösteriyor", "2065 işlem (eldeki dosyada 2062), son işlem 07.12.2026" in c, c[-300:])
shutil.rmtree(d, ignore_errors=True)

print("7) --zorla yalnız geriye gidiş kuralını atlar")
k, c, d, hedef, once = kos(html_yap(BASLIK + VERI[:-1]), ek=("--zorla",))
kontrol("tek satır eksik + --zorla: yazıldı (2061)", k == 0 and len(veri_satir(hedef)) == 2061, c[-300:])
kontrol("atlandığı çıktıda yazıyor", "--zorla: geriye gidiş kuralı atlandı" in c)
shutil.rmtree(d, ignore_errors=True)
reddedildi("--zorla ile bile bozuk satır yazılmaz", kos(bozuk(1500, 1, "32.13.2026"), ek=("--zorla",)), "işlem tarihi okunamadı")
reddedildi("--zorla ile bile kaymış sütun yazılmaz", kos(html_yap(sil6), ek=("--zorla",)), "sütun düzeni değişmiş")

print("8) Eldeki dosya yok ya da okunamıyor")
k, c, d, hedef, _ = kos(html_yap(BASLIK + VERI), eldeki=None)
kontrol("dosya yok + tam sayfa: yazıldı", k == 0 and len(veri_satir(hedef)) == 2062 and "eldeki dosyada yok" in c, c[-300:])
shutil.rmtree(d, ignore_errors=True)
k, c, d, hedef, _ = kos(html_yap(BASLIK + VERI[:500]), eldeki=None)
kontrol("dosya yok + 500 satır: reddedildi, dosya oluşmadı", k == 1 and "en az 2000 beklenir" in c and not hedef.exists(), c[-300:])
shutil.rmtree(d, ignore_errors=True)
k, c, d, hedef, _ = kos(html_yap(BASLIK + VERI), eldeki="bozuk")
kontrol("dosya bozuk + tam sayfa: sağlam dosya yazıldı", k == 0 and len(veri_satir(hedef)) == 2062, c[-300:])
shutil.rmtree(d, ignore_errors=True)
reddedildi("dosya bozuk + 500 satır", kos(html_yap(BASLIK + VERI[:500]), eldeki="bozuk"), "en az 2000 beklenir")
reddedildi("dosya yok ama --zorla + 500 satır (taban yine geçerli)", kos(html_yap(BASLIK + VERI[:500]), eldeki="bozuk", ek=("--zorla",)), "en az 2000 beklenir")

print("9) Yıl dönümü — Ocak 2027")
ocak = []
for n in range(2):
    s = list(VERI[-1])
    s[0], s[1], s[3] = str(3794 + n), "04.01.2027", "05.01.2027"
    ocak.append(s)
k, c, d, hedef, _ = kos(html_yap(BASLIK + VERI + ocak), bugun="05.01.2027")
kontrol("0 ile bitti, 2064 işlem", k == 0 and len(veri_satir(hedef)) == 2064, c[-400:])
h = tum_hucre(hedef)["Portföy Özeti"]
metin = " ".join(str(v) for row in h for v in row if isinstance(v, str))
kontrol("özet cümlesi 2027'yi anlatıyor", "2027 yılında 04.01.2027 tarihine kadar" in metin and "2026 yılında" in metin and "2025 yılında" in metin, metin[-500:])
kontrol("özet cümlesinde 2024 kalmadı", "2024 yılında" not in metin)
yillar = [row[0] for row in h if row and isinstance(row[0], int)]
kontrol("karşılaştırma tablosu 2025–2027", yillar == [2025, 2026, 2027], str(yillar))
shutil.rmtree(d, ignore_errors=True)
k, c, d, hedef, _ = kos(html_yap(BASLIK + VERI + ocak), betik=ESKI, bugun="05.01.2027")
he = tum_hucre(hedef)["Portföy Özeti"]
metin_e = " ".join(str(v) for row in he for v in row if isinstance(v, str))
kontrol("(eski betik aynı veride '2026 yılında 04.01.2027 tarihine kadar' yazıyordu)", "2026 yılında 04.01.2027 tarihine kadar" in metin_e, metin_e[-300:])
shutil.rmtree(d, ignore_errors=True)

print("10) Koşu kaydı nedeni doğru seçiyor")
sys.path.insert(0, str(KOK))
import veri_cek      # noqa: E402

k, c, d, hedef, _ = kos(html_yap(BASLIK + VERI[:-300]))
neden = veri_cek.neden_bul(c, k)
kontrol("veri_cek.neden_bul HATA satırını seçti", "GERİYE GİDEN" in neden and "YAZILMADI" in neden, neden)
shutil.rmtree(d, ignore_errors=True)

print(f"\nSONUÇ: {'hepsi geçti' if not kalan else str(kalan) + ' DENETİM KALDI'} ({gecen + kalan} denetim)")
sys.exit(1 if kalan else 0)
