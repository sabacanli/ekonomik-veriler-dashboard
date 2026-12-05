#!/usr/bin/env python3
"""Analiz yazısı üreticisinin (analiz/uret.py) yerel sınaması — ANAHTARSIZ ve ÜCRETSİZ.

Yerelde Claude API anahtarı yoktur; gerçek model yalnız bulutta çalışır. Bu sınama, Claude'un akışlı (SSE) yanıtını taklit eden
yerel bir sunucuya karşı üç şeyi dener:
  1. model çağrısı   — akışlı istek, yedek (fallback) reddedilirse yedeksiz çağrı, yarıda kopan bağlantı, uzunluk sınırında
                       kesilme, geri çevirme, harcama tavanı
  2. baştan sona akış — plan → yazı → rakam denetimi → editör → dosyalar; yanlış rakam, uydurma tarih, ters yön, bozuk biçim,
                       hazır taslak (güncel / eskimiş)
  3. editör sınaması  — --editor-sina hiçbir yayım dosyasına dokunmaz
  4. geri çekme        — derle.py --geri-cek yazıyı, görsellerini ve kaynağını siler; dizini yeniler
  5. e-posta           — sahte Resend sunucusuyla: deneme → yayın (saatine zamanlama) → durdurma; önizleme; özel gün ve duyuru

Deponun YALITILMIŞ bir kopyasında çalışır (geçici klasör); gerçek depoya, siteye ve e-postaya dokunmaz.
Sınama yazısı güncel veriden üretilir; veri değiştikçe eskimez.

Kullanım:   python3 kontrol/analiz_sinama/sina.py        (analiz/uret.py ya da analiz/derle.py değişince çalıştır)
Bulutla aynı kütüphane sürümüyle denemek için:  python3 -m venv /tmp/v && /tmp/v/bin/pip install anthropic requests && /tmp/v/bin/python kontrol/analiz_sinama/sina.py
"""
import copy, datetime as dt, hashlib, json, os, shutil, sys, tempfile

BURASI = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(BURASI))
sys.path.insert(0, BURASI)
import sahte_sunucu as S        # noqa: E402

sunucu, adres = S.baslat()
os.environ.update(ANTHROPIC_API_KEY="sahte-anahtar", ANTHROPIC_BASE_URL=adres, ANALIZ_BEKLE="0.2")
for k in ("GITHUB_ACTIONS", "ANALIZ_KIP", "ANALIZ_USD_SINIR", "ANALIZ_MODEL"):
    os.environ.pop(k, None)
GECICI = os.path.realpath(tempfile.mkdtemp(prefix="analiz-sinama-"))
KOPYA = os.path.join(GECICI, "depo")
gecen = kalan = 0


def say(tamam, ad, ek=""):
    global gecen, kalan
    gecen += bool(tamam); kalan += (not tamam)
    print(f"  {'✓' if tamam else '✗ BAŞARISIZ'} {ad}" + (f"\n      {ek}" if ek and not tamam else ""))


def kopya_kur():
    """Temiz kopya: yayımlanmış yazılar ve kayıtlar silinir (yoksa "zaten yayımlanmış" der, model çağrılmaz)."""
    shutil.rmtree(KOPYA, ignore_errors=True)
    shutil.copytree(os.path.join(REPO, "analiz"), os.path.join(KOPYA, "analiz"), ignore=shutil.ignore_patterns("__pycache__", "yazilar", "durum.json", "kullanim.json"))
    shutil.copytree(os.path.join(REPO, "site", "data"), os.path.join(KOPYA, "site", "data"), ignore=shutil.ignore_patterns("analiz", "analiz.json"))
    shutil.copytree(os.path.join(REPO, "haberler"), os.path.join(KOPYA, "haberler"), ignore=shutil.ignore_patterns("__pycache__", "abone_durum.json"))
    os.makedirs(os.path.join(KOPYA, "analiz", "yazilar"))


def modulleri_yukle():
    for m in [m for m in sys.modules if m in ("uret", "derle")]:
        del sys.modules[m]
    sys.path.insert(0, os.path.join(KOPYA, "analiz"))
    import uret as U
    sys.path.pop(0)
    assert str(U.DIZIN).startswith(GECICI), U.DIZIN
    return U


def ornek_yazi(D):
    """Güncel veriden üretilen sınama yazısı (modelin vereceği biçimde): rakamları her zaman veriyle tutar."""
    sids = [s for s in ("politika", "aofm", "usdtry", "rezerv_brut") if s in D.katalog()]
    adlar = ["Birinci seri", "İkinci seri", "Üçüncü seri", "Dördüncü seri"]
    dolgu = "Bu paragraf yalnız sınama içindir ve uzunluk şartını karşılamak üzere yazılmıştır. " * 5
    olgular, bloklar = {}, [{"tip": "h", "metin": "Sınama başlığı"}]
    for i, sid in enumerate(sids):
        s = D.seri_oku(sid)
        olgular[f"son{i}"] = {"seri": sid, "son": True, "beklenen": s[-1][1], "ondalik": 2}
        olgular[f"onc{i}"] = {"seri": sid, "son": True, "onceki": 5, "beklenen": s[-6][1], "ondalik": 2}
        bloklar.append({"tip": "p", "metin": f"{adlar[i]} {{son{i}:tarih}} itibarıyla {{son{i}}} düzeyinde; daha önce {{onc{i}}} idi. " + dolgu})
    s0 = D.seri_oku(sids[2])
    olgular["fark"] = {"hesap": "son2 - onc2", "beklenen": s0[-1][1] - s0[-6][1], "ondalik": 2}
    bloklar += [{"tip": "p", "metin": "Aradaki fark {fark:+} oldu; değer {fark:yon2}. " + dolgu},
                {"tip": "grafik", "baslik": "Sınama grafiği", "aciklama": "birim · günlük", "cizim": "cizgi", "seriler": [{"seri": sids[0], "ad": "Seri"}]}]
    yon = "geriledi" if s0[-1][1] > s0[-6][1] else "yükseldi"            # verinin TERSİ olan yön sözcüğü
    return ({"kisa_ad": "akis-sinamasi", "baslik": "Sınama yazısı", "spot": "Bu bir sınama yazısıdır; yayımlanmaz.", "olgular": olgular,
             "bloklar": bloklar, "kaynaklar": [{"ad": "Ekordion", "url": "https://ekordion.com.tr"}]},
            f"Üçüncü seri {{onc2}} düzeyinden {{son2}} düzeyine {yon}.")


