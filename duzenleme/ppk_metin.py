#!/usr/bin/env python3
"""PPK karar metinleri → site/data/ppk_metin.json  (site/ppk-metin.html bu dosyayı okuyup metinleri karşılaştırır)

Para Politikası Kurulu'nun faiz kararı duyuruları ("Faiz Oranlarına İlişkin Basın Duyurusu") Düzenleme Çizelgesi'nin
dizininde zaten vardır (duzenleme/dizin.json). Bu betik her duyurunun PDF'inden paragrafları çıkarır.

  • Kalıcı depo JSON dosyasının kendisidir: önceden işlenmiş toplantı yeniden okunmaz. Bulutta önbellek koşudan koşuya
    taşınmadığı için bu şarttır; yeni toplantının PDF'i aynı koşuda tarama adımının indirdiği kopyadan, yoksa TCMB'den alınır.
  • Paragraflar PDF'in metin bloklarından gelir (PyMuPDF "blocks"); düz metindeki satır kırılmalarından paragraf sınırı
    güvenilir biçimde çıkarılamıyor.
  • Biçim denetiminden geçmeyen metin yayımlanmaz, uyarı yazılır (bozuk bir metin karşılaştırmayı anlamsız kılar).
  • Her toplantının tek satırlık karar özeti Düzenleme Çizelgesi kayıtlarından alınır (duzenleme/olaylar/tcmb_*.json).

Kaynak ve kullanım: TCMB internet sitesi Kullanım Şartları — "Sitede yer alan bilgiler, kaynak gösterilmek suretiyle
yayımlanabilir" (ticari kullanım yazılı izne bağlı). Sayfa her metnin altında resmî kaynağa bağlantı verir.

Kullanım
  python3 duzenleme/ppk_metin.py              yeni toplantıları ekle
  python3 duzenleme/ppk_metin.py --yeniden    hepsini PDF'lerden baştan kur (yerelde, önbellek doluyken)
  python3 duzenleme/ppk_metin.py --denetle    dosya yazma; her toplantının özetini göster
"""
import argparse
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import ortak as O  # noqa: E402

CIKTI = O.KOK.parent / "site" / "data" / "ppk_metin.json"
HAM = O.KOK / "onbellek" / "ham"
# Tam eşleşme ("Kredi Kartı Azami Faiz Oranlarına…" PPK kararı değildir). Değer: ara (olağan dışı) toplantı mı?
BASLIKLAR = {"Faiz Oranlarına İlişkin Basın Duyurusu": False, "Para Politikası Kurulu Ara Toplantı Kararı": True}
UYE_BASLIK = "Toplantıya Katılan Kurul Üyeleri"
ATLA = re.compile(r"^(\d{1,3}|Türkiye Cumhuriyet Merkez Bankası.{0,40}|İdare Merkezi .*|Ulus Altındağ .*|www\.tcmb\.gov\.tr|"
                  r"Para Politikası Kurulu (Ara Toplantı )?Kararı|Faiz Oranlarına İlişkin Basın Duyurusu|İletişim.*)$")
AY = {"Ocak": 1, "Şubat": 2, "Mart": 3, "Nisan": 4, "Mayıs": 5, "Haziran": 6, "Temmuz": 7, "Ağustos": 8, "Eylül": 9, "Ekim": 10,
      "Kasım": 11, "Aralık": 12}


