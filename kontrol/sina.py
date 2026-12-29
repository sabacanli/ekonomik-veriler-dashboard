#!/usr/bin/env python3
"""Bütün sınama takımlarını tek komutla, DONDURULMUŞ bir ağaçta çalıştırır.

    python3 kontrol/sina.py                  hepsi (çıkış kodu 0 = geçti, 1 = kalan var)
    python3 kontrol/sina.py faiz rezerv      yalnız adı geçen takımlar
    python3 kontrol/sina.py --liste          takımların listesi
    python3 kontrol/sina.py --ayrinti faiz   takımın bütün çıktısı
    python3 kontrol/sina.py --tut            geçici ağacı silme (yolunu yazar; hata ayıklamak için)
    python3 kontrol/sina.py --sabit HEAD     veriyi başka bir sürümden al (yeniden dondurmadan önce denemek için)

Neden dondurulmuş ağaç
    Takımlar kodu, depodaki gerçek veri dosyalarıyla birlikte sınar ("çekim kaydı yeniden oynatılınca depodaki dosyanın
    aynısı çıkmalı", "son hafta 27.11.2026" gibi). Veri her gün otomatik değişir; sınama canlı veriye baksaydı kod hiç
    değişmeden kalabilirdi (yanlış alarm). Bu yüzden her koşuda geçici bir klasöre şu ağaç kurulur:
        veri  → SABIT sürümündeki hâli (git'ten; otomasyonun ve veri girişinin yazdığı dosyalar — bkz. veri_mi)
        kod   → çalışma klasöründeki güncel hâli (commit edilmemiş değişiklikler dâhil)
    Takımlar o ağaçta, AĞ KAPALI çalışır. Sonuç: bir takım ancak kod (ya da elle tutulan takvim / iş listesi) değişirse kalır.

Bir takım kaldıysa
    1. Kod bilerek değiştiyse ve çıktı artık farklıysa: takımın beklentisini güncelle (kontrol/sinama/<ad>_sinama.py).
    2. Yeni bir veri kaynağı / alan için güncel veri gerekiyorsa: `--sabit HEAD` ile dene, tutmayan beklentileri düzelt,
       sonra aşağıdaki SABIT'i o sürümün kimliğiyle değiştir (yeniden dondurma).
    3. Çekim kayıtları (kontrol/sinama/veri/) yalnız yerelde, EVDS anahtarıyla yenilenir: kayıt dosyası silinir, takım
       canlı depoda doğrudan çalıştırılır (EKORDION_SINAMA=1 EVDS_API_KEY=… python3 kontrol/sinama/<ad>_sinama.py — ağ açık,
       yeni kayıt canlı veriyle karşılaştırılır), ardından veri o günün sürümüne yeniden dondurulur (madde 2).
       Resmî kurum dosyaları kayda konmadan önce yazar adı / e-posta gibi üst verisinden arındırılır.
       Buluttaki koşu hiçbir zaman ağa çıkmaz, anahtar görmez.

Yeni takım eklemek: kontrol/sinama/<ad>_sinama.py — başta `from _ortak import KOK, KAYIT`, sonda
    "SONUÇ: … (N denetim)" satırı ve çıkış kodu (0 geçti, 1 kaldı). Kendiliğinden listeye girer.

Bulutta: .github/workflows/sinama.yml her kod değişikliğinde bunu çalıştırır (Python 3.11 + en yeni kitaplıklar).
"""
import concurrent.futures
import fnmatch
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unicodedata
from pathlib import Path

KOK = Path(__file__).resolve().parents[1]

# Verinin dondurulduğu sürüm (07.12.2026; origin/main üzerinde). Değiştirmeden önce: python3 kontrol/sina.py --sabit <yeni>
SABIT = "99cb9b10f0d3e08030e889bcdf0fc02fcbcc0fc8"

