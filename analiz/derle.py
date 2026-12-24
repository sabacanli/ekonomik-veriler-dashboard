#!/usr/bin/env python3
"""Analiz yazıları — doğrula ve derle  (analiz/yazilar/*.json → site/data/analiz/<id>.json + site/data/analiz.json)

Kural (kullanıcı, 02.12.2026): "rakamları kontrol etmeden gönderme". Bu yüzden yazının METNİNDE elle yazılmış rakam
bulunamaz. Yazar her rakamı bir "olgu" olarak tanımlar, metinde {olgu_adı} diye anar; rakamı metne BU BETİK, veriden
okuyup koyar. Betik ayrıca yazarın o rakam için yazdığı değeri ("beklenen") veriyle karşılaştırır: yazar veriyi yanlış
okuduysa yazı yayımlanmaz. Tek bir hata bile çıktı üretmeyi durdurur.

Olgu türleri
  {"seri": "<Grafik Atölyesi seri kimliği>", "tarih": "YYYY-AA-GG"}     o tarihteki değer (tam eşleşme)
  {"seri": "...", "son": true}                                         son gözlem      ("onceki": n → n gözlem geriden)
  {"seri": "...", "en": "yuksek"|"dusuk", "bas": "YYYY-AA-GG"}         dönemin en yüksek / en düşük değeri (tarihiyle)
  {"dosya": "carry.json", "yol": "son.manset"}                         veri dosyasında doğrudan yol (negatif indis olur)
  {"dosya": "...", "dizi": "ay.tl", "tarih_dizisi": "ay.ay", "tarih": "2026-08-01"}     koşut dizilerde o tarihteki değer
  {"hesap": "a + b"}                                                   başka olgulardan türetilir (+ - * / ve parantez)
  {"sabit": "<analiz/sabitler.json anahtarı>"}                         elle doğrulanmış sabit (ör. yasal oran)
  {"dis": {"url": "...", "alinti": "..."}, "deger": 65.3}              dış kaynak: sayfa indirilir, alıntı ve rakam aranır
Her olguda: "beklenen" (zorunlu; yazarın gördüğü değer), "ondalik" (varsayılan 1).

Metinde yer tutucular: {ad} sayı · {ad:+} işaretli · {ad:mutlak} işaretsiz · {ad:tarih} olgunun tarihi ("20 Kasım 2026") ·
{ad:ay} ("Kasım 2026") · {ad:yon} işaretine göre "arttı" / "azaldı" / "değişmedi" · {ad:yon2} "yükseldi" / "geriledi" / "değişmedi".
Yer tutucu dışındaki rakamlar yalnız tarih ve belge adı kalıplarında serbesttir.

Kullanım:  python analiz/derle.py analiz/yazilar/<dosya>.json [--yaz] [--dis-atla]
           --yaz       doğrulama geçerse site/data/analiz/ altına yazar ve dizini günceller
           --dis-atla  dış kaynak denetimini atlar (yalnız yerel deneme; --yaz ile birlikte kullanılamaz)
           python analiz/derle.py --geri-cek <yazı kimliği> [--neden "…"]
           yayımlanmış bir yazıyı siteden kaldırır (çıktı, e-posta görselleri, kaynak); dizini yeniler, durum.json'a not düşer.
           Gönderilmiş e-postayı geri alamaz. Sonrasında değişiklik commit'lenip gönderilmelidir (site yayını kendiliğinden başlar).
           python analiz/derle.py --yeniden <yazı kimliği>
           kaynağı (analiz/yazilar/<kimlik>.json) elle düzeltilen yayımlanmış yazıyı yeniden denetleyip derler; yayın alanları
           (yayın saati, deneme, duyuru, durduruldu) korunur.
"""
import ast
import datetime as dt
import html
import json
import re
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

DIZIN = Path(__file__).resolve().parent
KOK = DIZIN.parent
DATA = KOK / "site" / "data"
CIKTI = DATA / "analiz"
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
TURLER = {"haftanin-analizi": "Haftanın Analizi", "hafta-sonu": "Hafta Sonu Okuması"}
YASAK = ["Aktifbank", "Aktif Bank", "Albaraka", "HSBC"]          # yayın kuralı: bu ibareler yazıya giremez
AY_DESENI = "(?:" + "|".join(AYLAR) + ")"
# Yer tutucu dışında rakam içerebilen serbest kalıplar: tarihler ve belge adları. Başka her rakam bir olgu olmalıdır.
SERBEST = [
    rf"\b\d{{1,2}}\s+{AY_DESENI}(?:\s+(?:19|20)\d{{2}})?",        # 13 Kasım · 13 Kasım 2026
    rf"\b{AY_DESENI}\s+(?:19|20)\d{{2}}\b",                        # Kasım 2026
    r"\b\d{1,2}\.\d{1,2}\.(?:19|20)\d{2}\b",                       # 13.11.2026
    r"\b(?:19|20)\d{2}-(?:II|I)\b",                                # 2026-II (rapor sayısı)
    r"\b(?:19|20)\d{2}\b",                                         # yıl
    r"Tablo\s+[IVX]+\.\d+(?:\.\d+)?",                              # Tablo IV.4.1
    r"\b\d+\.\s*Madde\b",                                          # 4. Madde
]