# ── 1) model çağrısı ────────────────────────────────────────────────────────────────────────────────────────────────
print("1) Model çağrısı")
kopya_kur()
U = modulleri_yukle()
import anthropic                 # noqa: E402
print(f"   anthropic {anthropic.__version__} · yazım sınırı {U.YAZI_AZAMI} · kısa çağrı sınırı {U.KISA_AZAMI} · harcama tavanı {U.USD_SINIR} USD")
SEMA = {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"], "additionalProperties": False}


def cagir(senaryo, yeniden=0, pahali=False, **kw):
    S.KARAR[0] = None; S.SENARYO[:] = senaryo; S.GELEN.clear()
    m = U.Model(); m.client = anthropic.Anthropic(timeout=20.0, max_retries=yeniden)
    if pahali:
        m.girdi = 10_000_000
    try:
        return ("metin", m.sor("sistem", [{"role": "user", "content": "deneme"}], **kw)), m, list(S.GELEN)
    except Exception as e:
        return ("hata", type(e).__name__), m, list(S.GELEN)


s, m, g = cagir([("ok", '{"a": 1}')], sema=SEMA, efor="medium")
say(s == ("metin", '{"a": 1}') and (m.cagri, m.girdi, m.cikti) == (1, 1000, 500), "olağan yanıt; belirteç sayacı", str(s))
say("server-side-fallback-2026-07-01" in (g[0]["beta"] or "") and g[0]["fallbacks"] == "default" and g[0]["stream"] is True
    and g[0]["max_tokens"] == U.KISA_AZAMI and g[0]["efor"] == "medium" and g[0]["sema"], "istek akışlı, yedekli, şemalı", str(g[0]))
s, m, g = cagir([("400",), ("ok", "merhaba")])
say(s == ("metin", "merhaba") and len(g) == 2 and g[1]["fallbacks"] is None and g[1]["beta"] is None and g[1]["stream"] is True, "yedek reddedilirse yedeksiz çağrı", str(s))
for ad, ilk in (("bağlantı ortada koptu", "kop"), ("akışta sunucu hatası", "sse_hata"), ("bitiş bilgisi gelmedi", "bitissiz")):
    s, m, g = cagir([(ilk,), ("ok", "tam yanıt")])
    say(s == ("metin", "tam yanıt") and len(g) == 2 and m.cagri == 1, f"{ad} → bir kez yeniden denenir", str(s))
s, m, g = cagir([("kop",), ("kop",)])
say(s[0] == "hata" and s[1] not in ("Durdur", "Kesildi") and len(g) == 2, "iki kez koparsa hata yükselir", str(s))
s, m, g = cagir([("529",), ("ok", "tam yanıt")], yeniden=2)
say(s == ("metin", "tam yanıt"), "sunucu yoğunsa (529) kütüphane yeniden dener", str(s))
s, m, g = cagir([("ok", "kesik", "max_tokens")], azami=U.YAZI_AZAMI)
say(s == ("hata", "Kesildi") and g[0]["max_tokens"] == U.YAZI_AZAMI, "uzunluk sınırında kesilme → Kesildi", str(s))
s, m, g = cagir([("ok", "", "refusal")])
say(s == ("hata", "Durdur"), "model geri çevirirse → Durdur", str(s))
s, m, g = cagir([], pahali=True)
say(s == ("hata", "Durdur") and not g, "harcama tavanı aşılınca çağrı yapılmaz", str(s))

# ── 2) baştan sona akış ─────────────────────────────────────────────────────────────────────────────────────────────
print("2) Baştan sona akış")
YAZI, TERS_YON = ornek_yazi(U.D)
bugun = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date()
CUMA = bugun + dt.timedelta(days=(4 - bugun.weekday()) % 7 or 7)
PLAN = {"konu": "Sınama konusu", "bulgu": "Sınama bulgusu", "gerekce": "sınama", "seriler": sorted({o["seri"] for o in YAZI["olgular"].values() if "seri" in o})}
TASLAK_ID = f"{CUMA.isoformat()}-sinama-taslagi"


def ile(**degisiklik):
    y = copy.deepcopy(YAZI)
    for k, v in degisiklik.items():
        if k == "ek_paragraf":
            y["bloklar"].insert(1, {"tip": "p", "metin": v})
        else:
            y["olgular"][k].update(v)
    return y


def taslak_yaz(bozuk=False):
    t = {"id": TASLAK_ID, "tur": "hafta-sonu", "tarih": CUMA.isoformat(), **{k: copy.deepcopy(YAZI[k]) for k in ("baslik", "spot", "olgular", "bloklar", "kaynaklar")}}
    if bozuk:
        t["olgular"]["son2"]["beklenen"] += 5
    json.dump(t, open(os.path.join(KOPYA, "analiz", "yazilar", TASLAK_ID + ".json"), "w", encoding="utf-8"), ensure_ascii=False)


def kos(ad, argv, yazim_sirasi, bekle, editor=None, once=None, sinir=None):
    global U
    kopya_kur()
    if once:
        once()
    os.environ.pop("ANALIZ_USD_SINIR", None)
    if sinir:
        os.environ["ANALIZ_USD_SINIR"] = sinir
    yazim, ed, sayac = list(yazim_sirasi), list(editor or []), {"plan": 0, "yazim": 0, "editor": 0}

    def karar(g):
        sema = ((g.get("output_config") or {}).get("format") or {}).get("schema", {}).get("properties", {})
        if "konu" in sema:
            sayac["plan"] += 1; return ("ok", json.dumps(PLAN, ensure_ascii=False), "end_turn", {"girdi": 30000, "cikti": 900})
        if "uygun" in sema:
            sayac["editor"] += 1; return ("ok", json.dumps(ed.pop(0) if ed else {"uygun": True, "sorunlar": []}, ensure_ascii=False), "end_turn", {"girdi": 32000, "cikti": 700})
        sayac["yazim"] += 1
        e = yazim.pop(0)
        return e if isinstance(e, tuple) else ("ok", "```json\n" + json.dumps(e, ensure_ascii=False) + "\n```", "end_turn", {"girdi": 36000, "cikti": 12000})
    S.KARAR[0] = karar; S.GELEN.clear()
    U = modulleri_yukle()
    sys.argv = ["uret.py"] + argv
    eski_out, eski_err = sys.stdout, sys.stderr
    sys.stdout = sys.stderr = open(os.devnull, "w")
    try:
        kod = U.main()
    finally:
        sys.stdout, sys.stderr = eski_out, eski_err
    d = json.load(open(os.path.join(KOPYA, "analiz", "durum.json"), encoding="utf-8"))["son"]
    cikti = os.path.join(KOPYA, "site", "data", "analiz")
    y = sorted(f for f in os.listdir(cikti) if f.endswith(".json")) if os.path.isdir(cikti) else []
    say(bekle(kod, d, sayac, y), ad, f"kod {kod} · {d.get('sonuc')} · {str(d.get('neden', d.get('id', '')))[:150]} · çağrılar {sayac} · sitede {y}")


G = ["--gun", bugun.isoformat(), "--tur", "haftanin-analizi"]
YAYIN = f"{bugun.isoformat()}-akis-sinamasi.json"
tamam = lambda yazim, editor=1: (lambda k, d, s, y: k == 0 and d["sonuc"] == "yayimlandi" and s["yazim"] == yazim and s["editor"] == editor and y == [YAYIN])
kos("olağan: plan → yazı → editör", G, [YAZI], lambda k, d, s, y: tamam(1)(k, d, s, y) and s["plan"] == 1 and d["rakam"] == len(YAZI["olgular"]))
kos("ilk yazım uzunluk sınırında kesildi → ikinci yazım", G, [("ok", '{"baslik": "yarım', "max_tokens", {"girdi": 36000, "cikti": 40000}), YAZI], tamam(2))
kos("yanlış rakam → geri çevrilir → düzeltilmiş yazı", G, [ile(son2={"beklenen": YAZI["olgular"]["son2"]["beklenen"] + 7}), YAZI], tamam(2))
kos("hep yanlış rakam → yayımlanmaz", G, [ile(son2={"beklenen": YAZI["olgular"]["son2"]["beklenen"] + 7})] * 4,
    lambda k, d, s, y: k == 1 and d["sonuc"] == "uretilemedi" and not y and s["editor"] == 0 and s["yazim"] == 4)
kos("elle yazılmış rakam → geri çevrilir", G, [ile(ek_paragraf="Kur 45,3 düzeyine çıktı."), YAZI], tamam(2))
kos("bağlamda olmayan olay tarihi → geri çevrilir", G, [ile(ek_paragraf="Karar 13 Mart 2019 günü alınmıştı."), YAZI], tamam(2))
kos("ters yön (… düzeyinden … düzeyine) → geri çevrilir", G, [ile(ek_paragraf=TERS_YON), YAZI], tamam(2))
kos("'beklenen' sayı yerine metin → düzelttirilir", G, [ile(son2={"beklenen": "12,3"}), YAZI], tamam(2))
kos("bozuk hesap ifadesi → düzelttirilir", G, [ile(fark={"hesap": "son2 - onc2 -"}), YAZI], tamam(2))
kos("yayımlanamayan ibare → geri çevrilir", G, [ile(ek_paragraf="Bu paragrafta HSBC adı geçiyor."), YAZI], tamam(2))
kos("editör bir kez geri çevirdi → düzeltme → uygun", G, [YAZI, YAZI], tamam(2, 2), editor=[{"uygun": False, "sorunlar": ["yanlış okuma"]}, {"uygun": True, "sorunlar": []}])
kos("editör iki kez geri çevirdi → üçüncü okumada uygun", G, [YAZI, YAZI, YAZI], tamam(3, 3),
    editor=[{"uygun": False, "sorunlar": ["yanlış okuma"]}] * 2 + [{"uygun": True, "sorunlar": []}])
kos("editör üç kez geri çevirdi → yayımlanmaz", G, [YAZI, YAZI, YAZI], lambda k, d, s, y: k == 1 and d["sonuc"] == "uretilemedi" and not y and s["editor"] == 3,
    editor=[{"uygun": False, "sorunlar": ["kesin nedensellik"]}] * 3)
kos("bağlantı ortada koptu → yeniden denendi", G, [("kop",), YAZI], tamam(2))
# neden metni kitaplık sürümüne göre değişir: eski anthropic kopan akışı ham ağ hatası olarak verir ("beklenmeyen hata"),
# yenisi APIConnectionError'a sarar ("Claude API hatası"). İkisinde de sonuç aynı olmalı: yazı yok, neden yazılı.
kos("hep kopuyor → neden durum.json'a yazılır", G, [("kop",), ("kop",)],
    lambda k, d, s, y: k == 1 and d["sonuc"] == "uretilemedi" and ("beklenmeyen hata" in d["neden"] or "Claude API hatası" in d["neden"]) and not y)
kos("harcama tavanı düşük → koşu durur", G, [ile(son2={"beklenen": YAZI["olgular"]["son2"]["beklenen"] + 7})] * 4,
    lambda k, d, s, y: k == 1 and "harcama tavanı" in d["neden"] and s["yazim"] <= 2, sinir="0.5")
kos("hazır taslak güncel → yalnız editör çağrısı", ["--gun", CUMA.isoformat()], [],
    lambda k, d, s, y: k == 0 and d["sonuc"] == "yayimlandi" and s == {"plan": 0, "yazim": 0, "editor": 1} and y == [TASLAK_ID + ".json"], once=taslak_yaz)
kos("hazır taslak eskimiş → model günceller, kimlik korunur", ["--gun", CUMA.isoformat()], [YAZI],
    lambda k, d, s, y: k == 0 and d["sonuc"] == "yayimlandi" and s == {"plan": 0, "yazim": 1, "editor": 1} and y == [TASLAK_ID + ".json"], once=lambda: taslak_yaz(bozuk=True))

# ── 3) editör sınaması ──────────────────────────────────────────────────────────────────────────────────────────────
print("3) Editör sınaması (--editor-sina)")
kopya_kur(); taslak_yaz()


def ozet(kok):
    h = hashlib.sha256()
    for d_, _, fs in sorted(os.walk(kok)):
        for f in sorted(fs):
            h.update(f.encode()); h.update(open(os.path.join(d_, f), "rb").read())
    return h.hexdigest()


once = ozet(os.path.join(KOPYA, "site")), ozet(os.path.join(KOPYA, "analiz", "yazilar"))
gelen = []
S.KARAR[0] = lambda g: (gelen.append(g), ("ok", json.dumps({"uygun": False, "sorunlar": ["yanlış okuma: sınama"]}, ensure_ascii=False), "end_turn", {"girdi": 34000, "cikti": 2500}))[1]
U = modulleri_yukle()
sys.argv = ["uret.py", "--editor-sina", f"{TASLAK_ID},olmayan-yazi"]
eski = sys.stdout; sys.stdout = open(os.devnull, "w")
try:
    kod = U.main()
finally:
    sys.stdout = eski
d = json.load(open(os.path.join(KOPYA, "analiz", "durum.json"), encoding="utf-8"))
son = d["editor_sinama"][-1]["sonuclar"]
say(len(son) == 2 and son[0].get("uygun") is False and "hata" in son[1] and kod == 1, "sonuçlar durum.json'a yazıldı (olmayan yazı hata olarak)", str(son)[:200])
say(once == (ozet(os.path.join(KOPYA, "site")), ozet(os.path.join(KOPYA, "analiz", "yazilar"))), "yayım dosyaları ve kaynak yazılar değişmedi")
g0 = gelen[0]
say("Göstergeleri doğru oku" in g0["system"][0]["text"] and "YAZIDA KULLANILAN SERİLERİN GEÇMİŞİ" in g0["messages"][0]["content"]
    and g0["output_config"]["effort"] == "high" and "format" in g0["output_config"], "editöre okuma kuralları ve seri geçmişi gidiyor; efor yüksek, şemalı")

# ── 4) geri çekme ───────────────────────────────────────────────────────────────────────────────────────────────────
print("4) Yazıyı siteden geri çekme (derle.py --geri-cek)")
kopya_kur()
S.KARAR[0] = lambda g: (("ok", json.dumps(PLAN, ensure_ascii=False)) if "konu" in json.dumps(g.get("output_config", {})) else
                        ("ok", json.dumps({"uygun": True, "sorunlar": []})) if "uygun" in json.dumps(g.get("output_config", {})) else
                        ("ok", json.dumps(YAZI, ensure_ascii=False)))
U = modulleri_yukle()
sys.argv = ["uret.py"] + G
eski = sys.stdout; sys.stdout = open(os.devnull, "w")
try:
    U.main()
finally:
    sys.stdout = eski
kid = YAYIN[:-5]
cikti, kaynak_dosya = os.path.join(KOPYA, "site", "data", "analiz"), os.path.join(KOPYA, "analiz", "yazilar", kid + ".json")
open(os.path.join(cikti, kid + "-g1.png"), "wb").write(b"png")
say(os.path.exists(os.path.join(cikti, kid + ".json")) and os.path.exists(kaynak_dosya) and len(U.son_yazilar()) == 1 and "Sınama yazısı" in U.son_yazilar()[0],
    "önce: yazı sitede, kaynağı duruyor, 'son yazılar'da görünüyor")
silinen, n = U.D.geri_cek(kid, "sınama")
d = json.load(open(os.path.join(KOPYA, "analiz", "durum.json"), encoding="utf-8"))
dizin = json.load(open(os.path.join(KOPYA, "site", "data", "analiz.json"), encoding="utf-8"))
say(len(silinen) == 3 and n == 0 and not os.listdir(cikti) and not os.path.exists(kaynak_dosya), "çıktı, görsel ve kaynak silindi", str(silinen))
say(dizin["yazilar"] == [] and d["geri_cekilen"][-1]["id"] == kid and d["kosular"], "dizin boşaldı; durum.json'a not düştü, eski kayıtlar duruyor")
say(U.son_yazilar() == [], "geri çekilen yazı artık 'son yazılar'da sayılmıyor")
try:
    U.D.geri_cek(kid); say(False, "olmayan yazı hata vermeli")
except U.D.Hata:
    say(True, "olmayan yazıda hata veriyor")
try:
    U.D.geri_cek("../../x"); say(False, "geçersiz kimlik hata vermeli")
except U.D.Hata:
    say(True, "geçersiz kimlik reddediliyor")

# ── 5) e-posta: deneme → yayın (zamanlama) → durdurma ───────────────────────────────────────────────────────────────
print("5) E-posta: deneme, zamanlama, önizleme, durdurma (sahte Resend sunucusu)")
import threading                                                  # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer   # noqa: E402
POSTA, IPTAL, ANAHTARLAR, IPTAL_KODU, ORAN_HATASI = [], [], {}, [200], [0]


class R(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        govde = self.rfile.read(int(self.headers.get("content-length", 0)) or 0)
        if self.path.endswith("/cancel"):
            IPTAL.append(self.path.split("/")[-2]); kod, yanit = IPTAL_KODU[0], {"object": "email", "id": self.path.split("/")[-2]}
        else:
            iz, veri = self.headers.get("Idempotency-Key"), json.loads(govde)
            if ORAN_HATASI[0] > 0:                                 # geçici hata: oran sınırı
                ORAN_HATASI[0] -= 1; kod, yanit = 429, {"name": "rate_limit_exceeded"}
            elif iz in ANAHTARLAR and ANAHTARLAR[iz][0] != veri:
                kod, yanit = 409, {"name": "invalid_idempotent_request"}
            elif iz in ANAHTARLAR:
                kod, yanit = 200, {"id": ANAHTARLAR[iz][1]}
            else:
                eid = f"eposta-{len(ANAHTARLAR) + 1:03d}"; ANAHTARLAR[iz] = (veri, eid); POSTA.append({**veri, "_iz": iz, "_yetki": self.headers.get("Authorization")}); kod, yanit = 200, {"id": eid}
        b = json.dumps(yanit).encode()
        self.send_response(kod); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)


rs = ThreadingHTTPServer(("127.0.0.1", 0), R); threading.Thread(target=rs.serve_forever, daemon=True).start()
os.environ.update(RESEND_URL=f"http://127.0.0.1:{rs.server_address[1]}", RESEND_API_KEY="sahte-resend", BULTEN_ALICILAR="bir@ornek.test, iki@ornek.test; uc@ornek.test")
os.environ.pop("BULTEN_GONDEREN", None); os.environ.pop("BULTEN_YANIT", None)
simdi = dt.datetime.now(dt.timezone(dt.timedelta(hours=3)))
try:
    import matplotlib      # noqa: F401
    gorsel = True
except ImportError:
    gorsel = False
if True:
    # Özel gün olarak kullanılan gün: yarından başlayarak, olağan yazı günü OLMAYAN ilk gün. Olağan günde o günün kendi türü
    # geçerlidir (uret.py); "yarın" Cuma'ya denk gelince Hafta Sonu Okuması üretiliyor, aşağıdaki "Haftanın Analizi"
    # beklentileri tutmuyordu — sınama Perşembe ve Cuma günleri kalıyordu (06.12.2026'da saat ileri alınarak bulundu).
    OLAGAN = {v["gun"] for v in json.load(open(os.path.join(REPO, "analiz", "ayar.json"), encoding="utf-8"))["turler"].values()}
    YARIN = next(g for g in (bugun + dt.timedelta(days=k) for k in range(1, 8)) if g.isoweekday() not in OLAGAN)
    ILERI = "12:00"
    BEKLENEN_UTC = f"{YARIN.isoformat()}T09:00:00.000Z"

    def ortam(kip, saat, gunu=None):
        """Temiz kopya + ayar (özel gün: yarın ya da verilen gün) + sahte modelle üretilmiş yazı → (eposta modülü, yazı kimliği, ayar)"""
        gunu = gunu or YARIN
        global U
        kopya_kur(); POSTA.clear(); IPTAL.clear(); ANAHTARLAR.clear(); IPTAL_KODU[0] = 200
        ayp = os.path.join(KOPYA, "analiz", "ayar.json")
        ay = json.load(open(ayp, encoding="utf-8")); ay["kip"] = kip
        # gün olağan bir yazı günüyse ("bugün" senaryosu Pazartesi ya da Cuma çalışırsa) özel kayıt o günün KENDİ türüyle yazılır;
        # başka türle yazılsa uret.py onu yok sayar ve saat ayardan değil olağan saatten gelirdi
        tur_ = next((t_ for t_, v in ay["turler"].items() if v["gun"] == gunu.isoweekday()), "haftanin-analizi")
        ay["ozel"] = [{"tarih": gunu.isoformat(), "tur": tur_, "saat": saat, "not": "DUYURU: bundan sonra Pazartesi & Cuma <yazı>"}]
        json.dump(ay, open(ayp, "w", encoding="utf-8"), ensure_ascii=False)
        S.KARAR[0] = lambda g: (("ok", json.dumps(PLAN, ensure_ascii=False)) if "konu" in json.dumps(g.get("output_config", {})) else
                                ("ok", json.dumps({"uygun": True, "sorunlar": []})) if "uygun" in json.dumps(g.get("output_config", {})) else
                                ("ok", json.dumps(YAZI, ensure_ascii=False)))
        U = modulleri_yukle()
        sys.argv = ["uret.py", "--gun", gunu.isoformat()]           # tür verilmez: özel günden bulunmalı
        eski_ = sys.stdout; sys.stdout = open(os.devnull, "w")
        try:
            U.main()
        finally:
            sys.stdout = eski_
        for m in [m for m in sys.modules if m in ("eposta", "aboneler", "bulten_gonder")]:
            del sys.modules[m]
        sys.path.insert(0, os.path.join(KOPYA, "analiz"))
        import eposta as E
        sys.path.pop(0)
        assert str(E.DIZIN).startswith(GECICI) and E.RESEND.startswith("http://127.0.0.1:"), (E.DIZIN, E.RESEND)
        return E, f"{gunu.isoformat()}-akis-sinamasi", ay

    def sessiz(f, *a):
        eski_ = sys.stdout; sys.stdout = open(os.devnull, "w")
        try:
            return f(*a)
        finally:
            sys.stdout = eski_
    yazi = lambda kid: json.load(open(os.path.join(KOPYA, "site", "data", "analiz", kid + ".json"), encoding="utf-8"))
    durum_ = lambda: json.load(open(os.path.join(KOPYA, "analiz", "durum.json"), encoding="utf-8"))
    dizin_ = lambda: json.load(open(os.path.join(KOPYA, "site", "data", "analiz.json"), encoding="utf-8"))["yazilar"]
    gun = YARIN.isoformat()

    # a) gerçek akış: önce deneme, sonra yayına çevir
    E, kid, ay = ortam("deneme", ILERI)
    Y = yazi(kid)
    say(Y.get("deneme") is True and Y["yayin"] == f"{gun}T{ILERI}:00+03:00" and Y.get("duyuru", "").startswith("DUYURU"), "özel gün: tür ve saat ayardan, duyuru notu yazıda, deneme işaretli", str({k: Y.get(k) for k in ("deneme", "yayin", "duyuru")}))
    if gorsel:
        sessiz(E.hazirla, gun, "deneme", ay)
        say(os.path.exists(os.path.join(KOPYA, "site", "data", "analiz", kid + "-g1.png")), "grafik görseli üretildi")
    kod = sessiz(E.gonder, gun, "deneme")
    m = POSTA[0] if POSTA else {}
    say(kod == 0 and len(POSTA) == 1 and m["to"] == ["bir@ornek.test"] and m["subject"].startswith("[Deneme] Haftanın Analizi: ") and "scheduled_at" not in m
        and "Deneme gönderimi" in m["html"] and "DUYURU: bundan sonra Pazartesi &amp; Cuma &lt;yazı&gt;" in m["html"] and m["_yetki"] == "Bearer sahte-resend",
        "deneme: yalnız ilk alıcıya, hemen, duyuru kutusu (güvenli kaçışla) içinde", str({k: m.get(k) for k in ("to", "subject", "scheduled_at")}))
    ay["kip"] = "yayin"
    sessiz(E.hazirla, gun, "yayin", ay) if gorsel else None
    if not gorsel:                                                 # matplotlib yoksa deneme işaretini elle kaldır (hazirla'nın yaptığı)
        Y = yazi(kid); Y.pop("deneme", None); json.dump(Y, open(os.path.join(KOPYA, "site", "data", "analiz", kid + ".json"), "w", encoding="utf-8"), ensure_ascii=False); E.D.dizini_yaz()
    say("deneme" not in yazi(kid) and not dizin_()[0].get("deneme"), "yayına çevrilince deneme işareti kalktı (yazıda ve dizinde)")
    POSTA.clear()
    kod = sessiz(E.gonder, gun, "yayin")
    k = durum_()["eposta"][kid]
    say(kod == 0 and len(POSTA) == 3 and sorted(x["to"][0] for x in POSTA) == ["bir@ornek.test", "iki@ornek.test", "uc@ornek.test"]
        and all(x["scheduled_at"] == BEKLENEN_UTC and x["subject"].startswith("Haftanın Analizi: ") and "Deneme gönderimi" not in x["html"] and "Önizleme" not in x["html"] and "DUYURU" in x["html"] for x in POSTA)
        and len({x["_iz"] for x in POSTA}) == 3, "yayın: tüm listeye, saatine zamanlandı (UTC), duyuru var, deneme/önizleme kutusu yok",
        str([(x["to"], x.get("scheduled_at"), x["subject"][:30]) for x in POSTA]) + " beklenen " + BEKLENEN_UTC)
    say(k["yayin"]["adet"] == 3 and k["yayin"]["hata"] == 0 and len(k["yayin"]["kimlikler"]) == 3 and k["yayin"]["zamanlandi"].endswith("+03:00") and "onizleme" not in k,
        "kayıt: 3 alıcı, 3 Resend kimliği; deneme zaten gittiği için ayrıca önizleme gönderilmedi", str(k))
    POSTA.clear(); sessiz(E.gonder, gun, "yayin")
    say(not POSTA, "yeniden çalışınca ikinci kez gönderilmiyor")
    # b) durdurma
    kod = sessiz(E.iptal, [kid, "../kotu", "2026-01-01-olmayan-yazi"])
    k, Y = durum_()["eposta"][kid], yazi(kid)
    say(kod == 0 and sorted(IPTAL) == sorted(k["yayin"]["kimlikler"]) and k["durduruldu"]["iptal_edilen"] == 3 and k["durduruldu"]["hata"] == 0 and k["surum"] == 1
        and Y.get("deneme") is True and Y.get("durduruldu") is True and dizin_()[0].get("deneme") is True, "durdur: 3 zamanlanmış e-posta iptal edildi, yazı siteden gizlendi", str(k.get("durduruldu")) + str(IPTAL))
    IPTAL.clear(); POSTA.clear()
    sessiz(E.hazirla, gun, "yayin", ay) if gorsel else None
    sessiz(E.gonder, gun, "yayin"); sessiz(E.iptal, [kid])
    say(yazi(kid).get("deneme") is True and not POSTA and not IPTAL, "durdurulan yazı sonraki koşuda yeniden açılmıyor, gönderilmiyor, ikinci kez iptal istenmiyor")
    # c) iptal edilemeyen (saati geçmiş) e-posta
    E, kid, ay = ortam("yayin", ILERI)
    sessiz(E.gonder, gun, "yayin")
    onz = [x for x in POSTA if x["subject"].startswith("[Önizleme] ")]
    say("deneme" not in yazi(kid) and len(POSTA) == 4 and len(onz) == 1 and onz[0]["to"] == ["bir@ornek.test"] and "scheduled_at" not in onz[0] and "Önizleme." in onz[0]["html"]
        and ILERI in onz[0]["html"] and "onizleme" in durum_()["eposta"][kid], "doğrudan yayın kipi: 3 zamanlanmış + sahibine hemen 1 önizleme", str([(x["to"], x["subject"][:22], x.get("scheduled_at")) for x in POSTA]))
    IPTAL_KODU[0] = 422
    kod = sessiz(E.iptal, [kid])
    say(kod == 1 and durum_()["eposta"][kid]["durduruldu"]["hata"] == 3 and yazi(kid).get("durduruldu") is True, "iptal edilemezse hata kodu döner ve kayda geçer (yazı yine gizlenir)")
    # d) yayın saati geçmişse hemen gönderilir, önizleme yok
    E, kid, ay = ortam("yayin", "00:00", bugun)
    sessiz(E.gonder, bugun.isoformat(), "yayin")
    say(len(POSTA) == 3 and all("scheduled_at" not in x for x in POSTA) and "kimlikler" not in durum_()["eposta"][kid]["yayin"], "yayın saati geçmişse hemen gönderilir; önizleme ve zamanlama yok")
    # d2) oran sınırına takılan istek yeniden denenir
    E, kid, ay = ortam("yayin", "00:00", bugun)
    ORAN_HATASI[0] = 2
    kod = sessiz(E.gonder, bugun.isoformat(), "yayin")
    say(kod == 0 and len(POSTA) == 3 and durum_()["eposta"][kid]["yayin"] == {**durum_()["eposta"][kid]["yayin"], "adet": 3, "hata": 0}, "oran sınırı (429) → aynı anahtarla yeniden denenir, kimse atlanmaz")
    # e) Resend zamanlama + iptal sınaması
    POSTA.clear(); IPTAL.clear(); IPTAL_KODU[0] = 200
    kod = sessiz(E.iptal_sina)
    say(kod == 0 and len(POSTA) == 1 and POSTA[0]["to"] == ["bir@ornek.test"] and POSTA[0]["scheduled_at"].endswith("Z") and len(IPTAL) == 1 and durum_()["resend_sinama"]["sonuc"] == "calisiyor",
        "Resend sınaması: bir e-posta zamanlanıp hemen iptal ediliyor")
    IPTAL_KODU[0] = 500; time_ = __import__("time"); time_.sleep(1.1)
    say(sessiz(E.iptal_sina) == 1 and durum_()["resend_sinama"]["sonuc"] == "SORUN", "Resend sınaması: iptal çalışmazsa SORUN der")

# ── 6) abone listesi: sabit liste + siteden abone olanlar ───────────────────────────────────────────────────────────
print("6) Abone listesi (sahte abone sunucusu)")
import hashlib as _h                                               # noqa: E402
ABONE_YANIT = [200]
ABONELER = [{"e": "abone1@ornek.test", "k": "a" * 32}, {"e": "IKI@ornek.test", "k": "b" * 32}, {"e": "abone2@ornek.test", "k": "c" * 32}, {"e": "bozuk", "k": "d" * 32}]


class AS(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        yetkili = self.headers.get("Authorization") == "Bearer abone-gizli"
        kod = ABONE_YANIT[0] if yetkili else 401
        b = json.dumps({"aboneler": ABONELER, "cikanlar": [_h.sha256(b"uc@ornek.test").hexdigest()],
                        "sayilar": {"onayli": 3, "bekliyor": 1, "sirada": 0, "cikti": 1, "sinir": 38}} if kod == 200 else {"hata": "x"}).encode()
        self.send_response(kod); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(b))); self.end_headers(); self.wfile.write(b)


