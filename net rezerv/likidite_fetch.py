"""
TCMB Uluslararası Rezervler ve Döviz Likiditesi (URDL) — haftalık şablon.
=========================================================================
Kaynak: TCMB "Veri (Tablolar) - Haftalık" sayfasındaki URDL_*.zip (IMF rezerv
şablonu; her hafta yeni dosya/UUID ile yayınlanır — link otomatik bulunur).

Çekilen kalemler (Milyon USD):
  I.A    Resmi rezerv varlıkları (altın dahil brüt)
  I.A.1  Döviz varlıkları
  I.A.4  Altın
  II.2   Yurt içi para karşılığı forward/future (swap forward bacağı) — negatif
  II.3   Diğer (repo/ters repo vb.) — işaretli
  swap_toplam = II.2 + II.3   →  "swap hariç net rezerv" = Net UR + swap_toplam

Dosyada yalnız son 3 kolon (önceki ay sonu + son 2 Cuma) bulunur; script her
koşuda mevcut likidite.xlsx ile BİRLEŞTİRİR (tarih bazlı upsert) — zamanla
tarihsel seri birikir.

Geçmişteki boşluklar (30.11.2026): aynı şablonun AYLIK serisi EVDS'de vardır (bie_ulusdovlkd); dosyada olmayan ay
sonları oradan tamamlanır (EVDS_API_KEY varsa). Böylece yabancı merkez bankası swaplarının (−II.2 − yurt içi döviz
swap stoku) geçmişi aylık çözünürlükte kesintisiz olur; anahtar yoksa ya da çağrı düşerse haftalık akış aynen çalışır.

Çıktı: likidite.xlsx

YA HEP YA HİÇ (05.12.2026): eski sürüm tabloda bulamadığı kalemi sessizce atlıyor, swap toplamını eldeki tek kalemle
hesaplıyor (II.3 satırının etiketi değişse toplam = yalnız II.2 olurdu) ve bu yarım kaydı dosyadaki doğru haftanın ÜSTÜNE
yazıyordu; tarihe çevrilemeyen sütun da sessizce atlanıyordu. Artık şunlardan biri tutmazsa dosya YAZILMAZ (çıkış 1,
önceki dosya durur): başlıktaki her sütun tarihe çevrilir, tarihler artan sırada ve ileri tarihli değil; beş kalemin her
biri tabloda tam bir kez bulunur ve her tarih için sayıdır; I.A = I.A.1 + … + I.A.5 (alt kalemler bulunabiliyorsa);
kaynak dosya elimizdeki son haftadan eski değil ve en çok 24 gün eski; dosyada boş hücre kalmaz, kayıt sayısı azalmaz.
"""
import io
import os
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

SAYFA = ("https://www.tcmb.gov.tr/wps/wcm/connect/TR/TCMB+TR/Main+Menu/"
         "Istatistikler/Odemeler+Dengesi+ve+Ilgili+Istatistikler/"
         "Uluslararasi+Rezervler+ve+Doviz+Likiditesi/Veri+%28Tablolar%29+-+Haftalik")
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"}
SCRIPT_DIR = Path(__file__).parent
OUT = SCRIPT_DIR / "likidite.xlsx"

AYLAR = {"ocak": 1, "şubat": 2, "mart": 3, "nisan": 4, "mayıs": 5, "haziran": 6,
         "temmuz": 7, "ağustos": 8, "eylül": 9, "ekim": 10, "kasım": 11, "aralık": 12}

# Satır etiketi (başlangıç eşleşmesi) -> kolon adı
SATIRLAR = [
    ("I.A. Resmi rezerv", "resmi_rezerv"),
    ("I.A.1 Döviz varlıkları", "doviz"),
    ("I.A.4 Altın", "altin"),
    ("II.2. Yurt içi para karşılığında", "swap_forward"),
    ("II.3. Diğer", "diger"),
]
# Yalnız doğrulama için okunan alt kalemler (dosyaya yazılmaz): I.A = I.A.1 + I.A.2 + I.A.3 + I.A.4 + I.A.5.
# Etiketleri değişirse çekim durmaz, yalnız özdeşlik denetimi atlanır (uyarı yazılır).
DOGRULAMA = [("I.A.2 IMF", "imf"), ("I.A.3 SDR", "sdr"), ("I.A.5 Diğer rezerv", "diger_rezerv")]
OZDESLIK_TOL = 3.0     # Milyon USD (yuvarlama)
BAYAT_GUN = 24         # tablo Perşembe günleri bir hafta gecikmeyle yayımlanır: olağan en çok 13 gün


def bugun():
    return pd.Timestamp.today().normalize()


EVDS = "https://evds3.tcmb.gov.tr/igmevdsms-dis"
# EVDS aylık şablon (bie_ulusdovlkd) → dosyadaki kolonlar
AYLIK = {"TP.REZVARPD.K1": "resmi_rezerv", "TP.REZVARPD.K2": "doviz", "TP.REZVARPD.K10": "altin",
         "TP.DOVVARNC.K14": "swap_forward", "TP.DOVVARNC.K23": "diger"}


