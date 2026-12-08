"""
Özkaynak değişim tablosundan "gerçeğe uygun değer farkı diğer kapsamlı gelire yansıtılan finansal varlıkların birikmiş
yeniden değerleme ve/veya sınıflandırma kazançları/kayıpları" (SH birikmiş değerleme farkı) — banka × dönem.
====================================================================================================================
Bu tutar bilançoda ayrı satır değildir: 16.4 "kâr veya zararda yeniden sınıflandırılacak birikmiş diğer kapsamlı gelirler"
toplamının üç bileşeninden biridir ve yalnız özkaynak değişim tablosunun sütununda yazar. Vergi sonrasıdır.

Kaynak: yüklenmiş solo rapor PDF'leri (PDF_ISLENDI/kap/yuklenen + PDF_ISLENDI/diger) ve yalnız bu tablo için KAP'tan
indirilenler (PDF_ISLENDI/kap/ek — arşivde PDF'i olmayan eski dönemler; veritabanına yüklenmez). Her rapordan iki satır okunur:
cari dönemin ve bir yıl öncesinin "Dönem Sonu Bakiyesi".

YA HEP YA HİÇ (satır bazında) — okunan satır ancak şu üçü birden tutarsa kaydedilir:
  • satırın son sayısı (toplam özkaynak) veritabanındaki bilanço özkaynağını tutar (birim: bin ya da milyon TL, buradan bulunur);
  • art arda üç sütunun toplamı bilanço 16.4'ü tutar (yabancı para çevrim farkı + SH + diğer);
  • onlardan önceki üç sütunun toplamı bilanço 16.3'ü tutar (yeniden sınıflandırılmayacaklar).
Tutmayan satır yazılmaz; o banka-dönem sitede boş kalır (tahmin yok).

Çıktı: sh_deger.json — {"deger": {banka: {dönem: bin TL}}, "kaynak": {banka: {dönem: dosya}}}. Var olan kayıt silinmez;
yeni okuma eskisinden farklıysa uyarı basılır ve eskisi korunur (--zorla ile değişir).

Kullanım:  python3 "banka kar/ozkaynak_cek.py" [--hepsi] [--banka X] [--ayrinti] [--zorla]
"""
import glob
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

DIR = Path(__file__).parent
CIKTI = DIR / "sh_deger.json"
SAYI = re.compile(r"^\(?-?\d{1,3}(?:[.,\s]\d{3})*\)?$|^\(?-?\d+\)?$")
BOS = {"-", "–", "—", "--", "0", "(-)"}


def kok_bul():
    adaylar = sorted(glob.glob(os.path.expanduser("~/cowork/*/banka_dashboard/data/banka.db")), key=os.path.getmtime)
    ortam = os.environ.get("BANKA_DB")
    db = ortam if ortam and os.path.exists(ortam) else (adaylar[-1] if adaylar else None)
    return (Path(db), Path(db).parents[2]) if db else (None, None)


def norm(s):
    """Küçük harf + Türkçe harfler sadeleştirilmiş (ı→i, ş→s, ö→o …) — etiket karşılaştırması için."""
    s = s.replace("İ", "i").replace("I", "i").lower().replace("i̇", "i")
    return s.translate(str.maketrans("ışğüöçâîû", "isguocaiu"))


def sayi(tok):
    t = tok.strip()
    if t in BOS:
        return 0.0
    if not SAYI.match(t):
        return None
    eksi = t.startswith("(") or t.startswith("-")
    v = float(re.sub(r"[^\d]", "", t) or 0)
    return -v if eksi else v


def onceki_yil(p):
    return f"{int(p[:4]) - 1}{p[4:]}"


ROMA = {"X": 10, "XI": 11, "XII": 12, "XIII": 13, "XIV": 14, "XV": 15, "XVI": 16, "XVII": 17, "XVIII": 18}


