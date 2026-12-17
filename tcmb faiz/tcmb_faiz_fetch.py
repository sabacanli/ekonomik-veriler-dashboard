#!/usr/bin/env python3
"""Para Politikası & Beklentiler — EVDS'den çeker (TCMB sunumundaki temel göstergeler).

Sayfalar (tcmb_faiz.xlsx):
  Gunluk  : politika faizi (TCMB 1 haftalık borç verme kotasyonu — günlük, PPK karar günü değişir), AOFM, TLREF,
            BIST gecelik repo, TCMB net fonlama (Milyar TL), USD/TL
  Aylik   : BIS aylık politika faizi (yalnız günlük kotasyonu doğrulamak için), 12 ay sonrası enflasyon
            beklentileri (piyasa / reel sektör / hanehalkı), REDK (TÜFE bazlı)
  Haftalik: TCMB haftalık bankacılık tabloları — kredi toplamları (TL/YP) ve mevduat (TL / YP-USD);
            kur etkisinden arındırılmış 13 haftalık yıllıklandırılmış kredi büyümesi ve TL mevduat payı
            burada değil site_export'ta hesaplanır (ham seriler saklanır)
  Ceyrek  : GSYH ve harcama bileşenleri (zincirlenmiş hacim) — yıllık % değişim export'ta

Anahtar: EVDS_API_KEY ortam değişkeni. EVDS tek istekte ~1000 satır verdiğinden günlük seriler
yıl yıl pencereyle çekilir.

YA HEP YA HİÇ (05.12.2026). Eski sürümde üç sessiz açık vardı:
  • Bir yıl penceresi boş dönerse (200, kayıt yok) o yıl sessizce atlanıyordu. Günlük kotasyonda bu, eksik yılın
    günlerine bir önceki yılın son faizinin SÜRESİZ taşınması demekti: 2026 penceresi boş gelseydi sitede politika
    faizi %36 yerine %38 görünür, üstelik "günlük kaynak" diye işaretlendiğinden sabah kontrolcüsü de susardı.
  • Günlük kotasyon çekilemezse ~1 ay gecikmeli BIS aylık serisine düşülüyor ve o değer "bugünkü politika faizi"
    diye yayımlanıyordu (22.10.2026 indirimi bu yüzden bir ay görünmemişti). Artık yedeğe düşülmez: kotasyon
    alınamaz, bayatsa ya da BIS ile tutmazsa betik durur, önceki dosya (dünkü doğru faiz) yerinde kalır.
  • USD/TL ve diğer günlük seriler gelmeyi keserse son değer süresiz kullanılıyordu.
Artık şu denetimlerden biri tutmazsa dosya YAZILMAZ (hata → çıkış 1, önceki dosya durur):
  • hiçbir pencere boş değil (3 deneme; yalnız Ocak'ın ilk haftasında yeni yılın penceresi boş olabilir);
    tarihi çözülemeyen kayıt yok;
  • günlük: günler arası boşluk ≤ 12 gün, son gün bugünden en çok 12 gün eski, ileri tarih yok; beş serinin
    hiçbiri art arda 5 günden fazla boş değil; kotasyon en çok 7 gün taşınır ve her ay sonunda BIS ile aynı;
  • aylık: aylar kesintisiz; anket / REDK serilerinde ara boşluk yok ve son değer en çok 3 ay eski;
  • haftalık: haftalar 7 gün arayla; veri başladıktan sonra yarım hafta yok; son hafta en çok 21 gün eski;
  • çeyreklik: dönemler kesintisiz, boş hücre yok, son dönem en çok 280 gün eski;
  • hiçbir sayfa önceki dosyadan geriye gitmez (son veri tarihi, satır sayısı).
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
SCRIPT_DIR = Path(__file__).parent
OUT = SCRIPT_DIR / "tcmb_faiz.xlsx"

GUNLUK = {"TP.BISTTLREF.ORAN": "tlref", "TP.APIFON4": "aofm", "TP.AOFOBAP": "on_repo",
          "TP.APIFON3": "net_fonlama", "TP.DK.USD.A": "usd"}
# Politika faizi (günlük): Bankalararası Para Piyasası İşlem Özetleri'ndeki TCMB 1 haftalık borç verme
# kotasyonu. Bir hafta vadeli repo ihale faiziyle aynıdır ve PPK karar günü değişir. BIS aylık serisi
# (TP.BISPOLFAIZ.TUR) ~1 ay gecikmeli yayımlanır: 22.10.2026 indirimi (%37 → %36) sitede 24.11.2026'ya
# kadar görünmemişti. 24.11.2026'da 2022'den beri 58 ayın sonu karşılaştırıldı, hepsi BIS ile aynı.
# 05.12.2026 ölçümü: kotasyon günlük tablonun 1238 gününün HEPSİNDE var (taşıma gerekmiyor).
# Net fonlamanın bileşimi (17.12.2026, kullanıcı isteği) — EVDS "bie_apifon" grubu, milyon TL. Net = fonlama − sterilizasyon.
# Ana günlük tablodan AYRI çekilir ve ayrı denetlenir: likidite senedi serisi 14.03.2025'te başlar (öncesi boş), bu yüzden
# denetle_gunluk'un "art arda boş gün" kuralına sokulamaz. Bileşim çekilemezse ana seriler yine yazılır; sayfa bileşimi göstermez.
FONLAMA = {"TP.APIFON1.TOP": "fon_toplam", "TP.APIFON1.IHA": "fon_ihale", "TP.APIFON1.KOT.A": "fon_repo", "TP.APIFON1.KOT.B": "fon_depo",
           "TP.APIFON1.KOT.C": "fon_glp", "TP.APIFON2.TOP": "ster_toplam", "TP.APIFON2.IHA": "ster_ihale", "TP.APIFON2.KOT": "ster_kot",
           "TP.APIFON2.LIK": "ster_lik"}
FON_PARCA = ["fon_ihale", "fon_repo", "fon_depo", "fon_glp"]
STER_PARCA = ["ster_ihale", "ster_kot", "ster_lik"]


def fonlama_bilesimi(gun, gunluk):
    """Bileşim tablosu (milyar TL), günlük tablonun günlerine hizalı. Denetim: parçalar toplamı tutar, fonlama − sterilizasyon = net
    fonlama (TP.APIFON3) ve son gün ana tablonun son günüyle aynı. Tutmazsa ValueError."""
    P = yil_yil(list(FONLAMA), FONLAMA, gun)
    f = pd.concat([p for p in P if not p.empty], ignore_index=True).sort_values("tarih").reset_index(drop=True)
    for k in FONLAMA.values():
        if k not in f:
            raise ValueError(f"fonlama bileşimi: {k} serisi gelmedi")
        f[k] = f[k] / 1000.0
    dolu = f.dropna(subset=["fon_toplam", "ster_toplam"])
    if dolu.empty:
        raise ValueError("fonlama bileşimi boş")
    f = f[f["tarih"].isin(dolu["tarih"])].copy()
    f[FON_PARCA + STER_PARCA] = f[FON_PARCA + STER_PARCA].fillna(0.0)           # seri başlamadan önceki günler: o araç yok
    m = gunluk[["tarih", "net_fonlama"]].merge(f, on="tarih", how="inner")
    if len(m) < 0.97 * gunluk["net_fonlama"].notna().sum():
        raise ValueError(f"fonlama bileşimi eksik: {len(m)} gün (net fonlama {int(gunluk['net_fonlama'].notna().sum())} gün)")
    fark = (m["fon_toplam"] - m["ster_toplam"] - m["net_fonlama"]).abs()
    if fark.max() > 0.5:
        i = fark.idxmax()
        raise ValueError(f"fonlama − sterilizasyon ≠ net fonlama ({m.loc[i, 'tarih']:%d.%m.%Y}: fark {fark[i]:.1f} milyar TL)")
    for ad, top, parca in (("fonlama", "fon_toplam", FON_PARCA), ("sterilizasyon", "ster_toplam", STER_PARCA)):
        fark = (m[parca].sum(axis=1) - m[top]).abs()
        if fark.max() > 0.5:
            i = fark.idxmax()
            raise ValueError(f"{ad} parçaları toplamı tutmuyor ({m.loc[i, 'tarih']:%d.%m.%Y}: fark {fark[i]:.1f} milyar TL)")
    son_net = gunluk.dropna(subset=["net_fonlama"])["tarih"].max()
    if f["tarih"].max() < son_net:
        raise ValueError(f"fonlama bileşimi geride: son gün {f['tarih'].max():%d.%m.%Y}, net fonlama {son_net:%d.%m.%Y}")
    return f


# BIST gecelik repo işlem hacmi (TL) — AOFO ile aynı EVDS grubu (bie_onrepofbap). Ek bilgi: çekilemezse sayfa satırı göstermez.
REPO_HACIM = "TP.IHBAP"


def repo_hacmi(gun, gunluk):
    """İşlem hacmi (milyar TL). Denetim: pozitif, AOFO'nun dolu olduğu günlerin en az %97'sinde dolu, son gün AOFO'nun son günü."""
    P = yil_yil([REPO_HACIM], {REPO_HACIM: "repo_hacim"}, gun)
    h = pd.concat([p for p in P if not p.empty], ignore_index=True).sort_values("tarih").reset_index(drop=True)
    if "repo_hacim" not in h:
        raise ValueError("işlem hacmi serisi gelmedi")
    h = h.dropna(subset=["repo_hacim"])
    h["repo_hacim"] = h["repo_hacim"] / 1e9
    if h.empty or (h["repo_hacim"] <= 0).any():
        raise ValueError("işlem hacmi boş ya da sıfır/negatif değer içeriyor")
    ao = gunluk.dropna(subset=["on_repo"])["tarih"]
    if h["tarih"].isin(ao).sum() < 0.97 * len(ao):
        raise ValueError(f"işlem hacmi eksik: {int(h['tarih'].isin(ao).sum())} gün (AOFO {len(ao)} gün)")
    if h["tarih"].max() < ao.max():
        raise ValueError(f"işlem hacmi geride: son gün {h['tarih'].max():%d.%m.%Y}, AOFO {ao.max():%d.%m.%Y}")
    return h[["tarih", "repo_hacim"]]


