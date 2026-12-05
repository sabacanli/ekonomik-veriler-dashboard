#!/usr/bin/env python3
"""hazine_ihale_cek.py 'ya hep ya hiç' sınaması.

Gerçek HMB dosyaları bir kez indirilip kontrol/sinama/veri altına konur; sonra ağ sahtelenir ve arıza senaryoları denenir.
Çıktı dosyası geçici bir klasöre yazılır — depodaki gerçek hazine_ihale_verileri.xlsx'e dokunulmaz.
"""
import contextlib, hashlib, importlib.util, io, json, os, shutil, sys, tempfile, types

from _ortak import KOK as _KOK, KAYIT      # noqa: E402

KOK = str(_KOK)
HZ = KOK + "/hazine ihale "
SCR = str(KAYIT)
sys.path.insert(0, HZ)

spec = importlib.util.spec_from_file_location("hazine_ihale_cek", HZ + "/hazine_ihale_cek.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
gercek_requests = mod.requests

urls = json.load(open(HZ + "/urls.json", encoding="utf-8"))
os.makedirs(SCR + "/hmb", exist_ok=True)
onbellek = {}
for k in mod.IHALE_TURLERI:
    p = SCR + "/hmb/" + urls[k].split("/")[-1]
    if not os.path.exists(p):
        with contextlib.redirect_stdout(io.StringIO()):
            icerik = mod.download_file(urls[k])
        open(p, "wb").write(icerik)
    onbellek[urls[k]] = open(p, "rb").read()
print("kaynak dosyalar:", ", ".join(f"{os.path.getsize(SCR + '/hmb/' + u.split('/')[-1]) // 1024} KB" for u in onbellek))

# main() sonundaki analiz + ödeme adımları bu sınamanın konusu değil (ağa çıkmasınlar)
import hazine_analiz, hazine_odeme
hazine_analiz.write_analysis = lambda f: None
hazine_odeme.write_odeme_sheets = lambda f: None


class Yanit:
    def __init__(self, c, kod=200):
        self.content, self.status_code = c, kod

    def raise_for_status(self):
        if self.status_code >= 400:
            raise gercek_requests.exceptions.HTTPError(f"{self.status_code} sınama")


def kur(plan=None, bozuk=None, http=None, url_sozlugu=None):
    """plan: {dosya adı parçası: kaç kez zaman aşımı}; bozuk: içeriği çöp dönen parça; http: {parça: (kaç kez, kod)}"""
    sayac, uyku, istenen = {}, [], []

    def get(url, timeout=None, **kw):
        istenen.append(url.split("/")[-1].split("-")[0])
        for parca, n in (plan or {}).items():
            if parca in url:
                sayac[parca] = sayac.get(parca, 0) + 1
                if sayac[parca] <= n:
                    raise gercek_requests.exceptions.ReadTimeout("sınama: zaman aşımı")
        for parca, (n, kod) in (http or {}).items():
            if parca in url:
                sayac[parca] = sayac.get(parca, 0) + 1
                if sayac[parca] <= n:
                    return Yanit(b"", kod)
        if bozuk and bozuk in url:
            return Yanit(b"<html><body>503 Service Unavailable</body></html>")
        return Yanit(onbellek[url])

    mod.requests = types.SimpleNamespace(get=get, exceptions=gercek_requests.exceptions)
    mod.time = types.SimpleNamespace(sleep=lambda s: uyku.append(s))
    mod.load_urls = lambda: dict(url_sozlugu if url_sozlugu is not None else urls)
    return sayac, uyku, istenen


def ozet(yol):
    return hashlib.sha256(open(yol, "rb").read()).hexdigest()


def turler(yol):
    import pandas as pd
    d = pd.read_excel(yol, sheet_name="Tüm İhaleler", header=[0, 1])
    return d[d.columns[0]].value_counts().to_dict()


sonuclar = []


def senaryo(ad, beklenen_kod, **kw):
    yama = kw.pop("yama", None)
    klasor = tempfile.mkdtemp(prefix="hz_")
    cikti = klasor + "/hazine_ihale_verileri.xlsx"
    shutil.copy(HZ + "/hazine_ihale_verileri.xlsx", cikti)          # "önceki tam dosya"
    once = ozet(cikti)
    mod.SCRIPT_DIR = klasor
    sayac, uyku, istenen = kur(**kw)
    eski_parse = mod.parse_xls_multi_sheet
    if yama:
        mod.parse_xls_multi_sheet = yama(eski_parse)
    tampon, hatalar = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(tampon), contextlib.redirect_stderr(hatalar):
            kod = mod.main()
    finally:
        mod.parse_xls_multi_sheet = eski_parse
    metin = tampon.getvalue()
    degisti = ozet(cikti) != once
    t = turler(cikti)
    tamam = (kod == beklenen_kod) and (degisti == (beklenen_kod == 0)) and len(t) == 6 and sum(t.values()) == 1648 \
        and (("EKSİK VERİ — dosya YAZILMADI" in metin) == (beklenen_kod == 1))
    sonuclar.append(tamam)
    print(f"{'✔' if tamam else '✘'} {ad}: çıkış {kod} (beklenen {beklenen_kod}) · dosya {'yeniden yazıldı' if degisti else 'DOKUNULMADI'} · "
          f"{len(t)} tür/{sum(t.values())} satır · denemeler {sayac or '-'} · beklemeler {uyku or '-'} · istenen {istenen}")
    for s in metin.splitlines():
        if "EKSİK VERİ" in s or s.strip().startswith("~") or "HATA" in s:
            print("      " + s.strip()[:170])
    shutil.rmtree(klasor, ignore_errors=True)
    return kod, metin, sayac, uyku, istenen


senaryo("A  hepsi iniyor", 0)
k, m, s, u, i = senaryo("B  TÜFE dosyası hiç inmiyor (zaman aşımı)", 1, plan={"TUFEye": 99})
sonuclar.append(s.get("TUFEye") == 3 and u == [5, 10] and "TL" not in i[4:] and len(i) == 6)      # 3 dosya + TÜFE'ye 3 deneme; sonrakiler istenmedi
print("      → TÜFE 3 kez denendi, sonraki dosyalar istenmedi:", sonuclar[-1])
k, m, s, u, i = senaryo("C  TÜFE iki kez düşüp üçüncüde iniyor", 0, plan={"TUFEye": 2})
sonuclar.append(s.get("TUFEye") == 3 and u == [5, 10])
senaryo("D  ilk dosya (TLREF) hiç inmiyor", 1, plan={"TLREFe": 99})
senaryo("E  son dosya (Değişken) hiç inmiyor", 1, plan={"Degisken": 99})
senaryo("F  kira sertifikası adresi yok", 1, url_sozlugu={k: v for k, v in urls.items() if k != "TL Cinsi Kira Sertifikalari"})
senaryo("G  sunucu 200 ile çöp içerik döndürüyor (Sabit)", 1, bozuk="Sabit-Faizli")
senaryo("H  sunucu üç kez HTTP 503 veriyor (Kuponsuz)", 1, http={"Kuponsuz": (99, 503)})
senaryo("I  sunucu bir kez 503 verip düzeliyor (Kuponsuz)", 0, http={"Kuponsuz": (1, 503)})
senaryo("J  dosya iniyor ama içinden kayıt çıkmıyor (TLREF)", 1,
        yama=lambda eski: (lambda c, t: [] if t.startswith("TLREF") else eski(c, t)))

print("\nSONUÇ:", "hepsi geçti" if all(sonuclar) else f"{sonuclar.count(False)} SENARYO KALDI", f"({len(sonuclar)} denetim)")
sys.exit(0 if all(sonuclar) else 1)
