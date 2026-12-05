#!/usr/bin/env python3
"""Takvim önbelleği + düzenleme taraması + sabah kontrolcüsü (takvim) sınaması.
Ağ kullanılmaz; depodaki dosyalara dokunulmaz (geçici klasörler, sahte ağ yanıtları)."""
import contextlib
import datetime as dt
import importlib.util
import io
import json
import shutil
import sys
import tempfile
from pathlib import Path

from _ortak import KOK, KAYIT      # noqa: E402
sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


def yukle(ad, yol):
    spec = importlib.util.spec_from_file_location(ad, yol)
    m = importlib.util.module_from_spec(spec)
    sys.modules[ad] = m
    spec.loader.exec_module(m)
    return m


d = Path(tempfile.mkdtemp(prefix="tk_"))

print("■ 1  ulusal takvim önbelleği yarım listeyle ezilmez")
tu = yukle("takvim_uret_s", KOK / "takvim" / "takvim_uret.py")
gercek = json.loads((KOK / "takvim" / "ulusal_2026.json").read_text(encoding="utf-8"))
tu.HERE = d
onbellek = d / "ulusal_2026.json"


class Yanit:
    def __init__(self, veri, kod=200):
        self.veri, self.kod = veri, kod

    def raise_for_status(self):
        if self.kod != 200:
            raise RuntimeError(f"HTTP {self.kod}")

    def json(self):
        return self.veri


def cek(liste=None, kod=200, hata=None):
    def get(url, headers=None, timeout=None):
        if hata:
            raise hata
        return Yanit({"liste": liste}, kod)
    tu.requests.get = get
    with contextlib.redirect_stdout(io.StringIO()) as c:
        r = tu.ulusal_takvim(2026)
    return r, c.getvalue()


