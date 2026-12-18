#!/usr/bin/env python3
"""Hazine İç Borçlanma Stratejisi otomasyonunun sınaması (06.12.2026):
  hazine ihale /borclanma programi/program_cek.py    HMB duyuru listesi → yeni baskıyı indir, oku, denetle, pakete işle
  hazine ihale /borclanma programi/program_parse.py  baski_oku / denetle / ekle / kur / geriye_gidis

Neden var: PDF'ler 06.12.2026'ya kadar elle kopyalanıyordu; Nisan ve Mayıs 2026 baskıları aylarca fark edilmeden eksik
kaldı. Artık her veri güncellemesi HMB'ye bakıyor. Bu takım o yolun her dalını ağsız sınar: HTTP çağrısı (getir)
sahtelenir, paket ve PDF klasörü geçici klasöre çevrilir; depodaki program.json'a dokunulmaz.

Kayıtlar (kontrol/sinama/veri/strateji/):
  duyurular.json   HMB uç noktasının 06.12.2026 yanıtı, indirgenmiş: tarih, başlık, içerikten yalnız bağlantılar (40 duyuru)
  Tr11-…pdf, Tr12-…pdf   HMB'nin yayımladığı iki gerçek baskı (Kasım 2026 – Ocak 2027, Aralık 2026 – Şubat 2027); yazar
                   üst verisinden arındırıldı, okunuşu özgün dosyayla birebir aynı. PDF okuyan kitaplığın (PyMuPDF) yeni
                   sürümü tabloları başka türlü okursa bu takım kalır — beklenen rakamlar aşağıda elle yazılıdır ve
                   belgelerin kendi cümleleriyle doğrulanmıştır.

    python3 kontrol/sina.py strateji        çıkış kodu 0 = geçti, 1 = kaldı
"""
import contextlib
import copy
import functools
import importlib.util
import io
import itertools
import json
import random
import shutil
import sys
import tempfile
from pathlib import Path

from _ortak import KOK, KAYIT      # noqa: E402

KLASOR = KOK / "hazine ihale " / "borclanma programi"
spec = importlib.util.spec_from_file_location("program_cek", KLASOR / "program_cek.py")
pc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pc)
pp = pc.pp
GERCEK_PAKET = pp.OUT
gercek_once = GERCEK_PAKET.read_bytes() if GERCEK_PAKET.exists() else None

sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


def yakin(a, b):
    return isinstance(a, (int, float)) and abs(a - b) < 1e-9


VERI = KAYIT / "strateji"
AD11 = "Tr11-Kasim-2026-Ocak-2027-Ic-Borclanma-Stratejisi-14f1e8a35cf73f7b.pdf"
AD12 = "Tr12-Aralik-2026-Subat-2027-Ic-Borclanma-Stratejisi-7f5b2f606669197c.pdf"
BAYT = {AD11: (VERI / AD11).read_bytes(), AD12: (VERI / AD12).read_bytes()}
DUYURU = json.loads((VERI / "duyurular.json").read_text(encoding="utf-8"))
GECICI = Path(tempfile.mkdtemp(prefix="strateji_"))


def kayit(baslik, tarih, *baglar):
    """Uç noktanın döndürdüğü biçimde tek duyuru."""
    return {"date": tarih + "T17:00:00", "title": {"rendered": baslik},
            "content": {"rendered": " ".join(f'<a href="{b}">belge</a>' for b in baglar)}}


# ───────────────────────────── 1  başlık → dönem ─────────────────────────────
print("■ 1  duyuru başlığı → baskının ilk ayı")
D = pc.donem
sina(D("Aralık 2026 – Şubat 2027 İç Borçlanma Stratejisi") == "2026-12", "iki yıllı başlık, yıl dönümü: Aralık 2026 – Şubat 2027 → 2026-12")
sina(D("Ocak &#8211; Mart 2026 İç Borçlanma Stratejisi") == "2026-01", "HTML kodlu tire (&#8211;) ve tek yıl: Ocak – Mart 2026 → 2026-01")
sina(D("Kasım 2026 - Ocak 2027 İç Borçlanma Stratejisi") == "2026-11" and D("Temmuz — Eylül 2026 İç Borçlanma Stratejisi") == "2026-07",
     "kısa ve uzun tire de kabul edilir")
sina(D("Kasım – Ocak 2027 İç Borçlanma Stratejisi") == "2026-11" and D("Aralık – Şubat 2027 İç Borçlanma Stratejisi") == "2026-12",
     "ilk ayın yılı yazılmamışsa yıl dönümü hesaplanır (Kasım – Ocak 2027 → Kasım 2026)")
sina(D("Ocak\xa0–\xa0Mart 2027 İç Borçlanma Stratejisi ") == "2027-01", "bölünmez boşluk ve sondaki boşluk sorun değil")
sina(D("ARALIK 2026 – ŞUBAT 2027 İÇ BORÇLANMA STRATEJİSİ") == "2026-12" and D("aralık 2026 – şubat 2027 iç borçlanma stratejisi") == "2026-12"
     and D("MAYIS – TEMMUZ 2027 İÇ BORÇLANMA STRATEJİSİ") == "2027-05" and D("Kasim 2026 - Ocak 2027 Iç Borçlanma Stratejisi") == "2026-11",
     "büyük / küçük harf ve Türkçe İ-I-ı yazımı fark etmez (HMB başlığı büyük harfle yazarsa baskı kaçmaz)")
sina(D("Ocak – Şubat 2027 İç Borçlanma Stratejisi") is None and D("Ocak – Nisan 2027 İç Borçlanma Stratejisi") is None,
     "tam üç ayı kapsamayan başlık kabul edilmez")
sina(D("Ocak 2026 – Mart 2027 İç Borçlanma Stratejisi") is None, "yılları tutmayan başlık kabul edilmez")
sina(D("Ocka – Mart 2027 İç Borçlanma Stratejisi") is None and D("Ocak – Mart 2027 İç Borçlanma Stratejisi (Güncelleme)") is None
     and D("İç Borçlanma Stratejisine İlişkin Basın Duyurusu") is None and D("") is None and D(None) is None,
     "yanlış ay adı, ekli başlık, başka duyuru, boş başlık → None (düşmez)")

# ───────────────────────────── 2  liste çözme ─────────────────────────────
print("\n■ 2  HMB duyuru listesi (06.12.2026 kaydı)")
liste, kotu = pc.liste_coz(DUYURU)
sina(len(DUYURU) == 40 and len(liste) == 38 and not kotu, "40 duyurudan 38'i strateji baskısı; anlaşılamayan yok; iki basın duyurusu yok sayılır",
     f"{len(liste)} baskı, anlaşılamayan {kotu}")
