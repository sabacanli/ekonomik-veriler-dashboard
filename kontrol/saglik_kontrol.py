#!/usr/bin/env python3
"""ekordion sağlık kontrolü — otomasyonlar çalıştı mı, site güncel mi?

Sabah kontrolcüsü (Claude zamanlanmış görevi "ekordion-sabah-kontrol") her hafta içi sabah bu betiği çalıştırır; elle de
çalıştırılabilir. Hiçbir şeyi DEĞİŞTİRMEZ (yalnız okur; tek yazdığı dosya kendi durum kaydı kontrol/durum.json).

Neden var: Kasım 2026'da bir haftada dört arıza sessizce oldu — bülten iki gün gitmedi (site yayın adımı düşünce e-posta
atlanıyordu), KAP zamanlayıcısı hiç tetiklenmedi (launchd "Month" tuzağı), KAP kontrolü rapor yükleyip üç gün yayımlayamadı
(home.json çakışması), site yayını iki kez düştü. Hepsi ancak biri bakınca fark edildi.

Baktıkları (pencere = son kontrolden bugüne; ilk çalıştırmada 26 saat, Pazartesi 74 saat):
  1. GitHub Actions koşuları (anahtarsız, herkese açık API): başarısız koşular; her hafta içi sabah bülteni ve Pazar akşamı
     "Haftaya Bakış" koşusu başlamış mı, e-posta adımı başarılı mı; veri güncellemesi (hafta içi her gün) çalışıyor mu.
  2. Canlı site: erişilebilir mi; depodaki son sürümle aynı mı (yayın düşmüşse geride kalır); bugünkü gündem sayfası var mı.
  3. Yerel depo: gönderilmemiş eski commit, yarım kalmış rebase/birleştirme, günlerdir bekleyen değişiklik.
  4. Yerel zamanlanmış işler (launchd): yüklü mü; KAP kontrolü (rapor aylarında) bugün çalıştı mı, günlüğünde uyarı var mı,
     yayın bekleyen ya da doğrulamadan geçemeyen rapor var mı; BDDK haftalık verisi beklenen haftada mı.
  5. Yayındaki verinin içeriği: Carry Trade Monitörü'nün kaynakları okunmuş mu (kontrol_carry); Hazine ihale verisi altı
     senet türünü de içeriyor mu, yerinde sayıyor mu (kontrol_hazine). Düzenleme çizelgesi, analiz yazıları ve abonelik
     denetimleri kendi bölümlerinde anlatılır.
  6. Veri koşusu durum kaydı (site/data/kosu.json; kontrol_kosu): hangi kaynak kaç koşudur çekilemiyor, hangi sayfanın
     paketi üretilemedi (önceki hâliyle yayında), ana sayfada hangi kart yenilenemedi. Düzenleme çizelgesinin kurum
     taramaları da buraya yazılır ("Düzenleme taraması — KURUM").
  7. Bültenin rakam tablosu ve takvimi: Günün Rakamları tablosu yok / eksik gösterge / değişimi boş faiz satırı
     (kontrol_site içinde); elle derlenen takvim tükeniyor mu, ulusal takvim boş mu (kontrol_takvim).
  8. Bülten üretim saatleri (kontrol_bulten_saati): günlük gündem 07:30'dan, Haftaya Bakış Pazar 19:00'dan ÖNCE üretilmiş mi?
     1. madde bunu göremez: asıl koşu sonradan çalışınca e-posta adımı yine "başarılı" görünür (aynı güne ikinci e-posta
     gitmez). 02.11–02.12.2026 arasında dokuz bülten gecikmiş yedek zamanlayıcı yüzünden yanlış saatte gitmiş, fark edilmemişti.
  9. Tarihi yaklaşan ELLE işler (kontrol_elle_isler): kontrol/elle_isler.json'daki vadeli işler (stopaj oranlarının süresi,
     yeni yıl parametreleri, anahtar yenileme…) ve Hazine finansman programının eksik baskıları.
 11. iCloud yedeği (kontrol_yedek; yalnız yerelde): yedek/yedekle.sh'nin son başarılı koşusu 10 günden eski mi.
 10. Sınama takımları (kontrol_sinama): buluttaki "Sınama" iş akışının son koşusu geçti mi (kod her değiştiğinde ve haftada
     bir çalışır; python3 kontrol/sina.py); kaldıysa DÜZELENE KADAR her sabah söylenir; dokuz gündür hiç çalışmadıysa uyarı.

Kullanım:
  python3 kontrol/saglik_kontrol.py              # denetle, raporu yaz, durum kaydını ilerlet
  python3 kontrol/saglik_kontrol.py --kuru       # durum kaydını ilerletme (deneme)
  python3 kontrol/saglik_kontrol.py --geri 168   # pencereyi elle ver (saat) — ör. son bir haftayı yeniden tara
  python3 kontrol/saglik_kontrol.py --json       # makinece okunur çıktı
  python3 kontrol/saglik_kontrol.py --bildir     # sorun varsa masaüstü bildirimi de göster (sabah kontrolcüsü böyle çağırır)
  python3 kontrol/saglik_kontrol.py --bulut --eposta   # bulutta (kontrol.yml): yerel denetimler (depo, launchd, KAP günlüğü)
                                                 # atlanır, durum kaydı yazılmaz; sorun varsa site sahibine e-posta gider
Çıkış kodu: 0 = sorun yok (uyarı olabilir) · 1 = sorun var.
"""
import argparse
import datetime as dt
import glob
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parent.parent
TR = ZoneInfo("Europe/Istanbul")
API = "https://api.github.com/repos/sabacanli/ekonomik-veriler-dashboard"
SITE = "https://ekordion.com.tr"
DURUM = REPO / "kontrol" / "durum.json"
LOG_KAP = Path.home() / "Library" / "Logs" / "ekordion-kap.log"
LOG_BDDK = Path.home() / "Library" / "Logs" / "ekordion-bddk.log"
LAUNCHD = ["com.ekordion.kap", "com.ekordion.bddk"]
YEDEK_DURUM = REPO / "yedek" / "durum.json"                # yedek/yedekle.sh her başarılı iCloud yedeğinde yazar
KAP_AYLARI = (2, 5, 8, 11)            # banka_kap_otomatik.sh yalnız bu aylarda çalışır
VERI_AKISI = ("Veri Güncelleme", "Haftalık Veri Güncelleme")   # 24.11.2026'da adı ve takvimi değişti (hafta içi her gün)
YAYINLAYANLAR = ("Site Yayınla", "Finans Gündemi", "Bankacılık Monitörü") + VERI_AKISI
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
KONTROL_AKISI = "Sabah Kontrolü"                             # .github/workflows/kontrol.yml (bu betiğin bulut koşusu)
SINAMA_AKISI, SINAMA_DOSYA = "Sınama", "sinama.yml"      # .github/workflows/sinama.yml → python kontrol/sina.py
SINAMA_SESSIZ_GUN = 9                                      # haftalık koşu + GitHub zamanlayıcı gecikmesi payı

BULUT = False   # --bulut: GitHub Actions'ta çalışıyor (yerel günlükler, launchd ve çalışma kopyası yok)
bulgular = []   # {"duzey": "sorun" | "uyari" | "bilgi", "baslik": …, "ayrinti": …, "oneri": …}


def ekle(duzey, baslik, ayrinti="", oneri=""):
    bulgular.append({"duzey": duzey, "baslik": baslik, "ayrinti": ayrinti, "oneri": oneri})


def simdi():
    return dt.datetime.now(TR)


def tr_saat(iso):
    return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TR)


def al(url, zaman=30):
    ek = ("&" if "?" in url else "?") + f"x={int(time.time() * 1000)}" if url.startswith(SITE) else ""
    istek = urllib.request.Request(url + ek, headers={"User-Agent": "ekordion-kontrol", "Accept": "application/vnd.github+json",
                                                      "Cache-Control": "no-cache"})
    if url.startswith(API) and os.environ.get("GITHUB_TOKEN"):      # bulutta: koşunun kendi (salt okuma) yetkisi; anahtarsız saatlik sınır
        istek.add_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])      # GitHub sunucularında ortak ve hızla dolar
    with urllib.request.urlopen(istek, timeout=zaman) as r:
        return r.read().decode("utf-8")


def gh(yol):
    """GitHub API (anahtarsız). Geçici ağ hatasında iki kez daha dener: 24.11.2026 sabahı tek bir zaman aşımı yüzünden bülten
    koşusu denetlenememişti. Erişim sınırı (HTTP 403/429) yeniden denenmez."""
    for deneme in range(3):
        try:
            return json.loads(al(API + yol))
        except urllib.error.HTTPError:
            raise
        except Exception:
            if deneme == 2:
                raise
            time.sleep(15 * (deneme + 1))


def git(*args):
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})


def log_satirlari(yol, t0):
    """Günlükteki '[GG.AA.YYYY SS:DD:SS] …' satırlarından t0'dan yeni olanlar: [(zaman, metin)]."""
    out = []
    try:
        metin = yol.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return out
    for s in metin.splitlines():
        m = re.match(r"^\[(\d{2})\.(\d{2})\.(\d{4}) (\d{2}):(\d{2}):(\d{2})\] (.*)$", s)
        if not m:
            continue
        g, a, y, sa, dk, sn = (int(x) for x in m.groups()[:6])
        z = dt.datetime(y, a, g, sa, dk, sn, tzinfo=TR)
        if z >= t0:
            out.append((z, m.group(7)))
    return out


# ───────────────────────────── 1. GitHub Actions ─────────────────────────────
def adimlar(run_id):
    """Koşunun ilk işinin adımları ve hata iletileri: ({adım adı: sonuç}, [ileti])."""
    try:
        isler = gh(f"/actions/runs/{run_id}/jobs")["jobs"]
    except Exception:
        return {}, []
    if not isler:
        return {}, []
    ad = {s["name"]: s["conclusion"] for s in isler[0].get("steps", [])}
    iletiler = []
    try:
        for a in gh(f"/check-runs/{isler[0]['id']}/annotations"):
            if a.get("annotation_level") == "failure":
                iletiler.append((a.get("message") or "").split("\n")[0][:220])
    except Exception:
        pass
    return ad, list(dict.fromkeys(iletiler))[:2]


