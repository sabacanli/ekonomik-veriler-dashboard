#!/usr/bin/env python3
"""Hazine eğrisi ve ihraçların eğriye farkı (ost/egri.py) sınaması — ağsız, anahtarsız; veri sınamanın içinde kurulur.
(A) getiri hesabı ve eğri, (B) ihracın bileşik getirisi ve fark, (C) kurum adı / kesim, (D) çekim: ya hep ya hiç, geriye gitmez,
(E) paket ve bülten: alanlar kayda girer, önceki ihraçla karşılaştırma cümlesi, sağlık denetimi."""
import contextlib, datetime as dt, io, json, sys, tempfile
from pathlib import Path

from _ortak import KOK      # noqa: E402
sys.path.insert(0, str(KOK / "ost"))
sys.path.insert(0, str(KOK / "haberler"))
sys.path.insert(0, str(KOK / "kontrol"))
import egri as E             # noqa: E402
import ost_cek as O          # noqa: E402
import haber_topla as ht     # noqa: E402
import saglik_kontrol as sk  # noqa: E402

sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


yakin = lambda a, b, pay=0.01: a is not None and abs(a - b) <= pay
G = dt.date(2026, 12, 29)
gun = lambda n: (G + dt.timedelta(days=n)).isoformat()

print("■ A  Getiri ve eğri")
bono = {"tur": "kuponsuz", "itfa": gun(365), "kupon": 0.0}
sina(yakin(E.getiri_coz(E.nakit_akisi(bono), G, 75.0), 100 / 75 * 100 - 100), "kuponsuz: bir yıllık 75 fiyat = %33,33 bileşik")
sina(yakin(E.getiri_coz(E.nakit_akisi({"tur": "kuponsuz", "itfa": gun(91), "kupon": 0}), G, 92.0), ((100 / 92) ** (365 / 91) - 1) * 100), "kuponsuz: 91 günlük fiyat bileşiğe çevrilir")
tahvil = {"tur": "kuponlu", "itfa": gun(364), "kupon": 18.0}
akis = E.nakit_akisi(tahvil)
sina(akis[0] == (G + dt.timedelta(days=364), 118.0) and akis[1] == (G + dt.timedelta(days=182), 18.0), "kuponlu: nakit akışı itfadan geriye 182 gün")
sina(yakin(E.getiri_coz(akis, G, 100.0), ((1.18) ** (365 / 182) - 1) * 100, 0.02), "kuponlu: kupon gününde 100 fiyat = dönemsel kuponun bileşiği")
sina(E.getiri_coz(akis, G + dt.timedelta(days=400), 100.0) is None and E.getiri_coz(akis, G, 0) is None and E.getiri_coz(akis, G, 1e6) is None, "itfadan sonra / anlamsız fiyatta getiri yok")


def dizi(itfa_gun, getiri, n=40, bas=-39, bozuk=None):
    """n günlük fiyat dizisi: her gün aynı bileşik getiriyi veren kuponsuz fiyat; bozuk = {gün sırası: getiri}."""
    itfa = G + dt.timedelta(days=itfa_gun)
    d = []
    for i in range(n):
        g = G + dt.timedelta(days=bas + i)
        y = (bozuk or {}).get(i, getiri)
        d.append(round(100 / (1 + y / 100) ** ((itfa - g).days / 365), 6))
    return {"tur": "kuponsuz", "itfa": itfa.isoformat(), "kupon": 0.0}, {"bas": gun(bas), "d": d}


def veri_kur(tanimlar):
    K, F = {}, {}
    for i, (itfa_gun, getiri, *ek) in enumerate(tanimlar):
        K[f"TRT{i:06d}T10"], F[f"TRT{i:06d}T10"] = dizi(itfa_gun, getiri, **(ek[0] if ek else {}))
    return {"kiymet": K, "fiyat": F}


