"""
TCMB EVDS API'sinden cari işlemler dengesi verisini çeker; çeyreklik tabloyu AYLIK veriden kurar.

Seriler (EVDS'de aylık yayımlanır, Milyon USD):
  TP.ODEAYRSUNUM6.Q1   - Cari Islemler Hesabi
  TP.ODEAYRSUNUM6.Q101 - Finans Hesabi
  TP.ODEAYRSUNUM6.Q210 - Net Hata ve Noksan

Çıktı: cari_acik_son.xlsx / .csv — satır başına bir çeyrek ("2026-Q3").

YALNIZ TAMAMLANMIŞ ÇEYREKLER (05.12.2026): eski sürüm EVDS'den hazır çeyreklik toplam (frequency=6) istiyordu. EVDS,
içinde bulunulan çeyreği o güne kadar yayımlanmış 1-2 ayın toplamıyla veriyor; site de bunu tam çeyrek gibi gösteriyordu:
11.09–15.10.2026 arasında "Son dönem (2026-Q3) 36 milyon USD … son dört çeyrek 46,0 milyar USD açık" (yalnız Temmuz),
15.10–13.11 arasında "3.964 … 42,7"; doğru rakam (7.499 / 39,2) ancak Eylül verisi gelince göründü. Sorun her üç ayın
ikisinde yineleniyordu. Artık aylık veri çekilir, çeyrekler burada toplanır ve yalnız ÜÇ AYI DA YAYIMLANMIŞ çeyrekler
yazılır (63 çeyrekte EVDS'nin kendi çeyreklik toplamıyla birebir aynı). Çeyreği tamamlanmamış aylar bu dosyaya girmez;
güncel aylık görünüm cari_bilesen.xlsx'ten gelir (12 aylık toplam, sayfada ve ana sayfa kartında ayrı cümle).

YA HEP YA HİÇ: aşağıdaki denetimlerden biri tutmazsa HİÇBİR dosya yazılmaz (hata → çıkış 1, önceki dosya durur):
  • yanıt boş değil (3 deneme); üç serinin de ayları kesintisiz ve hepsi aynı ayda bitiyor; arada boş hücre yok;
  • içinde bulunulan aydan ileri veri yok;
  • yeni tablonun son çeyreği önceki dosyadakinden eski değil.
"""
import os
import re
import sys
import time
import requests
import pandas as pd
from datetime import datetime
from pathlib import Path

API_KEY = os.environ.get("EVDS_API_KEY", "")
OUT_DIR = Path(__file__).parent

SERIES = {
    "TP.ODEAYRSUNUM6.Q1":   "Cari Islemler Hesabi",
    "TP.ODEAYRSUNUM6.Q101": "Finans Hesabi",
    "TP.ODEAYRSUNUM6.Q210": "Net Hata ve Noksan",
}


def bugun():
    return pd.Timestamp.today()


def fetch_evds(start_date="01-01-2010", end_date=None, deneme=3):
    """EVDS API'den AYLIK veriyi çeker (doğal sıklık). Geçici hatada 3 deneme; boş yanıt hatadır."""
    if end_date is None:
        end_date = bugun().strftime("%d-%m-%Y")

    series_str = "-".join(SERIES.keys())
    # EVDS3 (Ocak 2026'da gecildi) yeni endpoint. Sıklık parametresi YOK: çeyreklik toplamı EVDS'ye bırakmıyoruz.
    url = (
        f"https://evds3.tcmb.gov.tr/igmevdsms-dis/"
        f"series={series_str}"
        f"&startDate={start_date}"
        f"&endDate={end_date}"
        f"&type=json"
    )
    headers = {
        "key": API_KEY,
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json",
    }

    print(f"EVDS'den aylik veri cekiliyor: {start_date} -> {end_date}")
    son = None
    for i in range(deneme):
        try:
            response = requests.get(url, headers=headers, timeout=60)
            response.raise_for_status()
            items = response.json().get("items")
            if not items:
                raise ValueError("yanıtta kayıt yok")
            print(f"Toplam {len(items)} aylik kayit alindi")
            return items
        except Exception as e:
            son = e
            if i < deneme - 1:
                print(f"  EVDS deneme {i + 1} hatası ({type(e).__name__}) — yeniden")
                time.sleep(5 * (i + 1))
    raise RuntimeError(f"EVDS verisi alınamadı ({type(son).__name__}: {son})")


