"""
Merkezi Yönetim Bütçe Dengesi ve Finansmanı — HMB'den çeker ve ayrıştırır.
=========================================================================
Kaynak: HMB Kamu Finansmanı İstatistikleri sayfası (WordPress API). Dosya adı
kökü sabit ("Merkezi-Yonetim-Butce-Dengesi-ve-Finansmani-...") olduğundan
güncel URL otomatik bulunur (her ay yeni klasör/hash'te yayınlanır).

Excel yapısı: yıl başına bir sheet; satırlar bütçe kalemleri, sütunlar aylar
(Oca..Ara) + TOPLAM. Değerler Milyon TL.

HMB bu dosyayı aylık sonuçlar açıklandıktan günler-haftalar sonra yeniler. Aradaki
boşlukta eksik son ay(lar), sonuçların açıklandığı gün güncellenen Muhasebat Genel
Müdürlüğü "Konsolide Bütçe Denge Tablosu"ndan (cari yıl, Bin TL) tamamlanır. O tabloda
dolaysız/dolaylı vergi kırılımı yoktur; bu iki kolon HMB dosyası yenilenene dek boş kalır.

Çıktı: butce.xlsx  (Aylik sheet — tarih bazlı anahtar kalemler).

YA HEP YA HİÇ (05.12.2026): tablo şu denetimlerden geçmeden HİÇBİR dosya yazılmaz (hata → çıkış 1, önceki dosya durur):
  • HMB dosyası: her yıl sayfasında ay başlık satırı ve bütün kalemler bulunur (başlık/etiketteki dipnot işareti
    eşleşmeyi bozmaz — Hazine nakit tablosunda "Ocak (6)" başlığı iki yılı sessizce düşürmüştü); yıllar ve aylar
    kesintisizdir; her ayda gelir − gider = denge, gelir − faiz hariç gider = faiz dışı denge, faiz hariç + faiz = gider;
    ayların toplamı TOPLAM sütununu tutar.
  • Muhasebat tamamlaması: yıl düğümü KENDİ dalında aranır (eski kalıp, "Bütçe Dengesi" dalı henüz açılmamış yeni yıl
    düğümünden bir önceki yılın tablosuna taşabiliyordu → Ocak'ta geçen yılın ayları yeni yıl diye eklenirdi); tablonun
    başlığındaki yıl denetlenir; eklenen her ayda aynı muhasebe özdeşlikleri aranır.
  • Bitmiş tablo: aylar kesintisiz, içinde bulunulan aydan ileri veri yok ve ÖNCEKİ DOSYADAN GERİYE GİTMEZ. Muhasebat'a
    ulaşılamayan bir koşu, daha önce yayımlanmış son ayı dosyadan düşüremez (eskiden düşürüyordu: başlık ayı bir koşu
    geri, sonraki koşu ileri gidiyor, bülten de bunu "yeni veri" diye duyuruyordu).
"""
import io
import sys
import re
import time
import requests
import pandas as pd
from pathlib import Path

HMB_PAGE_API = "https://www.hmb.gov.tr/portal/v2/pages?slug=kamu-finansmani-istatistikleri"
FILE_STEM = "Merkezi-Yonetim-Butce-Dengesi-ve-Finansmani"
SCRIPT_DIR = Path(__file__).parent

MONTHS = {"Oca": 1, "Şub": 2, "Mar": 3, "Nis": 4, "May": 5, "Haz": 6,
          "Tem": 7, "Ağu": 8, "Eyl": 9, "Eki": 10, "Kas": 11, "Ara": 12}

# Excel'deki satır etiketi (kolon 1) -> iç sütun adı. Tam eşleşme kullanılır.
ROWS = {
    "MERKEZİ YÖNETİM BÜTÇE GELİRLERİ": "gelir",
    "Vergi Gelirleri": "vergi",
    "Dolaysız Vergiler": "dolaysiz_vergi",
    "Dolaylı Vergiler": "dolayli_vergi",
    "MERKEZİ YÖNETİM BÜTÇE HARCAMALARI": "gider",
    "Faiz Hariç Bütçe Giderleri": "faiz_haric_gider",
    "Faiz Giderleri": "faiz_gideri",
    "MERKEZİ YÖNETİM BÜTÇE FAİZ DIŞI DENGESİ": "faiz_disi_denge",
    "MERKEZİ YÖNETİM BÜTÇE DENGESİ": "denge",
}


def norm(v):
    """Başlık / satır etiketi: dipnot parantezleri ve fazla boşluk atılmış hâli ("Oca (1)" → "Oca")."""
    if not isinstance(v, str):
        return ""
    return re.sub(r"\s+", " ", re.sub(r"\([^)]*\)", "", v)).strip()


