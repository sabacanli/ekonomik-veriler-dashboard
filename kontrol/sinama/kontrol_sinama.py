#!/usr/bin/env python3
"""Sabah kontrolcüsü (kontrol/saglik_kontrol.py) sınaması: veri koşusu kaydı (kontrol_kosu), bülten üretim saatleri
(bulten_saatleri / kontrol_bulten_saati), tarihi yaklaşan elle işler (elle_is_bulgulari / program_bulgusu /
kontrol_elle_isler) ve buluttaki sınama koşusunun durumu (sinama_bulgusu / kontrol_sinama). git ve GitHub çağrıları
sahtelenir; ağ kullanılmaz, depoya yazılmaz, bugünün tarihine bağlı değildir.

    python3 kontrol/sina.py kontrol        çıkış kodu 0 = geçti, 1 = kaldı
"""
import datetime as dt
import importlib.util
import json
import sys
import tempfile
import types
from pathlib import Path

from _ortak import KOK      # noqa: E402

spec = importlib.util.spec_from_file_location("saglik", KOK / "kontrol" / "saglik_kontrol.py")
k = importlib.util.module_from_spec(spec)
spec.loader.exec_module(k)
sonuc = []
N = dt.datetime(2026, 12, 7, 9, 43, tzinfo=k.TR)      # Pazartesi sabahı


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


def kos(ad, kosu="yok", home=None):
    print(f"\n■ {ad}")

    def git(*a):
        yol = a[-1]
        if yol.endswith("kosu.json"):
            if kosu == "yok":
                return types.SimpleNamespace(returncode=128, stdout="", stderr="fatal: path does not exist")
            return types.SimpleNamespace(returncode=0, stdout=kosu if isinstance(kosu, str) else json.dumps(kosu, ensure_ascii=False), stderr="")
        if yol.endswith("home.json"):
            return types.SimpleNamespace(returncode=0, stdout=json.dumps(home or {"cards": []}, ensure_ascii=False), stderr="")
        raise AssertionError(a)

    eski = k.git
    k.git = git
    k.bulgular.clear()
    try:
        k.kontrol_kosu(N)
    finally:
        k.git = eski
    B = [dict(b) for b in k.bulgular]
    for b in B:
        print(f"      [{b['duzey']}] {b['baslik']}" + (f"\n         {b['ayrinti'][:230]}" if b["ayrinti"] else ""))
    return B


def duzey(B):
    return sorted(b["duzey"] for b in B)


def kayit(ilk, kosu, neden="HATA: EVDS boş yanıt verdi (TP.AB.A01, 01-01-2026 → 05-12-2026) — dosya YAZILMADI, önceki veri duruyor", son=None, ortam="bulut"):
    return {"ilk": ilk, "son": son or ilk, "kosu": kosu, "ortam": ortam, "neden": neden}


