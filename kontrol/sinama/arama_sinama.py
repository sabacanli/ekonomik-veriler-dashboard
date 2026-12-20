"""Site içi arama dizini ve sayfa içi içindekiler: dizin sayfalarla aynı mı, bağlantılar tutarlı mı.
Sayfaya grafik eklenip `python3 arama_dizin.py` çalıştırılmazsa yeni grafik aramada çıkmaz; bu takım onu yakalar.
"""
import importlib.util
import json
import re
import sys

from _ortak import KOK      # noqa: E402

spec = importlib.util.spec_from_file_location("arama_dizin", KOK / "arama_dizin.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)

gecen = kalan = 0


def bak(ad, kosul, ek=""):
    global gecen, kalan
    if kosul:
        gecen += 1
    else:
        kalan += 1
        print(f"  ✘ {ad} {ek}")


SITE = KOK / "site"
dosya = SITE / "assets" / "arama.json"
bak("arama.json var", dosya.exists())
metin = dosya.read_text(encoding="utf-8") if dosya.exists() else "[]"
bak("dizin güncel (değilse: python3 arama_dizin.py)", metin == a.uret())
dizin = json.loads(metin)
js = (SITE / "assets" / "app.js").read_text(encoding="utf-8")

# ── menüdeki her sayfa dizinde, dizindeki her sayfa yerinde ──
sayfalar, sekmeler = a.menu()
adlar = {x["s"] for x in dizin}
bak("menüde en az 30 sayfa okundu", len(sayfalar) >= 30, str(len(sayfalar)))
for s in sayfalar:
    bak(f"dizinde: {s}", s in adlar)
for x in dizin:
    bak(f"dosya var: {x['s']}", (SITE / x["s"]).exists())
    bak(f"sayfa adı dolu: {x['s']}", bool(x.get("p")))
    hedefler = [b[1] for b in x.get("b", [])]
    bak(f"başlık hedefleri tekil: {x['s']}", len(hedefler) == len(set(hedefler)), str([h for h in hedefler if hedefler.count(h) > 1][:3]))
    for b in x.get("b", []):
        bak(f"başlık kaydı biçimi: {x['s']} / {b[0][:30]}", len(b) in (2, 3) and b[0] and b[1] and (len(b) == 2 or b[2].startswith("#")))
bak("toplam başlık sayısı makul (>150)", sum(len(x.get("b", [])) for x in dizin) > 150)

# ── kısa ad: Python ile JavaScript aynı kuralı kullanır ──
for giris, beklenen in [("APİ Portföyü — Aylık Değişim", "api-portfoyu-aylik-degisim"), ("İtfa Takvimi — Yıllara Göre", "itfa-takvimi-yillara-gore"),
                        ("📅 Aylık Toplam Alım Tablosu", "aylik-toplam-alim-tablosu"), ("TLREF ve TLREFK'ya endeksli (spread)", "tlref-ve-tlrefk-ya-endeksli-spread"),
                        ("Talep / Karşılama Oranı", "talep-karsilama-orani"), ("IŞIK ığdır ÇÖĞÜŞ", "isik-igdir-cogus"), ("  ", "")]:
    bak(f"kisa({giris!r})", a.kisa(giris) == beklenen, a.kisa(giris))
bak("app.js aynı harf tablosunu kullanıyor", "çğıöşüâîûÇĞİÖŞÜÂÎÛ" in js and "çğıöşüâîûÇĞİÖŞÜÂÎÛ" in (KOK / "arama_dizin.py").read_text(encoding="utf-8"))
bak("app.js'te arama ve içindekiler kurulu", "function aramaKur" in js and "function sayfaIciKur" in js and 'id="araKutu"' in js)

# ── bilinen başlıklar yerinde (bağlantı biçimi bozulmasın) ──
def bul(sayfa, baslik):
    for x in dizin:
        if x["s"] == sayfa:
            for b in x.get("b", []):
                if b[0] == baslik:
                    return b
    return None

bak("bölüm kimliğiyle hedef", (bul("tcmb-alim.html", "İtfa ve Alım — Aylara Göre") or [0, 0])[1] == "secItfaAlim")
bak("sonradan yazılan başlık (EK)", (bul("tcmb-alim.html", "2027 Hedefine Düz Senaryo") or [0, 0])[1] == "basSenaryo")
bak("sekme kabı → #sekme", (bul("ozel-sektor-tahvilleri.html", "İtfa olan kıymetler") or [0, 0, 0])[2:] == ["#itfa"])
bak("SEKME eşlemesi → #sekme", (bul("banka-kar.html", "Rasyolar") or [0, 0, 0])[1:] == ["secRasyo", "#rasyolar"])
bak("ana sayfanın kart başlıkları dizine girmez", not [x for x in dizin if x["s"] == "index.html"][0].get("b"))

# ── bütün sayfalar aynı app.js / style.css sürümünü ister (biri eski kalırsa o sayfada arama görünmez) ──
surum = {}
for p in sorted(SITE.glob("*.html")):
    h = p.read_text(encoding="utf-8")
    for ad, d in (("app", r"assets/app\.js\?v=(\d+)"), ("stil", r"assets/style\.css\?v=(\d+)")):
        m = re.search(d, h)
        if m:
            surum.setdefault(ad, {}).setdefault(m.group(1), []).append(p.name)
for ad, s in surum.items():
    bak(f"tek {ad} sürümü", len(s) == 1, str({k: v[:3] for k, v in s.items()}))

print(f"\nSONUÇ: {'hepsi geçti' if not kalan else str(kalan) + ' KALDI'} ({gecen + kalan} denetim)")
sys.exit(1 if kalan else 0)
