"""
Site veri dışa aktarımı — mevcut modül verilerinden site/data/*.json üretir.
==========================================================================
Statik web sitesi (site/) bu JSON'ları okur; sunucu hesabı gerekmez.
Her veri güncellemesinden sonra çalıştırılır:  python3 site_export.py

Kaynaklar (hepsi mevcut modül çıktıları — yeniden veri ÇEKMEZ):
  enflasyon/enflasyon.xlsx            tcmb haftalık stok/output/*
  butce/butce.xlsx                    yabanci para hareketi/dth.xlsx
  hazine nakit/nakit.xlsx             net rezerv/net_rezerv.xlsx
  kredi mevduat/kredi_mevduat.xlsx    cari acik/cari_acik_son.xlsx
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
from decimal import Decimal, ROUND_HALF_UP
import pandas as pd

BASE = Path(__file__).parent
DATA = BASE / "site" / "data"
DATA.mkdir(parents=True, exist_ok=True)

AY = {1: "Ocak", 2: "Şubat", 3: "Mart", 4: "Nisan", 5: "Mayıs", 6: "Haziran",
      7: "Temmuz", 8: "Ağustos", 9: "Eylül", 10: "Ekim", 11: "Kasım", 12: "Aralık"}


def ht(v, d=1, sign=False):
    """Türkçe sayı biçimi (1.234,5). Yuvarlama sayfadaki JS biçimlendirmesiyle (trNum → toLocaleString) aynıdır: ondalık gösterim
    üzerinde yarım yukarı. f-string ikili gösterimi yuvarladığından 39,15 → "39,1" çıkıyor, aynı sayfadaki kart "39,2" gösteriyordu
    (Cari Denge, 13.11.2026)."""
    if v is None or pd.isna(v):
        return "—"
    fmt = f"{{:+,.{d}f}}" if sign else f"{{:,.{d}f}}"
    x = float(v)
    try:
        x = Decimal(repr(x)).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP)
    except Exception:   # sonsuz vb.: eski davranış
        pass
    return fmt.format(x).replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def damga(saniye=None):
    """'Güncellendi' damgası — her ortamda Türkiye saatiyle (bulut UTC çalışır; eskiden sayfalarda saat 3 saat geri görünürdü)."""
    from zoneinfo import ZoneInfo
    tr = ZoneInfo("Europe/Istanbul")
    t = datetime.now(tr) if saniye is None else datetime.fromtimestamp(saniye, tr)
    return t.strftime("%d.%m.%Y %H:%M")


def mtime(path):
    p = Path(path)
    if not p.exists():
        return None
    return damga(p.stat().st_mtime)


def dump(name, obj):
    # allow_nan=False: içinde NaN/sonsuz olan paket YAZILMAZ (ValueError). Böyle bir dosyayı tarayıcı hiç açamaz, sayfa boş
    # kalırdı; hata verince önceki paket yayında kalır ve main() bunu kosu.json'a işler. Metin önce üretilir, sonra yazılır.
    metin = json.dumps(obj, ensure_ascii=False, allow_nan=False)
    (DATA / name).write_text(metin, encoding="utf-8")
    print(f"  ✓ {name}")


def col(df, c, r=None):
    """Kolonu JSON'a uygun listeye çevirir (NaN -> None)."""
    s = df[c]
    if r is not None:
        s = s.round(r)
    return [None if pd.isna(x) else (float(x) if not isinstance(x, str) else x) for x in s]


# ──────────────────────────────────────────────────────────────
# Modül veri paketleri
# ──────────────────────────────────────────────────────────────

def build_tcmb_stok():
    out_dir = BASE / "tcmb haftalık stok" / "output"

    def _last_csv(name):
        fp = out_dir / f"raw_{name}.csv"
        if not fp.exists():
            return None, None
        d = pd.read_csv(fp)
        return (float(d.iloc[-1]["value"]), d.iloc[-1]["date"]) if len(d) else (None, None)

    hs, dt1 = _last_csv("Hisse_Stok")
    ds, dt2 = _last_csv("DIBS_Stok")
    hd, dt3 = _last_csv("Hisse_Degisim")
    dd, dt4 = _last_csv("DIBS_Degisim")
    # Dört seri de dolu ve aynı haftaya ait olmalı. Eskiden eksik olan sıfır sayılıyordu: toplam yarım çıkar, sayfa
    # "DİBS 0 milyon USD" yazardı; DİBS'in tarihi hiç okunmadığı için iki seri farklı haftalardan da toplanabilirdi.
    if any(v is None or pd.isna(v) for v in (hs, ds, hd, dd)) or len({dt1, dt2, dt3, dt4}) != 1:
        raise RuntimeError(f"yabancı stok serileri eksik ya da farklı haftalara ait (Hisse {dt1}, DİBS {dt2}, "
                           f"Hisse değişim {dt3}, DİBS değişim {dt4}) — sayfa eski hâliyle kalır")

    hx = pd.read_excel(out_dir / "hareket.xlsx", sheet_name="Haftalik")
    hx["tarih"] = pd.to_datetime(hx["tarih"])
    hx = hx.sort_values("tarih").reset_index(drop=True)
    hx["dibs_toplam"] = hx[["dibs_kesin", "dibs_dolayli"]].sum(axis=1, min_count=1)
    hx["toplam_4h"] = hx["toplam"].rolling(4).sum()
    hx["menkul_4h"] = hx["menkul_toplam"].rolling(4).sum()
    L = hx.iloc[-1]

    stok = hs + ds
    yon = "giriş" if L["toplam"] >= 0 else "çıkış"
    ozet = (f"Yurt dışı yerleşiklerin Türkiye menkul kıymet stoku {dt1} itibarıyla toplam "
            f"<b>{ht(stok, 0)} milyon USD</b> (Hisse {ht(hs, 0)}, DİBS {ht(ds, 0)} milyon USD). "
            f"<b>{L['tarih'].strftime('%d.%m.%Y')}</b> haftasında toplam net yabancı hareketi "
            f"<b>{ht(L['toplam'] / 1000, 1, True)} milyar USD {yon}</b>: Hisse {ht(L['hisse'], 0, True)}, "
            f"DİBS {ht(L['dibs_toplam'], 0, True)} (kesin {ht(L['dibs_kesin'], 0, True)}, "
            f"dolaylı {ht(L['dibs_dolayli'], 0, True)}), ÖST {ht(L['ost'], 0, True)}, "
            f"Eurobond {ht(L['eurobond'], 0, True)} milyon USD. "
            f"Son 4 haftada kümülatif <b>{ht(L['toplam_4h'] / 1000, 1, True)} milyar USD</b>.")

    hx52 = hx.tail(156)  # site paketi: son 3 yıl haftalık
    hareket = {
        "tarih": [t.strftime("%Y-%m-%d") for t in hx52["tarih"]],
        **{c: col(hx52, c, 1) for c in ["hisse", "dibs_kesin", "dibs_dolayli", "ost",
                                        "eurobond", "menkul_toplam", "toplam",
                                        "toplam_4h", "menkul_4h"]},
    }

    hy = hx.copy()
    hy["yil"] = hy["tarih"].dt.year
    yc = hy.groupby("yil")[["dibs_kesin", "eurobond", "hisse", "dibs_dolayli", "ost"]].sum().tail(3)
    yillik = {"yil": [str(int(y)) for y in yc.index],
              **{c: [round(float(v) / 1000, 1) for v in yc[c]] for c in yc.columns}}

    dump("tcmb_stok.json", {
        "updated": mtime(out_dir / "hareket.xlsx"),
        "ozet_html": ozet,
        "stok": {"tarih": dt1, "hisse": hs, "dibs": ds, "toplam": stok,
                 "hisse_deg": hd, "dibs_deg": dd, "akim": hd + dd},
        "hafta": {"toplam": float(L["toplam"]), "toplam_4h": float(L["toplam_4h"])},
        "hareket": hareket,
        "yillik": yillik,
    })


def build_dth():
    fp = BASE / "yabanci para hareketi" / "dth.xlsx"
    d = pd.read_excel(fp, sheet_name="Haftalik")
    d["tarih"] = pd.to_datetime(d["tarih"])
    d = d.sort_values("tarih").reset_index(drop=True)
    L = d.iloc[-1]
    s4 = float(d["yerlesik_toplam"].tail(4).sum())
    ytd = float(d[d["tarih"].dt.year == int(L["tarih"].year)]["yerlesik_toplam"].sum())
    yon = "arttı" if L["yerlesik_toplam"] >= 0 else "azaldı"
    yon4 = "artış" if s4 >= 0 else "azalış"
    yon_ytd = "artış (dolarizasyon)" if ytd >= 0 else "azalış (de-dolarizasyon)"
    ozet = (f"<b>{L['tarih'].strftime('%d.%m.%Y')}</b> haftasında yurt içi yerleşiklerin yabancı para "
            f"mevduatı (altın ve parite etkileri düzeltilmiş) "
            f"<b>{ht(abs(L['yerlesik_toplam']) / 1000)} milyar USD {yon}</b>: "
            f"tüzel kişiler <b>{ht(L['tuzel_kisiler'] / 1000, 1, True)}</b>, "
            f"gerçek kişiler <b>{ht(L['gercek_kisiler'] / 1000, 1, True)} milyar USD</b> "
            f"(altın {ht(L['gk_altin'] / 1000, 1, True)}, döviz {ht(L['gk_doviz'] / 1000, 1, True)}). "
            f"Son 4 haftada kümülatif {ht(abs(s4) / 1000)} milyar USD {yon4}; "
            f"yılbaşından beri <b>{ht(abs(ytd) / 1000)} milyar USD {yon_ytd}</b>.")

    for c, k in [("yerlesik_toplam", "k4_toplam"), ("gercek_kisiler", "k4_gercek"), ("tuzel_kisiler", "k4_tuzel")]:
        d[k] = d[c].rolling(4).sum()   # 4 haftalık birikimli değişim (parite etkisinden arındırılmış)
    # son 4 haftalık toplamın bulunduğu yer: 2025'ten bu yana en yüksek mi? (bağlam cümlesi)
    k4 = d["k4_toplam"]; k4_son = float(k4.iloc[-1])
    k4_gecmis = d[d["tarih"] >= pd.Timestamp(L["tarih"].year - 1, 1, 1)]["k4_toplam"].dropna()
    dp = d.tail(156)
    # Stok ve değişimin ayrıştırması (dth_stok_fetch.py; 28.06.2024'ten beri): stoktaki değişim = temel değişim + altın fiyat
    # etkisi + parite etkisi. Dosya yoksa (yalnız eski depo kopyası) bölüm kurulmaz; varsa ama bozuksa paket yazılmaz.
    stok = None
    sp = BASE / "yabanci para hareketi" / "dth_stok.xlsx"
    if sp.exists():
        k = pd.read_excel(sp, sheet_name="Haftalik"); k["tarih"] = pd.to_datetime(k["tarih"]); k = k.sort_values("tarih").reset_index(drop=True)
        if (k["tarih"].diff().dt.days.dropna() != 7).any() or k[["stok", "temel", "altin_fiyat", "parite"]].isna().any().any():
            raise RuntimeError("dth_stok.xlsx kesintili ya da boş hücreli — DTH paketi eski hâliyle kalır")
        if abs((L["tarih"] - k["tarih"].iloc[-1]).days) > 14:
            raise RuntimeError("dth_stok.xlsx haftalık değişim tablosundan iki haftadan fazla geride — DTH paketi eski hâliyle kalır")
        kL = k.iloc[-1]
        yb = k[k["tarih"].dt.year == int(kL["tarih"].year)]
        onceki = k[k["tarih"].dt.year < int(kL["tarih"].year)]
        stok = {"tarih": [t.strftime("%Y-%m-%d") for t in k["tarih"]],
                **{c2: [round(float(v) / 1000, 3) for v in k[c1]] for c1, c2 in [("stok", "stok"), ("temel", "temel"), ("altin_fiyat", "altin"), ("parite", "parite")]},
                "son": {"tarih": kL["tarih"].strftime("%d.%m.%Y"), "stok": round(float(kL["stok"]) / 1000, 1)}}
        if len(onceki) and len(yb):
            stok["son"]["ytd"] = {"stok": round(float(kL["stok"] - onceki.iloc[-1]["stok"]) / 1000, 1),
                                  "temel": round(float(yb["temel"].sum()) / 1000, 1), "altin": round(float(yb["altin_fiyat"].sum()) / 1000, 1),
                                  "parite": round(float(yb["parite"].sum()) / 1000, 1)}
            y = stok["son"]["ytd"]
            ozet += (f" Stok <b>{ht(stok['son']['stok'])} milyar USD</b>; yılbaşından beri {ht(y['stok'], 1, True)} milyar USD — "
                     f"altın fiyat etkisi {ht(y['altin'], 1, True)}, parite etkisi {ht(y['parite'], 1, True)}, temel değişim {ht(y['temel'], 1, True)}.")
    dump("dth.json", {
        "updated": mtime(fp),
        "ozet_html": ozet,
        **({"stok": stok} if stok else {}),
        "hafta": {"toplam": float(L["yerlesik_toplam"]), "gercek": float(L["gercek_kisiler"]),
                  "tuzel": float(L["tuzel_kisiler"]), "ytd": ytd, "k4": k4_son,
                  "k4_sira": int((k4_gecmis > k4_son).sum()) + 1, "k4_adet": int(len(k4_gecmis))},
        "haftalik": {
            "tarih": [t.strftime("%Y-%m-%d") for t in dp["tarih"]],
            "toplam": col(dp, "yerlesik_toplam", 1),
            "gercek": col(dp, "gercek_kisiler", 1),
            "tuzel": col(dp, "tuzel_kisiler", 1),
            "altin": col(dp, "gk_altin", 1),
            "doviz": col(dp, "gk_doviz", 1),
            "k4_toplam": col(dp, "k4_toplam", 1),
            "k4_gercek": col(dp, "k4_gercek", 1),
            "k4_tuzel": col(dp, "k4_tuzel", 1),
        },
    })


def build_enflasyon():
    fp = BASE / "enflasyon" / "enflasyon.xlsx"
    g = pd.read_excel(fp, sheet_name="Genel")
    g["tarih"] = pd.to_datetime(g["tarih"])
    g = g.sort_values("tarih").reset_index(drop=True)
    L, P = g.iloc[-1], g.iloc[-2]
    d_yil = float(L["yillik"] - P["yillik"])
    yon = "geriledi" if d_yil < 0 else "yükseldi"
    trend = "dezenflasyon sürüyor" if d_yil < 0 else "enflasyon yeniden hızlandı"
    avg3 = float(g["aylik"].tail(3).mean())
    ozet = (f"<b>{AY[L['tarih'].month]} {L['tarih'].year}</b> itibarıyla yıllık enflasyon "
            f"<b>%{ht(L['yillik'], 2)}</b>, aylık <b>%{ht(L['aylik'], 2)}</b>; "
            f"yılbaşından beri %{ht(L['ytd'], 2)}. Yıllık oran önceki aya göre "
            f"<b>{ht(abs(d_yil), 2)} puan {yon}</b> — {trend}; "
            f"son 3 ayın ortalama aylık artışı %{ht(avg3, 2)}.")

    # ── Alt kalemler (COICOP ana grupları) — son 24 ay ──
    KISA = {
        "01. Gıda Ve Alkolsüz İçecekler": "Gıda ve Alkolsüz İçecekler",
        "02. Alkollü İçecekler, Tütün Ve Tütün Ürünleri": "Alkollü İçecek ve Tütün",
        "03. Giyim Ve Ayakkabı": "Giyim ve Ayakkabı",
        "04. Konut, Su, Elektrik, Gaz Ve Diğer Yakıtlar": "Konut ve Enerji",
        "05. Mobilya, Mefruşat Ve Evde Kullanılan Ekipmanlar İle Rutin Ev Bakım Ve Onarımı": "Ev Eşyası",
        "06. Sağlık": "Sağlık",
        "07. Ulaştırma": "Ulaştırma",
        "08. Bilgi Ve İletişim": "Bilgi ve İletişim",
        "09. Eğlence, Dinlence, Spor Ve Kültür": "Eğlence ve Kültür",
        "10. Eğitim Hizmetleri": "Eğitim",
        "11. Lokantalar Ve Konaklama Hizmetleri": "Lokanta ve Otel",
        "12. Sigorta Ve Finansal Hizmetler": "Sigorta ve Finans",
        "13. Kişisel Bakım, Sosyal Koruma Ve Çeşitli Mal Ve Hizmetler": "Kişisel Bakım ve Diğer",
    }
    ende = pd.read_excel(fp, sheet_name="AltKalem_Endeks")
    yill = pd.read_excel(fp, sheet_name="AltKalem_Yillik")
    for _df in (ende, yill):
        _df["tarih"] = pd.to_datetime(_df["tarih"])
        _df.sort_values("tarih", inplace=True)
    kalemler = [c for c in ende.columns if c != "tarih"]

    # Aylık %: endeksten; YTD %: önceki yıl Aralık endeksine göre
    ayl = ende.set_index("tarih")[kalemler].pct_change() * 100
    e_idx = ende.set_index("tarih")[kalemler]
    aralik = e_idx[e_idx.index.month == 12]
    ytd_m = pd.DataFrame(index=e_idx.index, columns=kalemler, dtype=float)
    for t in e_idx.index:
        onceki = aralik[aralik.index < t]
        if len(onceki):
            ytd_m.loc[t] = (e_idx.loc[t] / onceki.iloc[-1] - 1) * 100

    son24 = ende["tarih"].tail(24).tolist()
    y_idx = yill.set_index("tarih")[kalemler]

    def matris(kaynak):
        out = []
        for t in son24:
            satir = kaynak.loc[t]
            out.append([None if pd.isna(v) else round(float(v), 2) for v in satir])
        return out

    g_idx = g.set_index("tarih")
    alt = {
        "kalemler": [KISA.get(k, k) for k in kalemler],
        "aylar": [t.strftime("%Y-%m") for t in son24],
        "ay_adlari": [f"{AY[t.month]} {t.year}" for t in son24],
        "yillik": matris(y_idx),
        "aylik": matris(ayl),
        "ytd": matris(ytd_m),
        "genel": {
            "yillik": [round(float(g_idx.loc[t, "yillik"]), 2) for t in son24],
            "aylik": [round(float(g_idx.loc[t, "aylik"]), 2) for t in son24],
            "ytd": [round(float(g_idx.loc[t, "ytd"]), 2) for t in son24],
        },
    }

    gp = g.tail(72)  # son 6 yıl aylık
    dump("enflasyon.json", {
        "updated": mtime(fp),
        "ozet_html": ozet,
        "son": {"donem": f"{AY[L['tarih'].month]} {L['tarih'].year}",
                "yillik": float(L["yillik"]), "aylik": float(L["aylik"]),
                "ytd": float(L["ytd"]), "d_yillik": d_yil},
        "genel": {
            "tarih": [t.strftime("%Y-%m-%d") for t in gp["tarih"]],
            "yillik": col(gp, "yillik", 2),
            "aylik": col(gp, "aylik", 2),
            "ytd": col(gp, "ytd", 2),
        },
        "alt": alt,
    })


def _kumulatif_yillar(df, val_col, n_yil=5):
    """Son n yıl için yılbaşından kümülatif seri (Milyar TL) — yıl karşılaştırma grafiği."""
    cy = int(df["yil"].max())
    out = []
    for y in sorted(df["yil"].unique()):
        y = int(y)
        if y < cy - n_yil + 1:
            continue
        yd = df[df["yil"] == y].sort_values("ay")
        out.append({"yil": str(y),
                    "ay": [int(a) for a in yd["ay"]],
                    "kum": [round(float(v) / 1000, 1) for v in yd[val_col].cumsum()]})
    return out


def build_butce():
    fp = BASE / "butce" / "butce.xlsx"
    b = pd.read_excel(fp, sheet_name="Aylik")
    b["tarih"] = pd.to_datetime(b["tarih"])
    b = b.sort_values("tarih").reset_index(drop=True)
    L = b.iloc[-1]
    cy, cm = int(L["yil"]), int(L["ay"])
    ytd = float(b[(b.yil == cy) & (b.ay <= cm)]["denge"].sum())
    ytd_prev = float(b[(b.yil == cy - 1) & (b.ay <= cm)]["denge"].sum())
    yon = "açık" if L["denge"] < 0 else "fazla"
    ozet = (f"<b>{AY[cm]} {cy}</b> ayında merkezi yönetim bütçesi "
            f"<b>{ht(abs(L['denge']) / 1000)} milyar TL {yon}</b> verdi "
            f"(gelir {ht(L['gelir'] / 1000)}, gider {ht(L['gider'] / 1000)} milyar TL). "
            f"Faiz dışı denge <b>{ht(L['faiz_disi_denge'] / 1000)} milyar TL</b>, "
            f"faiz gideri {ht(L['faiz_gideri'] / 1000)} milyar TL. "
            f"Yılbaşından beri kümülatif bütçe açığı <b>{ht(abs(ytd) / 1000)} milyar TL</b> — "
            f"geçen yıl aynı dönemde {ht(abs(ytd_prev) / 1000)} milyar TL idi.")
    dump("butce.json", {
        "updated": mtime(fp),
        "ozet_html": ozet,
        "son": {"donem": f"{AY[cm]} {cy}", "denge": float(L["denge"]), "gelir": float(L["gelir"]),
                "gider": float(L["gider"]), "faiz_disi": float(L["faiz_disi_denge"]),
                "faiz": float(L["faiz_gideri"]), "ytd": ytd, "ytd_prev": ytd_prev},
        "aylik": {
            "tarih": [t.strftime("%Y-%m-%d") for t in b["tarih"]],
            "denge": col(b, "denge", 0), "gelir": col(b, "gelir", 0), "gider": col(b, "gider", 0),
            "dolaysiz": col(b, "dolaysiz_vergi", 0), "dolayli": col(b, "dolayli_vergi", 0),
            "faiz": col(b, "faiz_gideri", 0),                 # merdiven tablosu: gelir − faiz hariç gider − faiz = denge
        },
        "kumulatif": _kumulatif_yillar(b, "denge"),
    })


def build_nakit():
    fp = BASE / "hazine nakit" / "nakit.xlsx"
    n = pd.read_excel(fp, sheet_name="Aylik")
    n["tarih"] = pd.to_datetime(n["tarih"])
    n = n.sort_values("tarih").reset_index(drop=True)
    L = n.iloc[-1]
    cy, cm = int(L["yil"]), int(L["ay"])
    ytd = float(n[(n.yil == cy) & (n.ay <= cm)]["nakit_denge"].sum())
    ytd_prev = float(n[(n.yil == cy - 1) & (n.ay <= cm)]["nakit_denge"].sum())
    yon = "açık" if L["nakit_denge"] < 0 else "fazla"
    yon_ytd = "açığı" if ytd < 0 else "fazlası"
    yon_prev = "açık" if ytd_prev < 0 else "fazla"
    ozet = (f"<b>{AY[cm]} {cy}</b> ayında Hazine nakit dengesi "
            f"<b>{ht(abs(L['nakit_denge']) / 1000)} milyar TL {yon}</b> verdi "
            f"(gelir {ht(L['gelir'] / 1000)}, gider {ht(L['gider'] / 1000)} milyar TL). "
            f"Faiz dışı denge <b>{ht(L['faiz_disi_denge'] / 1000)} milyar TL</b>, "
            f"faiz ödemesi {ht(L['faiz_odemesi'] / 1000)} milyar TL. "
            f"Yılbaşından beri kümülatif nakit {yon_ytd} <b>{ht(abs(ytd) / 1000)} milyar TL</b> — "
            f"geçen yıl aynı dönemde {ht(abs(ytd_prev) / 1000)} milyar TL {yon_prev} idi.")
    # 12 aylık nakit dengesi ve faiz dışı denge ÷ GSYH. GSYH: cari fiyatlarla, o ay sonuna kadar biten son 4 çeyreğin
    # toplamı (cari_bilesen.xlsx Ceyrek sayfası, Milyar TL — Cari Denge sayfasındaki oranla aynı kural).
    gsyh = None
    gfp = BASE / "cari acik" / "cari_bilesen.xlsx"
    try:
        q = pd.read_excel(gfp, sheet_name="Ceyrek"); q["tarih"] = pd.to_datetime(q["tarih"]); q = q.sort_values("tarih")
        q["gsyh_4c_tl"] = q["gsyh_tl"].rolling(4).sum() * 1000                      # Milyon TL
        m = n[["tarih", "nakit_denge", "faiz_disi_denge"]].copy()
        if list(m["tarih"]) != list(pd.date_range(m["tarih"].min(), m["tarih"].max(), freq="MS")):
            raise ValueError("aylık nakit dizisi kesintili")
        m["d12"] = m["nakit_denge"].rolling(12).sum(); m["f12"] = m["faiz_disi_denge"].rolling(12).sum()
        m["ay_sonu"] = m["tarih"] + pd.offsets.MonthEnd(0)
        m = pd.merge_asof(m, q.dropna(subset=["gsyh_4c_tl"])[["tarih", "gsyh_4c_tl"]].rename(columns={"tarih": "gsyh_tarih"}),
                          left_on="ay_sonu", right_on="gsyh_tarih", direction="backward")
        m["d_oran"] = m["d12"] / m["gsyh_4c_tl"] * 100; m["f_oran"] = m["f12"] / m["gsyh_4c_tl"] * 100
        m = m.dropna(subset=["d_oran", "f_oran"])
        mL = m.iloc[-1]
        if mL["tarih"] != L["tarih"] or (mL["ay_sonu"] - mL["gsyh_tarih"]).days > 190:
            raise ValueError(f"son ay için GSYH yok ya da eski ({mL['gsyh_tarih']:%d.%m.%Y})")
        gsyh = {"tarih": [t.strftime("%Y-%m-%d") for t in m["tarih"]], "denge": col(m, "d_oran", 2), "faiz_disi": col(m, "f_oran", 2),
                "son": {"denge": round(float(mL["d_oran"]), 2), "faiz_disi": round(float(mL["f_oran"]), 2),
                        "denge_12": round(float(mL["d12"]) / 1000, 1), "faiz_disi_12": round(float(mL["f12"]) / 1000, 1),
                        "gsyh_donem": f"{mL['gsyh_tarih'].year} Ç{(mL['gsyh_tarih'].month - 1) // 3 + 1}"}}
        ozet += (f" Son 12 ayın nakit dengesi GSYH'nin <b>%{ht(mL['d_oran'])}</b>'i, faiz dışı denge %{ht(mL['f_oran'])}'i.")
    except Exception as e:
        raise RuntimeError(f"nakit dengesi / GSYH oranı hesaplanamadı ({type(e).__name__}: {e}) — nakit paketi eski hâliyle kalır") from e
    dump("nakit.json", {
        "updated": mtime(fp),
        "ozet_html": ozet,
        "son": {"donem": f"{AY[cm]} {cy}", "denge": float(L["nakit_denge"]), "gelir": float(L["gelir"]),
                "gider": float(L["gider"]), "faiz_disi": float(L["faiz_disi_denge"]),
                "faiz": float(L["faiz_odemesi"]), "ytd": ytd, "ytd_prev": ytd_prev},
        "aylik": {
            "tarih": [t.strftime("%Y-%m-%d") for t in n["tarih"]],
            "denge": col(n, "nakit_denge", 0), "gelir": col(n, "gelir", 0), "gider": col(n, "gider", 0),
            "ic_borc": col(n, "ic_borclanma_net", 0), "dis_borc": col(n, "dis_borclanma_net", 0),
            "faiz": col(n, "faiz_odemesi", 0), "ozel": col(n, "ozellestirme", 0),      # merdiven tablosu
        },
        "kumulatif": _kumulatif_yillar(n, "nakit_denge"),
        "gsyh": gsyh,
    })


def _dolar_arindir(b, h, eurusd, altin, on=""):
    """BDDK YP mevduatındaki (milyon USD) gözlemden gözleme değişimi euro paritesi ve altın fiyat etkisinden arındırır — TAHMİN.
    b: BDDK günleri (index tarih; '<on>yp_usd'); h: TCMB haftalık bileşim (index Cuma; '<gk_|tk_>eur', '…km' ya da toplam için ikisinin
    toplamı). Bileşim gerçek zamanlı bilinen haftadan alınır: gözlem başlangıcından en az 7 gün önceki Cuma (TCMB verisi bir hafta
    gecikmeyle açıklanır); o haftadan gözlem başlangıcına kadarki fiyat hareketi stoka yansıtılır. Etki = euro stoku × parite değişimi
    + altın stoku × altın fiyatı değişimi. Dönüş: (tarih index'li) DataFrame: ham, etki, arin — ilk gözlem hariç."""
    if on:
        eur, km = h[on + "eur"], h[on + "km"]
    else:
        eur, km = h["gk_eur"] + h["tk_eur"], h["gk_km"] + h["tk_km"]
    yp = b[on + "yp_usd"]
    px_e, px_a = eurusd.reindex(yp.index, method="ffill"), altin.reindex(yp.index, method="ffill")
    rows = []
    for i in range(1, len(yp)):
        t0, t1 = yp.index[i - 1], yp.index[i]
        hk = h.index[h.index <= t0 - pd.Timedelta(days=7)]
        if not len(hk) or pd.isna(px_e.iloc[i - 1]) or pd.isna(px_a.iloc[i - 1]):
            continue
        tc = hk[-1]
        e_c, a_c = eurusd[:tc].iloc[-1], altin[:tc].iloc[-1]
        e_stok = eur[tc] * px_e.iloc[i - 1] / e_c            # bileşim tarihinden t0'a fiyatla taşınmış stok
        a_stok = km[tc] * px_a.iloc[i - 1] / a_c
        etki = e_stok * (px_e.iloc[i] / px_e.iloc[i - 1] - 1) + a_stok * (px_a.iloc[i] / px_a.iloc[i - 1] - 1)
        ham = yp.iloc[i] - yp.iloc[i - 1]
        rows.append((t1, ham, etki, ham - etki, (t1 - t0).days))
    return pd.DataFrame(rows, columns=["tarih", "ham", "etki", "arin", "gun"]).set_index("tarih")


