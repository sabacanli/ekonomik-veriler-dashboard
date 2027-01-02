"""Yatırım Fonları: gün dosyası yazma kuralları, tür okuma, paket (getiri, para girişi, tür ortalaması), yayın adımı, sabah denetimi.
Ağ yok: küçük bir yapay arşiv geçici klasörde kurulur.
"""
import datetime as dt
import json
import sys
import tempfile
from pathlib import Path

from _ortak import KOK      # noqa: E402

sys.path.insert(0, str(KOK / "fon"))
sys.path.insert(0, str(KOK / "kontrol"))
import fon_cek as C  # noqa: E402
import fon_paketle as P  # noqa: E402
import saglik_kontrol as sk  # noqa: E402

gecen = kalan = 0


def bak(ad, kosul, ek=""):
    global gecen, kalan
    if kosul:
        gecen += 1
    else:
        kalan += 1
        print("  ✗", ad, "|", str(ek)[:300])


with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    C.VERI = P.VERI = td / "fon" / "veri"
    P.KOK = td / "fon"
    P.SITE = td / "site" / "data"
    (td / "fon").mkdir(parents=True)
    # ── yapay arşiv: 300 işlem günü (hafta içi), 3 fon ──
    g, gunler = dt.date(2025, 10, 1), []
    while len(gunler) < 300:
        if g.weekday() < 5:
            gunler.append(g.isoformat())
        g += dt.timedelta(days=1)
    EN_AZ = dict(C.EN_AZ)
    C.EN_AZ.update({"YAT": 1, "EMK": 1, "BYF": 0})
    for i, gun in enumerate(gunler):
        v = {"YAT": {"AAA": [1 + i / 100, 1000 * (1 + i / 100) * (1000 + 10 * i), 50 + i, 1000 + 10 * i],        # her gün 10 pay giriş
                     "BBB": [2.0, 4000.0, 10, 2000]},
             "EMK": {"EEE": [10 * 1.001 ** i, 1e9, 500, 1e8]}, "BYF": {}}
        if i == 299:
            del v["YAT"]["BBB"]                                    # son gün verisi gelmemiş fon: listede kalır (son 5 gün)
        C.gun_yaz(gun, v)
    (td / "fon" / "fonlar.json").write_text(json.dumps({"AAA": {"ad": "A PORTFÖY HİSSE FONU", "tip": "YAT", "tur": "Hisse Senedi"},
        "BBB": {"ad": "B PORTFÖY PARA PİYASASI FONU", "tip": "YAT", "tur": "Para Piyasası"},
        "EEE": {"ad": "E EMEKLİLİK ALTIN KATILIM EMEKLİLİK YATIRIM FONU", "tip": "EMK"}}), encoding="utf-8")

    # 1) gün dosyası kuralları
    son = gunler[-1]
    bak("aynı içerik yeniden yazılmaz", C.gun_yaz(son, C.gun_oku(son)) == "aynı")
    eski = C.gun_oku(gunler[5])
    bak("fon sayısı belirgin azalan yanıt var olan günü ezmez", C.gun_yaz(gunler[5], {"YAT": {"AAA": eski["YAT"]["AAA"]}, "EMK": {}, "BYF": {}}) == "korundu" and C.gun_oku(gunler[5]) == eski)
    eski["YAT"]["AAA"][2] += 1
    bak("düzeltilmiş veri günü günceller", C.gun_yaz(gunler[5], eski) == "değişti")
    h1 = (C.gun_yolu(son)).read_bytes(); C.gun_yolu(son).unlink(); C.gun_yaz(son, {"YAT": {"AAA": [1 + 299 / 100, 1000 * (1 + 299 / 100) * 3990, 349, 3990]}, "EMK": {"EEE": [10 * 1.001 ** 299, 1e9, 500, 1e8]}, "BYF": {}})
    bak("gzip zaman damgasız: aynı içerik aynı bayt", C.gun_yolu(son).read_bytes() == h1)
    C.EN_AZ.update(EN_AZ)
    bak("tatil günü (birkaç fon) işlem günü sayılmaz", not C.gun_gecerli({"YAT": {"A": 1}, "EMK": {}, "BYF": {}}))
    bak("istek gövdesi: tarih biçimi ve tip", C.govde("EMK", "2026-12-01", "2026-12-16")["basTarih"] == "20261201" and C.govde("EMK", "2026-12-01", "2026-12-16", sfonTurKod=104)["sfonTurKod"] == 104)

    # 2) tür okuma
    bak("TEFAS türü varsa o kullanılır", P.tur_bul({"ad": "X ALTIN FONU", "tur": "Serbest"}) == "Serbest")
    bak("emeklilik fonunda tür unvandan: altın katılım → kıymetli madenler", P.tur_bul({"ad": "E EMEKLİLİK ALTIN KATILIM EMEKLİLİK YATIRIM FONU"}) == "Kıymetli Madenler")
    bak("unvandan: OKS / katkı / hisse / bilinmeyen", [P.tur_bul({"ad": a}) for a in ("X OKS STANDART EYF", "X KATKI EYF", "X BIST 30 HİSSE SENEDİ YOĞUN BYF", "X ÖZEL FON")] == ["OKS", "Katkı", "Hisse Senedi", "Diğer"])

    # 3) paket
    P.main()
    L = json.loads((P.SITE / "fon" / "liste.json").read_text(encoding="utf-8"))
    S = {r[0]: dict(zip(L["sutun"], r)) for r in L["satir"]}
    F = json.loads((P.SITE / "fon.json").read_text(encoding="utf-8"))
    A = json.loads((P.SITE / "fon" / "f" / "AAA.json").read_text(encoding="utf-8"))
    bak("liste: üç fon, son gün", set(S) == {"AAA", "BBB", "EEE"} and L["son_gun"] == son, list(S))
    bak("günlük getiri", S["AAA"]["g1"] == round((3.99 / 3.98 - 1) * 100, 2), S["AAA"]["g1"])
    i7 = max(i for i, x in enumerate(gunler) if x <= (dt.date.fromisoformat(son) - dt.timedelta(days=7)).isoformat())
    bak("haftalık getiri: 7 gün önceki son işlem gününe göre", S["AAA"]["h1"] == round((3.99 / (1 + i7 / 100) - 1) * 100, 2) and L["donem"]["h1"] == gunler[i7], (S["AAA"]["h1"], L["donem"]))
    bak("arşivden eski dönem getirisi boş", S["AAA"]["y3"] is None and S["AAA"]["y5"] is None and L["donem"]["y3"] is None)
    bak("sabit fiyatlı fonun getirisi sıfır", S["BBB"]["a1"] == 0 and S["BBB"]["gun"] == gunler[-2])
    bak("haftalık net giriş = Σ Δpay × fiyat", S["AAA"]["akis_h1"] == round(sum(10 * (1 + i / 100) for i in range(i7 + 1, 300))), S["AAA"]["akis_h1"])
    bak("para girişi olmayan fonun akışı sıfır", S["BBB"]["akis_a1"] == 0 and S["EEE"]["akis_h1"] == 0)
    bak("yatırımcı değişimi (1 ay)", S["AAA"]["k_a1"] is not None and S["AAA"]["k_a1"] > 15)
    bak("fon dosyası: gün ofseti, fiyat, pay", len(A["g"]) == 300 and A["g"][0] == 0 and A["f"][-1] == 3.99 and A["p"][-1] == 3990 and A["t0"] == gunler[0] and A["tur"] == "Hisse Senedi")
    bak("özet: tip toplamları", F["tipler"]["YAT"]["fon"] == 2 and F["tipler"]["EMK"]["buyukluk"] == 1e9 and F["tipler"]["BYF"]["fon"] == 0, F["tipler"])
    bak("özet: emeklilik türü unvandan", any(t["tip"] == "EMK" and t["tur"] == "Kıymetli Madenler" for t in F["turler"]))
    bak("özet cümlesi ve aylık seri", "<b>3</b> fon" in F["ozet_html"] and len(F["aylik"]["ay"]) >= 13 and all(len(s["b"]) == len(F["aylik"]["ay"]) for s in F["aylik"]["seri"]), F["ozet_html"])
    bak("günlük akış serisi: son 260 gün, tip başına", len(F["akis"]["gun"]) == 260 and len(F["akis"]["YAT"]) == 260 and F["akis"]["EMK"][-1] == 0)
    # yayın kipi: özet dosyasına dokunmaz, fon dosyalarını kurar
    (P.SITE / "fon.json").write_text("{}", encoding="utf-8"); (P.SITE / "fon" / "liste.json").unlink()
    sys.argv = ["fon_paketle.py", "--yayin"]; P.main(); sys.argv = ["x"]
    bak("yayın kipi: liste kurulur, depodaki özet değişmez", (P.SITE / "fon" / "liste.json").exists() and (P.SITE / "fon.json").read_text(encoding="utf-8") == "{}")

