#!/usr/bin/env python3
"""Enflasyon Raporu Tahminleri sınaması (ağsız, anahtarsız). Kaynak dosya elle tutulur (enflasyon raporu/tahminler.json);
bu takım (A) depodaki dosyanın paketi kurduğuna ve geçmiş raporların bilinen sonuçlarına, (B) yeni rapor / yeni yıl sonu
verisi geldiğinde hesabın doğru ilerlediğine, (C) bozuk girişte paketin YAZILMADIĞINA bakar."""
import contextlib, copy, io, json, shutil, sys, tempfile
from pathlib import Path

from _ortak import KOK      # noqa: E402
sys.path.insert(0, str(KOK))
import site_export as s      # noqa: E402

sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


ASIL = json.loads((KOK / "enflasyon raporu" / "tahminler.json").read_text(encoding="utf-8"))
ENF = json.loads((KOK / "site" / "data" / "enflasyon.json").read_text(encoding="utf-8"))
gecici = Path(tempfile.mkdtemp(prefix="er_sinama_"))
(gecici / "enflasyon raporu").mkdir()
(gecici / "data").mkdir()
s.BASE, s.DATA = gecici, gecici / "data"
CIKTI = gecici / "data" / "enflasyon_raporu.json"


def kur(veri, enf=None):
    """Geçici klasörde paketi kurar. Dönen: (paket ya da None, hata metni ya da None)."""
    (gecici / "enflasyon raporu" / "tahminler.json").write_text(json.dumps(veri, ensure_ascii=False), encoding="utf-8")
    (gecici / "data" / "enflasyon.json").write_text(json.dumps(enf or ENF, ensure_ascii=False), encoding="utf-8")
    if CIKTI.exists():
        CIKTI.unlink()
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            s.build_enflasyon_raporu()
    except Exception as e:      # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"
    return json.loads(CIKTI.read_text(encoding="utf-8")), None


print("A  depodaki dosya: paket kurulur, geçmiş raporların sonuçları değişmez")
P, hata = kur(ASIL)
sina(P is not None, "paket kuruldu", hata or "")
if P:
    R = {r["rapor"]: r for r in P["raporlar"]}
    sina(len(P["raporlar"]) == len(ASIL["raporlar"]) >= 14, "bütün raporlar pakette")
    sina(P["gercek"].get("2023") == 64.8 and P["gercek"].get("2024") == 44.4 and P["gercek"].get("2025") == 30.9, "yıl sonu gerçekleşmeleri TÜİK verisinden", str(P["gercek"]))
    beklenen = {"2023-III": ("2024", 33, 44.4, 11.4), "2023-IV": ("2024", 36, 44.4, 8.4), "2024-I": ("2025", 14, 30.9, 16.9),
                "2024-II": ("2025", 14, 30.9, 16.9), "2024-III": ("2025", 14, 30.9, 16.9), "2024-IV": ("2025", 21, 30.9, 9.9)}
    for ad, (uy, h, sn, sp) in beklenen.items():
        r = R[ad]
        sina((r["ufuk_yil"], r["hedef"], r["sonuc"], r["sapma"], r["sonuc_tahmin"]) == (uy, h, sn, sp, False), f"{ad}: ufuk {uy}, hedef {h}, sonuç {sn}, sapma {sp}",
             str((r["ufuk_yil"], r["hedef"], r["sonuc"], r["sapma"])))
    sina(R["2025-I"]["ufuk_yil"] == "2026" and R["2025-III"]["hedef"] == 16 and R["2026-I"]["ufuk_yil"] == "2027", "2025-I → 2026, 2025-III hedefi ara hedef (16), 2026-I → 2027")
    sina(sorted(y for y, k in R["2023-IV"]["yillar"].items() if k["artti"]) == ["2023", "2024"], "2023-IV: 2023 ve 2024 hedefi yükseltildi")
    sina(sorted(y for y, k in R["2025-III"]["yillar"].items() if k["artti"]) == ["2026", "2027"], "2025-III: tahminden ara hedefe geçiş de yükseltme sayılır (12→16, 8→9)")
    k = R["2025-III"]["yillar"]["2025"]
    sina(k["tahmin"] is None and k["orta"] == 27 and k["orta_hesap"] is True, "yalnız aralık verilen raporda orta nokta aralığın ortası ve 'hesap' işaretli")
    k = R["2025-III"]["yillar"]["2027"]
    sina(k["orta"] is None and k["hedef"] == 9, "rakam verilmeyen yıl için tahmin noktası boş, hedef ara hedef")
    Y = {y["yil"]: y for y in P["yillar"]}
    sina((Y["2023"]["sapma"], Y["2024"]["sapma"], Y["2025"]["sapma"]) == (6.8, 11.4, 15.9), "ilk tahminden sapma: 2023 6,8 · 2024 11,4 · 2025 15,9")
    sina(Y["2025"]["ilk_rapor"] == "2023-III" and Y["2026"]["ilk_rapor"] == "2024-I" and Y["2026"]["ilk_hedef"] == 9, "her yıl için ilk tahminin raporu")
    sina(all(r["kaynak"].startswith("https://www.tcmb.gov.tr/") for r in P["raporlar"]), "her raporun kaynağı TCMB")
    sina("<script" not in P["ozet_html"] and P["son"]["rapor"] == ASIL["raporlar"][-1]["rapor"], "özet ve son rapor")