BOS = {"cekim": {}, "paket": {}, "kart": {}}
sina(kos("1  kayıt henüz yok (ilk yeni koşudan önce)") == [], "bulgu yok (yanlış alarm vermez)")
B = kos("2  kayıt boş", BOS)
sina(duzey(B) == ["bilgi"] and "bütün kaynaklar çekildi" in B[0]["baslik"], "tek bilgi satırı")
B = kos("3  bir kaynak son koşuda çekilemedi", dict(BOS, cekim={"Net Rezerv": kayit("06.12.2026 12:40", 1)}))
sina(duzey(B) == ["uyari"] and "Net Rezerv" in B[0]["ayrinti"] and "EVDS boş yanıt" in B[0]["ayrinti"], "uyarı; modül ve neden yazılı")
B = kos("4  bir kaynak üç koşudur çekilemiyor", dict(BOS, cekim={"Para Politikası": kayit("06.12.2026 12:40", 3, son="07.12.2026 08:30")}))
sina(duzey(B) == ["sorun"] and "3 koşudur" in B[0]["ayrinti"] and "06.12.2026 12:40 tarihinden beri" in B[0]["ayrinti"], "sorun; kaç koşu ve ne zamandan beri yazılı")
B = kos("5  iki koşu ama üç gündür (hafta sonu tek koşu)", dict(BOS, cekim={"Enflasyon": kayit("04.12.2026 08:30", 2)}))
sina(duzey(B) == ["sorun"], "sorun (2 günü aştı)")
B = kos("6  Hazine ihale çekimi üç gündür düşüyor (HMB bulutu sık engeller, veri aylık)", dict(BOS, cekim={"Hazine İhale — çek": kayit("04.12.2026 08:30", 6, "EKSİK VERİ — dosya YAZILMADI: TÜFE Endeksli indirilemedi")}))
sina(duzey(B) == ["uyari"], "yalnız uyarı")
B = kos("7  Hazine ihale çekimi sekiz gündür düşüyor", dict(BOS, cekim={"Hazine İhale — çek": kayit("29.11.2026 08:30", 14, "EKSİK VERİ — dosya YAZILMADI")}))
sina(duzey(B) == ["sorun"], "sorun")
B = kos("8  biri ağır biri hafif", dict(BOS, cekim={"Net Rezerv": kayit("04.12.2026 08:30", 5), "Bütçe": kayit("07.12.2026 08:30", 1)}))
sina(duzey(B) == ["sorun", "uyari"], "bir sorun + bir uyarı")
B = kos("9  bir sayfanın paketi üretilemedi", dict(BOS, paket={"rezerv": kayit("07.12.2026 08:31", 1, "RuntimeError: günlük swap hariç seri üretilemedi (…) — rezerv paketi eski hâliyle kalır")}))
sina(duzey(B) == ["sorun"] and "TCMB Rezervleri" in B[0]["ayrinti"] and "önceki hâliyle yayında" in B[0]["baslik"], "sorun; sayfa adıyla")
B = kos("10 ana sayfada iki kart korundu", dict(BOS, kart={"hazine.html": kayit("07.12.2026 08:31", 2), "bddk.html": kayit("07.12.2026 08:31", 1)}))
sina(duzey(B) == ["uyari"] and "2 kart" in B[0]["baslik"] and "hazine" in B[0]["ayrinti"], "uyarı; kartlar yazılı")
B = kos("11 KAP otomasyonunun kurduğu ana sayfada işaret var (kosu.json'da yok)", BOS, home={"cards": [], "sorun": ["banka-kar.html"]})
sina(duzey(B) == ["uyari"] and "banka-kar" in B[0]["ayrinti"], "uyarı (home.json'daki işaretten)")
B = kos("12 kayıt yok ama ana sayfada işaret var", "yok", home={"cards": [], "sorun": ["hazine.html"]})
sina(duzey(B) == ["uyari"], "uyarı")
B = kos("13 kayıt bozuk", "{bozuk")
sina(duzey(B) == ["uyari"] and "okunamadı" in B[0]["baslik"], "uyarı: kayıt okunamadı")
B = kos("14 beklenmedik biçim (bölüm liste)", {"cekim": [], "paket": None, "kart": {"x.html": "y"}})
sina(duzey(B) == ["bilgi"], "düşmez")
B = kos("15 yerel koşunun kaydı", dict(BOS, cekim={"Carry Trade": kayit("07.12.2026 09:00", 1, ortam="yerel")}))
sina("[yerel koşu]" in B[0]["ayrinti"], "yerel koşu olduğu yazılı")


