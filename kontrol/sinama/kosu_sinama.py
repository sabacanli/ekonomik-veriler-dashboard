#!/usr/bin/env python3
"""kontrol/kosu_durumu.py + site_export.main() 'bir paket düşerse öbürleri yayımlanır, düşen kayda geçer' sınaması
. Paketler geçici klasöre yazılır; depodaki site/ klasörüne dokunulmaz, ağ kullanılmaz."""
import contextlib, datetime as dt, importlib.util, io, json, os, shutil, sys, tempfile
from pathlib import Path

from _ortak import KOK, KAYIT      # noqa: E402
sys.path.insert(0, str(KOK))
spec = importlib.util.spec_from_file_location("kosu_durumu", KOK / "kontrol" / "kosu_durumu.py")
kd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kd)
import site_export as s      # noqa: E402

sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


TR = dt.timezone(dt.timedelta(hours=3))
d = Path(tempfile.mkdtemp(prefix="kosu_"))
f = d / "kosu.json"

print("■ 1  durum dosyası: yazma kuralları")
sina(kd.oku(f) == {"cekim": {}, "paket": {}, "kart": {}}, "dosya yokken boş kayıt okunur")
sina(kd.guncelle("cekim", ["A", "B"], {}, dosya=f) is True and f.exists(), "ilk koşu: dosya oluşur (sorun yokken de)")
ilk_icerik, ilk_mt = f.read_bytes(), f.stat().st_mtime_ns
sina(kd.guncelle("cekim", ["A", "B"], {}, dosya=f) is False and f.read_bytes() == ilk_icerik and f.stat().st_mtime_ns == ilk_mt,
     "değişiklik yokken dosya yeniden YAZILMAZ (boş commit üretmez)")
t1 = dt.datetime(2026, 12, 7, 8, 20, tzinfo=TR)
sina(kd.guncelle("cekim", ["A", "B"], {"B": "HATA: EVDS boş yanıt verdi (TP.AB.A01, 01-01-2026 → 07-12-2026)"}, dosya=f, an=t1), "B düştü: dosya değişti")
e = kd.oku(f)["cekim"].get("B") or {}
sina(e.get("kosu") == 1 and e.get("ilk") == "07.12.2026 08:20" and e.get("son") == e.get("ilk") and "EVDS boş yanıt" in e.get("neden", ""), "kayıt: 1 koşu, ilk = son, neden yazılı", str(e))
sina("A" not in kd.oku(f)["cekim"], "başarılı modülün kaydı yok")
t2 = dt.datetime(2026, 12, 7, 14, 50, tzinfo=TR)
kd.guncelle("cekim", ["A", "B"], {"B": "HATA: bağlantı kurulamadı"}, dosya=f, an=t2)
e = kd.oku(f)["cekim"]["B"]
sina(e["kosu"] == 2 and e["ilk"] == "07.12.2026 08:20" and e["son"] == "07.12.2026 14:50" and e["neden"] == "HATA: bağlantı kurulamadı", "ikinci başarısızlık: sayaç 2, ilk korunur, son ve neden güncellenir", str(e))
kd.guncelle("paket", ["hazine"], {"hazine": "x"}, dosya=f, an=t2)
kd.guncelle("cekim", ["A"], {}, dosya=f, an=t2)
sina("B" in kd.oku(f)["cekim"] and "hazine" in kd.oku(f)["paket"], "bu koşuda denenmeyen modülün ve öbür bölümün kaydına dokunulmaz")
kd.guncelle("cekim", ["A", "B"], {}, dosya=f, an=t2)
sina(kd.oku(f)["cekim"] == {} and "hazine" in kd.oku(f)["paket"], "B düzelince kaydı silinir")
f.write_text("{bozuk", encoding="utf-8")
sina(kd.guncelle("kart", ["x.html"], {"x.html": "y"}, dosya=f) and kd.oku(f)["kart"]["x.html"]["kosu"] == 1, "bozuk dosya: boş kayıttan başlanır, koşu düşmez")
sina(sorted(json.loads(f.read_text(encoding="utf-8"))) == ["cekim", "kart", "paket"], "dosyada yalnız üç bölüm var")