def indir(url, deneme=3, **kw):
    """requests.get + HTTP durum denetimi; geçici ağ hatasında 3 deneme (5 ve 10 sn arayla)."""
    son = None
    for i in range(deneme):
        try:
            r = requests.get(url, **kw)
            r.raise_for_status()
            return r
        except Exception as e:
            son = e
            if i < deneme - 1:
                time.sleep(5 * (i + 1))
    raise son


def discover_url():
    r = indir(HMB_PAGE_API, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=30)
    content = r.json()[0]["content"]["rendered"]
    urls = re.findall(r'href="(https://ms\.hmb\.gov\.tr/uploads/\d{4}/\d{2}/[^"]+?\.xlsx?)"', content)
    for u in urls:
        if u.rsplit("/", 1)[-1].startswith(FILE_STEM):
            return u
    raise RuntimeError(f"'{FILE_STEM}' linki HMB sayfasında bulunamadı.")


MUH_PAGE_API = "https://muhasebat.hmb.gov.tr/portal/v2/pages?slug=merkezi-yonetim-butce-istatistikleri"
MUH_FILES_API = "https://muhasebat.hmb.gov.tr/portal/v2/files"
MUH_STEM = "Merkezi-Yonetim-Konsolide-Butce-Denge-Tablosu-"
MONTHS_TAM = {"Ocak": 1, "Şubat": 2, "Mart": 3, "Nisan": 4, "Mayıs": 5, "Haziran": 6,
              "Temmuz": 7, "Ağustos": 8, "Eylül": 9, "Ekim": 10, "Kasım": 11, "Aralık": 12}
# Muhasebat denge tablosu satır etiketi -> iç sütun adı
MUH_ROWS = {
    "Gelirler": "gelir",
    "Vergi Gelirleri": "vergi",
    "Harcamalar": "gider",
    "1-Faiz Hariç Harcama": "faiz_haric_gider",
    "2-Faiz Harcamaları": "faiz_gideri",
    "Faiz Dışı Denge": "faiz_disi_denge",
    "Bütçe Dengesi": "denge",
}
UA = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}


TOL = 1.0            # Milyon TL — yuvarlama payı (bugünkü 250 ayda sapma yok)
TOPLAM_TOL = 2.0


def ozdeslik(d):
    """Bir ayın kalemleri arasındaki muhasebe özdeşlikleri → tutmayanların listesi (boş = tutarlı)."""
    kotu = []
    if abs(d["gelir"] - d["gider"] - d["denge"]) > TOL:
        kotu.append("gelir − gider ≠ denge")
    if abs(d["gelir"] - d["faiz_haric_gider"] - d["faiz_disi_denge"]) > TOL:
        kotu.append("gelir − faiz hariç gider ≠ faiz dışı denge")
    if abs(d["faiz_haric_gider"] + d["faiz_gideri"] - d["gider"]) > TOL:
        kotu.append("faiz hariç + faiz ≠ gider")
    return kotu


def muhasebat_dali(agac, year):
    """İstatistik ağacında yalnız '<yıl> Merkezi Yönetim…' düğümünün KENDİ dalı (sonraki yıl düğümüne kadar)."""
    dugumler = [(m.start(), int(m.group(1))) for m in re.finditer(r'data-name="(\d{4}) Merkezi Yönetim', agac)]
    for k, (konum, y) in enumerate(dugumler):
        if y == year:
            return agac[konum:dugumler[k + 1][0] if k + 1 < len(dugumler) else len(agac)]
    return None


def muhasebat_url(year):
    """İstatistik ağacındaki '<yıl> Merkezi Yönetim… → Bütçe Dengesi' düğümünün denge tablosu URL'si.
    Yıl düğümü ya da 'Bütçe Dengesi' dalı henüz yoksa None (yeni yılın ilk haftaları — olağan)."""
    agac = indir(MUH_PAGE_API, headers=UA, timeout=30).json()[0]["content"]["rendered"]
    dal = muhasebat_dali(agac, year)
    m = re.search(r'data-name="Bütçe Dengesi" data-id="(\d+)"', dal) if dal else None
    if not m:
        return None
    liste = indir(MUH_FILES_API, params={"name": "Bütçe Dengesi", "id": m.group(1)},
                  headers=UA, timeout=30).json()["content"]
    for u in re.findall(r'href="(https://ms\.hmb\.gov\.tr/uploads/[^"]+?\.xlsx?)"', liste):
        ad = u.rsplit("/", 1)[-1]
        if ad.startswith(MUH_STEM) and "Onceki-Yilla" not in ad:
            return u
    return None


