#!/usr/bin/env python3
"""Kalan vadeye göre kısa vadeli dış borç stoku (TCMB, aylık).

EVDS 'bie_kalanvade' (Milyon USD): vadesine bir yıl ya da daha az kalmış dış borç — Merkez Bankası, genel
hükümet, bankalar, diğer sektörler ve toplam. (Dış borç çevirme oranları 'bie_oderoll' bilerek alınmadı:
EVDS serisinin tanımı piyasada izlenen "uzun vadeli, 12 aylık" oranla aynı değil.)

Çıktı: dis_borc.xlsx (Aylik). Anahtar: EVDS_API_KEY.

YA HEP YA HİÇ: aşağıdakilerden biri tutmazsa dosya YAZILMAZ (hata → çıkış 1, önceki dosya durur):
  • istek boş dönemez; aylık dizi kesintisiz; stok serilerinde boş hücre yok;
  • toplam = Merkez Bankası + genel hükümet + bankalar + diğer sektörler (yuvarlama payıyla);
  • içinde bulunulan aydan ileri veri yok; son ay bugünden en çok ~4 ay eski;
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
OUT = Path(__file__).parent / "dis_borc.xlsx"
STOK = {"TP.KALANVADE.K1": "mb", "TP.KALANVADE.K4": "hukumet", "TP.KALANVADE.K5": "banka",
        "TP.KALANVADE.K12": "diger", "TP.KALANVADE.K20": "toplam"}
TOL = 3.0               # Milyon USD: alt kalemler tam sayıya yuvarlı
GECIKME = 130           # gün: son ayın sonu ile bugün arasındaki en büyük olağan aralık (veri ~45 gün gecikmeli)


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
                raise ValueError(f"EVDS boş yanıt verdi ({'-'.join(codes)}, {start} → {end})")
            return items
        except Exception as e:
            if d == 2:
                raise
            print(f"  EVDS deneme {d + 1} hatası ({type(e).__name__}) — yeniden")
            time.sleep(5 * (d + 1))


def tablo(items, eslem):
    rows = []
    for it in items:
        try:
            y, m = it["Tarih"].split("-"); t = pd.Timestamp(int(y), int(m), 1)
        except Exception:
            raise ValueError(f"beklenmeyen tarih biçimi: {it.get('Tarih')!r} (aylık 'YYYY-A' bekleniyordu)")
        row = {"tarih": t}
        for k, ad in eslem.items():
            v = it.get(k.replace(".", "_")); row[ad] = float(v) if v not in (None, "", "ND") else None
        rows.append(row)
    d = pd.DataFrame(rows).sort_values("tarih").reset_index(drop=True)
    kol = list(eslem.values())
    while len(d) and d.iloc[-1][kol].isna().all():      # sonda tümüyle boş ay = henüz yayımlanmadı
        d = d.iloc[:-1]
    return d


def denetle(a, bugun):
    if a.empty:
        raise ValueError("hiç dolu ay yok")
    tam = pd.date_range(a["tarih"].min(), a["tarih"].max(), freq="MS")
    if len(a) != len(tam) or a["tarih"].duplicated().any():
        eksik = [f"{t:%m.%Y}" for t in tam if t not in set(a["tarih"])]
        raise ValueError(f"aylık dizi kesintili (eksik: {', '.join(eksik[:6]) or 'yinelenen ay'})")
    kol = list(STOK.values())
    bos = [f"{r['tarih']:%m.%Y}" for _, r in a.iterrows() if r[kol].isna().any()]
    if bos:
        raise ValueError(f"stok serisinde boş hücre: {', '.join(bos[:6])}")
    kotu = a[(a["toplam"] - a["mb"] - a["hukumet"] - a["banka"] - a["diger"]).abs() > TOL]
    if len(kotu):
        raise ValueError(f"toplam ≠ kesimlerin toplamı: {', '.join(f'{t:%m.%Y}' for t in kotu['tarih'].tail(4))}")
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
    bugun = bugun_tarih(); son = bugun.strftime("%d-%m-%Y")
    print("Kısa vadeli dış borç (kalan vade) çekiliyor (EVDS)...")
    a = tablo(fetch(list(STOK), "01-07-2011", son), STOK)
    denetle(a, bugun)
    geri_gitmez(a)
    with pd.ExcelWriter(OUT) as w:
        a.to_excel(w, sheet_name="Aylik", index=False)
    L = a.iloc[-1]
    print(f"  {len(a)} ay → {L['tarih']:%m.%Y}: toplam {L['toplam'] / 1000:.1f} mlr USD (bankalar {L['banka'] / 1000:.1f} · "
          f"diğer sektörler {L['diger'] / 1000:.1f} · MB {L['mb'] / 1000:.1f} · hükümet {L['hukumet'] / 1000:.1f})")
    print(f"Kaydedildi: {OUT.name}")
    print("BAŞARILI")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback; traceback.print_exc()
        print(f"HATA: {e} — dosya YAZILMADI, önceki veri duruyor", file=sys.stderr); sys.exit(1)
