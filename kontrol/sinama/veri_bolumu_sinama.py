"""haber_topla.veri_bolumu — araç kartları "Yeni açıklanan veriler" listesine girmez (05.12.2026).
Depoya ve gerçek durum dosyalarına yazmaz: geçici klasörde çalışır.
"""
import hashlib
import json
import pathlib
import re
import sys
import tempfile

from _ortak import KOK, KAYIT      # noqa: E402
sys.path.insert(0, str(KOK / "haberler"))
import haber_topla as ht  # noqa: E402

gecen = kalan = 0


def bak(ad, kosul, ek=""):
    global gecen, kalan
    if kosul:
        gecen += 1
    else:
        kalan += 1
        print("  ✗", ad, ek)


def imza(html):
    return hashlib.sha1(re.sub(r"<[^>]+>", "", html).strip().encode("utf-8")).hexdigest()[:12]


def kart(baslik, link, html, ikon="📊"):
    return {"icon": ikon, "title": baslik, "html": html, "link": link}


with tempfile.TemporaryDirectory() as td:
    td = pathlib.Path(td)
    home, durum = td / "home.json", td / "durum.json"
    ht.HOME_JSON = home

    kartlar = [
        kart("TÜFE Enflasyon", "enflasyon.html", "<b>Kasım</b> yıllık %30,08"),
        kart("Para Politikası", "tcmb-faiz.html", "Politika faizi %36,00"),
        kart("Piyasa Defteri", "piyasa-defteri.html", "48 işlem günü, son kapanış 03.12.2026"),
        kart("Grafik Atölyesi", "atolye.html", "Sitedeki 113 seriyi karşılaştırın"),
        kart("Finans Gündemi", "gundem.html", "bugünün gündemi"),
        kart("Bağlantısız", "", "metin"),
        kart("Metinsiz", "cari.html", ""),
    ]
    home.write_text(json.dumps({"cards": kartlar}, ensure_ascii=False), encoding="utf-8")

    # 1) İlk koşu (durum dosyası yok): liste boş, imzalar yazılır — araç kartları imzalara da girmez
    r = ht.veri_bolumu(False, durum)
    bak("ilk koşuda liste boş", r == [], str(r))
    d = json.loads(durum.read_text(encoding="utf-8"))
    bak("ilk koşuda durum yazıldı", set(d["imza"]) == {"enflasyon.html", "tcmb-faiz.html"}, str(sorted(d["imza"])))
    bak("araç kartları durum dosyasında yok", not ({"piyasa-defteri.html", "atolye.html"} & set(d["imza"])))

    # 2) Hiçbir şey değişmedi: liste boş
    bak("değişiklik yokken liste boş", ht.veri_bolumu(False, durum) == [])

    # 3) Yalnız araç kartlarının metni değişti: liste yine boş
    kartlar[2]["html"] = "49 işlem günü, son kapanış 04.12.2026"
    kartlar[3]["html"] = "Sitedeki 114 seriyi karşılaştırın"
    home.write_text(json.dumps({"cards": kartlar}, ensure_ascii=False), encoding="utf-8")
    r = ht.veri_bolumu(False, durum)
    bak("yalnız araç kartı değişince liste boş", r == [], str([x["baslik"] for x in r]))

    # 4) Veri kartı değişti: yalnız o listelenir; alanlar eskisi gibi
    kartlar[0]["html"] = "<b>Aralık</b> yıllık %29,50"
    home.write_text(json.dumps({"cards": kartlar}, ensure_ascii=False), encoding="utf-8")
    r = ht.veri_bolumu(False, durum)
    bak("değişen veri kartı listede", [x["baslik"] for x in r] == ["TÜFE Enflasyon"], str([x["baslik"] for x in r]))
    bak("kayıt alanları eskisi gibi", r and set(r[0]) == {"ikon", "baslik", "ozet", "link"} and r[0]["ozet"] == "Aralık yıllık %29,50"
        and r[0]["link"] == "enflasyon.html" and r[0]["ikon"] == "📊", str(r[:1]))
    # bülten koşusu değilken durum ilerlemez
    bak("yerel koşu durumu ilerletmez", json.loads(durum.read_text(encoding="utf-8"))["imza"]["enflasyon.html"] == imza("<b>Kasım</b> yıllık %30,08"))

    # 5) Bülten koşusu: liste aynı, durum ilerler ve araç kartları yine yazılmaz
    r = ht.veri_bolumu(True, durum)
    d = json.loads(durum.read_text(encoding="utf-8"))
    bak("bülten koşusunda liste aynı", [x["baslik"] for x in r] == ["TÜFE Enflasyon"])
    bak("bülten koşusu durumu ilerletir", d["imza"]["enflasyon.html"] == imza("<b>Aralık</b> yıllık %29,50"))
    bak("bülten koşusunda araç kartı durumda yok", set(d["imza"]) == {"enflasyon.html", "tcmb-faiz.html"}, str(sorted(d["imza"])))
    bak("ertesi koşuda liste boş", ht.veri_bolumu(True, durum) == [])

    # 6) Eski durum dosyasında araç kartlarının imzası duruyorsa (geçiş anı) yine listelenmezler
    eski = {"imza": {"enflasyon.html": imza("<b>Aralık</b> yıllık %29,50"), "tcmb-faiz.html": imza("Politika faizi %36,00"),
                     "piyasa-defteri.html": "000000000000", "atolye.html": "111111111111"}, "guncelleme": "04.12.2026 07:51"}
    durum.write_text(json.dumps(eski, ensure_ascii=False), encoding="utf-8")
    r = ht.veri_bolumu(True, durum)
    bak("eski durumdaki araç imzaları liste üretmez", r == [], str([x["baslik"] for x in r]))
    bak("geçişten sonra araç imzaları temizlenir", set(json.loads(durum.read_text(encoding="utf-8"))["imza"]) == {"enflasyon.html", "tcmb-faiz.html"})

    # 7) Sorgu/çapa taşıyan bağlantı da araç sayılır; benzer adlı veri sayfası sayılmaz
    kartlar2 = [kart("Piyasa Defteri", "piyasa-defteri.html?gun=1#son", "yeni metin"),
                kart("Atölye benzeri veri", "atolye-veri.html", "yeni veri metni")]
    home.write_text(json.dumps({"cards": kartlar2}, ensure_ascii=False), encoding="utf-8")
    r = ht.veri_bolumu(False, durum)
    bak("sorgulu araç bağlantısı da dışarıda, benzer adlı veri sayfası içeride",
        [x["link"] for x in r] == ["atolye-veri.html"], str([x["link"] for x in r]))

    # 8) home.json okunamazsa: boş liste, hata yok
    home.write_text("{bozuk", encoding="utf-8")
    bak("bozuk home.json → boş liste", ht.veri_bolumu(False, durum) == [])