print("\n■ 2  hata metni temizliği (dosya herkese açık)")
os.environ["SINAMA_API_KEY"] = "gizliDeger123"
os.environ["BULTEN_ALICILAR"] = "biri@ornek.com,oteki@ornek.org"
T = kd.temizle
sina("gizliDeger123" not in T("401 Unauthorized for key gizliDeger123 at host"), "ortamdaki anahtar değeri silinir", T("401 for key gizliDeger123"))
sina("ornek" not in T("gönderilemedi: biri@ornek.com,oteki@ornek.org") and "ornek" not in T("alıcı baska@ornek.net reddetti"), "e-posta adresi silinir", T("alıcı baska@ornek.net reddetti"))
sina("abc123" not in T("GET https://x.y/z?series=TP.A&key=abc123&type=json başarısız") and "series=TP.A" in T("GET https://x.y/z?series=TP.A&key=abc123&type=json başarısız"), "adres satırındaki key= değeri silinir, gerisi kalır")
sina(str(KOK) not in T(f"FileNotFoundError: {KOK}/net rezerv/likidite.xlsx") and "likidite.xlsx" in T(f"FileNotFoundError: {KOK}/net rezerv/likidite.xlsx"), "yerel klasör yolu silinir, dosya adı kalır", T(f"FileNotFoundError: {KOK}/net rezerv/likidite.xlsx"))
sina("runner" not in T("No such file: /home/runner/work/repo/x.xlsx"), "bulut makinesinin yolu silinir", T("No such file: /home/runner/work/repo/x.xlsx"))
UYDURMA = "sk-" + "ant-api03-" + "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789"      # gerçek değil; parça parça yazılır ki depo tarayıcıları anahtar sanmasın
sina("sk-ant" not in T("auth failed " + UYDURMA), "uzun belirteç silinir")
sina(T("Aktifbank dosyası okunamadı") == "(ayrıntı koşu günlüğünde)" and T("HSBC sayfası açılamadı") == "(ayrıntı koşu günlüğünde)", "yayımlanmayan ibare geçen metin hiç yazılmaz")
sina(len(T("x" * 20 + " " + "kelime " * 100)) <= 220, "uzun metin kısaltılır")
sina(T("  çok\n satırlı\t metin ") == "çok satırlı metin", "boşluklar sadeleşir")
sina(T("EVDS boş yanıt verdi (TP.AB.A01, 01-01-2026 → 05-12-2026)") == "EVDS boş yanıt verdi (TP.AB.A01, 01-01-2026 → 05-12-2026)", "olağan hata metni aynen kalır")
for k in ("SINAMA_API_KEY", "BULTEN_ALICILAR"):
    os.environ.pop(k)

print("\n■ 3  site_export.main(): düşen paket önceki hâliyle kalır, öbürleri yazılır, kayda geçer")
ADLAR = ["banka_kar", "duzenleme", "tcmb_stok", "dth", "enflasyon", "butce", "nakit", "enflasyon_raporu", "dunya", "rezerv", "kredi", "mevduat", "cari", "bddk",
         "hazine", "tcmb_alim", "tcmb_faiz", "rezerv_ozet", "tahvil", "piyasa_defter", "carry", "atolye", "haftalik", "home"]
D2 = d / "data"
D2.mkdir()
for ad in ADLAR:
    (D2 / f"{ad}.json").write_text(json.dumps({"surum": "önceki", "ad": ad}), encoding="utf-8")
sira = []


def kur(dusen=(), nan=(), bir_kez=(), kart_sorun=None):
    """Bütün build_* işlevlerini hafif sahtelerle değiştirir. dusen: hata verenler; nan: NaN yazmaya çalışanlar;
    bir_kez: ilk denemede düşüp ikincide geçenler."""
    sayac = {}

    def yap(ad):
        def fn():
            sira.append(ad)
            sayac[ad] = sayac.get(ad, 0) + 1
            if ad in dusen or (ad in bir_kez and sayac[ad] == 1):
                raise RuntimeError(f"sınama: {ad} kaynağı okunamadı — {KOK}/gizli/yol.xlsx")
            if ad == "home":
                s.HOME_SORUN = dict(kart_sorun or {})
                s.HOME_DENENEN = ["hazine.html", "bddk.html", "cari.html"]
            s.dump(f"{ad}.json", {"surum": "yeni", "ad": ad, "deger": float("nan") if ad in nan else 1.5})
        return fn
    return {f"build_{ad}": yap(ad) for ad in ADLAR}


def kos(ad, **kw):
    print(f"\n   · {ad}")
    sira.clear()
    eski = {k: getattr(s, k) for k in list(kur()) + ["DATA", "build_sitemap", "ozet_gom"]}
    for k, v in kur(**kw).items():
        setattr(s, k, v)
    s.DATA, s.build_sitemap, s.ozet_gom = D2, (lambda: None), (lambda: None)
    tampon = io.StringIO()
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(tampon):
            kod = s.main()
    finally:
        for k, v in eski.items():
            setattr(s, k, v)
    K = kd.oku(D2 / "kosu.json")
    return kod, tampon.getvalue(), K


