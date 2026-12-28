#!/usr/bin/env python3
"""Ülke Karşılaştırma (dunya.html) verisi — G20 ülkeleri (19 ülke; Arjantin ve Güney Afrika dahil).

Kaynaklar (hepsi anahtarsız, resmî ya da açık servis):
  weo      IMF Dünya Ekonomik Görünümü (yıllık, tahminlerle): büyüme, GSYH, kişi başı gelir, enflasyon, bütçe, borç, cari, işsizlik, nüfus
  tufe     IMF Tüketici Fiyat Endeksi (aylık): yıllık enflasyon, son 5 yıl
  ticaret  Dünya Bankası: mal ve hizmet ihracatı / ithalatı (USD ve GSYH'ye oran), son yıl
  piyasa   TradingView: 10 ve 2 yıllık devlet tahvili faizi, dolar kuru (seviye + değişim)
  politika BIS: merkez bankası politika faizi (günlük toplu dosya; BIS haftada bir yeniler). Almanya, Fransa, İtalya = Euro
           Bölgesi (ECB). Arjantin'de politika faizi Temmuz 2025'ten beri yok (seri orada biter): boş kalır.

Kural (ya hep ya hiç, bölüm bölüm): bir bölüm ancak 19 ülkenin hepsi için denetimden geçerse yazılır; geçemeyen bölümün
ÖNCEKİ verisi dosyada kalır ve betik 1 ile biter (hangi bölümün kaldığını yazar). Hiçbir bölüm geriye gitmez. Dosya en
sonda, tek seferde yazılır.

    python3 dunya/dunya_fetch.py            # çek, denetle, dunya/dunya.json'u yaz
    python3 dunya/dunya_fetch.py --kuru     # çek, denetle, YAZMA
"""
import csv
import datetime as dt
import io
import json
import zipfile
import sys
from pathlib import Path

import requests

BURASI = Path(__file__).resolve().parent
DOSYA = BURASI / "dunya.json"
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"}

# ISO3 → (Türkçe ad, ISO2, para birimi, TradingView tahvil ön eki)
ULKELER = {
    "ARG": ("Arjantin", "AR", "ARS", "AR"), "AUS": ("Avustralya", "AU", "AUD", "AU"), "BRA": ("Brezilya", "BR", "BRL", "BR"),
    "CAN": ("Kanada", "CA", "CAD", "CA"), "CHN": ("Çin", "CN", "CNY", "CN"), "FRA": ("Fransa", "FR", "EUR", "FR"),
    "DEU": ("Almanya", "DE", "EUR", "DE"), "IND": ("Hindistan", "IN", "INR", "IN"), "IDN": ("Endonezya", "ID", "IDR", "ID"),
    "ITA": ("İtalya", "IT", "EUR", "IT"), "JPN": ("Japonya", "JP", "JPY", "JP"), "MEX": ("Meksika", "MX", "MXN", "MX"),
    "RUS": ("Rusya", "RU", "RUB", "RU"), "SAU": ("Suudi Arabistan", "SA", "SAR", "SA"), "ZAF": ("Güney Afrika", "ZA", "ZAR", "ZA"),
    "KOR": ("Güney Kore", "KR", "KRW", "KR"), "TUR": ("Türkiye", "TR", "TRY", "TR"), "GBR": ("Birleşik Krallık", "GB", "GBP", "GB"),
    "USA": ("ABD", "US", "USD", "US"),
    # 28.12.2026'da eklenenler: gelişen ülke eşleri ve gelişmiş Avrupa'nın kalanı
    "POL": ("Polonya", "PL", "PLN", "PL"), "HUN": ("Macaristan", "HU", "HUF", "HU"), "CZE": ("Çekya", "CZ", "CZK", "CZ"),
    "ROU": ("Romanya", "RO", "RON", "RO"), "CHL": ("Şili", "CL", "CLP", "CL"), "COL": ("Kolombiya", "CO", "COP", "CO"),
    "PER": ("Peru", "PE", "PEN", "PE"), "MYS": ("Malezya", "MY", "MYR", "MY"), "THA": ("Tayland", "TH", "THB", "TH"),
    "PHL": ("Filipinler", "PH", "PHP", "PH"), "VNM": ("Vietnam", "VN", "VND", "VN"), "ESP": ("İspanya", "ES", "EUR", "ES"),
    "NLD": ("Hollanda", "NL", "EUR", "NL"), "CHE": ("İsviçre", "CH", "CHF", "CH"), "SWE": ("İsveç", "SE", "SEK", "SE"),
    "NOR": ("Norveç", "NO", "NOK", "NO"), "PRT": ("Portekiz", "PT", "EUR", "PT"),
}
G20 = {"ARG", "AUS", "BRA", "CAN", "CHN", "FRA", "DEU", "IND", "IDN", "ITA", "JPN", "MEX", "RUS", "SAU", "ZAF", "KOR", "TUR", "GBR", "USA"}
GELISMIS = {"AUS", "CAN", "FRA", "DEU", "ITA", "JPN", "KOR", "GBR", "USA", "ESP", "NLD", "CHE", "SWE", "NOR", "PRT", "CZE"}      # IMF sınıflaması (gelişmiş ekonomiler)
KOD = sorted(ULKELER)

