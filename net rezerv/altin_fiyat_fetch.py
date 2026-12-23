#!/usr/bin/env python3
"""Altın fiyatı (USD/ons, günlük) — EVDS3 → altin_fiyat.xlsx (Gunluk).

Kaynak: TP.ALTINPIYASA.KAP03 — Borsa İstanbul Kıymetli Madenler Piyasası, altın kapanış fiyatı (USD/ons).
Kullanım: Rezerv sayfasındaki "TCMB net döviz alım/satım TAHMİNİ"nde altın fiyat etkisini ayıklamak (site_export.py,
_doviz_alim_tahmini). Resmî bir veri üretmez; yalnız fiyat dizisidir.

Ayrı betik: net_rezerv_fetch.py'nin tablosu boş hücre kabul etmez; altın piyasası tatil günleri bilanço günleriyle aynı değildir.

YA HEP YA HİÇ: boş yanıt, çözülemeyen tarih, akıl dışı fiyat, bir günde %15'i aşan sıçrama, 12 günü aşan boşluk, ileri tarihli
ya da 12 günden eski son gün, önceki dosyadan geriye gidiş → dosya YAZILMAZ (çıkış 1).
"""
import os
import sys
import time
from pathlib import Path

import pandas as pd
import requests

API_KEY = os.environ.get("EVDS_API_KEY", "")
BASE_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"
KOD = "TP.ALTINPIYASA.KAP03"
OUT = Path(__file__).parent / "altin_fiyat.xlsx"
BASLANGIC = "01-12-2021"
BOSLUK_GUN = 12       # en uzun bayram tatili 9 gün
BAYAT_GUN = 12


def bugun():
    return pd.Timestamp.today().normalize()


def fetch_items(retries=3):
    url = f"{BASE_URL}/series={KOD}&startDate={BASLANGIC}&endDate={bugun():%d-%m-%Y}&type=json"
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
        v = it.get(KOD.replace(".", "_"))
        rows.append({"tarih": it.get("Tarih"), "fiyat": None if v in (None, "") else float(str(v).replace(",", "."))})
    df = pd.DataFrame(rows)
    ham = df["tarih"]
    df["tarih"] = pd.to_datetime(df["tarih"], format="%d-%m-%Y", errors="coerce")
    if df["tarih"].isna().any():
        raise ValueError(f"tarihi çözülemeyen kayıt (örn. {ham[df['tarih'].isna()].iloc[0]!r})")
    return df.dropna(subset=["fiyat"]).sort_values("tarih").reset_index(drop=True)      # işlem olmayan günler boş gelir


def denetle(df):
    if len(df) < 900:
        raise ValueError(f"yalnız {len(df)} gün geldi")
    if df["tarih"].duplicated().any():
        raise ValueError("yinelenen gün var")
    if not df["fiyat"].between(1000, 15000).all():
        raise ValueError("fiyat akıl dışı (1.000–15.000 USD/ons bekleniyordu)")
    sicrama = df["fiyat"].pct_change().abs()
    if (sicrama > 0.15).any():
        raise ValueError(f"bir günde %15'i aşan fiyat sıçraması ({df.loc[sicrama.idxmax(), 'tarih']:%d.%m.%Y})")
    bosluk = df["tarih"].diff().dt.days
    if (bosluk > BOSLUK_GUN).any():
        raise ValueError(f"dizide {int(bosluk.max())} günlük boşluk ({df.loc[bosluk.idxmax(), 'tarih']:%d.%m.%Y})")
    son = df["tarih"].max()
    if son > bugun() or (bugun() - son).days > BAYAT_GUN:
        raise ValueError(f"son gün ileri tarihli ya da bayat ({son:%d.%m.%Y})")


def main():
    print("Altın fiyatı çekiliyor (EVDS3)...")
    df = tablo(fetch_items())
    denetle(df)
    if OUT.exists():
        eski = pd.read_excel(OUT, sheet_name="Gunluk")
        if df["tarih"].max() < pd.to_datetime(eski["tarih"]).max() or len(df) < len(eski):
            raise ValueError("yeni tablo önceki dosyadan geriye gidiyor")
    gecici = OUT.with_name("altin_fiyat.yazim.xlsx")
    df.to_excel(gecici, sheet_name="Gunluk", index=False)
    gecici.replace(OUT)
    L = df.iloc[-1]
    print(f"  {len(df)} gün → {L['tarih']:%d.%m.%Y}: {L['fiyat']:,.1f} USD/ons")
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