POLITIKA_GUNLUK = "TP.PY.P02.1H"
AYLIK = {"TP.BISPOLFAIZ.TUR": "politika", "TP.ENFBEK.PKA12ENF": "bek_piyasa",
         "TP.ENFBEK.IYA12ENF": "bek_reel", "TP.ENFBEK.HBA12ENF": "bek_hane", "TP.RK.T1.Y": "redk"}
# Haftalık bankacılık: krediler (Bin TL) — TL ve YP parçaları ayrı toplanır; mevduat TL (Bin TL) / YP (Milyon USD)
HAFTALIK = {
    "TP.HPBITABLO6.1": "kredi_toplam", "TP.HPBITABLO6.2": "kredi_tuketici", "TP.HPBITABLO6.16": "kredi_kart",
    "TP.HPBITABLO6.21": "ticari_tl", "TP.HPBITABLO6.26": "ticari_yp",
    "TP.HPBITABLO6.31": "diger_tl", "TP.HPBITABLO6.32": "diger_yp",
    "TP.HPBITABLO6.34": "kkart_tl", "TP.HPBITABLO6.35": "kkart_yp",
    "TP.HPBITABLO6.17": "bkart_tl", "TP.HPBITABLO6.18": "bkart_yp",
    "TP.HPBITABLO6.38": "fin_banka_tl", "TP.HPBITABLO6.39": "fin_banka_yp",
    "TP.HPBITABLO6.41": "fin_diger_tl", "TP.HPBITABLO6.42": "fin_diger_yp",
    "TP.HPBITABLO3.1": "mevduat_tl", "TP.HPBITABLO4.1": "mevduat_yp_usd",
}
CEYREK = {"TP.GSYIH20.CY.B1GQ": "gsyh", "TP.GSYIH20.CY.P311": "hane", "TP.GSYIH20.CY.P312": "hhkak",
          "TP.GSYIH20.CY.P32": "devlet", "TP.GSYIH20.CY.P51G": "yatirim"}

