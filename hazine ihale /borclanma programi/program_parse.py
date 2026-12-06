#!/usr/bin/env python3
"""HMB "İç Borçlanma Stratejisi" PDF'lerini (aylık yayımlanan 3 aylık program) ayrıştırır.

pdf/ klasöründeki her baskıdan:
  Sayfa 1 — İç Borç Ödemeleri: ay bazında Piyasa / Kamu / Toplam (Milyon TL)
  Sayfa 2 — Hazine Finansman Programı tablosu (Milyar TL): İç Borç Servisi (anapara/faiz),
            İç Borçlanma, Piyasadan İhale Yoluyla İç Borçlanma, Doğrudan Satışlar, Kamuya Satışlar

Her ay 3 ardışık baskıda görünür (ilk ay = kesinleşmiş program, 2./3. ay = öngörü).
Ay bazında en yakın ufuklu baskı esas alınır; kesin baskısı olmayan aylar "ufuk" > 1 ile
öngörü olarak işaretli kalır. Çıktı: program.json (tüm tutarlar Milyar TL).

Bu belge yılda bir çıkan "Hazine Finansman Programı" duyurusu DEĞİLDİR (o belge sitede kullanılmıyor).

Yeni baskılar kendiliğinden gelir: program_cek.py (veri güncellemesinin bir adımı) HMB'nin duyuru listesine bakar,
yeni PDF'i indirir, baski_oku + denetle + ekle ile pakete işler. Bu betik doğrudan çalıştırılırsa pdf/ klasöründeki
BÜTÜN baskılardan paketi baştan kurar (kur); bir baskı denetimden geçmezse ya da sonuç eldeki paketten geriye
gidiyorsa hiçbir şey yazmaz (--zorla ile yazar).

    python3 "hazine ihale /borclanma programi/program_parse.py"          baştan kur (pdf/ klasöründen)
    python3 "hazine ihale /borclanma programi/program_parse.py" --kuru   yazmadan göster
"""
import copy
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

try:                    # PyMuPDF: yeni sürümlerde adı "pymupdf"; eski "fitz" adı kaldırılacak
    import pymupdf as fitz
except ImportError:
    import fitz

HERE = Path(__file__).resolve().parent
PDF_DIR = HERE / "pdf"
OUT = HERE / "program.json"

AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
         "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
AY_NO = {a: i + 1 for i, a in enumerate(AYLAR)}
NUM = re.compile(r"^-?\d{1,3}(\.\d{3})*(,\d+)?$|^-?\d+(,\d+)?$")

# Sayfa 2 satır etiketleri (dipnot numaraları temizlendikten sonra tam eşleşme)
SATIRLAR = {
    "odemeler": "Ödemeler",
    "ic_servis": "İç Borç Servisi",
    "dis_servis": "Dış Borç Servisi",
    "borclanma_disi": "Borçlanma Dışı Kaynaklar",
    "borclanma": "Borçlanma",
    "ic_borclanma": "İç Borçlanma",
    "ihale": "Piyasadan İhale Yoluyla İç Borçlanma",
    "dogrudan": "Doğrudan Satışlar",
    "kamuya": "Kamuya Satışlar",
}


def satirlar(page):
    """Sayfadaki metin satırları (x0, y0, x-merkez, metin).

    Bitişik hücreler PyMuPDF'te tek satıra kaynayabiliyor ('216.805 8.617 225.422');
    salt sayı dizisi olan satırlar karakter konumuna göre orantılı x ile hücrelere ayrılır.
    """
    out = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            t = "".join(s["text"] for s in l["spans"]).strip()
            if not t:
                continue
            x0, y0, x1, _ = l["bbox"]
            parcalar = t.split()
            if len(parcalar) > 1 and all(NUM.match(p) for p in parcalar):
                for m in re.finditer(r"\S+", t):
                    a, z = m.start() / len(t), m.end() / len(t)
                    out.append({"x0": x0 + (x1 - x0) * a, "y0": y0,
                                "xc": x0 + (x1 - x0) * (a + z) / 2, "t": m.group(0)})
            else:
                out.append({"x0": x0, "y0": y0, "xc": (x0 + x1) / 2, "t": t})
    return out