def evds_aylik():
    """Şablonun aylık geçmişi (ay sonu tarihli). Anahtar yoksa boş tablo döner."""
    anahtar = os.environ.get("EVDS_API_KEY") or os.environ.get("TCMB_API_KEY")
    if not anahtar:
        return pd.DataFrame()
    url = f"{EVDS}/series={'-'.join(AYLIK)}&startDate=01-12-2021&endDate={pd.Timestamp.today():%d-%m-%Y}&type=json"
    r = requests.get(url, headers={"key": anahtar, "User-Agent": "Mozilla/5.0"}, timeout=60)
    r.raise_for_status()
    satirlar = []
    for it in r.json().get("items", []):
        yil, ay = str(it["Tarih"]).split("-")
        d = {"tarih": pd.Timestamp(int(yil), int(ay), 1) + pd.offsets.MonthEnd(0)}
        for kod, ad in AYLIK.items():
            v = it.get(kod.replace(".", "_"))
            d[ad] = None if v in (None, "", "ND") else float(v)
        if all(d.get(ad) is not None for ad in AYLIK.values()):      # yarım ay eklenmez (eskiden II.2 doluysa yeterdi)
            satirlar.append(d)
    df = pd.DataFrame(satirlar)
    if len(df):
        df["swap_toplam"] = df["swap_forward"] + df["diger"]
    return df


def zip_url_bul():
    r = requests.get(SAYFA, headers=UA, timeout=30)
    r.raise_for_status()
    m = re.search(r'href="(/wps/wcm/connect/[^"]*URDL_\d+\.zip\?MOD=AJPERES[^"]*)"', r.text)
    if not m:
        raise RuntimeError("URDL zip linki sayfada bulunamadı.")
    return "https://www.tcmb.gov.tr" + m.group(1).replace("&amp;", "&")