sina([k["ilk_ay"] for k in liste] == sorted(k["ilk_ay"] for k in liste) and liste[0]["ilk_ay"] == "2023-11" and liste[-1]["ilk_ay"] == "2026-12",
     "baskılar ilk aya göre sıralı: Kasım 2023 … Aralık 2026")
sina([k["ilk_ay"] for k in liste] == [pp.ay_ekle("2023-11", i) for i in range(38)], "arada boş ay yok (her ayın baskısı listede)")
sina(all(pc.PDF_URL.fullmatch(k["url"]) for k in liste) and all(k["url"].startswith("https://ms.hmb.gov.tr/uploads/") for k in liste),
     "her baskının tek bağlantısı var ve HMB'nin dosya sunucusunu gösteriyor")
L11 = next(x for x in DUYURU if AD11 in x["content"]["rendered"])
L12 = next(x for x in DUYURU if AD12 in x["content"]["rendered"])
K11, K12 = pc.liste_coz([L11])[0][0], pc.liste_coz([L12])[0][0]
sina((K11["ilk_ay"], K11["tarih"]) == ("2026-11", "2026-10-30") and (K12["ilk_ay"], K12["tarih"]) == ("2026-12", "2026-11-30")
     and K12["url"].endswith("/" + AD12), "kayıttaki iki belgenin duyuruları: Kasım baskısı 30.10.2026, Aralık baskısı 30.11.2026")
URL11, URL12 = K11["url"], K12["url"]
try:
    pc.liste_coz({"code": "rest_no_route"})
    sina(False, "liste yerine başka yanıt gelirse hata")
except RuntimeError:
    sina(True, "liste yerine başka yanıt gelirse hata (sessizce 'yeni baskı yok' denmez)")
iyi, kotu = pc.liste_coz([kayit("Ocak – Mart 2027 İç Borçlanma Stratejisi", "2026-12-31", URL12, URL11)])
sina(not iyi and kotu and kotu[0]["neden"] == "2 PDF bağlantısı", "iki PDF bağlantılı duyuru: hangisi olduğu tahmin edilmez", str(kotu))
iyi, kotu = pc.liste_coz([kayit("Ocak – Mart 2027 İç Borçlanma Stratejisi", "2026-12-31"),
                          kayit("Şubat – Nisan 2027 İç Borçlanma Stratejisi", "2027-01-29", "https://ornek.com/uploads/2027/01/Tr02.pdf",
                                "http://ms.hmb.gov.tr/uploads/2027/01/Tr02.pdf", "https://ms.hmb.gov.tr/uploads/2027/01/Tr02.exe")])
sina(not iyi and [k["neden"] for k in kotu] == ["0 PDF bağlantısı", "0 PDF bağlantısı"],
     "bağlantısız duyuru ve başka sunucu / http / başka uzantı: indirilecek bağlantı sayılmaz", str(kotu))
iyi, kotu = pc.liste_coz([kayit("Ocak – Mart 2027 İç Borçlanma Stratejisi", "2026-12-30", URL11),
                          kayit("Ocak – Mart 2027 İç Borçlanma Stratejisi", "2026-12-31", URL12)])
sina(len(iyi) == 1 and iyi[0]["url"] == URL12 and not kotu, "aynı dönem iki kez duyurulduysa yenisi alınır")
iyi, kotu = pc.liste_coz([kayit("2027 Yılı İç Borçlanma Stratejisi Hakkında Basın Duyurusu", "2026-12-31", URL12),
                          kayit("İç Borçlanma Stratejisine İlişkin Açıklama", "2026-12-31"), kayit("2027 Yılı Hazine Finansman Programı", "2026-10-30", URL11),
                          kayit("Basın Duyurusu – 12.04.2026", "2026-04-12")])
sina(not iyi and not kotu, "aylık baskı olmayan duyurular (basın açıklaması, yıllık finansman programı) yok sayılır: ne baskı ne de 'anlaşılamayan'", str(kotu))
iyi, kotu = pc.liste_coz([kayit("OCAK – MART 2027 İÇ BORÇLANMA STRATEJİSİ (GÜNCELLEME)", "2026-12-31", URL12)])
sina(not iyi and len(kotu) == 1 and kotu[0]["neden"] == "başlık anlaşılamadı", "baskıya benzeyen ama çözülemeyen başlık 'anlaşılamayan' listesine düşer", str(kotu))
iyi, kotu = pc.liste_coz([{"date": "2026-12-31"}, None, 7, {"title": "düz metin", "date": "x", "content": {}}, L12])
sina([k["ilk_ay"] for k in iyi] == ["2026-12"] and not kotu, "bozuk kayıtlar atlanır, sağlam kayıt yine çözülür")

# ───────────────────────────── 3  gerçek belgeler ─────────────────────────────
print("\n■ 3  gerçek iki baskının okunması")
KAS, ARA = pp.baski_oku(VERI / AD11), pp.baski_oku(VERI / AD12)
sina(ARA["aylar"] == ["2026-12", "2027-01", "2027-02"] and ARA["yayin"] == "2026-11-30" and ARA["dosya"] == AD12,
     "Aralık baskısı: üç ay (yıl dönümüyle) ve belgenin tarihi", f"{ARA['aylar']} {ARA['yayin']}")
sina(KAS["aylar"] == ["2026-11", "2026-12", "2027-01"] and KAS["yayin"] == "2026-10-30", "Kasım baskısı: üç ay ve belgenin tarihi")
BEK12 = {"2026-12": {"odemeler": 137.7, "ic_servis": 117.6, "dis_servis": 20.1, "borclanma_disi": 31.9, "borclanma": 105.9, "ic_borclanma": 105.9,
                     "ihale": 85.9, "dogrudan": 0.0, "kamuya": 20.0, "ic_anapara": 1.5, "ic_faiz": 116.2},
         "2027-01": {"odemeler": 777.8, "ic_servis": 706.7, "dis_servis": 71.1, "borclanma_disi": 106.3, "borclanma": 671.5, "ic_borclanma": 671.5,
                     "ihale": 456.5, "dogrudan": 165.0, "kamuya": 50.0, "ic_anapara": 267.4, "ic_faiz": 439.3},
         "2027-02": {"odemeler": 925.2, "ic_servis": 719.2, "dis_servis": 206.0, "borclanma_disi": 243.4, "borclanma": 681.8, "ic_borclanma": 681.8,
                     "ihale": 461.8, "dogrudan": 110.0, "kamuya": 110.0, "ic_anapara": 569.8, "ic_faiz": 149.4}}
for ay, bek in BEK12.items():
    okunan = ARA["program"].get(ay) or {}
    sina(set(okunan) == set(bek) and all(yakin(okunan[k], v) for k, v in bek.items()),
         f"Aralık baskısı, {ay} finansman programı: 11 satırın hepsi belgedeki rakam", str({k: okunan.get(k) for k in bek if not yakin(okunan.get(k), bek[k])}))