V = veri_kur([(10, 50.0), (60, 40.0), (100, 42.0), (200, 46.0), (400, 44.0, {"bozuk": {20: 20.0}}), (900, 38.0)])
EG = E.egri_kur(V)
son = EG[G.isoformat()]
sina(len(EG) == 40 and [a for a, _ in son] == [60, 100, 200, 400, 900], "eğri: her gün için nokta; vadesine 14 günden az kalan kıymet girmez", str(son))
sina(all(yakin(y, b, 0.01) for (_, y), b in zip(son, [40, 42, 46, 44, 38])), "eğri: getiriler fiyatlardan geri bulunur")
g20 = gun(-19)
sina(yakin(dict((a, y) for a, y in EG[g20])[419], 44.0, 0.01), "tek günlük sıçrama ±2 günlük ortancayla ayıklanır", str(EG[g20]))
h = lambda g, v: E.hazine_getirisi(EG, g, v)
sina(yakin(h(G.isoformat(), 150)[0], 44.0) and h(G.isoformat(), 150)[1] == "", "iki kıymet arasındaki vade doğrusal bulunur (100 gün %42 – 200 gün %46 → 150 gün %44)")
sina(yakin(h(G.isoformat(), 60)[0], 40.0) and yakin(h(G.isoformat(), 900)[0], 38.0), "kıymetin tam vadesinde kendi getirisi")
sina(h(G.isoformat(), 30) == (40.0, "kısa", G.isoformat()) and h(G.isoformat(), 50)[1] == "", "en kısa noktanın altı düz uzatılır; 15 günden fazla kısaysa 'kısa' işareti")
sina(h(G.isoformat(), 1200)[:2] == (38.0, "uzun") and h(G.isoformat(), 1000)[1] == "", "en uzun noktanın üstü düz uzatılır; 180 günden fazla uzunsa 'uzun' işareti")
sina(h(gun(3), 150)[1:] == ("geçici", G.isoformat()) and yakin(h(gun(3), 150)[0], 44.0), "valörü gelmemiş ihraç son eğriyle hesaplanır ve 'geçici' işaretlenir")
sina(h(gun(8), 150) == (None, None, None) and h(gun(-60), 150)[0] is None, "yedi günden uzak günde eğri yoksa değer verilmez")
sina(E.egri_kur({"kiymet": {}, "fiyat": {}}) == {} and E.egri_kur({}) == {}, "boş dosyada eğri boş")

print("■ B  İhracın bileşik getirisi ve fark")
k0 = {"para": "TRY", "tur": "Finansman Bonosu", "baslangic": G.isoformat(), "gun": 91, "fiyat": 1.0}
isk = {**k0, "faiz_turu": "İskontolu", "oran": 37.25, "fiyat": 0.91502, "kupon_sayisi": 0, "kupon_sikligi": ""}
sina(yakin(E.bilesik(isk), ((1 / 0.91502) ** (365 / 91) - 1) * 100) and yakin(E.bilesik(isk), 42.80, 0.05), "iskontolu: fiyattan (91 gün, %37,25 basit ≈ %42,8 bileşik)", E.bilesik(isk))
tek = {**k0, "faiz_turu": "Sabit", "oran": 45.0, "kupon_sayisi": 1, "kupon_sikligi": "Tek Kupon"}
sina(yakin(E.bilesik(tek), ((1 + 0.45 * 91 / 365) ** (365 / 91) - 1) * 100) and yakin(E.bilesik(tek), 53.14, 0.05), "tek kuponlu: 91 gün %45 basit ≈ %53,1 bileşik", E.bilesik(tek))
uc = {**k0, "gun": 364, "faiz_turu": "Sabit", "oran": 45.0, "kupon_sayisi": 4, "kupon_sikligi": "3 Ayda Bir"}
alti = {**uc, "kupon_sayisi": 2, "kupon_sikligi": "6 Ayda Bir"}
yil = {**uc, "gun": 365, "kupon_sayisi": 1, "kupon_sikligi": "Tek Kupon"}
sina(yakin(E.bilesik(uc), 53.19, 0.02) and yakin(E.bilesik(alti), 50.08, 0.02) and yakin(E.bilesik(yil), 45.0), "aynı %45: 3 ayda bir ≈ %53,2 · 6 ayda bir ≈ %50,1 · yılda bir %45,0",
     str((E.bilesik(uc), E.bilesik(alti), E.bilesik(yil))))
