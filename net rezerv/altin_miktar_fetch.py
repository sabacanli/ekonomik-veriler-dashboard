#!/usr/bin/env python3
"""TCMB'nin KENDİ altını (ton, haftalık) — EVDS3 "Merkez Bankası Haftalık Vaziyeti" → altin_miktar.xlsx (Haftalik).

Neden (25.12.2026 düzeltmesi): Rezerv sayfasındaki "net döviz alım/satım TAHMİNİ"nde altın fiyat etkisi, toplam altın rezervi
üzerinden hesaplanıyordu. Toplam rezervin içinde bankaların ve Hazine'nin TCMB'de tuttuğu altın da vardır; o altının fiyatı
değişince karşısındaki yükümlülük de aynı tutarda değişir, NET rezerv etkilenmez. Altın etkisi bu yüzden ~1,5 kat fazla,
satış tahmini de o kadar eksik çıkıyordu (iki ayrı piyasa çalışmasıyla karşılaştırınca görüldü). Doğrusu: yalnız TCMB'nin
kendi altını.

Kendi altın = A11 Uluslararası standartta altın (safi gram)
              − yükümlülük tarafındaki altın hesapları (safi gram):
                P3112 (kamu), P32122 ve P3213 (bankalar), P3232 (zorunlu karşılık bloke), P4.2 (diğer)
Ayrıca DEĞERLEME FİYATI: A1 Altın (bin TL) ÷ A11 gram → TL/ons. Borsa İstanbul kapanışı Londra fiyatına göre değişen bir prim
taşır (2026 ilk çeyrekte ortalama %3, en çok %6,5); TCMB altınını kendi fiyatıyla değerler. Tahminde günlük BİST fiyatı her Cuma bu
fiyata oturtulur (site_export._doviz_alim_tahmini).
Vaziyet Cuma tarihlidir, yaklaşık bir hafta gecikmeyle yayımlanır.

YA HEP YA HİÇ: boş yanıt, çözülemeyen tarih, başladıktan sonra boş kalan seri, akıl dışı miktar, 21 günü aşan boşluk, 24 günden
eski son hafta, önceki dosyadan geriye gidiş → dosya YAZILMAZ (çıkış 1). Bir serinin İLK gözleminden önceki haftalar 0 sayılır
(hesap o tarihte açılmamıştır); ilk gözlemden sonra boş gelen hücre 0 SAYILMAZ, hatadır.
"""
import os
import sys
import time
from pathlib import Path

import pandas as pd
import requests

API_KEY = os.environ.get("EVDS_API_KEY", "") or os.environ.get("TCMB_API_KEY", "")
BASE_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"
TOPLAM = "TP.BL0021"
DEGER = "TP.BL001"          # A1 Altın, bin TL — gramla birlikte TCMB'nin kendi DEĞERLEME fiyatını verir
YUKUMLULUK = {"TP.BL0823": "kamu", "TP.BL128": "banka_1", "TP.BL137": "banka_2", "TP.BL0891": "zorunlu_karsilik", "TP.BL142": "diger"}
OUT = Path(__file__).parent / "altin_miktar.xlsx"
BASLANGIC = "01-11-2021"
BOSLUK_GUN = 21
BAYAT_GUN = 24


def bugun():
    return pd.Timestamp.today().normalize()


