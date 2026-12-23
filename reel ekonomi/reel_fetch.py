#!/usr/bin/env python3
"""Reel ekonomi göstergeleri (aylık) — TÜİK ve TCMB serileri, EVDS üzerinden.

Üretim ve talep: sanayi üretim endeksi (mevsim-takvim arındırılmış + takvim arındırılmış), perakende satış hacmi.
Öncü göstergeler: imalat kapasite kullanım oranı, reel kesim güven endeksi, sabit sermaye yatırım eğilimi, tüketici güveni.
İşgücü: işsizlik ve işgücüne katılma oranı (mevsim arındırılmış). Konut: satışlar (toplam, ipotekli), konut fiyat endeksi.

Kart harcamaları: banka ve kredi kartı harcama tutarı (TCMB, haftalık, bin TL) — ayrı sayfada (Haftalik).

Çıktı: reel.xlsx (Aylik, Haftalik). Seriler ayrı tarihlerde yayımlanır; bir serinin son ayları boş olabilir. Anahtar: EVDS_API_KEY.

YA HEP YA HİÇ: aşağıdakilerden biri tutmazsa dosya YAZILMAZ (çıkış 1, önceki dosya durur):
  • her istek dolu döner; aylık dizi kesintisiz; içinde bulunulan aydan ileri veri yok;
  • her serinin ilk dolu ayından son dolu ayına kadar boşluğu yok; son dolu ayı olağan yayın gecikmesinden eski değil;
  • değerler akla yatkın aralıkta; ipotekli satış ≤ toplam satış;
  • hiçbir seri önceki dosyadaki son ayından geriye gitmez.
"""
import os
import sys
import time
import datetime as dt
from pathlib import Path

import pandas as pd
import requests

BASE_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"
KEY = os.environ.get("EVDS_API_KEY") or os.environ.get("TCMB_API_KEY")
OUT = Path(__file__).parent / "reel.xlsx"
BASLANGIC = "01-01-2013"
# kod: (kolon, en küçük, en büyük, son dolu ayın sonundan bugüne en çok kaç gün)
SERILER = {
    "TP.TSANAYMT2021.BCD": ("sanayi_ma", 20, 400, 110),
    "TP.TSANAYTKVM2021.BCD": ("sanayi_ta", 20, 400, 110),
    "TP.TICSATENDMTEA.G47": ("perakende_ma", 20, 600, 110),
    "TP.TICSATENDTEA.G47": ("perakende_ta", 20, 600, 110),
    "TP.KKO.MA": ("kko", 40, 95, 50),
    "TP.GY1.N2.MA": ("rkge", 40, 150, 50),
    "TP.GY8.N2.MA": ("yatirim", 40, 180, 50),
    "TP.TG2.Y01": ("tuketici", 40, 130, 50),
    "TP.MEA.TOPLAM.TIG08": ("issizlik", 3, 30, 110),
    "TP.MEA.TOPLAM.TIG06": ("katilim", 35, 70, 110),
    "TP.AKONUTSAT1.KTRTOPLAM": ("konut", 10000, 500000, 80),
    "TP.AKONUTSAT2.KTRTOPLAM": ("konut_ipotekli", 500, 300000, 80),
    "TP.KFE.TR": ("kfe", 1, 100000, 110),
}
GRUPLAR = [["TP.TSANAYMT2021.BCD", "TP.TSANAYTKVM2021.BCD", "TP.TICSATENDMTEA.G47", "TP.TICSATENDTEA.G47"],
           ["TP.KKO.MA", "TP.GY1.N2.MA", "TP.GY8.N2.MA", "TP.TG2.Y01"],
           ["TP.MEA.TOPLAM.TIG08", "TP.MEA.TOPLAM.TIG06"],
           ["TP.AKONUTSAT1.KTRTOPLAM", "TP.AKONUTSAT2.KTRTOPLAM", "TP.KFE.TR"]]


