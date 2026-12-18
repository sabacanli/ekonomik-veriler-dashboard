"""
BDDK haftalık analiz tabloları — TL/USD Excel'lerinden iki özet tablo üretir.
=============================================================================
Kaynak: 'bddk veri çekme' scraper'ının ürettiği bddk_krediler_TL_*.xlsx ve
bddk_krediler_USD_*.xlsx. Her dosya 5 BLOK içerir (ayraç satırlarıyla):
  1) Sektör (toplam)          [dosya başı]
  2) "Mevduat - Kamu"         → Kamu
  3) "Mevduat - Yabancı"      → Yabancı Özel
  4) "Mevduat - Yerli Özel"   → Yerli Özel
  5) "Katılım"                → Katılım
Her blok ~53 haftalık zaman serisidir; kalem başına TP/YP/TOPLAM kolonları.

Üretilen tablolar (kullanıcının Excel şablonunun birebir karşılığı):
  Tablo 1: Menkul Değerler + Krediler + Bankalardan Alacaklar
  Tablo 2: Mevduat + Diğer Bilanço Kalemleri
Kolonlar: Toplam · Haftalık % · YtD % · Yıllık %  |  Sektör kırılımı
(Kamu / Yerli Özel / Yabancı Özel / Katılım — haftalık % değişim).

dashboard.py ve site_export.py tarafından ortak kullanılır.
"""
import pandas as pd
from pathlib import Path

# Excel'deki kalem sırası (Tarih=0. kolon; her kalem 3 kolon: TP, YP, TOPLAM)
# Devlet tahvili BDDK tablosunda ÜÇ ayrı portföyün altında "bilgi için" satırı olarak durur (hepsinin adı aynı):
#   devlet_tahvil      = Gerçeğe Uygun Değer Farkı K/Z'ye Yansıtılan Menkul Değerler altındaki
#   devlet_tahvil_dkg  = GUD Farkı Diğer Kapsamlı Gelire Yansıtılan Menkul Değerler altındaki
#   devlet_tahvil_itfa = İtfa Edilmiş Maliyeti Üzerinden Değerlenen Menkul Değerler altındaki
# Tabloda "Devlet Tahvilleri" satırı üçünün TOPLAMIDIR (DT_UC). 18.12.2026'ya kadar yalnız ilki çekiliyordu: rakam
# sektörün devlet tahvili portföyünün onda biri kadardı (kullanıcı fark etti).
ITEMS = ["menkul_toplam", "devlet_tahvil", "devlet_tahvil_dkg", "devlet_tahvil_itfa", "bank_alacak", "bank_alacak_yd",
         "kredi_toplam", "tuketici_bkk", "konut", "tasit", "ihtiyac", "bkk",
         "ticari", "kkart_kurumsal", "kmh_tuketici", "kmh_ticari",
         "mevduat", "mevduat_gk", "mevduat_tk",
         "bank_borc", "bank_borc_yd", "repo", "ihrac", "kkm"]

TP, YP, TOPLAM = 0, 1, 2
DT_UC = ("devlet_tahvil", "devlet_tahvil_dkg", "devlet_tahvil_itfa")

# Ayraç satırı -> grup anahtarı
GRUP_AYRAC = {"Mevduat - Kamu": "kamu", "Mevduat - Yabancı": "yabanci",
              "Mevduat - Yerli Özel": "yerli", "Katılım": "katilim"}
GRUP_SIRA = ["kamu", "yerli", "yabanci", "katilim"]  # tablo kolon sırası
GRUP_AD = {"sektor": "Sektör", "kamu": "Kamu", "yerli": "Yerli Özel", "yabanci": "Yabancı", "katilim": "Katılım"}