BEK11 = {"2026-11": {"ic_servis": 122.7, "ic_borclanma": 123.4, "ihale": 90.4, "dogrudan": 20.0, "kamuya": 13.0, "ic_anapara": 29.6, "ic_faiz": 93.1},
         "2026-12": {"ic_servis": 117.3, "ic_borclanma": 117.5, "ihale": 102.5, "dogrudan": 0.0, "kamuya": 15.0},
         "2027-01": {"ic_servis": 706.9, "ic_borclanma": 671.5, "ihale": 456.5, "dogrudan": 165.0, "kamuya": 50.0}}
sina(all(yakin((KAS["program"].get(ay) or {}).get(k), v) for ay, bek in BEK11.items() for k, v in bek.items()),
     "Kasım baskısı: üç ayın program rakamları belgedeki gibi",
     str({(ay, k): (KAS["program"].get(ay) or {}).get(k) for ay, bek in BEK11.items() for k, v in bek.items() if not yakin((KAS["program"].get(ay) or {}).get(k), v)}))
od = ARA["odeme"]
sina(yakin(od["2026-12"]["piyasa"], 103.51) and yakin(od["2026-12"]["kamu"], 14.122) and yakin(od["2026-12"]["toplam"], 117.632)
     and yakin(od["2027-02"]["piyasa"], 607.279) and yakin(od["2027-02"]["kamu"], 111.919),
     "Aralık baskısı, sayfa 1 iç borç ödemeleri (piyasa / kamu / toplam, milyar TL)", str(od))
sina(ARA["cumle"] == {"2026-12": {"ic_servis": 117.6, "ic_borclanma": 105.9}, "2027-01": {"ic_servis": 706.7, "ic_borclanma": 671.5},
                      "2027-02": {"ic_servis": 719.2, "ic_borclanma": 681.8}},
     "belgenin cümleleri de okunur (tablodan bağımsız ikinci okuma)", str(ARA["cumle"]))
ay_say = lambda b: {a: sum(r["ay"] == a for r in b["takvim"]) for a in b["aylar"]}
sina(ay_say(ARA) == {"2026-12": 3, "2027-01": 8, "2027-02": 10} and ay_say(KAS) == {"2026-11": 4, "2026-12": 4, "2027-01": 9},
     "ihraç takvimi satır sayıları: Aralık baskısı 3 / 8 / 10, Kasım baskısı 4 / 4 / 9", f"{ay_say(ARA)} {ay_say(KAS)}")
ARALIK = [r for r in ARA["takvim"] if r["ay"] == "2026-12"]
sina(ARALIK == [
    {"ay": "2026-12", "ihale": "2026-12-07", "valor": "2026-12-09", "itfa": "2030-12-04", "senet": "TLREF'e Endeksli Devlet Tahvili, 6 ayda bir kupon ödemeli",
     "vade": "4 Yıl / 1456 Gün", "yontem": "İhale / İlk ihraç"},
    {"ay": "2026-12", "ihale": "2026-12-08", "valor": "2026-12-09", "itfa": "2027-10-06", "senet": "Hazine Bonosu", "vade": "10 Ay / 301 Gün",
     "yontem": "İhale / İlk ihraç"},
    {"ay": "2026-12", "ihale": "2026-12-08", "valor": "2026-12-09", "itfa": "2028-11-08", "senet": "Sabit Kuponlu Devlet Tahvili, 6 ayda bir kupon ödemeli",
     "vade": "2 Yıl / 700 Gün", "yontem": "İhale / Yeniden ihraç"}],
    "Aralık 2026 ihraç takvimi satır satır belgedeki gibi (7 ve 8 Aralık ihaleleri)", str(ARALIK))
sina(any(r["ihale"] == "2027-01-12" and "TLREFK" in r["senet"] and r["yontem"] == "Doğrudan Satış" for r in ARA["takvim"]),
     "TLREFK'ye endeksli kira sertifikası satırı okunuyor (TCMB Doğrudan Alım sayfası tür ayrımında kullanır)")
sina(pp.denetle(ARA, "2026-12") == [] and pp.denetle(KAS, "2026-11") == [] and pp.denetle(ARA) == [], "iki gerçek baskı da denetimden temiz geçer",
     str(pp.denetle(ARA, "2026-12") + pp.denetle(KAS, "2026-11")))
bozuk_pdf = GECICI / "bozuk.pdf"
bozuk_pdf.write_bytes(b"%PDF-1.5\n" + b"bu bir PDF degil " * 5000)
tek_sayfa = GECICI / "tek.pdf"
import pymupdf      # noqa: E402
_d = pymupdf.open()
_d.new_page()
_d.save(str(tek_sayfa))
_d.close()
for yol_, ne in ((bozuk_pdf, "bozuk dosya"), (tek_sayfa, "tek sayfalı PDF"), (GECICI / "yok.pdf", "olmayan dosya")):
    try:
        pp.baski_oku(yol_)
        sina(False, f"{ne}: BaskiHatasi")
    except pp.BaskiHatasi as e:
        sina(str(e).startswith(yol_.stem + ":"), f"{ne}: BaskiHatasi (dosyanın kısa adıyla), başka istisna sızmaz", str(e))
    except Exception as e:      # noqa: BLE001
        sina(False, f"{ne}: BaskiHatasi", f"{type(e).__name__}: {e}")

# ───────────────────────────── 4  denetim ─────────────────────────────
print("\n■ 4  denetle: bozuk okuma pakete girmez")


def boz(b, f):
    k = copy.deepcopy(b)
    f(k)
    return pp.denetle(k, k["aylar"][0] if len(k.get("aylar") or []) == 3 else None)


def takas(b):       # iki ayın sütunu yer değiştirmiş: satır özdeşlikleri tutar, belgenin cümleleri tutmaz
    b["program"]["2026-12"], b["program"]["2027-01"] = b["program"]["2027-01"], b["program"]["2026-12"]
    b["odeme"]["2026-12"], b["odeme"]["2027-01"] = b["odeme"]["2027-01"], b["odeme"]["2026-12"]


s = boz(ARA, takas)
sina(any("tablo ile metin tutmuyor" in x for x in s) and not any("tutmuyor (fark" in x for x in s),
     "sütunlar yanlış aya düşerse: özdeşlikler tutar ama belgenin cümlesi yakalar", str(s))
sina(any("'İç Borçlanma = İhale + Doğrudan + Kamuya Satış' tutmuyor" in x for x in boz(ARA, lambda b: b["program"]["2026-12"].update(ihale=58.9))),
     "tek rakam yanlış okunursa (85,9 → 58,9) özdeşlik yakalar")
sina(any("'İç Borç Servisi = Anapara + Faiz' tutmuyor" in x for x in boz(ARA, lambda b: b["program"]["2027-02"].update(ic_faiz=14.9))),
     "anapara + faiz toplamı tutmazsa yakalanır")
