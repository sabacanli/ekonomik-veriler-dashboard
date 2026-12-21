"""takvim/sabit_takvim.json ↔ resmî kaynaklar makine karşılaştırması.
Kaynak: kontrol/sinama/veri/takvim_kaynak_2027.json — kurumların kendi sayfalarından 05.12.2026'da okunan tarihler
(BEA, OMB, ECB, Fed, TCMB; yalnız olgular). Takvim uzatılırken (ör. 2028) önce o dosyaya yeni tarihler eklenir.
"""
import datetime as dt
import json
import pathlib
import re
import sys
import tempfile

from _ortak import KOK, KAYIT      # noqa: E402

K = json.loads((KAYIT / "takvim_kaynak_2027.json").read_text(encoding="utf-8"))      # resmî kaynaklardan okunan tarihler
sys.path.insert(0, str(KOK / "takvim"))
import takvim_uret as tu  # noqa: E402

gecen = kalan = 0


def bak(ad, kosul, ek=""):
    global gecen, kalan
    if kosul:
        gecen += 1
    else:
        kalan += 1
        print("  ✗", ad, "|", str(ek)[:300])


EN_AY = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
TR_AY = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
GUN = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

dosya = json.loads((KOK / "takvim" / "sabit_takvim.json").read_text(encoding="utf-8"))
OL = dosya["olaylar"]


def sec(kurum, desen=None, bas="0000", son="9999"):
    return [o for o in OL if o["kurum"] == kurum and bas <= o["tarih"] <= son and (desen is None or re.search(desen, o["baslik"]))]


# ───────────── 0) Yapı ─────────────
anahtarlar = [(o["tarih"], o["kurum"], o["baslik"]) for o in OL]
bak("yinelenen kayıt yok", len(anahtarlar) == len(set(anahtarlar)))
for o in OL:
    try:
        dt.date.fromisoformat(o["tarih"])
        tamam = o["kategori"] in tu.SABIT_KATEGORI and o["onem"] in (1, 2, 3) and bool(o["kurum"]) and bool(o["baslik"])
        if o.get("saat"):
            tamam = tamam and bool(re.fullmatch(r"\d{2}:\d{2}", o["saat"])) and o.get("dilim") in ("Europe/Istanbul", "America/New_York", "Europe/Berlin")
    except Exception:
        tamam = False
    if not tamam:
        bak("kayıt yapısı", False, o)
bak("kayıt yapıları tam", True)
saatsiz = [o for o in OL if not o.get("saat")]
bak("saatsiz tek kayıt: Fed strateji toplantısı", len(saatsiz) == 1 and saatsiz[0]["tarih"] == "2027-10-27" and "strateji" in saatsiz[0]["baslik"], saatsiz)

# ───────────── 1) BEA 2027 (bea.gov '2027 Schedule') ─────────────
bea_gsyh = {dt.date.fromisoformat(g): tuple(v) for g, v in K["bea"]["gsyh"].items()}      # gün → (tahmin türü, çeyrek, saat)
bea_pce = {dt.date.fromisoformat(g): tuple(v) for g, v in K["bea"]["pce"].items()}        # gün → (ay, saat)
bak("BEA: 12 GSYH + 12 PCE yayını okundu", len(bea_gsyh) == 12 and len(bea_pce) == 12, (len(bea_gsyh), len(bea_pce)))
bak("BEA: GSYH ve PCE aynı günlerde", set(bea_gsyh) == set(bea_pce))
bak("BEA: hepsi 8:30 AM", all(v[2] == "8:30 AM" for v in bea_gsyh.values()) and all(v[1] == "8:30 AM" for v in bea_pce.values()))
TAHMIN = {"Advance": "öncü", "Second": "2. tahmin", "Third": "3. tahmin"}
beklenen_bea = {}
for gun in sorted(bea_gsyh):
    tur, ceyrek, _ = bea_gsyh[gun]
    ay = TR_AY[EN_AY.index(bea_pce[gun][0])]
    beklenen_bea[gun.isoformat()] = f"ABD GSYH {ceyrek}. çeyrek {TAHMIN[tur]} + PCE ({ay})"
bizde = {o["tarih"]: o for o in sec("ABD", r"GSYH|PCE", "2027-01-01", "2027-12-31")}
bak("BEA ↔ dosya: 2027 GSYH+PCE günleri birebir", set(bizde) == set(beklenen_bea), sorted(set(bizde) ^ set(beklenen_bea)))
for t, b in beklenen_bea.items():
    o = bizde.get(t)
    bak(f"BEA {t} başlık", o is not None and o["baslik"] == b, (o or {}).get("baslik", "yok") + " ≠ " + b)
    bak(f"BEA {t} saat/dilim/önem", o is not None and o.get("saat") == "08:30" and o.get("dilim") == "America/New_York" and o["onem"] == 2 and o["kategori"] == "kuresel", o)

