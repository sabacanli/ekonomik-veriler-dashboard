#!/usr/bin/env python3
"""Carry Trade Monitörü — ham veriler → carry/carry_veri.json  (site_export.build_carry bu dosyayı okur)

Piyasada "yabancıların carry trade pozisyonu" diye izlenen gösterge, bankaların bilanço dışı yabancı para pozisyonudur
(BDDK). O rakam yalnız yabancıyı ölçmez: TCMB'nin kendi swap/vadeli işlemleri, şirketlerin vadeli döviz işlemleri ve içinde
TL olmayan işlemler de içindedir. Bu betik göstergeyi parçalarına ayırmak için gereken kamuya açık verileri toplar.

Kaynaklar (hepsi ücretsiz; yalnız EVDS anahtar ister):
  BDDK Haftalık Bülten  "Yabancı Para Pozisyonu" tablosu: bilanço dışı ve bilanço içi YP pozisyonu, yasal özkaynak.
                        KiyaslamaJsonGetir servisi — verilen tarihe kadarki 13 haftayı döndürür (anahtar gerekmez).
  BDDK Aylık Bülten     Tablo 13 (Yabancı Para Pozisyonu) ve Tablo 14 (Bilanço Dışı İşlemler: vadeli döviz, para swapı,
                        diğer türev, vadeli aktif değer alım-satım; TP ve YP bacakları ayrı) — BasitRaporGetir servisi.
  EVDS                  TCMB taraflı swap stokları (alım / satım yönlü), TL uzlaşmalı vadeli döviz satım pozisyonu, USD kuru,
                        bankaların TL karşılığı döviz işlem hacimleri (yurt içi müşteri / yurt dışı), finansal kesim
                        dışındaki firmaların türev varlık ve yükümlülükleri, yurt dışı yerleşiklerin DİBS / ÖST / ters repo stoku.

Dosya kendi kendinin deposudur: olağan koşuda yalnız son dönemler çekilip üstüne yazılır (bulut koşusu hafif kalır);
--tam ile 2021'den baştan kurulur (TCMB swap stok serisi EVDS'de 2021'de başlar).

Kullanım:  python carry/carry_fetch.py [--tam]        (EVDS_API_KEY ortam değişkeni)
"""
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

import requests

DIZIN = Path(__file__).resolve().parent
KOK = DIZIN.parent
CIKTI = DIZIN / "carry_veri.json"
BUNDLE = str(KOK / "bddk aylik" / "bddk_ca_bundle.pem")      # BDDK sunucusu ara sertifikayı göndermiyor (bkz. bddk aylik/fetch_bddk.py)
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"
BASLANGIC = dt.date(2021, 1, 1)

HAFTA_URL = "https://www.bddk.org.tr/BultenHaftalik"
# alan: (kalem kimliği, para birimi, başlıkta aranacak ifade) — başlık tutmazsa BDDK kimlikleri değiştirmiştir; yanlış seri yazılmaz
HAFTA = {
    "bd_usd": ("9.0.14", "USD", "Bilanço Dışı Yabancı Para Pozisyonu"),
    "bd_tl": ("9.0.14", "TRY", "Bilanço Dışı Yabancı Para Pozisyonu"),
    "bi_usd": ("9.0.11", "USD", "Bilanço İçi Yabancı Para Pozisyonu"),
    "ypngp_usd": ("9.0.17", "USD", "Yabancı Para Net Genel Pozisyonu"),
    "ozk_tl": ("9.0.18", "TRY", "Yasal Özkaynak"),
}
AY_URL = "https://www.bddk.org.tr/BultenAylik/tr/Home/BasitRaporGetir"
# Tablo 14 satırları (milyon TL; TP ve YP sütunları): alım = bankanın vadede teslim alacağı, satım = teslim edeceği.
# Ayrıştırma TP (TL) bacaklarından yapılır: YP sütunlarında altın ve döviz–döviz işlemleri satırlar arasında dağılır
# (ör. swap YP neti eksi, "diğer türev" YP neti çok büyük artı çıkar), TL bacağı ise işlemin TL'ye dokunan kısmını temiz verir.
# "Diğer türev" = opsiyon + vadeli işlem sözleşmesi (futures) + diğer; 45-46 valörlü (henüz takası yapılmamış) alım-satımlardır.
T14 = {"fwd_al": 29, "fwd_sat": 30, "swap_al": 32, "swap_sat": 33, "dig_al": 37, "dig_sat": 38, "vad_al": 45, "vad_sat": 46}
T14_AD = {29: "Vadeli Döviz Alım", 30: "Vadeli Döviz Satım", 32: "Swap Para Alım", 33: "Swap Para", 37: "Diğer Türev Alım", 38: "Diğer Türev Satım",
          45: "Vadeli Aktif Değerler Alım", 46: "Vadeli Aktif Değerler Satım"}

