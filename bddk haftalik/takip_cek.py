#!/usr/bin/env python3
"""Takipteki alacaklar — BDDK haftalık bülten (sektör, TL karşılığı toplam) → bddk haftalik/takip.json

Kaynak: BDDK Haftalık Bülten, KiyaslamaJsonGetir servisi (carry/carry_fetch.py ile aynı; anahtar gerekmez). Her çağrı
verilen tarihe kadarki 13 haftayı döndürür. Olağan koşuda son iki pencere, ilk kurulumda (ya da --tam) 2021'e kadar geri.
Tutarlar milyon TL. Oran site_export.build_takip'te hesaplanır: takipteki ÷ (canlı krediler + takipteki).

YA HEP YA HİÇ: bir kalemin başlığı beklenen değilse, bir haftada sekiz kalemden biri eksikse, toplam ≠ bireysel + ticari
ise, son hafta 24 günden eskiyse ya da önceki dosyadan geriye gidiyorsa dosya YAZILMAZ (çıkış 1, önceki dosya durur).
"""
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

import requests

DIZIN = Path(__file__).resolve().parent
KOK = DIZIN.parent
CIKTI = DIZIN / "takip.json"
BUNDLE = str(KOK / "bddk aylik" / "bddk_ca_bundle.pem")      # BDDK sunucusu ara sertifikayı göndermiyor
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"
URL = "https://www.bddk.org.tr/BultenHaftalik"
BASLANGIC = dt.date(2021, 1, 1)
BAYAT_GUN = 24
# alan: (kalem kimliği, başlıkta aranacak ifade) — başlık tutmazsa BDDK kimlikleri değiştirmiştir; yanlış seri yazılmaz
KALEM = {
    "kredi": ("1.0.1", "Toplam Krediler (2+10)"),
    "kredi_bireysel": ("1.0.2", "Tüketici Kredileri ve Bireysel Kredi Kartları (3+7)"),
    "kredi_kart": ("1.0.8", "Bireysel Kredi Kartları (8+9)"),
    "kredi_ticari": ("1.0.12", "Ticari ve Diğer Krediler"),
    "takip": ("2.0.1", "Takipteki Alacaklar (2+8)"),
    "takip_bireysel": ("2.0.9", "Tüketici Kredileri ve Bireysel Kredi Kartları (3+7)"),
    "takip_kart": ("2.0.3", "Bireysel Kredi Kartları"),
    "takip_ticari": ("2.0.5", "Ticari ve Diğer Krediler"),
}


def bugun_tarih():
    return dt.date.today()


def tekrarla(is_, n=3, bekle=3):
    for i in range(n):
        try:
            return is_()
        except Exception:
            if i == n - 1:
                raise
            time.sleep(bekle * (i + 1))


def hafta_cek(pencereler):
    S = requests.Session()
    S.headers.update({"User-Agent": UA, "Accept-Language": "tr-TR,tr;q=0.9"})
    S.verify = BUNDLE
    tekrarla(lambda: S.get(URL, timeout=60).raise_for_status())
    out = {}
    for bitis in pencereler:
        for alan, (kid, beklenen) in KALEM.items():
            def cagri():
                r = S.post(URL + "/tr/Home/KiyaslamaJsonGetir", timeout=90, headers={"X-Requested-With": "XMLHttpRequest"},
                           data={"dil": "tr", "tarih": bitis.strftime("%d.%m.%Y"), "id": kid, "parabirimi": "TRY", "sutun": 3,
                                 "tarafKodu": "10001", "gun": 90})
                r.raise_for_status()
                return r.json()
            j = tekrarla(cagri)
            baslik = j.get("Baslik") or ""
            if not baslik.startswith(beklenen) or "(TRY)" not in baslik or "[Toplam]" not in baslik or "[Sektör]" not in baslik:
                raise RuntimeError(f"BDDK haftalık: {kid} kalemi beklenen seri değil (başlık: {baslik!r})")
            for x, y in zip(j.get("XEkseni") or [], j.get("YEkseni") or []):
                m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", str(x).strip())
                if m and y is not None:
                    out.setdefault(f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}", {})[alan] = round(float(y), 2)
            time.sleep(0.15)
    return out


