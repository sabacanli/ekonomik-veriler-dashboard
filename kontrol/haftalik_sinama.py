#!/usr/bin/env python3
"""Haftanın Veri Özeti (site/haftalik.html + site/data/haftalik.json) sınaması.

    python3 kontrol/haftalik_sinama.py           çıkış kodu 0 = geçti, 1 = kaldı
    python3 kontrol/haftalik_sinama.py --siki    paketler yeni üretilmişken: defter bugünkü paketlerle BİREBİR aynı olmalı

Dört bölüm:
  A. Hesap (haftalik/haftalik_veri.py), yapay veriyle — yuvarlama ve sayı biçimi, hafta hesabı, yeni dönem / düzeltme /
     geriye giden kaynak / okunamayan seri / birden çok dönem atlama, BDDK ek satırları, günlük göstergelerin hafta
     kapanışları, saklama süresi, özet cümlesi ve yazmadan önceki denetimin yakalaması gerekenler.
  B. Gerçek veri — yayındaki paketlerle: defter bugünkü paketlerle yeniden kurulunca eski kayıt silinmiyor / değeri
     oynamıyor mu, defterdeki son değerler serilerin kendi paketindeki son değerle aynı mı, BDDK ek satırlarının hepsi
     bulunuyor mu, Grafik Atölyesi aynı seriyi aynı okuyor mu.
  C. Sayfa — site/haftalik.html betiği Node'da sahte bir sayfa üzerinde çalıştırılır: açılıştaki hafta, hafta gezinme,
     adres (#h=…), "Öne çıkanlar / Tüm seriler", sayı ve değişim biçimi (Python tarafıyla aynı mı), düzeltme işareti,
     takvim bölümü, dışa aktarılan tablo, zararlı metnin kaçışlanması, veri gelmezse davranış.
     (node yoksa bu bölüm atlanır ve SÖYLENİR; atlanmış bölümle "geçti" denmez → çıkış kodu 1.)
  D. Pazar e-postası — "Haftaya Bakış" e-postasındaki "Bu Hafta Açıklanan Veriler" tablosu (haftalik_veri.hafta_tablosu →
     haberler/hafta_ozeti.py kaydeder → haberler/bulten_gonder.py çizer): satırlar sayfanın o haftadaki görünümüyle birebir
     aynı mı (hafta sınır günleri, değişmeyen değer, öncekisi olmayan ilk gözlem, düzeltilmiş değer dahil), her satır kendi
     hücrelerinde doğru mu (değer, önceki, değişim, yön rengi), düz metin karşılığı, bozuk tablo / çizim hatası / bozuk paket
     e-postayı düşürmüyor mu (tablo hiç çizilmez, e-posta eski hâliyle gider), zararlı metin, Gmail boyut sınırı.

Ne zaman çalıştırılır: haftalik/haftalik_veri.py, site_export.py içindeki _at_seri / _at_katalog / build_haftalik,
site/haftalik.html ya da haftalık e-posta (haberler/hafta_ozeti.py, haberler/bulten_gonder.py) değiştiğinde; göndermeden
önce iki ortamda (yerel Python ve bulutla aynı Python 3.11 + yeni pandas).
Ağ ve anahtar istemez; depodaki dosyalara yazmaz.
"""
import datetime as dt
import importlib.util
import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

_spec = importlib.util.spec_from_file_location("haftalik_veri", BASE / "haftalik" / "haftalik_veri.py")
hv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hv)

SORUN, SAYAC = [], [0]


def sina(kosul, ileti):
    SAYAC[0] += 1
    if not kosul:
        SORUN.append(ileti)


def hata_bekle(fn, parca, ad):
    try:
        fn()
    except ValueError as e:
        sina(parca in str(e), f"{ad}: hata iletisi beklenen gibi değil ({parca!r} yok) → {e}")
    else:
        sina(False, f"{ad}: ValueError bekleniyordu, dosya yazılacaktı")


def gun(iso):
    return dt.date.fromisoformat(iso)


# ───────────────────────── A. hesap (yapay veri) ─────────────────────────

GRUP_AD = {"enflasyon": "Enflasyon ve beklentiler", "buyume": "Büyüme", "kamu": "Kamu maliyesi", "rezerv": "Rezervler ve dış denge",
           "yabanci": "Yabancı yatırımcı", "kredi": "Krediler", "mevduat": "Mevduat", "banka": "Bankacılık", "faiz": "Faizler", "piyasa": "Piyasalar"}
SAYFA_AD = {"kredi.html": "Kredi Faizleri", "enflasyon.html": "TÜFE Enflasyon"}


def _k(kid, ad, grup, birim, ond, tur, frekans, sayfa="kredi.html", **ek):
    d = {"id": kid, "ad": ad, "uzun": ad + " (uzun ad)", "grup": grup, "birim": birim, "ondalik": ond, "tur": tur, "frekans": frekans,
         "kaynak": "TCMB", "sayfa": sayfa}
    d.update(ek)
    return d


def yapay_katalog():
    k = [_k(f"h{i}", f"Haftalık faiz {i}", "kredi", "%", 2, "oran", "haftalık") for i in range(30)]
    k += [
        _k("tufe_yillik", "TÜFE yıllık enflasyon", "enflasyon", "%", 2, "oran", "aylık", "enflasyon.html", kaynak="TÜİK"),
        _k("tufe_aylik", "TÜFE aylık enflasyon", "enflasyon", "%", 2, "oran", "aylık", "enflasyon.html", kaynak="TÜİK"),
        _k("tufe_cekirdek", "Çekirdek enflasyon", "enflasyon", "%", 2, "oran", "aylık", "enflasyon.html", kaynak="TÜİK"),
        _k("butce_dengesi", "Bütçe dengesi", "kamu", "milyar TL", 1, "akim", "aylık"),
        _k("redk", "Reel efektif döviz kuru", "rezerv", "endeks", 2, "duzey", "aylık"),
        _k("gsyh_buyume", "GSYH büyümesi (yıllık)", "buyume", "%", 1, "oran", "çeyreklik", kaynak="TÜİK"),
        _k("rezerv_altin", "Altın rezervi (haftalık)", "rezerv", "milyar USD", 1, "duzey", "haftalık"),
        _k("rezerv_doviz", "Döviz rezervi (haftalık)", "rezerv", "milyar USD", 1, "duzey", "haftalık"),
        _k("yabanci_toplam", "Yabancı net alımı — toplam", "yabanci", "milyon USD", 0, "akim", "haftalık"),
        _k("yabanci_hisse", "Yabancı net hisse alımı", "yabanci", "milyon USD", 0, "akim", "haftalık"),
        _k("yabanci_dibs", "Yabancı net DİBS alımı", "yabanci", "milyon USD", 0, "akim", "haftalık"),
        _k("kredi_buyume", "Kredi büyümesi <13 hafta> & \"yıllık\"", "kredi", "%", 1, "oran", "haftalık", **{"not": "kur etkisinden arındırılmış"}),
        # günlük
        _k("rezerv_brut", "Brüt rezerv", "rezerv", "milyar USD", 1, "duzey", "günlük"),
        _k("politika", "Politika faizi", "faiz", "%", 2, "oran", "günlük"),
        _k("net_fonlama", "TCMB net fonlaması", "faiz", "milyar TL", 0, "akim", "günlük"),
        _k("usdtry", "USD/TRY", "piyasa", "TL", 4, "duzey", "günlük", kaynak="TradingView"),
        _k("dxy", "Dolar endeksi (DXY)", "piyasa", "endeks", 2, "duzey", "günlük", kaynak="TradingView"),
        # sayfaya alınmayan seri (DISARIDA)
        _k("api_portfoy", "APİ portföyü", "faiz", "milyar TL", 0, "duzey", "günlük"),
    ]
    return k


def cumalar(son, n=6):
    d = gun(son)
    return [(d - dt.timedelta(weeks=i)).isoformat() for i in range(n - 1, -1, -1)]


def is_gunleri(bas, bit):
    d, out = gun(bas), []
    while d <= gun(bit):
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def yapay_veri():
    """Taban: haftalık seriler 13.11.2026 Cuma'ya, aylıklar Ekim 2026'ya, çeyreklik 2026 2. çeyreğe kadar."""
    S = {}
    for i in range(30):
        S[f"h{i}"] = [(t, round(40 + i + 0.1 * j, 2)) for j, t in enumerate(cumalar("2026-11-13"))]
    ay = ["2026-06-01", "2026-07-01", "2026-08-01", "2026-09-01", "2026-10-01"]
    S["tufe_yillik"] = list(zip(ay, [33.1, 32.4, 31.2, 30.5, 29.77]))
    S["tufe_aylik"] = list(zip(ay, [1.9, 2.1, 2.0, 2.3, 2.58]))
    S["tufe_cekirdek"] = list(zip(ay, [31.0, 30.6, 30.1, 29.8, 29.2]))
    S["butce_dengesi"] = list(zip(ay, [-120.4, -95.0, 30.2, -210.75, -180.3]))
    S["redk"] = list(zip(ay, [105.1, 106.0, 106.9, 107.2, 107.67]))
    S["gsyh_buyume"] = [("2025-12-01", 3.6), ("2026-03-01", 2.9), ("2026-06-01", 2.2)]
    S["rezerv_altin"] = [(t, v) for t, v in zip(cumalar("2026-11-13"), [88.0, 89.1, 90.2, 90.9, 91.3, 91.64])]
    S["rezerv_doviz"] = [(t, v) for t, v in zip(cumalar("2026-11-13"), [52.0, 51.5, 51.1, 50.9, 50.6, 50.44])]
    S["yabanci_toplam"] = [(t, v) for t, v in zip(cumalar("2026-11-13"), [120.0, -340.0, 510.0, 75.0, -60.0, -953.4])]
    S["yabanci_hisse"] = [(t, v) for t, v in zip(cumalar("2026-11-13"), [20.0, -40.0, 110.0, 15.0, -6.0, -48.0])]
    S["yabanci_dibs"] = [(t, v) for t, v in zip(cumalar("2026-11-13"), [100.0, -300.0, 400.0, 60.0, -54.0, -464.0])]
    S["kredi_buyume"] = [(t, v) for t, v in zip(cumalar("2026-11-13"), [18.0, 17.6, 17.3, 17.0, 16.9, 16.7])]
    g = is_gunleri("2026-11-02", "2026-11-20")
    S["rezerv_brut"] = [(t, 130.0 + 0.61 * j) for j, t in enumerate(g)]
    S["politika"] = [(t, 36.0) for t in g]
    S["net_fonlama"] = [(t, 100.0 + 3 * j) for j, t in enumerate(g)]
    S["usdtry"] = [(t, 50.0 + 0.0431 * j) for j, t in enumerate(g)]
    S["dxy"] = [(t, 101.0 - 0.07 * j) for j, t in enumerate(g)]
    S["api_portfoy"] = [(t, 900.0) for t in g]
    return S


def yapay_ek(iso, taban=1.0):
    return {kid: (iso, round(taban + 0.13 * i, 4)) for i, (kid, *_) in enumerate(hv.EK_BDDK)}


def kopya(S):
    return {k: list(v) for k, v in S.items()}