sina(yakin(E.bilesik(isk), E.bilesik({**tek, "oran": 37.25}), 0.02), "aynı basit oranlı iskontolu ve tek kuponlu kâğıt aynı bileşiği verir")
sina(E.bilesik({**k0, "faiz_turu": "Değişken", "referans": "TLREF", "ek_getiri": 1.5, "oran": None}) is None, "değişken faizli hesaba girmez")
sina(E.bilesik({**tek, "referans": "TLREF"}) is None, "göstergeye bağlı kıymet sabit yazılsa da girmez")
sina(E.bilesik({**tek, "para": "USD"}) is None and E.bilesik({**tek, "tur": "Yapılandırılmış Borçlanma Aracı"}) is None, "TL dışı ihraç ve yapılandırılmış borçlanma aracı girmez")
sina(E.bilesik({**tek, "fiyat": 0.98}) is None and E.bilesik({**isk, "fiyat": 1.0}) is None and E.bilesik({**isk, "fiyat": None}) is None, "fiyatı tutarsız kayıt girmez")
sina(E.bilesik({**tek, "gun": 2}) is None and E.bilesik({**tek, "oran": None}) is None and E.bilesik({**tek, "oran": 450}) is None and E.bilesik({**tek, "gun": None}) is None, "vadesi / oranı eksik ya da akıl dışı kayıt girmez")
f = E.fark_alanlari({**tek, "gun": 150}, EG)
hb150 = ((1.44) ** (150 / 365) - 1) * 365 / 150 * 100
sina(f == {"bilesik": round(E.bilesik({**tek, "gun": 150}), 2), "hazine": 44.0, "basit": 45.0, "hazine_basit": round(hb150, 2), "fark": round(45.0 - hb150, 2)},
     "fark = ihracın basit karşılığı − Hazine'nin aynı vadede basit karşılığı; tek kuponluda basit karşılık ilan edilen orandır", str(f))
sina(yakin(E.basit_karsilik(E.bilesik(isk), 91), 37.25, 0.01) and yakin(E.basit_karsilik(E.bilesik(uc), 364), ((1 + 0.45 * 91 / 365) ** 4 - 1) * 365 / 364 * 100, 0.01)
     and E.basit_karsilik(40.0, 365) == 40.0 and E.basit_karsilik(40.0, 800) == 40.0, "basit karşılık: iskontoluda ilan edilen oran; kuponluda kuponların bileşiği; bir yıldan uzunda yıllık bileşik")
kisa, uzun = E.fark_alanlari({**tek, "gun": 60, "oran": 45.0}, EG), E.fark_alanlari({**tek, "gun": 200, "oran": 51.0}, EG)
sina(kisa["bilesik"] - kisa["hazine"] > kisa["fark"] and yakin(kisa["fark"], 45.0 - E.basit_karsilik(40.0, 60), 0.01), "kısa vadede basit fark bileşik farktan küçüktür (bileşiğin büyütmesi giderilir)", str(kisa))
sina(E.fark_alanlari({**tek, "gun": 30}, EG).get("fark_not") == "kısa" and E.fark_alanlari({**tek, "baslangic": gun(2)}, EG).get("fark_not") == "geçici", "kısa vade ve gelmemiş valör kayıtta işaretlenir")
sina(E.fark_alanlari({**tek, "baslangic": gun(30)}, EG) == {} and E.fark_alanlari(tek, {}) == {} and E.fark_alanlari({**tek, "baslangic": "bozuk"}, EG) == {}
     and E.fark_alanlari({**k0, "faiz_turu": "Değişken", "referans": "TLREF"}, EG) == {}, "eğri yoksa / tarih bozuksa / değişken faizliyse alan eklenmez")

