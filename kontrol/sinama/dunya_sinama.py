#!/usr/bin/env python3
"""Ülke Karşılaştırma sınaması (ağsız, anahtarsız). (A) depodaki ham veri + elle dosya paketi kurar ve iç tutarlılığı sağlar,
(B) çekim betiği bozuk yanıtta dosya yazmaz / önceki bölümü korur, (C) bozuk elle girişte paket YAZILMAZ."""
import contextlib, copy, io, json, shutil, sys, tempfile
from pathlib import Path

from _ortak import KOK      # noqa: E402
sys.path.insert(0, str(KOK))
sys.path.insert(0, str(KOK / "dunya"))
import site_export as s      # noqa: E402
import dunya_fetch as f      # noqa: E402

sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


HAM = json.loads((KOK / "dunya" / "dunya.json").read_text(encoding="utf-8"))
ELLE = json.loads((KOK / "dunya" / "elle.json").read_text(encoding="utf-8"))
gecici = Path(tempfile.mkdtemp(prefix="dunya_sinama_"))
(gecici / "dunya").mkdir()
(gecici / "data").mkdir()
s.BASE, s.DATA = gecici, gecici / "data"
CIKTI = gecici / "data" / "dunya.json"


def kur(ham=None, elle=None):
    (gecici / "dunya" / "dunya.json").write_text(json.dumps(ham or HAM, ensure_ascii=False), encoding="utf-8")
    (gecici / "dunya" / "elle.json").write_text(json.dumps(elle or ELLE, ensure_ascii=False), encoding="utf-8")
    if CIKTI.exists():
        CIKTI.unlink()
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            s.build_dunya()
    except Exception as e:      # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"
    return json.loads(CIKTI.read_text(encoding="utf-8")), None


print("■ A  Depodaki veriyle paket")
P, hata = kur()
sina(P is not None, "paket kuruldu", hata or "")
kod = [u["kod"] for u in P["ulkeler"]]
sina(len(kod) == 36 and len(set(kod)) == 36 and {"TUR", "ARG", "ZAF", "USA", "SAU", "POL", "ESP"} <= set(kod), "36 ülke, yinelenen yok")
sina(sum(1 for u in P["ulkeler"] if u["g20"]) == 19 and P["sira"]["adet"] == 36, "19'u G20 üyesi; sıralamalar 36 ülke içinde")
sina([u["ad"] for u in P["ulkeler"]][:2] == ["ABD", "Almanya"] and [u["ad"] for u in P["ulkeler"]][-2:] == ["Türkiye", "Vietnam"], "ülkeler Türkçe alfabe sırasında")
sina(P["yillar"][0] == 2000 and P["yillar"] == list(range(2000, P["yillar"][-1] + 1)), "yıllar kesintisiz")
sina(P["yillar"][0] < P["tahmin_bas"] <= P["yillar"][-1] and P["ozet_yil"] in P["yillar"], "tahmin başlangıcı ve özet yılı yıl dizisinde")
sina(all(set(P["seri"][g["id"]]) == set(kod) and all(len(d) == len(P["yillar"]) for d in P["seri"][g["id"]].values()) for g in P["gostergeler"]),
     "her göstergede 19 ülke, her dizi yıl sayısı kadar")
i = P["yillar"].index(P["ozet_yil"])
sina(all(P["seri"]["gsyh"][k][i] and P["seri"]["nufus"][k][i] for k in kod), "özet yılında GSYH ve nüfus her ülkede dolu")
sina(all(abs(P["seri"]["gsyh"][k][i] * 1000 / P["seri"]["nufus"][k][i] - P["seri"]["kisi"][k][i]) / P["seri"]["kisi"][k][i] < 0.02 for k in kod),
     "kişi başı GSYH = GSYH ÷ nüfus (%2 içinde)")
g = sorted(kod, key=lambda k: -P["seri"]["gsyh"][k][i])
sina(g.index("TUR") + 1 == P["sira"]["gsyh"], "Türkiye'nin GSYH sırası sıralamayla aynı")
enf = sorted(kod, key=lambda k: -P["tufe"]["son"][k]["deger"])
sina(enf.index("TUR") + 1 == P["sira"]["enf"], "enflasyon sırası sıralamayla aynı")
sina(all(len(P["tufe"]["seri"][k]) == len(P["tufe"]["aylar"]) for k in kod), "aylık enflasyon dizileri ay sayısı kadar")
sina(all(P["tufe"]["seri"][k][P["tufe"]["aylar"].index(P["tufe"]["son"][k]["donem"])] == P["tufe"]["son"][k]["deger"] for k in kod),
     "son enflasyon değeri dizideki son gözlem")