def kontrol_github(t0, n):
    try:
        # 21.12.2026: tek sayfa (100 koşu) Pazartesi sabahı Cuma'ya yetmedi — yarım saatlik tetikler koşu sayısını artırmıştı,
        # Cuma bülteni listede olmadığı için "koşu hiç başlamadı" diye YANLIŞ alarm gitti. Bakılan dönemin başına kadar sayfalanır.
        kosular, esik = [], t0 - dt.timedelta(hours=12)
        for sayfa in range(1, 9):
            parca = gh(f"/actions/runs?per_page=100&page={sayfa}")["workflow_runs"]
            kosular += parca
            if len(parca) < 100 or tr_saat(parca[-1]["created_at"]) < esik:
                break
        else:
            ekle("uyari", "GitHub koşu listesi bakılan dönemin başına ulaşmadı",
                 f"800 koşu {tr_saat(kosular[-1]['created_at']):%d.%m %H:%M}'e kadar iniyor; daha eski günlerin bülten denetimi eksik olabilir.",
                 "Eski bir günle ilgili 'koşu hiç başlamadı' uyarısı varsa GitHub → Actions'tan gözle doğrulayın.")
    except urllib.error.HTTPError as e:
        ekle("uyari", "GitHub koşuları denetlenemedi", f"GitHub API HTTP {e.code} (saatlik anahtarsız sınır dolmuş olabilir)",
             "Bir saat sonra yeniden çalıştırın.")
        return
    except Exception as e:
        ekle("uyari", "GitHub koşuları denetlenemedi", f"{type(e).__name__}: {str(e)[:120]}", "Ağ bağlantısını kontrol edin.")
        return
    for x in kosular:
        x["_t"] = tr_saat(x["created_at"])
    basarili_yayin = [x["_t"] for x in kosular if x["conclusion"] == "success" and x["name"].startswith(YAYINLAYANLAR)]

    # 1a. bülten beklentileri: hafta içi 07:50 günlük, Pazar 19:00 haftalık (Cloudflare tetiği → workflow_dispatch)
    bulten_tamam = set()   # e-postası gittiği doğrulanan koşu kimlikleri
    gun = max(t0.date(), n.date() - dt.timedelta(days=6))
    while gun <= n.date():
        if gun.weekday() <= 4:
            tur, bas, son, vade = "Günlük bülten", dt.time(7, 30), dt.time(9, 30), dt.time(8, 25)
        elif gun.weekday() == 6:
            tur, bas, son, vade = "Haftaya Bakış bülteni", dt.time(18, 30), dt.time(20, 30), dt.time(19, 35)
        else:
            gun += dt.timedelta(days=1); continue
        vade_z = dt.datetime.combine(gun, vade, tzinfo=TR)
        if vade_z < t0 or vade_z > n:      # önceki kontrolde bakıldı ya da henüz vakti gelmedi
            gun += dt.timedelta(days=1); continue
        ad = f"{gun:%d.%m.%Y} {GUNLER[gun.weekday()]} · {tur}"
        aday = [x for x in kosular if x["name"].startswith("Finans Gündemi") and x["event"] == "workflow_dispatch"
                and x["_t"].date() == gun and bas <= x["_t"].time() <= son]
        if not aday:
            ekle("sorun", f"{ad}: koşu hiç başlamadı",
                 "Cloudflare tetiği GitHub'da koşu başlatmamış (07:50 / Pazar 19:00). Olası neden: Cloudflare Worker durmuş ya da "
                 "GitHub erişim anahtarının (ekordion-gundem-tetik) süresi dolmuş.",
                 "Bülten gönderilmedi. GitHub → Actions → Finans Gündemi (günlük) → Run workflow ile elle başlatılabilir.")
        else:
            x = max(aday, key=lambda k: k["_t"])
            if x["status"] != "completed":
                ekle("bilgi", f"{ad}: koşu sürüyor ({x['_t']:%H:%M} başladı)")
            else:
                ad_son, iletiler = adimlar(x["id"])
                eposta = next((v for k, v in ad_son.items() if "E-posta" in k), None)
                if eposta == "success" and x["conclusion"] == "success":
                    bulten_tamam.add(x["id"])
                    ekle("bilgi", f"{ad}: gönderildi ({x['_t']:%H:%M} koşusu)")
                elif eposta == "success":
                    bulten_tamam.add(x["id"])
                    ekle("uyari", f"{ad}: e-posta gitti ama koşu başarısız bitti",
                         "Başarısız adım: " + ", ".join(k for k, v in ad_son.items() if v == "failure") + (" · " + iletiler[0] if iletiler else ""),
                         "Site yayını düşmüş olabilir; aşağıdaki site denetimine bakın.")
                else:
                    ekle("sorun", f"{ad}: e-posta GÖNDERİLMEDİ",
                         f"Koşu sonucu: {x['conclusion']} · e-posta adımı: {eposta or 'yok'} · başarısız adım: "
                         + (", ".join(k for k, v in ad_son.items() if v == "failure") or "—") + (" · " + iletiler[0] if iletiler else ""),
                         "İstenirse aynı gün: Actions → Finans Gündemi (günlük) → Run workflow → tür gunluk/haftalik, bülten evet, "
                         "gündemi yeniden üret hayir. Kullanıcı istemeden gönderilmez.")
        gun += dt.timedelta(days=1)

    # 1b. penceredeki başarısız koşular (bülten koşuları yukarıda ele alındı)
    sayac = 0
    for x in sorted(kosular, key=lambda k: k["_t"]):
        if x["_t"] < t0 or x["conclusion"] not in ("failure", "timed_out", "startup_failure"):
            continue
        if x["id"] in bulten_tamam:
            continue
        if x["name"].startswith("Finans Gündemi") and x["event"] == "workflow_dispatch":
            continue   # 1a'da raporlandı
        if x["name"] == SINAMA_AKISI:
            continue   # kontrol_sinama raporlar (pencereye değil, son duruma bakar)
        if x["name"] == KONTROL_AKISI:
            continue   # buluttaki kontrolcünün kendisi: sorun bulduğunda kırmızı biter; kendi koşusunu yeniden sorun saymasın
        sonra_duzeldi = any(t > x["_t"] for t in basarili_yayin) if x["name"].startswith(YAYINLAYANLAR) else False
        ad_son, iletiler = adimlar(x["id"]) if sayac < 4 else ({}, [])
        sayac += 1
        ayr = (f"Başarısız adım: {', '.join(k for k, v in ad_son.items() if v == 'failure') or '—'}"
               + (" · " + iletiler[0] if iletiler else ""))
        if x["name"].startswith("Site Yayınla") and sonra_duzeldi:
            ekle("bilgi", f"{x['_t']:%d.%m %H:%M} Site Yayınla koşusu düştü, sonraki yayın başarılı", ayr)
        elif x["name"].startswith("Finans Gündemi") and x["event"] == "schedule" and sonra_duzeldi:
            ekle("bilgi", f"{x['_t']:%d.%m %H:%M} Finans Gündemi yedek koşusu düştü, sonraki yayın başarılı", ayr)
        else:
            ekle("sorun", f"{x['_t']:%d.%m %H:%M} {x['name']} koşusu başarısız ({x['conclusion']})", ayr,
                 "Sonraki koşu da düşerse nedenine bakılmalı; ayrıntı: GitHub → Actions.")

    # 1b'. iptal edilen koşular. Yayın yapan iş akışları aynı sırayı ("pages") paylaşır; 04.12.2026'da bir site gönderimi,
    # o sırada çalışan (saatlerce gecikmiş) veri güncellemesini iptal etti ve hiçbir denetim bunu görmedi. Site Yayınla
    # artık çalışan koşuyu iptal etmiyor, ama sırada BEKLEYEN koşunun yerini yeni gelen alabilir (GitHub kuralı).
    # Site Yayınla'nın kendi iptalleri olağandır (ardından gelen gönderim aynı işi yapar); bülten koşuları 1a'da raporlanır.
    for x in sorted(kosular, key=lambda k: k["_t"]):
        if x["_t"] < t0 or x["conclusion"] != "cancelled" or x["name"].startswith("Site Yayınla") or x["name"] == KONTROL_AKISI:
            continue
        if x["name"].startswith("Finans Gündemi") and x["event"] == "workflow_dispatch":
            continue
        telafi = [y["_t"] for y in kosular if y["name"] == x["name"] and y["conclusion"] == "success" and y["_t"] > x["_t"]]
        if telafi:
            ekle("bilgi", f"{x['_t']:%d.%m %H:%M} {x['name']} koşusu iptal olmuştu, {min(telafi):%d.%m %H:%M} koşusu başarılı")
        else:
            ekle("uyari", f"{x['_t']:%d.%m %H:%M} {x['name']} koşusu iptal oldu",
                 "Aynı anda başlayan başka bir yayın koşusu sırayı almış olabilir; bu koşunun işi yapılmadı.",
                 "Sonraki zamanlanmış koşu telafi eder. Beklenmeyecekse: GitHub → Actions → ilgili iş akışı → Run workflow.")

    # 1c. veri güncellemesi koşuları: yalnız bilgi (tazelik kontrol_site içinde, depodaki veri dosyalarından ölçülür)
    hv = [x for x in kosular if x["name"].startswith(VERI_AKISI) and x["conclusion"] == "success"]
    if hv:
        son = max(hv, key=lambda k: k["_t"])
        ekle("bilgi", f"Veri güncellemesi: son başarılı bulut koşusu {son['_t']:%d.%m %H:%M}")


# ───────────────────────────── 1d. Sınama takımları ─────────────────────────────
def sinama_bulgusu(kosular, n):
    """Sınama iş akışının koşularından tek bulgu (ağsız, saf): (düzey, başlık, ayrıntı, öneri, kalan koşu | None).
    Pencereye değil SON DURUMA bakar: takım kaldıysa düzelene kadar her sabah söylenir."""
    biten = [x for x in kosular if x.get("status") == "completed" and x.get("conclusion") in ("success", "failure", "timed_out", "startup_failure")]
    if not biten:
        return ("uyari", "Sınama iş akışı henüz hiç çalışmamış", "Kod değişikliklerini bulutta sınayan koşu görünmüyor.",
                "GitHub → Actions → Sınama → Run workflow ile bir kez başlatılabilir.", None)
    son = max(biten, key=lambda x: x["created_at"])
    z = tr_saat(son["created_at"])
    if son["conclusion"] != "success":
        neden = ("Kod değişmeden, haftalık koşuda kaldı: buluttaki bir kitaplığın yeni sürümü davranışı değiştirmiş olabilir."
                 if son.get("event") == "schedule" else "Son gönderilen kod değişikliğinden sonra kaldı.")
        return ("sorun", f"Sınama takımı kalmış durumda (son koşu {z:%d.%m %H:%M})", neden,
                "Kalan denetim, canlıdaki bir akışın da bozulmuş olabileceğini gösterir; neden bulunmadan yeni değişiklik gönderilmemeli. "
                "Bu oturumda 'sınamalar neden kaldı' denebilir (yerelde aynı denetim: python3 kontrol/sina.py).", son)
    yas = (n - z).days
    if yas > SINAMA_SESSIZ_GUN:
        return ("uyari", f"Sınama {yas} gündür çalışmadı (son koşu {z:%d.%m.%Y})",
                "Haftalık koşu da gelmemiş: iş akışı kapatılmış ya da GitHub zamanlayıcısı durmuş olabilir.",
                "GitHub → Actions → Sınama → Run workflow ile başlatılabilir.", None)
    return ("bilgi", f"Sınama: son koşu {z:%d.%m %H:%M} geçti", "", "", None)


def kontrol_sinama(n):
    try:
        kosular = gh(f"/actions/workflows/{SINAMA_DOSYA}/runs?per_page=15")["workflow_runs"]
    except urllib.error.HTTPError as e:
        if e.code == 404:
            ekle("uyari", "Sınama iş akışı GitHub'da bulunamadı", f".github/workflows/{SINAMA_DOSYA} silinmiş ya da adı değişmiş olabilir.",
                 "Kod değişiklikleri bulutta sınanmıyor; bu oturumda 'sınama iş akışı neden yok' denebilir.")
        else:
            ekle("uyari", "Sınama koşuları denetlenemedi", f"GitHub API HTTP {e.code} (saatlik anahtarsız sınır dolmuş olabilir)", "Bir saat sonra yeniden çalıştırın.")
        return
    except Exception as e:
        ekle("uyari", "Sınama koşuları denetlenemedi", f"{type(e).__name__}: {str(e)[:120]}", "Bir saat sonra yeniden çalıştırın.")
        return
    duzey, baslik, ayrinti, oneri, kalan = sinama_bulgusu(kosular, n)
    if kalan is not None:
        ad_son, iletiler = adimlar(kalan["id"])
        ek = [f"Başarısız adım: {', '.join(k for k, v in ad_son.items() if v == 'failure')}"] if any(v == "failure" for v in ad_son.values()) else []
        ayrinti = " · ".join([ayrinti] + ek + iletiler[:1])
    ekle(duzey, baslik, ayrinti, oneri)


# ───────────────────────────── 2. Canlı site ─────────────────────────────
def kontrol_site(n):
    cek = git("fetch", "-q", "origin", "main")
    if cek.returncode != 0:
        ekle("uyari", "Depo güncellenemedi (git fetch)", (cek.stderr or cek.stdout).strip()[:160])
    canli, hata = None, None
    for deneme in range(4):   # yayın geçişi sırasında anlık 503 görülebiliyor (24.11.2026) → bir dakikaya yayılan dört deneme
        try:
            canli = json.loads(al(f"{SITE}/data/home.json")); break
        except Exception as e:
            hata = e
            time.sleep(20)
    if canli is None:
        ekle("sorun", "Canlı siteye erişilemiyor", f"{SITE}/data/home.json → {type(hata).__name__}: {str(hata)[:100]} (dört denemede)",
             "Birkaç dakika sonra yeniden denenmeli; sürerse GitHub Pages / Cloudflare durumu kontrol edilmeli.")
        return
    depo = git("show", "origin/main:site/data/home.json")
    try:
        depo_j = json.loads(depo.stdout)
    except Exception:
        depo_j = None
    if depo_j is not None and depo_j != canli:
        son_commit = git("log", "-1", "--format=%ct|%s", "origin/main", "--", "site").stdout.strip()
        ct, _, konu = son_commit.partition("|")
        yas_dk = (time.time() - int(ct)) / 60 if ct.isdigit() else 0
        if yas_dk > 25:
            ekle("sorun", "Canlı site depodaki son sürümün gerisinde",
                 f"Depodaki son site değişikliği {yas_dk / 60:.1f} saat önce ({konu[:70]}), canlı sitede yok — yayın adımı düşmüş olabilir.",
                 "Bir sonraki yayın (herhangi bir push ya da sabah bülteni) siteyi günceller; hemen gerekiyorsa Actions → Site Yayınla → Run workflow.")
        else:
            ekle("bilgi", f"Site yayını sürüyor olabilir (son değişiklik {yas_dk:.0f} dk önce)")
    else:
        ekle("bilgi", "Canlı site depodaki son sürümle aynı")
    # Veri tazeliği: günlük serilerin (rezerv, para politikası) depodaki son güncellenmesi — bulut koşusu da yerel güncelleme de sayılır.
    # Hafta içi her gün iki koşu beklenir; son güncelleme 30 saati (Pazartesi 80, Salı öğlene kadar 54 saati) aşarsa uyarı, iki katını aşarsa sorun.
    ct = git("log", "-1", "--format=%ct", "origin/main", "--", "site/data/rezerv.json", "site/data/tcmb_faiz.json").stdout.strip()
    if ct.isdigit() and n.weekday() <= 4:
        yas = (time.time() - int(ct)) / 3600
        sinir = 80 if n.weekday() == 0 else (54 if n.weekday() == 1 and n.time() < dt.time(12) else 30)
        zaman = dt.datetime.fromtimestamp(int(ct), TR)
        if yas > 2 * sinir:
            ekle("sorun", f"Veriler {yas / 24:.1f} gündür güncellenmedi", f"Rezerv ve para politikası verilerinin son güncellenmesi {zaman:%d.%m.%Y %H:%M}. Günlük seriler geride kalıyor.",
                 "GitHub zamanlayıcısı durmuş olabilir. Bu oturumda 'verileri güncelle' denebilir ya da Actions → Veri Güncelleme → Run workflow.")
        elif yas > sinir:
            ekle("uyari", f"Veriler {yas:.0f} saattir güncellenmedi", f"Son güncelleme {zaman:%d.%m.%Y %H:%M} (GitHub zamanlayıcısı gecikmiş olabilir).")
        else:
            ekle("bilgi", f"Veriler güncel: son güncelleme {zaman:%d.%m %H:%M}")
    # Politika faizi günlük seriden mi geliyor? Yedek (BIS aylık) ~1 ay gecikmelidir: 22.10.2026 indirimi sitede
    # 24.11.2026'ya kadar görünmemişti. Çekim betiği yedeğe düştüyse (seri çekilemedi ya da BIS ile tutmadı) haber ver.
    try:
        pf = json.loads(git("show", "origin/main:site/data/tcmb_faiz.json").stdout)["son"]
        if pf.get("politika_kaynak") == "aylik":
            ekle("uyari", "Politika faizi gecikmeli aylık seriden geliyor",
                 f"Sitede %{pf.get('politika')} görünüyor; günlük seri (TCMB 1 haftalık kotasyon) kullanılamamış — faiz kararı siteye ~1 ay geç yansır.",
                 "Veri güncelleme günlüğünde '~ politika faizi' satırına bakılmalı (seri çekilemedi mi, BIS ile mi tutmadı).")
    except Exception:
        pass
    if n.weekday() <= 4 and n.time() >= dt.time(8, 25):
        try:
            g = json.loads(al(f"{SITE}/data/haber/{n:%Y-%m-%d}.json"))
            if g.get("mod") != "ai":
                ekle("uyari", "Bugünkü gündem Claude seçkisi olmadan üretilmiş", f"mod = {g.get('mod')!r} (anahtar kelime süzgeci)",
                     "ANTHROPIC_API_KEY secret'ı ya da model adı (HABER_MODEL) kontrol edilmeli.")
            # Günün Rakamları (05.12.2026): rakamlar çekilemezse tablo bültene hiç konmaz, bir gösterge alınamazsa tablonun
            # altına not düşülür, atlanan koşudan sonra tahvil değişimi boş bırakılır — okur görür, burada da söylenir.
            pz = g.get("piyasa") or {}
            if not pz.get("satirlar"):
                ekle("uyari", "Bugünkü bültende Günün Rakamları tablosu yok",
                     "Rakamlar bu sabah çekilememiş; dünün rakamları bugünkü gibi gönderilmedi.",
                     "Kaynak (TradingView) geçici olarak yanıt vermemiş olabilir. Yarın da sürerse bu oturumda 'günün rakamları neden gelmiyor' denebilir.")
            else:
                if pz.get("eksik"):
                    ekle("uyari", f"Bugünkü Günün Rakamları tablosunda {len(pz['eksik'])} gösterge eksik",
                         ", ".join(str(x) for x in pz["eksik"])[:220] + " — tablonun altına not düşüldü.",
                         "Tek seferlikse kendiliğinden düzelir; aynı gösterge birkaç gün gelmezse kaynak sembolü değişmiş olabilir.")
                bos = [s.get("ad", "?") for s in pz["satirlar"] if s.get("tur") == "faiz" and s.get("degisim") is None]
                if bos:
                    ekle("uyari", f"Günün Rakamları: {len(bos)} faiz satırında değişim yazılamadı (tabloda “—”)", ", ".join(bos)[:200],
                         "Önceki günün kapanışı deftere yazılmamış (o sabah koşu yapılmamış ya da gösterge alınamamış). Bir gün sonra kendiliğinden düzelir.")
        except urllib.error.HTTPError as e:
            ekle("sorun", "Bugünkü gündem sayfası canlı sitede yok", f"{SITE}/data/haber/{n:%Y-%m-%d}.json → HTTP {e.code}",
                 "Sabah koşusu gündemi üretememiş ya da site yayını düşmüş; yukarıdaki bülten satırına bakın.")
        except Exception as e:
            ekle("uyari", "Bugünkü gündem sayfası okunamadı", f"{type(e).__name__}: {str(e)[:100]}")


