#!/usr/bin/env python3
"""Site içi arama dizini: site/assets/arama.json

Menüdeki arama kutusu (site/assets/app.js → aramaKur) bu dosyayı okur. Her sayfa için: menü adı, grubu, kısa açıklaması
ve sayfadaki grafik / tablo başlıkları. Ziyaretçi "itfa", "swap", "takipteki" yazınca eşleşen başlıklar sayfa adıyla
listelenir; tıklayınca sayfa.html?b=<hedef> ile o başlığa gidilir. Hedef, bölümün id'sidir (yoksa başlığın kısa adı;
app.js → sayfaIciKur aynı kısa adı üretir: `kisa`). Sekmeli sayfalarda bağlantıya sekme de eklenir (#sekme).

Neden var (20.12.2026): sitede 34 sayfada ~200 grafik var; kullanıcı "bazı grafikleri ben bile bulamıyorum" dedi.

Kaynak yalnız sayfaların HTML'idir (h2/h3 başlıkları) — veri değil. Bu yüzden dosya site/data altında DEĞİL, assets'tedir
(sınama takımı veri klasörünü eski bir sürümde dondurur; dizin kodla birlikte değişmeli).
Başlığı JavaScript'le sonradan yazılan bölümler HTML'de boştur; onlar EK listesine elle yazılır.

Kullanım:
  python3 arama_dizin.py           # dizini yeniden üret (sayfaya grafik eklenince / başlık değişince)
  python3 arama_dizin.py --denetle # üretme; dosya güncel değilse 1 ile çık (kontrol/sinama/arama_sinama.py bunu kullanır)
"""
import html
import json
import re
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parent
SITE = KOK / "site"
HEDEF = SITE / "assets" / "arama.json"

# Başlığı sayfada JavaScript'le yazılan bölümler ve başlıkta geçmeyen ama aranabilecek sözcükler.
#   "sayfa.html": {"basliklar": [["Başlık", "başlık öğesinin id'si"]], "anahtar": "boşlukla ayrılmış ek sözcükler"}
EK = {
    "tcmb-alim.html": {"basliklar": [["2027 Hedefine Düz Senaryo", "basSenaryo"]], "anahtar": "APİ açık piyasa işlemleri DİBS alımı portföy hedefi itfa"},
    "net-rezerv.html": {"anahtar": "brüt rezerv net rezerv swap hariç NUR altın döviz"},
    "tcmb-faiz.html": {"anahtar": "politika faizi AOFM fonlama TLREF beklenti anketi PPK repo"},
    "carry-trade.html": {"anahtar": "carry yabancı pozisyon swap bilanço dışı"},
    "bddk.html": {"anahtar": "haftalık bülten kredi mevduat takipteki menkul devlet tahvili"},
    "bankacilik.html": {"anahtar": "aylık sektör kârlılık sermaye yeterliliği takipteki NPL özkaynak net faiz marjı"},
    "hazine.html": {"anahtar": "ihale DİBS borçlanma faiz teklif itfa ROT"},
    "dunya.html": {"anahtar": "G20 ülke karşılaştırma dünya IMF büyüme enflasyon kamu borcu bütçe açığı cari denge kredi notu rating tahvil faizi asgari ücret ihracat ithalat Arjantin Güney Afrika Brezilya Polonya Macaristan Çekya Romanya Şili Kolombiya Peru Malezya Tayland Filipinler Vietnam İspanya Hollanda İsviçre İsveç Norveç Portekiz politika faizi gelişen ülkeler"},
    "enflasyon-raporu.html": {"anahtar": "TCMB enflasyon raporu yıl sonu tahmin ara hedef kontrol ufku sapma tahmin aralığı"},
    "ic-borc.html": {"anahtar": "DİBS stok vade yabancı payı TLREF TÜFE endeksli"},
    "reel-ekonomi.html": {"anahtar": "sanayi üretimi perakende kapasite kullanım KKO RKGE güven işsizlik konut satışları konut fiyat endeksi KFE büyüme öncü gösterge kart harcamaları tüketim"},
    "dolarizasyon.html": {"anahtar": "dolarizasyon YP mevduat payı DTH günlük BDDK döviz altın fon eurobond serbest döviz fonu TEFAS parite arındırılmış"},
    "fonlar.html": {"anahtar": "TEFAS yatırım fonu emeklilik BYF getiri"},
    "ozel-sektor-tahvilleri.html": {"anahtar": "ÖST KAP ihraç kira sertifikası finansman bonosu kupon"},
    "hesap-tahvil.html": {"anahtar": "fiyat getiri verim kupon bono DİBS hesaplama"},
    "hesap-mevduat.html": {"anahtar": "stopaj net getiri vadeli"},
    "hesap-maas.html": {"anahtar": "bordro net brüt gelir vergisi SGK"},
    "hesap-kredi.html": {"anahtar": "taksit KKDF BSMV konut ihtiyaç taşıt"},
    "duzenlemeler.html": {"anahtar": "TCMB BDDK SPK karar tebliğ zorunlu karşılık makroihtiyati"},
}

BASLIKSIZ = {"index.html", "abone.html", "analiz.html"}   # yalnız sayfa adıyla bulunur (başlıkları grafik değil)

TR = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiucgiosuaiu")


def kisa(metin):
    """Başlığın adres parçası: app.js'teki `kisa` ile AYNI olmalı (Türkçe harf → ASCII, küçük harf, harf-rakam dışı → '-')."""
    s = metin.translate(TR).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def duz(parca):
    s = re.sub(r"<[^>]+>", " ", parca)
    s = html.unescape(s)
    s = re.sub(r"[^\w\s%/&().,:;'’+\-–—]", " ", s)     # emoji ve süs işaretleri
    return re.sub(r"\s+", " ", s).strip(" -–—·")


