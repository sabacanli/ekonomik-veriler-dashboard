#!/usr/bin/env python3
"""bddk aylik (fetch_bddk.py, update.py, makro.py) sınaması. Ağ kullanılmaz: bddk_aylik_kayit.py'nin
kaydettiği gerçek yanıtlar oynatılır. Dosyalar geçici klasöre yazılır; alt süreç (rapor, e-posta) çalıştırılmaz."""
import contextlib, copy, datetime as dt, importlib, io, json, os, shutil, sys, tempfile, time
from pathlib import Path

from _ortak import KOK, KAYIT      # noqa: E402
SCR = KAYIT
sys.path.insert(0, str(KOK / "bddk aylik"))
import requests                 # noqa: E402
import fetch_bddk as F          # noqa: E402
import update as U              # noqa: E402
import makro as MK              # noqa: E402

KAYIT = json.loads((SCR / "bddk_aylik_yanitlar.json").read_text(encoding="utf-8"))
sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


class Yanit:
    def __init__(self, metin, durum=200):
        self.text, self.status_code = metin, durum

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.exceptions.HTTPError(f"{self.status_code}")

    def json(self):
        return json.loads(self.text)


class Ag:
    """requests.post sahtesi. boz(anahtar, sözlük) → değiştirilmiş yanıt; dusen: {anahtar: kaç kez hata versin}"""
    def __init__(self, boz=None, dusen=None, yok_sonrasi=(2026, 10)):
        self.boz, self.dusen, self.yok_sonrasi, self.istek = boz, dict(dusen or {}), yok_sonrasi, []

    def __call__(self, url, data=None, **kw):
        d = dict((k, v) for k, v in data if k != "taraf")
        y, m = int(d["yil"]), int(d["ay"])
        anahtar = f"{d['tabloNo']}|{y}|{m}|{d['paraBirimi']}"
        self.istek.append(anahtar)
        if self.dusen.get(anahtar, 0) > 0:
            self.dusen[anahtar] -= 1
            raise requests.exceptions.ConnectionError("sınama: bağlantı kurulamadı")
        if (y, m) > self.yok_sonrasi:
            return Yanit(json.dumps({"success": False, "error": f"{y} yılının en son {self.yok_sonrasi[1]} ayına ait veri bulunmaktadır!"}))
        if anahtar not in KAYIT:
            raise AssertionError(f"kayıtta olmayan istek: {anahtar}")
        j = json.loads(KAYIT[anahtar])
        if self.boz:
            j = self.boz(anahtar, j) or j
        return Yanit(json.dumps(j))


def ortam(ag, bugun=dt.date(2026, 12, 6)):
    """requests.post, time.sleep ve bugünün tarihini sahteler → geri alma işlevi"""
    eski = (requests.post, time.sleep, dt.date)

    class Tarih(dt.date):
        @classmethod
        def today(cls):
            return cls(bugun.year, bugun.month, bugun.day)

    requests.post, time.sleep, dt.date = ag, (lambda s: None), Tarih

    def geri():
        requests.post, time.sleep, dt.date = eski
    return geri


print("■ 1  'bu dönem yok' ile 'sorgu düştü' ayrımı")
ag = Ag(); geri = ortam(ag)
try:
    sina(F.ay_var_mi(2026, 10) is True and F.ay_var_mi(2026, 11) is False, "Ekim var, Kasım yok (BDDK'nın kendi yanıtı)")
    sina(ag.istek.count("1|2026|11|TL") == 1, "'dönem yok' yanıtı yeniden denenmez", str(ag.istek))
    sina(F.latest_available() == "2026-10", "son yayımlanan ay: 2026-10")
finally:
    geri()

ag = Ag(dusen={"1|2026|10|TL": 2}); geri = ortam(ag)
try:
    sina(F.latest_available() == "2026-10" and ag.istek.count("1|2026|10|TL") == 3, "Ekim sorgusu iki kez düşüp üçüncüde geçti → 2026-10")
finally:
    geri()

ag = Ag(dusen={"1|2026|10|TL": 99}); geri = ortam(ag)
try:
    try:
        r = F.latest_available(); hata = None
    except BaseException as e:
        r, hata = None, e
    sina(r is None and isinstance(hata, requests.exceptions.ConnectionError), "Ekim sorgusu hep düşüyor → istisna (eskiden 2026-09 dönerdi)", f"dönen {r!r}, {type(hata).__name__}")
    sina("1|2026|9|TL" not in ag.istek, "Eylül'e hiç bakılmadı (geriye gidilmedi)", str(ag.istek))