# ───────────────────────────── 3. Yerel depo ─────────────────────────────
def kontrol_depo(n):
    dal = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if dal != "main":
        ekle("uyari", f"Yerel depo 'main' dalında değil ({dal})", "", "Otomatik yayınlar main dalını bekler.")
    gitdir = REPO / ".git"
    if any((gitdir / d).exists() for d in ("rebase-merge", "rebase-apply", "MERGE_HEAD")):
        ekle("sorun", "Yerel depoda yarım kalmış rebase / birleştirme var", "Otomatik yayınlar bu durumda çalışamaz.",
             "Bir Claude oturumunda 'depodaki yarım rebase'i temizle' denmeli.")
    ileri = git("rev-list", "--count", "origin/main..HEAD").stdout.strip()
    if ileri.isdigit() and int(ileri) > 0:
        zamanlar = [int(t) for t in git("log", "--format=%ct", "origin/main..HEAD").stdout.split() if t.isdigit()]
        en_eski = (time.time() - min(zamanlar)) / 3600 if zamanlar else 0
        konular = git("log", "--format=%s", "origin/main..HEAD").stdout.strip().splitlines()[:3]
        if en_eski > 2:
            ekle("sorun", f"Yerelde gönderilmemiş {ileri} commit var (en eskisi {en_eski:.0f} saat önce)",
                 " · ".join(k[:70] for k in konular), "Site bu değişiklikleri görmüyor; push edilmeli (çakışma varsa nedenine bakılmalı).")
        else:
            ekle("bilgi", f"Yerelde henüz gönderilmemiş {ileri} yeni commit var (çalışma sürüyor olabilir)")
    degisen = [s[3:].strip().strip('"') for s in git("status", "--porcelain").stdout.splitlines() if s[:2].strip() and not s.startswith("??")]
    eski = []
    for f in degisen:
        try:
            if time.time() - (REPO / f).stat().st_mtime > 86400:
                eski.append(f)
        except OSError:
            pass
    if eski:
        ekle("uyari", f"Depoda bir günden eski, kaydedilmemiş {len(eski)} değişiklik var", ", ".join(eski[:5]),
             "Yarım kalmış bir iş olabilir; bir Claude oturumunda bakılmalı.")


# ───────────────────────────── 4. Yerel zamanlanmış işler ─────────────────────────────
def kontrol_launchd():
    uid = os.getuid()
    for etiket in LAUNCHD:
        r = subprocess.run(["launchctl", "print", f"gui/{uid}/{etiket}"], capture_output=True, text=True)
        if r.returncode != 0:
            ekle("sorun", f"Zamanlayıcı yüklü değil: {etiket}", "launchd bu işi tanımıyor; zamanında çalışmaz.",
                 f"launchctl bootstrap gui/{uid} ~/Library/LaunchAgents/{etiket}.plist")


def kontrol_yedek(n):
    """iCloud yedeği (19.12.2026): yedek/yedekle.sh GitHub'da olmayan dosyaları (banka veritabanı, KAP PDF'leri, bellek
    notları…) ve deponun tam kopyasını haftada bir iCloud Drive'a kopyalar. Bilgisayarın başka yedeği yok; yedek sessizce
    durursa (iCloud izni, dolu disk, kaynak klasörün taşınması) fark edilmesi gerekir."""
    try:
        son = dt.datetime.fromisoformat(json.loads(YEDEK_DURUM.read_text(encoding="utf-8"))["son_basari"])
    except Exception:
        ekle("uyari", "iCloud yedeği hiç alınmamış görünüyor", f"Durum kaydı yok ya da okunamıyor ({YEDEK_DURUM.name}).",
             "Elle: zsh yedek/yedekle.sh --simdi · Claude zamanlanmış görevi: ekordion-yedek")
        return
    gun = (n.replace(tzinfo=None) - son).days
    if gun > 10:
        ekle("sorun" if gun > 21 else "uyari", f"iCloud yedeği {gun} gündür alınamıyor",
             f"Son başarılı yedek {son:%d.%m.%Y %H:%M}; haftada bir alınması gerekir.",
             "Zamanlanmış görev: ekordion-yedek (Claude uygulaması açıkken çalışır) · elle: zsh yedek/yedekle.sh --simdi")


def kap_kok():
    adaylar = glob.glob(str(Path.home() / "cowork" / "*" / "PDF_ISLENDI" / "kap"))
    return Path(adaylar[0]) if adaylar else None


def kontrol_kap(t0, n):
    satirlar = log_satirlari(LOG_KAP, t0)
    if n.month in KAP_AYLARI and n.time() >= dt.time(9, 20):
        bugun_var = lambda: any(z.date() == n.date() for z, _ in log_satirlari(LOG_KAP, dt.datetime.combine(n.date(), dt.time(0), tzinfo=TR)))
        bekle = 0
        while not bugun_var() and Path("/tmp/ekordion-kap.kilit").exists() and bekle < 240:   # koşu şu an sürüyor olabilir
            time.sleep(15); bekle += 15
        if not bugun_var():
            ekle("sorun", "KAP otomatik kontrolü bugün çalışmadı",
                 f"Rapor ayındayız ({n:%m}. ay); günlükte bugüne ait satır yok ({LOG_KAP}).",
                 "Elle başlatma: launchctl kickstart gui/$(id -u)/com.ekordion.kap · zamanlayıcı ayarı kontrol edilmeli.")
        else:
            satirlar = log_satirlari(LOG_KAP, t0)
    for z, m in satirlar:
        if m.startswith("YÜKLENDİ"):
            ekle("bilgi", f"KAP: yeni rapor yüklendi — {m[10:].split(' · ')[0]} ({z:%d.%m %H:%M})")
    uyarilar = [(z, m) for z, m in satirlar if re.search(r"UYARI|HATA|SORUNLU|SURE ASIMI|Traceback|Error", m)]
    kok = kap_kok()
    bekliyor = bool(kok and (kok / ".yayin_bekliyor").exists())
    if bekliyor:
        ekle("sorun", "KAP: yüklenen rapor siteye gönderilemedi (yayın bekliyor)",
             "; ".join(f"{z:%d.%m %H:%M} {m[:110]}" for z, m in uyarilar[-2:]) or "kap/.yayin_bekliyor işareti duruyor",
             "Yeniden deneme: zsh banka_kap_otomatik.sh (rapor ayı dışında KAP_ZORLA=1 ile). Yine olmazsa yayın adımına bakılmalı.")
    elif uyarilar:
        ekle("uyari", f"KAP günlüğünde {len(uyarilar)} uyarı satırı", "; ".join(f"{z:%d.%m %H:%M} {m[:110]}" for z, m in uyarilar[-3:]))
    if kok and (kok / "durum.json").exists():
        try:
            sorunlu = json.loads((kok / "durum.json").read_text(encoding="utf-8")).get("sorunlu", {})
        except Exception:
            sorunlu = {}
        if sorunlu:
            ekle("uyari", f"KAP: doğrulamadan geçemeyen {len(sorunlu)} rapor bekliyor",
                 "; ".join(f"{k.replace('|', ' ')} — {str(v.get('neden', ''))[:70]} ({v.get('tarih', '')})" for k, v in list(sorunlu.items())[:4]),
                 "Bu raporlar veritabanına yazılmadı; okuyucunun rapor düzenine uyarlanması gerekir (bir Claude oturumunda).")


def kontrol_bddk(t0, n):
    r = subprocess.run([sys.executable, "bddk_hafta.py", "--durum"], cwd=REPO, capture_output=True, text=True)
    durum = (r.stdout or "").strip().splitlines()[-1] if (r.stdout or "").strip() else ""
    m = re.match(r"(GUNCEL|EKSIK) beklenen=(\S+) yayinda=(\S+)", durum)
    satirlar = log_satirlari(LOG_BDDK, t0)
    if not m:
        ekle("uyari", "BDDK haftalık veri durumu okunamadı", (durum or r.stderr or "")[:160])
        return
    if m.group(1) == "GUNCEL":
        ekle("bilgi", f"BDDK haftalık verisi güncel (hafta {m.group(3)})")
        return
    tum = log_satirlari(LOG_BDDK, n - dt.timedelta(minutes=50))
    suruyor = bool(tum) and any("başladı" in x for _, x in tum) and not any(x.startswith("Bitti") for _, x in tum[-3:])
    ayr = f"Beklenen hafta {m.group(2)}, yayında {m.group(3)}."
    hatalar = [x for _, x in satirlar if re.search(r"HATA|SURE ASIMI", x)]
    if n.weekday() == 4 or (n.weekday() == 5):
        ekle("bilgi", "BDDK haftalık verisi henüz yeni haftada değil (olağan: bülten Perşembe akşamı–Cuma öğleden sonra çıkar; "
                      "denemeler Cuma 09:30/13:30/17:30, Cumartesi 10:30, Pazartesi 09:30)", ayr)
    elif suruyor:
        ekle("bilgi", "BDDK çekimi şu an sürüyor", ayr)
    elif n.weekday() == 0 and n.time() < dt.time(10, 10):
        ekle("bilgi", "BDDK verisi eksik; Pazartesi 09:30 denemesi bekleniyor", ayr)
    else:
        ekle("sorun", "BDDK haftalık verisi beklenen haftayı içermiyor", ayr + (" Günlükte: " + "; ".join(h[:90] for h in hatalar[-2:]) if hatalar else ""),
             "Beş otomatik deneme de tutmamış. Elle: zsh bddk_otomatik.sh (Chrome penceresi açılır). BDDK yayımlamadıysa beklenir.")


# ───────────────────────────── Düzenleme Zaman Çizelgesi ─────────────────────────────
def kontrol_duzenleme(n):
    """Düzenleme çizelgesi (28.11.2026): bulut koşusu yeni TCMB/BDDK/SPK duyurularını Claude ile özetler.
    Üç sessiz arıza yolu var: (1) sisteme ait sorun → duzenleme/durum.json; (2) otomatik denetimden geçemeyen
    özet yayımlanmaz → duzenleme/bekleyen.json; (3) duyuru günlerdir hiç karara bağlanmamış (adım çalışmıyor)."""
    def depodan(yol):
        r = git("show", f"origin/main:{yol}")
        return r.stdout if r.returncode == 0 else None
    ham = depodan("duzenleme/dizin.json")
    if ham is None:
        return                                    # çizelge henüz yayımlanmamış
    durum = depodan("duzenleme/durum.json")
    if durum:
        try:
            ekle("sorun", "Düzenleme çizelgesi güncellenemiyor", json.loads(durum).get("sorun", "")[:200],
                 "Bulut koşusu yeni duyuruları işleyemiyor (çoğunlukla API anahtarı ya da model adı). Bu oturumda 'düzenleme çizelgesine bak' denebilir.")
        except Exception:
            pass
    bek = []
    try:
        bek = json.loads(depodan("duzenleme/bekleyen.json") or "[]")
    except Exception:
        pass
    if bek:
        ekle("uyari", f"Düzenleme çizelgesinde {len(bek)} duyuru elle bakılmayı bekliyor (yayımlanmadı)",
             "; ".join(f"{b.get('tarih')} {b.get('kurum')} — {str(b.get('baslik'))[:60]}" for b in bek[:3]) + (" …" if len(bek) > 3 else ""),
             "Otomatik özet kaynak metinle tutmadı ya da belge okunamadı. Bu oturumda 'bekleyen düzenlemelere bak' denebilir.")
    # karara bağlanmamış eski duyuru var mı? (2 günden eski, 45 günden yeni)
    sys.path.insert(0, str(REPO / "duzenleme"))
    import ortak as DZ
    dizin = json.loads(ham)
    karar = {b.get("id") for b in bek}
    for yol in git("ls-tree", "--name-only", "origin/main", "duzenleme/olaylar/").stdout.split():
        try:
            v = json.loads(depodan(yol) or "{}")
        except Exception:
            continue
        for o in v.get("olaylar", []):
            karar.update(o.get("kaynak", []))
        karar.update(e.get("id") for e in v.get("elenen", []))
    alt, ust = (n - dt.timedelta(days=45)).strftime("%Y-%m-%d"), (n - dt.timedelta(days=2)).strftime("%Y-%m-%d")
    acik = [k for k in dizin if alt <= (k.get("tarih") or "") <= ust and k["id"] not in karar and not DZ.baslik_eler_mi(k)]
    if acik:
        ekle("uyari" if not durum else "bilgi", f"Düzenleme çizelgesinde {len(acik)} duyuru günlerdir işlenmedi",
             "; ".join(f"{k.get('tarih')} {k['kurum']} — {k['baslik'][:60]}" for k in acik[:3]) + (" …" if len(acik) > 3 else ""),
             "Veri Güncelleme koşusundaki 'Düzenleme çizelgesini güncelle' adımına bakılmalı.")
    # PPK karar metinleri (ppk-metin.html, 29.11.2026): dizindeki faiz kararı duyurusu sayfanın verisine de girmiş olmalı
    try:
        pm = {t["id"] for t in json.loads(depodan("site/data/ppk_metin.json") or "{}").get("toplantilar", [])}
        eksik = [k for k in dizin if k.get("kurum") == "TCMB" and (k.get("tarih") or "") <= ust and k["id"] not in pm and (k.get("baslik") or "").strip()
                 in ("Faiz Oranlarına İlişkin Basın Duyurusu", "Para Politikası Kurulu Ara Toplantı Kararı")]
        if pm and eksik:
            ekle("uyari", f"PPK karar metni sayfasında {len(eksik)} toplantı eksik", ", ".join(k.get("tarih") or "?" for k in eksik[-3:]),
                 "Veri Güncelleme koşusundaki 'PPK karar metinlerini güncelle' adımına bakılmalı.")
    except Exception:
        pass
    # Piyasa Defteri (piyasa-defteri.html, 29.11.2026): sabah bülteni koşusu bir önceki iş gününün kapanışlarını ekler
    try:
        pd_ = json.loads(depodan("site/data/piyasa_defter.json") or "{}")
        if pd_.get("gunler"):
            son_gun = dt.date.fromisoformat(pd_["gunler"][-1])
            beklenen = n.date() - dt.timedelta(days=1)
            while beklenen.weekday() >= 5:
                beklenen -= dt.timedelta(days=1)
            if (beklenen - son_gun).days > 1:          # bir iş günü gecikme olağan (kapanış ertesi sabah kesinleşir)
                ekle("uyari", "Piyasa Defteri güncellenmiyor", f"Defterdeki son gün {son_gun:%d.%m.%Y}; beklenen en az {beklenen:%d.%m.%Y}.",
                     "Finans Gündemi koşusundaki 'Haberleri topla' adımında piyasa/defter.py satırına bakılmalı.")
    except Exception:
        pass
    son = max((k.get("tarih") or "" for k in dizin), default="")
    if not durum and not bek and not acik:
        ekle("bilgi", f"Düzenleme çizelgesi güncel (dizindeki son duyuru {son[8:10]}.{son[5:7]}.{son[:4]})")