# Başlık satırında her kalemin ilk (TP) kolonunda geçmesi gereken ad — BDDK'nın kendi adlandırması, numaralar bilerek yok.
# Çekim betiği kalemleri sayfadaki yerlerine göre tıklar: sayfa değişir de yanlış kalem seçilirse kolon SAYISI tutar,
# içerik tutmaz (ör. "Konut" kolonuna başka bir kredi türü gelir). Başlık denetimi bunu yakalar (_parse_blocks).
BASLIK = {"menkul_toplam": "Toplam Menkul Değerler", "devlet_tahvil": "Devlet Tahvilleri", "devlet_tahvil_dkg": "Devlet Tahvilleri",
          "devlet_tahvil_itfa": "Devlet Tahvilleri", "bank_alacak": "Bankalardan Alacaklar",
          "bank_alacak_yd": "Yurtdışı Bankalar", "kredi_toplam": "Toplam Krediler",
          "tuketici_bkk": "Tüketici Kredileri ve Bireysel Kredi Kartları", "konut": "Konut", "tasit": "Taşıt", "ihtiyac": "İhtiyaç",
          "bkk": "Bireysel Kredi Kartları", "ticari": "Ticari ve Diğer Krediler", "kkart_kurumsal": "Kurumsal Kredi Kartları",
          "kmh_tuketici": "Kredili Mevduat Hesapları-Tüketici", "kmh_ticari": "Kredili Mevduat Hesapları-Taksitli Ticari",
          "mevduat": "Mevduat (Katılım Fonu)", "mevduat_gk": "Gerçek Kişiler", "mevduat_tk": "Ticari Kuruluşlar",
          "bank_borc": "Bankalara Borçlar", "bank_borc_yd": "Yurtdışı Bankalar", "repo": "Repo",
          "ihrac": "İhraç Edilen Menkul Kıymetler", "kkm": "Kur Korumalı"}


def _col(item, part):
    return 1 + 3 * ITEMS.index(item) + part


# (etiket, kaynak 'TL'|'USD', kalem, kolon, girinti, bölüm başı mı)
TABLO1 = [
    ("Toplam Menkul Değerler",             "TL",  "menkul_toplam",  TOPLAM, 0, True),
    ("TL Menkul Değerler",                 "TL",  "menkul_toplam",  TP,     1, False),
    ("Devlet Tahvilleri",                  "TL",  DT_UC,            TP,     2, False),
    ("YP Menkul Değerler (USD)",           "USD", "menkul_toplam",  YP,     1, False),
    ("Devlet Tahvilleri (USD)",            "USD", DT_UC,            YP,     2, False),
    ("Toplam Krediler (TL)",               "TL",  "kredi_toplam",   TOPLAM, 0, True),
    ("TL Krediler",                        "TL",  "kredi_toplam",   TP,     1, False),
    ("Ticari ve Diğer Krediler (TL)",      "TL",  "ticari",         TP,     1, False),
    ("Tüketici Kredileri ve B.K.K. (TL)",  "TL",  "tuketici_bkk",   TP,     1, False),
    ("Konut",                              "TL",  "konut",          TP,     2, False),
    ("Taşıt",                              "TL",  "tasit",          TP,     2, False),
    ("İhtiyaç",                            "TL",  "ihtiyac",        TP,     2, False),
    ("Kredili Mevduat Hes. — Tüketici (TL)","TL", "kmh_tuketici",   TP,     2, False),
    ("Kredili Mevduat Hes. — Taksitli Ticari (TL)","TL","kmh_ticari",TP,    2, False),
    ("Bireysel Kredi Kartları (TL)",       "TL",  "bkk",            TP,     1, False),
    ("Kurumsal Kredi Kartları (TL)",       "TL",  "kkart_kurumsal", TP,     1, False),
    ("YP Krediler (USD)",                  "USD", "kredi_toplam",   YP,     1, False),
    ("Bankalardan Alacaklar — Toplam (TL)","TL",  "bank_alacak",    TOPLAM, 0, True),
    ("TL",                                 "TL",  "bank_alacak",    TP,     1, False),
    ("YP (USD)",                           "USD", "bank_alacak",    YP,     1, False),
    ("Yurt dışı Bankalar (USD)",           "USD", "bank_alacak_yd", YP,     2, False),
]

