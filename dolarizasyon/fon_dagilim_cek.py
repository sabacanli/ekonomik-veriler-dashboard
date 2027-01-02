#!/usr/bin/env python3
"""Fonların döviz ve altın payı — TEFAS portföy dağılımı → dolarizasyon/fon_dagilim.json (günlük toplamlar, milyar TL).

Kaynak: tefas.gov.tr "Fon Verileri → Portföy Dağılımı" sayfasının kullandığı uç (anahtar gerekmez):
    POST /api/funds/dagilimSiraliGetirT  {fonTipi, basTarih, bitTarih, …}  → fon başına gün başına varlık sınıfı yüzdeleri
Fon büyüklükleri bu depodaki arşivden okunur (fon/veri/YYYY/gün.json.gz — fon/fon_cek.py); tutar = yüzde × fon büyüklüğü.
Fon başına dağılım SAKLANMAZ (5 yıl × 2.400 fon × 50 kalem depoyu şişirir): yalnız fon tipi başına günlük toplam yazılır.

Tanım (kullanıcıyla kararlaştırıldı, 23.12.2026) — fonun ADINA değil içinde tuttuğu varlığa bakılır:
  döviz borçlanma : eurotahvil, kamu ve özel sektör dış borçlanma araçları, döviz cinsi/ödemeli iç borçlanma, döviz ve yurt dışı
                    ihraçlı kira sertifikaları, yabancı borçlanma araçları
  döviz mevduat   : mevduat (döviz), katılma hesabı (döviz), döviz
  yabancı hisse   : yabancı hisse senedi, yabancı borsa yatırım fonları, yabancı menkul kıymet
  altın           : kıymetli madenler ve kıymetli maden cinsi mevduat / katılma hesabı / kira sertifikası / borçlanma aracı / BYF
Fon sepeti fonlarının tuttuğu başka fon payları (yyf, byf) içine bakılmaz — TL sayılır (küçük bir eksik sayım).

Çıktı: {"gunler": {"2026-12-18": {"YAT": [toplam, döviz_borç, döviz_mevduat, yabancı_hisse, altın, fon_sayısı], "EMK": […], "BYF": […]}}}

YA HEP YA HİÇ: bir aralığın üç fon tipi eksiksiz inmeden o aralığın hiçbir günü yazılmaz; büyüklük arşivinde olmayan gün atlanır
(sonraki koşuda gelir); dağılımı gelen fonların büyüklüğü o günkü arşiv toplamının %90'ından azsa ya da yüzdeleri 100'e
toplanmayan fon çoksa gün yazılmaz; yazılmış bir gün, daha az fonlu bir yanıtla ezilmez; son gün geriye gitmez.

Kullanım:
    python3 dolarizasyon/fon_dagilim_cek.py                son 12 gün
    python3 dolarizasyon/fon_dagilim_cek.py --bas 2021-12  geçmiş taraması (yazılmış günler atlanır)
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parent
sys.path.insert(0, str(KOK.parent / "fon"))
import fon_cek as F  # noqa: E402

CIKTI = KOK / "fon_dagilim.json"
TIPLER = ("YAT", "EMK", "BYF")
DOVIZ_BORC = ("eut", "kba", "osdb", "ybosb", "kibd", "kksd", "kksyd", "oksyd", "dot", "db", "yba", "ybkb")
DOVIZ_MEVDUAT = ("vmd", "khd", "d")
YABANCI_HISSE = ("yhs", "ybyf", "ymk")
ALTIN = ("km", "kmbyf", "kmkba", "kmkks", "khau", "vmau")
META = ("fonKodu", "fonUnvan", "tarih", "bilFiyat")
PARCA_GUN = 31          # bir istek en çok bir takvim ayı (TEFAS daha uzun aralığı reddeder; çok istek hız sınırına takılır)
EN_AZ_KAPSAMA = 0.90
BAYAT_GUN = 12


def bugun():
    return F.simdi().date()


def oku():
    if not CIKTI.exists():
        return {}
    return json.loads(CIKTI.read_text(encoding="utf-8")).get("gunler", {})


def aralik_cek(bas, son):
    """[bas, son] aralığının günlük toplamları → {gün: {tip: [toplam, borç, mevduat, yhisse, altın, n]}} (yalnız geçerli günler)."""
    ham = {}
    for tip in TIPLER:
        j = F.aralik_istek("dagilimSiraliGetirT", tip, bas, son)      # ay başında henüz işlem günü yoksa boş liste
        L = j.get("resultList") or []
        if j.get("toplamSayi") not in (None, len(L)):
            raise RuntimeError(f"{tip} {bas}→{son}: {j.get('toplamSayi')} kayıttan {len(L)} tanesi geldi")
        for x in L:
            g, kod = (x.get("tarih") or "")[:10], (x.get("fonKodu") or "").strip()
            if len(g) != 10 or not kod or not (bas.isoformat() <= g <= son.isoformat()):
                raise RuntimeError(f"{tip} {bas}→{son}: beklenmeyen kayıt {str(x)[:120]}")
            ham.setdefault(g, {t: {} for t in TIPLER})[tip][kod] = x
    out = {}
    for g, tipler in sorted(ham.items()):
        if not F.gun_yolu(g).exists():
            print(f"  {g}: büyüklük arşivinde yok — atlandı")
            continue
        boyut = F.gun_oku(g)
        satir, gecerli = {}, True
        for tip in TIPLER:
            arsiv = sum((v[1] or 0) for v in boyut.get(tip, {}).values())
            top = borc = mev = yh = alt = 0.0
            n = bozuk = 0
            for kod, x in tipler[tip].items():
                b = (boyut.get(tip, {}).get(kod) or [None, None])[1]
                if not b:
                    continue
                yuzde = sum(v for k, v in x.items() if k not in META and isinstance(v, (int, float)))
                if not 90 <= yuzde <= 110:      # açığa satış / kaldıraç dışında yüzdeler 100'e toplanır
                    bozuk += b
                s = lambda alanlar: sum((x.get(a) or 0) for a in alanlar) * b / 100
                top += b; borc += s(DOVIZ_BORC); mev += s(DOVIZ_MEVDUAT); yh += s(YABANCI_HISSE); alt += s(ALTIN); n += 1
            if n < F.EN_AZ[tip] or not arsiv or top / arsiv < EN_AZ_KAPSAMA or bozuk / top > 0.10:
                print(f"  {g} {tip}: geçersiz (fon {n}, kapsama {top / arsiv if arsiv else 0:.0%}, yüzdesi tutmayan {bozuk / top if top else 0:.0%}) — gün yazılmadı")
                gecerli = False
                break
            satir[tip] = [round(v / 1e9, 3) for v in (top, borc, mev, yh, alt)] + [n]
        if gecerli:
            out[g] = satir
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bas", help="YYYY-AA: bu aydan bugüne geçmiş taraması")
    a = ap.parse_args()
    bg = bugun()
    gunler = oku()
    eski_son, eski_n = (max(gunler) if gunler else None), len(gunler)
    if a.bas:
        y, m = map(int, a.bas.split("-"))
        bas = max(dt.date(y, m, 1), dt.date(bg.year - 5, bg.month, min(bg.day, 28)) + dt.timedelta(days=2))
    else:
        bas = bg - dt.timedelta(days=12)
    print(f"Fon portföy dağılımı çekiliyor (TEFAS) {bas} → {bg}...")
    yeni = degisen = 0
    t = bas
    while t <= bg:
        ay_sonu = (t.replace(day=28) + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)      # istek takvim ayını aşmaz
        son = min(ay_sonu, t + dt.timedelta(days=PARCA_GUN - 1), bg)
        is_gunleri = [t + dt.timedelta(days=i) for i in range((son - t).days + 1) if (t + dt.timedelta(days=i)).weekday() < 5]
        if a.bas and is_gunleri and all(g.isoformat() in gunler or not F.gun_yolu(g.isoformat()).exists() for g in is_gunleri):
            t = son + dt.timedelta(days=1)
            continue
        for g, satir in aralik_cek(t, son).items():
            if g in gunler:
                if gunler[g] == satir:
                    continue
                if any(satir[tip][5] < 0.9 * gunler[g][tip][5] for tip in TIPLER):      # yarım yanıt var olan günü ezmesin
                    continue
                degisen += 1
            else:
                yeni += 1
            gunler[g] = satir
        if a.bas:                                  # uzun taramada ara kayıt (yarıda kesilirse baştan başlamasın)
            yaz(gunler)
            print(f"  … {son} · {len(gunler)} gün")
        t = son + dt.timedelta(days=1)
    if not gunler:
        raise ValueError("hiç geçerli gün yok")
    son_gun = max(gunler)
    if eski_son and (son_gun < eski_son or len(gunler) < eski_n):
        raise ValueError("yeni tablo önceki dosyadan geriye gidiyor")
    if (bg - dt.date.fromisoformat(son_gun)).days > BAYAT_GUN:
        raise ValueError(f"son gün bayat ({son_gun})")
    yaz(gunler)
    Y = gunler[son_gun]["YAT"]
    print(f"  {len(gunler)} gün (yeni {yeni}, değişen {degisen}) → {son_gun}: yatırım fonları {Y[0]:,.0f} mlr TL, "
          f"döviz %{100 * (Y[1] + Y[2] + Y[3]) / Y[0]:.1f}, altın %{100 * Y[4] / Y[0]:.1f}")
    print(f"Kaydedildi: {CIKTI.name}")
    print("BAŞARILI")


def yaz(gunler):
    gecici = CIKTI.with_name("fon_dagilim.yazim.json")
    gecici.write_text(json.dumps({"birim": "milyar TL", "alanlar": ["toplam", "doviz_borc", "doviz_mevduat", "yabanci_hisse", "altin", "fon_sayisi"],
                                  "gunler": dict(sorted(gunler.items()))}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    gecici.replace(CIKTI)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"HATA: {e} — dosya YAZILMADI, önceki veri duruyor", file=sys.stderr)
        sys.exit(1)