def basliklar_bul(page):
    """Sayfa 2 ay başlıkları ('Şubat 2025 (1)') → [(x-merkez, 'YYYY-MM')] soldan sağa.

    Uzun ay adlarında bitişik başlıklar tek span'a kaynayabildiğinden ('Haziran 2025 (1)
    Temmuz 2025 (1)') span içinde tüm eşleşmeler aranır, x konumu karakter oranıyla kestirilir.
    """
    pat = re.compile(r"(\S+) (\d{4})(?: \(\d\))?")
    # Tablo, giriş paragrafının uzunluğuna göre dikeyde kayabiliyor (Tr12/2025'te ~46 pt):
    # başlık şeridi "HAZİNE FİNANSMAN PROGRAMI" satırına göre aranır (onun 12–40 pt altı).
    # Üstteki düz metin ("Ocak - Mart 2025 dönemi…") x<280'de kaldığından ayrıca dışlanır.
    baslik_y = next((l["y0"] for l in satirlar(page) if l["t"].startswith("HAZİNE FİNANSMAN")), 102.0)
    out = []
    for b in page.get_text("dict")["blocks"]:
        for l in b.get("lines", []):
            if not (baslik_y + 12 <= l["bbox"][1] <= baslik_y + 40) or l["bbox"][0] < 280:
                continue
            for s in l["spans"]:
                t, x0, x1 = s["text"], s["bbox"][0], s["bbox"][2]
                for m in pat.finditer(t):
                    if m.group(1) not in AY_NO or not t:
                        continue
                    a, z = m.start() / len(t), m.end() / len(t)
                    out.append((x0 + (x1 - x0) * (a + z) / 2,
                                f"{int(m.group(2))}-{AY_NO[m.group(1)]:02d}"))
    out.sort()
    return out


def sayi(t):
    return float(t.replace(".", "").replace(",", "."))


def temiz(t):
    return re.sub(r"\s*\(\d\)", "", t).strip()


def parse_odemeler(page):
    """Sayfa 1 → {'2025-01': {'piyasa','kamu','toplam'}} (Milyar TL)."""
    L = satirlar(page)
    out = {}
    basliklar = [l for l in L if re.match(r"^(\d{4}) Yılı (\S+) Ayı", l["t"])]
    toplamlar = [l for l in L if l["t"] == "TOPLAM"]
    for b in basliklar:
        m = re.match(r"^(\d{4}) Yılı (\S+) Ayı", b["t"])
        ay = f"{int(m.group(1))}-{AY_NO[m.group(2)]:02d}"
        tl = min((t for t in toplamlar if t["y0"] > b["y0"]), key=lambda t: t["y0"], default=None)
        if tl is None:
            continue
        nums = sorted((l for l in L if abs(l["y0"] - tl["y0"]) < 3 and NUM.match(l["t"])),
                      key=lambda l: l["x0"])
        if len(nums) < 2:
            continue
        p, k = sayi(nums[0]["t"]) / 1000, sayi(nums[1]["t"]) / 1000
        tp = sayi(nums[2]["t"]) / 1000 if len(nums) > 2 else p + k
        out[ay] = {"piyasa": round(p, 3), "kamu": round(k, 3), "toplam": round(tp, 3)}
    return out


def parse_program(page):
    """Sayfa 2 → ({'2025-01': {...satırlar...}}, [aylar sırayla])."""
    L = satirlar(page)
    basliklar = basliklar_bul(page)
    aylar = [a for _, a in basliklar]
    out = {a: {} for a in aylar}
    if not basliklar:
        return out, aylar

    def sutun(xc):
        return min(basliklar, key=lambda b: abs(b[0] - xc))[1]

    etiketler = {}
    for l in L:
        for anahtar, ad in SATIRLAR.items():
            if temiz(l["t"]) == ad and l["x0"] < 300:
                etiketler[anahtar] = l
    # İç borç servisinin anapara/faiz alt satırları: İç ve Dış servis etiketleri arasında
    if "ic_servis" in etiketler and "dis_servis" in etiketler:
        y1, y2 = etiketler["ic_servis"]["y0"], etiketler["dis_servis"]["y0"]
        for l in L:
            if y1 < l["y0"] < y2 and l["x0"] < 300 and temiz(l["t"]) in ("Anapara", "Faiz"):
                etiketler["ic_" + ("anapara" if "Anapara" in l["t"] else "faiz")] = l

    for anahtar, et in etiketler.items():
        for l in L:
            if l["x0"] > 300 and abs(l["y0"] - et["y0"]) <= 5 and NUM.match(l["t"]):
                out[sutun(l["xc"])][anahtar] = sayi(l["t"])
    return out, aylar


