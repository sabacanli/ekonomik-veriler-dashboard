#!/usr/bin/env python3
"""ic_borc_fetch.py sınaması (İç Borç Stoku — HMB DİBS listesi). Ağ ve kayıtlı kurum dosyası kullanılmaz: sahte çalışma
kitapları bellekte kurulur; hesap (toplam, pay, vade, kâğıt sayısı) ve 'ya hep ya hiç' denetimleri sınanır. Sonda depodaki
gerçek veri dosyasının kendi içinde tutarlı olduğuna bakılır."""
import datetime as dt, importlib.util, io, json, sys
from _ortak import KOK      # noqa: E402
import openpyxl             # noqa: E402

spec = importlib.util.spec_from_file_location("ic_borc_fetch", KOK / "ic borc" / "ic_borc_fetch.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


D = lambda y, a, g: dt.datetime(y, a, g)
# (bölüm başlığı, [(ISIN, [(valör, itfa, tutar TL)…])…]) — 120 kâğıt olsun diye sabit kuponlu bölüm çoğaltılır
def sayfa_2026(ek_bolum=None, degistir=None):
    b = [("TL CİNSİ KUPONSUZ SENETLER", [("TRT060127T10", [(D(2026, 1, 7), D(2027, 1, 6), 60e9), (D(2026, 2, 11), D(2027, 1, 6), 40e9)])]),
         ("TL CİNSİ SABİT FAİZLİ KUPONLU SENETLER", [(f"TRT{g:02d}{a:02d}30T1{a % 10}", [(D(2025, 1, 1), D(2030, a, g), 2e9)]) for a in range(1, 13) for g in range(1, 11)]),
         ("TLREF’E ENDEKSLİ SENETLER", [("TRT271128T19", [(D(2025, 1, 1), D(2028, 11, 27), 300e9)])]),
         ("ALTIN TAHVİLİ", [("TRT271127T10", [(D(2025, 1, 1), D(2027, 11, 27), 160e9)])])]
    if ek_bolum:
        b.append(ek_bolum)
    return {"tarih": "(27 Kasım 2026 itibarıyla)", "bolumler": b, "degistir": degistir}


def sayfa_2025():
    return {"tarih": "(26 Aralık 2025 itibarıyla)", "bolumler": [
        ("TL CİNSİ SABİT FAİZLİ KUPONLU SENETLER", [("TRT010130T11", [(D(2024, 1, 1), D(2030, 1, 1), 500e9)])]),
        ("AVRO CİNSİ KİRA SERTİFİKASI", [("TRD010126T11", [(D(2024, 1, 1), D(2026, 1, 1), 100e9)])])], "degistir": None}


def kitap(sayfalar):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for ad, s in sayfalar.items():
        ws = wb.create_sheet(ad)
        ws.append([None, "MERKEZİ YÖNETİM İÇ BORÇ STOKU DİBS LİSTESİ"])
        ws.append([None, s["tarih"]])
        ws.append([None, None, None, None, None, "(TL)"])
        ws.append([None, "ISIN KODU", "VALÖR TARİHİ", "İTFA TARİHİ", "İHRAÇ TİPİ", "YAZILI DEĞER"])
        for baslik, kagitlar in s["bolumler"]:
            ws.append([None, baslik])
            for isin, dilimler in kagitlar:
                ws.append([None, isin, None, None, None, sum(d[2] for d in dilimler)])
                for v, i, t in dilimler:
                    ws.append([None, None, v, i, "İhale", t])
        ws.append([None, "Soru ve görüşleriniz için:"])
        if s.get("degistir"):
            s["degistir"](ws)
    f = io.BytesIO()
    wb.save(f)
    return f.getvalue()


BUGUN = dt.date(2026, 12, 7)
print("■ A  olağan dosya: hesap")
T, K, U = mod.ayristir(kitap({"2026": sayfa_2026(), "2025": sayfa_2025()}), BUGUN)
son = T[-1]
tur = {x["id"]: x for x in son["turler"]}
sina([t["tarih"] for t in T] == ["2025-12-26", "2026-11-27"], "iki tablo, eskiden yeniye", str([t["tarih"] for t in T]))
sina(abs(son["toplam"] - 800.0) < 1e-6 and son["kagit"] == 123 and len(K) == 123, "toplam 800 milyar TL, 123 kâğıt", f"{son['toplam']} / {son['kagit']}")
sina(abs(tur["bono"]["stok"] - 100) < 1e-6 and abs(tur["bono"]["pay"] - 12.5) < 1e-6, "dilimler toplanır: bono 100 milyar, pay %12,5", str(tur.get("bono")))
sina(abs(tur["tlref"]["pay"] - 37.5) < 1e-6 and abs(tur["tlref"]["vade"] - 731 / 365) < 1e-3, "TLREF payı %37,5, kalan vade 2 yıl (731 gün)", str(tur.get("tlref")))
sina(abs(tur["altin"]["vade"] - 1.0) < 1e-6 and tur["altin"]["grup"] == "doviz" and tur["sabit"]["grup"] == "sabit" and tur["tlref"]["grup"] == "degisken", "gruplar doğru; altın vadesi 1 yıl")
sina(abs(sum(x["pay"] for x in son["turler"]) - 100) < 0.01, "paylar 100 eder")
beklenen = (100e9 * 40 + 300e9 * 731 + 160e9 * 365 + sum(2e9 * (dt.date(2030, a, g) - dt.date(2026, 11, 27)).days for a in range(1, 13) for g in range(1, 11))) / 800e9 / 365
sina(abs(son["vade"] - beklenen) < 1e-3, "toplam kalan vade yazılı değer ağırlıklı", f"{son['vade']} ≠ {beklenen:.3f}")
sina(abs(son["yil12"] - 100 * 260 / 800) < 0.01, "12 ayda itfa payı: bono + altın = %32,5", str(son["yil12"]))
sina(T[0]["turler"][1]["id"] == "eur_kira" and not U, "eski yılda bugün olmayan tür tanınır, uyarı yok", str(U))
sina(K[0] == {"isin": "TRT060127T10", "tur": "bono", "itfa": "2027-01-06", "stok": 100.0}, "kâğıt listesi satırı", str(K[0]))


def red(ad, sayfalar, parca, bugun=BUGUN):
    print(f"\n■ {ad}")
    try:
        mod.ayristir(kitap(sayfalar), bugun)
        sina(False, "reddedildi", "kabul edildi")
    except ValueError as e:
        sina(parca in str(e), f"reddedildi: {parca}", str(e)[:200])


red("B  son tabloda tanınmayan bölüm", {"2026": sayfa_2026(("YEPYENİ BİR SENET TÜRÜ", [("TRT010131T15", [(D(2026, 1, 1), D(2031, 1, 1), 5e9)])])), "2025": sayfa_2025()}, "tanınmayan bölüm")
red("C  aynı ISIN iki kez", {"2026": sayfa_2026(("ALTINA DAYALI KİRA SERTİFİKASI", [("TRT060127T10", [(D(2026, 1, 1), D(2027, 1, 6), 5e9)])])), "2025": sayfa_2025()}, "iki kez")


def tutar_boz(ws):
    for r in ws.iter_rows():
        if r[1].value == "TRT271128T19":
            r[5].value = "—"


red("D  ISIN satırında tutar sayı değil", {"2026": sayfa_2026(degistir=tutar_boz), "2025": sayfa_2025()}, "sayı değil")


def dilim_boz(ws):
    for r in ws.iter_rows():
        if r[1].value == "TRT271128T19":
            r[5].value = 250e9


red("E  dilim toplamı ISIN satırını tutmuyor", {"2026": sayfa_2026(degistir=dilim_boz), "2025": sayfa_2025()}, "dilim toplamı")
red("F  son tablo gelecekte", {"2026": sayfa_2026(), "2025": sayfa_2025()}, "gelecekte", dt.date(2026, 11, 20))
red("G  yıl sayfaları kesintili", {"2026": sayfa_2026(), "2024": dict(sayfa_2025(), tarih="(27 Aralık 2024 itibarıyla)")}, "kesintili")
red("H  tablo tarihi sayfa adıyla tutmuyor", {"2026": sayfa_2026(), "2025": dict(sayfa_2025(), tarih="(26 Aralık 2024 itibarıyla)")}, "sayfa adıyla tutmuyor")
az = sayfa_2026()
az["bolumler"][1] = (az["bolumler"][1][0], az["bolumler"][1][1][:50])
red("I  son tabloda 100'den az kâğıt", {"2026": az, "2025": sayfa_2025()}, "yalnız 53 kâğıt")
red("J  itfası geçmiş kâğıtlar stokta", {"2026": sayfa_2026(("ABD DOLARI CİNSİ DEVLET TAHVİLİ", [("TRT010126T17", [(D(2024, 1, 1), D(2026, 1, 1), 50e9)])])), "2025": sayfa_2025()}, "itfası tablo tarihinden eski")
red("K  tarih satırı yok", {"2026": dict(sayfa_2026(), tarih="(tarih yazılmamış)"), "2025": sayfa_2025()}, "tarih")

print("\n■ L  birleştirme: ara tarihler korunur, geriye gidilmez")
onceki = {"anlik": [dict(T[0]), {"tarih": "2026-10-30", "toplam": 780.0, "turler": []}]}
A, N = mod.birlestir(onceki, T)
sina([t["tarih"] for t in A] == ["2025-12-26", "2026-10-30", "2026-11-27"] and not N, "Ekim tablosu yerinde kaldı, Kasım eklendi", str([t["tarih"] for t in A]))
try:
    mod.birlestir({"anlik": [dict(T[0]), {"tarih": "2026-12-04", "toplam": 810.0, "turler": []}]}, T)
    sina(False, "geriye giden veri reddedildi")
except ValueError as e:
    sina("GERİYE GİDEN" in str(e), "geriye giden veri reddedildi", str(e))
try:
    mod.birlestir({"anlik": [dict(T[0]), {"tarih": "2026-10-30", "toplam": 400.0, "turler": []}]}, T)
    sina(False, "toplam stokta ±%25'ten büyük sıçrama reddedildi")
except ValueError as e:
    sina("sınırı aşıldı" in str(e), "toplam stokta ±%25'ten büyük sıçrama reddedildi", str(e))
A, N = mod.birlestir({"anlik": [dict(T[0], toplam=590.0), dict(T[1])]}, T)
sina(len(N) == 1 and "HMB düzeltmesi" in N[0] and A[0]["toplam"] == 600.0, "geçmiş yıl sonu değişirse bildirilir, yeni değer yazılır", str(N))
A, N = mod.birlestir(None, T)
sina(A == T and not N, "ilk koşu: önceki kayıt yokken tablolar olduğu gibi")

print("\n■ M  yardımcılar")
sina(mod.tarih_oku("(27 Kasım 2026 itibarıyla)") == dt.date(2026, 11, 27) and mod.tarih_oku("(5 Şubat 2027 itibarıyla)") == dt.date(2027, 2, 5), "tarih okuma")
sina(mod.isin_itfa("TRT060127T10") == dt.date(2027, 1, 6) and mod.isin_itfa("TRTXX0127T10") is None, "ISIN'den itfa")
sina(mod.norm_baslik("TLREF’E ENDEKSLİ SENETLER ") in mod.TUR and mod.norm_baslik("TÜFE'YE  ENDEKSLİ SENETLER") in mod.TUR, "başlık sadeleştirme (kıvrık kesme, boşluk)")
sina(len({v[0] for v in mod.TUR.values()}) == len(mod.TUR) and {v[2] for v in mod.TUR.values()} == {"sabit", "degisken", "doviz", "diger"}, "tür kimlikleri yinelemesiz, gruplar dört tane")

print("\n■ N  depodaki veri dosyası kendi içinde tutarlı")
V = json.loads((KOK / "ic borc" / "ic_borc.json").read_text(encoding="utf-8"))
s = V["anlik"][-1]
sina(len(V["anlik"]) >= 15 and [t["tarih"] for t in V["anlik"]] == sorted(t["tarih"] for t in V["anlik"]), "en az 15 tablo, tarih sıralı")
sina(all(abs(sum(x["stok"] for x in t["turler"]) - t["toplam"]) < 0.01 and abs(sum(x["pay"] for x in t["turler"]) - 100) < 0.05 for t in V["anlik"]), "her tabloda türler toplamı ve payları tutar")
sina(s["kagit"] == len(V["kagitlar"]) == sum(x["kagit"] for x in s["turler"]) and abs(sum(k["stok"] for k in V["kagitlar"]) - s["toplam"]) < 0.05, "kâğıt listesi son tabloyla tutar")
sina(all(x["id"] in {v[0] for v in mod.TUR.values()} for x in s["turler"]), "son tabloda bütün türler tanınıyor")
y25 = next(t for t in V["anlik"] if t["tarih"] == "2025-12-26")
sina(abs(y25["toplam"] - 8257.822) < 0.01 and y25["kagit"] == 151, "2025 yıl sonu: 8.257,8 milyar TL, 151 kâğıt", f"{y25['toplam']} / {y25['kagit']}")

print("\n■ O  sahiplik (TCMB haftalık): denetim")
spec2 = importlib.util.spec_from_file_location("sahiplik_fetch", KOK / "ic borc" / "sahiplik_fetch.py")
sah = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(sah)


def ham_kur(n=210, son=dt.date(2026, 11, 27)):
    ham = {}
    for i in range(n):
        g = son - dt.timedelta(days=7 * (n - 1 - i))
        k = {s: 1000.0 * (j + 1) for j, (s, _) in enumerate(sah.KESIM.values())}
        k[sah.TOPLAM] = sum(k.values())
        k[sah.EK["yurtdisi_sube"]] = 100.0
        ham[g.isoformat()] = k
    return ham


def sah_red(ad, boz, parca, bugun=dt.date(2026, 12, 7), onceki=None, n=330):
    ham = ham_kur(n)
    boz(ham)
    try:
        sah.denetle(ham, bugun, onceki)
        sina(False, ad, "kabul edildi")
    except ValueError as e:
        sina(parca in str(e), ad, str(e)[:160])


P = sah.denetle(ham_kur(330), dt.date(2026, 12, 7))
sina(len(P["tarih"]) == 330 and P["tarih"][-1] == "2026-11-27" and abs(P["toplam"][-1] - 78.0) < 1e-9 and abs(P["kesim"]["banka"][-1] - 1.0) < 1e-9, "olağan veri: 330 hafta, milyar TL'ye çevrilir", f"{len(P['tarih'])} {P['toplam'][-1]}")
sina(set(P["kesim"]) == set(sah.KESIM) and set(P["ad"]) == set(sah.KESIM) and P["ek"]["yurtdisi_sube"][-1] == 0.1, "on iki kesim ve yurt dışı şubeler")
son_t = "2026-11-27"
sah_red("boş seri reddedilir (son hafta dâhil)", lambda h: h[son_t].update({sah.KESIM["hanehalki"][0]: None}), "boş seri")
sah_red("kesimlerin toplamı tutmazsa reddedilir", lambda h: h[son_t].update({sah.TOPLAM: h[son_t][sah.TOPLAM] * 1.01}), "≠ toplam")
sah_red("arada eksik haftalar reddedilir", lambda h: [h.pop(t) for t in sorted(h)[100:103]], "boşluk")
sah_red("eski veri reddedilir (son hafta 35 günden eski)", lambda h: None, "son hafta", bugun=dt.date(2027, 1, 15))
sah_red("geriye giden veri reddedilir", lambda h: None, "GERİYE GİDEN", onceki={"tarih": ["2026-12-04"]})
sah_red("hafta sayısı azalamaz", lambda h: None, "hafta sayısı azaldı", onceki={"tarih": ["x"] * 340 + ["2026-11-27"]})
sah_red("yarım seri (az hafta) reddedilir", lambda h: None, "yalnız 150 hafta", n=150)
sah_red("şubeler yurt dışı toplamını aşamaz", lambda h: h[son_t].update({sah.EK["yurtdisi_sube"]: 9e9}), "alt kırılım")
SV = json.loads((KOK / "ic borc" / "sahiplik.json").read_text(encoding="utf-8"))
sina(len(SV["tarih"]) >= 325 and SV["tarih"][0] == "2020-09-11" and all(len(v) == len(SV["tarih"]) for v in SV["kesim"].values()), "depodaki sahiplik dosyası: 325+ hafta, 11.09.2020'den")
i27 = SV["tarih"].index("2026-11-27")
sina(abs(100 * SV["kesim"]["yurtdisi"][i27] / SV["toplam"][i27] - 6.89) < 0.01 and abs(100 * SV["kesim"]["hanehalki"][i27] / SV["toplam"][i27] - 7.65) < 0.01,
     "27.11.2026: yurt dışı %6,89, hanehalkı %7,65")

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