finally:
    geri()


def basarisiz(anahtar, j):
    if anahtar == "1|2026|10|TL":
        return {"success": False, "error": "Beklenmeyen bir hata oluştu"}


ag = Ag(boz=basarisiz); geri = ortam(ag)
try:
    try:
        r = F.latest_available(); hata = None
    except BaseException as e:
        r, hata = None, e
    sina(r is None and isinstance(hata, RuntimeError) and "BDDK servisi hata döndürdü" in str(hata) and ag.istek.count("1|2026|10|TL") == 3,
         "servis 'success: false' (başka nedenle) → üç deneme, sonra istisna; geriye gidilmez", f"dönen {r!r}, {hata!r}")
finally:
    geri()

print("\n■ 2  update.py --otomatik: geriye gitmez, yanlış ayı üretmez")


def guncelle(ag, arg, sitede="2026-10", bugun=dt.date(2026, 12, 6), bozuk_site=False):
    """update.main()'i geçici site klasörüyle çalıştırır; alt süreçler kaydedilir, çalıştırılmaz."""
    d = Path(tempfile.mkdtemp(prefix="bddkay_"))
    (d / "site" / "data").mkdir(parents=True)
    if sitede:
        (d / "site" / "data" / "bankacilik.json").write_text("{bozuk" if bozuk_site else json.dumps({"donem": sitede}), encoding="utf-8")
    cagri, gh = [], d / "gh_output"
    eski = (U.BASE, U.subprocess.check_call, U.subprocess.call, sys.argv, os.environ.get("GITHUB_OUTPUT"))

    def sahte(komut, **kw):
        cagri.append(Path(komut[1]).name + " " + " ".join(str(x) for x in komut[2:]))
        if Path(komut[1]).name == "rapor.py":
            Path(komut[2]).write_bytes(b"%PDF sahte")
        if Path(komut[1]).name == "build_xlsx.py":
            Path(komut[2]).write_bytes(b"xlsx sahte")
        return 0

    U.BASE, U.subprocess.check_call, U.subprocess.call = d, sahte, sahte
    sys.argv = ["update.py", *arg]
    os.environ["GITHUB_OUTPUT"] = str(gh)
    geri = ortam(ag, bugun)
    tampon, hata = io.StringIO(), None
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(tampon):
            U.main()
    except SystemExit as e:
        hata = e
    except Exception as e:
        hata = e
    finally:
        geri()
        U.BASE, U.subprocess.check_call, U.subprocess.call, sys.argv = eski[:4]
        os.environ.pop("GITHUB_OUTPUT", None)
        if eski[4]:
            os.environ["GITHUB_OUTPUT"] = eski[4]
    cikti = dict(x.split("=", 1) for x in gh.read_text().splitlines()) if gh.exists() else {}
    shutil.rmtree(d, ignore_errors=True)
    if hata is not None:
        print(f"      çıkış: {str(hata)[:220]}")
    return hata, cagri, cikti, tampon.getvalue()


hata, cagri, cikti, metin = guncelle(Ag(), ["--otomatik"])
sina(hata is None and cagri == [] and cikti.get("yeni") == "false", "olağan gün (sitede Ekim, BDDK'da Ekim): hiçbir şey üretilmez", f"{hata!r} {cagri} {cikti}")

hata, cagri, cikti, metin = guncelle(Ag(dusen={"1|2026|10|TL": 99}), ["--otomatik"])
sina(isinstance(hata, SystemExit) and hata.code not in (0, None) and cagri == [] and "yeni" not in cikti,
     "Ekim sorgusu düşüyor: koşu hata ile biter, rapor ÜRETİLMEZ, 'yeni=true' YAZILMAZ (e-posta adımı çalışmaz)", f"{hata!r} {cagri} {cikti}")
sina("son yayımlanan ay belirlenemedi" in str(hata), "neden açık yazılı", str(hata))

# İkinci güvence: latest_available yine de eski ay döndürürse (ör. BDDK geçici olarak eski ayı gösteriyor)
hata, cagri, cikti, metin = guncelle(Ag(yok_sonrasi=(2026, 9)), ["--otomatik"])
sina(isinstance(hata, SystemExit) and "ESKİ görünüyor" in str(hata) and cagri == [] and "yeni" not in cikti,
     "BDDK 'son ay Eylül' diyor, sitede Ekim var: geriye gidilmez, rapor üretilmez", f"{hata!r} {cagri} {cikti}")