def build_dolarizasyon():
    """site/data/dolarizasyon.json — Dolarizasyon sayfası (dolarizasyon.html; kullanıcı isteği, 23.12.2026).
    1) Mevduat dolarizasyonu: BDDK günlük + haftalık bülten (dolarizasyon/bddk_mevduat.json) — YP ÷ toplam mevduat, gerçek / tüzel.
    2) Fiyat etkisinden arındırılmış YP mevduat değişimi TAHMİNİ (_dolar_arindir) — resmî haftalık TCMB rakamıyla yan yana.
    3) Fonların döviz ve altın payı: TEFAS portföy dağılımı (dolarizasyon/fon_dagilim.json) — ana gösterge yatırım fonları.
    4) Birleşik oran: (YP mevduat + yatırım fonlarının döviz ve altın varlığı) ÷ (toplam mevduat + yatırım fonları).
    Fon dosyası yoksa ya da bayatsa fon ve birleşik bölümler üretilmez (sayfada gizlenir); mevduat verisi bayatsa paket yazılmaz."""
    D = BASE / "dolarizasyon"
    fm, fb = D / "bddk_mevduat.json", D / "tcmb_bilesim.xlsx"
    if not fm.exists() or not fb.exists():          # yalnız eski bir depo kopyasında
        print("  ~ dolarizasyon verisi yok — dolarizasyon paketi kurulmadı")
        return
    G = json.loads(fm.read_text(encoding="utf-8"))["gunler"]
    b = pd.DataFrame.from_dict(G, orient="index"); b.index = pd.to_datetime(b.index); b = b.sort_index()
    for on in ("", "gk_", "tk_"):
        b[on + "pay"] = 100 * b[on + "yp"] / (b[on + "yp"] + b[on + "tp"])
    L, son = b.iloc[-1], b.index[-1]
    bugun = pd.Timestamp.today().normalize()
    if (bugun - son).days > 14:
        raise RuntimeError(f"BDDK mevduat verisi bayat ({son:%d.%m.%Y}) — dolarizasyon paketi eski hâliyle kalır")
    h = pd.read_excel(fb, sheet_name="Haftalik"); h["tarih"] = pd.to_datetime(h["tarih"]); h = h.set_index("tarih").sort_index()
    k = pd.read_excel(fb, sheet_name="Kur"); k["tarih"] = pd.to_datetime(k["tarih"]); k = k.set_index("tarih").sort_index()
    ga = pd.read_excel(BASE / "net rezerv" / "altin_fiyat.xlsx", sheet_name="Gunluk"); ga["tarih"] = pd.to_datetime(ga["tarih"])
    altin = ga.set_index("tarih")["fiyat"].sort_index()
    if (son - k.index.max()).days > 5 or (son - altin.index.max()).days > 12:
        raise RuntimeError("kur ya da altın fiyatı mevduat verisinden geride — dolarizasyon paketi eski hâliyle kalır")

    b2 = b[b.index >= h.index.min() + pd.Timedelta(days=7)]
    A = {on: _dolar_arindir(b2, h, k["eurusd"], altin, on) for on in ("", "gk_", "tk_")}
    a = A[""]
    if len(a) < 50 or a.isna().any().any():
        raise RuntimeError("arındırılmış değişim hesaplanamadı — dolarizasyon paketi eski hâliyle kalır")
    # Haftalık (Cuma'dan Cuma'ya) toplamlar + resmî TCMB rakamı
    hafta_sonu = lambda idx: idx + pd.to_timedelta((4 - idx.weekday) % 7, unit="D")
    w = pd.DataFrame({on or "t": A[on]["arin"].groupby(hafta_sonu(A[on].index)).sum() for on in A})
    w["ham"] = a["ham"].groupby(hafta_sonu(a.index)).sum()
    w["son_gozlem"] = pd.Series(a.index, index=hafta_sonu(a.index)).groupby(level=0).max()
    w["resmi"] = h["temel"].reindex(w.index)
    tam = w["son_gozlem"] == w.index                     # haftanın Cuma verisi geldi mi
    gunluk = a[(a["gun"] <= 5) & (b["k"].reindex(a.index) == "g")]      # günlük bültenden gelen ardışık günler
    kiyas = w[tam & w["resmi"].notna()]
    yb = pd.Timestamp(son.year, 1, 1)
    ytd_t = float(a[a.index >= yb]["arin"].sum()) / 1000
    ytd_k = kiyas[kiyas.index >= yb]
    sapma = float((kiyas["t"] - kiyas["resmi"]).abs().tail(52).mean()) / 1000

    m1 = lambda v: None if v is None or pd.isna(v) else round(float(v) / 1000, 2)      # milyon → milyar
    onceki_hafta = b[b.index <= son - pd.Timedelta(days=7)].iloc[-1]
    yil_basi = b[b.index < yb].iloc[-1]
    out = {
        "updated": mtime(fm),
        "son": {"tarih": son.strftime("%d.%m.%Y"), "pay": round(float(L["pay"]), 2), "gk_pay": round(float(L["gk_pay"]), 2),
                "tk_pay": round(float(L["tk_pay"]), 2), "yp_usd": m1(L["yp_usd"]),
                "d_pay_hafta": round(float(L["pay"] - onceki_hafta["pay"]), 2), "d_pay_ytd": round(float(L["pay"] - yil_basi["pay"]), 2),
                "ytd_tahmin": round(ytd_t, 2),
                "ytd_resmi": round(float(ytd_k["resmi"].sum()) / 1000, 2), "ytd_tahmin_ayni": round(float(ytd_k["t"].sum()) / 1000, 2),
                "resmi_tarih": kiyas.index.max().strftime("%d.%m.%Y"), "sapma": round(sapma, 2)},
        "mevduat": {"tarih": [t.strftime("%Y-%m-%d") for t in b.index], "pay": col(b, "pay", 2), "gk_pay": col(b, "gk_pay", 2),
                    "tk_pay": col(b, "tk_pay", 2), "yp_usd": [m1(v) for v in b["yp_usd"]],
                    "gk_yp_usd": [m1(v) for v in b["gk_yp_usd"]], "tk_yp_usd": [m1(v) for v in b["tk_yp_usd"]],
                    "ilk_gunluk": b[b["k"] == "g"].index.min().strftime("%Y-%m-%d")},
        "hafta": {"tarih": [t.strftime("%Y-%m-%d") for t in w.index], "tahmin": [m1(v) for v in w["t"]],
                  "gk": [m1(v) for v in w["gk_"]], "tk": [m1(v) for v in w["tk_"]], "ham": [m1(v) for v in w["ham"]],
                  "resmi": [m1(v) for v in w["resmi"]], "tam": [bool(v) for v in tam],
                  "son_gozlem": [t.strftime("%d.%m.%Y") for t in w["son_gozlem"]]},
        "gun": {"tarih": [t.strftime("%Y-%m-%d") for t in gunluk.index], "tahmin": [m1(v) for v in gunluk["arin"]],
                "ham": [m1(v) for v in gunluk["ham"]], "etki": [m1(v) for v in gunluk["etki"]],
                "gk": [m1(v) for v in A["gk_"]["arin"].reindex(gunluk.index)], "tk": [m1(v) for v in A["tk_"]["arin"].reindex(gunluk.index)]},
        "fon": None, "birlesik": None,
    }

    # Fonlar (TEFAS portföy dağılımı) — dosya yoksa / bayatsa bölüm üretilmez
    ff = D / "fon_dagilim.json"
    fon_son = None
    if ff.exists():
        FG = json.loads(ff.read_text(encoding="utf-8"))["gunler"]
        ft = pd.to_datetime(sorted(FG))
        if len(ft) and (bugun - ft.max()).days <= 14:
            def seri(tip, i):
                return pd.Series([FG[t.strftime("%Y-%m-%d")][tip][i] for t in ft], index=ft)
            fon = {"tarih": [t.strftime("%Y-%m-%d") for t in ft]}
            for tip, ad in (("YAT", "yat"), ("EMK", "emk"), ("BYF", "byf")):
                top = seri(tip, 0)
                dv = seri(tip, 1) + seri(tip, 2) + seri(tip, 3)
                fon[ad + "_doviz"] = [round(float(v), 2) for v in 100 * dv / top]
                fon[ad + "_altin"] = [round(float(v), 2) for v in 100 * seri(tip, 4) / top]
            usd = k["usd"].reindex(ft, method="ffill")
            Y = FG[ft.max().strftime("%Y-%m-%d")]
            ku = float(usd.iloc[-1])
            fon["yat_usd"] = [None if pd.isna(u) else round(float(v / u), 2) for v, u in
                              zip(seri("YAT", 1) + seri("YAT", 2) + seri("YAT", 3) + seri("YAT", 4), usd)]      # döviz + altın, milyar USD
            fon["son"] = {"tarih": ft.max().strftime("%d.%m.%Y"), "kur": round(ku, 4),
                          **{ad: {"toplam": round(Y[tip][0], 1), "borc": round(Y[tip][1], 1), "mevduat": round(Y[tip][2], 1),
                                  "yhisse": round(Y[tip][3], 1), "altin": round(Y[tip][4], 1), "fon": Y[tip][5],
                                  "doviz_pay": round(100 * sum(Y[tip][1:4]) / Y[tip][0], 2), "altin_pay": round(100 * Y[tip][4] / Y[tip][0], 2)}
                             for tip, ad in (("YAT", "yat"), ("EMK", "emk"), ("BYF", "byf"))}}
            out["fon"] = fon
            fon_son = fon["son"]
            # Birleşik oran: mevduat (milyon TL) + yatırım fonları (milyar TL → milyon)
            ortak = b.index.intersection(ft)
            if len(ortak):
                # Fonların bankadaki DÖVİZ mevduatı zaten YP mevduatın içindedir: fon tarafında pay ve paydadan düşülür (çift sayılmasın).
                # Fonların TL mevduatı ve altın cinsi mevduatı kaynakta ayrı verilmediği için düşülemez (sayfa dipnotunda yazılı).
                fy_top = (seri("YAT", 0) - seri("YAT", 2)).reindex(ortak) * 1000
                fy_yp = (seri("YAT", 1) + seri("YAT", 3) + seri("YAT", 4)).reindex(ortak) * 1000
                bo = b.reindex(ortak)
                oran = 100 * (bo["yp"] + fy_yp) / (bo["yp"] + bo["tp"] + fy_top)
                ku_o = bo["yp"] / bo["yp_usd"]               # BDDK'nın kendi kuru (milyon TL ÷ milyon USD): mevduat tutarı sayfanın stok rakamıyla aynı kalır
                out["birlesik"] = {"tarih": [t.strftime("%Y-%m-%d") for t in ortak], "oran": [round(float(v), 2) for v in oran],
                                   # tutar (milyar USD): YP mevduat + yatırım fonlarının döviz ve altın varlığı (bankadaki döviz mevduatı hariç)
                                   "mev_usd": [None if pd.isna(v) else round(float(v) / 1000, 2) for v in bo["yp_usd"]],
                                   "fon_usd": [None if pd.isna(u) else round(float(v / u / 1000), 2) for v, u in zip(fy_yp, ku_o)],
                                   "son": {"tarih": ortak.max().strftime("%d.%m.%Y"), "oran": round(float(oran.iloc[-1]), 2)}}
        else:
            print("  UYARI: fon_dagilim.json bayat — dolarizasyon sayfasının fon bölümü üretilmedi")

    # Merdiven tabloları (sayfanın en üstü): oranın ve yılbaşından beri değişimin adım adım kuruluşu. Milyar USD, BDDK'nın kendi kuruyla.
    def _basamak(gun, fy=None):
        r = b.loc[gun]; ku = float(r["yp"] / r["yp_usd"]); mu = lambda v: round(float(v) / ku / 1000, 2)
        # oran yuvarlanmamış TL tutarlarından: sayfadaki öbür rakamlarla (ör. gerçek kişi payı) aynı çıksın
        sat = [{"ad": on or "mev", "yp": round(float(r[on + "yp_usd"]) / 1000, 2), "top": mu(r[on + "yp"] + r[on + "tp"]),
                "oran": round(float(r[on + "pay"]), 2)} for on in ("gk_", "tk_", "")]
        if fy is not None:
            sat.append({"ad": "fon", "yp": mu(fy[0]), "top": mu(fy[1]), "oran": round(100 * fy[0] / fy[1], 2)})
            sat.append({"ad": "bir", "yp": mu(r["yp"] + fy[0]), "top": mu(r["yp"] + r["tp"] + fy[1]),
                        "oran": round(float(100 * (r["yp"] + fy[0]) / (r["yp"] + r["tp"] + fy[1])), 2)})
        return sat
    if out["birlesik"]:
        gm = ortak.max()
        mer = {"tarih": gm.strftime("%d.%m.%Y"), "satir": _basamak(gm, (float(fy_yp.loc[gm]), float(fy_top.loc[gm])))}
        if abs(mer["satir"][-1]["oran"] - out["birlesik"]["son"]["oran"]) > 0.05:
            raise RuntimeError("merdiven tablosu birleşik oranla tutmuyor — dolarizasyon paketi eski hâliyle kalır")
    else:
        mer = {"tarih": son.strftime("%d.%m.%Y"), "satir": _basamak(son)}
    ay = a[a.index >= yb]
    mer["degisim"] = {"yil": int(son.year), "bas_tarih": yil_basi.name.strftime("%d.%m.%Y"), "son_tarih": son.strftime("%d.%m.%Y"),
                      "bas": m1(yil_basi["yp_usd"]), "son": m1(L["yp_usd"]), "ham": m1(ay["ham"].sum()), "etki": m1(ay["etki"].sum()),
                      "arin": m1(ay["arin"].sum())}
    dg = mer["degisim"]
    if abs(dg["son"] - dg["bas"] - dg["ham"]) > 0.3 or abs(dg["ham"] - dg["etki"] - dg["arin"]) > 0.05:
        print("  UYARI: dolarizasyon değişim merdiveni kendi içinde tutmuyor — o bölüm gösterilmeyecek"); mer["degisim"] = None
    out["merdiven"] = mer

    S = out["son"]
    lw = w[tam].iloc[-1]; lw_t = w[tam].index[-1]
    ozet = (f"<b>{S['tarih']}</b> itibarıyla bankalardaki mevduatta yabancı para payı <b>%{ht(S['pay'])}</b> (altın hesapları dahil; "
            f"bir hafta öncesine göre {ht(S['d_pay_hafta'], 1, True)} puan, yılbaşından beri {ht(S['d_pay_ytd'], 1, True)} puan). "
            f"Gerçek kişilerde oran %{ht(S['gk_pay'])}, tüzel kişilerde %{ht(S['tk_pay'])}. YP mevduat stoku "
            f"<b>{ht(S['yp_usd'])} milyar USD</b>. Euro paritesi ve altın fiyat etkisi ayıklandığında {lw_t.strftime('%d.%m.%Y')} haftasında "
            f"YP mevduat tahminen <b>{ht(lw['t'] / 1000, 1, True)} milyar USD</b> değişti"
            + (f" (TCMB'nin resmî rakamı {ht(lw['resmi'] / 1000, 1, True)})" if pd.notna(lw["resmi"]) else " (TCMB'nin resmî rakamı henüz açıklanmadı)")
            + f"; yılbaşından beri tahmin {ht(S['ytd_tahmin'], 1, True)} milyar USD.")
    if fon_son:
        y = fon_son["yat"]
        ozet += (f" Yatırım fonlarının varlıklarında döviz ve altın payı <b>%{ht(y['doviz_pay'] + y['altin_pay'])}</b> "
                 f"(döviz %{ht(y['doviz_pay'])}, altın %{ht(y['altin_pay'])}; {fon_son['tarih']}).")
    if out["birlesik"]:
        ozet += f" Mevduat ve yatırım fonları birlikte: <b>%{ht(out['birlesik']['son']['oran'])}</b>."
    out["ozet_html"] = ozet
    # Yıl toplamları, uç değerler ve tahmin–resmî tutarlılığı: analiz yazılarındaki rakamlar buradan okunur (analiz/derle.py yol olgusu).
    H, M = out["hafta"], out["mevduat"]
    yil = {}
    for i, t in enumerate(H["tarih"]):
        y = yil.setdefault(t[:4], {"tahmin": 0.0, "gk": 0.0, "tk": 0.0, "ham": 0.0, "resmi": 0.0})
        for k in y:
            y[k] += H[k][i] or 0.0
    out["yil"] = {y: {k: round(v, 2) for k, v in d.items()} for y, d in yil.items()}
    iz, idp = max(range(len(M["pay"])), key=lambda i: M["pay"][i]), min(range(len(M["pay"])), key=lambda i: M["pay"][i])
    out["uc"] = {"zirve": {"tarih": M["tarih"][iz], "pay": M["pay"][iz]}, "dip": {"tarih": M["tarih"][idp], "pay": M["pay"][idp]}}
    cift = [(a, b) for a, b in zip(H["tahmin"], H["resmi"]) if a is not None and b is not None]
    if len(cift) > 20:
        ta, tb = pd.Series([c[0] for c in cift]), pd.Series([c[1] for c in cift])
        out["tutarlilik"] = {"hafta": len(cift), "korelasyon": round(float(ta.corr(tb)), 2), "sapma": round(float((ta - tb).abs().mean()), 2)}
    dump("dolarizasyon.json", out)


def build_reel():
    """site/data/reel.json — Reel Ekonomi Göstergeleri (reel-ekonomi.html). Ham veri: reel ekonomi/reel.xlsx (reel_fetch.py;
    TÜİK ve TCMB serileri, EVDS). Seriler ayrı günlerde yayımlanır: her gösterge kendi son ayıyla gösterilir.
    Reel konut fiyatı: KFE yıllık artışı, aynı ayın yıllık TÜFE'siyle indirgenir (enflasyon.json — bu paketten önce kurulur)."""
    fp = BASE / "reel ekonomi" / "reel.xlsx"
    if not fp.exists():          # yalnız eski bir depo kopyasında; canlıda dosya her veri koşusunda yenilenir
        print("  ~ reel.xlsx yok — reel ekonomi paketi kurulmadı")
        return
    a = pd.read_excel(fp, sheet_name="Aylik"); a["tarih"] = pd.to_datetime(a["tarih"])
    a = a.sort_values("tarih").reset_index(drop=True)
    if list(a["tarih"]) != list(pd.date_range(a["tarih"].min(), a["tarih"].max(), freq="MS")):
        raise RuntimeError("reel.xlsx aylık dizisi kesintili — reel ekonomi paketi eski hâliyle kalır")
    for k in ("sanayi", "perakende"):
        a[k + "_yillik"] = (a[k + "_ta"] / a[k + "_ta"].shift(12) - 1) * 100            # takvim etkisinden arındırılmış, yıllık
        a[k + "_aylik"] = (a[k + "_ma"] / a[k + "_ma"].shift(1) - 1) * 100             # mevsim-takvim arındırılmış, aylık
        a[k + "_3ay"] = (a[k + "_ma"].rolling(3).mean() / a[k + "_ma"].rolling(3).mean().shift(3) - 1) * 100
    a["konut_12"] = a["konut"].rolling(12).sum() / 1000                              # bin adet
    a["konut_yillik"] = (a["konut"] / a["konut"].shift(12) - 1) * 100
    a["ipotek_pay"] = a["konut_ipotekli"] / a["konut"] * 100
    a["kfe_yillik"] = (a["kfe"] / a["kfe"].shift(12) - 1) * 100
    try:
        e = json.loads((DATA / "enflasyon.json").read_text(encoding="utf-8"))["genel"]
        tufe = pd.Series(e["yillik"], index=pd.to_datetime(e["tarih"]), dtype=float)
        a["tufe_yillik"] = a["tarih"].map(tufe)
        a["kfe_reel"] = ((1 + a["kfe_yillik"] / 100) / (1 + a["tufe_yillik"] / 100) - 1) * 100
        son_kfe = a.dropna(subset=["kfe_yillik"]).iloc[-1]
        if pd.isna(son_kfe["kfe_reel"]):
            raise ValueError(f"{son_kfe['tarih']:%m.%Y} için yıllık TÜFE yok")
    except Exception as ex:
        raise RuntimeError(f"reel konut fiyatı hesaplanamadı ({type(ex).__name__}: {ex}) — reel ekonomi paketi eski hâliyle kalır") from ex

    # Kart harcamaları (haftalık, milyar TL): son 4 haftanın toplamı, bir yıl (52 hafta) önceki aynı 4 haftaya göre.
    # Reel: haftanın ayındaki yıllık TÜFE ile indirgenir; o ayın TÜFE'si henüz açıklanmadıysa son açıklanan ay kullanılır.
    try:
        h = pd.read_excel(fp, sheet_name="Haftalik"); h["tarih"] = pd.to_datetime(h["tarih"]); h = h.sort_values("tarih").reset_index(drop=True)
        if (h["tarih"].diff().dt.days.dropna() != 7).any():
            raise ValueError("haftalık dizi kesintili")
        h["k4"] = h["kart"].rolling(4).sum()
        h["yillik"] = (h["k4"] / h["k4"].shift(52) - 1) * 100
        ay_tufe = tufe.reindex(pd.date_range(tufe.index.min(), h["tarih"].max().replace(day=1), freq="MS")).ffill()
        h["tufe"] = h["tarih"].dt.to_period("M").dt.to_timestamp().map(ay_tufe)
        h["reel"] = ((1 + h["yillik"] / 100) / (1 + h["tufe"] / 100) - 1) * 100
        hL = h.iloc[-1]
        if pd.isna(hL["reel"]):
            raise ValueError("son hafta için yıllık değişim hesaplanamadı")
        h2 = h[h["tarih"] >= "2016-01-01"].dropna(subset=["yillik"])
        kart = {"tarih": [t.strftime("%Y-%m-%d") for t in h2["tarih"]], "k4": col(h2, "k4", 1), "yillik": col(h2, "yillik", 1),
                "reel": col(h2, "reel", 1),
                "son": {"tarih": hL["tarih"].strftime("%d.%m.%Y"), "hafta": round(float(hL["kart"]), 1), "k4": round(float(hL["k4"]), 1),
                        "yillik": round(float(hL["yillik"]), 1), "reel": round(float(hL["reel"]), 1), "tufe": round(float(hL["tufe"]), 2)}}
    except Exception as ex:
        raise RuntimeError(f"kart harcamaları hesaplanamadı ({type(ex).__name__}: {ex}) — reel ekonomi paketi eski hâliyle kalır") from ex

    def son(kol):
        r = a.dropna(subset=[kol]).iloc[-1]
        return r, f"{AY[r['tarih'].month]} {r['tarih'].year}"

    ort = {k: round(float(a[k].mean()), 1) for k in ("kko", "rkge", "yatirim", "tuketici")}      # 2013'ten bugüne ortalama
    sn, sn_ay = son("sanayi_yillik"); pr, pr_ay = son("perakende_yillik")
    kk, kk_ay = son("kko"); tg, _ = son("tuketici"); isz, isz_ay = son("issizlik")
    kn, kn_ay = son("konut"); kf, kf_ay = son("kfe_reel")
    yon = lambda v: "arttı" if v > 0 else "azaldı"
    ozet = (f"Sanayi üretimi <b>{sn_ay}</b> ayında bir önceki aya göre <b>%{ht(abs(sn['sanayi_aylik']))} {yon(sn['sanayi_aylik'])}</b>, "
            f"yıllık değişim <b>%{ht(sn['sanayi_yillik'])}</b>. Perakende satış hacmi ({pr_ay}) yıllık <b>%{ht(pr['perakende_yillik'])}</b>. "
            f"İmalat kapasite kullanım oranı {kk_ay} ayında <b>%{ht(kk['kko'])}</b> (2013'ten beri ortalama %{ht(ort['kko'])}), "
            f"reel kesim güven endeksi {ht(kk['rkge'])}, tüketici güveni {ht(tg['tuketici'])}. İşsizlik oranı ({isz_ay}) "
            f"<b>%{ht(isz['issizlik'])}</b>. {kn_ay} ayında <b>{ht(kn['konut'] / 1000)} bin</b> konut satıldı "
            f"(yıllık %{ht(kn['konut_yillik'])}; ipotekli pay %{ht(kn['ipotek_pay'])}). Konut fiyatları ({kf_ay}) yıllık "
            f"%{ht(kf['kfe_yillik'])}, enflasyondan arındırılmış <b>%{ht(kf['kfe_reel'])}</b>. Kartlı harcamalar "
            f"{kart['son']['tarih']} ile biten dört haftada yıllık %{ht(kart['son']['yillik'])}, enflasyondan arındırılmış "
            f"<b>%{ht(kart['son']['reel'])}</b>.")
    a2 = a[a["tarih"] >= "2014-01-01"]
    kolonlar = {"sanayi_ma": 1, "sanayi_yillik": 1, "sanayi_aylik": 1, "sanayi_3ay": 1, "perakende_ma": 1, "perakende_yillik": 1,
                "perakende_aylik": 1, "perakende_3ay": 1, "kko": 1, "rkge": 1, "yatirim": 1, "tuketici": 1, "issizlik": 1,
                "katilim": 1, "konut": 0, "konut_12": 1, "konut_yillik": 1, "ipotek_pay": 1, "kfe_yillik": 1, "kfe_reel": 1}
    dump("reel.json", {
        "updated": mtime(fp),
        "ozet_html": ozet,
        "son": {"sanayi_ay": sn_ay, "sanayi_yillik": round(float(sn["sanayi_yillik"]), 1), "sanayi_aylik": round(float(sn["sanayi_aylik"]), 1),
                "sanayi_3ay": round(float(sn["sanayi_3ay"]), 1),
                "perakende_ay": pr_ay, "perakende_yillik": round(float(pr["perakende_yillik"]), 1), "perakende_aylik": round(float(pr["perakende_aylik"]), 1),
                "ongoru_ay": kk_ay, "kko": round(float(kk["kko"]), 1), "rkge": round(float(kk["rkge"]), 1),
                "yatirim": round(float(kk["yatirim"]), 1), "tuketici": round(float(tg["tuketici"]), 1),
                "issizlik_ay": isz_ay, "issizlik": round(float(isz["issizlik"]), 1), "katilim": round(float(isz["katilim"]), 1),
                "konut_ay": kn_ay, "konut": float(kn["konut"]), "konut_yillik": round(float(kn["konut_yillik"]), 1),
                "konut_12": round(float(kn["konut_12"]), 1), "ipotek_pay": round(float(kn["ipotek_pay"]), 1),
                "kfe_ay": kf_ay, "kfe_yillik": round(float(kf["kfe_yillik"]), 1), "kfe_reel": round(float(kf["kfe_reel"]), 1)},
        "ort": ort,
        "kart": kart,
        "aylik": {"tarih": [t.strftime("%Y-%m-%d") for t in a2["tarih"]], **{k: col(a2, k, r) for k, r in kolonlar.items()}},
    })


def build_takip():
    """site/data/takip.json — haftalık takipteki alacak oranı (bddk.html). Ham veri: bddk haftalik/takip.json (takip_cek.py; BDDK
    Haftalık Bülten, sektör). Oran = takipteki alacaklar ÷ (canlı krediler + takipteki alacaklar): BDDK'nın haftalık 'Toplam
    Krediler' kalemi takipteki alacakları içermez; payda brüt krediye tamamlanır (aylık bültendeki oranla aynı tanım)."""
    fp = BASE / "bddk haftalik" / "takip.json"
    if not fp.exists():          # yalnız eski bir depo kopyasında
        print("  ~ takip.json yok — takipteki alacak paketi kurulmadı")
        return
    H = json.loads(fp.read_text(encoding="utf-8"))["hafta"]
    gunler = sorted(H)
    if len(gunler) < 60:
        raise RuntimeError("takip.json'da 60 haftadan az veri var — takipteki alacak paketi eski hâliyle kalır")
    ek = {"toplam": "", "bireysel": "_bireysel", "kart": "_kart", "ticari": "_ticari"}
    oran = {k: [round(H[t]["takip" + e] / (H[t]["kredi" + e] + H[t]["takip" + e]) * 100, 3) for t in gunler] for k, e in ek.items()}
    tr = lambda t: f"{t[8:10]}.{t[5:7]}.{t[:4]}"
    L, i52 = gunler[-1], max(0, len(gunler) - 53)
    son = {k: round(v[-1], 2) for k, v in oran.items()}
    yil = {k: round(v[i52], 2) for k, v in oran.items()}
    ozet = (f"<b>{tr(L)}</b> haftasında bankacılık sektöründe takipteki alacakların brüt kredilere oranı <b>%{ht(son['toplam'], 2)}</b> "
            f"(bir yıl önce %{ht(yil['toplam'], 2)}): bireysel kredilerde <b>%{ht(son['bireysel'], 2)}</b> (yalnız bireysel kredi "
            f"kartlarında %{ht(son['kart'], 2)}), ticari kredilerde %{ht(son['ticari'], 2)}. Takipteki alacak tutarı "
            f"{ht(H[L]['takip'] / 1000)} milyar TL.")
    dump("takip.json", {
        "updated": mtime(fp), "ozet_html": ozet,
        "son": {"tarih": tr(L), "oran": son, "yil_once": yil, "yil_once_tarih": tr(gunler[i52]), "tutar": round(H[L]["takip"] / 1000, 1)},
        "tarih": gunler, "oran": {k: [round(x, 2) for x in v] for k, v in oran.items()},
        "tutar": [round(H[t]["takip"] / 1000, 1) for t in gunler],
    })


def build_enflasyon_raporu():
    """site/data/enflasyon_raporu.json — Enflasyon Raporu Tahminleri (enflasyon-raporu.html). Kaynak: enflasyon raporu/tahminler.json
    (ELLE tutulur; TCMB Enflasyon Raporlarının 3.2 bölüm metni). Gerçekleşmeler TÜİK'ten (site/data/enflasyon.json, Aralık yıllık
    TÜFE) kendiliğinden gelir. Hesaplar bize aittir: kontrol ufku = yayım tarihinden 12–24 ay sonrası (TCMB'nin 2025-III tanımı);
    hedef = açıklanmışsa ara hedef, yoksa tahminin orta noktası; sonuç = gerçekleşme, henüz yoksa son rapordaki tahmin;
    sapma = sonuç − hedef. Veri tutarsızsa paket yazılmaz (önceki sürüm yayında kalır)."""
    V = json.loads((BASE / "enflasyon raporu" / "tahminler.json").read_text(encoding="utf-8"))
    R = V["raporlar"]
    if len(R) < 14:
        raise RuntimeError("enflasyon_raporu: rapor listesi kısalmış")
    roma = {"I": 1, "II": 2, "III": 3, "IV": 4}

    def ay_ekle(t, n):      # t: 'YYYY-AA-GG'
        y, a, g = int(t[:4]), int(t[5:7]), int(t[8:10])
        a0 = (a - 1) + n
        y, a = y + a0 // 12, a0 % 12 + 1
        son = [31, 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][a - 1]
        return f"{y:04d}-{a:02d}-{min(g, son):02d}"

    onceki = None
    for r in R:
        yil, c = r["rapor"].split("-")
        if c not in roma or r["yayin"][:4] != yil or (int(r["yayin"][5:7]) - 1) // 3 + 1 != roma[c]:
            raise RuntimeError(f"enflasyon_raporu: {r['rapor']} adı yayım tarihiyle ({r['yayin']}) tutmuyor")
        if onceki and not (r["yayin"] > onceki["yayin"]):
            raise RuntimeError(f"enflasyon_raporu: {r['rapor']} sırada değil")
        if not r["kaynak"].startswith("https://www.tcmb.gov.tr/"):
            raise RuntimeError(f"enflasyon_raporu: {r['rapor']} kaynağı TCMB değil")
        ys = sorted(r["yillar"])
        if len(ys) < 3 or ys[0] != yil or [int(x) for x in ys] != list(range(int(yil), int(yil) + len(ys))):
            raise RuntimeError(f"enflasyon_raporu: {r['rapor']} yılları eksik ya da sırasız")
        for y, k in r["yillar"].items():
            if set(k) != {"tahmin", "alt", "ust", "ara_hedef"}:
                raise RuntimeError(f"enflasyon_raporu: {r['rapor']} {y} alanları eksik")
            for v in k.values():
                if v is not None and not (0 < v < 100):
                    raise RuntimeError(f"enflasyon_raporu: {r['rapor']} {y} olağan dışı değer {v}")
            if (k["alt"] is None) != (k["ust"] is None) or (k["alt"] is not None and not k["alt"] < k["ust"]):
                raise RuntimeError(f"enflasyon_raporu: {r['rapor']} {y} aralığı bozuk")
            if k["tahmin"] is not None and k["alt"] is not None and not (k["alt"] <= k["tahmin"] <= k["ust"]):
                raise RuntimeError(f"enflasyon_raporu: {r['rapor']} {y} tahmini aralığının dışında")
            if k["tahmin"] is None and k["alt"] is None and k["ara_hedef"] is None:
                raise RuntimeError(f"enflasyon_raporu: {r['rapor']} {y} için hiç rakam yok")
        onceki = r

    # Gerçekleşen yıl sonu enflasyonu: TÜİK Aralık yıllık TÜFE (enflasyon paketinden; yeni Aralık verisi gelince kendiliğinden girer)
    E = json.loads((DATA / "enflasyon.json").read_text(encoding="utf-8"))["genel"]
    gercek = {t[:4]: round(float(v), 1) for t, v in zip(E["tarih"], E["yillik"]) if t[5:7] == "12" and v is not None}
    yillar = sorted({y for r in R for y in r["yillar"]})
    for y in yillar:
        if int(y) < int(R[-1]["yayin"][:4]) and y not in gercek:
            raise RuntimeError(f"enflasyon_raporu: {y} yıl sonu gerçekleşmesi enflasyon paketinde yok")

    def hedef(k):
        return k["ara_hedef"] if k["ara_hedef"] is not None else k["tahmin"]

    def orta(k):      # grafikteki tahmin noktası: TCMB'nin yazdığı orta nokta; yalnız aralık verdiyse aralığın ortası (hesap=True)
        if k["tahmin"] is not None:
            return k["tahmin"], False
        if k["alt"] is not None:
            return (k["alt"] + k["ust"]) / 2, True
        return None, False

    son = R[-1]
    sonuc = {}      # yıl → (değer, tahmin mi?)
    for y in yillar:
        if y in gercek:
            sonuc[y] = (gercek[y], False)
        elif y in son["yillar"] and son["yillar"][y]["tahmin"] is not None:
            sonuc[y] = (son["yillar"][y]["tahmin"], True)

    a1, a2 = V["kontrol_ufku"]["ay_alt"], V["kontrol_ufku"]["ay_ust"]
    rapor_cikti, onceki = [], None
    for r in R:
        bas, bit = ay_ekle(r["yayin"], a1), ay_ekle(r["yayin"], a2)
        ufuk = [y for y in r["yillar"] if bas <= f"{y}-12-31" <= bit]
        if len(ufuk) != 1 or hedef(r["yillar"][ufuk[0]]) is None or ufuk[0] not in sonuc:
            raise RuntimeError(f"enflasyon_raporu: {r['rapor']} kontrol ufkundaki yıl bulunamadı")
        uy = ufuk[0]
        yy = {}
        for y, k in r["yillar"].items():
            o, hesap = orta(k)
            h = hedef(k)
            oh = hedef(onceki["yillar"][y]) if onceki and y in onceki["yillar"] else None
            yy[y] = dict(k, hedef=h, orta=o, orta_hesap=hesap, artti=bool(h is not None and oh is not None and h > oh + 1e-9))
        h = yy[uy]["hedef"]
        rapor_cikti.append({"rapor": r["rapor"], "yayin": r["yayin"], "kaynak": r["kaynak"], "ufuk": [bas, bit], "ufuk_yil": uy,
                            "hedef": h, "sonuc": sonuc[uy][0], "sonuc_tahmin": sonuc[uy][1], "sapma": round(sonuc[uy][0] - h, 1), "yillar": yy})
        onceki = r

    yil_cikti = []
    for y in yillar:
        seri = [dict(rapor=r["rapor"], **{a: r["yillar"][y][a] for a in ("orta", "orta_hesap", "alt", "ust", "ara_hedef", "hedef")})
                for r in rapor_cikti if y in r["yillar"]]
        ilk = next((x for x in seri if x["hedef"] is not None), None)
        if len(seri) < 2 or ilk is None or y not in sonuc:      # yalnız son raporda görünen uzak yıl (örn. 2029): panel açılmaz
            continue
        yil_cikti.append({"yil": y, "gercek": gercek.get(y), "sonuc": sonuc[y][0], "sonuc_tahmin": sonuc[y][1], "ilk_rapor": ilk["rapor"],
                          "ilk_hedef": ilk["hedef"], "sapma": round(sonuc[y][0] - ilk["hedef"], 1), "seri": seri})

    sy = lambda v: ht(v, 0 if float(v) == int(v) else 1)
    trt = lambda t: f"{t[8:10]}.{t[5:7]}.{t[:4]}"
    sk = son["yillar"]
    ty = [y for y in sorted(sk) if sk[y]["tahmin"] is not None]
    ah = [y for y in sorted(sk) if sk[y]["ara_hedef"] is not None]
    biten = [x for x in yil_cikti if not x["sonuc_tahmin"]]
    ozet = (f"TCMB'nin son Enflasyon Raporu'nda ({son['rapor']}, {trt(son['yayin'])}) yıl sonu enflasyon tahmini "
            + ", ".join(f"{y} için <b>%{sy(sk[y]['tahmin'])}</b>" for y in ty)
            + "; ara hedefler " + ", ".join(f"{y} için %{sy(sk[y]['ara_hedef'])}" for y in ah) + ". "
            + f"{R[0]['rapor']} raporundan bu yana {len(R)} rapor yayımlandı. Sonuçlanan yıllarda gerçekleşme, o yıl için verilen ilk tahminin "
            + ", ".join(f"{x['yil']} için {ht(x['sapma'], 1)} puan" for x in biten) + " üzerinde kaldı.")
    if any(x["sapma"] <= 0 for x in biten):      # cümle 'üzerinde kaldı' diyor; tersi olursa metin elden geçmeli
        raise RuntimeError("enflasyon_raporu: özet cümlesi gerçekleşmenin tahminin altında kaldığı yıl için yazılmadı")
    dump("enflasyon_raporu.json", {
        "updated": f"{son['rapor']} raporu ({trt(son['yayin'])})", "ozet_html": ozet,
        "son": {"rapor": son["rapor"], "yayin": son["yayin"], "adet": len(R), "tahmin": {y: sk[y]["tahmin"] for y in ty},
                "ara_hedef": {y: sk[y]["ara_hedef"] for y in ah}},
        "gercek": {y: gercek[y] for y in yillar if y in gercek}, "sonuc": {y: {"deger": v[0], "tahmin": v[1]} for y, v in sonuc.items()},
        "ufuk_tanim": V["kontrol_ufku"], "raporlar": rapor_cikti, "yillar": yil_cikti})


# ── Ülke Karşılaştırma (dunya.html) ──
# Not ölçeği: küçük sayı = iyi not. S&P ve Fitch aynı harfleri kullanır; Moody's'in karşılığı aynı sıradadır.
_NOT_SP = ["AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-", "BB+", "BB", "BB-", "B+", "B", "B-", "CCC+", "CCC", "CCC-", "CC", "C", "D"]
_NOT_MD = ["Aaa", "Aa1", "Aa2", "Aa3", "A1", "A2", "A3", "Baa1", "Baa2", "Baa3", "Ba1", "Ba2", "Ba3", "B1", "B2", "B3", "Caa1", "Caa2", "Caa3", "Ca", "C"]
_NOT_ES = {"SD": "D", "RD": "D", "DDD": "D", "DD": "D"}
_DUNYA_GOST = [      # (kimlik, ad, birim, ondalık, yüksek değer "iyi" mi? — yalnız sıralama yönü için; None = yön yok)
    ("gsyh", "GSYH", "milyar USD", 0), ("kisi", "Kişi başı GSYH", "USD", 0), ("kisi_sagp", "Kişi başı GSYH (satın alma gücü paritesi)", "uluslararası dolar", 0),
    ("buyume", "Reel büyüme", "%", 1), ("enf_son", "Yıl sonu enflasyon", "%", 1), ("enf_ort", "Yıllık ortalama enflasyon", "%", 1),
    ("butce", "Genel devlet dengesi / GSYH", "%", 1), ("faizdisi", "Faiz dışı denge / GSYH", "%", 1), ("borc", "Brüt kamu borcu / GSYH", "%", 1),
    ("cari", "Cari denge / GSYH", "%", 1), ("issizlik", "İşsizlik oranı", "%", 1), ("nufus", "Nüfus", "milyon", 1),
]


def _not_sira(kurulus, harf):
    """Kredi notunun ölçekteki sırası (1 = en iyi). Tanınmayan not None döner; build_dunya bunu hata sayar."""
    if harf is None:
        return None
    h = _NOT_ES.get(harf, harf)
    olcek = _NOT_MD if kurulus == "moodys" else _NOT_SP
    return olcek.index(h) + 1 if h in olcek else None