# ───────────────────────────── Kredi büyümesinde kur sepeti ─────────────────────────────
def kontrol_kredi_kur(n):
    """Kredi büyümesi (23.12.2026): kur etkisi yarı dolar yarı euro sepetiyle ayıklanır; euro kuru tcmb faiz/eur_fetch.py ile
    çekilir. Dosya depoda yoksa site_export yalnız dolarla hesaplar ve pakete "kredi_kur": "usd" yazar — rakam o zaman
    euro/dolar paritesindeki hareketi kredi büyümesi gibi sayar (eski hata). Bu denetim onu söyler."""
    r = git("show", "origin/main:site/data/tcmb_faiz.json")
    if r.returncode != 0:
        return
    if (json.loads(r.stdout).get("son") or {}).get("kredi_kur") != "sepet":
        ekle("uyari", "Kredi büyümesi yalnız dolarla arındırılmış yayımlanıyor (euro kuru dosyası yok)",
             "Para Politikası sayfasındaki kur etkisinden arındırılmış kredi büyümesi dolar + euro sepetiyle hesaplanmalı.",
             "Yerelde: python3 'tcmb faiz/eur_fetch.py' (EVDS anahtarıyla), sonra python3 site_export.py ve gönder.")


# ───────────────────────────── Carry Trade Monitörü ─────────────────────────────
def kontrol_carry(n):
    """Carry Trade Monitörü (30.11.2026): bulut koşusu carry/carry_fetch.py ile BDDK haftalık (JSON servisi), BDDK aylık ve
    EVDS verisini çeker. Bir kaynak okunamazsa betik 'kısmen' biter, koşu yeşil kalır ve o seri yerinde sayar; bu denetim
    onu yakalar. Resmî kırılım (TCMB Finansal İstikrar Raporu, Mayıs ve Kasım sonu) carry/resmi.json'a ELLE girilir."""
    r = git("show", "origin/main:site/data/carry.json")
    if r.returncode != 0:
        return                                    # sayfa henüz yayımlanmamış
    d = json.loads(r.stdout)
    gun = lambda s: dt.date(int(s[6:10]), int(s[3:5]), int(s[:2]))
    bugun, eksik = n.date(), []
    # BDDK haftalık bülten Cuma biten haftayı bir hafta sonra (Perşembe akşamı–Cuma) yayımlar: en az 10 gün önceki Cuma gelmiş olmalı
    b = bugun - dt.timedelta(days=10)
    while b.weekday() != 4:
        b -= dt.timedelta(days=1)
    son_h = gun(d["son"]["tarih"])
    if son_h < b:
        eksik.append(f"haftalık gösterge {son_h:%d.%m.%Y} haftasında kalmış (beklenen en az {b:%d.%m.%Y})")
    son_g = gun(d["son"]["tcmb_tarih"])
    if (bugun - son_g).days > 9:          # uzun bayram tatillerinde yanlış uyarı vermesin
        eksik.append(f"TCMB günlük swap verisi {son_g:%d.%m.%Y} tarihinde kalmış")
    aylar = [a for a, v in zip(d["ay"]["ay"], d["ay"]["swap_haric"]) if v is not None]
    if aylar:
        y, m = int(aylar[-1][:4]), int(aylar[-1][5:7])
        ay_sonu = dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)
        if (bugun - ay_sonu).days > 80:           # BDDK aylık bülten ay sonundan 4–5 hafta sonra çıkar
            eksik.append(f"aylık kırılım {m:02d}.{y} döneminde kalmış")
    okunamayan = d.get("kaynak_sorun") or []
    if okunamayan:
        ekle("uyari", "Carry Trade Monitörü: son koşuda bazı kaynaklar okunamadı", ", ".join(okunamayan) + ("; " + "; ".join(eksik) if eksik else "") + ".",
             "Tek seferlikse kendiliğinden düzelir. Sürerse (ör. BDDK bulut koşusunu engelliyorsa) veri yerelden çekilmeli: python3 carry/carry_fetch.py")
    elif eksik:
        ekle("uyari", "Carry Trade Monitörü güncellenmiyor", "; ".join(eksik) + ".",
             "Veri Güncelleme koşusundaki 'Carry Trade' satırına bakılmalı. Yerelde denemek için: python3 carry/carry_fetch.py")
    rs = (d.get("resmi") or [None])[-1]
    if rs and rs.get("yayin") and (bugun - dt.date.fromisoformat(rs["yayin"])).days > 200:
        ekle("uyari", "Carry Trade Monitörü: yeni Finansal İstikrar Raporu çıkmış olabilir",
             f"Sayfadaki resmî yurt içi–yurt dışı kırılımı {rs['yayin'][8:10]}.{rs['yayin'][5:7]}.{rs['yayin'][:4]} tarihli rapordan.",
             "TCMB raporu Mayıs ve Kasım sonunda yayımlar. Bu oturumda 'carry sayfasının resmî tablosunu güncelle' denebilir (carry/resmi.json).")
    if not eksik and not okunamayan:
        ekle("bilgi", f"Carry Trade Monitörü güncel (haftalık {son_h:%d.%m.%Y}, günlük {son_g:%d.%m.%Y})")


# ───────────────────────────── Hazine ihale verisi ─────────────────────────────
# site_export.build_hazine içindeki KISA sözlüğünün değerleriyle aynı olmalı (yıllık senet türü dağılımındaki adlar).
HAZINE_TURLERI = ("TLREF", "Kira Sertifikası", "Kuponsuz", "TÜFE Endeksli", "Sabit Kuponlu", "Değişken Kuponlu")


def kontrol_hazine(n):
    """Hazine İhale Verileri (04.12.2026): HMB altı senet türünü ayrı dosyalarda yayımlar. 27.11–04.12.2026 arasında bulut
    koşularında bir dosya inemeyince o tür sessizce veriden düştü: sayfadaki 2026 toplamı koşudan koşuya değişti (doğrusu
    3.046,7 iken 2.952,0 / 2.763,9 / 2.058,0 / 1.852,2 milyar TL), TCMB Doğrudan Alım'ın kıymet türü kırılımı da etkilendi
    ve bir hafta kimse fark etmedi. Çekim betiği artık eksik veriyle dosya yazmıyor ('ya hep ya hiç'); bu denetim yayındaki
    paketin altı türü de içerdiğini ve verinin yerinde saymadığını doğrular. Tür adları son altı yılın dağılımından okunur;
    Hazine bir türü altı yıl hiç ihraç etmezse bu denetim yanlış alarm verir (o gün listeden çıkarılmalı)."""
    r = git("show", "origin/main:site/data/hazine.json")
    if r.returncode != 0:
        return
    d = json.loads(r.stdout)
    var = {t.get("ad") for t in (d.get("yillik_tur") or {}).get("turler", [])}
    eksik = [t for t in HAZINE_TURLERI if t not in var]
    son = d["son"]["tarih"]
    son_t = dt.date(int(son[6:10]), int(son[3:5]), int(son[:2]))
    yas = (n.date() - son_t).days
    if eksik:
        toplam = f"{d['son']['ytd_satis']:,.1f}".replace(",", "x").replace(".", ",").replace("x", ".")
        ekle("sorun", "Hazine ihale verisi eksik: " + ", ".join(eksik) + " yok",
             f"Hazine İhale sayfasındaki {d['son']['yil']} toplamı ({toplam} milyar TL) bu tür olmadan hesaplanmış, yani olduğundan düşük; "
             "TCMB Doğrudan Alım sayfasının kıymet türü kırılımı da aynı veriden beslenir.",
             "Bu oturumda 'Hazine ihale verisini yeniden çek ve yayımla' denebilir (hazine ihale /hazine_ihale_cek.py → site_export.py).")
    elif yas > 50:       # HMB dosyaları ayda bir, ayın ortasına doğru yeniler: en eski hâliyle ~35 gün; 50 gün bir yenilemenin kaçtığını gösterir
        ekle("uyari", "Hazine ihale verisi güncellenmiyor olabilir", f"Son ihale {son} tarihli ({yas} gün önce); HMB dosyaları ayda bir yeniler.",
             "Veri Güncelleme koşusundaki 'Hazine İhale — çek' satırına bakılmalı: 'EKSİK VERİ — dosya YAZILMADI' yazıyorsa HMB sunucusu "
             "bulut koşusuna yanıt vermiyordur; veri yerelden çekilip yayımlanabilir.")
    else:
        ekle("bilgi", f"Hazine ihale verisi tam (6 senet türü, son ihale {son})")


# ───────────────────────────── Veri koşusu durum kaydı ─────────────────────────────
# Bir kaynağın çekilememesi kaç gün sürerse "sorun" sayılır (listede olmayanlar: KOSU_SORUN_KOSU koşu ya da 2 gün).
# HMB sunucusu bulut koşularına sık sık yanıt vermez, ihale dosyaları da ayda bir yenilenir: birkaç günlük kesinti
# okuru etkilemez (verinin yerinde sayması ayrıca kontrol_hazine'de izlenir). Borçlanma stratejisi de ayda bir çıkar;
# baskının tabloya girmemesi ayrıca veriden izlenir (program_bulgusu, ayın PROGRAM_PAY_GUN'ünden sonra).
KOSU_SABIR_GUN = {"Hazine İhale — çek": 7, "Hazine İhale — analiz": 7, "Hazine İhale — ödeme": 7, "Hazine Borçlanma Stratejisi": 7, "İç Borç Stoku": 7}
KOSU_SORUN_KOSU = 3
PAKET_SAYFA = {"tcmb_stok": "Yabancı Menkul Kıymet Yatırımı", "dth": "Yabancı Para Hareketi", "enflasyon": "Enflasyon",
               "butce": "Bütçe", "nakit": "Hazine Nakit", "ic_borc": "İç Borç Stoku", "enflasyon_raporu": "Enflasyon Raporu Tahminleri", "dunya": "Ülke Karşılaştırma", "makro": "Makro Görünüm serileri", "reel": "Reel Ekonomi Göstergeleri", "takip": "Takipteki Alacak Oranı", "dolarizasyon": "Dolarizasyon", "rezerv": "TCMB Rezervleri", "kredi": "Kredi Faizleri",
               "mevduat": "Mevduat Faizleri", "cari": "Cari Denge", "bddk": "BDDK Bankacılık", "hazine": "Hazine İhaleleri",
               "tcmb_alim": "TCMB Doğrudan Alım", "tcmb_faiz": "Para Politikası", "tahvil": "Tahvil Hesaplama",
               "piyasa_defter": "Piyasa Defteri", "carry": "Carry Trade Monitörü", "atolye": "Grafik Atölyesi",
               "banka_kar": "Banka Kârlılık Analizi", "duzenleme": "Düzenleme Zaman Çizelgesi", "haftalik": "Haftanın Veri Özeti",
               "home": "Ana sayfa"}


def kontrol_kosu(n):
    """Veri koşusu durum kaydı (05.12.2026). Çekim betikleri 'ya hep ya hiç' çalışır: kaynak okunamaz ya da gelen veri
    denetimden geçemezse dosya yazılmaz, önceki veri yerinde kalır ve koşu yeşil biter. Bu doğru ama sessizdir; üstelik
    'Veriler güncel' denetimi (kontrol_site) paketlerin commit zamanına baktığı için başka bir serinin yenilenmesiyle
    tatmin olur. site/data/kosu.json üç şeyi söyler (yazanlar: veri_cek.py ve site_export.main; kontrol/kosu_durumu.py):
      cekim  arka arkaya çekilemeyen kaynaklar     → 3 koşu ya da 2 gün sürerse sorun, daha kısaysa uyarı
      paket  üretilemeyen sayfa paketleri          → sorun (sayfa önceki hâliyle yayında)
      kart   yenilenemeyen ana sayfa kartları      → uyarı (kart önceki hâliyle duruyor)
    Ayrıca yayındaki home.json'daki 'sorun' listesine bakılır: KAP otomasyonu ana sayfayı tek başına kurar, kosu.json'a
    yazmaz."""
    r = git("show", "origin/main:site/data/kosu.json")
    d, okundu = {}, r.returncode == 0
    if okundu:
        try:
            d = json.loads(r.stdout)
            if not isinstance(d, dict):
                raise ValueError("beklenen biçimde değil")
        except Exception as e:
            d, okundu = {}, False
            ekle("uyari", "Veri koşusu durum kaydı okunamadı", f"site/data/kosu.json: {type(e).__name__}: {str(e)[:100]}",
                 "Kayıt bir sonraki veri koşusunda yeniden yazılır; sürerse kontrol/kosu_durumu.py'ye bakılmalı.")
    cekim, paket, kart = (d.get(k) if isinstance(d.get(k), dict) else {} for k in ("cekim", "paket", "kart"))

    def gun(e):          # başarısızlık kaç gündür sürüyor
        try:
            return (n - dt.datetime.strptime(e.get("ilk", ""), "%d.%m.%Y %H:%M").replace(tzinfo=TR)).total_seconds() / 86400
        except Exception:
            return 0.0

    def satir(ad, e):
        kac = int(e.get("kosu") or 1)
        ne_zaman = e.get("son") or e.get("ilk")
        return (f"{ad}: {kac} koşudur" + (f" ({e.get('ilk')} tarihinden beri)" if kac > 1 and e.get("ilk") else (f" ({ne_zaman})" if ne_zaman else ""))
                + (" [yerel koşu]" if e.get("ortam") == "yerel" else "") + f" — {(e.get('neden') or 'neden yazılmamış')[:170]}")

    agir, hafif = [], []
    for ad, e in cekim.items():
        if not isinstance(e, dict):
            continue
        sabir = KOSU_SABIR_GUN.get(ad)
        ciddi = gun(e) >= sabir if sabir else (int(e.get("kosu") or 1) >= KOSU_SORUN_KOSU or gun(e) >= 2)
        (agir if ciddi else hafif).append(satir(ad, e))
    if agir:
        ekle("sorun", f"{len(agir)} veri kaynağı günlerdir çekilemiyor — sitedeki veri yerinde sayıyor", " · ".join(agir),
             "Koşu yeşil biter, sayfa eski veriyle durur. Bu oturumda 'veri çekimi neden düşüyor, bak' denebilir; "
             "kaynak bulut koşusuna yanıt vermiyorsa veri yerelden çekilebilir: zsh veri_guncelle_yerel.sh")
    if hafif:
        ekle("uyari", f"Son veri koşusunda {len(hafif)} kaynak çekilemedi (önceki veri duruyor)", " · ".join(hafif),
             "Tek seferlikse bir sonraki koşuda kendiliğinden düzelir; sürerse bu satır 'sorun' olarak görünür.")
    if paket:
        ekle("sorun", f"{len(paket)} sayfanın verisi üretilemedi — sayfa önceki hâliyle yayında",
             " · ".join(satir(PAKET_SAYFA.get(ad, ad), e) for ad, e in paket.items() if isinstance(e, dict)),
             "Site yayın betiği (site_export.py) bu paketi kuramadı; eksik ya da bozuk veriyle sayfa yazmak yerine eskisini bıraktı. "
             "Bu oturumda 'üretilemeyen paketi düzelt' denebilir.")
    korunan = {ad: e for ad, e in kart.items() if isinstance(e, dict)}
    try:          # KAP otomasyonunun tek başına kurduğu ana sayfa: kosu.json'a yazmaz, 'sorun' listesi pakettedir
        for ad in json.loads(git("show", "origin/main:site/data/home.json").stdout).get("sorun") or []:
            korunan.setdefault(ad, {"kosu": 1, "neden": "ana sayfa paketindeki işaret"})
    except Exception:
        pass
    if korunan:
        ekle("uyari", f"Ana sayfada {len(korunan)} kart yenilenemedi (önceki hâliyle duruyor)",
             " · ".join(satir(ad.replace(".html", ""), e) for ad, e in korunan.items()),
             "Kart ana sayfadan düşmez ama eski rakamı gösterir. Aynı sayfanın paketi de üretilemiyorsa yukarıdaki sorunla birlikte düzelir.")
    if okundu and not (agir or hafif or paket or korunan):
        ekle("bilgi", "Veri koşusu: son koşuda bütün kaynaklar çekildi, bütün sayfa paketleri üretildi")


