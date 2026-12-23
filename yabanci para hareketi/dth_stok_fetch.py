#!/usr/bin/env python3
"""Yabancı para mevduat STOKU ve değişiminin ayrıştırması — EVDS3 → dth_stok.xlsx (Haftalik). Milyon USD.

Kaynak: TCMB Haftalık Para ve Banka İstatistikleri (yurt içi şubeler).
  TP.HPBITABLO4.2   Yurt içi yerleşiklerin YP mevduat stoku (kıymetli maden depo hesapları dahil; 28.06.2024'ten beri)
  TP.HPBITABLO5.1   Parite etkisinden arındırılmış haftalık değişim ("temel değişim")
  TP.HPBITABLO5.12  Parite etkisi — toplam (kıymetli maden fiyat etkisi dahil)
  TP.HPBITABLO5.17  └ gerçek kişiler kıymetli maden hesapları (altın fiyat etkisi)
  TP.HPBITABLO5.22  └ tüzel kişiler kıymetli maden hesapları (altın fiyat etkisi)
Türetilen: altin_fiyat = 5.17 + 5.22 · parite = 5.12 − altin_fiyat (döviz paritesi: euro ve diğer paraların dolar karşılığı).
Özdeşlik: stoktaki haftalık değişim = temel + altin_fiyat + parite (tablonun kendi tanımı; bugüne dek en büyük sapma ~6 mn USD).

Ayrı betik: dth_fetch.py'nin tablosu 2014'ten başlar ve boş hücre kabul etmez; stok serisi 2024'te başlıyor.

YA HEP YA HİÇ: boş yanıt, çözülemeyen tarih, kesintili hafta, boş hücre (yalnız sondaki tümüyle boş haftalar atılır), özdeşliği
tutmayan hafta, ileri tarihli ya da 24 günden eski son hafta, önceki dosyadan geriye gidiş → dosya YAZILMAZ (çıkış 1).
"""
import os
import sys
import time
from pathlib import Path

import pandas as pd
import requests

API_KEY = os.environ.get("EVDS_API_KEY", "")
BASE_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"
SERIES = {"TP.HPBITABLO4.2": "stok", "TP.HPBITABLO5.1": "temel", "TP.HPBITABLO5.12": "parite_toplam",
          "TP.HPBITABLO5.17": "altin_gk", "TP.HPBITABLO5.22": "altin_tk"}
OUT = Path(__file__).parent / "dth_stok.xlsx"
BASLANGIC = "28-06-2024"
TOL = 25.0        # milyon USD — özdeşlik sapması (gözlenen en büyük ~6)
BAYAT_GUN = 24


def bugun():
    return pd.Timestamp.today().normalize()


def fetch_items(retries=3):
    url = f"{BASE_URL}/series={'-'.join(SERIES)}&startDate={BASLANGIC}&endDate={bugun():%d-%m-%Y}&type=json"
    headers = {"key": API_KEY, "User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    last = None
    for i in range(1, retries + 1):
        try:
            r = requests.get(url, headers=headers, timeout=45)
            r.raise_for_status()
            items = r.json().get("items")
            if not items:
                raise ValueError("yanıtta kayıt yok")
            return items
        except Exception as e:
            last = e
            if i < retries:
                time.sleep(5 * i)
    raise RuntimeError(f"EVDS verisi çekilemedi: {last}")


def tablo(items):
    rows = []
    for it in items:
        row = {"tarih": it.get("Tarih")}
        for kod, ad in SERIES.items():
            v = it.get(kod.replace(".", "_"))
            row[ad] = None if v in (None, "") else float(str(v).replace(",", "."))
        rows.append(row)
    df = pd.DataFrame(rows)
    ham = df["tarih"]
    df["tarih"] = pd.to_datetime(df["tarih"], format="%d-%m-%Y", errors="coerce")
    if df["tarih"].isna().any():
        raise ValueError(f"tarihi çözülemeyen kayıt (örn. {ham[df['tarih'].isna()].iloc[0]!r})")
    df = df.sort_values("tarih").reset_index(drop=True)
    adlar = list(SERIES.values())
    while len(df) and df.iloc[-1][adlar].isna().all():      # henüz yayımlanmamış haftalar
        df = df.iloc[:-1]
    return df.reset_index(drop=True)


def denetle(df):
    adlar = list(SERIES.values())
    if len(df) < 100:
        raise ValueError(f"yalnız {len(df)} hafta geldi")
    if (df["tarih"].diff().dt.days.dropna() != 7).any():
        raise ValueError("haftalık dizi kesintili")
    if df[adlar].isna().any().any():
        t = df[df[adlar].isna().any(axis=1)]["tarih"].iloc[-1]
        raise ValueError(f"boş hücre ({t:%d.%m.%Y})")
    if not df["stok"].between(100_000, 500_000).all():
        raise ValueError("stok akıl dışı (100–500 milyar USD bekleniyordu)")
    sapma = (df["stok"].diff() - df["temel"] - df["parite_toplam"]).abs().iloc[1:]
    if (sapma > TOL).any():
        t = df.loc[sapma[sapma > TOL].index[-1], "tarih"]
        raise ValueError(f"stok değişimi ≠ temel değişim + parite etkisi ({t:%d.%m.%Y}, sapma {sapma.max():.0f} mn USD)")
    son = df["tarih"].max()
    if son > bugun() or (bugun() - son).days > BAYAT_GUN:
        raise ValueError(f"son hafta ileri tarihli ya da bayat ({son:%d.%m.%Y})")


def main():
    print("YP mevduat stoku ve ayrıştırması çekiliyor (EVDS3)...")
    df = tablo(fetch_items())
    denetle(df)
    df["altin_fiyat"] = df["altin_gk"] + df["altin_tk"]
    df["parite"] = df["parite_toplam"] - df["altin_fiyat"]
    df = df[["tarih", "stok", "temel", "altin_fiyat", "parite"]]
    if OUT.exists():
        eski = pd.read_excel(OUT, sheet_name="Haftalik")
        if df["tarih"].max() < pd.to_datetime(eski["tarih"]).max() or len(df) < len(eski):
            raise ValueError("yeni tablo önceki dosyadan geriye gidiyor")
    gecici = OUT.with_name("dth_stok.yazim.xlsx")
    df.to_excel(gecici, sheet_name="Haftalik", index=False)
    gecici.replace(OUT)
    L = df.iloc[-1]
    print(f"  {len(df)} hafta → {L['tarih']:%d.%m.%Y}: stok {L['stok'] / 1000:,.1f} milyar USD")
    print(f"Kaydedildi: {OUT.name}")
    print("BAŞARILI")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"HATA: {e} — dosya YAZILMADI, önceki veri duruyor", file=sys.stderr)
        sys.exit(1)
