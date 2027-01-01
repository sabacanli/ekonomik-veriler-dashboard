"""Resmî Gazete Takibi: fihrist okuma, taban eleme, madde ayırma, sayı denetimi, e-posta zamanlaması, sabah denetimi.
Ağ ve model yok: kayıtlar kontrol/sinama/veri/rg/ (16.12.2026 sayısının fihristi, 13 numaralı kararı — Zorunlu Karşılıklar
Tebliği değişikliği — ve o tebliğin mevzuat.gov.tr'deki güncel metni).
"""
import datetime as dt
import json
import os
import sys

from _ortak import KOK, KAYIT      # noqa: E402

sys.path.insert(0, str(KOK / "resmigazete"))
sys.path.insert(0, str(KOK / "kontrol"))
import rg  # noqa: E402
import eposta as ep  # noqa: E402
import saglik_kontrol as sk  # noqa: E402

V = KAYIT / "rg"
gecen = kalan = 0


def bak(ad, kosul, ek=""):
    global gecen, kalan
    if kosul:
        gecen += 1
    else:
        kalan += 1
        print("  ✗", ad, "|", str(ek)[:300])


# ───────────── 1) Fihrist ─────────────
F = rg.fihrist_coz(rg.coz((V / "fihrist_20261216.htm").read_bytes()), "2026-12-16")
K = {k["no"]: k for k in F["kararlar"]}
bak("sayı 33462", F["sayi"] == "33462", F["sayi"])
bak("13 karar (ilânlar hariç)", len(K) == 13, sorted(K))
bak("13. karar ZK tebliği", "Zorunlu Karşılıklar Hakkında Tebliğ" in K[13]["ad"] and K[13]["url"].endswith("/eskiler/2026/12/20261216-13.htm"), K.get(13))
bak("tür başlığı okunuyor", K[13]["tur"] == "TEBLİĞLER" and K[2]["tur"] == "YÖNETMELİKLER", (K[13]["tur"], K[2]["tur"]))
bak("pdf karar bağlantısı", K[1]["url"].endswith(".pdf"), K[1]["url"])
bak("başlıkta baştaki tire yok", not any(k["ad"].startswith(("–", "-", "—")) for k in K.values()))
try:
    rg.fihrist_coz(rg.coz((V / "fihrist_20261216.htm").read_bytes()), "2026-12-17")
    bak("başka günün fihristi reddedilir", False)
except ValueError:
    bak("başka günün fihristi reddedilir", True)
taban = {n for n, k in K.items() if rg.TABAN.search(k["ad"])}
bak("taban eleme: finansla ilgili 5 karar", taban == {3, 9, 10, 11, 13}, sorted(taban))
bak("taban eleme: Harp Okulları / ormancılık seçilmez", not ({2, 4} & taban))
bak("kimlik → adres (mükerrer)", rg.kimlik_url("2022-12-31M5")[0].endswith("/eskiler/2022/12/20221231M5.htm"))

# ───────────── 2) Adaylar ─────────────
A = rg.adaylar(dt.datetime(2026, 12, 20, 23, 30, tzinfo=rg.TR))
bak("gece: yarının sayısı aranır", "2026-12-21" in A and "2026-12-20" in A and "2026-12-20M1" in A, A)
A = rg.adaylar(dt.datetime(2026, 12, 20, 12, 0, tzinfo=rg.TR))
bak("gündüz: yarının sayısı aranmaz", "2026-12-21" not in A and "2026-12-19" in A, A)
A = rg.adaylar(dt.datetime(2026, 12, 16, 23, 30, tzinfo=rg.TR))
bak("başlangıçtan eski sayı aranmaz", all(k[:10] >= "2026-12-16" for k in A), A)