TABLO2 = [
    ("Toplam Mevduat (TL Cinsi)",                    "TL",  "mevduat",      TOPLAM, 0, True),
    ("TL Mevduat",                                   "TL",  "mevduat",      TP,     1, False),
    ("Gerçek Kişiler",                               "TL",  "mevduat_gk",   TP,     2, False),
    ("Ticari Kuruluşlar",                            "TL",  "mevduat_tk",   TP,     2, False),
    ("Kur Korumalı Mevduat (KKM)",                   "TL",  "kkm",          TP,     2, False),
    ("YP Mevduat (USD)",                             "USD", "mevduat",      YP,     1, False),
    ("Gerçek Kişiler (USD)",                         "USD", "mevduat_gk",   YP,     2, False),
    ("Ticari Kuruluşlar (USD)",                      "USD", "mevduat_tk",   YP,     2, False),
    ("Bankalara Borçlar — Toplam (TL)",              "TL",  "bank_borc",    TOPLAM, 0, True),
    ("TL",                                           "TL",  "bank_borc",    TP,     1, False),
    ("Yurtdışı Bankalar (TL)",                       "TL",  "bank_borc_yd", TP,     2, False),
    ("YP (USD)",                                     "USD", "bank_borc",    YP,     1, False),
    ("Yurtdışı Bankalar (USD)",                      "USD", "bank_borc_yd", YP,     2, False),
    ("Repo İşl. Sağlanan Fonlar — Toplam (TL)",      "TL",  "repo",         TOPLAM, 0, True),
    ("TL",                                           "TL",  "repo",         TP,     1, False),
    ("YP (USD)",                                     "USD", "repo",         YP,     1, False),
    ("İhraç Edilen Menkul Kıymetler — Toplam (TL)",  "TL",  "ihrac",        TOPLAM, 0, True),
    ("TL",                                           "TL",  "ihrac",        TP,     1, False),
    ("YP (USD)",                                     "USD", "ihrac",        YP,     1, False),
]