# ── Hangi dosya "veri" (dondurulur), hangisi "kod" (güncel)? ──
# Veri: otomatik koşuların (veri-guncelle, gundem, analiz, bddk-aylik, yerel BDDK/KAP yayını) ya da elle veri girişinin
# yazdığı dosyalar. Geri kalan her şey koddur. kontrol/ altı her zaman günceldir (takımlar ve kayıtları orada).
VERI_KLASOR = ("site/data/", "site/raporlar/", "analiz/yazilar/", "bddk aylik/raw/", "bddk_data/",
               "duzenleme/olaylar/", "tcmb haftalık stok/output/")
VERI_DOSYA = {
    "site/sitemap.xml", "analiz/durum.json", "analiz/kullanim.json", "bddk aylik/gorunum.json", "bddk aylik/makro.json",
    "carry/carry_veri.json", "carry/resmi.json", "dolarizasyon/bddk_mevduat.json", "dolarizasyon/fon_dagilim.json", "ic borc/ic_borc.json", "ic borc/sahiplik.json", "duzenleme/dizin.json", "hazine ihale /urls.json",
    "hazine ihale /borclanma programi/program.json", "tcmb dogrudan alım/resmi_referans.json",
    "banka kar/kap_uyeler.json", "banka kar/turev_ek.json", "haberler/abone_durum.json",
}
VERI_DESEN = ("takvim/ulusal_*.json",)
VERI_UZANTI = (".xlsx", ".xls", ".csv")

# Takımlar: kontrol/sinama/*_sinama.py kendiliğinden bulunur; aşağıdakiler eski yerlerinde duran takımlardır.
EK_TAKIMLAR = [
    # (ad, komut — depo köküne göre, açıklama)
    ("haftalik", ["{py}", "kontrol/haftalik_sinama.py"], "Haftanın Veri Özeti: hesap, sayfa, e-posta tablosu"),
    ("akis", ["{py}", "kontrol/akis_sinama.py"], "iş akışı kararları (bülten türü, yedek koşu, analiz günü)"),
    ("tahvil", ["{py}", "kontrol/tahvil_sinama.py"], "Tahvil Hesaplama formülleri"),
    ("analiz", ["{py}", "kontrol/analiz_sinama/sina.py"], "analiz yazısı üretimi (sahte Claude sunucusu)"),
    ("menu", ["node", "kontrol/menu_sinama.mjs"], "menü ↔ sayfalar ↔ ana sayfa kartları"),
    ("gonderim", ["bash", "kontrol/sinama/gonderim_sinama.sh"], "veri koşusunun gönderimi: araya giren gönderimde paketler yeniden üretilir"),
    ("tetik", ["node", "kontrol/tetik_sinama.mjs"], "Cloudflare tetik çizelgesi (hangi saatte hangi iş; bülten yanlış saatte başlamaz)"),
]

# Her takımın en az kaç denetim yapması gerektiği (sessizce küçülen takım da bir hatadır). Denetim eklenince yükseltilebilir.
EN_AZ = {
    "alim": 124, "analitik": 28, "bddk_aylik": 29, "bddk_haftalik": 42, "bilesen": 32, "butce": 37, "cari": 32, "dolarizasyon": 25, "enflasyon_raporu": 39, "dunya": 52, "makro": 37, "egri": 63, "dth": 27, "finanshesabi": 25,
    "faiz": 59, "hazine": 12, "home": 29, "ic_borc": 46, "kontrol": 72, "kosu": 40, "kosucu": 50, "likidite": 27, "nakit": 38, "odeme": 15, "odemeler": 28, "ozkaynak": 22,
    "paket": 36, "piyasa": 37, "rezerv": 35, "stok": 21, "strateji": 122, "takvim_duzenleme": 28, "takvim_sabit": 166, "veri_bolumu": 61,
    "vericek": 30, "haftalik": 1000, "akis": 62, "analiz": 65, "menu": 225,
}

# Sayı yazmadığı için alt sınırı olmayan ama yine de bulunması gereken takımlar (silinir / adı değişirse koşu durur).
ZORUNLU_EK = {"tahvil"}