# ───────────────────────────── Haftanın Veri Özeti (haftalik.html) ─────────────────────────────
HAFTALIK_SESSIZ_GUN = 9      # TCMB haftalık verileri her Perşembe gelir: defter en geç 7 günde bir kayıt alır; 9 gün = bir hafta kaçmış
# Bir serinin son dönemi sıklığına göre bundan eskiyse seri yerinde sayıyor olabilir. Eşikler olağan gecikmenin üstündedir:
# haftalık veri 6–13 gün, aylık veri en çok ~105 gün (cari denge: dönem ayın 1'iyle tarihlenir, sonraki ay ~6 hafta sonra
# açıklanır), çeyreklik GSYH ~181 gün, günlük seriler 1–4 gün (uzun bayram tatilinde ~10 gün) geriden gelir.
HAFTALIK_BAYAT_GUN = {"günlük": 12, "haftalık": 24, "aylık": 120, "çeyreklik": 215}


def kontrol_haftalik(n):
    """Haftanın Veri Özeti sayfası (haftalik.html; 05.12.2026, ilk adı "Haftalık Veriler"). Sayfanın paketi (site/data/haftalik.json) öbür paketlerden kurulur ve bir
    'açıklama defteri' tutar: bir serinin yeni dönemi siteye ilk girdiği gün deftere kayıt düşer. Paketin üretilememesi
    kosu.json'a yazılır (kontrol_kosu); burada koşu yeşilken SESSİZ kalabilecek üç şeye bakılır:
      • deftere günlerdir yeni kayıt girmemesi (olağan haftada en geç Perşembe girer),
      • BDDK ek satırlarının yayındaki BDDK haftasının gerisinde kalması — bu satırlar bddk.json'daki satır ADIYLA eşlenir;
        BDDK adı değiştirirse satır hata vermeden güncellenmez olur,
      • bir serinin son döneminin sıklığına göre çok eski kalması — o seriyi gösteren asıl sayfa da yerinde sayıyor demektir
        (sitedeki ~115 seri için ortak bir 'yerinde sayan seri' denetimi)."""
    r = git("show", "origin/main:site/data/haftalik.json")
    if r.returncode != 0:
        ekle("uyari", "Haftanın Veri Özeti paketi depoda yok", "site/data/haftalik.json okunamadı; sayfa veri gösteremez.",
             "Paket bir sonraki veri koşusunda yeniden üretilir; defter kaybolduysa haftalik/gecmis_kur.py onu depo geçmişinden kurar.")
        return
    d = json.loads(r.stdout)
    S, durum, kayit = d.get("seriler") or {}, d.get("durum") or {}, d.get("aciklanan") or []
    bugun = n.date()
    yas = lambda iso: (bugun - dt.date.fromisoformat(iso)).days
    once = len(bulgular)

    son = max((e["g"] for e in kayit), default=None)
    if son is None or yas(son) > HAFTALIK_SESSIZ_GUN:
        ekle("uyari", "Haftanın Veri Özeti: deftere yeni veri girmiyor",
             ("Defter boş." if son is None else f"Son kayıt {son[8:10]}.{son[5:7]}.{son[:4]} tarihli ({yas(son)} gün önce); olağan haftada en geç Perşembe yeni kayıt girer.")
             + " Sayfa eski haftayı gösteriyor olabilir.",
             "Uzun bayram tatilinde olağandır. Değilse veri koşusunun çıktısındaki '· haftalık:' satırına bakılmalı.")

    try:          # BDDK ek satırları yayındaki BDDK haftasıyla aynı mı
        b = json.loads(git("show", "origin/main:site/data/bddk.json").stdout).get("son", "")
        b_iso = f"{b[6:10]}-{b[3:5]}-{b[:2]}"
        dt.date.fromisoformat(b_iso)
        geride = [S[k].get("ad", k) for k in S if S[k].get("ek") and (k not in durum or durum[k]["t"] < b_iso)]
        if geride:
            ekle("uyari", f"Haftanın Veri Özeti: {len(geride)} BDDK satırı güncellenmiyor",
                 f"BDDK haftalık verisi {b} haftasında, şu satırlar geride: " + "; ".join(geride[:4]) + ("…" if len(geride) > 4 else "")
                 + ". BDDK tablosundaki satır adı değişmiş olabilir.",
                 "Bu oturumda 'Haftanın Veri Özeti'ndeki BDDK satırlarını düzelt' denebilir (haftalik/haftalik_veri.py → EK_BDDK).")
    except Exception:
        pass      # BDDK paketinin kendisi kontrol_bddk'da izlenir

    bayat = []
    for k, s in S.items():
        f = s.get("frekans")
        if f == "günlük":
            g = (d.get("gunluk") or {}).get(k) or []
            t = g[0]["t"] if g else None
        else:
            t = (durum.get(k) or {}).get("t")
        if f in HAFTALIK_BAYAT_GUN and (t is None or yas(t) > HAFTALIK_BAYAT_GUN[f]):
            bayat.append((s.get("ad", k), s.get("sayfa_ad", ""), t))
    if bayat:
        ornek = "; ".join(f"{ad} ({sayfa}; son {t[8:10]}.{t[5:7]}.{t[:4]})" if t else f"{ad} ({sayfa}; veri yok)" for ad, sayfa, t in bayat[:5])
        ekle("uyari", f"{len(bayat)} seride son veri olağandan eski — seri yerinde sayıyor olabilir", ornek + (" …" if len(bayat) > 5 else ""),
             "Kaynak yayını durdurmuş ya da çekim o seriyi sessizce atlıyor olabilir. Bu oturumda 'yerinde sayan serilere bak' denebilir.")
    if len(bulgular) == once:        # bu denetim hiçbir uyarı eklemediyse
        ekle("bilgi", f"Haftanın Veri Özeti: defter güncel ({len(kayit)} kayıt, son kayıt {son[8:10]}.{son[5:7]}); {len(S)} serinin hiçbiri yerinde saymıyor")


# ───────────────────────────── Ekonomik takvim ─────────────────────────────
TAKVIM_UFUK_GUN = 30      # elle derlenen takvimde bir grubun son kaydına bundan az kaldıysa uyarı
TAKVIM_GRUP = [("TCMB PPK kararı", lambda o: o.get("kurum") == "TCMB" and "PPK faiz kararı" in o.get("baslik", "")),
               ("Fed (FOMC)", lambda o: o.get("kurum") == "Fed"),
               ("ECB", lambda o: o.get("kurum") == "ECB"),
               ("ABD verileri (TÜFE, istihdam, PCE, GSYH)", lambda o: o.get("kurum") == "ABD")]


def kontrol_takvim(n):
    """Ekonomik takvim (05.12.2026). Bültenin "Bugün Takvimde" bölümünü besleyen iki kaynak sessizce tükenebilir:
      • takvim/sabit_takvim.json ELLE derlenir (PPK, Fed, ECB, ABD verileri) ve yıl sonunda resmî takvimlerden
        yenilenmesi gerekir. Bir grubun son kaydına TAKVIM_UFUK_GUN günden az kaldıysa uyarı: o tarihten sonra
        o olaylar bültende hiç görünmez, hata da çıkmaz.
      • TÜİK Ulusal Veri Yayımlama Takvimi her koşuda çekilir. Uç nokta düşer ya da yeni yılın listesi gecikirse
        önümüzdeki günlerde hiçbir resmî veri yayını görünmez → yayındaki takvimde 10 gün içinde 'veri' yoksa uyarı."""
    bugun = n.date()
    r = git("show", "origin/main:takvim/sabit_takvim.json")
    if r.returncode == 0:
        try:
            olaylar = json.loads(r.stdout)["olaylar"]
            biten = []
            for ad, sec in TAKVIM_GRUP:
                tarihler = [o["tarih"] for o in olaylar if sec(o) and o.get("tarih")]
                if not tarihler:
                    continue
                son = dt.date.fromisoformat(max(tarihler))
                if (son - bugun).days < TAKVIM_UFUK_GUN:
                    biten.append(f"{ad}: son kayıt {son.strftime('%d.%m.%Y')}")
            if biten:
                ekle("uyari", "Elle derlenen ekonomik takvim tükenmek üzere", " · ".join(biten),
                     "Bu tarihlerden sonra bu olaylar bültenin 'Bugün Takvimde' bölümünde görünmez. Bu oturumda 'sabit takvimi "
                     "yeni dönem için yenile' denebilir (resmî kaynakların adresleri takvim/sabit_takvim.json başında).")
        except Exception as e:
            ekle("uyari", "Elle derlenen ekonomik takvim okunamadı", f"takvim/sabit_takvim.json: {type(e).__name__}: {str(e)[:100]}")
    r = git("show", "origin/main:site/data/takvim.json")
    if r.returncode == 0:
        try:
            olaylar = json.loads(r.stdout)["olaylar"]
            bas, son = bugun.isoformat(), (bugun + dt.timedelta(days=10)).isoformat()
            if not any(o.get("kategori") == "veri" and bas <= o.get("tarih", "") <= son for o in olaylar):
                ekle("uyari", "Takvimde önümüzdeki 10 gün için hiç resmî veri yayını yok",
                     "TÜİK Ulusal Veri Yayımlama Takvimi okunamıyor ya da yeni yılın listesi henüz yayımlanmamış olabilir.",
                     "Sabah koşusunun 'Ekonomik takvim' adımındaki '~ ulusal takvim' satırına bakılmalı.")
        except Exception as e:
            ekle("uyari", "Yayındaki ekonomik takvim okunamadı", f"site/data/takvim.json: {type(e).__name__}: {str(e)[:100]}")


# ───────────────────────────── Bülten üretim saatleri ─────────────────────────────
BULTEN_KONU = re.compile(r"^(Finans gündemi|Haftaya Bakış) \((\d{2})\.(\d{2})\.(\d{4}) (\d{2}):(\d{2})\)\s*$")
GUNLUK_EN_ERKEN = dt.time(7, 30)       # asıl tetik 07:50 (Cloudflare) — bundan önce üretilen gündem yanlış koşunun işidir
HAFTALIK_EN_ERKEN = dt.time(19, 0)     # asıl tetik Pazar 19:00
BULTEN_SAAT_ONERI = ("Elle çalıştırılmadıysa gecikmiş yedek zamanlayıcının işidir (05.12.2026'da kapatılan hata geri gelmiş olabilir). "
                     "Bu oturumda 'bülten yanlış saatte üretilmiş, bak' denebilir (.github/workflows/gundem.yml → 'Tür ve yedek koşu "
                     "kontrolü' adımı; sınaması: python3 kontrol/akis_sinama.py).")


def bulten_saatleri(konular, t0):
    """Bülten koşularının commit konularından ('Finans gündemi (GG.AA.YYYY SS:DD)' / 'Haftaya Bakış (GG.AA.YYYY SS:DD)')
    yanlış saatte üretilenleri ayıklar; başka konular yok sayılır. Saat konudaki saattir (Türkiye saati), commit saati değil.
    Saf işlev — sınaması kontrol/sinama/kontrol_sinama.py. Döner: (olağan koşu sayısı, [(düzey, başlık, ayrıntı)])."""
    olagan, bulgu = 0, []
    for k in konular:
        e = BULTEN_KONU.match(k.strip())
        if not e:
            continue
        g, a, y, sa, dk = (int(x) for x in e.groups()[1:])
        try:
            z = dt.datetime(y, a, g, sa, dk, tzinfo=TR)
        except ValueError:
            continue
        if z < t0:
            continue                   # önceki kontrolde bakıldı
        gun = GUNLER[z.weekday()]
        if e.group(1) == "Finans gündemi":
            if z.time() < GUNLUK_EN_ERKEN:
                bulgu.append(("sorun", f"{z:%d.%m.%Y} {gun}: günlük bülten sabah koşusundan ÖNCE üretilmiş ({z:%H:%M})",
                              "Gündem 07:50'deki asıl koşudan önce üretilmiş; e-posta da o saatte gitmiş olabilir. Asıl koşu sonradan "
                              "çalışıp siteyi yenilese de aynı güne ikinci e-posta gitmez: okura erken (eksik) sürüm ulaşır."))
            else:
                olagan += 1
        elif z.weekday() != 6:
            bulgu.append(("uyari", f"{z:%d.%m.%Y} {gun}: Haftaya Bakış Pazar dışında bir gün üretilmiş ({z:%H:%M})",
                          "Haftaya Bakış yalnız Pazar 19:00'da üretilir."))
        elif z.time() < HAFTALIK_EN_ERKEN:
            bulgu.append(("sorun", f"{z:%d.%m.%Y} Pazar: Haftaya Bakış 19:00'dan ÖNCE üretilmiş ({z:%H:%M})",
                          "E-posta o saatte gitmiş olabilir; 19:00 koşusu sonradan siteyi yenilese de ikinci e-posta gitmez."))
        else:
            olagan += 1
    return olagan, bulgu


