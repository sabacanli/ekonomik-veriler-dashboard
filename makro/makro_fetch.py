#!/usr/bin/env python3
"""Makro Görünüm tablosunun ek serileri (bültendeki ve Finans Gündemi sayfasındaki tablo; 29.12.2026).

İki bölüm, ayrı kaynak:
  tr   — EVDS (anahtar: EVDS_API_KEY): çekirdek TÜFE (C göstergesi) ve Yİ-ÜFE endeksleri, ihracat, ithalat (TÜİK, genel
         ticaret sistemi, bin USD), turizm geliri (TÜİK, bin USD) — aylık; brüt dış borç stoku (milyon USD) — üç aylık.
  abd  — FRED (St. Louis Fed, anahtarsız CSV): TÜFE ve çekirdek TÜFE (mevsim düzeltmesiz endeks), PCE ve çekirdek PCE
         fiyat endeksi, işsizlik oranı, perakende satışlar, tarım dışı istihdam — aylık; reel GSYH (çeyreklik
         yıllıklandırılmış ve yıllık değişim) — üç aylık; Fed politika faizi hedef aralığının üst sınırı — günlük.

Ham düzeyler yazılır; yıllık değişim ve 12 aylık toplam site_export.build_makro'da hesaplanır.
Çıktı: makro.json  {"guncelleme", "tr": {...}, "abd": {...}}

YA HEP YA HİÇ (bölüm bölüm): bir bölüm denetimden geçmezse O BÖLÜM önceki dosyadaki hâliyle kalır, öbürü yenilenir ve
çıkış 1 olur. Hiç yazılmamış bir bölüm çekilemezse dosya yazılmaz. Denetimler:
  • her seri dolu gelir; aylık/çeyreklik dizide boşluk yok; ileri tarihli veri yok; son gözlem olağan gecikmeden eski değil;
  • değerler akla yatkın aralıkta; hiçbir seri önceki dosyadaki son döneminden geriye gitmez.
Kullanım: makro_fetch.py [--kuru] [--yalniz tr|abd]
"""
import argparse
import csv
import datetime as dt
import io
import json
import os
import sys
import time
from pathlib import Path

import requests

BASE_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"
FRED_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
KEY = os.environ.get("EVDS_API_KEY") or os.environ.get("TCMB_API_KEY")
OUT = Path(__file__).parent / "makro.json"
UA = {"User-Agent": "Mozilla/5.0"}
BAS_YIL = 2022          # tablo son iki yılı kullanır; daha eskide EVDS dış ticaret serisinde bozuk aylar var (ör. Temmuz 2017)

# ad: (kod, sıklık, en küçük, en büyük, son dönemin sonundan bugüne en çok kaç gün)
TR = {
    "cekirdek_c": ("TP.FE25.OKTG04", "aylik", 1, 100000, 50),
    "yiufe": ("TP.YURTICIUFE.BE36", "aylik", 1, 1000000, 50),
    "ihracat": ("TP.IHRACATBEC.9999", "aylik", 5e6, 60e6, 80),
    "ithalat": ("TP.ITHALATBEC.9999", "aylik", 8e6, 80e6, 80),
    "turizm": ("TP.TURIZMGELGIT.GK178635", "aylik", 0, 20e6, 150),          # TÜİK üç ayda bir, aylık kırılımla yayımlar
    "dis_borc": ("TP.BRUTDBORCLU.G1", "ceyrek", 200000, 1500000, 200),
}
ABD = {
    "tufe": ("CPIAUCNS", "aylik", 100, 1000, 80),
    "cekirdek": ("CPILFENS", "aylik", 100, 1000, 80),
    "pce": ("PCEPI", "aylik", 50, 500, 100),
    "cekirdek_pce": ("PCEPILFE", "aylik", 50, 500, 100),
    "issizlik": ("UNRATE", "aylik", 1, 20, 80),
    "perakende": ("RSAFS", "aylik", 200000, 3000000, 80),
    "istihdam": ("PAYEMS", "aylik", 100000, 300000, 80),
    "gsyh_ceyreklik": ("A191RL1Q225SBEA", "ceyrek", -40, 40, 150),
    "gsyh_yillik": ("A191RO1Q156NBEA", "ceyrek", -15, 20, 150),
    "fed_ust": ("DFEDTARU", "gunluk", 0, 25, 12),
}
BOLUMLER = {"tr": TR, "abd": ABD}
# Kaynakta bozuk olduğu bilinen gözlemler: aralık dışı gelirse BOŞ yazılır (o ayı içeren 12 aylık toplamlar da boş kalır).
# EVDS, Ekim 2024 ihracatını 0,26 milyar USD veriyor (komşu aylar 22–23 milyar; TÜİK'in açıkladığı ~23,5). Kaynak düzeltirse
# değer aralığa girer ve kendiliğinden kullanılır. Listede olmayan aralık dışı değer hatadır.
BILINEN_BOZUK = {"ihracat": {"2024-10-01"}}


