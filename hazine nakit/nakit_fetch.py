"""
Hazine Nakit Gerçekleşmeleri — HMB'den çeker ve ayrıştırır.
============================================================
Kaynak: HMB Kamu Finansmanı İstatistikleri sayfası (WordPress API). Dosya adı
kökü sabit ("Hazine-Nakit-Gerceklesmeleri-...") olduğundan güncel URL otomatik
bulunur (her ay yeni klasör/hash'te yayınlanır).

Excel yapısı: yıl başına bir sheet; satırlar nakit kalemleri, sütunlar aylar
(Ocak..Aralık) + TOPLAM. Değerler Milyon TL. Satır etiketlerinde dipnot/formül
parantezleri vardır ("1. GELİRLER (2)", "5. NAKİT DENGESİ (1+4-2)") — normalize
edilerek eşleştirilir.

Not: Nakit Dengesi = Gelirler + Özelleştirme/Fon − Giderler. Negatif = nakit açığı.

Çıktı: nakit.xlsx  (Aylik sheet — tarih bazlı anahtar kalemler).

YA HEP YA HİÇ (05.12.2026): ay başlıklarında da dipnot işareti olabiliyor ("Ocak (6)", "Ağustos (8)"). Eski sürüm
başlığı birebir aradığı için 2022 ve 2023 sayfalarını ve Ağustos 2024 sütununu SESSİZCE atlıyordu: dosya 262 yerine
237 ayla yazılıyor, betik "BAŞARILI" diyordu (sayfada iki yıllık delik, 2024 kümülatifi bir ay eksik). Artık başlıklar
da normalize edilir ve tablo şu denetimlerden geçmeden HİÇBİR dosya yazılmaz (hata → çıkış 1, önceki dosya durur):
  • her yıl sayfasında ay başlık satırı ve bütün anahtar kalemler bulunur; yıllar arasında boşluk yoktur;
  • her yılın ayları Ocak'tan başlar ve kesintisizdir; son yıl dışındaki yıllar 12 aydır;
  • her ayda gelir + özelleştirme − gider = nakit dengesi ve finansman = −nakit dengesi (tablonun kendi tanımı);
  • ayların toplamı tablonun TOPLAM sütununu tutar (sütun kayması / eksik ay yakalanır);
  • içinde bulunulan aydan ileri veri olamaz; yeni tablo önceki dosyadan geriye gitmez (son ay daha eski, ay sayısı
    daha az olamaz).
"""
import io
import sys
import re
import requests
import pandas as pd
from pathlib import Path

HMB_PAGE_API = "https://www.hmb.gov.tr/portal/v2/pages?slug=kamu-finansmani-istatistikleri"
FILE_STEM = "Hazine-Nakit-Gerceklesmeleri"
SCRIPT_DIR = Path(__file__).parent

MONTHS = {"Ocak": 1, "Şubat": 2, "Mart": 3, "Nisan": 4, "Mayıs": 5, "Haziran": 6,
          "Temmuz": 7, "Ağustos": 8, "Eylül": 9, "Ekim": 10, "Kasım": 11, "Aralık": 12}

# Normalize edilmiş satır etiketi -> iç sütun adı.
ROWS = {
    "GELİRLER": "gelir",
    "GİDERLER": "gider",
    "FAİZ DIŞI GİDERLER": "faiz_disi_gider",
    "FAİZ ÖDEMELERİ": "faiz_odemesi",
    "FAİZ DIŞI DENGE": "faiz_disi_denge",
    "ÖZELLEŞTİRME ve FON GELİRLERİ": "ozellestirme",
    "NAKİT DENGESİ": "nakit_denge",
    "FİNANSMAN": "finansman",
    "BORÇLANMA": "borclanma_net",
    "DIŞ BORÇLANMA": "dis_borclanma_net",
    "İÇ BORÇLANMA": "ic_borclanma_net",
}


def norm(lab):
    """Dipnot/formül parantezlerini ve baştaki 'N.' numarasını atarak sadeleştir."""
    if not isinstance(lab, str):
        return ""
    s = re.sub(r"\([^)]*\)", "", lab)       # (2), (1+4-2), (NET) ...
    s = re.sub(r"^\s*\d+\.\s*", "", s)       # baştaki "1. " "2. " ...
    s = re.sub(r"\s+", " ", s).strip()
    return s


def discover_url():
    r = requests.get(HMB_PAGE_API, headers={"User-Agent": "Mozilla/5.0",
                     "Accept": "application/json"}, timeout=30)
    r.raise_for_status()
    content = r.json()[0]["content"]["rendered"]
    urls = re.findall(r'href="(https://ms\.hmb\.gov\.tr/uploads/\d{4}/\d{2}/[^"]+?\.xlsx?)"', content)
    for u in urls:
        if u.rsplit("/", 1)[-1].startswith(FILE_STEM):
            return u
    raise RuntimeError(f"'{FILE_STEM}' linki HMB sayfasında bulunamadı.")