KART_KOD = "TP.KKHARTUT.KT1"      # banka kartı + kredi kartı harcama tutarı, toplam (haftalık, Cuma; bin TL)
KART_BAYAT = 30                   # gün: seri ~1-2 hafta gecikmeli yayımlanır


def kart_tablo(bugun):
    rows = []
    for it in fetch([KART_KOD], "01-01-2014", bugun.strftime("%d-%m-%Y")):
        v = it.get(KART_KOD.replace(".", "_"))
        if v in (None, "", "ND"):
            continue
        try:
            t = pd.Timestamp(dt.datetime.strptime(it["Tarih"], "%d-%m-%Y"))
        except Exception:
            raise ValueError(f"beklenmeyen tarih biçimi: {it.get('Tarih')!r} (haftalık 'GG-AA-YYYY' bekleniyordu)")
        rows.append({"tarih": t, "kart": float(v) / 1e6})      # bin TL → milyar TL
    h = pd.DataFrame(rows).sort_values("tarih").reset_index(drop=True)
    if h.empty or h["tarih"].duplicated().any():
        raise ValueError("kart harcamaları: boş ya da yinelenen hafta")
    aralik = h["tarih"].diff().dt.days.dropna()
    if (aralik != 7).any():
        i = aralik[aralik != 7].index[-1]
        raise ValueError(f"kart harcamaları haftalık dizisi kesintili ({h.loc[i - 1, 'tarih']:%d.%m.%Y} → {h.loc[i, 'tarih']:%d.%m.%Y})")
    if (h["kart"] <= 0).any():
        raise ValueError("kart harcamalarında sıfır ya da eksi tutar")
    if h["tarih"].max() > pd.Timestamp(bugun) or (pd.Timestamp(bugun) - h["tarih"].max()).days > KART_BAYAT:
        raise ValueError(f"kart harcamaları bayat ya da ileri tarihli: son hafta {h['tarih'].max():%d.%m.%Y}")
    return h


def bugun_tarih():
    return dt.date.today()


def fetch(codes, start, end):
    """EVDS isteği (3 deneme). 200 koduyla boş yanıt da hatadır."""
    url = f"{BASE_URL}/series={'-'.join(codes)}&startDate={start}&endDate={end}&type=json"
    for d in range(3):
        try:
            r = requests.get(url, headers={"key": KEY, "User-Agent": "Mozilla/5.0"}, timeout=60)
            r.raise_for_status()
            items = r.json().get("items") or []
            if not items:
                raise ValueError(f"EVDS boş yanıt verdi ({codes[0]}…, {start} → {end})")
            return items
        except Exception as e:
            if d == 2:
                raise
            print(f"  EVDS deneme {d + 1} hatası ({type(e).__name__}) — yeniden")
            time.sleep(5 * (d + 1))


def tablo(items, kodlar):
    rows = []
    for it in items:
        try:
            y, m = it["Tarih"].split("-"); t = pd.Timestamp(int(y), int(m), 1)
        except Exception:
            raise ValueError(f"beklenmeyen tarih biçimi: {it.get('Tarih')!r} (aylık 'YYYY-A' bekleniyordu)")
        row = {"tarih": t}
        for k in kodlar:
            v = it.get(k.replace(".", "_")); row[SERILER[k][0]] = float(v) if v not in (None, "", "ND") else None
        rows.append(row)
    return pd.DataFrame(rows).drop_duplicates("tarih").set_index("tarih").sort_index()