def hedefler(c, banka, donem):
    """Veritabanından denetim değerleri (bin TL): özkaynak toplamı ve altındaki .3 / .4 satırları (kodla bulunur —
    etiketler PDF'ten kırpık gelebiliyor). Katılım bankalarında özkaynak XV'tir."""
    out, n = {}, None
    for code, lab, tot in c.execute("select code, label, total from fin_rows where bank=? and period=? and stmt='BS' and section='L' order by ord", (banka, donem)):
        code = (code or "").strip().rstrip(".")
        if code in ROMA and "ozkaynaklar" in norm(lab or "") and tot is not None:
            out["ozk"], n = tot, ROMA[code]
        elif n and tot is not None and code == f"{n}.3":
            out["k3"] = tot
        elif n and tot is not None and code == f"{n}.4":
            out["k4"] = tot
    return out


def satirlar(pdf):
    """PDF'in özkaynak değişim tablosu sayfalarındaki bütün sayı satırları → [[sayılar], ...] (en az 13 sayı).
    Etikete bakılmaz (etiket kırpık ya da sayılardan ayrı satırda olabiliyor); doğru satırı coz() denetimle seçer.
    Tablo dikey yazılmış olabilir: sözcükler hem y'ye hem x'e göre kümelenir, iki okuma yönü de denenir."""
    import fitz
    out = []
    try:
        d = fitz.open(pdf)
    except Exception:
        return out
    for i, sayfa in enumerate(d):
        if i > 70:
            break
        try:
            kelimeler = sayfa.get_text("words")
        except Exception:
            continue
        duz = norm(" ".join(w[4] for w in kelimeler))
        if "ozkaynak" not in duz or "bakiye" not in duz or len(kelimeler) < 120:
            continue
        for eksen in (0, 1):
            orta = lambda k: (k[1] + k[3]) / 2 if eksen == 0 else (k[0] + k[2]) / 2
            sirali = sorted(kelimeler, key=orta)
            kume, son = [], None
            for k in sirali:
                if son is None or orta(k) - son > 2.0:
                    kume.append([])
                kume[-1].append(k)
                son = orta(k)
            for satir in kume:
                satir.sort(key=lambda k: k[0] if eksen == 0 else k[1])
                s = [v for v in (sayi(k[4]) for k in satir) if v is not None]
                if len(s) >= 12:
                    out.append(s)
                    out.append(s[::-1])
    return out


def coz(s, h):
    """Satır + denetim değerleri → SH birikmiş değerleme farkı (bin TL) ya da None.
    Sütun düzeni (BDDK): ödenmiş sermaye, ihraç primi, iptal kârı, diğer sermaye yedekleri, [3 sütun: yeniden
    sınıflandırılmayacak], [3 sütun: yeniden sınıflandırılacak = çevrim farkı, SH, diğer], kâr yedekleri, geçmiş dönem
    K/Z, dönem net K/Z, (azınlık hariç toplam, azınlık), toplam özkaynak."""
    if not h or "ozk" not in h or not s or not h["ozk"]:
        return None
    for olcek in (1.0, 1000.0):
        pay = max(2.0, 2.0 * olcek)
        for son in range(len(s) - 1, max(len(s) - 4, 10), -1):      # son sayı toplam özkaynak (ardında dipnot numarası kalabilir)
            if abs(s[son] * olcek - h["ozk"]) > pay:
                continue
            for ek in (4, 6):
                i = son - ek - 2      # yeniden sınıflandırılacak üçlüsünün ilk sütunu
                # sütunlar toplamı = toplam özkaynak. Sermaye sütunları 4'tür; kimi banka (İş Bankası) iptal kârları sütununu
                # basmaz (3) — o düzen yalnız 16.3 ve 16.4 denetimlerinin ikisi de yapılabiliyorsa kabul edilir.
                if not any(i - (sermaye + 3) >= 0 and abs(sum(s[i - (sermaye + 3):son - (ek - 4)]) * olcek - h["ozk"]) <= pay * 4
                           for sermaye in ((4, 3) if "k3" in h and "k4" in h else (4,))):
                    continue
                if "k4" in h and abs(sum(s[i:i + 3]) * olcek - h["k4"]) > pay * 1.5:
                    continue
                if "k3" in h and abs(sum(s[i - 3:i]) * olcek - h["k3"]) > pay * 1.5:
                    continue
                return round(s[i + 1] * olcek, 1)
    return None