def bolum_a():
    yv, ts = hv.yuvarla, hv.tr_sayi

    # — yuvarlama ve biçim —
    sina(yv(39.15, 1) == 39.2, f"yuvarla(39,15) → {yv(39.15, 1)} (39,2 olmalı: ondalık gösterimde yarım yukarı)")
    sina(yv(2.675, 2) == 2.68, f"yuvarla(2,675) → {yv(2.675, 2)}")
    sina(yv(-1.25, 1) == -1.3, f"yuvarla(-1,25) → {yv(-1.25, 1)}")
    sina(yv(1234.5, 0) == 1235.0 and yv(0.5, 0) == 1.0, "yuvarla: yarım yukarı (tam sayıya)")
    sina(math.copysign(1, yv(-0.04, 1)) == 1.0 and str(yv(-0.04, 1)) == "0.0", "yuvarla(-0,04) eksi sıfır dönüyor ('-0,0' yazılır)")
    for kotu in (float("nan"), float("inf")):
        hata_bekle(lambda k=kotu: yv(k, 1), "sonlu olmayan", f"yuvarla({kotu})")
    sina(ts(1234.5, 1) == "1.234,5" and ts(-892, 0) == "-892" and ts(1234567.891, 2) == "1.234.567,89", "tr_sayi: binlik nokta, ondalık virgül")
    sina(ts(4.0, 1, True) == "+4,0" and ts(-0.31, 2, True) == "-0,31" and ts(-0.04, 1) == "0,0", "tr_sayi: işaret")
    dm = hv.deger_metni
    sina(dm(30.08, "%", 2) == "%30,08" and dm(-1.6, "%", 1) == "-%1,6" and dm(-0.04, "%", 1) == "%0,0", f"deger_metni yüzde: {dm(30.08, '%', 2)} · {dm(-1.6, '%', 1)} · {dm(-0.04, '%', 1)}")
    sina(dm(136.74, "milyar USD", 1) == "136,7 milyar USD" and dm(-892.4, "milyon USD", 0) == "-892 milyon USD", "deger_metni birim")

    # — hafta —
    sina(hv.hafta_basi(gun("2026-12-05")) == gun("2026-11-30") and hv.hafta_basi(gun("2026-11-30")) == gun("2026-11-30")
         and hv.hafta_basi(gun("2026-12-06")) == gun("2026-11-30"), "hafta_basi: Pazartesi–Pazar")
    sina(hv.hafta_kimlik(gun("2026-12-05")) == "2026-W49" and hv.hafta_kimlik(gun("2026-12-28")) == "2026-W53"
         and hv.hafta_kimlik(gun("2027-01-03")) == "2026-W53" and hv.hafta_kimlik(gun("2027-01-04")) == "2027-W01", "hafta_kimlik: ISO haftası, yıl sınırı")
    sina(hv.hafta_aralik(gun("2026-11-23")) == "23–29 Kasım 2026", hv.hafta_aralik(gun("2026-11-23")))
    sina(hv.hafta_aralik(gun("2026-11-30")) == "30 Kasım – 6 Aralık 2026", hv.hafta_aralik(gun("2026-11-30")))
    sina(hv.hafta_aralik(gun("2026-12-28")) == "28 Aralık 2026 – 3 Ocak 2027", hv.hafta_aralik(gun("2026-12-28")))
    de = hv.donem_etiket
    sina(de("2026-11-01", "aylık") == "Kasım 2026" and de("2026-09-01", "çeyreklik") == "2026 3. çeyrek" and de("2026-12-01", "çeyreklik") == "2026 4. çeyrek"
         and de("2026-03-01", "çeyreklik") == "2026 1. çeyrek" and de("2026-11-27", "haftalık") == "27.11.2026" and de("2026-01-05", "günlük") == "05.01.2026", "donem_etiket")

    # — değişim —
    oran, akim = {"id": "x", "tur": "oran", "ondalik": 2}, {"id": "x", "tur": "akim", "ondalik": 0}
    stok, duzey = {"id": "rezerv_brut", "tur": "duzey", "ondalik": 1}, {"id": "usdtry", "tur": "duzey", "ondalik": 4}
    sina([hv.degisim_turu(m) for m in (oran, akim, stok, duzey)] == ["puan", "birim", "birim", "yuzde"], "degisim_turu")
    sina(hv.degisim(oran, 1.115, 1.0) == 0.12, f"değişim ikili kayan nokta tuzağı: 1,115 − 1,0 → {hv.degisim(oran, 1.115, 1.0)} (0,12 olmalı)")
    sina(hv.degisim(oran, 30.08, 29.77) == 0.31 and hv.degisim(oran, 1.11, 2.58) == -1.47, "değişim: puan")
    sina(hv.degisim(stok, 143.14, 139.16) == 4.0, f"değişim yuvarlanmamış değerden: 143,14 − 139,16 → {hv.degisim(stok, 143.14, 139.16)} (4,0; görünen 143,1 − 139,2 = 3,9 değil)")
    sina(hv.degisim(akim, -892.0, -953.4) == 61.0, "değişim: akım, kendi biriminde")
    sina(hv.degisim(duzey, 50.9604, 50.7464) == 0.4 and hv.degisim(duzey, 91.47, 95.2) == -3.9, "değişim: yüzde")
    sina(hv.degisim(duzey, 5.0, 0.0) is None and hv.degisim(duzey, 5.0, -2.0) is None, "değişim: yüzde, payda sıfır/eksi → hesaplanmaz")
    sina(hv.degisim(oran, None, 1.0) is None and hv.degisim(oran, 1.0, None) is None, "değişim: eksik değer")
    sina(math.copysign(1, hv.degisim(oran, 1.001, 1.004)) == 1.0, "değişim: eksi sıfır dönüyor")

    # — meta —
    meta = hv.meta_kur(yapay_katalog(), SAYFA_AD)
    kimlik = [m["id"] for m in meta]
    sina("api_portfoy" not in kimlik, "DISARIDA'daki seri sayfaya alınmış")
    sina(all(k in kimlik for k, *_ in hv.EK_BDDK), "BDDK ek satırları meta'da yok")
    sina([hv.GRUP_SIRA.index(m["grup"]) for m in meta] == sorted(hv.GRUP_SIRA.index(m["grup"]) for m in meta), "meta grup sırasında değil")
    sina(kimlik.index("tufe_yillik") < kimlik.index("tufe_aylik") < kimlik.index("tufe_cekirdek"), "grup içinde katalog sırası korunmuyor")
    sina(next(m for m in meta if m["id"] == "tufe_yillik")["sayfa_ad"] == "TÜFE Enflasyon", "sayfa adı eşlenmedi")
    hata_bekle(lambda: hv.meta_kur(yapay_katalog() + [_k("h0", "yinelenen", "kredi", "%", 2, "oran", "haftalık")], SAYFA_AD), "yineleniyor", "yinelenen kimlik")
    hata_bekle(lambda: hv.meta_kur([_k("z", "z", "bilinmeyen", "%", 2, "oran", "haftalık")], SAYFA_AD), "GRUP_SIRA", "tanımsız grup")
    hata_bekle(lambda: hv.meta_kur([_k("z", "z", "kredi", "%", 2, "oran", "yıllık")], SAYFA_AD), "sıklık", "tanımsız sıklık")
    hata_bekle(lambda: hv.meta_kur([_k("z", "z", "kredi", "%", 2, "hız", "haftalık")], SAYFA_AD), "tür", "tanımsız tür")
    hata_bekle(lambda: hv.meta_kur([{k: v for k, v in _k("z", "z", "kredi", "%", 2, "oran", "haftalık").items() if k != "birim"}], SAYFA_AD), "'birim' yok", "eksik alan")

    # — ek_oku —
    bddk = {"son": "27.11.2026", "tablo1": [{"label": e[2], "hafta": 0.5 + i} for i, e in enumerate(hv.EK_BDDK) if e[1] == "tablo1"],
            "tablo2": [{"label": e[2], "hafta": -1.5 + i} for i, e in enumerate(hv.EK_BDDK) if e[1] == "tablo2"]}
    ek = hv.ek_oku(bddk)
    sina(len(ek) == len(hv.EK_BDDK) and all(t == "2026-11-27" for t, _ in ek.values()), "ek_oku: bütün satırlar okunmadı")
    eksik = dict(bddk, tablo1=bddk["tablo1"][1:] + [{"label": "Başka satır", "hafta": 9.9}])
    sina(len(hv.ek_oku(eksik)) == len(hv.EK_BDDK) - 1, "ek_oku: adı tutmayan satır atlanmadı")
    bozuk = dict(bddk, tablo2=[dict(r, hafta=x) for r, x in zip(bddk["tablo2"], [None, "1,2", float("nan")])])
    sina(not any(k.startswith("bddk_mevduat") for k in hv.ek_oku(bozuk)), "ek_oku: sayı olmayan değer okunmuş")
    for kotu in ("", "2026-11-27", "31.02.2026"):
        hata_bekle(lambda k=kotu: hv.ek_oku(dict(bddk, son=k)), "", f"ek_oku: bozuk tarih {kotu!r}")

    # ── senaryo: koşu koşu defter ──
    S = yapay_veri()
    kur = lambda S_, ek_, onceki, bugun, damga="x": hv.kur(meta, S_, ek_, onceki, gun(bugun), GRUP_AD, damga)

    # T0 — ilk kuruluş: her seri taban, kayıt yok
    p0, r0 = kur(S, yapay_ek("2026-11-13"), None, "2026-11-23", "23.11.2026 08:20")
    donemlik = [m["id"] for m in meta if m["frekans"] != "günlük"]
    sina(sorted(r0["taban"]) == sorted(donemlik) and not r0["yeni"], "ilk kuruluş: bütün dönemlik seriler tabana alınmalı, kayıt düşmemeli")
    sina(p0["aciklanan"] == [] and p0["ilk_hafta"] == "2026-11-23", "ilk kuruluş: defter boş ve bu haftayla başlamalı")
    sina([(h["id"], h["n"]) for h in p0["haftalar"]] == [("2026-W48", 0)], f"ilk kuruluş: hafta listesi → {p0['haftalar']}")
    sina(p0["ozet_html"] and "<" not in p0["ozet_html"], "ilk kuruluş: özet cümlesi (genel tanıtım) yok")
    sina(p0["durum"]["h0"] == {"t": "2026-11-13", "v": 40.5, "h": 40.5}, f"taban durumu → {p0['durum']['h0']}")
    sina(p0["updated"] == "23.11.2026 08:20" and p0["bugun"] == "2026-11-23", "damga / bugün")
    sina(set(p0["seriler"]) == set(kimlik) and "api_portfoy" not in p0["gunluk"], "seri tanımları")
    sr = p0["seriler"]
    sina(sr["tufe_yillik"]["m"] == 1 and sr["tufe_cekirdek"]["m"] == 0 and sr["bddk_kredi_toplam"]["ek"] == 1 and sr["h0"]["ek"] == 0, "öne çıkan / ek işaretleri")
    sina(sr["h0"]["dt"] == "puan" and sr["butce_dengesi"]["dt"] == "birim" and sr["rezerv_altin"]["dt"] == "birim" and sr["redk"]["dt"] == "yuzde"
         and sr["usdtry"]["dt"] == "yuzde" and sr["rezerv_brut"]["dt"] == "birim", "değişim türleri")
    sina(sr["kredi_buyume"].get("not") == "kur etkisinden arındırılmış" and "not" not in sr["h0"], "not alanı")
    sina([g["kod"] for g in p0["gruplar"]] == [g for g in hv.GRUP_SIRA if any(m["grup"] == g for m in meta)] and p0["gruplar"][0]["ad"] == "Enflasyon ve beklentiler", "grup listesi")

    # T1 — Perşembe: beş haftalık seride yeni dönem (20.11)
    S1 = kopya(S)
    for i in range(5):
        S1[f"h{i}"].append(("2026-11-20", round(41.37 + i, 2)))
    p1, r1 = kur(S1, yapay_ek("2026-11-13"), p0, "2026-11-26")
    sina(r1["yeni"] == [f"h{i}" for i in range(5)] and not r1["taban"] and not r1["revize"], f"yeni dönem → {r1['yeni']}")
    e = next(x for x in p1["aciklanan"] if x["s"] == "h0")
    sina(e == {"s": "h0", "g": "2026-11-26", "t": "2026-11-20", "d": "20.11.2026", "v": 41.37, "o": 40.5, "od": "13.11.2026", "dg": 0.87, "oh": 40.5}, f"yeni dönem kaydı → {e}")
    sina([(h["id"], h["n"]) for h in p1["haftalar"]] == [("2026-W48", 5)] and p1["durum"]["h0"]["t"] == "2026-11-20", "yeni dönem: hafta sayısı / durum")
    sina([x["s"] for x in p1["aciklanan"]] == [f"h{i}" for i in range(5)], "kayıt sırası sayfa sırası değil")

    # T2 — aynı gün ikinci koşu: hiçbir şey değişmez
    p2, r2 = kur(S1, yapay_ek("2026-11-13"), p1, "2026-11-26")
    sina(p2 == p1 and not r2["yeni"] and not r2["revize"], "aynı veriyle ikinci koşu defteri değiştirdi")

    # T3 — Cuma: h0'ın yeni dönemi düzeltildi; h5'in TABAN dönemi düzeltildi; BDDK yeni hafta
    S3 = kopya(S1)
    S3["h0"][-1] = ("2026-11-20", 41.52)
    S3["h5"][-1] = ("2026-11-13", 45.99)
    p3, r3 = kur(S3, yapay_ek("2026-11-20", taban=2.0), p2, "2026-11-27")
    e = next(x for x in p3["aciklanan"] if x["s"] == "h0")
    sina(e["v"] == 41.52 and e.get("r") == 1 and e["g"] == "2026-11-26" and e["dg"] == 1.02 and e["o"] == 40.5, f"düzeltme: kayıt güncellenmeli, giriş günü değişmemeli → {e}")
    sina("h0" in r3["revize"] and "h5" in r3["revize"] and p3["durum"]["h5"]["v"] == 45.99 and not any(x["s"] == "h5" for x in p3["aciklanan"]),
         "taban dönemindeki düzeltme: durum güncellenir, kayıt düşmez")
    ekk = [x for x in p3["aciklanan"] if x["s"].startswith("bddk_")]
    sina(len(ekk) == len(hv.EK_BDDK) and all(x["g"] == "2026-11-27" and x["t"] == "2026-11-20" and x["od"] == "13.11.2026" for x in ekk), "BDDK ek satırları: yeni hafta kaydı")
    e = next(x for x in ekk if x["s"] == "bddk_kredi_tl")           # sıra 1: taban 1,13 → yeni 2,13
    sina(e["v"] == 2.1 and e["o"] == 1.1 and e["dg"] == 1.0 and e["oh"] == 1.13, f"BDDK ek satırı: önceki değer defterden (yuvarlanmamış) → {e}")
    sina([(h["id"], h["n"]) for h in p3["haftalar"]] == [("2026-W48", 5 + len(hv.EK_BDDK))], "hafta sayısı (T3)")

    # T4 — kaynak geriye gitti (h1'in son dönemi kayboldu), h2 okunamadı
    S4 = kopya(S3)
    S4["h1"] = S4["h1"][:-1]
    del S4["h2"]
    p4, r4 = kur(S4, yapay_ek("2026-11-20", taban=2.0), p3, "2026-11-27")
    sina(any(x.startswith("h1 ") for x in r4["geri"]) and p4["durum"]["h1"] == p3["durum"]["h1"], f"geriye giden kaynak: durum değişmemeli → {r4['geri']}")
    sina("h2" in r4["okunamayan"] and p4["durum"]["h2"] == p3["durum"]["h2"], "okunamayan seri: durum korunmalı")
    sina(p4["aciklanan"] == p3["aciklanan"], "geriye giden / okunamayan seri defterdeki kaydı değiştirdi")
    sina(any("GERİYE GİDEN" in s for s in hv.rapor_metni(r4)) and any("okunamayan" in s for s in hv.rapor_metni(r4)), "koşu çıktısında geriye giden / okunamayan satırı yok")

    # T5 — yeni hafta başladı (Pazartesi), yeni veri yok
    p5, r5 = kur(S3, yapay_ek("2026-11-20", taban=2.0), p3, "2026-11-30")
    sina([(h["id"], h["n"]) for h in p5["haftalar"]] == [("2026-W49", 0), ("2026-W48", 5 + len(hv.EK_BDDK))], f"hafta devri → {[(h['id'], h['n']) for h in p5['haftalar']]}")
    sina(p5["haftalar"][0]["aralik"] == "30 Kasım – 6 Aralık 2026" and p5["aciklanan"] == p3["aciklanan"], "hafta devri: aralık adı / defter")
    sina(p5["ozet_html"].startswith("<b>23–29 Kasım 2026</b> haftasında <b>13 seride</b>"), f"özet en son verisi olan haftayı anlatmalı → {p5['ozet_html'][:90]}")

    # T6 — Perşembe 03.12: aylık + çeyreklik + haftalık (öne çıkanlar), h3 iki dönem birden atlıyor, h4 aynı hafta içinde ikinci dönem
    S6 = kopya(S3)
    S6["tufe_yillik"].append(("2026-11-01", 30.08)); S6["tufe_aylik"].append(("2026-11-01", 1.11)); S6["tufe_cekirdek"].append(("2026-11-01", 28.955))
    S6["butce_dengesi"].append(("2026-11-01", -169.75)); S6["redk"].append(("2026-11-01", 107.34)); S6["gsyh_buyume"].append(("2026-09-01", 3.04))
    S6["rezerv_altin"] += [("2026-11-20", 91.6), ("2026-11-27", 86.3)]; S6["rezerv_doviz"] += [("2026-11-20", 50.4), ("2026-11-27", 50.3)]
    S6["yabanci_toplam"].append(("2026-11-27", -892.0)); S6["yabanci_hisse"].append(("2026-11-27", -331.0)); S6["yabanci_dibs"].append(("2026-11-27", -1185.0))
    S6["kredi_buyume"].append(("2026-11-27", 16.4))
    S6["h3"] += [("2026-11-27", 50.0), ("2026-12-04", 50.25)]
    S6["h4"].append(("2026-11-27", 46.0))
    p6, r6 = kur(S6, yapay_ek("2026-11-20", taban=2.0), p5, "2026-12-03")
    a6 = {x["s"]: x for x in p6["aciklanan"] if x["g"] == "2026-12-03"}
    sina(a6["tufe_yillik"]["d"] == "Kasım 2026" and a6["tufe_yillik"]["od"] == "Ekim 2026" and a6["tufe_yillik"]["dg"] == 0.31, f"aylık kayıt → {a6['tufe_yillik']}")
    sina(a6["gsyh_buyume"]["d"] == "2026 3. çeyrek" and a6["gsyh_buyume"]["od"] == "2026 2. çeyrek" and a6["gsyh_buyume"]["v"] == 3.0 and a6["gsyh_buyume"]["dg"] == 0.8, f"çeyreklik kayıt → {a6['gsyh_buyume']}")
    sina(a6["tufe_cekirdek"]["v"] == 28.96, f"yarım yukarı: 28,955 → {a6['tufe_cekirdek']['v']}")
    sina(a6["butce_dengesi"]["v"] == -169.8 and a6["butce_dengesi"]["o"] == -180.3 and a6["butce_dengesi"]["dg"] == 10.6, f"akım kaydı (yuvarlanmamış farktan) → {a6['butce_dengesi']}")
    sina(a6["redk"]["dg"] == -0.3, f"düzey → yüzde değişim → {a6['redk']}")
    sina(a6["rezerv_altin"]["t"] == "2026-11-27" and a6["rezerv_altin"]["o"] == 91.6 and a6["rezerv_altin"]["od"] == "20.11.2026" and a6["rezerv_altin"]["dg"] == -5.3,
         f"iki dönem birden: tek kayıt, önceki = bir önceki dönem → {a6['rezerv_altin']}")
    sina(a6["h3"]["t"] == "2026-12-04" and a6["h3"]["o"] == 50.0 and a6["h3"]["od"] == "27.11.2026" and sum(1 for x in p6["aciklanan"] if x["s"] == "h3" and x["g"] == "2026-12-03") == 1,
         f"iki dönem birden atlayan seri: tek kayıt, önceki = bir önceki dönem → {a6['h3']}")
    sina(a6["yabanci_toplam"]["dg"] == 61.0 and a6["yabanci_toplam"]["v"] == -892.0, "akım: -953,4 → -892")
    oz = p6["ozet_html"]
    sina(oz.startswith("<b>30 Kasım – 6 Aralık 2026</b> haftasında <b>14 seride</b> yeni dönem verisi siteye girdi. Öne çıkanlar: "), f"özet başı → {oz[:120]}")
    sina("TÜFE yıllık enflasyon, Kasım 2026: <b>%30,08</b> (önceki %29,77); TÜFE aylık enflasyon, Kasım 2026: <b>%1,11</b> (önceki %2,58); "
         "GSYH büyümesi (yıllık), 2026 3. çeyrek: <b>%3,0</b> (önceki %2,2); Bütçe dengesi, Kasım 2026: <b>-169,8 milyar TL</b> (önceki -180,3 milyar TL); "
         "Altın rezervi (haftalık), 27.11.2026: <b>86,3 milyar USD</b> (önceki 91,6 milyar USD)." in oz, f"özet cümlesi → {oz}")
    sina(oz.count("<b>") == 7 and "tufe_cekirdek" not in oz and "Çekirdek" not in oz, "özet: en çok beş rakam, öne çıkan olmayan seri girmemeli")
    p6b, _ = kur(dict(S6, h4=S6["h4"] + [("2026-12-04", 46.5)]), yapay_ek("2026-11-27", taban=-1.6), p6, "2026-12-04")
    sina(sum(1 for x in p6b["aciklanan"] if x["s"] == "h4" and x["g"] >= "2026-11-30") == 2 and "<b>22 seride</b>" in p6b["ozet_html"],
         f"aynı hafta iki dönem: iki kayıt, özet SERİ sayar → {p6b['ozet_html'][:110]}")
    sina(p6b["haftalar"][0]["n"] == 14 + 1 + len(hv.EK_BDDK), "hafta sayacı kayıt sayar")
    e = next(x for x in p6b["aciklanan"] if x["s"] == "bddk_kredi_toplam" and x["t"] == "2026-11-27")
    sina(e["v"] == -1.6 and e["o"] == 2.0 and e["dg"] == -3.6, f"BDDK ek satırı ikinci hafta → {e}")

    # özet: aynı konudan en çok iki rakam; ad kaçışlı; eksi yüzde
    S7 = kopya(S3)
    S7["rezerv_altin"] += [("2026-11-20", 91.6)]; S7["rezerv_doviz"] += [("2026-11-20", 50.4)]
    for k, v in (("yabanci_toplam", -100.0), ("yabanci_hisse", -40.0), ("yabanci_dibs", -60.0)):
        S7[k].append(("2026-11-20", v))
    S7["kredi_buyume"].append(("2026-11-20", -1.64))
    p7, _ = kur(S7, yapay_ek("2026-11-20", taban=2.0), p5, "2026-12-01")
    oz = p7["ozet_html"]
    sina("Yabancı net hisse alımı" in oz and "Yabancı net DİBS alımı" not in oz, "özet: aynı konudan üçüncü rakam girmemeli")
    sina("Kredi büyümesi &lt;13 hafta&gt; &amp; \"yıllık\", 20.11.2026: <b>-%1,6</b> (önceki %16,7)" in oz, f"özet: ad kaçışlı, eksi yüzde '-%1,6' → {oz}")
    sina(oz.count("<b>") == 2 + 5, "özet: beş rakam")

    # — günlük göstergeler —
    S8 = kopya(S6)
    S8["rezerv_brut"] = [("2026-11-18", 138.9), ("2026-11-19", 139.0), ("2026-11-20", 139.16), ("2026-11-23", 140.0), ("2026-11-27", 139.2),
                         ("2026-11-30", 141.0), ("2026-12-03", 143.14), ("2026-12-09", 150.0)]        # 09.12 ileri tarihli → sayılmaz
    S8["usdtry"] = [("2026-11-20", 50.5), ("2026-11-27", 50.7464), ("2026-11-28", 50.75), ("2026-12-04", 50.9604)]   # 28.11 Cumartesi → W48'e sayılır
    S8["politika"] = [("2026-11-20", 36.0), ("2026-12-01", 36.0), ("2026-12-02", 34.5)]                  # W48'de hiç nokta yok
    S8["dxy"] = [("2026-12-01", 101.2), ("2026-12-02", 101.4)]                                          # önceki kapanış yok
    del S8["net_fonlama"]
    p8, r8 = kur(S8, yapay_ek("2026-11-20", taban=2.0), p6, "2026-12-05")
    G = p8["gunluk"]
    sina(G["rezerv_brut"] == [{"h": "2026-W49", "t": "2026-12-03", "v": 143.1, "o": 139.2, "od": "2026-11-27", "dg": 3.9},
                              {"h": "2026-W48", "t": "2026-11-27", "v": 139.2, "o": 139.2, "od": "2026-11-20", "dg": 0.0}], f"günlük: brüt rezerv → {G['rezerv_brut']}")
    sina(G["usdtry"][0] == {"h": "2026-W49", "t": "2026-12-04", "v": 50.9604, "o": 50.75, "od": "2026-11-28", "dg": 0.4} and G["usdtry"][1]["t"] == "2026-11-28"
         and G["usdtry"][1]["o"] == 50.5, f"günlük: hafta sonuna düşen nokta o haftanın kapanışıdır → {G['usdtry']}")
    sina(G["politika"] == [{"h": "2026-W49", "t": "2026-12-02", "v": 34.5, "o": 36.0, "od": "2026-11-20", "dg": -1.5}], f"günlük: boş hafta atlanır, önceki kapanış en son nokta → {G['politika']}")
    sina(G["dxy"] == [{"h": "2026-W49", "t": "2026-12-02", "v": 101.4}], f"günlük: önceki kapanış yoksa değişim yazılmaz → {G['dxy']}")
    sina("net_fonlama" not in G and "net_fonlama" in r8["okunamayan"], "günlük: okunamayan seri")
    # yuvarlanmamış değerden değişim: 143,14 − 139,16 = 3,98 → +4,0
    S8b = kopya(S8); S8b["rezerv_brut"] = [("2026-11-27", 139.16), ("2026-12-03", 143.14)]
    p8b, _ = kur(S8b, yapay_ek("2026-11-20", taban=2.0), p6, "2026-12-05")
    sina(p8b["gunluk"]["rezerv_brut"][0] == {"h": "2026-W49", "t": "2026-12-03", "v": 143.1, "o": 139.2, "od": "2026-11-27", "dg": 4.0}, f"günlük: değişim yuvarlanmamış değerden → {p8b['gunluk']['rezerv_brut'][0]}")

    # — yıl sınırı —
    py, _ = kur(S6, yapay_ek("2026-11-20", taban=2.0), p6, "2027-01-01")
    sina(py["haftalar"][0]["id"] == "2026-W53" and py["haftalar"][0]["aralik"] == "28 Aralık 2026 – 3 Ocak 2027" and len(py["haftalar"]) == 6, "yıl sınırı: 2026-W53")
    py2, _ = kur(S6, yapay_ek("2026-11-20", taban=2.0), py, "2027-01-04")
    sina(py2["haftalar"][0]["id"] == "2027-W01" and py2["haftalar"][0]["aralik"] == "4–10 Ocak 2027" and len({h["id"] for h in py2["haftalar"]}) == 7, "yıl sınırı: 2027-W01")

    # — saklama süresi: 52 haftadan eski kayıt düşer, yenisi kalır —
    pu, ru = kur(S6, yapay_ek("2026-11-20", taban=2.0), p6, "2027-12-02")       # 52 hafta + birkaç gün sonra
    sina(pu["ilk_hafta"] == "2026-11-30" and len(pu["haftalar"]) == 53, f"saklama: ilk hafta {pu['ilk_hafta']}, {len(pu['haftalar'])} hafta")
    sina(ru["dusen"] == sum(1 for x in p6["aciklanan"] if x["g"] < "2026-11-30") > 0 and all(x["g"] >= "2026-11-30" for x in pu["aciklanan"]), "saklama: süresi dolan kayıtlar düşmeli")
    sina(pu["durum"] == p6["durum"], "saklama: durum (son dönemler) silinmemeli")

    # — tanımı kalkan seri: kaydı defterde kalır, hafta sayacına ve özete girmez —
    meta_az = [m for m in meta if m["id"] != "tufe_yillik"]
    pk, _ = hv.kur(meta_az, S6, yapay_ek("2026-11-20", taban=2.0), p6, gun("2026-12-03"), GRUP_AD, "x")
    sina(any(x["s"] == "tufe_yillik" for x in pk["aciklanan"]) and "tufe_yillik" in pk["durum"] and "tufe_yillik" not in pk["seriler"], "tanımı kalkan seri: kayıt ve durum korunmalı")
    sina(pk["haftalar"][0]["n"] == p6["haftalar"][0]["n"] - 1 and "TÜFE yıllık" not in pk["ozet_html"], "tanımı kalkan seri sayaca / özete girmemeli")

    # — yazmadan önceki denetim —
    hata_bekle(lambda: hv.kur(meta, S6, {}, {"aciklanan": []}, gun("2026-12-03"), GRUP_AD, "x"), "bozuk", "önceki dosyada 'durum' yok")
    az = {k: v for i, (k, v) in enumerate(S6.items()) if i < 20}
    hata_bekle(lambda: kur(az, {}, p6, "2026-12-03"), "yalnız", "çok az seri okunabildi")
    hata_bekle(lambda: kur(S6, yapay_ek("2026-11-20", taban=2.0), p6, "2026-12-02"), "ileri tarihli", "defterde bugünden ileri tarihli kayıt (saat geri gitmiş)")
    cift = json.loads(json.dumps(p6)); cift["aciklanan"].append(dict(cift["aciklanan"][0]))
    hata_bekle(lambda: kur(S6, yapay_ek("2026-11-20", taban=2.0), cift, "2026-12-03"), "iki kez", "aynı seri ve dönem iki kez")
    bozuk_sayi = json.loads(json.dumps(p6)); bozuk_sayi["aciklanan"][0]["v"] = "41,5"
    hata_bekle(lambda: kur(S6, yapay_ek("2026-11-20", taban=2.0), bozuk_sayi, "2026-12-03"), "sayı bozuk", "defterde metin olarak sayı")
    bozuk_tarih = json.loads(json.dumps(p6)); bozuk_tarih["aciklanan"][0]["g"] = "03.12.2026"
    hata_bekle(lambda: kur(S6, yapay_ek("2026-11-20", taban=2.0), bozuk_tarih, "2026-12-03"), "tarih bozuk", "defterde bozuk tarih")
    bozuk_durum = json.loads(json.dumps(p6)); bozuk_durum["durum"]["h0"] = {"t": "2026-11-20", "v": None}
    hata_bekle(lambda: kur(S6, yapay_ek("2026-11-20", taban=2.0), bozuk_durum, "2026-12-03"), "durum kaydı", "defterde bozuk durum kaydı")
    hata_bekle(lambda: kur(S6, yapay_ek("2026-11-20", taban=2.0), dict(p6, aciklanan=p6["aciklanan"] + ["x"]), "2026-12-03"), "sözlük değil", "defterde sözlük olmayan kayıt")
    tanim = {m["id"]: m for m in meta}
    eksik = json.loads(json.dumps(p6)); eksik["aciklanan"].pop()
    hata_bekle(lambda: hv.denetle(eksik, p6, gun("2026-12-03"), 60, 0, tanim), "kayıt silinmez", "denetim: defterden kayıt eksilmiş")
    geri = json.loads(json.dumps(p6)); geri["durum"]["h0"]["t"] = "2026-11-06"
    hata_bekle(lambda: hv.denetle(geri, p6, gun("2026-12-03"), 60, 0, tanim), "geriye gidiyor", "denetim: dönem geriye gitmiş")
    silik = json.loads(json.dumps(p6)); del silik["durum"]["h0"]
    hata_bekle(lambda: hv.denetle(silik, p6, gun("2026-12-03"), 60, 0, tanim), "geriye gidiyor", "denetim: durumdan seri silinmiş")
    etiketli = json.loads(json.dumps(p6)); etiketli["ozet_html"] = 'x <a href="y">z</a>'
    hata_bekle(lambda: hv.denetle(etiketli, p6, gun("2026-12-03"), 60, 0, tanim), "özet", "denetim: özette <b> dışında etiket")
    bos = json.loads(json.dumps(p6)); bos["ozet_html"] = ""
    hata_bekle(lambda: hv.denetle(bos, p6, gun("2026-12-03"), 60, 0, tanim), "özet", "denetim: boş özet")
    kaymis = json.loads(json.dumps(p6)); kaymis["haftalar"] = kaymis["haftalar"][1:]
    hata_bekle(lambda: hv.denetle(kaymis, p6, gun("2026-12-03"), 60, 0, tanim), "bu haftayla", "denetim: hafta listesi kaymış")
    nanli = json.loads(json.dumps(p8)); nanli["gunluk"]["usdtry"][0]["v"] = float("nan")
    hata_bekle(lambda: hv.denetle(nanli, p6, gun("2026-12-05"), 60, 0, tanim), "sayı bozuk", "denetim: günlük tabloda NaN")
    sina(hv.denetle(json.loads(json.dumps(p6)), p6, gun("2026-12-03"), 60, 0, tanim) is None, "denetim sağlam paketi reddetti")
    # JSON'a yazılabilir (NaN yok) ve yeniden okununca aynı
    sina(json.loads(json.dumps(p6, ensure_ascii=False, allow_nan=False)) == p6, "paket JSON'dan aynı dönmüyor")
    return meta, {"p3": p3, "p5": p5, "p6": p6, "p6b": p6b, "p8": p8, "p0": p0}