# ───────────── 3) Karar metni ve madde ayırma ─────────────
metin = rg.duz_metin(rg.coz((V / "karar_20261216-13.htm").read_bytes()))
bak("karar metni tek satırda cümle", "geçici 16 ncı maddesinin birinci fıkrasında yer alan “31/12/2026” ibaresi “28/1/2028” şeklinde değiştirilmiştir" in metin)
zk = (V / "zk_teblig.txt").read_text(encoding="utf-8")
B = rg.maddeleri_bol(zk)
bak("geçici 16 ve geçici 17 ayrıldı", "geçici 16" in B and "geçici 17" in B and "16" in B, sorted(B)[:8])
bak("geçici 16 içeriği: kredi büyümesi", "Kredi büyümesine dayalı" in B["geçici 16"] and "büyüme oranının" in B["geçici 16"], B.get("geçici 16", "")[:200])
bak("geçici 16 ≠ madde 16", "Yürütme" in B["16"] and "büyüme" not in B["16"][:200], B["16"][:120])
bak("madde sonraki maddeye taşmıyor", "GEÇİCİ MADDE 17" not in B["geçici 16"])
for ham, beklenen in (("geçici 16 ncı", "geçici 16"), ("Ek Madde 2", "ek 2"), ("93 üncü", "93"), ("mükerrer 298", "mükerrer 298"), ("13/A", "13/a"), ("Geçici 67", "geçici 67"), ("birinci", "")):
    bak(f"madde anahtarı: {ham}", rg.madde_anahtar(ham) == beklenen, rg.madde_anahtar(ham))
B2 = rg.maddeleri_bol("Amaç\nMadde 1 – Bu Kanunun amacı…\nTanımlar\nMadde 2 – Kısa.\nEk Madde 1- (Ek: 1/1/2020) Uzun metin burada.\nMadde 2 – Bu, aynı numaranın daha uzun olan asıl metnidir ve seçilmelidir.")
bak("yinelenen maddede uzun olan", "asıl metnidir" in B2["2"] and "ek 1" in B2 and B2["1"].startswith("Amaç"), B2)
bak("adı büyük harfli mevzuat okunur yazılır", rg.buyuk_ilk("TEBLİĞLER") == "Tebliğler" and rg.buyuk_ilk("ZORUNLU KARŞILIKLAR HAKKINDA TEBLİĞ") == "Zorunlu Karşılıklar Hakkında Tebliğ",
    rg.buyuk_ilk("ZORUNLU KARŞILIKLAR HAKKINDA TEBLİĞ"))
bak("künye: kanun", rg.atif_kunye({"tur": "kanun", "no": "5411", "ad": "Bankacılık Kanunu", "mz": None, "rg_tarih": "", "rg_sayi": ""}) == "5411 sayılı Bankacılık Kanunu")

# ───────────── 4) Mekanik denetim ─────────────
iyi = {"baslik": "Kredi büyümesine bağlı zorunlu karşılık uygulaması 28 Ocak 2028'e uzatıldı",
       "ozet": "Merkez Bankası, kredi büyümesine dayalı zorunlu karşılık uygulamasının bitiş tarihini 31 Aralık 2026'dan 28 Ocak 2028'e uzattı.",
       "detay": ["Geçici 16. maddedeki bitiş tarihi: 31/12/2026 → 28/1/2028."], "yururluk": "yayımı tarihinde", "onem": 3,
       "atiflar": [{"kaynak": 1, "kunye": "Zorunlu Karşılıklar Hakkında Tebliğ (Sayı: 2013/15), geçici madde 16", "aciklama": "Kredi büyümesi yüzde 0,5'i aşan bankalara ek zorunlu karşılık getirir."}],
       "alintilar": ["maddesinin birinci fıkrasında yer alan “31/12/2026” ibaresi “28/1/2028” şeklinde değiştirilmiştir"]}