# IMF WEO göstergesi → (bizdeki ad, bölen, olağan alt sınır, olağan üst sınır)
WEO = {
    "NGDP_RPCH": ("buyume", 1, -30, 30), "NGDPD": ("gsyh", 1e9, 50, 60000), "NGDPDPC": ("kisi", 1, 500, 200000),
    "PPPPC": ("kisi_sagp", 1, 1000, 250000), "PCPIPCH": ("enf_ort", 1, -5, 400), "PCPIEPCH": ("enf_son", 1, -5, 400),
    "GGXCNL_NGDP": ("butce", 1, -25, 25), "GGXONLB_NGDP": ("faizdisi", 1, -25, 25), "GGXWDG_NGDP": ("borc", 1, 1, 400),
    "BCA_NGDPD": ("cari", 1, -30, 40), "LUR": ("issizlik", 1, 0.5, 45), "LP": ("nufus", 1e6, 1, 2000),
}
WEO_BAS = 2000
WEO_BOS = {("SAU", "LUR")}      # IMF'nin yayımlamadığı bilinen boşluklar (Suudi Arabistan işsizlik oranı); başka boşluk bölümü durdurur
EN_AZ_ULKE_10Y = len(ULKELER) - 4          # TradingView'de Arjantin ve Suudi Arabistan'ın 10 yıllık göstergesi yok


class Kaldi(Exception):
    pass


def imf(akis, anahtar, ek=""):
    """IMF SDMX 3.0 veri servisi → {(boyut kimlikleri…): {dönem: değer}, …}, seri öznitelikleri."""
    r = requests.get(f"https://api.imf.org/external/sdmx/3.0/data/dataflow/{akis}/+/{anahtar}{ek}",
                     headers={"Accept": "application/json", **UA}, timeout=180)
    r.raise_for_status()
    d = r.json()["data"]
    st = d["structures"][0]
    sd = st["dimensions"]["series"]
    od = st["dimensions"]["observation"][0]["values"]
    oz = st.get("attributes", {}).get("series", [])
    seri, nitelik = {}, {}
    for k, v in d["dataSets"][0]["series"].items():
        ad = tuple(sd[j]["values"][int(i)]["id"] for j, i in enumerate(k.split(":")))
        seri[ad] = {(od[int(a)].get("value") or od[int(a)].get("id")): float(b[0])
                    for a, b in v["observations"].items() if b and b[0] not in (None, "")}
        nitelik[ad] = {oz[j]["id"]: x for j, x in enumerate(v.get("attributes", [])) if j < len(oz)}
    return seri, nitelik