ZORUNLU = ["gelir", "gider", "faiz_disi_gider", "faiz_odemesi", "faiz_disi_denge", "nakit_denge", "finansman",
           "borclanma_net", "ic_borclanma_net", "dis_borclanma_net"]      # her yayımlanmış ayda dolu olmalı
KIMLIK_TOL = 1.0      # Milyon TL — yuvarlama payı (bugünkü 262 ayda en büyük sapma 0,6'nın altında)
TOPLAM_TOL = 2.0


def parse_sheet(df, yil="?"):
    """Bir yıl sayfası → ({ay: {kalem: değer}}, {kalem: TOPLAM sütunu değeri}). Başlık satırı yoksa hata verir."""
    # Ay başlık satırını bul. Başlıklarda dipnot olabilir ("Ocak (6)") — norm() ile sadeleştirilir.
    hrow = None
    for i in range(min(12, len(df))):
        if any(norm(v) == "Ocak" for v in df.iloc[i].tolist()):
            hrow = i
            break
    if hrow is None:
        raise ValueError(f"{yil}: ay başlık satırı bulunamadı")
    basliklar = {c: norm(df.iloc[hrow, c]) for c in range(df.shape[1])}
    col_month = {c: MONTHS[b] for c, b in basliklar.items() if b in MONTHS}
    if len(set(col_month.values())) != len(col_month):
        raise ValueError(f"{yil}: aynı ay başlığı birden çok sütunda")
    toplam_col = [c for c, b in basliklar.items() if b == "TOPLAM"]
    # ay -> {clean: value}. İlk eşleşen satır kazanır (alt tekrarlara karşı koruma).
    recs, toplam = {}, {}
    seen = set()
    for i in range(df.shape[0]):
        key = norm(df.iloc[i, 1])
        if key in ROWS and key not in seen:
            seen.add(key)
            clean = ROWS[key]
            for c, m in col_month.items():
                v = df.iloc[i, c]
                if isinstance(v, (int, float)) and pd.notna(v):
                    recs.setdefault(m, {})[clean] = float(v)
            if toplam_col:
                v = df.iloc[i, toplam_col[0]]
                if isinstance(v, (int, float)) and pd.notna(v):
                    toplam[clean] = float(v)
    return recs, toplam


def ayristir(content):
    """Ham HMB dosyası (bayt) → denetimden geçmiş aylık tablo. Tutarsızlıkta ValueError; hiçbir şey yazmaz."""
    xls = pd.ExcelFile(io.BytesIO(content), engine="xlrd")
    rows, sorun, yillar = [], [], []
    for sn in xls.sheet_names:
        try:
            year = int(str(sn).strip())
        except ValueError:
            continue
        yillar.append(year)
        df = pd.read_excel(xls, sheet_name=sn, header=None)
        recs, toplam = parse_sheet(df, year)
        # yalnızca gelir DOLU ve sıfırdan farklı aylar (yayımlanmış aylar)
        aylar = sorted(m for m, d in recs.items() if d.get("gelir"))
        if aylar != list(range(1, len(aylar) + 1)):
            sorun.append(f"{year}: aylar kesintili ({aylar})")
        for m in aylar:
            d = recs[m]
            eksik = [k for k in ZORUNLU if d.get(k) is None]
            if eksik:
                sorun.append(f"{year}-{m:02d}: boş kalem {', '.join(eksik)}")
                continue
            fark = d["gelir"] + d.get("ozellestirme", 0.0) - d["gider"] - d["nakit_denge"]
            if abs(fark) > KIMLIK_TOL:
                sorun.append(f"{year}-{m:02d}: gelir + özelleştirme − gider ≠ nakit dengesi (fark {fark:,.1f})")
            if abs(d["finansman"] + d["nakit_denge"]) > KIMLIK_TOL:
                sorun.append(f"{year}-{m:02d}: finansman ≠ −nakit dengesi")
            row = {"yil": year, "ay": m}
            row.update(d)
            rows.append(row)
        for k in ("gelir", "gider", "nakit_denge") if aylar else ():      # ayı olmayan (henüz boş) sayfada TOPLAM aranmaz
            if k not in toplam:
                sorun.append(f"{year}: TOPLAM sütununda {k} yok")
            elif abs(sum(recs[m].get(k, 0.0) for m in aylar) - toplam[k]) > TOPLAM_TOL:
                sorun.append(f"{year}: {k} aylarının toplamı TOPLAM sütununu tutmuyor "
                             f"({sum(recs[m].get(k, 0.0) for m in aylar):,.0f} / {toplam[k]:,.0f})")
    if not yillar:
        raise ValueError("dosyada yıl sayfası yok")
    if sorted(yillar) != list(range(min(yillar), max(yillar) + 1)):
        sorun.append(f"yıl sayfaları kesintili ({sorted(yillar)})")
    out = pd.DataFrame(rows)
    if not out.empty:
        say = out.groupby("yil")["ay"].count()
        son_yil = int(say.index.max())          # ayı olan son yıl; sonrasındaki sayfalar henüz boş şablondur
        yarim = [f"{y} ({say.get(y, 0)} ay)" for y in yillar if y < son_yil and say.get(y, 0) != 12]
        if yarim:
            sorun.append("12 ay olmayan geçmiş yıl: " + ", ".join(yarim))
    if sorun:
        raise ValueError("kaynak tablo tutarsız — " + "; ".join(sorun[:8]) + (f" (+{len(sorun) - 8})" if len(sorun) > 8 else ""))
    if out.empty:
        raise ValueError("tablodan hiç ay okunamadı")
    out["tarih"] = pd.to_datetime(dict(year=out["yil"], month=out["ay"], day=1))
    out = out.sort_values("tarih").reset_index(drop=True)
    cols = ["tarih", "yil", "ay", "gelir", "gider", "faiz_disi_gider", "faiz_odemesi",
            "faiz_disi_denge", "ozellestirme", "nakit_denge", "finansman",
            "borclanma_net", "ic_borclanma_net", "dis_borclanma_net"]
    return out[[c for c in cols if c in out.columns]]