TARIH_RE = re.compile(r"^\d{1,2}\.\d{2}\.\d{4}$")


def _iso(t):
    g, a, y = t.split(".")
    return f"{y}-{int(a):02d}-{int(g):02d}"


def parse_ihale_takvimi(doc):
    """Sayfa 3'ten itibaren 'C. İÇ BORÇ İHRAÇ TAKVİMİ' tabloları → satır listesi.

    Kolonlar x konumuna göre ayrılır: ihale tarihi (<120) · valör (120–170) · itfa (170–215) ·
    senet türü (215–360) · vade (360–460) · ihraç yöntemi (>460). Senet satırının altındaki
    '6 ayda bir kupon ödemeli' notu senet adına eklenir. '2026 Yılı Ekim Ayı İhraç Takvimi' başlığı
    sonraki satırların ayını belirler (Ekim/Kasım takvimleri geçicidir; sonraki baskı günceller)."""
    out, ay = [], None
    for pi in range(2, len(doc)):
        ls = sorted(satirlar(doc[pi]), key=lambda l: (l["y0"], l["x0"]))
        rows = []
        for l in ls:
            if rows and abs(rows[-1]["y"] - l["y0"]) <= 3:
                rows[-1]["p"].append(l)
            else:
                rows.append({"y": l["y0"], "p": [l]})
        for r in rows:
            parts = sorted(r["p"], key=lambda q: q["x0"])
            metin = " ".join(q["t"] for q in parts)
            m = re.search(r"(\d{4}) Yılı (\S+) Ayı İhraç Takvimi", metin)
            if m and m.group(2) in AY_NO:
                ay = f"{m.group(1)}-{AY_NO[m.group(2)]:02d}"
                continue
            tarihler = [q for q in parts if TARIH_RE.match(q["t"])]
            if ay and len(tarihler) >= 3:
                def kol(a, b):
                    return " ".join(q["t"] for q in parts if a <= q["x0"] < b and not TARIH_RE.match(q["t"])).strip()
                out.append({"ay": ay, "ihale": _iso(tarihler[0]["t"]), "valor": _iso(tarihler[1]["t"]),
                            "itfa": _iso(tarihler[2]["t"]), "senet": kol(215, 360), "vade": kol(360, 460),
                            "yontem": kol(460, 999)})
            elif ay and out and len(parts) == 1 and 215 <= parts[0]["x0"] < 360 and "ödemeli" in parts[0]["t"]:
                out[-1]["senet"] += ", " + parts[0]["t"]
    return out


def yayin_tarihi(page):
    for l in satirlar(page):
        m = re.match(r"^(\d{1,2}) (\S+) (\d{4})$", l["t"])
        if m and m.group(2) in AY_NO:
            return f"{int(m.group(3))}-{AY_NO[m.group(2)]:02d}-{int(m.group(1)):02d}"
    return None


CUMLE = re.compile(r"(\S+) ayında toplam ([\d.,]+) milyar TL.lik iç borç servisine karşılık toplam ([\d.,]+) milyar TL.lik iç borçlanma")


