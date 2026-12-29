"""Özel Sektör Tahvilleri: KAP bildirimi çözme, sayı/tarih okuma, itfa olanın listeden düşmesi, paket, sabah denetimi.
Ağ yok: kayıtlar kontrol/sinama/veri/ost/ (16.12.2026'da KAP'tan alınan beş bildirim ayrıntısı).
"""
import datetime as dt
import json
import sys
from pathlib import Path

from _ortak import KOK, KAYIT      # noqa: E402

sys.path.insert(0, str(KOK / "ost"))
sys.path.insert(0, str(KOK / "kontrol"))
import ost_cek as O  # noqa: E402
import saglik_kontrol as sk  # noqa: E402

V = KAYIT / "ost"
gecen = kalan = 0


def bak(ad, kosul, ek=""):
    global gecen, kalan
    if kosul:
        gecen += 1
    else:
        kalan += 1
        print("  ✗", ad, "|", str(ek)[:300])


def yukle(ad):
    return json.loads((V / ad).read_text(encoding="utf-8"))


# ───────────── 1) Bildirim çözme ─────────────
k, _ = O.coz(yukle("tahvil_tlref_1712683.json"))
bak("TLREF tahvil: temel alanlar", k and (k["isin"], k["vade"], k["baslangic"], k["tutar"], k["para"], k["tur"]) ==
    ("TRSYKBKA2726", "2027-12-22", "2026-12-17", 10025000000.0, "TRY", "Tahvil"), k)
bak("TLREF tahvil: faiz", k["faiz_turu"] == "Değişken" and k["referans"] == "TLREF" and k["ek_getiri"] == 0.5 and k["oran"] is None, k)
bak("TLREF tahvil: kupon", k["kupon_sayisi"] == 4 and k["kupon_sikligi"] == "3 Ayda Bir" and k["ilk_kupon"] == "2027-03-18", k)
bak("TLREF tahvil: ihraççı, derece, bildirim", k["ihracci"] == "YAPI VE KREDİ BANKASI A.Ş." and k["derece"].startswith("AA-(tur)") and "Fitch" in k["derece"]
    and k["bildirim"] == 1712683 and k["bildirim_tarihi"] == "2026-12-16", k)
bak("TLREF tahvil: denetimden geçer", O.denetle(k) == [])
s, _ = O.coz(yukle("sabit_1704060.json"))
bak("sabit tahvil: oran kupon planından", s and s["faiz_turu"] == "Sabit" and s["oran"] == 42.65 and s["tutar"] == 500000000.0 and s["vade"] == "2027-12-16", s)
i, _ = O.coz(yukle("iskontolu_1706004.json"))
bak("iskontolu bono", i and i["tur"] == "Finansman Bonosu" and i["faiz_turu"] == "İskontolu" and i["oran"] == 32.0 and i["kupon_sayisi"] == 0 and i["fiyat"] == 0.92611, i)
bak("iskontolu bono: fiyat ↔ oran tutarlı", i and abs((1 / i["fiyat"] - 1) * 365 / i["gun"] * 100 - i["oran"]) < 0.05)
kt, _ = O.coz(yukle("kira_tlrefk_1709092.json"))
bak("kira sertifikası (TLREFK)", kt and (kt["tur"], kt["referans"], kt["ek_getiri"], kt["tutar"], kt["vade"], kt["fon_kullanici"]) ==
    ("Kira Sertifikası", "TLREFK", 0.0, 2000000000.0, "2027-12-16", "VAKIF KATILIM BANKASI A.Ş.") and kt["ihracci"] == "VAKIF VARLIK KİRALAMA A.Ş." and kt["oran"] is None, kt)
ksb, _ = O.coz(yukle("kira_sabit_1708515.json"))
bak("kira sertifikası (sabit): oran etiketten, dönemsel oran değil", ksb and ksb["faiz_turu"] == "Sabit" and ksb["oran"] == 37.0 and ksb["kupon_sayisi"] == 1, ksb)
bak("tahvilde fon kullanıcısı boş", k["fon_kullanici"] == "" and k["alt_tur"] == "")
x, neden = O.coz(yukle("kupon_1712654.json"))
bak("kupon ödeme bildirimi alınmaz", x is None and "tamamlanma" in neden, neden)
x, neden = O.coz(yukle("yurtdisi_1712655.json"))
bak("yurt dışı ihraç alınmaz", x is None, neden)