def muhasebat_ayristir(content, year):
    """Muhasebat denge tablosu (bayt) → {ay: {kalem: Milyon TL}} (yalnız yayımlanmış aylar). Tutarsızlıkta ValueError."""
    import xlrd
    import xlrd.biffh
    # Dosyadaki bozuk sayı-biçimi dizgileri xlrd'yi düşürüyor; hücre değerlerini etkilemez
    xlrd.biffh.unicode = lambda b, enc: b.decode(enc, errors="replace")
    df = pd.read_excel(xlrd.open_workbook(file_contents=content), engine="xlrd",
                       sheet_name=0, header=None)
    baslik = " ".join(str(v) for v in df.iloc[:6].values.ravel() if isinstance(v, str))
    if f"{year} YILI" not in baslik:
        raise ValueError(f"Muhasebat tablosu {year} yılına ait değil (başlık: {baslik[:60]!r})")
    hrow = next((i for i in range(min(12, len(df)))
                 if any(norm(v) == "Ocak" for v in df.iloc[i].tolist())), None)
    if hrow is None:
        raise ValueError("Muhasebat tablosunda ay başlık satırı bulunamadı")
    col_month = {c: MONTHS_TAM[norm(df.iloc[hrow, c])] for c in range(df.shape[1])
                 if norm(df.iloc[hrow, c]) in MONTHS_TAM}
    recs = {}
    for i in range(df.shape[0]):
        lab = norm(df.iloc[i, 1])
        if lab in MUH_ROWS:
            for c, m in col_month.items():
                v = df.iloc[i, c]
                if isinstance(v, (int, float)) and pd.notna(v):
                    recs.setdefault(m, {})[MUH_ROWS[lab]] = float(v) / 1000.0   # Bin TL → Milyon TL
    recs = {m: d for m, d in recs.items() if d.get("gelir")}
    for m, d in sorted(recs.items()):
        eksik = [k for k in MUH_ROWS.values() if d.get(k) is None]
        if eksik:
            raise ValueError(f"Muhasebat {m:02d}.{year}: boş kalem {', '.join(eksik)}")
        kotu = ozdeslik(d)
        if kotu:
            raise ValueError(f"Muhasebat {m:02d}.{year}: {'; '.join(kotu)}")
    return recs


def muhasebat_aylar(year):
    """Muhasebat'ın cari yıl denge tablosu → {ay: {kalem: Milyon TL}}; tablo henüz yoksa {}."""
    url = muhasebat_url(year)
    if not url:
        return {}
    return muhasebat_ayristir(indir(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=60).content, year)


def muhasebat_tamamla(out):
    """HMB dosyasında henüz olmayan ayları Muhasebat tablosundan ekler; ortak aylarda dengeyi çapraz denetler."""
    eklenen = []
    for year in sorted({int(out["yil"].max()), bugun().year}):
        mevcut = set(out.loc[out["yil"] == year, "ay"])
        for m, d in sorted(muhasebat_aylar(year).items()):
            if m in mevcut:
                ref = out[(out["yil"] == year) & (out["ay"] == m)].iloc[0]
                if "denge" in d and abs(ref["denge"] - d["denge"]) > 1:
                    print(f"  UYARI: {m:02d}.{year} denge HMB {ref['denge']:,.0f} ≠ Muhasebat {d['denge']:,.0f}")
                continue
            out = pd.concat([out, pd.DataFrame([{"yil": year, "ay": m, **d}])], ignore_index=True)
            eklenen.append(f"{m:02d}.{year}")
    if eklenen:
        print(f"  + Muhasebat'tan tamamlanan ay(lar): {', '.join(eklenen)} "
              f"(vergi kırılımı HMB dosyası yenilenince dolar)")
    return out