def cek_weo():
    seri, nitelik = imf("IMF.RES/WEO", "+".join(KOD) + "." + "+".join(WEO) + ".A")      # servis dönem süzgecini uygulamıyor: burada süzülür
    yillar = sorted({y for s in seri.values() for y in s if int(y) >= WEO_BAS})
    if not yillar or int(yillar[0]) != WEO_BAS or len(yillar) != int(yillar[-1]) - WEO_BAS + 1:
        raise Kaldi(f"weo: yıl dizisi kopuk ({yillar[:2]}…{yillar[-2:]})")
    bu_yil = dt.date.today().year
    if int(yillar[-1]) < bu_yil + 1:
        raise Kaldi(f"weo: tahmin ufku kısa (son yıl {yillar[-1]})")
    cikti = {}
    for gost, (ad, bolen, alt, ust) in WEO.items():
        cikti[ad] = {}
        for u in KOD:
            s = seri.get((u, gost, "A"))
            if not s:
                raise Kaldi(f"weo: {u} {gost} yok")
            dizi = [None if y not in s else round(s[y] / bolen, 3) for y in yillar]
            son = [v for y, v in zip(yillar, dizi) if int(y) >= bu_yil - 2 and v is not None]
            if len(son) < 3 and (u, gost) not in WEO_BOS:
                raise Kaldi(f"weo: {u} {gost} son yıllarda eksik")
            if any(not (alt <= v <= ust) for v in son):
                raise Kaldi(f"weo: {u} {gost} olağan dışı değer {son}")
            cikti[ad][u] = dizi
    tarih = sorted({n.get("COUNTRY_UPDATE_DATE") for n in nitelik.values() if n.get("COUNTRY_UPDATE_DATE")})
    return {"yillar": [int(y) for y in yillar], "seri": cikti, "kaynak_tarih": tarih[-1] if tarih else None}


def cek_tufe():
    bas = f"{dt.date.today().year - 5}-01"
    seri, _ = imf("IMF.STA/CPI", "+".join(KOD) + ".CPI._T.YOY_PCH_PA_PT.M+Q")
    cikti, son_ay, ceyreklik = {}, {}, {}
    sinir = (dt.date.today().replace(day=1) - dt.timedelta(days=200)).strftime("%Y-%m")      # 6 aydan eski son gözlem kabul edilmez
    for u in KOD:
        ay = {a.replace("-M", "-"): v for a, v in (seri.get((u, "CPI", "_T", "YOY_PCH_PA_PT", "M")) or {}).items()}
        if len(ay) < 12:
            raise Kaldi(f"tufe: {u} aylık serisi yok ya da kısa")
        ilk = min(ay)
        if ilk > bas:      # aylık seri yeni başlamış (Avustralya, Nisan 2025): öncesi çeyreklik veriden, çeyreğin son ayına yazılır
            for c, v in (seri.get((u, "CPI", "_T", "YOY_PCH_PA_PT", "Q")) or {}).items():
                a = f"{c[:4]}-{int(c[-1]) * 3:02d}"
                if a < ilk:
                    ay[a] = v
            ceyreklik[u] = ilk
        ay = {a: v for a, v in ay.items() if a >= bas}
        aylar = sorted(ay)
        if len(aylar) < 20 or aylar[-1] < sinir:
            raise Kaldi(f"tufe: {u} serisi kısa ya da son gözlem eski ({aylar[-1] if aylar else '-'})")
        if any(not (-10 <= ay[a] <= 400) for a in aylar):
            raise Kaldi(f"tufe: {u} olağan dışı değer")
        cikti[u] = {a: round(ay[a], 2) for a in aylar}
        son_ay[u] = aylar[-1]
    return {"seri": cikti, "son": son_ay, "ceyreklik_once": ceyreklik}


