#!/usr/bin/env python3
"""İş akışı kararlarının sınaması — .github/workflows içindeki "hangi koşu ne yapar" mantığı, saat sahtelenerek çalıştırılır.

Neden var (05.12.2026): GitHub zamanlayıcısı bu depoda 20 saate kadar gecikiyor. gundem.yml'deki yedek koşular türünü yalnız
saate bakarak seçtiği için haftalarca yanlış saatte bülten üretip gönderdi ve kimse fark etmedi:
  · Pazar 20:30 yedeği Pazartesi 00:20–02:18'de geldi → Pazartesi bülteni GECE gitti (02.11–30.11.2026, 5 hafta);
  · Salı 09:30 yedeği Çarşamba 06:21'de geldi → bülten 06:23'te gitti (02.12.2026);
  · günlük yedek Pazar 17:14–18:47'de geldi → Haftaya Bakış 19:00'dan önce gitti (15.11, 22.11, 29.11.2026).
Bu betik o adımları dosyadan OLDUĞU GİBİ alır (kopyası tutulmaz), GitHub ifadelerini senaryodaki değerlerle doldurur ve
bash ile çalıştırır; `date` komutu sahtedir. İş akışı dosyası değişirse sınama da yeni hâlini sınar.

Sınananlar:
  A. gundem.yml → "Tür ve yedek koşu kontrolü" + "Bülten modunu belirle": asıl tetik (Cloudflare), yedekler, elle çalıştırma
  B. analiz.yml → "Bugün analiz günü mü?": gece tetiklenen koşu yazı üretmez
  C. Tutarlılık: betikteki cron dizesi ile `on.schedule` listesi aynı; bilinmeyen GitHub ifadesi yok

Kullanım: python3 kontrol/akis_sinama.py        (ağ, anahtar, ek kitaplık gerektirmez; bash ister)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
AKIS = KOK / ".github" / "workflows"
SAYAC, SORUN = [0], []


def sina(kosul, ad, ayrinti=""):
    SAYAC[0] += 1
    if not kosul:
        SORUN.append(ad + (f" — {ayrinti}" if ayrinti else ""))
        print(f"  ✘ {ad}" + (f" — {ayrinti}" if ayrinti else ""))


def adim_betigi(dosya, ad):
    """İş akışı dosyasından adı verilen adımın `run: |` betiği (girintisi atılmış). Bulunamazsa ValueError."""
    satirlar = (AKIS / dosya).read_text(encoding="utf-8").split("\n")
    i = next((k for k, s in enumerate(satirlar) if re.fullmatch(r"\s*- name: " + re.escape(ad) + r"\s*", s)), None)
    if i is None:
        raise ValueError(f"{dosya}: '{ad}' adımı yok")
    adim_girinti = len(satirlar[i]) - len(satirlar[i].lstrip())
    for k in range(i + 1, len(satirlar)):
        s = satirlar[k]
        if s.strip() and len(s) - len(s.lstrip()) <= adim_girinti:
            break                                    # sonraki adım başladı
        m = re.fullmatch(r"(\s*)run: \|\s*", s)
        if m:
            g = len(m.group(1))
            govde = []
            for t in satirlar[k + 1:]:
                if t.strip() and len(t) - len(t.lstrip()) <= g:
                    break
                govde.append(t)
            ic = min(len(t) - len(t.lstrip()) for t in govde if t.strip())
            return "\n".join(t[ic:] for t in govde).rstrip() + "\n"
    raise ValueError(f"{dosya}: '{ad}' adımında 'run: |' yok")


def doldur(betik, degerler):
    """${{ … }} ifadelerini senaryo değerleriyle doldurur. Bilinmeyen ifade kalırsa ValueError (sınama onu da bilmeli)."""
    def yerine(m):
        k = m.group(1).strip()
        if k not in degerler:
            raise ValueError(f"betikte bilinmeyen GitHub ifadesi: {k}")
        return degerler[k]
    return re.sub(r"\$\{\{([^}]*)\}\}", yerine, betik)


SAHTE_DATE = r'''#!/bin/sh
# Sınama için sahte `date`: saat SAHTE_AN'dan (Türkiye saati, ISO) gelir; TZ ve gerçek saat yok sayılır.
exec "$SAHTE_PY" - "$@" <<'PY'
import datetime as dt, os, sys
an = dt.datetime.fromisoformat(os.environ["SAHTE_AN"])
bicim = next((a[1:] for a in sys.argv[1:] if a.startswith("+")), "%a %b %d %H:%M:%S %Y")
print(an.strftime(bicim))
PY
'''


class Ortam:
    """Geçici çalışma klasörü: sahte `date`, sahte python3, site/data/haber altında istenen dosyalar."""

    def __init__(self):
        self.d = Path(tempfile.mkdtemp(prefix="akis_"))
        (self.d / "bin").mkdir()
        (self.d / "bin" / "date").write_text(SAHTE_DATE, encoding="utf-8")
        (self.d / "bin" / "date").chmod(0o755)
        (self.d / "bin" / "python3").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n', encoding="utf-8")
        (self.d / "bin" / "python3").chmod(0o755)

    def kos(self, betik, an, dosyalar=None, ortam=None):
        """betik: doldurulmuş bash metni · an: 'YYYY-AA-GGTSS:DD' (TR) · dosyalar: {göreli yol: içerik}. → (çıkış, çıktılar, metin)"""
        is_ = Path(tempfile.mkdtemp(prefix="kosu_", dir=self.d))
        for yol, icerik in (dosyalar or {}).items():
            p = is_ / yol
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(icerik, encoding="utf-8")
        cikti = is_ / "_github_output"
        cikti.write_text("", encoding="utf-8")
        env = {"PATH": f"{self.d / 'bin'}:/usr/bin:/bin", "SAHTE_AN": an, "SAHTE_PY": sys.executable, "GITHUB_OUTPUT": str(cikti),
               "HOME": str(is_), "LANG": "C.UTF-8", "PYTHONIOENCODING": "utf-8"}
        env.update(ortam or {})
        r = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", betik], cwd=is_, env=env,
                           capture_output=True, text=True, timeout=60)
        out = dict(s.split("=", 1) for s in cikti.read_text(encoding="utf-8").splitlines() if "=" in s)
        return r.returncode, out, r.stdout + r.stderr

    def sil(self):
        shutil.rmtree(self.d, ignore_errors=True)


# ───────────────────────── A. gundem.yml ─────────────────────────

GUNLUK_CRON, HAFTALIK_CRON = "30 6 * * *", "30 17 * * 0"
AI = '{"tarih":"x","mod":"ai","ozet":[]}'
DERLEME = '{"tarih":"x","mod":"derleme","ozet":[]}'


def gundem(O, an, olay, cron="", tur="", bulten="", yeniden="", dosyalar=None):
    """İki adımı sırayla çalıştırır (ikincisi yalnız atla != true ise, iş akışındaki koşulla aynı). → sözlük"""
    kontrol = doldur(adim_betigi("gundem.yml", "Tür ve yedek koşu kontrolü"), {
        "github.event.inputs.tur": tur, "github.event_name": olay, "github.event.schedule": cron,
        "github.event.inputs.yeniden_uret": yeniden})
    kod, out, metin = O.kos(kontrol, an, dosyalar)
    s = {"kod": kod, "metin": metin, **out}
    if kod == 0 and out.get("atla") != "true":
        mod = doldur(adim_betigi("gundem.yml", "Bülten modunu belirle"), {
            "github.event.inputs.bulten": bulten, "github.event_name": olay,
            "steps.kontrol.outputs.tur": out.get("tur", ""), "steps.kontrol.outputs.otomatik": out.get("otomatik", "")})
        kod2, out2, metin2 = O.kos(mod, an)
        s.update({"kod_mod": kod2, "mod": out2.get("mod"), "metin_mod": metin2})
    return s


def bolum_gundem(O):
    gun = lambda t: f"site/data/haber/{t}.json"
    hafta = lambda w: f"site/data/haber/hafta-{w}.json"

    # 1) Asıl tetik (Cloudflare; dakik): tür saatten
    s = gundem(O, "2026-12-08T07:50", "workflow_dispatch", tur="otomatik", bulten="evet")
    sina(s["kod"] == 0 and s.get("tur") == "gunluk" and s.get("otomatik") == "true" and s.get("atla") == "false" and s.get("mod") == "evet",
         "asıl tetik, Salı 07:50 → günlük, bülten gider", str(s))
    s = gundem(O, "2026-12-08T07:50", "workflow_dispatch", tur="gunluk", bulten="evet")
    sina(s.get("tur") == "gunluk" and s.get("atla") == "false" and s.get("mod") == "evet", "asıl tetik (tür gönderen yeni Worker), Salı 07:50", str(s))
    s = gundem(O, "2026-12-06T19:00", "workflow_dispatch", tur="otomatik", bulten="hayir")
    sina(s.get("tur") == "haftalik" and s.get("atla") == "false" and s.get("mod") == "evet",
         "asıl tetik, Pazar 19:00 → haftalık; eski Worker 'bulten=hayir' gönderse de tüm listeye gider", str(s))
    s = gundem(O, "2026-12-06T19:00", "workflow_dispatch", tur="", bulten="")
    sina(s.get("tur") == "haftalik" and s.get("mod") == "evet", "asıl tetik, Pazar 19:00, girdisiz → haftalık + bülten", str(s))
    s = gundem(O, "2026-12-06T07:50", "workflow_dispatch", tur="otomatik", bulten="hayir")
    sina(s.get("tur") == "gunluk" and s.get("atla") == "false" and s.get("mod") == "hayir", "asıl tetik, Pazar 07:50 → günlük, bülten gitmez", str(s))
    s = gundem(O, "2026-12-06T19:00", "workflow_dispatch", tur="otomatik", bulten="hayir", dosyalar={hafta("2026-W49"): AI})
    sina(s.get("tur") == "haftalik" and s.get("atla") == "false", "asıl tetik hazır dosya olsa da çalışır (atlama yalnız yedek içindir)", str(s))

    # 2) YAŞANAN ÜÇ HATA — hepsi "hiçbir şey yapmadan çık" olmalı
    s = gundem(O, "2026-11-30T02:16", "schedule", cron=HAFTALIK_CRON)
    sina(s["kod"] == 0 and s.get("atla") == "true" and "mod" not in s, "HATA 1: haftalık yedek Pazartesi 02:16'da geldi → atlanır (eskiden Pazartesi bülteni gece gidiyordu)", str(s))
    sina("::notice title=Yedek koşu atlandı::" in s["metin"], "atlanan yedek koşu GitHub'da not düşer", s["metin"][-300:])
    s = gundem(O, "2026-12-07T00:18", "schedule", cron=HAFTALIK_CRON, dosyalar={hafta("2026-W49"): AI})
    sina(s.get("atla") == "true", "HATA 1: haftalık yedek Pazartesi 00:18 → atlanır", str(s))
    s = gundem(O, "2026-12-02T06:21", "schedule", cron=GUNLUK_CRON)
    sina(s["kod"] == 0 and s.get("atla") == "true" and "mod" not in s, "HATA 2: günlük yedek Çarşamba 06:21'de geldi → atlanır (eskiden bülten 06:23'te gidiyordu)", str(s))
    s = gundem(O, "2026-11-29T18:47", "schedule", cron=GUNLUK_CRON, dosyalar={gun("2026-11-29"): AI})
    sina(s.get("tur") == "gunluk" and s.get("atla") == "true", "HATA 3: günlük yedek Pazar 18:47 → GÜNLÜK sayılır ve atlanır (eskiden Haftaya Bakış'ı erken gönderiyordu)", str(s))
    s = gundem(O, "2026-11-29T18:47", "schedule", cron=GUNLUK_CRON)
    sina(s.get("tur") == "gunluk" and s.get("atla") == "false" and s.get("mod") == "hayir",
         "günlük yedek Pazar 18:47, o günün gündemi yoksa: günlük gündemi üretir, e-posta göndermez; Haftaya Bakış'a dokunmaz", str(s))

    # 3) Yedekler görevini yerinde yapar
    s = gundem(O, "2026-12-04T18:14", "schedule", cron=GUNLUK_CRON, dosyalar={gun("2026-12-04"): AI})
    sina(s.get("tur") == "gunluk" and s.get("atla") == "true", "günlük yedek, gündem hazırsa atlar", str(s))
    s = gundem(O, "2026-12-08T09:35", "schedule", cron=GUNLUK_CRON)
    sina(s.get("tur") == "gunluk" and s.get("atla") == "false" and s.get("mod") == "evet", "günlük yedek Salı 09:35, gündem yoksa üretir ve gönderir", str(s))
    s = gundem(O, "2026-12-08T09:35", "schedule", cron=GUNLUK_CRON, dosyalar={gun("2026-12-08"): DERLEME})
    sina(s.get("atla") == "false", "günlük yedek: gündem yapay zekâsız üretilmişse yeniden dener", str(s))
    s = gundem(O, "2026-12-05T09:35", "schedule", cron=GUNLUK_CRON)
    sina(s.get("atla") == "false" and s.get("mod") == "hayir", "günlük yedek Cumartesi: üretir, e-posta göndermez", str(s))
    s = gundem(O, "2026-12-06T20:35", "schedule", cron=HAFTALIK_CRON, dosyalar={hafta("2026-W49"): AI})
    sina(s.get("tur") == "haftalik" and s.get("atla") == "true", "haftalık yedek Pazar 20:35, Haftaya Bakış hazırsa atlar", str(s))
    s = gundem(O, "2026-12-06T20:35", "schedule", cron=HAFTALIK_CRON)
    sina(s.get("tur") == "haftalik" and s.get("atla") == "false" and s.get("mod") == "evet", "haftalık yedek Pazar 20:35, dosya yoksa üretir ve gönderir", str(s))
    s = gundem(O, "2026-12-06T20:35", "schedule", cron=HAFTALIK_CRON, dosyalar={hafta("2026-W48"): AI})
    sina(s.get("atla") == "false", "haftalık yedek: GEÇEN haftanın dosyası bu haftayı karşılamaz", str(s))

    # 4) Sınır saatleri (baştaki sıfırlı saatler bash'te sekizlik sayılmamalı: 08, 09)
    for an, cron, beklenen, ad in [
        ("2026-12-08T07:59", GUNLUK_CRON, "true", "günlük yedek 07:59 → atlanır"),
        ("2026-12-08T08:00", GUNLUK_CRON, "false", "günlük yedek 08:00 → çalışır"),
        ("2026-12-08T09:00", GUNLUK_CRON, "false", "günlük yedek 09:00 → çalışır"),
        ("2026-12-08T23:59", GUNLUK_CRON, "false", "günlük yedek 23:59 → çalışır"),
        ("2026-12-09T00:00", GUNLUK_CRON, "true", "günlük yedek 00:00 (ertesi gün) → atlanır"),
        ("2026-12-06T18:59", HAFTALIK_CRON, "true", "haftalık yedek Pazar 18:59 → atlanır"),
        ("2026-12-06T19:00", HAFTALIK_CRON, "false", "haftalık yedek Pazar 19:00 → çalışır"),
        ("2026-12-06T23:59", HAFTALIK_CRON, "false", "haftalık yedek Pazar 23:59 → çalışır"),
        ("2026-12-07T00:00", HAFTALIK_CRON, "true", "haftalık yedek Pazartesi 00:00 → atlanır"),
        ("2026-12-05T20:35", HAFTALIK_CRON, "true", "haftalık yedek Cumartesi 20:35 → atlanır"),
    ]:
        s = gundem(O, an, "schedule", cron=cron)
        sina(s["kod"] == 0 and s.get("atla") == beklenen, ad, str({k: v for k, v in s.items() if "metin" not in k}))

    # 5) Elle çalıştırma: tür ve bülten girdisi aynen uygulanır; "yeniden üret: hayır"
    s = gundem(O, "2026-12-09T14:00", "workflow_dispatch", tur="haftalik", bulten="test")
    sina(s.get("tur") == "haftalik" and s.get("otomatik") == "false" and s.get("mod") == "test", "elle: tür haftalık, bülten test", str(s))
    s = gundem(O, "2026-12-09T03:00", "workflow_dispatch", tur="gunluk", bulten="hayir")
    sina(s.get("tur") == "gunluk" and s.get("atla") == "false" and s.get("mod") == "hayir", "elle çalıştırma gece de çalışır (saat sınırı yalnız yedek içindir)", str(s))
    s = gundem(O, "2026-12-09T10:00", "workflow_dispatch", tur="gunluk", bulten="evet", yeniden="hayir", dosyalar={gun("2026-12-09"): AI})
    sina(s.get("yalniz_gonder") == "true" and s.get("mod") == "evet", "elle 'yeniden üret: hayır' + dosya var → yalnız gönder", str(s))
    s = gundem(O, "2026-12-09T10:00", "workflow_dispatch", tur="gunluk", bulten="evet", yeniden="hayir")
    sina(s.get("yalniz_gonder") == "false" and "::warning::" in s["metin"], "elle 'yeniden üret: hayır' + dosya yok → baştan üretir, uyarır", str(s))
    s = gundem(O, "2026-12-09T10:00", "schedule", cron=GUNLUK_CRON, yeniden="hayir", dosyalar={gun("2026-12-09"): DERLEME})
    sina(s.get("yalniz_gonder") == "false", "yedek koşu 'yalnız gönder' kipine girmez", str(s))

    # 6) Hafta dosyasının adı ISO haftasıdır (yıl sonu: 03.01.2027 Pazar → 2026-W53)
    s = gundem(O, "2027-01-03T20:35", "schedule", cron=HAFTALIK_CRON, dosyalar={hafta("2026-W53"): AI})
    sina(s.get("atla") == "true", "yıl sonu haftası: 03.01.2027 Pazar → hafta-2026-W53.json", str(s))


# ───────────────────────── B. analiz.yml ─────────────────────────

def analiz(O, an, olay, elle="", ayar=None):
    betik = doldur(adim_betigi("analiz.yml", "Bugün analiz günü mü?"), {})
    kod, out, metin = O.kos(betik, an, {"analiz/ayar.json": json.dumps(ayar, ensure_ascii=False)},
                            {"OLAY": olay, "ELLE_TUR": elle, "SINAMA_SIMDI": an + ":00+03:00"})
    return {"kod": kod, "metin": metin, **out}


def bolum_analiz(O):
    import datetime as dt
    ayar = json.loads((KOK / "analiz" / "ayar.json").read_text(encoding="utf-8"))
    ayar = dict(ayar, ozel=[], sinama={}, durdur=[])               # sınama güne bağlı kalmasın: yalnız olağan günler
    turler = ayar["turler"]
    sina(len(turler) >= 1 and all(isinstance(v.get("gun"), int) for v in turler.values()), "analiz/ayar.json: türlerin günü tanımlı", str(turler))

    def gun_bul(isogun):                                           # 2026-12-07 haftasında o gün
        return (dt.date(2026, 12, 7) + dt.timedelta(days=isogun - 1)).isoformat()
    for tur, v in turler.items():
        g = gun_bul(v["gun"])
        s = analiz(O, f"{g}T01:05", "workflow_run", ayar=ayar)
        sina(s["kod"] == 0 and s.get("calis") == "false", f"{tur}: gece 01:05'te biten gündem koşusu yazı ürettirmez", str(s))
        sina("07:30" in s["metin"], f"{tur}: neden çalışmadığı yazılır", s["metin"][-200:])
        s = analiz(O, f"{g}T07:29", "workflow_run", ayar=ayar)
        sina(s.get("calis") == "false", f"{tur}: 07:29 → henüz değil", str(s))
        s = analiz(O, f"{g}T07:30", "workflow_run", ayar=ayar)
        sina(s.get("calis") == "true", f"{tur}: 07:30 → çalışır", str(s))
        s = analiz(O, f"{g}T07:53", "workflow_run", ayar=ayar)
        sina(s["kod"] == 0 and s.get("calis") == "true" and s.get("arg") == "" and s.get("kip") == "", f"{tur}: sabah bülteninden sonra (07:53) yazı üretilir", str(s))
        s = analiz(O, f"{g}T18:15", "workflow_run", ayar=ayar)
        sina(s.get("calis") == "true", f"{tur}: akşamki yedek koşu da tetikler (aynı günün ikinci yazısını uret.py kendisi engeller)", str(s))
        s = analiz(O, f"{g}T02:00", "workflow_dispatch", elle=tur, ayar=ayar)
        sina(s.get("calis") == "true" and s.get("arg") == f"--tur {tur}", f"{tur}: elle çalıştırma gece de çalışır", str(s))
        s = analiz(O, f"{g}T03:00", "push", ayar=ayar)
        sina(s.get("calis") == "true", f"{tur}: ayar.json gönderimi (push) saat sınırına takılmaz", str(s))
    bos = next(d for d in range(1, 8) if d not in {v["gun"] for v in turler.values()})
    s = analiz(O, f"{gun_bul(bos)}T07:53", "workflow_run", ayar=ayar)
    sina(s["kod"] == 0 and s.get("calis") == "false" and "analiz günü değil" in s["metin"], "analiz günü olmayan gün: iş yok", str(s))
    # özel gün ve sınama düğmeleri gece tetikte de çalışmaz, sabah çalışır
    ozel = dict(ayar, ozel=[{"tarih": gun_bul(bos), "tur": next(iter(turler)), "saat": "12:00"}])
    s = analiz(O, f"{gun_bul(bos)}T01:05", "workflow_run", ayar=ozel)
    sina(s.get("calis") == "false", "özel gün: gece tetikte üretilmez", str(s))
    s = analiz(O, f"{gun_bul(bos)}T07:53", "workflow_run", ayar=ozel)
    sina(s.get("calis") == "true" and s.get("arg") == f"--tur {next(iter(turler))}", "özel gün: sabah üretilir", str(s))


# ───────────────────────── C. tutarlılık ─────────────────────────

def bolum_tutarlilik():
    metin = (AKIS / "gundem.yml").read_text(encoding="utf-8")
    cronlar = re.findall(r'^\s*- cron: "([^"]+)"', metin, re.M)
    sina(sorted(cronlar) == sorted([GUNLUK_CRON, HAFTALIK_CRON]), "gundem.yml: iki yedek zamanlayıcı (günlük + haftalık) tanımlı", str(cronlar))
    betik = adim_betigi("gundem.yml", "Tür ve yedek koşu kontrolü")
    karsilastirilan = re.findall(r'github\.event\.schedule \}\}" = "([^"]+)"', betik)
    sina(karsilastirilan == [HAFTALIK_CRON], "betikteki haftalık cron dizesi on.schedule'daki ile aynı (değişirse yedek yanlış tür seçer)", str(karsilastirilan))
    sina("cancel-in-progress: false" in metin, "gundem.yml: süren koşu iptal edilmez")
    # bilinmeyen ifade: doldur() zaten ValueError verir; burada adımların varlığı ayrıca doğrulanır
    for dosya, ad in (("gundem.yml", "Tür ve yedek koşu kontrolü"), ("gundem.yml", "Bülten modunu belirle"), ("analiz.yml", "Bugün analiz günü mü?")):
        try:
            sina(len(adim_betigi(dosya, ad)) > 50, f"{dosya}: '{ad}' adımı okunabiliyor")
        except ValueError as e:
            sina(False, f"{dosya}: '{ad}' adımı okunamadı", str(e))
    analiz_metin = (AKIS / "analiz.yml").read_text(encoding="utf-8")
    sina('workflows: ["Finans Gündemi (günlük)"]' in analiz_metin and re.search(r"^name: Finans Gündemi \(günlük\)$", metin, re.M),
         "analiz.yml'nin beklediği iş akışı adı gundem.yml'nin adıyla aynı")


def main():
    if not shutil.which("bash"):
        print("✘ iş akışı sınaması: bash bulunamadı")
        return 1
    O = Ortam()
    try:
        for ad, bolum in (("gündem", lambda: bolum_gundem(O)), ("analiz", lambda: bolum_analiz(O)), ("tutarlılık", bolum_tutarlilik)):
            once = SAYAC[0]
            try:
                bolum()
            except Exception as e:                    # betik okunamadı / bilinmeyen ifade: sınama çökmek yerine sorun sayar
                sina(False, f"{ad} bölümü çalıştırılamadı", f"{type(e).__name__}: {e}")
            print(f"  {ad}: {SAYAC[0] - once} denetim")
    finally:
        O.sil()
    if SORUN:
        print(f"✘ iş akışı sınaması: {len(SORUN)} sorun ({SAYAC[0]} denetim)")
        return 1
    print(f"✔ iş akışı sınaması: {SAYAC[0]} denetim, sorun yok (Python {sys.version.split()[0]})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