# ───────────── 2) Sayı ve tarih ─────────────
for ham, b in (("10.025.000.000", 10025000000.0), ("0,5", 0.5), ("1,000,000,000", 1e9), ("42,65", 42.65), ("1", 1.0), ("0.92611", 0.92611),
               ("35.577.920", 35577920.0), ("1.250.000,50", 1250000.5), ("", None), ("Evet", None), ("%5,25", 5.25), ("500.000", 500000.0)):
    bak(f"sayı: {ham!r}", O.sayi(ham) == b, O.sayi(ham))
bak("tarih", O.tarih("22.12.2027") == "2027-12-22" and O.tarih("1/3/2027") == "2027-03-01" and O.tarih("31.02.2027") is None and O.tarih("") is None)
bak("geçersiz kayıt yakalanır", O.denetle({**k, "tutar": None}) and O.denetle({**k, "vade": "2026-01-01"}) and O.denetle({**k, "ihracci": ""}))

# ───────────── 3) İtfa olan listeden düşer ─────────────
import os  # noqa: E402
os.environ["OST_SIMDI"] = "2027-03-05T20:00:00+03:00"
defter = {"kiymetler": {k["isin"]: k, s["isin"]: s, i["isin"]: i,
                        "TRFESKI00001": {**i, "isin": "TRFESKI00001", "vade": "2025-06-01"}}, "itfa": {}, "son_gun": "2027-03-04", "bas": "2025-01-01"}
P = O.paket_kur(defter, "2027-03-05")
isinler = [x["isin"] for x in P["kiymetler"]]
bak("vade günü gelen kıymet listeden çıkar", i["isin"] not in isinler and k["isin"] in isinler and s["isin"] in isinler, isinler)
bak("itfa olan ayrı bölümde saklanır", i["isin"] in defter["itfa"] and i["isin"] not in defter["kiymetler"])
bak("eski itfa da saklanır (silinmez)", "TRFESKI00001" in defter["itfa"] and "TRFESKI00001" not in defter["kiymetler"])
bak("pakette itfa olanlar ayrı listede, en son itfa üstte", [x["isin"] for x in P["itfa"]] == [i["isin"], "TRFESKI00001"], [x["isin"] for x in P["itfa"]])
P1 = O.paket_kur(json.loads(json.dumps({**defter, "kiymetler": {**defter["kiymetler"], i["isin"]: i}})), "2027-03-04")
bak("vadeden bir gün önce hâlâ listede", i["isin"] in [x["isin"] for x in P1["kiymetler"]])
bak("özet cümlesi", "<b>2</b> özel sektör tahvili, bonosu ve kira sertifikası" in P["ozet_html"] and "<b>2</b> ihraççı" in P["ozet_html"] and "10,5 milyar TL" in P["ozet_html"], P["ozet_html"])
bak("özette yalnız <b>", not __import__("re").search(r"<(?!/?b>)", P["ozet_html"]))
bak("sıra: en yeni bildirim üstte", P["kiymetler"][0]["isin"] == k["isin"])
hatali, _ = O.coz(json.loads(json.dumps(yukle("sabit_1704060.json")).replace("01.12.2026", "16.12.2027")))
bak("vade başlangıcı hatalı girilmişse gün sayısından düzeltilir", hatali and hatali["baslangic"] == "2026-12-01" and O.denetle(hatali) == [], hatali and hatali["baslangic"])
bak("ön süzgeç: kupon/itfa/onay özetleri", all(O.ATLA.search(x) for x in ("TRS.. ISIN Kodlu tahvilin 2.kupon ödemesi", "Bono İhracının İtfası Hk.", "Yurtdışı Piyasalara Tahvil İhracı SPK Onayı"))
    and not any(O.ATLA.search(x) for x in ("Nitelikli yatırımcılara borçlanma aracı ihracı", "TRFLDFK62716 ISIN Kodlu Bono İhracı", "Tahvil İhracının Tamamlanması")))

