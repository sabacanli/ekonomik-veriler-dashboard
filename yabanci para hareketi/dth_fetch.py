"""
Yabancı Para Hareketi (DTH) — EVDS3'ten haftalık, parite etkisinden arındırılmış değişim.
=========================================================================================
Kaynak: TCMB Haftalık Para ve Banka İstatistikleri, Tablo 5 (TP.HPBITABLO5).
Seriler yurt içi yerleşiklerin DTH (döviz tevdiat) + kıymetli maden hesaplarındaki
HAFTALIK DEĞİŞİMİ verir; parite ve kıymetli maden fiyat etkilerinden arındırılmıştır.

  TP.HPBITABLO5.1  Yurt içi yerleşikler toplam değişim
  TP.HPBITABLO5.2  ├─ Gerçek kişiler
  TP.HPBITABLO5.7  └─ Tüzel kişiler
  TP.HPBITABLO5.3  Gerçek kişiler: ABD doları mevduat
  TP.HPBITABLO5.4  Gerçek kişiler: Euro mevduat
  TP.HPBITABLO5.5  Gerçek kişiler: Diğer para mevduat
  TP.HPBITABLO5.6  Gerçek kişiler: Kıymetli maden depo hesapları (altın)

Türetilen: gk_doviz = USD + EUR + Diğer (gerçek kişiler döviz kısmı).
Birim: Milyon USD. Çıktı: dth.xlsx (Haftalik sheet).

YA HEP YA HİÇ (05.12.2026): eski sürüm dosyayı tutarlılık denetiminden ÖNCE yazıyor (denetim yalnız ekrana basılıyordu)
ve "gerçek kişiler döviz" toplamını eksik para birimiyle de hesaplıyordu (USD ya da EUR boş gelirse kalanların toplamı).
Artık şu denetimlerden biri tutmazsa dosya YAZILMAZ (hata → çıkış 1, önceki dosya durur):
  • yanıt boş değil (3 deneme); tarihi çözülemeyen kayıt yok; haftalar tam 7 gün arayla, kesintisiz;
  • yedi serinin hiçbirinde boş hücre yok (yalnız sondaki tümüyle boş, henüz yayımlanmamış haftalar atılır);
  • her hafta toplam = gerçek + tüzel ve gerçek kişiler = USD + EUR + diğer + kıymetli maden (tablonun kendi özdeşlikleri);
  • ileri tarihli hafta yok; yeni tablo önceki dosyadan geriye gitmez (son hafta, hafta sayısı).
"""
import os
import sys
import time
import requests
import pandas as pd
from pathlib import Path

API_KEY = os.environ.get("EVDS_API_KEY", "")
BASE_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"

SERIES = {
    "TP.HPBITABLO5.1": "yerlesik_toplam",
    "TP.HPBITABLO5.2": "gercek_kisiler",
    "TP.HPBITABLO5.7": "tuzel_kisiler",
    "TP.HPBITABLO5.3": "gk_usd",
    "TP.HPBITABLO5.4": "gk_eur",
    "TP.HPBITABLO5.5": "gk_diger",
    "TP.HPBITABLO5.6": "gk_altin",
}


OUT = Path(__file__).parent / "dth.xlsx"
TOL = 1.5      # Milyon USD (bugünkü 622 haftada sapma 0)


def bugun():
    return pd.Timestamp.today().normalize()