# ───────────────────────── B. gerçek veri ─────────────────────────

def bolum_b(siki):
    try:
        import site_export as se
    except Exception as e:                                    # pandas vb. yoksa bu bölüm çalışmaz → söylenir, geçti sayılmaz
        sina(False, f"B bölümü çalışmadı: site_export yüklenemedi ({type(e).__name__}: {e})")
        return None
    yol = se.DATA / "haftalik.json"
    onceki = json.loads(yol.read_text(encoding="utf-8"))
    meta, seriler, ek, okunamayan = se._haftalik_girdi(hv)
    sina(not okunamayan, "paketlerden okunamayan seri var: " + "; ".join(okunamayan))
    sina(len(ek) == len(hv.EK_BDDK), f"bddk.json'da BDDK ek satırlarından {len(hv.EK_BDDK) - len(ek)} tanesi bulunamadı "
         f"(satır adı değişmiş olabilir): {[k for k, *_ in hv.EK_BDDK if k not in ek]}")
    kat = {s["id"] for s in se._at_katalog()}
    sina(set(hv.DISARIDA) <= kat, f"DISARIDA'da katalogda olmayan kimlik: {set(hv.DISARIDA) - kat}")
    tum = {m["id"] for m in meta}
    sina(set(hv.MANSET) <= tum, f"MANSET'te tanımsız kimlik: {set(hv.MANSET) - tum}")
    sina(set(hv.STOK) <= tum, f"STOK'ta tanımsız kimlik: {set(hv.STOK) - tum}")
    sina(sum(1 for m in meta if m["id"] in hv.MANSET and m["frekans"] != "günlük") >= 20 and sum(1 for m in meta if m["id"] in hv.MANSET and m["frekans"] == "günlük") >= 10,
         "öne çıkan seri sayısı beklenenden az")

    # 1) Defter bugünkü paketlerle yeniden kurulunca: eski kayıt silinmez, değeri oynamaz
    bugun = max(gun(onceki["bugun"]), dt.date.today()) if not siki else gun(onceki["bugun"])
    paket, rapor = hv.kur(meta, seriler, ek, onceki, bugun, dict(se._AT_GRUP), onceki["updated"])
    sina(not rapor["geri"], "paketlerde defterden ESKİ dönem var (kaynak geriye gitmiş): " + "; ".join(rapor["geri"]))
    sina(not rapor["taban"], f"defterde hiç görülmemiş seri var (yeni seri eklendiyse bir koşu sonra geçer): {rapor['taban']}")
    eski = {(e["s"], e["t"]): e for e in onceki["aciklanan"]}
    yeni = {(e["s"], e["t"]): e for e in paket["aciklanan"]}
    sina(set(eski) <= set(yeni) or rapor["dusen"] > 0, f"defterden kayıt eksildi: {sorted(set(eski) - set(yeni))[:5]}")
    if siki:
        sina(not rapor["yeni"] and not rapor["revize"], f"--siki: paketler defterden yeni (önce site_export çalışmalı) → yeni {rapor['yeni'][:5]}, düzeltme {rapor['revize'][:5]}")
        fark = [k for k in paket if paket[k] != onceki.get(k)]
        sina(paket == onceki, f"--siki: defter bugünkü paketlerle yeniden kurulunca birebir aynı çıkmadı; farklı alanlar: {fark}")
    else:
        degisen = [k for k in eski if k in yeni and (eski[k]["v"], eski[k].get("o"), eski[k]["g"]) != (yeni[k]["v"], yeni[k].get("o"), yeni[k]["g"]) and k[0] not in rapor["revize"]]
        sina(not degisen, f"eski kayıtların değeri/giriş günü değişti: {degisen[:5]}")

    # 2) Defterin kendi içinde tutarlılığı ve paketlerle karşılaştırma
    S, D = onceki["seriler"], onceki["durum"]
    sina(len(S) == len(meta) and list(S) == [m["id"] for m in meta], "haftalik.json'daki seri listesi güncel katalogla aynı değil (site_export yeniden çalışmalı)")
    cift = set()
    for e in onceki["aciklanan"]:
        anahtar = (e["s"], e["t"])
        sina(anahtar not in cift, f"aynı seri ve dönem iki kez: {anahtar}")
        cift.add(anahtar)
        sina(onceki["ilk_hafta"] <= e["g"] <= onceki["bugun"], f"kayıt defter aralığının dışında: {e}")
        if e["s"] in S:
            s = S[e["s"]]
            sina(e["d"] == hv.donem_etiket(e["t"], s["frekans"]), f"dönem adı tutmuyor: {e}")
            sina(s["frekans"] != "günlük", f"günlük seri açıklanan veriler arasında: {e['s']}")
            if e.get("oh") is not None and e.get("o") is not None:
                sina(e["o"] == hv.yuvarla(e["oh"], s["ondalik"]), f"önceki değer yuvarlaması tutmuyor: {e}")
            if e["s"] in D and D[e["s"]]["t"] == e["t"]:
                sina(D[e["s"]]["v"] == e["v"], f"kayıt ile durum aynı dönemde farklı değer: {e} · {D[e['s']]}")
    for h in onceki["haftalar"]:
        n = sum(1 for e in onceki["aciklanan"] if h["bas"] <= e["g"] <= h["bit"] and e["s"] in S)
        sina(h["n"] == n and h["id"] == hv.hafta_kimlik(gun(h["bas"])) and h["aralik"] == hv.hafta_aralik(gun(h["bas"])) and gun(h["bas"]).weekday() == 0
             and gun(h["bit"]) == gun(h["bas"]) + dt.timedelta(days=6), f"hafta satırı tutarsız: {h} (sayılan {n})")
    sina([h["bas"] for h in onceki["haftalar"]] == sorted((h["bas"] for h in onceki["haftalar"]), reverse=True) and onceki["haftalar"][-1]["bas"] == onceki["ilk_hafta"],
         "hafta listesi sıralı değil ya da ilk haftayla bitmiyor")
    # son dönem: defter paketle aynı ya da paketin gerisinde (bekleyen yeni dönem); aynı dönemde değer aynı
    bekleyen = []
    for m in meta:
        if m["frekans"] == "günlük":
            continue
        kid = m["id"]
        t, ham = seriler[kid][-1] if kid in seriler else ek.get(kid, (None, None))
        if t is None or kid not in D:
            continue
        if t > D[kid]["t"]:
            bekleyen.append(kid)
        elif t == D[kid]["t"]:
            if hv.yuvarla(ham, m["ondalik"]) != D[kid]["v"]:
                (bekleyen.append(kid + "(düzeltme)") if not siki else sina(False, f"{kid}: defterdeki son değer {D[kid]['v']}, paketteki {hv.yuvarla(ham, m['ondalik'])}"))
    # günlük tablo: paketten bağımsız yeniden hesap (yalnız paket defterle aynı gündeyse birebir beklenir)
    if siki:
        ilk = gun(onceki["ilk_hafta"])
        for m in meta:
            if m["frekans"] != "günlük":
                continue
            noktalar = [(gun(t), v) for t, v in seriler[m["id"]] if gun(t) <= gun(onceki["bugun"])]
            for satir in onceki["gunluk"].get(m["id"], []):
                bas = next(gun(h["bas"]) for h in onceki["haftalar"] if h["id"] == satir["h"])
                icinde = [(t, v) for t, v in noktalar if bas <= t <= bas + dt.timedelta(days=6)]
                once = [(t, v) for t, v in noktalar if t < bas]
                sina(icinde and icinde[-1][0].isoformat() == satir["t"] and hv.yuvarla(icinde[-1][1], m["ondalik"]) == satir["v"], f"günlük {m['id']} {satir['h']}: hafta kapanışı tutmuyor → {satir}")
                if once and icinde:
                    sina(satir.get("od") == once[-1][0].isoformat() and satir.get("o") == hv.yuvarla(once[-1][1], m["ondalik"])
                         and satir.get("dg") == hv.degisim(m, icinde[-1][1], once[-1][1]), f"günlük {m['id']} {satir['h']}: önceki kapanış / değişim tutmuyor → {satir}")
                sina(bas >= ilk, f"günlük {m['id']}: defter aralığından eski hafta → {satir}")

    # 3) Grafik Atölyesi aynı seriyi aynı okuyor mu (aynı okuyucu: _at_seri)
    at = {s["id"]: s for s in json.loads((se.DATA / "atolye.json").read_text(encoding="utf-8"))["seriler"]}
    sina(len(at) >= 100, f"atolye.json'da yalnız {len(at)} seri var")
    fark = [k for k, c in seriler.items() if k in at and (at[k]["son"] != c[-1][0] or abs(at[k]["son_deger"] - c[-1][1]) > 1e-9 or at[k]["n"] != len(c))]
    if siki:
        sina(not fark, f"Grafik Atölyesi ile aynı serinin son noktası farklı: {fark[:8]}")
    sina(all(k in at for k in seriler), f"haftalık sayfadaki seri Atölye'de yok: {[k for k in seriler if k not in at][:8]}")

    # 4) Ana sayfa kartı bu paketten kurulur: home.json'a girmemiş olmalı (bülten her gün 'yeni veri' sayardı)
    home = json.loads((se.DATA / "home.json").read_text(encoding="utf-8"))
    sina(not any(c.get("link") == "haftalik.html" for c in home["cards"]), "home.json'da haftalik.html kartı var")
    sina("haftalik.html" in (BASE / "site" / "sitemap.xml").read_text(encoding="utf-8"), "sitemap.xml'de haftalik.html yok")
    return {"paket": onceki, "bekleyen": bekleyen, "rapor": rapor, "se": se}