kr = {"ad": K[13]["ad"], "tarih_yazi": "16 Aralık 2026 33462"}
bak("doğru özet geçer", rg.denetle(iyi, metin, [B["geçici 16"]], kr) == [], rg.denetle(iyi, metin, [B["geçici 16"]], kr))
kotu = json.loads(json.dumps(iyi)); kotu["ozet"] = kotu["ozet"].replace("2028", "2029")
bak("kaynakta olmayan yıl yakalanır", any("2029" in x for x in rg.denetle(kotu, metin, [B["geçici 16"]], kr)))
kotu = json.loads(json.dumps(iyi)); kotu["detay"] = ["Oran yüzde 0,75'e çıkarıldı."]
bak("kaynakta olmayan oran yakalanır", any("75" in x for x in rg.denetle(kotu, metin, [B["geçici 16"]], kr)))
kotu = json.loads(json.dumps(iyi)); kotu["alintilar"] = ["Bu cümle karar metninde hiçbir yerde geçmemektedir, uydurmadır."]
bak("uydurma alıntı yakalanır", any("alıntı" in x for x in rg.denetle(kotu, metin, [B["geçici 16"]], kr)))
kotu = json.loads(json.dumps(iyi)); kotu["alintilar"] = ["ibaresi  “28/1/2028”\nşeklinde   değiştirilmiştir. MADDE 2- Aynı Tebliğin"]
bak("alıntıda boşluk farkı hoş görülür", rg.denetle(kotu, metin, [B["geçici 16"]], kr) == [])
bak("atıf kaynağı olmadan 0,5 yakalanır", any("5" in x for x in rg.denetle(iyi, metin, [], kr)))

# ───────────── 5) E-posta ─────────────
paket = {"kimlik": "2026-12-16", "tarih": "2026-12-16", "sayi": "33462", "mukerrer": None, "url": F["url"], "toplam": 13,
         "kararlar": [{"no": 13, "tur": "Tebliğler", "ad": K[13]["ad"], "url": K[13]["url"], "kurum": "Türkiye Cumhuriyet Merkez Bankası", "durum": "ozet",
                       **{a: iyi[a] for a in ("baslik", "ozet", "detay", "yururluk", "onem")},
                       "atiflar": [{"kunye": iyi["atiflar"][0]["kunye"], "aciklama": "Kredi <b>büyümesi</b> & karşılık.", "url": "https://www.mevzuat.gov.tr/mevzuat?MevzuatNo=19166&MevzuatTur=9&MevzuatTertip=5"}]},
                      {"no": 3, "tur": "Yönetmelikler", "ad": "Bir <yönetmelik>", "url": "https://www.resmigazete.gov.tr/eskiler/2026/12/20261216-3.htm", "durum": "ozetsiz", "not": "Özet üretilemedi."}]}
