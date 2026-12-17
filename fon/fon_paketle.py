#!/usr/bin/env python3
"""Fon verisinden sitenin okuduğu dosyaları kurar (ağ gerekmez, yalnız standart kitaplık).

Girdi : fon/veri/YYYY/YYYY-AA-GG.json.gz (fon_cek.py), fon/fonlar.json
Çıktı : site/data/fon.json            özet (depoda; ana sayfa kartı, piyasa görünümü)
        site/data/fon/liste.json      bütün fonların güncel satırı — getiri, büyüklük, yatırımcı, para girişi (depoda DEĞİL)
        site/data/fon/f/KOD.json      fon başına günlük geçmiş (depoda DEĞİL)
Depoda olmayan dosyalar yayından hemen önce her iş akışında bu betikle üretilir (.github/workflows — "Fon dosyalarını kur" adımı);
böylece her gün değişen ~100 MB veri depoya girmez. Yerelde önizleme için: python3 fon/fon_paketle.py
    --yayin   yalnız depoda olmayan dosyaları kurar (özet fon.json'a dokunmaz) — yayın adımları bunu kullanır
"""
import datetime as dt
import gzip
import json
import re
import sys
from array import array
from pathlib import Path

KOK = Path(__file__).resolve().parent
VERI = KOK / "veri"
SITE = KOK.parent / "site" / "data"
TIPLER = ("YAT", "EMK", "BYF")
TIP_AD = {"YAT": "Yatırım fonu", "EMK": "Emeklilik fonu", "BYF": "Borsa yatırım fonu"}
NAN = float("nan")

# Emeklilik ve borsa yatırım fonlarında TEFAS tür süzgeci çalışmıyor: tür, fon unvanından okunur (sıra önemli)
AD_TUR = [(r"KATKI", "Katkı"), (r"BAŞLANGIÇ", "Başlangıç"), (r"OKS|OTOMATİK KATILIM", "OKS"), (r"STANDART", "Standart"),
          (r"PARA PİYASASI|LİKİT", "Para Piyasası"), (r"ALTIN|GÜMÜŞ|KIYMETLİ MADEN", "Kıymetli Madenler"),
          (r"FON SEPETİ", "Fon Sepeti"), (r"HİSSE", "Hisse Senedi"), (r"KİRA SERTİFİKA|KATILIM", "Katılım"),
          (r"BORÇLANMA|TAHVİL|BONO|EUROBOND|DIŞ BORÇ", "Borçlanma Araçları"), (r"KARMA|DENGELİ", "Karma"),
          (r"DEĞİŞKEN|ATAK|AGRESİF|DİNAMİK|MUHAFAZAKAR|TEMKİNLİ", "Değişken"), (r"ENDEKS", "Endeks")]


def tur_bul(f):
    if f.get("tur"):
        return f["tur"]
    ad = (f.get("ad") or "").upper()
    return next((t for desen, t in AD_TUR if re.search(desen, ad)), "Diğer")


def yukle():
    """→ (günler, {kod: {"tip", "i": gün sıraları, "f","b","k","p": array('d')}})"""
    dosyalar = sorted(VERI.glob("*/*.json.gz"))
    gunler, F = [], {}
    for i, yol in enumerate(dosyalar):
        gunler.append(yol.name[:10])
        with gzip.open(yol, "rt", encoding="utf-8") as z:
            v = json.load(z)
        for tip in TIPLER:
            for kod, (f, b, k, p) in v.get(tip, {}).items():
                x = F.get(kod)
                if x is None:
                    x = F[kod] = {"tip": tip, "i": array("i"), "f": array("d"), "b": array("d"), "k": array("d"), "p": array("d")}
                x["i"].append(i); x["f"].append(f)
                x["b"].append(NAN if b is None else b); x["k"].append(NAN if k is None else k); x["p"].append(NAN if p is None else p)
    return gunler, F