# ───────────── 2) OMB 2027 (whitehouse.gov PFEI takvimi) ─────────────
ist, tufe, pio = K["omb"]["istihdam"], K["omb"]["tufe"], K["omb"]["pce"]      # ayın kaçı (Ocak → Aralık)
gsyh_ham = [tuple(x) for x in K["omb"]["gsyh"]]                                # (gün, çeyrek, yıl)
bak("OMB: istihdam / TÜFE / PCE / GSYH için 12'şer tarih", (len(ist), len(tufe), len(pio), len(gsyh_ham)) == (12, 12, 12, 12), (ist, tufe, pio, gsyh_ham))
bak("OMB ↔ BEA: PCE günleri aynı", [d.day for d in sorted(bea_pce)] == pio, (pio, [d.day for d in sorted(bea_pce)]))
bak("OMB ↔ BEA: GSYH günleri ve çeyrekleri aynı",
    [(d.day, bea_gsyh[d][1]) for d in sorted(bea_gsyh)] == [(int(g), int(c)) for g, c, _ in gsyh_ham])
for ad, gunler, desen, etiket in (("istihdam", ist, r"tarım dışı istihdam", "ABD tarım dışı istihdam"), ("TÜFE", tufe, r"^ABD TÜFE", "ABD TÜFE")):
    bizde = {o["tarih"]: o for o in sec("ABD", desen, "2027-01-01", "2027-12-31")}
    beklenen = {dt.date(2027, a + 1, g).isoformat(): f"{etiket} ({TR_AY[(a - 1) % 12]})" for a, g in enumerate(gunler)}
    bak(f"OMB ↔ dosya: 2027 {ad} günleri birebir", set(bizde) == set(beklenen), sorted(set(bizde) ^ set(beklenen)))
    for t, b in beklenen.items():
        o = bizde.get(t)
        bak(f"OMB {ad} {t} başlık", o is not None and o["baslik"] == b, (o or {}).get("baslik", "yok") + " ≠ " + b)
        bak(f"OMB {ad} {t} saat/dilim/önem", o is not None and o.get("saat") == "08:30" and o.get("dilim") == "America/New_York" and o["onem"] == 3, o)
    if ad == "istihdam":
        bak("istihdam raporlarının hepsi Cuma", all(dt.date.fromisoformat(t).weekday() == 4 for t in beklenen), [GUN[dt.date.fromisoformat(t).weekday()] for t in beklenen])
abd27 = sec("ABD", None, "2027-01-01", "2027-12-31")
bak("2027 ABD kaydı 36 (12 istihdam + 12 TÜFE + 12 GSYH/PCE)", len(abd27) == 36, len(abd27))
bak("ABD kayıtları hafta içi", all(dt.date.fromisoformat(o["tarih"]).weekday() < 5 for o in sec("ABD")))

# ───────────── 3) ECB (ecb.europa.eu) ─────────────
ecb_gun = sorted(set(K["ecb"]["karar_gunleri"]))      # para politikası toplantılarının 2. günü
ecb_aralik = [g for g in ecb_gun if "2026-12-01" <= g <= "2028-02-29"]
bizde = [o["tarih"] for o in sec("ECB", None, "2026-12-01", "2028-02-29")]
bak("ECB: Aralık 2026 – Şubat 2028 karar günleri birebir (10 toplantı)", sorted(bizde) == ecb_aralik and len(bizde) == 10, (sorted(bizde), ecb_aralik))
bak("ECB: karar günleri Perşembe", all(dt.date.fromisoformat(t).weekday() == 3 for t in bizde))
bak("ECB: saat 14:15 Frankfurt", all(o.get("saat") == "14:15" and o.get("dilim") == "Europe/Berlin" for o in sec("ECB")))

# ───────────── 4) Fed (federalreserve.gov takvim sayfası + 12.11.2026 duyurusu) ─────────────
fed_gun = K["fed"]["toplantilar"]      # toplantının 2. günü → ilk/son gün, ay, projeksiyon (*), strateji toplantısı mı
bak("Fed sayfası: 2026 için 8, 2027 için 8 toplantı", sum(t.startswith("2026") for t in fed_gun) == 8 and sum(t.startswith("2027") for t in fed_gun) == 8 and not K["fed"]["okunamayan_satir"], sorted(fed_gun))
bak("Fed sayfası: 2028 notu 25–26 Ocak", "A two-day meeting is scheduled for January 25-26, 2028" in K["fed"]["sayfa_notlari"])
basin = K["fed"]["duyuru_gecen"]      # 12.11.2026 duyurusunda GEÇEN ifadeler (aranmış olanlar: duyuru_aranan)
bak("Fed duyurusu: Ekim toplantısında karar yok", "except the October 26-27 meeting" in basin and "broad monetary policy strategy issues" in basin)
for parca in ("January 26-27", "March 16-17", "April 27-28", "June 8-9", "July 27-28", "September 14-15", "October 26-27", "November 16-17", "January 25-26, 2028"):
    bak(f"Fed duyurusu: {parca}", parca in basin)
