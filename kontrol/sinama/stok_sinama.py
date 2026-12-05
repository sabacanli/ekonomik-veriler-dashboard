#!/usr/bin/env python3
"""tcmb_data.py 'ya hep ya hiç' sınaması.

Gerçek EVDS yanıtı bir kez alınıp kontrol/sinama/veri altına konur (yalnız veri; anahtar saklanmaz); sonra ağ sahtelenir ve arıza
senaryoları denenir. Çıktılar geçici klasöre yazılır — depodaki output/ klasörüne dokunulmaz.
"""
import contextlib, copy, hashlib, importlib.util, io, json, os, shutil, sys, tempfile, time
from pathlib import Path

from _ortak import KOK, KAYIT      # noqa: E402
SCR = KAYIT
YOL = KOK / "tcmb haftalık stok" / "tcmb_data.py"
GERCEK_CIKTI = KOK / "tcmb haftalık stok" / "output"
import requests as gercek_requests      # noqa: E402

spec = importlib.util.spec_from_file_location("tcmb_data", YOL)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

ONBELLEK = SCR / "evds_stok_items.json"
if not ONBELLEK.exists():
    key = os.environ.get("EVDS_API_KEY", "")
    assert key, "EVDS_API_KEY ortamda yok"
    from datetime import datetime
    url = (f"https://evds3.tcmb.gov.tr/igmevdsms-dis/series={'-'.join(mod.ALL_CODES)}"
           f"&startDate=01-01-2010&endDate={datetime.now().strftime('%d-%m-%Y')}&type=json")
    r = gercek_requests.get(url, headers={"key": key, "User-Agent": "Mozilla/5.0", "Accept": "application/json"}, timeout=60)
    r.raise_for_status()
    ONBELLEK.write_text(json.dumps(r.json()["items"]), encoding="utf-8")
ITEMS = json.loads(ONBELLEK.read_text(encoding="utf-8"))
print(f"gerçek yanıt: {len(ITEMS)} kayıt, son {ITEMS[-1].get('Tarih')}")

VERI = ["raw_Hisse_Stok.csv", "raw_DIBS_Stok.csv", "raw_Hisse_Degisim.csv", "raw_DIBS_Degisim.csv", "hareket.xlsx"]
sonuc = []


class Yanit:
    def __init__(self, govde, kod=200):
        self._g, self.status_code = govde, kod

    def raise_for_status(self):
        if self.status_code >= 400:
            raise gercek_requests.exceptions.HTTPError(f"{self.status_code} sınama")

    def json(self):
        if isinstance(self._g, Exception):
            raise self._g
        return self._g


def ozet(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest() if Path(p).exists() else None


def xlsx_icerik(p):
    import pandas as pd
    return pd.read_excel(p, sheet_name="Haftalik").round(6).to_csv(index=False)


def senaryo(ad, beklenen_kod, yanitlar=None, items=None, grafik_bozuk=False, ek=None):
    """yanitlar: sırayla dönecek Yanit/Exception listesi (sonuncusu yinelenir); items: tek başarılı yanıtın kayıtları"""
    d = Path(tempfile.mkdtemp(prefix="stok_"))
    for f in VERI:
        shutil.copy(GERCEK_CIKTI / f, d / f)
    once = {f: ozet(d / f) for f in VERI}
    once_x = xlsx_icerik(d / "hareket.xlsx")
    plan = list(yanitlar) if yanitlar is not None else [Yanit({"items": ITEMS if items is None else items})]
    sayac, uyku = [0], []

    def get(url, headers=None, timeout=None, **kw):
        assert "key" not in url.lower().split("series=")[0], "anahtar adres satırında olmamalı"
        i = min(sayac[0], len(plan) - 1)
        sayac[0] += 1
        y = plan[i]
        if isinstance(y, Exception):
            raise y
        return y

    eski = (gercek_requests.get, time.sleep, mod.OUTPUT_DIR, mod.make_histogram)
    gercek_requests.get, time.sleep, mod.OUTPUT_DIR = get, (lambda s: uyku.append(s)), d
    if grafik_bozuk:
        mod.make_histogram = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("sınama: grafik"))
    tampon, kod = io.StringIO(), 0
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(tampon):
            try:
                mod.run()
            except Exception as e:      # __main__ bloğunun yaptığı: hata → çıkış 1
                print(f"HATA: {type(e).__name__}: {e}")
                kod = 1
    finally:
        gercek_requests.get, time.sleep, mod.OUTPUT_DIR, mod.make_histogram = eski
    metin = tampon.getvalue()
    degisen = [f for f in VERI if ozet(d / f) != once[f]]
    ayni_icerik = xlsx_icerik(d / "hareket.xlsx") == once_x
    if beklenen_kod == 1:
        tamam = kod == 1 and not degisen
    else:
        tamam = kod == 0 and (ek(d, metin) if ek else True)
    sonuc.append(tamam)
    print(f"{'✔' if tamam else '✘'} {ad}: çıkış {kod} (beklenen {beklenen_kod}) · değişen dosya: {degisen or 'yok'} · istek {sayac[0]} · bekleme {uyku or '-'}"
          + (f" · hareket içeriği {'aynı' if ayni_icerik else 'FARKLI'}" if kod == 0 else ""))
    for s in metin.splitlines():
        if s.startswith("HATA") or "UYARI" in s:
            print("      " + s.strip()[:200])
    shutil.rmtree(d, ignore_errors=True)
    return kod, metin, sayac[0], uyku, ayni_icerik