def kontrol_bulten_saati(t0, n):
    """Bülten yanlış saatte üretilmiş mi? (05.12.2026) GitHub'ın yedek zamanlayıcıları bu depoda saatlerce gecikir; koşunun
    türü yalnız saate bakılarak seçildiği için gecikmiş Pazar yedeği Pazartesi gündemini gece üretip gönderiyor, gecikmiş
    günlük yedek Haftaya Bakış'ı 19:00'dan önce gönderiyordu (02.11–02.12.2026 arasında dokuz kez). kontrol_github bunu
    göremez: asıl koşu saatinde çalışır, e-posta adımı da 'başarılı' biter (alıcıya ikinci e-posta gitmediği günlükte yazar,
    günlük ise herkese açık değildir). Burada koşuların depoya bıraktığı commit konularındaki saate bakılır."""
    r = git("log", "origin/main", f"--since={(t0 - dt.timedelta(hours=3)).isoformat()}", "--format=%s")
    if r.returncode != 0:
        return
    olagan, bulgu = bulten_saatleri(r.stdout.splitlines(), t0)
    for duzey, baslik, ayrinti in bulgu:
        ekle(duzey, baslik, ayrinti, BULTEN_SAAT_ONERI)
    if olagan and not bulgu:
        ekle("bilgi", f"Bülten üretim saatleri olağan ({olagan} koşu)")


# ───────────────────────────── Tarihi yaklaşan elle işler ─────────────────────────────
ELLE_ISLER = REPO / "kontrol" / "elle_isler.json"
PROGRAM_YOL = "hazine ihale /borclanma programi/program.json"      # klasör adının sonundaki boşluk gerçek
# Bir ayın baskısı önceki ayın son iş günü 17:00'de çıkar ve sonraki veri güncellemesinde kendiliğinden indirilir
# (program_cek.py; 06.12.2026'ya kadar elle kopyalanıyordu, bekleme 8 gündü). İçinde bulunulan ayınki ayın 3'üne kadar beklenir.
PROGRAM_PAY_GUN = 3
AYLAR_TR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def elle_is_bulgulari(isler, bugun):
    """Vadeli elle işlerden bugün söylenecek olanlar. Saf işlev — sınaması kontrol/sinama/kontrol_sinama.py.
    isler: kontrol/elle_isler.json → "isler". Vadeye 'once' gün kala UYARI; vade geçtiyse onem 'yuksek' ise SORUN, değilse UYARI.
    Okunamayan kayıt sessizce atlanmaz (UYARI). Döner: ([(düzey, başlık, ayrıntı, öneri)], sıradaki iş | None)."""
    bulgu, bekleyen = [], []
    for i, k in enumerate(isler if isinstance(isler, list) else []):
        try:
            ad, son = str(k["ad"]).strip(), dt.date.fromisoformat(k["son"])
            once = int(k.get("once", 14))
            if not ad or once < 0:
                raise ValueError("ad boş ya da 'once' eksi")
        except Exception as e:
            bulgu.append(("uyari", f"Elle iş listesinde okunamayan kayıt (sıra {i + 1})", f"kontrol/elle_isler.json: {type(e).__name__}: {str(e)[:80]}",
                          "Kayıt düzeltilmeli: ad, son (YYYY-AA-GG), once (gün)."))
            continue
        kalan = (son - bugun).days
        oneri = (f"Bu oturumda '{k['soz']}' denebilir. " if k.get("soz") else "") + "İş bitince kayıt kontrol/elle_isler.json'dan silinir ya da tarihi ileri alınır."
        ne = str(k.get("ne", ""))
        if kalan < 0:
            bulgu.append(("sorun" if k.get("onem") == "yuksek" else "uyari", f"Elle iş GECİKTİ ({-kalan} gün): {ad}", ne, oneri))
        elif kalan <= once:
            ne_zaman = "bugün son gün" if kalan == 0 else f"{kalan} gün kaldı"
            bulgu.append(("uyari", f"Elle iş yaklaşıyor ({ne_zaman}, {son:%d.%m.%Y}): {ad}", ne, oneri))
        else:
            bekleyen.append((son, ad))
    return bulgu, (min(bekleyen) if bekleyen else None)


def eksik_baskilar(aylar, bugun):
    """İşlenmemiş İç Borçlanma Stratejisi baskıları → ilk aylarının listesi (["2026-04", "2026-12"]). Saf işlev.
    Her baskı üç ayı kapsar ve İLK ayı için kesin programdır (program.json'da o ay "ufuk": 1 olur). Bir ayın kaydı yoksa ya da
    ay başka bir baskının öngörüsüyle (ufuk > 1) duruyorsa o ayın KENDİ baskısı işlenmemiş demektir — sondaki eksikler kadar
    aradaki boşluklar da görülür (06.12.2026: Nisan ve Mayıs 2026 baskıları aylarca fark edilmeden eksik kalmıştı).
    Verinin ilk ayından bugüne bakılır; içinde bulunulan ayın baskısı ayın PROGRAM_PAY_GUN'üne kadar beklenir."""
    gecerli = sorted(a for a, v in aylar.items() if isinstance(v, dict) and re.fullmatch(r"\d{4}-\d{2}", str(a)))
    if not gecerli:
        return []
    y, m = int(gecerli[0][:4]), int(gecerli[0][5:])
    son = (bugun.year, bugun.month) if bugun.day >= PROGRAM_PAY_GUN else ((bugun.year, bugun.month - 1) if bugun.month > 1 else (bugun.year - 1, 12))
    eksik = []
    while (y, m) <= son:
        a = f"{y}-{m:02d}"
        v = aylar.get(a)
        if not (isinstance(v, dict) and v.get("ufuk") == 1):
            eksik.append(a)
        y, m = (y, m + 1) if m < 12 else (y + 1, 1)
    return eksik


def program_bulgusu(aylar, bugun):
    """hazine.html'deki "Finansman Programı vs Gerçekleşme" tablosu HMB'nin AYLIK "İç Borçlanma Stratejisi" duyurularından
    kurulur (belgenin "B. Finansman Programı" bölümü; dosya adı TrNN-…-Ic-Borclanma-Stratejisi-….pdf). Yılda bir çıkan
    "Hazine Finansman Programı" duyurusu DEĞİL — o belge sitede kullanılmıyor (06.12.2026'da kullanıcı ikisini ayırt etmek
    istedi; hatırlatma o yüzden belgenin adını ve eksik baskıları tek tek söyler). Saf işlev.
    aylar: program.json → "aylar" ({"2026-11": {"ufuk": 3, "yayin": "2026-08-31", …}}). Döner: (düzey, başlık, ayrıntı, öneri) | None."""
    eksik = eksik_baskilar(aylar, bugun)
    if not eksik:
        return None
    ad = lambda a: f"{AYLAR_TR[int(a[5:]) - 1]} {a[:4]}"
    adlar = [ad(a) for a in eksik]
    liste = ", ".join(adlar[:6]) + (f" ve {len(adlar) - 6} baskı daha" if len(adlar) > 6 else "")
    ongoru = [ad(a) for a in eksik if a in aylar]
    yok = [ad(a) for a in eksik if a not in aylar]
    durum = []
    if ongoru:
        durum.append(f"{', '.join(ongoru[:6])} eski bir baskının öngörüsüyle duruyor")
    if yok:
        durum.append(f"{', '.join(yok[:6])} tabloda hiç yok")
    dosyalar = ", ".join(f"Tr{int(a[5:]):02d} ({a[:4]})" for a in eksik[:6])
    return ("uyari", f"Hazine İç Borçlanma Stratejisi tablosu eksik: {len(eksik)} baskı işlenmemiş ({liste})",
            "Sitedeki 'Finansman Programı vs Gerçekleşme' tablosu HMB'nin AYLIK İç Borçlanma Stratejisi duyurularından kurulur "
            "(yılda bir çıkan Hazine Finansman Programı duyurusu değil). Baskısı işlenmeyen aylardan " + "; ".join(durum) + ".",
            f"Eksik baskılar: {dosyalar}. Yeni baskı her veri güncellemesinde HMB'den kendiliğinden indirilir; bu uyarı çıktıysa "
            "otomatik çekim baskıyı bulamamış ya da okuyamamıştır (neden, veri koşusu kaydındaki 'Hazine Borçlanma Stratejisi' "
            "satırında yazar; HMB baskıyı geç yayımlamış da olabilir). Bu oturumda 'borçlanma stratejisini güncelle' denebilir.")


def kontrol_elle_isler(n):
    """Tarihi yaklaşan ELLE işler (05.12.2026). Otomasyonun yapamadığı, günü belli işler unutulunca site sessizce eskir
    (vergi oranının süresi dolar, yeni yılın parametreleri girilmez, anahtarın süresi biter). İki kaynak:
      • kontrol/elle_isler.json — vadeli işler listesi (elle tutulur; iş bitince kayıt silinir ya da tarihi ileri alınır);
      • Hazine İç Borçlanma Stratejisi (aylık) — 06.12.2026'dan beri elle iş değil (program_cek.py indirir); otomatik çekim
        kaçırırsa eksik baskı veriden anlaşılır (program_bulgusu).
    Veriden anlaşılan öbür elle işler kendi denetimlerinde: sabit takvim (kontrol_takvim), Finansal İstikrar Raporu (kontrol_carry)."""
    bugun = n.date()
    try:
        isler = json.loads(ELLE_ISLER.read_text(encoding="utf-8"))["isler"]
    except FileNotFoundError:
        isler = None
        ekle("uyari", "Elle iş listesi bulunamadı", "kontrol/elle_isler.json yok — vadeli elle işler hatırlatılamıyor.")
    except Exception as e:
        isler = None
        ekle("uyari", "Elle iş listesi okunamadı", f"kontrol/elle_isler.json: {type(e).__name__}: {str(e)[:100]}")
    if isler is not None:
        bulgu, siradaki = elle_is_bulgulari(isler, bugun)
        for b in bulgu:
            ekle(*b)
        if not bulgu:
            ekle("bilgi", "Elle işler: yaklaşan yok" + (f" (sıradaki {siradaki[0]:%d.%m.%Y}: {siradaki[1]})" if siradaki else ""))
    r = git("show", "origin/main:" + PROGRAM_YOL)
    try:
        aylar = json.loads(r.stdout if r.returncode == 0 else (REPO / PROGRAM_YOL).read_text(encoding="utf-8"))["aylar"]
        b = program_bulgusu(aylar, bugun)
        if b:
            ekle(*b)
    except Exception as e:
        ekle("uyari", "Hazine İç Borçlanma Stratejisi paketi okunamadı", f"{PROGRAM_YOL}: {type(e).__name__}: {str(e)[:100]}")


# ───────────────────────────── Analiz yazıları ─────────────────────────────
def kontrol_abone(n):
    """E-posta aboneliği (04.12.2026): alıcılar = sabit liste (BULTEN_ALICILAR) + siteden abone olanlar (cloudflare/abone,
    abone.ekordion.com.tr). E-posta servisinin ücretsiz planı günde 100 e-postaya izin verir; Pazartesi ve Cuma herkese iki
    e-posta gittiği için toplam ~45 alıcıya yeter (sunucudaki sınır: 38 abone + sabit liste). Kullanıcı kararı: ücretsiz
    kalınsın, sınıra yaklaşınca haber verilsin → toplam alıcı 35'e gelince UYARI; ücretli plana geçmek kullanıcının kararı.
    Sayılar haberler/abone_durum.json'da (adres içermez); günlük bülten koşusu yazar."""
    r = git("show", "origin/main:haberler/abone_durum.json")
    if r.returncode != 0:
        return                                    # özellik henüz devrede değil ya da ilk bülten gitmedi
    try:
        d = json.loads(r.stdout)
    except Exception:
        return
    toplam, sirada = d.get("toplam") or 0, d.get("sirada") or 0
    if d.get("erisim") is False:
        ekle("uyari", "Abone listesine ulaşılamadı: son bülten yalnız sabit listeye gitti", f"Son kayıt: {d.get('zaman', '?')}.",
             "abone.ekordion.com.tr ayakta mı ve GitHub'daki ABONE_ANAHTARI sunucudakiyle aynı mı bakılmalı; bu oturumda 'abone listesine bak' denebilir.")
    if d.get("kota_hatasi"):
        ekle("sorun", f"E-posta servisinin günlük payı doldu: son bültende {d['kota_hatasi']} alıcıya gönderilemedi",
             "Ücretsiz plan günde 100 e-postaya izin veriyor.", "Ücretli plana (aylık 20 dolar) geçmek ya da listeyi küçültmek gerekir — karar sizin.")
    if toplam >= 35:
        ekle("uyari", f"E-posta listesi ücretsiz sınıra yaklaştı: {toplam} alıcı",
             f"Sabit {d.get('sabit', 0)} + abone {d.get('abone', 0)}. Ücretsiz plan yaklaşık 45 alıcıya yetiyor; sınır dolunca yeni kayıtlar sıraya alınır, mevcut abonelerin e-postası aksamaz.",
             "Sınırı kaldırmak için e-posta servisinin aylık 20 dolarlık planı gerekir. Geçmek isterseniz söyleyin; sunucudaki sınırı yükseltirim.")
    else:
        ekle("bilgi", f"E-posta listesi: {toplam} alıcı (sabit {d.get('sabit', 0)} + abone {d.get('abone', 0)})"
             + (f" · onay bekleyen {d['bekliyor']}" if d.get("bekliyor") else ""))
    if sirada:
        ekle("uyari", f"{sirada} kişi abonelik sırasında bekliyor (liste dolu)", "", "Yer açılınca ya da sınır yükseltilince kendiliğinden onay e-postası alırlar.")