bak("baz puan yazılmış ek getiri yüzdeye çevrilir (325 → 3,25), ham kayıt değişmez", (lambda ham: (O.yayin_kaydi(ham)["ek_getiri"], O.yayin_kaydi(ham).get("ek_bp"), ham) == (3.25, True, {"ek_getiri": 325.0}))({"ek_getiri": 325.0})
    and O.yayin_kaydi({"ek_getiri": 2.5})["ek_getiri"] == 2.5 and "ek_bp" not in O.yayin_kaydi({"ek_getiri": 2.5}) and O.yayin_kaydi({"ek_getiri": None})["ek_getiri"] is None)

# ───────────── 3b) Ödenmeyen kupon / anapara (17.12.2026) ─────────────
h = O.sorun_coz(yukle("odenmedi_kira_1712643.json"))
bak("ödenmedi (kira): sorun bildirimi, firma = fon kullanıcısı", h and h["sorun"] and h["isin"] == "TRDNVKAA2633" and h["firma"] == "HST TARIM A.Ş." and h["tur"] == "Kira Sertifikası", h)
bak("ödenmedi (kira): tablo — kupon ve anapara ödenmemiş, tutarlar", [(r["ne"], r["tarih"], r["tutar"], r["odendi"]) for r in h["tablo"]] ==
    [("1. kupon", "2026-12-16", 45501400.0, False), ("Anapara", "2026-12-16", 200000000.0, False)], h["tablo"])
dS = {"kiymetler": {}, "itfa": {}}
bak("ödenmedi: deftere işlenir", O.sorun_isle(dS, h) and dS["sorun"]["TRDNVKAA2633"]["durum"] == "Ödenmedi" and len(dS["sorun"]["TRDNVKAA2633"]["acik"]) == 2)
bak("ödenmedi: aynı bildirim iki kez sayılmaz", O.sorun_isle(dS, h) and len(dS["sorun"]["TRDNVKAA2633"]["olaylar"]) == 1)
odendi = json.loads(json.dumps(h)); odendi.update(bildirim=h["bildirim"] + 50, tarih="2026-12-20", sorun=False, konu="İtfa", neden="")
for r in odendi["tablo"]:
    r["odendi"] = True
bak("sonraki bildirimde ödendiyse durum 'Sonradan ödendi'", O.sorun_isle(dS, odendi) and dS["sorun"]["TRDNVKAA2633"]["durum"] == "Sonradan ödendi" and dS["sorun"]["TRDNVKAA2633"]["acik"] == [])
eski = json.loads(json.dumps(h)); eski.update(bildirim=h["bildirim"] - 50, tarih="2026-12-01", sorun=False, konu="Kupon Oranı Belirlenmesi", neden="")
bak("daha eski bildirim durumu geri almaz", O.sorun_isle(dS, eski) and dS["sorun"]["TRDNVKAA2633"]["durum"] == "Sonradan ödendi")
bak("izlenmeyen ISIN'in olağan bildirimi kayıt açmaz", not O.sorun_isle({"kiymetler": {}, "itfa": {}}, odendi))
t0 = O.sorun_coz(yukle("odenmedi_tutarsiz_1698053.json"))
dT = {"kiymetler": {}, "itfa": {}}
O.sorun_isle(dT, t0)
kal = {r["ne"]: r for r in dT["sorun"][t0["isin"]]["acik"]}
bak("tutar 0 yazılmışsa anapara nominalden, kupon oran × nominalden (tahmini işaretli)", kal["Anapara"]["tutar"] == 982000000.0 and kal["Anapara"].get("tahmini")
    and abs(kal["1. kupon"]["tutar"] - 982000000.0 * 20.4966 / 100) < 1 and kal["1. kupon"].get("tahmini"), kal)