class Hata(Exception):
    pass


def tr_sayi(v, ondalik=1, isaret=False, mutlak=False):
    """Türkçe sayı biçimi; yuvarlama sitedeki ht() ile aynı (ondalık gösterimde yarım yukarı)."""
    x = Decimal(repr(float(abs(v) if mutlak else v))).quantize(Decimal(1).scaleb(-ondalik), rounding=ROUND_HALF_UP)
    if x == 0:
        x = abs(x)                                                  # "-0,0" yazılmaz
    s = f"{x:+,.{ondalik}f}" if isaret else f"{x:,.{ondalik}f}"
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".").replace("-", "−")


def tr_tarih(iso):
    return f"{int(iso[8:10])} {AYLAR[int(iso[5:7]) - 1]} {iso[:4]}"


def tr_ay(iso):
    return f"{AYLAR[int(iso[5:7]) - 1]} {iso[:4]}"


def tarih_cevir(t):
    """Veri dosyalarındaki tarih biçimleri → ISO (site_export._at_tarih ile aynı kural) + GG.AA.YYYY."""
    t = str(t)
    if re.match(r"^\d{4}-\d{2}-\d{2}", t):
        return t[:10]
    if re.match(r"^\d{4}-\d{2}$", t):
        return t + "-01"
    m = re.match(r"^(\d{4})-[ÇQ]([1-4])$", t)
    if m:
        return f"{m.group(1)}-{int(m.group(2)) * 3:02d}-01"
    m = re.match(r"^(\d{2})\.(\d{2})\.(\d{4})$", t)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    return None


_dosya = {}


def yukle(ad):
    if ad not in _dosya:
        p = DATA / ad
        if not p.is_file() or p.resolve().parent != DATA.resolve():
            raise Hata(f"veri dosyası yok ya da izinli klasörde değil: {ad}")
        _dosya[ad] = json.loads(p.read_text(encoding="utf-8"))
    return _dosya[ad]


def yol_oku(v, y):
    for p in y.split("."):
        if p == "*":
            raise Hata(f"yolda * kullanılamaz: {y}")
        try:
            v = v[int(p)] if isinstance(v, list) else v[p]
        except (KeyError, IndexError, ValueError):
            raise Hata(f"yol bulunamadı: {y} ('{p}' adımında)")
    return v


def katalog():
    return {s["id"]: s for s in yukle("atolye.json")["seriler"]}


_seri = {}


def seri_oku(sid):
    """Grafik Atölyesi kataloğundaki seri → [(iso tarih, değer)] (boşlar atılır)."""
    if sid not in _seri:
        k = katalog().get(sid)
        if not k:
            raise Hata(f"seri kataloğunda yok: {sid}")
        v = yukle(k["dosya"])

        def in_(o, parcalar):
            if not parcalar:
                return o
            if parcalar[0] == "*":
                return [in_(x, parcalar[1:]) for x in o]
            return in_(o[int(parcalar[0])] if isinstance(o, list) else o[parcalar[0]], parcalar[1:])
        t, d = in_(v, k["t"].split(".")), in_(v, k["d"].split("."))
        _seri[sid] = [(tarih_cevir(a), float(b) * k["carpan"]) for a, b in zip(t, d) if b is not None and tarih_cevir(a)]
    return _seri[sid]


# ── dış kaynak ──────────────────────────────────────────────────────────────────────────────────────────────────────
_sayfa = {}


def _sadelestir(s):
    s = html.unescape(s).replace(" ", " ")
    s = re.sub(r"[‐‑‒–—−]", "-", s)
    s = re.sub(r"[“”„«»]", '"', s).replace("’", "'").replace("‘", "'")
    return re.sub(r"\s+", "", s).lower()


