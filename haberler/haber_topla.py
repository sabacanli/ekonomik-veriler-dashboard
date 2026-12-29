#!/usr/bin/env python3
"""Gündem — günlük finans haberleri toplayıcısı.

Türkçe ekonomi/finans RSS akışlarından son N saatin haberlerini toplar, aynı haberin farklı
sitelerdeki kopyalarını kümeler, finansla ilgisiz olanları eler, kategorilere ayırır ve
site/data/haber/ altına günlük arşiv + index yazar (site/gundem.html ve ana sayfa bunları okur).

İki seçki modu:
  ai       — ANTHROPIC_API_KEY (veya `ant auth login` profili) ve `anthropic` paketi varsa:
             Claude ilgiyi, kategoriyi, önemi belirler; her habere tek cümlelik özgün özet ve
             "günün öne çıkanları" maddelerini yazar.
  anahtar  — aksi halde: anahtar kelime puanlamasıyla aynı yapı (özet cümlesi yok).
Yapay zekâ çağrısı herhangi bir nedenle başarısız olursa akış bozulmaz, anahtar moduna düşer.

Telif: haber metni kopyalanmaz — yalnız başlık, kaynağa bağlantı ve kısa özgün özet yayımlanır.

Kullanım:  python haberler/haber_topla.py [--saat 24] [--zorla]
"""
import argparse
import datetime as dt
import email.utils
import hashlib
import html
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

BASE = Path(__file__).resolve().parent.parent
OUT_DIR = BASE / "site" / "data" / "haber"
GUNDEM_HTML = BASE / "site" / "gundem.html"
HOME_JSON = BASE / "site" / "data" / "home.json"        # modül özet kartları (site_export üretir)
DURUM_JSON = OUT_DIR / "veri_durum.json"                 # son bültende görülen kart imzaları
TAKVIM_JSON = BASE / "site" / "data" / "takvim.json"     # ekonomik takvim (takvim/takvim_uret.py)
PIYASA_JSON = BASE / "site" / "data" / "piyasa.json"     # günün rakamları (piyasa/piyasa_fetch.py)
# "Yeni açıklanan veriler" listesine GİRMEYEN kartlar: veri açıklaması değil, araç sayfaları. Kart metinleri kendiliğinden
# değiştiği için (Piyasa Defteri her gün yeni kapanış satırı alır, Grafik Atölyesi'nde seri sayısı artar) bültende "yeni
# veri" diye çıkıyorlardı (kullanıcı kararı, 05.12.2026). Yeni bir ARAÇ kartı eklenirse bağlantısı buraya da yazılır.
VERI_DISI = {"piyasa-defteri.html", "atolye.html"}
TR = dt.timezone(dt.timedelta(hours=3))
ARSIV_GUN = 60
MODEL = os.environ.get("HABER_MODEL", "claude-opus-5")
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
      "Accept": "application/rss+xml,application/atom+xml,application/xml,text/xml,*/*"}

# (ad, url, finans odaklı mı) — sıra aynı zamanda küme temsilcisi seçiminde kaynak önceliğidir
KAYNAKLAR = [
    ("AA Ekonomi", "https://www.aa.com.tr/tr/rss/default?cat=ekonomi", True),
    ("CNBC-e", "https://www.cnbce.com/rss", True),
    ("Ekonomim", "https://www.ekonomim.com/rss", True),
    ("Dünya", "https://www.dunya.com/rss", True),
    ("Ekonomist", "https://www.ekonomist.com.tr/rss", True),
    ("Borsa Gündem", "https://www.borsagundem.com.tr/rss", True),
    ("Investing TR", "https://tr.investing.com/rss/news.rss", True),
    ("Habertürk Ekonomi", "https://www.haberturk.com/rss/ekonomi.xml", True),
    ("TRT Haber Ekonomi", "https://www.trthaber.com/ekonomi_articles.rss", True),
    ("Sabah Ekonomi", "https://www.sabah.com.tr/rss/ekonomi.xml", True),
    ("Milliyet Ekonomi", "https://www.milliyet.com.tr/rss/rssnew/ekonomirss.xml", True),
    ("Sözcü Ekonomi", "https://www.sozcu.com.tr/feeds-rss-category-ekonomi", True),
    ("Hürriyet Ekonomi", "https://www.hurriyet.com.tr/rss/ekonomi", True),
    ("Euronews Ekonomi", "https://tr.euronews.com/rss?level=vertical&name=business", True),
    ("Cumhuriyet", "https://www.cumhuriyet.com.tr/rss/6", False),
    ("BBC Türkçe", "https://feeds.bbci.co.uk/turkce/rss.xml", False),
    ("DW Türkçe", "https://rss.dw.com/rdf/rss-tur-all", False),
]

