"""
TCMB Ödemeler Dengesi Gelişmeleri tablosunu EVDS'den çeker.

PDF bültenindeki "Tablo 1. Cari İşlemler Dengesi" formatını yeniden üretir:
  - Aylık (son ay vs önceki yıl aynı ay)
  - İlk N Ay Birikimli (yıl başından son aya kadar)
  - 12 Aylık Birikimli (son 12 ay vs önceki 12 ay)

Kaynak: bie_odeayrsunum6 grubundan aylık seriler.

YA HEP YA HİÇ (05.12.2026): eski sürümde boş gelen bir hücre tabloda 0 olarak, eksik bir ay da eksik toplamla
gösteriliyordu ("Altın hariç", "Diğer", "Gelir Dengesi" gibi türetilmiş satırlar eksik bileşeni sıfır sayıyordu; bir satır
hesaplanamazsa sessizce boş bırakılıyordu). Artık aylık tablo şu denetimlerden geçmeden HİÇBİR dosya yazılmaz
(hata → çıkış 1, önceki dosyalar durur):
  • yanıt boş değil (3 deneme); aylar kesintisiz; 16 serinin hiçbirinde boş hücre yok; içinde bulunulan aydan ileri veri yok;
  • ödemeler dengesi özdeşlikleri her ayda tutar: cari = dış ticaret + hizmetler + birincil + ikincil gelir;
    dış ticaret = ihracat − ithalat; hizmetler = gelir − gider; altın (net) = altın ihracatı − altın ithalatı;
  • yeni tablonun son ayı önceki dosyadakinden eski değil.
"""
import os
import re
import sys
import time
import requests
import pandas as pd
from pathlib import Path

API_KEY = os.environ.get("EVDS_API_KEY", "")
BASE_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"

# PDF tablosundaki kalemler ile EVDS seri kodları eşleşmesi
SERIES_MAP = {
    "Q1":  "Cari İşlemler Dengesi",
    "Q4":  "Dış Ticaret Dengesi",
    "Q5":  "Toplam Mal İhracatı",
    "Q6":  "Toplam Mal İthalatı",
    "Q17": "Parasal Olmayan Altın (net)",
    "Q18": "Altın İhracatı",
    "Q19": "Altın İthalatı",
    "Q20": "Hizmetler Dengesi",
    "Q21": "Hizmet Gelirleri",
    "Q22": "Hizmet Giderleri",
    "Q30": "Taşımacılık - Gelir",
    "Q31": "Taşımacılık - Gider",
    "Q42": "Seyahat - Gelir",
    "Q43": "Seyahat - Gider",
    "Q68": "Birincil Gelir Dengesi",
    "Q92": "İkincil Gelir Dengesi",
}


def bugun():
    return pd.Timestamp.today()


OUT_DIR = Path(__file__).parent
TOL = 1.5          # Milyon USD — seriler tam sayı; bugünkü 201 ayda sapma 0
OZDESLIK = [       # (ad, sol taraf, [(işaret, seri), ...])
    ("cari = dış ticaret + hizmetler + birincil + ikincil gelir", "Cari İşlemler Dengesi",
     [(1, "Dış Ticaret Dengesi"), (1, "Hizmetler Dengesi"), (1, "Birincil Gelir Dengesi"), (1, "İkincil Gelir Dengesi")]),
    ("dış ticaret = ihracat − ithalat", "Dış Ticaret Dengesi", [(1, "Toplam Mal İhracatı"), (-1, "Toplam Mal İthalatı")]),
    ("hizmetler = gelir − gider", "Hizmetler Dengesi", [(1, "Hizmet Gelirleri"), (-1, "Hizmet Giderleri")]),
    ("altın (net) = altın ihracatı − altın ithalatı", "Parasal Olmayan Altın (net)", [(1, "Altın İhracatı"), (-1, "Altın İthalatı")]),
]