def sayfa_metni(url):
    if url not in _sayfa:
        import requests
        if not re.match(r"^https://", url):
            raise Hata(f"dış kaynak https olmalı: {url}")
        r = requests.get(url, timeout=60, headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36",
                                                   "Accept-Language": "tr-TR,tr;q=0.9"})
        r.raise_for_status()
        if r.content[:5] == b"%PDF-" or "pdf" in r.headers.get("content-type", "").lower():
            try:                    # PyMuPDF: yeni sürümlerde adı "pymupdf"; eski "fitz" adı kaldırılacak
                import pymupdf as fitz
            except ImportError:
                import fitz
            metin = "\n".join(s.get_text() for s in fitz.open(stream=r.content, filetype="pdf"))
        else:
            metin = re.sub(r"<script.*?</script>|<style.*?</style>", " ", r.text, flags=re.S | re.I)
            metin = re.sub(r"<[^>]+>", " ", metin)
        _sayfa[url] = _sadelestir(metin)
    return _sayfa[url]


def dis_dogrula(ad, o, atla):
    d = o["dis"]
    if not d.get("url") or not d.get("alinti") or "deger" not in o:
        raise Hata(f"olgu '{ad}': dış kaynakta url, alinti ve deger zorunlu")
    ond = o.get("ondalik", 1)
    bicimler = {tr_sayi(o["deger"], ond).replace("−", "-"), f"{o['deger']:.{ond}f}", f"{o['deger']:.{ond}f}".replace(".", ",")}
    if float(o["deger"]) == int(o["deger"]):
        bicimler.add(str(int(o["deger"])))
    al = _sadelestir(d["alinti"])
    if not any(_sadelestir(b) in al for b in bicimler):
        raise Hata(f"olgu '{ad}': alıntının içinde {tr_sayi(o['deger'], ond)} geçmiyor")
    if atla:
        return
    try:
        metin = sayfa_metni(d["url"])
    except Hata:
        raise
    except Exception as e:
        raise Hata(f"olgu '{ad}': dış kaynak okunamadı ({type(e).__name__}) — doğrulanamayan rakam yayımlanmaz")
    if al not in metin:
        raise Hata(f"olgu '{ad}': alıntı kaynak sayfada bulunamadı — {d['url']}")


# ── olgular ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _hesapla(ifade, degerler):
    def yuru(n):
        if isinstance(n, ast.Expression):
            return yuru(n.body)
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            a, b = yuru(n.left), yuru(n.right)
            return {ast.Add: a + b, ast.Sub: a - b, ast.Mult: a * b}[type(n.op)] if not isinstance(n.op, ast.Div) else a / b
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return -yuru(n.operand) if isinstance(n.op, ast.USub) else yuru(n.operand)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)) and n.value in (100, 1000):
            return float(n.value)                                    # yalnız birim çevirme sabitleri (yüzde, bin)
        if isinstance(n, ast.Name):
            if n.id not in degerler:
                raise KeyError(n.id)
            return degerler[n.id]
        raise Hata(f"hesapta izin verilmeyen ifade: {ifade}")
    return yuru(ast.parse(ifade, mode="eval"))


