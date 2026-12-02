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
kos("hep kopuyor → neden durum.json'a yazılır", G, [("kop",), ("kop",)], lambda k, d, s, y: k == 1 and d["sonuc"] == "uretilemedi" and "beklenmeyen hata" in d["neden"] and not y)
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

print(f"\n{gecen} geçti · {kalan} kaldı")
sunucu.shutdown()
shutil.rmtree(GECICI, ignore_errors=True)
sys.exit(1 if kalan else 0)
