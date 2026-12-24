#!/usr/bin/env python3
"""Günlük mevduat (TP / YP, gerçek kişi / tüzel kişi) — BDDK Günlük ve Haftalık Bülten → dolarizasyon/bddk_mevduat.json (milyon).

Kaynak (tarayıcısız; BDDK'nın kendi sayfalarının kullandığı JSON servisi):
  Günlük Bülten   https://www.bddk.org.tr/BultenGunluk    — yalnız SON 7 İŞ GÜNÜNÜ verir (üç iş günü gecikmeyle yayımlanır)
  Haftalık Bülten https://www.bddk.org.tr/BultenHaftalik  — Cuma değerleri, uzun geçmiş (Cuma günleri günlük bültenle birebir aynı)
Günlük seri bu dosyada BİRİKİR: her koşu son 7 günü ekler; geçmiş, haftalık bültenin Cuma değerleriyle doldurulur. Koşu 7 iş
gününden uzun aksarsa aradaki günler kaybolur (Cuma'lar haftalıktan gelir) — bu yüzden her veri koşusunda çalışır.

Alanlar (her gün): tp, yp (milyon TL) · yp_usd (milyon USD) — toplam, gerçek kişi (gk_), tüzel kişi (tk_ = ticari + resmî ve diğer).
Kapsam: bankacılık sektörü toplam mevduatı (katılım fonu dahil, bankalar mevduatı hariç); yurt dışı yerleşikler dahildir.

YA HEP YA HİÇ: başlığı beklenen seri olmayan kalem, eksik alanlı gün, toplam ≠ gerçek + tüzel, akıl dışı düzey, ileri tarihli ya
da 12 günden eski son gün, önceki dosyadan geriye gidiş → dosya YAZILMAZ (çıkış 1).

Kullanım:
    python3 dolarizasyon/bddk_mevduat_cek.py              günlük (son 7 gün) + haftalık (son 13 hafta)
    python3 dolarizasyon/bddk_mevduat_cek.py --gecmis     haftalık geçmiş taraması (2021'den)
"""
import argparse
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

import requests

DIZIN = Path(__file__).resolve().parent
KOK = DIZIN.parent
CIKTI = DIZIN / "bddk_mevduat.json"
BUNDLE = str(KOK / "bddk aylik" / "bddk_ca_bundle.pem")      # BDDK sunucusu ara sertifikayı göndermiyor
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"
GUNLUK = "https://www.bddk.org.tr/BultenGunluk"
HAFTALIK = "https://www.bddk.org.tr/BultenHaftalik"
GECMIS_BAS = dt.date(2021, 1, 1)
BAYAT_GUN = 12
# (para birimi, sütun) → alan soneki; sütun 1 = TP, 2 = YP
OLCU = (("TRY", 1, "tp", "[TP]"), ("TRY", 2, "yp", "[YP]"), ("USD", 2, "yp_usd", "[YP]"))
# günlük bülten: ön ek → (kalem kimliği, başlık başı)
G_KALEM = {"": ("2.1.0", "Mevduat (Katılım Fonu)"), "gk_": ("2.1.3", "-Gerçek Kişi Mevduatı"),
           "tk_": ("2.1.4", "-Resmi, Ticari ve Diğer Kuruluşlar Mevduatı")}
# haftalık bülten: ön ek → [(kalem kimliği, başlık başı)] (tüzel = ticari + resmî ve diğer)
H_KALEM = {"": [("4.0.1", "Mevduat (Katılım Fonu) (2+5+8)")], "gk_": [("4.0.2", "Gerçek Kişiler (3+4)")],
           "tk_": [("4.0.5", "Ticari Kuruluşlar (6+7)"), ("4.0.8", "Resmi ve Diğer Kuruluşlar (9+10)")]}
ALANLAR = [on + son for on in ("", "gk_", "tk_") for _, _, son, _ in OLCU]


def bugun():
    return dt.date.today()


def tekrarla(is_, n=3, bekle=3):
    for i in range(n):
        try:
            return is_()
        except Exception:
            if i == n - 1:
                raise
            time.sleep(bekle * (i + 1))


def oturum():
    S = requests.Session()
    S.headers.update({"User-Agent": UA, "Accept-Language": "tr-TR,tr;q=0.9"})
    S.verify = BUNDLE
    return S


def noktalar(j):
    for x, y in zip(j.get("XEkseni") or [], j.get("YEkseni") or []):
        m = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", str(x).strip())
        if m and y is not None:
            yield f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}", float(y)


def baslik_denetle(j, beklenen, para, sutun_etiketi, kid, nerede):
    b = (j.get("Baslik") or "").strip()
    if not b.startswith(beklenen) or f"({para})" not in b or sutun_etiketi not in b:
        raise RuntimeError(f"BDDK {nerede}: {kid} kalemi beklenen seri değil (başlık: {b!r})")


def gunluk_cek():
    S = oturum()
    sayfa = tekrarla(lambda: S.get(GUNLUK, timeout=60))
    sayfa.raise_for_status()
    m = re.search(r'name="__RequestVerificationToken"[^>]*value="([^"]+)"', sayfa.text)
    if not m:
        raise RuntimeError("BDDK günlük: sayfada doğrulama belirteci yok")
    out = {}
    for on, (kid, beklenen) in G_KALEM.items():
        for para, sutun, son, etiket in OLCU:
            def cagri():
                r = S.post(GUNLUK + "/tr/Home/KiyaslamaJsonGetir", timeout=90, headers={"X-Requested-With": "XMLHttpRequest"},
                           data={"__RequestVerificationToken": m.group(1), "id": kid, "parabirimi": para, "form": "", "sutun": sutun})
                r.raise_for_status()
                return r.json()
            j = tekrarla(cagri)
            baslik_denetle(j, beklenen, para, etiket, kid, "günlük")
            for g, v in noktalar(j):
                out.setdefault(g, {})[on + son] = round(v, 2)
            time.sleep(0.2)
    return out