BOSLUK_GUN = 12        # günlük tabloda iki gün arası en çok (bugüne dek en uzun 6: bayram + hafta sonu)
BAYAT_GUN = 12         # günlük tablonun son günü bugünden en çok bu kadar eski olabilir
ARDISIK_BOS = 5        # bir günlük seri art arda en çok bu kadar gün boş olabilir (bugüne dek: TLREF 1, gecelik repo 2)
TASIMA_GUN = 7         # günlük kotasyon en çok bu kadar gün taşınır (bugüne dek hiç gerekmedi)
AYLIK_GECIKME = 3      # anket / REDK serilerinin son değeri en çok bu kadar ay eski olabilir
BIS_GECIKME = 6        # BIS aylık serisi (yalnız doğrulama) en çok bu kadar ay eski olabilir
HAFTA_GECIKME = 21     # gün
CEYREK_GECIKME = 280   # gün (çeyrek başından; 3. çeyrek Kasım sonunda yayımlanır → olağan en çok ~245)


def bugun():
    return dt.date.today()


def fetch(codes, start, end, bos_olabilir=False):
    """EVDS isteği — 3 deneme. Kayıtsız (boş) 200 yanıtı da hatadır; yalnız bos_olabilir=True ise [] döner."""
    url = f"{BASE_URL}/series={'-'.join(codes)}&startDate={start}&endDate={end}&type=json"
    son_hata = None
    for deneme in range(3):
        try:
            r = requests.get(url, headers={"key": KEY, "User-Agent": "Mozilla/5.0"}, timeout=60)
            r.raise_for_status()
            items = r.json().get("items") or []
            if not items and not bos_olabilir:
                raise ValueError(f"EVDS boş yanıt verdi ({codes[0]}{'…' if len(codes) > 1 else ''}, {start} → {end})")
            return items
        except Exception as e:
            son_hata = e
            print(f"  EVDS deneme {deneme + 1} hatası ({type(e).__name__}: {str(e)[:120]})")
            if deneme < 2:
                time.sleep(5 * (deneme + 1))
    raise RuntimeError(f"EVDS verisi çekilemedi: {son_hata}")