def kopya():
    return copy.deepcopy(ITEMS)


ZA = gercek_requests.exceptions.ReadTimeout("sınama: zaman aşımı")
TAM = Yanit({"items": ITEMS})

k, m, n, u, ayni = senaryo("A  olağan koşu", 0)
sonuc.append(ayni and n == 1); print("      → içerik depodakiyle aynı, tek istek:", sonuc[-1])
k, m, n, u, _ = senaryo("B  üç denemede de zaman aşımı", 1, yanitlar=[ZA])
sonuc.append(n == 3 and u == [5, 10]); print("      → 3 deneme, 5 ve 10 sn bekleme:", sonuc[-1])
k, m, n, u, ayni = senaryo("C  iki zaman aşımı, üçüncüde geliyor", 0, yanitlar=[ZA, ZA, TAM])
sonuc.append(n == 3 and ayni)
senaryo("D  sunucu hep HTTP 500", 1, yanitlar=[Yanit({}, 500)])
senaryo("E  200 ama kayıt listesi boş", 1, yanitlar=[Yanit({"items": []})])
senaryo("F  200 ama 'items' alanı yok", 1, yanitlar=[Yanit({"hata": "x"})])
senaryo("G  200 ama gövde JSON değil", 1, yanitlar=[Yanit(ValueError("Expecting value"))])

x = kopya()
for it in x:
    it.pop("TP_MKNETHAR_M2", None)
senaryo("H  DİBS stok serisi (M2) hiç gelmiyor", 1, items=x)
x = kopya(); x[-1]["TP_MKNETHAR_M12"] = None
senaryo("I  son haftada ÖST akımı (M12) boş", 1, items=x)
x = kopya(); x[-1]["TP_MKNETHAR_M1"] = ""
senaryo("J  son haftada hisse stoku (M1) boş — stok bir hafta geride", 1, items=x)
x = kopya(); x[-3]["TP_MKNETHAR_M25"] = None
senaryo("K  üç hafta önce banka eurobondu (M25) boş", 1, items=x)
x = kopya()
for it in x:
    it["Tarih"] = "-".join(reversed(it["Tarih"].split("-")))          # GG-AA-YYYY → YYYY-AA-GG
senaryo("L  tarih biçimi değişmiş (hiçbir satır çözülemiyor)", 1, items=x)
x = kopya(); x[-1]["TP_MKNETHAR_M8"] = "yok"
senaryo("M  son haftada DİBS akımı sayı değil", 1, items=x)
x = kopya(); x[20]["TP_MKNETHAR_M26"] = None
k, m, n, u, ayni = senaryo("N  beş yıl önceki bir haftada tek bileşen boş (eski boşluk serbest)", 0, items=x)
k, m, n, u, ayni = senaryo("O  grafik üretimi hata veriyor (veri dosyaları etkilenmez)", 0, grafik_bozuk=True,
                           ek=lambda d, metin: "grafik uretilemedi" in metin)
sonuc.append(ayni)
x = kopya()[:-1]
k, m, n, u, ayni = senaryo("P  kaynak bir hafta geride (son hafta henüz yayımlanmamış) — olağan, yazılır", 0, items=x)
sonuc.append(not ayni)

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