def parse_cumleler(page, aylar):
    """Sayfa 2'nin giriş cümleleri ('Aralık ayında toplam 117,6 milyar TL'lik iç borç servisine karşılık toplam 105,9 milyar
    TL'lik iç borçlanma…') → {'2026-12': {'ic_servis': 117.6, 'ic_borclanma': 105.9}}. Tablodan bağımsız ikinci okumadır:
    sütunlar yanlış aya düşerse satır özdeşlikleri yine tutar ama bu cümleler tutmaz (denetle karşılaştırır)."""
    out = {}
    for ad, servis, borclanma in CUMLE.findall(re.sub(r"\s+", " ", page.get_text())):
        ay = next((a for a in aylar if int(a[5:]) == AY_NO.get(ad, 0)), None)
        if ay:
            out[ay] = {"ic_servis": sayi(servis), "ic_borclanma": sayi(borclanma)}
    return out


class BaskiHatasi(Exception):
    """Baskı okunamadı ya da denetimden geçmedi — pakete alınmaz."""


def kisa_ad(dosya):
    """Dosya adının iletilerde kullanılan kısası ('Tr12-Aralik-2026-Subat-2027-Ic-Borclanma-Stratejisi-7f5b….pdf' →
    'Tr12-Aralik-2026-Subat-2027'). Hata iletileri koşu kaydına ve sabah raporuna kısaltılarak geçer; 75 karakterlik
    dosya adı asıl nedeni satırın dışına itiyordu."""
    ad = Path(str(dosya or "?")).name
    return re.sub(r"[-_ ]*(Ic[-_ ]Borclanma[-_ ]Stratejisi.*|\.pdf)$", "", ad, flags=re.I) or ad


def ay_ekle(ay, n=1):
    y, m = int(ay[:4]), int(ay[5:]) + n
    while m > 12:
        y, m = y + 1, m - 12
    while m < 1:
        y, m = y - 1, m + 12
    return f"{y}-{m:02d}"


def baski_oku(yol):
    """Tek PDF → {'dosya', 'yayin', 'aylar', 'odeme', 'program', 'takvim', 'cumle'}. Açılamaz / ayrıştırılamazsa BaskiHatasi."""
    dosya = Path(yol).name
    ad = kisa_ad(dosya)
    try:
        doc = fitz.open(yol)
    except Exception as e:
        raise BaskiHatasi(f"{ad}: PDF açılamadı ({type(e).__name__})") from e
    try:
        if len(doc) < 3:
            raise BaskiHatasi(f"{ad}: {len(doc)} sayfa (en az 3 beklenir: ödemeler, finansman programı, ihraç takvimi)")
        od = parse_odemeler(doc[0])
        pr, aylar = parse_program(doc[1])
        return {"dosya": dosya, "yayin": yayin_tarihi(doc[0]), "aylar": aylar, "odeme": od, "program": pr,
                "takvim": parse_ihale_takvimi(doc), "cumle": parse_cumleler(doc[1], aylar)}
    except BaskiHatasi:
        raise
    except Exception as e:
        raise BaskiHatasi(f"{ad}: ayrıştırılamadı ({type(e).__name__}: {str(e)[:80]})") from e
    finally:
        doc.close()


# Her ayın sütununda bulunması gereken satırlar (bugüne kadarki bütün baskılarda hepsi var) ve satırlar arası özdeşlikler.
# Özdeşlikler ayrıştırmanın en güvenilir sağlamasıdır: bir sayı yanlış sütuna / satıra düşerse toplam tutmaz.
ZORUNLU = ("odemeler", "ic_servis", "ic_anapara", "ic_faiz", "dis_servis", "borclanma_disi", "borclanma", "ic_borclanma",
           "ihale", "dogrudan", "kamuya")
OZDESLIK = [
    ("Ödemeler = İç + Dış Borç Servisi", lambda p: p["odemeler"] - p["ic_servis"] - p["dis_servis"]),
    ("İç Borç Servisi = Anapara + Faiz", lambda p: p["ic_servis"] - p["ic_anapara"] - p["ic_faiz"]),
    ("İç Borçlanma = İhale + Doğrudan + Kamuya Satış", lambda p: p["ic_borclanma"] - p["ihale"] - p["dogrudan"] - p["kamuya"]),
    ("Ödemeler = Borçlanma Dışı Kaynaklar + Borçlanma", lambda p: p["odemeler"] - p["borclanma_disi"] - p["borclanma"]),
]
PAY = 0.25                 # Milyar TL; tablolar tek ondalıkla yayımlanır (bugüne kadarki en büyük yuvarlama farkı 0,10)
TUTAR_SINIRI = 20000       # Milyar TL; bunun üstü okuma hatasıdır (yıllık toplam borç servisi ~8.000)