def gun_sirasi(gunler, hedef):
    """hedef tarihe eşit ya da ondan önceki son işlem gününün sırası (yoksa -1)."""
    a, b = 0, len(gunler)
    while a < b:
        m = (a + b) // 2
        if gunler[m] <= hedef:
            a = m + 1
        else:
            b = m
    return a - 1


def fiyat_o_gun(x, sira):
    """Fonun sira'ya eşit/önceki son kaydındaki (kendi dizini, fiyat); en çok 7 işlem günü geriye bakar."""
    I = x["i"]
    a, b = 0, len(I)
    while a < b:
        m = (a + b) // 2
        if I[m] <= sira:
            a = m + 1
        else:
            b = m
    j = a - 1
    if j < 0 or sira - I[j] > 7:
        return None, None
    return j, x["f"][j]


def temiz(v, n=None):
    if v is None or v != v:
        return None
    return round(v, n) if n is not None else v


def main():
    gunler, F = yukle()
    if len(gunler) < 30:
        sys.exit(f"HATA: fon verisi yetersiz ({len(gunler)} gün) — paket kurulmadı")
    fonlar = json.loads((KOK / "fonlar.json").read_text(encoding="utf-8"))
    son = len(gunler) - 1
    son_gun = dt.date.fromisoformat(gunler[son])
    def yakin(hedef):
        """Hedef güne eşit/önceki son işlem günü; arşivde o tarihe 10 günden yakın gün yoksa -1 (boşluk üzerinden getiri hesaplanmaz)."""
        i = gun_sirasi(gunler, hedef.isoformat())
        return i if i >= 0 and (hedef - dt.date.fromisoformat(gunler[i])).days <= 10 else -1
    geri = lambda **kw: yakin(son_gun - dt.timedelta(**kw))

    def ay_geri(n):
        y, m = son_gun.year, son_gun.month - n
        while m <= 0:
            y, m = y - 1, m + 12
        g = min(son_gun.day, [31, 29 if y % 4 == 0 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1])
        return yakin(dt.date(y, m, g))
    DONEM = {"g1": son - 1, "h1": geri(days=7), "a1": ay_geri(1), "a3": ay_geri(3), "a6": ay_geri(6),
             "yb": yakin(dt.date(son_gun.year - 1, 12, 31)), "y1": ay_geri(12), "y3": ay_geri(36), "y5": ay_geri(60)}
    # beş yıllık getiri: arşivin ilk günü hedefe 10 günden yakınsa ilk gün kullanılır
    if DONEM["y5"] < 0 and (dt.date.fromisoformat(gunler[0]) - (son_gun.replace(year=son_gun.year - 5))).days <= 10:
        DONEM["y5"] = 0

    (SITE / "fon" / "f").mkdir(parents=True, exist_ok=True)
    eski = {p.stem for p in (SITE / "fon" / "f").glob("*.json")}
    satirlar, T0 = [], dt.date.fromisoformat(gunler[0])
    ofset = [(dt.date.fromisoformat(g) - T0).days for g in gunler]
    # tür toplamları: aylık (ay sonu) büyüklük + yatırımcı
    ay_sonlari = [i for i in range(len(gunler)) if i == son or gunler[i][:7] != gunler[i + 1][:7]]
    ay_sira = {i: n for n, i in enumerate(ay_sonlari)}
    toplam = {}                                   # (tip, tur) → [büyüklük…]
    akis_gun = {t: [0.0] * len(gunler) for t in TIPLER}          # tipe göre günlük net para girişi

    for kod in sorted(F):
        x = F[kod]
        bilgi = fonlar.get(kod, {"ad": kod, "tip": x["tip"]})
        tip, tur = x["tip"], tur_bul(bilgi)
        I, f, b, k, p = x["i"], x["f"], x["b"], x["k"], x["p"]
        n = len(I)
        # günlük net para girişi = pay sayısındaki değişim × o günün fiyatı (ardışık işlem günleri arasında)
        akis = [None] * n
        for j in range(1, n):
            if I[j] - I[j - 1] <= 3 and p[j] == p[j] and p[j - 1] == p[j - 1]:
                akis[j] = (p[j] - p[j - 1]) * f[j]
                akis_gun[tip][I[j]] += akis[j]
        for j in range(n):
            if I[j] in ay_sira and b[j] == b[j]:
                toplam.setdefault((tip, tur), [0.0] * len(ay_sonlari))[ay_sira[I[j]]] += b[j]
        with open(SITE / "fon" / "f" / f"{kod}.json", "w", encoding="utf-8") as h:
            json.dump({"kod": kod, "ad": bilgi.get("ad") or kod, "tip": tip, "tur": tur, "t0": gunler[0],
                       "g": [ofset[i] for i in I], "f": list(f), "b": [temiz(v) and int(v) for v in b],
                       "k": [None if v != v else int(v) for v in k], "p": [None if v != v else int(v) for v in p]},
                      h, ensure_ascii=False, separators=(",", ":"))
        eski.discard(kod)
        if son - I[-1] > 4:                        # son beş işlem gününde verisi yok: kapanmış/birleşmiş fon — listeye girmez
            continue
        s = {"kod": kod, "ad": bilgi.get("ad") or kod, "tip": tip, "tur": tur, "gun": gunler[I[-1]], "fiyat": f[-1],
             "b": temiz(b[-1]) and int(b[-1]), "k": None if k[-1] != k[-1] else int(k[-1]), "ilk": gunler[I[0]]}
        for ad, sira in DONEM.items():
            j, eski_f = fiyat_o_gun(x, sira) if sira >= 0 else (None, None)
            s[ad] = round((f[-1] / eski_f - 1) * 100, 2) if eski_f and eski_f > 0 and j != n - 1 else None
        for ad, sira in (("akis_h1", DONEM["h1"]), ("akis_a1", DONEM["a1"]), ("akis_yb", DONEM["yb"])):
            v = [akis[j] for j in range(n) if I[j] > sira and akis[j] is not None]
            s[ad] = round(sum(v)) if v and sira >= 0 else None
        j, _ = fiyat_o_gun(x, DONEM["a1"])
        s["k_a1"] = int(k[-1] - k[j]) if j is not None and k[-1] == k[-1] and k[j] == k[j] else None
        satirlar.append(s)
    for kod in eski:
        (SITE / "fon" / "f" / f"{kod}.json").unlink()

    SUTUN = ["kod", "ad", "tip", "tur", "gun", "fiyat", "b", "k", "ilk", "g1", "h1", "a1", "a3", "a6", "yb", "y1", "y3", "y5",
             "akis_h1", "akis_a1", "akis_yb", "k_a1"]
    simdi = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).strftime("%d.%m.%Y %H:%M")
    with open(SITE / "fon" / "liste.json", "w", encoding="utf-8") as h:
        json.dump({"updated": simdi, "son_gun": gunler[son], "ilk_gun": gunler[0], "sutun": SUTUN,
                   "donem": {a: (gunler[i] if i >= 0 else None) for a, i in DONEM.items()},
                   "satir": [[s[c] for c in SUTUN] for s in satirlar]}, h, ensure_ascii=False, separators=(",", ":"))

    # ── Özet (depoya giren küçük dosya) ──
    def tr(v, n=1):
        return f"{v:,.{n}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    tip_ozet = {}
    for t in TIPLER:
        L = [s for s in satirlar if s["tip"] == t]
        tip_ozet[t] = {"ad": TIP_AD[t], "fon": len(L), "buyukluk": sum(s["b"] or 0 for s in L), "yatirimci": sum(s["k"] or 0 for s in L),
                       "akis_h1": sum(s["akis_h1"] or 0 for s in L), "akis_a1": sum(s["akis_a1"] or 0 for s in L)}
    turler = {}
    for s in satirlar:
        d = turler.setdefault(s["tip"] + "|" + s["tur"], {"tip": s["tip"], "tur": s["tur"], "fon": 0, "buyukluk": 0, "yatirimci": 0, "akis_h1": 0, "akis_a1": 0, "_g": []})
        d["fon"] += 1; d["buyukluk"] += s["b"] or 0; d["yatirimci"] += s["k"] or 0
        d["akis_h1"] += s["akis_h1"] or 0; d["akis_a1"] += s["akis_a1"] or 0
        if s["b"]:
            d["_g"].append(s)
    for d in turler.values():                      # büyüklük ağırlıklı ortalama getiri
        for a in ("h1", "a1", "a3", "yb", "y1"):
            g = [(s[a], s["b"]) for s in d["_g"] if s[a] is not None and abs(s[a]) < 2000]
            d[a] = round(sum(v * w for v, w in g) / sum(w for _, w in g), 2) if g else None
        del d["_g"]
    kisa = lambda s: {c: s[c] for c in ("kod", "ad", "tip", "tur", "b", "g1", "h1", "a1", "y1", "akis_h1", "akis_a1")}
    buyuk = [s for s in satirlar if (s["b"] or 0) >= 100e6 and (s["k"] or 0) >= 50]            # sıralamalarda küçük/özel fonlar ayıklanır
    sirala = lambda L, a, ters=True, n=15: [kisa(s) for s in sorted((s for s in L if s[a] is not None), key=lambda s: s[a], reverse=ters)[:n]]
    yat = tip_ozet["YAT"]
    ozet = (f"{son_gun:%d.%m.%Y} itibarıyla TEFAS'ta <b>{len(satirlar)}</b> fon: yatırım fonları <b>{tr(yat['buyukluk'] / 1e12, 2)} trilyon TL</b> "
            f"({yat['fon']} fon), emeklilik fonları {tr(tip_ozet['EMK']['buyukluk'] / 1e12, 2)} trilyon TL, borsa yatırım fonları "
            f"{tr(tip_ozet['BYF']['buyukluk'] / 1e9, 0)} milyar TL. Son bir haftada yatırım fonlarına net "
            f"<b>{tr(abs(yat['akis_h1']) / 1e9, 1)} milyar TL</b> para {'girdi' if yat['akis_h1'] >= 0 else 'çıktı'}.")
    aylar = [gunler[i][:7] for i in ay_sonlari]
    if "--yayin" in sys.argv:          # yayın adımı: yalnız depoda olmayan dosyalar kurulur, depodaki özet (fon.json) değişmez
        print(f"Fon dosyaları kuruldu: {len(satirlar)} fon listede, {len(F)} fon dosyası, son gün {gunler[son]}")
        return
    with open(SITE / "fon.json", "w", encoding="utf-8") as h:
        json.dump({"updated": simdi, "son_gun": gunler[son], "ilk_gun": gunler[0], "ozet_html": ozet, "tipler": tip_ozet,
                   "turler": sorted(turler.values(), key=lambda d: -d["buyukluk"]),
                   "aylik": {"ay": aylar, "seri": [{"tip": t, "tur": u, "b": [round(v / 1e9, 2) for v in L]} for (t, u), L in sorted(toplam.items())]},
                   "akis": {"gun": gunler[-260:], **{t: [round(v / 1e9, 3) for v in akis_gun[t][-260:]] for t in TIPLER}},
                   "sira": {"giris_h1": sirala(buyuk, "akis_h1"), "cikis_h1": sirala(buyuk, "akis_h1", False),
                            "giris_a1": sirala(buyuk, "akis_a1"), "cikis_a1": sirala(buyuk, "akis_a1", False),
                            "getiri_a1": sirala(buyuk, "a1"), "getiri_y1": sirala(buyuk, "y1"), "buyuk": sirala(satirlar, "b", n=20)}},
                  h, ensure_ascii=False, separators=(",", ":"))
    print(f"Fon paketi: {len(satirlar)} fon listede, {len(F)} fon dosyası, {len(gunler)} gün ({gunler[0]} – {gunler[son]})")


if __name__ == "__main__":
    main()