sina(any("okunamayan satır (kamuya)" in x for x in boz(ARA, lambda b: b["program"]["2026-12"].pop("kamuya"))), "eksik satır adıyla söylenir")
sina(any("okunamayan satır" in x for x in boz(ARA, lambda b: b["program"].pop("2027-02"))), "bir ayın sütunu hiç okunamazsa yakalanır")
sina(any("akla yatmayan tutar (ihale)" in x for x in boz(ARA, lambda b: b["program"]["2026-12"].update(ihale=-85.9))), "eksi borçlanma kabul edilmez")
sina(not any("akla yatmayan" in x for x in boz(ARA, lambda b: b["program"]["2026-12"].update(borclanma_disi=-5.0, borclanma=142.7, ic_borclanma=142.7, dogrudan=36.8))),
     "yalnız 'Borçlanma Dışı Kaynaklar' eksi olabilir (kasa birikimi)")
sina(any("akla yatmayan tutar" in x for x in boz(ARA, lambda b: b["program"]["2027-01"].update(odemeler=77780.0))), "binlik ayracı kayarsa (777,8 → 77.780) yakalanır")
sina(any("metindeki program cümlesi okunamadı" in x for x in boz(ARA, lambda b: b["cumle"].pop("2027-01"))),
     "belgenin cümlesi okunamazsa baskı alınmaz (ikinci doğrulama yoksa güvenilmez)")
sina(any("sayfa 1 toplam ödeme" in x for x in boz(ARA, lambda b: b["odeme"]["2026-12"].update(toplam=171.632))), "sayfa 1 ile sayfa 2 tutmazsa yakalanır")
sina(any("piyasa + kamu" in x for x in boz(ARA, lambda b: b["odeme"]["2026-12"].update(piyasa=10.351))), "piyasa + kamu ≠ toplam yakalanır")
sina(any("iç borç ödemeleri tablosu okunamadı" in x for x in boz(ARA, lambda b: b["odeme"].pop("2027-02"))), "ödeme tablosu eksikse yakalanır")
sina(any("2027-02 ihraç takvimi okunamadı" in x for x in boz(ARA, lambda b: b.update(takvim=[r for r in b["takvim"] if r["ay"] != "2027-02"]))),
     "bir ayın ihraç takvimi okunamazsa yakalanır")
sina(any("yayın tarihi okunamadı" in x for x in boz(ARA, lambda b: b.update(yayin=None)))
     and any("ilk ayla (2026-12) tutmuyor" in x for x in boz(ARA, lambda b: b.update(yayin="2026-09-30")))
     and any("ilk ayla (2026-12) tutmuyor" in x for x in boz(ARA, lambda b: b.update(yayin="2026-12-20"))),
     "belgenin tarihi okunamaz ya da ilk ayla tutmazsa yakalanır")
sina(any("aylar ardışık değil" in x for x in boz(ARA, lambda b: b.update(aylar=["2026-12", "2027-02", "2027-03"])))
     and any("2 ay başlığı bulundu" in x for x in boz(ARA, lambda b: b.update(aylar=["2026-12", "2027-01"]))),
     "ay başlıkları üç ardışık ay değilse yakalanır")
sina(any("ilk ay 2026-12, duyuruda 2027-01" in x for x in pp.denetle(ARA, "2027-01")), "belgenin dönemi duyurunun başlığıyla tutmazsa yakalanır")

# ───────────────────────────── 5  pakete işleme ─────────────────────────────
print("\n■ 5  ekle / kur / geriye_gidis")
P = pp.kur([KAS, ARA])
sina(list(P) == ["aylar", "revizyon", "baski_sayisi", "ihale_takvimi", "baskilar"] and P["baski_sayisi"] == 2
     and P["baskilar"] == [{"ilk_ay": "2026-11", "dosya": AD11, "yayin": "2026-10-30"}, {"ilk_ay": "2026-12", "dosya": AD12, "yayin": "2026-11-30"}],
     "paket: beş bölüm, iki baskı kayıtlı (dönem, dosya, tarih)", str(P["baskilar"]))
A = P["aylar"]
sina(list(A) == ["2026-11", "2026-12", "2027-01", "2027-02"] and [A[a]["ufuk"] for a in A] == [1, 1, 2, 3]
     and [A[a]["kaynak"] for a in A] == [AD11, AD12, AD12, AD12],
     "her ay en yakın baskıdan: Kasım kendi baskısından, Aralık kendi baskısından (kesin), Ocak–Şubat Aralık baskısının öngörüsü")
sina(yakin(A["2026-12"]["program"]["ihale"], 85.9) and yakin(A["2027-01"]["program"]["ic_servis"], 706.7) and yakin(A["2026-11"]["program"]["ihale"], 90.4),
     "Aralık'ın rakamı kesin baskıdan (85,9), Kasım baskısındaki öngörüden (102,5) değil")
sina(P["revizyon"]["2026-12"] == [{"ufuk": 2, "yayin": "2026-10-30", "ihale": 102.5}, {"ufuk": 1, "yayin": "2026-11-30", "ihale": 85.9}]
     and P["revizyon"]["2027-01"] == [{"ufuk": 3, "yayin": "2026-10-30", "ihale": 456.5}, {"ufuk": 2, "yayin": "2026-11-30", "ihale": 456.5}],
     "revizyon geçmişi: en eski öngörüden kesine sıralı", str(P["revizyon"].get("2026-12")))
T = P["ihale_takvimi"]
tk = lambda ay: [r for r in T if r["ay"] == ay]
sina(len(T) == 25 and [len(tk(a)) for a in A] == [4, 3, 8, 10] and {r["kaynak"] for r in tk("2026-12")} == {AD12} and {r["kaynak"] for r in tk("2027-01")} == {AD12}
     and {r["kaynak"] for r in tk("2026-11")} == {AD11},
     "ihraç takvimi: her ay için en yeni baskı (Aralık 3 satır — Kasım baskısındaki geçici 4 satır değil)", str([len(tk(a)) for a in A]))
sina([r["ihale"] for r in T] == sorted(r["ihale"] for r in T) and all(r.get("yayin") and r.get("kaynak") for r in T), "takvim ihale gününe göre sıralı, her satırda kaynak ve tarih")
sina(pp.kur([ARA, KAS]) == P and pp.ekle(pp.ekle(pp.bos_paket(), ARA), KAS) == P and pp.ekle(pp.ekle(pp.bos_paket(), KAS), ARA) == P,
     "baskıların işlenme sırası sonucu değiştirmez (önce Aralık sonra Kasım = önce Kasım sonra Aralık)")
