"""kontrol/sina.py'nin kendisi: veri/kod ayrımı, denetim sayısının okunması, takım ortamı, takım listesi.
Koşucu yanlış sayar ya da yanlış dosyayı dondurursa bütün takımların sonucu anlamsızlaşır; o yüzden o da sınanır.
"""
import importlib.util
import os
import sys
import unicodedata

from _ortak import KOK      # noqa: E402

spec = importlib.util.spec_from_file_location("kosucu", KOK / "kontrol" / "sina.py")
k = importlib.util.module_from_spec(spec)
spec.loader.exec_module(k)

gecen = kalan = 0


def bak(ad, kosul, ek=""):
    global gecen, kalan
    if kosul:
        gecen += 1
    else:
        kalan += 1
        print(f"  ✘ {ad} {ek}")


# ── veri mi, kod mu ──
VERI = ["site/data/home.json", "site/data/haber/2026-12-04.json", "site/raporlar/bankacilik-2026-10.pdf", "site/sitemap.xml",
        "analiz/yazilar/2026-12-02-haftanin-analizi.json", "bddk_data/bddk_krediler_TL_20261204_133000.xlsx",
        "tcmb dogrudan alım/tcmb_dogrudan_alim.xlsx", "tcmb haftalık stok/output/stok.json", "takvim/ulusal_2027.json",
        "hazine ihale /borclanma programi/program.json", "carry/resmi.json", "herhangi/yeni_klasor/tablo.CSV"]
KOD = ["site/app.js", "site/haftalik.html", "site_export.py", "veri_cek.py", "takvim/sabit_takvim.json", "analiz/ayar.json",
       "kontrol/elle_isler.json", "kontrol/sinama/veri/faiz_eski_surum.xlsx", "kontrol/sinama/veri/butce_kaynak.xls",
       "kontrol/sinama/veri/tcmb_alim_27afefb.json", ".github/workflows/sinama.yml", "haberler/bulten_gonder.py"]
for y in VERI:
    bak(f"veri sayılır: {y}", k.veri_mi(y))
for y in KOD:
    bak(f"kod sayılır: {y}", not k.veri_mi(y))
listeler = list(k.VERI_KLASOR) + sorted(k.VERI_DOSYA) + list(k.VERI_DESEN)
bak("veri listelerindeki adlar bileşik (NFC) yazılmış", all(unicodedata.normalize("NFC", x) == x for x in listeler))
bak("kontrol/ altı hiçbir zaman dondurulmaz", not any(x.startswith("kontrol/") for x in listeler))

# ── denetim sayısı ──
bak("'(59 denetim)' okunur", k.denetim_sayisi("…\nSONUÇ: hepsi geçti (59 denetim)\n") == 59)
bak("'64 geçti · 1 kaldı' toplanır", k.denetim_sayisi("…\n64 geçti · 1 kaldı\n") == 65)
bak("'225 geçti, 0 kaldı' toplanır", k.denetim_sayisi("…\n225 geçti, 0 kaldı\n") == 225)
bak("sayı yazmayan takım → None", k.denetim_sayisi("…\nSONUÇ: GEÇTİ\n") is None and k.denetim_sayisi("") is None)
bak("yalnız son satırlara bakılır", k.denetim_sayisi("ara: (900 denetim)\n" + "satır\n" * 6 + "SONUÇ: hepsi geçti (12 denetim)\n") == 12)

# ── takım ortamı: gizli değer ve yere özgü ayar geçmez ──
onceki = dict(os.environ)
os.environ.update({"EVDS_API_KEY": "x", "TCMB_API_KEY": "x", "ANTHROPIC_API_KEY": "x", "RESEND_API_KEY": "x", "BULTEN_ALICILAR": "x",
                   "ABONE_ANAHTARI": "x", "YONETIM_SIFRESI": "x", "GITHUB_TOKEN": "x", "GITHUB_ACTIONS": "true", "GITHUB_OUTPUT": "/x",
                   "RUNNER_OS": "Linux", "CI": "true", "ANALIZ_KIP": "yayin", "BANKA_DB": "/x", "SINAMA_AG": "1", "ZARARSIZ_AYAR": "kalır"})
e = k.takim_ortami(KOK, KOK / "x.ag")
os.environ.clear()
os.environ.update(onceki)
for ad in ("EVDS_API_KEY", "TCMB_API_KEY", "ANTHROPIC_API_KEY", "RESEND_API_KEY", "BULTEN_ALICILAR", "ABONE_ANAHTARI", "YONETIM_SIFRESI",
           "GITHUB_TOKEN", "GITHUB_ACTIONS", "GITHUB_OUTPUT", "RUNNER_OS", "CI", "ANALIZ_KIP", "BANKA_DB", "SINAMA_AG"):
    bak(f"ortama geçmez: {ad}", ad not in e)
bak("ilgisiz ayar ve PATH kalır", e.get("ZARARSIZ_AYAR") == "kalır" and "PATH" in e)
bak("sınama işaretleri kurulur", e["EKORDION_SINAMA"] == "1" and e["SINAMA_AG_KAYDI"].endswith("x.ag") and e["PYTHONPATH"].endswith("ag_kapali"))
bak("ağ bekçisi dosyası yerinde", (KOK / "kontrol" / "sinama" / "ag_kapali" / "sitecustomize.py").is_file())
bak("bu süreçte ağ bekçisi yüklü", "sitecustomize" in sys.modules and getattr(sys.modules["sitecustomize"], "connect", None) is not None)

# ── takım listesi ──
t = k.takimlar()
adlar = [x[0] for x in t]
bak("takım adları tekil", len(adlar) == len(set(adlar)))
bak("en az 30 takım var", len(adlar) >= 30, f"({len(adlar)})")
bak("alt sınırı olan her takım listede", not (set(k.EN_AZ) - set(adlar)), str(sorted(set(k.EN_AZ) - set(adlar))))
bak("zorunlu her takım listede", not (k.zorunlu() - set(adlar)), str(sorted(k.zorunlu() - set(adlar))))
bak("her takımın dosyası var", all((KOK / x[1][1]).is_file() for x in t))
bak("her takımın açıklaması var", all(x[2] for x in t), str([x[0] for x in t if not x[2]]))
sabit = k.SABIT
bak("dondurulmuş sürüm tam kimlikle yazılı", len(sabit) == 40 and all(c in "0123456789abcdef" for c in sabit))

print(f"\nSONUÇ: {'hepsi geçti' if not kalan else str(kalan) + ' DENETİM KALDI'} ({gecen + kalan} denetim)")
sys.exit(1 if kalan else 0)
