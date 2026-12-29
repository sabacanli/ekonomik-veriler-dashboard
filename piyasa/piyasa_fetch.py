#!/usr/bin/env python3
"""Günün rakamları → site/data/piyasa.json (bültenin "Günün Rakamları" tablosu ve gündem sayfası).

Kaynak: TradingView tarayıcı uç noktası (tek POST, gecikmeli/kapanış verisi; anahtar gerektirmez):
  kur (USD/TRY, EUR/TRY), BIST 100, Türkiye 2-5-10 yıllık gösterge tahvil faizleri, ABD 10 yıllık,
  dolar endeksi (DXY), Brent, altın (ons). Yedek: yfinance (tahvil faizleri hariç).
TLREF: EVDS (TP.BISTTLREF.ORAN) — EVDS_API_KEY varsa eklenir.
Her satır: {ad, deger, degisim (mutlak), degisim_pct, hafta_pct, ay_pct, ytd_pct, yil_pct (son 12 ay), birim, tur ('fiyat'|'faiz'), zaman}
Faiz satırlarında ayrıca hafta_puan (haftalık mutlak değişim, puan) — haftalık bülten tablosu için.
'zaman' TR saatiyle son bar zamanıdır.

TAHVİL FAİZLERİ (TradingView kaynaklı 'faiz' satırları) her zaman SON BİTMİŞ GÜNÜN KAPANIŞIDIR ve değişim bir önceki kapanışa
göredir. Neden ayrı hesap: TradingView'un 'change' alanı içinde bulunulan günün mumuna aittir. Sabah 07:50'de o mum açılmıştır
ama Türkiye tahvillerinde henüz işlem yoktur, ABD tahvilinde yalnız birkaç saatlik Asya işlemi vardır → değişim hep 0 görünür
(02.12.2026'da kullanıcı fark etti; rakamlar doğru, değişim sütunu yanlıştı). Bu yüzden: kapanış = değer − mumun değişimi,
önceki kapanış = Piyasa Defteri'ndeki (site/data/piyasa_defter.json) bir önceki günün kapanışı.

SESSİZ EKSİK YOK (05.12.2026):
  • Alınamayan gösterge tablodan sessizce düşmez: adı dosyadaki "eksik" listesine yazılır, bülten ve gündem sayfası tablonun
    altında "Alınamayan göstergeler: …" notunu gösterir, sabah kontrolcüsü de haber verir.
  • Son barı ESKI_GUN günden eski olan gösterge (kaynak o sembolü güncellemeyi bırakmış) tabloya konmaz, "eksik"e yazılır.
  • Defterde önceki kapanış ile bu kapanış arasında kayıp iş günü varsa (o sabahlar koşu yapılmamış, kapanış deftere
    hiç yazılmamış) fark iki günlük değişimdir; "günlük değişim" diye yazılmaz, değişim boş bırakılır (tabloda "—").
  • Hiç çekilemezse dosya yazılmaz; bülten dünün dosyasını kullanmaz (haber_topla.piyasa_bolumu yalnız bugünün dosyasını alır).
Kullanım: python piyasa/piyasa_fetch.py
"""
import datetime as dt
import json
import os
import re
import sys
from pathlib import Path

import requests

BASE = Path(__file__).resolve().parent.parent
OUT = BASE / "site" / "data" / "piyasa.json"
DEFTER = BASE / "site" / "data" / "piyasa_defter.json"
HABER = BASE / "site" / "data" / "haber"          # günlük gündem dosyaları: hangi sabah koşu yapılmış, hangi satır alınmış
ESKI_GUN = 12                                     # son barı bundan eski gösterge tabloya konmaz (en uzun bayram tatili 9 gün)
TLREF_AD = "TLREF (gecelik)"
DEFTER_KIMLIK = {"2 yıllık gösterge tahvil": "tr2y", "5 yıllık tahvil": "tr5y", "10 yıllık tahvil": "tr10y", "ABD 10 yıllık tahvil": "us10y"}
TR = dt.timezone(dt.timedelta(hours=3))
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"}