EVDS_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"
EVDS_GUNLUK = {
    # TCMB taraflı swap stokları — TL karşılığı döviz VE altın swapları (toplam serileri döviz karşılığı altın swapını içermez;
    # bileşenlerle sınandı). Kasım 2026'da satım yönlü stokun tamamı altın karşılığı TL swapıdır.
    "TP.SWAPTEKTAR.TOTALSTOKALIMYONLU": "alim",       # alım yönlü: TCMB döviz/altın alır, TL verir; vadede geri verir
    "TP.SWAPTEKTAR.TOTALSTOKSATIMYONLU": "satim",     # satım yönlü: TCMB döviz/altın verir, TL çeker; vadede geri alır
    "TP.TLUZVADDOV.S3": "tlf",                        # TL uzlaşmalı vadeli döviz satımı — toplam açık POZİSYON (stok); hesapta bu kullanılır
    "TP.TLUZVADDOV.S2": "tlf_tcmb",                   #   günlük işlem tutarı, TCMB nezdinde (akım; S3'ün günlük artışı)
    "TP.TLUZVADDOV.S1": "tlf_viop",                   #   günlük işlem tutarı, BIST VİOP nezdinde (akım)
    "TP.DK.USD.A": "usd",
    "TP.TLDOV02.SWP": "swp_yi", "TP.TLDOV04.SWP": "swp_yd", "TP.TLDOV03.SWP": "swp_sube",     # TL karşılığı döviz işlem hacmi: swap
    "TP.TLDOV02.FWD": "fwd_yi", "TP.TLDOV04.FWD": "fwd_yd", "TP.TLDOV03.FWD": "fwd_sube",     # vadeli
}
EVDS_HAFTALIK = {"TP.MKNETHAR.M2": "dibs", "TP.MKNETHAR.M6": "ost", "TP.MKNETHAR.M3": "ters_repo"}     # yurt dışı yerleşiklerin stoku, milyon USD
EVDS_AYLIK = {"TP.FDVY47": "tv", "TP.FDVY48": "tv_kv", "TP.FDVY50": "ty", "TP.FDVY51": "ty_kv"}       # firmaların türev varlık / yükümlülükleri
# Yurt dışı yerleşiklerin TL mevduatı (haftalık, bin TL; "Bankacılık Sektörü TL Mevduatı", Haziran 2024'ten beri). DİKKAT: gerçek
# kişi / tüzel kişi ayrımı YOK — yurt dışında yaşayan bireyler de içindedir ve seri iki yıldır 11–13 milyar USD'de yataydır; carry
# toplamına EKLENMEZ, sayfada yalnız bilgi olarak gösterilir (30.11.2026).
EVDS_MEVDUAT = {"TP.HPBITABLO3.21": "yd", "TP.HPBITABLO3.23": "yd_vadeli", "TP.HPBITABLO3.24": "ydb", "TP.HPBITABLO3.25": "ydb_vadesiz"}


def tekrarla(is_, n=3, bekle=3):
    for i in range(n):
        try:
            return is_()
        except Exception:
            if i == n - 1:
                raise
            time.sleep(bekle * (i + 1))


# ── BDDK haftalık ──────────────────────────────────────────────────────────────────────────────────────────────────
def hafta_cek(pencereler):
    """pencereler: bitiş tarihleri. Her (tarih, kalem) çağrısı o tarihe kadarki 13 haftayı verir → {iso tarih: {alan: değer}}"""
    S = requests.Session()
    S.headers.update({"User-Agent": UA, "Accept-Language": "tr-TR,tr;q=0.9"})
    S.verify = BUNDLE
    tekrarla(lambda: S.get(HAFTA_URL, timeout=60).raise_for_status())
    out = {}
    for bitis in pencereler:
        for alan, (kid, para, beklenen) in HAFTA.items():
            def cagri():
                r = S.post(HAFTA_URL + "/tr/Home/KiyaslamaJsonGetir", timeout=90, headers={"X-Requested-With": "XMLHttpRequest"},
                           data={"dil": "tr", "tarih": bitis.strftime("%d.%m.%Y"), "id": kid, "parabirimi": para, "sutun": 3, "tarafKodu": "10001", "gun": 90})
                r.raise_for_status()
                return r.json()
            j = tekrarla(cagri)
            baslik = j.get("Baslik") or ""
            if beklenen not in baslik or f"({para})" not in baslik or "[Sektör]" not in baslik:
                raise RuntimeError(f"BDDK haftalık: {kid} kalemi beklenen seri değil (başlık: {baslik!r})")
            for x, y in zip(j.get("XEkseni") or [], j.get("YEkseni") or []):
                m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", str(x).strip())
                if m and y is not None:
                    out.setdefault(f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}", {})[alan] = round(float(y), 2)
            time.sleep(0.15)
    return out