def _parse_blocks(fp):
    """Dosyayı grup bloklarına ayırır: {'sektor': df, 'kamu': df, ...}"""
    raw = pd.read_excel(fp, header=None)
    beklenen = 1 + 3 * len(ITEMS)
    basliklar = " ".join(str(x) for x in raw.iloc[0].tolist())
    if basliklar.count("Devlet Tahvilleri") == 1 and raw.shape[1] in (beklenen - 6, beklenen - 9):
        # 18.12.2026 öncesi düzen: devlet tahvilinin yalnız ilk portföyü çekilmiş. Öbür iki kalem boş (NaN) kolonla
        # tamamlanır; hesapla() toplam satırını kurmaz (eksik toplam yayımlanmaz), tahvil_tam() da yayını durdurur.
        sol, sag = raw.iloc[:, :_col("devlet_tahvil_dkg", TP)], raw.iloc[:, _col("devlet_tahvil_dkg", TP):]
        bos = pd.DataFrame(float("nan"), index=raw.index, columns=range(6), dtype="object")
        raw = pd.concat([sol, bos, sag], axis=1, ignore_index=True)
    if raw.shape[1] == beklenen - 3 and "Kur Korumalı" not in basliklar:
        # 25.09.2026: BDDK, bakiyesi sıfırlanan KKM satırını haftalık tablodan kaldırdı.
        # Kalem ITEMS'ın sonunda — üç boş (NaN) kolonla tamamlanır; hesapla() boş kalemi atlar.
        for k in range(3):
            raw[beklenen - 3 + k] = float("nan")
    if raw.shape[1] != beklenen:
        raise ValueError(
            f"{Path(fp).name}: {raw.shape[1]} kolon var, {beklenen} bekleniyordu — "
            "scraper kalem listesi ile ITEMS uyumsuz (dosyayı yeniden çekin).")
    # Başlık denetimi: her kalemin kolonunda gerçekten o kalem mi var? (KKM tablodan kalktıysa başlığı boştur.)
    bas = ["" if pd.isna(x) else " ".join(str(x).split()) for x in raw.iloc[0].tolist()]
    yanlis = [f"{it} kolonunda '{bas[_col(it, TP)][:50] or 'boş başlık'}'" for it in ITEMS
              if BASLIK[it] not in bas[_col(it, TP)] and not (it in ("kkm", "devlet_tahvil_dkg", "devlet_tahvil_itfa") and not bas[_col(it, TP)])]
    if yanlis:
        raise ValueError(
            f"{Path(fp).name}: başlık satırı beklenen kalemlerle tutmuyor ({'; '.join(yanlis[:3])}"
            f"{' …' if len(yanlis) > 3 else ''}) — çekimde yanlış kalem seçilmiş olabilir (dosyayı yeniden çekin).")
    raw = raw.iloc[1:].reset_index(drop=True)  # üst başlık satırı

    # Ayraç satırlarını bul
    sep_idx = []
    for i, v in raw[0].items():
        if isinstance(v, str) and v.strip() in GRUP_AYRAC:
            sep_idx.append((i, GRUP_AYRAC[v.strip()]))

    bounds = [(0, "sektor")] + [(i + 1, g) for i, g in sep_idx]
    ends = [i for i, _ in sep_idx] + [len(raw)]

    out = {}
    for (start, name), end in zip(bounds, ends):
        b = raw.iloc[start:end].copy()
        b[0] = pd.to_datetime(b[0], format="%d.%m.%Y", errors="coerce")
        b = b.dropna(subset=[0]).sort_values(0).reset_index(drop=True)
        for c in b.columns[1:]:
            b[c] = pd.to_numeric(b[c], errors="coerce")
        out[name] = b
    return out


def load_latest(data_dir):
    """En güncel TL ve USD dosyalarını blok yapısıyla yükler.
    Dönüş: (tl_blocks, usd_blocks, dosya_adı) veya (None, None, None)."""
    d = Path(data_dir)
    tl = sorted(d.glob("bddk_krediler_TL_*.xls*"), key=lambda x: x.stat().st_mtime)
    usd = sorted(d.glob("bddk_krediler_USD_*.xls*"), key=lambda x: x.stat().st_mtime)
    if not tl or not usd:
        return None, None, None
    return _parse_blocks(tl[-1]), _parse_blocks(usd[-1]), tl[-1].name


def tahvil_tam(tl_blocks, usd_blocks):
    """Devlet tahvilinin üç portföy kalemi de dosyada mı ve toplamları akla yatkın mı? Değilse ValueError.
    Yayın adımı çağırır: eski düzende (tek kalemle) çekilmiş dosya "Devlet Tahvilleri" satırı olmadan yayımlanmasın."""
    for ad, B in (("TL", tl_blocks), ("USD", usd_blocks)):
        for g in ["sektor"] + GRUP_SIRA:
            b = B[g]
            for it in DT_UC:
                if b[_col(it, TOPLAM)].iloc[-2:].isna().any():
                    raise ValueError(f"BDDK haftalık {ad}/{GRUP_AD[g]}: devlet tahvili üç portföy kaleminden '{it}' dosyada yok — "
                                     "dosya eski düzenle çekilmiş (bddk haftalik/cek.py ile yeniden çekin)")
            top = sum(b[_col(it, TOPLAM)].iloc[-2:].to_numpy(dtype=float) for it in DT_UC)
            menkul = b[_col("menkul_toplam", TOPLAM)].iloc[-2:].to_numpy(dtype=float)
            if (top > menkul * 1.001).any() or (top < 0).any() or (g == "sektor" and (top <= 0).any()):
                raise ValueError(f"BDDK haftalık {ad}/{GRUP_AD[g]}: devlet tahvilleri toplamı ({top[-1]:,.0f}) toplam menkul "
                                 f"değerlerle ({menkul[-1]:,.0f}) tutarsız — kalemler kaymış olabilir")