h = ep.html_yap([paket], "yayin")
bak("e-postada başlık, atıf kutusu, resmî metin bağlantısı", iyi["baslik"].replace("'", "&#x27;") in h and "Atıf yapılan mevzuat ne diyor?" in h and K[13]["url"] in h)
bak("e-postada metin kaçışlı", "&lt;b&gt;büyümesi&lt;/b&gt; &amp; karşılık" in h and "Bir &lt;yönetmelik&gt;" in h and "<yönetmelik>" not in h)
bak("yayın e-postasında deneme kutusu yok", "Deneme gönderimi" not in h and "Deneme gönderimi" in ep.html_yap([paket], "deneme"))
bak("site bağlantısı sayıya gider", "https://ekordion.com.tr/resmi-gazete.html#2026-12-16" in h)
konu = ep.konu_yap([paket])
bak("konu satırı", konu.startswith("Resmî Gazete 16 Aralık 2026 — finans ve bankacılıkta 2 karar: ") and len(konu) <= 150, konu)
d = ep.metin_yap([paket])
bak("düz metin sürümü", iyi["baslik"] in d and K[13]["url"] in d)
durum = {"islenen": {"2026-12-16": {"adet": 2, "ozetli": 1}, "2026-12-15": {"adet": 0, "ozetli": 0}, "2026-12-10": {"adet": 3, "ozetli": 3}}, "eposta": {}}
asil = rg.VERI
import tempfile, pathlib  # noqa: E402
with tempfile.TemporaryDirectory() as g:
    rg.VERI = pathlib.Path(g)
    for k in ("2026-12-16", "2026-12-15", "2026-12-10"):
        rg.yaz_json(rg.VERI / f"{k}.json", {**paket, "kimlik": k, "tarih": k, "kararlar": paket["kararlar"] if k != "2026-12-15" else []})
    an = dt.datetime(2026, 12, 16, 0, 20, tzinfo=rg.TR)
    b = ep.bekleyen(durum, "yayin", an)
    bak("bekleyen: yalnız ilgili kararı olan taze sayı", [p["kimlik"] for p in b] == ["2026-12-16"], [p["kimlik"] for p in b])
    durum["eposta"] = {"2026-12-16": {"deneme": {"adet": 1}}}
    bak("deneme gönderimi yayını engellemez", len(ep.bekleyen(durum, "yayin", an)) == 1 and ep.bekleyen(durum, "deneme", an) == [])
    durum["eposta"]["2026-12-16"]["yayin"] = {"adet": 10}
    bak("gönderilen sayı yeniden gönderilmez", ep.bekleyen(durum, "yayin", an) == [])
rg.VERI = asil

# ───────────── 6) Sabah denetimi ─────────────
n = dt.datetime(2026, 12, 18, 9, 43, tzinfo=sk.TR)
ayar = {"kip": "yayin", "baslangic": "2026-12-16"}
tamam = {"islenen": {"2026-12-17": {"adet": 0, "ozetli": 0}, "2026-12-18": {"adet": 2, "ozetli": 2}},
         "eposta": {"2026-12-18": {"yayin": {"zaman": "18.12.2026 00:12", "adet": 10, "zamanlandi": "2026-12-18T01:00:00+03:00"}}}}
bak("sağlıklı durumda bulgu yok", sk.rg_bulgulari(ayar, tamam, {}, n) == [], sk.rg_bulgulari(ayar, tamam, {}, n))
x = sk.rg_bulgulari(ayar, {"islenen": {"2026-12-16": {"adet": 0}}}, {}, n)
bak("işlenmeyen sayılar bildirilir", any("işlenmemiş" in b[1] for b in x), x)
x = sk.rg_bulgulari(ayar, {**tamam, "sorun": {"zaman": "18.12.2026 00:10", "ne": "ANTHROPIC_API_KEY tanımlı değil"}}, {}, n)
bak("sistem sorunu bildirilir", any(b[0] == "sorun" for b in x), x)
x = sk.rg_bulgulari(ayar, {**tamam, "eposta": {}}, {}, n)
bak("gönderilmeyen e-posta bildirilir", any("gönderilmemiş" in b[1] for b in x), x)
gec = json.loads(json.dumps(tamam)); gec["eposta"]["2026-12-18"]["yayin"] = {"zaman": "18.12.2026 03:35", "adet": 10, "zamanlandi": None}
x = sk.rg_bulgulari(ayar, gec, {}, n)
bak("geç giden e-posta bilgi olarak söylenir", any(b[0] == "bilgi" and "03:35" in b[1] for b in x), x)
eks = json.loads(json.dumps(tamam)); eks["islenen"]["2026-12-18"]["ozetli"] = 1
bak("özetsiz karar bildirilir", any("özeti çıkarılamadı" in b[1] for b in sk.rg_bulgulari(ayar, eks, {}, n)))
kul = {"kosular": [{"zaman": f"{g:02d}.12.2026 00:10", "usd": 0.6} for g in range(1, 18)]}
bak("harcama eşiği", any("USD" in b[1] for b in sk.rg_bulgulari(ayar, tamam, kul, n)) and not any("USD" in b[1] for b in sk.rg_bulgulari(ayar, tamam, {"kosular": kul["kosular"][:5]}, n)))
bak("başlangıç gününde 'işlenmemiş' denmez", sk.rg_bulgulari(ayar, {}, {}, dt.datetime(2026, 12, 16, 9, 43, tzinfo=sk.TR)) == [])

