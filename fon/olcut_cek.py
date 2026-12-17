#!/usr/bin/env python3
"""Fon karşılaştırması için ölçüt seriler: USD/TRY (TCMB döviz alış) ve BIST 100 (kapanış) — EVDS, günlük, son 5 yıl.

Çıktı: site/data/fon_olcut.json  {"gun": […], "usd": […], "bist": […]}  (boş günler None)
Altın ölçütü burada yok: EVDS'te günlük altın serisi kalmadı (Borsa İstanbul KMP serileri 2018'de bitti, külçe altın aylık);
sayfa altın için TEFAS'taki altın borsa yatırım fonunu (ZGD) kullanır ve bunu açıkça yazar.
Ya hep ya hiç: iki seri de eksiksiz gelmeden ve son değerleri güncel olmadan dosya yazılmaz. Anahtar: EVDS_API_KEY (ortam).
"""
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import requests

KOK = Path(__file__).resolve().parent
CIKTI = KOK.parent / "site" / "data" / "fon_olcut.json"
EVDS_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"
SERI = {"usd": "TP.DK.USD.A.YTL", "bist": "TP.MK.F.BILESIK"}


def evds(kod, bas, son, anahtar):
    url = f"{EVDS_URL}/series={kod}&startDate={bas:%d-%m-%Y}&endDate={son:%d-%m-%Y}&type=json"
    hata = ""
    for i in range(4):
        try:
            r = requests.get(url, headers={"key": anahtar, "User-Agent": "Mozilla/5.0"}, timeout=90)
            r.raise_for_status()
            items = r.json().get("items") or []
            if items:
                return items
            hata = "boş yanıt"
        except Exception as e:
            hata = f"{type(e).__name__}"          # anahtar başlıkta gider; yine de hata metni günlüğe yazılmaz
        time.sleep(10 * (i + 1))
    raise RuntimeError(f"EVDS {kod} okunamadı ({hata})")


def main():
    anahtar = os.environ.get("EVDS_API_KEY") or os.environ.get("TCMB_API_KEY")
    if not anahtar:
        sys.exit("HATA: EVDS_API_KEY tanımlı değil")
    bugun = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()
    bas = bugun.replace(year=bugun.year - 5) - dt.timedelta(days=20)
    veri = {}
    for ad, kod in SERI.items():
        d, g = {}, bas
        while g <= bugun:                          # yıllık dilimler (EVDS istek başına gözlem sınırı)
            u = min(g + dt.timedelta(days=365), bugun)
            for x in evds(kod, g, u, anahtar):
                v = x.get(kod.replace(".", "_"))
                if v not in (None, "", "ND"):
                    gg, aa, yy = x["Tarih"].split("-")
                    d[f"{yy}-{aa}-{gg}"] = round(float(v), 4)
            g = u + dt.timedelta(days=1)
            time.sleep(1)
        if len(d) < 1100 or max(d) < (bugun - dt.timedelta(days=6)).isoformat():
            sys.exit(f"HATA: {ad} serisi eksik ya da eski ({len(d)} gün, son {max(d) if d else 'yok'}) — dosya yazılmadı")
        veri[ad] = d
    gunler = sorted(set().union(*veri.values()))
    yeni = {"gun": gunler, **{ad: [veri[ad].get(g) for g in gunler] for ad in SERI}}
    try:
        eski = json.loads(CIKTI.read_text(encoding="utf-8"))
        if {k: eski.get(k) for k in yeni} == yeni:
            print(f"Ölçüt seriler: değişiklik yok (son gün {gunler[-1]})")
            return
    except Exception:
        pass
    yeni["updated"] = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).strftime("%d.%m.%Y %H:%M")
    CIKTI.write_text(json.dumps(yeni, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Ölçüt seriler: {len(gunler)} gün · USD/TRY {veri['usd'][max(veri['usd'])]} ({max(veri['usd'])}) · BIST 100 {veri['bist'][max(veri['bist'])]} ({max(veri['bist'])})")


if __name__ == "__main__":
    main()