def olgulari_coz(tanimlar, dis_atla):
    """→ {ad: {"deger", "tarih", "kaynak", "ondalik"}}; her biri 'beklenen' ile karşılaştırılmış."""
    sabitler = json.loads((DIZIN / "sabitler.json").read_text(encoding="utf-8")) if (DIZIN / "sabitler.json").exists() else {}
    kat, out, bekleyen = katalog(), {}, {}
    for ad, o in tanimlar.items():
        if not re.fullmatch(r"[a-z][a-z0-9_]*", ad):
            raise Hata(f"olgu adı küçük harf, rakam ve alt çizgiden oluşmalı: {ad}")
        if "beklenen" not in o:
            raise Hata(f"olgu '{ad}': 'beklenen' değer yazılmamış")
        ond = o.get("ondalik", 1)
        if "seri" in o:
            s = seri_oku(o["seri"])
            if o.get("en") in ("yuksek", "dusuk"):
                aday = [j for j, (t, _) in enumerate(s) if (o.get("bas") or "0000") <= t <= (o.get("bit") or "9999")]
                if not aday:
                    raise Hata(f"olgu '{ad}': {o['seri']} serisinde bu dönemde veri yok")
                i = (max if o["en"] == "yuksek" else min)(aday, key=lambda j: s[j][1])
            elif o.get("son"):
                i = len(s) - 1 - int(o.get("onceki", 0))
            else:
                i = next((j for j, (t, _) in enumerate(s) if t == o.get("tarih")), None)
                if i is None:
                    raise Hata(f"olgu '{ad}': {o['seri']} serisinde {o.get('tarih')} tarihi yok")
                i -= int(o.get("onceki", 0))
            if i < 0:
                raise Hata(f"olgu '{ad}': yeterli gözlem yok")
            k = kat[o["seri"]]
            out[ad] = {"deger": s[i][1], "tarih": s[i][0], "kaynak": f"{k['ad']} ({k['kaynak']})", "ondalik": ond}
        elif "dizi" in o:
            v = yukle(o["dosya"]); t, d = yol_oku(v, o["tarih_dizisi"]), yol_oku(v, o["dizi"])
            i = next((j for j, x in enumerate(t) if tarih_cevir(x) == o["tarih"]), None)
            if i is None or d[i] is None:
                raise Hata(f"olgu '{ad}': {o['dosya']}:{o['dizi']} içinde {o['tarih']} değeri yok")
            out[ad] = {"deger": float(d[i]), "tarih": o["tarih"], "kaynak": f"{o['dosya']} · {o['dizi']}", "ondalik": ond}
        elif "yol" in o:
            v = yol_oku(yukle(o["dosya"]), o["yol"])
            tarih = tarih_cevir(yol_oku(yukle(o["dosya"]), o["tarih_yolu"])) if o.get("tarih_yolu") else None
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                raise Hata(f"olgu '{ad}': {o['dosya']}:{o['yol']} sayı değil")
            out[ad] = {"deger": float(v), "tarih": tarih, "kaynak": f"{o['dosya']} · {o['yol']}", "ondalik": ond}
        elif "sabit" in o:
            if o["sabit"] not in sabitler:
                raise Hata(f"olgu '{ad}': sabitler.json içinde '{o['sabit']}' yok")
            sb = sabitler[o["sabit"]]
            out[ad] = {"deger": float(sb["deger"]), "tarih": None, "kaynak": f"sabit · {sb['kaynak']}", "ondalik": ond}
        elif "dis" in o:
            dis_dogrula(ad, o, dis_atla)
            out[ad] = {"deger": float(o["deger"]), "tarih": o["dis"].get("tarih"), "kaynak": f"dış kaynak · {o['dis']['url']}", "ondalik": ond, "dis": True}
        elif "hesap" in o:
            bekleyen[ad] = o
        else:
            raise Hata(f"olgu '{ad}': türü tanınmadı")
    for _ in range(len(bekleyen) + 1):                                # bağımlılık sırasına göre çöz
        for ad in list(bekleyen):
            o = bekleyen[ad]
            try:
                v = _hesapla(o["hesap"], {k: x["deger"] for k, x in out.items()})
            except KeyError as e:
                if e.args[0] not in tanimlar:
                    raise Hata(f"olgu '{ad}': hesapta tanımsız ad '{e.args[0]}'")
                continue
            except ZeroDivisionError:
                raise Hata(f"olgu '{ad}': sıfıra bölme")
            adlar = [n.id for n in ast.walk(ast.parse(o["hesap"], mode="eval")) if isinstance(n, ast.Name)]
            tarihler = {out[a]["tarih"] for a in adlar if out[a]["tarih"]}
            out[ad] = {"deger": float(v), "tarih": tarihler.pop() if len(tarihler) == 1 else None,
                       "kaynak": "hesap · " + o["hesap"], "ondalik": o.get("ondalik", 1)}
            del bekleyen[ad]
    if bekleyen:
        raise Hata("çözülemeyen hesap (döngü?): " + ", ".join(bekleyen))
    for ad, o in tanimlar.items():
        # Yazarın okuduğu değer veriyle tutuyor mu? Ölçü: gösterilen basamağın yarısı kadar (biraz üstü) fark. Metne HER DURUMDA
        # verideki değer yazılır; "beklenen" yalnız yazarın o veriyi doğru tanıyıp tanımadığını sınar. (Yazara veri bir fazla
        # ondalıkla gösterilir; 6,2466'yı 6,25 diye görüp yazan yazar reddedilmemeli, 47 bekleyip 46 bulan reddedilmeli.)
        x = out[ad]
        if abs(float(o["beklenen"]) - x["deger"]) > 0.55 * 10 ** (-x["ondalik"]) and tr_sayi(x["deger"], x["ondalik"]) != tr_sayi(float(o["beklenen"]), x["ondalik"]):
            raise Hata(f"olgu '{ad}': yazar {tr_sayi(float(o['beklenen']), x['ondalik'])} demiş, veride {tr_sayi(x['deger'], x['ondalik'])} ({x['kaynak']})")
    return out