def surum(ad):
    return json.loads((D2 / f"{ad}.json").read_text(encoding="utf-8"))["surum"]


kod, metin, K = kos("olağan koşu")
sina(kod == 0 and all(surum(a) == "yeni" for a in ADLAR), "çıkış 0, 23 paket yazıldı", f"kod {kod}")
sina(sira == ADLAR and sira[-1] == "home", "sıra doğru, ana sayfa en sonda", str(sira))
sina((D2 / "kosu.json").exists() and K == {"cekim": {}, "paket": {}, "kart": {}}, "kosu.json oluştu, kayıt boş", str(K))
bos_mt = (D2 / "kosu.json").stat().st_mtime_ns
kod, metin, K = kos("olağan koşu (ikinci)")
sina((D2 / "kosu.json").stat().st_mtime_ns == bos_mt, "sorun yokken kosu.json yeniden yazılmadı")

for ad in ADLAR:
    (D2 / f"{ad}.json").write_text(json.dumps({"surum": "önceki", "ad": ad}), encoding="utf-8")
kod, metin, K = kos("hazine paketi üretilemiyor", dusen={"hazine"})
sina(kod == 1, "çıkış 1 (koşu kırmızı biter)", f"kod {kod}")
sina(surum("hazine") == "önceki", "hazine.json ÖNCEKİ hâliyle duruyor")
sina(all(surum(a) == "yeni" for a in ADLAR if a != "hazine"), "öbür 19 paket yazıldı")
sina(sira.count("hazine") == 2, "düşen paket bir kez daha denendi", str(sira.count("hazine")))
e = K["paket"].get("hazine") or {}
sina(list(K["paket"]) == ["hazine"] and e.get("kosu") == 1 and "kaynağı okunamadı" in e.get("neden", ""), "kosu.json: paket.hazine kaydı", str(K["paket"]))
sina(str(KOK) not in json.dumps(K, ensure_ascii=False), "kayıtta yerel klasör yolu yok", e.get("neden", ""))
sina("önceki paket yayında kalır" in metin, "günlük açık söylüyor", metin[-300:])
kod, metin, K = kos("hazine yine üretilemiyor", dusen={"hazine"})
sina(K["paket"]["hazine"]["kosu"] == 2, "sayaç 2", str(K["paket"]))
kod, metin, K = kos("hazine düzeldi")
sina(kod == 0 and K["paket"] == {} and surum("hazine") == "yeni", "çıkış 0, kayıt silindi, paket yazıldı", str(K))

for ad in ADLAR:
    (D2 / f"{ad}.json").write_text(json.dumps({"surum": "önceki", "ad": ad}), encoding="utf-8")
kod, metin, K = kos("rezerv paketinde NaN var (tarayıcının açamayacağı dosya)", nan={"rezerv"})
sina(kod == 1 and surum("rezerv") == "önceki" and "NaN" not in (D2 / "rezerv.json").read_text(encoding="utf-8"), "NaN'lı paket yazılmadı, önceki duruyor", f"kod {kod}")
sina("rezerv" in K["paket"] and "JSON" in K["paket"]["rezerv"]["neden"], "nedeni kayıtta", str(K["paket"]))

kod, metin, K = kos("dth ilk denemede düşüyor, ikincide geçiyor", bir_kez={"dth"})
sina(kod == 0 and surum("dth") == "yeni" and "dth" not in K["paket"] and "rezerv" not in K["paket"], "çıkış 0, kayıt yok (rezerv de düzeldi)", str(K["paket"]))

kod, metin, K = kos("ana sayfada iki kart korundu", kart_sorun={"hazine.html": "RuntimeError: x", "bddk.html": "veri yok"})
sina(kod == 0 and sorted(K["kart"]) == ["bddk.html", "hazine.html"] and K["paket"] == {}, "çıkış 0 (kart korunması koşuyu kırmızı yapmaz); kart kaydı var", str(K))
kod, metin, K = kos("kartlar düzeldi")
sina(K["kart"] == {}, "kart kaydı silindi", str(K["kart"]))

kod, metin, K = kos("ana sayfa paketi kurulamıyor", dusen={"home"}, kart_sorun={"cari.html": "x"})
sina(kod == 1 and list(K["paket"]) == ["home"] and K["kart"] == {}, "paket.home kaydı; kart bölümüne dokunulmadı", str(K))

shutil.rmtree(d, ignore_errors=True)
print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