def tablo(items, eslem, tarih_cozucu):
    rows = []
    for it in items:
        t = tarih_cozucu(it.get("Tarih"))
        if t is None:      # eskiden sessizce atlanırdı
            raise ValueError(f"tarihi çözülemeyen kayıt: {it.get('Tarih')!r} ({next(iter(eslem))}…)")
        row = {"tarih": t}
        for code, ad in eslem.items():
            v = it.get(code.replace(".", "_"))
            row[ad] = float(v) if v not in (None, "", "ND") else None
        rows.append(row)
    df = pd.DataFrame(rows, columns=["tarih"] + list(eslem.values()))
    if df.empty:
        return df
    return df.sort_values("tarih").drop_duplicates("tarih").reset_index(drop=True)


def t_gun(s):
    try:
        return pd.Timestamp(dt.datetime.strptime(s, "%d-%m-%Y"))
    except Exception:
        return None


def t_ay(s):
    try:
        y, m = s.split("-")
        return pd.Timestamp(int(y), int(m), 1)
    except Exception:
        return None


def t_ceyrek(s):
    try:
        y, q = s.split("-Q")
        return pd.Timestamp(int(y), 3 * int(q) - 2, 1)
    except Exception:
        return None


def yil_yil(codes, eslem, gun):
    """2022'den bugüne yıl pencereleriyle günlük tablo. Boş pencere hatadır (yalnız Ocak'ın ilk haftasında yeni
    yılın penceresi boş olabilir)."""
    son = gun.strftime("%d-%m-%Y")
    parcalar = []
    for yil in range(2022, gun.year + 1):
        s = f"01-01-{yil}"
        e = son if yil == gun.year else f"31-12-{yil}"
        yeni_yil = yil == gun.year and gun.month == 1 and gun.day <= 7
        parcalar.append(tablo(fetch(codes, s, e, bos_olabilir=yeni_yil), eslem, t_gun))
    return parcalar