once = copy.deepcopy(P)
sina(pp.ekle(P, ARA) is P and pp.ekle(P, KAS) is P and P == once, "aynı baskı ikinci kez işlenmez (paket olduğu gibi döner)")
yalniz_kasim = pp.kur([KAS])
kopya = copy.deepcopy(yalniz_kasim)
pp.ekle(yalniz_kasim, ARA)
sina(yalniz_kasim == kopya, "ekle girdisini değiştirmez (yarıda kalırsa eldeki paket bozulmaz)")
sina(pp.islenenler(P) == {"2026-11", "2026-12"} and pp.islenenler(pp.bos_paket()) == set(), "işlenmiş baskılar: ilk aylarıyla")
eski_bicim = {k: v for k, v in copy.deepcopy(yalniz_kasim).items() if k != "baskilar"}
sina(pp.islenenler(eski_bicim) == {"2026-11"}, "eski biçimli paket ('baskilar' listesi yok): kendi baskısı işlenmiş ay = kesin program")
gecis = pp.ekle(eski_bicim, ARA)
sina(gecis == P, "eski biçimli pakete yeni baskı eklenince baskı listesi kayıtlardan kurulur; sonuç baştan kurulanla aynı",
     str(gecis.get("baskilar")))


def sahte(ilk, ihale=100.0):
    """Denetimden geçen yapay baskı (ilk ayından önceki ayın 28'inde yayımlanmış)."""
    aylar = [ilk, pp.ay_ekle(ilk), pp.ay_ekle(ilk, 2)]
    program, odeme, cumle, takvim = {}, {}, {}, []
    for i, a in enumerate(aylar):
        ih = round(ihale + int(a[5:]) + 10 * i, 1)          # ufka göre değişen rakam: hangi baskıdan geldiği anlaşılır
        servis = round(200.0 + int(a[5:]) + i, 1)
        program[a] = {"ihale": ih, "dogrudan": 10.0, "kamuya": 5.0, "ic_borclanma": ih + 15.0, "borclanma": ih + 15.0,
                      "ic_anapara": servis - 50.0, "ic_faiz": 50.0, "ic_servis": servis, "dis_servis": 20.0, "odemeler": servis + 20.0,
                      "borclanma_disi": servis + 20.0 - (ih + 15.0)}
        odeme[a] = {"piyasa": servis - 10.0, "kamu": 10.0, "toplam": servis}
        cumle[a] = {"ic_servis": servis, "ic_borclanma": ih + 15.0}
        takvim += [{"ay": a, "ihale": f"{a}-{10 + j:02d}", "valor": f"{a}-{12 + j:02d}", "itfa": f"{int(a[:4]) + 2}-{a[5:]}-15", "senet": f"Senet {ilk}/{j}",
                    "vade": "2 Yıl / 728 Gün", "yontem": "İhale / İlk ihraç"} for j in range(i + 1)]
    return {"dosya": f"Tr{int(ilk[5:]):02d}-{ilk}.pdf", "yayin": pp.ay_ekle(ilk, -1) + "-28", "aylar": aylar, "odeme": odeme, "program": program,
            "takvim": takvim, "cumle": cumle}


YAPAY = [sahte(pp.ay_ekle("2026-10", i)) for i in range(6)]          # Ekim 2026 … Mart 2027 (yıl dönümüyle)
sina(all(pp.denetle(b, b["aylar"][0]) == [] for b in YAPAY), "yapay baskılar denetimden geçer (sınamanın kendi sağlaması)",
     str([pp.denetle(b, b["aylar"][0]) for b in YAPAY if pp.denetle(b, b["aylar"][0])][:1]))
TAM = pp.kur(YAPAY)
siralar = list(itertools.permutations(range(6)))
random.Random(20261206).shuffle(siralar)
farkli = [s for s in siralar[:240] if functools.reduce(pp.ekle, [YAPAY[i] for i in s], pp.bos_paket()) != TAM]
sina(not farkli, "altı baskı, 240 değişik işlenme sırası: hepsi aynı paketi verir", str(farkli[:2]))
sina([TAM["aylar"][a]["ufuk"] for a in TAM["aylar"]] == [1, 1, 1, 1, 1, 1, 2, 3] and list(TAM["aylar"])[0] == "2026-10" and list(TAM["aylar"])[-1] == "2027-05",
     "altı baskı sekiz ayı kapsar: altısı kesin, son ikisi öngörü")
BOSLUKLU = pp.kur([YAPAY[i] for i in (0, 1, 3, 5)])                  # Aralık ve Şubat baskıları eksik
ufuk = {a: v["ufuk"] for a, v in BOSLUKLU["aylar"].items()}
sina(ufuk == {"2026-10": 1, "2026-11": 1, "2026-12": 2, "2027-01": 1, "2027-02": 2, "2027-03": 1, "2027-04": 2, "2027-05": 3},
     "aradaki baskı eksikse o ay önceki baskının öngörüsüyle durur (ufuk 2) — 06.12.2026'da Nisan ve Mayıs böyleydi", str(ufuk))
sonra = pp.ekle(pp.ekle(BOSLUKLU, YAPAY[4]), YAPAY[2])
sina(sonra == TAM, "eksik baskılar SONRADAN ve ters sırayla işlenince paket hiç eksik kalmamış gibi olur")
sina(pp.geriye_gidis(TAM, TAM) == [] and pp.geriye_gidis({}, TAM) == [], "aynı kalan paket ve ilk kurulum: sorun yok")
sina(len(BOSLUKLU["ihale_takvimi"]) > len(TAM["ihale_takvimi"]) and pp.geriye_gidis(BOSLUKLU, TAM) == [],
     "eksik baskı tamamlanınca geçici takvim kesinleşir, satır sayısı azalabilir: bu geriye gidiş sayılmaz",
     f"{len(BOSLUKLU['ihale_takvimi'])} → {len(TAM['ihale_takvimi'])} satır: {pp.geriye_gidis(BOSLUKLU, TAM)}")
sina(pp.kisa_ad(AD12) == "Tr12-Aralik-2026-Subat-2027" and pp.kisa_ad("Tr01-Ocak-Mart-2025-Ic-Borclanma-Stratejisi.pdf") == "Tr01-Ocak-Mart-2025"
     and pp.kisa_ad("belge.pdf") == "belge" and pp.kisa_ad(None) == "?", "hata iletilerinde dosyanın kısa adı kullanılır (asıl neden satıra sığsın)")