# ───────────────────────── C. sayfa (Node) ─────────────────────────

JS = r"""
const fs = require("fs"), vm = require("vm");
const html = fs.readFileSync(process.argv[2], "utf8"), app = fs.readFileSync(process.argv[3], "utf8");
const senaryolar = JSON.parse(fs.readFileSync(process.argv[4], "utf8"));
const betik = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map(m => m[1]).find(b => b.includes("data/haftalik.json"));
const a = app.indexOf("function trNum("), trNum = app.slice(a, app.indexOf("\n}\n", a) + 3);
if (!betik || a < 0) { console.log("HATA: sayfa betiği ya da trNum bulunamadı"); process.exit(2); }
const coz = t => t.replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, "&");
const metin = h => coz(h.replace(/<small[^>]*>/g, " | ").replace(/<[^>]+>/g, "")).replace(/\s+/g, " ").trim();
function satirlar(h) {
  const govde = (h || "").split("<tbody>")[1] || "";
  return govde.split("<tr").slice(1).map(p => {
    const hucre = [...p.matchAll(/<td([^>]*)>([\s\S]*?)<\/td>/g)].map(m => ({ sinif: (m[1].match(/class="([^"]*)"/) || [0, ""])[1], metin: metin(m[2]), ham: m[2] }));
    return { grp: /^ class="grp"/.test(p), hucre };
  });
}
async function calistir(sn) {
  const ogeler = {};
  const oge = () => ({ innerHTML: "", textContent: "", style: {}, disabled: false, dataset: {}, onclick: null, onchange: null, _d: [],
    querySelectorAll() { this._d = [...this.innerHTML.matchAll(/<button type="button" data-k="(\d)"( class="active")?>([^<]*)<\/button>/g)].map(m => ({ dataset: { k: m[1] }, aktif: !!m[2], metin: m[3], onclick: null })); return this._d; } });
  const el = id => (ogeler[id] = ogeler[id] || oge());
  const document = { getElementById: el, createElement: () => oge(), body: { appendChild() {} } };
  const location = { hash: sn.hash || "", pathname: "/haftalik.html", search: "" };
  const history = { replaceState: (x, y, url) => { location.hash = url.startsWith("#") ? url : ""; } };
  const dinleyici = {}, window = { addEventListener: (ad, fn) => { dinleyici[ad] = fn; } };
  const kayit = { updated: null, ozet: null };
  const SABIT = new Date(sn.simdi).getTime();
  class SabitDate extends Date { constructor(...x) { if (x.length) super(...x); else super(SABIT); } static now() { return SABIT; } }
  const getJSON = async yol => {
    if (yol.includes("haftalik.json")) { if (sn.paket === null) throw new Error("sınama: paket yok"); return JSON.parse(JSON.stringify(sn.paket)); }
    if (yol.includes("takvim.json")) { if (sn.takvim === undefined || sn.takvim === null) throw new Error("sınama: takvim yok"); return sn.takvim; }
    throw new Error("beklenmeyen istek: " + yol);
  };
  const ctx = { document, location, history, window, getJSON, navigator: {}, console, setTimeout, Intl, Date: SabitDate,
    setUpdated: t => { kayit.updated = t; }, setOzet: h => { kayit.ozet = h; } };
  vm.createContext(ctx);
  vm.runInContext(trNum, ctx);
  vm.runInContext(betik, ctx);
  await new Promise(r => setTimeout(r, 40));
  const kare = () => {
    const H = window.ekordionHaftalik;
    return {
      hafta: H ? H.durum.hafta : null, tum: H ? H.durum.tum : null, bugun: H ? H.bugun : null, hash: location.hash,
      secenekler: [...el("haftaSec").innerHTML.matchAll(/<option value="([^"]+)"( selected)?>([^<]*)<\/option>/g)].map(m => [m[1], !!m[2], coz(m[3])]),
      onceki: el("bOnceki").disabled, sonraki: el("bSonraki").disabled,
      uyari: el("uyari").style.display === "none" ? null : el("uyari").textContent,
      gorunum: el("gorunum")._d.map(d => [d.metin, d.aktif]),
      h3a: el("h3Aciklanan").textContent, capa: el("capAciklanan").textContent, h3g: el("h3Gunluk").textContent, capg: el("capGunluk").textContent,
      aciklanan: satirlar(el("tAciklanan").innerHTML), gunluk: satirlar(el("tGunluk").innerHTML),
      baslikA: [...(el("tAciklanan").innerHTML.split("<tbody>")[0] || "").matchAll(/<th[^>]*>([^<]*)<\/th>/g)].map(m => m[1]),
      takvim: el("takvim").innerHTML, takvimGorunur: el("secTakvim").style.display === "", gecmis: el("gecmisNot").textContent,
      tablo: H ? H.tablo() : null, updated: kayit.updated, ozet: kayit.ozet,
    };
  };
  const kareler = [kare()];
  for (const ad of sn.adimlar || []) {
    if (ad.tikla) { const o = el(ad.tikla); if (!o.disabled && o.onclick) o.onclick(); }
    else if (ad.gorunum !== undefined) { const d = el("gorunum")._d.find(x => x.dataset.k === String(ad.gorunum)); if (d && d.onclick) d.onclick(); }
    else if (ad.sec) el("haftaSec").onchange({ target: { value: ad.sec } });
    else if (ad.hash !== undefined) { location.hash = ad.hash; if (dinleyici.hashchange) dinleyici.hashchange(); }
    kareler.push(kare());
  }
  return kareler;
}
(async () => {
  const out = {};
  for (const [ad, sn] of Object.entries(senaryolar)) {
    try { out[ad] = await calistir(sn); } catch (e) { out[ad] = { hata: String(e && e.stack || e) }; }
  }
  fs.writeFileSync(process.argv[5], JSON.stringify(out));
})();
"""