def ay_farki(a, b):
    """b − a (ay)."""
    return (b.year - a.year) * 12 + (b.month - a.month)


def denetle_gunluk(g, gun):
    if g.empty:
        raise ValueError("günlük tabloda hiç dolu gün yok")
    aralik = g["tarih"].diff().dt.days
    if aralik.max() > BOSLUK_GUN:
        i = aralik.idxmax()
        raise ValueError(f"günlük boşluk: {g.loc[i - 1, 'tarih']:%d.%m.%Y} → {g.loc[i, 'tarih']:%d.%m.%Y} ({int(aralik[i])} gün)")
    son_gun = g["tarih"].max()
    if son_gun > pd.Timestamp(gun):
        raise ValueError(f"ileri tarihli gün var ({son_gun:%d.%m.%Y})")
    if (pd.Timestamp(gun) - son_gun).days > BAYAT_GUN:
        raise ValueError(f"günlük seriler bayat: son gün {son_gun:%d.%m.%Y}")
    for kol in GUNLUK.values():
        bos = g[kol].isna()
        if bos.all():
            raise ValueError(f"{kol} serisi hiç gelmedi")
        ardisik = bos.astype(int).groupby((~bos).cumsum()).cumsum()
        if ardisik.max() > ARDISIK_BOS:
            i = ardisik.idxmax()
            dolu = g.loc[:i, "tarih"][~bos.loc[:i]]
            raise ValueError(f"{kol} serisi art arda {int(ardisik.max())} gün boş "
                             f"(son dolu gün {dolu.iloc[-1]:%d.%m.%Y}, boşluğun sonu {g.loc[i, 'tarih']:%d.%m.%Y})"
                             if len(dolu) else f"{kol} serisinin başı {int(ardisik.max())} gün boş")


def politika_gunluk(gun, gunler, pol):
    """TCMB 1 haftalık borç verme kotasyonu → günlük tablonun günlerine hizalı seri.

    Yedek yok: çekilemezse, bayatsa ya da BIS aylık serisiyle tutmazsa hata verir (çağıran dosyayı yazmaz).
    gunler: günlük tablonun tarihleri; pol: BIS aylık politika faizi (ay başı tarihli seri).
    """
    parcalar = yil_yil([POLITIKA_GUNLUK], {POLITIKA_GUNLUK: "kot"}, gun)
    df = pd.concat([p for p in parcalar if not p.empty], ignore_index=True).dropna(subset=["kot"])
    df = df[df["kot"] > 0].sort_values("tarih").drop_duplicates("tarih")
    kot = df.set_index("tarih")["kot"].astype(float)
    if kot.empty:
        raise ValueError("günlük kotasyon serisi boş (TP.PY.P02.1H)")
    # BIS'in yayımladığı her ayın sonunda iki seri aynı olmalı; değilse TCMB kotasyon düzenini değiştirmiş olabilir.
    ay_sonu = kot.groupby(kot.index.to_period("M")).last()
    ortak = [(str(p), float(v), float(ay_sonu[p])) for p, v in zip(pol.index.to_period("M"), pol.values) if p in ay_sonu.index]
    farkli = [x for x in ortak if abs(x[2] - x[1]) > 1e-6]
    if farkli:
        raise ValueError(f"günlük kotasyon {len(farkli)} ayda BIS serisinden farklı "
                         f"(ör. {farkli[-1][0]}: BIS {farkli[-1][1]}, kotasyon {farkli[-1][2]})")
    if len(ortak) < 12:
        raise ValueError(f"günlük kotasyon BIS ile yalnız {len(ortak)} ayda karşılaştırılabildi — doğrulanamadı")
    idx = pd.DatetimeIndex(gunler)
    g = kot.reindex(idx, method="ffill", tolerance=pd.Timedelta(days=TASIMA_GUN))
    if g.isna().any():
        ilk = idx[g.isna().values][0]
        onceki = kot[kot.index <= ilk]
        raise ValueError(f"günlük kotasyon eksik/bayat: {ilk:%d.%m.%Y} için son {TASIMA_GUN} günde kotasyon yok "
                         f"(son kotasyon {onceki.index[-1]:%d.%m.%Y})" if len(onceki) else
                         f"günlük kotasyon {ilk:%d.%m.%Y} gününden sonra başlıyor")
    print(f"  politika faizi: günlük kotasyon {len(kot)} gün (son {kot.index[-1]:%d.%m.%Y}); BIS ile {len(ortak)} ay sonu aynı")
    return g.values


