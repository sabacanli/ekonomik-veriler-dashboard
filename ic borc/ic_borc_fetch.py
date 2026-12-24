"""
İç Borç Stoku — kâğıt türlerine göre (HMB "Merkezi Yönetim İç Borç Stoku DİBS Listesi").
=========================================================================================
Kaynak: HMB Kamu Finansmanı İstatistikleri sayfası (WordPress API). Dosya adı kökü sabittir
("Merkezi_Yonetim_Ic_Borc_Stoku_DIBS_Listesi-…xlsx"); güncel adres her koşuda sayfadan bulunur.

Dosya yapısı: yıl başına bir sayfa. İçinde bulunulan yılın sayfası SON yayımlanan tarihi ("(27 Kasım 2026 itibarıyla)"),
önceki yılların sayfaları o yılın son haftasını gösterir. Her sayfada bölüm başlıkları (kâğıt türü), altında ISIN satırı
(F sütunu: yazılı değer, TL) ve onun ihraç dilimleri (valör, itfa, ihraç tipi, tutar) vardır. Toplam satırı YOKTUR:
tür toplamı, pay, kâğıt sayısı ve yazılı değer ağırlıklı kalan vade burada hesaplanır.

Tutarlar yazılı (nominal) değerdir; döviz ve altın cinsi kâğıtlar dosyada TL karşılığıyla yer alır.
Kalan vade = (itfa − tablo tarihi) gün / 365, yazılı değerle ağırlıklı. İtfa tarihi ihraç dilimi satırından, dilimi
olmayan kâğıtta ISIN kodundan (4–9. karakterler: GGAAYY) okunur.

Çıktı: ic_borc.json — {"anlik": [{tarih, toplam, vade, kagit, yil12, turler: [...]}, …], "kagitlar": [son tablonun ISIN listesi]}
"anlik" birikir: dosyadaki yıl sonları + bugüne dek görülen her ara tarih (dosya ay içi tarihleri saklamaz; biz saklarız).

YA HEP YA HİÇ: aşağıdaki denetimlerden biri tutmazsa HİÇBİR şey yazılmaz (çıkış 1, önceki dosya durur):
  • her sayfanın tarihi okunur, sayfa adındaki yıla aittir; içinde bulunulan yıl sayfası vardır ve gelecekte değildir;
  • her ISIN biçime uyar, bir bölümün altındadır, tutarı sayıdır; aynı ISIN bir sayfada iki kez geçmez;
  • dilimi olan kâğıtta dilimlerin toplamı ISIN satırını tutar (son tabloda; eski yıllarda bilinen birkaç istisna uyarıdır);
  • itfası tablo tarihinden eski görünen kâğıtlar stokun binde birini aşmaz (itfa, ISIN koduyla tutmazsa uyarı verilir);
  • son tabloda tanınmayan bölüm başlığı yoktur (yeni tür çıkarsa TUR tablosuna eklenmeden yayımlanmaz);
  • yeni tablo öncekinden geriye gitmez (son tarih daha eski olamaz), toplam stok öncekine göre ±%25'ten çok oynamaz,
    kâğıt sayısı 100'ün altına düşmez; geçmiş yıl sonları değişmişse bildirilir (HMB düzeltmesi) ama yazılır.
"""
import datetime as dt
import io
import json
import re
import sys
from pathlib import Path

import requests

HMB_PAGE_API = "https://www.hmb.gov.tr/portal/v2/pages?slug=kamu-finansmani-istatistikleri"
FILE_STEM = "Merkezi_Yonetim_Ic_Borc_Stoku_DIBS_Listesi"
SCRIPT_DIR = Path(__file__).parent
CIKTI = SCRIPT_DIR / "ic_borc.json"

AYLAR = {"ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6, "temmuz": 7, "ağustos": 8, "eylül": 9,
         "ekim": 10, "kasım": 11, "aralık": 12}