# (ad, TradingView sembolü, yfinance sembolü, ondalık, tür, birim)
SATIRLAR = [
    ("USD/TRY", "FX_IDC:USDTRY", "USDTRY=X", 4, "fiyat", ""),
    ("EUR/TRY", "FX_IDC:EURTRY", "EURTRY=X", 4, "fiyat", ""),
    ("BIST 100", "BIST:XU100", "XU100.IS", 0, "fiyat", "puan"),
    ("2 yıllık gösterge tahvil", "TVC:TR02Y", None, 2, "faiz", "%"),
    ("5 yıllık tahvil", "TVC:TR05Y", None, 2, "faiz", "%"),
    ("10 yıllık tahvil", "TVC:TR10Y", None, 2, "faiz", "%"),
    ("ABD 10 yıllık tahvil", "TVC:US10Y", "^TNX", 3, "faiz", "%"),
    ("Dolar endeksi (DXY)", "TVC:DXY", "DX-Y.NYB", 2, "fiyat", ""),
    ("Brent petrol", "FX:UKOIL", "BZ=F", 2, "fiyat", "USD/varil"),
    ("Altın", "OANDA:XAUUSD", "GC=F", 1, "fiyat", "USD/ons"),
]


def tradingview():
    r = requests.post("https://scanner.tradingview.com/global/scan", headers={**UA, "Content-Type": "application/json"},
                      json={"symbols": {"tickers": [s[1] for s in SATIRLAR]},
                            "columns": ["close", "change", "change_abs", "time", "Perf.W", "Perf.1M", "Perf.YTD", "Perf.Y"]}, timeout=30)
    r.raise_for_status()
    veri = {x["s"]: x["d"] for x in r.json().get("data", [])}
    out = {}
    for ad, tv, _, ond, tur, birim in SATIRLAR:
        d = veri.get(tv)
        if not d or d[0] is None:
            continue
        zaman = dt.datetime.fromtimestamp(d[3], TR).strftime("%d.%m %H:%M") if d[3] else None
        pct = lambda v: None if v is None else round(float(v), 2)
        son = float(d[0])
        out[ad] = {"deger": round(son, ond), "degisim": None if d[2] is None else round(float(d[2]), ond),
                   "degisim_pct": pct(d[1]), "hafta_pct": pct(d[4]), "ay_pct": pct(d[5]), "ytd_pct": pct(d[6]),
                   "yil_pct": pct(d[7]) if len(d) > 7 else None, "zaman": zaman, "kaynak": "TradingView"}
        if tur == "faiz" and d[4] is not None:
            out[ad]["hafta_puan"] = round(son - son / (1 + float(d[4]) / 100), ond)
    return out


def onceki_is_gunu(t):
    t -= dt.timedelta(days=1)
    while t.weekday() >= 5:
        t -= dt.timedelta(days=1)
    return t


def defter_kapanislari():
    """{kimlik: [(tarih, kapanış), …]} — Piyasa Defteri'ndeki günlük kapanışlar (bir önceki koşunun bıraktığı hâl)."""
    try:
        d = json.loads(DEFTER.read_text(encoding="utf-8"))
        return {k: [(dt.date.fromisoformat(g), float(v)) for g, v in zip(d["gunler"], dizi) if v is not None]
                for k, dizi in d.get("degerler", {}).items()}
    except Exception:
        return {}