# ───────────────────────── bülten üretim saatleri ─────────────────────────
print("\n■ bülten üretim saatleri")
T0 = dt.datetime(2026, 10, 30, 0, 0, tzinfo=k.TR)
GECMIS = """Finans gündemi (05.12.2026 07:52)
Bülten — Günün Rakamları: dünün dosyası kullanılmaz
Finans gündemi (02.12.2026 07:53)
Finans gündemi (02.12.2026 06:23)
Finans gündemi (30.11.2026 07:52)
Finans gündemi (30.11.2026 02:18)
Haftaya Bakış (29.11.2026 19:01)
Haftaya Bakış (29.11.2026 18:49)
Finans gündemi (29.11.2026 07:52)
Finans gündemi (23.11.2026 01:43)
Haftaya Bakış (22.11.2026 17:49)
Finans gündemi (16.11.2026 01:00)
Haftaya Bakış (15.11.2026 17:14)
Finans gündemi (09.11.2026 00:20)
Haftaya Bakış (08.11.2026 19:02)
Finans gündemi (02.11.2026 00:22)
Otomatik veri güncelleme (05.12.2026 18:22 UTC)
Finans gündemi (29.10.2026 03:00)""".splitlines()
olagan, B = k.bulten_saatleri(GECMIS, T0)
basliklar = [b[1] for b in B]
sina(len(B) == 9 and all(b[0] == "sorun" for b in B), "Kasım–Aralık 2026'da yaşanan dokuz olayın dokuzu da SORUN", str(basliklar))
sina(sum("günlük bülten" in x for x in basliklar) == 6 and sum("Haftaya Bakış" in x for x in basliklar) == 3, "altısı günlük, üçü Haftaya Bakış", str(basliklar))
sina(any("30.11.2026 Pazartesi" in x and "(02:18)" in x for x in basliklar) and any("02.12.2026 Çarşamba" in x and "(06:23)" in x for x in basliklar)
     and any("29.11.2026 Pazar" in x and "(18:49)" in x for x in basliklar), "başlıkta gün adı ve saat yazılı", str(basliklar))
sina(olagan == 6, "olağan saatteki koşular sayıldı (07:52 ×4, 07:53, 19:01, 19:02 → pencere içi 6)", str(olagan))
sina(not any("29.10" in x for x in basliklar), "pencereden eski kayıt (29.10) yok sayılır")
o2, B2 = k.bulten_saatleri(["Finans gündemi (07.12.2026 07:29)", "Finans gündemi (07.12.2026 07:30)", "Haftaya Bakış (06.12.2026 18:59)", "Haftaya Bakış (06.12.2026 19:00)"], T0)
sina(o2 == 2 and [b[1][-8:] for b in B2] == [" (07:29)", " (18:59)"], "sınırlar: 07:29 ve 18:59 sorun; 07:30 ve 19:00 olağan", str(B2))
o3, B3 = k.bulten_saatleri(["Haftaya Bakış (08.12.2026 20:10)"], T0)
sina(o3 == 0 and len(B3) == 1 and B3[0][0] == "uyari" and "Pazar dışında" in B3[0][1], "Pazar dışında üretilen Haftaya Bakış: uyarı (elle çalıştırma olabilir)", str(B3))
o4, B4 = k.bulten_saatleri(["Finans gündemi (31.02.2026 07:52)", "Finans gündemi (5.12.2026 07:52)", "Finans gündemi (05.12.2026 07:52) ek", "Analiz yazısı (07.12.2026 08:05)", ""], T0)
sina(o4 == 0 and B4 == [], "bozuk tarih / başka biçimli konu yok sayılır, düşmez", f"{o4} {B4}")


def bulten_kos(konular, donus=0):
    istek = []

    def git(*a):
        istek.append(a)
        return types.SimpleNamespace(returncode=donus, stdout="\n".join(konular), stderr="")

    eski = k.git
    k.git = git
    k.bulgular.clear()
    try:
        k.kontrol_bulten_saati(T0, N)
    finally:
        k.git = eski
    return [dict(b) for b in k.bulgular], istek


B, istek = bulten_kos(GECMIS)
sina(sum(b["duzey"] == "sorun" for b in B) == 9 and all("akis_sinama" in b["oneri"] for b in B) and not any(b["duzey"] == "bilgi" for b in B),
     "kontrol_bulten_saati: dokuz sorun, her birinde ne yapılacağı yazılı; 'olağan' satırı yok", str([b["baslik"] for b in B]))
sina(istek and istek[0][:2] == ("log", "origin/main") and any(str(x).startswith("--since=2026-10-29T21:00") for x in istek[0]), "git log yayındaki dala (origin/main) ve pencerenin 3 saat öncesinden sorulur", str(istek))
B, _ = bulten_kos(["Finans gündemi (05.12.2026 07:52)", "Finans gündemi (04.12.2026 07:52)"])
sina(duzey(B) == ["bilgi"] and "olağan (2 koşu)" in B[0]["baslik"], "olağan haftada tek bilgi satırı", str(B))
B, _ = bulten_kos([])
sina(B == [], "pencerede bülten yoksa hiçbir satır yok")
B, _ = bulten_kos(GECMIS, donus=128)
sina(B == [], "git okunamazsa yanlış alarm yok")