y = O.sorun_coz(yukle("yapilandirma_1707607.json"))
dY = {"kiymetler": {}, "itfa": {}}
O.sorun_isle(dY, O.sorun_coz(yukle("odenmedi_1706689.json")))
bak("ödenmedi (bono): anapara açık", dY["sorun"]["TRFSUMFA2614"]["durum"] == "Ödenmedi" and any(r["ne"] == "Anapara" for r in dY["sorun"]["TRFSUMFA2614"]["acik"]), dY["sorun"]["TRFSUMFA2614"]["acik"])
O.sorun_isle(dY, y)
bak("yeniden yapılandırma: durum değişir, iki olay", dY["sorun"]["TRFSUMFA2614"]["durum"] == "Yeniden yapılandırıldı" and len(dY["sorun"]["TRFSUMFA2614"]["olaylar"]) == 2)
bak("olağan ihraç bildirimi sorun sayılmaz", O.sorun_coz(yukle("tahvil_tlref_1712683.json"))["sorun"] is False)
pS = O.sorun_paketi({**dS, "sorun": {**dS["sorun"], **dT["sorun"], **dY["sorun"]}})
bak("paket: en yeni olay başta, açık tutar toplamı", [x["isin"] for x in pS][0] == "TRDNVKAA2633" and next(x for x in pS if x["isin"] == t0["isin"])["acik_tutar"] > 982000000, [x["isin"] for x in pS])
bak("geçmiş taraması ödeme sorunu özetini atlamaz", O.ATLA.search("Kupon ödemesinin yapılamaması hk.") and O.SORUN_OZET.search("Kupon ödemesinin yapılamaması hk.")
    and not O.SORUN_OZET.search("3. Kupon Ödemesi Hk.") and not O.SORUN_OZET.search("Yapılandırılmış Borçlanma Aracı İhracı"))

# ───────────── 4) Sabah denetimi ─────────────
n = dt.datetime(2026, 12, 18, 9, 43, tzinfo=sk.TR)
iyi_d, iyi_p = {"son_gun": "2026-12-17", "alinmayan": []}, {"kiymetler": [{"isin": "A", "vade": "2026-12-18"}, {"isin": "B", "vade": "2027-01-01"}]}
bak("sağlıklı durumda bulgu yok", sk.ost_bulgulari(iyi_d, iyi_p, n) == [], sk.ost_bulgulari(iyi_d, iyi_p, n))
bak("güncellenmeyen liste bildirilir", any("güncellenmemiş" in b[1] for b in sk.ost_bulgulari({"son_gun": "2026-12-15"}, iyi_p, n)))
bak("vadesi geçmiş kıymet bildirilir", any("vadesi geçmiş" in b[1] for b in sk.ost_bulgulari(iyi_d, {"kiymetler": [{"isin": "A", "vade": "2026-12-16"}]}, n)))
bak("okunamayan bildirim bilgi olarak söylenir", any(b[0] == "bilgi" for b in sk.ost_bulgulari({**iyi_d, "alinmayan": [{"bildirim": 1, "ihracci": "X", "neden": "ISIN okunamadı", "tarih": "17.12.2026"}]}, iyi_p, n)))
bak("geçmiş taramasında alınmayanlar her sabah yinelenmez", sk.ost_bulgulari({**iyi_d, "alinmayan": [{"bildirim": 1, "ihracci": "X", "neden": "…", "tarih": "03.02.2024"}]}, iyi_p, n) == [])

# ───────────── 5) Sabah bülteni: dünkü ihraçlar ─────────────
import tempfile  # noqa: E402
sys.path.insert(0, str(KOK / "haberler"))
import haber_topla as HT  # noqa: E402
import bulten_gonder as BG  # noqa: E402
pk = {"kiymetler": [{**k, "eklendi": "2026-12-16"}, {**kt, "eklendi": "2026-12-16"}, {**s, "eklendi": "2026-12-15"}, {**i}], "itfa": []}
with tempfile.TemporaryDirectory() as td:
    f = Path(td) / "ost.json"; f.write_text(json.dumps(pk), encoding="utf-8")
    IH = HT.ihrac_bolumu("2026-12-17", f)
    bos = HT.ihrac_bolumu("2026-12-25", f)
    yok = HT.ihrac_bolumu("2026-12-17", Path(td) / "olmayan.json")
