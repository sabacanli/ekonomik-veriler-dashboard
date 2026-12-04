#!/usr/bin/env python3
"""Veri koşusu durum kaydı — site/data/kosu.json

Neden var (05.12.2026): çekim betikleri "ya hep ya hiç" çalışır — bir kaynak okunamazsa ya da gelen veri denetimden
geçemezse önceki dosya yerinde kalır, koşu yeşil biter. Bu doğru davranıştır ama SESSİZDİR: seri günlerce yerinde sayabilir
(uyarı yalnız Actions günlüğünde kalır; sabah kontrolcüsünün "veriler güncel mi" denetimi başka bir serinin yenilenmesiyle
tatmin olur). Bu dosya üç şeyi kaydeder; sabah kontrolcüsü (kontrol/saglik_kontrol.py → kontrol_kosu) okuyup haber verir:

  cekim  arka arkaya başarısız olan çekim betikleri            (yazan: veri_cek.py)
  paket  üretilemeyen site paketleri — önceki sürümü yayında    (yazan: site_export.main)
  kart   üretilemeyip önceki hâliyle korunan ana sayfa kartları (yazan: site_export.main)

Her kayıt: ilk (ilk başarısızlık), son (son başarısızlık), kosu (arka arkaya kaç koşu), ortam (bulut / yerel), neden.
Bir sonraki başarılı koşuda kayıt silinir. Dosya yalnız durum DEĞİŞİNCE yeniden yazılır: her şey yolundayken içerik
sabittir (boş commit üretmez). Dosya sitede herkese açıktır; "neden" metni bu yüzden temizlenir (yerel yol, uzun
anahtar benzeri dizgi ve yayımlanmaması gereken ibareler çıkarılır, kısaltılır).
"""
import datetime as dt
import json
import os
import re
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
DOSYA = KOK / "site" / "data" / "kosu.json"
BOLUMLER = ("cekim", "paket", "kart")
_YASAK = re.compile(r"aktif\s?bank|albaraka|hsbc", re.I)      # yayımlanmayan ibareler (hata metninde geçerse metin gösterilmez)
_GIZLI_AD = re.compile(r"KEY|TOKEN|SECRET|SIFRE|PASSWORD|ANAHTAR|ALICI", re.I)      # ortam değişkeni adları: değerleri asla yazılmaz


def simdi():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=3)))      # Türkiye saati (bulut koşusu UTC'dedir)


def ortam():
    return "bulut" if os.environ.get("GITHUB_ACTIONS") else "yerel"


def temizle(metin, n=220):
    """Hata metnini herkese açık dosyaya yazılabilir hâle getirir."""
    s = str(metin or "")
    for ad, deger in os.environ.items():      # ortamdaki gizli değerler (API anahtarı, alıcı listesi…) metinde geçiyorsa silinir
        if _GIZLI_AD.search(ad) and len(deger) >= 6:
            s = s.replace(deger, "…")
    s = " ".join(s.split())
    if _YASAK.search(s):
        return "(ayrıntı koşu günlüğünde)"
    for yol in (str(KOK), str(Path.home())):
        s = s.replace(yol, "…")
    s = re.sub(r"/(?:Users|home|private|tmp|var)/[^\s'\":,)]+", "…", s)      # başka makinenin yolları (bulut)
    s = re.sub(r"(?i)\b(key|token|apikey|api_key|sifre|password)=[^&\s'\"]+", r"\1=…", s)      # adres satırındaki anahtar
    s = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "…", s)                           # e-posta adresi
    s = re.sub(r"[A-Za-z0-9_\-]{28,}", "…", s)                                # anahtar / belirteç benzeri uzun dizgiler
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def oku(dosya=None):
    try:
        d = json.loads((dosya or DOSYA).read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            raise ValueError
    except Exception:      # yok ya da bozuk: boş kayıtla başla
        d = {}
    return {b: (d.get(b) if isinstance(d.get(b), dict) else {}) for b in BOLUMLER}


def guncelle(bolum, calisan, basarisiz, dosya=None, an=None):
    """Bir bölümü bu koşunun sonucuyla günceller. calisan: bu koşuda denenen adlar; basarisiz: {ad: neden}.
    Denenip başarılı olanların kaydı silinir, başarısızların sayacı artar, denenmeyenlere dokunulmaz.
    Dosya değiştiyse True döner."""
    assert bolum in BOLUMLER, bolum
    dosya = dosya or DOSYA
    d = oku(dosya)
    onceki = json.dumps(d, ensure_ascii=False, sort_keys=True)
    an = (an or simdi()).strftime("%d.%m.%Y %H:%M")
    b = d[bolum]
    for ad in calisan:
        if ad in basarisiz:
            e = b.get(ad) or {}
            b[ad] = {"ilk": e.get("ilk") or an, "son": an, "kosu": int(e.get("kosu") or 0) + 1, "ortam": ortam(),
                     "neden": temizle(basarisiz[ad])}
        else:
            b.pop(ad, None)
    yeni = json.dumps(d, ensure_ascii=False, sort_keys=True)
    if yeni == onceki and dosya.exists():
        return False
    dosya.write_text(json.dumps(d, ensure_ascii=False, sort_keys=True, indent=1) + "\n", encoding="utf-8")
    return True


if __name__ == "__main__":
    d = oku()
    if not any(d.values()):
        print("Kayıtlı sorun yok.")
    for bolum in BOLUMLER:
        for ad, e in d[bolum].items():
            print(f"{bolum:6s} {ad}: {e.get('kosu')} koşu (ilk {e.get('ilk')}, son {e.get('son')}, {e.get('ortam')}) — {e.get('neden')}")