def denetle_aylik(a, gun):
    if a.empty:
        raise ValueError("aylık tabloda kayıt yok")
    beklenen = pd.date_range(a["tarih"].min(), a["tarih"].max(), freq="MS")
    eksik = [t for t in beklenen if t not in set(a["tarih"])]
    if eksik:
        raise ValueError(f"aylık dizi kesintili (eksik: {', '.join(f'{t:%m.%Y}' for t in eksik[-4:])})")
    bu_ay = pd.Timestamp(gun.year, gun.month, 1)
    if a["tarih"].max() > bu_ay:
        raise ValueError(f"ileri tarihli ay var ({a['tarih'].max():%m.%Y})")
    for kol in AYLIK.values():
        s = a.set_index("tarih")[kol]
        dolu = s.dropna()
        if dolu.empty:
            raise ValueError(f"{kol} serisi hiç gelmedi")
        ara = s.loc[dolu.index[0]:dolu.index[-1]]
        if ara.isna().any():
            raise ValueError(f"{kol} serisinde ara boşluk: {', '.join(f'{t:%m.%Y}' for t in ara[ara.isna()].index[-4:])}")
        gecikme = ay_farki(dolu.index[-1], bu_ay)
        if gecikme > (BIS_GECIKME if kol == "politika" else AYLIK_GECIKME):
            raise ValueError(f"{kol} serisi bayat: son değer {dolu.index[-1]:%m.%Y}")


def denetle_haftalik(h, gun):
    if h.empty:
        raise ValueError("haftalık tabloda kayıt yok")
    aralik = h["tarih"].diff().dt.days.dropna()
    if (aralik != 7).any():
        i = aralik[aralik != 7].index[-1]
        raise ValueError(f"haftalık dizi kesintili ({h.loc[i - 1, 'tarih']:%d.%m.%Y} → {h.loc[i, 'tarih']:%d.%m.%Y}: {int(aralik[i])} gün)")
    kolonlar = list(HAFTALIK.values())
    var = h[kolonlar].notna()
    herhangi = var.any(axis=1)
    if not herhangi.any():
        raise ValueError("haftalık tabloda hiç dolu hafta yok")
    ilk, son = herhangi.idxmax(), herhangi[::-1].idxmax()
    yarim = h.loc[ilk:son][~var.loc[ilk:son].all(axis=1)]
    if len(yarim):
        r = yarim.iloc[-1]
        raise ValueError(f"yarım hafta: {r['tarih']:%d.%m.%Y} ({', '.join(k for k in kolonlar if pd.isna(r[k]))[:90]})"
                         + (f" (+{len(yarim) - 1} hafta)" if len(yarim) > 1 else ""))
    son_hafta = h.loc[son, "tarih"]
    if son_hafta > pd.Timestamp(gun):
        raise ValueError(f"ileri tarihli hafta var ({son_hafta:%d.%m.%Y})")
    if (pd.Timestamp(gun) - son_hafta).days > HAFTA_GECIKME:
        raise ValueError(f"haftalık seriler bayat: son hafta {son_hafta:%d.%m.%Y}")