def menu():
    """app.js'teki NAV: sayfa → (ad, grup) ve aynı sayfanın sekme bağlantıları (hash)."""
    js = (SITE / "assets" / "app.js").read_text(encoding="utf-8")
    nav = js[js.index("const NAV = ["):js.index("const ABONE")]
    sayfalar, sekmeler, grup, bolum = {}, {}, "", ""
    for satir in nav.splitlines():
        m = re.search(r'head:\s*"([^"]+)"', satir)
        if m:
            bolum, grup = m.group(1).title(), ""
        m = re.search(r'group:\s*"([^"]+)"', satir)
        if m:
            grup = m.group(1)
        if re.match(r"\s*\] \},?", satir) and "hash" not in satir:
            pass
        for h, l in re.findall(r'href:\s*"([^"]+)",\s*label:\s*"([^"]+)"', satir):
            girinti = len(satir) - len(satir.lstrip())
            sayfalar[h] = (l, grup if girinti >= 4 else "")
            son = h
        for h, l in re.findall(r'hash:\s*"([^"]+)",\s*label:\s*"([^"]+)"', satir):
            sekmeler.setdefault(son, []).append((h, l))
    m = re.search(r'const ABONE = \{ href: "([^"]+)", label: "([^"]+)"', js)
    if m:
        sayfalar[m.group(1)] = (m.group(2), "")
    return sayfalar, sekmeler


def uret():
    sayfalar, sekmeler = menu()
    dizin = []
    for dosya, (ad, grup) in sayfalar.items():
        yol = SITE / dosya
        if not yol.exists():
            continue
        h = yol.read_text(encoding="utf-8")
        govde = h[h.find("<main"):h.find("</main>")] if "<main" in h else h
        govde = re.sub(r"<script.*?</script>", " ", govde, flags=re.S)
        # Sekmeli sayfalar: bölüm kimliği → sekme (banka-kar: SEKME = { genel: { ad: "…", sec: ["secGenel"] … } })
        sek_bolum = {}
        for sekme, secler in re.findall(r'(\w+):\s*\{\s*ad:\s*"[^"]*",\s*sec:\s*\[([^\]]*)\]', h):
            for sid in re.findall(r'"(\w+)"', secler):
                sek_bolum[sid] = sekme
        # Başlıklar sırayla okunur; her başlığın hedefi: kendi id'si → içinde ilk başlık olduğu bölümün id'si → kısa adı.
        # Sekme kabı (<div id="s-AD" class="…-bolum">) ya da SEKME eşlemesi varsa bağlantıya "#AD" eklenir (sayfa o sekmeyle açılır).
        basliklar, gorulen, bolum_id, bolum_taze, sekme = [], set(), "", False, ""
        desen = re.compile(r'<(section|div)\b([^>]*)>|<h[23]\b([^>]*)>(.*?)</h[23]>', re.S)
        for m_ in ([] if dosya in BASLIKSIZ else desen.finditer(govde)):
            if m_.group(1):
                oz = m_.group(2)
                kim = re.search(r'\bid="([^"]+)"', oz)
                sm = re.search(r'\bid="s-([\w-]+)"[^>]*class="[^"]*-bolum', oz) or re.search(r'class="[^"]*-bolum[^"]*"[^>]*\bid="s-([\w-]+)"', oz)
                if sm:
                    sekme = sm.group(1)
                elif m_.group(1) == "section" or "chart-card" in oz:
                    bolum_id, bolum_taze = (kim.group(1) if kim else ""), True
                continue
            t = duz(m_.group(4))
            kim = re.search(r'\bid="([^"]+)"', m_.group(3))
            hedef = kim.group(1) if kim else (bolum_id if bolum_taze and bolum_id else "")
            bolum_taze = False
            if len(t) < 3 or not kisa(t) or t in gorulen:
                continue
            gorulen.add(t)
            sk = sek_bolum.get(bolum_id, sekme)
            basliklar.append([t, hedef or kisa(t)] + (["#" + sk] if sk else []))
        ek = EK.get(dosya, {})
        for t, hedef in ek.get("basliklar", []):
            if t not in gorulen:
                basliklar.append([t, hedef])
        m = re.search(r'<meta name="description" content="([^"]*)"', h)
        kayit = {"s": dosya, "p": ad}
        if grup:
            kayit["g"] = grup
        acik = " ".join(x for x in (html.unescape(m.group(1)) if m else "", ek.get("anahtar", "")) if x)
        if acik:
            kayit["k"] = acik
        if basliklar:
            kayit["b"] = basliklar
        if dosya in sekmeler:
            kayit["t"] = [[hh, l] for hh, l in sekmeler[dosya]]
        dizin.append(kayit)
    return json.dumps(dizin, ensure_ascii=False, separators=(",", ":")) + "\n"


if __name__ == "__main__":
    yeni = uret()
    if "--denetle" in sys.argv:
        eski = HEDEF.read_text(encoding="utf-8") if HEDEF.exists() else ""
        if eski != yeni:
            print("arama dizini güncel değil: python3 arama_dizin.py")
            sys.exit(1)
        print("arama dizini güncel")
    else:
        HEDEF.write_text(yeni, encoding="utf-8")
        d = json.loads(yeni)
        print(f"✓ {HEDEF.relative_to(KOK)} · {len(d)} sayfa · {sum(len(x.get('b', [])) for x in d)} başlık")
