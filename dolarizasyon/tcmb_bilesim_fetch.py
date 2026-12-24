#!/usr/bin/env python3
"""YP mevduatın para birimi bileşimi ve kurlar — EVDS3 → dolarizasyon/tcmb_bilesim.xlsx (Haftalik, Kur).

Dolarizasyon sayfasındaki "fiyat etkisinden arındırılmış günlük YP mevduat değişimi TAHMİNİ" için (site_export.build_dolarizasyon):
BDDK günlük YP mevduatı tek toplam verir; euro ve altın fiyat hareketini ayıklamak için TCMB'nin en son açıkladığı bileşim sabit sayılır.

Haftalik (TCMB Haftalık Para ve Banka İstatistikleri, yurt içi yerleşikler, milyon USD):
  TP.HPBITABLO4.2 stok · 4.5 / 4.10 euro (gerçek / tüzel) · 4.7 / 4.12 kıymetli maden (gerçek / tüzel) · 4.3 / 4.8 gerçek / tüzel toplam
  TP.HPBITABLO5.1 parite etkisinden arındırılmış değişim (resmî) · 5.2 gerçek kişiler · 5.7 tüzel kişiler
Kur (günlük, TCMB döviz alış): TP.DK.USD.A.YTL, TP.DK.EUR.A.YTL → euro/dolar paritesi = eur / usd

YA HEP YA HİÇ: boş yanıt, çözülemeyen tarih, kesintili hafta, boş hücre (sondaki tümüyle boş haftalar atılır), gerçek + tüzel ≠
toplam, akıl dışı düzey, ileri tarihli ya da bayat son gözlem, önceki dosyadan geriye gidiş → dosya YAZILMAZ (çıkış 1).
"""
import os
import sys
import time
from pathlib import Path

import pandas as pd
import requests

API_KEY = os.environ.get("EVDS_API_KEY", "")
BASE_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"
HAFTALIK = {"TP.HPBITABLO4.2": "yerlesik", "TP.HPBITABLO4.3": "gk", "TP.HPBITABLO4.5": "gk_eur", "TP.HPBITABLO4.7": "gk_km",
            "TP.HPBITABLO4.8": "tk", "TP.HPBITABLO4.10": "tk_eur", "TP.HPBITABLO4.12": "tk_km",
            "TP.HPBITABLO5.1": "temel", "TP.HPBITABLO5.2": "temel_gk", "TP.HPBITABLO5.7": "temel_tk"}
KUR = {"TP.DK.USD.A.YTL": "usd", "TP.DK.EUR.A.YTL": "eur"}
OUT = Path(__file__).parent / "tcmb_bilesim.xlsx"
BASLANGIC = "28-06-2024"          # stok tablosu bu haftadan başlar
BAYAT_HAFTA, BAYAT_KUR = 24, 10


def bugun():
    return pd.Timestamp.today().normalize()


def fetch(seriler, retries=3):
    url = f"{BASE_URL}/series={'-'.join(seriler)}&startDate={BASLANGIC}&endDate={bugun():%d-%m-%Y}&type=json"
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
    raise RuntimeError(f"EVDS verisi çekilemedi ({list(seriler)[0]}…): {last}")


def tablo(items, seriler):
    rows = []
    for it in items:
        row = {"tarih": it.get("Tarih")}
        for kod, ad in seriler.items():
            v = it.get(kod.replace(".", "_"))
            row[ad] = None if v in (None, "") else float(str(v).replace(",", "."))
        rows.append(row)
    df = pd.DataFrame(rows)
    ham = df["tarih"]
    df["tarih"] = pd.to_datetime(df["tarih"], format="%d-%m-%Y", errors="coerce")
    if df["tarih"].isna().any():
        raise ValueError(f"tarihi çözülemeyen kayıt (örn. {ham[df['tarih'].isna()].iloc[0]!r})")
    return df.sort_values("tarih").reset_index(drop=True)