def cek_ticaret():
    bas = dt.date.today().year - 4
    gost = {"NE.EXP.GNFS.CD": "ihracat", "NE.IMP.GNFS.CD": "ithalat", "NE.EXP.GNFS.ZS": "ihracat_gsyh", "NE.IMP.GNFS.ZS": "ithalat_gsyh"}
    ham = {}
    for g, ad in gost.items():
        r = requests.get(f"https://api.worldbank.org/v2/country/{';'.join(KOD)}/indicator/{g}",
                         params={"format": "json", "date": f"{bas}:{dt.date.today().year}", "per_page": 500}, headers=UA, timeout=120)
        r.raise_for_status()
        j = r.json()
        if not isinstance(j, list) or len(j) < 2 or not j[1]:
            raise Kaldi(f"ticaret: {g} boş yanıt")
        for x in j[1]:
            if x.get("value") is not None:
                ham.setdefault(x["countryiso3code"], {}).setdefault(x["date"], {})[ad] = float(x["value"])
    cikti = {}
    for u in KOD:
        tam = sorted(y for y, v in ham.get(u, {}).items() if len(v) == len(gost))
        if not tam:
            raise Kaldi(f"ticaret: {u} için dört göstergenin hepsi olan yıl yok")
        y = tam[-1]
        v = ham[u][y]
        if not (1e9 < v["ihracat"] < 1e14 and 1e9 < v["ithalat"] < 1e14 and 1 < v["ihracat_gsyh"] < 250):
            raise Kaldi(f"ticaret: {u} olağan dışı değer {v}")
        cikti[u] = {"yil": int(y), "ihracat": round(v["ihracat"] / 1e9, 1), "ithalat": round(v["ithalat"] / 1e9, 1),
                    "ihracat_gsyh": round(v["ihracat_gsyh"], 1), "ithalat_gsyh": round(v["ithalat_gsyh"], 1)}
    return cikti


def cek_piyasa():
    semboller = {}
    for u, (_, _, para, tv) in ULKELER.items():
        semboller[f"TVC:{tv}10Y"] = (u, "t10")
        semboller[f"TVC:{tv}02Y"] = (u, "t2")
        if para != "USD":
            semboller[f"FX_IDC:USD{para}"] = (para, "kur")
    r = requests.post("https://scanner.tradingview.com/global/scan", headers={**UA, "Content-Type": "application/json"},
                      json={"symbols": {"tickers": sorted(semboller)}, "columns": ["close", "Perf.1M", "Perf.YTD", "Perf.Y"]}, timeout=60)
    r.raise_for_status()
    t10, t2, kur = {}, {}, {}
    for x in r.json().get("data", []):
        hedef, tur = semboller.get(x["s"], (None, None))
        deger, ay, ytd, yil = (x["d"] + [None] * 4)[:4]
        if hedef is None or deger is None:
            continue
        if tur == "kur":
            if deger <= 0:
                raise Kaldi(f"piyasa: {hedef} kuru olağan dışı")
            kur[hedef] = {"deger": deger, "ay": None if ay is None else round(ay, 2), "ytd": None if ytd is None else round(ytd, 2),
                          "yil": None if yil is None else round(yil, 2)}
        else:
            if not (-1 <= deger <= 150):
                raise Kaldi(f"piyasa: {hedef} tahvil faizi olağan dışı ({deger})")
            # TradingView değişimi yüzde olarak verir; faizde anlamlı olan puan farkıdır: önceki = şimdi / (1 + p/100)
            fark = lambda p: None if p is None or p <= -99 else round((deger - deger / (1 + p / 100)) * 100)
            (t10 if tur == "t10" else t2)[hedef] = {"deger": round(deger, 3), "ay_bp": fark(ay), "ytd_bp": fark(ytd), "yil_bp": fark(yil)}
    if len(t10) < EN_AZ_ULKE_10Y or "TUR" not in t10 or "USA" not in t10:
        raise Kaldi(f"piyasa: 10 yıllık faiz yalnız {len(t10)} ülkede geldi")
    eksik = sorted({p for _, _, p, _ in ULKELER.values() if p != "USD"} - set(kur))
    if eksik:
        raise Kaldi(f"piyasa: kur eksik {eksik}")
    return {"t10": t10, "t2": t2, "kur": kur}


POLITIKA_BOS = {"ARG", "VNM"}      # Vietnam BIS veri setinde yok       # politika faizi kalmayan ülke: seri eskiyse boş bırakılır, başka ülkede eski seri bölümü durdurur
POLITIKA_BAS = "2010-01"