def bugun_tarih():
    return dt.date.today()


def evds(kod, bas, son):
    """EVDS isteği (3 deneme) → [(Tarih metni, değer)]. 200 koduyla boş yanıt da hatadır."""
    url = f"{BASE_URL}/series={kod}&startDate={bas}&endDate={son}&type=json"
    for d in range(3):
        try:
            r = requests.get(url, headers={"key": KEY, **UA}, timeout=60)
            r.raise_for_status()
            items = r.json().get("items") or []
            if not items:
                raise ValueError(f"EVDS boş yanıt verdi ({kod})")
            alan = kod.replace(".", "_")
            return [(it["Tarih"], float(it[alan])) for it in items if it.get(alan) not in (None, "", "ND")]
        except Exception as e:
            if d == 2:
                raise
            print(f"  EVDS deneme {d + 1} hatası ({type(e).__name__}) — yeniden")
            time.sleep(5 * (d + 1))


def fred(kod):
    """FRED CSV (3 deneme) → [(YYYY-MM-DD, değer)]. '.' boş gözlemdir, atlanır."""
    for d in range(3):
        try:
            r = requests.get(FRED_URL, params={"id": kod}, timeout=60)      # tarayıcı kimliğiyle değil, olduğu gibi: FRED öylesini bekletiyor
            r.raise_for_status()
            satirlar = list(csv.reader(io.StringIO(r.text)))
            if len(satirlar) < 3 or len(satirlar[0]) != 2 or satirlar[0][1].strip() != kod:
                raise ValueError(f"FRED beklenmeyen yanıt verdi ({kod})")
            return [(t, float(v)) for t, v in satirlar[1:] if v not in ("", ".")]
        except Exception as e:
            if d == 2:
                raise
            print(f"  FRED deneme {d + 1} hatası ({type(e).__name__}) — yeniden")
            time.sleep(5 * (d + 1))


def donem(metin, siklik):
    """Kaynağın tarih metni → dönem başı ISO tarihi (aylık: ayın 1'i; çeyrek: çeyreğin İLK ayının 1'i; günlük: o gün)."""
    m = str(metin).strip()
    if siklik == "gunluk":
        return dt.date.fromisoformat(m[:10])
    if "Q" in m:                                    # EVDS çeyrek: 2026-Q3
        y, q = m.split("-Q")
        return dt.date(int(y), int(q) * 3 - 2, 1)
    p = m.split("-")
    if len(p) == 2:                                 # EVDS aylık: 2026-11
        return dt.date(int(p[0]), int(p[1]), 1)
    return dt.date.fromisoformat(m[:10]).replace(day=1)


def denetle(ad, seri, siklik, alt, ust, gecikme, bugun):
    """seri: [(date, değer)] → sıralı, boşluksuz, akla yatkın, güncel değilse ValueError."""
    if len(seri) < {"aylik": 30, "ceyrek": 10}.get(siklik, 200):
        raise ValueError(f"{ad}: yeterli gözlem yok ({len(seri)})")
    g = [t for t, _ in seri]
    if g != sorted(set(g)):
        raise ValueError(f"{ad}: tarihler sıralı değil ya da yineleniyor")
    if g[-1] > bugun:
        raise ValueError(f"{ad}: ileri tarihli veri ({g[-1]})")
    adim = {"aylik": 1, "ceyrek": 3}.get(siklik)
    if adim:
        for a, b in zip(g, g[1:]):                   # doldur() eksik dönemi boş gözlemle tamamlar; burada dizi kesintisiz olmalı
            if (b.year * 12 + b.month) - (a.year * 12 + a.month) != adim:
                raise ValueError(f"{ad}: dizide boşluk ({a:%m.%Y} → {b:%m.%Y})")
        y, m = divmod(g[-1].year * 12 + g[-1].month - 1 + adim, 12)
        donem_sonu = dt.date(y, m + 1, 1) - dt.timedelta(days=1)
    else:
        donem_sonu = g[-1]
    if (bugun - donem_sonu).days > gecikme:
        raise ValueError(f"{ad}: seri bayat — son dönem {g[-1]:%d.%m.%Y} ({(bugun - donem_sonu).days} gün)")
    kotu = [(t, v) for t, v in seri if v is not None and not (alt <= v <= ust)]
    if kotu:
        raise ValueError(f"{ad}: akıl dışı değer {kotu[-1][0]:%m.%Y} = {kotu[-1][1]}")
    if seri[-1][1] is None or sum(v is None for _, v in seri) > 2:
        raise ValueError(f"{ad}: boş gözlem son dönemde ya da ikiden çok")