def denetle(a, bugun):
    if a.empty:
        raise ValueError("hiç veri yok")
    if list(a["tarih"]) != list(pd.date_range(a["tarih"].min(), a["tarih"].max(), freq="MS")):
        raise ValueError("aylık dizi kesintili")
    if a["tarih"].max() > pd.Timestamp(bugun.year, bugun.month, 1):
        raise ValueError(f"içinde bulunulan aydan ileri veri var ({a['tarih'].max():%m.%Y})")
    for _, (kol, alt, ust, gecikme) in SERILER.items():
        s = a.set_index("tarih")[kol].dropna()
        if s.empty:
            raise ValueError(f"{kol} serisi hiç gelmedi")
        ic = a.set_index("tarih")[kol].loc[s.index.min():s.index.max()]
        if ic.isna().any():
            raise ValueError(f"{kol} serisinde boşluk: {', '.join(f'{t:%m.%Y}' for t in ic[ic.isna()].index[:5])}")
        if not s.between(alt, ust).all():
            k = s[~s.between(alt, ust)]
            raise ValueError(f"{kol} akıl dışı değer: {k.index[-1]:%m.%Y} = {k.iloc[-1]}")
        yas = (pd.Timestamp(bugun) - (s.index.max() + pd.offsets.MonthEnd(0))).days
        if yas > gecikme:
            raise ValueError(f"{kol} serisi bayat: son ay {s.index.max():%m.%Y} ({yas} gün)")
    k = a.dropna(subset=["konut", "konut_ipotekli"])
    if (k["konut_ipotekli"] > k["konut"]).any():
        raise ValueError("ipotekli konut satışı toplam satıştan büyük")


def geri_gitmez(a):
    if not OUT.exists():
        return
    try:
        e = pd.read_excel(OUT, sheet_name="Aylik"); e["tarih"] = pd.to_datetime(e["tarih"])
    except Exception as ex:
        print(f"  UYARI: önceki {OUT.name} okunamadı ({type(ex).__name__}) — geriye gitme denetimi atlandı")
        return
    for _, (kol, *_r) in SERILER.items():
        if kol not in e.columns:
            continue
        eski = e.dropna(subset=[kol])["tarih"].max(); yeni = a.dropna(subset=[kol])["tarih"].max()
        if pd.notna(eski) and yeni < eski:
            raise ValueError(f"{kol}: yeni tablonun son ayı ({yeni:%m.%Y}) önceki dosyadan ({eski:%m.%Y}) eski")


def main():
    if not KEY:
        print("HATA: EVDS_API_KEY tanımlı değil", file=sys.stderr); sys.exit(1)
    bugun = bugun_tarih(); son = bugun.strftime("%d-%m-%Y")
    print("Reel ekonomi göstergeleri çekiliyor (EVDS)...")
    a = pd.concat([tablo(fetch(g, BASLANGIC, son), g) for g in GRUPLAR], axis=1).sort_index()
    a = a.dropna(how="all").reset_index().rename(columns={"index": "tarih"})
    denetle(a, bugun)
    geri_gitmez(a)
    h = kart_tablo(bugun)
    if OUT.exists():
        try:
            eh = pd.to_datetime(pd.read_excel(OUT, sheet_name="Haftalik")["tarih"]).max()
        except Exception:
            eh = None                                    # önceki dosyada haftalık sayfa yok (ilk koşu)
        if eh is not None and h["tarih"].max() < eh:
            raise ValueError(f"kart harcamaları: yeni tablonun son haftası ({h['tarih'].max():%d.%m.%Y}) önceki dosyadan ({eh:%d.%m.%Y}) eski")
    gecici = OUT.with_name(OUT.stem + ".yazim.xlsx")
    try:
        with pd.ExcelWriter(gecici) as w:
            a.to_excel(w, sheet_name="Aylik", index=False)
            h.to_excel(w, sheet_name="Haftalik", index=False)
        os.replace(gecici, OUT)
    finally:
        if gecici.exists():
            gecici.unlink()
    for _, (kol, *_r) in SERILER.items():
        s = a.dropna(subset=[kol]).iloc[-1]
        print(f"  {kol:15s} {s['tarih']:%m.%Y}  {s[kol]:,.1f}")
    print(f"  {'kart (haftalık)':15s} {h['tarih'].max():%d.%m.%Y}  {h['kart'].iloc[-1]:,.1f} milyar TL")
    print(f"Kaydedildi: {OUT.name}")
    print("BAŞARILI")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback; traceback.print_exc()
        print(f"HATA: {e} — dosya YAZILMADI, önceki veri duruyor", file=sys.stderr); sys.exit(1)