def denetle_ceyrek(c, gun):
    if c.empty:
        raise ValueError("çeyreklik tabloda kayıt yok")
    kolonlar = list(CEYREK.values())
    while len(c) and c.iloc[-1][kolonlar].isna().all():      # sondaki tümüyle boş dönem: henüz yayımlanmadı
        c = c.iloc[:-1]
    if c.empty:
        raise ValueError("çeyreklik tabloda hiç dolu dönem yok")
    beklenen = pd.date_range(c["tarih"].min(), c["tarih"].max(), freq="QS")
    eksik = [t for t in beklenen if t not in set(c["tarih"])]
    if eksik:
        raise ValueError(f"çeyreklik dizi kesintili (eksik: {', '.join(f'{t.year}-Q{(t.month - 1) // 3 + 1}' for t in eksik[-4:])})")
    bos = c[c[kolonlar].isna().any(axis=1)]
    if len(bos):
        r = bos.iloc[-1]
        raise ValueError(f"çeyreklik tabloda boş hücre: {r['tarih'].year}-Q{(r['tarih'].month - 1) // 3 + 1} "
                         f"({', '.join(k for k in kolonlar if pd.isna(r[k]))})")
    son_donem = c["tarih"].max()
    if son_donem > pd.Timestamp(gun):
        raise ValueError(f"ileri tarihli çeyrek var ({son_donem:%m.%Y})")
    if (pd.Timestamp(gun) - son_donem).days > CEYREK_GECIKME:
        raise ValueError(f"çeyreklik seriler bayat: son dönem {son_donem.year}-Q{(son_donem.month - 1) // 3 + 1}")


def _son_veri(df):
    """Herhangi bir sütunu dolu olan son satırın tarihi."""
    dolu = df[df.drop(columns=["tarih"]).notna().any(axis=1)]
    return pd.to_datetime(dolu["tarih"]).max() if len(dolu) else None


def geri_gitmez(sayfalar):
    """Hiçbir sayfa önceki dosyadan geriye gidemez (son veri tarihi, satır sayısı)."""
    if not OUT.exists():
        return
    for ad, df in sayfalar.items():
        try:
            eski = pd.read_excel(OUT, sheet_name=ad)
            eski_son, eski_n = _son_veri(eski), len(eski)
        except Exception as e:
            print(f"  UYARI: önceki {OUT.name} / {ad} okunamadı ({type(e).__name__}) — geriye gitme denetimi atlandı")
            continue
        yeni_son = _son_veri(df)
        if eski_son is not None and (yeni_son is None or yeni_son < eski_son):
            raise ValueError(f"{ad}: yeni tablonun son verisi ({yeni_son:%d.%m.%Y}) önceki dosyadan ({eski_son:%d.%m.%Y}) eski"
                             if yeni_son is not None else f"{ad}: yeni tabloda veri yok")
        if len(df) < eski_n:
            raise ValueError(f"{ad}: yeni tabloda {len(df)} satır var, önceki dosyada {eski_n} satır vardı")