def denetle(H, bugun):
    if not H:
        raise ValueError("hiç hafta yok")
    for t in sorted(H):
        v = H[t]
        eksik = [a for a in KALEM if v.get(a) is None]
        if eksik:
            raise ValueError(f"{t} haftasında eksik kalem: {', '.join(eksik)}")
        if any(v[a] <= 0 for a in KALEM):
            raise ValueError(f"{t} haftasında sıfır ya da eksi tutar")
        for on in ("kredi", "takip"):
            if abs(v[on] - v[on + "_bireysel"] - v[on + "_ticari"]) > max(5.0, v[on] * 1e-5):
                raise ValueError(f"{t}: {on} toplamı ≠ bireysel + ticari")
        if not 0.2 < v["takip"] / (v["kredi"] + v["takip"]) * 100 < 25:
            raise ValueError(f"{t}: takipteki alacak oranı akıl dışı")
    gunler = [dt.date.fromisoformat(t) for t in sorted(H)]
    if (bugun - gunler[-1]).days > BAYAT_GUN:
        raise ValueError(f"son hafta bayat: {gunler[-1]:%d.%m.%Y}")
    if gunler[-1] > bugun:
        raise ValueError(f"ileri tarihli hafta: {gunler[-1]:%d.%m.%Y}")
    bosluk = [(a, b) for a, b in zip(gunler, gunler[1:]) if (b - a).days > 16]      # bayram haftalarında bülten iki haftada bir çıkabilir
    if bosluk:
        raise ValueError(f"haftalar arasında boşluk: {bosluk[-1][0]:%d.%m.%Y} → {bosluk[-1][1]:%d.%m.%Y}")


def main():
    bugun = bugun_tarih()
    onceki = {}
    if CIKTI.exists():
        onceki = json.loads(CIKTI.read_text(encoding="utf-8")).get("hafta") or {}
    tam = "--tam" in sys.argv or not onceki
    print(f"Takipteki alacaklar çekiliyor (BDDK haftalık{' — tam kurulum' if tam else ''})...")
    pencereler, t = [], bugun
    while t >= (BASLANGIC if tam else bugun - dt.timedelta(days=100)):
        pencereler.append(t)
        t -= dt.timedelta(days=84)          # 13 haftalık pencereler bir hafta bindirmeli
    yeni = hafta_cek(pencereler)
    yeni = {t: v for t, v in yeni.items() if all(v.get(a) is not None for a in KALEM) or t >= max(yeni)}     # pencere kenarında yarım kalan eski hafta atılır
    H = dict(onceki); H.update(yeni)
    H = {t: H[t] for t in sorted(H) if t >= BASLANGIC.isoformat()}
    denetle(H, bugun)
    if onceki and max(H) < max(onceki):
        raise ValueError(f"yeni tablonun son haftası ({max(H)}) önceki dosyadan ({max(onceki)}) eski")
    if H == onceki:
        print(f"Yeni veri yok — takip.json değişmedi (son hafta {max(H)})")
        print("BAŞARILI")
        return
    gecici = CIKTI.with_suffix(".yazim.json")
    gecici.write_text(json.dumps({"kaynak": "BDDK Haftalık Bülten — sektör, TL karşılığı toplam, milyon TL", "hafta": H},
                                 ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    gecici.replace(CIKTI)
    s = H[max(H)]
    print(f"  {len(H)} hafta → {max(H)}: takipteki {s['takip'] / 1000:,.1f} mlr TL, oran %{s['takip'] / (s['kredi'] + s['takip']) * 100:.2f}")
    print("Kaydedildi: takip.json")
    print("BAŞARILI")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback; traceback.print_exc()
        print(f"HATA: {e} — dosya YAZILMADI, önceki veri duruyor", file=sys.stderr); sys.exit(1)