GUNK = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]


def b_deger(s, v):
    """Sayfadaki 'Açıklanan' / 'Önceki' hücresinin beklenen metni (Python tarafının biçimiyle)."""
    return "—" if v is None else hv.deger_metni(v, s["birim"], s["ondalik"])


def b_degisim(s, dg):
    if dg is None:
        return "—"
    if s["dt"] == "yuzde":
        return ("" if dg == 0 else "-" if dg < 0 else "+") + "%" + hv.tr_sayi(abs(dg), 1)
    return (hv.tr_sayi(0, s["ondalik"]) if dg == 0 else hv.tr_sayi(dg, s["ondalik"], True)) + " " + ("puan" if s["dt"] == "puan" else s["birim"])


def b_gun(iso):
    return f"{iso[8:10]}.{iso[5:7]}.{iso[0:4]}"


def b_aciklanan(paket, hafta_id, tum):
    """Seçili haftada sayfanın göstermesi gereken satırlar (grup başlıklarıyla), Python tarafından bağımsız kurulur."""
    S, sira = paket["seriler"], list(paket["seriler"])
    h = next(x for x in paket["haftalar"] if x["id"] == hafta_id)
    kayit = [e for e in paket["aciklanan"] if h["bas"] <= e["g"] <= h["bit"] and e["s"] in S and (tum or S[e["s"]]["m"])]
    kayit.sort(key=lambda e: (sira.index(e["s"]), [-ord(c) for c in e["t"]]))
    out, son = [], None
    grup = {g["kod"]: g["ad"] for g in paket["gruplar"]}
    for e in kayit:
        s = S[e["s"]]
        if s["grup"] != son:
            son = s["grup"]
            out.append(("GRUP", grup[son]))
        g = gun(e["g"])
        out.append((s["ad"] + ("" if s.get("ek") else "📈") + f" | {e['d']} · {s['kaynak']} · giriş {e['g'][8:10]}.{e['g'][5:7]}", e["d"],
                    b_deger(s, e["v"]) + ("↻" if e.get("r") else ""), b_deger(s, e.get("o")) + (f" | {e['od']}" if e.get("od") else ""),
                    b_degisim(s, e.get("dg")), s["kaynak"], f"{e['g'][8:10]}.{e['g'][5:7]} {GUNK[g.weekday()]}"))
    return out


def b_gunluk(paket, hafta_id, tum):
    S, out, son = paket["seriler"], [], None
    grup = {g["kod"]: g["ad"] for g in paket["gruplar"]}
    for kid, s in S.items():
        if s["frekans"] != "günlük" or not (tum or s["m"]):
            continue
        e = next((x for x in paket["gunluk"].get(kid, []) if x["h"] == hafta_id), None)
        if e is None:
            continue
        if s["grup"] != son:
            son = s["grup"]
            out.append(("GRUP", grup[son]))
        out.append((s["ad"] + ("" if s.get("ek") else "📈") + f" | {s['kaynak']}", b_deger(s, e["v"]) + f" | {b_gun(e['t'])}",
                    b_deger(s, e.get("o")) + (f" | {b_gun(e['od'])}" if e.get("od") else ""), b_degisim(s, e.get("dg")), s["kaynak"]))
    return out


def sayfa_satir(kare_tablo):
    return [("GRUP", r["hucre"][0]["metin"]) if r["grp"] else tuple(h["metin"] for h in r["hucre"]) for r in kare_tablo]


def karsilastir(ad, cikan, beklenen):
    sina(len(cikan) == len(beklenen), f"{ad}: {len(beklenen)} satır beklenirken {len(cikan)} satır çıktı")
    for c, b in zip(cikan, beklenen):
        if c != b:
            sina(False, f"{ad}: satır tutmuyor\n      beklenen: {b}\n      çıkan:    {c}")
            break
    else:
        sina(True, "")