g = pp.geriye_gidis(TAM, BOSLUKLU)
sina(any("kesin programdan öngörüye dönüyor" in x for x in g) and any("işlenmiş baskılar kayboluyor: 2026-12, 2027-02" in x for x in g), "geriye giden paket: kaybolan baskılar adıyla", str(g))
kisa = pp.kur(YAPAY[:3])
g = pp.geriye_gidis(TAM, kisa)
sina(any("yeni pakette yok" in x for x in g) and any("ihraç takvimi kayboluyor: 2027-03, 2027-04, 2027-05" in x for x in g), "ay kaybı ve o ayların takviminin kaybı yakalanır", str(g))
buyuk = dict(TAM, ihale_takvimi=TAM["ihale_takvimi"] * 10)                     # 110 satır
az = dict(TAM, ihale_takvimi=TAM["ihale_takvimi"] * 8)                         # 88 satır: her ay duruyor ama toplam %20 düşmüş
sina(any("110 satırdan 88 satıra düşüyor" in x for x in pp.geriye_gidis(buyuk, az)) and pp.geriye_gidis(az, buyuk) == []
     and pp.geriye_gidis(buyuk, dict(TAM, ihale_takvimi=(TAM["ihale_takvimi"] * 10)[:-4])) == [],
     "takvim toplamı belirgin düşerse (110 → 88) yakalanır; birkaç satırlık azalma (110 → 106) olağandır", str(pp.geriye_gidis(buyuk, az)))

# ───────────────────────────── 6  uçtan uca ─────────────────────────────
print("\n■ 6  program_cek.main: sahte HMB ile uçtan uca")
sayac = itertools.count(1)
sys.path.insert(0, str(KOK))
import veri_cek as vc      # noqa: E402


def vc_neden(metin):
    """veri_cek'in koşu kaydına yazacağı neden (betiğin çıktısından seçilir)."""
    return vc.neden_bul(metin, 1)



def ortam(paket=None, pdfler=()):
    """Geçici paket + PDF klasörü; pp.OUT ve pp.PDF_DIR oraya çevrilir."""
    d = GECICI / f"o{next(sayac)}"
    d.mkdir()
    pp.OUT, pp.PDF_DIR = d / "program.json", d / "pdf"
    if paket is not None:
        pp.yaz(paket)
    for ad in pdfler:
        pp.PDF_DIR.mkdir(exist_ok=True)
        (pp.PDF_DIR / ad).write_bytes(BAYT[ad])
    return d


def kos(liste, pdf=None, *arg):
    """main'i sahte getir ile çalıştırır → (çıkış kodu, çıktı, istenen adresler)."""
    cagri = []

    def sahte_getir(url, params=None, ikili=False, deneme=3):
        cagri.append(url)
        if url == pc.LISTE_API:
            if isinstance(liste, Exception):
                raise liste
            return copy.deepcopy(liste)
        v = (pdf or {}).get(url.rsplit("/", 1)[1], RuntimeError("HTTP 404"))
        if isinstance(v, Exception):
            raise v
        return v

    pc.getir = sahte_getir
    tampon = io.StringIO()
    with contextlib.redirect_stdout(tampon):
        kod = pc.main(list(arg))
    return kod, tampon.getvalue(), cagri


def disk():
    return pp.OUT.read_bytes() if pp.OUT.exists() else None


def klasor():
    return sorted(p.name for p in pp.PDF_DIR.iterdir()) if pp.PDF_DIR.exists() else []


# a) olağan ay başı: pakette Kasım baskısı var, HMB Aralık baskısını yayımlamış
ortam(pp.kur([KAS]))
kod, metin, cagri = kos([L12, L11], {AD12: BAYT[AD12]})
sina(kod == 0 and "1 yeni baskı pakete işlendi" in metin and "✓ Aralık 2026 – Şubat 2027 İç Borçlanma Stratejisi (2026-11-30) işlendi" in metin,
     "yeni baskı: indirilir, okunur, denetlenir, pakete işlenir (çıkış 0)", metin[-300:])
sina(cagri == [pc.LISTE_API, URL12], "tek liste isteği + yalnız yeni baskının PDF'i (eski baskı yeniden indirilmez)", str(cagri))
sina(json.loads(disk()) == json.loads(json.dumps(P)), "diske yazılan paket = iki gerçek baskıdan baştan kurulan paket")
sina(klasor() == [AD12] and (pp.PDF_DIR / AD12).read_bytes() == BAYT[AD12] and not list(pp.OUT.parent.glob("*.yeni")), "PDF klasöre indi; yarım / geçici dosya kalmadı", str(klasor()))
# b) ertesi koşu
once = disk()
kod, metin, cagri = kos([L12, L11], {})
sina(kod == 0 and metin.startswith("Yeni baskı yok — HMB'deki son baskı: Aralık 2026 – Şubat 2027 İç Borçlanma Stratejisi (2026-11-30); pakette 2 baskı.")
     and cagri == [pc.LISTE_API] and disk() == once, "yeni baskı yoksa: tek liste isteği, indirme yok, dosyaya dokunulmaz", metin)
# c) kuru koşu
ortam(pp.kur([KAS]))
once = disk()
kod, metin, cagri = kos([L12, L11], {AD12: BAYT[AD12]}, "--kuru")
sina(kod == 0 and "işlenecek: Aralık 2026 – Şubat 2027" in metin and AD12 in metin and cagri == [pc.LISTE_API] and disk() == once and klasor() == [],
     "--kuru: ne işleneceğini söyler, indirmez, yazmaz", metin)
# d) liste okunamıyor
kod, metin, cagri = kos(RuntimeError("ConnectTimeout: HTTPSConnectionPool(host='www.hmb.gov.tr')"), {})
sina(kod == 1 and "HATA: HMB duyuru listesi okunamadı" in metin and "YAZILMADI" in metin and disk() == once, "HMB yanıt vermezse: HATA, çıkış 1, paket duruyor", metin)
kod, metin, _ = kos({"code": "rest_no_route", "message": "yok"}, {})
sina(kod == 1 and "HATA: HMB duyuru listesi okunamadı" in metin and disk() == once, "uç nokta başka biçimde yanıt verirse: HATA (sessizce 'yeni baskı yok' denmez)", metin)
bos_liste = [x for x in DUYURU if "Strateji" not in x["title"]["rendered"]]
kod, metin, _ = kos([], {})
kod2, metin2, _ = kos(bos_liste, {})
sina(kod == 1 and kod2 == 1 and "bulunamadı" in metin and "bulunamadı" in metin2 and len(bos_liste) == 2 and disk() == once,
     "liste boşsa ya da içinde hiç strateji baskısı yoksa: HATA (arama / başlık biçimi değişmiş olabilir)", metin + metin2)