# ───────────────────────── tarihi yaklaşan elle işler ─────────────────────────
print("\n■ tarihi yaklaşan elle işler")
BUGUN = dt.date(2026, 12, 7)


def is_(ad, son, once=14, onem="normal", **ek):
    return dict({"ad": ad, "son": son, "once": once, "onem": onem, "ne": "yapılacak iş", "soz": "şunu yap"}, **ek)


B, sira = k.elle_is_bulgulari([is_("uzak", "2027-03-01"), is_("daha uzak", "2027-09-01", 45)], BUGUN)
sina(B == [] and sira == (dt.date(2027, 3, 1), "uzak"), "vadesi uzak işler söylenmez; sıradaki iş bildirilir", f"{B} {sira}")
B, sira = k.elle_is_bulgulari([is_("yaklaşan", "2026-12-21", 14), is_("sınırın bir gün dışında", "2026-12-22", 14)], BUGUN)
sina(len(B) == 1 and B[0][0] == "uyari" and "14 gün kaldı" in B[0][1] and "21.12.2026" in B[0][1] and sira[1] == "sınırın bir gün dışında", "vadeye tam 'once' gün kala uyarı başlar (bir gün öncesi sessiz)", str(B))
B, _ = k.elle_is_bulgulari([is_("bugün", "2026-12-07")], BUGUN)
sina(B[0][0] == "uyari" and "bugün son gün" in B[0][1], "vade günü: uyarı, 'bugün son gün'", str(B))
B, _ = k.elle_is_bulgulari([is_("önemli", "2026-12-04", onem="yuksek"), is_("olağan", "2026-12-04")], BUGUN)
sina([b[0] for b in B] == ["sorun", "uyari"] and all("GECİKTİ (3 gün)" in b[1] for b in B), "vadesi geçen: önemli iş SORUN, öbürü UYARI; kaç gün geciktiği yazılı", str(B))
sina(all("'şunu yap'" in b[3] and "elle_isler.json" in b[3] and b[2] == "yapılacak iş" for b in B), "ayrıntıda iş, öneride oturumda söylenecek söz ve kaydın nasıl kapanacağı", str(B))
B, _ = k.elle_is_bulgulari([is_("sözsüz", "2026-12-10", soz="")], BUGUN)
sina("denebilir" not in B[0][3] and "elle_isler.json" in B[0][3], "söz yoksa öneri yalnız kaydı anlatır")
bozuklar = [{"ad": "tarihsiz"}, is_("bozuk tarih", "31.12.2026"), is_("", "2026-12-31"), is_("eksi", "2026-12-31", -1), is_("metin", "2026-12-31", "on"), "metin", None, is_("tarih sayı", 20261231)]
B, sira = k.elle_is_bulgulari(bozuklar + [is_("sağlam", "2026-12-10")], BUGUN)
sina(len(B) == len(bozuklar) + 1 and sum("okunamayan kayıt" in b[1] for b in B) == len(bozuklar) and all(b[0] == "uyari" for b in B),
     "okunamayan kayıt sessizce atlanmaz: her biri uyarı; sağlam kayıt yine işlenir", str([b[1] for b in B]))
sina(k.elle_is_bulgulari(None, BUGUN) == ([], None) and k.elle_is_bulgulari({"a": 1}, BUGUN) == ([], None), "liste yerine başka tür gelirse düşmez")