# 4) her yayın adımından önce fon dosyaları kurulur
for y in sorted((KOK / ".github" / "workflows").glob("*.yml")):
    t = y.read_text(encoding="utf-8")
    if "upload-pages-artifact" in t:
        bak(f"{y.name}: paketlemeden önce 'Fon dosyalarını kur'", "fon/fon_paketle.py --yayin" in t and t.index("fon/fon_paketle.py --yayin") < t.index("upload-pages-artifact"))
bak("büyük fon dosyaları depoya girmez (.gitignore)", "site/data/fon/" in (KOK / ".gitignore").read_text(encoding="utf-8"))

# 5) sabah denetimi
n = dt.datetime(2026, 12, 18, 9, 43, tzinfo=sk.TR)           # Cuma
bak("sağlıklı durumda bulgu yok", sk.fon_bulgulari({"son_gun": "2026-12-17"}, "2026-12-17", n) == [])
bak("iki işlem günü eski veri bildirilir", any("güncellenmemiş" in b[1] for b in sk.fon_bulgulari({"son_gun": "2026-12-15"}, "2026-12-15", n)))
bak("Pazartesi sabahı Cuma verisi yeterli", sk.fon_bulgulari({"son_gun": "2026-12-18"}, "2026-12-18", dt.datetime(2026, 12, 21, 9, 43, tzinfo=sk.TR)) == [])
bak("yayında fon dosyası yoksa uyarı", any("yayında yok" in b[1] for b in sk.fon_bulgulari({"son_gun": "2026-12-17"}, None, n)))
bak("yayındaki dosya eskiyse bilgi", any(b[0] == "bilgi" for b in sk.fon_bulgulari({"son_gun": "2026-12-17"}, "2026-12-16", n)))