# Bölüm başlığı (normalize) → (kimlik, sitede görünen ad, grup). Grup: sabit = sabit faizli TL · degisken = değişken faizli
# ve endeksli TL · doviz = altın ve döviz cinsi · diger = özel tertip (faiz ödemesiz).
TUR = {
    "TL CİNSİ KUPONSUZ SENETLER": ("bono", "Kuponsuz (iskontolu) bono ve tahvil", "sabit"),
    "TL CİNSİ SABİT FAİZLİ KUPONLU SENETLER": ("sabit", "Sabit kuponlu tahvil", "sabit"),
    "KİRA SERTİFİKASI": ("kira_tl", "TL kira sertifikası", "sabit"),
    "TÜFE'YE ENDEKSLİ SENETLER": ("tufe", "TÜFE'ye endeksli tahvil", "degisken"),
    "TL CİNSİ DEĞİŞKEN FAİZLİ KUPONLU SENETLER": ("degisken", "Değişken faizli tahvil", "degisken"),
    "TLREF'E ENDEKSLİ SENETLER": ("tlref", "TLREF'e endeksli tahvil", "degisken"),
    "TLREFK'YE ENDEKSLİ SENETLER": ("tlrefk", "TLREFK'ye endeksli kira sertifikası", "degisken"),
    "GELİRE ENDEKSLİ SENETLER": ("gelir", "Gelire endeksli senet", "degisken"),
    "ALTIN TAHVİLİ": ("altin", "Altın tahvili", "doviz"),
    "ALTINA DAYALI KİRA SERTİFİKASI": ("altin_kira", "Altına dayalı kira sertifikası", "doviz"),
    "ABD DOLARI CİNSİ DEVLET TAHVİLİ": ("usd", "ABD doları cinsi tahvil", "doviz"),
    "ABD DOLARI CİNSİ KİRA SERTİFİKASI": ("usd_kira", "ABD doları cinsi kira sertifikası", "doviz"),
    "AVRO CİNSİ DEVLET TAHVİLİ": ("eur", "Avro cinsi tahvil", "doviz"),
    "AVRO CİNSİ KİRA SERTİFİKASI": ("eur_kira", "Avro cinsi kira sertifikası", "doviz"),
    "AVRO CİNSİ FAİZ ÖDEMESİZ SENETLER": ("ozel_eur", "Özel tertip — faiz ödemesiz (avro)", "doviz"),
    "TL CİNSİ FAİZ ÖDEMESİZ SENETLER": ("ozel_tl", "Özel tertip — faiz ödemesiz (TL)", "diger"),
    "FAİZ ÖDEMESİZ SENETLER": ("ozel", "Özel tertip — faiz ödemesiz", "diger"),
}
ISIN = re.compile(r"TR[A-Z0-9]{10}")
DILIM_TOL = 1.0            # TL — dilim toplamı ile ISIN satırı arasındaki yuvarlama payı
ESKI_ITFA_PAY = 0.001      # itfası tablo tarihinden eski görünen kâğıtların stoktaki payı en çok bu kadar olabilir
OYNAMA = 0.25              # yeni son tablo, önceki son tabloya göre en çok bu oranda değişebilir
EN_AZ_KAGIT = 100


def norm_baslik(s):
    s = re.sub(r"\s+", " ", str(s)).strip().replace("’", "'").replace("`", "'")
    return s.upper() if s.upper() == s else s.replace("i", "İ").upper()


def tarih_oku(metin):
    """'(27 Kasım 2026 itibarıyla)' → date"""
    m = re.search(r"(\d{1,2})\s+([A-Za-zÇĞİÖŞÜçğıöşü]+)\s+(\d{4})", str(metin))
    if not m or m.group(2).lower().replace("I", "ı") not in AYLAR:
        raise ValueError(f"tarih okunamadı: {str(metin)[:60]!r}")
    return dt.date(int(m.group(3)), AYLAR[m.group(2).lower()], int(m.group(1)))


def isin_itfa(kod):
    """ISIN'in 4–9. karakterleri GGAAYY (ör. TRT060127T10 → 06.01.2027). Okunamazsa None."""
    try:
        return dt.date(2000 + int(kod[7:9]), int(kod[5:7]), int(kod[3:5]))
    except ValueError:
        return None


def discover_url():
    r = requests.get(HMB_PAGE_API, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=30)
    r.raise_for_status()
    icerik = r.json()[0]["content"]["rendered"]
    for u in re.findall(r'href="(https://ms\.hmb\.gov\.tr/uploads/\d{4}/\d{2}/[^"]+?\.xlsx)"', icerik):
        if u.rsplit("/", 1)[-1].startswith(FILE_STEM):
            return u
    raise RuntimeError(f"'{FILE_STEM}' linki HMB sayfasında bulunamadı.")