bak("Fed duyurusunda Aralık 2027 toplantısı yok", "December 7-8" in K["fed"]["duyuru_aranan"] and "December 7-8" not in basin and not any(t.startswith("2027-12") for t in fed_gun))
beklenen_fed = {t: v for t, v in fed_gun.items() if t >= "2026-10-01"}
beklenen_fed["2028-01-26"] = {"ilk": 25, "son": 26, "ay": 0, "sep": False, "strateji": False}
bizde = {o["tarih"]: o for o in sec("Fed")}
bak("Fed ↔ dosya: Ekim 2026 – Ocak 2028 günleri birebir", set(bizde) == set(beklenen_fed), sorted(set(bizde) ^ set(beklenen_fed)))
for t, v in sorted(beklenen_fed.items()):
    o = bizde.get(t)
    if o is None:
        continue
    aralik = f"({v['ilk']}–{v['son']} {TR_AY[v['ay']]})"
    if v["strateji"]:
        b = f"FOMC strateji toplantısı {aralik} — faiz kararı açıklanmayacak"
        bak(f"Fed {t}: strateji toplantısı, saatsiz, önem 2", o["baslik"] == b and not o.get("saat") and o["onem"] == 2, o)
    else:
        b = f"FOMC faiz kararı{' ve projeksiyonlar' if v['sep'] else ''} {aralik}"
        bak(f"Fed {t} başlık", o["baslik"] == b, o["baslik"] + " ≠ " + b)
        bak(f"Fed {t} 14:00 New York, önem 3", o.get("saat") == "14:00" and o.get("dilim") == "America/New_York" and o["onem"] == 3, o)
    bak(f"Fed {t} Çarşamba", dt.date.fromisoformat(t).weekday() == 2, GUN[dt.date.fromisoformat(t).weekday()])

# ───────────── 5) TCMB (tcmb.gov.tr Takvim) ─────────────
SUTUN = [("PPK faiz kararı", r"^PPK faiz kararı$", "14:00", 3), ("PPK toplantı özeti", r"^PPK toplantı özeti$", "14:00", 2),
         ("Enflasyon Raporu", r"^Enflasyon Raporu \d{4}-(I|II|III|IV)$", "10:30", 3), ("Finansal İstikrar Raporu", r"^Finansal İstikrar Raporu$", "10:30", 2)]
tcmb_bek, satir_say = K["tcmb"]["sutunlar"], K["tcmb"]["satir_sayisi"]
bak("TCMB tablosu: 12 satır (Ocak 2026 – Haziran 2027)", satir_say == 12 and not K["tcmb"]["okunamayan_hucre"], satir_say)
for ad, desen, saat, onem in SUTUN:
    # 2026: takvim sayfası · 2027: Para Politikası metni Ek 2 (19.12.2026; sayfadaki 2027 ilk yarısının yerine geçer)
    bek = sorted([t for t in tcmb_bek[ad] if "2026-10-22" <= t < "2027-01-01"] + K["tcmb_pp2027"][ad])
    biz = sec("TCMB", desen)
    bak(f"TCMB ↔ dosya: {ad} günleri birebir", sorted(o["tarih"] for o in biz) == bek, (sorted(o["tarih"] for o in biz), bek))
    bak(f"TCMB {ad}: saat {saat}, önem {onem}", all(o.get("saat") == saat and o.get("dilim") == "Europe/Istanbul" and o["onem"] == onem for o in biz))
bak("TCMB: sınıflanmamış kayıt yok", len(sec("TCMB")) == sum(len(sec("TCMB", d)) for _, d, _, _ in SUTUN))
bak("TCMB PPK kararları Perşembe", all(dt.date.fromisoformat(o["tarih"]).weekday() == 3 for o in sec("TCMB", r"^PPK faiz kararı$")))

# ───────────── 6) Üretici: saat çevirisi, saatsiz kayıt, bozuk kayıt ─────────────
uret = tu.sabit_olaylar()
bak("sabit_olaylar: kayıt sayısı dosyayla aynı", len(uret) == len(OL), (len(uret), len(OL)))
ara = {(o["tarih"], o["baslik"]): o for o in uret}