def dogrula(tl_blocks, usd_blocks, bugun=None):
    """Haftalık TL ve USD dosya çifti yayımlanabilir durumda mı? Değilse ValueError (nedenler tek iletide).
    Tutuyorsa kısa bir özet döner: {"son", "onceki", "hafta", "kur"}.

    Neden var (05.12.2026): dosyaları Selenium ile çeken betik bir grubu seçemezse, sayfa değişip yanlış grubu ya da para
    birimini seçerse yine bir Excel üretir; hesapla() eksik grubu "—" ile, eksik haftayı "en yakın tarih" ile sessizce
    geçiştirir ve tablo yanlış ama düzgün görünür. Kurallar 08.2026'dan beri çekilen bütün dosya çiftlerinde tutar:
      1. Sektör + dört grup bloğunun hepsi iki dosyada da var; her bloğun hafta listesi birebir aynı.
      2. Haftalar yinelemesiz ve ardışık (3–11 gün arayla: tatil haftaları Salı/Perşembe'ye kayabiliyor), son hafta
         gelecekte değil, bir yıl önceki hafta dosyada (yıllık değişim "en yakın tarihe" göre hesaplanır).
      3. Her kolon ya baştan sona boş (BDDK o kalemi/kırılımı yayımlamıyor) ya da son iki haftada dolu.
      4. TP + YP = TOPLAM (her blok, her kalem, son iki hafta).
      5. Mevduatta dört grubun toplamı = sektör (kalkınma ve yatırım bankaları mevduat toplamaz); kredide dört grubun
         toplamı sektörü aşamaz. Bir grup bloğu yanlış gruptan ya da sektörün kendisinden geldiyse burada yakalanır.
      6. TL dosyası ÷ USD dosyası = o haftanın kuru: büyük kalemlerin hepsinde aynı oran çıkmalı ve 1'den belirgin
         büyük olmalı (USD seçimi tutmadıysa iki dosya aynı para biriminde gelir, oran 1 olur).
    """
    import datetime as _dt
    bugun = bugun or _dt.date.today()
    hepsi = ["sektor"] + GRUP_SIRA
    ciftler = (("TL", tl_blocks), ("USD", usd_blocks))
    for ad, B in ciftler:
        eksik = [GRUP_AD[g] for g in hepsi if not B or g not in B or len(B[g]) == 0]
        if eksik:
            raise ValueError(f"BDDK haftalık {ad} dosyasında {', '.join(eksik)} bloğu yok — çekimde grup seçilememiş olabilir "
                             "(dosyayı yeniden çekin)")
    t = tl_blocks["sektor"][0].reset_index(drop=True)
    if len(t) < 2:
        raise ValueError(f"BDDK haftalık TL dosyasında yalnız {len(t)} hafta var — haftalık değişim hesaplanamaz")
    sorun = []
    if not t.is_unique:
        sorun.append("aynı hafta iki kez geçiyor (tanınmayan bir grup bloğu sektör tablosuna karışmış olabilir)")
    adim = t.diff().dropna().dt.days
    if adim.min() < 3 or adim.max() > 11:
        sorun.append(f"haftalar ardışık değil (iki tarih arası {int(adim.min())}–{int(adim.max())} gün)")
    if t.iloc[-1].date() > bugun:
        sorun.append(f"son hafta gelecekte ({t.iloc[-1].strftime('%d.%m.%Y')})")
    uzak = int((t - (t.iloc[-1] - pd.Timedelta(days=365))).abs().min().days)
    if uzak > 10:
        sorun.append(f"bir yıl önceki hafta dosyada yok (en yakın hafta {uzak} gün uzakta) — yıllık değişim hesaplanamaz")
    tarihler = list(t)
    for ad, B in ciftler:
        for g in hepsi:
            b = B[g][0]
            if list(b) != tarihler:
                sorun.append(f"{ad}/{GRUP_AD[g]} haftaları TL sektör tablosuyla aynı değil ({len(b)} hafta, son "
                             f"{b.iloc[-1].strftime('%d.%m.%Y')}; beklenen {len(t)} hafta, son {t.iloc[-1].strftime('%d.%m.%Y')})")
    if sorun:
        raise ValueError("BDDK haftalık dosyaları yayımlanamaz — " + "; ".join(sorun[:4]))

    def son2(B, g, item, part):
        return B[g][_col(item, part)].iloc[-2:].to_numpy(dtype=float)

    for ad, B in ciftler:
        for g in hepsi:
            for it in ITEMS:
                kol = [B[g][_col(it, p)] for p in (TP, YP, TOPLAM)]
                if all(k.isna().all() for k in kol):
                    continue                                    # kalem bu blokta hiç yok (ör. KKM)
                yarim = [pa for pa, k in zip(("TP", "YP", "TOPLAM"), kol) if not k.isna().all() and k.iloc[-2:].isna().any()]
                if yarim:
                    sorun.append(f"{ad}/{GRUP_AD[g]}/{it} son iki haftada boş ({', '.join(yarim)})")
                    continue
                tp, yp, top = (k.iloc[-2:].fillna(0).to_numpy(dtype=float) for k in kol)
                fark = abs(tp + yp - top)
                if kol[2].isna().all() or (fark > 1e-3 * abs(top) + 0.5).any():
                    sorun.append(f"{ad}/{GRUP_AD[g]}/{it}: TP + YP = TOPLAM tutmuyor ({tp[-1]:,.0f} + {yp[-1]:,.0f} ≠ {top[-1]:,.0f})")
    if sorun:
        raise ValueError("BDDK haftalık dosyaları yayımlanamaz — " + "; ".join(sorun[:4])
                         + (f" (+{len(sorun) - 4} sorun daha)" if len(sorun) > 4 else ""))

    for ad, B in ciftler:
        sek_m, sek_k = son2(B, "sektor", "mevduat", TOPLAM), son2(B, "sektor", "kredi_toplam", TOPLAM)
        grp_m = sum(son2(B, g, "mevduat", TOPLAM) for g in GRUP_SIRA)
        grp_k = sum(son2(B, g, "kredi_toplam", TOPLAM) for g in GRUP_SIRA)
        if (sek_m <= 0).any() or (abs(grp_m / sek_m - 1) > 0.002).any():
            sorun.append(f"{ad}: mevduatta dört grubun toplamı sektörle tutmuyor ({grp_m[-1]:,.0f} ↔ {sek_m[-1]:,.0f}) — "
                         "bir grup bloğu yanlış gruptan gelmiş olabilir")
        if (sek_k <= 0).any() or (grp_k > sek_k * 1.002).any():
            sorun.append(f"{ad}: kredide dört grubun toplamı sektörü aşıyor ({grp_k[-1]:,.0f} > {sek_k[-1]:,.0f})")
    kurlar = []
    for it in ("kredi_toplam", "mevduat", "menkul_toplam"):
        for p in (TP, YP, TOPLAM):
            a, b = son2(tl_blocks, "sektor", it, p), son2(usd_blocks, "sektor", it, p)
            if (b > 0).all() and (a > 0).all():
                kurlar.append(a / b)
    if len(kurlar) < 6:
        sorun.append("TL ve USD dosyaları karşılaştırılamadı (büyük kalemlerde sıfır ya da eksi değer)")
    else:
        for i, etiket in ((1, "son hafta"), (0, "önceki hafta")):
            k = [float(x[i]) for x in kurlar]
            if min(k) < 1.5:
                sorun.append(f"USD dosyası TL dosyasıyla aynı para biriminde görünüyor ({etiket}: oran {min(k):.2f}) — "
                             "çekimde USD seçimi tutmamış olabilir")
                break
            if max(k) / min(k) - 1 > 0.01:
                sorun.append(f"TL ÷ USD oranı kalemler arasında tutmuyor ({etiket}: {min(k):.2f}–{max(k):.2f}) — "
                             "dosyalardan biri başka bir haftaya ya da kaleme ait olabilir")
                break
    if sorun:
        raise ValueError("BDDK haftalık dosyaları yayımlanamaz — " + "; ".join(sorun[:4]))
    orta = sorted(float(x[1]) for x in kurlar)[len(kurlar) // 2]
    return {"son": t.iloc[-1], "onceki": t.iloc[-2], "hafta": len(t), "kur": orta}


def _pct(last, base):
    if last is None or base is None or pd.isna(last) or pd.isna(base) or base == 0:
        return None
    return float((last / base - 1) * 100)


def hesapla(tl_blocks, usd_blocks):
    """Dönüş: (tablo1, tablo2, son_tarih, onceki_tarih).
    Satır: {label, indent, bold, usd, toplam, hafta, ytd, yillik,
            kamu, yerli, yabanci, katilim}  (grup kolonları: haftalık %)."""

    def rows_for(spec):
        rows = []
        for label, src, item, part, indent, bold in spec:
            blocks = tl_blocks if src == "TL" else usd_blocks
            sek = blocks["sektor"]
            # kalem bir demetse (ör. DT_UC) kolonlar toplanır; biri boşsa toplam da boştur (eksik toplam yazılmaz)
            kol = lambda b: (b[_col(item, part)] if isinstance(item, str)
                             else sum(b[_col(i, part)] for i in item))
            s, t = kol(sek), sek[0]
            if s.isna().all():
                continue  # kalem kaynak tabloda artık yok (ör. KKM, 25.09.2026'dan itibaren)
            last = s.iloc[-1]
            prev = s.iloc[-2] if len(s) >= 2 else None
            cy = t.iloc[-1].year
            onceki_yil = t[t.dt.year < cy]
            ytd_base = s.loc[onceki_yil.index[-1]] if len(onceki_yil) else None
            hedef = t.iloc[-1] - pd.Timedelta(days=365)
            yil_base = s.loc[(t - hedef).abs().idxmin()]

            row = {"label": label, "indent": indent, "bold": bold, "usd": src == "USD",
                   "toplam": None if pd.isna(last) else float(last),
                   "hafta": _pct(last, prev), "ytd": _pct(last, ytd_base),
                   "yillik": _pct(last, yil_base)}

            # Grup kırılımı: haftalık % değişim
            for g in GRUP_SIRA:
                gv = None
                gb = blocks.get(g)
                if gb is not None and len(gb) >= 2:
                    gs = kol(gb)
                    gv = _pct(gs.iloc[-1], gs.iloc[-2])
                row[g] = gv
            rows.append(row)
        return rows

    sek_t = tl_blocks["sektor"][0]
    son = sek_t.iloc[-1]
    onceki = sek_t.iloc[-2] if len(sek_t) >= 2 else None
    return rows_for(TABLO1), rows_for(TABLO2), son, onceki


def renk(v, olcek):
    """Isı haritası rengi: kırmızı (negatif) → sarı (0) → yeşil (pozitif).
    olcek = tam doygunluğa ulaşılan mutlak %. Dönüş: (r, g, b) veya None."""
    if v is None:
        return None
    x = max(-1.0, min(1.0, v / olcek))
    KIRMIZI, SARI, YESIL = (224, 92, 87), (238, 210, 100), (80, 178, 110)
    if x < 0:
        a, b, t = KIRMIZI, SARI, x + 1
    else:
        a, b, t = SARI, YESIL, x
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


# Kolon -> renk ölçeği (± % doygunluk)
OLCEK = {"hafta": 3.0, "ytd": 25.0, "yillik": 50.0,
         "kamu": 3.0, "yerli": 3.0, "yabanci": 3.0, "katilim": 3.0}