# 6) ay başında henüz işlem günü olmayan aralık (1–3 Ocak 2027: TEFAS boş liste yerine hata döndürdü, fon koşuları düştü)
_istek, _simdi = C.istek, C.simdi
def _hata(uc, govde, deneme=6):
    raise RuntimeError("TEFAS: Index 0 out of bounds for length 0")
C.istek = _hata
C.simdi = lambda: dt.datetime(2027, 1, 2, 15, 0, tzinfo=C.TR)
bak("ay başı kısa aralıkta 'Index 0' boş liste sayılır", C.aralik_istek("x", "YAT", dt.date(2027, 1, 1), dt.date(2027, 1, 2)) == {"resultList": []})
def _dener(bas, son):
    try:
        C.aralik_istek("x", "YAT", bas, son)
        return False
    except RuntimeError:
        return True
bak("uzun aralıkta aynı hata hatadır", _dener(dt.date(2026, 12, 1), dt.date(2026, 12, 31)))
bak("geçmişte kalan kısa aralıkta aynı hata hatadır", _dener(dt.date(2026, 12, 20), dt.date(2026, 12, 24)))
def _baska(uc, govde, deneme=6):
    raise RuntimeError("TEFAS isteği başarısız (x): HTTP 500")
C.istek = _baska
bak("başka hata kısa aralıkta da hatadır", _dener(dt.date(2027, 1, 1), dt.date(2027, 1, 2)))
C.istek, C.simdi = _istek, _simdi

# 7) haftalık videolar: zamanı geçmiş bölüm yükleme kaydında aranır
_pzt = dt.datetime(2027, 1, 11, 9, 43, tzinfo=sk.TR)          # Pazartesi sabahı: Perşembe 07.01, Cuma 08.01, Pazar 10.01 bölümleri beklenir
_tam = [{"dosya": "haftanin-verileri-2027-W01.mp4", "zaman": "2027-01-07T19:40:00"}, {"dosya": "hafta-kapanisi-2027-W01.mp4", "zaman": "2027-01-08T19:10:00"},
        {"dosya": "haftaya-bakis-2027-W01.mp4", "zaman": "2027-01-10T19:50:00"}]
bak("üç bölüm de yüklüyse video bulgusu yok", sk.video_bulgulari(_tam, _pzt) == [])
bak("Cuma bölümü yoksa bildirilir", [b[1] for b in sk.video_bulgulari(_tam[:1] + _tam[2:], _pzt)] == ["Hafta Kapanışı videosu yüklenmemiş (08.01.2027)"])
bak("eski haftanın kaydı bu haftayı karşılamaz", len(sk.video_bulgulari([{"dosya": "haftaya-bakis-2026-W52.mp4", "zaman": "2026-12-27T21:00:00"}], _pzt)) == 3)
bak("görev sürerken (ilk 3 saat) uyarı yok", sk.video_bulgulari(_tam[:2], dt.datetime(2027, 1, 10, 20, 30, tzinfo=sk.TR)) == [])
bak("görevler kurulmadan önceki günler sorulmaz", sk.video_bulgulari([], dt.datetime(2027, 1, 3, 9, 0, tzinfo=sk.TR)) == [])

print(f"\nSONUÇ: {'hepsi geçti' if not kalan else str(kalan) + ' DENETİM KALDI'} ({gecen + kalan} denetim)")
sys.exit(1 if kalan else 0)