def kontrol_analiz(n):
    """Analiz yazıları (02.12.2026): Pazartesi 12:00 "Haftanın Analizi", Cuma 16:00 "Hafta Sonu Okuması". Bulut koşusu
    (analiz.yml) sabah bülteni bitince çalışır, yazıyı Claude ile üretir, analiz/derle.py her rakamı veriyle karşılaştırır.
    Denetimden geçemeyen yazı YAYIMLANMAZ ve neden analiz/durum.json'a yazılır — bu denetim onu bildirir.
    Kip 'deneme' iken e-posta yalnız site sahibine gider; kullanıcı isteyince analiz/ayar.json'da 'yayin' yapılır."""
    def depodan(yol):
        r = git("show", f"origin/main:{yol}")
        return r.stdout if r.returncode == 0 else None
    ham = depodan("analiz/ayar.json")
    if ham is None:
        return                                    # özellik henüz yayımlanmamış
    ayar = json.loads(ham)
    durum = json.loads(depodan("analiz/durum.json") or "{}")
    dizin = json.loads(depodan("site/data/analiz.json") or '{"yazilar": []}')["yazilar"]
    adlar = {"haftanin-analizi": "Haftanın Analizi", "hafta-sonu": "Hafta Sonu Okuması"}
    # denetlenecek gün: bugün analiz günüyse ve saat 09:00'u geçtiyse bugün; değilse son 4 gündeki en yakın analiz günü
    for geri in range(0, 5):
        g = n.date() - dt.timedelta(days=geri)
        ozel = next((o["tur"] for o in ayar.get("ozel", []) if o.get("tarih") == g.isoformat() and o.get("tur") in ayar["turler"]), None)
        tur = next((t for t, v in ayar["turler"].items() if v["gun"] == g.isoweekday()), None) or ozel      # ozel: tek seferlik yayın günü
        if not tur or (geri == 0 and n.hour < 9) or (not ozel and g.isoformat() < (ayar.get("baslangic") or "2026-12-04")):
            continue                              # baslangic: ilk yazı günü — ondan önceki günler için "üretilmedi" denmez
        yazi = next((y for y in dizin if y["tarih"] == g.isoformat() and y["tur"] == tur), None)
        kosu = next((k for k in reversed(durum.get("kosular", [])) if k.get("gun") == g.isoformat() and k.get("tur") == tur), None)
        if not yazi:
            if kosu and kosu.get("sonuc") == "uretilemedi":
                ekle("uyari", f"{g:%d.%m.%Y} {adlar[tur]} yayımlanmadı", (kosu.get("neden") or "")[:220],
                     "Rakam ya da editör denetiminden geçemeyen yazı bilerek yayımlanmaz. Bu oturumda 'analiz yazısına bak' denebilir.")
            elif geri == 0 and n.hour < 11:
                ekle("bilgi", f"Bugünün {adlar[tur]} yazısı henüz üretilmemiş (bulut koşusu sabah bülteninden sonra çalışır)")
            else:
                ekle("uyari", f"{g:%d.%m.%Y} {adlar[tur]} üretilmedi", "Bulut koşusu (Analiz yazısı) çalışmamış ya da tamamlanmamış görünüyor.",
                     "GitHub → Actions → 'Analiz yazısı (Pazartesi / Cuma)' koşusuna bakılmalı; sabah bülteni koşusu bitince kendiliğinden başlar.")
        else:
            e = durum.get("eposta", {}).get(yazi["id"], {})
            kip = "yayin" if e.get("yayin") else ("deneme" if e.get("deneme") else None)
            if e.get("durduruldu"):
                dd = e["durduruldu"]
                ekle("uyari" if dd.get("hata") else "bilgi", f"{g:%d.%m.%Y} {adlar[tur]} durduruldu: “{yazi['baslik'][:70]}”",
                     f"zamanlanmış {dd.get('zamanlanmis', 0)} e-postanın {dd.get('iptal_edilen', 0)} tanesi iptal edildi" + (f"; {dd['hata']} tanesi iptal EDİLEMEDİ (gönderilmiş olabilir)" if dd.get("hata") else ""))
            elif kip is None:
                ekle("uyari", f"{g:%d.%m.%Y} {adlar[tur]} hazır ama e-postası gönderilmemiş", f"“{yazi['baslik'][:90]}”",
                     "Analiz yazısı koşusundaki 'E-postayı gönder / zamanla' adımına bakılmalı (Resend anahtarı, alıcı listesi).")
            else:
                k = e[kip]
                nasil = (f"{k['zamanlandi'][11:16]} için tüm listeye zamanlandı" if k.get("zamanlandi") else "tüm listeye gönderildi") if kip == "yayin" else "deneme olarak yalnız size gönderildi"
                ekle("bilgi", f"{g:%d.%m.%Y} {adlar[tur]}: “{yazi['baslik'][:70]}” — {nasil}" + (f" ({k['hata']} alıcıda hata)" if k.get("hata") else ""))
        break
    if ayar.get("kip") != "yayin":
        ekle("bilgi", "Analiz yazıları deneme kipinde: e-posta yalnız size gidiyor, yazılar sitede listelenmiyor",
             "", "Listeye açmak için bu oturumda 'analiz yazılarını listeye aç' denebilir.")
    try:                                          # son 30 günün yaklaşık maliyeti (bilgi)
        kul = json.loads(depodan("analiz/kullanim.json") or "[]")
        alt = n.date() - dt.timedelta(days=30)
        son = [k for k in kul if dt.datetime.strptime(k["zaman"][:10], "%d.%m.%Y").date() >= alt]
        if son:
            usd = sum(k.get("usd") or 0 for k in son)
            ekle("bilgi", f"Analiz yazıları: son 30 günde {len(son)} koşu, yaklaşık {usd:.2f} USD (Claude API)")
    except Exception:
        pass


def rg_bulgulari(ayar, durum, kullanim, n):
    """Resmî Gazete Takibi (16.12.2026) → [(düzey, başlık, ayrıntı, öneri)]. Saf işlev (sınaması: kontrol/sinama/rg_sinama.py).
    Bulut koşusu (resmi-gazete.yml) gece yeni sayıyı işler; ilgili karar varsa e-posta 01:00'de gider. Sessiz arıza yolları:
    (1) sayı hiç işlenmiyor (siteye erişim, API anahtarı) · (2) özet denetimden geçmiyor · (3) e-posta gitmiyor ya da geç gidiyor
    · (4) harcama beklenenin üstünde (kullanıcıya söylenen tahmin ayda 3–6 USD)."""
    out = []
    islenen = durum.get("islenen", {})
    bas = ayar.get("baslangic", "")
    if durum.get("sorun"):
        out.append(("sorun", "Resmî Gazete takibi çalışmıyor", f"{durum['sorun'].get('zaman', '')} — {str(durum['sorun'].get('ne', ''))[:200]}",
                    "Bulut koşusu yeni sayıyı işleyemedi. Bu oturumda 'Resmî Gazete takibine bak' denebilir."))
    olagan = sorted(k for k in islenen if "M" not in k)
    son = olagan[-1] if olagan else None
    esik = (n.date() - dt.timedelta(days=0 if n.hour >= 9 else 1)).isoformat()      # yoklama 23:00–03:00: sabah bugünün sayısı işlenmiş olmalı
    if n.date().isoformat() > bas and (son is None or son < esik) and not durum.get("sorun"):
        out.append(("uyari", "Resmî Gazete'nin son sayıları işlenmemiş", f"son işlenen sayı: {son or 'yok'}",
                    "Gece koşuları çalışmamış ya da resmigazete.gov.tr'ye buluttan ulaşılamıyor. Actions → Resmî Gazete Takibi → Run workflow ile elle başlatılabilir."))
    kip = ayar.get("kip", "deneme")
    for k in sorted(islenen)[-4:]:
        v = islenen[k]
        if (n.date() - dt.date.fromisoformat(k[:10])).days > 2:
            continue
        if v.get("adet", 0) > v.get("ozetli", 0):
            out.append(("uyari", f"Resmî Gazete {k}: {v['adet'] - v.get('ozetli', 0)} kararın özeti çıkarılamadı",
                        "Özet otomatik denetimden geçmedi ya da metin okunamadı; sayfada ve e-postada yalnız resmî başlığı var.", ""))
        if not v.get("ozetli", v.get("adet")):       # özeti olmayan sayının e-postası gönderilmez (17.12.2026)
            continue
        e = durum.get("eposta", {}).get(k, {}).get(kip)
        if not e:
            out.append(("uyari", f"Resmî Gazete {k} e-postası gönderilmemiş ({v['adet']} ilgili karar var)", f"kip: {kip}",
                        "Sonraki koşu yeniden dener; 3 günden eski sayının e-postası gönderilmez."))
        elif kip == "yayin" and not e.get("zamanlandi"):
            try:
                z = dt.datetime.strptime(e["zaman"], "%d.%m.%Y %H:%M")
                hedef = dt.datetime.combine(dt.date.fromisoformat(k[:10]), dt.time(1, 0))
                if "M" not in k and z > hedef + dt.timedelta(minutes=20):
                    out.append(("bilgi", f"Resmî Gazete {k} e-postası 01:00 yerine {z:%H:%M}'de gitti",
                                "Sayı 01:00'den sonra yakalandı (GitHub zamanlayıcısı gecikti ya da gazete geç yayımlandı).", ""))
            except Exception:
                pass
    ay = 0.0
    for kosu in kullanim.get("kosular", []):
        try:
            if (n.replace(tzinfo=None) - dt.datetime.strptime(kosu["zaman"], "%d.%m.%Y %H:%M")).days < 30:
                ay += float(kosu.get("usd") or 0)
        except Exception:
            pass
    if ay > 8:
        out.append(("uyari", f"Resmî Gazete takibinin son 30 günlük Claude harcaması yaklaşık {ay:.1f} USD",
                    "Kullanıcıya söylenen tahmin ayda 3–6 USD idi.", "Kullanıcıya bildir; istenirse RG_MODEL değişkeni daha ucuz modele çevrilebilir."))
    return out


def kontrol_rezerv_excel(n):
    """Haftalık rezerv Excel'i (25.12.2026): her Cuma 10:00'da yalnız site sahibine e-posta (rezerv-excel.yml →
    net rezerv/haftalik_excel.py). Gönderim net rezerv/haftalik_excel_durum.json'a işlenir; Cuma 11:00'den sonra o günün
    kaydı yoksa ya da hata yazılmışsa söyler."""
    r = git("show", "origin/main:net rezerv/haftalik_excel_durum.json")
    if r.returncode != 0:
        return                                    # henüz ilk gönderim yapılmamış
    d = json.loads(r.stdout or "{}")
    cuma = n.date() - dt.timedelta(days=(n.isoweekday() - 5) % 7)
    if cuma == n.date() and n.hour < 11:
        cuma -= dt.timedelta(days=7)
    son = d.get("son_gonderim") or ""
    if son and son >= cuma.isoformat():
        ekle("bilgi", f"Haftalık rezerv Excel'i gönderildi ({dt.date.fromisoformat(son):%d.%m.%Y}; veri {d.get('son_veri', '?')})")
    elif son:                                     # ilk gönderimden önceki haftalar için uyarı verilmez
        h = d.get("hata") or {}
        ekle("uyari", f"{cuma:%d.%m.%Y} Cuma günkü rezerv Excel'i gönderilmedi", (h.get("neden") or "Koşu çalışmamış ya da tamamlanmamış görünüyor.")[:220],
             "GitHub → Actions → 'Haftalık Rezerv Excel'i (Cuma)' koşusuna bakılmalı; Run workflow ile yeniden gönderilebilir (Cuma günü).")


def kontrol_rg(n):
    def depodan(yol):
        r = git("show", f"origin/main:{yol}")
        return r.stdout if r.returncode == 0 else None
    ham = depodan("resmigazete/ayar.json")
    if ham is None:
        return                                    # özellik henüz yayımlanmamış
    for b in rg_bulgulari(json.loads(ham), json.loads(depodan("resmigazete/durum.json") or "{}"),
                          json.loads(depodan("resmigazete/kullanim.json") or "{}"), n):
        ekle(*b)


def ost_bulgulari(defter, paket, n):
    """Özel Sektör Tahvilleri (16.12.2026) → [(düzey, başlık, ayrıntı, öneri)]. Saf işlev (sınaması: kontrol/sinama/ost_sinama.py).
    Bulut koşusu her akşam KAP'tan yeni ihraçları çeker; vadesi gelen listeden düşer."""
    out = []
    son = defter.get("son_gun")
    esik = (n.date() - dt.timedelta(days=1 if n.hour >= 9 else 2)).isoformat()
    if not son or son < esik:
        out.append(("uyari", "Özel Sektör Tahvilleri güncellenmemiş", f"son taranan gün: {son or 'yok'}",
                    "Akşam koşusu çalışmamış ya da KAP'a ulaşılamamış. ost/tetik.txt'ye dokunup göndermek koşuyu başlatır."))
    bugun = n.date().isoformat()
    gecmis = [k["isin"] for k in paket.get("kiymetler", []) if k.get("vade", "9999") < bugun]
    if gecmis:
        out.append(("uyari", f"Özel Sektör Tahvilleri listesinde vadesi geçmiş {len(gecmis)} kıymet duruyor", ", ".join(gecmis[:5]),
                    "İtfa olan kıymet akşam koşusunda düşer; koşu iki gündür çalışmıyor olabilir."))
    eg = paket.get("egri_gun")                  # Hazine eğrisi (ost/egri.py, veri koşusunda çekilir): ihraçların "Hazine farkı" buna dayanır
    if "egri_gun" in paket and (not eg or eg < (n.date() - dt.timedelta(days=5)).isoformat()):
        out.append(("uyari", "Özel Sektör Tahvilleri: Hazine eğrisi güncellenmemiş", f"eğrinin son günü: {eg or 'yok'}",
                    "Yeni ihraçların Hazine farkı eski eğriyle hesaplanıyor. Veri koşusunda 'Hazine Getiri Eğrisi' adımına (ost/egri.py) bakın."))
    son3 = {(n.date() - dt.timedelta(days=g)).strftime("%d.%m.%Y") for g in range(3)}          # yalnız son üç günün bildirimleri (geçmiş taramasındakiler değil)
    yeni = [a for a in defter.get("alinmayan", []) if a.get("tarih") in son3]
    if yeni:
        out.append(("bilgi", f"Özel Sektör Tahvilleri: {len(yeni)} ihraç bildirimi okunamadığı için listeye alınmadı",
                    "; ".join(f"{a.get('ihracci', '')[:30]} ({a['bildirim']}): {a.get('neden', '')[:50]}" for a in yeni[:3]), ""))
    return out


def kontrol_ost(n):
    def depodan(yol):
        r = git("show", f"origin/main:{yol}")
        return r.stdout if r.returncode == 0 else None
    ham = depodan("ost/ost.json")
    if ham is None:
        return                                    # özellik henüz yayımlanmamış
    for b in ost_bulgulari(json.loads(ham), json.loads(depodan("site/data/ost.json") or "{}"), n):
        ekle(*b)