def parse_sheet(df, year):
    """Bir yıl sayfası → ({ay: {kalem: değer}}, {kalem: TOPLAM sütunu değeri}). Başlık satırı yoksa hata verir."""
    # Ay başlık satırını bul (içinde 'Oca' geçen); başlıkta dipnot olabilir → norm()
    hrow = None
    for i in range(min(12, len(df))):
        if any(norm(v) == "Oca" for v in df.iloc[i].tolist()):
            hrow = i
            break
    if hrow is None:
        raise ValueError(f"{year}: ay başlık satırı bulunamadı")
    basliklar = {c: norm(df.iloc[hrow, c]) for c in range(df.shape[1])}
    col_month = {c: MONTHS[b] for c, b in basliklar.items() if b in MONTHS}
    if len(set(col_month.values())) != len(col_month):
        raise ValueError(f"{year}: aynı ay başlığı birden çok sütunda")
    toplam_col = [c for c, b in basliklar.items() if b == "TOPLAM"]
    # ay -> {clean: value}
    recs, toplam, gorulen = {}, {}, []
    for i in range(df.shape[0]):
        lab = norm(df.iloc[i, 1])
        if lab in ROWS:
            clean = ROWS[lab]
            gorulen.append(clean)
            for c, m in col_month.items():
                v = df.iloc[i, c]
                if isinstance(v, (int, float)) and pd.notna(v):
                    recs.setdefault(m, {})[clean] = float(v)
            if toplam_col:
                v = df.iloc[i, toplam_col[0]]
                if isinstance(v, (int, float)) and pd.notna(v):
                    toplam[clean] = float(v)
    yinelenen = sorted({k for k in gorulen if gorulen.count(k) > 1})
    if yinelenen:
        raise ValueError(f"{year}: aynı kalem birden çok satırda ({', '.join(yinelenen)})")
    return recs, toplam


def hmb_tablosu(content):
    """Ham HMB dosyası (bayt) → denetimden geçmiş aylık tablo (yil, ay, kalemler). Tutarsızlıkta ValueError."""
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
            eksik = [k for k in ROWS.values() if d.get(k) is None]
            if eksik:
                sorun.append(f"{year}-{m:02d}: boş kalem {', '.join(eksik)}")
                continue
            for k in ozdeslik(d):
                sorun.append(f"{year}-{m:02d}: {k}")
            row = {"yil": year, "ay": m}
            row.update(d)
            rows.append(row)
        for k in ("gelir", "gider", "denge") if aylar else ():      # ayı olmayan (henüz boş) sayfada TOPLAM aranmaz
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
    return out


def bugun():
    return pd.Timestamp.today()


def son_denetim(out):
    """Bitmiş tablo (HMB + Muhasebat): aylar kesintisiz, içinde bulunulan aydan ileri veri yok."""
    t = out["tarih"]
    tam = pd.date_range(t.min(), t.max(), freq="MS")
    if len(t) != len(tam) or t.duplicated().any():
        eksik = [f"{a:%m.%Y}" for a in tam if a not in set(t)]
        raise ValueError(f"aylık dizi kesintili (eksik: {', '.join(eksik[:6]) or 'yinelenen ay'})")
    if t.max() >= bugun().normalize().replace(day=1):
        raise ValueError(f"tabloda içinde bulunulan aydan ileri veri var ({t.max():%m.%Y})")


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
    print("Merkezi Yönetim Bütçe Dengesi çekiliyor (HMB)...")
    url = discover_url()
    print(f"  URL: {url.rsplit('/', 1)[-1]}")
    content = indir(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=60).content

    out = hmb_tablosu(content)                  # tutarsızsa hata verir; buraya kadar hiçbir dosya yazılmadı
    try:
        out = muhasebat_tamamla(out)
    except Exception as e:
        # Muhasebat'a ulaşılamadı / tablo tutarsız: HMB'nin son ayıyla devam edilir — ama bu, önceki dosyada
        # bulunan bir ayı düşürecekse aşağıdaki geri_gitmez koşuyu durdurur (dosya yazılmaz).
        print(f"  UYARI: Muhasebat tamamlama atlandı ({type(e).__name__}: {e}) — HMB dosyasındaki son ayla devam")
    out["tarih"] = pd.to_datetime(dict(year=out["yil"], month=out["ay"], day=1))
    out = out.sort_values("tarih").reset_index(drop=True)
    # Kolon sırası
    cols = ["tarih", "yil", "ay", "gelir", "vergi", "dolaysiz_vergi", "dolayli_vergi",
            "gider", "faiz_haric_gider", "faiz_gideri", "faiz_disi_denge", "denge"]
    out = out[[c for c in cols if c in out.columns]]

    out_path = SCRIPT_DIR / "butce.xlsx"
    son_denetim(out)
    geri_gitmez(out, out_path)

    (SCRIPT_DIR / "butce_kaynak.xls").write_bytes(content)
    out.to_excel(out_path, sheet_name="Aylik", index=False)

    last = out.iloc[-1]
    print(f"  {len(out)} ay | {out['tarih'].min().date()} → {out['tarih'].max().date()}")
    print(f"  Son ay ({last['tarih'].strftime('%m.%Y')}), Milyon TL:")
    for c in ["gelir", "gider", "faiz_gideri", "faiz_disi_denge", "denge"]:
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