# ── metin ───────────────────────────────────────────────────────────────────────────────────────────────────────────
YER = re.compile(r"\{([a-z][a-z0-9_]*)(?::(\+|mutlak|tarih|ay|yon2|yon))?\}")
YON = {"yon": ("arttı", "azaldı"), "yon2": ("yükseldi", "geriledi")}


# Yön denetimi: "{a} milyar dolardan {b} milyar dolara geriledi" kalıbında yön sözcüğü ELLE yazılmıştır; rakamlar doğru olsa da
# yön ters olabilir. Okurun gördüğü iki rakam karşılaştırılır; yön tutmuyorsa yazı reddedilir. (Anlamı işarete göre değişen
# "genişledi / daraldı" gibi sözcükler bilerek dışarıda; onlara editör denetimi bakar.)
_YT = r"\{([a-z][a-z0-9_]*)(?::(\+|mutlak))?\}"
_CIKIS_EKI = r"(?:'[dt][ae]n\b|(?:\s+[^\s{}]+){0,3}?\s+(?!neden\b|yeniden\b|önceden\b|sonradan\b|birden\b|aniden\b)[^\s{}]{2,}[dt][ae]n\b)"
_YUKARI = r"yüksel\w*|art(?:tı|mış|arak|ınca|arken|ıp)\w*|çık(?:tı|mış|arak|arken|ıp)\w*|tırman\w*|büyü(?:dü|müş|yerek)\w*"
_ASAGI = r"geril\w*|azal\w*|düş(?:tü|müş|erek|erken|üp)\w*|in(?:di|miş|erek|erken|ip)\b|küçül\w*"
YON_KALIBI = re.compile(_YT + _CIKIS_EKI + r"(?:\s+[^\s{}]+){0,3}?\s+" + _YT + r"(?P<ara>[^{}.;!?]{0,60}?)\b(?:(?P<yukari>" + _YUKARI + r")|(?P<asagi>" + _ASAGI + r"))",
                        flags=re.I)


def yon_denetimi(metin, olgu, yer):
    for m in YON_KALIBI.finditer(metin):
        a, b = olgu.get(m.group(1)), olgu.get(m.group(3))
        if not a or not b:
            continue                                                   # tanımsız olgu hatasını asıl işlem verir
        gor = lambda x, bicim: abs(x["deger"]) if bicim == "mutlak" else x["deger"]
        va, vb = gor(a, m.group(2)), gor(b, m.group(4))
        yukari = bool(m.group("yukari"))
        if (yukari and vb < va) or (not yukari and vb > va):
            soz = m.group("yukari") or m.group("asagi")
            raise Hata(f"{yer}: yön tutmuyor — metin {tr_sayi(va, a['ondalik'])} değerinden {tr_sayi(vb, b['ondalik'])} değerine “{soz}” diyor; "
                       f"sözcüğü rakamlara göre düzelt ya da bir fark olgusuyla {{ad:yon2}} kullan")


def metni_isle(metin, olgu, kullanilan, yer):
    """Yer tutucuları doldurur; kalan metinde serbest kalıplar dışında rakam varsa hata verir. HTML'e güvenli döner."""
    if not isinstance(metin, str):
        raise Hata(f"{yer}: metin bekleniyordu")
    kalan = YER.sub(" ", metin)
    if "{" in kalan or "}" in kalan:
        raise Hata(f"{yer}: bozuk yer tutucu — {metin[:80]}")
    for d in SERBEST:
        kalan = re.sub(d, " ", kalan)
    m = re.search(r"\d", kalan)
    if m:
        raise Hata(f"{yer}: olgu olarak tanımlanmamış rakam — “…{kalan[max(0, m.start() - 30):m.start() + 12].strip()}…”")
    for y in YASAK:
        if y.lower() in metin.lower():
            raise Hata(f"{yer}: yayımlanamayan ibare — {y}")
    yon_denetimi(metin, olgu, yer)

    def koy(m):
        ad, bicim = m.group(1), m.group(2)
        if ad not in olgu:
            raise Hata(f"{yer}: tanımsız olgu {{{ad}}}")
        x = olgu[ad]; kullanilan.add(ad)
        if bicim in ("tarih", "ay"):
            if not x["tarih"]:
                raise Hata(f"{yer}: {{{ad}:{bicim}}} — bu olgunun tarihi yok")
            return tr_tarih(x["tarih"]) if bicim == "tarih" else tr_ay(x["tarih"])
        if bicim in YON:                                               # yön, GÖSTERİLEN (yuvarlanmış) rakamın işaretinden
            g = float(tr_sayi(x["deger"], x["ondalik"]).replace(".", "").replace(",", ".").replace("−", "-"))
            return "değişmedi" if g == 0 else YON[bicim][0 if g > 0 else 1]
        return tr_sayi(x["deger"], x["ondalik"], isaret=(bicim == "+"), mutlak=(bicim == "mutlak"))
    parcalar, son = [], 0
    for m in YER.finditer(metin):                                      # önce kaçışla, sonra yer tutucu
        parcalar.append(html.escape(metin[son:m.start()], quote=False)); parcalar.append(koy(m)); son = m.end()
    parcalar.append(html.escape(metin[son:], quote=False))
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", "".join(parcalar))


