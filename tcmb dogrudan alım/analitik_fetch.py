#!/usr/bin/env python3
"""TCMB analitik bilanço aktif toplamı — EVDS'den çeker (APİ portföyünün bilançoya oranı için).

  TP.AB.A01  A. AKTİF (analitik bilanço toplamı), günlük, Bin TL

Çıktı: analitik_aktif.csv (tarih, aktif_bin_tl) — 2016'dan bugüne iş günleri. Her çalıştırmada son iki yıl yeniden çekilir
(EVDS tek istekte ~1000 gözlem verir; geçmiş yıllar dosyada durur), dosya yoksa tamamı çekilir.
Anahtar: EVDS_API_KEY ortam değişkeni.

YA HEP YA HİÇ (05.12.2026): eski sürümde yıl pencerelerinden biri boş dönerse (200, kayıt yok) o yıl dosyadan sessizce
düşüyordu — geçen yılın penceresi boş gelse dosyada bir yıllık delik açılır, bu yılınki boş gelse seri geçen yılın sonunda
biter ve APİ portföyü eski bilançoya oranlanırdı; ikisinde de çıkış 0'dı. Artık şu denetimlerden biri tutmazsa dosya
YAZILMAZ (çıkış 1, önceki dosya durur): hiçbir pencere boş değil (3 deneme; yalnız Ocak'ın ilk haftasında yeni yılın
penceresi boş olabilir), tarihi çözülemeyen kayıt yok, değerler artı, günler arası boşluk ≤ 12 gün (bugüne dek en uzun 7),
son gün bugünden en çok 12 gün eski ve ileri tarihli değil, yeni dosya öncekinden geriye gitmiyor (son gün, gözlem sayısı).
"""
import datetime as dt
import os
import sys
import time
from pathlib import Path

import pandas as pd
import requests

BASE_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"
KEY = os.environ.get("EVDS_API_KEY") or os.environ.get("TCMB_API_KEY")
OUT = Path(__file__).parent / "analitik_aktif.csv"
KOD = "TP.AB.A01"
ILK_YIL = 2016
BOSLUK_GUN = 12
BAYAT_GUN = 12


def bugun():
    return dt.date.today()


def fetch(start, end, bos_olabilir=False):
    """EVDS isteği — 3 deneme. Kayıtsız (boş) 200 yanıtı da hatadır; yalnız bos_olabilir=True ise [] döner."""
    url = f"{BASE_URL}/series={KOD}&startDate={start}&endDate={end}&type=json"
    son_hata = None
    for deneme in range(3):
        try:
            r = requests.get(url, headers={"key": KEY, "User-Agent": "Mozilla/5.0"}, timeout=60)
            r.raise_for_status()
            items = r.json().get("items") or []
            if not items and not bos_olabilir:
                raise ValueError(f"EVDS boş yanıt verdi ({KOD}, {start} → {end})")
            return items
        except Exception as e:
            son_hata = e
            print(f"  EVDS deneme {deneme + 1} hatası ({type(e).__name__}: {str(e)[:120]})")
            if deneme < 2:
                time.sleep(5 * (deneme + 1))
    raise RuntimeError(f"EVDS verisi çekilemedi: {son_hata}")


def yil_tablosu(y, gun):
    """Bir yılın dolu gözlemleri. Pencere boşsa ya da içinde hiç dolu gün yoksa hata (Ocak'ın ilk haftası hariç)."""
    yeni_yil = y == gun.year and gun.month == 1 and gun.day <= 7
    rows = []
    for it in fetch(f"01-01-{y}", f"31-12-{y}", bos_olabilir=yeni_yil):
        try:
            t = pd.Timestamp(dt.datetime.strptime(it.get("Tarih"), "%d-%m-%Y"))
        except Exception:
            raise ValueError(f"tarihi çözülemeyen kayıt: {it.get('Tarih')!r}")      # eskiden sessizce atılırdı
        v = it.get(KOD.replace(".", "_"))
        if v in (None, "", "ND"):
            continue
        rows.append({"tarih": t, "aktif_bin_tl": float(str(v).replace(",", "."))})
    if not rows and not yeni_yil:
        raise ValueError(f"{y} penceresinde hiç dolu gözlem yok ({KOD})")
    return rows


def denetle(df, gun):
    if df.empty:
        raise ValueError("hiç gözlem yok")
    if (df["aktif_bin_tl"] <= 0).any():
        raise ValueError(f"artı olmayan değer: {df.loc[df['aktif_bin_tl'] <= 0, 'tarih'].iloc[-1]:%d.%m.%Y}")
    aralik = df["tarih"].diff().dt.days
    if aralik.max() > BOSLUK_GUN:
        i = aralik.idxmax()
        raise ValueError(f"günlük boşluk: {df.loc[i - 1, 'tarih']:%d.%m.%Y} → {df.loc[i, 'tarih']:%d.%m.%Y} ({int(aralik[i])} gün)")
    son = df["tarih"].max()
    if son > pd.Timestamp(gun):
        raise ValueError(f"ileri tarihli gün var ({son:%d.%m.%Y})")
    if (pd.Timestamp(gun) - son).days > BAYAT_GUN:
        raise ValueError(f"seri bayat: son gün {son:%d.%m.%Y}")


def calis():
    eski = pd.read_csv(OUT, parse_dates=["tarih"]) if OUT.exists() else pd.DataFrame(columns=["tarih", "aktif_bin_tl"])
    gun = bugun()
    ilk = ILK_YIL if eski.empty else max(ILK_YIL, gun.year - 1)
    rows = []
    for y in range(ilk, gun.year + 1):
        rows += yil_tablosu(y, gun)
    yeni = pd.DataFrame(rows, columns=["tarih", "aktif_bin_tl"])
    onceki = eski[eski["tarih"] < pd.Timestamp(ilk, 1, 1)]
    df = (yeni if onceki.empty else pd.concat([onceki, yeni])).drop_duplicates(subset=["tarih"], keep="last").sort_values("tarih").reset_index(drop=True)
    denetle(df, gun)
    if not eski.empty:      # geriye gitmez
        if df["tarih"].max() < eski["tarih"].max():
            raise ValueError(f"yeni serinin son günü ({df['tarih'].max():%d.%m.%Y}) önceki dosyadan ({eski['tarih'].max():%d.%m.%Y}) eski")
        if len(df) < len(eski):
            raise ValueError(f"yeni seride {len(df)} gözlem var, önceki dosyada {len(eski)} gözlem vardı")
    df.to_csv(OUT, index=False, date_format="%Y-%m-%d")
    print(f"analitik_aktif.csv: {len(df)} gözlem · {df['tarih'].min():%d.%m.%Y} – {df['tarih'].max():%d.%m.%Y} · son {df['aktif_bin_tl'].iloc[-1] / 1e9:,.2f} trilyon TL")


def main():
    if not KEY:
        print("EVDS_API_KEY yok — analitik_aktif.csv güncellenmedi")
        return 1
    try:
        calis()
    except Exception as e:
        print(f"HATA: {e} — dosya YAZILMADI, önceki veri duruyor", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