def bar_gunu(zaman, bugun):
    """'04.12 01:00' · '03.12 kapanış' · '02-12' → tarih (yıl bugünden; yılbaşı geçişi düzeltilir). Okunamazsa None."""
    m = re.match(r"^\s*(\d{1,2})[.\-](\d{1,2})", str(zaman or ""))
    if not m:
        return None
    for yil in (bugun.year, bugun.year - 1):
        try:
            t = dt.date(yil, int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
        if t <= bugun + dt.timedelta(days=1):
            return t
    return None


def kayit_var(ad, gun):
    """O günün gündem dosyasında bu göstergenin satırı var mı? Varsa o sabah koşu yapılmış, rakam alınmış ve bir önceki
    kapanış deftere yazılmıştır (defter gündem dosyalarından kurulur)."""
    try:
        pz = json.loads((HABER / f"{gun.isoformat()}.json").read_text(encoding="utf-8")).get("piyasa") or {}
        return any(r.get("ad") == ad and r.get("deger") is not None for r in pz.get("satirlar", []))
    except Exception:
        return False


def arada_kayip(defterde, onceki_gun, kapanis_gunu, kayit):
    """İki kapanış arasında kalan, defterde olmayan ve tatil olduğu da gösterilemeyen iş günleri.
    Bir iş gününün kapanışını ertesi sabahın koşusu (Cuma ise Cumartesi/Pazar/Pazartesi koşusu) deftere yazar. O koşu
    yapılmış ama güne satır açılmamışsa o gün işlem olmamıştır (tatil); koşu hiç yapılmamışsa kapanış kayıptır.
    kayit(gun) → o gün koşu yapılıp bu gösterge alınmış mı."""
    kayip, z = [], onceki_gun + dt.timedelta(days=1)
    while z < kapanis_gunu:
        if z.weekday() < 5 and z not in defterde:
            s = z + dt.timedelta(days=1)
            while not kayit(s) and s.weekday() >= 5:
                s += dt.timedelta(days=1)
            if not kayit(s):
                kayip.append(z)
        z += dt.timedelta(days=1)
    return kayip


def faiz_kapanisa_cevir(satir, D, dosya_gunu, kayit=None):
    """Tahvil faizi satırını "son bitmiş günün kapanışı + bir önceki kapanışa göre değişim" hâline getirir (yerinde değiştirir).
    satir: {deger, degisim (içinde bulunulan mumun değişimi), zaman 'GG.AA SS:DD' | 'GG.AA kapanış', ondalik}
    D: o göstergenin defterdeki kapanışları [(tarih, değer)], tarihe göre sıralı. Önceki kapanış bulunamazsa satıra dokunulmaz.
    kayit: (gun) → o sabah koşu yapılıp bu gösterge alınmış mı (verilirse kayıp gün denetimi yapılır, bkz. arada_kayip)."""
    m = re.match(r"^\s*(\d{1,2})\.(\d{1,2})", str(satir.get("zaman") or ""))
    if not m or satir.get("deger") is None or satir.get("degisim") is None:
        return False
    try:
        bar = dt.date(dosya_gunu.year, int(m.group(2)), int(m.group(1)))
    except ValueError:
        return False
    if bar > dosya_gunu + dt.timedelta(days=1):               # yılbaşı geçişi
        bar = bar.replace(year=bar.year - 1)
    ond = int(satir.get("ondalik", 2))
    if bar >= dosya_gunu:                                     # içinde bulunulan günün mumu: bitmiş son kapanış = değer − mumun değişimi
        kapanis, beklenen = float(satir["deger"]) - float(satir["degisim"]), onceki_is_gunu(dosya_gunu)
    else:                                                     # mum bitmiş: değer o günün kapanışı
        kapanis, beklenen = float(satir["deger"]), bar
    onceki_ler = [x for x in D if x[0] < beklenen]
    if any(x[0] == beklenen for x in D):                      # bu kapanış defterde var (hafta sonu, pazartesi sabahı, günün ikinci koşusu)
        tarih, once = beklenen, (onceki_ler[-1] if onceki_ler else None)
    elif D and D[-1][0] > beklenen:                           # eski bir dosya ve o gün tatil: defterdeki son gerçek kapanışa bak
        tarih, once = (onceki_ler[-1][0], onceki_ler[-2] if len(onceki_ler) >= 2 else None) if onceki_ler else (beklenen, None)
    else:                                                     # olağan sabah: dünün kapanışı deftere henüz yazılmadı
        tarih, once = beklenen, (D[-1] if D else None)
    if once is None:
        return False
    onceki = once[1]
    kayip = arada_kayip({x[0] for x in D}, once[0], tarih, kayit) if kayit else []
    if kayip:      # aradaki iş günlerinin kapanışı deftere hiç yazılmamış: fark günlük değişim değil → değişim boş bırakılır
        print(f"  ~ {satir.get('ad', 'faiz')}: defterde {', '.join(g.strftime('%d.%m') for g in kayip)} kapanışı yok (o sabah koşu "
              f"yapılmamış) — {once[0].strftime('%d.%m')} kapanışına göre fark günlük değişim olmazdı; değişim boş bırakıldı")
        satir.update(deger=round(kapanis, ond), degisim=None, degisim_pct=None, zaman=tarih.strftime("%d.%m") + " kapanış")
        return True
    satir.update(deger=round(kapanis, ond), degisim=round(kapanis - onceki, ond),
                 degisim_pct=round((kapanis / onceki - 1) * 100, 2) if onceki else None, zaman=tarih.strftime("%d.%m") + " kapanış")
    return True


def yfinance_yedek(eksik):
    import warnings
    warnings.filterwarnings("ignore")
    import yfinance as yf
    out = {}
    for ad, _, ys, ond, tur, birim in SATIRLAR:
        if ad not in eksik or not ys:
            continue
        try:
            h = yf.Ticker(ys).history(period="10d", interval="1d").dropna(subset=["Close"])
            if len(h) < 2:
                continue
            son, onceki = float(h["Close"].iloc[-1]), float(h["Close"].iloc[-2])
            uzun = yf.Ticker(ys).history(period="2y", interval="1d").dropna(subset=["Close"])["Close"]
            def perf(n_gun=None, yilbasi=False):
                try:
                    if yilbasi:
                        ge = uzun[uzun.index.year < uzun.index[-1].year]
                        taban = float(ge.iloc[-1]) if len(ge) else None
                    else:
                        taban = float(uzun.iloc[-1 - n_gun]) if len(uzun) > n_gun else None
                    return None if not taban else round((son / taban - 1) * 100, 2)
                except Exception:
                    return None
            out[ad] = {"deger": round(son, ond), "degisim": round(son - onceki, ond),
                       "degisim_pct": round((son / onceki - 1) * 100, 2),
                       "hafta_pct": perf(5), "ay_pct": perf(21), "ytd_pct": perf(yilbasi=True), "yil_pct": perf(252),
                       "zaman": h.index[-1].strftime("%d.%m") + " kapanış", "kaynak": "Yahoo Finance"}
            if tur == "faiz" and out[ad]["hafta_pct"] is not None:
                out[ad]["hafta_puan"] = round(son - son / (1 + out[ad]["hafta_pct"] / 100), ond)
        except Exception as e:
            print(f"  ~ yfinance {ad}: {type(e).__name__}")
    return out


def tlref():
    key = os.environ.get("EVDS_API_KEY", "") or os.environ.get("TCMB_API_KEY", "")
    if not key:
        return None
    bas = (dt.datetime.now(TR) - dt.timedelta(days=400)).strftime("%d-%m-%Y")
    son = dt.datetime.now(TR).strftime("%d-%m-%Y")
    r = requests.get(f"https://evds3.tcmb.gov.tr/igmevdsms-dis/series=TP.BISTTLREF.ORAN&startDate={bas}&endDate={son}&type=json",
                     headers={"key": key, **UA}, timeout=30)
    r.raise_for_status()
    items = [(it["Tarih"], float(it["TP_BISTTLREF_ORAN"])) for it in r.json().get("items", [])
             if it.get("TP_BISTTLREF_ORAN") not in (None, "", "ND")]
    if len(items) < 2:
        return None
    (t1, v1), (t0, v0) = items[-1], items[-2]
    def geri(n):
        return items[-1 - n][1] if len(items) > n else None
    yil = t1[-4:]
    onceki_yil = [v for t, v in items if t[-4:] < yil]
    hafta = geri(5)
    gun = lambda t: dt.datetime.strptime(t, "%d-%m-%Y").date()
    yil_once = [v for t, v in items if gun(t) <= gun(t1) - dt.timedelta(days=365)]      # bir yıl önceki son değer
    return {"deger": round(v1, 2), "degisim": round(v1 - v0, 2), "degisim_pct": None,
            "hafta_pct": None if not hafta else round((v1 / hafta - 1) * 100, 2),
            "hafta_puan": None if not hafta else round(v1 - hafta, 2),
            "ay_pct": None if not geri(21) else round((v1 / geri(21) - 1) * 100, 2),
            "ytd_pct": None if not onceki_yil else round((v1 / onceki_yil[-1] - 1) * 100, 2),
            "yil_pct": None if not yil_once else round((v1 / yil_once[-1] - 1) * 100, 2),
            "zaman": t1[:5], "kaynak": "TCMB EVDS"}


def main():
    print("Günün rakamları çekiliyor...")
    veri = {}
    try:
        veri = tradingview()
        print(f"  TradingView: {len(veri)}/{len(SATIRLAR)} satır")
    except Exception as e:
        print(f"  ~ TradingView başarısız ({type(e).__name__}: {str(e)[:60]})")
    eksik = [s[0] for s in SATIRLAR if s[0] not in veri]
    if eksik:
        try:
            y = yfinance_yedek(eksik)
            print(f"  yfinance yedek: {len(y)} satır ({', '.join(eksik)})")
            veri.update(y)
        except Exception as e:
            print(f"  ~ yfinance kullanılamadı ({type(e).__name__})")
    satirlar = []
    kapanislar, bugun = defter_kapanislari(), dt.datetime.now(TR).date()
    for ad, _, _, ond, tur, birim in SATIRLAR:
        if ad in veri:
            s = {"ad": ad, "tur": tur, "birim": birim, "ondalik": ond, **veri[ad]}
            if tur == "faiz" and s.get("kaynak") == "TradingView" and ad in DEFTER_KIMLIK:
                if not faiz_kapanisa_cevir(s, kapanislar.get(DEFTER_KIMLIK[ad], []), bugun, kayit=lambda g, ad=ad: kayit_var(ad, g)):
                    print(f"  ~ {ad}: önceki kapanış defterde bulunamadı — TradingView'un mum değişimi kullanıldı")
            satirlar.append(s)
    try:
        t = tlref()
        if t:
            satirlar.insert(3, {"ad": TLREF_AD, "tur": "faiz", "birim": "%", "ondalik": 2, **t})
            print("  TLREF: eklendi")
    except Exception as e:
        print(f"  ~ TLREF alınamadı ({type(e).__name__})")
    # Bayat satırlar: son barı ESKI_GUN günden eski gösterge (kaynak sembolü güncellemeyi bırakmış) tabloya konmaz
    bayat = {}
    for s in satirlar:
        g = bar_gunu(s.get("zaman"), bugun)
        if g is not None and (bugun - g).days > ESKI_GUN:
            bayat[s["ad"]] = g
            print(f"  ~ {s['ad']}: son veri {g.strftime('%d.%m.%Y')} tarihli ({(bugun - g).days} gün önce) — tabloya konmadı")
    satirlar = [s for s in satirlar if s["ad"] not in bayat]
    if not satirlar:
        print("HATA: hiçbir piyasa verisi alınamadı — dosya YAZILMADI (bülten dünün rakamlarını kullanmaz)", file=sys.stderr)
        sys.exit(1)
    # Eksik göstergeler tablodan sessizce düşmez: adlarıyla dosyaya yazılır (bülten ve gündem sayfası not olarak gösterir)
    var = {s["ad"] for s in satirlar}
    beklenen = [s[0] for s in SATIRLAR[:3]] + [TLREF_AD] + [s[0] for s in SATIRLAR[3:]]
    eksik = [f"{ad} (son veri {bayat[ad].strftime('%d.%m.%Y')})" if ad in bayat else ad for ad in beklenen if ad not in var]
    paket = {"updated": dt.datetime.now(TR).strftime("%d.%m.%Y %H:%M"), "satirlar": satirlar}
    if eksik:
        paket["eksik"] = eksik
        print(("::warning::" if os.environ.get("GITHUB_ACTIONS") else "UYARI: ")
              + f"günün rakamlarında {len(eksik)} gösterge alınamadı: {', '.join(eksik)} — tablo bu notla yayımlanır")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(paket, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for s in satirlar:
        dg = "" if s["degisim"] is None else f" ({s['degisim']:+.{s['ondalik']}f}" + (f" · {s['degisim_pct']:+.2f}%)" if s["degisim_pct"] is not None else ")")
        print(f"  {s['ad']:26s} {s['deger']:>12,.{s['ondalik']}f} {s['birim']:9s}{dg}  {s['zaman']}  [{s['kaynak']}]")
    print(f"Kaydedildi: {OUT.relative_to(BASE)}")
    print("BAŞARILI")


if __name__ == "__main__":
    main()