def derle(kaynak, dis_atla=False):
    """kaynak: dosya yolu ya da yazının sözlüğü → (yayımlanabilir çıktı, özet). Tek bir tutarsızlıkta Hata fırlatır."""
    Y = kaynak if isinstance(kaynak, dict) else json.loads(Path(kaynak).read_text(encoding="utf-8"))
    for alan in ("id", "tur", "tarih", "baslik", "spot", "olgular", "bloklar"):
        if alan not in Y:
            raise Hata(f"zorunlu alan eksik: {alan}")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}-[a-z0-9-]{3,80}", Y["id"]) or Y["id"][:10] != Y["tarih"]:
        raise Hata("id 'YYYY-AA-GG-kisa-ad' biçiminde olmalı ve tarihle başlamalı")
    if Y["tur"] not in TURLER:
        raise Hata(f"tür tanınmadı: {Y['tur']}")
    dt.date.fromisoformat(Y["tarih"])
    olgu, kullanilan, kat = olgulari_coz(Y["olgular"], dis_atla), set(), katalog()
    T = lambda m, yer: metni_isle(m, olgu, kullanilan, yer)
    # Özel yazı (elle hazırlanan uzun rapor; kullanıcı isteği 24.12.2026): kendi tür adı, hazır görseller ("resim" bloğu),
    # PDF eki ve daha geniş sınırlar. Rakam denetimi AYNIDIR: metindeki her rakam yine olgudur.
    ozel = bool(Y.get("ozel"))
    tur_ad = TURLER[Y["tur"]]
    if ozel and Y.get("tur_ad"):
        if not re.fullmatch(r"[A-Za-zÇĞİÖŞÜçğıöşü ]{3,40}", Y["tur_ad"]):
            raise Hata("tur_ad yalnız harf ve boşluk içerebilir (3–40 karakter)")
        tur_ad = Y["tur_ad"]
    out = {"id": Y["id"], "tur": Y["tur"], "tur_ad": tur_ad, "tarih": Y["tarih"], "baslik": T(Y["baslik"], "başlık"),
           "spot": T(Y["spot"], "spot"), "bloklar": [], "kaynaklar": []}
    kelime, grafik = len(Y["spot"].split()), 0
    for i, b in enumerate(Y["bloklar"]):
        yer = f"blok {i + 1} ({b.get('tip')})"
        if b.get("tip") in ("p", "h"):
            kelime += len(b["metin"].split())
            out["bloklar"].append({"tip": b["tip"], "metin": T(b["metin"], yer)})
        elif b.get("tip") == "kutu":
            kelime += sum(len(m.split()) for m in b["maddeler"])
            out["bloklar"].append({"tip": "kutu", "baslik": T(b["baslik"], yer), "maddeler": [T(m, yer) for m in b["maddeler"]]})
        elif b.get("tip") == "tablo":
            n = len(b["sutunlar"])
            if any(len(s) != n for s in b["satirlar"]):
                raise Hata(f"{yer}: satır uzunlukları sütun sayısıyla tutmuyor")
            out["bloklar"].append({"tip": "tablo", "baslik": T(b["baslik"], yer), "aciklama": T(b.get("aciklama", ""), yer),
                                   "sutunlar": [T(c, yer) for c in b["sutunlar"]], "satirlar": [[T(c, yer) for c in s] for s in b["satirlar"]],
                                   "vurgu": b.get("vurgu")})
        elif b.get("tip") == "resim":
            grafik += 1
            if not ozel:
                raise Hata(f"{yer}: resim bloğu yalnız özel yazılarda kullanılabilir")
            if not re.fullmatch(re.escape(Y["id"]) + r"-r\d\.png", b.get("dosya", "")) or not (CIKTI / b["dosya"]).is_file():
                raise Hata(f"{yer}: görsel bulunamadı ya da adı '<kimlik>-r<n>.png' biçiminde değil — {b.get('dosya')}")
            out["bloklar"].append({"tip": "resim", "dosya": b["dosya"], "baslik": T(b["baslik"], yer), "aciklama": T(b.get("aciklama", ""), yer)})
        elif b.get("tip") == "grafik":
            grafik += 1
            if b.get("cizim", "cizgi") not in ("cizgi", "alan", "sutun"):
                raise Hata(f"{yer}: çizim türü tanınmadı")
            bas, bit = b.get("bas") or "0000", b.get("bit") or "9999"
            seriler = []
            for s in b["seriler"]:
                noktalar = [(t, v) for t, v in seri_oku(s["seri"]) if bas <= t <= bit]
                if len(noktalar) < 2:
                    raise Hata(f"{yer}: {s['seri']} serisinde bu dönemde veri yok")
                k = kat[s["seri"]]
                seriler.append({"ad": T(s.get("ad") or k["ad"], yer), "x": [t for t, _ in noktalar], "y": [round(v, 3) for _, v in noktalar],
                                "birim": k["birim"], "ondalik": k["ondalik"], "kesikli": bool(s.get("kesikli"))})
            isaretler = []
            for im in b.get("isaretler", []):
                x = olgu.get(im["olgu"])
                if not x or not x["tarih"]:
                    raise Hata(f"{yer}: işaret için tarihli bir olgu gerekli — {im.get('olgu')}")
                kullanilan.add(im["olgu"])
                isaretler.append({"ad": T(im["ad"], yer), "x": x["tarih"], "y": x["deger"], "metin": tr_sayi(x["deger"], x["ondalik"])})
            out["bloklar"].append({"tip": "grafik", "baslik": T(b["baslik"], yer), "aciklama": T(b.get("aciklama", ""), yer),
                                   "cizim": b.get("cizim", "cizgi"), "seriler": seriler, "isaretler": isaretler})
        else:
            raise Hata(f"{yer}: blok türü tanınmadı")
    for k in Y.get("kaynaklar", []):
        if not re.match(r"^https://", k.get("url", "")):
            raise Hata(f"kaynak bağlantısı https olmalı: {k.get('url')}")
        out["kaynaklar"].append({"ad": T(k["ad"], "kaynak"), "url": k["url"]})
    ust_kelime, ust_grafik = (2400, 6) if ozel else (1600, 4)
    if not 250 <= kelime <= ust_kelime:
        raise Hata(f"yazı uzunluğu sınır dışında: {kelime} kelime (250–{ust_kelime})")
    if grafik > ust_grafik:
        raise Hata(f"en çok {ust_grafik} grafik olabilir")
    if ozel:
        out["ozel"] = True
        if Y.get("pdf"):
            if Y["pdf"] != Y["id"] + ".pdf" or not (CIKTI / Y["pdf"]).is_file():
                raise Hata(f"PDF bulunamadı ya da adı '<kimlik>.pdf' değil — {Y['pdf']}")
            out["pdf"] = Y["pdf"]
    kullanilmayan = sorted(set(olgu) - kullanilan - {a for a in olgu if any(a in re.findall(r"[a-z_][a-z0-9_]*", o.get("hesap", "")) for o in Y["olgular"].values())})
    out["dogrulama"] = {
        "zaman": dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).strftime("%d.%m.%Y %H:%M"),
        "olgu": len(kullanilan), "dis": sum(1 for a in kullanilan if olgu[a].get("dis")),
        "liste": [{"deger": tr_sayi(olgu[a]["deger"], olgu[a]["ondalik"]), "kaynak": olgu[a]["kaynak"],
                   "tarih": tr_tarih(olgu[a]["tarih"]) if olgu[a]["tarih"] else ""} for a in Y["olgular"] if a in kullanilan],
    }
    return out, {"kelime": kelime, "grafik": grafik, "olgu": len(kullanilan), "kullanilmayan": kullanilmayan}