def geri_gitmez(out, out_path):
    """Yeni tablo önceki dosyadan geriye gidemez (eksik gelen kaynak eski, doğru dosyanın üstüne yazılmasın)."""
    if not out_path.exists():
        return
    try:
        eski = pd.read_excel(out_path, sheet_name="Aylik")
        eski_son, eski_n = pd.to_datetime(eski["tarih"]).max(), len(eski)
    except Exception as e:
        print(f"  UYARI: önceki {out_path.name} okunamadı ({type(e).__name__}) — geriye gitme denetimi atlandı")
        return
    if out["tarih"].max() < eski_son:
        raise ValueError(f"yeni tablonun son ayı ({out['tarih'].max():%m.%Y}) önceki dosyadan ({eski_son:%m.%Y}) eski")
    if len(out) < eski_n:
        raise ValueError(f"yeni tabloda {len(out)} ay var, önceki dosyada {eski_n} ay vardı")


def main():
    print("Hazine Nakit Gerçekleşmeleri çekiliyor (HMB)...")
    url = discover_url()
    print(f"  URL: {url.rsplit('/', 1)[-1]}")
    # HMB dosya sunucusu (ms.hmb.gov.tr) bulut koşusuna zaman zaman geç yanıt veriyor (16–17.12.2026: üç koşu üst üste zaman aşımı):
    # tek denemede bırakma, artan bekleme ile üç kez dene.
    import time
    for deneme in range(3):
        try:
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=(20, 120))
            r.raise_for_status()
            break
        except (requests.Timeout, requests.ConnectionError) as e:
            if deneme == 2:
                raise
            print(f"  ~ HMB yanıt vermedi ({type(e).__name__}) — {30 * (deneme + 1)} sn sonra yeniden denenecek")
            time.sleep(30 * (deneme + 1))
    content = r.content

    out = ayristir(content)                     # tutarsızsa hata verir; buraya kadar hiçbir dosya yazılmadı
    if out["tarih"].max() >= pd.Timestamp.today().normalize().replace(day=1):
        raise ValueError(f"tabloda içinde bulunulan aydan ileri veri var ({out['tarih'].max():%m.%Y})")
    out_path = SCRIPT_DIR / "nakit.xlsx"
    geri_gitmez(out, out_path)

    (SCRIPT_DIR / "nakit_kaynak.xls").write_bytes(content)
    out.to_excel(out_path, sheet_name="Aylik", index=False)

    last = out.iloc[-1]
    print(f"  {len(out)} ay | {out['tarih'].min().date()} → {out['tarih'].max().date()}")
    print(f"  Son ay ({last['tarih'].strftime('%m.%Y')}), Milyon TL:")
    for c in ["gelir", "gider", "faiz_odemesi", "faiz_disi_denge", "nakit_denge", "borclanma_net"]:
        if c in out.columns and pd.notna(last[c]):
            print(f"    {c:18s} {last[c]:>14,.0f}")
    print(f"Kaydedildi: {out_path.name}")
    print("BAŞARILI")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"HATA: {e} — dosyalar YAZILMADI, önceki veri duruyor", file=sys.stderr)
        sys.exit(1)