t10 = [k for k in kod if P["piyasa"][k]["t10"]]
sina(len(t10) == P["sira"]["t10_adet"] >= len(kod) - 4 and "TUR" in t10, "10 yıllık faiz en çok 4 ülkede eksik")
sina(all(abs(P["piyasa"][k]["reel10"] - (P["piyasa"][k]["t10"]["deger"] - P["tufe"]["son"][k]["deger"])) < 0.06 for k in t10), "reel faiz = 10 yıllık faiz − son enflasyon")
sina(all(P["piyasa"][k]["reel10"] is None for k in kod if k not in t10), "faizi olmayan ülkede reel faiz boş")
sina(P["piyasa"]["USA"]["kur"] is None and all(P["piyasa"][k]["kur"] for k in kod if k != "USA"), "ABD dışında her ülkede dolar kuru")
sina(all(abs(P["ticaret"][k]["ihracat_gsyh"] / P["ticaret"][k]["ithalat_gsyh"] - P["ticaret"][k]["ihracat"] / P["ticaret"][k]["ithalat"]) < 0.02 for k in kod),
     "ihracat/ithalat oranı iki ölçüde de aynı")
pol = {k: P["piyasa"][k]["politika"] for k in kod}
sina(sum(v is not None for v in pol.values()) == len(kod) - 2 and pol["TUR"] and pol["ARG"] is None and pol["VNM"] is None, "politika faizi Arjantin ve Vietnam dışında her ülkede")
sina(all(abs(v["reel"] - (v["deger"] - P["tufe"]["son"][k]["deger"])) < 0.06 for k, v in pol.items() if v), "reel politika faizi = politika faizi − son enflasyon")
sina(pol["DEU"]["deger"] == pol["FRA"]["deger"] == pol["ITA"]["deger"] == pol["ESP"]["deger"] and pol["DEU"]["ecb"] and not pol["TUR"]["ecb"], "Almanya, Fransa, İtalya aynı (Avrupa Merkez Bankası) faizi taşır")
sina(all(len(d) == len(P["politika"]["aylar"]) for d in P["politika"]["seri"].values() if d) and P["politika"]["seri"]["ARG"] is None, "aylık politika faizi dizileri ay sayısı kadar")
sina(P["politika"]["seri"]["TUR"][-1] == pol["TUR"]["deger"], "aylık dizinin son değeri güncel politika faizi")
eski_ham = copy.deepcopy(HAM); eski_ham.pop("politika")
P0, h0 = kur(ham=eski_ham)
sina(P0 is not None and P0["politika"] is None and P0["piyasa"]["TUR"]["politika"] is None, "politika bölümü olmayan ham dosyayla da paket kurulur", h0 or "")
kur()
n = P["notlar"]
sina(all(n[k][a]["sira"] is not None for k in kod if k != "RUS" for a in ("sp", "moodys", "fitch")), "Rusya dışında her not ölçekte")
sina(all(n["RUS"][a]["not"] is None and n["RUS"][a]["durum"] == "geri çekildi" for a in ("sp", "moodys", "fitch")), "Rusya: notlar geri çekildi")
sina(all(abs(n[k]["sp"]["sira"] - n[k]["moodys"]["sira"]) <= 3 and abs(n[k]["sp"]["sira"] - n[k]["fitch"]["sira"]) <= 3 for k in kod if k != "RUS"),
     "üç kuruluşun notu birbirinden en çok 3 kademe uzak")
sina(s._not_sira("sp", "BBB-") == 10 and s._not_sira("moodys", "Baa3") == 10 and s._not_sira("fitch", "AAA") == 1 and s._not_sira("sp", "XYZ") is None,
     "not ölçeği: BBB- = Baa3 = 10. kademe")
a = P["asgari"]
sina(a["TUR"]["donem"] == "aylık" and not a["TUR"]["cevrim"] and abs(a["TUR"]["usd_aylik"] - a["TUR"]["tutar"] / P["piyasa"]["TUR"]["kur"]["deger"]) < 1,
     "Türkiye asgari ücreti dolar karşılığı = tutar ÷ kur")
sina(a["DEU"]["cevrim"] and abs(a["DEU"]["usd_aylik"] - a["DEU"]["tutar"] * 40 * 52 / 12 / P["piyasa"]["DEU"]["kur"]["deger"]) < 1, "saatlik tutar 173,33 saatle aya çevrilir, tahmin işaretli")
sina(a["ITA"]["tutar"] is None and a["ITA"]["usd_aylik"] is None and not a["ITA"]["ulusal"], "asgari ücreti olmayan ülke boş")
sina(all(x.get("kaynak") for x in a.values()) and all(x.get("kaynak") for v in ELLE["notlar"].values() for x in v.values()), "elle girilen her kaydın kaynağı var")
sina("Aktifbank" not in json.dumps(P, ensure_ascii=False) and "HSBC" not in json.dumps(P, ensure_ascii=False), "yayımlanmayan ibare yok")