def cek_politika():
    r = requests.get("https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip", headers=UA, timeout=300)
    r.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(r.content))
    alan = {v[1]: u for u, v in ULKELER.items()}      # ISO2 → ISO3
    euro = [u for u, v in ULKELER.items() if v[2] == "EUR"]
    gun = {}
    with z.open(z.namelist()[0]) as ham:
        okur = csv.reader(io.TextIOWrapper(ham, encoding="utf-8"))
        bas = [b.split(":")[0] for b in next(okur)]
        i_f, i_a, i_t, i_v = (bas.index(k) for k in ("FREQ", "REF_AREA", "TIME_PERIOD", "OBS_VALUE"))
        for s in okur:
            if not s[i_f].startswith("D") or s[i_t] < POLITIKA_BAS or s[i_v] in ("", "NaN"):
                continue
            k = s[i_a].split(":")[0]
            for u in (euro if k == "XM" else [alan[k]] if k in alan else []):
                gun.setdefault(u, {})[s[i_t]] = float(s[i_v])
    bugun = dt.date.today()
    cikti = {}
    for u in KOD:
        g = gun.get(u) or {}
        son = max(g) if g else None
        yas = (bugun - dt.date.fromisoformat(son)).days if son else None
        if son is None or yas > 120:
            if u in POLITIKA_BOS:
                cikti[u] = None
                continue
            raise Kaldi(f"politika: {u} serisi yok ya da eski (son gözlem {son})")
        if any(not (-2 <= v <= 150) for v in g.values()):
            raise Kaldi(f"politika: {u} olağan dışı değer")
        ay = {}
        for t in sorted(g):      # ay sonu değeri: ayın son gözlemi
            ay[t[:7]] = g[t]

        def once(gun_sayisi):      # o tarihteki (ya da hemen öncesindeki) değer
            sinir = (dt.date.fromisoformat(son) - dt.timedelta(days=gun_sayisi)).isoformat()
            t = [x for x in g if x <= sinir]
            return g[max(t)] if t else None
        yilbasi = [x for x in g if x < f"{son[:4]}-01-01"]
        degisim = [t for t in sorted(g) if g[t] != g[son]]      # son değişiklik: bugünkü değerin ilk görüldüğü gün
        cikti[u] = {"deger": g[son], "tarih": son, "degisti": min(x for x in g if not degisim or x > degisim[-1]),
                    "onceki": g[degisim[-1]] if degisim else None, "yil_once": once(365),
                    "yilbasi": g[max(yilbasi)] if yilbasi else None, "aylik": ay, "ecb": u in euro}
    if sum(v is not None for v in cikti.values()) < len(KOD) - len(POLITIKA_BOS) or not cikti.get("TUR") or not cikti.get("USA"):
        raise Kaldi("politika: yeterli ülke gelmedi")
    return cikti


BOLUMLER = [("weo", cek_weo), ("tufe", cek_tufe), ("ticaret", cek_ticaret), ("piyasa", cek_piyasa), ("politika", cek_politika)]


def main():
    kuru = "--kuru" in sys.argv
    try:
        eski = json.loads(DOSYA.read_text(encoding="utf-8"))
    except Exception:      # noqa: BLE001 — ilk koşu
        eski = {}
    yeni = {"ulkeler": {u: {"ad": v[0], "iso2": v[1], "para": v[2], "g20": u in G20, "gelismis": u in GELISMIS} for u, v in ULKELER.items()}}
    simdi = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).strftime("%Y-%m-%d %H:%M")
    kalan = []
    for ad, fn in BOLUMLER:
        try:
            veri = fn()
            yeni[ad] = {"guncelleme": simdi, **({"veri": veri})}
            print(f"  ✓ {ad}")
        except Exception as e:      # noqa: BLE001 — bölüm kalır, öncekisi korunur
            neden = str(e) if isinstance(e, Kaldi) else f"{type(e).__name__}: {str(e)[:160]}"
            kalan.append(ad)
            print(f"  ✗ {ad}: {neden}" + (" — önceki veri korundu" if ad in eski else " — önceki veri de yok"))
            if ad in eski:
                yeni[ad] = eski[ad]
    eksik = [ad for ad, _ in BOLUMLER if ad not in yeni]
    if eksik:
        print(f"Dosya yazılmadı: {', '.join(eksik)} bölümü hiç yok")
        return 1
    if kuru:
        print("Kuru koşu: dosya yazılmadı")
    else:
        DOSYA.write_text(json.dumps(yeni, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"  → {DOSYA.name} yazıldı")
    return 1 if kalan else 0


if __name__ == "__main__":
    sys.exit(main())