# ── BDDK aylık ─────────────────────────────────────────────────────────────────────────────────────────────────────
def ay_tablo(no, y, m):
    def cagri():
        r = requests.post(AY_URL, timeout=60, verify=BUNDLE, headers={"X-Requested-With": "XMLHttpRequest", "User-Agent": UA},
                          data=[("tabloNo", no), ("yil", y), ("ay", m), ("paraBirimi", "TL"), ("taraf", "10001")])
        r.raise_for_status()
        return r.json()
    j = tekrarla(cagri)
    if not j.get("success"):
        return None
    return {x["cell"][1]: x["cell"] for x in j["Json"]["data"]["rows"]}


def ay_cek(y, m):
    """BDDK aylık Tablo 13 + 14 → tek kayıt (milyon TL). Dönem yayımlanmamışsa None."""
    t13, t14 = ay_tablo(13, y, m), ay_tablo(14, y, m)
    if not t13 or not t14 or not (float(t13[4][4]) > 0):
        return None
    if "Bilanço Dışı Varlıklar" not in t13[4][2] or "Bilanço Dışı Yükümlülükler" not in t13[8][2] or "Yasal Özkaynak" not in t13[10][2]:
        raise RuntimeError("BDDK aylık Tablo 13 satır düzeni değişmiş")
    for no, ad in T14_AD.items():
        if ad.replace(" ", "") not in str(t14[no][2]).replace(" ", ""):
            raise RuntimeError(f"BDDK aylık Tablo 14 satır düzeni değişmiş: {no}. satır {t14[no][2]!r} ({ad!r} bekleniyordu)")
    k = {"bd_varlik": float(t13[4][4]), "bd_yuk": float(t13[8][4]), "ozkaynak": float(t13[10][4])}
    for alan, no in T14.items():
        k[alan + "_tp"], k[alan + "_yp"] = float(t14[no][4]), float(t14[no][5])
    return k


# ── EVDS ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def evds(kodlar, bas, son):
    anahtar = os.environ.get("EVDS_API_KEY") or os.environ.get("TCMB_API_KEY")
    if not anahtar:
        raise RuntimeError("EVDS_API_KEY tanımlı değil")
    url = f"{EVDS_URL}/series={'-'.join(kodlar)}&startDate={bas:%d-%m-%Y}&endDate={son:%d-%m-%Y}&type=json"

    def cagri():
        r = requests.get(url, headers={"key": anahtar, "User-Agent": "Mozilla/5.0"}, timeout=90)
        r.raise_for_status()
        return r.json().get("items", [])
    return tekrarla(cagri)


def sayi(v):
    return None if v in (None, "", "ND") else round(float(v), 4)


def evds_tarihli(esleme, bas, son):
    """Günlük / haftalık seriler (Tarih: GG-AA-YYYY) → {iso: {alan: değer}}; yıl yıl pencereyle (istek başına ~1000 satır sınırı)."""
    out = {}
    for yil in range(bas.year, son.year + 1):
        a, z = max(bas, dt.date(yil, 1, 1)), min(son, dt.date(yil, 12, 31))
        for it in evds(list(esleme), a, z):
            g, ay, y = it["Tarih"].split("-")
            kayit = {alan: sayi(it.get(kod.replace(".", "_"))) for kod, alan in esleme.items()}
            kayit = {k: v for k, v in kayit.items() if v is not None}
            if kayit:
                out[f"{y}-{int(ay):02d}-{int(g):02d}"] = kayit
    return out


def evds_aylik(esleme, bas, son):
    out = {}
    for it in evds(list(esleme), bas, son):
        y, ay = it["Tarih"].split("-")
        kayit = {alan: sayi(it.get(kod.replace(".", "_"))) for kod, alan in esleme.items()}
        if any(v is not None for v in kayit.values()):
            out[f"{y}-{int(ay):02d}"] = kayit
    return out


def birlestir(eski, yeni):
    for k, v in yeni.items():
        eski.setdefault(k, {}).update(v)