def kolon_tarihi(v):
    """Kolon başlığını tarihe çevirir: datetime, '13.05.2022' ya da 'Haziran 2026' (ay sonu)."""
    if isinstance(v, datetime):
        return pd.Timestamp(v).normalize()
    s = str(v).strip().lower()
    m = re.fullmatch(r"(\d{1,2})[./](\d{1,2})[./](\d{4})", s)
    if m:  # eski şablonlarda tarihler metin
        return pd.Timestamp(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    for ad, no in AYLAR.items():
        if s.startswith(ad):
            yil = int(re.search(r"(\d{4})", s).group(1))
            return pd.Timestamp(yil, no, 1) + pd.offsets.MonthEnd(0)
    return None


def main():
    print("URDL (rezerv/likidite şablonu) çekiliyor...")
    url = zip_url_bul()
    print(f"  URL: ...{url.split('/')[-1][:40]}")
    yanit = requests.get(url, headers=UA, timeout=60)
    yanit.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(yanit.content))
    xlsx_adi = next(n for n in z.namelist() if n.lower().endswith(".xlsx"))
    df = pd.read_excel(io.BytesIO(z.read(xlsx_adi)), header=None)

    # Başlık satırı: '(Milyon ABD Doları)' içeren satır; sonraki kolonlar tarihler
    hrow = next(i for i in range(len(df))
                if any("Milyon ABD" in str(v) for v in df.iloc[i].tolist()))
    # Başlıkta birim hücresinden sonraki her dolu hücre bir tarihtir (önceki ay sonu + o ayın Cumaları).
    birim_kol = next(c for c in range(df.shape[1]) if "Milyon ABD" in str(df.iloc[hrow, c]))
    tarihler = {}  # kolon indeksi -> tarih
    for c in range(birim_kol + 1, df.shape[1]):
        v = df.iloc[hrow, c]
        if pd.isna(v):
            continue
        t = kolon_tarihi(v)
        if t is None:      # eskiden sessizce atlanırdı
            raise RuntimeError(f"başlık hücresi tarihe çevrilemedi: {v!r}")
        tarihler[c] = t
    if not tarihler:
        raise RuntimeError("Tarih kolonları çözülemedi.")
    sirali = list(tarihler.values())
    if any(b <= a for a, b in zip(sirali, sirali[1:])):
        raise RuntimeError(f"başlıktaki tarihler artan sırada değil: {', '.join(f'{t:%d.%m.%Y}' for t in sirali)}")
    if sirali[-1] > bugun():
        raise RuntimeError(f"ileri tarihli sütun var ({sirali[-1]:%d.%m.%Y})")
    if (bugun() - sirali[-1]).days > BAYAT_GUN:
        raise RuntimeError(f"kaynak dosya bayat: son hafta {sirali[-1]:%d.%m.%Y}")

    # Her kalem tabloda TAM BİR KEZ bulunmalı ve her tarih için sayı olmalı (yarım kayıt yazılmaz).
    bulunan = {}      # ad -> [satır indeksleri]
    for i in range(len(df)):
        # Etiket ilk dolu metin hücresinde (genelde 1. kolon; 0. kolon boş)
        etiket = ""
        for c in range(min(3, df.shape[1])):
            v = df.iloc[i, c]
            if isinstance(v, str) and v.strip():
                etiket = v.strip()
                break
        for onek, ad in SATIRLAR + DOGRULAMA:
            if etiket.startswith(onek):
                bulunan.setdefault(ad, []).append(i)
                break

    def satir(onek, ad):
        ix = bulunan.get(ad, [])
        if len(ix) != 1:
            raise RuntimeError(f"'{onek}…' kalemi tabloda {len(ix)} kez bulundu (1 olmalı)")
        d = {}
        for c, t in tarihler.items():
            v = df.iloc[ix[0], c]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or pd.isna(v):
                raise RuntimeError(f"'{onek}…' kalemi {t:%d.%m.%Y} için sayı değil: {v!r}")
            d[t] = float(v)
        return d

    deger = {ad: satir(onek, ad) for onek, ad in SATIRLAR}
    try:
        ek = {ad: satir(onek, ad) for onek, ad in DOGRULAMA}
    except RuntimeError as e:
        ek = None
        print(f"  UYARI: I.A alt kalemleri okunamadı ({e}) — I.A özdeşliği denetlenemedi")
    for t in sirali:
        if ek is not None:
            fark = deger["resmi_rezerv"][t] - (deger["doviz"][t] + ek["imf"][t] + ek["sdr"][t] + deger["altin"][t] + ek["diger_rezerv"][t])
            if abs(fark) > OZDESLIK_TOL:
                raise RuntimeError(f"I.A ≠ I.A.1 + I.A.2 + I.A.3 + I.A.4 + I.A.5 ({t:%d.%m.%Y}: fark {fark:,.0f} mn USD)")
        elif deger["resmi_rezerv"][t] < deger["doviz"][t] + deger["altin"][t] - OZDESLIK_TOL:
            raise RuntimeError(f"I.A < I.A.1 + I.A.4 ({t:%d.%m.%Y})")

    yeni = pd.DataFrame([{"tarih": t, **{ad: deger[ad][t] for _, ad in SATIRLAR}} for t in sirali])
    yeni["swap_toplam"] = yeni["swap_forward"] + yeni["diger"]

    # Mevcutla birleştir (tarih upsert — yeni değerler eskiyi günceller)
    eski = None
    if OUT.exists():
        eski = pd.read_excel(OUT)
        eski["tarih"] = pd.to_datetime(eski["tarih"])
        if sirali[-1] < eski["tarih"].max():
            raise RuntimeError(f"kaynak dosyanın son haftası ({sirali[-1]:%d.%m.%Y}) elimizdeki son kayıttan ({eski['tarih'].max():%d.%m.%Y}) eski")
        birlesik = pd.concat([eski[~eski["tarih"].isin(yeni["tarih"])], yeni])
    else:
        birlesik = yeni
    birlesik = birlesik.sort_values("tarih").reset_index(drop=True)
    try:   # dosyada olmayan ay sonlarını EVDS aylık tablosundan tamamla (haftalık dosyadan gelen kayıtlara dokunulmaz)
        ay = evds_aylik()
        ek = ay[~ay["tarih"].isin(birlesik["tarih"])] if len(ay) else ay
        if len(ek):
            birlesik = pd.concat([birlesik, ek]).sort_values("tarih").reset_index(drop=True)
            print(f"  EVDS aylık tablodan {len(ek)} ay sonu eklendi ({ek['tarih'].min().date()} → {ek['tarih'].max().date()})")
    except Exception as e:
        print(f"  ~ EVDS aylık geçmiş alınamadı ({type(e).__name__}: {str(e)[:80]}) — haftalık veriyle devam")
    kolonlar = ["tarih"] + [ad for _, ad in SATIRLAR] + ["swap_toplam"]
    bos = birlesik[birlesik[kolonlar].isna().any(axis=1)]
    if len(bos):
        raise RuntimeError(f"dosyada boş hücre kalıyor: {', '.join(f'{t:%d.%m.%Y}' for t in bos['tarih'].tail(4))}")
    if eski is not None and len(birlesik) < len(eski):
        raise RuntimeError(f"yeni dosyada {len(birlesik)} kayıt var, önceki dosyada {len(eski)} kayıt vardı")
    birlesik.to_excel(OUT, index=False)

    print(f"  {len(yeni)} dönem işlendi; dosyada toplam {len(birlesik)} kayıt.")
    for _, r in yeni.sort_values("tarih").iterrows():
        print(f"  {r['tarih'].date()}  resmi={r.get('resmi_rezerv', float('nan')):>9,.0f}  "
              f"altın={r.get('altin', float('nan')):>8,.0f}  "
              f"swap_toplam={r.get('swap_toplam', float('nan')):>9,.0f} mn USD")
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