def haftalik_tablo():
    df = tablo(fetch(HAFTALIK), HAFTALIK)
    adlar = list(HAFTALIK.values())
    while len(df) and df.iloc[-1][adlar].isna().all():      # henüz yayımlanmamış haftalar
        df = df.iloc[:-1]
    df = df.reset_index(drop=True)
    if len(df) < 100:
        raise ValueError(f"yalnız {len(df)} hafta geldi")
    if (df["tarih"].diff().dt.days.dropna() != 7).any():
        raise ValueError("haftalık dizi kesintili")
    if df[adlar].isna().any().any():
        raise ValueError(f"boş hücre ({df[df[adlar].isna().any(axis=1)]['tarih'].iloc[-1]:%d.%m.%Y})")
    if ((df["gk"] + df["tk"] - df["yerlesik"]).abs() > 25).any():
        raise ValueError("gerçek + tüzel ≠ yurt içi yerleşikler toplamı")
    if ((df["temel_gk"] + df["temel_tk"] - df["temel"]).abs() > 5).any():
        raise ValueError("arındırılmış değişim: gerçek + tüzel ≠ toplam")
    if not df["yerlesik"].between(100_000, 500_000).all() or (df[["gk_eur", "gk_km", "tk_eur", "tk_km"]] <= 0).any().any():
        raise ValueError("stok ya da bileşim akıl dışı")
    son = df["tarih"].max()
    if son > bugun() or (bugun() - son).days > BAYAT_HAFTA:
        raise ValueError(f"son hafta ileri tarihli ya da bayat ({son:%d.%m.%Y})")
    return df.drop(columns=["gk", "tk"])


def kur_tablo():
    df = tablo(fetch(KUR), KUR).dropna(subset=["usd", "eur"]).reset_index(drop=True)      # tatil günleri boş gelir
    if len(df) < 400:
        raise ValueError(f"yalnız {len(df)} kur günü geldi")
    df["eurusd"] = df["eur"] / df["usd"]
    if not df["eurusd"].between(0.8, 1.6).all() or (df["eurusd"].pct_change().abs() > 0.06).any():
        raise ValueError("euro/dolar paritesi akıl dışı")
    if (df["tarih"].diff().dt.days > 12).any():
        raise ValueError("kur dizisinde 12 günü aşan boşluk")
    son = df["tarih"].max()
    if son > bugun() or (bugun() - son).days > BAYAT_KUR:
        raise ValueError(f"son kur günü ileri tarihli ya da bayat ({son:%d.%m.%Y})")
    return df


def main():
    print("YP mevduat bileşimi ve kurlar çekiliyor (EVDS3)...")
    h, k = haftalik_tablo(), kur_tablo()
    if OUT.exists():
        eh, ek = pd.read_excel(OUT, sheet_name="Haftalik"), pd.read_excel(OUT, sheet_name="Kur")
        if (h["tarih"].max() < pd.to_datetime(eh["tarih"]).max() or len(h) < len(eh)
                or k["tarih"].max() < pd.to_datetime(ek["tarih"]).max() or len(k) < len(ek)):
            raise ValueError("yeni tablo önceki dosyadan geriye gidiyor")
    gecici = OUT.with_name("tcmb_bilesim.yazim.xlsx")
    with pd.ExcelWriter(gecici) as w:
        h.to_excel(w, sheet_name="Haftalik", index=False)
        k.to_excel(w, sheet_name="Kur", index=False)
    gecici.replace(OUT)
    L = h.iloc[-1]
    print(f"  {len(h)} hafta → {L['tarih']:%d.%m.%Y}: stok {L['yerlesik'] / 1000:,.1f} mlr USD "
          f"(euro {(L['gk_eur'] + L['tk_eur']) / 1000:,.1f}, altın {(L['gk_km'] + L['tk_km']) / 1000:,.1f}) · "
          f"{len(k)} kur günü → {k['tarih'].max():%d.%m.%Y}")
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