def build_dunya():
    """site/data/dunya.json — Ülke Karşılaştırma (dunya.html). Ham veri: dunya/dunya.json (dunya_fetch.py: IMF, Dünya Bankası,
    TradingView) + dunya/elle.json (kredi notları ve asgari ücret; ELLE tutulur, kaynaklı). Burada yalnız sunuma dizilir ve
    tutarlılığı denetlenir; reel faiz (10 yıllık faiz − son yıllık enflasyon) ve asgari ücretin dolar karşılığı bizim hesabımızdır."""
    fp = BASE / "dunya" / "dunya.json"
    if not fp.exists():          # yalnız eski bir depo kopyasında; canlıda dosya her veri koşusunda yenilenir
        return
    V = json.loads(fp.read_text(encoding="utf-8"))
    E = json.loads((BASE / "dunya" / "elle.json").read_text(encoding="utf-8"))
    U = V["ulkeler"]
    kodlar = sorted(U, key=lambda k: locale_sira(U[k]["ad"]))
    if len(kodlar) < 19 or "TUR" not in U or sum(1 for v in U.values() if v.get("g20")) != 19:
        raise RuntimeError("dunya: ülke listesi eksik")
    W, T, TIC, P = V["weo"]["veri"], V["tufe"]["veri"], V["ticaret"]["veri"], V["piyasa"]["veri"]
    yillar = W["yillar"]
    for g, *_ in _DUNYA_GOST:
        if set(W["seri"][g]) != set(U) or any(len(d) != len(yillar) for d in W["seri"][g].values()):
            raise RuntimeError(f"dunya: {g} serisi ülke listesiyle ya da yıllarla tutmuyor")
    if set(T["seri"]) != set(U) or set(TIC) != set(U):
        raise RuntimeError("dunya: enflasyon ya da dış ticaret verisi ülke listesiyle tutmuyor")
    # WEO'nun yayımlandığı yıl ve sonrası tahmindir (kaynak tarihi 'A/G/YYYY')
    kt = W.get("kaynak_tarih") or ""
    tahmin_bas = int(kt.split("/")[-1]) if kt.count("/") == 2 else yillar[-1] - 5
    if not (yillar[0] < tahmin_bas <= yillar[-1]):
        raise RuntimeError(f"dunya: tahmin başlangıcı anlaşılamadı ({kt})")
    ay_ad = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
    weo_surum = f"{ay_ad[9] if int(kt.split('/')[0]) >= 8 else ay_ad[3]} {tahmin_bas}" if kt.count("/") == 2 else str(tahmin_bas)

    aylar = sorted({a for s in T["seri"].values() for a in s})
    tufe = {"aylar": aylar, "seri": {u: [T["seri"][u].get(a) for a in aylar] for u in U},
            "son": {u: {"donem": T["son"][u], "deger": T["seri"][u][T["son"][u]]} for u in U}, "ceyreklik_once": T.get("ceyreklik_once", {})}

    # Politika faizi (BIS): bölüm eski bir ham dosyada yoksa sayfa onsuz kurulur. Aylık dizi = ay sonu değeri
    POL = (V.get("politika") or {}).get("veri") or {}
    if POL and (set(POL) != set(U) or not POL.get("TUR")):
        raise RuntimeError("dunya: politika faizi verisi ülke listesiyle tutmuyor")
    pol_ay = sorted({a for v in POL.values() if v for a in v["aylik"]})
    politika_seri = {"aylar": pol_ay, "seri": {u: [POL[u]["aylik"].get(a) for a in pol_ay] if POL.get(u) else None for u in U}} if POL else None
    piyasa = {}
    for u in U:
        t10, t2 = P["t10"].get(u), P["t2"].get(u)
        k = P["kur"].get(U[u]["para"])
        pf = POL.get(u)
        if pf:      # değişimler baz puan; reel politika faizi = politika faizi − son yıllık enflasyon (bizim hesabımız)
            bp = lambda eski: None if eski is None else round((pf["deger"] - eski) * 100)
            pf = {"deger": pf["deger"], "tarih": pf["tarih"], "onceki": pf["onceki"], "ytd_bp": bp(pf["yilbasi"]), "yil_bp": bp(pf["yil_once"]),
                  "ecb": pf["ecb"], "reel": round(pf["deger"] - tufe["son"][u]["deger"], 1)}
        piyasa[u] = {"t10": t10, "t2": t2, "kur": k, "politika": pf,
                     "reel10": None if not t10 else round(t10["deger"] - tufe["son"][u]["deger"], 1)}

    # Kredi notları (elle): her not ölçekte tanınmalı; görünüm üç değerden biri
    notlar = {}
    for u in U:
        kayit = E["notlar"].get(u)
        if kayit is None:
            raise RuntimeError(f"dunya: {u} için kredi notu kaydı yok")
        notlar[u] = {}
        for kur in ("sp", "moodys", "fitch"):
            n = kayit.get(kur) or {}
            harf = n.get("not")
            sira = _not_sira(kur, harf)
            if harf is not None and sira is None:
                raise RuntimeError(f"dunya: {u} {kur} notu ölçekte yok: {harf}")
            if n.get("gorunum") not in (None, "pozitif", "durağan", "negatif"):
                raise RuntimeError(f"dunya: {u} {kur} görünümü tanınmıyor: {n.get('gorunum')}")
            notlar[u][kur] = {"not": harf, "sira": sira, "gorunum": n.get("gorunum"), "tarih": n.get("tarih"), "teyit": n.get("teyit"), "durum": n.get("durum")}

    asgari = {}
    for u in U:
        a = E["asgari_ucret"].get(u)
        if a is None:
            raise RuntimeError(f"dunya: {u} için asgari ücret kaydı yok")
        # Aylık dolar karşılığı: saatlik tutar ayda 173,33 saatle (haftada 40 saat), günlük tutar 30,4 günle aya çevrilir — bu çevrim TAHMİNdir
        carpan = {"aylık": 1, "saatlik": 40 * 52 / 12, "günlük": 30.4}
        usd = None
        if a.get("tutar") is not None:
            if a.get("donem") not in carpan or not (a["tutar"] > 0):
                raise RuntimeError(f"dunya: {u} asgari ücret dönemi ya da tutarı tanınmıyor")
            kur = 1.0 if a["para"] == "USD" else (P["kur"].get(a["para"]) or {}).get("deger")
            if kur:
                usd = round(a["tutar"] * carpan[a["donem"]] * (a.get("maas_sayisi") or 12) / 12 / kur)      # yılda 14 maaş ödeyen ülke: 12 aya yayılır
        asgari[u] = {k: a.get(k) for k in ("ulusal", "tutar", "para", "donem", "yururluk", "aciklama", "kaynak")}
        asgari[u].update(usd_aylik=usd, cevrim=a.get("donem") in ("saatlik", "günlük"), maas_sayisi=a.get("maas_sayisi"))

    # Özet: Türkiye'nin sayfadaki bütün ülkeler içindeki yeri (bu yılın IMF tahmini ve güncel veriler)
    i = yillar.index(min(max(datetime.now().year, yillar[0]), yillar[-1]))
    yil = yillar[i]

    def sira(deger, buyukten=True):      # Türkiye'nin sırası (1 = en büyük)
        d = sorted((v for v in deger.values() if v is not None), reverse=buyukten)
        return d.index(deger["TUR"]) + 1

    g = {k: {u: W["seri"][k][u][i] for u in U} for k, *_ in _DUNYA_GOST}
    enf = {u: tufe["son"][u]["deger"] for u in U}
    en_enf = max(enf, key=enf.get)
    t10 = {u: piyasa[u]["t10"]["deger"] for u in U if piyasa[u]["t10"]}
    N = len(kodlar)
    ozet = (f"Karşılaştırılan {N} ülke içinde Türkiye, {yil} IMF tahminine göre <b>{ht(g['gsyh']['TUR'] / 1000, 2)} trilyon USD</b> GSYH ile "
            f"<b>{sira(g['gsyh'])}.</b>, kişi başı <b>{ht(g['kisi']['TUR'], 0)} USD</b> ile {sira(g['kisi'])}. sırada. "
            f"Son yıllık enflasyonda <b>{sira(enf)}.</b> (%{ht(enf['TUR'])}; en yüksek {U[en_enf]['ad']} %{ht(enf[en_enf])}), "
            f"10 yıllık tahvil faizinde {len(t10)} ülke içinde <b>{sira(t10)}.</b> (%{ht(t10['TUR'], 2)}). "
            f"Kamu borcu/GSYH <b>%{ht(g['borc']['TUR'])}</b> ile en düşükten {sira(g['borc'], False)}., "
            f"büyüme tahmini %{ht(g['buyume']['TUR'])} ile {sira(g['buyume'])}. sırada.")
    gunc = lambda ad: V[ad]["guncelleme"]
    dump("dunya.json", {
        "updated": damga(), "ozet_html": ozet,
        "ulkeler": [{"kod": k, **U[k]} for k in kodlar], "yillar": yillar, "tahmin_bas": tahmin_bas, "weo_surum": weo_surum, "ozet_yil": yil,
        "gostergeler": [{"id": a, "ad": b, "birim": c, "ondalik": d} for a, b, c, d in _DUNYA_GOST],
        "seri": {k: W["seri"][k] for k, *_ in _DUNYA_GOST}, "tufe": tufe, "ticaret": TIC, "piyasa": piyasa, "politika": politika_seri,
        "notlar": notlar, "asgari": asgari, "elle_tarih": E.get("guncelleme"),
        "guncelleme": {"weo": gunc("weo"), "tufe": gunc("tufe"), "ticaret": gunc("ticaret"), "piyasa": gunc("piyasa"),
                       "politika": gunc("politika") if POL else None},
        "sira": {"adet": N, "gsyh": sira(g["gsyh"]), "kisi": sira(g["kisi"]), "enf": sira(enf), "t10": sira(t10), "t10_adet": len(t10),
                 "borc": sira(g["borc"], False), "buyume": sira(g["buyume"])}})


def locale_sira(ad):
    """Türkçe alfabe sırası için anahtar (Ç, Ğ, İ, Ö, Ş, Ü yerinde sıralansın)."""
    alfabe = "aAbBcCçÇdDeEfFgGğĞhHıIiİjJkKlLmMnNoOöÖpPqQrRsSşŞtTuUüÜvVwWxXyYzZ"
    return [alfabe.index(c) if c in alfabe else 999 for c in ad]


def build_ic_borc():
    """site/data/ic_borc.json — İç Borç Stoku (ic-borc.html). Ham veri: ic borc/ic_borc.json (ic_borc_fetch.py; HMB "Merkezi
    Yönetim İç Borç Stoku DİBS Listesi"). Tür tablosu, önceki yıl sonuyla karşılaştırma, yıllara göre bileşim, kâğıt listesi.
    Tutarlar yazılı (nominal) değerdir; hesap fetch betiğinde yapılır, burada yalnız sunuma dizilir."""
    fp = BASE / "ic borc" / "ic_borc.json"
    V = json.loads(fp.read_text(encoding="utf-8"))
    A = V["anlik"]
    if len(A) < 2:
        raise RuntimeError("ic_borc: karşılaştırma için en az iki tablo gerekir")
    son = A[-1]
    yil_sonlari = [t for t in A[:-1] if t["tarih"][:4] < son["tarih"][:4]]
    if not yil_sonlari:
        raise RuntimeError("ic_borc: önceki yıl sonu tablosu yok")
    ys = yil_sonlari[-1]                                  # önceki yıl sonu
    tr = lambda t: f"{t[8:10]}.{t[5:7]}.{t[:4]}"
    ys_tur = {x["id"]: x for x in ys["turler"]}
    GRUP = [("sabit", "Sabit faizli TL"), ("degisken", "Değişken faizli ve endeksli TL"), ("doviz", "Altın ve döviz cinsi"), ("diger", "Diğer")]
    gpay = lambda t, g: sum(x["pay"] for x in t["turler"] if x["grup"] == g)
    satirlar = sorted(son["turler"], key=lambda x: -x["stok"])
    tablo = [{"id": x["id"], "ad": x["ad"], "grup": x["grup"], "stok": x["stok"], "pay": x["pay"], "vade": x["vade"], "kagit": x["kagit"],
              "pay_ys": ys_tur.get(x["id"], {}).get("pay"), "stok_ys": ys_tur.get(x["id"], {}).get("stok")} for x in satirlar]
    biten = [{"ad": x["ad"], "pay_ys": x["pay"], "stok_ys": x["stok"]} for x in ys["turler"] if x["id"] not in {y["id"] for y in son["turler"]}]
    ilk2 = satirlar[:2]
    artis = son["toplam"] - ys["toplam"]
    buyuyen = max(tablo, key=lambda x: x["stok"] - (x["stok_ys"] or 0))
    ozet = (f"<b>{tr(son['tarih'])}</b> itibarıyla merkezi yönetim iç borç stoku yazılı değerle <b>{ht(son['toplam'] / 1000, 2)} trilyon TL</b>; "
            f"{son['kagit']} kâğıt, ortalama kalan vade <b>{ht(son['vade'], 2)} yıl</b>. Stokun <b>%{ht(gpay(son, 'sabit'))}</b>'i sabit faizli TL, "
            f"%{ht(gpay(son, 'degisken'))}'i değişken faizli ve endeksli TL, %{ht(gpay(son, 'doviz'))}'i altın ve döviz cinsi kâğıtlardan oluşuyor. "
            f"En büyük iki kalem {ilk2[0]['ad'].lower()} (%{ht(ilk2[0]['pay'])}) ve {ilk2[1]['ad']} (%{ht(ilk2[1]['pay'])}). "
            f"Stok {tr(ys['tarih'])} tarihinden beri {ht(artis)} milyar TL arttı; artışın {ht(buyuyen['stok'] - (buyuyen['stok_ys'] or 0))} milyar TL'si "
            f"{buyuyen['ad']} kaleminden geldi. Önümüzdeki 12 ayda stokun %{ht(son['yil12'])}'i itfa oluyor.")
    # Yıllara göre bileşim: her tür bir seri (o yıl yoksa 0). Sıra: son tablodaki büyüklük, ardından yalnız geçmişte görülenler.
    kimlikler, adlar = [], {}
    for t in [son] + A[::-1]:
        for x in sorted(t["turler"], key=lambda x: -x["stok"]):
            if x["id"] not in adlar:
                kimlikler.append(x["id"]); adlar[x["id"]] = x["ad"]
    seri = [{"id": k, "ad": adlar[k], "pay": [next((x["pay"] for x in t["turler"] if x["id"] == k), 0) for t in A],
             "stok": [next((x["stok"] for x in t["turler"] if x["id"] == k), 0) for t in A]} for k in kimlikler]
    tur_ad = {x["id"]: x["ad"] for x in son["turler"]}
    # Kimin elinde? (TCMB haftalık; ic borc/sahiplik.json — sahiplik_fetch.py). Pay = kesim / toplam DİBS stoku, yazılı değer.
    S = json.loads((BASE / "ic borc" / "sahiplik.json").read_text(encoding="utf-8"))
    st, sT = S["tarih"], S["toplam"]
    pay = lambda k: [round(100 * v / t, 3) for v, t in zip(S["kesim"][k], sT)]
    yb = max(i for i, t in enumerate(st) if t[:4] < st[-1][:4])      # önceki yılın son haftası
    kimde = sorted(({"ad": S["ad"][k], "stok": v[-1], "pay": round(100 * v[-1] / sT[-1], 2), "pay_ys": round(100 * v[yb] / sT[yb], 2),
                     "stok_ys": v[yb]} for k, v in S["kesim"].items()), key=lambda x: -x["stok"])
    yp, hp = pay("yurtdisi"), pay("hanehalki")
    ozet += (f" Sahiplik tarafında ({tr(st[-1])}, TCMB): yurt dışı yerleşiklerin payı <b>%{ht(yp[-1], 2)}</b>, hanehalkının payı "
             f"<b>%{ht(hp[-1], 2)}</b>; {tr(st[yb])} tarihinde sırasıyla %{ht(yp[yb], 2)} ve %{ht(hp[yb], 2)} idi.")
    sahiplik = {"tarih": st, "yurtdisi": yp, "hanehalki": hp, "son": st[-1], "ys": st[yb], "toplam": sT[-1],
                "sube": S["ek"]["yurtdisi_sube"][-1], "tablo": kimde}
    dump("ic_borc.json", {
        "updated": V.get("guncelleme") or mtime(fp), "ozet_html": ozet,
        "son": {"tarih": son["tarih"], "toplam": son["toplam"], "vade": son["vade"], "kagit": son["kagit"], "yil12": son["yil12"],
                "ys_tarih": ys["tarih"], "ys_toplam": ys["toplam"], "ys_vade": ys["vade"], "ys_kagit": ys["kagit"], "ys_yil12": ys["yil12"]},
        "sahiplik": sahiplik,
        "gruplar": [{"ad": ad, "pay": round(gpay(son, g), 2), "pay_ys": round(gpay(ys, g), 2)} for g, ad in GRUP if gpay(son, g) >= 0.05 or gpay(ys, g) >= 0.05],
        "tablo": tablo, "biten": biten,
        "yillar": {"tarih": [t["tarih"] for t in A], "toplam": [t["toplam"] for t in A], "vade": [t["vade"] for t in A],
                   "yil12": [t["yil12"] for t in A], "seri": seri},
        "kagitlar": [{"isin": k["isin"], "tur": tur_ad.get(k["tur"], k["tur"]), "itfa": k["itfa"], "stok": k["stok"]}
                     for k in sorted(V["kagitlar"], key=lambda k: (k["itfa"], k["isin"]))],
    })


def _rezerv_hesapla():
    """Rezerv modülünün ortak hesabı (rezerv sayfası + ana sayfa kartı). Birim: milyon USD.
    Günlük (analitik bilanço): brüt = A.1 Dış Varlıklar (ALTIN DAHİL — üstüne altın eklenmez);
    net rezerv = dış varlıklar − (dış yükümlülükler + kamu döviz mevduatı + bankalar döviz mevduatı);
    swap dövizi dış varlıklarda olduğundan "swap dahil". Haftalık (Cuma, resmî "Merkez Bankası
    Rezervleri" tablosu): altın / döviz / toplam. Swap hariç = aynı günkü net rezerv + likidite
    şablonu II.2+II.3 (negatif)."""
    fp = BASE / "net rezerv" / "net_rezerv.xlsx"
    r = pd.read_excel(fp, sheet_name="Gunluk")
    r["tarih"] = pd.to_datetime(r["tarih"])
    r = r.dropna(subset=["dis_varliklar", "net_ur"]).sort_values("tarih").reset_index(drop=True)
    L = r.iloc[-1]
    h = pd.read_excel(fp, sheet_name="Haftalik")
    h["tarih"] = pd.to_datetime(h["tarih"])
    h = h.dropna(subset=["toplam_resmi"]).sort_values("tarih").reset_index(drop=True)
    H = h.iloc[-1]
    rk = ["altin_resmi", "doviz_resmi", "toplam_resmi"]
    dH = (h.iloc[-1][rk] - h.iloc[-2][rk]) if len(h) > 1 else None

    def f(v):
        return None if v is None or pd.isna(v) else float(v)

    def ytd(df, kol, son):
        """Yıl başından beri değişim (milyar USD): önceki yıl sonu gözlemine göre, yoksa yılın ilk gözlemine."""
        yb = pd.Timestamp(son["tarih"].year, 1, 1)
        onceki = df[df["tarih"] < yb]
        taban = onceki.iloc[-1] if len(onceki) else df[df["tarih"] >= yb].iloc[0]
        return (float(son[kol]) - float(taban[kol])) / 1000

    # Haftalık (Cuma kapanışlı) değişimler — günlük seriler; son nokta devam eden haftadır
    w = r.set_index("tarih")[["dis_varliklar", "net_ur"]].resample("W-FRI").last().dropna(how="all")
    wd = w.diff()
    dW = wd.iloc[-1]

    # Günlük swap hariç net döviz pozisyonu (PCF/analist çerçevesi):
    #   net rezerv (analitik) − yurt içi swap stoku (EVDS TOTALSTOK alım − satım, günlük)
    #   − yabancı merkez bankası swapları (likidite tablosu II.2'den: −II.2 − yurt içi DÖVİZ swap stoku, URDL tarihleri arası sabit)
    # 30.11.2026 düzeltmesi: şablon altın karşılığı TL swaplarını II.2'de değil II.3'te gösterir (46 tabloda II.3 ≈ altın satım − alım
    # stoku; II.2 altın stoku değişirken sabit). Eski hesap toplam stoku (altın dahil) düşüyor, altın swapını yabancı merkez bankası
    # swapı gibi ikinci kez sayıyordu: 2025–2026'da swap hariç rakam 2–6 milyar USD düşük çıkıyordu.
    swap_g = None
    try:
        lk0 = pd.read_excel(BASE / "net rezerv" / "likidite.xlsx")
        lk0["tarih"] = pd.to_datetime(lk0["tarih"]); lk0 = lk0.dropna(subset=["swap_forward"]).sort_values("tarih")
        if "net_swap_doviz" not in r.columns:      # eskiden sessizce eski formüle dönülürdü (altın swapını iki kez sayar: 2–6 milyar USD düşük)
            raise RuntimeError("net_rezerv.xlsx'te net_swap_doviz kolonu yok")
        dv = "net_swap_doviz"
        nur_var = "nur" in r.columns and r["nur"].notna().any()      # resmî tanımlı NUR (net_rezerv_fetch.py; kamu döviz mevduatı düşülmez)
        rr = r[["tarih", "net_ur", "net_swap"] + ([dv] if dv != "net_swap" else []) + (["nur"] if nur_var else [])].copy()
        ik = pd.merge_asof(lk0[["tarih", "swap_forward"]], rr[["tarih", dv]], on="tarih")
        ik["ikili"] = -ik["swap_forward"] - ik[dv]
        rr = pd.merge_asof(rr, ik[["tarih", "ikili"]], on="tarih")
        rr["ikili"] = rr["ikili"].bfill().ffill()
        rr["swap_haric_g"] = rr["net_ur"] - rr["net_swap"] - rr["ikili"]
        # Piyasa tanımı (30.11.2026, kullanıcı isteği): TCMB'nin resmî Net Uluslararası Rezervi − aynı swaplar. Piyasa
        # bültenlerindeki "swap hariç net rezerv" budur (26.11.2026: 4,9; Bürümcekçi 5,0).
        if nur_var:
            rr["swap_haric_nur"] = rr["nur"] - rr["net_swap"] - rr["ikili"]
        r = r.merge(rr[["tarih", "ikili", "swap_haric_g"] + (["swap_haric_nur"] if nur_var else [])], on="tarih", how="left")
        L = r.iloc[-1]
        swap_g = {"son": f(L["swap_haric_g"]), "ikili": f(L["ikili"]), "yurtici": f(L["net_swap"])}
    except Exception as e:      # eskiden yalnız bir satır yazılır, sayfa ve ana sayfa kartı swap hariç rakamlar OLMADAN yayımlanırdı
        raise RuntimeError(f"günlük swap hariç seri üretilemedi ({type(e).__name__}: {e}) — rezerv paketi eski hâliyle kalır") from e

    # Swap hariç (likidite tablosu tarihli noktalar): II.2 + II.3 + aynı tarihli günlük net rezerv — tarihsel seri
    lk_seri = None
    try:
        lk = pd.read_excel(BASE / "net rezerv" / "likidite.xlsx")
        lk["tarih"] = pd.to_datetime(lk["tarih"])
        lk = lk.dropna(subset=["swap_toplam"]).sort_values("tarih")
        seri_t, seri_swap, seri_haric = [], [], []
        for _, Lk_ in lk.iterrows():
            es_ = r[r["tarih"] <= Lk_["tarih"]]
            if not len(es_):
                continue
            seri_t.append(Lk_["tarih"].strftime("%Y-%m-%d"))
            seri_swap.append(round(float(Lk_["swap_toplam"]), 0))
            seri_haric.append(round(float(es_.iloc[-1]["net_ur"]) + float(Lk_["swap_toplam"]), 0))
        if seri_t:
            lk_seri = {"tarih": seri_t, "swap_toplam": seri_swap, "swap_haric": seri_haric}
    except Exception as e:      # eskiden sessizce geçilir, sayfanın likidite tablosu bölümü boş yayımlanırdı
        raise RuntimeError(f"likidite tablosu serisi üretilemedi ({type(e).__name__}: {e}) — rezerv paketi eski hâliyle kalır") from e
    if lk_seri is None:
        raise RuntimeError("likidite.xlsx'te kullanılabilir kayıt yok — rezerv paketi eski hâliyle kalır")

    wg = None
    if swap_g is not None:
        wsg = r.set_index("tarih")["swap_haric_g"].resample("W-FRI").last().dropna()
        wg = {"d_hafta": f(wsg.diff().iloc[-1]) if len(wsg) > 1 else None, "ytd": ytd(r.dropna(subset=["swap_haric_g"]), "swap_haric_g", L)}
        swap_g.update(wg)
    swap_n = None      # piyasa tanımı: resmî NUR ve swap hariç hâli
    if "swap_haric_nur" in r.columns and pd.notna(L.get("swap_haric_nur")):
        wn = r.set_index("tarih")[["nur", "swap_haric_nur"]].resample("W-FRI").last().dropna()
        rn = r.dropna(subset=["swap_haric_nur"])
        swap_n = {"son": f(L["swap_haric_nur"]), "nur": f(L["nur"]),
                  "d_hafta": f(wn["swap_haric_nur"].diff().iloc[-1]) if len(wn) > 1 else None,
                  "d_nur": f(wn["nur"].diff().iloc[-1]) if len(wn) > 1 else None,
                  "ytd": ytd(rn, "swap_haric_nur", L), "ytd_nur": ytd(rn, "nur", L)}
    return {
        "fp": fp, "r": r, "h": h, "wd": wd, "swap_g": swap_g, "swap_n": swap_n,
        "tarih": L["tarih"], "brut": float(L["dis_varliklar"]), "net_ur": float(L["net_ur"]),
        "d_brut": f(dW["dis_varliklar"]), "d_net_ur": f(dW["net_ur"]),
        "ytd_net_ur": ytd(r, "net_ur", L),
        "resmi": {"tarih": H["tarih"], "altin": float(H["altin_resmi"]), "doviz": float(H["doviz_resmi"]),
                  "toplam": float(H["toplam_resmi"]),
                  "d_altin": None if dH is None else f(dH["altin_resmi"]),
                  "d_doviz": None if dH is None else f(dH["doviz_resmi"]),
                  "d_toplam": None if dH is None else f(dH["toplam_resmi"]),
                  "ytd_toplam": ytd(h, "toplam_resmi", H)},
        "likidite": lk_seri,
        "swap_haric": lk_seri["swap_haric"][-1] if lk_seri else None,
        "swap_toplam": lk_seri["swap_toplam"][-1] if lk_seri else None,
        "swap_tarih": pd.Timestamp(lk_seri["tarih"][-1]).strftime("%d.%m.%Y") if lk_seri else None,
    }


def _doviz_alim_tahmini(r, h):
    """TCMB net döviz alım/satım TAHMİNİ (aylık, milyar USD) — resmî veri DEĞİLDİR.
    Swap hariç net dış varlık (piyasada kullanılan çapasız tanım) = dış varlıklar − dış yükümlülükler − bankalar döviz mevduatı
      − yurt içi swap stoku − yabancı merkez bankası swapları (kamu döviz mevduatı düşülmez).
    Günlük tahmin = bu büyüklükteki değişim − altın fiyat etkisi; altın fiyat etkisi = önceki günün altın miktarı × fiyat değişimi.
    Altın miktarı = TCMB'nin KENDİ altını (Haftalık Vaziyet: toplam altın − bankaların, Hazine'nin ve diğerlerinin TCMB'deki altın
    hesapları; altin_miktar_fetch.py); haftalar arası doğrusal, son haftadan sonrası sabit. 25.12.2026 DÜZELTMESİ: eskiden TOPLAM
    altın rezervi kullanılıyordu; başkasına ait altının fiyat değişimi net rezervi etkilemez (karşısında aynı tutarda yükümlülük
    var), bu yüzden altın etkisi ~1,5 kat fazla, satış tahmini o kadar eksik çıkıyordu. Kendi altınla sonuçlar iki ayrı piyasa
    çalışmasıyla tutuyor (Mart 2026: −49 milyar USD; Mart–Aralık 2026 altın etkisi −25). Aynı gün FİYAT da düzeltildi: BİST
    kapanışı her Cuma TCMB'nin kendi değerleme fiyatına (Vaziyet'teki altın TL değeri ÷ gram) oturtulur.
    Fiyat: Borsa İstanbul altın kapanışı (USD/ons; altin_fiyat_fetch.py). Parite etkisi, Hazine işlemleri ve faiz geliri AYIKLANMAZ.
    Altın fiyatı dosyası yoksa (sınama ortamı) ya da bayatsa None döner — bölüm sayfada gizlenir, rezerv paketi etkilenmez."""
    fp = BASE / "net rezerv" / "altin_fiyat.xlsx"
    if not fp.exists():
        return None
    g = pd.read_excel(fp, sheet_name="Gunluk")
    g["tarih"] = pd.to_datetime(g["tarih"])
    p = g.dropna(subset=["fiyat"]).sort_values("tarih").set_index("tarih")["fiyat"]
    d = r.dropna(subset=["ikili"]).set_index("tarih")
    if not len(p) or (d.index.max() - p.index.max()).days > 12:
        print(f"  UYARI: altın fiyatı bayat ({p.index.max():%d.%m.%Y}) — net döviz alım tahmini bölümü üretilmedi")
        return None
    d = d[d.index >= p.index.min()]
    ndv = d["dis_varliklar"] - d["dis_yukumlulukler"] - d["banka_mevduati"] - d["net_swap"] - d["ikili"]
    fiyat = p.reindex(d.index, method="ffill")
    fm = BASE / "net rezerv" / "altin_miktar.xlsx"
    if not fm.exists():
        print("  UYARI: TCMB'nin kendi altın miktarı dosyası yok — net döviz alım tahmini bölümü üretilmedi")
        return None
    m = pd.read_excel(fm, sheet_name="Haftalik")
    m["tarih"] = pd.to_datetime(m["tarih"])
    ons_h = m.set_index("tarih")["kendi"] * 0.0321507                        # ton → milyon ons
    if (d.index.max() - ons_h.index.max()).days > 30:
        print(f"  UYARI: kendi altın miktarı bayat ({ons_h.index.max():%d.%m.%Y}) — net döviz alım tahmini bölümü üretilmedi")
        return None
    if ons_h.index.min() > d.index.min() + pd.Timedelta(days=10):
        raise ValueError("kendi altın miktarı dizisi tahmin döneminin başını kapsamıyor")
    if ons_h.isna().any() or not ons_h.between(3, 40).all():
        raise ValueError("kendi altın miktarı akıl dışı (3–40 milyon ons bekleniyordu)")
    ons = ons_h.reindex(ons_h.index.union(d.index)).interpolate("time").reindex(d.index).ffill().bfill()
    # Fiyat düzeltmesi (25.12.2026): BİST kapanışı Londra'ya göre değişen prim taşır; TCMB kendi değerleme fiyatını kullanır.
    # Her Cuma: oran = TCMB değerleme fiyatı (TL/ons ÷ o günün kuru) ÷ BİST kapanışı; haftalar arası doğrusal, sonrası sabit.
    mm = m.set_index("tarih")
    kur_c = d["usdtry"].reindex(mm.index, method="ffill")
    oran_h = ((mm["fiyat_tl_ons"] / kur_c) / p.reindex(mm.index, method="ffill")).dropna()
    oran_h = oran_h[oran_h.index >= d.index.min() - pd.Timedelta(days=10)]
    if not len(oran_h) or not oran_h.between(0.85, 1.15).all():
        raise ValueError("TCMB değerleme fiyatı / BİST fiyatı oranı akıl dışı (0,85–1,15 bekleniyordu)")
    fiyat = fiyat * oran_h.reindex(oran_h.index.union(d.index)).interpolate("time").reindex(d.index).ffill().bfill()
    etki = (ons.shift(1) * fiyat.diff())
    t = pd.DataFrame({"d_ndv": ndv.diff(), "altin": etki}).dropna()
    t["alim"] = t["d_ndv"] - t["altin"]
    ilk_ay = (t.index.min() + pd.offsets.MonthBegin(1)) if t.index.min().day > 5 else t.index.min().replace(day=1)
    t = t[t.index >= ilk_ay]
    a = t.resample("MS").sum() / 1000
    if len(a) < 12 or a.isna().any().any():
        raise ValueError("net döviz alım tahmini: aylık dizi eksik")
    if a["alim"].abs().max() > 90:
        raise ValueError(f"net döviz alım tahmini akıl dışı (bir ayda {a['alim'].abs().max():.0f} milyar USD)")
    son_gun = t.index.max()
    yil = a[a.index.year == son_gun.year]
    yv = lambda k: [round(float(v), 2) for v in a[k]]
    return {"ay": [x.strftime("%Y-%m") for x in a.index], "alim": yv("alim"), "altin": yv("altin"), "d_ndv": yv("d_ndv"),
            "son_gun": son_gun.strftime("%d.%m.%Y"),
            "yil": {"yil": int(son_gun.year), "alim": round(float(yil["alim"].sum()), 2), "altin": round(float(yil["altin"].sum()), 2),
                    "d_ndv": round(float(yil["d_ndv"].sum()), 2)},
            "son5": {"ilk_gun": t.index[-5].strftime("%d.%m.%Y"), "alim": round(float(t["alim"].iloc[-5:].sum()) / 1000, 2)},   # sabah bülteni
            # günlük ayrıştırma (milyar USD) — son iki takvim yılı: birikimli "satış etkisi / değerleme etkisi" ve günlük değişim grafikleri
            "gun": (lambda g: {"tarih": [x.strftime("%Y-%m-%d") for x in g.index], "alim": [round(float(v) / 1000, 3) for v in g["alim"]],
                               "altin": [round(float(v) / 1000, 3) for v in g["altin"]]})(t[t.index.year >= son_gun.year - 1]),
            "ndv_son": round(float(ndv.iloc[-1]) / 1000, 2), "ons_son": round(float(ons.iloc[-1]), 2)}