print("■ C  Kurum adı ve kesim")
A = E.firma_anahtari
sina(A("Kuveyt Türk Katılım Bankası A.Ş.") == A("KUVEYT TÜRK KATILIM BANKASI A.Ş.") and A("İNFİNİA ADVANCED ELEKTRONİK ANONİM ŞİRKETİ") == A("İNFİNİA ADVANCED ELEKTRONİK A.Ş."), "büyük-küçük harf ve 'ANONİM ŞİRKETİ' / 'A.Ş.' aynı kurum")
sina(A("PINAR SÜT MAMÜLLERİ SANAYİİ A.Ş.") == A("PINAR SÜT MAMULLERİ SANAYİİ A.Ş.") and A("A1 CAPİTAL YATIRIM") == A("A1 CAPITAL YATIRIM") and A("INVEST-AZ YATIRIM") == A("INVEST AZ YATIRIM"), "harf ve tire farkı aynı kurum")
sina(A("AK YATIRIM MENKUL DEĞERLER A.Ş.") != A("AK FAKTORİNG A.Ş.") and A("QNB BANK A.Ş.") != A("QNB FİNANSBANK A.Ş."), "farklı kurumlar ayrı kalır")
ks = lambda ad, tur="Finansman Bonosu", fk="": E.kesim({"ihracci": ad, "tur": tur, "fon_kullanici": fk})
sina([ks("YAPI VE KREDİ BANKASI A.Ş."), ks("QNB BANK A.Ş."), ks("TÜRKİYE VAKIFLAR BANKASI T.A.O."), ks("NUROL YATIRIM BANKASI A.Ş.")] == ["Bankalar"] * 4, "bankalar")
sina(ks("EMLAK KATILIM VARLIK KİRALAMA A.Ş.", "Kira Sertifikası", "TÜRKİYE EMLAK KATILIM BANKASI A.Ş.") == "Katılım bankaları"
     and ks("ZKB VARLIK KİRALAMA A.Ş.", "Kira Sertifikası", "PINAR SÜT MAMÜLLERİ SANAYİİ A.Ş.") == "Reel sektör ve diğer", "kira sertifikasında kesim fon kullanıcısına göre")
sina([ks("AK YATIRIM MENKUL DEĞERLER A.Ş."), ks("DENİZ YATIRIM MENKUL KIYMETLER A.Ş.")] == ["Aracı kurumlar"] * 2 and ks("İŞ GAYRİMENKUL YATIRIM ORTAKLIĞI A.Ş.") == "Reel sektör ve diğer"
     and ks("INVEO YATIRIM HOLDİNG A.Ş.") == "Reel sektör ve diğer", "aracı kurum: yalnız menkul değerler şirketleri (GYO ve holding değil)")
sina([ks("ÇAĞDAŞ FAKTORİNG A.Ş."), ks("İŞ FİNANSAL KİRALAMA A.Ş."), ks("HEDEF ARAÇ KİRALAMA VE SERVİS A.Ş."), ks("KOÇ FİNANSMAN A.Ş."), ks("SÜMER VARLIK YÖNETİM A.Ş.")]
     == ["Faktoring", "Finansal kiralama ve filo", "Finansal kiralama ve filo", "Finansman şirketleri", "Varlık yönetim"], "faktoring, kiralama, finansman, varlık yönetim")
sina(ks("PASHA YATIRIM BANKASI A.Ş.", "Varlığa Dayalı Menkul Kıymet") == "Varlığa dayalı (VDMK)" and ks("YATIRIM FİNANSMAN MENKUL DEĞERLER A.Ş.") == "Aracı kurumlar", "VDMK türe göre; adı 'finansman' geçen aracı kurum")

print("■ D  Çekim")
gecici = Path(tempfile.mkdtemp(prefix="egri_sinama_"))
E.EGRI, E.TAHVIL = gecici / "hazine_egri.json", gecici / "tahvil.json"
E.KEY = "sınama"
E.bugun_tarih = lambda: G
E.time.sleep = lambda *_: None
TAN = [(30 + 45 * i, 40.0 + i * 0.3) for i in range(10)]
TAM = veri_kur(TAN)
E.yaz({"guncelleme": "x", "kaynak": "y", **veri_kur([(a, b, {"n": 35}) for a, b in TAN])})          # dosya beş gün geride
ilk = E.EGRI.read_bytes()
sina(E.oku()["fiyat"]["TRT000000T10"]["d"] == TAM["fiyat"]["TRT000000T10"]["d"][:35] and E.son_gun(E.oku()) == G - dt.timedelta(days=5), "dosya yazılıp aynen okunur; son gün bulunur")
E.TAHVIL.write_text(json.dumps({"kiymetler": [{"isin": "TRT000009T10*", "tur": "kuponsuz", "itfa": TAM["kiymet"]["TRT000009T10"]["itfa"], "kupon": 0, "ihrac": gun(-300)},
                                               {"isin": "TRT999999T10", "tur": "kuponlu", "itfa": gun(700), "kupon": 18.0, "ihrac": gun(-2)},
                                               {"isin": "bozuk", "tur": "kuponlu", "itfa": gun(700)}, {"isin": "TRT888888T10", "tur": "tüfe", "itfa": gun(700)}]}), encoding="utf-8")