def sayfa_oku(ad, satirlar, son_mu):
    """Bir yıl sayfası → (tarih, [kâğıt…], sorunlar, uyarılar). Kâğıt: {isin, tur, stok, itfa}."""
    sorun, uyari = [], []
    tarih = None
    for r in satirlar[:6]:
        for c in r:
            if isinstance(c, str) and "itibar" in c.lower():
                tarih = tarih_oku(c)
    if tarih is None:
        raise ValueError(f"{ad}: tablo tarihi bulunamadı")
    if str(tarih.year) != str(ad).strip():
        sorun.append(f"{ad}: tablo tarihi {tarih} sayfa adıyla tutmuyor")
    bolum, kagitlar, gorulen = None, [], set()
    for r in satirlar[4:]:
        r = list(r) + [None] * 6
        b = r[1]
        if isinstance(b, str) and b.strip():
            b = b.strip()
            if ISIN.fullmatch(b):
                if bolum is None:
                    sorun.append(f"{ad}: {b} bir bölümün altında değil")
                    continue
                if not isinstance(r[5], (int, float)) or isinstance(r[5], bool) or r[5] < 0:
                    sorun.append(f"{ad}: {b} tutarı sayı değil")
                    continue
                if b in gorulen:
                    sorun.append(f"{ad}: {b} iki kez geçiyor")
                gorulen.add(b)
                kagitlar.append({"isin": b, "bolum": bolum, "stok": float(r[5]), "itfa": r[3].date() if isinstance(r[3], dt.datetime) else None,
                                 "dilim": 0.0, "dilim_n": 0})
            elif b.upper().startswith("ISIN"):
                continue
            elif b.lower().startswith(("soru", "e-posta", "t.c.")):
                break
            elif re.match(r"TR[A-Z0-9]", b) and len(b) <= 14:
                sorun.append(f"{ad}: ISIN biçimine uymayan kod {b!r}")
            else:
                bolum = norm_baslik(b)
        elif kagitlar and isinstance(r[3], dt.datetime) and isinstance(r[5], (int, float)):
            k = kagitlar[-1]
            k["dilim"] += float(r[5])
            k["dilim_n"] += 1
            if k["itfa"] is None:
                k["itfa"] = r[3].date()
            elif k["itfa"] != r[3].date():
                (sorun if son_mu else uyari).append(f"{ad}: {k['isin']} dilimlerinde farklı itfa tarihi")
    toplam = sum(k["stok"] for k in kagitlar)
    eski = 0.0
    for k in kagitlar:
        if k["dilim_n"] and abs(k["dilim"] - k["stok"]) > DILIM_TOL:
            (sorun if son_mu else uyari).append(f"{ad}: {k['isin']} dilim toplamı ISIN satırını tutmuyor ({k['dilim'] - k['stok']:,.0f} TL)")
        koddan = isin_itfa(k["isin"])
        if k["itfa"] is None:
            k["itfa"] = koddan
        elif koddan and koddan != k["itfa"]:      # özel tertip senetlerde kod ihraç dönemini taşıyabilir (ör. TRT311209T18, itfa 2027) — uyarı
            uyari.append(f"{ad}: {k['isin']} itfa tarihi ({k['itfa']}) ISIN koduyla tutmuyor — dosyadaki tarih kullanıldı")
        if k["itfa"] is None:
            sorun.append(f"{ad}: {k['isin']} itfa tarihi bulunamadı")
        elif k["itfa"] < tarih:
            eski += k["stok"]
        if k["bolum"] not in TUR:
            (sorun if son_mu else uyari).append(f"{ad}: tanınmayan bölüm başlığı {k['bolum']!r}")
    if toplam and eski / toplam > ESKI_ITFA_PAY:
        sorun.append(f"{ad}: itfası tablo tarihinden eski kâğıtlar stokun %{100 * eski / toplam:.2f}'i")
    return tarih, kagitlar, sorun, uyari


def ozetle(tarih, kagitlar):
    """Kâğıt listesi → tür tablosu (stok milyar TL, pay %, kalan vade yıl, kâğıt sayısı)."""
    toplam = sum(k["stok"] for k in kagitlar)
    vade = lambda ks: (sum(k["stok"] * max((k["itfa"] - tarih).days, 0) / 365 for k in ks) / sum(k["stok"] for k in ks)) if sum(k["stok"] for k in ks) else None
    turler, sira = [], []
    for k in kagitlar:
        if k["bolum"] not in sira:
            sira.append(k["bolum"])
    for b in sira:
        ks = [k for k in kagitlar if k["bolum"] == b]
        kid, ad, grup = TUR.get(b, ("diger_" + re.sub(r"\W+", "_", b.lower())[:24], b.capitalize(), "diger"))
        s = sum(k["stok"] for k in ks)
        v = vade(ks)
        turler.append({"id": kid, "ad": ad, "grup": grup, "stok": round(s / 1e9, 3), "pay": round(100 * s / toplam, 3),
                       "vade": None if v is None else round(v, 3), "kagit": len(ks)})
    bir_yil = tarih + dt.timedelta(days=365)
    return {"tarih": tarih.isoformat(), "toplam": round(toplam / 1e9, 3), "vade": round(vade(kagitlar), 3), "kagit": len(kagitlar),
            "yil12": round(100 * sum(k["stok"] for k in kagitlar if k["itfa"] <= bir_yil) / toplam, 2), "turler": turler}