def build_rezerv():
    R = _rezerv_hesapla()
    fp, r, h, wd, rs = R["fp"], R["r"], R["h"], R["wd"], R["resmi"]
    m = lambda v: None if v is None else v / 1000

    yon = "artışla" if (R["d_net_ur"] or 0) >= 0 else "azalışla"
    ozet = (f"<b>{R['tarih'].strftime('%d.%m.%Y')}</b> itibarıyla TCMB'nin brüt rezervleri "
            f"(analitik bilanço dış varlıkları, altın dahil) <b>{ht(R['brut'] / 1000)} milyar USD</b> "
            f"(haftalık {ht(m(R['d_brut']), 1, True)}). "
            f"Resmî haftalık tablo ({rs['tarih'].strftime('%d.%m.%Y')}): toplam rezerv "
            f"<b>{ht(rs['toplam'] / 1000)} milyar USD</b> = altın {ht(rs['altin'] / 1000)} "
            f"(haftalık {ht(m(rs['d_altin']), 1, True)}) + döviz {ht(rs['doviz'] / 1000)} milyar USD "
            f"(haftalık {ht(m(rs['d_doviz']), 1, True)}). "
            f"<b>Net rezerv</b> (dış varlıklar − toplam döviz yükümlülükleri; swap dahil) bir önceki haftaya göre "
            f"<b>{ht(abs(R['d_net_ur'] or 0) / 1000)} milyar USD {yon} {ht(R['net_ur'] / 1000)} milyar USD</b> "
            f"seviyesinde; yıl başından beri {ht(R['ytd_net_ur'], 1, True)} milyar USD.")
    if R.get("swap_g") and R["swap_g"].get("son") is not None:
        sg = R["swap_g"]
        ozet += (f" <b>Swap hariç net döviz pozisyonu {ht(sg['son'] / 1000)} milyar USD</b> (günlük; haftalık "
                 f"{ht(m(sg.get('d_hafta')), 1, True)}, yıl başından beri {ht(sg.get('ytd'), 1, True)} milyar USD; "
                 f"yurt içi ve yabancı merkez bankası swap pozisyonu toplam {ht((sg['yurtici'] + sg['ikili']) / 1000, 1)} milyar USD düşülerek).")
    elif R["swap_haric"] is not None:
        ozet += (f" <b>Swap hariç net rezerv {ht(R['swap_haric'] / 1000)} milyar USD</b> "
                 f"({R['swap_tarih']} likidite tablosu; toplam swap/forward pozisyonu "
                 f"{ht(R['swap_toplam'] / 1000, 1)} milyar USD).")
    if R.get("swap_n"):
        sn = R["swap_n"]
        ozet += (f" Piyasada kullanılan tanımla (TCMB'nin resmî net uluslararası rezervi; kamu döviz mevduatı düşülmez) net rezerv "
                 f"{ht(sn['nur'] / 1000)} milyar USD, <b>swap hariç net rezerv {ht(sn['son'] / 1000)} milyar USD</b> "
                 f"(haftalık {ht(m(sn.get('d_hafta')), 1, True)}, yıl başından beri {ht(sn.get('ytd'), 1, True)} milyar USD).")

    dump("rezerv.json", {
        "updated": mtime(fp),
        "ozet_html": ozet,
        "son": {"tarih": R["tarih"].strftime("%d.%m.%Y"),
                "brut": R["brut"], "net_ur": R["net_ur"],
                "d_brut": R["d_brut"], "d_net_ur": R["d_net_ur"], "ytd_net_ur": R["ytd_net_ur"],
                "resmi": dict(rs, tarih=rs["tarih"].strftime("%d.%m.%Y")),
                "swap_haric": R["swap_haric"], "swap_tarih": R["swap_tarih"],
                "swap_toplam": R["swap_toplam"], "swap_g": R.get("swap_g"), "swap_n": R.get("swap_n")},
        "seri": {
            "tarih": [t.strftime("%Y-%m-%d") for t in r["tarih"]],
            "brut": col(r, "dis_varliklar", 0),
            "net_ur": col(r, "net_ur", 0),
            "swap_haric_g": col(r, "swap_haric_g", 0) if "swap_haric_g" in r.columns else None,
            "nur": col(r, "nur", 0) if R.get("swap_n") else None,                              # resmî tanımlı NUR (günlüğe taşınmış)
            "swap_haric_nur": col(r, "swap_haric_nur", 0) if R.get("swap_n") else None,        # piyasa tanımıyla swap hariç
            "swap_yurtici": col(r, "net_swap", 0),
            "net_yi": col(r, "net_rezerv_swap_haric", 0),      # net rezerv − yalnız yurt içi banka swapları (yabancı MB swapı düşülmez)
        },
        "resmi": {
            "tarih": [t.strftime("%Y-%m-%d") for t in h["tarih"]],
            "altin": col(h, "altin_resmi", 0),
            "doviz": col(h, "doviz_resmi", 0),
            "toplam": col(h, "toplam_resmi", 0),
        },
        "haftalik": {
            "tarih": [t.strftime("%Y-%m-%d") for t in wd.index],
            "net_ur_d": [None if pd.isna(v) else round(float(v), 0) for v in wd["net_ur"]],
        },
        "likidite": R["likidite"],
        "alim": _doviz_alim_tahmini(r, h),      # TAHMİN (aylık net döviz alım/satım); altın fiyatı dosyası yoksa None
    })

def build_rezerv_ozet():
    """site/data/rezerv_ozet.json — rezerv sayfasındaki "Rezerv, Mevduat ve Likidite: Ay Sonları" tablosu ve Cuma günü gönderilen Excel.
    Üç paketten okur (rezerv, dolarizasyon, tcmb_faiz — bu yüzden onlardan SONRA kurulur): YP mevduat (BDDK, milyar USD),
    net rezerv yurt içi swap hariç (milyar USD), TCMB net fonlaması (APİ, milyar TL). Satırlar: önceki yıl sonu, bu yılın ay sonları
    (her serinin o aydaki SON gözlemi), son iki hafta (üç serinin de verisi olan son gün ve bir hafta öncesi), yılbaşından beri değişim."""
    oku = lambda ad: json.loads((DATA / ad).read_text(encoding="utf-8"))
    rz, dz, fz = oku("rezerv.json"), oku("dolarizasyon.json"), oku("tcmb_faiz.json")
    S = {"dth": pd.Series(dz["mevduat"]["yp_usd"], index=pd.to_datetime(dz["mevduat"]["tarih"])),
         "rez": pd.Series(rz["seri"]["net_yi"], index=pd.to_datetime(rz["seri"]["tarih"])) / 1000,
         "api": pd.Series(fz["gunluk"]["net_fonlama"], index=pd.to_datetime(fz["gunluk"]["tarih"]))}
    S = {k: v.dropna().sort_index() for k, v in S.items()}
    if any(len(v) < 50 for v in S.values()):
        raise RuntimeError("rezerv özeti: serilerden biri çok kısa")
    son = min(v.index.max() for v in S.values())                 # üç serinin de verisi olan son gün
    yil = int(son.year)
    if any(v[v.index.year == yil - 1].empty for v in S.values()):
        raise RuntimeError("rezerv özeti: önceki yıl sonu verisi yok")
    def satir(ad, sec, tur):
        d = {"ad": ad, "tur": tur, "t": {}}
        for k, v in S.items():
            x = sec(v)
            if x.empty:
                d[k] = None
            else:
                d[k], d["t"][k] = round(float(x.iloc[-1]), 2), x.index[-1].strftime("%d.%m.%Y")
        return d
    AY = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
    rows = [satir(f"{yil - 1} sonu", lambda v: v[v.index.year == yil - 1], "baz")]
    for m in range(1, son.month):
        rows.append(satir(f"{AY[m - 1]} {yil}", lambda v, m=m: v[(v.index.year == yil) & (v.index.month == m)], "ay"))
    onceki = son - pd.Timedelta(days=7)
    rows.append(satir(onceki.strftime("%d.%m.%Y"), lambda v: v[v.index <= onceki], "hafta"))
    rows.append(satir(son.strftime("%d.%m.%Y"), lambda v: v[v.index <= son], "hafta"))
    if any(r_[k] is None for r_ in rows for k in S):
        raise RuntimeError("rezerv özeti: tabloda boş hücre var")
    dump("rezerv_ozet.json", {"updated": damga(), "yil": yil, "son": son.strftime("%d.%m.%Y"), "satirlar": rows,
                              "degisim": {k: round(rows[-1][k] - rows[0][k], 2) for k in S}})


def build_kredi():
    fp = BASE / "kredi mevduat" / "kredi_mevduat.xlsx"
    ka = pd.read_excel(fp, sheet_name="Kredi_Akim")
    ka["tarih"] = pd.to_datetime(ka["tarih"])
    ka = ka.sort_values("tarih").reset_index(drop=True)
    L, P = ka.iloc[-1], ka.iloc[-5]
    d4 = {k: float(L[c] - P[c]) for k, c in
          [("ihtiyac", "İhtiyaç Kredisi"), ("tasit", "Taşıt Kredisi"),
           ("konut", "Konut Kredisi"), ("ticari", "Ticari Krediler")]}
    wi = "geriledi" if d4["ihtiyac"] < 0 else "yükseldi"
    wk = "yükseldi" if d4["konut"] > 0 else "geriledi"

    # Stok (portföy ortalaması) faizleri — aylık
    ks = pd.read_excel(fp, sheet_name="Kredi_Stok")
    ks["tarih"] = pd.to_datetime(ks["tarih"])
    ks = ks.sort_values("tarih").reset_index(drop=True)
    Ls = ks.iloc[-1]
    AYLAR_TR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
                "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
    stok_donem = f"{AYLAR_TR[Ls['tarih'].month - 1]} {Ls['tarih'].year}"

    ozet = (f"<b>{L['tarih'].strftime('%d.%m.%Y')}</b> haftası yeni kredi faizleri (akım, yıllık bileşik): "
            f"İhtiyaç <b>%{ht(L['İhtiyaç Kredisi'], 2)}</b>, Konut %{ht(L['Konut Kredisi'], 2)}, "
            f"Taşıt %{ht(L['Taşıt Kredisi'], 2)}, Ticari %{ht(L['Ticari Krediler'], 2)}. "
            f"Son 4 haftada ihtiyaç kredisi faizi <b>{ht(abs(d4['ihtiyac']), 2)} puan {wi}</b>, "
            f"konut {ht(abs(d4['konut']), 2)} puan {wk}. "
            f"Stokta ({stok_donem}, portföy ortalaması) ihtiyaç %{ht(Ls['İhtiyaç Kredisi'], 2)}, "
            f"konut %{ht(Ls['Konut Kredisi'], 2)} — akım/stok makası kredi yeniden "
            f"fiyatlamasının yönünü gösterir.")
    dump("kredi.json", {
        "updated": mtime(fp),
        "ozet_html": ozet,
        "son": {"tarih": L["tarih"].strftime("%d.%m.%Y"),
                "ihtiyac": float(L["İhtiyaç Kredisi"]), "tasit": float(L["Taşıt Kredisi"]),
                "konut": float(L["Konut Kredisi"]), "ticari": float(L["Ticari Krediler"]), "d4": d4},
        "seri": {
            "tarih": [t.strftime("%Y-%m-%d") for t in ka["tarih"]],
            "ihtiyac": col(ka, "İhtiyaç Kredisi", 2), "tasit": col(ka, "Taşıt Kredisi", 2),
            "konut": col(ka, "Konut Kredisi", 2), "ticari": col(ka, "Ticari Krediler", 2),
            "ticari_usd": col(ka, "Ticari Krediler (USD)", 2),
            "ticari_eur": col(ka, "Ticari Krediler (EUR)", 2),
        },
        "stok_donem": stok_donem,
        "stok": {
            "tarih": [t.strftime("%Y-%m-%d") for t in ks["tarih"]],
            "ihtiyac": col(ks, "İhtiyaç Kredisi", 2),
            "ihtiyac_kmh": col(ks, "İhtiyaç Kredisi (KMH Dahil)", 2),
            "tasit": col(ks, "Taşıt Kredisi", 2), "konut": col(ks, "Konut Kredisi", 2),
            "ticari": col(ks, "Ticari Krediler", 2),
            "ticari_usd": col(ks, "Ticari Krediler (USD)", 2),
            "ticari_eur": col(ks, "Ticari Krediler (EUR)", 2),
        },
    })


def build_mevduat():
    fp = BASE / "kredi mevduat" / "kredi_mevduat.xlsx"
    ma = pd.read_excel(fp, sheet_name="Mevduat_Akim")
    ma["tarih"] = pd.to_datetime(ma["tarih"])
    ma = ma.sort_values("tarih").reset_index(drop=True)
    L = ma.iloc[-1]
    dt_ = float(L["Toplam"] - ma.iloc[-5]["Toplam"])
    if abs(dt_) < 0.10:
        ek = "Son 4 haftada büyük ölçüde <b>yatay</b> seyretti."
    else:
        w = "yükseldi" if dt_ > 0 else "geriledi"
        ek = f"Son 4 haftada toplam mevduat faizi <b>{ht(abs(dt_), 2)} puan {w}</b>."
    # Stok (portföy ortalaması) mevduat faizleri — aylık, para birimi bazında vade kırılımı
    ms = pd.read_excel(fp, sheet_name="Mevduat_Stok")
    ms["tarih"] = pd.to_datetime(ms["tarih"])
    ms = ms.sort_values("tarih").reset_index(drop=True)
    Ls = ms.iloc[-1]
    AYLAR_TR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
                "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
    stok_donem = f"{AYLAR_TR[Ls['tarih'].month - 1]} {Ls['tarih'].year}"

    def stok_grup(ek_ad):
        s = f" ({ek_ad})" if ek_ad else ""
        return {
            "v1ay": col(ms, "1 Aya Kadar Vadeli" + s, 2), "v3ay": col(ms, "3 Aya Kadar Vadeli" + s, 2),
            "v6ay": col(ms, "6 Aya Kadar Vadeli" + s, 2), "v1yil": col(ms, "1 Yıla Kadar Vadeli" + s, 2),
            "uzun": col(ms, "1 Yıl ve Daha Uzun Vadeli" + s, 2),
            "toplam": col(ms, "Toplam (Vadesiz Mevduat Hariç)" + s, 2),
        }

    ozet = (f"<b>{L['tarih'].strftime('%d.%m.%Y')}</b> haftası TL mevduat faizi toplam "
            f"<b>%{ht(L['Toplam'], 2)}</b>; 1 aya kadar %{ht(L['1 Aya Kadar Vadeli'], 2)}, "
            f"3 aya kadar %{ht(L['3 Aya Kadar Vadeli'], 2)}, 1 yıla kadar %{ht(L['1 Yıla Kadar Vadeli'], 2)}. {ek} "
            f"Stokta ({stok_donem}, portföy ortalaması) TL %{ht(Ls['Toplam (Vadesiz Mevduat Hariç)'], 2)}, "
            f"USD %{ht(Ls['Toplam (Vadesiz Mevduat Hariç) (USD)'], 2)}, "
            f"EUR %{ht(Ls['Toplam (Vadesiz Mevduat Hariç) (EUR)'], 2)}.")
    dump("mevduat.json", {
        "updated": mtime(fp),
        "ozet_html": ozet,
        "son": {"tarih": L["tarih"].strftime("%d.%m.%Y"), "toplam": float(L["Toplam"]),
                "v1ay": float(L["1 Aya Kadar Vadeli"]), "v3ay": float(L["3 Aya Kadar Vadeli"]),
                "v1yil": float(L["1 Yıla Kadar Vadeli"]), "d4": dt_},
        "seri": {
            "tarih": [t.strftime("%Y-%m-%d") for t in ma["tarih"]],
            "v1ay": col(ma, "1 Aya Kadar Vadeli", 2), "v3ay": col(ma, "3 Aya Kadar Vadeli", 2),
            "v6ay": col(ma, "6 Aya Kadar Vadeli", 2), "v1yil": col(ma, "1 Yıla Kadar Vadeli", 2),
            "uzun": col(ma, "1 Yıl ve Daha Uzun Vadeli", 2), "toplam": col(ma, "Toplam", 2),
            "toplam_usd": col(ma, "Toplam (USD)", 2), "toplam_eur": col(ma, "Toplam (EUR)", 2),
        },
        "stok_donem": stok_donem,
        "stok": {
            "tarih": [t.strftime("%Y-%m-%d") for t in ms["tarih"]],
            "tl": stok_grup(""), "usd": stok_grup("USD"), "eur": stok_grup("EUR"),
        },
    })


def build_cari():
    fp = BASE / "cari acik" / "cari_acik_son.xlsx"
    c = pd.read_excel(fp)
    ccol = [x for x in c.columns if "Cari" in str(x)][0]
    fcol = [x for x in c.columns if "Finans" in str(x)][0]
    ncol = [x for x in c.columns if "Hata" in str(x)][0]
    c["cari_4c"] = c[ccol].rolling(4).sum()
    L = c.iloc[-1]
    last4 = float(L["cari_4c"])
    prev4 = float(c[ccol].iloc[-8:-4].sum()) if len(c) >= 8 else None
    kel = "açık" if last4 < 0 else "fazla"
    ek = ""
    if prev4 is not None:
        yon2 = "genişledi" if abs(last4) > abs(prev4) else "daraldı"
        ek = f"; bir yıl öncesine göre {yon2}"
    ozet = (f"Son dönem (<b>{L['Tarih']}</b>) cari işlemler dengesi <b>{ht(L[ccol], 0)} milyon USD</b>. "
            f"Son dört çeyreğin (12 aylık) toplamı <b>{ht(abs(last4) / 1000)} milyar USD {kel}</b>{ek}. "
            f"Finans hesabı {ht(L[fcol], 0)}, net hata &amp; noksan {ht(L[ncol], 0)} milyon USD.")
    # Ödemeler dengesi kırılım tablosu (aylık; hiyerarşik satırlar)
    odm = None
    try:
        ofp = BASE / "cari acik" / "odemeler_dengesi_tablo.xlsx"
        od = pd.read_excel(ofp, sheet_name=0)
        deger_kolonlari = [x for x in od.columns if x not in ("Kalem", "_level")]
        odm = {
            "updated": mtime(ofp),
            "cols": [str(x) for x in deger_kolonlari],
            "rows": [{"k": str(r["Kalem"]),
                      "lv": int(r["_level"]) if pd.notna(r["_level"]) else 0,
                      "v": [None if pd.isna(r[c]) else float(r[c]) for c in deger_kolonlari]}
                     for _, r in od.iterrows()],
        }
    except Exception as e:      # eskiden sessizce geçilir, sayfa ödemeler dengesi tablosu OLMADAN yayımlanırdı
        raise RuntimeError(f"ödemeler dengesi tablosu okunamadı ({type(e).__name__}: {e}) — cari paketi eski hâliyle kalır") from e

    # Bileşenler: altın / enerji / diğer — 12 aylık toplam, GSYH'ye oran (Moody's görünümü)
    bilesen = None
    try:
        bfp = BASE / "cari acik" / "cari_bilesen.xlsx"
        b = pd.read_excel(bfp, sheet_name="Aylik"); b["tarih"] = pd.to_datetime(b["tarih"])
        b = b.sort_values("tarih"); b2 = b[b["tarih"] >= "2016-01-01"]
        bL = b.dropna(subset=["cari_gsyh"]).iloc[-1]
        bilesen = {
            "son_ay": f"{AY[bL['tarih'].month]} {bL['tarih'].year}",
            "son_cari_12": round(float(bL["cari_12"]), 1), "gsyh_4c": round(float(bL["gsyh_4c_usd"]), 0),
            "oran": {k: round(float(bL[k + "_gsyh"]), 2) for k in ["cari", "altin", "enerji", "diger"]},
            "tarih": [t.strftime("%Y-%m-%d") for t in b2["tarih"]],
            **{k + "_gsyh": col(b2, k + "_gsyh", 2) for k in ["cari", "altin", "enerji", "diger"]},
            **{k + "_12": col(b2, k + "_12", 1) for k in ["cari", "altin", "enerji", "diger"]},
        }
        ozet += (f" 12 aylık cari denge <b>{ht(bL['cari_12'])} milyar USD</b> = GSYH'nin "
                 f"<b>%{ht(bL['cari_gsyh'])}</b> ({bilesen['son_ay']}); bileşenler: altın "
                 f"%{ht(bL['altin_gsyh'])}, enerji %{ht(bL['enerji_gsyh'])}, altın ve enerji hariç "
                 f"%{ht(bL['diger_gsyh'])}.")
    except Exception as e:      # eskiden yalnız bir satır yazılır, sayfa GSYH'ye oran bölümü ve özet cümlesi OLMADAN yayımlanırdı
        raise RuntimeError(f"cari bileşenleri üretilemedi ({type(e).__name__}: {e}) — cari paketi eski hâliyle kalır") from e
    # Kalan vadeye göre kısa vadeli dış borç (vadesine ≤ 1 yıl kalan), kesimlere göre — TCMB aylık
    kvdb = None
    dfp = BASE / "cari acik" / "dis_borc.xlsx"
    if dfp.exists():
        try:
            d = pd.read_excel(dfp, sheet_name="Aylik"); d["tarih"] = pd.to_datetime(d["tarih"]); d = d.sort_values("tarih")
            kes = ["mb", "hukumet", "banka", "diger", "toplam"]
            if d[kes].isna().any().any() or ((d["toplam"] - d[kes[:4]].sum(axis=1)).abs() > 3).any():
                raise ValueError("boş hücre ya da toplam ≠ kesimlerin toplamı")
            dL = d.iloc[-1]; d12 = d.iloc[-13] if len(d) > 12 else None
            kvdb = {
                "son_ay": f"{AY[dL['tarih'].month]} {dL['tarih'].year}",
                "son": {k: round(float(dL[k]) / 1000, 1) for k in kes},
                "yil_once": None if d12 is None else round(float(d12["toplam"]) / 1000, 1),
                "tarih": [t.strftime("%Y-%m-%d") for t in d["tarih"]],
                **{k: [round(float(v) / 1000, 2) for v in d[k]] for k in kes},
            }
            ozet += (f" Vadesine bir yıl ya da daha az kalmış dış borç <b>{ht(kvdb['son']['toplam'])} milyar USD</b> "
                     f"({kvdb['son_ay']}; bankalar {ht(kvdb['son']['banka'])}, diğer sektörler {ht(kvdb['son']['diger'])}).")
        except Exception as e:
            raise RuntimeError(f"kısa vadeli dış borç verisi okunamadı ({type(e).__name__}: {e}) — cari paketi eski hâliyle kalır") from e
    else:
        print("  ~ dis_borc.xlsx yok — kısa vadeli dış borç bölümü olmadan devam")
    # Döviz ihtiyacı (cari denge + banka dışı yerleşiklerin yurt dışı varlık edinimi + net hata noksan) ve uzun vadeli
    # dış kredi çevirme oranı — TCMB ödemeler dengesi, aylık; hepsi 12 aylık toplam. İşaret: eksi = döviz çıkışı.
    ihtiyac = None
    ffp = BASE / "cari acik" / "finans_hesabi.xlsx"
    if ffp.exists():
        try:
            f = pd.read_excel(ffp, sheet_name="Aylik"); f["tarih"] = pd.to_datetime(f["tarih"]); f = f.sort_values("tarih").reset_index(drop=True)
            kal = ["cari", "nhn", "pv_toplam", "pv_banka", "mevduat", "gayrimenkul", "kripto", "bk_kul", "bk_odeme", "ds_kul", "ds_odeme"]
            if f[kal].isna().any().any() or len(f) != len(pd.date_range(f["tarih"].min(), f["tarih"].max(), freq="MS")):
                raise ValueError("boş hücre ya da kesintili aylık dizi")
            if bilesen is None or f["tarih"].max().strftime("%Y-%m-%d") != bilesen["tarih"][-1]:
                raise ValueError("son ay cari bileşenleri tablosuyla aynı değil")
            g = pd.DataFrame({"tarih": f["tarih"], "cari": f["cari"], "nhn": f["nhn"],
                              "menkul": -(f["pv_toplam"] - f["pv_banka"]),           # banka dışı kesimin yurt dışı menkul kıymet alımı
                              "diger": -f["mevduat"] - f["gayrimenkul"] + f["kripto"]})   # yurt dışı mevduat + gayrimenkul + kripto varlık
            g["yurtdisi"] = g["menkul"] + g["diger"]; g["toplam"] = g["cari"] + g["yurtdisi"] + g["nhn"]
            y = (g.set_index("tarih").rolling(12).sum() / 1000).dropna()
            if abs(float(y["cari"].iloc[-1]) - bilesen["son_cari_12"]) > 0.15:
                raise ValueError("12 aylık cari denge cari bileşenleri tablosuyla tutmuyor")
            r = f.set_index("tarih")[["bk_kul", "bk_odeme", "ds_kul", "ds_odeme"]].rolling(12).sum().dropna()
            if (r[["bk_odeme", "ds_odeme"]] <= 0).any().any():
                raise ValueError("12 aylık geri ödeme sıfır ya da eksi")
            y["bk_cevirme"] = 100 * r["bk_kul"] / r["bk_odeme"]; y["ds_cevirme"] = 100 * r["ds_kul"] / r["ds_odeme"]
            gs = b.set_index("tarih")["gsyh_4c_usd"].reindex(y.index)
            y["toplam_gsyh"] = 100 * y["toplam"] / gs
            y = y[y.index >= "2016-01-01"]; yL = y.iloc[-1]
            if pd.isna(yL["toplam_gsyh"]):
                raise ValueError("son ay için GSYH yok")
            ihtiyac = {
                "son_ay": f"{AY[y.index[-1].month]} {y.index[-1].year}",
                "son": {k: round(float(yL[k]), 1) for k in ["cari", "menkul", "diger", "yurtdisi", "nhn", "toplam", "toplam_gsyh"]},
                "cevirme": {"banka": round(float(yL["bk_cevirme"])), "diger": round(float(yL["ds_cevirme"]))},
                "tarih": [t.strftime("%Y-%m-%d") for t in y.index],
                **{k: [round(float(v), 2) for v in y[k]] for k in ["cari", "menkul", "diger", "nhn", "toplam"]},
                "toplam_gsyh": [None if pd.isna(v) else round(float(v), 2) for v in y["toplam_gsyh"]],
                "bk_cevirme": [round(float(v), 1) for v in y["bk_cevirme"]], "ds_cevirme": [round(float(v), 1) for v in y["ds_cevirme"]],
            }
            ozet += (f" Cari dengeye banka dışı yerleşiklerin yurt dışı varlık edinimi ({ht(-yL['yurtdisi'])} milyar USD) ve net hata "
                     f"noksan ({ht(yL['nhn'])}) eklendiğinde 12 aylık toplam <b>{ht(yL['toplam'])} milyar USD</b>, GSYH'nin "
                     f"%{ht(yL['toplam_gsyh'])} ({ihtiyac['son_ay']}). Uzun vadeli dış kredi çevirme oranı bankalarda "
                     f"%{ihtiyac['cevirme']['banka']}, diğer sektörlerde %{ihtiyac['cevirme']['diger']}.")
        except Exception as e:
            raise RuntimeError(f"finans hesabı kalemleri okunamadı ({type(e).__name__}: {e}) — cari paketi eski hâliyle kalır") from e
    else:
        print("  ~ finans_hesabi.xlsx yok — döviz ihtiyacı ve kredi çevirme bölümleri olmadan devam")
    dump("cari.json", {
        "updated": mtime(fp),
        "ozet_html": ozet,
        "son": {"donem": str(L["Tarih"]), "cari": float(L[ccol]), "finans": float(L[fcol]),
                "nhn": float(L[ncol]), "yillik": last4},
        "seri": {
            "ceyrek": [str(x) for x in c["Tarih"]],
            "cari": col(c, ccol, 0), "finans": col(c, fcol, 0), "nhn": col(c, ncol, 0),
            "cari_4c": col(c, "cari_4c", 0),
        },
        "odm": odm,
        "bilesen": bilesen,
        "kvdb": kvdb,
        "ihtiyac": ihtiyac,
    })


def _wavg(vals, weights):
    """Ağırlıklı ortalama (NaN'ler atlanır)."""
    m = vals.notna() & weights.notna() & (weights > 0)
    if not m.any():
        return None
    return float((vals[m] * weights[m]).sum() / weights[m].sum())


def _hazine_tarih(col):
    """Hazine Excel'indeki karışık tarih kolonu: bir kısmı 'GG.AA.YYYY' metni,
    bir kısmı Excel seri numarası (float). İkisini de çözer."""
    s_metin = pd.to_datetime(col.where(col.map(lambda x: isinstance(x, str))),
                             format="%d.%m.%Y", errors="coerce")
    # Seri numarası yolu yalnız gerçekten sayı olan hücrelere uygulanır: boş (NaN) hücreler dönüştürülürken pandas ara sıra
    # "overflow encountered in multiply" veriyordu (hazine paketinin aralıklı düşmesinin nedeni).
    sayi = pd.to_numeric(col, errors="coerce")
    gecerli = sayi.notna() & sayi.between(1, 200000)
    s_seri = pd.Series(pd.NaT, index=col.index, dtype="datetime64[ns]")
    if gecerli.any():
        s_seri.loc[gecerli] = pd.to_datetime(sayi[gecerli].astype("float64"), unit="D", origin="1899-12-30")
    return s_metin.fillna(s_seri)


def _hazine_yukle():
    """'Tüm İhaleler' sayfasını analize hazır döndürür: (dosya yolu, DataFrame).

    - Valör tarihi çözülür; tutar/faiz kolonları float64'e çevrilir (Bin TL ölçekli tutarlar
      int64 kalırsa uç çarpımlarda taşma uyarısı istisnaya dönüşebiliyor — 21.08.2026'da yaşandı).
    - TL kira sertifikaları ihaleyle değil doğrudan satışla ihraç edilir: HMB dosyasında tutar
      yalnız "İhale Kabul Edilen Tutar" altında gelir, "Toplam Satış" boştur. Stok/itfa/yıllık
      görünümlerde eksik kalmasınlar diye toplam satış oradan doldurulur; ortada ihale olmadığından
      kabul tutarı boşaltılır (talep/karşılama istatistiğine girmesin). `_ds` = doğrudan satış.
    """
    fp = BASE / "hazine ihale " / "hazine_ihale_verileri.xlsx"
    df = pd.read_excel(fp, sheet_name="Tüm İhaleler", header=[0, 1])
    df.columns = [" / ".join(str(x) for x in c) for c in df.columns]
    C_VAL = "Genel Bilgiler / Valör Tarihi"
    C_NET, C_NOM = "Toplam Satış / Net (Bin TL)", "Toplam Satış / Nominal (Bin TL)"
    C_KABUL = "İhale Kabul Edilen Tutar / Nominal (Bin TL)"
    C_KABUL_NET = "İhale Kabul Edilen Tutar / Net (Bin TL)"
    df[C_VAL] = _hazine_tarih(df[C_VAL])
    df = df.dropna(subset=[C_VAL]).sort_values(C_VAL).reset_index(drop=True)
    for c in [C_NET, C_NOM, C_KABUL, C_KABUL_NET,
              "Kabul Edilen Faiz (%) / Ort. Yıllık Bileşik",
              "Teklif Edilen Tutar / Nominal (Bin TL)",
              "Rek. Olmayan Teklif - Kamu / Net (Bin TL)"]:
        df[c] = pd.to_numeric(df[c], errors="coerce").astype("float64")
    ds = df["Genel Bilgiler / Senet Türü"].astype(str).str.contains("Kira", na=False) & df[C_NET].isna()
    df.loc[ds, C_NET] = df.loc[ds, C_KABUL_NET]
    df.loc[ds, C_NOM] = df.loc[ds, C_KABUL]
    df.loc[ds, C_KABUL] = float("nan")
    df["_ds"] = ds
    return fp, df


def build_hazine():
    fp, df = _hazine_yukle()
    C_VAL = "Genel Bilgiler / Valör Tarihi"
    C_TUR = "Genel Bilgiler / Senet Türü"
    C_NET = "Toplam Satış / Net (Bin TL)"
    C_NOM = "Toplam Satış / Nominal (Bin TL)"
    C_FAIZ = "Kabul Edilen Faiz (%) / Ort. Yıllık Bileşik"
    C_TEKLIF = "Teklif Edilen Tutar / Nominal (Bin TL)"
    C_KABUL = "İhale Kabul Edilen Tutar / Nominal (Bin TL)"

    L_t = df[C_VAL].max()
    cy = int(L_t.year)
    ytd = df[df[C_VAL].dt.year == cy]
    ytd_satis = float(ytd[C_NET].sum()) / 1e6          # Bin TL -> Milyar TL
    son3ay = df[df[C_VAL] >= L_t - pd.DateOffset(months=3)]
    faiz3 = _wavg(son3ay[C_FAIZ], son3ay[C_NOM])
    n_ds = int(ytd["_ds"].sum())
    ozet = (f"<b>{L_t.strftime('%d.%m.%Y')}</b> itibarıyla {cy} yılında Hazine'nin TL cinsi iç "
            f"borçlanmasında toplam <b>{ht(ytd_satis)} milyar TL</b> (net) satış yapıldı "
            f"({len(ytd) - n_ds} ihale"
            + (f" + {n_ds} kira sertifikası doğrudan satışı" if n_ds else "") +
            f"). Son 3 ayın satış ağırlıklı ortalama yıllık bileşik faizi <b>%{ht(faiz3, 2)}</b>.")

    # Aylık seriler
    ayg = df.groupby(df[C_VAL].dt.to_period("M"))
    aylik = pd.DataFrame({
        "satis": ayg[C_NET].sum() / 1e6,
        "teklif": ayg[C_TEKLIF].sum(),
        "kabul": ayg[C_KABUL].sum(),
    })
    aylik["faiz"] = ayg.apply(lambda g: _wavg(g[C_FAIZ], g[C_NOM]))
    aylik["bid_cover"] = (aylik["teklif"] / aylik["kabul"]).where(aylik["kabul"] > 0)
    aylik.index = aylik.index.to_timestamp()

    # Yıllık senet türü dağılımı (son 6 yıl, Milyar TL)
    # Bu adlar değişirse kontrol/saglik_kontrol.py → HAZINE_TURLERI de güncellenmeli (sabah kontrolcüsü altı türün
    # hepsinin yayında olduğunu bu adlarla denetler).
    KISA = {"TLREF Endeksli Senetler": "TLREF",
            "TL Cinsi Kira Sertifikalari": "Kira Sertifikası",
            "TL Cinsi Kuponsuz Senetler": "Kuponsuz",
            "TL Cinsi TUFE Endeksli Senetler": "TÜFE Endeksli",
            "TL Cinsi Sabit Faizli Kuponlu Senetler": "Sabit Kuponlu",
            "TL Cinsi Degisken Faizli Kuponlu Senetler": "Değişken Kuponlu"}
    yt = df.copy()
    yt["yil"] = yt[C_VAL].dt.year
    yt["tur"] = yt[C_TUR].map(KISA).fillna(yt[C_TUR])
    piv = (yt.pivot_table(index="yil", columns="tur", values=C_NET, aggfunc="sum")
           .fillna(0.0) / 1e6).tail(6)

    # İhale bazlı kayıtlar (sayfadaki filtreli analizlerin ham verisi).
    # Birimler: tutarlar Bin TL, faiz %, vade gün.
    C_ITFA = "Genel Bilgiler / İtfa Tarihi"
    C_VG = "Genel Bilgiler / Vade (Gün)"
    C_ISIN = "Genel Bilgiler / ISIN Kodu"
    itfa = _hazine_tarih(df[C_ITFA])

    def num(s, r=0):
        return [None if pd.isna(v) else round(float(v), r) for v in s]

    ihaleler = {
        "t": [d.strftime("%Y-%m-%d") for d in df[C_VAL]],
        "tur": [KISA.get(x, str(x)) for x in df[C_TUR]],
        "itfa": [None if pd.isna(d) else d.strftime("%Y-%m-%d") for d in itfa],
        "vg": num(df[C_VG]),
        "net": num(df[C_NET]),
        "nom": num(df[C_NOM]),
        "teklif": num(df[C_TEKLIF]),
        "kabul": num(df[C_KABUL]),
        "faiz": num(df[C_FAIZ], 2),
        "isin": [None if pd.isna(x) else str(x) for x in df[C_ISIN]],
        "ds": [int(x) for x in df["_ds"]],       # 1 = doğrudan satış (kira sertifikası)
    }
    # İhale ayrıntısı (net, Bin TL): teklif → ihalede kabul + rekabetçi olmayan teklifler (kamu, piyasa yapıcı)
    # + ihale sonrası satış = toplam satış. Kaynakta "-" yazan hücre boş sayılır.
    AYRINTI = {"teklif_n": "Teklif Edilen Tutar / Net (Bin TL)", "kabul_n": "İhale Kabul Edilen Tutar / Net (Bin TL)",
               "rotk": "Rek. Olmayan Teklif - Kamu / Net (Bin TL)", "rotpy": "Rek. Olmayan Teklif - Piyasa Yapıcı / Net (Bin TL)",
               "iss": "İhale Sonrası Satış / Net (Bin TL)"}
    ayr = {k: pd.to_numeric(df[c], errors="coerce") for k, c in AYRINTI.items()}
    ih_m = ~df["_ds"].astype(bool)
    parca = sum(ayr[k].fillna(0.0) for k in ("kabul_n", "rotk", "rotpy", "iss"))
    sapan = ih_m & ((parca - df[C_NET]).abs() > 5)
    if sapan.any():      # kalemler toplamı tutmuyorsa ayrıntı yanlış okunmuştur: paket yazılmaz, önceki sürüm durur
        raise ValueError(f"Hazine ihale ayrıntısı: {int(sapan.sum())} ihalede kabul + ROT + ihale sonrası ≠ toplam satış "
                         f"(ilk: {df.loc[sapan, C_VAL].iloc[0]:%d.%m.%Y})")
    for k in AYRINTI:
        ihaleler[k] = [None if d else v for d, v in zip(ihaleler["ds"], num(ayr[k]))]

    # Finansman programı (HMB İç Borçlanma Stratejisi) ile gerçekleşme eşlemesi
    program = _hazine_program(df, C_VAL, C_NET, L_t)
    if program:
        pl = [(p, g) for a, p, g in zip(program["aylar"], program["plan_ihale"], program["gercek_piyasa"])
              if a.startswith(str(cy)) and p is not None and g is not None]
        if pl:
            P, G = sum(p for p, _ in pl), sum(g for _, g in pl)
            ozet += (f" Finansman programında {cy} yılı için bugüne kadar piyasadan ihale yoluyla "
                     f"<b>{ht(P)} milyar TL</b> borçlanma öngörülmüş, <b>{ht(G)} milyar TL</b> "
                     f"gerçekleşti (program gerçekleşme oranı <b>%{ht(G / P * 100)}</b>).")

    dump("hazine.json", {
        "updated": mtime(fp),
        "ozet_html": ozet,
        "program": program,
        "son": {"tarih": L_t.strftime("%d.%m.%Y"), "ytd_satis": ytd_satis,
                "ytd_ihale": int(len(ytd)), "faiz3": faiz3, "yil": cy},
        "aylik": {
            "ay": [t.strftime("%Y-%m-%d") for t in aylik.index],
            "satis": [round(float(v), 2) for v in aylik["satis"]],
            "faiz": [None if pd.isna(v) else round(float(v), 2) for v in aylik["faiz"]],
            "bid_cover": [None if pd.isna(v) else round(float(v), 2) for v in aylik["bid_cover"]],
        },
        "yillik_tur": {
            "yil": [str(int(y)) for y in piv.index],
            "turler": [{"ad": c, "deger": [round(float(v), 1) for v in piv[c]]} for c in piv.columns],
        },
        "ihaleler": ihaleler,
    })