def main():
    if not KEY:
        print("HATA: EVDS_API_KEY tanımlı değil", file=sys.stderr)
        sys.exit(1)
    gun = bugun()
    son = gun.strftime("%d-%m-%Y")
    print("Para politikası verileri çekiliyor (EVDS)...")

    # Günlük — yıl pencereleri (2022'den bugüne)
    parcalar = yil_yil(list(GUNLUK), GUNLUK, gun)
    for yil, p in zip(range(2022, gun.year + 1), parcalar):
        print(f"  günlük {yil}: {len(p)} gün")
    gunluk = pd.concat([p for p in parcalar if not p.empty], ignore_index=True).sort_values("tarih").reset_index(drop=True)
    gunluk["net_fonlama"] = gunluk["net_fonlama"] / 1000.0          # Milyon TL → Milyar TL
    gunluk = gunluk.dropna(subset=["tlref", "aofm", "on_repo", "net_fonlama"], how="all").reset_index(drop=True)
    denetle_gunluk(gunluk, gun)

    aylik = tablo(fetch(list(AYLIK), "01-01-2015", son), AYLIK, t_ay)
    print(f"  aylık: {len(aylik)} ay ({aylik['tarih'].min().date()} → {aylik['tarih'].max().date()})")
    denetle_aylik(aylik, gun)
    # politika faizi: günlük kotasyon; BIS aylık serisi yalnız doğrulamada kullanılır (yedek değil)
    pol = aylik[["tarih", "politika"]].dropna().set_index("tarih")["politika"]
    try:
        bil = fonlama_bilesimi(gun, gunluk)
        gunluk = gunluk.merge(bil, on="tarih", how="left")
        b = bil.iloc[-1]
        print(f"  fonlama bileşimi: {len(bil)} gün · son gün fonlama {b['fon_toplam']:.0f} − sterilizasyon {b['ster_toplam']:.0f} milyar TL")
    except Exception as e:                       # bileşim ek bilgidir: çekilemezse ana seriler yine yazılır, sayfa bileşimi göstermez
        print(f"  ~ fonlama bileşimi alınamadı ({type(e).__name__}: {str(e)[:160]}) — bileşimsiz devam")
    try:
        hac = repo_hacmi(gun, gunluk)
        gunluk = gunluk.merge(hac, on="tarih", how="left")
        print(f"  gecelik repo işlem hacmi: {len(hac)} gün · son gün {hac['repo_hacim'].iloc[-1]:.0f} milyar TL")
    except Exception as e:
        print(f"  ~ işlem hacmi alınamadı ({type(e).__name__}: {str(e)[:160]}) — hacimsiz devam")
    gunluk["politika_g"] = politika_gunluk(gun, gunluk["tarih"], pol)      # dolu = günlük kaynak (site_export buna bakar)
    gunluk["politika"] = gunluk["politika_g"]
    print("  politika faizi kaynağı: günlük kotasyon")

    haftalik = tablo(fetch(list(HAFTALIK), "01-01-2022", son), HAFTALIK, t_gun)
    print(f"  haftalık: {len(haftalik)} hafta (son {haftalik['tarih'].max().date()})")
    denetle_haftalik(haftalik, gun)
    ceyrek = tablo(fetch(list(CEYREK), "01-01-2015", son), CEYREK, t_ceyrek)
    print(f"  çeyrek: {len(ceyrek)} dönem (son {ceyrek['tarih'].max().date()})")
    denetle_ceyrek(ceyrek, gun)

    sayfalar = {"Gunluk": gunluk, "Aylik": aylik, "Haftalik": haftalik, "Ceyrek": ceyrek}
    geri_gitmez(sayfalar)
    # Önce geçici dosyaya yazılır: yazım yarıda kalırsa asıl dosya bozulmaz.
    gecici = OUT.with_name(OUT.stem + ".yazim.xlsx")
    try:
        with pd.ExcelWriter(gecici) as w:
            for ad, df in sayfalar.items():
                df.to_excel(w, sheet_name=ad, index=False)
        os.replace(gecici, OUT)
    finally:
        if gecici.exists():
            gecici.unlink()
    g = gunluk.iloc[-1]
    print(f"  Son gün {g['tarih'].date()}: politika {g['politika']} · AOFM {g['aofm']} · TLREF {g['tlref']} · net fonlama {g['net_fonlama']:.0f} mlr")
    print(f"Kaydedildi: {OUT.name}")
    print("BAŞARILI")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"HATA: {e} — dosya YAZILMADI, önceki veri duruyor", file=sys.stderr)
        sys.exit(1)