print("\n■ B  Çekim betiği: ya hep ya hiç")
f.DOSYA = gecici / "cek.json"
iyi = {ad: HAM[ad]["veri"] for ad, _ in f.BOLUMLER}


def cek(bozuk=()):
    def yap(ad):
        def fn():
            if ad in bozuk:
                raise f.Kaldi(f"{ad}: sınama")
            return iyi[ad]
        return fn
    f.BOLUMLER = [(ad, yap(ad)) for ad in iyi]
    with contextlib.redirect_stdout(io.StringIO()):
        return f.main()


sys.argv = ["dunya_fetch.py"]
sina(cek(bozuk=("weo",)) == 1 and not f.DOSYA.exists(), "ilk koşuda bir bölüm kalırsa dosya hiç yazılmaz")
sina(cek() == 0 and json.loads(f.DOSYA.read_text(encoding="utf-8"))["weo"]["veri"] == iyi["weo"], "hepsi gelince dosya yazılır")
once = json.loads(f.DOSYA.read_text(encoding="utf-8"))
iyi2 = copy.deepcopy(iyi); iyi2["piyasa"]["kur"]["TRY"]["deger"] = 99.0; iyi, sakla = iyi2, iyi
kodu = cek(bozuk=("tufe",))
sonra = json.loads(f.DOSYA.read_text(encoding="utf-8"))
sina(kodu == 1 and sonra["tufe"] == once["tufe"] and sonra["piyasa"]["veri"]["kur"]["TRY"]["deger"] == 99.0, "kalan bölüm önceki hâliyle kalır, gelenler yenilenir, çıkış 1")
sys.argv = ["dunya_fetch.py", "--kuru"]
iyi = sakla
cek()
sina(json.loads(f.DOSYA.read_text(encoding="utf-8")) == sonra, "kuru koşu dosyaya dokunmaz")
sina(len(f.KOD) == 36 and set(f.KOD) == set(kod), "çekim betiğinin ülke listesi paketle aynı")

print("\n■ C  Bozuk girişte paket yazılmaz")


def bozuk(ad, degis, ham=False):
    v = copy.deepcopy(HAM if ham else ELLE)
    degis(v)
    p, h = kur(ham=v) if ham else kur(elle=v)
    sina(p is None and not CIKTI.exists(), ad, "paket yazıldı")


bozuk("ölçekte olmayan not", lambda v: v["notlar"]["TUR"]["sp"].update({"not": "BB--"}))
bozuk("tanınmayan görünüm", lambda v: v["notlar"]["TUR"]["fitch"].update(gorunum="stabil"))
bozuk("not kaydı eksik ülke", lambda v: v["notlar"].pop("ZAF"))
bozuk("asgari ücret kaydı eksik ülke", lambda v: v["asgari_ucret"].pop("ARG"))
bozuk("tanınmayan asgari ücret dönemi", lambda v: v["asgari_ucret"]["TUR"].update(donem="yıllık"))
bozuk("ülkesi eksik gösterge", lambda v: v["weo"]["veri"]["seri"]["borc"].pop("TUR"), ham=True)
bozuk("yıl sayısı tutmayan dizi", lambda v: v["weo"]["veri"]["seri"]["buyume"]["ARG"].pop(), ham=True)
bozuk("politika faizinde eksik ülke", lambda v: v["politika"]["veri"].pop("USA"), ham=True)
bozuk("enflasyonu eksik ülke", lambda v: v["tufe"]["veri"]["seri"].pop("BRA"), ham=True)

print("\n■ D  Kayıt yerleri")
kodm = (KOK / "site_export.py").read_text(encoding="utf-8")
sina('("dunya", build_dunya)' in kodm, "paket listesinde")
sina('"dunya.html"' in kodm.split("def build_sitemap")[1].split("def ozet_gom")[0], "site haritasında")
sina("dunya/dunya_fetch.py" in (KOK / "veri_cek.py").read_text(encoding="utf-8"), "veri koşusu listesinde")
sina("dunya/dunya.json" in (KOK / "kontrol" / "veri_gonder.sh").read_text(encoding="utf-8"), "veri gönderim listesinde")
sina('href: "dunya.html"' in (KOK / "site" / "assets" / "app.js").read_text(encoding="utf-8"), "menüde")

shutil.rmtree(gecici, ignore_errors=True)
print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