def dosyalar(kok, c):
    """→ [(banka, dönem, yol)]; ad eşlemesi yükleme kaydından."""
    kayit = {}
    for ad, b, p in c.execute("select file_name, bank, period from uploads where basis='solo' and bank is not null and period is not null order by id"):
        kayit[ad] = (b, p)
    out = []
    for yol in sorted(glob.glob(str(kok / "PDF_ISLENDI" / "kap" / "yuklenen" / "*.pdf")) + glob.glob(str(kok / "PDF_ISLENDI" / "kap" / "ek" / "*.pdf"))
                      + glob.glob(str(kok / "PDF_ISLENDI" / "diger" / "*.pdf"))):
        ad = os.path.basename(yol)
        m = re.match(r"(.+?)_(\d{4}Q\d)_KAP", ad)
        if m:
            out.append((m[1], m[2], yol))
            continue
        e = kayit.get(ad) or kayit.get(re.sub(r"^\(\d+\)", "", ad))
        if e:
            out.append((e[0], e[1], yol))
    return out


def guncelle(hepsi=False, banka=None, ayrinti=False, zorla=False, sessiz=False):
    db, kok = kok_bul()
    if not db:
        if not sessiz:
            print("SH değerleme farkı: kaynak veritabanı yok — atlandı")
        return None
    onceki = json.loads(CIKTI.read_text(encoding="utf-8")) if CIKTI.exists() else {"deger": {}, "kaynak": {}, "denenen": []}
    deger, kaynak, denenen = onceki["deger"], onceki["kaynak"], set(onceki.get("denenen", []))
    c = sqlite3.connect(str(db))
    yeni = fark = 0
    okunamayan = []
    for b, p, yol in dosyalar(kok, c):
        ad = os.path.basename(yol)
        if banka and b not in banka:
            continue
        if not hepsi and (ad in denenen or (p in deger.get(b, {}) and onceki_yil(p) in deger.get(b, {}))):
            continue
        denenen.add(ad)
        S = satirlar(yol)
        bulundu = False
        for q in (p, onceki_yil(p)):
            h = hedefler(c, b, q)
            v = next((x for x in (coz(s, h) for s in S) if x is not None), None)
            if v is None:
                continue
            bulundu = bulundu or q == p
            eski = deger.get(b, {}).get(q)
            if eski is None or (zorla and eski != v):
                deger.setdefault(b, {})[q] = v
                kaynak.setdefault(b, {})[q] = ad
                yeni += 1
            elif abs(eski - v) > 2000:
                fark += 1
                print(f"  UYARI {b} {q}: kayıtta {eski:,.0f}, {ad} dosyasında {v:,.0f} — kayıt korundu")
        if not bulundu:
            okunamayan.append(f"{b} {p}")
            if ayrinti:
                print(f"  okunamadı: {b} {p} ({ad}) — {len(S)} satır bulundu; denetim: {hedefler(c, b, p)}")
                for s in S[:4]:
                    print("     ", s)
    paket = {"deger": {b: dict(sorted(v.items())) for b, v in sorted(deger.items())},
             "kaynak": {b: dict(sorted(v.items())) for b, v in sorted(kaynak.items())}, "denenen": sorted(denenen)}
    if yeni or paket != onceki:
        gecici = CIKTI.with_suffix(".tmp")
        gecici.write_text(json.dumps(paket, ensure_ascii=False, indent=0), encoding="utf-8")
        gecici.replace(CIKTI)
    if not sessiz or yeni or fark:
        print(f"SH değerleme farkı: {sum(len(v) for v in deger.values())} banka-dönem kayıtlı · bu koşuda {yeni} yeni"
              + (f" · {len(okunamayan)} rapor okunamadı" if okunamayan else "") + (f" · {fark} uyuşmazlık" if fark else ""))
    return paket


if __name__ == "__main__":
    a = sys.argv[1:]
    bk = a[a.index("--banka") + 1:] if "--banka" in a else None
    if bk:
        bk = [x for x in bk if not x.startswith("--")]
    guncelle(hepsi="--hepsi" in a, banka=bk, ayrinti="--ayrinti" in a, zorla="--zorla" in a)