r, c = cek(gercek)
sina(len(r) == len(gercek) and onbellek.exists() and len(json.loads(onbellek.read_text(encoding="utf-8"))) == len(gercek), "tam liste: önbelleğe yazıldı", c)
once = onbellek.read_bytes()
r, c = cek(gercek[: len(gercek) // 3])
sina(len(r) == len(gercek) and onbellek.read_bytes() == once and "yarım liste sayıldı, önbellek korundu" in c, "üçte bir uzunlukta yanıt: önbellek EZİLMEDİ, eldeki kullanıldı", c)
r, c = cek(gercek[: int(len(gercek) * 0.9)])
sina(len(r) == int(len(gercek) * 0.9), "%10 kısalan liste kabul edilir (takvim değişebilir)", c)
onbellek.write_bytes(once)
r, c = cek(gercek + [dict(gercek[0], adi="Yeni Bülten")])
sina(len(r) == len(gercek) + 1, "uzayan liste kabul edilir")
onbellek.write_bytes(once)
r, c = cek(hata=RuntimeError("bağlantı yok"))
sina(len(r) == len(gercek) and onbellek.read_bytes() == once and "çekilemedi" in c, "ağ hatası: önbellek kullanılır (eski davranış)", c)
r, c = cek([])
sina(len(r) == len(gercek) and onbellek.read_bytes() == once, "boş yanıt: önbellek kullanılır (eski davranış)")
tu.HERE = d / "yeni_yil"
tu.HERE.mkdir()
r, c = cek(gercek[:50])
sina(len(r) == 50 and (tu.HERE / "ulusal_2026.json").exists(), "önbellek yokken (yeni yıl) ilk liste ne kadar kısa olursa olsun kabul edilir")

print("\n■ 2  düzenleme taraması: kurum listesi okunamadı / eksik geldi")
sys.path.insert(0, str(KOK / "duzenleme"))
import topla as T          # noqa: E402
import guncelle as GU      # noqa: E402

gercek_dizin = json.loads((KOK / "duzenleme" / "dizin.json").read_text(encoding="utf-8"))
T.DIZIN = d / "dizin.json"
T.HAM, T.METIN = d / "ham", d / "metin"
YIL = [2026]


def bu_yil(kurum):
    return [dict(k) for k in gercek_dizin if k["kurum"] == kurum and (k.get("tarih") or "")[:4] == "2026"]


def tara(tcmb=None, bddk=None, spk=None):
    T.DIZIN.write_text(json.dumps(gercek_dizin, ensure_ascii=False), encoding="utf-8")

    def yap(deger, kurum):
        def f(yillar):
            if isinstance(deger, Exception):
                raise deger
            return bu_yil(kurum) if deger is None else deger
        return f
    T.tcmb_dizin, T.bddk_dizin, T.spk_dizin = yap(tcmb, "TCMB"), yap(bddk, "BDDK"), yap(spk, "SPK")
    with contextlib.redirect_stdout(io.StringIO()):
        return T.calistir(yillar=YIL, yalniz_dizin=True, sessiz=True)


r = tara()
sina(r["kurum_hata"] == {} and r["taranan"] == ["TCMB", "BDDK", "SPK"] and not r["hata"] and not r["yeni"], "olağan tarama: sorun yok, üç kurum tarandı", str(r["kurum_hata"]))
r = tara(spk=RuntimeError("HTTP 503"))
sina(list(r["kurum_hata"]) == ["SPK"] and "liste sayfası okunamadı" in r["kurum_hata"]["SPK"] and any("SPK dizini okunamadı" in h for h in r["hata"]),
     "SPK sayfası yanıt vermedi: kurum_hata'da", str(r["kurum_hata"]))
r = tara(tcmb=[])
sina(list(r["kurum_hata"]) == ["TCMB"] and "'basin' listesinden 0 kayıt geldi" in r["kurum_hata"]["TCMB"], "TCMB sayfası yanıt verdi ama hiç kayıt çıkmadı (desen tutmuyor)", str(r["kurum_hata"]))
bddk_karar_yok = [k for k in bu_yil("BDDK") if k["tur"] != "karar"]
r = tara(bddk=bddk_karar_yok)
sina(list(r["kurum_hata"]) == ["BDDK"] and "'karar' listesinden 0 kayıt" in r["kurum_hata"]["BDDK"], "BDDK'nın dört listesinden biri boş geldi (öbürleri dolu)", str(r["kurum_hata"]))
spk_ilk_sayfa = [k for k in bu_yil("SPK") if k["tur"] == "bulten"] + [k for k in bu_yil("SPK") if k["tur"] == "basin"][:10]
r = tara(spk=spk_ilk_sayfa)
sina(list(r["kurum_hata"]) == ["SPK"] and "'basin' listesinden 10 kayıt geldi" in r["kurum_hata"]["SPK"], "SPK basın duyurularında yalnız ilk sayfa okunmuş (sayfalama kırılmış)", str(r["kurum_hata"]))
yeni_kayit = bu_yil("TCMB") + [{"id": "tcmb-2026-999", "kurum": "TCMB", "tur": "basin", "no": "2026-999", "tarih": None, "baslik": "Sınama", "url": "https://x"}]
r = tara(tcmb=yeni_kayit)
sina(r["kurum_hata"] == {} and r["yeni"] == ["tcmb-2026-999"], "yeni duyuru gelince sorun yok, 'yeni' listesinde", str(r))
sina(not [k for k in gercek_dizin if k["kurum"] == "BDDK" and k["tur"] == "mevzuat_duyuru" and (k.get("tarih") or "")[:4] == "2026"],
     "BDDK 'mevzuat_duyuru' listesinde 2026 kaydı yok → bu liste için beklenti de yok (yanlış alarm vermez)")

print("\n■ 3  tarama sonucu koşu durum kaydına işlenir")
kd = yukle("kosu_durumu_s", KOK / "kontrol" / "kosu_durumu.py")
GERCEK_KOSU = KOK / "site" / "data" / "kosu.json"
gercek_once = GERCEK_KOSU.read_bytes() if GERCEK_KOSU.exists() else None
kayit = d / "kosu.json"
kayit.write_text(json.dumps({"cekim": {"Bütçe": {"ilk": "04.12.2026 08:17", "son": "04.12.2026 08:17", "kosu": 1, "ortam": "bulut", "neden": "x"}},
                             "paket": {}, "kart": {}}, ensure_ascii=False), encoding="utf-8")
# tarama_kaydet depodaki kosu_durumu'nu yükler; DOSYA sabitini geçici dosyaya çevirmek için modülün yüklenişini sararız
gercek_spec = importlib.util.spec_from_file_location


def sahte_spec(ad, yol, *a, **k):
    spec = gercek_spec(ad, yol, *a, **k)
    if ad == "kosu_durumu":
        gercek_exec = spec.loader.exec_module

        def exec_module(m):
            gercek_exec(m)
            m.DOSYA = kayit
            eski_guncelle = m.guncelle
            m.guncelle = lambda bolum, calisan, basarisiz, dosya=None, an=None: eski_guncelle(bolum, calisan, basarisiz, dosya=dosya or kayit, an=an)
        spec.loader.exec_module = exec_module
    return spec


importlib.util.spec_from_file_location = sahte_spec
try:
    with contextlib.redirect_stdout(io.StringIO()) as c:
        GU.tarama_kaydet({"taranan": ["TCMB", "BDDK", "SPK"], "kurum_hata": {"SPK": "liste sayfası okunamadı: RuntimeError: HTTP 503"}})
    K = json.loads(kayit.read_text(encoding="utf-8"))["cekim"]
    sina(sorted(K) == ["Bütçe", "Düzenleme taraması — SPK"] and K["Düzenleme taraması — SPK"]["kosu"] == 1 and "HTTP 503" in K["Düzenleme taraması — SPK"]["neden"],
         "SPK taraması kayıtta; öbür kayıtlara (Bütçe) dokunulmadı", str(K))
    with contextlib.redirect_stdout(io.StringIO()):
        GU.tarama_kaydet({"taranan": ["TCMB", "BDDK", "SPK"], "kurum_hata": {"SPK": "liste sayfası okunamadı: RuntimeError: HTTP 503"}})
    K = json.loads(kayit.read_text(encoding="utf-8"))["cekim"]
    sina(K["Düzenleme taraması — SPK"]["kosu"] == 2, "ikinci koşuda sayaç 2", str(K))
    with contextlib.redirect_stdout(io.StringIO()):
        GU.tarama_kaydet({"taranan": ["TCMB", "BDDK", "SPK"], "kurum_hata": {}})
    K = json.loads(kayit.read_text(encoding="utf-8"))["cekim"]
    sina(sorted(K) == ["Bütçe"], "tarama düzelince kayıt silinir", str(K))
    with contextlib.redirect_stdout(io.StringIO()) as c:
        GU.tarama_kaydet({})
    sina(json.loads(kayit.read_text(encoding="utf-8"))["cekim"] == K, "boş sonuç kayda dokunmaz")
finally:
    importlib.util.spec_from_file_location = gercek_spec
sina((GERCEK_KOSU.read_bytes() if GERCEK_KOSU.exists() else None) == gercek_once, "depodaki kosu.json'a dokunulmadı")

print("\n■ 4  sabah kontrolcüsü: takvim")
sk = yukle("saglik_s", KOK / "kontrol" / "saglik_kontrol.py")
SABIT = json.loads((KOK / "takvim" / "sabit_takvim.json").read_text(encoding="utf-8"))
# yenilemeden önceki dosya (ABD verileri 23.12.2026'da bitiyordu) — a4e4417 sürümündeki takvim/sabit_takvim.json
ESKI_SABIT = json.loads((KAYIT / "sabit_takvim_a4e4417.json").read_text(encoding="utf-8"))
YAYIN = json.loads((KOK / "site" / "data" / "takvim.json").read_text(encoding="utf-8"))


class R:
    def __init__(self, metin, kod=0):
        self.stdout, self.returncode, self.stderr = metin, kod, ""


def denet(n, sabit=SABIT, yayin=YAYIN):
    kayitlar = []
    sk.ekle = lambda duzey, baslik, ayrinti="", oneri="": kayitlar.append((duzey, baslik, ayrinti))

    def git(*a):
        if a[:1] == ("show",) and a[1].endswith("takvim/sabit_takvim.json"):
            return R(json.dumps(sabit, ensure_ascii=False)) if sabit is not None else R("", 128)
        if a[:1] == ("show",) and a[1].endswith("site/data/takvim.json"):
            return R(json.dumps(yayin, ensure_ascii=False)) if yayin is not None else R("", 128)
        return R("", 1)
    sk.git = git
    sk.kontrol_takvim(n)
    return kayitlar


N = dt.datetime(2026, 12, 5, 9, 43, tzinfo=sk.TR)
r = denet(N, sabit=ESKI_SABIT)
sina(len(r) == 1 and r[0][0] == "uyari" and "tükenmek üzere" in r[0][1] and "ABD verileri" in r[0][2] and "23.12.2026" in r[0][2] and "Fed" not in r[0][2] and "PPK" not in r[0][2],
     "yenilemeden önceki dosya: yalnız ABD verileri için uyarı (son kayıt 23.12.2026); PPK, Fed, ECB uyarısı yok", str(r))
r = denet(N)
sina(r == [], "2027 yenilemesinden sonra bugün takvim uyarısı yok", str(r))
r = denet(dt.datetime(2026, 11, 20, 9, 43, tzinfo=sk.TR), sabit=ESKI_SABIT)
sina(r == [], "20 Kasım'da (33 gün önce) henüz uyarı yok", str(r))
r = denet(dt.datetime(2027, 5, 20, 9, 43, tzinfo=sk.TR), yayin={"olaylar": [{"tarih": "2027-05-21", "kategori": "veri"}]})
sina(len(r) == 1 and "TCMB PPK kararı: son kayıt 10.06.2027" in r[0][2] and "ABD verileri" not in r[0][2] and "Fed" not in r[0][2] and "ECB" not in r[0][2],
     "Mayıs 2027: yalnız PPK takvimi tükeniyor (TCMB ikinci yarıyı henüz yayımlamadı)", str(r))
r = denet(dt.datetime(2027, 5, 10, 9, 43, tzinfo=sk.TR), yayin={"olaylar": [{"tarih": "2027-05-11", "kategori": "veri"}]})
sina(r == [], "10 Mayıs 2027'de (31 gün önce) henüz uyarı yok", str(r))
r = denet(dt.datetime(2027, 11, 25, 9, 43, tzinfo=sk.TR), yayin={"olaylar": [{"tarih": "2027-11-26", "kategori": "veri"}]})
sina(len(r) == 1 and "ABD verileri (TÜFE, istihdam, PCE, GSYH): son kayıt 22.12.2027" in r[0][2] and "Fed" not in r[0][2] and "ECB" not in r[0][2],
     "Kasım 2027 sonu: ABD verileri için uyarı (son kayıt 22.12.2027); Fed ve ECB 2028 başına kadar tamam", str(r))
r = denet(N, yayin={"olaylar": [o for o in YAYIN["olaylar"] if o.get("kategori") != "veri"]})
sina(any("hiç resmî veri yayını yok" in x[1] for x in r), "yayındaki takvimde 10 gün içinde 'veri' yoksa uyarı", str(r))
r = denet(N, sabit=None, yayin=None)
sina(r == [], "dosyalar depoda yoksa sessiz (takvim hiç kurulmamış)")
r = denet(N, sabit={"olaylar": "bozuk"})
sina(any("okunamadı" in x[1] for x in r), "bozuk sabit takvim: uyarı", str(r))

shutil.rmtree(d, ignore_errors=True)
print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