def bolum_c(yapay, gercek):
    node = shutil.which("node")
    if not node:
        sina(False, "C bölümü çalışmadı: node bulunamadı (sayfa sınanmadı)")
        return
    p6b, p8, p0 = yapay["p6b"], yapay["p8"], yapay["p0"]
    takvim = {"olaylar": [
        {"tarih": "2026-11-27", "saat": "10:00", "kurum": "TÜİK", "baslik": "Geçen haftanın olayı", "onem": 2},
        {"tarih": "2026-12-01", "saat": "10:00", "kurum": "TÜİK", "baslik": "GSYH (büyüme)", "donem": "III. Çeyrek", "onem": 3},
        {"tarih": "2026-12-05", "saat": None, "kurum": "HMB", "baslik": "Bugünün <script>alert(1)</script> olayı", "onem": 1},
        {"tarih": "2026-12-05", "saat": "09:00", "kurum": "TCMB", "baslik": "Sabah olayı", "onem": 2},
        {"tarih": "2026-12-10", "saat": "14:00", "kurum": "TCMB", "baslik": "PPK faiz kararı", "onem": 3},
        {"tarih": "2026-12-14", "saat": "10:00", "kurum": "TÜİK", "baslik": "İki hafta sonraki olay", "onem": 2},
        None, {"saat": "10:00", "baslik": "Tarihsiz"}, {"tarih": 20261205, "baslik": "Sayı tarihli"},
    ]}
    sn = {
        # p8: bugün 05.12.2026 Cumartesi; W49 ve W48'de kayıt var
        "acilis": {"paket": p8, "takvim": takvim, "simdi": "2026-12-05T19:00:00Z",
                   "adimlar": [{"gorunum": 1}, {"tikla": "bOnceki"}, {"tikla": "bOnceki"}, {"tikla": "bSonraki"}, {"gorunum": 0}, {"sec": "2026-W48"}, {"hash": ""}, {"hash": "#h=2026-W48"}, {"hash": "#h=bozuk"}]},
        "adresle": {"paket": p8, "takvim": None, "simdi": "2026-12-05T19:00:00Z", "hash": "#h=2026-W48"},
        "bozuk_adres": {"paket": p8, "takvim": takvim, "simdi": "2026-12-05T19:00:00Z", "hash": "#h=2031-W99"},
        # Türkiye saatiyle Pazartesi 00:30 (UTC hâlâ Pazar): yeni hafta başladı, paket eski haftada
        "yeni_hafta": {"paket": p8, "takvim": takvim, "simdi": "2026-12-06T21:30:00Z", "adimlar": [{"tikla": "bOnceki"}]},
        "ilk_gun": {"paket": p0, "takvim": {"olaylar": []}, "simdi": "2026-11-23T09:00:00Z"},
        "duzeltme": {"paket": p6b, "takvim": takvim, "simdi": "2026-12-04T09:00:00Z", "adimlar": [{"gorunum": 1}, {"tikla": "bOnceki"}]},
        "paket_yok": {"paket": None, "takvim": takvim, "simdi": "2026-12-05T19:00:00Z"},
    }
    if gercek:
        gp = gercek["paket"]
        sn["gercek"] = {"paket": gp, "takvim": {"olaylar": []}, "simdi": gp["bugun"] + "T12:00:00Z",
                        "adimlar": [{"gorunum": 1}] + [{"tikla": "bOnceki"}] * (len(gp["haftalar"]) - 1)}
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        (td / "h.js").write_text(JS, encoding="utf-8")
        (td / "sn.json").write_text(json.dumps(sn, ensure_ascii=False), encoding="utf-8")
        r = subprocess.run([node, str(td / "h.js"), str(BASE / "site" / "haftalik.html"), str(BASE / "site" / "assets" / "app.js"), str(td / "sn.json"), str(td / "out.json")],
                           capture_output=True, text=True, timeout=120)
        if r.returncode != 0 or not (td / "out.json").exists():
            sina(False, "C bölümü çalışmadı: " + (r.stdout + r.stderr).strip()[:600])
            return
        out = json.loads((td / "out.json").read_text(encoding="utf-8"))
    for ad, v in out.items():
        if isinstance(v, dict) and "hata" in v:
            sina(False, f"sayfa senaryosu '{ad}' düştü: {v['hata'][:500]}")
            return

    # — açılış (bugün 05.12 Cmt; en yeni dolu hafta W49 = bu hafta) —
    k = out["acilis"]
    a = k[0]
    sina(a["hafta"] == "2026-W49" and a["hash"] == "" and a["bugun"] == "2026-12-05" and a["tum"] is False, f"açılış: hafta/adres → {a['hafta']} {a['hash']!r} {a['bugun']}")
    sina(a["secenekler"] == [["2026-W49", True, "30 Kasım – 6 Aralık 2026 · bu hafta"], ["2026-W48", False, "23–29 Kasım 2026 · geçen hafta"]], f"hafta seçenekleri → {a['secenekler']}")
    sina(a["onceki"] is False and a["sonraki"] is True and a["uyari"] is None, "açılış: düğmeler / uyarı")
    sina(a["gorunum"] == [["Öne çıkanlar", True], ["Tüm seriler", False]], f"görünüm düğmeleri → {a['gorunum']}")
    sina(a["updated"] == p8["updated"] and a["ozet"] == p8["ozet_html"], "güncelleme damgası / özet sayfaya yazılmadı")
    sina(a["gecmis"] == "Geçmiş haftalar 23.11.2026 haftasından başlar; en çok bir yıl geriye gidilir.", f"dipnot: defterin ilk haftası → {a['gecmis']}")
    sina(a["h3a"] == "30 Kasım – 6 Aralık 2026 Haftasında Açıklanan Veriler" and "(30 Kasım – 6 Aralık 2026)" in a["h3g"], f"başlıklar → {a['h3a']} · {a['h3g']}")
    sina(a["baslikA"] == ["Gösterge", "Dönem", "Açıklanan", "Önceki", "Değişim", "Kaynak", "Siteye giriş"], f"tablo başlıkları → {a['baslikA']}")
    n_tum = len({e["s"] for e in p8["aciklanan"] if "2026-11-30" <= e["g"] <= "2026-12-06"})
    n_one = len({e["s"] for e in p8["aciklanan"] if "2026-11-30" <= e["g"] <= "2026-12-06" and p8["seriler"][e["s"]]["m"]})
    sina(a["capa"] == f"Bu haftada {n_tum} seride yeni dönem verisi siteye girdi; öne çıkan {n_one} tanesi gösteriliyor (hepsi için “Tüm seriler”).", f"açıklama satırı → {a['capa']}")
    sina("Hafta bitmediyse" in a["capg"], "günlük tablo: 'hafta bitmediyse' notu bu haftada görünmeli")
    karsilastir("açılış · açıklanan (öne çıkanlar)", sayfa_satir(a["aciklanan"]), b_aciklanan(p8, "2026-W49", False))
    karsilastir("açılış · günlük (öne çıkanlar)", sayfa_satir(a["gunluk"]), b_gunluk(p8, "2026-W49", False))
    # yön renkleri: artış yeşil, azalış kırmızı, sıfır / hesaplanamayan renksiz
    renk = {r["hucre"][0]["metin"].split("📈")[0].split(" | ")[0]: r["hucre"][4]["sinif"] for r in a["aciklanan"] if not r["grp"]}
    sina("hv-art" in renk.get("TÜFE yıllık enflasyon", "") and "hv-az" in renk.get("TÜFE aylık enflasyon", ""), f"yön renkleri → {renk}")
    rg = {r["hucre"][0]["metin"].split("📈")[0].split(" | ")[0]: r["hucre"][3] for r in a["gunluk"] if not r["grp"]}
    bos = {"sinif": "", "metin": ""}
    sina("hv-az" in rg.get("Politika faizi", bos)["sinif"] and rg.get("Politika faizi", bos)["metin"] == "-1,50 puan" and "hv-art" in rg.get("USD/TRY", bos)["sinif"]
         and rg.get("USD/TRY", bos)["metin"] == "+%0,4", f"günlük yön / biçim → { {k: (v['metin'], v['sinif']) for k, v in rg.items()} }")
    # bağlantılar: gösterge adı kendi sayfasına, 📈 Atölye'ye (ek satırlarda Atölye bağlantısı yok); kaçış
    ham = " ".join(r["hucre"][0]["ham"] for r in k[1]["aciklanan"] if not r["grp"])
    sina('href="enflasyon.html"' in ham and 'href="atolye.html#s=tufe_yillik&p=5y"' in ham and 'href="atolye.html#s=h3&p=2y"' in ham, "gösterge bağlantıları")
    sina("atolye.html#s=bddk_" not in ham, "BDDK ek satırında Atölye bağlantısı olmamalı")
    sina("Kredi büyümesi &lt;13 hafta&gt; &amp; &quot;yıllık&quot;" in ham and "<13 hafta>" not in ham, "seri adı kaçışlanmamış")
    sina('title="Kredi büyümesi &lt;13 hafta&gt; &amp; &quot;yıllık&quot; (uzun ad) — kur etkisinden arındırılmış · Kredi Faizleri"' in ham, "ipucu metni (uzun ad + not + sayfa)")
    # adımlar: Tüm seriler → ‹ → ‹ (son haftada durur) → › → Öne çıkanlar → seçimle W48 → adres boş → adres W48 → bozuk adres
    sina(k[1]["tum"] is True and k[1]["gorunum"] == [["Öne çıkanlar", False], ["Tüm seriler", True]] and k[1]["capa"] == f"Bu haftada {n_tum} seride yeni dönem verisi siteye girdi.", "Tüm seriler görünümü")
    karsilastir("Tüm seriler · açıklanan", sayfa_satir(k[1]["aciklanan"]), b_aciklanan(p8, "2026-W49", True))
    karsilastir("Tüm seriler · günlük", sayfa_satir(k[1]["gunluk"]), b_gunluk(p8, "2026-W49", True))
    sina(k[2]["hafta"] == "2026-W48" and k[2]["hash"] == "#h=2026-W48" and k[2]["onceki"] is True and k[2]["sonraki"] is False and k[2]["uyari"] is None, f"‹ önceki hafta → {k[2]['hafta']} {k[2]['hash']}")
    sina("Hafta bitmediyse" not in k[2]["capg"], "geçmiş haftada 'hafta bitmediyse' notu çıkmamalı")
    karsilastir("W48 · açıklanan (tüm)", sayfa_satir(k[2]["aciklanan"]), b_aciklanan(p8, "2026-W48", True))
    karsilastir("W48 · günlük (tüm)", sayfa_satir(k[2]["gunluk"]), b_gunluk(p8, "2026-W48", True))
    sina(k[3]["hafta"] == "2026-W48", "en eski haftada ‹ bir şey yapmamalı")
    sina(k[4]["hafta"] == "2026-W49" and k[4]["hash"] == "" and k[4]["sonraki"] is True, f"› sonraki hafta: açılış haftasına dönünce adres yalın kalmalı → {k[4]['hash']!r}")
    sina(k[5]["tum"] is False and len(k[5]["aciklanan"]) == len(a["aciklanan"]), "Öne çıkanlar'a dönüş")
    sina(k[6]["hafta"] == "2026-W48" and k[6]["hash"] == "#h=2026-W48" and k[6]["secenekler"][1][1] is True, "hafta seçimi (açılır liste)")
    sina(k[7]["hafta"] == "2026-W49", "adres yalınlaşınca açılış haftasına dönmeli")
    sina(k[8]["hafta"] == "2026-W48", "adresle hafta değişimi (hashchange)")
    sina(k[9]["hafta"] == "2026-W49", "bozuk adres: açılış haftası")
    # dışa aktarılan tablo: görünen satırlar, ondalık virgül, binlik ayraç yok
    t = a["tablo"]
    sina(t[0] == ["Bölüm", "Grup", "Gösterge", "Dönem", "Değer", "Birim", "Önceki", "Önceki dönem", "Değişim", "Değişim birimi", "Kaynak", "Siteye giriş"], "dışa aktarma başlığı")
    sina(len(t) - 1 == sum(1 for r in a["aciklanan"] if not r["grp"]) + sum(1 for r in a["gunluk"] if not r["grp"]), "dışa aktarma: satır sayısı görünen satırlarla aynı değil")
    satir = {r[2]: r for r in t[1:]}
    for gerekli in ("TÜFE yıllık enflasyon", "Yabancı net alımı — toplam", "USD/TRY"):
        satir.setdefault(gerekli, [""] * 12)
    sina(satir["TÜFE yıllık enflasyon"] == ["Açıklanan veriler", "Enflasyon ve beklentiler", "TÜFE yıllık enflasyon", "Kasım 2026", "30,08", "%", "29,77", "Ekim 2026", "0,31", "puan", "TÜİK", "03.12.2026"],
         f"dışa aktarma satırı → {satir['TÜFE yıllık enflasyon']}")
    sina(satir["Yabancı net alımı — toplam"][4:10] == ["-892", "milyon USD", "-953", "13.11.2026", "61", "milyon USD"], f"dışa aktarma: akım → {satir['Yabancı net alımı — toplam']}")
    sina(satir["USD/TRY"] == ["Günlük göstergeler", "Piyasalar", "USD/TRY", "04.12.2026", "50,9604", "TL", "50,7500", "28.11.2026", "0,4", "%", "TradingView", ""], f"dışa aktarma: günlük → {satir['USD/TRY']}")
    sina(satir["Dolar endeksi (DXY)"][6:9] == ["", "", ""] if "Dolar endeksi (DXY)" in satir else True, "dışa aktarma: eksik önceki değer boş bırakılmalı")
    sina(all("." not in r[4] and "." not in r[6] for r in k[1]["tablo"][1:]), "dışa aktarma: sayılarda binlik ayraç var (Excel metin sanar)")
    # takvim
    tk = a["takvim"]
    sina(a["takvimGorunur"] and "Bu hafta · 30 Kasım – 6 Aralık" in tk and "Gelecek hafta · 7–13 Aralık" in tk, f"takvim başlıkları → {tk[:160]}")
    sina("Geçen haftanın olayı" not in tk and "İki hafta sonraki olay" not in tk and "Tarihsiz" not in tk and "Sayı tarihli" not in tk, "takvim: aralık dışı / bozuk kayıt görünüyor")
    sina("<b>GSYH (büyüme)</b>" in tk and "III. Çeyrek" in tk and "<b>PPK faiz kararı</b>" in tk and "<b>Sabah olayı</b>" not in tk, "takvim: önemli olay kalın, öbürleri düz")
    sina("&lt;script&gt;alert(1)&lt;/script&gt;" in tk and "<script>" not in tk, "takvim: başlık kaçışlanmamış")
    sina('<div class="gun gecti">Salı, 1 Aralık</div>' in tk and '<div class="gun">Cumartesi, 5 Aralık · bugün</div>' in tk and '<div class="gun">Perşembe, 10 Aralık</div>' in tk, "takvim: gün başlıkları (geçmiş soluk, bugün işaretli)")
    sina(tk.index("Sabah olayı") < tk.index("Bugünün"), "takvim: aynı gün içinde saat sırası (saatsiz olay sonda)")
    sina("— · HMB" in tk and "09:00 · TCMB" in tk, "takvim: saat · kurum")

    # — adresle açılış / bozuk adres / takvim gelmezse —
    b = out["adresle"][0]
    sina(b["hafta"] == "2026-W48" and b["hash"] == "#h=2026-W48" and b["uyari"] is None and b["takvimGorunur"] is False and len(b["aciklanan"]) > 2, "adresle açılış (takvim yok): sayfa yine çalışmalı, takvim bölümü gizli")
    sina(out["bozuk_adres"][0]["hafta"] == "2026-W49" and out["bozuk_adres"][0]["hash"] == "", "bozuk adresle açılış")

    # — Türkiye saatiyle yeni hafta (UTC hâlâ Pazar): paket eski haftada → not çıkar, etiketler kayar —
    y = out["yeni_hafta"]
    sina(y[0]["bugun"] == "2026-12-07" and y[0]["hafta"] == "2026-W49", f"yeni hafta: bugün Türkiye saatiyle hesaplanmalı → {y[0]['bugun']}")
    sina(y[0]["uyari"] == "Bu hafta henüz yeni dönem verisi girmedi; en son verisi olan hafta gösteriliyor (30 Kasım – 6 Aralık 2026).", f"yeni hafta notu → {y[0]['uyari']}")
    sina(y[0]["secenekler"][0][2] == "30 Kasım – 6 Aralık 2026 · geçen hafta" and y[0]["secenekler"][1][2] == "23–29 Kasım 2026", f"yeni hafta: etiketler → {y[0]['secenekler']}")
    sina("Hafta bitmediyse" not in y[0]["capg"] and y[1]["uyari"] is None, "yeni hafta: geçmiş hafta notları")
    sina("Bu hafta · 7–13 Aralık" in y[0]["takvim"] and "PPK faiz kararı" in y[0]["takvim"] and "Gelecek hafta · 14–20 Aralık" in y[0]["takvim"] and "İki hafta sonraki olay" in y[0]["takvim"], "yeni hafta: takvim bugüne göre kaymalı")

    # — ilk gün: defter boş —
    i = out["ilk_gun"][0]
    sina(i["hafta"] == "2026-W48" and i["uyari"] is None and i["capa"] == "" and len(i["aciklanan"]) == 1 and "Bu hafta henüz yeni dönem verisi girmedi" in i["aciklanan"][0]["hucre"][0]["metin"], f"boş defter → {i['aciklanan']}")
    sina(i["onceki"] is True and i["sonraki"] is True and i["takvimGorunur"] is False and i["ozet"] == p0["ozet_html"], "boş defter: düğmeler / takvim / özet")
    sina(len(i["gunluk"]) == 1 and "kaydı yok" in i["gunluk"][0]["hucre"][0]["metin"], "boş defter: günlük tablo bu hafta boş")

    # — düzeltme işareti, aynı hafta iki dönem —
    d = out["duzeltme"]
    karsilastir("iki dönemli hafta · açıklanan (tüm)", sayfa_satir(d[1]["aciklanan"]), b_aciklanan(p6b, "2026-W49", True))
    sina(d[1]["capa"] == "Bu haftada 22 seride yeni dönem verisi siteye girdi.", f"iki dönemli hafta: açıklama SERİ sayar (kayıt 23) → {d[1]['capa']}")
    h4 = [r["hucre"][1]["metin"] for r in d[1]["aciklanan"] if not r["grp"] and r["hucre"][0]["metin"].startswith("Haftalık faiz 4📈")]
    sina(h4 == ["04.12.2026", "27.11.2026"], f"aynı seride iki dönem: yenisi üstte → {h4}")
    w48 = [r for r in d[2]["aciklanan"] if not r["grp"] and r["hucre"][0]["metin"].startswith("Haftalık faiz 0📈")]
    sina(len(w48) == 1 and w48[0]["hucre"][2]["metin"] == "%41,52↻" and "düzeltildi" in w48[0]["hucre"][2]["ham"], f"düzeltme işareti → {[h['metin'] for h in w48[0]['hucre']] if w48 else w48}")
    eks = [r["hucre"][2]["metin"] for r in d[1]["aciklanan"] if not r["grp"] and r["hucre"][0]["metin"].startswith("Toplam krediler")]
    sina(eks == ["-%1,6"], f"eksi yüzde biçimi → {eks}")

    # — paket gelmezse —
    sina(out["paket_yok"][0]["ozet"] == "Veri yüklenemedi: sınama: paket yok" and out["paket_yok"][0]["hafta"] is None, f"paket yoksa → {out['paket_yok'][0]['ozet']}")

    # — gerçek paket: her haftanın bütün satırları Python biçimiyle birebir —
    if gercek:
        gp, g = gercek["paket"], out["gercek"]
        dolu = next((h for h in gp["haftalar"] if h["n"]), gp["haftalar"][0])
        sina(g[0]["hafta"] == dolu["id"], f"gerçek paket: açılış haftası {g[0]['hafta']} (beklenen {dolu['id']})")
        karsilastir("gerçek · açılış (öne çıkanlar)", sayfa_satir(g[0]["aciklanan"]), b_aciklanan(gp, dolu["id"], False))
        gorulen, satir_say = set(), 0
        for kare in g[1:]:
            if kare["hafta"] in gorulen:
                continue
            gorulen.add(kare["hafta"])
            karsilastir(f"gerçek · {kare['hafta']} açıklanan", sayfa_satir(kare["aciklanan"]) if any(not r["grp"] for r in kare["aciklanan"]) and len(kare["aciklanan"]) > 1 else [], b_aciklanan(gp, kare["hafta"], True))
            gb = b_gunluk(gp, kare["hafta"], True)
            karsilastir(f"gerçek · {kare['hafta']} günlük", sayfa_satir(kare["gunluk"]) if gb else [], gb)
            satir_say += len(b_aciklanan(gp, kare["hafta"], True)) + len(gb)
            sina(not any("undefined" in h["metin"] or "NaN" in h["metin"] or "null" in h["metin"] for r in kare["aciklanan"] + kare["gunluk"] for h in r["hucre"]), f"gerçek · {kare['hafta']}: tabloda boş değer izi")
        sina(len(gorulen) == len(gp["haftalar"]) or g[0]["hafta"] != gp["haftalar"][0]["id"], f"gerçek paket: {len(gp['haftalar'])} haftadan {len(gorulen)} tanesi gezildi")
        gercek["sayfa_satir"] = satir_say



