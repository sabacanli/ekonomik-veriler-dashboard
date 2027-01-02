#!/usr/bin/env python3
"""TEFAS fon verisi — yatırım fonları (YAT), emeklilik fonları (EMK), borsa yatırım fonları (BYF).

Kaynak: tefas.gov.tr'nin kendi sayfasının kullandığı uç (anahtar gerekmez):
    POST /api/funds/fonGnlBlgSiraliGetir   {fonTipi, basTarih, bitTarih (YYYYMMDD), basSira, bitSira, …}
    → fonKodu, fonUnvan, tarih, fiyat, tedPaySayisi, kisiSayisi, portfoyBuyukluk
Bir istekte tarih aralığı bir ayı aşamaz; bütün fonların bir ayı tek istekte iner (~10 MB).

Saklama (depo şişmesin diye gün başına tek, değişmeyen dosya):
    fon/veri/YYYY/YYYY-AA-GG.json.gz    {"YAT": {kod: [fiyat, büyüklük, kişi, pay]}, "EMK": {…}, "BYF": {…}}
    fon/fonlar.json                      kod → {ad, tip, tur}   (tur: şemsiye fon türü)
    fon/durum.json                       son başarılı koşu, son veri günü
Sitenin okuduğu fon dosyaları burada üretilmez: fon/fon_paketle.py (yayın sırasında) kurar.

Kurallar: ya hep ya hiç — bir ayın üç fon tipi de eksiksiz inmeden o aya ait hiçbir gün yazılmaz; var olan bir günün
dosyası, fon sayısı belirgin azalmış bir yanıtla ezilmez (gün içinde yarım yayımlanmış veri).

Kullanım:
    python3 fon/fon_cek.py                 içinde bulunulan ay (ayın ilk 5 günü: önceki ay da)
    python3 fon/fon_cek.py --bas 2021-12   geçmiş taraması (verilen aydan bugüne; var olan aylar atlanır: --yeniden)
    python3 fon/fon_cek.py --turler        şemsiye fon türlerini yeniden oku
    python3 fon/fon_cek.py --yokla         yalnız erişim denemesi (bulut için)
"""
import argparse
import datetime as dt
import gzip
import json
import os
import sys
import time
from pathlib import Path

import requests

KOK = Path(__file__).resolve().parent
VERI = KOK / "veri"
FONLAR = KOK / "fonlar.json"
DURUM = KOK / "durum.json"
TR = dt.timezone(dt.timedelta(hours=3))
UC = "https://www.tefas.gov.tr/api/funds/"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
      "Accept": "application/json"}
TIPLER = ("YAT", "EMK", "BYF")
BEKLE = float(os.environ.get("FON_BEKLE", "4.0"))     # TEFAS sık istekte HTTP 429 (ERR-224 Throttling) döndürür
EN_AZ = {"YAT": 300, "EMK": 150, "BYF": 5}          # bir işlem gününde beklenen en az fon (2021 sonu düzeyinin altı)


def simdi():
    return dt.datetime.now(TR)


def istek(uc, govde, deneme=6):
    hata = ""
    for i in range(deneme):
        try:
            r = requests.post(UC + uc, headers=UA, json=govde, timeout=120)
            if r.status_code == 200 and "json" in (r.headers.get("content-type") or ""):
                j = r.json()
                time.sleep(BEKLE)
                if j.get("errorMessage"):
                    raise RuntimeError(f"TEFAS: {j['errorMessage']}")
                return j
            hata = f"HTTP {r.status_code} {(r.headers.get('content-type') or '')[:30]}"
            if r.status_code == 429:
                print(f"    ~ TEFAS hız sınırı (429) — {60 * (i + 1)} sn bekleniyor", flush=True)
                time.sleep(60 * (i + 1))
                continue
        except RuntimeError:
            raise
        except Exception as e:
            hata = f"{type(e).__name__}: {str(e)[:80]}"
        time.sleep(20 * (i + 1))
    raise RuntimeError(f"TEFAS isteği başarısız ({uc}): {hata}")


def govde(tip, bas, son, **ek):
    g = {"fonTipi": tip, "fonKodu": None, "aramaMetni": None, "fonTurKod": None, "fonGrubu": None, "sfonTurKod": None,
         "basTarih": bas.replace("-", ""), "bitTarih": son.replace("-", ""), "basSira": 1, "bitSira": 200000,
         "fonTurAciklama": None, "dil": "TR", "kurucuKod": None}
    g.update(ek)
    return g