def aylik_tablo(items):
    """JSON kayıtları → denetimden geçmiş aylık tablo (tarih + üç seri). Tutarsızlıkta ValueError."""
    rows = []
    for item in items:
        m = re.fullmatch(r"(\d{4})-(\d{1,2})", str(item.get("Tarih", "")).strip())
        if not m:
            raise ValueError(f"beklenmeyen tarih biçimi: {item.get('Tarih')!r} (aylık 'YYYY-A' bekleniyordu)")
        row = {"tarih": pd.Timestamp(int(m.group(1)), int(m.group(2)), 1)}
        for code, label in SERIES.items():
            # EVDS seri kodundaki noktayı _ olarak döndürüyor
            val = item.get(code.replace(".", "_"), item.get(code))
            try:
                row[label] = None if val in (None, "", "ND") else float(str(val).replace(",", "."))
            except (ValueError, TypeError):
                row[label] = None
        rows.append(row)
    a = pd.DataFrame(rows).sort_values("tarih").reset_index(drop=True)
    if a["tarih"].duplicated().any():
        raise ValueError("aynı ay birden çok kez geldi")
    etiketler = list(SERIES.values())
    # Sondaki tümüyle boş aylar "henüz yayımlanmadı" demektir; atılır. Bir kısmı dolu ay ise hatadır (aşağıda).
    while len(a) and a.iloc[-1][etiketler].isna().all():
        a = a.iloc[:-1]
    if a.empty:
        raise ValueError("hiç dolu ay yok")
    tam = pd.date_range(a["tarih"].min(), a["tarih"].max(), freq="MS")
    if len(a) != len(tam):
        eksik = [f"{t:%m.%Y}" for t in tam if t not in set(a["tarih"])]
        raise ValueError(f"aylık dizi kesintili (eksik: {', '.join(eksik[:6])})")
    bos = [f"{r['tarih']:%m.%Y} ({', '.join(k for k in etiketler if pd.isna(r[k]))})"
           for _, r in a.iterrows() if r[etiketler].isna().any()]
    if bos:
        raise ValueError(f"boş hücre: {'; '.join(bos[:6])}")
    if a["tarih"].max() >= bugun().normalize().replace(day=1):
        raise ValueError(f"içinde bulunulan aydan ileri veri var ({a['tarih'].max():%m.%Y})")
    return a


def ceyrek_tablo(a):
    """Aylık tablo → yalnız üç ayı da yayımlanmış çeyrekler ("2026-Q3"); yarım çeyrek yazılmaz."""
    etiketler = list(SERIES.values())
    a = a.assign(_c=a["tarih"].dt.to_period("Q"))
    g = a.groupby("_c")
    say = g["tarih"].count()
    toplam = g[etiketler].sum()
    tam = toplam[say == 3]
    yarim = say[say != 3]
    # Yarım çeyrek yalnız iki uçta olabilir (ilk çeyrek başlangıç tarihinden, son çeyrek henüz yayımlanmamış aylardan);
    # aylık dizi kesintisiz olduğundan aradaki bir çeyrek yarım kalamaz.
    if len(yarim):
        print("  yarım çeyrek yazılmadı: " + ", ".join(f"{c.year}-Q{c.quarter} ({n} ay)" for c, n in yarim.items()))
    if tam.empty:
        raise ValueError("tamamlanmış çeyrek yok")
    df = tam.reset_index()
    df.insert(0, "Tarih", [f"{c.year}-Q{c.quarter}" for c in df["_c"]])
    return df.drop(columns=["_c"]).reset_index(drop=True)


def _ceyrek_sira(s):
    """'2010-Q1' -> 2010.0, 2010.25, ... (karşılaştırma için); çözülemezse None"""
    m = re.fullmatch(r"(\d{4})-Q([1-4])", str(s).strip())
    return int(m.group(1)) + (int(m.group(2)) - 1) * 0.25 if m else None


def geri_gitmez(df, xlsx_path):
    """Yeni tablonun son çeyreği önceki dosyadakinden eski olamaz. (Satır sayısı karşılaştırılmaz: pencere her yıl
    başında bir yıl ileri kayar, tablo dört çeyrek kısalır — olağan.)"""
    if not xlsx_path.exists():
        return
    try:
        eski_son = _ceyrek_sira(pd.read_excel(xlsx_path)["Tarih"].iloc[-1])
    except Exception as e:
        eski_son = None
        print(f"  UYARI: önceki {xlsx_path.name} okunamadı ({type(e).__name__}) — geriye gitme denetimi atlandı")
    yeni_son = _ceyrek_sira(df["Tarih"].iloc[-1])
    if eski_son is not None and yeni_son < eski_son:
        raise ValueError(f"yeni tablonun son çeyreği ({df['Tarih'].iloc[-1]}) önceki dosyadakinden eski")


def save_data(df):
    """Veriyi xlsx ve csv olarak kaydeder."""
    out_dir = OUT_DIR
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    xlsx_path = out_dir / "cari_acik_son.xlsx"
    csv_path = out_dir / "cari_acik_son.csv"

    df.to_excel(xlsx_path, index=False, engine="openpyxl")
    df.to_csv(csv_path, index=False, encoding="utf-8-sig")

    # Tarih damgalı yedek
    backup_path = out_dir / f"cari_acik_{timestamp}.xlsx"
    df.to_excel(backup_path, index=False, engine="openpyxl")

    print(f"Kaydedildi: {xlsx_path}")
    print(f"Yedek:      {backup_path}")
    return xlsx_path


def main():
    # Son 15 yil
    yil = bugun().year - 15
    start = f"01-01-{yil}"

    items = fetch_evds(start_date=start)
    aylik = aylik_tablo(items)
    df = ceyrek_tablo(aylik)
    print(f"Aylik: {len(aylik)} ay ({aylik['tarih'].min():%m.%Y} -> {aylik['tarih'].max():%m.%Y}) | Ceyrek: {df.shape}")
    print(df.tail(8))
    geri_gitmez(df, OUT_DIR / "cari_acik_son.xlsx")

    out_path = save_data(df)
    print(f"BASARILI: {out_path.name}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"HATA: {e} — dosyalar YAZILMADI, onceki veri duruyor", file=sys.stderr)
        sys.exit(1)