# ── PDF metni okunmuyorsa (bozuk yazı tipi / taranmış) görüntüden okutulur; özetsiz sayının e-postası gitmez (17.12.2026) ──
_pdf = (V / "bozuk_yazi_tipi_20261217-4.pdf").read_bytes()
_t = rg.pdf_metin(_pdf)
bak("bozuk yazı tipli PDF'in metni okunur sayılmaz", len(_t) > 50 and not rg.metin_okunur_mu(_t), repr(_t[:60]))
bak("gerçek metin okunur sayılır", rg.metin_okunur_mu("Bankamızca, vadesine en çok 3 ay kalan senetler karşılığında yapılacak reeskont işlemlerinde uygulanacak iskonto faiz oranı yıllık yüzde 36,75, avans işlemlerinde uygulanacak faiz oranı ise yıllık yüzde 37,75 olarak tespit edilmiştir."))
bak("boş / kısa metin okunur sayılmaz", not rg.metin_okunur_mu("") and not rg.metin_okunur_mu("TEBLİĞ"))

# ── Resmî tatil: fihrist adresi açılır ama sayı yoktur (01.01.2027) — "işlenmiş" sayılır, her koşuda yeniden denenmez ──
_tatil = '<html><body><p>T.C. Resmî Gazete</p><p>1 Ocak 2027 CUMA</p><p>15/7/2018 tarihli ve 30479 sayılı Resmî Gazete\'de yayımlanan &quot;Resmî Gazete Hakkında\n Cumhurbaşkanlığı Kararnamesi (Kararname Numarası: 10)&quot; uyarınca bugün <b>Resmî Gazete</b>\n yayımlanmamaktadır.</p></body></html>'
bak("tatil sayfası tanınır", rg.yayin_yok_mu(_tatil))
bak("olağan fihrist tatil sayılmaz", not rg.yayin_yok_mu("<p>31 Aralık 2026 Tarihli ve 33477 Sayılı Resmî Gazete</p><p>Yürütme ve İdare Bölümü</p>") and not rg.yayin_yok_mu(""))
_g0 = rg.getir
rg.getir = lambda url, ikili=False, **k: (200, _tatil.encode("windows-1254"))
bak("tatil günü 'yayın yok' döner (başlık hatası değil)", rg.yayimlandi_mi("2027-01-01") == {"yayin_yok": True}, rg.yayimlandi_mi("2027-01-01"))
rg.getir = _g0

# ── Metin katmanı yalnız kabuk (başlık + imza), gövde resim: "okunur" görünür ama karar görüntüden okutulmalı (31.12.2026:
#    sekiz Cumhurbaşkanı kararı özetsiz ya da "metinde maddeler yer almıyor" diyen özetle yayımlandı) ──
import fitz  # noqa: E402
def _pdf_kur(govde_resim, yazi):
    d = fitz.open(); s_ = d.new_page(width=383, height=618)
    s_.insert_textbox(fitz.Rect(15, 10, 370, 300), yazi, fontsize=8)
    if govde_resim:
        pm = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 40, 20), False); pm.clear_with(230)
        s_.insert_image(fitz.Rect(16, 342, 365, 342 + govde_resim), pixmap=pm, keep_proportion=False)
    return d.tobytes()