def ayristir(icerik, bugun=None):
    """Ham HMB dosyası (bayt) → (anlık tablolar [eskiden yeniye], son tablonun kâğıt listesi, uyarılar). Tutarsızlıkta ValueError."""
    import openpyxl
    bugun = bugun or dt.date.today()
    wb = openpyxl.load_workbook(io.BytesIO(icerik), data_only=True, read_only=True)
    yillar = sorted((int(a.strip()), a) for a in wb.sheetnames if re.fullmatch(r"\s*20\d\d\s*", a))
    if not yillar:
        raise ValueError("yıl sayfası yok")
    son_yil = yillar[-1][0]
    sorun, uyari, tablolar, son_kagit = [], [], [], None
    if [y for y, _ in yillar] != list(range(yillar[0][0], son_yil + 1)):
        sorun.append(f"yıl sayfaları kesintili: {[y for y, _ in yillar]}")
    for yil, ad in yillar:
        satirlar = [tuple(r) for r in wb[ad].iter_rows(values_only=True)]
        tarih, kagitlar, s, u = sayfa_oku(str(yil), satirlar, yil == son_yil)
        sorun += s
        uyari += u
        if not kagitlar:
            sorun.append(f"{yil}: hiç kâğıt okunamadı")
            continue
        tablolar.append(ozetle(tarih, kagitlar))
        if yil == son_yil:
            son_kagit = [{"isin": k["isin"], "tur": TUR.get(k["bolum"], ("diger",))[0], "itfa": k["itfa"].isoformat(), "stok": round(k["stok"] / 1e9, 4)}
                         for k in kagitlar]
            if tarih > bugun:
                sorun.append(f"son tablo gelecekte: {tarih}")
            if son_yil < bugun.year - 1:
                sorun.append(f"son yıl sayfası {son_yil} — dosya eski")
            if len(kagitlar) < EN_AZ_KAGIT:
                sorun.append(f"son tabloda yalnız {len(kagitlar)} kâğıt")
    if sorun:
        raise ValueError("; ".join(sorun[:8]) + (f" … (+{len(sorun) - 8})" if len(sorun) > 8 else ""))
    return tablolar, son_kagit, uyari


def birlestir(onceki, tablolar):
    """Önceki kayıttaki ara tarihleri korur; dosyadan gelen tarihleri yeniler. → (liste, notlar). Geriye gidişte ValueError."""
    notlar = []
    eski = {t["tarih"]: t for t in (onceki or {}).get("anlik", [])}
    yeni = {t["tarih"]: t for t in tablolar}
    if eski:
        e_son, y_son = max(eski), max(yeni)
        if y_son < e_son:
            raise ValueError(f"GERİYE GİDEN veri: dosyanın son tarihi {y_son}, kayıttaki {e_son}")
        o = eski[e_son]["toplam"]
        if o and abs(yeni[y_son]["toplam"] / o - 1) > OYNAMA:
            raise ValueError(f"toplam stok {o:,.1f} → {yeni[y_son]['toplam']:,.1f} milyar TL: ±%{OYNAMA * 100:.0f} sınırı aşıldı")
        for t, v in yeni.items():
            if t in eski and abs(eski[t]["toplam"] - v["toplam"]) > 0.05 and t != y_son:
                notlar.append(f"{t} tablosu değişmiş ({eski[t]['toplam']:,.1f} → {v['toplam']:,.1f} milyar TL) — HMB düzeltmesi")
    eski.update(yeni)
    return [eski[t] for t in sorted(eski)], notlar


def main():
    try:
        url = discover_url()
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=90)
        r.raise_for_status()
        tablolar, kagitlar, uyari = ayristir(r.content)
        onceki = json.loads(CIKTI.read_text(encoding="utf-8")) if CIKTI.exists() else None
        anlik, notlar = birlestir(onceki, tablolar)
    except Exception as e:
        print(f"HATA: İç borç stoku YAZILMADI — {type(e).__name__}: {e}")
        return 1
    for n in notlar + uyari[:6]:
        print("  ~", n)
    son = anlik[-1]
    paket = {"kaynak": url.rsplit("/", 1)[-1], "anlik": anlik, "kagitlar": kagitlar}
    if onceki and onceki.get("anlik") == anlik and onceki.get("kagitlar") == kagitlar:
        print(f"İç borç stoku: değişiklik yok (son tablo {son['tarih']})")
        return 0
    paket["guncelleme"] = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).strftime("%d.%m.%Y %H:%M")
    gecici = CIKTI.with_suffix(".tmp")
    gecici.write_text(json.dumps(paket, ensure_ascii=False, indent=1), encoding="utf-8")
    gecici.replace(CIKTI)
    print(f"İç borç stoku: {son['tarih']} · {son['toplam']:,.1f} milyar TL · {son['kagit']} kâğıt · {len(son['turler'])} tür · "
          f"ortalama kalan vade {son['vade']:.2f} yıl · {len(anlik)} tablo")
    return 0


if __name__ == "__main__":
    sys.exit(main())