def denetle(b, ilk_ay=None):
    """Okunan baskının pakete girebilecek kadar sağlam olduğunu denetler → sorun listesi (boşsa sağlam).
    ilk_ay verilirse (duyuru başlığından) baskının ilk ayı onunla aynı olmalıdır."""
    ad, s = kisa_ad(b.get("dosya")), []
    aylar = b.get("aylar") or []
    if len(aylar) != 3:
        return [f"{ad}: {len(aylar)} ay başlığı bulundu (3 beklenir)"]
    if aylar[1] != ay_ekle(aylar[0]) or aylar[2] != ay_ekle(aylar[0], 2):
        s.append(f"{ad}: aylar ardışık değil ({', '.join(aylar)})")
    if ilk_ay and aylar[0] != ilk_ay:
        s.append(f"{ad}: ilk ay {aylar[0]}, duyuruda {ilk_ay}")
    try:
        yayin = dt.date.fromisoformat(b.get("yayin") or "")
        fark = (dt.date(int(aylar[0][:4]), int(aylar[0][5:]), 1) - yayin).days
        if not -5 <= fark <= 15:          # baskı, ilk ayından önceki ayın son iş günü çıkar (bugüne kadar 1–6 gün önce)
            s.append(f"{ad}: yayın tarihi {yayin:%d.%m.%Y} ilk ayla ({aylar[0]}) tutmuyor")
    except ValueError:
        s.append(f"{ad}: yayın tarihi okunamadı")
    for a in aylar:
        pr = (b.get("program") or {}).get(a) or {}
        eksik = [k for k in ZORUNLU if not isinstance(pr.get(k), (int, float))]
        if eksik:
            s.append(f"{ad} {a}: finansman programında okunamayan satır ({', '.join(eksik)})")
            continue
        kotu = [k for k, v in pr.items() if abs(v) > TUTAR_SINIRI or (v < 0 and k != "borclanma_disi")]
        if kotu:                          # yalnız "Borçlanma Dışı Kaynaklar" eksi olabilir (kasa birikimi)
            s.append(f"{ad} {a}: akla yatmayan tutar ({', '.join(kotu)})")
        for ne, fark_ in OZDESLIK:
            if abs(fark_(pr)) > PAY:
                s.append(f"{ad} {a}: '{ne}' tutmuyor (fark {fark_(pr):+.1f})")
        c = (b.get("cumle") or {}).get(a)
        if c is None:
            s.append(f"{ad} {a}: metindeki program cümlesi okunamadı (tablo ikinci kez doğrulanamıyor)")
        elif abs(c["ic_servis"] - pr["ic_servis"]) > 0.051 or abs(c["ic_borclanma"] - pr["ic_borclanma"]) > 0.051:
            s.append(f"{ad} {a}: tablo ile metin tutmuyor (iç borç servisi {pr['ic_servis']:.1f} / metinde {c['ic_servis']:.1f}; "
                     f"iç borçlanma {pr['ic_borclanma']:.1f} / metinde {c['ic_borclanma']:.1f})")
        od = (b.get("odeme") or {}).get(a)
        if od is None:
            s.append(f"{ad} {a}: iç borç ödemeleri tablosu okunamadı")
        elif abs(od["toplam"] - pr["ic_servis"]) > PAY:
            s.append(f"{ad} {a}: sayfa 1 toplam ödeme {od['toplam']:.1f} ≠ sayfa 2 iç borç servisi {pr['ic_servis']:.1f}")
        elif abs(od["piyasa"] + od["kamu"] - od["toplam"]) > PAY:
            s.append(f"{ad} {a}: piyasa + kamu ödemesi toplamı tutmuyor")
    for a in aylar:
        if not any(r.get("ay") == a for r in b.get("takvim") or []):
            s.append(f"{ad}: {a} ihraç takvimi okunamadı")
    return s