# e) PDF indirilemiyor / PDF değil / çok küçük
kod, metin, cagri = kos([L12, L11], {})
sina(kod == 1 and "indirilemedi" in metin and "YAZILMADI" in metin and disk() == once and klasor() == [], "PDF indirilemezse: HATA, paket duruyor, klasörde dosya yok", metin)
kod, metin, _ = kos([L12, L11], {AD12: b"<html><body>Bakim calismasi</body></html>" * 3000})
sina(kod == 1 and "PDF değil" in metin and disk() == once and klasor() == [], "PDF yerine başka içerik gelirse (bakım sayfası): diske yazılmaz", metin)
kod, metin, _ = kos([L12, L11], {AD12: BAYT[AD12][:20000]})
sina(kod == 1 and "boyutu olağan dışı" in metin and disk() == once and klasor() == [], "yarım inen (kısa) dosya: kabul edilmez", metin)
# f) içerik başka dönemin belgesi → denetim; hatalı dosya yeniden kullanılmaz
kod, metin, _ = kos([L12, L11], {AD12: BAYT[AD11]})
sina(kod == 1 and "ilk ay 2026-11, duyuruda 2026-12" in metin and disk() == once, "bağlantıdan başka dönemin belgesi çıkarsa: pakete girmez", metin)
sina(klasor() == [AD12 + ".hatali"], "denetimden geçmeyen dosya kendi adıyla bırakılmaz (.hatali)", str(klasor()))
kod, metin, cagri = kos([L12, L11], {AD12: BAYT[AD12]})
sina(kod == 0 and URL12 in cagri and json.loads(disk()) == json.loads(json.dumps(P)), "HMB belgeyi düzeltince sonraki koşu yeniden indirir ve işler", metin[-200:])
# g) duyuru tarihi ile belgenin tarihi tutmuyor
ortam(pp.kur([KAS]))
once = disk()
kod, metin, _ = kos([dict(L12, date="2026-10-01T17:00:00"), L11], {AD12: BAYT[AD12]})
sina(kod == 1 and "duyuru tarihiyle (2026-10-01) tutmuyor" in metin and disk() == once, "duyurunun tarihi belgedekinden çok farklıysa: pakete girmez", metin)
# h) iki yeni baskıdan biri bozuk: sağlam olan girer, koşu yine HATA ile biter
ortam()
kod, metin, cagri = kos([L12, L11], {AD11: BAYT[AD11], AD12: b"%PDF-1.5\n" + b"0" * 80000})
sina(kod == 1 and "✓ Kasım 2026 – Ocak 2027" in metin and "işlenebilen 1 baskı eklendi" in metin and json.loads(disk()) == json.loads(json.dumps(pp.kur([KAS]))),
     "paket yokken iki baskı: sağlam olan işlenir, bozuk olan girmez, çıkış 1 (sessiz kalınmaz)", metin[-300:])
sina(metin.strip().splitlines()[-1].startswith("HATA: İç Borçlanma Stratejisi — 1 sorun:"), "son satır HATA satırıdır (koşu kaydına neden olarak o geçer)", metin.strip().splitlines()[-1])
# i) başlığı anlaşılamayan duyuru
ortam(P)
once = disk()
yeni_ad = "https://ms.hmb.gov.tr/uploads/2026/12/Tr01-Ocak-Mart-2027-Ic-Borclanma-Stratejisi-0123456789abcdef.pdf"
kod, metin, cagri = kos([kayit("Ocak – Mart 2027 İç Borçlanma Stratejisi (Güncelleme)", "2026-12-31", yeni_ad), L12, L11], {})
sina(kod == 1 and "başlık anlaşılamadı" in metin and "YAZILMADI" in metin and cagri == [pc.LISTE_API] and disk() == once,
     "paketteki son baskıdan YENİ, başlığı anlaşılamayan strateji duyurusu: HATA (yeni baskı sessizce kaçmaz)", metin)
kod, metin, _ = kos([L12, kayit("Kasım – Ocak 2027 İç Borçlanma Stratejisi Hakkında", "2026-11-15", yeni_ad), L11], {})
sina(kod == 0 and "Yeni baskı yok" in metin, "eski tarihli anlaşılamayan duyuru gürültü yapmaz", metin)
kod, metin, _ = kos([kayit("2027 Yılı İç Borçlanma Stratejisine İlişkin Basın Duyurusu", "2026-12-31", yeni_ad), kayit("Basın Duyurusu – 05.01.2027", "2027-01-05"), L12, L11], {})
sina(kod == 0 and "Yeni baskı yok" in metin and disk() == once, "yeni tarihli ama aylık baskı olmayan duyurular yanlış alarm üretmez", metin)
kod, metin, _ = kos([kayit("Ocak – Mart 2027 İç Borçlanma Stratejisi", "2026-12-31", yeni_ad, URL12), L12, L11], {})
sina(kod == 1 and "2 PDF bağlantısı" in metin and disk() == once, "yeni duyuruda iki PDF bağlantısı varsa: HATA, tahmin yürütülmez", metin)
# j) HMB işlenmiş bir dönemin belgesini yeniden yüklemiş
degisik = URL12.replace("7f5b2f606669197c", "0000000000000000")
kod, metin, cagri = kos([kayit(L12["title"]["rendered"], "2026-11-30", degisik), L11], {})
sina(kod == 1 and "2026-12 baskısı HMB'de yeniden yüklenmiş" in metin and "elle bakılmalı" in metin and cagri == [pc.LISTE_API] and disk() == once,
     "işlenmiş dönem HMB'de başka dosyayla duruyorsa: HATA, paket duruyor, kendiliğinden değiştirilmez", metin)
sina("elle bakılmalı" in vc_neden(metin)[:170], "bu iletinin özü koşu kaydına geçen ilk 170 karaktere sığar", vc_neden(metin)[:170])
sina(pc.degisenler(pc.liste_coz([L12, L11])[0], P) == [] and pc.degisenler(pc.liste_coz([L12, L11])[0], eski_bicim) == [],
     "dosya adları tutuyorsa (ya da paket eski biçimliyse) yeniden yükleme uyarısı yok")
# k) liste paketin gerisinde / paketin ilk ayından eski baskı
kod, metin, _ = kos([L11], {})
sina(kod == 0 and "liste paketin gerisinde: pakette 2026-12" in metin and disk() == once, "liste paketten geride kalırsa (HMB eski listeyi döndürürse): yazmaz, not düşer", metin)
ortam(pp.kur([ARA]))
once = disk()
kod, metin, cagri = kos([L12, L11], {AD11: BAYT[AD11]})
sina(kod == 0 and "Yeni baskı yok" in metin and cagri == [pc.LISTE_API] and disk() == once, "paketin ilk ayından ESKİ baskılar indirilmez (liste 2023'e kadar gider)", metin)
sina([k["ilk_ay"] for k in pc.eksikler(liste, P)] == [] and [k["ilk_ay"] for k in pc.eksikler(liste, pp.kur([KAS]))] == ["2026-12"]
     and len(pc.eksikler(liste, pp.bos_paket())) == 38, "eksikler: paket güncelse boş; Aralık eksikse yalnız o; paket boşsa listenin hepsi")
sina([k["ilk_ay"] for k in pc.eksikler(liste, pp.kur([sahte("2026-08"), sahte("2026-09"), sahte("2026-11")]))] == ["2026-10", "2026-12"],
     "aradaki eksik baskı da bulunur (Ekim), yalnız sondaki değil")