def _hazine_program(df, C_VAL, C_NET, L_t):
    """HMB aylık İç Borçlanma Stratejisi (program.json) ile ihale gerçekleşmelerini ay bazında eşler.

    Gerçekleşen = Toplam Satış (Net) − Rekabetçi Olmayan Teklif Kamu (Net): programdaki
    "Piyasadan İhale Yoluyla İç Borçlanma" kalemiyle aynı tanım (kamuya satışlar hariç).
    Tutarlar Milyar TL; verisi henüz olmayan (son ihale ayından sonraki) aylar None.
    """
    import json
    fp = BASE / "hazine ihale " / "borclanma programi" / "program.json"
    if not fp.exists():
        return None
    P = json.loads(fp.read_text(encoding="utf-8"))["aylar"]
    C_ROTK = "Rek. Olmayan Teklif - Kamu / Net (Bin TL)"
    ih = df[~df["_ds"]]      # doğrudan satışlar (kira sertifikası) programın "ihale" kalemine girmez
    g = pd.DataFrame({
        "ay": ih[C_VAL].dt.strftime("%Y-%m"),
        "toplam": ih[C_NET].fillna(0.0),
        "rotk": ih[C_ROTK].fillna(0.0),
    })
    ag = g.groupby("ay").agg(toplam=("toplam", "sum"), rotk=("rotk", "sum"), n=("toplam", "size"))
    son_ay = L_t.strftime("%Y-%m")
    aylar = sorted(P)

    def r1(v):
        return None if v is None else round(float(v), 1)

    def prog(a, k):
        return r1((P[a].get("program") or {}).get(k))

    def odeme(a, k):
        return r1((P[a].get("odeme") or {}).get(k))

    def gercek(a):
        if a > son_ay:
            return None, None, None
        if a not in ag.index:
            return 0.0, 0.0, 0
        t, k = float(ag.loc[a, "toplam"]) / 1e6, float(ag.loc[a, "rotk"]) / 1e6   # Bin TL → Milyar
        return round(t - k, 1), round(k, 1), int(ag.loc[a, "n"])

    G = {a: gercek(a) for a in aylar}
    return {
        "aylar": aylar,
        "ufuk": [P[a]["ufuk"] for a in aylar],
        "yayin": [P[a].get("yayin") for a in aylar],
        "odeme_piyasa": [odeme(a, "piyasa") for a in aylar],
        "odeme_kamu": [odeme(a, "kamu") for a in aylar],
        "odeme_toplam": [odeme(a, "toplam") for a in aylar],
        "plan_ihale": [prog(a, "ihale") for a in aylar],
        "plan_dogrudan": [prog(a, "dogrudan") for a in aylar],
        "plan_kamuya": [prog(a, "kamuya") for a in aylar],
        "plan_ic_borclanma": [prog(a, "ic_borclanma") for a in aylar],
        "gercek_piyasa": [G[a][0] for a in aylar],
        "gercek_rot_kamu": [G[a][1] for a in aylar],
        "ihale_sayisi": [G[a][2] for a in aylar],
        "son_ay": son_ay,
        "son_ay_kismi": son_ay if pd.Timestamp.today().strftime("%Y-%m") == son_ay else None,
    }


def build_tcmb_alim():
    fp = BASE / "tcmb dogrudan alım" / "tcmb_dogrudan_alim.xlsx"
    d = pd.read_excel(fp, sheet_name="Doğrudan Alım İşlemleri")
    d["İşlem Tarihi"] = pd.to_datetime(d["İşlem Tarihi"], errors="coerce")
    d["Valör"] = pd.to_datetime(d["Valör"], errors="coerce")
    d["Vade"] = pd.to_datetime(d["Vade"], errors="coerce")
    d = d.dropna(subset=["İşlem Tarihi"]).sort_values("İşlem Tarihi").reset_index(drop=True)

    L_t = d["İşlem Tarihi"].max()
    cy = int(L_t.year)
    ytd = d[d["İşlem Tarihi"].dt.year == cy]
    ytd_alim = float(ytd["Kazanan Tutar (Nominal)"].sum()) / 1e6   # Bin TL -> Milyar TL
    son3ay = d[d["İşlem Tarihi"] >= L_t - pd.DateOffset(months=3)]
    faiz3 = _wavg(son3ay["Ortalama Bileşik Faiz"], son3ay["Kazanan Tutar (Nominal)"])
    ozet = (f"<b>{L_t.strftime('%d.%m.%Y')}</b> itibarıyla {cy} yılında doğrudan alım "
            f"ihalelerinde toplam <b>{ht(ytd_alim)} milyar TL</b> (nominal) işlem yapıldı "
            f"({len(ytd)} işlem). Son 3 ayın tutar ağırlıklı ortalama bileşik faizi "
            f"<b>%{ht(faiz3, 2)}</b>.")

    ayg = d.groupby(d["İşlem Tarihi"].dt.to_period("M"))
    aylik = pd.DataFrame({
        "alim": ayg["Kazanan Tutar (Nominal)"].sum() / 1e6,
        "islem": ayg.size(),      # işlem sayısı (eskiden "İhale No" dolu olanlar sayılıyordu: 2009-12…2010-12 arası 13 ayda alım varken 0, 2011-05'te 8 yerine 5 çıkıyordu)
    })
    aylik["faiz"] = ayg.apply(lambda g: _wavg(g["Ortalama Bileşik Faiz"], g["Kazanan Tutar (Nominal)"]))
    aylik.index = aylik.index.to_timestamp()

    # Yıllık borçlanma (işlem yılı) vs itfa (vade yılı)
    borc = d.groupby(d["İşlem Tarihi"].dt.year)["Kazanan Tutar (Nominal)"].sum() / 1e6
    itfa = d.dropna(subset=["Vade"]).groupby(d["Vade"].dt.year)["Kazanan Tutar (Nominal)"].sum() / 1e6
    yillar = sorted(set(borc.index.astype(int)) | set(itfa.index.astype(int)))

    dump("tcmb_alim.json", {
        "updated": mtime(fp),
        "ozet_html": ozet,
        "son": {"tarih": L_t.strftime("%d.%m.%Y"), "ytd_alim": ytd_alim,
                "ytd_islem": int(len(ytd)), "faiz3": faiz3, "yil": cy},
        "aylik": {
            "ay": [t.strftime("%Y-%m-%d") for t in aylik.index],
            "alim": [round(float(v), 2) for v in aylik["alim"]],
            "faiz": [None if pd.isna(v) else round(float(v), 2) for v in aylik["faiz"]],
            "islem": [int(v) for v in aylik["islem"]],
        },
        "yillik": {
            "yil": [str(y) for y in yillar],
            "borclanma": [round(float(borc.get(y, 0.0)), 1) for y in yillar],
            "itfa": [round(float(itfa.get(y, 0.0)), 1) for y in yillar],
        },
        # İşlem bazlı kayıtlar (sayfadaki filtreli analizlerin ham verisi).
        # Birimler: tutarlar Bin TL, faiz %, vade gün (valörden itfaya).
        "islemler": _alim_islemler(d),
        # APİ portföyü (ihale verisinden yeniden kurulur), bilanço aktifine oranı, ortalama vade — TCMB Enflasyon Raporu
        # 2026-IV Kutu 1.1'deki üç grafiğin karşılığı; analitik_aktif.csv okunamazsa paket yazılmaz (önceki paket kalır)
        "api": _alim_api(d),
    })


ALIM_TUR = {"TLREF Endeksli Senetler": "TLREF endeksli", "TL Cinsi Kira Sertifikalari": "kira",
            "TL Cinsi Kuponsuz Senetler": "Kuponsuz", "TL Cinsi TUFE Endeksli Senetler": "TÜFE endeksli",
            "TL Cinsi Sabit Faizli Kuponlu S": "Sabit kuponlu", "TL Cinsi Degisken Faizli Kuponl": "Değişken faizli"}


def _alim_tur(d):
    """Her doğrudan alım işleminin kıymet türü. ISIN → tür eşlemesi Hazine ihale verisinin tür sayfalarından; kira sertifikaları
    borçlanma programında "TLREFK'ye Endeksli" diye geçen itfa tarihindeyse TLREF endeksli, değilse sabit (kira) sayılır —
    TCMB de "sabit kuponlu" ve "TLREF/TLREFK endeksli" diye ikiye ayırıyor."""
    harita, tlrefk = {}, set()
    fp = BASE / "hazine ihale " / "hazine_ihale_verileri.xlsx"
    # Bir türün sayfası ya da borçlanma programı okunamazsa paket YAZILMAZ (önceki paket yayında kalır, main() kosu.json'a
    # işler). Hazine dosyasında TÜFE sayfası eksik kaldığı günlerde (27.11–04.12.2026) 2.059 işlemin 1.670'i grafikte "Diğer"
    # görünmüştü; yalnız eksik türü "Diğer" gösteren ara çözüm de yanlış kırılım yayımlardı. Hazine çekimi artık eksik dosya
    # yazmıyor; bu ikinci güvence. (İhale dosyasında henüz yer almayan yeni bir kıymet yine "Diğer" görünür; bu olağandır.)
    for sayfa, tur in ALIM_TUR.items():
        try:
            t = pd.read_excel(fp, sheet_name=sayfa, header=1)
            for i in t["ISIN Kodu"].dropna().astype(str):
                harita.setdefault(i.strip(), tur)
        except Exception as e:
            raise RuntimeError(f"Hazine ihale dosyasında '{sayfa}' sayfası okunamadı ({type(e).__name__}: {str(e)[:60]}) — "
                               "kıymet türü kırılımı bozulurdu; doğrudan alım paketi eski hâliyle kalır") from e
    try:
        prog = json.loads((BASE / "hazine ihale " / "borclanma programi" / "program.json").read_text(encoding="utf-8"))
        tlrefk = {k.get("itfa") for k in prog.get("ihale_takvimi", []) if "TLREFK" in str(k.get("senet", ""))}
    except Exception as e:
        raise RuntimeError(f"borçlanma programı okunamadı ({type(e).__name__}: {str(e)[:60]}) — TLREFK'ye endeksli kira "
                           "sertifikaları ayrılamazdı; doğrudan alım paketi eski hâliyle kalır") from e
    out = []
    for isin, vade in zip(d["Tanım (ISIN)"], d["Vade"]):
        t = harita.get(str(isin).strip())
        if t == "kira":
            t = "TLREF endeksli" if (pd.notna(vade) and vade.strftime("%Y-%m-%d") in tlrefk) else "Sabit kuponlu"
        out.append(t or "Diğer")
    return out


def _alim_api(d):
    """APİ portföyü: ihale ile alınan kıymetlerden günlük nominal stok (valör ≤ gün < itfa), nominal ağırlıklı ortalama kalan vade
    ve stokun analitik bilanço aktif toplamına (EVDS TP.AB.A01) oranı; haftalık alımların ortalama vadesi; resmî açıklanan
    referans değerler (resmi_referans.json). TCMB'nin açıkladığı portföy, ihale dışı edinilen kıymetler nedeniyle ~%1 yüksektir."""
    kl = BASE / "tcmb dogrudan alım"
    try:
        ak = pd.read_csv(kl / "analitik_aktif.csv", parse_dates=["tarih"]).dropna().sort_values("tarih")
    except Exception as e:      # eskiden None dönülür, sayfa üç APİ grafiğini sessizce gizlerdi
        raise RuntimeError(f"analitik_aktif.csv okunamadı ({type(e).__name__}: {str(e)[:60]}) — doğrudan alım paketi eski hâliyle kalır") from e
    h = d.dropna(subset=["Valör", "Vade"])
    v = h["Valör"].values.astype("datetime64[D]").astype("int64")
    e = h["Vade"].values.astype("datetime64[D]").astype("int64")
    nom = h["Kazanan Tutar (Nominal)"].fillna(0).values / 1e6          # mlr TL
    t = ak["tarih"].values.astype("datetime64[D]").astype("int64")
    M = (v[None, :] <= t[:, None]) & (e[None, :] > t[:, None])
    port = (M * nom).sum(1)
    with np.errstate(invalid="ignore", divide="ignore"):
        kalan = ((e[None, :] - t[:, None]) * M * nom).sum(1) / port / 365.25
        oran = port / (ak["aktif_bin_tl"].values / 1e6) * 100
    hf = h.assign(_vy=(h["Vade"] - h["Valör"]).dt.days / 365.25, _nom=h["Kazanan Tutar (Nominal)"] / 1e6)
    hg = hf.groupby(hf["İşlem Tarihi"].dt.to_period("W-FRI"))
    hafta = pd.DataFrame({"nom": hg["_nom"].sum(), "vade": hg.apply(lambda g: _wavg(g["_vy"], g["_nom"]))})
    try:
        resmi = json.loads((kl / "resmi_referans.json").read_text(encoding="utf-8"))
    except Exception as e:      # eskiden sessizce geçilir, grafiklerdeki resmî referans noktaları düşerdi
        raise RuntimeError(f"resmi_referans.json okunamadı ({type(e).__name__}: {str(e)[:60]}) — doğrudan alım paketi eski hâliyle kalır") from e
    r = lambda a, n: [None if (x != x) else round(float(x), n) for x in a]
    return {
        "t": [x.strftime("%Y-%m-%d") for x in ak["tarih"]],
        "portfoy": r(port, 1), "vade": r(kalan, 2), "oran": r(oran, 3),
        "oran_ort": round(float(np.nanmean(oran)), 2), "oran_ort_bas": int(ak["tarih"].iloc[0].year),
        "alim_hafta": {"t": [p.end_time.strftime("%Y-%m-%d") for p in hafta.index], "vade": r(hafta["vade"], 2), "nom": r(hafta["nom"], 1)},
        "resmi": resmi,
    }


def _alim_islemler(d):
    YONTEM = {"GELENEKSEL": "Geleneksel", "PYGELENEKSEL": "PY Geleneksel",
              "MIKTAR": "Miktar", "PY MIKTAR": "PY Miktar"}
    vg = (d["Vade"] - d["Valör"]).dt.days

    def num(s, r=0):
        return [None if pd.isna(v) else round(float(v), r) for v in s]

    return {
        "t": [x.strftime("%Y-%m-%d") for x in d["İşlem Tarihi"]],
        "itfa": [None if pd.isna(x) else x.strftime("%Y-%m-%d") for x in d["Vade"]],
        "vg": num(vg),
        "nom": num(d["Kazanan Tutar (Nominal)"]),
        "net": num(d["Kazanan Tutar (Net)"]),
        "teklif": num(d["Teklif Tutarı (Nominal)"]),
        "faiz": num(d["Ortalama Bileşik Faiz"], 2),
        "isin": [None if pd.isna(x) else str(x) for x in d["Tanım (ISIN)"]],
        "yontem": [YONTEM.get(str(x).strip(), str(x)) for x in d["Yöntem"]],
        "tur": _alim_tur(d),
    }


KREDI_EUR_PAY = 0.5     # YP kredilerde euro payı varsayımı (kur etkisini ayıklarken); gerekçe _tcmb_faiz_hesapla içinde


def _tcmb_faiz_hesapla():
    """tcmb_faiz.xlsx → sayfa/kart için türetilmiş göstergeler.

    - Kredi büyümesi: 13 haftalık, yıllıklandırılmış, kur etkisinden arındırılmış. YP kredilerin 13 hafta önceki
      stoku bugünkü kurla değerlenir; kur olarak yarı dolar yarı euro sepeti kullanılır (KREDI_EUR_PAY). TCMB
      YP kredilerin para cinsi dağılımını yayımlamıyor; pay, TCMB'nin PPK toplantı özetlerinde verdiği "kur
      etkisinden arındırılmış YP ticari kredi" 4 haftalık büyüme rakamlarıyla sınanarak seçildi (23.12.2026:
      son 10 özette ortalama mutlak sapma yalnız dolarla 0,68 puan, 0,5 payla 0,30 puan). Yalnız dolarla
      arındırma euro/dolar paritesindeki hareketi kredi büyümesi gibi sayıyordu.
    - TL mevduat payı: TL mevduat / (TL mevduat + YP mevduat × USD/TL) — TCMB sunumundaki TL payı.
    - GSYH: zincirlenmiş hacimde yıllık % değişim (aynı çeyreğe göre).
    - Politika faizi günlük: TCMB 1 haftalık borç verme kotasyonu (PPK karar günü değişir). Çekim betiği günlük
      seriyi alamazsa dosyayı hiç yazmaz (05.12.2026'dan beri ~1 ay gecikmeli BIS aylık serisine düşülmüyor).
    """
    fp = BASE / "tcmb faiz" / "tcmb_faiz.xlsx"
    g = pd.read_excel(fp, sheet_name="Gunluk"); g["tarih"] = pd.to_datetime(g["tarih"])
    a = pd.read_excel(fp, sheet_name="Aylik"); a["tarih"] = pd.to_datetime(a["tarih"])
    h = pd.read_excel(fp, sheet_name="Haftalik"); h["tarih"] = pd.to_datetime(h["tarih"])
    c = pd.read_excel(fp, sheet_name="Ceyrek"); c["tarih"] = pd.to_datetime(c["tarih"])
    g = g.sort_values("tarih").reset_index(drop=True)
    h = h.sort_values("tarih").reset_index(drop=True)

    # Haftalık kur: haftanın Cuma'sı veya öncesindeki son iş günü
    kur = g[["tarih", "usd"]].dropna()
    h = pd.merge_asof(h, kur.rename(columns={"usd": "kur"}), on="tarih", direction="backward")
    # Euro kuru ayrı dosyada (tcmb faiz/eur_fetch.py). Dosya HİÇ yoksa (yalnız eski bir depo kopyasında) arındırma yalnız
    # dolarla yapılır ve pakete "kredi_kur": "usd" yazılır — sayfa bunu söyler, sabah kontrolcüsü uyarır. Dosya var ama
    # bayatsa paket üretilmez: eski euro kuruyla hesap sessizce yanlış olurdu.
    efp = BASE / "tcmb faiz" / "eur_kur.xlsx"
    kredi_kur = "sepet" if efp.exists() else "usd"
    if kredi_kur == "sepet":
        e = pd.read_excel(efp, sheet_name="Gunluk"); e["tarih"] = pd.to_datetime(e["tarih"])
        e = e.dropna().sort_values("tarih")
        h = pd.merge_asof(h, e[["tarih", "eur"]], on="tarih", direction="backward", tolerance=pd.Timedelta(days=12))
        if h["eur"].tail(60).isna().any() or (h["tarih"].max() - e["tarih"].max()).days > 6:
            raise RuntimeError(f"euro kuru bayat ya da eksik (son gün {e['tarih'].max():%d.%m.%Y}; son kredi haftası "
                               f"{h['tarih'].max():%d.%m.%Y}) — para politikası paketi eski hâliyle kalır")
    tl = (h["kredi_tuketici"] - h["bkart_yp"] + h["ticari_tl"] + h["diger_tl"] + h["kkart_tl"]
          + h["fin_banka_tl"] + h["fin_diger_tl"])
    yp = h["bkart_yp"] + h["ticari_yp"] + h["diger_yp"] + h["kkart_yp"] + h["fin_banka_yp"] + h["fin_diger_yp"]
    sapma = ((tl + yp) / h["kredi_toplam"] - 1).abs().max()
    if sapma > 0.005:
        print(f"  ~ tcmb_faiz: TL+YP kredi toplamı ile tablo toplamı arasında %{sapma*100:.2f} sapma")
    k = 13
    sepet = h["kur"] / h["kur"].shift(k)
    if kredi_kur == "sepet":
        sepet = (1 - KREDI_EUR_PAY) * sepet + KREDI_EUR_PAY * h["eur"] / h["eur"].shift(k)
    baz = tl.shift(k) + yp.shift(k) * sepet
    h["kredi13_toplam"] = (((tl + yp) / baz) ** (52 / k) - 1) * 100
    h["kredi13_ticari_tl"] = ((h["ticari_tl"] / h["ticari_tl"].shift(k)) ** (52 / k) - 1) * 100
    h["kredi13_tuketici"] = ((h["kredi_tuketici"] / h["kredi_tuketici"].shift(k)) ** (52 / k) - 1) * 100
    yp_tl = h["mevduat_yp_usd"] * 1000 * h["kur"]          # Milyon USD → Bin TL
    h["tl_pay"] = h["mevduat_tl"] / (h["mevduat_tl"] + yp_tl) * 100

    c = c.sort_values("tarih").reset_index(drop=True)
    c["hane_t"] = c["hane"] + c["hhkak"]
    for kol in ["gsyh", "hane_t", "devlet", "yatirim"]:
        c[kol + "_y"] = (c[kol] / c[kol].shift(4) - 1) * 100
    c["donem"] = c["tarih"].map(lambda t: f"{t.year}-Ç{(t.month - 1) // 3 + 1}")

    def son(df, kol):
        s = df[kol].dropna()
        return (None, None) if s.empty else (float(s.iloc[-1]), df.loc[s.index[-1], "tarih"])
    return {"fp": fp, "g": g, "a": a, "h": h, "c": c, "son": son, "kredi_kur": kredi_kur}


def build_tcmb_faiz():
    T = _tcmb_faiz_hesapla()
    g, a, h, c, son = T["g"], T["a"], T["h"], T["c"], T["son"]
    pol, pol_t = son(g, "politika"); aofm, aofm_t = son(g, "aofm"); tlref, tlref_t = son(g, "tlref")
    onr, onr_t = son(g, "on_repo"); nf, nf_t = son(g, "net_fonlama")
    bp, bp_t = son(a, "bek_piyasa"); br, _ = son(a, "bek_reel"); bh, _ = son(a, "bek_hane"); redk, redk_t = son(a, "redk")
    k13, k13_t = son(h, "kredi13_toplam"); k13t, _ = son(h, "kredi13_ticari_tl"); k13k, _ = son(h, "kredi13_tuketici")
    pay, pay_t = son(h, "tl_pay"); gy, gy_t = son(c, "gsyh_y")
    cL = c.dropna(subset=["gsyh_y"]).iloc[-1]
    # Politika faizi kaynağı: günlük kotasyon mu, gecikmeli BIS aylık yedeği mi? Günlükse son değişiklik günü
    pol_gunluk = "politika_g" in g.columns and bool(g["politika_g"].notna().any()) and pd.notna(g["politika_g"].iloc[-1])
    pol_deg = None
    if pol_gunluk:
        p = g[["tarih", "politika"]].dropna()
        deg = p[p["politika"].diff().fillna(0) != 0]
        if not deg.empty:
            pol_deg = deg["tarih"].iloc[-1].strftime("%d.%m.%Y")
    else:      # çekim betiği artık BIS aylık yedeğine düşmüyor; bu dal yalnız eski ya da bozuk bir dosyada çalışır
        raise RuntimeError("politika faizi günlük seriden okunamadı (politika_g boş) — para politikası paketi eski hâliyle kalır")
    ozet = (f"<b>{nf_t.strftime('%d.%m.%Y')}</b> itibarıyla politika faizi <b>%{ht(pol, 2)}</b>, TCMB ağırlıklı "
            f"ortalama fonlama maliyeti %{ht(aofm, 2)}, TLREF %{ht(tlref, 2)} ({tlref_t.strftime('%d.%m')}); TCMB net "
            f"fonlaması <b>{ht(nf, 0)} milyar TL</b> ({'sterilizasyon' if nf < 0 else 'fonlama'}). "
            f"{AY[bp_t.month]} anketinde 12 ay sonrası enflasyon beklentisi piyasa katılımcılarında <b>%{ht(bp, 2)}</b>, "
            f"reel sektörde %{ht(br, 1)}, hanehalkında %{ht(bh, 1)}. Kur etkisinden arındırılmış toplam kredi büyümesi "
            f"(13 hafta, yıllıklandırılmış) <b>%{ht(k13, 1)}</b>, TL mevduat payı <b>%{ht(pay, 1)}</b> "
            f"({pay_t.strftime('%d.%m.%Y')}). GSYH {cL['donem']} yıllık büyümesi %{ht(gy, 1)}.")
    g2 = g[g["tarih"] >= "2023-01-01"]
    a2 = a[a["tarih"] >= "2020-01-01"]
    h2 = h[h["tarih"] >= "2023-01-01"]
    c2 = c.dropna(subset=["gsyh_y"]).tail(12)
    dump("tcmb_faiz.json", {
        "updated": mtime(T["fp"]),
        "ozet_html": ozet,
        "son": {"tarih": nf_t.strftime("%d.%m.%Y"), "politika": pol, "aofm": aofm, "tlref": tlref,
                "politika_kaynak": "gunluk" if pol_gunluk else "aylik", "politika_tarih": pol_deg,
                "tlref_tarih": tlref_t.strftime("%d.%m.%Y"), "on_repo": onr, "net_fonlama": nf,
                "bek_piyasa": bp, "bek_reel": br, "bek_hane": bh, "bek_ay": f"{AY[bp_t.month]} {bp_t.year}",
                "kredi13": k13, "kredi13_ticari_tl": k13t, "kredi13_tuketici": k13k,
                "kredi_kur": T["kredi_kur"],      # "sepet" = dolar + euro; "usd" = euro kuru dosyası yoktu (olağan değil)
                "tl_pay": pay, "hafta": pay_t.strftime("%d.%m.%Y"), "gsyh_y": gy, "gsyh_donem": cL["donem"],
                "redk": redk, "redk_ay": f"{AY[redk_t.month]} {redk_t.year}"},
        "gunluk": {"tarih": [t.strftime("%Y-%m-%d") for t in g2["tarih"]],
                   **{k: col(g2, k, 2) for k in ["politika", "aofm", "tlref", "on_repo"]},
                   "net_fonlama": col(g2, "net_fonlama", 1),
                   # net fonlamanın bileşimi (milyar TL) — sütunlar dosyada yoksa (bileşim çekilememişse) sayfa yalnız neti gösterir
                   **({k: col(g2, k, 1) for k in ["fon_toplam", "fon_ihale", "fon_repo", "fon_depo", "fon_glp",
                                                 "ster_toplam", "ster_ihale", "ster_kot", "ster_lik"]}
                      if "fon_toplam" in g2 and g2["fon_toplam"].notna().any() else {}),
                   **({"repo_hacim": col(g2, "repo_hacim", 1)} if "repo_hacim" in g2 and g2["repo_hacim"].notna().any() else {})},
        "aylik": {"tarih": [t.strftime("%Y-%m-%d") for t in a2["tarih"]],
                  **{k: col(a2, k, 2) for k in ["bek_piyasa", "bek_reel", "bek_hane", "redk"]}},
        "haftalik": {"tarih": [t.strftime("%Y-%m-%d") for t in h2["tarih"]],
                     **{k: col(h2, k, 2) for k in ["kredi13_toplam", "kredi13_ticari_tl", "kredi13_tuketici", "tl_pay"]}},
        "ceyrek": {"donem": list(c2["donem"]),
                   **{k: col(c2, k + "_y", 1) for k in ["gsyh", "hane_t", "devlet", "yatirim"]}},
    })


def build_bddk():
    import bddk_analiz as ba
    tl_b, usd_b, kaynak = ba.load_latest(BASE / "bddk_data")
    if tl_b is None:
        raise RuntimeError("bddk_data içinde TL/USD Excel yok")
    ba.dogrula(tl_b, usd_b)      # eksik grup, kaymış hafta, yanlış para birimi → paket yazılmaz, sayfa önceki hâliyle kalır
    t1, t2, son, onceki = ba.hesapla(tl_b, usd_b)

    def g(rows, lbl):
        return next((r for r in rows if r["label"] == lbl), {})

    def pp(v):
        return "—" if v is None else f"{v:+.1f}%".replace(".", ",")

    kr, mv = g(t1, "Toplam Krediler (TL)"), g(t2, "Toplam Mevduat (TL Cinsi)")
    mk = g(t1, "Toplam Menkul Değerler")
    ozet = (f"<b>{son.strftime('%d.%m.%Y')}</b> haftası: Toplam krediler (TL) haftalık "
            f"<b>{pp(kr.get('hafta'))}</b> (YtD {pp(kr.get('ytd'))}, yıllık {pp(kr.get('yillik'))}); "
            f"toplam mevduat <b>{pp(mv.get('hafta'))}</b> (YtD {pp(mv.get('ytd'))}, "
            f"yıllık {pp(mv.get('yillik'))}); menkul değerler {pp(mk.get('hafta'))}.")

    dump("bddk.json", {
        "updated": mtime(BASE / "bddk_data" / kaynak),
        "son": son.strftime("%d.%m.%Y"),
        "onceki": onceki.strftime("%d.%m.%Y") if onceki is not None else "",
        "ozet_html": ozet,
        "tablo1": t1,
        "tablo2": t2,
        "olcek": ba.OLCEK,
    })


# ──────────────────────────────────────────────────────────────
# Ana sayfa kartları (dashboard.py home_summaries ile aynı mantık)
# ──────────────────────────────────────────────────────────────

def build_banka_kar():
    """Banka Kârlılık Analizi — yerel banka.db varsa JSON'u tazeler, yoksa mevcut JSON'u korur (bulut)."""
    sys.path.insert(0, str(BASE / "banka kar"))
    import banka_kar_export as bk
    bk.build(DATA / "banka_kar.json")


def build_duzenleme():
    """Düzenleme Zaman Çizelgesi: duzenleme/olaylar/*.json + duzenleme/dizin.json → site/data/duzenleme.json.

    Olay kayıtları elle/Claude ile yazılır (duzenleme/KILAVUZ.md); burada yalnız derlenir: kaynak kimlikleri
    okura gösterilecek ad + bağlantıya çevrilir, kayıtlar yeniden eskiye sıralanır. `alinti` alanı doğrulama
    içindir, siteye yazılmaz."""
    kok = BASE / "duzenleme"
    if str(kok) not in sys.path:
        sys.path.insert(0, str(kok))
    import ortak as DZ
    dizin = {k["id"]: k for k in DZ.dizin_oku()}
    olaylar, son_degisim = [], 0
    for f in DZ.olay_dosyalari():
        son_degisim = max(son_degisim, f.stat().st_mtime)
        try:
            kayitlar = json.loads(f.read_text(encoding="utf-8")).get("olaylar", [])
        except Exception as e:      # eskiden dosya atlanır, o yılın bütün kararları çizelgeden sessizce düşerdi
            raise RuntimeError(f"duzenleme/olaylar/{f.name} okunamadı ({e}) — çizelge eski hâliyle kalır") from e
        for o in kayitlar:
            try:
                kay = [{"ad": DZ.kaynak_etiketi(dizin[k]), "url": dizin[k]["url"]} for k in o["kaynak"] if k in dizin]
                olaylar.append({"id": o["id"], "tarih": o["tarih"], "yururluk": o.get("yururluk") or None,
                                "kurum": o["kurum"], "konu": o["konu"] if o["konu"] in DZ.KONULAR else "diger",
                                "onem": min(3, max(1, int(o["onem"]))), "baslik": o["baslik"],
                                "ozet": o["ozet"], "detay": list(o["detay"]), "kaynak": kay,
                                **({"otomatik": True} if o.get("otomatik") else {})})
            except Exception as e:      # eskiden kayıt atlanır, o karar çizelgeden sessizce düşerdi
                raise RuntimeError(f"duzenleme/olaylar/{f.name} içinde bozuk kayıt ({o.get('id') if isinstance(o, dict) else '?'}: "
                                   f"{type(e).__name__}: {e}) — çizelge eski hâliyle kalır") from e
    if not olaylar:
        raise RuntimeError("duzenleme/olaylar içinde olay yok")
    olaylar.sort(key=lambda o: (o["tarih"], o["onem"], o["id"]), reverse=True)
    say = {k: sum(1 for o in olaylar if o["kurum"] == k) for k in DZ.KURUMLAR}
    gt = lambda t: f"{t[8:10]}.{t[5:7]}.{t[:4]}"
    one = [o for o in olaylar if o["onem"] >= 2][:3]
    ozet = (f"<b>{olaylar[-1]['tarih'][:4]}</b> yılından bugüne TCMB, BDDK ve SPK'nın finansal piyasaları etkileyen "
            f"<b>{ht(len(olaylar), 0)} kararı</b> tek çizelgede (TCMB {say['TCMB']}, BDDK {say['BDDK']}, SPK {say['SPK']}). "
            "Son kayıtlar: " + " · ".join(f"<b>{gt(o['tarih'])}</b> {o['kurum']} — {o['baslik']}" for o in one) + ".")
    dump("duzenleme.json", {
        "updated": damga(son_degisim),
        "ozet_html": ozet,
        "kapsam": {"ilk": olaylar[-1]["tarih"], "son": olaylar[0]["tarih"], "belge": len(dizin), "olay": len(olaylar)},
        "konular": DZ.KONULAR,
        "olaylar": olaylar,
    })