AY = lambda yayin, *aylar: {a: {"ufuk": i + 1, "yayin": yayin, "kaynak": "TrXX.pdf"} for i, a in enumerate(aylar)}
PROG = {**AY("2026-07-31", "2026-08"), **AY("2026-08-31", "2026-09", "2026-10", "2026-11")}
PAY = k.PROGRAM_PAY_GUN      # içinde bulunulan ayın baskısı ayın bu gününe kadar beklenir
sina(2 <= PAY <= 5, "baskı otomatik indirildiği için bekleme kısa (ayın 2–5'i): gecikme günlerce sessiz kalmaz", str(PAY))
sina(k.program_bulgusu(PROG, dt.date(2026, 9, 20)) is None and k.program_bulgusu(PROG, dt.date(2026, 10, PAY - 1)) is None,
     "her ayın kendi baskısı işlenmişse hatırlatma yok; yeni ayın baskısı bekleme gününe kadar sayılmaz")
b = k.program_bulgusu(PROG, dt.date(2026, 10, PAY))
sina(b and b[0] == "uyari" and "1 baskı işlenmemiş (Ekim 2026)" in b[1] and "Ekim 2026 eski bir baskının öngörüsüyle duruyor" in b[2] and "Tr10 (2026)" in b[3],
     "bekleme gününde uyarı: ay tabloda var ama eski baskının öngörüsüyle", str(b))
b = k.program_bulgusu(PROG, dt.date(2026, 12, PAY - 1))
sina(b and "2 baskı işlenmemiş (Ekim 2026, Kasım 2026)" in b[1] and "hiç yok" not in b[2], "bekleme gününden önce o ayın baskısı sayılmaz (Aralık başı: Ekim, Kasım)", str(b))
b = k.program_bulgusu(PROG, dt.date(2026, 12, 8))
sina(b and "3 baskı işlenmemiş (Ekim 2026, Kasım 2026, Aralık 2026)" in b[1] and "Aralık 2026 tabloda hiç yok" in b[2] and "borçlanma stratejisini güncelle" in b[3],
     "08.12: üç baskı eksik, Aralık tabloda yok", str(b))
sina("kendiliğinden indirilir" in b[3] and "Hazine Borçlanma Stratejisi" in b[3], "öneri otomatik çekimi ve koşu kaydındaki satırın adını söyler", b[3])
spec_vc = importlib.util.spec_from_file_location("veri_cek", KOK / "veri_cek.py")
vc = importlib.util.module_from_spec(spec_vc)
spec_vc.loader.exec_module(vc)
sina(set(k.KOSU_SABIR_GUN) <= {ad for ad, _ in vc.MODULLER} and k.KOSU_SABIR_GUN.get("Hazine Borçlanma Stratejisi") == 7,
     "sabır tanınan kaynakların hepsi veri_cek listesinde adıyla var (ad değişirse sabır sessizce düşmesin); strateji çekimi 7 gün",
     str(set(k.KOSU_SABIR_GUN) - {ad for ad, _ in vc.MODULLER}))
sina("İç Borçlanma Stratejisi" in b[1] and "yılda bir çıkan Hazine Finansman Programı duyurusu değil" in b[2] and "Tr10 (2026), Tr11 (2026), Tr12 (2026)" in b[3],
     "hatırlatma belgenin adını ve eksik dosyaları tek tek söyler (yıllık programla karışmasın)", str(b))
sina("4 baskı işlenmemiş" in k.program_bulgusu(PROG, dt.date(2027, 1, 8))[1] and "Tr01 (2027)" in k.program_bulgusu(PROG, dt.date(2027, 1, 8))[3], "yıl dönümü: Ocak 2027 baskısı Tr01 (2027)")
ARA = {**AY("2026-01-30", "2026-02", "2026-03", "2026-04"), **AY("2026-02-27", "2026-03", "2026-04", "2026-05"), **AY("2026-05-26", "2026-06", "2026-07", "2026-08"),
       **AY("2026-06-30", "2026-07"), **AY("2026-07-31", "2026-08"), **AY("2026-08-31", "2026-09")}
sina(k.eksik_baskilar(ARA, dt.date(2026, 9, 20)) == ["2026-04", "2026-05"], "ARADAKİ boşluk da görülür: Nisan ve Mayıs baskıları işlenmemiş (yalnız son baskının yaşına bakılsaydı görünmezdi)",
     str(k.eksik_baskilar(ARA, dt.date(2026, 9, 20))))