SURE_SINIRI = 900          # bir takım için saniye

# Takımlara GEÇİRİLMEYEN ortam değişkenleri: gizli değerler ve koşunun yapıldığı yere (bulut / yerel kabuk) özgü ayarlar.
# Böylece aynı kod her yerde aynı sonucu verir; bulut–yerel farkını sınayan takım değişkeni kendisi kurar.
ORTAM_ON = ("GITHUB_", "RUNNER_", "ACTIONS_", "ANTHROPIC_", "RESEND_", "BULTEN_", "ABONE_", "ANALIZ_", "HABER_", "DUZENLEME_",
            "SINAMA_")
ORTAM_SON = ("_API_KEY", "_TOKEN", "_ANAHTARI", "_SIFRESI", "_SECRET")
ORTAM_TAM = {"CI", "BANKA_DB", "SAHTE_AN", "SAHTE_PY"}


def nfc(s):
    return unicodedata.normalize("NFC", s)


def veri_mi(yol):
    """yol (depo köküne göre, / ayraçlı) dondurulacak bir veri dosyası mı?"""
    yol = nfc(yol)
    if yol.startswith("kontrol/"):
        return False
    if yol in VERI_DOSYA or yol.startswith(VERI_KLASOR) or yol.lower().endswith(VERI_UZANTI):
        return True
    return any(fnmatch.fnmatch(yol, d) for d in VERI_DESEN)


def git(*a, girdi=None, metin=True):
    return subprocess.run(["git", "-C", str(KOK), "-c", "core.quotepath=false", *a], capture_output=True, text=metin, input=girdi)


def surum_coz(ad):
    """Sürüm adını tam kimliğe çevirir; depoda yoksa (sığ kopya) origin'den getirmeyi dener."""
    r = git("rev-parse", "--verify", "--quiet", ad + "^{commit}")
    if r.returncode != 0 and re.fullmatch(r"[0-9a-f]{40}", ad):
        git("fetch", "--quiet", "--depth=1", "origin", ad)
        r = git("rev-parse", "--verify", "--quiet", ad + "^{commit}")
    if r.returncode != 0:
        raise SystemExit(f"✘ sınama verisinin sürümü ({ad}) bu depoda yok ve origin'den de getirilemedi.\n"
                         "  Depo geçmişi yeniden yazıldıysa kontrol/sina.py içindeki SABIT güncellenmeli (bkz. dosyanın başı).")
    return r.stdout.strip()


def agac_kur(hedef, sabit):
    """hedef klasörüne dondurulmuş ağacı kurar → (veri dosyası sayısı, kod dosyası sayısı)"""
    kimlik = surum_coz(sabit)
    r = git("archive", "--format=tar", kimlik, metin=False)
    if r.returncode != 0:
        raise SystemExit("✘ git archive çalışmadı: " + r.stderr.decode("utf-8", "replace")[:300])
    n_veri = 0
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tar:
        for uye in tar:
            if not uye.isfile() or not veri_mi(uye.name):
                continue
            p = hedef / uye.name
            p.parent.mkdir(parents=True, exist_ok=True)
            with tar.extractfile(uye) as kaynak, open(p, "wb") as f:
                shutil.copyfileobj(kaynak, f)
            n_veri += 1
    adlar = set()
    for secenek in (("ls-files", "-z"), ("ls-files", "-z", "--others", "--exclude-standard")):
        r = git(*secenek)
        if r.returncode != 0:
            raise SystemExit("✘ git ls-files çalışmadı: " + r.stderr[:300])
        adlar.update(a for a in r.stdout.split("\0") if a)
    n_kod = 0
    for a in sorted(adlar):
        if veri_mi(a):
            continue
        k = KOK / a
        if not k.is_file():
            continue                               # çalışma klasöründe silinmiş
        p = hedef / a
        p.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(k, p)
        n_kod += 1
    return n_veri, n_kod