def fetch_items(start_date="01-01-2015", end_date=None, retries=3):
    if end_date is None:
        end_date = bugun().strftime("%d-%m-%Y")
    series_str = "-".join(SERIES.keys())
    url = (f"{BASE_URL}/series={series_str}"
           f"&startDate={start_date}&endDate={end_date}&type=json")
    headers = {"key": API_KEY, "User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            print(f"  EVDS isteği (deneme {attempt})...")
            r = requests.get(url, headers=headers, timeout=45)
            r.raise_for_status()
            data = r.json()
            if not data.get("items"):
                raise ValueError(f"yanıtta kayıt yok: {str(data)[:200]}")
            return data["items"]
        except Exception as e:
            last_err = e
            print(f"    başarısız: {e}")
            if attempt < retries:
                time.sleep(5 * attempt)
    raise RuntimeError(f"EVDS verisi çekilemedi: {last_err}")


def to_dataframe(items):
    rows = []
    for it in items:
        row = {"tarih": it.get("Tarih")}
        for code, name in SERIES.items():
            v = it.get(code.replace(".", "_"))
            row[name] = None if v in (None, "") else float(str(v).replace(",", "."))
        rows.append(row)
    df = pd.DataFrame(rows)
    ham = df["tarih"]
    df["tarih"] = pd.to_datetime(df["tarih"], format="%d-%m-%Y", errors="coerce")
    if df["tarih"].isna().any():      # eskiden sessizce atılırdı
        raise ValueError(f"tarihi çözülemeyen {int(df['tarih'].isna().sum())} kayıt (örn. {ham[df['tarih'].isna()].iloc[0]!r})")
    return df.sort_values("tarih").reset_index(drop=True)


def denetle(df):
    """Haftalık tablo: kesintisiz, boş hücresiz, özdeşlikleri tutan, ileri tarihsiz olmalı."""
    seriler = list(SERIES.values())
    if df.empty:
        raise ValueError("hiç dolu hafta yok")
    aralik = df["tarih"].diff().dt.days.dropna()
    if (aralik != 7).any():
        i = aralik[aralik != 7].index[-1]
        raise ValueError(f"haftalık dizi kesintili ({df.loc[i - 1, 'tarih']:%d.%m.%Y} → {df.loc[i, 'tarih']:%d.%m.%Y}: {int(aralik[i])} gün)")
    bos = [f"{r['tarih']:%d.%m.%Y} ({', '.join(k for k in seriler if pd.isna(r[k]))})" for _, r in df.iterrows() if r[seriler].isna().any()]
    if bos:
        raise ValueError(f"boş hücre: {'; '.join(bos[-4:])}" + (f" (+{len(bos) - 4} hafta)" if len(bos) > 4 else ""))
    kotu = df[(df["yerlesik_toplam"] - df["gercek_kisiler"] - df["tuzel_kisiler"]).abs() > TOL]
    if len(kotu):
        raise ValueError(f"toplam ≠ gerçek + tüzel: {', '.join(f'{t:%d.%m.%Y}' for t in kotu['tarih'].tail(4))}")
    kotu = df[(df["gercek_kisiler"] - df["gk_usd"] - df["gk_eur"] - df["gk_diger"] - df["gk_altin"]).abs() > TOL]
    if len(kotu):
        raise ValueError(f"gerçek kişiler ≠ USD + EUR + diğer + kıymetli maden: {', '.join(f'{t:%d.%m.%Y}' for t in kotu['tarih'].tail(4))}")
    if df["tarih"].max() > bugun():
        raise ValueError(f"ileri tarihli hafta var ({df['tarih'].max():%d.%m.%Y})")


def geri_gitmez(df):
    """Yeni tablo önceki dosyadan geriye gidemez."""
    if not OUT.exists():
        return
    try:
        eski = pd.read_excel(OUT, sheet_name="Haftalik")
        eski_son, eski_n = pd.to_datetime(eski["tarih"]).max(), len(eski)
    except Exception as e:
        print(f"  UYARI: önceki {OUT.name} okunamadı ({type(e).__name__}) — geriye gitme denetimi atlandı")
        return
    if df["tarih"].max() < eski_son:
        raise ValueError(f"yeni tablonun son haftası ({df['tarih'].max():%d.%m.%Y}) önceki dosyadan ({eski_son:%d.%m.%Y}) eski")
    if len(df) < eski_n:
        raise ValueError(f"yeni tabloda {len(df)} hafta var, önceki dosyada {eski_n} hafta vardı")


def main():
    print("Yabancı Para Hareketi (DTH, Tablo 5) çekiliyor (EVDS3)...")
    items = fetch_items()
    print(f"  {len(items)} ham kayıt alındı")
    df = to_dataframe(items)
    # Sondaki tümüyle boş satırlar "henüz yayımlanmadı" demektir; atılır. Aradaki / yarım dolu satır hatadır (denetle).
    while len(df) and df.iloc[-1][list(SERIES.values())].isna().all():
        df = df.iloc[:-1]
    df = df.reset_index(drop=True)
    denetle(df)
    # Gerçek kişiler döviz kısmı = USD + EUR + Diğer (üçü de dolu — denetle boş hücreyi reddeder)
    df["gk_doviz"] = df["gk_usd"] + df["gk_eur"] + df["gk_diger"]

    cols = ["tarih", "yerlesik_toplam", "gercek_kisiler", "tuzel_kisiler",
            "gk_altin", "gk_doviz", "gk_usd", "gk_eur", "gk_diger"]
    df = df[cols]

    geri_gitmez(df)
    out = OUT
    df.to_excel(out, sheet_name="Haftalik", index=False)

    print(f"  {len(df)} hafta | {df['tarih'].min().date()} → {df['tarih'].max().date()}")
    print("\n  Son 3 hafta (Milyon USD):")
    for _, r in df.tail(3).iterrows():
        print(f"    {r['tarih'].date()}  toplam={r['yerlesik_toplam']:>9,.0f}  "
              f"gerçek={r['gercek_kisiler']:>8,.0f}  tüzel={r['tuzel_kisiler']:>9,.0f}  "
              f"altın={r['gk_altin']:>8,.0f}  döviz={r['gk_doviz']:>8,.0f}")
    # Tutarlılık kontrolü (toplam ≈ gerçek + tüzel)
    L = df.iloc[-1]
    fark = abs(L["yerlesik_toplam"] - (L["gercek_kisiler"] + L["tuzel_kisiler"]))
    print(f"\n  Kontrol: |toplam − (gerçek+tüzel)| = {fark:,.0f} mn USD")
    print(f"Kaydedildi: {out.name}")
    print("BAŞARILI")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"HATA: {e} — dosya YAZILMADI, önceki veri duruyor", file=sys.stderr)
        sys.exit(1)
