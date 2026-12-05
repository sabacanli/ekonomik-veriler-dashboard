#!/usr/bin/env python3
"""Haftanın Veri Özeti'nin (haftalik.html) açıklama defterini DEPO GEÇMİŞİNDEN kurar — ilk kuruluş ve kurtarma aracı.

Olağan akışta gerekmez: site_export.build_haftalik her koşuda defteri (site/data/haftalik.json) kendisi ilerletir.
Bu betik iki durumda kullanılır:
  1. İlk kuruluş: sayfa yayına girerken geçmiş haftalar boş kalmasın.
  2. Kurtarma: haftalik.json kaybolur ya da bozulursa (site_export "önceki dosya bozuk" diye durur).

Nasıl çalışır: site/data altındaki veri paketlerine dokunan commit'ler eskiden yeniye sırayla gezilir; her commit'teki
paketler "o gün koşulmuş gibi" haftalik_veri.kur'dan geçirilir. Bir serinin son dönemi ilk hangi commit'te ilerlemişse
o commit'in günü (Türkiye saati) "siteye giriş günü" olur. --bas gününden önceki son commit taban alınır (kayıt düşmez).

Kullanım:
  python3 haftalik/gecmis_kur.py                 yalnız özet basar, dosyaya dokunmaz
  python3 haftalik/gecmis_kur.py --yaz           site/data/haftalik.json'u yazar
  python3 haftalik/gecmis_kur.py --bas 2026-11-23

--bas bir Pazartesi olmalıdır. Varsayılan 23.11.2026'dır: veri güncellemesi 24.11.2026'dan beri hafta içi her gün
çalışıyor; daha öncesinde yalnız Perşembe–Cuma çalıştığı için "siteye giriş günü" açıklama haftasını tutmayabilir.
Tam geçmiş gerekir (sığ klon olmaz): bulutta değil, yerelde çalıştırılır.
"""
import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))
TR = ZoneInfo("Europe/Istanbul")


def git(*arg):
    return subprocess.run(["git", "-C", str(KOK), *arg], capture_output=True, text=True, check=True).stdout


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--bas", default="2026-11-23", help="defterin başlayacağı Pazartesi (YYYY-AA-GG)")
    ap.add_argument("--yaz", action="store_true", help="site/data/haftalik.json'u yaz")
    a = ap.parse_args()
    bas = dt.date.fromisoformat(a.bas)
    if bas.weekday() != 0:
        sys.exit(f"HATA: --bas bir Pazartesi olmalı ({a.bas} değil)")
    if git("rev-parse", "--is-shallow-repository").strip() == "true":
        sys.exit("HATA: sığ klon — tam depo geçmişi gerekir (yerelde çalıştırın)")

    import site_export as se
    hv = se._haftalik_modul()
    meta = hv.meta_kur(se._at_katalog(), se._AT_SAYFA)
    dosyalar = sorted({m["dosya"] for m in meta if not m.get("ek")} | {"bddk.json"})
    yollar = ["site/data/" + d for d in dosyalar]

    # Paketlere dokunan commit'ler, eskiden yeniye (yazar tarihi: içeriğin üretildiği an)
    satirlar = [s.split() for s in git("log", "--reverse", "--format=%H %at", "--", *yollar).splitlines() if s.strip()]
    commitler = [(h, dt.datetime.fromtimestamp(int(t), TR)) for h, t in satirlar]
    onceki_c = [c for c in commitler if c[1].date() < bas]
    sonraki_c = [c for c in commitler if c[1].date() >= bas]
    if not onceki_c:
        sys.exit(f"HATA: {a.bas} gününden önce veri paketi commit'i yok — taban alınamıyor")
    print(f"taban: {onceki_c[-1][0][:7]} ({onceki_c[-1][1]:%d.%m.%Y %H:%M}) · işlenecek commit: {len(sonraki_c)}")

    blob_onbellek = {}

    def okuyucu(commit):
        agac = {}
        for s in git("ls-tree", commit, "--", *yollar).splitlines():
            bilgi, yol = s.split("\t", 1)
            agac[yol.strip('"')] = bilgi.split()[2]

        def oku(ad):
            b = agac.get("site/data/" + ad)
            if b is None:
                raise FileNotFoundError(f"{ad} bu commit'te yok")
            if b not in blob_onbellek:
                blob_onbellek[b] = json.loads(git("cat-file", "-p", b))
            return blob_onbellek[b]
        return oku

    grup_ad = dict(se._AT_GRUP)
    paket, gun = None, None
    for i, (commit, zaman) in enumerate([onceki_c[-1]] + sonraki_c):
        gun = zaman.date() if gun is None else max(gun, zaman.date())      # saat geriye gitmesin (yeniden sıralanmış commit)
        meta, seriler, ek, _ = se._haftalik_girdi(hv, okuyucu(commit))
        try:
            paket, rapor = hv.kur(meta, seriler, ek, paket, gun, grup_ad, zaman.strftime("%d.%m.%Y %H:%M"))
        except ValueError as e:
            print(f"  ~ {commit[:7]} {zaman:%d.%m %H:%M} atlandı: {e}")
            continue
        if i == 0:
            paket["ilk_hafta"] = bas.isoformat()       # taban commit'i --bas'tan öncedir; defter --bas haftasıyla başlar
        if rapor["yeni"] or rapor["revize"] or rapor["geri"]:
            print(f"  {commit[:7]} {zaman:%d.%m %a %H:%M}  yeni {len(rapor['yeni']):3d}  düzeltme {len(rapor['revize']):2d}" +
                  (f"  GERİ: {'; '.join(rapor['geri'])}" if rapor["geri"] else "") +
                  (f"  [{', '.join(rapor['revize'])}]" if rapor["revize"] else ""))
    if paket is None:
        sys.exit("HATA: hiçbir commit işlenemedi")

    S = paket["seriler"]
    print()
    for h in paket["haftalar"][::-1]:
        kayit = [e for e in paket["aciklanan"] if h["bas"] <= e["g"] <= h["bit"]]
        print(f"== {h['id']}  {h['aralik']}: {len(kayit)} kayıt")
        gunler = {}
        for e in kayit:
            gunler.setdefault(e["g"], []).append(e)
        for g in sorted(gunler):
            adlar = [f"{e['s']}{'*' if e.get('r') else ''}" for e in gunler[g] if S.get(e["s"], {}).get("m")]
            print(f"   {g}: {len(gunler[g])} seri · öne çıkanlar: {', '.join(adlar) or '—'}")
    print("\nözet:", paket["ozet_html"])
    if a.yaz:
        hedef = KOK / "site" / "data" / "haftalik.json"
        hedef.write_text(json.dumps(paket, ensure_ascii=False, allow_nan=False), encoding="utf-8")
        print(f"\nyazıldı: {hedef.relative_to(KOK)} — şimdi site_export.py çalıştırılmalı (bugünkü paketlerle defter ilerler)")
    else:
        print("\n(dosyaya yazılmadı; yazmak için --yaz)")


if __name__ == "__main__":
    main()