def takimlar():
    """[(ad, komut, açıklama)] — ad: kısa ad ('faiz'); komut: depo köküne göre"""
    t = []
    for p in sorted((KOK / "kontrol" / "sinama").glob("*_sinama.py")):
        ilk = ""
        for s in p.read_text(encoding="utf-8").split("\n")[:12]:
            m = re.match(r'\s*"""(.*)', s)
            if m:
                ilk = m.group(1).strip().rstrip('"').strip()
                break
        t.append((p.stem[:-len("_sinama")], ["{py}", f"kontrol/sinama/{p.name}"], ilk))
    return t + [e for e in EK_TAKIMLAR if (KOK / e[1][1]).exists()]


def zorunlu():
    """Listede bulunması gereken takımlar: alt sınırı olanlar + ZORUNLU_EK."""
    return set(EN_AZ) | ZORUNLU_EK


DENETIM = re.compile(r"(\d+)\s+denetim")
GECTI_KALDI = re.compile(r"(\d+) geçti\s*[·,]\s*(\d+) kaldı")


def denetim_sayisi(stdout):
    """Takımın son satırlarından denetim sayısı ('… (59 denetim)' ya da '64 geçti · 1 kaldı'); yazmıyorsa None."""
    son = stdout.strip().split("\n")[-4:]
    sayilar = [int(m.group(1)) for s in son for m in DENETIM.finditer(s)]
    sayilar += [int(m.group(1)) + int(m.group(2)) for s in son for m in GECTI_KALDI.finditer(s)]
    return max(sayilar) if sayilar else None


def takim_ortami(agac, ag_kaydi):
    """Takımın çalışacağı ortam: gizli değerler ve yere özgü ayarlar süzülür, ağ bekçisi (ag_kapali) devreye alınır."""
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith(ORTAM_ON) or k.endswith(ORTAM_SON) or k in ORTAM_TAM)}
    env.update({
        "EKORDION_SINAMA": "1", "SINAMA_AG_KAYDI": str(ag_kaydi), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONIOENCODING": "utf-8",
        "PYTHONPATH": str(agac / "kontrol" / "sinama" / "ag_kapali"), "MPLBACKEND": "Agg",
    })
    return env


def bekci_devrede(agac, kayit_kl):
    """Ağ bekçisi gerçekten çalışıyor mu? Çalışmıyorsa takımlar fark edilmeden ağa açık koşardı → (devrede mi, açıklama).
    Deneme hiçbir yere bağlanmaz: ayrılmış bir alan adı (.invalid) ve belgeleme için ayrılmış bir adres (192.0.2.1)."""
    kayit = kayit_kl / "_bekci.ag"
    kod = ("import socket, sys\n"
           "n = 0\n"
           "try:\n    socket.getaddrinfo('bekci-denemesi.invalid', 443)\n"
           "except OSError as e:\n    n += 'sınamada ağ kapalı' in str(e)\n"
           "s = socket.socket(); s.settimeout(2)\n"
           "try:\n    s.connect(('192.0.2.1', 9))\n"
           "except OSError as e:\n    n += 'sınamada ağ kapalı' in str(e)\n"
           "finally:\n    s.close()\n"
           "sys.exit(0 if n == 2 else 3)\n")
    try:
        r = subprocess.run([sys.executable, "-c", kod], cwd=agac, env=takim_ortami(agac, kayit), capture_output=True,
                           text=True, encoding="utf-8", errors="replace", timeout=60)
    except subprocess.TimeoutExpired:
        return False, "deneme 60 saniyede bitmedi"
    yazilan = kayit.read_text(encoding="utf-8") if kayit.exists() else ""
    if r.returncode != 0:
        return False, f"bağlantı denemesi engellenmedi (çıkış {r.returncode}) {r.stderr.strip()[-200:]}"
    if "bekci-denemesi.invalid" not in yazilan or "192.0.2.1" not in yazilan:
        return False, "engellenen deneme kayda yazılmadı"
    return True, ""