asu = ThreadingHTTPServer(("127.0.0.1", 0), AS); threading.Thread(target=asu.serve_forever, daemon=True).start()
E, kid, ay = ortam("yayin", ILERI)
os.environ.update(ABONE_URL=f"http://127.0.0.1:{asu.server_address[1]}", ABONE_ANAHTARI="abone-gizli", ANALIZ_BEKLE="0.05")
AB = E.AB
cift, bilgi = sessiz(AB.alicilar)
say([c[0] for c in cift] == ["bir@ornek.test", "iki@ornek.test", "abone1@ornek.test", "abone2@ornek.test"] and [c[1] for c in cift] == [None, "b" * 32, "a" * 32, "c" * 32]
    and (bilgi["sabit"], bilgi["abone"], bilgi["toplam"], bilgi["erisim"]) == (2, 2, 4, True),
    "sıra: önce sabit liste, sonra aboneler; çıkan adres sabit listede olsa da yok; yinelenen birleşir; bozuk adres atılır", str([(c[0], bool(c[1])) for c in cift]) + str(bilgi))
POSTA.clear(); ANAHTARLAR.clear()
sessiz(E.gonder, gun, "yayin")
zamanli = [x for x in POSTA if not x["subject"].startswith("[Önizleme]")]
abone1 = next(x for x in zamanli if x["to"] == ["abone1@ornek.test"]); sahip = next(x for x in zamanli if x["to"] == ["bir@ornek.test"])
cik = f"http://127.0.0.1:{asu.server_address[1]}/cik?k=" + "a" * 32
say(len(zamanli) == 4 and cik in abone1["html"] and cik in abone1["text"] and abone1["headers"] == {"List-Unsubscribe": f"<{cik}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    and "yanıtlayarak bildirmeniz yeterli" not in abone1["html"] and "abone.html" in abone1["html"],
    "aboneye kendi çıkış bağlantısı ve tek tıkla çıkış başlığı gidiyor", str(abone1.get("headers")))
say("headers" not in sahip and "yanıtlayarak bildirmeniz yeterli" in sahip["html"] and "/cik?k=" not in sahip["html"], "yalnız sabit listedeki alıcının e-postası eskisi gibi")
onz = [x for x in POSTA if x["subject"].startswith("[Önizleme]")]
say(len(onz) == 1 and onz[0]["to"] == ["bir@ornek.test"], "önizleme yalnız sabit listenin ilk adresine (site sahibi)")
E, kid, ay = ortam("deneme", ILERI)
POSTA.clear(); sessiz(E.gonder, gun, "deneme")
say(len(POSTA) == 1 and POSTA[0]["to"] == ["bir@ornek.test"], "deneme kipinde aboneler almaz: yalnız site sahibi")
ABONE_YANIT[0] = 500
cift, bilgi = sessiz(AB.alicilar)
say([c[0] for c in cift] == ["bir@ornek.test", "iki@ornek.test", "uc@ornek.test"] and bilgi["erisim"] is False, "abone sunucusu yanıt vermezse yalnız sabit listeye gönderilir (bülten aksamaz)", str(bilgi))
ABONE_YANIT[0] = 200; os.environ["ABONE_ANAHTARI"] = "yanlis"
say(sessiz(AB.alicilar)[1]["erisim"] is False, "anahtar yanlışsa abone listesi okunmaz, sabit liste kullanılır")
os.environ.pop("ABONE_ANAHTARI")
say(sessiz(AB.alicilar)[1]["erisim"] is None and len(sessiz(AB.alicilar)[0]) == 3, "anahtar tanımlı değilse davranış eskisiyle aynı")
os.environ["ABONE_ANAHTARI"] = "abone-gizli"; os.environ["ABONE_URL"] = "https://kotu.example"
say(AB.abone_url() == "https://abone.ekordion.com.tr", "anahtar yalnız kendi alan adımıza gönderilir (başka adres yok sayılır)")
os.environ["ABONE_URL"] = f"http://127.0.0.1:{asu.server_address[1]}"
cift, bilgi = sessiz(AB.alicilar)
d1 = AB.durum_yaz(bilgi); icerik = open(AB.DURUM, encoding="utf-8").read(); d2 = AB.durum_yaz(bilgi)
say(d1 is True and d2 is False and "@" not in icerik and json.loads(icerik)["toplam"] == 4 and json.loads(icerik)["sinir"] == 38, "durum dosyası yalnız sayı içerir; sayılar değişmediyse yeniden yazılmaz", icerik[:200])
# günlük bülten baştan sona: her alıcıya ayrı e-posta, aboneye çıkış bağlantısı
sys.path.insert(0, os.path.join(KOPYA, "haberler"))
import bulten_gonder as BG                                        # noqa: E402
sys.path.pop(0)
gunler = sorted(f[:-5] for f in os.listdir(os.path.join(KOPYA, "site", "data", "haber")) if __import__("re").fullmatch(r"\d{4}-\d{2}-\d{2}\.json", f))
POSTA.clear(); ANAHTARLAR.clear(); os.remove(AB.DURUM)
sys.argv = ["bulten_gonder.py", "--mod", "evet", "--tur", "gunluk", "--gun", gunler[-1]]
sessiz(BG.main)
b_abone = next((x for x in POSTA if x["to"] == ["abone2@ornek.test"]), {}); b_sahip = next((x for x in POSTA if x["to"] == ["bir@ornek.test"]), {})
say(len(POSTA) == 4 and "/cik?k=" + "c" * 32 in b_abone.get("html", "") and "List-Unsubscribe" in b_abone.get("headers", {}) and "headers" not in b_sahip
    and "yanıtlayarak bildirmeniz yeterli" in b_sahip.get("html", "") and os.path.exists(BG.AB.DURUM), "günlük bülten: 4 alıcı, aboneye çıkış bağlantısı, sayılar dosyaya yazıldı", str([x["to"] for x in POSTA]))
POSTA.clear(); sys.argv = ["bulten_gonder.py", "--mod", "test", "--tur", "gunluk", "--gun", gunler[-1]]
ANAHTARLAR.clear(); sessiz(BG.main)
say(len(POSTA) == 1 and POSTA[0]["to"] == ["bir@ornek.test"], "bülten test kipi: yalnız ilk alıcı (site sahibi)")
for k in ("ABONE_URL", "ABONE_ANAHTARI"):
    os.environ.pop(k, None)
asu.shutdown()
rs.shutdown()

print(f"\n{gecen} geçti · {kalan} kaldı")
sunucu.shutdown()
shutil.rmtree(GECICI, ignore_errors=True)
sys.exit(1 if kalan else 0)