def fon_bulgulari(durum, canli_son_gun, n):
    """Yatırım Fonları (16.12.2026) → [(düzey, başlık, ayrıntı, öneri)]. Saf işlev (sınaması: kontrol/sinama/fon_sinama.py).
    durum: depodaki fon/durum.json; canli_son_gun: yayındaki data/fon/liste.json'un son veri günü (okunamadıysa None)."""
    out = []
    son = durum.get("son_gun")
    beklenen = n.date() - dt.timedelta(days=1)                 # dünden bu yana en az bir işlem günü verisi gelmiş olmalı
    while beklenen.weekday() >= 5:
        beklenen -= dt.timedelta(days=1)
    if n.weekday() < 5 and n.hour >= 13:
        pass                                                   # öğleden sonra bugünün verisi de beklenebilir ama tatil günleri yüzünden zorlanmaz
    if not son or son < (beklenen - dt.timedelta(days=1)).isoformat():
        out.append(("uyari", "Yatırım Fonları verisi güncellenmemiş", f"son veri günü: {son or 'yok'} (beklenen en az {beklenen - dt.timedelta(days=1):%d.%m.%Y})",
                    "Fon koşusu çalışmamış ya da TEFAS'a ulaşılamamış. fon/tetik.txt'ye dokunup göndermek koşuyu başlatır. "
                    "TEFAS en çok 5 yıl geriye veri verir; uzun süren kesinti arşivde kalıcı boşluk bırakır."))
    if canli_son_gun is None:
        out.append(("uyari", "Yatırım Fonları sayfasının veri dosyaları yayında yok", "data/fon/liste.json okunamadı",
                    "Bu dosyalar depoda tutulmaz, her yayında 'Fon dosyalarını kur' adımı üretir; adım bir iş akışında eksik ya da hatalı olabilir."))
    elif son and canli_son_gun < son and n.hour >= 9:
        out.append(("bilgi", "Yatırım Fonları: yayındaki fon dosyaları depodaki veriden eski", f"yayında {canli_son_gun}, depoda {son}", ""))
    return out


def kontrol_fon(n):
    r = git("show", "origin/main:fon/durum.json")
    if r.returncode != 0:
        return                                    # özellik henüz yayımlanmamış
    try:
        canli = json.loads(al(SITE + "/data/fon/liste.json", 40)).get("son_gun")
    except Exception:
        canli = None
    for b in fon_bulgulari(json.loads(r.stdout), canli, n):
        ekle(*b)


VIDEO_BAS = dt.date(2027, 1, 3)      # zamanlanmış video görevlerinin ilk günü
VIDEO_PLAN = ((6, 19, 5, "haftaya-bakis", "Haftaya Bakış"), (3, 19, 5, "haftanin-verileri", "Haftanın Verileri"), (4, 18, 35, "hafta-kapanisi", "Hafta Kapanışı"))


def video_bulgulari(kayitlar, n):
    """Haftalık videolar (02.01.2027: Perşembe/Cuma bölümleri iki hafta üst üste üretilmemişti, kullanıcı sorunca fark edildi).
    Üç yerel zamanlanmış görev (Pazar 19:05, Perşembe 19:05, Cuma 18:35) bölümü üretip yükler; bilgisayar kapalıysa kaçar.
    Son dört günde zamanı gelmiş her bölüm için yükleme kaydı aranır. kayitlar: podcast/yukle/yuklenenler.jsonl satırları. Saf işlev."""
    out = []
    for geri in range(0, 5):
        gun = n.date() - dt.timedelta(days=geri)
        for hg, sa, dk, on, ad in VIDEO_PLAN:
            if gun.weekday() != hg or gun < VIDEO_BAS:
                continue
            if n < dt.datetime(gun.year, gun.month, gun.day, sa, dk, tzinfo=TR) + dt.timedelta(hours=3):
                continue                                   # görev henüz çalışıyor olabilir
            if not any((k.get("dosya") or "").startswith(on) and (k.get("zaman") or "")[:10] >= gun.isoformat() for k in kayitlar):
                out.append(("uyari", f"{ad} videosu yüklenmemiş ({gun:%d.%m.%Y})", "yükleme kaydında bu bölüm yok",
                            "Zamanlanmış görev çalışmamış (bilgisayar kapalı olabilir), denetim tutmamış ya da YouTube izni düşmüş olabilir. "
                            "Bu oturumda 'kaçan videoyu hazırla' denebilir; izin için: python3 podcast/yukle/youtube_yukle.py --izin"))
    return out


def kontrol_video(n):
    yol = REPO / "podcast" / "yukle" / "yuklenenler.jsonl"
    if BULUT or not yol.exists():
        return                                             # video üretimi yalnız yerelde; bulut denetimi bu dosyayı göremez
    kayitlar = []
    for satir in yol.read_text(encoding="utf-8").splitlines():
        try:
            kayitlar.append(json.loads(satir))
        except ValueError:
            pass
    for b in video_bulgulari(kayitlar, n):
        ekle(*b)


def bilgi_banka():
    try:
        D = json.loads((REPO / "site" / "data" / "banka_kar.json").read_text(encoding="utf-8"))
        son = D["periods"][-1]
        var = {r["ad"] for r in D["ozet_tablo"][son]}
        eksik = sorted(b["ad"] for b in D["banks"] if b["ad"] not in var)
        ekle("bilgi", f"Banka verisi: {son[:4]} Ç{son[-1]} · {len(var)} banka" + (f" · raporu bekleyen: {', '.join(eksik[:6])}" if eksik else ""))
    except Exception:
        pass


def bildir(metin):
    """Kullanıcının dikkatini çeker: ekranda küçük bir pencere açar (osascript 'display dialog'; bir saat sonra kendiliğinden
    kapanır, betiği bekletmez). 'display notification' bu bilgisayarda görünmüyor (16.11.2026'da denendi: bildirim hiç çıkmadı) —
    yine de denenir, zararı yok."""
    guvenli = metin.replace("\\", " ").replace('"', "'")[:300]
    try:
        subprocess.run(["osascript", "-e", f'display notification "{guvenli}" with title "ekordion sabah kontrolü"'],
                       capture_output=True, timeout=15)
    except Exception:
        pass
    try:
        subprocess.Popen(["osascript", "-e", "tell me to activate", "-e",
                          f'display dialog "{guvenli}" with title "ekordion sabah kontrolü" buttons {{"Tamam"}} '
                          'default button "Tamam" with icon caution giving up after 3600'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    except Exception:
        pass


def eposta_bildir(sorun, uyari, n):
    """Buluttaki kontrolcünün bildirimi: sorunları site sahibine (BULTEN_ALICILAR'daki İLK adres) e-postayla yollar.
    Adres hiçbir yere yazdırılmaz. Günde bir e-posta: aynı güne ikinci istek Resend'de yinelenen sayılıp atlanır."""
    anahtar = os.environ.get("RESEND_API_KEY", "").strip()
    sys.path.insert(0, str(REPO / "haberler"))
    import aboneler as AB
    liste = AB.sabit_liste()
    if not anahtar or not liste:
        print("e-posta gönderilemedi: RESEND_API_KEY ya da alıcı listesi tanımlı değil")
        return False
    import html as H
    satir = lambda b: (f"<li style='margin:0 0 10px'><b>{H.escape(b['baslik'])}</b>"
                       + (f"<br><span style='color:#444'>{H.escape(b['ayrinti'])}</span>" if b["ayrinti"] else "")
                       + (f"<br><span style='color:#666'>Öneri: {H.escape(b['oneri'])}</span>" if b["oneri"] else "") + "</li>")
    govde = (f"<div style='font-family:Arial,sans-serif;font-size:15px;color:#1E3148;max-width:640px'>"
             f"<p>ekordion sabah kontrolü · {n:%d.%m.%Y %H:%M}</p><p><b>{len(sorun)} sorun bulundu.</b></p><ul>{''.join(satir(b) for b in sorun)}</ul>"
             + (f"<p>Uyarılar ({len(uyari)}):</p><ul>{''.join(satir(b) for b in uyari)}</ul>" if uyari else "")
             + "<p style='color:#666;font-size:13px'>Bu e-posta buluttaki otomatik kontrolden gelir; yalnız sorun olduğunda gönderilir.</p></div>")
    duz = "\n".join(["ekordion sabah kontrolü — %d sorun" % len(sorun)] + ["- " + b["baslik"] + (" — " + b["ayrinti"] if b["ayrinti"] else "") for b in sorun]
                    + (["", "Uyarılar:"] + ["- " + b["baslik"] for b in uyari] if uyari else []))
    yuk = {"from": os.environ.get("BULTEN_GONDEREN", "").strip() or "Ekordion Gündem <bulten@ekordion.com.tr>", "to": [liste[0]],
           "subject": f"ekordion kontrol: {len(sorun)} sorun — {sorun[0]['baslik'][:70]}", "html": govde, "text": duz}
    istek = urllib.request.Request("https://api.resend.com/emails", data=json.dumps(yuk).encode("utf-8"), method="POST",
                                   headers={"Authorization": f"Bearer {anahtar}", "Content-Type": "application/json",
                                            "User-Agent": "ekordion-kontrol", "Idempotency-Key": f"kontrol-{n:%Y%m%d}"})
    try:
        with urllib.request.urlopen(istek, timeout=30) as r:
            print(f"sorun bildirimi e-postası gönderildi (HTTP {r.status})")
            return True
    except urllib.error.HTTPError as e:
        print(f"e-posta gönderilemedi: HTTP {e.code}" + (" (bugün zaten gönderilmiş)" if e.code == 409 else ""))
    except Exception as e:
        print(f"e-posta gönderilemedi: {type(e).__name__}")
    return False


# ───────────────────────────── çalıştır ─────────────────────────────
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bildir", action="store_true", help="sorun varsa masaüstü bildirimi göster")
    ap.add_argument("--bildirim-deneme", action="store_true", help="yalnız bir deneme bildirimi göster ve çık")
    ap.add_argument("--kuru", action="store_true", help="durum kaydını ilerletme")
    ap.add_argument("--geri", type=float, help="pencere (saat); verilmezse son kontrolden bugüne")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--bulut", action="store_true", help="bulutta çalışıyor: yerel denetimleri atla, durum kaydını yazma")
    ap.add_argument("--eposta", action="store_true", help="sorun varsa site sahibine e-posta gönder")
    a = ap.parse_args()
    global BULUT
    BULUT = a.bulut
    if a.bildirim_deneme:
        bildir("Bildirim denemesi — bir şey yapmanız gerekmiyor."); print("deneme penceresi açıldı"); return
    n = simdi()
    durum = {}
    try:
        durum = json.loads(DURUM.read_text(encoding="utf-8"))
    except Exception:
        pass
    if a.geri:
        t0 = n - dt.timedelta(hours=a.geri)
    elif durum.get("son_kontrol"):
        t0 = max(dt.datetime.fromisoformat(durum["son_kontrol"]), n - dt.timedelta(days=7))
    else:
        t0 = n - dt.timedelta(hours=74 if n.weekday() == 0 else 26)

    for ad, f in (("GitHub", lambda: kontrol_github(t0, n)), ("sınama", lambda: kontrol_sinama(n)), ("site", lambda: kontrol_site(n)), ("bülten saati", lambda: kontrol_bulten_saati(t0, n)), ("depo", lambda: kontrol_depo(n)),
                  ("launchd", kontrol_launchd), ("yedek", lambda: kontrol_yedek(n)), ("KAP", lambda: kontrol_kap(t0, n)), ("BDDK", lambda: kontrol_bddk(t0, n)),
                  ("düzenleme", lambda: kontrol_duzenleme(n)), ("carry", lambda: kontrol_carry(n)), ("kredi kur sepeti", lambda: kontrol_kredi_kur(n)), ("hazine", lambda: kontrol_hazine(n)), ("veri koşusu", lambda: kontrol_kosu(n)), ("haftanın veri özeti", lambda: kontrol_haftalik(n)), ("takvim", lambda: kontrol_takvim(n)), ("elle işler", lambda: kontrol_elle_isler(n)), ("analiz", lambda: kontrol_analiz(n)), ("resmî gazete", lambda: kontrol_rg(n)), ("rezerv excel", lambda: kontrol_rezerv_excel(n)), ("özel sektör tahvilleri", lambda: kontrol_ost(n)), ("yatırım fonları", lambda: kontrol_fon(n)), ("videolar", lambda: kontrol_video(n)), ("abone", lambda: kontrol_abone(n)), ("banka", bilgi_banka)):
        if a.bulut and ad in ("depo", "launchd", "yedek", "KAP"):      # yerel bilgisayara ait denetimler
            continue
        try:
            f()
        except Exception as e:   # bir denetimin çökmesi diğerlerini durdurmasın; kendisi de bir bulgudur
            ekle("uyari", f"'{ad}' denetimi tamamlanamadı", f"{type(e).__name__}: {str(e)[:160]}")

    sorun = [b for b in bulgular if b["duzey"] == "sorun"]
    uyari = [b for b in bulgular if b["duzey"] == "uyari"]
    bilgi = [b for b in bulgular if b["duzey"] == "bilgi"]
    if not a.kuru and not a.bulut:
        DURUM.parent.mkdir(exist_ok=True)
        DURUM.write_text(json.dumps({"son_kontrol": n.isoformat(timespec="seconds"), "sorun": len(sorun), "uyari": len(uyari),
                                     "basliklar": [b["baslik"] for b in sorun + uyari]}, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.bildir and sorun:
        bildir(f"{len(sorun)} sorun: {sorun[0]['baslik'][:120]}" + (" (+%d)" % (len(sorun) - 1) if len(sorun) > 1 else "")
               + " — Claude'da 'Sabah kontrolü' oturumuna bakın.")
    if a.eposta and sorun:
        eposta_bildir(sorun, uyari, n)
    if a.json:
        print(json.dumps({"zaman": n.isoformat(timespec="seconds"), "pencere_baslangic": t0.isoformat(timespec="seconds"),
                          "sonuc": "SORUN VAR" if sorun else "YOLUNDA", "bulgular": bulgular}, ensure_ascii=False, indent=1))
    else:
        print(f"ekordion sağlık kontrolü · {n:%d.%m.%Y %H:%M} {GUNLER[n.weekday()]} · pencere: {t0:%d.%m %H:%M} → şimdi")
        for baslik, liste, im in ((f"SORUN ({len(sorun)})", sorun, "✗"), (f"UYARI ({len(uyari)})", uyari, "!"), ("BİLGİ", bilgi, "·")):
            if not liste:
                continue
            print(f"\n{baslik}")
            for b in liste:
                print(f" {im} {b['baslik']}")
                if b["ayrinti"]:
                    print(f"     {b['ayrinti']}")
                if b["oneri"]:
                    print(f"     öneri: {b['oneri']}")
        print(f"\nSONUÇ: {'SORUN VAR' if sorun else 'YOLUNDA'}" + (f" ({len(uyari)} uyarı)" if uyari and not sorun else ""))
    sys.exit(1 if sorun else 0)


if __name__ == "__main__":
    main()