def kos(agac, takim, kayit_kl):
    """Takımı dondurulmuş ağaçta çalıştırır → sözlük (ad, kod, sayi, sure, cikti, ag)"""
    ad, komut, _ = takim
    if komut[0] == "node" and not shutil.which("node"):
        bulutta = os.environ.get("GITHUB_ACTIONS") == "true"
        return {"ad": ad, "kod": 1 if bulutta else None, "sayi": None, "sure": 0.0, "cikti": "node bulunamadı", "ag": []}
    ag_kaydi = kayit_kl / f"{ad}.ag"
    env = takim_ortami(agac, ag_kaydi)             # takımlar gerçek anahtar / alıcı görmez; bulut–yerel farkını kendileri sahteler
    t0 = time.time()
    try:
        r = subprocess.run([sys.executable if x == "{py}" else x for x in komut], cwd=agac, env=env,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=SURE_SINIRI)
        kod, stdout = r.returncode, r.stdout or ""
        cikti = stdout + (("\n── hata akışı ──\n" + r.stderr) if r.stderr.strip() else "")
    except subprocess.TimeoutExpired as e:
        stdout = e.stdout if isinstance(e.stdout, str) else (e.stdout or b"").decode("utf-8", "replace")
        kod, cikti = 124, f"{stdout}\n✘ süre sınırı ({SURE_SINIRI} sn) aşıldı"
    ag = sorted(set(ag_kaydi.read_text(encoding="utf-8").split("\n")) - {""}) if ag_kaydi.exists() else []
    return {"ad": ad, "kod": kod, "sayi": denetim_sayisi(stdout), "sure": time.time() - t0, "cikti": cikti, "ag": ag}


def kalan_satirlar(cikti, en_cok=25):
    s = [x for x in cikti.split("\n") if "✘" in x or "Traceback" in x or "Error" in x]
    son = [x for x in cikti.strip().split("\n")[-6:] if x not in s]
    return (s[:en_cok] + (["   …"] if len(s) > en_cok else []) + son)