# ───────────────────────── D. Pazar e-postası (Haftaya Bakış) ─────────────────────────

def _modul(ad, yol):
    spec = importlib.util.spec_from_file_location(ad, yol)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def tablo_satir(T, paket):
    """hafta_tablosu çıktısı → b_aciklanan'ın (sayfanın beklenen satırları) biçimi. Parçalardan (sayı + birim) yeniden kurulur."""
    S, out = paket["seriler"], []
    for g in T["gruplar"]:
        out.append(("GRUP", g["ad"]))
        for r in g["satirlar"]:
            s, b = S[r["s"]], (" " + r["birim"] if r["birim"] else "")
            gg = gun(r["giris"])
            out.append((r["ad"] + ("" if s.get("ek") else "📈") + f" | {r['donem']} · {r['kaynak']} · giriş {r['giris'][8:10]}.{r['giris'][5:7]}", r["donem"],
                        r["sayi"] + b + ("↻" if r["duzeltme"] else ""),
                        ("—" if r["onceki"] == "—" else r["onceki"] + b) + (f" | {r['onceki_donem']}" if r["onceki_donem"] else ""),
                        r["degisim"] + (" " + r["degisim_birim"] if r["degisim_birim"] else ""), r["kaynak"], f"{r['giris'][8:10]}.{r['giris'][5:7]} {GUNK[gg.weekday()]}"))
    return out


