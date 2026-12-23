#!/usr/bin/env python3
"""Euro/TL günlük kuru (TCMB döviz alış, TP.DK.EUR.A) — kredi büyümesinde kur etkisini ayıklamak için.

site_export._tcmb_faiz_hesapla YP kredilerin eski stokunu yarı dolar yarı euro sepetiyle bugüne taşır; dolar kuru
tcmb_faiz.xlsx'te, euro kuru bu dosyada. Çıktı: eur_kur.xlsx (Gunluk: tarih, eur). Anahtar: EVDS_API_KEY.

YA HEP YA HİÇ: boş yanıt, 10 günden uzun boşluk, bayat son gün (7 günden eski), akıl dışı değer ya da önceki dosyadan
geriye giden tablo → dosya YAZILMAZ (çıkış 1, önceki dosya durur).
"""
import os
import sys
import time
import datetime as dt
from pathlib import Path

import pandas as pd
import requests

BASE_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"
KEY = os.environ.get("EVDS_API_KEY") or os.environ.get("TCMB_API_KEY")
OUT = Path(__file__).parent / "eur_kur.xlsx"
KOD = "TP.DK.EUR.A"
BASLANGIC = 2021
BOSLUK_GUN, BAYAT_GUN = 10, 7


def bugun():
    return dt.date.today()


def fetch(start, end, bos_olabilir=False):
    url = f"{BASE_URL}/series={KOD}&startDate={start}&endDate={end}&type=json"
    for d in range(3):
        try:
            r = requests.get(url, headers={"key": KEY, "User-Agent": "Mozilla/5.0"}, timeout=60)
            r.raise_for_status()
            items = r.json().get("items") or []
            if not items and not bos_olabilir:
                raise ValueError(f"EVDS boş yanıt verdi ({KOD}, {start} → {end})")
            return items
        except Exception as e:
            if d == 2:
                raise
            print(f"  EVDS deneme {d + 1} hatası ({type(e).__name__}) — yeniden")
            time.sleep(5 * (d + 1))


def denetle(g, gun):
    if g.empty:
        raise ValueError("hiç dolu gün yok")
    if g["tarih"].duplicated().any():
        raise ValueError("yinelenen gün var")
    aralik = g["tarih"].diff().dt.days
    if aralik.max() > BOSLUK_GUN:
        i = aralik.idxmax()
        raise ValueError(f"boşluk: {g.loc[i - 1, 'tarih']:%d.%m.%Y} → {g.loc[i, 'tarih']:%d.%m.%Y} ({int(aralik[i])} gün)")
    son = g["tarih"].max()
    if son > pd.Timestamp(gun):
        raise ValueError(f"ileri tarihli gün var ({son:%d.%m.%Y})")
    if (pd.Timestamp(gun) - son).days > BAYAT_GUN:
        raise ValueError(f"seri bayat: son gün {son:%d.%m.%Y}")
    if not g["eur"].between(5, 500).all() or (g["eur"].pct_change().abs() > 0.40).any():
        raise ValueError("akıl dışı kur değeri ya da günlük %40'tan büyük sıçrama")


def geri_gitmez(g):
    if not OUT.exists():
        return
    try:
        eski = pd.to_datetime(pd.read_excel(OUT, sheet_name="Gunluk")["tarih"])
    except Exception as e:
        print(f"  UYARI: önceki {OUT.name} okunamadı ({type(e).__name__}) — geriye gitme denetimi atlandı")
        return
    if g["tarih"].max() < eski.max() or len(g) < len(eski) - 5:
        raise ValueError(f"yeni tablo önceki dosyadan geride (son gün {g['tarih'].max():%d.%m.%Y} / {eski.max():%d.%m.%Y}, "
                         f"{len(g)} / {len(eski)} gün)")


def main():
    if not KEY:
        print("HATA: EVDS_API_KEY tanımlı değil", file=sys.stderr); sys.exit(1)
    gun = bugun(); son = gun.strftime("%d-%m-%Y")
    print("Euro/TL kuru çekiliyor (EVDS)...")
    rows = []
    for yil in range(BASLANGIC, gun.year + 1):
        e = son if yil == gun.year else f"31-12-{yil}"
        yeni_yil = yil == gun.year and gun.month == 1 and gun.day <= 7
        for it in fetch(f"01-01-{yil}", e, bos_olabilir=yeni_yil):
            v = it.get(KOD.replace(".", "_"))
            if v not in (None, "", "ND"):
                rows.append((pd.Timestamp(dt.datetime.strptime(it["Tarih"], "%d-%m-%Y")), float(v)))
    g = pd.DataFrame(rows, columns=["tarih", "eur"]).sort_values("tarih").reset_index(drop=True)
    denetle(g, gun)
    geri_gitmez(g)
    gecici = OUT.with_name(OUT.stem + ".yazim.xlsx")
    try:
        with pd.ExcelWriter(gecici) as w:
            g.to_excel(w, sheet_name="Gunluk", index=False)
        os.replace(gecici, OUT)
    finally:
        if gecici.exists():
            gecici.unlink()
    print(f"  {len(g)} gün → {g['tarih'].max():%d.%m.%Y}: {g['eur'].iloc[-1]:.4f}")
    print(f"Kaydedildi: {OUT.name}")
    print("BAŞARILI")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback; traceback.print_exc()
        print(f"HATA: {e} — dosya YAZILMADI, önceki veri duruyor", file=sys.stderr); sys.exit(1)