def doldur(seri, siklik):
    """Kaynağın hiç yayımlamadığı dönem (ör. ABD'de Ekim 2025 TÜFE'si: kamu kapanması) boş gözlemle tamamlanır;
    kaç boşa izin verildiğine denetle() bakar."""
    adim = {"aylik": 1, "ceyrek": 3}.get(siklik)
    if not adim or not seri:
        return seri
    var, out = dict(seri), []
    k, son = seri[0][0].year * 12 + seri[0][0].month - 1, seri[-1][0].year * 12 + seri[-1][0].month - 1
    while k <= son:
        t = dt.date(k // 12, k % 12 + 1, 1)
        out.append((t, var.get(t)))
        k += adim
    return out


def bolum_cek(bolum, bugun):
    tanim, out = BOLUMLER[bolum], {}
    bas, son = f"01-01-{BAS_YIL}", bugun.strftime("%d-%m-%Y")
    for ad, (kod, siklik, alt, ust, gecikme) in tanim.items():
        ham = evds(kod, bas, son) if bolum == "tr" else fred(kod)
        seri = sorted((donem(t, siklik), v) for t, v in ham)
        seri = [(t, None if t.isoformat() in BILINEN_BOZUK.get(ad, ()) and not (alt <= v <= ust) else v) for t, v in seri if t.year >= BAS_YIL]
        seri = doldur(seri, siklik)
        for t, v in seri:
            if v is None:
                print(f"  ~ {bolum}.{ad}: {t:%m.%Y} kaynakta yok ya da bozuk — boş yazıldı")
        denetle(ad, seri, siklik, alt, ust, gecikme, bugun)
        out[ad] = {"siklik": siklik, "kod": kod, "t": [t.isoformat() for t, _ in seri], "d": [v for _, v in seri]}
        print(f"  {bolum}.{ad:15s} {seri[-1][0]:%d.%m.%Y}  {seri[-1][1]:,.2f}  ({len(seri)} gözlem)")
        time.sleep(0.4)
    return out


def geri_gitmez(bolum, yeni, eski):
    for ad, s in yeni.items():
        e = (eski or {}).get(ad)
        if e and e.get("t") and s["t"][-1] < e["t"][-1]:
            raise ValueError(f"{bolum}.{ad}: yeni serinin son dönemi ({s['t'][-1]}) önceki dosyadan ({e['t'][-1]}) eski")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kuru", action="store_true", help="çek ve denetle, dosyaya yazma")
    ap.add_argument("--yalniz", choices=list(BOLUMLER))
    a = ap.parse_args()
    bugun = bugun_tarih()
    try:
        onceki = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    except Exception as e:
        print(f"  UYARI: önceki {OUT.name} okunamadı ({type(e).__name__}) — sıfırdan kurulacak")
        onceki = {}
    yeni, dusen = dict(onceki), []
    for bolum in ([a.yalniz] if a.yalniz else list(BOLUMLER)):
        print(f"{bolum} bölümü çekiliyor...")
        try:
            if bolum == "tr" and not KEY:
                raise ValueError("EVDS_API_KEY tanımlı değil")
            b = bolum_cek(bolum, bugun)
            geri_gitmez(bolum, b, onceki.get(bolum))
            yeni[bolum] = b
            print(f"  ✓ {bolum}")
        except Exception as e:
            dusen.append(bolum)
            print(f"  ✗ {bolum}: {type(e).__name__}: {e} — bölüm önceki hâliyle kalır", file=sys.stderr)
    eksik = [b for b in BOLUMLER if b not in yeni]
    if eksik:
        print(f"HATA: {', '.join(eksik)} bölümü hiç çekilemedi — dosya YAZILMADI", file=sys.stderr)
        sys.exit(1)
    if a.kuru:
        print("Kuru koşu: dosya yazılmadı")
    elif len(dusen) < len([a.yalniz] if a.yalniz else BOLUMLER):
        yeni["guncelleme"] = dt.datetime.now().strftime("%d.%m.%Y %H:%M")
        gecici = OUT.with_name(OUT.stem + ".yazim.json")
        try:
            gecici.write_text(json.dumps(yeni, ensure_ascii=False, separators=(",", ":"), allow_nan=False), encoding="utf-8")
            os.replace(gecici, OUT)
        finally:
            if gecici.exists():
                gecici.unlink()
        print(f"  → {OUT.name} yazıldı")
    if dusen:
        print(f"HATA: çekilemeyen bölüm: {', '.join(dusen)}", file=sys.stderr)
        sys.exit(1)
    print("BAŞARILI")


if __name__ == "__main__":
    main()