def build_carry():
    """site/data/carry.json — Carry Trade Monitörü (carry-trade.html). Ham veri: carry/carry_veri.json (carry_fetch.py),
    resmî kırılım: carry/resmi.json (elle; TCMB Finansal İstikrar Raporu).

    Piyasadaki "carry" göstergesi bankaların bilanço dışı YP pozisyonudur. Burada parçalarına ayrılır (milyar USD):
      TCMB hariç     = gösterge + TCMB satım yönlü swap − TCMB alım yönlü swap − TCMB TL uzlaşmalı vadeli döviz satımı
                       (TCMB'nin karşı taraf olduğu işlemler çıkınca, bankaların karşısındaki herkesin TL lehine net pozisyonu)
      TL bacakları   = BDDK aylık Tablo 14'te bankanın vadede teslim edeceği TL − teslim alacağı TL; swap / vadeli / diğer türev ayrı
      swap kanalı    = swap TL bacağı neti + TCMB satım yönlü − alım yönlü  (TCMB'nin açıkladığı kırılımda yabancı pozisyonunun
                       neredeyse tamamı para takasıdır; bu yüzden yabancıya en yakın kamuya açık göstergedir)
      şirketler      = finansal kesim dışı firmaların kısa vadeli türev yükümlülükleri − varlıkları (artı: TL lehine)
      tavan          = yasal özkaynağın %30'u (BDDK'nın yurt dışı yerleşiklerle vadede TL satım yönlü işlemlere bir yıla kadar vadede sınırı)
    Hesap, kamuya açık verilerle yapılabilen ayrıştırmadır; yabancının payını kesin veren tek kaynak TCMB'nin işlem bazlı verisidir."""
    import calendar
    V = json.loads((BASE / "carry" / "carry_veri.json").read_text(encoding="utf-8"))
    resmi = json.loads((BASE / "carry" / "resmi.json").read_text(encoding="utf-8")).get("noktalar", [])
    G, gunler = V["gunluk"], sorted(V["gunluk"])
    import bisect

    def son(alan, tarih, vars_=None, geri=12, gun=15):
        """tarih gününde ya da öncesinde (en çok `geri` gözlem ve `gun` takvim günü geriye) alanın son dolu değeri.
        Bulunamazsa vars_ (None): eksik bacak SIFIR sayılmaz (05.12.2026 — eskiden 12 gözlemde bulunamayan TCMB bacağı 0 kabul
        ediliyor, gün sınırı da olmadığından günlük veri haftalarca gelmese son değer süresiz kullanılıyordu)."""
        i = bisect.bisect_right(gunler, tarih)
        sinir = (datetime.strptime(tarih, "%Y-%m-%d") - timedelta(days=gun)).strftime("%Y-%m-%d")
        for g in reversed(gunler[max(0, i - geri):i]):
            if g < sinir:
                break
            v = G[g].get(alan)
            if v is not None:
                return v
        return vars_

    def bacaklar(tarih):
        """TCMB'nin üç bacağı (satım yönlü swap, alım yönlü swap, TL uzlaşmalı vadeli satım) — milyar USD; biri yoksa None."""
        b = [son(k, tarih) for k in ("satim", "alim", "tlf")]
        return None if any(v is None for v in b) else [v / 1000 for v in b]

    r1 = lambda v: None if v is None else round(v, 2)
    # Haftalık
    H = V["hafta"]
    stok, stok_gun = V.get("stok", {}), sorted(V.get("stok", {}))
    hf = {k: [] for k in ("tarih", "manset", "haric", "sat", "al", "tlf", "tavan30", "ic", "dibs", "ost", "ters_repo")}
    for g in sorted(H):
        h = H[g]
        if h.get("bd_usd") is None or g < gunler[0]:      # TCMB swap stok serisi başlamadan önceki haftalar ayıklanamaz
            continue
        kur = son("usd", g, None)
        b = bacaklar(g)
        sat, al, tlf = b if b else (None, None, None)      # TCMB verisi o hafta için yoksa "TCMB hariç" boş kalır (0 sayılmaz)
        manset = h["bd_usd"] / 1000
        i = bisect.bisect_right(stok_gun, g)
        st = stok[stok_gun[i - 1]] if i and (datetime.strptime(g, "%Y-%m-%d") - datetime.strptime(stok_gun[i - 1], "%Y-%m-%d")).days <= 10 else {}
        for k, v in (("tarih", g), ("manset", r1(manset)), ("haric", r1(manset + sat - al - tlf) if b else None), ("sat", r1(sat)), ("al", r1(al)), ("tlf", r1(tlf)),
                     ("tavan30", r1(h["ozk_tl"] * 0.30 / kur / 1000) if kur and h.get("ozk_tl") else None), ("ic", r1(h["bi_usd"] / 1000) if h.get("bi_usd") is not None else None),
                     ("dibs", r1(st["dibs"] / 1000) if st.get("dibs") is not None else None), ("ost", r1(st["ost"] / 1000) if st.get("ost") is not None else None),
                     ("ters_repo", r1(st["ters_repo"] / 1000) if st.get("ters_repo") is not None else None)):
            hf[k].append(v)
    if len(hf["tarih"]) < 20:
        raise RuntimeError("carry: haftalık veri yetersiz")
    # Aylık
    A, F = V["ay"], V.get("firma", {})
    ay = {k: [] for k in ("ay", "bdypp", "swap", "vadeli", "diger", "fark", "tl", "haric", "swap_haric", "firma", "swp_yd", "swp_yi", "fwd_yd", "fwd_yi", "kur")}
    for ym in sorted(set(A) | {g[:7] for g in gunler}):
        y, m = int(ym[:4]), int(ym[5:])
        son_gun = f"{y}-{m:02d}-{calendar.monthrange(y, m)[1]:02d}"
        a = A.get(ym)
        kur = son("usd", son_gun, None, 25, 45)      # içinde bulunulan ayda ay sonu ileridedir: son bilinen kur
        d = [G[g] for g in gunler if g.startswith(ym)]
        ort = lambda k: r1(sum(x[k] for x in d if x.get(k) is not None) / max(1, sum(1 for x in d if x.get(k) is not None)) / 1000) if any(x.get(k) is not None for x in d) else None
        f = F.get(ym)
        satir = {"ay": f"{ym}-01", "kur": kur, "swp_yd": ort("swp_yd"), "swp_yi": ort("swp_yi"), "fwd_yd": ort("fwd_yd"), "fwd_yi": ort("fwd_yi"),
                 "firma": r1((f["ty_kv"] - f["tv_kv"]) / 1000) if f and f.get("ty_kv") is not None and f.get("tv_kv") is not None else None}
        if a and kur:
            u = lambda v: v / kur / 1000
            net = lambda k: u(a[k + "_sat_tp"] - a[k + "_al_tp"])
            swap, vadeli, diger = net("swap"), net("fwd"), net("dig")
            bdypp = u(a["bd_varlik"] - a["bd_yuk"])
            b = bacaklar(son_gun)
            tl = swap + vadeli + diger
            satir.update({"bdypp": r1(bdypp), "swap": r1(swap), "vadeli": r1(vadeli), "diger": r1(diger), "fark": r1(bdypp - tl), "tl": r1(tl),
                          "haric": r1(tl + b[0] - b[1] - b[2]) if b else None, "swap_haric": r1(swap + b[0] - b[1]) if b else None})
        if ym > max(A) and not any(satir.get(k) is not None for k in ("swp_yd", "swp_yi")):
            continue
        for k in ay:
            ay[k].append(satir.get(k))
    # TCMB'nin kendi işlemleri — günlük stoklar (milyar USD)
    # Seriler aynı gün yayımlanmaz (swap stoku o akşam, TL uzlaşmalı vadeli pozisyon ertesi gün gelir): eksik değer SIFIR
    # sayılmaz, son bilinen değer en çok 5 gözlem taşınır; daha eskiyse boş bırakılır. Özet için üçünün de dolu olduğu son gün alınır.
    gn = {"tarih": [], "sat": [], "al": [], "tlf": []}
    esle = (("satim", "sat"), ("alim", "al"), ("tlf", "tlf"))
    bilinen, yas, tam_gun = {}, {}, None
    for g in gunler:
        x = G[g]
        if not any(x.get(k) is not None for k, _ in esle):
            continue
        gn["tarih"].append(g)
        for k, cikti in esle:
            if x.get(k) is not None:
                bilinen[k], yas[k] = x[k], 0
            else:
                yas[k] = yas.get(k, 99) + 1
            gn[cikti].append(r1(bilinen[k] / 1000) if k in bilinen and yas[k] <= 5 else None)
        if all(x.get(k) is not None for k, _ in esle):
            tam_gun = len(gn["tarih"]) - 1
    if tam_gun is None:
        raise RuntimeError("carry: TCMB günlük verisi yok")
    # Özet
    son_h = len(hf["tarih"]) - 1
    if hf["haric"][son_h] is None or hf["haric"][son_h - 1] is None:
        raise RuntimeError(f"carry: {hf['tarih'][son_h]} haftası için TCMB günlük verisi yok (son gün {gunler[-1]}) — sayfa eski hâliyle kalır")
    i_ay = max(i for i, v in enumerate(ay["swap_haric"]) if v is not None)
    i_fr = max(i for i, v in enumerate(ay["firma"]) if v is not None)
    i_st = max(i for i, v in enumerate(hf["dibs"]) if v is not None)
    gt = lambda g: f"{g[8:10]}.{g[5:7]}.{g[:4]}"
    ayad = lambda g: f"{AY[int(g[5:7])]} {g[:4]}"
    rs = resmi[-1] if resmi else None
    son = {
        "tarih": gt(hf["tarih"][son_h]), "manset": hf["manset"][son_h], "manset_d": r1(hf["manset"][son_h] - hf["manset"][son_h - 1]),
        "haric": hf["haric"][son_h], "tavan30": hf["tavan30"][son_h],
        "tcmb_al": gn["al"][tam_gun], "tcmb_sat": gn["sat"][tam_gun], "tcmb_tlf": gn["tlf"][tam_gun], "tcmb_tarih": gt(gn["tarih"][tam_gun]),
        "tcmb_net": r1(gn["al"][tam_gun] + gn["tlf"][tam_gun] - gn["sat"][tam_gun]),      # TCMB işlemlerinin göstergeye net etkisi (artı: yükseltir)
        "swap_haric": ay["swap_haric"][i_ay], "swap_ay": ayad(ay["ay"][i_ay]), "vadeli": ay["vadeli"][i_ay], "diger": ay["diger"][i_ay],
        "firma": ay["firma"][i_fr], "firma_ay": ayad(ay["ay"][i_fr]),
        "dibs": hf["dibs"][i_st], "ost": hf["ost"][i_st], "ters_repo": hf["ters_repo"][i_st], "stok_tarih": gt(hf["tarih"][i_st]),
    }
    d = son["manset_d"]
    degisim = "bir haftada değişmedi" if abs(d) < 0.05 else f"bir haftada {ht(abs(d))} milyar dolar {'arttı' if d > 0 else 'azaldı'}"
    net = son["tcmb_net"]
    ozet = (f"<b>{son['tarih']}</b> haftasında piyasada “carry trade” göstergesi olarak izlenen bankaların bilanço dışı yabancı para pozisyonu "
            f"<b>{ht(son['manset'])} milyar dolar</b> ({degisim}); TCMB'nin kendi işlemleri ayıklanınca {ht(son['haric'])} milyar dolar. "
            + (f"TCMB'nin açıkladığı kırılıma göre <b>{gt(rs['tarih'])}</b> tarihinde {ht(rs['toplam'])} milyar dolarlık pozisyonun <b>{ht(rs['yurt_disi'])} milyar doları</b> "
               f"yurt dışı yerleşiklerle, {ht(rs['yurt_ici'])} milyar doları yurt içi yerleşiklerleydi (yabancı payı %{ht(rs['yurt_disi'] / rs['toplam'] * 100, 0)}). " if rs else "")
            + f"Yabancıya en yakın kamuya açık ölçü olan swap kanalı {son['swap_ay']} sonunda <b>{ht(son['swap_haric'])} milyar dolar</b>; "
              f"yabancıların DİBS stoku {ht(son['dibs'])} milyar dolar. "
            # "yükseltiyor" denmez: bu bir muhasebe payıdır. Haftalık veride gösterge TCMB swaplarıyla bire yakın oynar (döviz 0,8;
            # altın 0,7), TL uzlaşmalı vadeli satımla OYNAMAZ (−0,35 ± 0,23; bankalar bu işlemleri müşterilerine geçirir) — 30.11.2026.
            + (f"Göstergenin içinde TCMB'nin kendi işlemlerinden gelen kısım {son['tcmb_tarih']} itibarıyla <b>{ht(net, 1, True)} milyar dolar</b> "
               f"(alım yönlü swap {ht(son['tcmb_al'])} + TL uzlaşmalı vadeli döviz satımı {ht(son['tcmb_tlf'])} − satım yönlü swap {ht(son['tcmb_sat'])})."
               if abs(net) >= 0.05 else f"Göstergenin içinde TCMB'nin kendi işlemlerinden gelen kısım {son['tcmb_tarih']} itibarıyla sıfıra yakın."))
    dump("carry.json", {"updated": V.get("guncelleme") or mtime(BASE / "carry" / "carry_veri.json"), "ozet_html": ozet, "son": son,
                        "kaynak_sorun": V.get("sorun") or [],        # son koşuda okunamayan kaynaklar (sabah kontrolü okur)
                        "hafta": hf, "ay": ay, "gunluk": gn, "resmi": resmi})


def build_piyasa_defter():
    """site/data/piyasa_defter.json — günlük kapanış defteri (piyasa/defter.py; asıl olarak sabah bülteni koşusunda çalışır)."""
    kok = BASE / "piyasa"
    if str(kok) not in sys.path:
        sys.path.insert(0, str(kok))
    import defter
    eski = sys.argv
    try:
        sys.argv = ["defter.py"]
        if defter.main() != 0:
            raise RuntimeError("piyasa defteri kurulamadı")
    finally:
        sys.argv = eski


def build_tahvil():
    """site/data/tahvil.json — Tahvil Hesaplama sayfasının (hesap-tahvil.html) "dolaşımdaki DİBS'ten seç" listesi.

    Hazine ihale dosyasından vadesi gelmemiş TL cinsi sabit kuponlu ve kuponsuz senetler: ISIN, itfa, dönemsel kupon oranı,
    kupon dönemi ve son ihalesindeki ortalama bileşik faiz (getiri alanına öneri olarak yazılır). DİBS kuponları takvim
    ayına göre değil sabit gün aralığıyla (6 ay = 182 gün, 3 ay = 91 gün) ödenir; sayfa kupon tarihlerini itfadan geriye
    bu aralıkla sayar. Ayrıca sayfanın varsayılanları için güncel TLREF, USD/TRY ve USD mevduat faizi eklenir."""
    fp, df = _hazine_yukle()
    G = "Genel Bilgiler / "
    df = df.copy()
    df["_itfa"] = _hazine_tarih(df[G + "İtfa Tarihi"])
    bugun = pd.Timestamp(datetime.now().date())
    tur = df[G + "Senet Türü"].astype(str)
    df["_tur"] = np.where(tur.str.contains("Sabit Faizli Kuponlu"), "kuponlu", np.where(tur.str.contains("Kuponsuz"), "kuponsuz", ""))
    d = df[(df["_tur"] != "") & (df["_itfa"] > bugun)].sort_values(G + "Valör Tarihi")
    sayi = lambda v: None if pd.isna(pd.to_numeric(v, errors="coerce")) else float(pd.to_numeric(v, errors="coerce"))
    kiymetler = []
    for isin, g in d.groupby(G + "ISIN Kodu"):
        L = g.iloc[-1]
        donem = str(L[G + "Kupon Dönemi"]).strip().lower()
        gun = 91 if donem.startswith("3") else 182
        kupon = sayi(L[G + "Kupon Oranı (%)"]) if L["_tur"] == "kuponlu" else 0.0
        if L["_tur"] == "kuponlu" and (kupon is None or kupon <= 0):
            continue
        kiymetler.append({
            "isin": str(isin), "tur": L["_tur"], "itfa": L["_itfa"].strftime("%Y-%m-%d"),
            "ihrac": g.iloc[0][G + "Valör Tarihi"].strftime("%Y-%m-%d"),
            "kupon": round(kupon, 4), "donem_gun": gun if L["_tur"] == "kuponlu" else 0,
            "son_ihale": L[G + "Valör Tarihi"].strftime("%Y-%m-%d"),
            "son_bilesik": sayi(L["Kabul Edilen Faiz (%) / Ort. Yıllık Bileşik"]),
            "son_fiyat": sayi(L["Fiyat / İhraç Birim Fiyatı (Ort.)"]),
        })
    kiymetler.sort(key=lambda k: (k["itfa"], k["isin"]))
    if not kiymetler:
        raise RuntimeError("dolaşımda sabit kuponlu/kuponsuz senet bulunamadı")
    ek = {}
    try:   # sayfadaki varsayılanlar: fonlama maliyeti için TLREF, başabaş kur için USD/TRY ve USD mevduat faizi
        f = json.loads((DATA / "tcmb_faiz.json").read_text(encoding="utf-8"))["son"]
        ek["tlref"] = {"deger": round(float(f["tlref"]), 2), "tarih": f.get("tlref_tarih", "")}
    except Exception:
        pass
    try:
        p = next(r for r in json.loads((DATA / "piyasa.json").read_text(encoding="utf-8"))["satirlar"] if r["ad"] == "USD/TRY")
        ek["usdtry"] = {"deger": float(p["deger"]), "tarih": p.get("zaman", "")}
    except Exception:
        pass
    try:
        m = json.loads((DATA / "mevduat.json").read_text(encoding="utf-8"))["seri"]
        son = next((v, t) for v, t in zip(reversed(m["toplam_usd"]), reversed(m["tarih"])) if v is not None)
        ek["usd_faiz"] = {"deger": round(float(son[0]), 2), "tarih": son[1]}
        # TL mevduatta vade dilimlerine göre sektör ortalaması (yeni açılan mevduat) — "mevduat karşılığı" tablosundaki kıyas
        i = max(j for j, v in enumerate(m["toplam"]) if v is not None)
        ek["mevduat"] = {"tarih": m["tarih"][i], **{k: (None if m[k][i] is None else round(float(m[k][i]), 2)) for k in ("v1ay", "v3ay", "v6ay", "v1yil", "uzun")}}
    except Exception:
        pass
    dump("tahvil.json", {"updated": mtime(fp), "kiymetler": kiymetler, **ek})


# ── Grafik Atölyesi (atolye.html) ─────────────────────────────────────────────────────────────────────────────────────
# Sayfa, sitedeki zaman serilerinden seçilenleri tek grafikte üst üste koyar. Veriyi KOPYALAMAZ: aşağıdaki katalog her
# serinin hangi veri dosyasında, hangi yolda durduğunu söyler; sayfa o dosyayı okur. Yeni seri = bir satır.
#   tür   "oran"  yüzde/oran           → değişim puan olarak gösterilir
#         "duzey" hep artı düzey/fiyat → değişim yüzde olarak gösterilir
#         "akim"  denge/akım (eksi olabilir) → değişim kendi biriminde gösterilir
#   yol   nokta ile iner; "*" bir listenin her öğesine uygulanır (ör. "alt.yillik.*.3")
_AT_GRUP = [("faiz", "Para politikası ve piyasa faizleri"), ("enflasyon", "Enflasyon ve beklentiler"), ("kredi", "Krediler"),
            ("mevduat", "Mevduat ve dolarizasyon"), ("rezerv", "Rezervler ve dış denge"), ("yabanci", "Yabancı yatırımcı"),
            ("kamu", "Kamu maliyesi ve Hazine"), ("buyume", "Büyüme"), ("banka", "Bankacılık sektörü"), ("piyasa", "Piyasalar")]
_AT_SAYFA = {"tcmb-faiz.html": "Para Politikası & Beklentiler", "enflasyon.html": "TÜFE Enflasyon", "net-rezerv.html": "TCMB Rezervleri",
             "cari.html": "Cari Denge", "butce.html": "Bütçe Dengesi", "nakit.html": "Hazine Nakit Gerçekleşmeleri",
             "kredi.html": "Kredi Faizleri", "mevduat.html": "Mevduat Faizleri", "dth.html": "Yabancı Para Hareketi",
             "tcmb-stok.html": "Yabancı Menkul Kıymet Stoku", "tcmb-alim.html": "TCMB Doğrudan Alım", "hazine.html": "Hazine İhale Verileri",
             "bankacilik.html": "Bankacılık Monitörü", "piyasa-defteri.html": "Piyasa Defteri", "carry-trade.html": "Carry Trade Monitörü", "gundem.html": "Finans Gündemi"}


def _at(kid, ad, uzun, grup, birim, ondalik, tur, frekans, kaynak, sayfa, dosya, t, d, carpan=1, nt="", cizim=""):
    s = {"id": kid, "ad": ad, "uzun": uzun, "grup": grup, "birim": birim, "ondalik": ondalik, "tur": tur, "frekans": frekans,
         "kaynak": kaynak, "sayfa": sayfa, "dosya": dosya, "t": t, "d": d, "carpan": carpan}
    if nt:
        s["not"] = nt
    if cizim:
        s["cizim"] = cizim
    return s