T = E.tanim_listesi(E.oku())
sina(set(T) == set(TAM["kiymet"]) | {"TRT999999T10"} and T["TRT999999T10"]["kupon"] == 18.0, "yeni kıymet tahvil.json'dan eklenir; yıldızlı / bozuk / başka türden kayıt alınmaz", str(sorted(T)))


def sahte(eksik=(), bozuk=None, hata=()):
    def cek(kodlar, bas, son, deneme=4):
        out = {}
        for k in kodlar:
            isin = k[3:]
            if isin in hata or isin not in TAM["fiyat"]:
                raise ValueError("EVDS yanıt vermedi")
            F = TAM["fiyat"][isin]
            b = dt.date.fromisoformat(F["bas"])
            out[k] = [] if isin in eksik else [(b + dt.timedelta(days=i), (bozuk or {}).get(isin, v)) for i, v in enumerate(F["d"]) if bas <= b + dt.timedelta(days=i) <= son]
        return out
    E.evds = cek


def kos(*arg):
    cikti = io.StringIO()
    sys.argv = ["egri.py", *arg]
    with contextlib.redirect_stdout(cikti), contextlib.redirect_stderr(cikti):
        kod = E.main()
    return kod, cikti.getvalue()


sahte()
kod, metin = kos("--kuru")
sina(kod == 0 and E.EGRI.read_bytes() == ilk and "kuru koşu" in metin, "kuru koşu dosya yazmaz", metin[-200:])
kod, metin = kos()
Y = E.oku()
sina(kod == 0 and E.son_gun(Y) == G and Y["fiyat"]["TRT000003T10"] == TAM["fiyat"]["TRT000003T10"] and "TRT999999T10" in Y["kiymet"] and "TRT999999T10" not in Y["fiyat"],
     "eksik günler tamamlanır; serisi henüz açılmamış yeni ihraç hata sayılmaz", metin[-300:])
tam = E.EGRI.read_bytes()
kod, metin = kos()
sina(kod == 0 and E.EGRI.read_bytes() == tam and "yeni değer yok" in metin, "yeni değer yoksa dosyaya dokunulmaz")
E.EGRI.write_bytes(ilk)
sahte(hata={"TRT000004T10"})
kod, metin = kos()
sina(kod == 1 and E.EGRI.read_bytes() == ilk and "dokunulmadı" in metin, "bir kıymet çekilemezse hiçbir şey yazılmaz", metin[-200:])
sahte(eksik={"TRT000005T10"})
E.EGRI.write_bytes(json.dumps(veri_kur([(a, b, {"n": 25}) for a, b in TAN])).encode())          # 15 gün geride: boş gelen seri bayat kalır
kod, metin = kos()
sina(kod == 1 and "bayat" in metin, "yaşayan kıymetin değeri bayatsa yazılmaz", metin[-300:])
E.EGRI.write_bytes(ilk)
sahte(bozuk={"TRT000002T10": 4000.0})
kod, metin = kos()
sina(kod == 1 and "akıl dışı" in metin and E.EGRI.read_bytes() == ilk, "akıl dışı değer yazılmaz")
E.EGRI.write_bytes(tam)
E.bugun_tarih = lambda: G - dt.timedelta(days=30)
sahte(eksik=set(TAM["fiyat"]))
kod, metin = kos()
sina(E.EGRI.read_bytes() == tam, "çekim boş dönerse eldeki dosya korunur", metin[-200:])
E.bugun_tarih = lambda: G
E.KEY = None
kod, metin = kos()
sina(kod == 1 and "EVDS_API_KEY" in metin, "anahtar yoksa çekilmez")
E.KEY = "sınama"
E.EGRI.unlink()
kod, metin = kos()
sina(kod == 1 and "--bastan" in metin and not E.EGRI.exists(), "dosya yokken artımlı koşu dosya kurmaz, baştan kurulumu söyler")
b = E.birlestir({"bas": gun(-3), "d": [1.0, None, 3.0]}, [(G + dt.timedelta(days=-1), 9.0), (G + dt.timedelta(days=1), 5.0)])
sina(b == {"bas": gun(-3), "d": [1.0, None, 9.0, None, 5.0]} and E.birlestir(None, []) is None, "yeni gözlem eskisinin üstüne yazılır, aradaki gün boş kalır")
sina(any("yeterli nokta" in x for x in E.denetle(*[veri_kur(TAN[:4])[a] for a in ("kiymet", "fiyat")], G)) and E.denetle(TAM["kiymet"], TAM["fiyat"], G) == [], "az noktalı eğri denetimden geçmez; sağlam veri geçer")