def bos_paket():
    return {"aylar": {}, "revizyon": {}, "baski_sayisi": 0, "ihale_takvimi": [], "baskilar": []}


def islenenler(paket):
    """Pakete işlenmiş baskıların ilk ayları. Eski paketlerde 'baskilar' yoktur: kendi baskısı işlenmiş ay = ufuk 1."""
    if paket.get("baskilar"):
        return {b["ilk_ay"] for b in paket["baskilar"]}
    return {a for a, v in (paket.get("aylar") or {}).items() if isinstance(v, dict) and v.get("ufuk") == 1}


def ekle(paket, b):
    """Denetimden geçmiş bir baskıyı pakete işler → yeni paket (girdi değişmez). Baskıların eklenme SIRASI sonucu değiştirmez:
    her ay için en yakın ufuklu baskı, her ayın ihraç takvimi için en yeni baskı geçerlidir. Aynı dönemin baskısı
    zaten işlenmişse paket olduğu gibi döner (HMB bir baskıyı düzeltip yeniden yüklerse paket baştan kurulur)."""
    ilk = b["aylar"][0]
    if ilk in islenenler(paket):
        return paket
    p = copy.deepcopy(paket)
    p.setdefault("baskilar", [])
    if not p["baskilar"]:                 # eski paket: işlenmiş baskıların listesini kayıtlardan kur
        p["baskilar"] = [{"ilk_ay": a, "dosya": v.get("kaynak"), "yayin": v.get("yayin")}
                         for a, v in sorted(p.get("aylar", {}).items()) if isinstance(v, dict) and v.get("ufuk") == 1]
    for ufuk, ay in enumerate(b["aylar"], start=1):
        kayit = {"ufuk": ufuk, "kaynak": b["dosya"], "yayin": b["yayin"],
                 "odeme": b["odeme"].get(ay), "program": b["program"].get(ay)}
        rev = p["revizyon"].setdefault(ay, [])
        if not any(r["ufuk"] == ufuk for r in rev):
            rev.append({"ufuk": ufuk, "yayin": b["yayin"], "ihale": kayit["program"].get("ihale") if kayit["program"] else None})
            rev.sort(key=lambda r: -r["ufuk"])            # en eski öngörüden kesine
        if ay not in p["aylar"] or ufuk < p["aylar"][ay]["ufuk"]:
            p["aylar"][ay] = kayit
    # İhraç takvimi: her ay için en yeni baskı geçerli (2. ve 3. ayın takvimi geçicidir; sonraki baskı günceller)
    takvim = list(p.get("ihale_takvimi", []))
    for ay in sorted({r["ay"] for r in b["takvim"]}):
        eldeki = next((r.get("yayin") or "" for r in takvim if r["ay"] == ay), None)
        if eldeki is None or (b["yayin"] or "") > eldeki:
            takvim = [r for r in takvim if r["ay"] != ay] + [dict(r, kaynak=b["dosya"], yayin=b["yayin"]) for r in b["takvim"] if r["ay"] == ay]
    p["ihale_takvimi"] = sorted(takvim, key=lambda r: (r["ihale"], r["itfa"], r["ay"], r.get("senet", ""), r.get("vade", "")))
    p["baskilar"] = sorted(p["baskilar"] + [{"ilk_ay": ilk, "dosya": b["dosya"], "yayin": b["yayin"]}], key=lambda x: x["ilk_ay"])
    p["baski_sayisi"] = len(p["baskilar"])
    p["aylar"] = dict(sorted(p["aylar"].items()))
    p["revizyon"] = dict(sorted(p["revizyon"].items()))
    return {k: p[k] for k in ("aylar", "revizyon", "baski_sayisi", "ihale_takvimi", "baskilar")}


def kur(baskilar):
    """Baskı listesinden paketi baştan kurar (ekle'nin art arda uygulanması)."""
    p = bos_paket()
    for b in sorted(baskilar, key=lambda b: (b["aylar"][0], b["dosya"])):
        p = ekle(p, b)
    return p