def _at_katalog():
    F, E, R, C = "tcmb_faiz.json", "enflasyon.json", "rezerv.json", "cari.json"
    K, M, B = "kredi.json", "mevduat.json", "bankacilik.json"
    s = [
        # Para politikası ve piyasa faizleri
        _at("politika", "Politika faizi", "TCMB politika faizi (bir hafta vadeli repo ihale faizi)", "faiz", "%", 2, "oran", "günlük", "TCMB", "tcmb-faiz.html", F, "gunluk.tarih", "gunluk.politika", cizim="basamak"),
        _at("aofm", "TCMB fonlama maliyeti (AOFM)", "TCMB ağırlıklı ortalama fonlama maliyeti", "faiz", "%", 2, "oran", "günlük", "TCMB", "tcmb-faiz.html", F, "gunluk.tarih", "gunluk.aofm"),
        _at("tlref", "TLREF", "Türk lirası gecelik referans faiz oranı", "faiz", "%", 2, "oran", "günlük", "BIST", "tcmb-faiz.html", F, "gunluk.tarih", "gunluk.tlref"),
        _at("on_repo", "BIST gecelik repo faizi", "BIST gecelik repo ağırlıklı ortalama faizi", "faiz", "%", 2, "oran", "günlük", "BIST", "tcmb-faiz.html", F, "gunluk.tarih", "gunluk.on_repo"),
        _at("net_fonlama", "TCMB net fonlaması", "TCMB net fonlaması (APİ fonlaması eksi sterilizasyon)", "faiz", "milyar TL", 0, "akim", "günlük", "TCMB", "tcmb-faiz.html", F, "gunluk.tarih", "gunluk.net_fonlama", nt="eksi değer: piyasadan TL çekiliyor (sterilizasyon)"),
        _at("api_portfoy", "TCMB APİ portföyü", "TCMB açık piyasa işlemleri (APİ) portföyü, nominal — ihale verisinden hesaplanır", "faiz", "milyar TL", 0, "duzey", "günlük", "TCMB", "tcmb-alim.html", "tcmb_alim.json", "api.t", "api.portfoy"),
        _at("tcmb_dibs_alim", "TCMB doğrudan DİBS alımı (aylık)", "TCMB doğrudan alım ihalelerinde aylık toplam alım, nominal", "faiz", "milyar TL", 1, "akim", "aylık", "TCMB", "tcmb-alim.html", "tcmb_alim.json", "aylik.ay", "aylik.alim"),
        # Enflasyon ve beklentiler
        _at("tufe_yillik", "TÜFE yıllık enflasyon", "Tüketici fiyat endeksi, yıllık değişim", "enflasyon", "%", 2, "oran", "aylık", "TÜİK", "enflasyon.html", E, "genel.tarih", "genel.yillik"),
        _at("tufe_aylik", "TÜFE aylık enflasyon", "Tüketici fiyat endeksi, aylık değişim", "enflasyon", "%", 2, "oran", "aylık", "TÜİK", "enflasyon.html", E, "genel.tarih", "genel.aylik"),
        _at("bek_piyasa", "Enflasyon beklentisi — piyasa (12 ay)", "12 ay sonrası yıllık enflasyon beklentisi — Piyasa Katılımcıları Anketi", "enflasyon", "%", 2, "oran", "aylık", "TCMB", "tcmb-faiz.html", F, "aylik.tarih", "aylik.bek_piyasa"),
        _at("bek_reel", "Enflasyon beklentisi — reel sektör (12 ay)", "12 ay sonrası yıllık enflasyon beklentisi — reel sektör", "enflasyon", "%", 1, "oran", "aylık", "TCMB", "tcmb-faiz.html", F, "aylik.tarih", "aylik.bek_reel"),
        _at("bek_hane", "Enflasyon beklentisi — hanehalkı (12 ay)", "12 ay sonrası yıllık enflasyon beklentisi — hanehalkı", "enflasyon", "%", 1, "oran", "aylık", "TCMB", "tcmb-faiz.html", F, "aylik.tarih", "aylik.bek_hane"),
        # Krediler
        _at("kredi_buyume", "Kredi büyümesi — toplam (13 hafta)", "Toplam kredi büyümesi: 13 haftalık, yıllıklandırılmış, kur etkisinden arındırılmış", "kredi", "%", 1, "oran", "haftalık", "TCMB", "tcmb-faiz.html", F, "haftalik.tarih", "haftalik.kredi13_toplam"),
        _at("kredi_buyume_ticari_tl", "Kredi büyümesi — TL ticari (13 hafta)", "TL ticari kredi büyümesi: 13 haftalık, yıllıklandırılmış", "kredi", "%", 1, "oran", "haftalık", "TCMB", "tcmb-faiz.html", F, "haftalik.tarih", "haftalik.kredi13_ticari_tl"),
        _at("kredi_buyume_tuketici", "Kredi büyümesi — tüketici (13 hafta)", "Tüketici kredisi büyümesi (kredi kartları dahil): 13 haftalık, yıllıklandırılmış", "kredi", "%", 1, "oran", "haftalık", "TCMB", "tcmb-faiz.html", F, "haftalik.tarih", "haftalik.kredi13_tuketici"),
        _at("kredi_faizi_ticari", "TL ticari kredi faizi", "TL ticari kredi faizi — yeni açılan krediler, yıllık bileşik", "kredi", "%", 2, "oran", "haftalık", "TCMB", "kredi.html", K, "seri.tarih", "seri.ticari"),
        _at("kredi_faizi_ihtiyac", "İhtiyaç kredisi faizi", "İhtiyaç kredisi faizi — yeni açılan krediler, yıllık bileşik", "kredi", "%", 2, "oran", "haftalık", "TCMB", "kredi.html", K, "seri.tarih", "seri.ihtiyac"),
        _at("kredi_faizi_konut", "Konut kredisi faizi", "Konut kredisi faizi — yeni açılan krediler, yıllık bileşik", "kredi", "%", 2, "oran", "haftalık", "TCMB", "kredi.html", K, "seri.tarih", "seri.konut"),
        _at("kredi_faizi_tasit", "Taşıt kredisi faizi", "Taşıt kredisi faizi — yeni açılan krediler, yıllık bileşik", "kredi", "%", 2, "oran", "haftalık", "TCMB", "kredi.html", K, "seri.tarih", "seri.tasit"),
        _at("kredi_faizi_ticari_usd", "USD ticari kredi faizi", "USD ticari kredi faizi — yeni açılan krediler", "kredi", "%", 2, "oran", "haftalık", "TCMB", "kredi.html", K, "seri.tarih", "seri.ticari_usd"),
        _at("kredi_faizi_ticari_eur", "EUR ticari kredi faizi", "EUR ticari kredi faizi — yeni açılan krediler", "kredi", "%", 2, "oran", "haftalık", "TCMB", "kredi.html", K, "seri.tarih", "seri.ticari_eur"),
        # Mevduat ve dolarizasyon
        _at("mevduat_faizi", "TL mevduat faizi", "TL mevduat faizi — tüm vadeler, yeni açılan mevduat", "mevduat", "%", 2, "oran", "haftalık", "TCMB", "mevduat.html", M, "seri.tarih", "seri.toplam"),
        _at("mevduat_faizi_1ay", "TL mevduat faizi — 1 aya kadar", "TL mevduat faizi — 1 aya kadar vadeli, yeni açılan mevduat", "mevduat", "%", 2, "oran", "haftalık", "TCMB", "mevduat.html", M, "seri.tarih", "seri.v1ay"),
        _at("mevduat_faizi_3ay", "TL mevduat faizi — 3 aya kadar", "TL mevduat faizi — 3 aya kadar vadeli, yeni açılan mevduat", "mevduat", "%", 2, "oran", "haftalık", "TCMB", "mevduat.html", M, "seri.tarih", "seri.v3ay"),
        _at("mevduat_faizi_6ay", "TL mevduat faizi — 6 aya kadar", "TL mevduat faizi — 6 aya kadar vadeli, yeni açılan mevduat", "mevduat", "%", 2, "oran", "haftalık", "TCMB", "mevduat.html", M, "seri.tarih", "seri.v6ay"),
        _at("mevduat_faizi_1yil", "TL mevduat faizi — 1 yıla kadar", "TL mevduat faizi — 1 yıla kadar vadeli, yeni açılan mevduat", "mevduat", "%", 2, "oran", "haftalık", "TCMB", "mevduat.html", M, "seri.tarih", "seri.v1yil"),
        _at("mevduat_faizi_usd", "USD mevduat faizi", "USD mevduat faizi — yeni açılan mevduat", "mevduat", "%", 2, "oran", "haftalık", "TCMB", "mevduat.html", M, "seri.tarih", "seri.toplam_usd"),
        _at("mevduat_faizi_eur", "EUR mevduat faizi", "EUR mevduat faizi — yeni açılan mevduat", "mevduat", "%", 2, "oran", "haftalık", "TCMB", "mevduat.html", M, "seri.tarih", "seri.toplam_eur"),
        _at("tl_mevduat_payi", "TL mevduat payı", "TL mevduatın toplam mevduat içindeki payı", "mevduat", "%", 1, "oran", "haftalık", "TCMB", "tcmb-faiz.html", F, "haftalik.tarih", "haftalik.tl_pay"),
        _at("dth_degisim", "Döviz mevduatı — haftalık değişim", "Yurt içi yerleşiklerin döviz mevduatı, haftalık değişim (parite ve altın fiyat etkisinden arındırılmış)", "mevduat", "milyar USD", 2, "akim", "haftalık", "TCMB", "dth.html", "dth.json", "haftalik.tarih", "haftalik.toplam", 0.001, "artı değer: dövize/altına geçiş · eksi değer: TL'ye dönüş"),
        _at("dth_degisim_4hafta", "Döviz mevduatı — 4 haftalık değişim", "Yurt içi yerleşiklerin döviz mevduatı, 4 haftalık birikimli değişim (arındırılmış)", "mevduat", "milyar USD", 2, "akim", "haftalık", "TCMB", "dth.html", "dth.json", "haftalik.tarih", "haftalik.k4_toplam", 0.001, "artı değer: dolarizasyon"),
        _at("dth_gercek", "Döviz mevduatı — gerçek kişiler (haftalık)", "Gerçek kişilerin döviz mevduatı, haftalık değişim (arındırılmış)", "mevduat", "milyar USD", 2, "akim", "haftalık", "TCMB", "dth.html", "dth.json", "haftalik.tarih", "haftalik.gercek", 0.001),
        _at("dth_tuzel", "Döviz mevduatı — tüzel kişiler (haftalık)", "Tüzel kişilerin döviz mevduatı, haftalık değişim (arındırılmış)", "mevduat", "milyar USD", 2, "akim", "haftalık", "TCMB", "dth.html", "dth.json", "haftalik.tarih", "haftalik.tuzel", 0.001),
        # Rezervler ve dış denge
        _at("rezerv_brut", "Brüt rezerv", "TCMB brüt rezervi (altın + döviz), analitik bilanço", "rezerv", "milyar USD", 1, "duzey", "günlük", "TCMB", "net-rezerv.html", R, "seri.tarih", "seri.brut", 0.001),
        _at("rezerv_net", "Net rezerv (swap dahil)", "TCMB net uluslararası rezervi, swap dahil", "rezerv", "milyar USD", 1, "akim", "günlük", "TCMB", "net-rezerv.html", R, "seri.tarih", "seri.net_ur", 0.001),
        _at("rezerv_swap_haric", "Swap hariç net rezerv", "TCMB swap hariç net rezervi (günlük hesap)", "rezerv", "milyar USD", 1, "akim", "günlük", "TCMB", "net-rezerv.html", R, "seri.tarih", "seri.swap_haric_g", 0.001, "resmî aylık tablodan küçük fark gösterebilir"),
        _at("rezerv_nur", "Net uluslararası rezerv (resmî tanım)", "TCMB net uluslararası rezervi — resmî tanım (kamu döviz mevduatı düşülmez), haftalık resmî değerden günlüğe taşınmış", "rezerv", "milyar USD", 1, "akim", "günlük", "TCMB", "net-rezerv.html", R, "seri.tarih", "seri.nur", 0.001, "Cuma günleri TCMB'nin açıkladığı değere eşittir"),
        _at("rezerv_swap_haric_piyasa", "Swap hariç net rezerv — piyasa tanımı", "Resmî net uluslararası rezerv eksi yurt içi ve yabancı merkez bankası swapları (piyasa bültenlerindeki tanım)", "rezerv", "milyar USD", 1, "akim", "günlük", "TCMB", "net-rezerv.html", R, "seri.tarih", "seri.swap_haric_nur", 0.001, "kamu döviz mevduatı düşülmez"),
        _at("rezerv_altin", "Altın rezervi (haftalık)", "TCMB altın rezervi — resmî haftalık tablo", "rezerv", "milyar USD", 1, "duzey", "haftalık", "TCMB", "net-rezerv.html", R, "resmi.tarih", "resmi.altin", 0.001),
        _at("rezerv_doviz", "Döviz rezervi (haftalık)", "TCMB döviz rezervi — resmî haftalık tablo", "rezerv", "milyar USD", 1, "duzey", "haftalık", "TCMB", "net-rezerv.html", R, "resmi.tarih", "resmi.doviz", 0.001),
        _at("cari_12ay", "Cari denge (12 aylık)", "Cari işlemler dengesi, 12 aylık birikimli", "rezerv", "milyar USD", 1, "akim", "aylık", "TCMB", "cari.html", C, "bilesen.tarih", "bilesen.cari_12", nt="eksi değer: açık"),
        _at("cari_gsyh", "Cari denge / GSYH", "Cari işlemler dengesinin GSYH'ye oranı (12 aylık)", "rezerv", "%", 1, "oran", "aylık", "TCMB", "cari.html", C, "bilesen.tarih", "bilesen.cari_gsyh", nt="eksi değer: açık"),
        _at("cari_enerji_12", "Enerji dengesi (12 aylık)", "Enerji (27. fasıl) net dış ticareti, 12 aylık birikimli", "rezerv", "milyar USD", 1, "akim", "aylık", "TCMB", "cari.html", C, "bilesen.tarih", "bilesen.enerji_12"),
        _at("cari_altin_12", "Altın dengesi (12 aylık)", "Parasal olmayan altın net dış ticareti, 12 aylık birikimli", "rezerv", "milyar USD", 1, "akim", "aylık", "TCMB", "cari.html", C, "bilesen.tarih", "bilesen.altin_12"),
        _at("cari_cekirdek_12", "Altın ve enerji hariç cari denge (12 aylık)", "Altın ve enerji hariç cari işlemler dengesi, 12 aylık birikimli", "rezerv", "milyar USD", 1, "akim", "aylık", "TCMB", "cari.html", C, "bilesen.tarih", "bilesen.diger_12"),
        _at("redk", "Reel efektif döviz kuru", "Reel efektif döviz kuru, TÜFE bazlı", "rezerv", "endeks", 2, "duzey", "aylık", "TCMB", "tcmb-faiz.html", F, "aylik.tarih", "aylik.redk", nt="artış: TL reel olarak değerleniyor"),
        # Yabancı yatırımcı
        _at("yabanci_toplam", "Yabancı net alımı — toplam (haftalık)", "Yurt dışı yerleşiklerin net menkul kıymet alımı: hisse + DİBS + ÖST + eurobond", "yabanci", "milyon USD", 0, "akim", "haftalık", "TCMB", "tcmb-stok.html", "tcmb_stok.json", "hareket.tarih", "hareket.toplam", nt="eksi değer: net satış"),
        _at("yabanci_toplam_4h", "Yabancı net alımı — 4 haftalık toplam", "Yurt dışı yerleşiklerin net menkul kıymet alımı, 4 haftalık toplam", "yabanci", "milyon USD", 0, "akim", "haftalık", "TCMB", "tcmb-stok.html", "tcmb_stok.json", "hareket.tarih", "hareket.toplam_4h"),
        _at("yabanci_hisse", "Yabancı net hisse alımı (haftalık)", "Yurt dışı yerleşiklerin net hisse senedi alımı", "yabanci", "milyon USD", 0, "akim", "haftalık", "TCMB", "tcmb-stok.html", "tcmb_stok.json", "hareket.tarih", "hareket.hisse", nt="eksi değer: net satış"),
        _at("yabanci_dibs", "Yabancı net DİBS alımı (haftalık)", "Yurt dışı yerleşiklerin net DİBS alımı — kesin alım", "yabanci", "milyon USD", 0, "akim", "haftalık", "TCMB", "tcmb-stok.html", "tcmb_stok.json", "hareket.tarih", "hareket.dibs_kesin", nt="eksi değer: net satış"),
        _at("carry_gosterge", "Carry göstergesi (bilanço dışı YP pozisyonu)", "Bankaların bilanço dışı yabancı para pozisyonu — piyasada carry trade göstergesi olarak izlenir", "yabanci", "milyar USD", 1, "akim", "haftalık", "BDDK", "carry-trade.html", "carry.json", "hafta.tarih", "hafta.manset", nt="yalnız yabancıyı ölçmez: TCMB işlemleri ve yerli karşı taraflar da içindedir"),
        _at("carry_tcmb_haric", "Carry göstergesi — TCMB işlemleri ayıklanmış", "Bilanço dışı yabancı para pozisyonu, TCMB'nin swap ve TL uzlaşmalı vadeli döviz işlemleri ayıklanmış", "yabanci", "milyar USD", 1, "akim", "haftalık", "BDDK, TCMB", "carry-trade.html", "carry.json", "hafta.tarih", "hafta.haric"),
        _at("carry_swap", "Swap kanalı (TCMB hariç)", "Bankaların para swaplarında TL bacağı neti, TCMB swapları ayıklanmış — yabancı türev pozisyonuna en yakın kamuya açık ölçü", "yabanci", "milyar USD", 1, "akim", "aylık", "BDDK, TCMB", "carry-trade.html", "carry.json", "ay.ay", "ay.swap_haric"),
        _at("yabanci_dibs_stok", "Yabancıların DİBS stoku", "Yurt dışı yerleşiklerin DİBS stoku — kesin alım", "yabanci", "milyar USD", 1, "duzey", "haftalık", "TCMB", "carry-trade.html", "carry.json", "hafta.tarih", "hafta.dibs"),
        _at("tcmb_swap_alim", "TCMB swap stoku — alım yönlü", "TCMB taraflı swap stoku, alım yönlü (TCMB döviz ya da altın alır, TL verir)", "yabanci", "milyar USD", 1, "duzey", "günlük", "TCMB", "carry-trade.html", "carry.json", "gunluk.tarih", "gunluk.al"),
        _at("tcmb_swap_satim", "TCMB swap stoku — satım yönlü", "TCMB taraflı swap stoku, satım yönlü (TCMB döviz ya da altın verir, TL çeker)", "yabanci", "milyar USD", 1, "duzey", "günlük", "TCMB", "carry-trade.html", "carry.json", "gunluk.tarih", "gunluk.sat"),
        _at("tcmb_vadeli_satim", "TCMB TL uzlaşmalı vadeli döviz satımı", "TCMB'nin TL uzlaşmalı vadeli döviz satım pozisyonu (stok)", "yabanci", "milyar USD", 1, "duzey", "günlük", "TCMB", "carry-trade.html", "carry.json", "gunluk.tarih", "gunluk.tlf"),
        _at("sirket_turev", "Şirketlerin kısa vadeli türev pozisyonu", "Finansal kesim dışındaki firmaların kısa vadeli türev yükümlülükleri eksi varlıkları", "yabanci", "milyar USD", 1, "akim", "aylık", "TCMB", "carry-trade.html", "carry.json", "ay.ay", "ay.firma", nt="artı değer: şirketler TL lehine (vadede döviz satacak)"),
        # Kamu maliyesi ve Hazine
        _at("butce_dengesi", "Bütçe dengesi (aylık)", "Merkezi yönetim bütçe dengesi", "kamu", "milyar TL", 1, "akim", "aylık", "HMB", "butce.html", "butce.json", "aylik.tarih", "aylik.denge", 0.001, "eksi değer: açık"),
        _at("butce_gelir", "Bütçe gelirleri (aylık)", "Merkezi yönetim bütçe gelirleri", "kamu", "milyar TL", 1, "duzey", "aylık", "HMB", "butce.html", "butce.json", "aylik.tarih", "aylik.gelir", 0.001),
        _at("butce_gider", "Bütçe giderleri (aylık)", "Merkezi yönetim bütçe giderleri", "kamu", "milyar TL", 1, "duzey", "aylık", "HMB", "butce.html", "butce.json", "aylik.tarih", "aylik.gider", 0.001),
        _at("nakit_dengesi", "Hazine nakit dengesi (aylık)", "Hazine nakit dengesi", "kamu", "milyar TL", 1, "akim", "aylık", "HMB", "nakit.html", "nakit.json", "aylik.tarih", "aylik.denge", 0.001, "eksi değer: açık"),
        _at("hazine_satis", "Hazine iç borçlanması (aylık)", "Hazine'nin TL cinsi iç borçlanma ihalelerinde aylık net satış", "kamu", "milyar TL", 1, "duzey", "aylık", "HMB", "hazine.html", "hazine.json", "aylik.ay", "aylik.satis"),
        _at("hazine_faiz", "Hazine ihale faizi (aylık ortalama)", "Hazine ihalelerinde satış ağırlıklı ortalama yıllık bileşik faiz — tüm TL ihaleler", "kamu", "%", 2, "oran", "aylık", "HMB", "hazine.html", "hazine.json", "aylik.ay", "aylik.faiz"),
        _at("hazine_talep", "Hazine ihalelerinde talep / satış", "Hazine ihalelerinde teklif ÷ kabul (nominal)", "kamu", "kat", 2, "akim", "aylık", "HMB", "hazine.html", "hazine.json", "aylik.ay", "aylik.bid_cover", nt="yüksek değer: güçlü talep"),
        # Büyüme
        _at("gsyh_buyume", "GSYH büyümesi (yıllık)", "GSYH, zincirlenmiş hacim, bir önceki yılın aynı çeyreğine göre", "buyume", "%", 1, "oran", "çeyreklik", "TÜİK", "tcmb-faiz.html", F, "ceyrek.donem", "ceyrek.gsyh"),
        _at("gsyh_tuketim", "Hanehalkı tüketimi (yıllık)", "Hanehalkı tüketimi, zincirlenmiş hacim, yıllık değişim", "buyume", "%", 1, "oran", "çeyreklik", "TÜİK", "tcmb-faiz.html", F, "ceyrek.donem", "ceyrek.hane_t"),
        _at("gsyh_yatirim", "Sabit sermaye yatırımı (yıllık)", "Gayrisafi sabit sermaye oluşumu, zincirlenmiş hacim, yıllık değişim", "buyume", "%", 1, "oran", "çeyreklik", "TÜİK", "tcmb-faiz.html", F, "ceyrek.donem", "ceyrek.yatirim"),
        # Piyasalar (Piyasa Defteri'nin günlük kapanışları)
        _at("usdtry", "USD/TRY", "Dolar kuru, günlük kapanış", "piyasa", "TL", 4, "duzey", "günlük", "TradingView", "piyasa-defteri.html", "piyasa_defter.json", "gunler", "degerler.usdtry"),
        _at("eurtry", "EUR/TRY", "Euro kuru, günlük kapanış", "piyasa", "TL", 4, "duzey", "günlük", "TradingView", "piyasa-defteri.html", "piyasa_defter.json", "gunler", "degerler.eurtry"),
        _at("bist100", "BIST 100", "BIST 100 endeksi, günlük kapanış", "piyasa", "puan", 0, "duzey", "günlük", "TradingView", "piyasa-defteri.html", "piyasa_defter.json", "gunler", "degerler.bist100"),
        _at("tr2y", "2 yıllık tahvil faizi", "Türkiye 2 yıllık gösterge tahvil faizi, günlük kapanış", "piyasa", "%", 2, "oran", "günlük", "TradingView", "piyasa-defteri.html", "piyasa_defter.json", "gunler", "degerler.tr2y"),
        _at("tr5y", "5 yıllık tahvil faizi", "Türkiye 5 yıllık tahvil faizi, günlük kapanış", "piyasa", "%", 2, "oran", "günlük", "TradingView", "piyasa-defteri.html", "piyasa_defter.json", "gunler", "degerler.tr5y"),
        _at("tr10y", "10 yıllık tahvil faizi", "Türkiye 10 yıllık tahvil faizi, günlük kapanış", "piyasa", "%", 2, "oran", "günlük", "TradingView", "piyasa-defteri.html", "piyasa_defter.json", "gunler", "degerler.tr10y"),
        _at("us10y", "ABD 10 yıllık tahvil faizi", "ABD 10 yıllık Hazine tahvili faizi, günlük kapanış", "piyasa", "%", 3, "oran", "günlük", "TradingView", "piyasa-defteri.html", "piyasa_defter.json", "gunler", "degerler.us10y"),
        _at("dxy", "Dolar endeksi (DXY)", "ABD doları endeksi (DXY), günlük kapanış", "piyasa", "endeks", 2, "duzey", "günlük", "TradingView", "piyasa-defteri.html", "piyasa_defter.json", "gunler", "degerler.dxy"),
        _at("brent", "Brent petrol", "Brent petrol, günlük kapanış", "piyasa", "USD/varil", 2, "duzey", "günlük", "TradingView", "piyasa-defteri.html", "piyasa_defter.json", "gunler", "degerler.brent"),
        _at("altin", "Altın (ons)", "Ons altın, günlük kapanış", "piyasa", "USD/ons", 1, "duzey", "günlük", "TradingView", "piyasa-defteri.html", "piyasa_defter.json", "gunler", "degerler.altin"),
        _at("gsyh_devlet", "Devlet tüketimi (yıllık)", "Devletin nihai tüketim harcamaları, zincirlenmiş hacim, yıllık değişim", "buyume", "%", 1, "oran", "çeyreklik", "TÜİK", "tcmb-faiz.html", F, "ceyrek.donem", "ceyrek.devlet"),
    ]
    # TÜFE ana harcama grupları (yıllık) — kalem adları veri dosyasından okunur
    try:
        kalemler = json.loads((DATA / E).read_text(encoding="utf-8"))["alt"]["kalemler"]
        for i, k in enumerate(kalemler):
            s.append(_at(f"tufe_grup_{i + 1}", f"TÜFE yıllık — {k}", f"TÜFE {k} grubu, yıllık değişim", "enflasyon", "%", 2, "oran", "aylık",
                         "TÜİK", "enflasyon.html", E, "alt.aylar", f"alt.yillik.*.{i}"))
    except Exception as e:
        print(f"  ~ atölye: TÜFE grupları eklenemedi ({e})")
    # Bankacılık sektörü (aylık, BDDK) — tanımlar Bankacılık Monitörü'ndeki etiketlerle aynıdır
    banka = [("npl", "Takipteki kredi oranı (NPL)", "%", 2, "oran", 1), ("nplTuk", "NPL — tüketici", "%", 2, "oran", 1),
             ("nplKK", "NPL — kredi kartı", "%", 2, "oran", 1), ("nplKobi", "NPL — KOBİ", "%", 2, "oran", 1),
             ("nplTic", "NPL — ticari/kurumsal", "%", 2, "oran", 1), ("cor", "Risk maliyeti", "%", 2, "oran", 1),
             ("syr", "Sermaye yeterlilik rasyosu (SYR)", "%", 2, "oran", 1), ("cekSyr", "Çekirdek SYR", "%", 2, "oran", 1),
             ("roe", "Özkaynak kârlılığı (ROE)", "%", 2, "oran", 1), ("roa", "Aktif kârlılığı (ROA)", "%", 2, "oran", 1),
             ("nim", "Net faiz marjı", "%", 2, "oran", 1), ("krediGetiri", "Kredi getirisi", "%", 2, "oran", 1),
             ("fonMaliyet", "Fon maliyeti", "%", 2, "oran", 1), ("giderGelir", "Gider / gelir", "%", 1, "oran", 1),
             ("krediMev", "Kredi / mevduat", "%", 1, "oran", 1), ("g_aktif", "Aktif büyümesi (yıllık)", "%", 1, "oran", 1),
             ("g_canliTP", "TP kredi büyümesi (yıllık)", "%", 1, "oran", 1), ("g_tukKK", "Tüketici kredisi + kart büyümesi (yıllık)", "%", 1, "oran", 1),
             ("g_kobi", "KOBİ kredisi büyümesi (yıllık)", "%", 1, "oran", 1), ("g_mvTP", "TP mevduat büyümesi (yıllık)", "%", 1, "oran", 1),
             ("netKar_m", "Sektör aylık net kârı", "milyar TL", 1, "akim", 0.001)]
    try:
        etiket = json.loads((DATA / B).read_text(encoding="utf-8"))["seri"]["etiket"]
        for kod, ad, birim, ond, tur, carpan in banka:
            if kod in etiket:
                s.append(_at("banka_" + kod, ad, f"{etiket[kod]} — bankacılık sektörü", "banka", birim, ond, tur, "aylık", "BDDK",
                             "bankacilik.html", B, "seri.tarih", f"seri.S.{kod}", carpan))
    except Exception as e:
        print(f"  ~ atölye: bankacılık serileri eklenemedi ({e})")
    # Makro Görünüm tablosunun ek serileri (29.12.2026) — kataloğun SONUNA; ABD serileri tabloda, atölyede değil
    MK, G = "makro.json", "gundem.html"
    if (DATA / MK).exists():
        s += [
            _at("cekirdek_c_yillik", "Çekirdek enflasyon (C), yıllık", "Özel kapsamlı TÜFE göstergesi C: enerji, gıda ve alkolsüz içecekler, alkollü içkiler, tütün ve altın hariç — yıllık değişim", "enflasyon", "%", 2, "oran", "aylık", "TÜİK", G, MK, "tr.aylik.tarih", "tr.aylik.cekirdek_c_yillik"),
            _at("yiufe_yillik", "Yİ-ÜFE yıllık", "Yurt içi üretici fiyat endeksi, yıllık değişim", "enflasyon", "%", 2, "oran", "aylık", "TÜİK", G, MK, "tr.aylik.tarih", "tr.aylik.yiufe_yillik"),
            _at("yiufe_aylik", "Yİ-ÜFE aylık", "Yurt içi üretici fiyat endeksi, aylık değişim", "enflasyon", "%", 2, "oran", "aylık", "TÜİK", G, MK, "tr.aylik.tarih", "tr.aylik.yiufe_aylik"),
            _at("ihracat_12ay", "İhracat (12 aylık)", "İhracat, genel ticaret sistemi, 12 aylık toplam", "rezerv", "milyar USD", 1, "akim", "aylık", "TÜİK", G, MK, "tr.aylik.tarih", "tr.aylik.ihracat_12"),
            _at("ithalat_12ay", "İthalat (12 aylık)", "İthalat, genel ticaret sistemi, 12 aylık toplam", "rezerv", "milyar USD", 1, "akim", "aylık", "TÜİK", G, MK, "tr.aylik.tarih", "tr.aylik.ithalat_12"),
            _at("dis_ticaret_dengesi_12ay", "Dış ticaret dengesi (12 aylık)", "İhracat eksi ithalat, genel ticaret sistemi, 12 aylık toplam", "rezerv", "milyar USD", 1, "akim", "aylık", "TÜİK", G, MK, "tr.aylik.tarih", "tr.aylik.dt_denge_12", nt="eksi değer: açık"),
            _at("turizm_12ay", "Turizm geliri (12 aylık)", "Turizm geliri, 12 aylık toplam", "rezerv", "milyar USD", 1, "akim", "aylık", "TÜİK", G, MK, "tr.aylik.tarih", "tr.aylik.turizm_12"),
            _at("dis_borc_brut", "Brüt dış borç stoku", "Türkiye brüt dış borç stoku — tüm sektörler", "rezerv", "milyar USD", 1, "duzey", "çeyreklik", "HMB", G, MK, "tr.ceyrek.donem", "tr.ceyrek.dis_borc"),
        ]
    return s


def _at_yol(v, y):
    p = y.split(".")

    def in_(v, i):
        if i == len(p):
            return v
        if p[i] == "*":
            return [in_(x, i + 1) for x in v]
        return in_(v[int(p[i])] if isinstance(v, list) else v[p[i]], i + 1)
    return in_(v, 0)


def _at_tarih(t):
    """Veri dosyalarındaki tarih biçimlerini tek biçime çevirir (sayfadaki tarihCevir ile aynı kural):
    2026-11-27 · 2026-11 → ayın ilk günü · 2026-Ç2 / 2026-Q2 → çeyreğin son ayının ilk günü."""
    import re as _re
    t = str(t)
    if _re.match(r"^\d{4}-\d{2}-\d{2}", t):
        return t[:10]
    if _re.match(r"^\d{4}-\d{2}$", t):
        return t + "-01"
    m = _re.match(r"^(\d{4})-[ÇQ]([1-4])$", t)
    if m:
        return f"{m.group(1)}-{int(m.group(2)) * 3:02d}-01"
    return None


def _at_seri(s, onbellek, oku=None):
    """Katalogdaki bir seriyi veri dosyasından okur ve SINAR → [(ISO tarih, değer), …], eskiden yeniye.
    Yol yoksa, tarih ve değer sayısı tutmuyorsa, tarih tanınmıyorsa, iki noktadan azsa ya da sıra bozuksa hata verir.
    Grafik Atölyesi ve Haftanın Veri Özeti (haftalik.html) aynı okumayı kullanır. oku: dosya adı → içerik (verilmezse site/data'dan)."""
    if s["dosya"] not in onbellek:
        onbellek[s["dosya"]] = oku(s["dosya"]) if oku else json.loads((DATA / s["dosya"]).read_text(encoding="utf-8"))
    tarih, deger = _at_yol(onbellek[s["dosya"]], s["t"]), _at_yol(onbellek[s["dosya"]], s["d"])
    if len(tarih) != len(deger):
        raise ValueError(f"tarih {len(tarih)} ≠ değer {len(deger)}")
    cift = [(_at_tarih(t), float(d) * s["carpan"]) for t, d in zip(tarih, deger)
            if d is not None and not (isinstance(d, float) and np.isnan(d))]
    if any(c[0] is None for c in cift):
        raise ValueError("tanınmayan tarih biçimi")
    if len(cift) < 2:
        raise ValueError("yeterli nokta yok")
    if any(a[0] >= b[0] for a, b in zip(cift, cift[1:])):
        raise ValueError("tarihler sıralı değil")
    return cift


def build_makro():
    """site/data/makro.json — Makro Görünüm tablosunun ek serileri (bülten + gundem.html) ve Grafik Atölyesi.
    Ham veri: makro/makro.json (makro_fetch.py; tr: EVDS, abd: FRED). Burada yalnız türetilir: endekslerden yıllık/aylık
    değişim, aylık akımlardan 12 aylık toplam. Penceresinde boş gözlem olan değer BOŞ kalır (ör. EVDS'nin bozuk Ekim 2024
    ihracatını içeren 12 aylık toplamlar; ABD'nin yayımlanmayan Ekim 2025 TÜFE'sine dayanan yıllık değişimler)."""
    fp = BASE / "makro" / "makro.json"
    if not fp.exists():
        print("  ~ makro/makro.json yok — makro paketi kurulmadı")
        return
    H = json.loads(fp.read_text(encoding="utf-8"))

    def seri(bolum, ad):
        s = H[bolum][ad]
        if len(s["t"]) != len(s["d"]) or len(s["t"]) < 10:
            raise RuntimeError(f"makro: {bolum}.{ad} serisi bozuk")
        return dict(zip(s["t"], s["d"]))

    def aylar(*seriler):
        t = sorted({k for s in seriler for k in s})
        a, b = pd.Timestamp(t[0]), pd.Timestamp(t[-1])
        return [x.strftime("%Y-%m-%d") for x in pd.date_range(a, b, freq="MS")]

    def geri(t, n):
        return (pd.Timestamp(t) - pd.DateOffset(months=n)).strftime("%Y-%m-%d")

    def degisim(s, T, n, ond=2):          # n ay öncesine göre yüzde değişim
        return [None if s.get(t) is None or s.get(geri(t, n)) is None else round((s[t] / s[geri(t, n)] - 1) * 100, ond) for t in T]

    def toplam12(s, T, bolen):
        out = []
        for t in T:
            p = [s.get(geri(t, i)) for i in range(12)]
            out.append(None if any(v is None for v in p) else round(sum(p) / bolen, 1))
        return out

    def ceyrek(s):
        t = sorted(s)
        return t, [f"{x[:4]}-Ç{(int(x[5:7]) - 1) // 3 + 1}" for x in t]

    ck, yu, ih, it, tu, db = (seri("tr", k) for k in ("cekirdek_c", "yiufe", "ihracat", "ithalat", "turizm", "dis_borc"))
    T = aylar(ck, yu, ih, it, tu)
    ih12, it12 = toplam12(ih, T, 1e6), toplam12(it, T, 1e6)
    net = {t: None if ih.get(t) is None or it.get(t) is None else ih[t] - it[t] for t in T}          # denge yuvarlanmamış farktan
    tq, dq = ceyrek(db)
    tr = {"aylik": {"tarih": T, "cekirdek_c_yillik": degisim(ck, T, 12), "yiufe_yillik": degisim(yu, T, 12), "yiufe_aylik": degisim(yu, T, 1),
                    "ihracat_12": ih12, "ithalat_12": it12,
                    "dt_denge_12": toplam12(net, T, 1e6),
                    "turizm_12": toplam12(tu, T, 1e6)},
          "ceyrek": {"donem": dq, "dis_borc": [round(db[t] / 1000, 1) for t in tq]}}

    cp, cc, pc, pcc, iss, per, ist = (seri("abd", k) for k in ("tufe", "cekirdek", "pce", "cekirdek_pce", "issizlik", "perakende", "istihdam"))
    A = aylar(cp, cc, pc, pcc, iss, per, ist)
    gq, gy, fed = seri("abd", "gsyh_ceyreklik"), seri("abd", "gsyh_yillik"), seri("abd", "fed_ust")
    tg, dg = ceyrek(gq)
    if sorted(gy) != tg:
        raise RuntimeError("makro: ABD GSYH serilerinin çeyrekleri tutmuyor")
    ft = sorted(fed)
    abd = {"aylik": {"tarih": A, "tufe_yillik": degisim(cp, A, 12, 1), "cekirdek_yillik": degisim(cc, A, 12, 1),
                     "pce_yillik": degisim(pc, A, 12, 1), "cekirdek_pce_yillik": degisim(pcc, A, 12, 1),
                     "issizlik": [iss.get(t) for t in A], "perakende_yillik": degisim(per, A, 12, 1),
                     "istihdam_degisim": [None if ist.get(t) is None or ist.get(geri(t, 1)) is None else round(ist[t] - ist[geri(t, 1)]) for t in A]},
           "ceyrek": {"donem": dg, "gsyh_ceyreklik": [gq[t] for t in tg], "gsyh_yillik": [gy[t] for t in tg]},
           "gunluk": {"tarih": ft, "fed_ust": [fed[t] for t in ft]}}
    for ad, dizi in (("çekirdek C", tr["aylik"]["cekirdek_c_yillik"]), ("Yİ-ÜFE", tr["aylik"]["yiufe_yillik"]), ("ihracat", ih12), ("ithalat", it12),
                     ("turizm", tr["aylik"]["turizm_12"]), ("ABD TÜFE", abd["aylik"]["tufe_yillik"]), ("ABD çekirdek PCE", abd["aylik"]["cekirdek_pce_yillik"])):
        if sum(v is not None for v in dizi) < 12:
            raise RuntimeError(f"makro: {ad} için yeterli hesaplanmış değer yok")
    son = lambda dizi: next(v for v in reversed(dizi) if v is not None)
    dump("makro.json", {
        "updated": damga(), "kaynak_guncelleme": H.get("guncelleme"),
        "ozet_html": (f"Çekirdek enflasyon (C) <b>%{ht(son(tr['aylik']['cekirdek_c_yillik']), 2)}</b>, Yİ-ÜFE <b>%{ht(son(tr['aylik']['yiufe_yillik']), 2)}</b>; "
                      f"12 aylık ihracat <b>{ht(son(ih12), 1)}</b>, ithalat <b>{ht(son(it12), 1)}</b> milyar USD."),
        "tr": tr, "abd": abd,
    })


def build_atolye():
    """site/data/atolye.json — Grafik Atölyesi'nin seri kataloğu + düzenleme kararlarının kısa listesi.

    Her seri burada SINANIR (yol var mı, tarih ve değer sayısı tutuyor mu, en az iki nokta var mı); sınamadan geçmeyen
    seri kataloğa girmez, böylece sayfada bozuk bir seçenek görünmez. Veri değerleri kopyalanmaz."""
    onbellek, seriler, atlanan = {}, [], []
    for s in _at_katalog():
        try:
            cift = _at_seri(s, onbellek)
        except Exception as e:      # tek serinin bozulması kataloğu durdurmasın
            atlanan.append(f"{s['id']} ({e})")
            continue
        seriler.append({**s, "sayfa_ad": _AT_SAYFA.get(s["sayfa"], s["sayfa"]), "ilk": cift[0][0], "son": cift[-1][0],
                        "son_deger": round(cift[-1][1], 4), "n": len(cift)})
    if atlanan:
        print("  ~ atölye: kataloğa alınmayan seriler — " + "; ".join(atlanan))
    if len(seriler) < 10:
        raise RuntimeError("atölye kataloğu neredeyse boş")
    olaylar, konular = [], {}
    try:
        dz = json.loads((DATA / "duzenleme.json").read_text(encoding="utf-8"))
        konular = dz.get("konular", {})
        olaylar = [[o["tarih"], o["kurum"], o["konu"], o["onem"], o["baslik"], o["id"]]
                   for o in sorted(dz["olaylar"], key=lambda o: (o["tarih"], o["id"]))]
    except Exception as e:
        print(f"  ~ atölye: düzenleme kararları eklenemedi ({e})")
    dolu = {s["grup"] for s in seriler}
    dump("atolye.json", {
        "updated": damga(),
        "ozet_html": (f"Sitedeki <b>{len(seriler)} seri</b> tek sayfada: istediklerinizi üst üste koyun, dönemi seçin, yıllık değişime çevirin; "
                      f"TCMB, BDDK ve SPK'nın <b>{ht(len(olaylar), 0)} kararını</b> grafikte işaret olarak görün. Grafiği resim, "
                      "veriyi Excel olarak alın."),
        "gruplar": [{"kod": k, "ad": a} for k, a in _AT_GRUP if k in dolu],
        "seriler": seriler,
        "konular": konular,
        "olaylar": olaylar,
    })


def _haftalik_modul():
    import importlib.util
    spec = importlib.util.spec_from_file_location("haftalik_veri", BASE / "haftalik" / "haftalik_veri.py")
    hv = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hv)
    return hv


def _haftalik_girdi(hv, oku=None):
    """Haftanın Veri Özeti'nin (haftalik.html) girdileri: (meta, seriler, ek, okunamayan). oku: dosya adı → içerik (verilmezse site/data'dan);
    haftalik/gecmis_kur.py depo geçmişindeki eski sürümleri bununla okutur."""
    oku = oku or (lambda ad: json.loads((DATA / ad).read_text(encoding="utf-8")))
    meta = hv.meta_kur(_at_katalog(), _AT_SAYFA)
    onbellek, seriler, okunamayan = {}, {}, []
    for m in meta:
        if m.get("ek"):
            continue
        try:
            seriler[m["id"]] = _at_seri(m, onbellek, oku)
        except Exception as e:      # tek serinin bozulması sayfayı durdurmasın; o seri bu koşuda atlanır
            okunamayan.append(f"{m['id']} ({type(e).__name__}: {e})")
    try:
        ek = hv.ek_oku(oku("bddk.json"))
    except Exception as e:
        ek = {}
        okunamayan.append(f"BDDK haftalık satırları ({type(e).__name__}: {e})")
    return meta, seriler, ek, okunamayan


def build_haftalik():
    """site/data/haftalik.json — Haftanın Veri Özeti sayfası (haftalik.html): o hafta açıklanan veriler (açıklanan / önceki / değişim),
    günlük göstergelerin haftalık değişimi. Öbür paketlerin bu koşuda yazdığı dosyaları okur; yeni veri ÇEKMEZ.

    Açıklama defteri dosyanın kendisindedir: önceki haftalik.json okunur, yeni dönemler üstüne eklenir. Mantık ve kurallar
    haftalik/haftalik_veri.py'de. Dosya bozuksa ya da denetim tutmuyorsa hata verir → önceki dosya yayında kalır."""
    from zoneinfo import ZoneInfo
    hv = _haftalik_modul()
    meta, seriler, ek, okunamayan = _haftalik_girdi(hv)
    yol = DATA / "haftalik.json"
    onceki = json.loads(yol.read_text(encoding="utf-8")) if yol.exists() else None
    simdi = datetime.now(ZoneInfo("Europe/Istanbul"))      # bulut UTC çalışır; "bugün" Türkiye saatiyle
    paket, rapor = hv.kur(meta, seriler, ek, onceki, simdi.date(), dict(_AT_GRUP), simdi.strftime("%d.%m.%Y %H:%M"))
    for satir in hv.rapor_metni(rapor):
        print("  · haftalık: " + satir)
    if okunamayan:
        print("  ~ haftalık: " + "; ".join(okunamayan))
    dump("haftalik.json", paket)


HOME_SORUN = {}       # son build_home koşusunda üretilemeyen kartlar: bağlantı → neden (main() kosu.json'a işler)
HOME_DENENEN = []     # son build_home koşusunda denenen bütün kartların bağlantıları


