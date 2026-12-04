#!/usr/bin/env python3
"""Cari denge bileşenleri — altın, enerji ve diğer (Moody's "credit effects" görünümü).

EVDS 'bie_hariccariacik' (aylık, Milyon USD): cari işlemler hesabı, parasal olmayan altın net, enerji
(27. fasıl) net, altın ve enerji hariç cari denge. GSYH'ye oran için: cari fiyatlarla çeyreklik GSYH
(Bin TL) çeyrek ortalama USD/TL kuruyla dolara çevrilir, son 4 çeyrek toplanır (yıllıklandırılmış GSYH).
Her ay: 12 aylık hareketli toplam bileşenler ÷ o ay itibarıyla bilinen son 4 çeyrek GSYH (USD).

Çıktı: cari_bilesen.xlsx  (Aylik: tutarlar Milyar USD ve GSYH oranları %; Ceyrek: GSYH USD)
Anahtar: EVDS_API_KEY.

YA HEP YA HİÇ (05.12.2026): eski sürümde EVDS'nin 200 koduyla BOŞ döndürdüğü bir istek "veri yok" sayılıyordu. Yıllık
USD/TL pencerelerinden biri boş gelirse o yılın çeyreklerinde GSYH dolara çevrilemiyor, son aylar sessizce ESKİ bir
çeyreğin GSYH'sine bölünüyor ve yanlış "GSYH'nin %…" oranı yayımlanıyordu. Artık şu denetimlerden biri tutmazsa dosya
YAZILMAZ (hata → çıkış 1, önceki dosya durur):
  • hiçbir istek boş dönemez (yalnız yeni yılın ilk haftasındaki kur penceresi boş olabilir);
  • aylık dizi kesintisiz, dört seride boş hücre yok, cari = altın + enerji + diğer; içinde bulunulan aydan ileri veri yok;
  • GSYH çeyrekleri kesintisiz; GSYH'si olan her çeyrekte en az 50 günlük kur gözlemi var;
  • 12. aydan sonra her ayda oranlar dolu ve son 12 ayda kullanılan GSYH dönemi ay sonundan en çok ~6 ay eski;
  • yeni tablo önceki dosyadan geriye gitmez (son ay ve son GSYH çeyreği).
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
OUT = Path(__file__).parent / "cari_bilesen.xlsx"
AYLIK = {"TP.HARICCARIACIK.K1": "cari", "TP.HARICCARIACIK.K4": "altin", "TP.HARICCARIACIK.K7": "enerji",
         "TP.HARICCARIACIK.K10": "diger"}


def bugun_tarih():
    return dt.date.today()


def fetch(codes, start, end, bos_olabilir=False):
    """EVDS isteği (3 deneme). 200 koduyla boş yanıt da hatadır — yalnız bos_olabilir=True ise [] döner."""
    url = f"{BASE_URL}/series={'-'.join(codes)}&startDate={start}&endDate={end}&type=json"
    for d in range(3):
        try:
            r = requests.get(url, headers={"key": KEY, "User-Agent": "Mozilla/5.0"}, timeout=60)
            r.raise_for_status()
            items = r.json().get("items") or []
            if not items and not bos_olabilir:
                raise ValueError(f"EVDS boş yanıt verdi ({'-'.join(codes)}, {start} → {end})")
            return items
        except Exception as e:
            if d == 2:
                raise
            print(f"  EVDS deneme {d + 1} hatası ({type(e).__name__}) — yeniden")
            time.sleep(5 * (d + 1))


KUR_ALT_SINIR = 50      # bir çeyrekte en az bu kadar günlük kur gözlemi (tam çeyrek ~62-65 iş günü)
TOL = 0.0015            # Milyar USD (1,5 milyon USD) — seriler tam sayı milyon USD
GSYH_GECIKME = 190      # gün: ay sonu ile kullanılan GSYH çeyreği arasındaki en büyük olağan aralık (~3 ay + yayın gecikmesi)


def denetle_aylik(a, bugun):
    tam = pd.date_range(a["tarih"].min(), a["tarih"].max(), freq="MS")
    if len(a) != len(tam) or a["tarih"].duplicated().any():
        eksik = [f"{t:%m.%Y}" for t in tam if t not in set(a["tarih"])]
        raise ValueError(f"aylık dizi kesintili (eksik: {', '.join(eksik[:6]) or 'yinelenen ay'})")
    kol = list(AYLIK.values())
    bos = [f"{r['tarih']:%m.%Y} ({', '.join(k for k in kol if pd.isna(r[k]))})" for _, r in a.iterrows() if r[kol].isna().any()]
    if bos:
        raise ValueError(f"boş hücre: {'; '.join(bos[:5])}" + (f" (+{len(bos) - 5} ay)" if len(bos) > 5 else ""))
    kotu = a[(a["cari"] - a["altin"] - a["enerji"] - a["diger"]).abs() > TOL]
    if len(kotu):
        raise ValueError(f"cari ≠ altın + enerji + diğer: {', '.join(f'{t:%m.%Y}' for t in kotu['tarih'].tail(4))}")
    if a["tarih"].max() >= pd.Timestamp(bugun.year, bugun.month, 1):
        raise ValueError(f"içinde bulunulan aydan ileri veri var ({a['tarih'].max():%m.%Y})")


def denetle_ceyrek(c, kur_say):
    ceyrekler = list(c["ceyrek"])
    if ceyrekler != list(pd.period_range(ceyrekler[0], ceyrekler[-1], freq="Q")):
        raise ValueError("GSYH çeyrekleri kesintili")
    az = [f"{q} ({int(kur_say.get(q, 0))} gün)" for q in ceyrekler if kur_say.get(q, 0) < KUR_ALT_SINIR]
    if az:
        raise ValueError(f"kur gözlemi eksik çeyrek: {', '.join(az[:6])}")
    if c["gsyh_usd"].isna().any() or c["gsyh_4c_usd"].iloc[3:].isna().any():
        raise ValueError("GSYH (USD) hesaplanamayan çeyrek var")


def denetle_sonuc(a):
    oran = [k + "_gsyh" for k in ["cari", "altin", "enerji", "diger"]] + ["gsyh_4c_usd"]
    bos = a.iloc[11:][a.iloc[11:][oran].isna().any(axis=1)]
    if len(bos):
        raise ValueError(f"GSYH oranı hesaplanamayan ay: {', '.join(f'{t:%m.%Y}' for t in bos['tarih'].tail(4))}")
    son = a.tail(12)
    gec = son[(son["tarih"] + pd.offsets.MonthEnd(0) - son["gsyh_tarih"]).dt.days > GSYH_GECIKME]
    if len(gec):
        r = gec.iloc[-1]
        raise ValueError(f"{r['tarih']:%m.%Y} için kullanılan GSYH dönemi çok eski ({r['gsyh_tarih']:%d.%m.%Y})")


def geri_gitmez(a, c):
    if not OUT.exists():
        return
    try:
        eski_ay = pd.to_datetime(pd.read_excel(OUT, sheet_name="Aylik")["tarih"]).max()
        eski_c = pd.to_datetime(pd.read_excel(OUT, sheet_name="Ceyrek")["tarih"]).max()
    except Exception as e:
        print(f"  UYARI: önceki {OUT.name} okunamadı ({type(e).__name__}) — geriye gitme denetimi atlandı")
        return
    if a["tarih"].max() < eski_ay:
        raise ValueError(f"yeni tablonun son ayı ({a['tarih'].max():%m.%Y}) önceki dosyadan ({eski_ay:%m.%Y}) eski")
    if c["tarih"].max() < eski_c:
        raise ValueError(f"yeni tablonun son GSYH çeyreği ({c['tarih'].max():%d.%m.%Y}) önceki dosyadan ({eski_c:%d.%m.%Y}) eski")


def main():
    if not KEY:
        print("HATA: EVDS_API_KEY tanımlı değil", file=sys.stderr); sys.exit(1)
    bugun = bugun_tarih(); son = bugun.strftime("%d-%m-%Y")
    print("Cari denge bileşenleri çekiliyor (EVDS)...")

    rows = []
    for it in fetch(list(AYLIK), "01-01-2008", son):
        try:
            y, m = it["Tarih"].split("-"); t = pd.Timestamp(int(y), int(m), 1)
        except Exception:
            raise ValueError(f"beklenmeyen tarih biçimi: {it.get('Tarih')!r} (aylık 'YYYY-A' bekleniyordu)")
        row = {"tarih": t}
        for k, ad in AYLIK.items():
            v = it.get(k.replace(".", "_")); row[ad] = float(v) / 1000 if v not in (None, "", "ND") else None
        rows.append(row)
    a = pd.DataFrame(rows).sort_values("tarih").reset_index(drop=True)      # Milyar USD
    while len(a) and a.iloc[-1][list(AYLIK.values())].isna().all():      # sonda tümüyle boş ay = henüz yayımlanmadı
        a = a.iloc[:-1]
    if a.empty:
        raise ValueError("hiç dolu ay yok")
    denetle_aylik(a, bugun)
    print(f"  aylık: {len(a)} ay → {a['tarih'].max().date()}")

    # USD/TL günlük → çeyrek ortalaması (yıl pencereleriyle)
    kur = []
    for yil in range(2008, bugun.year + 1):
        e = son if yil == bugun.year else f"31-12-{yil}"
        # yeni yılın ilk haftasında henüz kur gözlemi olmayabilir; bunun dışında boş pencere hatadır
        yeni_yil = yil == bugun.year and (bugun - dt.date(yil, 1, 1)).days < 7
        for it in fetch(["TP.DK.USD.A"], f"01-01-{yil}", e, bos_olabilir=yeni_yil):
            v = it.get("TP_DK_USD_A")
            if v not in (None, "", "ND"):
                kur.append((pd.Timestamp(dt.datetime.strptime(it["Tarih"], "%d-%m-%Y")), float(v)))
    kur = pd.DataFrame(kur, columns=["tarih", "usd"])
    kur["ceyrek"] = kur["tarih"].dt.to_period("Q")
    kur_c = kur.groupby("ceyrek")["usd"].mean()
    kur_say = kur.groupby("ceyrek")["usd"].count()

    q = []
    for it in fetch(["TP.GSYIH20.BY.B1GQ"], "01-01-2008", son):
        v = it.get("TP_GSYIH20_BY_B1GQ")
        if v in (None, "", "ND"):
            continue
        y, qq = it["Tarih"].split("-Q")
        q.append({"ceyrek": pd.Period(f"{y}Q{qq}"), "gsyh_tl": float(v) / 1e6})   # Bin TL → Milyar TL
    c = pd.DataFrame(q).sort_values("ceyrek").reset_index(drop=True)
    c["usd_ort"] = c["ceyrek"].map(kur_c)
    c["gsyh_usd"] = c["gsyh_tl"] / c["usd_ort"]                  # Milyar USD
    c["gsyh_4c_usd"] = c["gsyh_usd"].rolling(4).sum()
    c["tarih"] = c["ceyrek"].dt.to_timestamp(how="end").dt.normalize()   # çeyreğin son günü
    denetle_ceyrek(c, kur_say)
    print(f"  GSYH: {len(c)} çeyrek → {c['ceyrek'].max()} · son 4 çeyrek {c['gsyh_4c_usd'].iloc[-1]:,.0f} milyar USD")

    for kol in ["cari", "altin", "enerji", "diger"]:
        a[kol + "_12"] = a[kol].rolling(12).sum()
    # aya kadar açıklanmış son 4 çeyrek GSYH (çeyrek sonu ≤ ay sonu)
    a["ay_sonu"] = a["tarih"] + pd.offsets.MonthEnd(0)
    g = c.dropna(subset=["gsyh_4c_usd"])[["tarih", "gsyh_4c_usd"]].rename(columns={"tarih": "gsyh_tarih"})
    a = pd.merge_asof(a.sort_values("ay_sonu"), g.sort_values("gsyh_tarih"), left_on="ay_sonu", right_on="gsyh_tarih", direction="backward")
    for kol in ["cari", "altin", "enerji", "diger"]:
        a[kol + "_gsyh"] = a[kol + "_12"] / a["gsyh_4c_usd"] * 100
    a = a.drop(columns=["ay_sonu"])
    denetle_sonuc(a)
    geri_gitmez(a, c)

    with pd.ExcelWriter(OUT) as w:
        a.to_excel(w, sheet_name="Aylik", index=False)
        c.drop(columns=["ceyrek"]).to_excel(w, sheet_name="Ceyrek", index=False)
    L = a.iloc[-1]
    print(f"  Son ay {L['tarih'].strftime('%m.%Y')}: 12 aylık cari {L['cari_12']:.1f} mlr USD = GSYH %{L['cari_gsyh']:.1f} "
          f"(altın {L['altin_gsyh']:.1f} · enerji {L['enerji_gsyh']:.1f} · diğer {L['diger_gsyh']:+.1f})")
    print(f"Kaydedildi: {OUT.name}")
    print("BAŞARILI")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback; traceback.print_exc()
        print(f"HATA: {e} — dosya YAZILMADI, önceki veri duruyor", file=sys.stderr); sys.exit(1)