def geriye_gidis(eski, yeni):
    """Yeni paket eskisinden bilgi kaybediyorsa nedenleri (boş liste = kayıp yok)."""
    s = []
    for a, v in (eski.get("aylar") or {}).items():
        if a not in yeni["aylar"]:
            s.append(f"{a} yeni pakette yok")
        elif isinstance(v, dict) and yeni["aylar"][a]["ufuk"] > v.get("ufuk", 9):
            s.append(f"{a} kesin programdan öngörüye dönüyor")
    eksik = islenenler(eski) - islenenler(yeni)
    if eksik:
        s.append("işlenmiş baskılar kayboluyor: " + ", ".join(sorted(eksik)))
    # İhraç takvimi: geçici takvim kesinleşince birkaç satır azalabilir (Aralık 2026: öngörüde 4, kesin baskıda 3 satır);
    # bir ayın takviminin bütünüyle kaybolması ya da toplamın belirgin düşmesi ise kayıptır.
    e_t, y_t = eski.get("ihale_takvimi") or [], yeni["ihale_takvimi"]
    kayip = sorted({r["ay"] for r in e_t} - {r["ay"] for r in y_t})
    if kayip:
        s.append("ihraç takvimi kayboluyor: " + ", ".join(kayip))
    if len(y_t) < len(e_t) * 0.9 and len(e_t) - len(y_t) > 5:
        s.append(f"ihraç takvimi {len(e_t)} satırdan {len(y_t)} satıra düşüyor")
    return s


def yaz(paket, yol=None):
    """Paketi dosyaya yazar (önce geçici dosya, sonra yer değiştirme: yarım dosya kalmaz)."""
    yol = Path(yol or OUT)
    gecici = yol.with_suffix(".json.yeni")
    gecici.write_text(json.dumps(paket, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(gecici, yol)


def ozet_yaz(paket):
    print(f"{paket['baski_sayisi']} baskı → {len(paket['aylar'])} ay · ihraç takvimi {len(paket['ihale_takvimi'])} satır "
          f"({len({r['ay'] for r in paket['ihale_takvimi']})} ay)")
    for ay, r in sorted(paket["aylar"].items()):
        p, o = r["program"] or {}, r["odeme"] or {}
        print(f"  {ay}  ufuk={r['ufuk']}  ihale={p.get('ihale', '—'):>6}  servis={p.get('ic_servis', '—'):>6}"
              f"  ödeme(piyasa/kamu)={o.get('piyasa', '—')}/{o.get('kamu', '—')}  ← {r['kaynak'][:24]}")


def main(argv=None):
    arg = sys.argv[1:] if argv is None else argv
    baskilar, sorunlar = [], []
    for f in sorted(PDF_DIR.glob("*.pdf")):
        try:
            b = baski_oku(f)
            s = denetle(b)
        except BaskiHatasi as e:
            b, s = None, [str(e)]
        if s:
            sorunlar += s
        else:
            baskilar.append(b)
    for s in sorunlar:
        print("UYARI:", s, file=sys.stderr)
    if not baskilar:
        print("HATA: pdf/ klasöründe işlenebilir baskı yok — YAZILMADI")
        return 1
    paket = kur(baskilar)
    ozet_yaz(paket)
    zorla = "--zorla" in arg
    if sorunlar and not zorla:
        print(f"HATA: {len(sorunlar)} baskı sorunu var — YAZILMADI (bile bile yazmak için --zorla)")
        return 1
    try:
        eski = json.loads(OUT.read_text(encoding="utf-8"))
    except FileNotFoundError:
        eski = {}
    geri = geriye_gidis(eski, paket)
    if geri and not zorla:
        print("HATA: GERİYE GİDEN paket — YAZILMADI: " + "; ".join(geri[:4])
              + " (pdf/ klasörü eksik olabilir: yeni baskılar bulutta indirilir, buraya gelmez → önce program_cek.py --arsiv; "
                "bile bile yazmak için --zorla)")
        return 1
    if "--kuru" in arg:
        print("(kuru koşu: yazılmadı)")
        return 0
    yaz(paket)
    print(f"yazıldı: {OUT.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