def build_home():
    """Ana sayfa kartları. Kartı üretilemeyen modül ana sayfadan SESSİZCE DÜŞMEZ (05.12.2026): önceki home.json'daki kartı
    aynı sırada korunur, bağlantısı paketteki "sorun" listesine ve HOME_SORUN'a yazılır. Eskiden her blok `except: pass`
    ile geçiliyordu: "Hazine İhaleleri" kartı altı kez, "BDDK Bankacılık" bir kez ana sayfadan kayboldu; geri geldiğinde
    sabah bülteni onu "yeni açıklanan veri" diye duyurdu (bülten kartın imzasını bağlantısına göre izler). Bu işlev
    kosu.json'a YAZMAZ: KAP otomasyonu onu tek başına çağırır ve yalnız belirli dosyaları commit'ler."""
    global HOME_SORUN, HOME_DENENEN
    cards, sorun = [], {}
    try:
        onceki = {c["link"]: c for c in json.loads((DATA / "home.json").read_text(encoding="utf-8"))["cards"] if c.get("link")}
    except Exception:      # ilk kurulum ya da bozuk dosya: korunacak kart yok
        onceki = {}

    def add(icon, title, html, link=None):
        cards.append({"icon": icon, "title": title, "html": html, "link": link})

    def koru(link, neden):
        """Kartı üretilemeyen modül: önceki kart aynı sıraya konur (yoksa kart çıkmaz); iki durumda da kayda geçer."""
        neden = f"{type(neden).__name__}: {neden}" if isinstance(neden, BaseException) else str(neden)
        sorun[link] = neden
        if any(c.get("link") == link for c in cards):      # blok kartı ekledikten sonra hata verdiyse ikinci kez eklenmez
            return
        if link in onceki:
            cards.append(dict(onceki[link]))
            print(f"  ~ home: {link} kartı üretilemedi ({neden[:140]}) — önceki kart korundu")
        else:
            print(f"  ~ home: {link} kartı üretilemedi ({neden[:140]}) — önceki kart da yok, kart ÇIKMADI")

    try:
        g = pd.read_excel(BASE / "enflasyon" / "enflasyon.xlsx", sheet_name="Genel")
        g["tarih"] = pd.to_datetime(g["tarih"]); L = g.iloc[-1]
        d_yil = float(L["yillik"] - g.iloc[-2]["yillik"])
        yon = "geriledi" if d_yil < 0 else "yükseldi"
        trend = "dezenflasyon sürüyor" if d_yil < 0 else "enflasyon yeniden hızlandı"
        avg3 = float(g["aylik"].tail(3).mean())
        add("📈", "TÜFE Enflasyon",
            f"{AY[L['tarih'].month]} {L['tarih'].year} itibarıyla yıllık enflasyon <b>%{ht(L['yillik'], 2)}</b>, "
            f"aylık <b>%{ht(L['aylik'], 2)}</b>; yılbaşından beri %{ht(L['ytd'], 2)}. "
            f"Yıllık oran önceki aya göre <b>{ht(abs(d_yil), 2)} puan {yon}</b> — {trend}; "
            f"son 3 ayın ortalama aylık artışı %{ht(avg3, 2)}.", "enflasyon.html")
    except Exception as e:
        koru("enflasyon.html", e)
    try:
        b = pd.read_excel(BASE / "butce" / "butce.xlsx", sheet_name="Aylik")
        b["tarih"] = pd.to_datetime(b["tarih"]); b = b.sort_values("tarih"); L = b.iloc[-1]
        cy, cm = int(L["yil"]), int(L["ay"])
        ytd = b[(b.yil == cy) & (b.ay <= cm)]["denge"].sum()
        ytd_prev = b[(b.yil == cy - 1) & (b.ay <= cm)]["denge"].sum()
        yon = "açık" if L["denge"] < 0 else "fazla"
        yon_ytd = "açık" if ytd < 0 else "fazla"
        ek = ""
        if ytd_prev:
            pct = (abs(ytd) - abs(ytd_prev)) / abs(ytd_prev) * 100
            yon2 = "genişledi" if abs(ytd) > abs(ytd_prev) else "daraldı"
            ek = (f" Açık geçen yılın aynı dönemine ({ht(abs(ytd_prev) / 1000)} milyar TL) göre "
                  f"<b>%{ht(abs(pct), 0)} {yon2}</b>.")
        add("🏛️", "Bütçe Dengesi",
            f"{AY[cm]} {cy} ayında merkezi yönetim bütçesi <b>{ht(abs(L['denge']) / 1000)} milyar TL {yon}</b> verdi; "
            f"yılbaşından beri kümülatif {yon_ytd} <b>{ht(abs(ytd) / 1000)} milyar TL</b>.{ek}", "butce.html")
    except Exception as e:
        koru("butce.html", e)
    try:
        nk = pd.read_excel(BASE / "hazine nakit" / "nakit.xlsx", sheet_name="Aylik")
        nk["tarih"] = pd.to_datetime(nk["tarih"]); nk = nk.sort_values("tarih"); L = nk.iloc[-1]
        cy, cm = int(L["yil"]), int(L["ay"])
        ytd = nk[(nk.yil == cy) & (nk.ay <= cm)]["nakit_denge"].sum()
        ytd_prev = nk[(nk.yil == cy - 1) & (nk.ay <= cm)]["nakit_denge"].sum()
        ib = nk[(nk.yil == cy) & (nk.ay <= cm)]["ic_borclanma_net"].sum()
        yon = "açık" if L["nakit_denge"] < 0 else "fazla"
        yon_ytd = "açık" if ytd < 0 else "fazla"
        ek = ""
        if ytd_prev:
            pct = (abs(ytd) - abs(ytd_prev)) / abs(ytd_prev) * 100
            yon2 = "daha yüksek" if abs(ytd) > abs(ytd_prev) else "daha düşük"
            ek = (f" Bu açık geçen yılın aynı dönemine ({ht(abs(ytd_prev) / 1000)} milyar TL) göre "
                  f"<b>%{ht(abs(pct), 0)} {yon2}</b>; ağırlıkla iç borçlanmayla finanse edildi "
                  f"(net {ht(ib / 1000)} milyar TL).")
        add("🪙", "Hazine Nakit Gerçekleşmeleri",
            f"{AY[cm]} {cy} ayında Hazine nakit dengesi <b>{ht(abs(L['nakit_denge']) / 1000)} milyar TL {yon}</b> verdi; "
            f"yılbaşından beri kümülatif {yon_ytd} <b>{ht(abs(ytd) / 1000)} milyar TL</b>.{ek}", "nakit.html")
    except Exception as e:
        koru("nakit.html", e)
    try:
        dh = pd.read_excel(BASE / "yabanci para hareketi" / "dth.xlsx", sheet_name="Haftalik")
        dh["tarih"] = pd.to_datetime(dh["tarih"]); dh = dh.sort_values("tarih"); L = dh.iloc[-1]
        yon = "arttı" if L["yerlesik_toplam"] >= 0 else "azaldı"
        s4 = float(dh["yerlesik_toplam"].tail(4).sum())
        yflow = float(dh[dh["tarih"].dt.year == int(L["tarih"].year)]["yerlesik_toplam"].sum())
        w4 = "artış" if s4 >= 0 else "azalış"
        wy = "artış (dolarizasyon)" if yflow >= 0 else "azalış (de-dolarizasyon)"
        add("💱", "Yabancı Para Hareketi",
            f"{L['tarih'].strftime('%d.%m.%Y')} haftasında yerleşiklerin YP mevduatı (parite düzeltilmiş) "
            f"<b>{ht(abs(L['yerlesik_toplam']) / 1000)} milyar USD</b> {yon} "
            f"(tüzel {ht(L['tuzel_kisiler'] / 1000, 1, True)}, gerçek {ht(L['gercek_kisiler'] / 1000, 1, True)} milyar). "
            f"Son 4 haftada kümülatif <b>{ht(abs(s4) / 1000)} milyar USD {w4}</b>; "
            f"yılbaşından beri {ht(abs(yflow) / 1000)} milyar USD {wy}.", "dth.html")
    except Exception as e:
        koru("dth.html", e)
    try:
        cr = json.loads((DATA / "carry.json").read_text(encoding="utf-8"))
        cs, rs_ = cr["son"], (cr.get("resmi") or [None])[-1]
        add("💹", "Carry Trade Monitörü",
            f"Piyasada “carry trade” göstergesi olarak izlenen bankaların bilanço dışı yabancı para pozisyonu <b>{cs['tarih']}</b> haftasında "
            f"<b>{ht(cs['manset'])} milyar dolar</b>; TCMB'nin kendi işlemleri ayıklanınca {ht(cs['haric'])} milyar dolar. "
            + (f"TCMB'nin {rs_['tarih'][8:10]}.{rs_['tarih'][5:7]}.{rs_['tarih'][:4]} tarihli kırılımında {ht(rs_['toplam'])} milyar dolarlık pozisyonun yalnızca "
               f"<b>{ht(rs_['yurt_disi'])} milyar doları</b> yurt dışı yerleşiklerleydi. " if rs_ else "")
            + "Göstergenin içinde ne var: swap ve vadeli döviz kırılımı, TCMB işlemleri, şirketler ve yabancıların DİBS stoku.", "carry-trade.html")
    except Exception as e:
        koru("carry-trade.html", e)
    try:
        R = _rezerv_hesapla(); rs = R["resmi"]
        m = lambda v: None if v is None else v / 1000
        metin = (f"{R['tarih'].strftime('%d.%m.%Y')} itibarıyla brüt rezervler (dış varlıklar, altın dahil) "
                 f"<b>{ht(R['brut'] / 1000)} milyar USD</b> (haftalık {ht(m(R['d_brut']), 1, True)}); "
                 f"resmî tablo ({rs['tarih'].strftime('%d.%m.%Y')}): altın {ht(rs['altin'] / 1000)} + döviz "
                 f"{ht(rs['doviz'] / 1000)} = {ht(rs['toplam'] / 1000)} milyar USD. Net rezerv (swap dahil) "
                 f"<b>{ht(R['net_ur'] / 1000)} milyar USD</b> (haftalık {ht(m(R['d_net_ur']), 1, True)}); "
                 f"yıl başından beri {ht(R['ytd_net_ur'], 1, True)} milyar USD.")
        if R.get("swap_g") and R["swap_g"].get("son") is not None:
            metin += f" Swap hariç net döviz pozisyonu <b>{ht(R['swap_g']['son'] / 1000)} milyar USD</b> (haftalık {ht(m(R['swap_g'].get('d_hafta')), 1, True)})."
        elif R["swap_haric"] is not None:
            metin += f" Swap hariç net rezerv {ht(R['swap_haric'] / 1000)} milyar USD ({R['swap_tarih']})."
        if R.get("swap_n"):
            metin += f" Piyasa tanımıyla (kamu mevduatı düşülmeden) swap hariç net rezerv <b>{ht(R['swap_n']['son'] / 1000)} milyar USD</b>."
        add("💵", "TCMB Rezervleri", metin, "net-rezerv.html")
    except Exception as e:
        koru("net-rezerv.html", e)
    try:   # Bankacılık Monitörü (aylık, bddk aylik/update.py üretir; export burada yalnız okur)
        bm = json.loads((DATA / "bankacilik.json").read_text(encoding="utf-8"))
        k = bm["kpi"]["S"]
        add("🏦", "Bankacılık Monitörü",
            f"{bm['donem_ad']} BDDK verileri: sektör aktifleri <b>{ht(k['aktif'], 1)} trilyon TL</b> (yıllık {ht(k['g_aktif'], 1, True)}%), "
            f"TP canlı krediler yıllık {ht(k['g_canliTP'], 1, True)}% (3 aylık yıllıklandırılmış {ht(k['g3_canliTP'], 1)}%); "
            f"NPL {ht(k['npl'], 2)}%, SYR {ht(k['syr'], 1)}%, ROE {ht(k['roe'], 1)}%. Aylık net kâr <b>{ht(k['netKar_m'], 1)} milyar TL</b>."
            + (f" {bm['gorunum']['baslik']}." if bm.get("gorunum") else ""), "bankacilik.html")
    except Exception as e:
        koru("bankacilik.html", e)
    try:   # Banka Kârlılık Analizi (banka kar/banka_kar_export.py üretir)
        bk = json.loads((DATA / "banka_kar.json").read_text(encoding="utf-8"))
        add("📈", "Banka Kârlılık Analizi", bk["ozet_html"], "banka-kar.html")
    except Exception as e:
        koru("banka-kar.html", e)
    try:   # Peer Grup Türev Analizi (banka kar/turev_export.py üretir)
        bt = json.loads((DATA / "banka_turev.json").read_text(encoding="utf-8"))
        add("🔁", "Peer Grup Türev Analizi", bt["ozet_html"], "banka-turev.html")
    except Exception as e:
        koru("banka-turev.html", e)
    try:
        c = pd.read_excel(BASE / "cari acik" / "cari_acik_son.xlsx")
        ccol = [x for x in c.columns if "Cari" in str(x)][0]
        L = c.iloc[-1]
        ek = ""
        vals = c[ccol].astype(float).tolist()
        if len(vals) >= 8:
            last4, prev4 = sum(vals[-4:]), sum(vals[-8:-4])
            kel = "açık" if last4 < 0 else "fazla"
            yon2 = "genişledi" if abs(last4) > abs(prev4) else "daraldı"
            ek = (f" Son dört çeyreğin (12 aylık) toplamı <b>{ht(abs(last4) / 1000)} milyar USD {kel}</b>; "
                  f"bir yıl öncesine göre {yon2}.")
        add("🌍", "Cari Denge",
            f"Son dönem ({L['Tarih']}) cari işlemler dengesi <b>{ht(L[ccol], 0)} milyon USD</b>.{ek}", "cari.html")
    except Exception as e:
        koru("cari.html", e)
    try:
        ka = pd.read_excel(BASE / "kredi mevduat" / "kredi_mevduat.xlsx", sheet_name="Kredi_Akim")
        ka["tarih"] = pd.to_datetime(ka["tarih"]); ka = ka.sort_values("tarih"); L = ka.iloc[-1]
        ek = ""
        if len(ka) >= 5:
            P = ka.iloc[-5]
            di = float(L["İhtiyaç Kredisi"] - P["İhtiyaç Kredisi"])
            dk = float(L["Konut Kredisi"] - P["Konut Kredisi"])
            wi = "geriledi" if di < 0 else "yükseldi"
            wk = "yükseldi" if dk > 0 else "geriledi"
            ek = (f" Son 4 haftada ihtiyaç kredisi faizi <b>{ht(abs(di), 2)} puan {wi}</b>, "
                  f"konut {ht(abs(dk), 2)} puan {wk}.")
        add("🏦", "Kredi Faizleri",
            f"Yeni kredi faizleri ({L['tarih'].strftime('%d.%m.%Y')}): İhtiyaç <b>%{ht(L.get('İhtiyaç Kredisi'), 2)}</b>, "
            f"Konut %{ht(L.get('Konut Kredisi'), 2)}, Ticari %{ht(L.get('Ticari Krediler'), 2)}.{ek}", "kredi.html")
    except Exception as e:
        koru("kredi.html", e)
    try:
        ma = pd.read_excel(BASE / "kredi mevduat" / "kredi_mevduat.xlsx", sheet_name="Mevduat_Akim")
        ma["tarih"] = pd.to_datetime(ma["tarih"]); ma = ma.sort_values("tarih"); L = ma.iloc[-1]
        ek = ""
        if len(ma) >= 5:
            dt_ = float(L["Toplam"] - ma.iloc[-5]["Toplam"])
            if abs(dt_) < 0.10:
                ek = " Son 4 haftada büyük ölçüde <b>yatay</b> seyretti."
            else:
                w = "yükseldi" if dt_ > 0 else "geriledi"
                ek = f" Son 4 haftada toplam mevduat faizi <b>{ht(abs(dt_), 2)} puan {w}</b>."
        add("💰", "Mevduat Faizleri",
            f"TL mevduat faizi toplam <b>%{ht(L.get('Toplam'), 2)}</b>; 3 ay %{ht(L.get('3 Aya Kadar Vadeli'), 2)}, "
            f"1 yıl %{ht(L.get('1 Yıla Kadar Vadeli'), 2)} ({L['tarih'].strftime('%d.%m.%Y')}).{ek}", "mevduat.html")
    except Exception as e:
        koru("mevduat.html", e)
    try:
        import bddk_analiz as ba
        tl_b, usd_b, _ = ba.load_latest(BASE / "bddk_data")
        if tl_b is not None:
            ba.dogrula(tl_b, usd_b)      # sayfa paketiyle aynı denetim: dosya çifti tutmuyorsa kart da önceki hâliyle kalır
            t1, t2, son, _ = ba.hesapla(tl_b, usd_b)

            def g(rows, lbl):
                return next((r for r in rows if r["label"] == lbl), {})

            def pp(v):
                return "—" if v is None else f"{v:+.1f}%".replace(".", ",")

            kr, mv = g(t1, "Toplam Krediler (TL)"), g(t2, "Toplam Mevduat (TL Cinsi)")
            tlm, ypm = g(t2, "TL Mevduat"), g(t2, "YP Mevduat (USD)")
            add("📑", "BDDK Bankacılık",
                f"{son.strftime('%d.%m.%Y')} haftası: toplam krediler (TL) haftalık <b>{pp(kr.get('hafta'))}</b> "
                f"(yıllık {pp(kr.get('yillik'))}), toplam mevduat <b>{pp(mv.get('hafta'))}</b> "
                f"(yıllık {pp(mv.get('yillik'))}). TL mevduat {pp(tlm.get('hafta'))}, "
                f"YP mevduat (USD) {pp(ypm.get('hafta'))}.", "bddk.html")
        else:
            koru("bddk.html", "bddk_data klasöründe okunabilir haftalık dosya yok")
    except Exception as e:
        koru("bddk.html", e)
    try:
        _, hz = _hazine_yukle()
        cv = "Genel Bilgiler / Valör Tarihi"
        L_t = hz[cv].max(); cy = int(L_t.year)
        ytd = hz[hz[cv].dt.year == cy]
        satis = float(ytd["Toplam Satış / Net (Bin TL)"].sum()) / 1e6
        s3 = hz[hz[cv] >= L_t - pd.DateOffset(months=3)]
        f3 = _wavg(s3["Kabul Edilen Faiz (%) / Ort. Yıllık Bileşik"], s3["Toplam Satış / Nominal (Bin TL)"])
        add("🏦", "Hazine İhaleleri",
            f"{cy} yılında TL cinsi iç borçlanmada toplam <b>{ht(satis)} milyar TL</b> (net) satış "
            f"({len(ytd)} ihraç, kira sertifikaları dahil; son: {L_t.strftime('%d.%m.%Y')}). Son 3 ayın "
            f"satış ağırlıklı ortalama bileşik faizi <b>%{ht(f3, 2)}</b>.", "hazine.html")
    except Exception as e:
        koru("hazine.html", e)
    try:
        fp = BASE / "tcmb dogrudan alım" / "tcmb_dogrudan_alim.xlsx"
        ta = pd.read_excel(fp, sheet_name="Doğrudan Alım İşlemleri")
        ta["İşlem Tarihi"] = pd.to_datetime(ta["İşlem Tarihi"], errors="coerce")
        ta = ta.dropna(subset=["İşlem Tarihi"])
        L_t = ta["İşlem Tarihi"].max(); cy = int(L_t.year)
        ytd = ta[ta["İşlem Tarihi"].dt.year == cy]
        alim = float(ytd["Kazanan Tutar (Nominal)"].sum()) / 1e6
        s3 = ta[ta["İşlem Tarihi"] >= L_t - pd.DateOffset(months=3)]
        f3 = _wavg(s3["Ortalama Bileşik Faiz"], s3["Kazanan Tutar (Nominal)"])
        add("🎯", "TCMB Doğrudan Alım",
            f"{cy} yılında doğrudan alım ihalelerinde toplam <b>{ht(alim)} milyar TL</b> (nominal) "
            f"işlem ({len(ytd)} işlem, son: {L_t.strftime('%d.%m.%Y')}). Son 3 ayın ortalama "
            f"bileşik faizi <b>%{ht(f3, 2)}</b>.", "tcmb-alim.html")
    except Exception as e:
        koru("tcmb-alim.html", e)
    try:
        td = BASE / "tcmb haftalık stok" / "output"

        def lv(n):
            d = pd.read_csv(td / f"raw_{n}.csv")
            return float(d.iloc[-1]["value"]), d.iloc[-1]["date"]

        hs, ld = lv("Hisse_Stok"); ds, ld2 = lv("DIBS_Stok")
        # İki stok da dolu ve aynı haftaya ait olmalı (eskiden eksik olan sıfır sayılır, kart "DİBS 0,0 milyar" yazardı)
        if pd.isna(hs) or pd.isna(ds) or ld != ld2:
            raise RuntimeError(f"stok serileri eksik ya da farklı haftalara ait (Hisse {ld}, DİBS {ld2})")
        stok = hs + ds
        base = (f"{ld} itibarıyla yurt dışı yerleşiklerin Türkiye menkul kıymet stoku "
                f"<b>{ht(stok / 1000)} milyar USD</b> (Hisse {ht(hs / 1000)}, DİBS {ht(ds / 1000)} milyar).")
        # Haftalık hareket dosyası okunamazsa kart YARIM yazılmaz (eskiden ikinci cümle sessizce düşer, metni değişen kart
        # bültende "yeni veri" diye duyurulurdu): hata dışarı çıkar, önceki kart korunur
        hx = pd.read_excel(td / "hareket.xlsx", sheet_name="Haftalik")
        hx["tarih"] = pd.to_datetime(hx["tarih"]); hx = hx.sort_values("tarih")
        hL = hx.iloc[-1]
        s4h = float(hx["toplam"].tail(4).sum())
        hy = hx[hx["tarih"].dt.year == int(hL["tarih"].year)]
        yflow = float(hy["toplam"].sum())
        isim = {"hisse": "Hisse", "dibs_kesin": "DİBS kesin", "dibs_dolayli": "DİBS dolaylı",
                "ost": "ÖST", "eurobond": "Eurobond"}
        ycomp = {k: float(hy[k].sum()) for k in isim}
        lider = max(ycomp, key=lambda k: ycomp[k])
        dibs_hafta = float(hL[["dibs_kesin", "dibs_dolayli"]].sum())
        ek = (f" Bu hafta toplam net yabancı hareketi <b>{ht(hL['toplam'] / 1000, 1, True)} milyar USD</b> "
              f"(Hisse {ht(hL['hisse'], 0, True)}, DİBS {ht(dibs_hafta, 0, True)}, "
              f"ÖST {ht(hL['ost'], 0, True)}, Eurobond {ht(hL['eurobond'], 0, True)} milyon); "
              f"son 4 haftada <b>{ht(s4h / 1000, 1, True)} milyar USD</b>. "
              f"Yılbaşından beri {ht(yflow / 1000, 1, True)} milyar USD giriş — en büyük katkı "
              f"<b>{isim[lider]} ({ht(ycomp[lider] / 1000, 1, True)} milyar)</b>.")
        add("📊", "Yabancı Menkul Kıymet Yatırımı", base + ek, "tcmb-stok.html")
    except Exception as e:
        koru("tcmb-stok.html", e)

    try:
        T = _tcmb_faiz_hesapla(); son = T["son"]
        pol, _ = son(T["g"], "politika"); nf, nf_t = son(T["g"], "net_fonlama"); tlref, _ = son(T["g"], "tlref")
        bp, bp_t = son(T["a"], "bek_piyasa"); k13, _ = son(T["h"], "kredi13_toplam"); pay, _ = son(T["h"], "tl_pay")
        add("🏛️", "Para Politikası",
            f"Politika faizi <b>%{ht(pol, 2)}</b>, TLREF %{ht(tlref, 2)}; TCMB net fonlaması "
            f"<b>{ht(nf, 0)} milyar TL</b> ({nf_t.strftime('%d.%m.%Y')}). Piyasa katılımcılarının 12 ay sonrası "
            f"enflasyon beklentisi <b>%{ht(bp, 2)}</b> ({AY[bp_t.month]}). Kur etkisinden arındırılmış kredi "
            f"büyümesi (13 hafta, yıllık.) <b>%{ht(k13, 1)}</b>, TL mevduat payı %{ht(pay, 1)}.", "tcmb-faiz.html")
    except Exception as e:
        koru("tcmb-faiz.html", e)
    try:
        dz = json.loads((DATA / "duzenleme.json").read_text(encoding="utf-8"))
        son = [o for o in dz["olaylar"] if o["onem"] >= 2][:3]
        add("⚖️", "Düzenleme Zaman Çizelgesi",
            f"{dz['kapsam']['ilk'][:4]} yılından bugüne TCMB, BDDK ve SPK'nın <b>{ht(dz['kapsam']['olay'], 0)} kararı</b> tek "
            "çizelgede, özet ve resmî kaynak bağlantısıyla. Son: " +
            "; ".join(f"<b>{o['tarih'][8:10]}.{o['tarih'][5:7]}</b> {o['kurum']} — {o['baslik']}" for o in son) + ".",
            "duzenlemeler.html")
    except Exception as e:
        koru("duzenlemeler.html", e)
    try:
        pd_ = json.loads((DATA / "piyasa_defter.json").read_text(encoding="utf-8"))
        add("📒", "Piyasa Defteri", pd_["ozet_html"] + " Günlük, haftalık ve aylık değişimlerle; Excel'e indirilebilir.", "piyasa-defteri.html")
    except Exception as e:
        koru("piyasa-defteri.html", e)
    try:
        pm = json.loads((DATA / "ppk_metin.json").read_text(encoding="utf-8"))["toplantilar"]
        son = pm[-1]
        add("🗣️", "PPK Karar Metni: Ne Değişti?",
            f"Para Politikası Kurulu'nun <b>{len(pm)} faiz kararı</b> metni; her biri bir önceki toplantıyla karşılaştırılır, eklenen "
            f"ve çıkarılan ifadeler renkle gösterilir. Son toplantı <b>{son['tarih'][8:10]}.{son['tarih'][5:7]}.{son['tarih'][:4]}</b>"
            + (f": {son['karar']}." if son.get("karar") else "."), "ppk-metin.html")
    except Exception as e:
        koru("ppk-metin.html", e)
    try:
        n_seri = len(json.loads((DATA / "atolye.json").read_text(encoding="utf-8"))["seriler"])
        add("🧪", "Grafik Atölyesi",
            f"Sitedeki <b>{n_seri} seriyi</b> tek grafikte karşılaştırın: politika faizi, kredi ve mevduat faizleri, enflasyon, "
            "rezervler, bütçe, bankacılık göstergeleri. Dönemi seçin, yıllık değişime çevirin, düzenleme kararlarını grafikte "
            "görün; resim ya da Excel olarak indirin.", "atolye.html")
    except Exception as e:
        koru("atolye.html", e)
    try:      # listenin SONUNA eklenir: home.json'daki sıra değişmesin (ana sayfa sırayı menüden okur)
        ib = json.loads((DATA / "ic_borc.json").read_text(encoding="utf-8"))
        bs, bt = ib["son"], ib["tablo"]
        gp = {g["ad"]: g["pay"] for g in ib["gruplar"]}
        add("🧾", "İç Borç Stoku",
            f"{bs['tarih'][8:10]}.{bs['tarih'][5:7]}.{bs['tarih'][:4]} itibarıyla iç borç stoku yazılı değerle <b>{ht(bs['toplam'] / 1000, 2)} trilyon TL</b>, "
            f"ortalama kalan vade <b>{ht(bs['vade'], 2)} yıl</b>. En büyük iki kalem {bt[0]['ad'].lower()} (<b>%{ht(bt[0]['pay'])}</b>) ve "
            f"{bt[1]['ad']} (<b>%{ht(bt[1]['pay'])}</b>); altın ve döviz cinsi kâğıtların payı %{ht(gp.get('Altın ve döviz cinsi', 0))}. "
            f"Önümüzdeki 12 ayda stokun %{ht(bs['yil12'])}'i itfa oluyor. Kâğıt türlerine göre stok, pay, vade ve tek tek kâğıt listesi.", "ic-borc.html")
    except Exception as e:
        koru("ic-borc.html", e)
    if (DATA / "dolarizasyon.json").exists():      # sıra menüden okunur; paket kurulmadıysa kart da yok
        try:
            dz = json.loads((DATA / "dolarizasyon.json").read_text(encoding="utf-8"))
            ds = dz["son"]
            metin = (f"{ds['tarih']} itibarıyla mevduatta yabancı para payı <b>%{ht(ds['pay'])}</b> (gerçek kişiler %{ht(ds['gk_pay'])}, tüzel kişiler "
                     f"%{ht(ds['tk_pay'])}); YP mevduat stoku {ht(ds['yp_usd'])} milyar USD. Fiyat etkisinden arındırılmış YP mevduat değişimi "
                     f"yılbaşından beri tahminen <b>{ht(ds['ytd_tahmin'], 1, True)} milyar USD</b>.")
            if dz.get("fon"):
                fy = dz["fon"]["son"]["yat"]
                metin += f" Yatırım fonlarında döviz ve altın payı <b>%{ht(fy['doviz_pay'] + fy['altin_pay'])}</b>."
            add("💵", "Dolarizasyon", metin, "dolarizasyon.html")
        except Exception as e:
            koru("dolarizasyon.html", e)
    if (DATA / "reel.json").exists():      # listenin SONUNA (sıra menüden okunur); paket kurulmadıysa kart da yok
        try:
            rs = json.loads((DATA / "reel.json").read_text(encoding="utf-8"))["son"]
            add("🏭", "Reel Ekonomi Göstergeleri",
                f"Sanayi üretimi {rs['sanayi_ay']} ayında yıllık <b>%{ht(rs['sanayi_yillik'])}</b> (aylık %{ht(rs['sanayi_aylik'])}); "
                f"perakende satış hacmi yıllık %{ht(rs['perakende_yillik'])}. Kapasite kullanım oranı ({rs['ongoru_ay']}) "
                f"<b>%{ht(rs['kko'])}</b>, reel kesim güveni {ht(rs['rkge'])}, tüketici güveni {ht(rs['tuketici'])}. İşsizlik "
                f"<b>%{ht(rs['issizlik'])}</b> ({rs['issizlik_ay']}). Konut satışları {rs['konut_ay']} ayında {ht(rs['konut'] / 1000)} bin "
                f"(yıllık %{ht(rs['konut_yillik'])}); konut fiyatları reel olarak yıllık %{ht(rs['kfe_reel'])}.", "reel-ekonomi.html")
        except Exception as e:
            koru("reel-ekonomi.html", e)
    if (DATA / "enflasyon_raporu.json").exists():      # listenin SONUNA (sıra menüden okunur). Kart yalnız yeni raporda ya da yeni yıl sonu verisinde değişir
        try:
            er = json.loads((DATA / "enflasyon_raporu.json").read_text(encoding="utf-8"))
            es = er["son"]
            esy = lambda v: ht(v, 0 if float(v) == int(v) else 1)
            add("🎯", "Enflasyon Raporu Tahminleri",
                f"TCMB'nin {es['rapor']} Enflasyon Raporu'nda yıl sonu enflasyon tahmini "
                + ", ".join(f"{y} için <b>%{esy(v)}</b>" for y, v in es["tahmin"].items())
                + f". {er['raporlar'][0]['rapor']} raporundan bu yana {es['adet']} raporda tahminlerin ve ara hedeflerin nasıl değiştiği, "
                "kontrol ufkundaki hedef ile gerçekleşme arasındaki fark.", "enflasyon-raporu.html")
        except Exception as e:
            koru("enflasyon-raporu.html", e)
    if (DATA / "dunya.json").exists():      # listenin SONUNA. Kart metni yalnız IMF görünümü yenilenince (yılda iki kez) değişir: piyasa verisi karta girmez
        try:
            dn = json.loads((DATA / "dunya.json").read_text(encoding="utf-8"))
            ds = dn["sira"]
            add("🌍", "Ülke Karşılaştırma",
                f"{ds['adet']} ülke yan yana (G20 ülkeleri, gelişen ülke eşleri ve Avrupa): büyüme, enflasyon, bütçe, kamu borcu, cari denge, tahvil faizleri, kredi notları, dış ticaret ve "
                f"asgari ücret. IMF'nin {dn['weo_surum']} görünümüne göre Türkiye {dn['ozet_yil']} GSYH'sinde <b>{ds['gsyh']}.</b>, "
                f"kişi başı gelirde {ds['kisi']}., büyüme tahmininde {ds['buyume']}. sırada.", "dunya.html")
        except Exception as e:
            koru("dunya.html", e)
    HOME_SORUN = dict(sorun)
    HOME_DENENEN = [c["link"] for c in cards if c.get("link")] + [l for l in sorun if all(c.get("link") != l for c in cards)]
    paket = {"updated": damga(), "cards": cards}
    if sorun:      # yalnız sorun varken yazılır (olağan koşuda paket biçimi değişmez); sabah kontrolcüsü de okur
        paket["sorun"] = list(sorun)
    dump("home.json", paket)


def build_sitemap():
    """site/sitemap.xml — her export'ta taze lastmod ile yazılır (SEO)."""
    sayfalar = ["", "gundem.html", "haftalik.html", "analiz.html", "abone.html", "piyasa-defteri.html", "duzenlemeler.html", "resmi-gazete.html", "yillik-takvim.html", "atolye.html", "tcmb-faiz.html", "ppk-metin.html", "enflasyon-raporu.html", "dunya.html", "tcmb-stok.html", "dth.html", "dolarizasyon.html", "carry-trade.html", "enflasyon.html", "net-rezerv.html",
                "cari.html", "kredi.html", "mevduat.html", "butce.html", "nakit.html", "ic-borc.html", "reel-ekonomi.html",
                "bddk.html", "bankacilik.html", "banka-kar.html", "banka-turev.html", "hazine.html", "tcmb-alim.html", "ozel-sektor-tahvilleri.html", "fonlar.html",
                "hesap-kredi.html", "hesap-mevduat.html", "hesap-maas.html", "hesap-tahvil.html"]
    bugun = datetime.now().strftime("%Y-%m-%d")
    satirlar = ['<?xml version="1.0" encoding="UTF-8"?>',
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for s in sayfalar:
        satirlar += ["  <url>", f"    <loc>https://ekordion.com.tr/{s}</loc>",
                     f"    <lastmod>{bugun}</lastmod>",
                     "    <changefreq>weekly</changefreq>", "  </url>"]
    satirlar.append("</urlset>")
    (BASE / "site" / "sitemap.xml").write_text("\n".join(satirlar) + "\n", encoding="utf-8")


def ozet_gom():
    """Dinamik özet cümlelerini sayfa HTML'lerine düz metin olarak gömer —
    arama motorları JS beklemeden her hafta taze içerik görür (JS yüklenince
    aynı metnin biçimli hâli üzerine yazılır)."""
    import re as _re
    esle = {"tcmb-stok.html": "tcmb_stok.json", "dth.html": "dth.json",
            "enflasyon.html": "enflasyon.json", "net-rezerv.html": "rezerv.json",
            "cari.html": "cari.json", "kredi.html": "kredi.json",
            "mevduat.html": "mevduat.json", "butce.html": "butce.json",
            "nakit.html": "nakit.json", "ic-borc.html": "ic_borc.json", "bddk.html": "bddk.json", "bankacilik.html": "bankacilik.json", "banka-kar.html": "banka_kar.json", "banka-turev.html": "banka_turev.json",
            "hazine.html": "hazine.json", "tcmb-alim.html": "tcmb_alim.json",
            "tcmb-faiz.html": "tcmb_faiz.json", "duzenlemeler.html": "duzenleme.json", "atolye.html": "atolye.json", "ppk-metin.html": "ppk_metin.json", "piyasa-defteri.html": "piyasa_defter.json",
            "carry-trade.html": "carry.json", "enflasyon-raporu.html": "enflasyon_raporu.json", "dunya.html": "dunya.json", "haftalik.html": "haftalik.json", "reel-ekonomi.html": "reel.json", "dolarizasyon.html": "dolarizasyon.json"}
    for sayfa, js in esle.items():
        if js in ("reel.json", "dolarizasyon.json", "enflasyon_raporu.json", "dunya.json") and not (DATA / js).exists():      # paket kurulmadıysa (reel.xlsx yok) gömülecek özet de yok
            continue
        try:
            d = json.loads((DATA / js).read_text(encoding="utf-8"))
            metin = _re.sub(r"<[^>]+>", "", d.get("ozet_html", "")).strip()
            if not metin:
                continue
            p = BASE / "site" / sayfa
            s = p.read_text(encoding="utf-8")
            yeni, n = _re.subn(r'(<div class="info-box" id="ozet">).*?(</div>)',
                               lambda m: m.group(1) + "📋 " + metin + m.group(2),
                               s, count=1, flags=_re.S)
            if n == 1 and yeni != s:
                p.write_text(yeni, encoding="utf-8")
        except Exception as e:
            print(f"  ~ özet gömülemedi ({sayfa}): {e}")


def _kosu_kaydet(adlar, hatalar):
    """Bu koşuda üretilemeyen paketleri ve önceki hâliyle korunan ana sayfa kartlarını site/data/kosu.json'a işler; sabah
    kontrolcüsü (kontrol/saglik_kontrol.py) okuyup haber verir. Kayıt tutulamazsa yayın durmaz."""
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("kosu_durumu", BASE / "kontrol" / "kosu_durumu.py")
        kd = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(kd)
        kd.guncelle("paket", adlar, hatalar, dosya=DATA / "kosu.json")
        if "home" not in hatalar:      # kart listesi yalnız ana sayfa paketi kurulabildiyse günceldir
            kd.guncelle("kart", HOME_DENENEN, HOME_SORUN, dosya=DATA / "kosu.json")
    except Exception as e:
        print(f"  ~ koşu durumu kaydedilemedi ({type(e).__name__}: {e})")


def main():
    print("Site verileri dışa aktarılıyor -> site/data/")
    ok, fail, hatalar = 0, 0, {}
    # Bir paket üretilemezse ÖNCEKİ dosyası yerinde kalır (her build_* dosyasını en sonda, tek seferde yazar), öbür paketler
    # üretilir. Koşu yine 1 ile biter; hangi paketin neden kaldığı kosu.json'a yazılır (bkz. _kosu_kaydet).
    paketler = [("banka_kar", build_banka_kar), ("duzenleme", build_duzenleme), ("tcmb_stok", build_tcmb_stok),
                ("dth", build_dth), ("enflasyon", build_enflasyon),
                ("dolarizasyon", build_dolarizasyon),
                ("reel", build_reel), ("takip", build_takip),             # enflasyondan sonra: reel konut fiyatı yıllık TÜFE'yi oradan okur
                ("butce", build_butce), ("nakit", build_nakit), ("ic_borc", build_ic_borc),
                ("enflasyon_raporu", build_enflasyon_raporu), ("dunya", build_dunya),      # enflasyondan sonra: yıl sonu gerçekleşmesini oradan okur
                ("rezerv", build_rezerv), ("kredi", build_kredi),
                ("mevduat", build_mevduat), ("cari", build_cari),
                ("bddk", build_bddk), ("hazine", build_hazine),
                ("tcmb_alim", build_tcmb_alim), ("tcmb_faiz", build_tcmb_faiz),
                ("rezerv_ozet", build_rezerv_ozet),   # rezerv, dolarizasyon ve tcmb_faiz paketlerinden sonra: üçünü de okur
                ("tahvil", build_tahvil),         # faiz ve mevduat paketlerinden sonra: TLREF ve USD faizini onlardan okur
                ("piyasa_defter", build_piyasa_defter), ("carry", build_carry),
                ("makro", build_makro),           # Makro Görünüm tablosunun ek serileri (bülten, gundem.html) + atölye
                ("atolye", build_atolye),         # öbür paketlerin yazdığı dosyaları okur
                ("haftalik", build_haftalik),     # öbür paketlerin yazdığı dosyaları okur; açıklama defterini ilerletir
                # Ana sayfa EN SONDA: kartlar öbür paketlerin bu koşuda yazdığı dosyalardan kurulur. Eskiden üçüncü sıradaydı;
                # carry, piyasa defteri ve atölye kartları bir koşu geriden geliyordu.
                ("home", build_home)]
    for name, fn in paketler:
        try:
            fn()
            ok += 1
        except Exception as e1:
            # Aralıklı/tek seferlik hatalar (ör. hazine'de nadir taşma) tekrarla geçiyor
            try:
                fn()
                ok += 1
                print(f"  ~ {name}: ilk deneme hatası ({e1}) — tekrar başarılı")
            except Exception as e2:
                fail += 1
                hatalar[name] = f"{type(e2).__name__}: {e2}"
                import traceback
                iz = traceback.format_exc().strip().splitlines()
                konum = next((s.strip() for s in reversed(iz) if "site_export" in s), "")
                print(f"  ✗ {name}: {e2}  [{konum}] — önceki paket yayında kalır")
    build_sitemap()
    ozet_gom()
    _kosu_kaydet([n for n, _ in paketler], hatalar)
    print(f"Bitti: {ok} paket yazıldı" + (f", {fail} hata" if fail else "") +
          " · sitemap + gömülü özetler tazelendi")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