# kod -> (başlık, anahtar kelime kökleri). Kısa kökler (≤4 harf) tam sözcük, uzunlar önek eşleşir.
KATEGORILER = {
    "para": ("Para Politikası & TCMB", [
        "tcmb", "merkez bankası", "merkez bankasi", "politika faizi", "faiz karar", "para politikası",
        "ppk", "karahan", "rezerv", "swap", "zorunlu karşılık", "makroihtiyati", "kur korumalı", "kkm",
        "sıkılaşma", "faiz indirim", "faiz artır"]),
    "maliye": ("Hazine, Bütçe & Maliye", [
        "hazine", "bütçe", "maliye", "vergi", "şimşek", "borçlanma", "eurobond", "kira sertifikası",
        "ötv", "kdv", "kamu borç", "orta vadeli program", "ovp", "teşvik", "stopaj", "gelir idaresi"]),
    "banka": ("Bankacılık & Kredi", [
        "bddk", "banka", "kredi", "mevduat", "takipteki", "sermaye yeterlili", "katılım banka", "tmsf",
        "kredi kartı", "konut kredisi", "ihtiyaç kredisi"]),
    "piyasa": ("Piyasalar", [
        "borsa", "bist", "dolar", "euro", "altın", "ons", "tahvil", "getiri", "cds", "döviz", "kuru",
        "hisse", "endeks", "petrol", "brent", "bitcoin", "kripto", "viop", "gümüş", "emtia", "parite"]),
    "makro": ("Makro Veriler", [
        "enflasyon", "tüfe", "üfe", "büyüme", "gsyh", "işsizlik", "istihdam", "cari açık", "cari denge",
        "cari işlemler", "dış ticaret", "ihracat", "ithalat", "sanayi üretim", "pmi", "tüik",
        "güven endeksi", "konut satış", "kapasite kullanım", "perakende satış", "asgari ücret"]),
    "kuresel": ("Küresel Ekonomi", [
        "fed", "powell", "ecb", "avrupa merkez", "lagarde", "boj", "boe", "imf", "dünya bankası", "opec",
        "tarife", "gümrük vergisi", "resesyon", "moody", "fitch", "s&p", "kredi notu", "derecelendirme",
        "euro bölgesi", "wall street", "nasdaq", "ticaret savaş"]),
    "sirket": ("Şirketler & Sektörler", [
        "halka arz", "bedelli", "bedelsiz", "temettü", "kap", "spk", "birleşme", "satın al", "konkordato",
        "iflas", "yatırım", "otomotiv", "enerji", "turizm", "havayolu", "sanayi", "kâr açıkla", "bilanço"]),
}
# Yabancı finans basını (İngilizce akışlar) — "Yurt Dışı Gündemi" bölümü (eski adı Yabancı Basın): son 24 saatte en çok yankı bulan 8–10 haber, bölgelere ayrılı.
# Sıra = küme temsilcisi önceliği. Reuters'ın açık RSS'i olmadığından Google News araması üzerinden alınır
# (bağlantılar Google yönlendirmesiyle reuters.com'a gider). Yahoo Finance akışı güncellenmediği için listede yok.
YABANCI = [
    ("Reuters", "https://news.google.com/rss/search?q=site:reuters.com+(markets+OR+economy+OR+fed+OR+treasury)&hl=en-US&gl=US&ceid=US:en"),
    ("Bloomberg", "https://feeds.bloomberg.com/markets/news.rss"),
    ("Bloomberg", "https://feeds.bloomberg.com/economics/news.rss"),
    ("CNBC", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
    ("CNBC", "https://www.cnbc.com/id/20910258/device/rss/rss.html"),
    ("CNBC", "https://www.cnbc.com/id/10000664/device/rss/rss.html"),
    ("CNBC", "https://www.cnbc.com/id/100727362/device/rss/rss.html"),      # dünya (07.12.2026: bölge dengesi için)
    ("CNBC", "https://www.cnbc.com/id/19794221/device/rss/rss.html"),       # Avrupa
    ("CNBC", "https://www.cnbc.com/id/19832390/device/rss/rss.html"),       # Asya
    ("WSJ", "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain"),
    ("WSJ", "https://feeds.content.dowjones.io/public/rss/WSJcomUSBusiness"),
    ("WSJ", "https://feeds.content.dowjones.io/public/rss/RSSWorldNews"),
    ("Financial Times", "https://www.ft.com/rss/home"),
    ("Financial Times", "https://www.ft.com/markets?format=rss"),
    ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ("BBC", "https://feeds.bbci.co.uk/news/business/rss.xml"),
    ("New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"),   # 07.12.2026 (kullanıcı isteği: çok izlenen bir kaynak daha)
    ("New York Times", "https://rss.nytimes.com/services/xml/rss/nyt/Economy.xml"),
    ("The Guardian", "https://www.theguardian.com/uk/business/rss"),
    ("Investing.com", "https://www.investing.com/rss/news.rss"),
    ("Investing.com", "https://www.investing.com/rss/news_25.rss"),
    ("Seeking Alpha", "https://seekingalpha.com/market_currents.xml"),
]
YABANCI_ONCELIK = {}
for _i, (_ad, _u) in enumerate(YABANCI):
    YABANCI_ONCELIK.setdefault(_ad, _i)
YABANCI_ANAHTAR = ["fed", "fomc", "powell", "treasury", "treasuries", "yield", "yields", "bond", "bonds", "inflation",
                   "cpi", "pce", "rate", "rates", "central bank", "ecb", "boj", "boe", "dollar", "euro", "yen",
                   "oil", "opec", "brent", "crude", "gold", "emerging", "turkey", "turkish", "lira", "erdogan",
                   "china", "tariff", "tariffs", "trade war", "recession", "gdp", "jobs", "payrolls", "unemployment",
                   "stocks", "s&p", "nasdaq", "wall street", "imf", "world bank", "debt", "deficit", "default",
                   "sanction", "sanctions", "iran", "israel", "russia", "ukraine", "trump", "geopolit"]
YABANCI_EKSI = ["celebrit", "recipe", "horoscope", "sport", "football", "nfl", "nba", "movie", "tv show", "royal",
                "my friend", "my husband", "my wife", "dear ", "how to ", "best ", "quiz", "podcast", "opinion:",
                "obituar", "crossword"]
KATEGORI_SIRA = list(KATEGORILER)
# Yalnız kategori belirlemede kullanılır (ilgi puanına girmez): yurt dışı işaretleri ve yerel işaretler
YURTDISI = ["trump", "abd", "çin", "japonya", "almanya", "rusya", "avrupa", "ingiltere", "küresel",
            "yaptırım", "fed", "ecb", "powell", "lagarde"]
YEREL = ["tcmb", "türkiye", "hazine", "bddk", "bist", "borsa istanbul", "şimşek", "karahan", "tüik",
         "lira", "tl", "ankara", "istanbul"]
# Finans dışı / tıklama tuzağı kalıpları (başlıkta) — güçlü eksi puan
EKSI = ["burç", "astroloji", "maç", "magazin", "dizi", "hava durumu", "deprem", "trafik", "kpss", "dgs",
        "yks", "öğretmen", "sınav", "tarif", "sağlık", "ünlü", "cinayet", "kaza", "yangın", "sergi",
        "konser", "festival", "nasıl yapılır", "sorgulama", "ne zaman", "kimdir", "nerede", "şans topu",
        "çılgın sayısal", "piyango", "loto", "süper loto", "on numara"]
DURAK = {"ve", "ile", "için", "bir", "bu", "da", "de", "mi", "mı", "mu", "mü", "ne", "en", "o", "şu", "ki",
         "ya", "veya", "ama", "gibi", "kadar", "daha", "çok", "son", "yeni", "oldu", "olan", "olarak",
         "göre", "sonra", "önce", "ise", "the", "a", "an", "of", "in", "to"}


def kucuk(s):
    return s.replace("İ", "i").replace("I", "ı").lower()


def _desen(kok):
    k = re.escape(kucuk(kok))
    # kısa kökler tam sözcük ("fed" ≠ "federasyon"); uzun kökler sözcük başından önek (çekim eklerine izin)
    return re.compile(r"(?<![a-zçğıöşü0-9])" + k + (r"(?![a-zçğıöşü])" if len(kok) <= 4 else ""))


KAT_DESEN = {kod: [_desen(k) for k in kokler] for kod, (_, kokler) in KATEGORILER.items()}
EKSI_DESEN = [_desen(k) for k in EKSI]
YURTDISI_DESEN = [_desen(k) for k in YURTDISI]
YEREL_DESEN = [_desen(k) for k in YEREL]
YABANCI_ANAHTAR_DESEN = [_desen(k) for k in YABANCI_ANAHTAR]
YABANCI_EKSI_DESEN = [_desen(k) for k in YABANCI_EKSI]


def tarih_coz(s, simdi):
    """RFC822 / ISO / saat dilimsiz ('2026-09-19 11:58:06' → UTC varsayılır). Gelecek tarih şimdiye kırpılır."""
    if not s:
        return None
    s = s.strip()
    w = None
    try:
        w = email.utils.parsedate_to_datetime(s)
    except Exception:
        try:
            w = dt.datetime.fromisoformat(s.replace("Z", "+00:00").replace(" ", "T", 1))
        except Exception:
            return None
    if w.tzinfo is None:
        w = w.replace(tzinfo=dt.timezone.utc)
    return min(w, simdi)


def duz_metin(s, n=240):
    s = re.sub(r"<[^>]+>", " ", html.unescape(s or ""))
    s = re.sub(r"\s+", " ", html.unescape(s)).strip()
    return (s[: n - 1].rsplit(" ", 1)[0] + "…") if len(s) > n else s


def akis_oku(ad, url, simdi):
    r = requests.get(url, headers=UA, timeout=20)
    r.raise_for_status()
    try:
        kok = ET.fromstring(r.content)
    except ET.ParseError:
        # tanımsız HTML varlıkları (&nbsp; vb.) bazı akışları bozuyor — yumuşatıp yeniden dene
        kok = ET.fromstring(re.sub(rb"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", b"&amp;", r.content))
    ogeler = [e for e in kok.iter() if e.tag.split("}")[-1] in ("item", "entry")]
    out = []
    for it in ogeler:
        v = {"baslik": "", "link": "", "tarih": None, "snippet": ""}
        for ch in it:
            tag = ch.tag.split("}")[-1]
            txt = (ch.text or "").strip()
            if tag == "title" and not v["baslik"]:
                v["baslik"] = duz_metin(txt, 300)
            elif tag == "link" and not v["link"]:
                v["link"] = txt or ch.attrib.get("href", "")
            elif tag in ("pubDate", "published", "updated", "date") and v["tarih"] is None:
                v["tarih"] = tarih_coz(txt, simdi)
            elif tag in ("description", "summary") and not v["snippet"]:
                v["snippet"] = duz_metin(txt)
        if v["baslik"] and v["link"].startswith("http") and v["tarih"]:
            v["kaynak"] = ad
            out.append(v)
    return out


def belirtecler(baslik):
    t = re.sub(r"[^a-zçğıöşü0-9 ]", " ", kucuk(baslik))
    return {w[:6] for w in t.split() if w not in DURAK and len(w) > 1}


def kumele(haberler, oncelik=None):
    """Aynı haberin farklı sitelerdeki kopyalarını birleştirir (başlık belirteç benzerliği)."""
    kumeler = []
    for h in haberler:
        b = belirtecler(h["baslik"])
        h["_b"] = b
        yer = None
        for k in kumeler:
            # kümenin HERHANGİ bir üyesine yeterince benzeyen başlık o kümeye girer
            for u in k["uyeler"]:
                ortak = len(b & u["_b"])
                if ortak < 3:
                    continue
                jac = ortak / len(b | u["_b"])
                kapsama = ortak / max(1, min(len(b), len(u["_b"])))
                if jac >= 0.45 or (kapsama >= 0.7 and ortak >= 4):
                    yer = k
                    break
            if yer:
                break
        if yer:
            yer["uyeler"].append(h)
        else:
            kumeler.append({"uyeler": [h]})
    if oncelik is None:
        oncelik = {ad: i for i, (ad, _, _) in enumerate(KAYNAKLAR)}
    out = []
    for k in kumeler:
        uy = sorted(k["uyeler"], key=lambda h: (oncelik.get(h["kaynak"], 99), h["tarih"]))
        tem = uy[0]
        gorulen, diger = {tem["kaynak"]}, []
        for h in uy[1:]:
            if h["kaynak"] not in gorulen:
                gorulen.add(h["kaynak"])
                diger.append({"kaynak": h["kaynak"], "link": h["link"]})
        out.append({"baslik": tem["baslik"], "link": tem["link"], "kaynak": tem["kaynak"],
                    "tarih": min(h["tarih"] for h in uy), "diger": diger,
                    "snippet": next((h["snippet"] for h in uy if h["snippet"]), "")})
    return out


def puanla(k, finans_kaynak):
    """Anahtar kelime puanı → (toplam puan, kategori kodu)."""
    bas, snip = kucuk(k["baslik"]), kucuk(k["snippet"])
    kat_puan = {}
    for kod, desenler in KAT_DESEN.items():
        p = sum(2 for d in desenler if d.search(bas)) + sum(1 for d in desenler if d.search(snip))
        if p:
            kat_puan[kod] = p
    toplam = sum(kat_puan.values()) + (1 if finans_kaynak.get(k["kaynak"]) else 0)
    toplam -= 4 * sum(1 for d in EKSI_DESEN if d.search(bas))
    if bas.rstrip().endswith("?"):
        toplam -= 2
    kat = max(kat_puan, key=lambda c: (kat_puan[c], -KATEGORI_SIRA.index(c))) if kat_puan else "sirket"
    # "vergi/faiz" gibi genel kelimeler yurt dışı haberlerini yerel kategorilere çekmesin
    if kat in ("para", "maliye", "makro", "banka") and any(d.search(bas) for d in YURTDISI_DESEN) \
            and not any(d.search(bas) for d in YEREL_DESEN):
        kat = "kuresel"
    return toplam, kat


# ── Dolar/TL anlatım kuralı (kullanıcı uyarısı, 27.12.2026) ────────────────────────────────────────────────────────────
# Kur bir yıldır TCMB'nin yönettiği patikada her gün kademeli yükseliyor; her günün seviyesi doğal olarak en yükseğidir.
# "Rekor" demek yanıltıcıdır. Doğru anlatım: seviye + aylık değişim; haftada bir de "bu hız sürerse" hesabı (kur_notu).
KUR_KURALI = """

Dolar/TL kuralı: Dolar/TL, Merkez Bankası'nın yönettiği bir patikada her gün kademeli olarak yükseliyor; bu yüzden her günün \
seviyesi doğal olarak o güne kadarki en yüksek seviyedir ve bunun haber değeri yoktur. Dolar/TL (ve aynı nedenle euro/TL, \
gram altın TL fiyatı) için "rekor", "tarihî zirve", "en yüksek seviye", "rekor tazeledi/kırdı/yeniledi" gibi ifadeler KULLANMA; \
yalnız "kur rekor kırdı" diyen haberi bu nedenle seçme, başka bir bilgi taşıyorsa rekor vurgusunu çıkarıp seviyeyi yaz. \
Kurdan söz ederken seviyeyi ver; elinde aylık değişim varsa seviyeden hemen sonra onu "TL son bir ayda dolar karşısında \
%X değer kaybetti" kalıbıyla yaz."""


KUR_KURALI += """

Altın kuralı: Altından yalnız iki birimle söz et: gram altın (TL) ve ons altın (dolar). Kilogram altın, külçe fiyatı, \
çeyrek altın gibi başka birimlerdeki fiyatları yazma; haberde yalnız böyle bir fiyat varsa o rakamı hiç kullanma."""


def kur_notu(piyasa, simdi, projeksiyon=True):
    """Dolar/TL için kodla kurulan cümle: seviye + son bir aydaki artış (+ haftada bir: bu hız sürerse ay ve yıl sonu).
    Rakam yapay zekâya yazdırılmaz. Veri yoksa ya da aylık değişim olağan dışıysa (≤0 ya da >%8) None döner — o zaman
    'bu hızla' hesabı anlamsızdır. Hedef ay/yıl sonuna 7 günden az kalmışsa bir sonraki ay/yıl sonu alınır."""
    s = next((x for x in (piyasa or {}).get("satirlar", []) if x.get("ad") == "USD/TRY"), None)
    if not s or s.get("deger") is None or s.get("ay_pct") is None:
        return None
    d, ay = float(s["deger"]), float(s["ay_pct"])
    # ifade kullanıcı tercihi (27.12.2026): "yükseldi" değil, "TL … değer kaybetti"; rakam kurdaki aylık değişimdir
    metin = f"Dolar/TL {tr_sayi(d, 2)}; TL son bir ayda dolar karşısında %{tr_sayi(abs(ay), 1)} değer {'kaybetti' if ay > 0 else 'kazandı'}."
    if not projeksiyon or not (0 < ay <= 8):
        return metin
    try:
        g, m = (int(x) for x in str(s.get("zaman", ""))[:5].split("."))
        baz = dt.date(simdi.year, m, g)
        if baz > simdi.date():
            baz = dt.date(simdi.year - 1, m, g)
    except Exception:
        baz = simdi.date()
    AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
    bugun = simdi.date()
    ay_sonu = (bugun.replace(day=1) + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
    if (ay_sonu - bugun).days < 7:
        ay_sonu = (ay_sonu + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
    yil_sonu = dt.date(bugun.year, 12, 31)
    if (yil_sonu - bugun).days < 7:
        yil_sonu = dt.date(bugun.year + 1, 12, 31)
    ileri = lambda hedef: d * (1 + ay / 100) ** ((hedef - baz).days / 30.44)
    return (metin + f" Bu hız aynen sürerse kur {AYLAR[ay_sonu.month - 1]} sonunda yaklaşık {tr_sayi(ileri(ay_sonu), 1)}, "
            f"{yil_sonu.year} sonunda yaklaşık {tr_sayi(ileri(yil_sonu), 0)} olur (basit hesaptır, tahmin değildir).")


SISTEM = """Türkiye'de bir bankanın sabit getirili menkul kıymetler masası için günlük finans bülteni \
editörüsün. Sana son 24 saatin haber başlıkları (kaynak ve varsa kısa açıklamayla) numaralı liste olarak verilecek.

Görevin:
1. Masanın işine yarayan haberleri seç: para politikası ve TCMB, Hazine/bütçe/vergi, bankacılık düzenlemeleri \
ve kredi-mevduat, tahvil-döviz-altın-borsa piyasaları, makro veri açıklamaları, Fed/ECB ve küresel ekonomi, \
piyasayı etkileyen büyük şirket/sektör gelişmeleri. Finansla ilgisiz haberleri, magazin/spor/asayiş \
haberlerini, "ne zaman/nasıl yapılır" türü tıklama içeriklerini ve reklam niteliğindeki duyuruları alma.
2. Seçtiğin her haber için kategori, 1-5 arası önem (5 = piyasayı bugün fiilen etkileyen gelişme) ve haberin \
ne söylediğini kendi cümlenle anlatan tek cümlelik (en çok 25 kelime) Türkçe özet yaz. Başlığı kopyalama; \
bilgi başlık ve açıklamada yoksa uydurma, elindekiyle sınırlı kal.
3. "gunun_ozeti" alanına günün en önemli gelişmelerini, her biri tek cümle olacak şekilde yaz. Sayı sabit değil: \
sakin günde 5 madde yeter; finans açısından önemli haberin çok olduğu günde 10 maddeye kadar çık. Önemini 4 ya da 5 \
verdiğin her gelişme burada yer almalı — büyük bir şirketin borç yapılandırması, temerrüdü, büyük ihracı ya da \
birleşmesi gibi kredi ve sermaye piyasasını ilgilendiren şirket haberleri dahil. Sayıyı doldurmak için önemsiz \
haber ekleme. Birden çok haber aynı gelişmeyi anlatıyorsa tek maddede birleştir. Rakam varsa koru. Önem sırasıyla yaz.

Kategoriler: para (Para Politikası & TCMB), maliye (Hazine, Bütçe & Maliye), banka (Bankacılık & Kredi), \
piyasa (Piyasalar), makro (Makro Veriler), kuresel (Küresel Ekonomi), sirket (Şirketler & Sektörler)."""
SISTEM += KUR_KURALI
OZET_AZAMI = 10                      # günün öne çıkanları: en çok 10 madde (29.12.2026'ya kadar 5'ti)

SEMA = {
    "type": "object",
    "properties": {
        "gunun_ozeti": {"type": "array", "items": {"type": "string"}},
        "secilenler": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer"},
                    "kategori": {"type": "string", "enum": KATEGORI_SIRA},
                    "onem": {"type": "integer"},
                    "ozet": {"type": "string"},
                },
                "required": ["id", "kategori", "onem", "ozet"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["gunun_ozeti", "secilenler"],
    "additionalProperties": False,
}


def ai_sec(kumeler):
    """Claude ile seçki. Dönüş: {'gunun_ozeti': [...], 'secilenler': [{id,kategori,onem,ozet}]}."""
    import anthropic

    client = anthropic.Anthropic()
    liste = "\n".join(
        f"[{i}] ({k['kaynak']}" + (f", +{len(k['diger'])} kaynak" if k["diger"] else "") + f") {k['baslik']}"
        + (f" — {k['snippet']}" if k["snippet"] else "")
        for i, k in enumerate(kumeler))
    istek = dict(
        model=MODEL,
        max_tokens=16000,
        system=SISTEM,
        messages=[{"role": "user", "content": "Haber listesi:\n\n" + liste}],
        output_config={"effort": "medium", "format": {"type": "json_schema", "schema": SEMA}},
    )
    try:
        # Ret (refusal) durumunda aynı çağrı içinde yedek modele geçilir
        r = client.beta.messages.create(betas=["server-side-fallback-2026-06-01"],
                                        fallbacks=[{"model": "claude-opus-4-8"}], **istek)
    except anthropic.BadRequestError as e:
        print(f"  ~ yedekli çağrı reddedildi ({e.message}) — yedeksiz deneniyor")
        r = client.messages.create(**istek)
    if r.stop_reason in ("refusal", "max_tokens"):
        raise RuntimeError(f"yanıt tamamlanmadı (stop_reason={r.stop_reason})")
    veri = json.loads(next(b.text for b in r.content if b.type == "text"))
    print(f"  Claude ({r.model}): {len(veri['secilenler'])} haber seçildi · "
          f"girdi {r.usage.input_tokens} / çıktı {r.usage.output_tokens} token")
    return veri


YABANCI_BOLGE = ["ABD", "Avrupa", "Asya", "Emtia ve Enerji", "Küresel"]      # bültendeki başlık sırası
YABANCI_AZAMI, YABANCI_YEDEK = 10, 8                                      # yapay zekâ seçkisi en çok 10; anahtar kelime yedeği 8 haber

YABANCI_SISTEM = """Türkiye'de bir bankanın sabit getirili menkul kıymetler masası için günlük bültenin "Yurt Dışı Gündemi" \
bölümünü hazırlıyorsun. Sana uluslararası finans basınından (Reuters, Bloomberg, CNBC, WSJ, FT, New York Times, \
MarketWatch, BBC, Guardian, Investing.com, Seeking Alpha) son 24 saatin İngilizce haber başlıkları numaralı liste \
olarak verilecek; "+N kaynak" o haberin başka kaynaklarda da yer aldığını gösterir.

Görevin: son 24 saatte uluslararası finans basınında EN ÇOK YANKI BULAN ve masayı ilgilendiren 8 ila 10 haberi seç \
(kriterler: birden çok kaynakta yer alma, piyasa etkisi — Fed ve ABD tahvilleri, dolar, petrol, gelişen piyasalar \
ve Türkiye, küresel büyüme/enflasyon, jeopolitik, büyük şirket/sektör kırılmaları). Kişisel finans, tüketici \
rehberi, magazin, spor ve köşe yazısı niteliğindeki içerikleri alma. Aynı olayı iki kez seçme. Her seçim için \
"baslik_tr": haberin Türkçe kısa başlığı (en çok 12 kelime); "ozet": haberin ne söylediğini kendi cümlenle anlatan \
tek cümlelik Türkçe özet (en çok 30 kelime; başlık ve açıklamada olmayan bilgiyi uydurma); "bolge": haberin yeri — \
"ABD" (Fed, ABD verileri, Wall Street, ABD şirketleri ve siyaseti), "Avrupa" (ECB, İngiltere dahil Avrupa ekonomileri \
ve şirketleri), "Asya" (Çin, Japonya, Hindistan ve diğer Asya), "Emtia ve Enerji" (petrol, doğal gaz, altın, metaller, \
tarım ürünleri, OPEC), "Küresel" (birden çok bölgeyi ilgilendiren, gelişen piyasalar, Orta Doğu, jeopolitik, kripto). \
Bölgeler arasında denge gözet ama önemli haberi olmayan bölgeye zorla haber koyma. Sıralama: en çok yankı bulandan başla. \
Altından yalnız ons altın (dolar) ve gram altın (TL) olarak söz et; kilogram ya da başka birimdeki fiyatı yazma."""

YABANCI_SEMA = {
    "type": "object",
    "properties": {"secilenler": {"type": "array", "items": {
        "type": "object",
        "properties": {"id": {"type": "integer"}, "baslik_tr": {"type": "string"}, "ozet": {"type": "string"},
                       "bolge": {"type": "string", "enum": YABANCI_BOLGE}},
        "required": ["id", "baslik_tr", "ozet", "bolge"], "additionalProperties": False}}},
    "required": ["secilenler"], "additionalProperties": False,
}
YABANCI_BOLGE_IPUCU = [      # anahtar kelime yedeğinde bölge (ilk tutan); hiçbiri tutmazsa "Küresel"
    ("Emtia ve Enerji", ["oil", "opec", "brent", "crude", "gold", "copper", "natural gas", "lng", "commodit", "wheat", "silver"]),
    ("Asya", ["china", "chinese", "japan", "boj", "yen", "india", "korea", "hong kong", "taiwan", "nikkei", "yuan", "asia"]),
    ("Avrupa", ["ecb", "euro", "europe", "german", "france", "french", "uk ", "britain", "boe", "bank of england", "italy", "spain", "sterling", "lagarde"]),
    ("ABD", ["fed", "fomc", "powell", "treasury", "treasuries", "wall street", "s&p", "nasdaq", "dow", "u.s.", "us ", "america", "trump", "payrolls", "white house"]),
]


def yabanci_bolge(k):
    bas = " " + kucuk(k["baslik"]) + " "
    for bolge, ipuclari in YABANCI_BOLGE_IPUCU:
        if any(i in bas for i in ipuclari):
            return bolge
    return "Küresel"


def yabanci_puan(k):
    bas, snip = kucuk(k["baslik"]), kucuk(k["snippet"])
    p = sum(2 for d in YABANCI_ANAHTAR_DESEN if d.search(bas)) + sum(1 for d in YABANCI_ANAHTAR_DESEN if d.search(snip))
    p -= 5 * sum(1 for d in YABANCI_EKSI_DESEN if d.search(bas))
    return p + 3 * len(k["diger"])


def yabanci_sec(kumeler):
    """→ (mod, [(kume, baslik_tr, ozet, bolge)]) — en çok yankı bulan yabancı haberler (yapay zekâ: 8–10, yedek: 8)."""
    aday = sorted(kumeler, key=lambda k: (-len(k["diger"]), -yabanci_puan(k)))
    aday = [k for k in aday if yabanci_puan(k) > -3][:120]
    if aday and ai_kullanilabilir():
        try:
            import anthropic
            client = anthropic.Anthropic()
            liste = "\n".join(
                f"[{i}] ({k['kaynak']}" + (f", +{len(k['diger'])} kaynak" if k["diger"] else "") + f") {k['baslik']}"
                + (f" — {k['snippet'][:160]}" if k["snippet"] else "") for i, k in enumerate(aday))
            istek = dict(model=MODEL, max_tokens=5000, system=YABANCI_SISTEM,
                         messages=[{"role": "user", "content": "Haber listesi:\n\n" + liste}],
                         output_config={"effort": "medium", "format": {"type": "json_schema", "schema": YABANCI_SEMA}})
            try:
                r = client.beta.messages.create(betas=["server-side-fallback-2026-06-01"],
                                                fallbacks=[{"model": "claude-opus-4-8"}], **istek)
            except anthropic.BadRequestError:
                r = client.messages.create(**istek)
            if r.stop_reason in ("refusal", "max_tokens"):
                raise RuntimeError(f"yanıt tamamlanmadı (stop_reason={r.stop_reason})")
            v = json.loads(next(b.text for b in r.content if b.type == "text"))
            secim, gorulen = [], set()
            for s in v["secilenler"]:
                i = s["id"]
                if 0 <= i < len(aday) and i not in gorulen:
                    gorulen.add(i)
                    secim.append((aday[i], s["baslik_tr"].strip(), s["ozet"].strip(),
                                  s.get("bolge") if s.get("bolge") in YABANCI_BOLGE else "Küresel"))
            print(f"  Claude yabancı basın ({r.model}): {len(secim)} haber · girdi {r.usage.input_tokens} / çıktı {r.usage.output_tokens} token")
            if secim:
                return "ai", secim[:YABANCI_AZAMI]
        except Exception as e:
            print(f"  ~ yabancı basın seçkisi başarısız ({type(e).__name__}: {str(e)[:70]}) — anahtar kelime moduna düşülüyor")
    return "anahtar", [(k, "", "", yabanci_bolge(k)) for k in sorted(aday, key=lambda k: -yabanci_puan(k))[:YABANCI_YEDEK]]


def yabanci_topla(simdi, esik):
    """Yabancı akışları okur, kümeler, seçer. Dönüş: (liste, sayılar) — hata akışı bozmaz."""
    hepsi, calisan = [], 0
    for ad, url in YABANCI:
        try:
            ogeler = akis_oku(ad, url, simdi)
            if ad == "Reuters":   # Google News başlıkları " - Reuters" ekiyle gelir
                for o in ogeler:
                    o["baslik"] = re.sub(r"\s+[-|–]\s+Reuters(\.com)?$", "", o["baslik"]).strip()
            taze = [o for o in ogeler if o["tarih"] >= esik]
            hepsi += taze
            calisan += 1
            print(f"  ✓ {ad:18s} {len(ogeler):3d} öğe · pencerede {len(taze):3d}  [yabancı]")
        except Exception as e:
            print(f"  ✗ {ad:18s} {type(e).__name__}: {str(e)[:70]}  [yabancı]")
    if not hepsi:
        return [], {"kaynak": calisan, "pencere": 0, "kume": 0}
    hepsi.sort(key=lambda h: h["tarih"])
    kumeler = kumele(hepsi, YABANCI_ONCELIK)
    mod, secim = yabanci_sec(kumeler)
    out = [{"baslik": bt or k["baslik"], "baslik_orj": k["baslik"], "ozet": oz or None, "link": k["link"],
            "kaynak": k["kaynak"], "zaman": k["tarih"].astimezone(TR).strftime("%d.%m %H:%M"), "diger": k["diger"], "bolge": bolge}
           for k, bt, oz, bolge in secim]
    print(f"  yabancı basın: {len(hepsi)} haber → {len(kumeler)} küme → {len(out)} seçildi · mod: {mod}")
    return out, {"kaynak": calisan, "pencere": len(hepsi), "kume": len(kumeler), "mod": mod}


def ai_kullanilabilir():
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
                or (Path.home() / ".config" / "anthropic").exists())


def sec(kumeler, finans_kaynak):
    """→ (mod, gunun_ozeti, [(kume, kategori, onem, ozet)])"""
    puanli = [(k, *puanla(k, finans_kaynak)) for k in kumeler]
    if ai_kullanilabilir():
        import anthropic
        # bariz ilgisizleri gönderme; kalanları Claude değerlendirir (en çok 260 küme)
        aday = [k for k, p, _ in sorted(puanli, key=lambda x: -x[1]) if p > -2][:260]
        try:
            v = ai_sec(aday)
            secim = [(aday[s["id"]], s["kategori"], max(1, min(5, s["onem"])), s["ozet"].strip())
                     for s in v["secilenler"] if 0 <= s["id"] < len(aday)]
            if secim:
                secim = [(k, kat, onem, altin_birimi_temizle(oz)) for k, kat, onem, oz in secim]
                maddeler = [altin_birimi_temizle(m.strip()) for m in v["gunun_ozeti"] if m.strip()]
                return "ai", [m for m in maddeler if m][:OZET_AZAMI], secim
            print("  ~ Claude hiçbir haber seçmedi — anahtar kelime moduna düşülüyor")
        except anthropic.RateLimitError as e:
            print(f"  ~ Claude oran sınırı ({e.message}) — anahtar kelime moduna düşülüyor")
        except anthropic.APIStatusError as e:
            print(f"  ~ Claude API hatası {e.status_code} ({e.message}) — anahtar kelime moduna düşülüyor")
        except anthropic.APIConnectionError as e:
            print(f"  ~ Claude bağlantı hatası ({e}) — anahtar kelime moduna düşülüyor")
        except Exception as e:
            print(f"  ~ Claude seçkisi başarısız ({type(e).__name__}: {e}) — anahtar kelime moduna düşülüyor")
    secim = []
    for k, p, kat in puanli:
        if p >= 3:
            onem = max(1, min(5, 1 + len(k["diger"]) + (p - 3) // 3))
            secim.append((k, kat, onem, ""))
    return "anahtar", [], secim


def veri_bolumu(bulten, durum_dosyasi=None):
    """'Yeni açıklanan veriler': ana sayfa kartlarından (home.json) son bültenden bu yana metni değişen
    modüller — yeni veri açıklanınca site_export kart cümlesini yeniler, imzası (metin özeti) değişir.
    Durum dosyası yalnız bülten koşusunda (--bulten) güncellenir; böylece Pazartesi bülteni Cuma ve hafta
    sonu açıklanan verileri de kapsar, yerel/hafta sonu koşuları listeyi tüketmez. İlk koşuda (durum
    dosyası yokken) liste boş döner, yalnız imzalar kaydedilir. VERI_DISI'ndaki araç kartları (Piyasa Defteri,
    Grafik Atölyesi) listeye girmez; haftalık "Haftaya Bakış" da bu işlevi kullandığı için orada da çıkmaz."""
    try:
        kartlar = json.loads(HOME_JSON.read_text(encoding="utf-8")).get("cards", [])
    except Exception:
        return []
    durum_dosyasi = durum_dosyasi or DURUM_JSON
    try:
        eski = json.loads(durum_dosyasi.read_text(encoding="utf-8")).get("imza", {})
    except Exception:
        eski = None
    yeni, degisen = {}, []
    for k in kartlar:
        link = k.get("link") or ""
        metin = re.sub(r"<[^>]+>", "", k.get("html") or "").strip()
        if not link or link.startswith("gundem") or not metin:
            continue
        if link.split("?")[0].split("#")[0] in VERI_DISI:      # araç kartı: "yeni veri" sayılmaz
            continue
        imza = hashlib.sha1(metin.encode("utf-8")).hexdigest()[:12]
        yeni[link] = imza
        if eski is not None and eski.get(link) != imza:
            degisen.append({"ikon": k.get("icon") or "", "baslik": k.get("title") or "", "ozet": metin, "link": link})
    if bulten or eski is None:
        durum_dosyasi.write_text(json.dumps({"imza": yeni, "guncelleme": dt.datetime.now(TR).strftime("%d.%m.%Y %H:%M")},
                                            ensure_ascii=False, indent=0), encoding="utf-8")
    return degisen


OST_JSON = BASE / "site" / "data" / "ost.json"           # Özel Sektör Tahvilleri paketi (ost/ost_cek.py, her akşam)


def ihrac_spread(k):
    """Sabit faizli / iskontolu ihracın Hazine eğrisine farkı, faizin yanında yayımlanacak biçimde: "Hazine + 2,2 puan"
    (kullanıcı isteği, 29.12.2026: değişken faizlide TLREF + ek getiri nasıl yazılıyorsa bunlarda da spread yazılsın). Yoksa ""."""
    v = k.get("fark")
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return ""
    return f"Hazine {'+' if v >= 0 else '−'} " + f"{abs(v):.1f}".replace(".", ",") + " puan"


def ihrac_kiyasi(k, hepsi):
    """Dünkü ihracın, aynı kurumun bir önceki ihracıyla karşılaştırması (kullanıcı isteği, 29.12.2026) → kısa cümle ya da "".
    İhracın kendi spread'i faizin yanında yazılır (ihrac_spread); burada yalnız önceki ihraç anılır.
    Sabit faizli / iskontolu ihraçta Hazine eğrisine fark (ost/egri.py: aynı vadede basit faiz farkı),
    değişken faizlide aynı göstergeye verilen ek getiri karşılaştırılır. Rakamlar paketten okunur, burada hesap yapılmaz."""
    say = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    tr1 = lambda v: f"{abs(v):.1f}".replace(".", ",")
    tr2 = lambda v: f"{v:.2f}".replace(".", ",")
    gun = lambda x: x.get("bildirim_tarihi") or x.get("baslangic") or ""
    tarih = lambda x: ".".join(reversed(gun(x).split("-")))
    firma = k.get("firma") or k.get("fon_kullanici") or k.get("ihracci") or ""
    once = [x for x in hepsi if (x.get("firma") or x.get("fon_kullanici") or x.get("ihracci") or "") == firma and x.get("isin") != k.get("isin")
            and (gun(x), x.get("bildirim") or 0) < (gun(k), k.get("bildirim") or 0) and (x.get("para") or "TRY") == "TRY"]
    if say(k.get("fark")):
        o = max((x for x in once if say(x.get("fark"))), key=lambda x: (gun(x), x.get("bildirim") or 0), default=None)
        return f"önceki ihracında {ihrac_spread(o)} ({tarih(o)})" if o else ""
    ref = (k.get("referans") or "").strip()
    if ref and say(k.get("ek_getiri")):
        o = max((x for x in once if (x.get("referans") or "").strip() == ref and say(x.get("ek_getiri"))), key=lambda x: (gun(x), x.get("bildirim") or 0), default=None)
        return f"önceki ihracında {ref} + %{tr2(o['ek_getiri'])} ({tarih(o)})" if o else ""
    return ""


def ihrac_bolumu(gun, dosya=None):
    """Dün akşamki KAP taramasında deftere giren özel sektör tahvili / bono / kira sertifikası ihraçları (kullanıcı isteği,
    16.12.2026). Kayıtların 'eklendi' günü dün olanlar; tutara göre büyükten küçüğe. Paket okunamazsa ya da ihraç yoksa None."""
    try:
        P = json.loads((dosya or OST_JSON).read_text(encoding="utf-8"))
        dun = (dt.date.fromisoformat(gun) - dt.timedelta(days=1)).isoformat()
        HEPSI = (P.get("kiymetler") or []) + (P.get("itfa") or [])
        L = [k for k in HEPSI if (k.get("eklendi") or k.get("bildirim_tarihi")) == dun]
    except Exception:
        return None
    if not L:
        return None

    def faiz(k):
        tr = lambda v: f"{v:.2f}".replace(".", ",")
        if k.get("referans") or "değişken" in (k.get("faiz_turu") or "").lower():
            return (k.get("referans") or "Değişken") + (f" + %{tr(k['ek_getiri'])}" if k.get("ek_getiri") is not None else "")
        return ((k.get("faiz_turu") or "").strip() + (f" %{tr(k['oran'])}" if k.get("oran") is not None else "")).strip() or "—"

    L.sort(key=lambda k: -(k.get("tutar") or 0) if k.get("para") == "TRY" else 0)
    tl = [k for k in L if k.get("para") == "TRY"]
    return {"tarih": dun, "adet": len(L), "toplam_tl": sum(k.get("tutar") or 0 for k in tl),
            "satirlar": [{"firma": k.get("firma") or k.get("fon_kullanici") or k.get("ihracci") or "", "tur": k.get("tur") or "", "tutar": k.get("tutar"),
                          "para": k.get("para") or "TRY", "vade": k.get("vade"), "gun": k.get("gun"),
                          "faiz": faiz(k) + (" · " + ihrac_spread(k) if ihrac_spread(k) else ""), "spread": ihrac_spread(k),
                          "kiyas": ihrac_kiyasi(k, HEPSI), "bildirim": k.get("bildirim")} for k in L]}


def odenmeyen_bolumu(gun, dosya=None):
    """Dün akşamki KAP taramasında deftere giren 'kupon / anapara ödenemedi' ve 'yeniden yapılandırma' bildirimleri (kullanıcı isteği,
    17.12.2026). Kıymet başına bir satır; ödenmeyen tutara göre büyükten küçüğe. Paket okunamazsa ya da bildirim yoksa None."""
    try:
        P = json.loads((dosya or OST_JSON).read_text(encoding="utf-8"))
        dun = (dt.date.fromisoformat(gun) - dt.timedelta(days=1)).isoformat()
        L = []
        for k in P.get("sorun") or []:
            ol = [o for o in k.get("olaylar") or [] if (o.get("eklendi") or o.get("tarih")) == dun
                  and (re.search(r"ödeneme|ödenmeme|yapılandırma", o.get("konu") or "", re.I) or o.get("kalemler"))]
            if not ol:
                continue
            o = ol[-1]
            yap = "yapılandırma" in (o.get("konu") or "").lower()
            kal = o.get("kalemler") or []
            L.append({"firma": k.get("firma") or k.get("ihracci") or "", "isin": k.get("isin"), "tur": k.get("tur") or "", "nominal": k.get("nominal"),
                      "ne": "Yeniden yapılandırma" if yap else (", ".join(dict.fromkeys(r["ne"] for r in kal)) or (o.get("konu") or "Ödeme yapılamadı")),
                      "tutar": None if yap else (sum(r.get("tutar") or 0 for r in kal) or None), "tahmini": any(r.get("tahmini") for r in kal),
                      "para": k.get("para") or "TRY", "bildirim": o.get("bildirim")})
    except Exception:
        return None
    if not L:
        return None
    L.sort(key=lambda r: -(r["tutar"] or 0))
    return {"tarih": dun, "adet": len(L), "toplam_tl": sum(r["tutar"] or 0 for r in L if r["para"] == "TRY"), "satirlar": L}


REZERV_JSON = BASE / "site" / "data" / "rezerv.json"     # TCMB rezervleri paketi (site_export.build_rezerv)
DTH_JSON = BASE / "site" / "data" / "dth.json"           # YP mevduat paketi (site_export.build_dth)
AY_AD = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def rezerv_takip_bolumu(gun, rezerv=None, dth=None):
    """'TCMB Rezerv ve Döviz Takibi' (kullanıcı isteği, 23.12.2026): her sabah sitedeki son rezerv verisinden kısa tablo — brüt rezerv,
    swap hariç net rezerv (piyasa tanımı), net döviz alım/satım TAHMİNİ (son 5 iş günü · ay içi · yılbaşından beri) ve haftalık YP
    mevduat stoku. Rakamlar sitedeki paketlerden okunur (yeniden hesap yok); milyar USD. Rezerv verisi 7 günden eskiyse ya da
    paket okunamazsa None (bölüm bültene girmez). Tahmin bloğu ya da mevduat bloğu yoksa yalnız o satırlar düşer."""
    try:
        R = json.loads((rezerv or REZERV_JSON).read_text(encoding="utf-8"))
        S = R["seri"]
        son = dt.date.fromisoformat(S["tarih"][-1])
        if not 0 <= (dt.date.fromisoformat(gun) - son).days <= 7:
            return None

        def cift(k):
            v = [x for x in zip(S["tarih"], S.get(k) or []) if x[1] is not None]
            if len(v) < 2 or v[-1][0] != S["tarih"][-1]:
                return None
            return round(v[-1][1] / 1000, 1), round((v[-1][1] - v[-2][1]) / 1000, 1)

        tr = lambda d: d.strftime("%d.%m.%Y")
        from decimal import Decimal, ROUND_HALF_UP
        y1 = lambda v: float(Decimal(str(v)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))      # sitedeki gösterimle aynı yuvarlama (−36,55 → −36,6)
        satirlar = []
        for k, ad in (("brut", "Brüt rezerv (altın dahil)"), ("swap_haric_nur", "Swap hariç net rezerv")):
            c = cift(k)
            if c:
                satirlar.append({"ad": ad, "deger": c[0], "degisim": c[1]})
        if not satirlar:
            return None
        B = {"tarih": tr(son), "satirlar": satirlar, "alim": None, "dth": None}
        A = R.get("alim")
        if A and A.get("son_gun") == tr(son) and A.get("son5"):
            B["alim"] = {"son5": y1(A["son5"]["alim"]), "son5_ilk": A["son5"]["ilk_gun"], "ay": y1(A["alim"][-1]),
                         "ay_ad": AY_AD[int(A["ay"][-1][5:7]) - 1], "yil": y1(A["yil"]["alim"]), "yil_ad": A["yil"]["yil"]}
    except Exception:
        return None
    try:
        K = json.loads((dth or DTH_JSON).read_text(encoding="utf-8")).get("stok")
        ks = dt.date.fromisoformat(K["tarih"][-1])
        if 0 <= (dt.date.fromisoformat(gun) - ks).days <= 21:
            B["dth"] = {"tarih": ks.strftime("%d.%m.%Y"), "stok": round(K["stok"][-1], 1), "d_stok": round(K["stok"][-1] - K["stok"][-2], 1),
                        "temel": round(K["temel"][-1], 1), "ytd_temel": round(K["son"]["ytd"]["temel"], 1)}
    except Exception:
        pass
    return B


def takvim_bolumu(simdi):
    """Bugünün olayları + haftanın kalanındaki önemli (önem ≥ 2) olaylar (Pazar'a kadar)."""
    try:
        ol = json.loads(TAKVIM_JSON.read_text(encoding="utf-8"))["olaylar"]
    except Exception:
        return None
    bugun = simdi.date()
    hafta_son = bugun + dt.timedelta(days=6 - bugun.weekday())
    return {"bugun": [o for o in ol if o["tarih"] == bugun.isoformat()],
            "hafta": [o for o in ol if bugun.isoformat() < o["tarih"] <= hafta_son.isoformat() and o["onem"] >= 2]}


def piyasa_bolumu(bugun=None):
    """Günün rakamları — yalnız BUGÜN çekilmiş dosya kabul edilir.
    piyasa_fetch.py düşerse depodaki dosya dünün rakamlarıyla kalır; eskiden o tablo bugünün bültenine "Günün Rakamları"
    diye girerdi (tabloda tarih yazmadığı için fark edilmezdi). Bayat dosyada tablo hiç konmaz (05.12.2026)."""
    try:
        d = json.loads(PIYASA_JSON.read_text(encoding="utf-8"))
    except Exception:
        return None
    bugun = bugun or dt.datetime.now(TR).date()
    if str(d.get("updated", ""))[:10] != bugun.strftime("%d.%m.%Y"):
        print(f"  ~ günün rakamları bugün çekilememiş (eldeki dosya {str(d.get('updated', '?'))[:16]} tarihli) — tablo bu sayıya konmadı")
        return None
    return d


# ── Makro görünüm tablosu (29.12.2026, kullanıcı isteği) ────────────────────────────────────────────────────────────────
# Günün Rakamları'nın altında: başlıca makro göstergelerde son veri, bir önceki veri, bir ay önce, geçen yıl sonu ve
# bir yıl önce yan yana. Rakamlar sitedeki veri paketlerinden KODLA okunur (yapay zekâ rakam yazmaz); seri tanımları
# Grafik Atölyesi kataloğundan (atolye.json) gelir, katalogda olmayanlar burada açık yolla yazılır.
# Okunamayan gösterge satır olarak hiç konmaz; karşılaştırma noktası yoksa hücre boş (None) kalır — uydurma yok.
ATOLYE_JSON = BASE / "site" / "data" / "atolye.json"
VERI_DIR = BASE / "site" / "data"
MAKRO_SATIR = [      # (grup, görünen ad, atölye kimliği | None, açık tanım | None)
    ("Enflasyon ve büyüme", "TÜFE, yıllık", "tufe_yillik", None),
    ("Enflasyon ve büyüme", "TÜFE, aylık", "tufe_aylik", None),
    ("Enflasyon ve büyüme", "Çekirdek enflasyon (C), yıllık", "cekirdek_c_yillik", None),
    ("Enflasyon ve büyüme", "Yİ-ÜFE, yıllık", "yiufe_yillik", None),
    ("Enflasyon ve büyüme", "Enflasyon beklentisi, 12 ay sonrası", "bek_piyasa", None),
    ("Enflasyon ve büyüme", "GSYH, yıllık", "gsyh_buyume", None),
    ("Enflasyon ve büyüme", "Sanayi üretimi, yıllık", None,
     {"dosya": "reel.json", "t": "aylik.tarih", "d": "aylik.sanayi_yillik", "ondalik": 1, "birim": "%", "frekans": "aylık"}),
    ("Enflasyon ve büyüme", "Perakende satış hacmi, yıllık", None,
     {"dosya": "reel.json", "t": "aylik.tarih", "d": "aylik.perakende_yillik", "ondalik": 1, "birim": "%", "frekans": "aylık"}),
    ("Enflasyon ve büyüme", "İşsizlik oranı", None,
     {"dosya": "reel.json", "t": "aylik.tarih", "d": "aylik.issizlik", "ondalik": 1, "birim": "%", "frekans": "aylık"}),
    ("Faizler ve kredi", "Politika faizi", "politika", None),
    ("Faizler ve kredi", "TCMB fonlama maliyeti", "aofm", None),
    ("Faizler ve kredi", "TL mevduat faizi", "mevduat_faizi", None),
    ("Faizler ve kredi", "TL ticari kredi faizi", "kredi_faizi_ticari", None),
    ("Faizler ve kredi", "İhtiyaç kredisi faizi", "kredi_faizi_ihtiyac", None),
    ("Faizler ve kredi", "Kredi büyümesi (13 hafta, yıllıklandırılmış)", "kredi_buyume", None),
    ("Rezerv ve dış denge", "TCMB brüt rezerv", "rezerv_brut", None),
    ("Rezerv ve dış denge", "Swap hariç net rezerv", "rezerv_swap_haric_piyasa", None),
    ("Rezerv ve dış denge", "Cari denge, 12 aylık", "cari_12ay", None),
    ("Rezerv ve dış denge", "İhracat, 12 aylık", "ihracat_12ay", None),
    ("Rezerv ve dış denge", "İthalat, 12 aylık", "ithalat_12ay", None),
    ("Rezerv ve dış denge", "Dış ticaret dengesi, 12 aylık", "dis_ticaret_dengesi_12ay", None),
    ("Rezerv ve dış denge", "Turizm geliri, 12 aylık", "turizm_12ay", None),
    ("Rezerv ve dış denge", "Kısa vadeli dış borç", None,
     {"dosya": "cari.json", "t": "kvdb.tarih", "d": "kvdb.toplam", "ondalik": 1, "birim": "milyar USD", "frekans": "aylık"}),
    ("Rezerv ve dış denge", "Brüt dış borç", "dis_borc_brut", None),
]


def _abd(ad, bolum, alan, ondalik, birim, frekans, grup):
    t = {"aylik": "tarih", "ceyrek": "donem", "gunluk": "tarih"}[bolum]
    return (grup, ad, None, {"dosya": "makro.json", "t": f"abd.{bolum}.{t}", "d": f"abd.{bolum}.{alan}", "ondalik": ondalik, "birim": birim, "frekans": frekans})


MAKRO_ABD = [      # ABD tablosu (29.12.2026): seriler makro.json'da (makro/makro_fetch.py — FRED)
    _abd("TÜFE, yıllık", "aylik", "tufe_yillik", 1, "%", "aylık", "Enflasyon"),
    _abd("Çekirdek TÜFE, yıllık", "aylik", "cekirdek_yillik", 1, "%", "aylık", "Enflasyon"),
    _abd("PCE, yıllık", "aylik", "pce_yillik", 1, "%", "aylık", "Enflasyon"),
    _abd("Çekirdek PCE, yıllık", "aylik", "cekirdek_pce_yillik", 1, "%", "aylık", "Enflasyon"),
    _abd("GSYH, çeyreklik (yıllıklandırılmış)", "ceyrek", "gsyh_ceyreklik", 1, "%", "çeyreklik", "Büyüme ve istihdam"),
    _abd("GSYH, yıllık", "ceyrek", "gsyh_yillik", 1, "%", "çeyreklik", "Büyüme ve istihdam"),
    _abd("İşsizlik oranı", "aylik", "issizlik", 1, "%", "aylık", "Büyüme ve istihdam"),
    _abd("Tarım dışı istihdam, aylık değişim", "aylik", "istihdam_degisim", 0, "bin kişi", "aylık", "Büyüme ve istihdam"),
    _abd("Perakende satışlar, yıllık", "aylik", "perakende_yillik", 1, "%", "aylık", "Büyüme ve istihdam"),
    _abd("Fed faizi, üst bant", "gunluk", "fed_ust", 2, "%", "günlük", "Para politikası"),
]
MAKRO_ABD_EN_AZ = 6
MAKRO_EN_AZ = 8                      # bundan az gösterge okunabildiyse tablo hiç konmaz
_AY_KISA = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]


def _yol(o, yol):
    for p in yol.split("."):
        o = o[p]
    return o


def _ay_geri(g, n):
    """g tarihinden n ay öncesi (gün ay sonunu aşarsa ay sonuna çekilir)."""
    y, m = divmod(g.year * 12 + g.month - 1 - n, 12)
    m += 1
    son = ((dt.date(y + (m == 12), m % 12 + 1, 1)) - dt.timedelta(days=1)).day
    return dt.date(y, m, min(g.day, son))


def _makro_tarih(g):
    g = str(g)
    m = re.fullmatch(r"(\d{4})-[ÇQ]([1-4])", g)           # çeyrek: 2026-Ç3 → çeyreğin son ayı
    return dt.date(int(m.group(1)), int(m.group(2)) * 3, 1) if m else dt.date.fromisoformat(g[:10])


def makro_satir(seri, frekans):
    """seri: [(tarih, değer)] boşlar ayıklanmış, artan. → son / önceki / bir ay önce / geçen yıl sonu / bir yıl önce.
    Günlük ve haftalık serilerde hedef güne en yakın ÖNCEKİ gözlem alınır (en çok 10 gün geriden); aylıkta tam o ay,
    çeyreklikte tam o çeyrek aranır — tutmayan hücre boş kalır."""
    (g0, v0) = seri[-1]
    sik = frekans in ("günlük", "haftalık")

    def bul(hedef):
        if sik:
            a = [(g, v) for g, v in seri if g <= hedef]
            return a[-1] if a and (hedef - a[-1][0]).days <= 10 else None
        return next(((g, v) for g, v in seri if (g.year, g.month) == (hedef.year, hedef.month)), None)

    onceki = seri[-2] if len(seri) > 1 else None
    ay = None if frekans == "çeyreklik" else bul(_ay_geri(g0, 1))
    yil = bul(_ay_geri(g0, 12))
    yilsonu = bul(dt.date(g0.year - 1, 12, 31))
    if not sik and g0.month == 12:                # aralık verisi geldiyse "geçen yıl sonu" bir önceki aralıktır (= bir yıl önce)
        yilsonu = yil
    return g0, v0, onceki, ay, yilsonu, yil


def makro_donem(g, frekans):
    if frekans == "aylık":
        return f"{_AY_KISA[g.month - 1]} {g.year}"
    if frekans == "çeyreklik":
        return f"{g.year} Ç{(g.month - 1) // 3 + 1}"
    return g.strftime("%d.%m.%Y")


def makro_bolumu(simdi=None, veri_dir=None, katalog=None, liste=None, en_az=None):
    """→ {"yilsonu": "2025 sonu", "satirlar": [{grup, ad, birim, ondalik, donem, son, onceki, ay, yilsonu, yil}]} | None
    liste verilmezse Türkiye tablosu (MAKRO_SATIR); ABD tablosu için liste=MAKRO_ABD, en_az=MAKRO_ABD_EN_AZ."""
    veri_dir = Path(veri_dir or VERI_DIR)
    try:
        kat = {s["id"]: s for s in json.loads(Path(katalog or ATOLYE_JSON).read_text(encoding="utf-8"))["seriler"]}
    except Exception:
        kat = {}
    simdi = simdi or dt.datetime.now(TR)
    dosyalar, out = {}, []
    for grup, ad, kimlik, tanim in (MAKRO_SATIR if liste is None else liste):
        t = tanim or kat.get(kimlik)
        if not t:
            continue
        try:
            if t["dosya"] not in dosyalar:
                dosyalar[t["dosya"]] = json.loads((veri_dir / t["dosya"]).read_text(encoding="utf-8"))
            D = dosyalar[t["dosya"]]
            c = t.get("carpan", 1) or 1
            seri = [(_makro_tarih(g), float(v) * c) for g, v in zip(_yol(D, t["t"]), _yol(D, t["d"]))
                    if g and isinstance(v, (int, float)) and v == v]
            seri.sort()
            if not seri or (simdi.date() - seri[-1][0]).days > (320 if t["frekans"] == "çeyreklik" else 200):      # bayat seri (ör. kaynağı kopmuş) tabloya girmez
                continue
            g0, v0, onceki, ay, yilsonu, yil = makro_satir(seri, t["frekans"])
            ond = t.get("ondalik", 1)
            y = lambda x: None if x is None else round(x[1], ond)
            out.append({"grup": grup, "ad": ad, "birim": t.get("birim", ""), "ondalik": ond, "frekans": t["frekans"],
                        "donem": makro_donem(g0, t["frekans"]), "tarih": g0.isoformat(), "son": round(v0, ond),
                        "onceki": y(onceki), "ay": y(ay), "yilsonu": y(yilsonu), "yil": y(yil)})
        except Exception as e:
            print(f"  ~ makro tablo: {ad} okunamadı ({type(e).__name__})")
    if len(out) < (MAKRO_EN_AZ if en_az is None else en_az):
        return None
    return {"yilsonu": f"{max(dt.date.fromisoformat(s['tarih']).year for s in out) - 1} sonu", "satirlar": out}


# ── Altın birimi (29.12.2026, kullanıcı uyarısı) ────────────────────────────────────────────────────────────────────────
# Masada altın yalnız gram (TL) ve ons (dolar) olarak konuşulur; "kilogram altın" kullanılan bir birim değildir.
# İstem kuralına ek olarak kodla da denetlenir: kilogramdan söz eden yan cümle metinden çıkarılır.
_KILO = re.compile(r"(?i)\b(kilogram|kilo|kg)\b")


def altin_birimi_temizle(metin):
    if not metin or not _KILO.search(metin) or "altın" not in metin.lower():
        return metin
    parcalar = re.split(r"(?<=[,;])\s+", metin.strip())
    kalan = [p for p in parcalar if not (_KILO.search(p) and ("altın" in p.lower() or len(parcalar) > 1))]
    if not kalan:
        return ""
    yeni = " ".join(kalan).rstrip(",; ")
    return yeni if yeni.endswith((".", "!", "?")) else yeni + "."


# ── Dünya piyasaları paragrafı (07.12.2026) ─────────────────────────────────────────────────────────────────────────────
# "Yurt Dışı Gündemi" bölümünün başındaki kısa paragraf. Rakamlar TradingView'dan (borsa endeksleri) ve günün rakamları
# tablosundan (ABD 10 yıllık, dolar endeksi, Brent, altın) gelir; cümleler KODLA kurulur, yapay zekâ rakam yazmaz.
# Alınamayan ya da bayat (son barı DUNYA_ESKI_GUN günden eski) endeks cümleye girmez; hiçbiri yoksa paragraf hiç konmaz.
DUNYA = [   # (grup, ad, TradingView sembolü)
    ("ABD", "S&P 500", "SP:SPX"), ("ABD", "Nasdaq", "NASDAQ:IXIC"), ("ABD", "Dow Jones", "DJ:DJI"),
    ("Avrupa", "DAX", "XETR:DAX"), ("Avrupa", "STOXX 600", "TVC:SXXP"),
    ("Asya", "Nikkei 225", "TVC:NI225"), ("Asya", "Şanghay", "SSE:000001"), ("Asya", "Hang Seng", "TVC:HSI"),
]
DUNYA_ESKI_GUN = 5
DUNYA_YATAY = 0.05            # yüzde; bunun altındaki değişim "yatay"


def tr_sayi(v, ondalik):
    s = f"{abs(v):,.{ondalik}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return ("−" if v < 0 else "") + s


def dunya_cek(simdi):
    r = requests.post("https://scanner.tradingview.com/global/scan", headers={"User-Agent": UA["User-Agent"], "Content-Type": "application/json"},
                      json={"symbols": {"tickers": [s for _, _, s in DUNYA]}, "columns": ["close", "change", "time", "Perf.W"]}, timeout=30)
    r.raise_for_status()
    veri = {x["s"]: x["d"] for x in r.json().get("data", [])}
    out = []
    for grup, ad, sembol in DUNYA:
        d = veri.get(sembol)
        if not d or d[0] is None or d[1] is None or not d[2]:
            continue
        bar = dt.datetime.fromtimestamp(d[2], TR)
        if (simdi.date() - bar.date()).days > DUNYA_ESKI_GUN or bar.date() > simdi.date():
            continue
        out.append({"grup": grup, "ad": ad, "deger": round(float(d[0]), 2), "degisim_pct": round(float(d[1]), 2), "gun": bar.date().isoformat(),
                    "hafta_pct": None if len(d) < 4 or d[3] is None else round(float(d[3]), 2)})
    return out


def dunya_metin(satirlar, piyasa, simdi, haftalik=False):
    """Endeks satırları + günün rakamları → cümle listesi. Hiç veri yoksa boş liste.
    haftalik: Pazar bülteni — günlük değil HAFTALIK değişim yazılır (haftalık değişimi olmayan endeks cümleye girmez)."""
    alan = "hafta_pct" if haftalik else "degisim_pct"
    satirlar = [s for s in satirlar if s.get(alan) is not None]

    def parca(s):
        p = s[alan]
        if abs(p) < DUNYA_YATAY:
            return f"{s['ad']} yatay ({tr_sayi(s['deger'], 0)})"
        return f"{s['ad']} %{tr_sayi(abs(p), 2)} {'yükselişle' if p > 0 else 'düşüşle'} {tr_sayi(s['deger'], 0)}"

    def yon(liste):
        yukari = sum(1 for s in liste if s[alan] >= DUNYA_YATAY)
        asagi = sum(1 for s in liste if s[alan] <= -DUNYA_YATAY)
        if haftalik:
            return "haftayı " + ("karışık" if yukari and asagi else "yükselişle" if yukari else "düşüşle" if asagi else "yatay") + " kapattı"
        if yukari and asagi:
            return "karışık seyretti"
        return "yükseldi" if yukari else "geriledi" if asagi else "yatay seyretti"

    def zaman(liste):          # hepsi aynı gündeyse: bugün → "bu sabah", dün → "dün", daha eski → tarih
        gunler = {s["gun"] for s in liste}
        if len(gunler) != 1:
            return "son işlem gününde"
        g = dt.date.fromisoformat(gunler.pop())
        fark = (simdi.date() - g).days
        return "bu sabah" if fark == 0 else "dün" if fark == 1 else f"son işlem gününde ({g.strftime('%d.%m')})"

    cumleler = []
    for grup, ozne in (("ABD", "ABD borsaları"), ("Avrupa", "Avrupa borsaları"), ("Asya", "Asya borsaları")):
        liste = [s for s in satirlar if s["grup"] == grup]
        if liste:
            cumleler.append((f"{ozne} {yon(liste)}: " if haftalik else f"{ozne} {zaman(liste)} {yon(liste)}: ") + ", ".join(parca(s) for s in liste) + ".")
    pz = {r.get("ad"): r for r in ((piyasa or {}).get("satirlar") or []) if r.get("deger") is not None}
    ek = []
    if "ABD 10 yıllık tahvil" in pz:
        r = pz["ABD 10 yıllık tahvil"]
        d = r.get("hafta_puan") if haftalik else r.get("degisim")
        on = "haftalık " if haftalik else ""
        ek.append(f"ABD 10 yıllık tahvil faizi %{tr_sayi(r['deger'], 2)}" + (f" ({on}{'+' if d > 0 else ''}{tr_sayi(d, 2)} puan)" if d else ""))
    for ad, etiket, ond, birim in (("Dolar endeksi (DXY)", "dolar endeksi", 2, ""), ("Brent petrol", "Brent petrol", 2, " dolar"), ("Altın", "ons altın", 0, " dolar")):
        if ad in pz:
            r = pz[ad]
            p = r.get("hafta_pct") if haftalik else r.get("degisim_pct")
            on = "haftalık " if haftalik else ""
            ek.append(f"{etiket} {tr_sayi(r['deger'], ond)}{birim}" + (f" ({on}{'+' if p > 0 else '−'}%{tr_sayi(abs(p), 2)})" if p else ""))
    if ek:
        c = "; ".join(ek) + "."
        cumleler.append(c[0].upper() + c[1:])
    return cumleler


def dunya_bolumu(piyasa, simdi, haftalik=False):
    """→ {"cumleler": [...], "satirlar": [...]} ya da None. Hata bülteni bozmaz."""
    try:
        satirlar = dunya_cek(simdi)
    except Exception as e:
        print(f"  ~ dünya borsaları alınamadı ({type(e).__name__}: {str(e)[:70]})")
        satirlar = []
    if not satirlar:               # endeks yoksa paragraf konmaz (yalnız tablodaki rakamları yinelemek anlamsız)
        return None
    cumleler = dunya_metin(satirlar, piyasa, simdi, haftalik)
    if haftalik and not any(s.get("hafta_pct") is not None for s in satirlar):
        return None
    return {"cumleler": cumleler, "satirlar": satirlar} if cumleler else None


def yaz(gun, simdi, saat, mod, ozet, secim, sayilar, ek=None):
    kats = []
    for kod in KATEGORI_SIRA:
        hs = sorted((s for s in secim if s[1] == kod), key=lambda s: (-s[2], -s[0]["tarih"].timestamp()))
        if hs:
            kats.append({"kod": kod, "ad": KATEGORILER[kod][0], "haberler": [
                {"baslik": k["baslik"], "link": k["link"], "kaynak": k["kaynak"],
                 "zaman": k["tarih"].astimezone(TR).strftime("%d.%m %H:%M"),
                 "ozet": oz or None, "onem": onem, "diger": k["diger"]} for k, _, onem, oz in hs]})
    one_cikan = [{"baslik": k["baslik"], "link": k["link"], "kaynak": k["kaynak"]}
                 for k, _, _, _ in sorted(secim, key=lambda s: (-s[2], -len(s[0]["diger"]),
                                                                -s[0]["tarih"].timestamp()))[:5]]
    if not ozet:
        ozet = [o["baslik"] for o in one_cikan]
    gun_tr = simdi.strftime("%d.%m.%Y")
    ozet_html = (f"<b>{gun_tr}</b> finans gündemi — son {saat} saatte {sayilar['kaynak']} kaynaktan "
                 f"{sayilar['secilen']} haber: " + " · ".join(ozet))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{gun}.json").write_text(json.dumps({
        "tarih": gun, "updated": simdi.strftime("%d.%m.%Y %H:%M"), "pencere_saat": saat, "mod": mod,
        "ozet": ozet, "ozet_html": ozet_html, "kategoriler": kats, "sayilar": sayilar, **(ek or {}),
    }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    gunler = sorted((p.stem for p in OUT_DIR.glob("20??-??-??.json")), reverse=True)
    for eski in gunler[ARSIV_GUN:]:
        (OUT_DIR / f"{eski}.json").unlink()
    try:  # haftalık bülten listesi (hafta_ozeti.py yazar) korunur
        haftalik = json.loads((OUT_DIR / "index.json").read_text(encoding="utf-8")).get("haftalik", [])
    except Exception:
        haftalik = []
    (OUT_DIR / "index.json").write_text(json.dumps({
        "son": gunler[0], "gunler": gunler[:ARSIV_GUN], "updated": simdi.strftime("%d.%m.%Y %H:%M"),
        "mod": mod, "ozet": ozet, "ozet_html": ozet_html, "one_cikan": one_cikan, "sayilar": sayilar,
        "haftalik": haftalik,
    }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # Arama motorları JS beklemeden taze içerik görsün: özeti sayfaya düz metin olarak göm
    if GUNDEM_HTML.exists():
        s = GUNDEM_HTML.read_text(encoding="utf-8")
        duz = html.escape(re.sub(r"<[^>]+>", "", ozet_html), quote=False)
        yeni, n = re.subn(r'(<div class="info-box" id="ozet">).*?(</div>)',
                          lambda m: m.group(1) + "📰 " + duz + m.group(2), s, count=1, flags=re.S)
        if n == 1 and yeni != s:
            GUNDEM_HTML.write_text(yeni, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--saat", type=int, default=24, help="geriye dönük pencere (saat)")
    ap.add_argument("--zorla", action="store_true", help="bugünün yapay zekâ seçkisini anahtar moduyla ez")
    ap.add_argument("--bulten", action="store_true",
                    help="bülten koşusu: 'yeni açıklanan veriler' durum dosyasını bu koşuda ilerlet")
    a = ap.parse_args()

    simdi = dt.datetime.now(TR)
    gun = simdi.strftime("%Y-%m-%d")
    esik = simdi - dt.timedelta(hours=a.saat)
    print(f"Gündem toplanıyor — son {a.saat} saat ({esik.strftime('%d.%m %H:%M')} → {simdi.strftime('%d.%m %H:%M')})")

    hepsi, calisan = [], 0
    for ad, url, _ in KAYNAKLAR:
        try:
            ogeler = akis_oku(ad, url, simdi)
            taze = [o for o in ogeler if o["tarih"] >= esik]
            hepsi += taze
            calisan += 1
            print(f"  ✓ {ad:18s} {len(ogeler):3d} öğe · pencerede {len(taze):3d}")
        except Exception as e:
            print(f"  ✗ {ad:18s} {type(e).__name__}: {str(e)[:70]}")
    if not hepsi:
        print("HATA: hiçbir kaynaktan pencere içinde haber gelmedi", file=sys.stderr)
        sys.exit(1)

    hepsi.sort(key=lambda h: h["tarih"])
    kumeler = kumele(hepsi)
    finans_kaynak = {ad: f for ad, _, f in KAYNAKLAR}
    mod, ozet, secim = sec(kumeler, finans_kaynak)

    hedef = OUT_DIR / f"{gun}.json"
    if mod == "anahtar" and hedef.exists() and not a.zorla:
        try:
            if json.loads(hedef.read_text(encoding="utf-8")).get("mod") == "ai":
                print("Bugünün yapay zekâ seçkisi zaten var — anahtar kelime moduyla ezilmedi (--zorla ile ezilir).")
                return
        except Exception:
            pass

    sayilar = {"kaynak": calisan, "pencere": len(hepsi), "kume": len(kumeler), "secilen": len(secim)}
    veriler = veri_bolumu(a.bulten)
    print(f"  yeni açıklanan veri: {len(veriler)} modül" + (" (durum ilerletildi)" if a.bulten else ""))
    takvim, piyasa = takvim_bolumu(simdi), piyasa_bolumu()
    try:
        yabanci, yabanci_sayilar = yabanci_topla(simdi, esik)
    except Exception as e:
        print(f"  ~ yabancı basın bölümü atlandı ({type(e).__name__}: {e})")
        yabanci, yabanci_sayilar = [], None
    print(f"  takvim: {'yok' if takvim is None else str(len(takvim['bugun'])) + ' olay bugün'} · "
          f"piyasa: {'yok' if piyasa is None else str(len(piyasa['satirlar'])) + ' satır'}")
    dunya = dunya_bolumu(piyasa, simdi)
    print(f"  dünya piyasaları: {'yok' if dunya is None else str(len(dunya['satirlar'])) + ' endeks'}")
    ihraclar = ihrac_bolumu(gun)
    print(f"  dünkü özel sektör ihraçları: {'yok' if ihraclar is None else ihraclar['adet']}")
    odenmeyenler = odenmeyen_bolumu(gun)
    print(f"  dünkü ödenmeme bildirimleri: {'yok' if odenmeyenler is None else odenmeyenler['adet']}")
    rezerv_takip = rezerv_takip_bolumu(gun)
    print(f"  rezerv ve döviz takibi: {'yok' if rezerv_takip is None else rezerv_takip['tarih']}")
    makro = makro_bolumu(simdi)
    makro_abd = makro_bolumu(simdi, liste=MAKRO_ABD, en_az=MAKRO_ABD_EN_AZ)
    print(f"  makro görünüm tablosu: {'yok' if makro is None else str(len(makro['satirlar'])) + ' gösterge'} · "
          f"ABD: {'yok' if makro_abd is None else str(len(makro_abd['satirlar'])) + ' gösterge'}")
    yaz(gun, simdi, a.saat, mod, ozet, secim, sayilar, ek={"veriler": veriler, "takvim": takvim, "piyasa": piyasa, "makro": makro, "makro_abd": makro_abd, "ihraclar": ihraclar, "odenmeyenler": odenmeyenler, "rezerv_takip": rezerv_takip,
                                                         "yabanci": yabanci, "yabanci_sayilar": yabanci_sayilar, "dunya": dunya})
    print(f"  {len(hepsi)} haber → {len(kumeler)} küme → {len(secim)} seçildi · mod: {mod}")
    print(f"Kaydedildi: site/data/haber/{gun}.json + index.json")
    print("BAŞARILI")


if __name__ == "__main__":
    main()