b = k.program_bulgusu(ARA, dt.date(2026, 9, 20))
sina(b and "2 baskı işlenmemiş (Nisan 2026, Mayıs 2026)" in b[1] and "Tr04 (2026), Tr05 (2026)" in b[3], "aradaki boşluk hatırlatmada adıyla yazar", str(b))
cok = k.program_bulgusu(AY("2025-12-31", "2026-01"), dt.date(2026, 12, 20))
sina(cok and "11 baskı işlenmemiş" in cok[1] and "ve 5 baskı daha" in cok[1], "çok sayıda eksik: başlık ilk altısını yazar, gerisini sayar", str(cok and cok[1]))
sina(k.program_bulgusu({}, BUGUN) is None and k.eksik_baskilar({"x": 1, "2026-12": "bozuk"}, BUGUN) == [], "boş ya da okunamayan paket: hatırlatma yok, düşmez")
sina(k.eksik_baskilar({"2026-11": {"ufuk": 1}, "2026-12": "x"}, dt.date(2026, 12, 20)) == ["2026-12"], "bozuk ay kaydı eksik sayılır")


def elle_kos(dosya_icerik, program=PROG, program_donus=0):
    def git(*a):
        if a[0] == "show" and a[-1].endswith("program.json"):
            return types.SimpleNamespace(returncode=program_donus, stdout=program if isinstance(program, str) else json.dumps({"aylar": program}), stderr="")
        raise AssertionError(a)

    eski_git, eski_yol, eski_repo = k.git, k.ELLE_ISLER, k.REPO
    with tempfile.TemporaryDirectory() as td:
        yol = Path(td) / "elle_isler.json"
        if dosya_icerik is not None:
            yol.write_text(dosya_icerik if isinstance(dosya_icerik, str) else json.dumps(dosya_icerik, ensure_ascii=False), encoding="utf-8")
        k.git, k.ELLE_ISLER, k.REPO = git, yol, Path(td)
        k.bulgular.clear()
        try:
            k.kontrol_elle_isler(N)
        finally:
            k.git, k.ELLE_ISLER, k.REPO = eski_git, eski_yol, eski_repo
    return [dict(b) for b in k.bulgular]


TAZE = AY("2026-11-30", "2026-12", "2027-01", "2027-02")
B = elle_kos({"isler": [is_("uzak", "2027-03-01")]}, TAZE)
sina(duzey(B) == ["bilgi"] and "yaklaşan yok" in B[0]["baslik"] and "01.03.2027: uzak" in B[0]["baslik"], "yaklaşan iş yok: tek bilgi satırı, sıradaki işle", str(B))
B = elle_kos({"isler": [is_("stopaj", "2026-12-31", 30, "yuksek"), is_("geçmiş", "2026-12-01", onem="yuksek")]}, PROG)
sina(duzey(B) == ["sorun", "uyari", "uyari"] and any("İç Borçlanma Stratejisi" in b["baslik"] for b in B), "yaklaşan + geciken + program: üçü de raporda", str([b["baslik"] for b in B]))
B = elle_kos(None, TAZE)
sina(duzey(B) == ["uyari"] and "bulunamadı" in B[0]["baslik"], "liste dosyası yoksa uyarı (sessiz kalmaz)", str(B))
B = elle_kos("{bozuk", TAZE)
sina(duzey(B) == ["uyari"] and "okunamadı" in B[0]["baslik"], "liste bozuksa uyarı")
B = elle_kos({"isler": []}, "{bozuk")
sina(sorted(b["baslik"] for b in B) == ["Elle işler: yaklaşan yok", "Hazine İç Borçlanma Stratejisi paketi okunamadı"], "program paketi bozuksa uyarı; liste yine işlenir", str(B))
B = elle_kos({"isler": []}, TAZE, program_donus=128)
sina(duzey(B) == ["bilgi", "uyari"] and any("okunamadı" in b["baslik"] for b in B), "program depoda yoksa (ve yerelde de yoksa) uyarı", str(B))