# l) önceden inmiş sağlam PDF yeniden indirilmez
ortam(pp.kur([KAS]), [AD12])
kod, metin, cagri = kos([L12, L11], {})
sina(kod == 0 and cagri == [pc.LISTE_API] and "1 yeni baskı pakete işlendi" in metin, "klasörde sağlam PDF varsa yeniden indirilmez", metin[-200:])
# m) --arsiv
ortam(P)
once = disk()
kod, metin, cagri = kos([L12, L11], {AD11: BAYT[AD11], AD12: BAYT[AD12]}, "--arsiv")
sina(kod == 0 and "arşiv: paketteki 2 baskının 2 PDF'i" in metin and klasor() == [AD11, AD12] and disk() == once and sorted(cagri[1:]) == sorted([URL11, URL12]),
     "--arsiv: paketteki baskıların PDF'lerini indirir, paketi değiştirmez", metin)
kod, metin, cagri = kos([L12, L11], {}, "--arsiv")
sina(kod == 0 and cagri == [pc.LISTE_API], "--arsiv ikinci kez: klasördekiler yeniden indirilmez", str(cagri))
shutil.rmtree(pp.PDF_DIR)
kod, metin, _ = kos([L12, L11], {AD11: BAYT[AD11]}, "--arsiv")
sina(kod == 1 and "HATA: 1 PDF indirilemedi" in metin and klasor() == [AD11] and disk() == once, "--arsiv: inmeyen PDF varsa HATA", metin)
# n) bozuk paket
ortam()
pp.OUT.write_text('{"aylar": {"2026-11"', encoding="utf-8")
once = disk()
kod, metin, cagri = kos([L12, L11], {AD11: BAYT[AD11], AD12: BAYT[AD12]})
sina(kod == 1 and "program.json okunamadı" in metin and "YAZILMADI" in metin and disk() == once and cagri == [], "bozuk paketin üstüne yazılmaz, baştan da kurulmaz (HATA)", metin)
pp.OUT.write_text("[]", encoding="utf-8")
kod, metin, _ = kos([L12, L11], {})
sina(kod == 1 and "okunamadı" in metin and disk() == b"[]", "beklenmeyen biçimdeki paket: HATA")
# o) pdf_al yalnız HMB'nin dosya sunucusundan indirir
for kotu_url in ("https://ornek.com/uploads/2026/11/x.pdf", "https://ms.hmb.gov.tr/uploads/2026/11/../../x.pdf", "https://ms.hmb.gov.tr/uploads/2026/11/x.pdf?y=1",
                 "http://ms.hmb.gov.tr/uploads/2026/11/x.pdf", "https://ms.hmb.gov.tr.ornek.com/uploads/2026/11/x.pdf"):
    cagri_once = []
    pc.getir = lambda url, params=None, ikili=False, deneme=3: cagri_once.append(url) or BAYT[AD12]
    try:
        pc.pdf_al({"url": kotu_url, "baslik": "deneme"}, pp.PDF_DIR)
        sina(False, f"beklenmeyen adres reddedilir: {kotu_url}")
    except pp.BaskiHatasi:
        sina(not cagri_once, f"beklenmeyen adrese istek gitmez: {kotu_url[:58]}")

# ───────────────────────────── 7  koşu kaydı ve takvim ─────────────────────────────
print("\n■ 7  veri koşusu ve takvimle bağlantı")
ortam(P)
_, metin_liste, _ = kos(RuntimeError("ReadTimeout: x"), {})
_, metin_yeni, _ = kos([kayit("Ocak – Mart 2027 İç Borçlanma Stratejisi (Güncelleme)", "2026-12-31", yeni_ad), L12, L11], {})
ortam(pp.kur([KAS]))
_, metin_pdf, _ = kos([L12, L11], {})
sina(vc.neden_bul(metin_liste, 1).startswith("HATA: HMB duyuru listesi okunamadı") and vc.neden_bul(metin_yeni, 1).startswith("HATA: İç Borçlanma Stratejisi — 1 sorun")
     and "indirilemedi" in vc.neden_bul(metin_pdf, 1), "veri_cek başarısızlık nedenini betiğin HATA satırından alır (sabah kontrolcüsü onu gösterir)",
     vc.neden_bul(metin_pdf, 1))
spec_t = importlib.util.spec_from_file_location("takvim_uret", KOK / "takvim" / "takvim_uret.py")
tu = importlib.util.module_from_spec(spec_t)
spec_t.loader.exec_module(tu)
ortam(P)
tu.PROGRAM = pp.OUT
olay = {o["tarih"]: o for o in tu.hazine_olaylar()}
sina(olay.get("2026-12-07", {}).get("baslik") == "Hazine ihracı: 4 Yıl TLREF'e Endeksli Devlet Tahvili (ilk ihraç)" and olay["2026-12-07"]["donem"] == "valör 09.12.2026"
     and olay.get("2026-12-08", {}).get("baslik") == "Hazine ihracı: 10 Ay Hazine Bonosu (ilk ihraç); 2 Yıl Sabit Kuponlu Devlet Tahvili (yeniden ihraç)",
     "yeni biçimli paketten ekonomik takvim: 7 ve 8 Aralık ihaleleri bültenin takvimine doğru düşer", str(olay.get("2026-12-07")))
sina(len(olay) == len({r["ihale"] for r in P["ihale_takvimi"]}) and all(o["kategori"] == "ihale" for o in olay.values()), "takvimde her ihale günü tek olay")
yml = (KOK / ".github" / "workflows" / "veri-guncelle.yml").read_text(encoding="utf-8")
gonder = (KOK / "kontrol" / "veri_gonder.sh").read_text(encoding="utf-8")      # commit listesi 18.12.2026'dan beri bu betikte
sina("pymupdf" in yml and "requests" in yml and "kontrol/veri_gonder.sh" in yml and '"hazine ihale "' in gonder and "python veri_cek.py" in yml,
     "bulut koşusu: PDF kitaplığı kurulu, veri_cek çalışıyor, 'hazine ihale ' klasörü commit ediliyor (yeni program.json depoya girer)")
gi = (KOK / ".gitignore").read_text(encoding="utf-8")
sina("hazine ihale /borclanma programi/pdf/" in gi, "indirilen PDF'ler depoya girmez (.gitignore)")
sina(("Hazine Borçlanma Stratejisi", "hazine ihale /borclanma programi/program_cek.py") in vc.MODULLER, "betik veri koşusunun modül listesinde")
sina((GERCEK_PAKET.read_bytes() if GERCEK_PAKET.exists() else None) == gercek_once, "depodaki program.json'a dokunulmadı")

shutil.rmtree(GECICI, ignore_errors=True)
print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