hata, cagri, cikti, metin = guncelle(Ag(), ["--otomatik"], sitede="2026-09")
sina(hata is None and cikti.get("yeni") == "true" and cikti.get("donem") == "2026-10" and any(c.startswith("fetch_bddk.py --start 2022-01 --end 2026-10") for c in cagri),
     "yeni ay geldi (sitede Eylül, BDDK'da Ekim): rapor üretilir", f"{hata!r} {cagri[:2]} {cikti}")

hata, cagri, cikti, metin = guncelle(Ag(), ["--donem", "2026-09"])
sina(hata is None and cikti.get("donem") == "2026-09" and cikti.get("yeni") == "true", "elle '--donem 2026-09': eski ay bilerek yeniden üretilebilir", f"{hata!r} {cikti}")

hata, cagri, cikti, metin = guncelle(Ag(), ["--otomatik"], bozuk_site=True)
sina(isinstance(hata, SystemExit) and "bankacilik.json okunamadı" in str(hata) and cagri == [], "sitedeki paket okunamıyor: aynı ay yeniden üretilip gönderilmez", f"{hata!r} {cagri}")

hata, cagri, cikti, metin = guncelle(Ag(), ["--otomatik"], sitede=None)
sina(hata is None and cikti.get("yeni") == "true", "ilk kurulum (sitede paket yok): rapor üretilir", f"{hata!r} {cikti}")

print("\n■ 3  fetch_bddk.calis: eksik grup/ay varsa hiçbir dosya yazılmaz")
GERCEK = KOK / "bddk aylik" / "raw"


def cek(ad, boz=None, dusen=None, start="2026-09", end="2026-10"):
    print(f"\n   · {ad}")
    d = Path(tempfile.mkdtemp(prefix="raw_"))
    for f in GERCEK.glob("*.txt"):
        shutil.copy(f, d / f.name)
    once = {f.name: f.read_bytes() for f in d.glob("*.txt")}
    ag = Ag(boz=boz, dusen=dusen)
    geri = ortam(ag)
    tampon, hata = io.StringIO(), None
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(tampon):
            F.calis(start, end, out=str(d))
    except BaseException as e:
        hata = e
    finally:
        geri()
    sonra = {f.name: f.read_text(encoding="utf-8") for f in d.glob("*.txt")}
    degisen = [n for n in sonra if sonra[n].encode("utf-8") != once.get(n)]
    shutil.rmtree(d, ignore_errors=True)
    if hata is not None:
        print(f"      {type(hata).__name__}: {str(hata)[:260]}")
    return hata, sonra, degisen


hata, sonra, degisen = cek("olağan: 2026-09 → 2026-10")
sina(hata is None, "çıkış temiz", repr(hata))
uyum = True
for ad, metin in sonra.items():
    asil = {x.split("|")[0]: x for x in (GERCEK / ad).read_text(encoding="utf-8").splitlines() if x.strip()}
    for x in metin.splitlines():
        if x.strip() and asil.get(x.split("|")[0]) != x:
            uyum = False
            print("      FARK", ad, x[:80], "≠", str(asil.get(x.split("|")[0]))[:80])
            break
sina(uyum, "üretilen her satır depodaki dosyadaki aynı satırla birebir aynı (kod değişikliği veriyi değiştirmedi)")
say = {ad[:-4]: len([x for x in m.splitlines() if x.strip()]) for ad, m in sonra.items()}
sina(say == {"T1": 14, "T2": 14, "T4": 14, "T4B": 14, "T6": 14, "T10": 14, "T12": 14, "T16": 14, "TX": 14, "TU": 2, "TS": 14}, "satır sayıları: 2 ay × 7 grup (TU: 2, TS: 14)", str(say))


def grupsuz(anahtar, j):
    if anahtar == "4|2026|9|TL":
        j["Json"]["data"]["rows"] = [x for x in j["Json"]["data"]["rows"] if x["cell"][0] != "Katılım"]
        return j


hata, sonra, degisen = cek("Eylül'de 4 numaralı tabloda Katılım grubu gelmiyor (eskiden sessizce atlanır, dosya kısa yazılırdı)", boz=grupsuz)
sina(isinstance(hata, SystemExit) and "EKSİK VERİ" in str(hata) and "KB2609" in str(hata), "EKSİK VERİ hatası; hangi grup/ay yazılı", repr(hata)[:200])
sina(degisen == [], "hiçbir dosya değişmedi (önceki veri duruyor)", str(degisen))