# 9) Gerçek dosyalarla (yalnız okur; durum dosyasının kopyası kullanılır)
ht.HOME_JSON = KOK / "site" / "data" / "home.json"
gercek = json.loads(ht.HOME_JSON.read_text(encoding="utf-8"))["cards"]
linkler = {k.get("link") for k in gercek}
bak("VERI_DISI'ndaki her bağlantı ana sayfada gerçekten var", ht.VERI_DISI <= linkler, str(ht.VERI_DISI - linkler))
with tempfile.TemporaryDirectory() as td:
    for ad in ("veri_durum.json", "veri_durum_hafta.json"):
        kopya = pathlib.Path(td) / ad
        kopya.write_text((KOK / "site" / "data" / "haber" / ad).read_text(encoding="utf-8"), encoding="utf-8")
        once = kopya.read_text(encoding="utf-8")
        r = ht.veri_bolumu(False, kopya)
        basliklar = [x["baslik"] for x in r]
        bak(f"{ad}: araç kartı listede yok", not ({"Piyasa Defteri", "Grafik Atölyesi"} & set(basliklar)), str(basliklar))
        bak(f"{ad}: yerel koşu durumu değiştirmedi", kopya.read_text(encoding="utf-8") == once)
        print(f"  {ad}: bugünkü ana sayfaya göre {len(r)} kart → {basliklar}")

print(f"\nSONUÇ: {'hepsi geçti' if not kalan else str(kalan) + ' DENETİM KALDI'} ({gecen + kalan} denetim)")
sys.exit(1 if kalan else 0)