def tr_saat(tarih, baslik):
    return (ara.get((tarih, baslik)) or {}).get("saat", "yok")


bak("ABD istihdam kışın 16:30 TR", tr_saat("2027-01-08", "ABD tarım dışı istihdam (Aralık)") == "16:30", tr_saat("2027-01-08", "ABD tarım dışı istihdam (Aralık)"))
bak("ABD istihdam yazın 15:30 TR", tr_saat("2027-07-02", "ABD tarım dışı istihdam (Haziran)") == "15:30")
bak("ABD TÜFE 10 Mart (yaz saati öncesi) 16:30 TR", tr_saat("2027-03-10", "ABD TÜFE (Şubat)") == "16:30")
bak("FOMC 27 Ocak 22:00 TR", tr_saat("2027-01-27", "FOMC faiz kararı (26–27 Ocak)") == "22:00")
bak("FOMC 17 Mart (ABD yaz saati) 21:00 TR", tr_saat("2027-03-17", "FOMC faiz kararı ve projeksiyonlar (16–17 Mart)") == "21:00")
bak("FOMC 17 Kasım 22:00 TR", tr_saat("2027-11-17", "FOMC faiz kararı ve projeksiyonlar (16–17 Kasım)") == "22:00")
bak("ECB kışın 16:15, yazın 15:15 TR", tr_saat("2027-02-04", "ECB faiz kararı") == "16:15" and tr_saat("2027-06-10", "ECB faiz kararı ve projeksiyonlar") == "15:15")
bak("TCMB 14:00 değişmez", tr_saat("2027-01-21", "PPK faiz kararı") == "14:00")
st = ara.get(("2027-10-27", "FOMC strateji toplantısı (26–27 Ekim) — faiz kararı açıklanmayacak"))
bak("saatsiz kayıt: gün aynı, saat yok", st is not None and st["saat"] is None and st["tarih"] == "2027-10-27", st)
bak("üretilen kayıt alanları", all(set(o) == {"tarih", "saat", "kurum", "baslik", "donem", "kategori", "onem", "link"} for o in uret))

asil = tu.HERE
try:
    with tempfile.TemporaryDirectory() as td:
        tu.HERE = pathlib.Path(td)
        for ad, bozuk in (("tarih bozuk", {"tarih": "2027-13-40", "saat": "08:30", "dilim": "America/New_York", "kurum": "ABD", "baslik": "x", "kategori": "kuresel", "onem": 3}),
                          ("dilim bozuk", {"tarih": "2027-01-08", "saat": "08:30", "dilim": "Mars/Olympus", "kurum": "ABD", "baslik": "x", "kategori": "kuresel", "onem": 3}),
                          ("saat var dilim yok", {"tarih": "2027-01-08", "saat": "08:30", "kurum": "ABD", "baslik": "x", "kategori": "kuresel", "onem": 3}),
                          ("kategori tanımsız", {"tarih": "2027-01-08", "kurum": "ABD", "baslik": "x", "kategori": "baska", "onem": 3}),
                          ("önem tanımsız", {"tarih": "2027-01-08", "kurum": "ABD", "baslik": "x", "kategori": "kuresel", "onem": 5}),
                          ("başlık boş", {"tarih": "2027-01-08", "kurum": "ABD", "baslik": " ", "kategori": "kuresel", "onem": 3}),
                          ("alan eksik", {"tarih": "2027-01-08", "kurum": "ABD", "kategori": "kuresel", "onem": 3})):
            (tu.HERE / "sabit_takvim.json").write_text(json.dumps({"olaylar": [OL[0], bozuk]}, ensure_ascii=False), encoding="utf-8")
            try:
                tu.sabit_olaylar()
                bak(f"bozuk kayıt durdurur: {ad}", False, "hata vermedi")
            except ValueError as e:
                bak(f"bozuk kayıt durdurur: {ad}", "2. kayıt bozuk" in str(e), str(e))
        (tu.HERE / "sabit_takvim.json").write_text(json.dumps({"olaylar": [OL[0], OL[0], OL[1]]}, ensure_ascii=False), encoding="utf-8")
        r = tu.sabit_olaylar()
        bak("yinelenen kayıt bir kez alınır", len(r) == 2, len(r))
finally:
    tu.HERE = asil

print(f"\nSONUÇ: {'hepsi geçti' if not kalan else str(kalan) + ' DENETİM KALDI'} ({gecen + kalan} denetim) · dosyada {len(OL)} kayıt")
sys.exit(1 if kalan else 0)