def fetch_monthly_data(start_date="01-01-2010", deneme=3):
    """Tüm gerekli serileri AYLIK frekansta çeker. Geçici hatada 3 deneme; boş yanıt hatadır."""
    end_date = bugun().strftime("%d-%m-%Y")
    series_codes = [f"TP.ODEAYRSUNUM6.{k}" for k in SERIES_MAP.keys()]
    series_str = "-".join(series_codes)

    url = (
        f"{BASE_URL}/series={series_str}"
        f"&startDate={start_date}&endDate={end_date}"
        f"&type=json&frequency=5"  # 5 = aylık
    )
    headers = {"key": API_KEY, "User-Agent": "Mozilla/5.0", "Accept": "application/json"}

    print(f"EVDS aylık veri çekiliyor: {start_date} → {end_date}")
    son = None
    for i in range(deneme):
        try:
            r = requests.get(url, headers=headers, timeout=60)
            r.raise_for_status()
            items = r.json().get("items")
            if not items:
                raise ValueError("yanıtta kayıt yok")
            print(f"Toplam {len(items)} aylık kayıt alındı")
            return items
        except Exception as e:
            son = e
            if i < deneme - 1:
                print(f"  EVDS deneme {i + 1} hatası ({type(e).__name__}) — yeniden")
                time.sleep(5 * (i + 1))
    raise RuntimeError(f"EVDS verisi alınamadı ({type(son).__name__}: {son})")


def to_dataframe(items):
    """JSON kayıtları DataFrame'e çevirir ve denetler. Tutarsızlıkta ValueError; hiçbir şey yazmaz."""
    rows = []
    for item in items:
        m = re.fullmatch(r"(\d{4})-(\d{1,2})", str(item.get("Tarih", "")).strip())
        if not m:
            raise ValueError(f"beklenmeyen tarih biçimi: {item.get('Tarih')!r} (aylık 'YYYY-A' bekleniyordu)")
        row = {"Tarih": item.get("Tarih")}
        for q_code, label in SERIES_MAP.items():
            full_code = f"TP_ODEAYRSUNUM6_{q_code}"
            v = item.get(full_code)
            if v is None or v == "" or v == "ND":
                row[label] = None
            else:
                try:
                    row[label] = float(str(v).replace(",", "."))
                except (ValueError, TypeError):
                    row[label] = None
        row["Tarih_dt"] = pd.Timestamp(int(m.group(1)), int(m.group(2)), 1)
        rows.append(row)

    df = pd.DataFrame(rows)
    df = df.sort_values("Tarih_dt").reset_index(drop=True)
    etiketler = list(SERIES_MAP.values())
    # Sondaki tümüyle boş aylar "henüz yayımlanmadı" demektir; atılır. Bir kısmı dolu ay ise hatadır (aşağıda).
    while len(df) and df.iloc[-1][etiketler].isna().all():
        df = df.iloc[:-1]
    denetle(df)
    return df


def denetle(df):
    """Aylık tablo: kesintisiz, boş hücresiz, ileri tarihsiz ve ödemeler dengesi özdeşlikleri tutuyor olmalı."""
    etiketler = list(SERIES_MAP.values())
    if df.empty:
        raise ValueError("hiç dolu ay yok")
    if df["Tarih_dt"].duplicated().any():
        raise ValueError("aynı ay birden çok kez geldi")
    tam = pd.date_range(df["Tarih_dt"].min(), df["Tarih_dt"].max(), freq="MS")
    if len(df) != len(tam):
        eksik = [f"{t:%m.%Y}" for t in tam if t not in set(df["Tarih_dt"])]
        raise ValueError(f"aylık dizi kesintili (eksik: {', '.join(eksik[:6])})")
    bos = [f"{r['Tarih_dt']:%m.%Y} ({', '.join(k for k in etiketler if pd.isna(r[k]))})"
           for _, r in df.iterrows() if r[etiketler].isna().any()]
    if bos:
        raise ValueError(f"boş hücre: {'; '.join(bos[:5])}" + (f" (+{len(bos) - 5} ay)" if len(bos) > 5 else ""))
    if df["Tarih_dt"].max() >= bugun().normalize().replace(day=1):
        raise ValueError(f"içinde bulunulan aydan ileri veri var ({df['Tarih_dt'].max():%m.%Y})")
    for ad, sol, sag in OZDESLIK:
        fark = df[sol] - sum(isaret * df[k] for isaret, k in sag)
        kotu = df[fark.abs() > TOL]
        if len(kotu):
            raise ValueError(f"özdeşlik tutmuyor ({ad}): {', '.join(f'{t:%m.%Y}' for t in kotu['Tarih_dt'].tail(4))}")