bak("bülten: yalnız dün deftere girenler, büyükten küçüğe", IH and IH["adet"] == 2 and [r["tutar"] for r in IH["satirlar"]] == [10025000000.0, 2000000000.0] and IH["tarih"] == "2026-12-16", IH)
bak("bülten: kira sertifikasında firma fon kullanıcısı, faiz yazısı", IH["satirlar"][1]["firma"] == "VAKIF KATILIM BANKASI A.Ş." and IH["satirlar"][1]["faiz"] == "TLREFK + %0,00" and IH["satirlar"][0]["faiz"] == "TLREF + %0,50", IH["satirlar"])
bak("bülten: ihraç yoksa / paket yoksa bölüm çıkmaz", bos is None and yok is None)
h = BG.ihrac_html(IH); m = []; BG.ihrac_metin(m, IH)
bak("bülten HTML: başlık, tutar, bağlantı", "Dünkü Özel Sektör İhraçları" in h and "10.025 mn TL" in h and "ozel-sektor-tahvilleri.html" in h and "2 ihraç" in h and "12,0 milyar TL" in h, h[:300])
bak("bülten metin", any("TLREF + %0,50" in x for x in m) and m[0] == "DÜNKÜ ÖZEL SEKTÖR İHRAÇLARI")
with tempfile.TemporaryDirectory() as td2:
    f2 = Path(td2) / "ost.json"
    f2.write_text(json.dumps({"sorun": [
        {"isin": "TRDNVKAA2633", "ihracci": "NUROL VARLIK KİRALAMA A.Ş.", "firma": "HST TARIM A.Ş.", "tur": "Kira Sertifikası", "nominal": 2e8, "para": "TRY",
         "olaylar": [{"bildirim": 1712643, "tarih": "2026-12-16", "konu": "Anapara'nın Ödenememesi", "neden": "…",
                      "kalemler": [{"ne": "1. kupon", "tarih": "2026-12-16", "tutar": 45501400.0}, {"ne": "Anapara", "tarih": "2026-12-16", "tutar": 2e8}]}]},
        {"isin": "TRFSUMFA2614", "ihracci": "SÜMER FAKTORİNG A.Ş.", "firma": "", "tur": "Finansman Bonosu", "nominal": 9e7, "para": "TRY",
         "olaylar": [{"bildirim": 5, "tarih": "2026-12-15", "eklendi": "2026-12-16", "konu": "Yeniden Yapılandırma", "neden": "", "kalemler": []},
                     {"bildirim": 4, "tarih": "2026-12-10", "konu": "Kupon Oranı Belirlenmesi", "neden": "", "kalemler": []}]},
        {"isin": "TRXESKI000001", "ihracci": "ESKİ A.Ş.", "firma": "", "tur": "Tahvil", "olaylar": [{"bildirim": 2, "tarih": "2026-11-01", "konu": "Kupon'un Ödenememesi", "kalemler": []}]}]}), encoding="utf-8")
    OD = HT.odenmeyen_bolumu("2026-12-17", f2)
    od_bos = HT.odenmeyen_bolumu("2026-12-25", f2)
bak("bülten: dünkü ödenmeme bildirimleri (eklendi gününe göre), tutara göre sıralı", OD and OD["adet"] == 2 and [r["firma"] for r in OD["satirlar"]] == ["HST TARIM A.Ş.", "SÜMER FAKTORİNG A.Ş."]
    and OD["satirlar"][0]["tutar"] == 245501400.0 and OD["satirlar"][0]["ne"] == "1. kupon, Anapara" and OD["satirlar"][1]["ne"] == "Yeniden yapılandırma" and OD["toplam_tl"] == 245501400.0, OD)
bak("bülten: ödenmeme yoksa bölüm yok", od_bos is None and HT.odenmeyen_bolumu("2026-12-17", Path("olmayan.json")) is None)
oh = BG.odenmeyen_html(OD); om = []; BG.odenmeyen_metin(om, OD)
bak("bülten: ödenmeyenler bölümü (html + metin)", "Ödemesi Yapılmayan" in oh and "HST TARIM" in oh and "246 mn" in oh and "#sorun" in oh and any("HST TARIM" in x for x in om)
    and BG.odenmeyen_gecerli(OD) and not BG.odenmeyen_gecerli(None) and not BG.odenmeyen_gecerli({"satirlar": []}), oh[:300])
bak("bülten: bozuk bölüm basılmaz", not BG.ihrac_gecerli(None) and not BG.ihrac_gecerli({"satirlar": []}) and BG.ihrac_gecerli(IH))

print(f"\nSONUÇ: {'hepsi geçti' if not kalan else str(kalan) + ' DENETİM KALDI'} ({gecen + kalan} denetim)")
sys.exit(1 if kalan else 0)