print("■ E  Paket, bülten ve sağlık denetimi")
E.yaz({"guncelleme": "x", "kaynak": "y", **V})
egri = E.egri_yukle()
sina(egri == EG and E.egri_yukle() is egri, "eğri dosyadan kurulur ve yeniden kurulmaz")
kay = lambda **k: {"isin": "TRX", "ihracci": "ÖRNEK FAKTORİNG A.Ş.", "fon_kullanici": "", "tur": "Finansman Bonosu", "para": "TRY", "tutar": 1e8, "vade": gun(150), "baslangic": G.isoformat(), "gun": 150,
                   "faiz_turu": "Sabit", "referans": "", "ek_getiri": None, "oran": 45.0, "kupon_sayisi": 1, "kupon_sikligi": "Tek Kupon", "fiyat": 1.0, "bildirim": 10, "bildirim_tarihi": G.isoformat(), **k}
y = O.yayin_kaydi(kay(), egri, {})
sina(y["hazine"] == 44.0 and y["basit"] == 45.0 and yakin(y["fark"], y["basit"] - y["hazine_basit"]) and y["kesim"] == "Faktoring" and y["firma"] == "ÖRNEK FAKTORİNG A.Ş.", "paket kaydına bilesik, hazine, basit karşılıklar, fark, kesim ve firma eklenir", str(y))
d = O.yayin_kaydi(kay(faiz_turu="Değişken", referans="TLREF", ek_getiri=325.0, oran=None), egri, {})
sina("fark" not in d and d["ek_getiri"] == 3.25 and d["ek_bp"] is True, "değişken faizlide fark yok; baz puan yazılan ek getiri yüzdeye çevrilir")
sina("fark" not in O.yayin_kaydi(kay(), None, None) and "fark" not in O.yayin_kaydi(kay(), {}, {}), "eğri yokken kayıt farksız yayımlanır (sayfa çalışmayı sürdürür)")
adlar = O.firma_adlari([kay(fon_kullanici="Kuveyt Türk Katılım Bankası A.Ş.", bildirim=1), kay(fon_kullanici="KUVEYT TÜRK KATILIM BANKASI A.Ş.", bildirim=2), kay(fon_kullanici="KUVEYT TÜRK KATILIM BANKASI A.Ş.", bildirim=3)])
sina(O.yayin_kaydi(kay(fon_kullanici="Kuveyt Türk Katılım Bankası A.Ş."), egri, adlar)["firma"] == "KUVEYT TÜRK KATILIM BANKASI A.Ş.", "aynı kurumun farklı yazımları en sık kullanılan ada bağlanır")
once = {**kay(isin="TR1", bildirim=5, bildirim_tarihi=gun(-20)), "firma": "ÖRNEK FAKTORİNG A.Ş.", "fark": 8.44}
eski = {**kay(isin="TR0", bildirim=2, bildirim_tarihi=gun(-90)), "firma": "ÖRNEK FAKTORİNG A.Ş.", "fark": 12.0}
baska = {**kay(isin="TR9", bildirim=7, bildirim_tarihi=gun(-2)), "firma": "BAŞKA A.Ş.", "fark": 1.0}
yeni = {**kay(isin="TR2"), "firma": "ÖRNEK FAKTORİNG A.Ş.", "fark": 6.04}
c = ht.ihrac_kiyasi(yeni, [eski, once, baska, yeni])
sina(c == f"önceki ihracında Hazine + 8,4 puan ({'.'.join(reversed(gun(-20).split('-')))})", "bülten: aynı kurumun bir önceki ihracıyla karşılaştırma", c)
sina(ht.ihrac_spread(yeni) == "Hazine + 6,0 puan" and ht.ihrac_spread({**yeni, "fark": -1.26}) == "Hazine − 1,3 puan" and ht.ihrac_spread({"referans": "TLREF", "ek_getiri": 1.0}) == ""
     and ht.ihrac_kiyasi({**yeni, "fark": -1.26}, [yeni]) == "", "bülten: spread faizin yanına yazılır (eksi fark '−'); değişken faizlide yok; önceki ihraç yoksa kıyas cümlesi yok")