def main():
    arg = sys.argv[1:]
    sec = {"liste": "--liste" in arg, "ayrinti": "--ayrinti" in arg, "tut": "--tut" in arg, "sirali": "--sirali" in arg}
    sabit = SABIT
    if "--sabit" in arg:
        i = arg.index("--sabit")
        sabit = arg[i + 1]
        del arg[i:i + 2]
    istenen = [a[:-len("_sinama")] if a.endswith("_sinama") else a for a in arg if not a.startswith("--")]
    hepsi = takimlar()
    if sec["liste"]:
        for ad, komut, acik in hepsi:
            print(f"  {ad:18} {acik[:110]}")
        return 0
    bilinmeyen = [a for a in istenen if a not in {t[0] for t in hepsi}]
    if bilinmeyen:
        print("✘ böyle bir takım yok:", ", ".join(bilinmeyen), "· liste: python3 kontrol/sina.py --liste")
        return 2
    kayip = sorted(zorunlu() - {t[0] for t in hepsi})
    if kayip:                                     # sessizce eksilen takım: dosyası silinmiş ya da adı değişmiş
        print(f"SONUÇ: SINAMA KOŞULAMADI — şu takımlar yerinde yok: {', '.join(kayip)}.\n"
              "  Bilerek kaldırıldıysa kontrol/sina.py içindeki EN_AZ / ZORUNLU_EK listesinden de çıkarılmalı.")
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::error title=Sınama koşulamadı::Yerinde olmayan takım: {', '.join(kayip)}")
        return 1
    secilen = [t for t in hepsi if not istenen or t[0] in istenen]

    agac = Path(tempfile.mkdtemp(prefix="ekordion_sinama_"))
    kayit_kl = Path(tempfile.mkdtemp(prefix="ekordion_sinama_kayit_"))
    try:
        t0 = time.time()
        n_veri, n_kod = agac_kur(agac, sabit)
        print(f"sınama ağacı: veri {sabit[:7]} sürümünden ({n_veri} dosya) + güncel kod ({n_kod} dosya) · "
              f"Python {sys.version.split()[0]} · {time.time() - t0:.1f} sn")
        devrede, neden = bekci_devrede(agac, kayit_kl)
        if not devrede:
            print(f"\nSONUÇ: SINAMA KOŞULAMADI — ağ bekçisi devrede değil ({neden}).\n"
                  "  Takımlar ağa açık koşardı; kontrol/sinama/ag_kapali/sitecustomize.py yüklenmiyor olabilir.")
            if os.environ.get("GITHUB_ACTIONS") == "true":
                print(f"::error title=Sınama koşulamadı::Ağ bekçisi devrede değil ({neden})")
            return 1
        isci = 1 if sec["sirali"] else max(1, min(4, os.cpu_count() or 1, len(secilen)))
        with concurrent.futures.ThreadPoolExecutor(max_workers=isci) as havuz:
            isler = [havuz.submit(kos, agac, t, kayit_kl) for t in secilen]
            sonuclar = []
            for t, f in zip(secilen, isler):
                s = f.result()
                sonuclar.append(s)
                az = s["kod"] == 0 and s["ad"] in EN_AZ and (s["sayi"] or 0) < EN_AZ[s["ad"]]
                if s["kod"] is None:
                    print(f"  – {s['ad']:18} atlandı ({s['cikti']})")
                    continue
                gecti = s["kod"] == 0 and not s["ag"] and not az
                s["gecti"] = gecti
                sayi = f"{s['sayi']:5d} denetim" if s["sayi"] is not None else "            "
                print(f"  {'✔' if gecti else '✘'} {s['ad']:18} {sayi}  {s['sure']:5.1f} sn" + ("" if gecti else "   ← KALDI"))
                if s["ag"]:
                    print("      ağa çıkmaya çalıştı (sınamada ağ kapalı; çağrı sahtelenmemiş):", ", ".join(s["ag"][:6]))
                if az:
                    print(f"      denetim sayısı azalmış: {s['sayi']} (en az {EN_AZ[s['ad']]} olmalı; bilerek azaltıldıysa kontrol/sina.py → EN_AZ)")
                if sec["ayrinti"] or not gecti:
                    for x in (s["cikti"].rstrip().split("\n") if sec["ayrinti"] else kalan_satirlar(s["cikti"])):
                        print("      " + x)
        kosan = [s for s in sonuclar if s["kod"] is not None]
        kalan = [s["ad"] for s in kosan if not s["gecti"]]
        toplam = sum(s["sayi"] or 0 for s in kosan)
        atlanan = len(sonuclar) - len(kosan)
        ek = f" · {atlanan} takım atlandı" if atlanan else ""
        if kalan:
            print(f"\nSONUÇ: {len(kalan)} TAKIM KALDI ({', '.join(kalan)}) · {len(kosan)} takım, {toplam} denetim{ek} · {time.time() - t0:.0f} sn")
            if os.environ.get("GITHUB_ACTIONS") == "true":          # sabah kontrolcüsü bu iletiyi koşunun ek açıklamasından okur
                print(f"::error title=Sınama kaldı::Kalan takım: {', '.join(kalan)} ({len(kosan)} takımdan {len(kalan)}) — yerelde: python3 kontrol/sina.py {' '.join(kalan)}")
            return 1
        print(f"\nSONUÇ: {len(kosan)} takımın hepsi geçti ({toplam} denetim){ek} · {time.time() - t0:.0f} sn")
        if os.environ.get("GITHUB_ACTIONS") == "true":              # koşunun herkese açık özeti (günlüğe girmeden okunabilsin)
            print(f"::notice title=Sınama geçti::{len(kosan)} takım, {toplam} denetim{ek} · Python {sys.version.split()[0]}")
        return 0
    finally:
        if sec["tut"]:
            print("ağaç duruyor:", agac)
        else:
            shutil.rmtree(agac, ignore_errors=True)
        shutil.rmtree(kayit_kl, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