_kabuk = "CUMHURBASKANI KARARI\nKarar Sayisi: 12187\n30 Aralik 2026\nRecep Tayyip ERDOGAN\nCUMHURBASKANI\n31 Aralik 2026 PERSEMBE   Resmi Gazete   Sayi : 33477 " + "x" * 40
bak("kabuk metin tek başına 'okunur' görünür (tuzak)", rg.metin_okunur_mu(rg.pdf_metin(_pdf_kur(180, _kabuk))))
bak("gövdesi resim olan kararın metni eksik sayılır", rg.pdf_metni_eksik(_pdf_kur(180, _kabuk)))
bak("tek paragraflık küçük gövde resmi de yakalanır", rg.pdf_metni_eksik(_pdf_kur(40, _kabuk)))
bak("resimsiz metin PDF'i eksik sayılmaz", not rg.pdf_metni_eksik(_pdf_kur(0, _kabuk)))
bak("uzun metinli sayfa resim olsa da eksik sayılmaz", not rg.pdf_metni_eksik(_pdf_kur(180, "Madde metni uzun uzun devam eder. " * 60)))
bak("bozuk PDF eksik sayılmaz (çökmeden)", rg.pdf_metni_eksik(b"pdf degil") is False)
class _M:                                                # görüntüden okuma yoluna girildi mi?
    pass
_g = rg.getir, rg.goruntuden_oku
rg.getir = lambda url, ikili=False, **k: (200, _pdf_kur(180, _kabuk))
rg.goruntuden_oku = lambda model, pngler: "MADDE 1- Kararın gövdesi görüntüden okundu. " * 5
_k = {"no": 5, "url": "https://x/20261231-5.pdf"}
_t = rg.karar_metni_al(_k, _M())
bak("kabuk metinli karar görüntüden okutulur", "görüntüden okundu" in _t and _k.get("goruntuden") is True, _t[:60])
bak("model yokken kabuk metin dönmez", rg.karar_metni_al({"no": 5, "url": "https://x/20261231-5.pdf"}, None) == "")
rg.getir, rg.goruntuden_oku = _g
for _soz in ["Yayımlanan metinde kararın maddeleri yer almadığından süre ve oran verilemedi.", "Yeni oran verilen metinde yer almıyor.", "Kararın madde metni verilen belgede bulunmadığından aktarılamadı."]:
    kotu = json.loads(json.dumps(iyi)); kotu["detay"] = kotu["detay"] + [_soz]
    bak("içi boş özet yayımlanmaz: " + _soz[:34], any("içeriğini vermiyor" in x for x in rg.denetle(kotu, metin, [B["geçici 16"]], kr)), rg.denetle(kotu, metin, [B["geçici 16"]], kr))
_png, _n = rg.pdf_goruntuler(_pdf)
bak("PDF sayfası görüntüye çevrilir", _n == 1 and len(_png) == 1 and _png[0][:4] == b"\x89PNG")
import tempfile  # noqa: E402
with tempfile.TemporaryDirectory() as _td:
    _eski = rg.VERI; rg.VERI = pathlib.Path(_td)
    (rg.VERI / "2026-12-17.json").write_text(json.dumps({"kimlik": "2026-12-17", "kararlar": [{"no": 4, "durum": "okunamadi"}]}), encoding="utf-8")
    (rg.VERI / "2026-12-18.json").write_text(json.dumps({"kimlik": "2026-12-18", "kararlar": [{"no": 1, "durum": "okunamadi"}, {"no": 2, "durum": "ozet"}]}), encoding="utf-8")
    _b = ep.bekleyen({"islenen": {"2026-12-17": {"adet": 1, "ozetli": 0}, "2026-12-18": {"adet": 2, "ozetli": 1}}}, "yayin", dt.datetime(2026, 12, 18, 1, 0, tzinfo=rg.TR))
    rg.VERI = _eski
bak("yalnız 'okunamadı' notundan oluşan sayının e-postası gönderilmez", [p["kimlik"] for p in _b] == ["2026-12-18"], [p["kimlik"] for p in _b])

print(f"\nSONUÇ: {'hepsi geçti' if not kalan else str(kalan) + ' DENETİM KALDI'} ({gecen + kalan} denetim)")
sys.exit(1 if kalan else 0)