dg = lambda **k: {**kay(faiz_turu="Değişken", referans="TLREF", oran=None, **k), "firma": "ÖRNEK FAKTORİNG A.Ş."}
c = ht.ihrac_kiyasi(dg(isin="TR5", ek_getiri=1.75), [dg(isin="TR4", ek_getiri=2.5, bildirim=3, bildirim_tarihi=gun(-40)), {**dg(isin="TR3", ek_getiri=9.0, bildirim=4, bildirim_tarihi=gun(-10)), "referans": "TLREFK"}])
sina(c == f"önceki ihracında TLREF + %2,50 ({'.'.join(reversed(gun(-40).split('-')))})", "bülten: değişken faizlide aynı göstergenin önceki ek getirisi", c)
sina(ht.ihrac_kiyasi(dg(isin="TR5", ek_getiri=1.75), []) == "" and ht.ihrac_kiyasi({**kay(), "firma": "X"}, []) == "", "bülten: karşılaştıracak şey yoksa cümle yok")
n = dt.datetime(2026, 12, 29, 9, 43, tzinfo=sk.TR) if hasattr(sk, "TR") else dt.datetime(2026, 12, 29, 9, 43)
iyi_d = {"son_gun": "2026-12-28", "alinmayan": []}
sina(sk.ost_bulgulari(iyi_d, {"kiymetler": [], "egri_gun": "2026-12-28"}, n) == [] and sk.ost_bulgulari(iyi_d, {"kiymetler": []}, n) == [], "sağlık: taze eğride (ya da eğri alanı olmayan eski pakette) bulgu yok")
sina(any("Hazine eğrisi" in b[1] for b in sk.ost_bulgulari(iyi_d, {"kiymetler": [], "egri_gun": "2026-12-20"}, n))
     and any("Hazine eğrisi" in b[1] for b in sk.ost_bulgulari(iyi_d, {"kiymetler": [], "egri_gun": None}, n)), "sağlık: bayat ya da boş eğri bildirilir")
sina("ost/egri.py" in (KOK / "veri_cek.py").read_text(encoding="utf-8") and '"ost/hazine_egri.json"' in (KOK / "kontrol" / "veri_gonder.sh").read_text(encoding="utf-8"), "çekim veri koşusunda, dosya gönderilenler arasında")
sayfa = (KOK / "site" / "ozel-sektor-tahvilleri.html").read_text(encoding="utf-8")
sina(all(x in sayfa for x in ('id="tMerFark"', 'id="chFark"', 'id="tFarkKesim"', 'id="chFirmaFark"', '"Hazine farkı"', "k.kesim")), "sayfa: Hazine farkı sütunu, merdiven, kurum türü tablosu ve kurum grafiği")

kalan = sonuc.count(False)
print(f"\nSONUÇ: {'hepsi geçti' if not kalan else str(kalan) + ' DENETİM KALDI'} ({len(sonuc)} denetim)")
sys.exit(1 if kalan else 0)
