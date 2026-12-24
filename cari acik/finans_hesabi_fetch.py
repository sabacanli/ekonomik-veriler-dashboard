#!/usr/bin/env python3
"""Ödemeler dengesi finans hesabından seçilmiş kalemler (TCMB, aylık) — Cari Denge sayfasının
"döviz ihtiyacı" ve "dış kredi çevirme oranı" bölümleri için.

EVDS 'bie_odeayrsunum6' (Milyon USD):
  cari         Q1    Cari İşlemler Hesabı
  nhn          Q210  Net Hata ve Noksan
  pv_toplam    Q115  Portföy yatırımları — net varlık edinimi (yerleşiklerin yurt dışı menkul kıymet alımı)
  pv_hukumet   Q116  … genel hükümet      pv_banka Q117 … bankalar      pv_diger Q118 … diğer sektörler
  mevduat      Q142  Efektif ve mevduatlar — net varlık edinimi, diğer sektörler (yurt dışı banka hesapları)
  gayrimenkul  Q211  Bilgi için: yerleşiklerin yurt dışında gayrimenkul edinimi
  kripto       Q217  Bilgi için: karşı yükümlülük oluşturmayan kripto varlıklar (2021'den; eksi = alım)
  bk_kul/bk_odeme   Q169/Q170  Bankalar — uzun vadeli kredi kullanımı / geri ödemesi
  ds_kul/ds_odeme   Q182/Q183  Diğer sektörler — uzun vadeli kredi kullanımı / geri ödemesi

Çıktı: finans_hesabi.xlsx (Aylik). Anahtar: EVDS_API_KEY.

YA HEP YA HİÇ: aşağıdakilerden biri tutmazsa dosya YAZILMAZ (hata → çıkış 1, önceki dosya durur):
  • istek boş dönemez; aylık dizi kesintisiz; hiçbir seride boş hücre yok (kripto 2021 öncesi 0 sayılır);
  • portföy varlık edinimi = genel hükümet + bankalar + diğer sektörler (yuvarlama payıyla);
  • kredi kullanımı ≥ 0 ve geri ödeme ≥ 0; içinde bulunulan aydan ileri veri yok; son ay bugünden en çok ~4 ay eski;
  • yeni tablo önceki dosyadan geriye gitmez.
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
OUT = Path(__file__).parent / "finans_hesabi.xlsx"
G = "TP.ODEAYRSUNUM6."
SERI = {G + "Q1": "cari", G + "Q210": "nhn", G + "Q115": "pv_toplam", G + "Q116": "pv_hukumet", G + "Q117": "pv_banka",
        G + "Q118": "pv_diger", G + "Q142": "mevduat", G + "Q211": "gayrimenkul", G + "Q217": "kripto",
        G + "Q169": "bk_kul", G + "Q170": "bk_odeme", G + "Q182": "ds_kul", G + "Q183": "ds_odeme"}
BAS = "01-01-2010"
KRIPTO_BAS = pd.Timestamp(2021, 1, 1)
TOL = 3.0               # Milyon USD: alt kalemler tam sayıya yuvarlı
GECIKME = 130           # gün: son ayın sonu ile bugün arasındaki en büyük olağan aralık (veri ~45 gün gecikmeli)


def bugun_tarih():
    return dt.date.today()


def fetch(codes, start, end):
    """EVDS isteği (3 deneme). 200 koduyla boş yanıt da hatadır."""
    url = f"{BASE_URL}/series={'-'.join(codes)}&startDate={start}&endDate={end}&type=json&frequency=5"
    for d in range(3):
        try:
            r = requests.get(url, headers={"key": KEY, "User-Agent": "Mozilla/5.0"}, timeout=90)
            r.raise_for_status()
            items = r.json().get("items") or []
            if not items:
                raise ValueError(f"EVDS boş yanıt verdi ({start} → {end})")
            return items
        except Exception as e:
            if d == 2:
                raise
            print(f"  EVDS deneme {d + 1} hatası ({type(e).__name__}) — yeniden")
            time.sleep(5 * (d + 1))


def tablo(items):
    rows = []
    for it in items:
        try:
            y, m = it["Tarih"].split("-"); t = pd.Timestamp(int(y), int(m), 1)
        except Exception:
            raise ValueError(f"beklenmeyen tarih biçimi: {it.get('Tarih')!r} (aylık 'YYYY-A' bekleniyordu)")
        row = {"tarih": t}
        for k, ad in SERI.items():
            v = it.get(k.replace(".", "_")); row[ad] = float(v) if v not in (None, "", "ND") else None
        rows.append(row)
    d = pd.DataFrame(rows).sort_values("tarih").reset_index(drop=True)
    kol = list(SERI.values())
    while len(d) and d.iloc[-1][kol].isna().all():      # sonda tümüyle boş ay = henüz yayımlanmadı
        d = d.iloc[:-1]
    d.loc[d["tarih"] < KRIPTO_BAS, "kripto"] = d.loc[d["tarih"] < KRIPTO_BAS, "kripto"].fillna(0.0)      # seri 2021'de başlar
    return d


def denetle(a, bugun):
    if len(a) < 150:
        raise ValueError(f"yalnız {len(a)} ay var")
    tam = pd.date_range(a["tarih"].min(), a["tarih"].max(), freq="MS")
    if len(a) != len(tam) or a["tarih"].duplicated().any():
        eksik = [f"{t:%m.%Y}" for t in tam if t not in set(a["tarih"])]
        raise ValueError(f"aylık dizi kesintili (eksik: {', '.join(eksik[:6]) or 'yinelenen ay'})")
    kol = list(SERI.values())
    bos = [f"{r['tarih']:%m.%Y}" for _, r in a.iterrows() if r[kol].isna().any()]
    if bos:
        raise ValueError(f"boş hücre: {', '.join(bos[:6])}")
    kotu = a[(a["pv_toplam"] - a["pv_hukumet"] - a["pv_banka"] - a["pv_diger"]).abs() > TOL]
    if len(kotu):
        raise ValueError(f"portföy varlık edinimi ≠ kesimlerin toplamı: {', '.join(f'{t:%m.%Y}' for t in kotu['tarih'].tail(4))}")
    for k in ("bk_kul", "bk_odeme", "ds_kul", "ds_odeme"):
        if (a[k] < 0).any():
            raise ValueError(f"{k} eksi değer içeriyor (kullanım ve geri ödeme artı işaretli beklenir)")
    son = a["tarih"].max()
    if son >= pd.Timestamp(bugun.year, bugun.month, 1):
        raise ValueError(f"içinde bulunulan aydan ileri veri var ({son:%m.%Y})")
    if (pd.Timestamp(bugun) - (son + pd.offsets.MonthEnd(0))).days > GECIKME:
        raise ValueError(f"son ay çok eski ({son:%m.%Y})")


def geri_gitmez(a):
    if not OUT.exists():
        return
    try:
        eski = pd.to_datetime(pd.read_excel(OUT, sheet_name="Aylik")["tarih"]).max()
    except Exception as e:
        print(f"  UYARI: önceki {OUT.name} okunamadı ({type(e).__name__}) — geriye gitme denetimi atlandı")
        return
    if a["tarih"].max() < eski:
        raise ValueError(f"yeni tablonun son ayı ({a['tarih'].max():%m.%Y}) önceki dosyadan ({eski:%m.%Y}) eski")


def main():
    if not KEY:
        print("HATA: EVDS_API_KEY tanımlı değil", file=sys.stderr); sys.exit(1)
    bugun = bugun_tarih()
    print("Finans hesabı kalemleri çekiliyor (EVDS)...")
    a = tablo(fetch(list(SERI), BAS, bugun.strftime("%d-%m-%Y")))
    denetle(a, bugun)
    geri_gitmez(a)
    with pd.ExcelWriter(OUT) as w:
        a.to_excel(w, sheet_name="Aylik", index=False)
    s = a.tail(12).sum(numeric_only=True) / 1000
    L = a.iloc[-1]
    print(f"  {len(a)} ay → {L['tarih']:%m.%Y}: son 12 ay cari {s['cari']:.1f} · yurt dışı menkul kıymet alımı (banka dışı) "
          f"{s['pv_toplam'] - s['pv_banka']:.1f} · net hata noksan {s['nhn']:.1f} mlr USD · uzun vadeli kredi çevirme: bankalar "
          f"%{100 * s['bk_kul'] / s['bk_odeme']:.0f}, diğer sektörler %{100 * s['ds_kul'] / s['ds_odeme']:.0f}")
    print(f"Kaydedildi: {OUT.name}")
    print("BAŞARILI")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback; traceback.print_exc()
        print(f"HATA: {e} — dosya YAZILMADI, önceki veri duruyor", file=sys.stderr); sys.exit(1)