def haftalik_cek(pencereler):
    S = oturum()
    tekrarla(lambda: S.get(HAFTALIK, timeout=60).raise_for_status())
    out = {}
    for bitis in pencereler:
        for on, kalemler in H_KALEM.items():
            for para, sutun, son, etiket in OLCU:
                toplam = {}
                for kid, beklenen in kalemler:
                    def cagri():
                        r = S.post(HAFTALIK + "/tr/Home/KiyaslamaJsonGetir", timeout=90, headers={"X-Requested-With": "XMLHttpRequest"},
                                   data={"dil": "tr", "tarih": bitis.strftime("%d.%m.%Y"), "id": kid, "parabirimi": para, "sutun": sutun,
                                         "tarafKodu": "10001", "gun": 90})
                        r.raise_for_status()
                        return r.json()
                    j = tekrarla(cagri)
                    baslik_denetle(j, beklenen, para, etiket, kid, "haftalık")
                    if "[Sektör]" not in (j.get("Baslik") or ""):
                        raise RuntimeError(f"BDDK haftalık: {kid} sektör toplamı değil")
                    for g, v in noktalar(j):
                        toplam.setdefault(g, []).append(v)
                    time.sleep(0.15)
                for g, vs in toplam.items():
                    if len(vs) == len(kalemler):
                        out.setdefault(g, {})[on + son] = round(sum(vs), 2)
    return out


def son_cuma(t):
    return t - dt.timedelta(days=(t.weekday() - 4) % 7)


def denetle(gunler):
    if len(gunler) < 100:
        raise ValueError(f"yalnız {len(gunler)} gün var")
    for g, r in gunler.items():
        eksik = [a for a in ALANLAR if not isinstance(r.get(a), (int, float))]
        if eksik:
            raise ValueError(f"{g}: eksik alan ({', '.join(eksik)})")
        for son in ("tp", "yp", "yp_usd"):
            if abs(r[son] - r["gk_" + son] - r["tk_" + son]) > 0.005 * r[son]:
                raise ValueError(f"{g}: toplam ≠ gerçek + tüzel ({son})")
        if not 100_000 <= r["yp_usd"] <= 600_000 or not 0.15 <= r["yp"] / (r["yp"] + r["tp"]) <= 0.85:
            raise ValueError(f"{g}: akıl dışı düzey (YP {r['yp_usd']:.0f} mn USD)")
    son = dt.date.fromisoformat(max(gunler))
    if son > bugun() or (bugun() - son).days > BAYAT_GUN:
        raise ValueError(f"son gün ileri tarihli ya da bayat ({son:%d.%m.%Y})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gecmis", action="store_true", help="haftalık bültenden 2021'e kadar geçmiş taraması")
    a = ap.parse_args()
    eski = json.loads(CIKTI.read_text(encoding="utf-8"))["gunler"] if CIKTI.exists() else {}
    gunler = {g: dict(r) for g, r in eski.items()}
    print("BDDK günlük ve haftalık mevduat çekiliyor...")
    c = son_cuma(bugun())
    pencereler = [c]
    if a.gecmis:
        while pencereler[-1] > GECMIS_BAS:
            pencereler.append(pencereler[-1] - dt.timedelta(days=91))
    tam = lambda r: all(isinstance(r.get(x), (int, float)) for x in ALANLAR)
    hafta = {g: r for g, r in haftalik_cek(pencereler).items() if tam(r) and g >= GECMIS_BAS.isoformat()}
    gun = {g: r for g, r in gunluk_cek().items() if tam(r)}
    if len(gun) < 3:
        raise ValueError(f"günlük bültenden yalnız {len(gun)} tam gün geldi")
    for g, r in hafta.items():
        gunler[g] = dict(r, k="h")
    for g, r in gun.items():           # günlük bülten haftalığın üstüne yazar (Cuma günleri aynı değer)
        if g in hafta and abs(hafta[g]["yp_usd"] - r["yp_usd"]) > 0.002 * r["yp_usd"]:
            raise ValueError(f"{g}: günlük ve haftalık bülten tutmuyor (YP {r['yp_usd']:.0f} / {hafta[g]['yp_usd']:.0f} mn USD)")
        gunler[g] = dict(r, k="g")
    denetle(gunler)
    if eski and (max(gunler) < max(eski) or len(gunler) < len(eski)):
        raise ValueError("yeni tablo önceki dosyadan geriye gidiyor")
    gecici = CIKTI.with_name("bddk_mevduat.yazim.json")
    gecici.write_text(json.dumps({"birim": "milyon (tp, yp: TL · yp_usd: USD)", "gunler": dict(sorted(gunler.items()))},
                                 ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    gecici.replace(CIKTI)
    g = max(gunler); L = gunler[g]
    print(f"  {len(gunler)} gün ({sum(1 for r in gunler.values() if r.get('k') == 'g')} günlük, kalanı Cuma) → {g}: "
          f"YP mevduat {L['yp_usd'] / 1000:,.1f} mlr USD, YP payı %{100 * L['yp'] / (L['yp'] + L['tp']):.1f}")
    print(f"Kaydedildi: {CIKTI.name}")
    print("BAŞARILI")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"HATA: {e} — dosya YAZILMADI, önceki veri duruyor", file=sys.stderr)
        sys.exit(1)
