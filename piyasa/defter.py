#!/usr/bin/env python3
"""Piyasa Defteri → site/data/piyasa_defter.json  (site/piyasa-defteri.html ve Grafik Atölyesi bu dosyayı okur)

Sabah bülteni için her gün çekilen "günün rakamları" (piyasa/piyasa_fetch.py) günlük gündem dosyalarında saklanır
(site/data/haber/YYYY-AA-GG.json → piyasa.satirlar). Bu betik o dosyalardan her göstergenin GÜNLÜK KAPANIŞ serisini kurar.

Neden doğrudan sabah değerini yazmıyoruz: çekim 07:50'de yapılır. O saatte kur, altın, petrol gibi gece işlem gören
göstergelerde gösterilen değer o günün henüz bitmemiş ilk saatlerine aittir; BIST'te ise bir önceki günün kapanışıdır.
Tek tabloda farklı anlamlar karışmasın diye her satırdan iki bilgi alınır:
  • bar tarihi (zaman) dosya tarihinden ESKİYSE o bar bitmiştir → değer o günün kapanışıdır;
  • önceki kapanış = değer − günlük değişim → bir önceki işlem gününün kapanışıdır.
Önceki kapanışın hangi güne ait olduğu: bar tarihinden bir önceki iş günü. O gün piyasa kapalıysa (tatil) kaynak daha
eski günün kapanışını verir; bu, bilinen son kapanışla aynı çıkmasından anlaşılır ve o güne satır açılmaz.
Bugünün henüz kesinleşmemiş sabah değeri ayrı tutulur ("sabah").

Dosya kendi kendinin deposudur: gündem dosyaları ileride silinse de eski satırlar korunur (yeni hesap üstüne yazar).
Kullanım: python piyasa/defter.py   [--denetle: dosya yazma, özet göster]
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
HABER = BASE / "site" / "data" / "haber"
OUT = BASE / "site" / "data" / "piyasa_defter.json"
TR = dt.timezone(dt.timedelta(hours=3))

# (kimlik, bültendeki ad, defterdeki ad, birim)
SERILER = [
    ("usdtry", "USD/TRY", "USD/TRY", "TL"),
    ("eurtry", "EUR/TRY", "EUR/TRY", "TL"),
    ("bist100", "BIST 100", "BIST 100", "puan"),
    ("tlref", "TLREF (gecelik)", "TLREF", "%"),
    ("tr2y", "2 yıllık gösterge tahvil", "2 yıllık tahvil faizi", "%"),
    ("tr5y", "5 yıllık tahvil", "5 yıllık tahvil faizi", "%"),
    ("tr10y", "10 yıllık tahvil", "10 yıllık tahvil faizi", "%"),
    ("us10y", "ABD 10 yıllık tahvil", "ABD 10 yıllık tahvil faizi", "%"),
    ("dxy", "Dolar endeksi (DXY)", "Dolar endeksi (DXY)", "endeks"),
    ("brent", "Brent petrol", "Brent petrol", "USD/varil"),
    ("altin", "Altın", "Altın (ons)", "USD/ons"),
]


def bar_tarihi(zaman, dosya):
    """'27.11 01:00' · '26-11' · '27.11 kapanış' → tarih. Yıl dosya tarihinden; yılbaşı geçişi düzeltilir."""
    m = re.match(r"^\s*(\d{1,2})[.\-](\d{1,2})", str(zaman or ""))
    if not m:
        return None
    gun, ay = int(m.group(1)), int(m.group(2))
    for yil in (dosya.year, dosya.year - 1):
        try:
            t = dt.date(yil, ay, gun)
        except ValueError:
            return None
        if t <= dosya + dt.timedelta(days=1):
            return t
    return None


def onceki_is_gunu(t):
    t -= dt.timedelta(days=1)
    while t.weekday() >= 5:
        t -= dt.timedelta(days=1)
    return t


def kur():
    """Gündem dosyalarından {kimlik: {tarih: değer}} kapanışları, sabah değerleri ve seri bilgileri."""
    dosyalar = sorted(p for p in HABER.glob("*.json") if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.json", p.name))
    kapanis = {k: {} for k, *_ in SERILER}
    sabah, bilgi, cekim = {}, {}, None
    ad_kimlik = {ad: k for k, ad, *_ in SERILER}
    for p in dosyalar:
        dosya = dt.date.fromisoformat(p.stem)
        try:
            pz = json.loads(p.read_text(encoding="utf-8")).get("piyasa") or {}
        except Exception:
            continue
        gorulen = set()
        for r in pz.get("satirlar", []):
            k = ad_kimlik.get(r.get("ad"))
            if not k or r.get("deger") is None:
                continue
            D = bar_tarihi(r.get("zaman"), dosya)
            if D is None or D.weekday() >= 5:
                continue
            ond = int(r.get("ondalik", 2))
            bilgi[k] = {"ondalik": ond, "tur": r.get("tur", "fiyat"), "kaynak": r.get("kaynak", "")}
            deger, tol = float(r["deger"]), 1.5 * 10 ** (-ond)
            K = kapanis[k]
            gorulen.add(k)
            if D < dosya:
                K[D] = deger                                   # bitmiş bar: o günün kapanışı
                sabah.pop(k, None)
            else:
                sabah[k] = {"tarih": D.isoformat(), "deger": deger, "acik": True}   # bugünün bitmemiş barı
            if r.get("degisim") is not None:
                pc = round(deger - float(r["degisim"]), ond)
                P = onceki_is_gunu(D)
                onceki = [t for t in K if t < D]
                X = max(onceki) if onceki else None
                if X is None or X < P:
                    # P günü işlem oldu mu? Kanıt: o gün açık bar görülmüşse ya da önceki kapanış bilinen son kapanıştan farklıysa.
                    acik_goruldu = (k, P) in kur.acik
                    if X is None or acik_goruldu or abs(K[X] - pc) > tol:
                        K[P] = pc
            if D == dosya:
                kur.acik.add((k, D))
        if pz.get("updated"):
            cekim = pz["updated"]
        for k in list(sabah):
            if k not in gorulen:
                sabah.pop(k, None)
    return kapanis, sabah, bilgi, cekim, len(dosyalar)


kur.acik = set()


def main():
    denetle = "--denetle" in sys.argv
    kur.acik = set()
    kapanis, sabah, bilgi, cekim, n_dosya = kur()
    eski = {}
    if OUT.exists():
        try:
            e = json.loads(OUT.read_text(encoding="utf-8"))
            for k, dizi in e.get("degerler", {}).items():
                eski[k] = {dt.date.fromisoformat(g): v for g, v in zip(e["gunler"], dizi) if v is not None}
        except Exception as hata:
            print(f"  ~ defter: eski dosya okunamadı ({hata}) — gündem dosyalarından baştan kuruluyor")
    seriler, degerler_s = [], {}
    for k, _ad, ad, birim in SERILER:
        tum = dict(eski.get(k, {}))
        tum.update(kapanis.get(k, {}))                     # yeni hesap eskisinin üstüne yazar
        if not tum or k not in bilgi:
            continue
        degerler_s[k] = tum
        seriler.append({"id": k, "ad": ad, "birim": birim, **bilgi[k]})
    if not seriler:
        print("  ✗ defter: gündem dosyalarında piyasa verisi yok")
        return 1
    gunler = sorted({t for d in degerler_s.values() for t in d})
    # Baştaki seyrek günler atılır: önceki-kapanış hesabı ilk dosyadan bir iki gün geriye yalnız birkaç gösterge için uzanır
    while len(gunler) > 2 and sum(gunler[0] in d for d in degerler_s.values()) * 2 < len(degerler_s):
        gunler.pop(0)
    veri = {
        "updated": cekim or dt.datetime.now(TR).strftime("%d.%m.%Y %H:%M"),
        "seriler": seriler,
        "gunler": [g.isoformat() for g in gunler],
        "degerler": {s["id"]: [degerler_s[s["id"]].get(g) for g in gunler] for s in seriler},
        "sabah": {k: v for k, v in sabah.items() if k in degerler_s and dt.date.fromisoformat(v["tarih"]) > max(degerler_s[k])},
    }
    gt = lambda g: g.strftime("%d.%m.%Y")
    tr = lambda v, o: f"{v:,.{o}f}".replace(",", "\x00").replace(".", ",").replace("\x00", ".")
    son = gunler[-1]
    parca = []
    for k in ("usdtry", "bist100", "tr2y", "tr10y", "altin"):
        s = next((x for x in seriler if x["id"] == k), None)
        d = degerler_s.get(k, {})
        if s and d:
            g = max(d)
            parca.append(f"{s['ad']} <b>{'%' if s['birim'] == '%' else ''}{tr(d[g], s['ondalik'])}</b>" + ("" if g == son else f" ({g.strftime('%d.%m')})"))
    veri["ozet_html"] = (f"<b>{gt(gunler[0])}</b> tarihinden bugüne <b>{len(gunler)} işlem günü</b>nün kapanışları, {len(seriler)} gösterge. "
                         f"Son kapanış (<b>{gt(son)}</b>): " + " · ".join(parca) + ".")
    if denetle:
        print(f"{n_dosya} gündem dosyası → {len(gunler)} gün ({gunler[0]} → {son}), {len(seriler)} seri")
        for s in seriler:
            d = degerler_s[s["id"]]
            print(f"  {s['id']:8s} {len(d):3d} gün · {min(d)} → {max(d)} · son {d[max(d)]}" + (f" · sabah {veri['sabah'][s['id']]}" if s["id"] in veri["sabah"] else ""))
        return 0
    onceki = None
    if OUT.exists():
        try:
            onceki = json.loads(OUT.read_text(encoding="utf-8"))
        except Exception:
            pass
    if onceki and all(onceki.get(a) == veri[a] for a in ("seriler", "gunler", "degerler", "sabah")):
        print(f"  ✓ piyasa_defter.json güncel ({len(gunler)} gün)")
        return 0
    OUT.write_text(json.dumps(veri, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"  ✓ piyasa_defter.json ({len(gunler)} gün, {len(seriler)} gösterge, son {son})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