def dizini_yaz():
    """site/data/analiz.json — yayımlanmış yazıların listesi (yeniden eskiye)."""
    yazilar = []
    for p in sorted(CIKTI.glob("*.json")):
        y = json.loads(p.read_text(encoding="utf-8"))
        yazilar.append({k: y[k] for k in ("id", "tur", "tur_ad", "tarih", "baslik", "spot", "yayin", "deneme") if k in y})
    yazilar.sort(key=lambda y: y["id"], reverse=True)
    try:                                              # liste değişmediyse dosyaya dokunma: zaman damgası değişip gereksiz site yayını tetiklemesin
        if json.loads((DATA / "analiz.json").read_text(encoding="utf-8")).get("yazilar") == yazilar:
            return len(yazilar)
    except Exception:
        pass
    (DATA / "analiz.json").write_text(json.dumps({"updated": dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).strftime("%d.%m.%Y %H:%M"),
                                                   "yazilar": yazilar}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return len(yazilar)


def geri_cek(kimlik, neden=""):
    """Yazıyı siteden kaldırır → (silinen dosyalar, dizinde kalan yazı sayısı). Hatalı olduğu anlaşılan yazı sitede bırakılmaz."""
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}-[a-z0-9-]{3,80}", kimlik or ""):
        raise Hata("geçersiz yazı kimliği (YYYY-AA-GG-kisa-ad)")
    silinen = []
    for p in [CIKTI / f"{kimlik}.json", *sorted(CIKTI.glob(f"{kimlik}-g*.png")), DIZIN / "yazilar" / f"{kimlik}.json"]:
        if p.is_file():
            p.unlink()
            silinen.append(p.relative_to(KOK).as_posix())
    if not silinen:
        raise Hata(f"bu kimlikle yazı bulunamadı: {kimlik}")
    n = dizini_yaz()
    p = DIZIN / "durum.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    d.setdefault("geri_cekilen", []).append({"zaman": dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).strftime("%d.%m.%Y %H:%M"),
                                             "id": kimlik, "neden": neden[:300], "silinen": silinen})
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return silinen, n