def main():
    tam = "--tam" in sys.argv
    V = {"hafta": {}, "ay": {}, "gunluk": {}, "stok": {}, "firma": {}, "mevduat": {}}
    onceki = None
    if CIKTI.exists():
        try:
            onceki = json.loads(CIKTI.read_text(encoding="utf-8"))
            if not tam:
                V.update(json.loads(json.dumps(onceki)))      # kopya: karşılaştırma için eskisi bozulmasın
        except Exception as e:
            print(f"  ~ carry_veri.json okunamadı ({e}) — baştan kuruluyor")
            tam = True
    bugun = dt.date.today()
    tam = tam or not V["hafta"] or not V["ay"] or not V["gunluk"]
    sorun = []

    # 1) BDDK haftalık: olağan koşuda son iki pencere (26 hafta), tam kurulumda 2021'e kadar geri
    try:
        pencereler, t = [], bugun
        while t >= (BASLANGIC if tam else bugun - dt.timedelta(days=100)):
            pencereler.append(t)
            t -= dt.timedelta(days=84)          # 13 haftalık pencereler bir hafta bindirmeli
        h = hafta_cek(pencereler)
        birlestir(V["hafta"], h)
        print(f"  BDDK haftalık: {len(h)} hafta çekildi · toplam {len(V['hafta'])} · son {max(V['hafta'])}")
    except Exception as e:
        sorun.append(f"BDDK haftalık: {type(e).__name__}: {str(e)[:160]}")

    # 2) BDDK aylık: eksik aylar + son üç ay (revizyon)
    try:
        aylar, y, m = [], BASLANGIC.year, BASLANGIC.month
        while (y, m) <= (bugun.year, bugun.month):
            aylar.append((y, m))
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
        son3 = set(aylar[-4:])
        n = 0
        for (y, m) in aylar:
            anahtar = f"{y}-{m:02d}"
            if anahtar in V["ay"] and (y, m) not in son3:
                continue
            k = ay_cek(y, m)
            if k:
                V["ay"][anahtar] = k
                n += 1
        print(f"  BDDK aylık: {n} ay çekildi · toplam {len(V['ay'])} · son {max(V['ay'])}")
    except Exception as e:
        sorun.append(f"BDDK aylık: {type(e).__name__}: {str(e)[:160]}")

    # 3) EVDS
    try:
        bas = BASLANGIC if tam else dt.date(bugun.year - 1, 1, 1)
        g = evds_tarihli(EVDS_GUNLUK, bas, bugun)
        birlestir(V["gunluk"], g)
        s = evds_tarihli(EVDS_HAFTALIK, bas, bugun)
        birlestir(V["stok"], s)
        f = evds_aylik(EVDS_AYLIK, bas, bugun)
        birlestir(V["firma"], f)
        md = evds_tarihli(EVDS_MEVDUAT, max(bas, dt.date(2024, 6, 1)), bugun)
        birlestir(V["mevduat"], md)
        print(f"  EVDS: günlük {len(g)} gün (son {max(V['gunluk'])}) · stok {len(s)} hafta (son {max(V['stok'])}) · firma {len(f)} ay (son {max(V['firma'])})")
    except Exception as e:
        sorun.append(f"EVDS: {type(e).__name__}: {str(e)[:160]}")

    for s_ in sorun:
        print("  ~", s_)
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::warning::Carry Trade — {s_}")
    if len(sorun) == 3:
        print("HATA: hiçbir kaynak güncellenemedi", file=sys.stderr)
        return 1
    V = {k: dict(sorted(V[k].items())) for k in ("hafta", "ay", "gunluk", "stok", "firma", "mevduat")}
    # Okunamayan kaynakların adı dosyaya yazılır (yalnız ad; liste değişmedikçe dosya da değişmez). Betik kısmi başarıda 0 ile
    # bittiği için koşu yeşil kalır; sabah kontrolcüsü bu listeyi sayfanın verisinden okuyup uyarır (bulut IP'si engellenirse vb.).
    kaynak_sorun = sorted(s_.split(":")[0] for s_ in sorun)
    veri_ayni = bool(onceki) and all(onceki.get(k) == V[k] for k in V)
    if veri_ayni and (onceki.get("sorun") or []) == kaynak_sorun:
        # yeni veri yok: dosyaya dokunulmaz (koşu boş commit üretmez; sayfadaki tarih verinin son değiştiği andır)
        print("Yeni veri yok — carry_veri.json değişmedi" + (" (bazı kaynaklar güncellenemedi)" if sorun else ""))
    else:
        V["sorun"] = kaynak_sorun
        V["guncelleme"] = (onceki.get("guncelleme") if veri_ayni else None) or \
            dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).strftime("%d.%m.%Y %H:%M")      # Türkiye saati (bulut koşusu UTC'dedir)
        CIKTI.write_text(json.dumps(V, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(f"Kaydedildi: carry/carry_veri.json ({CIKTI.stat().st_size // 1024} KB)" + (" — bazı kaynaklar güncellenemedi" if sorun else ""))
    print("BAŞARILI" if not sorun else "KISMEN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