# depodaki gerçek liste: biçimi sağlam mı (içeriğin tarihi sınanmaz — liste zamanla değişir)
gercek = json.loads((KOK / "kontrol" / "elle_isler.json").read_text(encoding="utf-8"))
kotu = [i.get("ad") for i in gercek["isler"] if not (isinstance(i.get("ad"), str) and i["ad"].strip() and isinstance(i.get("once"), int) and i["once"] >= 0
                                                    and i.get("onem") in ("yuksek", "normal") and isinstance(i.get("ne"), str) and len(i["ne"]) > 40
                                                    and isinstance(i.get("soz"), str) and i["soz"].strip())]
sina(isinstance(gercek["isler"], list) and not kotu, "depodaki elle_isler.json: her kayıtta ad, once, onem, ne, soz var", str(kotu))
B, _ = k.elle_is_bulgulari(gercek["isler"], dt.date(2000, 1, 1))
sina(B == [], "depodaki elle_isler.json: bütün tarihler okunuyor (okunamayan kayıt yok)", str(B))
sina(len({i["ad"] for i in gercek["isler"]}) == len(gercek["isler"]), "depodaki elle_isler.json: aynı iş iki kez yazılmamış")

# ───────────────────────── buluttaki sınama koşusu ─────────────────────────
print("\n■ sınama iş akışı (kontrol_sinama)")
import urllib.error      # noqa: E402


def kosu(gun, saat, sonuc_="success", olay="push", durum="completed", kimlik=1):
    """GitHub'ın koşu kaydı biçiminde (saat Türkiye saatiyle verilir, kayıt UTC yazılır)."""
    z = dt.datetime.fromisoformat(f"{gun}T{saat}:00+03:00").astimezone(dt.timezone.utc)
    return {"id": kimlik, "name": "Sınama", "event": olay, "status": durum, "conclusion": sonuc_ if durum == "completed" else None,
            "created_at": z.strftime("%Y-%m-%dT%H:%M:%SZ")}


def sinama_kos(kosular, adim=None, ileti=None, hata=None):
    """kontrol_sinama'yı sahte GitHub yanıtlarıyla çalıştırır → bulgular"""
    istenen = []

    def gh(yol):
        istenen.append(yol)
        if yol.startswith("/actions/workflows/"):
            if hata is not None:
                raise hata
            return {"workflow_runs": kosular}
        if yol.endswith("/jobs"):
            return {"jobs": [{"id": 77, "steps": [{"name": a, "conclusion": s} for a, s in (adim or {}).items()]}]}
        if yol.endswith("/annotations"):
            return [{"annotation_level": "failure", "message": m} for m in (ileti or [])]
        raise AssertionError(yol)

    eski = k.gh
    k.gh = gh
    k.bulgular.clear()
    try:
        k.kontrol_sinama(N)
    finally:
        k.gh = eski
    return [dict(b) for b in k.bulgular], istenen


B, istenen = sinama_kos([kosu("2026-12-06", "01:10"), kosu("2026-12-05", "23:40", "failure", kimlik=2)])
sina(len(B) == 1 and B[0]["duzey"] == "bilgi" and B[0]["baslik"] == "Sınama: son koşu 06.12 01:10 geçti" and istenen == ["/actions/workflows/sinama.yml/runs?per_page=15"],
     "son koşu geçtiyse bilgi (önceki kalmış koşu sorun sayılmaz; iş ayrıntısı istenmez)", str(B) + str(istenen))
B, istenen = sinama_kos([kosu("2026-12-04", "10:00"), kosu("2026-12-06", "22:15", "failure", kimlik=9)],
                        adim={"Kitaplıkları kur": "success", "Sınama takımları": "failure"},
                        ileti=["Kalan takım: faiz, rezerv (30 takımdan 2) — yerelde: python3 kontrol/sina.py faiz rezerv"])
sina(len(B) == 1 and B[0]["duzey"] == "sorun" and B[0]["baslik"] == "Sınama takımı kalmış durumda (son koşu 06.12 22:15)"
     and "Son gönderilen kod değişikliğinden sonra kaldı." in B[0]["ayrinti"] and "Başarısız adım: Sınama takımları" in B[0]["ayrinti"]
     and "Kalan takım: faiz, rezerv" in B[0]["ayrinti"] and "kontrol/sina.py" in B[0]["oneri"] and "/actions/runs/9/jobs" in istenen,
     "son koşu kaldıysa sorun: kalan takımların adı ve başarısız adım ayrıntıda", str(B))