def pdf_al(k):
    yerel = HAM / f"{k['id']}.pdf"
    if yerel.exists() and yerel.stat().st_size > 1000:
        return yerel.read_bytes()
    if not k.get("pdf"):
        raise RuntimeError("PDF adresi yok")
    istek = urllib.request.Request(k["pdf"], headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(istek, timeout=60) as c:
        veri = c.read()
    if not veri.startswith(b"%PDF"):
        raise RuntimeError("indirilen dosya PDF değil")
    return veri


def paragraflar(veri):
    """PDF → (üyeler, [paragraf, …]). Başlık, tarih/sayı satırı, sayfa numarası ve alt bilgi atılır."""
    try:                    # PyMuPDF: yeni sürümlerde adı "pymupdf"; eski "fitz" adı kaldırılacak
        import pymupdf as fitz
    except ImportError:
        import fitz
    belge = fitz.open(stream=veri, filetype="pdf")
    bloklar = []
    for sn, sayfa in enumerate(belge):
        for x0, y0, x1, y1, metin, _no, tur in sayfa.get_text("blocks"):
            t = " ".join(metin.split())
            if tur == 0 and t:
                bloklar.append((sn, round(y0), round(x0), t))
    bloklar.sort()
    metinler = [b[3] for b in bloklar]
    uyeler, govde, durum = "", [], "bas"       # bas → (üye başlığı) → uye → govde
    for t in metinler:
        if ATLA.match(t):
            continue
        if durum == "bas":
            if UYE_BASLIK in t:
                kalan = t.split(UYE_BASLIK, 1)[1].strip()
                if kalan:
                    uyeler, durum = kalan, "govde"
                else:
                    durum = "uye"
                continue
            if re.search(r"Sayı\s*:\s*20\d\d\s*-\s*\d+", t) and len(t) < 80:
                continue
            # Üye listesi olmayan (eski biçimli) duyuru: tarih satırından sonra doğrudan gövde
            durum = "govde"
        elif durum == "uye":
            uyeler, durum = t, "govde"
            continue
        if durum == "govde":
            # sayfa sonunda bölünmüş paragraf: önceki cümle bitmemiş ve bu parça küçük harfle başlıyor
            if govde and not re.search(r"[.!?:;…”\")]$", govde[-1]) and re.match(r"[a-zçğıöşü(]", t):
                govde[-1] += " " + t
            else:
                govde.append(t)
    return uyeler.rstrip(". ").strip(), govde


def denetle(k, uyeler, govde):
    """Biçim denetimi: metin gerçekten bir PPK kararına benziyor mu? Sorun listesi döner (boşsa yayımlanabilir)."""
    sorun = []
    tum = " ".join(govde)
    if len(govde) < 2:
        sorun.append(f"yalnız {len(govde)} paragraf")
    if not re.search(r"Para Politikası Kurulu", tum[:400]):
        sorun.append("ilk paragrafta 'Para Politikası Kurulu' yok")
    if not re.search(r"faiz", tum[:500]):
        sorun.append("ilk paragrafta 'faiz' yok")
    if not (600 <= len(tum) <= 12000):
        sorun.append(f"metin uzunluğu olağan dışı ({len(tum)} karakter)")
    if any(len(p) < 25 for p in govde):
        sorun.append("çok kısa paragraf var: " + " | ".join(p for p in govde if len(p) < 25)[:80])
    if re.search(r"basin@tcmb|www\.tcmb\.gov\.tr|Sayı\s*:\s*20\d\d", tum):
        sorun.append("gövdede başlık/alt bilgi kalıntısı var")
    return sorun


def politika_faizi(govde):
    """Karar metninden politika faizi: [önceki, yeni] (sabitse ikisi aynı). Okunamazsa None.
    Kalıplar: "…repo ihale faiz oranının yüzde 37’den yüzde 36’ya indirilmesine", "…yüzde 8,5’ten yüzde 15 düzeyine
    yükseltilmesine", "…yüzde 17 düzeyinde sabit tutulmasına", "…repo ihale faiz oranını yüzde 42,5’te … sabit tutmuştur"."""
    tum = " ".join(govde)[:900]
    m = re.search(r"bir hafta vadeli repo ihale faiz oran\w*\s+yüzde\s+(\d+(?:,\d+)?)(?:[’'`]\w+)?(?:\s+(?:düzeyinden\s+)?yüzde\s+(\d+(?:,\d+)?))?", tum)
    if not m:
        return None
    a = float(m.group(1).replace(",", "."))
    b = float(m.group(2).replace(",", ".")) if m.group(2) else a
    return [a, b]


def karar_ozetleri():
    """Belge kimliği → {baslik, olay} : Düzenleme Çizelgesi'ndeki 'faiz' konulu kayıt (en önemlisi)."""
    oz = {}
    for f in O.olay_dosyalari():
        if not f.name.startswith("tcmb_"):
            continue
        try:
            kayitlar = json.loads(f.read_text(encoding="utf-8")).get("olaylar", [])
        except Exception:
            continue
        for o in kayitlar:
            for kid in o.get("kaynak", []):
                eski = oz.get(kid)
                puan = (o.get("konu") == "faiz", o.get("onem", 0))
                if eski is None or puan > eski["_p"]:
                    oz[kid] = {"baslik": o["baslik"], "olay": o["id"], "_p": puan}
    return oz


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--yeniden", action="store_true", help="hepsini PDF'lerden baştan kur")
    ap.add_argument("--denetle", action="store_true", help="dosya yazma; özet göster")
    a = ap.parse_args()

    mevcut = {}
    if CIKTI.exists() and not a.yeniden:
        try:
            mevcut = {t["id"]: t for t in json.loads(CIKTI.read_text(encoding="utf-8")).get("toplantilar", [])}
        except Exception as e:
            print(f"  ~ ppk_metin.json okunamadı ({e}) — baştan kurulacak")
    belgeler = sorted((k for k in O.dizin_oku() if k.get("kurum") == "TCMB" and k.get("baslik", "").strip() in BASLIKLAR),
                      key=lambda k: (k.get("tarih") or "", k["id"]))
    ozet = karar_ozetleri()
    toplantilar, yeni, sorunlu = [], 0, []
    for k in belgeler:
        t = mevcut.get(k["id"])
        if t is None:
            try:
                uyeler, govde = paragraflar(pdf_al(k))
                sorun = denetle(k, uyeler, govde)
            except Exception as e:
                uyeler, govde, sorun = "", [], [f"{type(e).__name__}: {e}"]
            if sorun:
                sorunlu.append(f"{k['id']} ({k.get('tarih')}): " + "; ".join(sorun))
                continue
            t = {"id": k["id"], "tarih": k["tarih"], "no": k.get("no", ""), "url": k.get("url", ""), "pdf": k.get("pdf", ""),
                 "uyeler": uyeler, "paragraflar": govde}
            yeni += 1
        o = ozet.get(k["id"])
        t["karar"] = o["baslik"] if o else ""
        t["olay"] = o["olay"] if o else ""
        t["ara"] = BASLIKLAR[k["baslik"].strip()]
        t["faiz"] = politika_faizi(t["paragraflar"])
        toplantilar.append(t)
        if a.denetle:
            print(f"{t['tarih']} {t['id']:13s} {len(t['paragraflar']):2d} paragraf {sum(len(p) for p in t['paragraflar']):5d} kr · "
                  f"üye {len(t['uyeler'].split(',')) if t['uyeler'] else 0} · faiz {t['faiz']} {'ARA ' if t['ara'] else ''}· {t['karar'][:60]}")
    for s in sorunlu:
        print("  ~ ppk: yayımlanmadı —", s)
    if not toplantilar:
        print("  ✗ ppk: hiç toplantı metni yok")
        return 1
    son = toplantilar[-1]
    gt = lambda d: f"{d[8:10]}.{d[5:7]}.{d[:4]}"
    veri = {
        "updated": datetime.now(timezone(timedelta(hours=3))).strftime("%d.%m.%Y %H:%M"),
        "ozet_html": (f"Para Politikası Kurulu'nun <b>{gt(toplantilar[0]['tarih'])}</b> tarihinden bugüne <b>{len(toplantilar)} faiz kararı</b> "
                      f"metni; her biri bir önceki toplantıyla karşılaştırılır, değişen ifadeler renkle gösterilir. "
                      f"Son toplantı <b>{gt(son['tarih'])}</b>" + (f": {son['karar']}." if son["karar"] else ".")),
        "toplantilar": toplantilar,
    }
    if a.denetle:
        print(f"\n{len(toplantilar)} toplantı ({yeni} yeni okundu) · {len(sorunlu)} sorunlu")
        return 0
    # Çapraz denetim: metinden okunan faiz, çizelgedeki karar özetiyle ve bir önceki toplantıyla tutuyor mu?
    onceki = None
    for t in toplantilar:
        f = t["faiz"]
        if f is None:
            print(f"  ~ ppk: {t['id']} ({t['tarih']}) metninden politika faizi okunamadı")
            continue
        sayilar = [float(x.replace(",", ".")) for x in re.findall(r"%(\d+(?:,\d+)?)", t["karar"])]
        if t["karar"].startswith("Politika faizi") and sayilar and sayilar[-1 if len(sayilar) > 1 else 0] != f[1] and f[1] not in sayilar[:2]:
            print(f"  ~ ppk: {t['id']} metindeki faiz {f} karar özetiyle tutmuyor: {t['karar']}")
        if onceki is not None and abs(onceki - f[0]) > 1e-9:
            print(f"  ~ ppk: {t['id']} ({t['tarih']}) önceki toplantının faizi {onceki}, bu metinde başlangıç {f[0]}")
        onceki = f[1]
    eski = None
    if CIKTI.exists():
        try:
            eski = json.loads(CIKTI.read_text(encoding="utf-8"))
        except Exception:
            pass
    if eski and eski.get("toplantilar") == toplantilar:        # değişiklik yoksa dosyaya dokunma (boş commit üretmesin)
        print(f"  ✓ ppk_metin.json güncel ({len(toplantilar)} toplantı)")
        return 0
    CIKTI.write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
    print(f"  ✓ ppk_metin.json ({len(toplantilar)} toplantı, {yeni} yeni)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