def bolum_d(yapay, gercek):
    """Pazar e-postasındaki 'Bu Hafta Açıklanan Veriler' tablosu. Satırlar sayfanın o haftadaki görünümüyle birebir aynıdır
    (b_aciklanan; C bölümü aynı beklentiyi sayfanın kendisiyle karşılaştırır → e-posta = sayfa). Bozuk tablo e-postayı düşürmez."""
    import contextlib
    import io
    p8, p6b, p0 = yapay["p8"], yapay["p6b"], yapay["p0"]
    kopya = lambda x: json.loads(json.dumps(x))
    # pc: p8'in kopyası + yapay "öne çıkanlar"ın içermediği üç durum — değişmeyen değer (değişim 0), öncekisi olmayan ilk
    # gözlem ve sonradan düzeltilmiş değer (↻)
    pc = kopya(p8)
    one = [e for e in pc["aciklanan"] if pc["seriler"][e["s"]].get("m")]
    sina(len(one) >= 3, f"pc kurulamadı: en az 3 öne çıkan kayıt gerekli → {len(one)}")
    if len(one) >= 3:
        one[0].update(o=one[0]["v"], dg=0.0)
        one[1].update(o=None, od=None, dg=None)
        one[2].update(r=1)

    # — 1) tablo = sayfa (yapay ve gerçek paketlerde, her hafta, iki görünüm) —
    for ad, paket in [("yapay p8", p8), ("yapay p6b (düzeltmeli)", p6b), ("yapay pc (değişmeyen / öncekisiz)", pc)] + ([("gerçek", gercek["paket"])] if gercek else []):
        for h in paket["haftalar"]:
            for tum in (False, True):
                T, bek = hv.hafta_tablosu(paket, h["id"], tum=tum, en_cok=10 ** 6), b_aciklanan(paket, h["id"], tum)
                if T is None:
                    sina(not bek, f"e-posta tablosu · {ad} {h['id']} tum={tum}: tablo yok ama sayfada {len(bek)} satır var")
                    continue
                karsilastir(f"e-posta tablosu · {ad} {h['id']} tum={tum}", tablo_satir(T, paket), bek)
                tumu = [e for e in paket["aciklanan"] if h["bas"] <= e["g"] <= h["bit"] and e["s"] in paket["seriler"]]
                gosterilen = {e["s"] for e in tumu if tum or paket["seriler"][e["s"]].get("m")}
                sina(T["hafta"] == h["id"] and T["aralik"] == h["aralik"] and T["bas"] == h["bas"] and T["bit"] == h["bit"] and T["tum"] is tum
                     and T["toplam"] == len({e["s"] for e in tumu}) and T["gosterilen"] == len(gosterilen) and T["kirpilan"] == 0,
                     f"e-posta tablosu · {ad} {h['id']} tum={tum}: başlık bilgileri → {T['hafta']} toplam {T['toplam']} gösterilen {T['gosterilen']}")
                sina(json.loads(json.dumps(T, ensure_ascii=False, allow_nan=False)) == T, f"e-posta tablosu · {ad} {h['id']}: JSON'dan aynı dönmüyor")
    sina(hv.hafta_tablosu(p8, "2031-W01") is None and hv.hafta_tablosu(p0, p0["haftalar"][0]["id"]) is None, "olmayan hafta / kayıtsız hafta → tablo yok (None)")
    # hafta sınırları: Pazartesi (bas) ve Pazar (bit) günü giren kayıt haftanın içinde; bir gün öncesi / sonrası dışında
    ps = kopya(p8)
    hs = next(h for h in ps["haftalar"] if h["id"] == "2026-W49")
    onc = [e for e in ps["aciklanan"] if hs["bas"] <= e["g"] <= hs["bit"] and ps["seriler"][e["s"]].get("m")]
    sina(len(onc) >= 4, f"sınır sınaması için en az 4 öne çıkan kayıt gerekli → {len(onc)}")
    if len(onc) >= 4:
        onc[0]["g"], onc[1]["g"] = hs["bas"], hs["bit"]
        onc[2]["g"], onc[3]["g"] = (gun(hs["bas"]) - dt.timedelta(days=1)).isoformat(), (gun(hs["bit"]) + dt.timedelta(days=1)).isoformat()
        Ts = hv.hafta_tablosu(ps, "2026-W49")
        icinde = {(r["s"], r["donem"], r["giris"]) for g in Ts["gruplar"] for r in g["satirlar"]}
        sina(all((e["s"], e["d"], e["g"]) in icinde for e in onc[:2]), "hafta sınırı: Pazartesi ve Pazar günü giren kayıt tabloda olmalı")
        sina(not any((e["s"], e["d"], e["g"]) in icinde for e in onc[2:4]) and len(icinde) == len(onc) - 2, "hafta sınırı: bir gün önce / sonra giren kayıt tabloda olmamalı")
        karsilastir("e-posta tablosu · sınır günleri", tablo_satir(Ts, ps), b_aciklanan(ps, "2026-W49", False))
    T8 = hv.hafta_tablosu(p8, "2026-W49")
    kirp = hv.hafta_tablosu(p8, "2026-W49", tum=True, en_cok=3)
    tam = hv.hafta_tablosu(p8, "2026-W49", tum=True)
    n_tam = sum(len(g["satirlar"]) for g in tam["gruplar"])
    sina(sum(len(g["satirlar"]) for g in kirp["gruplar"]) == 3 and kirp["kirpilan"] == n_tam - 3 and tam["kirpilan"] == 0, f"satır sınırı: 3 satır + kırpılan {kirp['kirpilan']} (tamamı {n_tam})")
    yonler = {r["degisim"]: r["yon"] for g in tam["gruplar"] for r in g["satirlar"]}
    sina(all((y == 1) == d.startswith("+") and (y == -1) == d.startswith("-") for d, y in yonler.items()), f"yön işareti değişimin işaretiyle aynı → {yonler}")
    s_oran, s_yuzde, s_birim = ({"dt": "puan", "birim": "%", "ondalik": 2}, {"dt": "yuzde", "birim": "endeks", "ondalik": 2}, {"dt": "birim", "birim": "milyar USD", "ondalik": 1})
    sina([hv.degisim_metni(s_oran, 0.31), hv.degisim_metni(s_oran, -1.47), hv.degisim_metni(s_oran, 0.0), hv.degisim_metni(s_oran, None)] == ["+0,31 puan", "-1,47 puan", "0,00 puan", "—"], "değişim metni: puan")
    sina([hv.degisim_metni(s_yuzde, -0.3), hv.degisim_metni(s_yuzde, 0.4), hv.degisim_metni(s_yuzde, 0.0)] == ["-%0,3", "+%0,4", "%0,0"], "değişim metni: yüzde")
    sina([hv.degisim_metni(s_birim, -5.3), hv.degisim_metni(s_birim, 10.8)] == ["-5,3 milyar USD", "+10,8 milyar USD"], "değişim metni: kendi birimi")
    sina(hv.deger_parca(30.08, "%", 2) == ("%30,08", "") and hv.deger_parca(-1.6, "%", 1) == ("-%1,6", "") and hv.deger_parca(86.3, "milyar USD", 1) == ("86,3", "milyar USD"), "değer parçaları")
    sina(all(hv.deger_metni(v, b, d) == (lambda x: x[0] + (" " + x[1] if b != "%" else ""))(hv.deger_parca(v, b, d)) for v, b, d in [(30.08, "%", 2), (-892, "milyon USD", 0), (107.34, "endeks", 2)]), "değer metni = parçaların birleşimi")

    # — 2) e-postanın çizimi —
    try:
        sys.path.insert(0, str(BASE / "haberler"))
        bg = _modul("bulten_gonder_sinama", BASE / "haberler" / "bulten_gonder.py")
        ho = _modul("hafta_ozeti_sinama", BASE / "haberler" / "hafta_ozeti.py")
    except Exception as e:
        sina(False, f"D bölümü: bülten modülleri yüklenemedi ({type(e).__name__}: {e})")
        return
    kart = [{"ikon": "📊", "baslik": "TÜFE Enflasyon", "ozet": "Kasım: aylık %1,11, yıllık %30,08", "link": "enflasyon.html"}]
    H0 = {"hafta": "2026-W49", "aralik": "30 Kasım – 6 Aralık 2026", "sonraki_aralik": "7–13 Aralık 2026", "baslik": "Başlık", "hafta_ozeti": ["Madde bir"],
          "piyasa": None, "piyasa_yorumu": "", "veriler": [], "gelecek_hafta": ["Perşembe: PPK"], "takvim": [], "one_cikan": [], "yabanci": []}
    html0, metin0 = bg.html_hafta(H0), bg.metin_hafta(H0)
    sina("haftalik.html" not in html0 and "Bu Hafta Açıklanan Veriler" not in html0, "tablosuz ve kartsız e-postada veri bölümü olmamalı")
    Ht = dict(H0, veri_tablosu=kopya(T8))
    html1, metin1 = bg.html_hafta(Ht), bg.metin_hafta(Ht)
    satirlar = [r for g in T8["gruplar"] for r in g["satirlar"]]
    sina(html1.count("Bu Hafta Açıklanan Veriler") == 1 and "Sayfa Sayfa Özetler" not in html1, "tablolu e-posta: başlık bir kez, yazılı özet başlığı yok (kart yokken)")
    RENK = {1: "#2E7D5B", -1: "#C0392B", 0: "#8A93A6"}
    SATIR_BASI = '<tr><td style="padding:6px 0;border-bottom:1px solid #EEF1F6;color:#1A2233;vertical-align:top;'

    def html_satirlari(ad, govde, T):
        """Her satır KENDİ hücrelerinde: ad, dönem, değer (+birim, düzeltme işareti), önceki, değişim (+birim) ve yön rengi."""
        beklenen = [r for g in T["gruplar"] for r in g["satirlar"]]
        parca = [c.split("</tr>")[0] for c in govde.split(SATIR_BASI)[1:]]
        sina(len(parca) == len(beklenen), f"{ad}: {len(beklenen)} satır çizilmeli → {len(parca)}")
        for r, c in zip(beklenen, parca):
            hucre = c.split("</td>")
            tamam = (len(hucre) == 4 and bg.esc(r["ad"]) in hucre[0] and hucre[0].endswith(f'>{bg.esc(r["donem"])}</div>')
                     and f"<b>{bg.esc(r['sayi'])}</b>" in hucre[1] and hucre[1].endswith(f">önceki {bg.esc(r['onceki'])}</div>")
                     and (f'>{bg.esc(r["birim"])}</div><div' in hucre[1]) == bool(r["birim"]) and ("↻" in hucre[1]) == bool(r["duzeltme"])
                     and f'color:{RENK[r["yon"]]};">{bg.esc(r["degisim"])}' in hucre[2]
                     and (hucre[2].endswith(f'>{bg.esc(r["degisim_birim"])}</div>') if r["degisim_birim"] else hucre[2].endswith(bg.esc(r["degisim"]))))
            if not tamam:
                sina(False, f"{ad}: satır tutmuyor → {r['ad']} ({r['donem']}): {c[:300]}")
                break
        else:
            sina(True, "")

    def metin_satiri(r):
        return (f"    • {r['ad']} ({r['donem']}): {r['sayi']}" + (" " + r["birim"] if r["birim"] else "")
                + f" · önceki {r['onceki']} · değişim {r['degisim']}" + (" " + r["degisim_birim"] if r["degisim_birim"] else ""))

    def metin_satirlari(ad, metin, T):
        """Düz metindeki tablo bloğu: grup başlıkları ve satırlar, sırasıyla ve eksiksiz."""
        s = metin.split("\n")
        try:
            i = s.index("BU HAFTA AÇIKLANAN VERİLER (açıklanan · önceki · değişim)")
            j = next(k for k in range(i, len(s)) if s[k].startswith("  Tüm seriler ve önceki haftalar: "))
        except (ValueError, StopIteration):
            sina(False, f"{ad}: düz metinde tablo bloğu yok")
            return
        beklenen = []
        for g in T["gruplar"]:
            beklenen.append("  " + bg.tr_buyuk(g["ad"]))
            beklenen += [metin_satiri(r) for r in g["satirlar"]]
        sina(s[i + 1:j] == beklenen and s[j] == f"  Tüm seriler ve önceki haftalar: https://ekordion.com.tr/haftalik.html#h={T['hafta']}",
             f"{ad}: düz metindeki tablo bloğu beklenenle aynı değil")

    html_satirlari("tablolu e-posta (p8, öne çıkanlar)", html1, T8)
    metin_satirlari("tablolu e-posta (p8, öne çıkanlar)", metin1, T8)
    for ad, paket in (("p6b düzeltmeli", p6b), ("pc değişmeyen / öncekisiz", pc), ("p8 tüm seriler", p8)):
        for hh in paket["haftalar"]:
            Tx = hv.hafta_tablosu(paket, hh["id"], tum=ad.endswith("tüm seriler"))
            if Tx is None:
                continue
            Hx = dict(H0, hafta=hh["id"], veri_tablosu=kopya(Tx))
            html_satirlari(f"tablolu e-posta ({ad}, {hh['id']})", bg.html_hafta(Hx), Tx)
            metin_satirlari(f"tablolu e-posta ({ad}, {hh['id']})", bg.metin_hafta(Hx), Tx)
    cesit = [r for paket in (p8, p6b, pc) for hh in paket["haftalar"] for Tx in [hv.hafta_tablosu(paket, hh["id"])] if Tx for g in Tx["gruplar"] for r in g["satirlar"]]
    sina({r["yon"] for r in cesit} == {1, -1, 0} and any(r["duzeltme"] for r in cesit) and any(r["onceki"] == "—" and r["degisim"] == "—" for r in cesit)
         and any(r["yon"] == 0 and r["degisim"] != "—" and r["onceki"] == r["sayi"] for r in cesit)
         and any(r["birim"] for r in cesit) and any(not r["birim"] for r in cesit) and any(r["degisim_birim"] == "puan" for r in cesit),
         "yapay tablolar (öne çıkanlar) her durumu içermeli: artış / azalış / değişmedi, düzeltme, öncekisi olmayan, birimli / birimsiz, puan")
    sina(html1.count("<tr><td style=\"padding:6px 0;border-bottom:1px solid #EEF1F6;color:#1A2233;vertical-align:top;") == len(satirlar), f"tablolu e-posta: {len(satirlar)} satır çizilmeli")
    sina(all(bg.esc(bg.tr_buyuk(g["ad"])) in html1 for g in T8["gruplar"]), "grup başlıkları Türkçe büyük harfle")
    tablo_html = bg.veri_tablosu_html(T8)
    sina(">GÖSTERGE</th>" in tablo_html and ">AÇIKLANAN</th>" in tablo_html and ">DEĞİŞİM</th>" in tablo_html and "text-transform" not in tablo_html,
         "sütun başlıkları metinde Türkçe büyük harfle (CSS büyük harfi e-posta programında 'DEĞIŞIM' yazabilir)")
    sina('href="https://ekordion.com.tr/haftalik.html#h=2026-W49"' in html1 and "Haftanın Veri Özeti →" in html1, "tabloda sayfanın o haftasına bağlantı")
    sina(("#2E7D5B" in html1) == any(r["yon"] > 0 for r in satirlar) and ("#C0392B" in html1) == any(r["yon"] < 0 for r in satirlar), "artış yeşil, azalış kırmızı")
    import re as _re
    iz = _re.findall(r"\b(?:None|undefined|nan|NaN|null)\b|[{}]", html1 + metin1)
    sina(not iz, f"tablolu e-postada boş değer / biçim izi → {iz[:5]}")
    sina(html1.replace(bg.guvenli_tablo(Ht, bg.veri_tablosu_html), "").replace('<div style="font-size:16px;font-weight:700;color:#1A2233;margin:18px 0 2px;">Bu Hafta Açıklanan Veriler</div>', "") == html0,
         "tablo çıkarılınca e-posta tablosuz hâliyle birebir aynı (başka hiçbir yer değişmedi)")
    sina(all(f"• {r['ad']} ({r['donem']}): {r['sayi']}" in metin1 for r in satirlar) and "haftalik.html#h=2026-W49" in metin1 and metin1.replace("\n".join(["", "", "BU HAFTA AÇIKLANAN VERİLER (açıklanan · önceki · değişim)"] + bg.veri_tablosu_metin(T8)), "") == metin0,
         "düz metin: tablo satırları ve bağlantı var; gerisi değişmedi")
    Hk = dict(H0, veriler=kart)
    hk, hkt = bg.html_hafta(Hk), bg.html_hafta(dict(Hk, veri_tablosu=kopya(T8)))
    sina(hk.count("Bu Hafta Açıklanan Veriler") == 1 and "Sayfa Sayfa Özetler" not in hk, "kart var, tablo yok: eski görünüm (tek başlık)")
    sina(hkt.count("Bu Hafta Açıklanan Veriler") == 1 and hkt.count("Sayfa Sayfa Özetler") == 1 and hkt.index("Haftanın Veri Özeti →") < hkt.index("Sayfa Sayfa Özetler") < hkt.index("TÜFE Enflasyon</a>"),
         "kart + tablo: önce tablo, sonra 'Sayfa Sayfa Özetler'")
    mk = bg.metin_hafta(dict(Hk, veri_tablosu=kopya(T8)))
    sina("SAYFA SAYFA ÖZETLER (Ekordion)" in mk and "BU HAFTA AÇIKLANAN VERİLER (Ekordion)" not in mk and "BU HAFTA AÇIKLANAN VERİLER (Ekordion)" in bg.metin_hafta(Hk), "düz metin: başlıklar kart/tablo durumuna göre")
    sina(bg.tr_buyuk("Krediler") == "KREDİLER" and bg.tr_buyuk("Dış ışık") == "DIŞ IŞIK", "Türkçe büyük harf")

    # — 3) bozuk tablo e-postayı düşürmez: tablo hiç çizilmez (yarım tablo yok) —
    def boz(fn):
        t = kopya(T8); fn(t); return t
    bozuklar = {
        "None": None, "metin": "x", "liste": [1, 2], "boş sözlük": {}, "grupsuz": boz(lambda t: t.update(gruplar=[])),
        "hafta bozuk": boz(lambda t: t.update(hafta="2026-49")), "hafta yok": boz(lambda t: t.pop("hafta")),
        "satır alanı eksik": boz(lambda t: t["gruplar"][0]["satirlar"][0].pop("sayi")),
        "değer sayı (metin değil)": boz(lambda t: t["gruplar"][0]["satirlar"][0].update(sayi=30.08)),
        "boş değer": boz(lambda t: t["gruplar"][-1]["satirlar"][-1].update(degisim="  ")),
        "yön bozuk": boz(lambda t: t["gruplar"][0]["satirlar"][0].update(yon=2)),
        "grup adı yok": boz(lambda t: t["gruplar"][0].update(ad=None)), "satır sözlük değil": boz(lambda t: t["gruplar"][0]["satirlar"].append("x")),
        "boş grup": boz(lambda t: t["gruplar"].append({"ad": "Boş", "satirlar": []})),
        "çok satır": boz(lambda t: t["gruplar"][0].update(satirlar=t["gruplar"][0]["satirlar"] * 80)),
        "birim sayı": boz(lambda t: t["gruplar"][0]["satirlar"][0].update(birim=5)),
    }
    for ad, bt in bozuklar.items():
        try:
            hb, mb = bg.html_hafta(dict(H0, veri_tablosu=bt)), bg.metin_hafta(dict(H0, veri_tablosu=bt))
            sina(hb == html0 and mb == metin0, f"bozuk tablo ({ad}): e-posta tablosuz hâliyle aynı olmalıydı")
        except Exception as e:
            sina(False, f"bozuk tablo ({ad}): e-posta DÜŞTÜ → {type(e).__name__}: {e}")
    # çizim sırasında beklenmeyen hata da e-postayı düşürmez
    for hata in (KeyError("x"), RuntimeError("x"), ZeroDivisionError(), TypeError("x")):
        def patla(T, _h=hata):
            raise _h
        for alan, kur, beklenen in (("veri_tablosu_html", bg.html_hafta, html0), ("veri_tablosu_metin", bg.metin_hafta, metin0)):
            asil = getattr(bg, alan)
            try:
                setattr(bg, alan, patla)
                with contextlib.redirect_stdout(io.StringIO()) as cikti:
                    cx = kur(Ht)
                sina(cx == beklenen and "çizilemedi" in cikti.getvalue(), f"çizim hatası ({type(hata).__name__}, {alan}): e-posta tablosuz gider, günlüğe not düşer")
            except Exception as e:
                sina(False, f"çizim hatası ({type(hata).__name__}, {alan}): e-posta DÜŞTÜ → {type(e).__name__}")
            finally:
                setattr(bg, alan, asil)
    # zararlı metin kaçışlanır; tanımsız sayfa adına bağlantı verilmez
    zt = boz(lambda t: t["gruplar"][0]["satirlar"][0].update(ad='<script>alert(1)</script>', sayfa="https://kotu.example/x.html", donem='"><img src=x>'))
    hz = bg.html_hafta(dict(H0, veri_tablosu=zt))
    sina("<script>alert(1)" not in hz and "&lt;script&gt;alert(1)&lt;/script&gt;" in hz and "kotu.example" not in hz and "<img src=x>" not in hz, "zararlı metin kaçışlanmalı, yabancı adrese bağlantı verilmemeli")
    # boyut: Gmail sınırını aşan e-posta tablosuz kurulur
    sisman = dict(Ht, hafta_ozeti=["x" * 900] * 100)
    with contextlib.redirect_stdout(io.StringIO()) as cikti:
        hs = bg.html_hafta(sisman)
    sina("haftalik.html#h=" not in hs and "Gmail" in cikti.getvalue() and len(bg.html_hafta(dict(sisman, veri_tablosu=None)).encode()) == len(hs.encode()), "Gmail sınırını aşan e-postada tablo çıkarılır")
    if gercek:
        gp = gercek["paket"]
        dolu = next((h for h in gp["haftalar"] if h["n"]), None)
        Tg = hv.hafta_tablosu(gp, dolu["id"]) if dolu else None
        if Tg:
            kartlar = kart * 14
            boyut = len(bg.html_hafta(dict(H0, veri_tablosu=Tg, veriler=kartlar)).encode())
            sina(bg.tablo_gecerli(Tg) is Tg and len(bg.veri_tablosu_html(Tg).encode()) < 45_000, f"gerçek tablo ({dolu['id']}) geçerli ve 45 KB'nin altında → {len(bg.veri_tablosu_html(Tg).encode())} bayt")
            sina(boyut < bg.GMAIL_SINIRI, f"gerçek tablo + 14 kartla e-posta gövdesi Gmail sınırının altında → {boyut} bayt")

    # — 4) hafta_ozeti.veri_tablosu: paketi okur; paket yoksa / bozuksa / hafta yoksa None (e-posta tablosuz gider) —
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        asil_yol = ho.HAFTALIK_JSON
        try:
            ho.HAFTALIK_JSON = td / "haftalik.json"
            with contextlib.redirect_stdout(io.StringIO()) as cikti:
                sina(ho.veri_tablosu("2026-W49") is None and "tablosuz" in cikti.getvalue(), "hafta_ozeti: paket yoksa None + not")
                ho.HAFTALIK_JSON.write_text("{bozuk", encoding="utf-8")
                sina(ho.veri_tablosu("2026-W49") is None, "hafta_ozeti: bozuk paket → None")
                ho.HAFTALIK_JSON.write_text(json.dumps({"haftalar": 5}), encoding="utf-8")
                sina(ho.veri_tablosu("2026-W49") is None, "hafta_ozeti: türü yanlış paket → None")
                ho.HAFTALIK_JSON.write_text(json.dumps({"haftalar": [{"id": "2026-W49", "bas": "2026-11-30", "bit": "2026-12-06", "aralik": "x", "n": 1}]}), encoding="utf-8")
                sina(ho.veri_tablosu("2026-W49") is None, "hafta_ozeti: alanları eksik paket → None")
                ho.HAFTALIK_JSON.write_text(json.dumps(p8, ensure_ascii=False), encoding="utf-8")
                sina(ho.veri_tablosu("2026-W49") == T8, "hafta_ozeti: sağlam paketten tablo = haftalik_veri.hafta_tablosu")
                sina(ho.veri_tablosu("2031-W01") is None, "hafta_ozeti: pakette olmayan hafta → None")
        finally:
            ho.HAFTALIK_JSON = asil_yol
    sina(ho.HAFTALIK_JSON == BASE / "site" / "data" / "haftalik.json" and ho.HAFTALIK_KOD.exists(), "hafta_ozeti: paket ve kod yolları yerinde")
    if gercek:
        dolu = next((h for h in gercek["paket"]["haftalar"] if h["n"]), None)
        if dolu and (BASE / "site" / "data" / "haftalik.json").exists() and json.loads((BASE / "site" / "data" / "haftalik.json").read_text(encoding="utf-8")) == gercek["paket"]:
            sina(ho.veri_tablosu(dolu["id"]) == hv.hafta_tablosu(gercek["paket"], dolu["id"]), "hafta_ozeti: yayındaki paketten tablo kurulabiliyor")


def main():
    siki = "--siki" in sys.argv[1:]
    meta, yapay = bolum_a()
    a_say = SAYAC[0]
    gercek = bolum_b(siki)
    b_say = SAYAC[0] - a_say
    bolum_c(yapay, gercek)
    c_say = SAYAC[0] - a_say - b_say
    bolum_d(yapay, gercek)
    d_say = SAYAC[0] - a_say - b_say - c_say
    if gercek:
        gp = gercek["paket"]
        print(f"gerçek paket: {len(gp['seriler'])} seri, {len(gp['aciklanan'])} kayıt, {len(gp['haftalar'])} hafta ({gp['haftalar'][-1]['id']} → {gp['haftalar'][0]['id']}), "
              f"güncelleme {gp['updated']}" + (f" · sayfada karşılaştırılan satır {gercek['sayfa_satir']}" if "sayfa_satir" in gercek else ""))
        if gercek["bekleyen"]:
            print(f"  ~ paketlerde deftere henüz işlenmemiş {len(gercek['bekleyen'])} yeni dönem var (bir sonraki site_export koşusunda girer): {', '.join(gercek['bekleyen'][:8])}")
    if SORUN:
        print(f"✘ haftanın veri özeti sınaması: {len(SORUN)} sorun ({SAYAC[0]} denetim)")
        for s in SORUN:
            print("  - " + s)
        return 1
    print(f"✔ haftanın veri özeti sınaması: {SAYAC[0]} denetim, sorun yok (hesap {a_say} · gerçek veri {b_say} · sayfa {c_say} · e-posta {d_say})" + (" · sıkı kip" if siki else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