def satirsiz(anahtar, j):
    if anahtar == "1|2026|10|TL":
        j["Json"]["data"]["rows"] = [x for x in j["Json"]["data"]["rows"] if not (x["cell"][0] == "Mevduat-Kamu" and x["cell"][1] == 22)]
        return j


hata, sonra, degisen = cek("Ekim bilançosunda kamu bankalarının bir satırı eksik (kırpık yanıt)", boz=satirsiz)
sina(isinstance(hata, SystemExit) and "KA2610" in str(hata) and degisen == [], "EKSİK VERİ; dosyalar değişmedi", repr(hata)[:200] + str(degisen))

hata, sonra, degisen = cek("bir tablo isteği sürekli düşüyor", dusen={"12|2026|10|TL": 99})
sina(hata is not None and degisen == [], "koşu hata ile biter; dosyalar değişmedi", repr(hata)[:120] + str(degisen))

hata, sonra, degisen = cek("bitiş ayı yayımlanmamış (2026-11)", end="2026-11")
sina(isinstance(hata, F.DonemYok) and degisen == [], "DonemYok; dosyalar değişmedi", repr(hata)[:120] + str(degisen))

print("\n■ 4  makro.py: boş ya da geride kalan yanıt önbelleği silmez")
ONB = json.loads((KOK / "bddk aylik" / "makro.json").read_text(encoding="utf-8"))


def makro(ad, reel=None, basabas=None):
    print(f"\n   · {ad}")
    d = Path(tempfile.mkdtemp(prefix="makro_"))
    out = d / "makro.json"
    shutil.copy(KOK / "bddk aylik" / "makro.json", out)
    once = out.read_bytes()
    eski = (MK.OUT, MK.KEY, MK.seri, MK.basabas_cek)
    MK.OUT, MK.KEY = out, "sinama"
    MK.seri = lambda codes, bas, son, extra="": copy.deepcopy(reel(ONB["reel_sektor_fx"]) if reel else ONB["reel_sektor_fx"])
    MK.basabas_cek = lambda son: copy.deepcopy(basabas(ONB["basabas"]) if basabas else ONB["basabas"])
    tampon = io.StringIO()
    try:
        with contextlib.redirect_stdout(tampon):
            MK.main()
    finally:
        MK.OUT, MK.KEY, MK.seri, MK.basabas_cek = eski
    yeni = json.loads(out.read_text(encoding="utf-8"))
    degisti = out.read_bytes() != once
    shutil.rmtree(d, ignore_errors=True)
    for x in tampon.getvalue().splitlines():
        if "~" in x:
            print("      " + x.strip()[:200])
    return yeni, degisti


def ham(rows):          # MK.main kendi biçimlendirmesini yapar: tarih 'YYYY-M' beklenir
    return [dict(r, tarih=f"{int(r['tarih'][:4])}-{int(r['tarih'][5:7])}") for r in rows]


yeni, degisti = makro("olağan", reel=ham)
sina(yeni["reel_sektor_fx"] == ONB["reel_sektor_fx"] and yeni["basabas"] == ONB["basabas"], "iki seri de önbellektekiyle aynı")
yeni, degisti = makro("reel sektör yanıtı BOŞ (HTTP 200, kayıt yok)", reel=lambda r: [])
sina(len(yeni["reel_sektor_fx"]) == len(ONB["reel_sektor_fx"]) and yeni["reel_sektor_fx"], "önbellekteki 225 ay duruyor (eskiden boş liste yazılırdı)", str(len(yeni["reel_sektor_fx"])))
yeni, degisti = makro("reel sektör yanıtı kırpık (son 3 ay yok)", reel=lambda r: ham(r)[:-3])
sina(yeni["reel_sektor_fx"] == ONB["reel_sektor_fx"], "önbellek duruyor")
yeni, degisti = makro("başabaş serisi kırpık", reel=ham, basabas=lambda r: r[:-2])
sina(yeni["basabas"] == ONB["basabas"] and yeni["reel_sektor_fx"] == ONB["reel_sektor_fx"], "başabaş önbelleği duruyor; reel sektör yazıldı")
yeni, degisti = makro("ikisi de boş", reel=lambda r: [], basabas=lambda r: [])
sina(not degisti, "dosya hiç yazılmadı")
ek = dict(ONB["reel_sektor_fx"][-1], tarih="2026-10")
yeni, degisti = makro("yeni ay geldi", reel=lambda r: ham(r + [ek]))
sina(len(yeni["reel_sektor_fx"]) == len(ONB["reel_sektor_fx"]) + 1 and yeni["reel_sektor_fx"][-1]["tarih"] == "2026-10", "yeni ay eklendi")

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