print("B  yeni yıl sonu verisi ve yeni rapor")
enf = copy.deepcopy(ENF)
if "2026-12-01" not in enf["genel"]["tarih"]:
    for a, v in (("tarih", "2026-12-01"), ("yillik", 30.26), ("aylik", 1.0), ("ytd", 30.26)):
        enf["genel"][a] = enf["genel"][a] + [v]
yeni = copy.deepcopy(ASIL)
yeni["raporlar"] = [r for r in yeni["raporlar"] if r["yayin"] < "2027-01-01"]
yeni["raporlar"].append({"rapor": "2027-I", "yayin": "2027-02-11", "kaynak": "https://www.tcmb.gov.tr/x",
                         "yillar": {"2027": {"tahmin": 22, "alt": None, "ust": None, "ara_hedef": 21},
                                    "2028": {"tahmin": 14, "alt": None, "ust": None, "ara_hedef": 14},
                                    "2029": {"tahmin": 9, "alt": None, "ust": None, "ara_hedef": 9}}})
P2, hata = kur(yeni, enf)
sina(P2 is not None, "yeni raporla paket kuruldu", hata or "")
if P2:
    R2 = {r["rapor"]: r for r in P2["raporlar"]}
    sina(P2["gercek"].get("2026") == 30.3 and R2["2025-I"]["sonuc"] == 30.3 and R2["2025-I"]["sonuc_tahmin"] is False and R2["2025-I"]["sapma"] == 18.3,
         "Aralık verisi gelince 2026 sonucu tahminden gerçekleşmeye döner (2025-I sapması 18,3)", str(R2["2025-I"]))
    sina(R2["2027-I"]["ufuk_yil"] == "2028" and R2["2027-I"]["hedef"] == 14 and R2["2027-I"]["sapma"] == 0, "2027-I: kontrol ufku 2028, hedef 14")
    sina(R2["2026-IV"]["sonuc"] == 22 and R2["2026-IV"]["sapma"] == 1, "önceki raporların 2027 sonucu yeni rapordaki tahmine göre güncellenir")
    sina(R2["2027-I"]["yillar"]["2028"]["artti"] and not R2["2027-I"]["yillar"]["2027"]["artti"], "yükseltme işareti: 2028 ara hedefi 13,5→14; 2027 aynı")
    sina("2029" in {y["yil"] for y in P2["yillar"]}, "iki raporda görünen uzak yıl (2029) panele girer")
P3, hata = kur(yeni)      # yeni rapor var ama Aralık 2026 verisi yok
sina(P3 is None and "2026" in (hata or ""), "geçen yılın gerçekleşmesi yokken paket yazılmaz", str(hata))

print("C  bozuk giriş: paket yazılmaz")


def boz(ad, degistir, ipucu=""):
    v = copy.deepcopy(ASIL)
    degistir(v["raporlar"])
    p, h = kur(v)
    sina(p is None and not CIKTI.exists() and ipucu in (h or ""), ad, str(h))


boz("yılı eksik rapor", lambda r: r[-1]["yillar"].pop(sorted(r[-1]["yillar"])[1]), "yılları")
boz("tahmini aralığının dışında", lambda r: r[0]["yillar"]["2023"].update(tahmin=70), "aralığının dışında")
boz("alt sınırı üst sınırından büyük", lambda r: r[0]["yillar"]["2023"].update(alt=62, ust=54), "aralığı bozuk")
boz("sırası bozuk liste", lambda r: r.insert(0, r.pop(3)), "")
boz("adı tarihiyle tutmayan rapor", lambda r: r[2].update(rapor="2024-II"), "tutmuyor")
boz("yüzde yerine oran girilmiş (0,21)", lambda r: r[-1]["yillar"][sorted(r[-1]["yillar"])[0]].update(tahmin=0), "olağan dışı")
boz("hiç rakamı olmayan yıl", lambda r: r[-1]["yillar"][sorted(r[-1]["yillar"])[-1]].update(tahmin=None, alt=None, ust=None, ara_hedef=None), "hiç rakam yok")
boz("TCMB dışı kaynak", lambda r: r[1].update(kaynak="https://ornek.com/rapor"), "TCMB")
boz("kısalmış liste", lambda r: r.__delitem__(slice(0, 5)), "")
boz("alanı eksik kayıt", lambda r: r[4]["yillar"]["2024"].pop("ara_hedef"), "alanları")

print("D  sayfa ve bağlantılar")
html = (KOK / "site" / "enflasyon-raporu.html").read_text(encoding="utf-8")
sina('getJSON("data/enflasyon_raporu.json")' in html and '<h1 class="page-title">Enflasyon Raporu Tahminleri</h1>' in html, "sayfa paketi okuyor, başlığı menüdeki adla aynı")
sina(all(f'id="{i}"' in html for i in ("chUfuk", "tSapma", "paneller", "tTum")), "dört bölümün kabı sayfada")
kod = (KOK / "site_export.py").read_text(encoding="utf-8")
sina('("enflasyon_raporu", build_enflasyon_raporu)' in kod and kod.index('("enflasyon", build_enflasyon)') < kod.index('("enflasyon_raporu", build_enflasyon_raporu)'),
     "paket, enflasyon paketinden SONRA kurulur")
sina('"enflasyon-raporu.html"' in kod.split("def build_sitemap")[1].split("def ozet_gom")[0], "site haritasında")

shutil.rmtree(gecici, ignore_errors=True)
print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