def fetch_items(retries=3):
    kodlar = "-".join([TOPLAM, DEGER] + list(YUKUMLULUK))
    url = f"{BASE_URL}/series={kodlar}&startDate={BASLANGIC}&endDate={bugun():%d-%m-%Y}&type=json"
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
    say = lambda v: None if v in (None, "", "ND") else float(str(v).replace(",", "."))
    rows = []
    for it in items:
        d = {"tarih": it.get("Tarih"), "toplam": say(it.get(TOPLAM.replace(".", "_"))), "deger_tl": say(it.get(DEGER.replace(".", "_")))}
        for kod, ad in YUKUMLULUK.items():
            d[ad] = say(it.get(kod.replace(".", "_")))
        rows.append(d)
    df = pd.DataFrame(rows)
    ham = df["tarih"]
    df["tarih"] = pd.to_datetime(df["tarih"], format="%d-%m-%Y", errors="coerce")
    if df["tarih"].isna().any():
        raise ValueError(f"tarihi çözülemeyen kayıt (örn. {ham[df['tarih'].isna()].iloc[0]!r})")
    df = df.dropna(subset=["toplam"]).sort_values("tarih").reset_index(drop=True)
    if df["deger_tl"].isna().any():
        raise ValueError("altının TL değeri (A1) bazı haftalarda boş")
    df["fiyat_tl_ons"] = df["deger_tl"] * 1000 / df["toplam"] * 31.1034768        # TCMB'nin değerleme fiyatı, TL/ons (toplam henüz gram)
    for ad in YUKUMLULUK.values():
        ilk = df[ad].first_valid_index()
        if ilk is None:
            raise ValueError(f"'{ad}' serisi hiç gelmedi")
        if df.loc[ilk:, ad].isna().any():
            raise ValueError(f"'{ad}' serisi başladıktan sonra boş hücre içeriyor")
        df.loc[: ilk - 1, ad] = 0.0 if ilk > 0 else df.loc[: ilk - 1, ad]
    for ad in ["toplam"] + list(YUKUMLULUK.values()):
        df[ad] = df[ad] / 1e6                                  # safi gram → ton
    df["kendi"] = df["toplam"] - df[list(YUKUMLULUK.values())].sum(axis=1)
    return df


def denetle(df):
    if len(df) < 200:
        raise ValueError(f"yalnız {len(df)} hafta geldi")
    if df["tarih"].duplicated().any():
        raise ValueError("yinelenen hafta var")
    if not df["toplam"].between(300, 1500).all():
        raise ValueError("toplam altın akıl dışı (300–1.500 ton bekleniyordu)")
    if not (df["fiyat_tl_ons"] > 0).all() or (df["fiyat_tl_ons"].pct_change().abs() > 0.25).any():
        raise ValueError("değerleme fiyatı akıl dışı (sıfır/eksi ya da bir haftada %25'i aşan sıçrama)")
    if not (df["kendi"].between(100, 1200).all() and (df["kendi"] <= df["toplam"]).all()):
        raise ValueError("kendi altın akıl dışı (100–1.200 ton ve toplamdan küçük bekleniyordu)")
    bosluk = df["tarih"].diff().dt.days
    if (bosluk > BOSLUK_GUN).any():
        raise ValueError(f"dizide {int(bosluk.max())} günlük boşluk ({df.loc[bosluk.idxmax(), 'tarih']:%d.%m.%Y})")
    son = df["tarih"].max()
    if son > bugun() or (bugun() - son).days > BAYAT_GUN:
        raise ValueError(f"son hafta ileri tarihli ya da bayat ({son:%d.%m.%Y})")


def main():
    print("TCMB'nin kendi altını çekiliyor (EVDS3, Haftalık Vaziyet)...")
    df = tablo(fetch_items())
    denetle(df)
    if OUT.exists():
        eski = pd.read_excel(OUT, sheet_name="Haftalik")
        if df["tarih"].max() < pd.to_datetime(eski["tarih"]).max() or len(df) < len(eski):
            raise ValueError("yeni tablo önceki dosyadan geriye gidiyor")
    gecici = OUT.with_name("altin_miktar.yazim.xlsx")
    df.round(4).to_excel(gecici, sheet_name="Haftalik", index=False)
    gecici.replace(OUT)
    L = df.iloc[-1]
    print(f"  {len(df)} hafta → {L['tarih']:%d.%m.%Y}: toplam {L['toplam']:,.1f} ton, kendi {L['kendi']:,.1f} ton")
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