B, _ = sinama_kos([kosu("2026-11-20", "12:00", "failure", kimlik=3)])
sina(len(B) == 1 and B[0]["duzey"] == "sorun" and "20.11" in B[0]["baslik"], "eski de olsa kalmış koşu düzelene kadar sorun (pencereye bakılmaz)", str(B))
B, _ = sinama_kos([kosu("2026-12-07", "06:55", "failure", olay="schedule", kimlik=4)], adim={"Kitaplıkları kur": "failure"})
sina(B[0]["duzey"] == "sorun" and "kitaplığın yeni sürümü" in B[0]["ayrinti"] and "Başarısız adım: Kitaplıkları kur" in B[0]["ayrinti"],
     "haftalık koşuda (kod değişmeden) kaldıysa neden olarak kitaplık sürümü gösterilir", str(B))
B, _ = sinama_kos([kosu("2026-12-07", "09:40", durum="in_progress", kimlik=5), kosu("2026-12-06", "01:10")])
sina(B[0]["duzey"] == "bilgi" and "06.12 01:10" in B[0]["baslik"], "süren koşu sayılmaz; biten son koşuya bakılır", str(B))
B, _ = sinama_kos([kosu("2026-12-07", "09:00", "cancelled", kimlik=6), kosu("2026-12-06", "01:10")])
sina(B[0]["duzey"] == "bilgi", "iptal edilen koşu 'kaldı' sayılmaz", str(B))
B, _ = sinama_kos([kosu("2026-11-27", "09:00")])
sina(len(B) == 1 and B[0]["duzey"] == "uyari" and B[0]["baslik"] == "Sınama 10 gündür çalışmadı (son koşu 27.11.2026)", "on gündür koşu yoksa uyarı (haftalık koşu da gelmemiş)", str(B))
B, _ = sinama_kos([kosu("2026-11-28", "09:00")])
sina(B[0]["duzey"] == "bilgi", "dokuz gün sınırın içinde", str(B))
B, _ = sinama_kos([])
sina(len(B) == 1 and B[0]["duzey"] == "uyari" and "hiç çalışmamış" in B[0]["baslik"], "hiç koşu yoksa uyarı", str(B))
B, _ = sinama_kos([], hata=urllib.error.HTTPError("u", 404, "Not Found", None, None))
sina(len(B) == 1 and B[0]["duzey"] == "uyari" and "bulunamadı" in B[0]["baslik"] and "sinama.yml" in B[0]["ayrinti"], "iş akışı dosyası GitHub'da yoksa (404) açıkça söylenir", str(B))
B, _ = sinama_kos([], hata=urllib.error.HTTPError("u", 403, "rate limit", None, None))
sina(len(B) == 1 and B[0]["duzey"] == "uyari" and "denetlenemedi" in B[0]["baslik"] and "403" in B[0]["ayrinti"], "erişim sınırı (403) → denetlenemedi uyarısı", str(B))
B, _ = sinama_kos([], hata=TimeoutError("zaman aşımı"))
sina(len(B) == 1 and B[0]["duzey"] == "uyari" and "denetlenemedi" in B[0]["baslik"], "ağ hatası → denetlenemedi uyarısı (çökmez)", str(B))
# iş akışı dosyası ile kontrolcünün beklediği ad / dosya adı / komut aynı mı
akis = (KOK / ".github" / "workflows" / k.SINAMA_DOSYA).read_text(encoding="utf-8")
sina(f"\nname: {k.SINAMA_AKISI}\n" in akis and "python kontrol/sina.py" in akis and "fetch-depth: 0" in akis and "secrets." not in akis.split("\nname:")[1],
     "iş akışı dosyası: adı kontrolcüdekiyle aynı, tek komutu çalıştırır, geçmişi alır, hiçbir gizli değer kullanmaz")

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