def aralik_istek(uc, tip, bas, son):
    """Tarih aralıklı istek. İçinde henüz hiç işlem günü olmayan aralıkta (ay başı tatile ya da hafta sonuna denk gelince:
    1–3 Ocak 2027) TEFAS boş liste yerine 'Index 0 out of bounds' hatası döndürür. Bugüne dayanan KISA aralıkta bu hata
    'henüz veri yok' demektir → boş liste; koşu düşmez, ayın önceki parçaları da yazılır. Uzun ya da geçmiş aralıkta hata
    hatadır. Gerçek bir kesinti bayatlık denetimlerine takılır."""
    try:
        return istek(uc, govde(tip, bas.isoformat(), son.isoformat()))
    except RuntimeError as e:
        if "Index 0 out of bounds" in str(e) and (son - bas).days <= 10 and (simdi().date() - son).days <= 1:
            print(f"    · {tip} {bas}→{son}: TEFAS'ta bu aralıkta henüz işlem günü yok", flush=True)
            return {"resultList": []}
        raise


def ay_cek(yil, ay, bugun):
    """Bir ayın üç fon tipini indirir → ({gün: {tip: {kod: [fiyat, büyüklük, kişi, pay]}}}, {kod: (ad, tip)})."""
    bas = dt.date(yil, ay, 1)
    # TEFAS beş yıldan eski başlangıç tarihini reddeder ("Baslangıc Tarihi 5 yıldan eski olamaz")
    bas = max(bas, dt.date(bugun.year - 5, bugun.month, min(bugun.day, 28)) + dt.timedelta(days=2))
    son = min((dt.date(yil, ay, 28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1), bugun)
    gunler, adlar = {}, {}
    for tip in TIPLER:
        j = aralik_istek("fonGnlBlgSiraliGetir", tip, bas, son)
        L = j.get("resultList") or []
        if j.get("toplamSayi") not in (None, len(L)):
            raise RuntimeError(f"{tip} {yil}-{ay:02d}: {j.get('toplamSayi')} kayıttan {len(L)} tanesi geldi")
        for x in L:
            g, kod = (x.get("tarih") or "")[:10], (x.get("fonKodu") or "").strip()
            if len(g) != 10 or not kod or not (bas.isoformat() <= g <= son.isoformat()):
                raise RuntimeError(f"{tip} {yil}-{ay:02d}: beklenmeyen kayıt {str(x)[:120]}")
            f = x.get("fiyat")
            if f is None:
                continue
            b, k, p = x.get("portfoyBuyukluk"), x.get("kisiSayisi"), x.get("tedPaySayisi")
            gunler.setdefault(g, {t: {} for t in TIPLER})[tip][kod] = [f, None if b is None else round(b), k, None if p is None else round(p)]
            adlar[kod] = (" ".join((x.get("fonUnvan") or "").split()), tip, g)
    return gunler, {k: v[:2] for k, v in adlar.items()}


def gun_yolu(g):
    return VERI / g[:4] / f"{g}.json.gz"


def gun_oku(g):
    with gzip.open(gun_yolu(g), "rt", encoding="utf-8") as f:
        return json.load(f)


def gun_yaz(g, veri):
    """Değiştiyse yazar (gzip zaman damgasız: aynı içerik aynı dosya). Dönüş: 'yeni' / 'değişti' / 'aynı' / 'korundu'."""
    yol = gun_yolu(g)
    durum = "yeni"
    if yol.exists():
        eski = gun_oku(g)
        if eski == veri:
            return "aynı"
        for t in TIPLER:                 # yarım yanıt var olan günü ezmesin
            if len(veri.get(t, {})) < 0.9 * len(eski.get(t, {})):
                return "korundu"
        durum = "değişti"
    yol.parent.mkdir(parents=True, exist_ok=True)
    ham = json.dumps(veri, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    gecici = yol.with_suffix(".tmp")
    with open(gecici, "wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0, compresslevel=9) as z:
        z.write(ham)
    gecici.replace(yol)
    return durum


def gun_gecerli(veri, onceki=None):
    """İşlem günü mü ve eksiksiz mi? Hafta sonu/tatilde TEFAS yalnız birkaç fon döndürebilir: o günler saklanmaz."""
    return all(len(veri.get(t, {})) >= EN_AZ[t] for t in ("YAT", "EMK"))


def turleri_oku(bugun_veri_gunu):
    """Şemsiye fon türü: tür listesindeki her kod için o günün fonları sorulur → {kod: tür adı}."""
    tur = {}
    toplam = len(gun_oku(bugun_veri_gunu)["YAT"])
    for tip in ("YAT",):              # tür süzgeci yalnız yatırım fonlarında çalışıyor (EMK/BYF'de yok sayılıp bütün fonlar dönüyor)
        for t in istek("fonTurGetir", {"fonTipi": tip, "dil": "TR"}).get("resultList") or []:
            try:
                j = istek("fonGnlBlgSiraliGetir", govde(tip, bugun_veri_gunu, bugun_veri_gunu, sfonTurKod=t["sfonTuru"]))
            except RuntimeError as e:
                if "out of bounds" in str(e) or "NullPointer" in str(e):      # o türde fon yok
                    continue
                raise
            ad = t["sfonTurAciklama"].replace(" Şemsiye Fonu", "").strip()
            L = j.get("resultList") or []
            if len(L) > 0.9 * toplam:     # süzgeç yok sayılmış (bütün fonlar dönmüş): bu yanıt tür bilgisi taşımaz
                raise RuntimeError(f"tür süzgeci çalışmıyor ({ad}: {len(L)} fon)")
            for x in L:
                tur[(x.get("fonKodu") or "").strip()] = ad
    return tur


def yaz(yol, veri):
    yol.write_text(json.dumps(veri, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")


def oku(yol, yoksa):
    try:
        return json.loads(yol.read_text(encoding="utf-8"))
    except Exception:
        return yoksa


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bas", help="geçmiş taraması başlangıç ayı (YYYY-AA)")
    ap.add_argument("--yeniden", action="store_true", help="geçmiş taramasında var olan ayları da yeniden indir")
    ap.add_argument("--turler", action="store_true", help="şemsiye fon türlerini yeniden oku")
    ap.add_argument("--yokla", action="store_true", help="yalnız erişim denemesi")
    a = ap.parse_args()
    n = simdi()
    bugun = n.date()
    if a.yokla:
        j = istek("fonTurGetir", {"fonTipi": "YAT", "dil": "TR"}, deneme=2)
        print(f"TEFAS erişimi: {len(j.get('resultList') or [])} fon türü okundu")
        return
    if a.bas:
        y, m = map(int, a.bas.split("-"))
    else:
        ilk = bugun.replace(day=1)
        y, m = (ilk.year, ilk.month) if bugun.day > 5 else ((ilk - dt.timedelta(days=1)).year, (ilk - dt.timedelta(days=1)).month)
    fonlar = oku(FONLAR, {})
    sayac = {"yeni": 0, "değişti": 0, "aynı": 0, "korundu": 0, "atlandı": 0}
    while (y, m) <= (bugun.year, bugun.month):
        gecmis_ay = (y, m) < (bugun.year, bugun.month)
        if a.bas and gecmis_ay and not a.yeniden and any((VERI / str(y)).glob(f"{y}-{m:02d}-*.json.gz")):
            y, m = (y, m + 1) if m < 12 else (y + 1, 1)
            continue
        gunler, adlar = ay_cek(y, m, bugun)
        yazilan = 0
        for g in sorted(gunler):
            if not gun_gecerli(gunler[g]):
                sayac["atlandı"] += 1
                continue
            sayac[gun_yaz(g, gunler[g])] += 1
            yazilan += 1
        for kod, (ad, tip) in adlar.items():
            fonlar[kod] = {**fonlar.get(kod, {}), "ad": ad, "tip": tip}
        yaz(FONLAR, fonlar)
        print(f"  {y}-{m:02d}: {yazilan} işlem günü · {len(adlar)} fon", flush=True)
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    gunler_hep = sorted(p.name[:10] for p in VERI.glob("*/*.json.gz"))
    if not gunler_hep:
        sys.exit("HATA: hiç veri günü yok")
    son_gun = gunler_hep[-1]
    turu_yok = [k for k in gun_oku(son_gun)["YAT"] if not fonlar.get(k, {}).get("tur")]
    if a.turler or len(turu_yok) > 5 or n.weekday() == 0 and oku(DURUM, {}).get("tur_gunu") != bugun.isoformat():
        tur = turleri_oku(son_gun)
        if len(tur) < 1200:
            print(f"  ~ tür listesi eksik görünüyor ({len(tur)} fon) — eskisi korundu")
        else:
            for kod, ad in tur.items():
                if kod in fonlar:
                    fonlar[kod]["tur"] = ad
            yaz(FONLAR, fonlar)
            print(f"  şemsiye fon türleri: {len(tur)} fon")
    d = oku(DURUM, {})
    d.update({"kosu": n.strftime("%d.%m.%Y %H:%M"), "son_gun": son_gun, "gun_sayisi": len(gunler_hep), "ilk_gun": gunler_hep[0]})
    if a.turler or n.weekday() == 0:
        d["tur_gunu"] = bugun.isoformat()
    yaz(DURUM, d)
    print(f"Bitti: {sayac} · son veri günü {son_gun} · {len(gunler_hep)} gün · {len(fonlar)} fon")
    print("BAŞARILI")


if __name__ == "__main__":
    main()