def yeniden_derle(kimlik):
    """Kaynağı elle düzeltilen yayımlanmış yazı: bütün denetimlerden yeniden geçer; yayın alanları eski çıktıdan korunur."""
    hedef = CIKTI / f"{kimlik}.json"
    if not hedef.is_file():
        raise Hata(f"yayımlanmış yazı yok: {kimlik}")
    eski = json.loads(hedef.read_text(encoding="utf-8"))
    out, ozet = derle(DIZIN / "yazilar" / f"{kimlik}.json")
    for alan in ("yayin", "deneme", "duyuru", "durduruldu"):
        if alan in eski:
            out[alan] = eski[alan]
    hedef.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    dizini_yaz()
    return out, ozet


def main():
    if "--yeniden" in sys.argv:
        i = sys.argv.index("--yeniden")
        try:
            out, ozet = yeniden_derle(sys.argv[i + 1] if len(sys.argv) > i + 1 else "")
        except Hata as e:
            print(f"✗ {e}", file=sys.stderr); return 1
        print(f"✓ {out['id']}: yeniden derlendi · {ozet['kelime']} kelime · {ozet['olgu']} rakam veriyle karşılaştırıldı · yayın {out.get('yayin')} · deneme {out.get('deneme', False)}")
        return 0
    if "--geri-cek" in sys.argv:
        deger = lambda bayrak: sys.argv[sys.argv.index(bayrak) + 1] if bayrak in sys.argv and len(sys.argv) > sys.argv.index(bayrak) + 1 else ""
        try:
            silinen, n = geri_cek(deger("--geri-cek"), deger("--neden"))
        except Hata as e:
            print(f"✗ {e}", file=sys.stderr); return 1
        print("✓ siteden kaldırıldı:\n  " + "\n  ".join(silinen) + f"\n  dizinde kalan yazı: {n}")
        return 0
    arg = [a for a in sys.argv[1:] if not a.startswith("--")]
    yaz, dis_atla = "--yaz" in sys.argv, "--dis-atla" in sys.argv
    if not arg:
        print(__doc__); return 2
    if yaz and dis_atla:
        print("HATA: --yaz ile --dis-atla birlikte kullanılamaz (doğrulanmamış rakam yayımlanmaz)", file=sys.stderr); return 2
    kod = 0
    for kaynak in arg:
        try:
            out, ozet = derle(kaynak, dis_atla)
        except Hata as e:
            print(f"✗ {Path(kaynak).name}: {e}", file=sys.stderr); kod = 1
            continue
        print(f"✓ {out['id']}: {ozet['kelime']} kelime · {ozet['grafik']} grafik · {ozet['olgu']} rakam veriyle karşılaştırıldı"
              + (f" · {out['dogrulama']['dis']} dış kaynak" if out["dogrulama"]["dis"] else "") + (" (dış kaynak denetimi ATLANDI)" if dis_atla else ""))
        if ozet["kullanilmayan"]:
            print("  ~ metinde kullanılmayan olgular:", ", ".join(ozet["kullanilmayan"]))
        if yaz:
            CIKTI.mkdir(parents=True, exist_ok=True)
            (CIKTI / f"{out['id']}.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            print(f"  yazıldı: site/data/analiz/{out['id']}.json · dizinde {dizini_yaz()} yazı")
    return kod


if __name__ == "__main__":
    sys.exit(main())
