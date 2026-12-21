"""Yıllık takvim (yillik-takvim.html): paket kaynaklarla aynı mı, sayılar beklenen mi.
sabit_takvim.json'da bir tarih değişip `python3 takvim/yillik.py` çalıştırılmazsa sayfa (ve duvardaki çıktı) eski kalır.
"""
import importlib.util
import json
import sys

from _ortak import KOK      # noqa: E402

spec = importlib.util.spec_from_file_location("yillik", KOK / "takvim" / "yillik.py")
y = importlib.util.module_from_spec(spec)
spec.loader.exec_module(y)

gecen = kalan = 0


def bak(ad, kosul, ek=""):
    global gecen, kalan
    if kosul:
        gecen += 1
    else:
        kalan += 1
        print(f"  ✘ {ad} {ek}")


dosya = KOK / "site" / "assets" / "yillik-takvim.json"
bak("paket var", dosya.exists())
metin = dosya.read_text(encoding="utf-8") if dosya.exists() else "{}"
bak("paket güncel (değilse: python3 takvim/yillik.py)", metin == y.uret())
d = json.loads(metin)
m = dict(d.get("merkez", []))
say = lambda ad: sum(1 for x in m.get(ad, []) if x)
for ad in ("TCMB", "ECB", "BOJ", "BOE"):
    bak(f"{ad}: yılda 8 toplantı", say(ad) == 8, str(say(ad)))
fed = [x for x in m.get("FED", []) if x]
bak("FED: 7 kararlı toplantı + 1 strateji toplantısı (2027 takvimi)", len(fed) == 8 and sum(1 for x in fed if x[1] == "s") == 1, str(fed))
for ad in ("FED", "ECB", "BOJ", "BOE"):
    bak(f"{ad}: 4 raporlu/projeksiyonlu toplantı", sum(1 for x in m.get(ad, []) if x and x[1] == "*") == 4)
for ad, s in d.get("veri", []):
    bak(f"{ad}: 12 ayın hepsi dolu", all(s) and len(s) == 12, str(s))
ol = d.get("olaylar", [])
bak("olaylar tarih sırasında", [o["tarih"] for o in ol] == sorted(o["tarih"] for o in ol))
bak("hepsi aynı yıl", all(o["tarih"].startswith(str(d.get("yil"))) for o in ol))
kat = {}
for o in ol:
    kat[o["kategori"]] = kat.get(o["kategori"], 0) + 1
bak("8 TCMB faiz kararı", sum(1 for o in ol if o["baslik"] == "TCMB faiz kararı") == 8)
bak("6 rapor (4 Enflasyon + 2 Finansal İstikrar)", kat.get("Rapor") == 6, str(kat))
bak("2 bayram", kat.get("Tatil") == 2, str(kat))
bak("kategori adları bilinen", set(kat) <= set(y.SIRA), str(set(kat)))
html = (KOK / "site" / "yillik-takvim.html").read_text(encoding="utf-8")
bak("sayfa paketi okuyor", "assets/yillik-takvim.json" in html)
bak("menüde", 'href: "yillik-takvim.html"' in (KOK / "site" / "assets" / "app.js").read_text(encoding="utf-8"))

print(f"\nSONUÇ: {'hepsi geçti' if not kalan else str(kalan) + ' KALDI'} ({gecen + kalan} denetim)")
sys.exit(1 if kalan else 0)