def geri_gitmez(df):
    """Yeni tablonun son ayı önceki ham dosyadakinden eski olamaz."""
    ham = OUT_DIR / "odemeler_dengesi_raw.xlsx"
    if not ham.exists():
        return
    try:
        eski_son = pd.to_datetime(pd.read_excel(ham)["Tarih_dt"]).max()
    except Exception as e:
        print(f"  UYARI: önceki {ham.name} okunamadı ({type(e).__name__}) — geriye gitme denetimi atlandı")
        return
    if df["Tarih_dt"].max() < eski_son:
        raise ValueError(f"yeni tablonun son ayı ({df['Tarih_dt'].max():%m.%Y}) önceki dosyadan ({eski_son:%m.%Y}) eski")


def build_pdf_table(df):
    """PDF bülten tablosunu birebir formatta üretir."""
    # Son ay
    son = df.iloc[-1]
    son_dt = son["Tarih_dt"]
    son_yil = son_dt.year
    son_ay = son_dt.month

    # Önceki yıl aynı ay
    onc_dt = son_dt.replace(year=son_yil - 1)
    onc = df[df["Tarih_dt"] == onc_dt].iloc[0] if not df[df["Tarih_dt"] == onc_dt].empty else None

    # Birikimli (Yıl başından son aya kadar)
    bir_son = df[(df["Tarih_dt"].dt.year == son_yil) &
                  (df["Tarih_dt"].dt.month <= son_ay)]
    bir_onc = df[(df["Tarih_dt"].dt.year == son_yil - 1) &
                  (df["Tarih_dt"].dt.month <= son_ay)]

    # 12 aylık (son ay dahil son 12 ay)
    son12 = df.tail(12)
    onc12 = df.iloc[-24:-12] if len(df) >= 24 else None

    def s(row, col):
        """Tek değer al. (Boş hücre buraya gelemez: to_dataframe → denetle boş hücreli tabloyu reddeder.)"""
        if row is None:
            return None
        v = row[col] if isinstance(row, pd.Series) else row[col].iloc[0]
        if pd.isna(v):
            raise ValueError(f"boş hücre: {col}")
        return float(v)

    def total(rows, col):
        if rows is None or rows.empty:
            return None
        if rows[col].isna().any():
            raise ValueError(f"boş hücre: {col}")
        return float(rows[col].sum())

    # Tablo satırları (PDF sırasına göre) - HAM sayılar olarak sakla
    rows = []

    def add(label, fn, level=0):
        # Hata olursa satır sessizce boş bırakılmaz: istisna yukarı çıkar, dosya yazılmaz.
        ay_son = fn(son, mode="ay")
        ay_onc = fn(onc, mode="ay") if onc is not None else None
        bir_s = fn(bir_son, mode="bir")
        bir_o = fn(bir_onc, mode="bir") if bir_onc is not None and not bir_onc.empty else None
        y12_s = fn(son12, mode="bir")
        y12_o = fn(onc12, mode="bir") if onc12 is not None else None

        def to_int(v):
            return None if v is None else int(round(v))

        rows.append({
            "Kalem": label,
            "_level": level,
            "Aylık (Cari)": to_int(ay_son),
            "Aylık (Önceki Yıl)": to_int(ay_onc),
            f"İlk {son_ay} Ay (Cari)": to_int(bir_s),
            f"İlk {son_ay} Ay (Önceki Yıl)": to_int(bir_o),
            "12 Aylık (Cari)": to_int(y12_s),
            "12 Aylık (Önceki Yıl)": to_int(y12_o),
        })

    # Helper
    def get(row_or_df, col, mode):
        if mode == "ay":
            return s(row_or_df, col)
        return total(row_or_df, col)

    # Cari İşlemler Dengesi
    add("Cari İşlemler Dengesi", lambda x, mode: get(x, "Cari İşlemler Dengesi", mode))
    add("Dış Ticaret Dengesi", lambda x, mode: get(x, "Dış Ticaret Dengesi", mode), 1)
    add("İhracat", lambda x, mode: get(x, "Toplam Mal İhracatı", mode), 2)
    add("Altın", lambda x, mode: get(x, "Altın İhracatı", mode), 3)
    add("Altın hariç",
        lambda x, mode: get(x, "Toplam Mal İhracatı", mode) - get(x, "Altın İhracatı", mode), 3)
    add("İthalat", lambda x, mode: get(x, "Toplam Mal İthalatı", mode), 2)
    add("Altın", lambda x, mode: get(x, "Altın İthalatı", mode), 3)
    add("Hizmetler Dengesi", lambda x, mode: get(x, "Hizmetler Dengesi", mode), 1)
    add("Hizmet Gelirleri", lambda x, mode: get(x, "Hizmet Gelirleri", mode), 2)
    add("Taşımacılık", lambda x, mode: get(x, "Taşımacılık - Gelir", mode), 3)
    add("Seyahat", lambda x, mode: get(x, "Seyahat - Gelir", mode), 3)
    add("Diğer",
        lambda x, mode: (get(x, "Hizmet Gelirleri", mode)
                         - get(x, "Taşımacılık - Gelir", mode)
                         - get(x, "Seyahat - Gelir", mode)), 3)
    add("Hizmet Giderleri", lambda x, mode: get(x, "Hizmet Giderleri", mode), 2)
    add("Taşımacılık", lambda x, mode: get(x, "Taşımacılık - Gider", mode), 3)
    add("Seyahat", lambda x, mode: get(x, "Seyahat - Gider", mode), 3)
    add("Diğer",
        lambda x, mode: (get(x, "Hizmet Giderleri", mode)
                         - get(x, "Taşımacılık - Gider", mode)
                         - get(x, "Seyahat - Gider", mode)), 3)
    add("Gelir Dengesi**",
        lambda x, mode: (get(x, "Birincil Gelir Dengesi", mode)
                         + get(x, "İkincil Gelir Dengesi", mode)), 1)
    # Cari İşlemler Dengesi (Altın hariç) = CİD - net altın (Q17)
    add("Cari İşlemler Dengesi (Altın hariç)",
        lambda x, mode: (get(x, "Cari İşlemler Dengesi", mode)
                         - get(x, "Parasal Olmayan Altın (net)", mode)))

    table_df = pd.DataFrame(rows)
    return table_df, son_dt


def save_outputs(raw_df, table_df, son_dt):
    out_dir = OUT_DIR
    raw_df.to_excel(out_dir / "odemeler_dengesi_raw.xlsx", index=False)
    # _level kolonu dashboard'da girinti için kullanılır, sakla
    table_df.to_excel(out_dir / "odemeler_dengesi_tablo.xlsx", index=False)
    print(f"Kaydedildi: odemeler_dengesi_raw.xlsx + odemeler_dengesi_tablo.xlsx")
    print(f"Son ay: {son_dt.strftime('%B %Y')}")


def main():
    items = fetch_monthly_data()
    df = to_dataframe(items)
    print(f"DataFrame: {df.shape}")
    table_df, son_dt = build_pdf_table(df)
    if table_df.drop(columns=["Kalem", "_level"]).isna().any().any():
        raise ValueError("tabloda boş hücre var")
    geri_gitmez(df)
    print("\n=== Tablo (son ay):", son_dt.strftime("%b %Y"), "===")
    print(table_df.drop(columns=["_level"]).to_string(index=False))
    save_outputs(df, table_df, son_dt)
    print("BAŞARILI")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"HATA: {e} — dosyalar YAZILMADI, önceki veri duruyor", file=sys.stderr)
        sys.exit(1)
