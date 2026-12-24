#!/usr/bin/env python3
"""Analiz yazısı — e-posta  (bulutta, analiz.yml; uret.py'den ve site yayınından SONRA çalışır)

  --hazirla   bugünün yazısındaki grafikleri e-posta için PNG'ye çevirir (site/data/analiz/<id>-g<n>.png); kip 'yayin' ise
              deneme işaretini kaldırır ve dizini yeniler. Dosyalar commit'lenip siteyle birlikte yayımlanır.
  --gonder    yazıyı Resend ile gönderir:
                kip 'deneme' → yalnız listenin İLK alıcısına (site sahibi), hemen, konu "[Deneme] …"
                kip 'yayin'  → tüm listeye; yayın saati gelecekteyse o saate ZAMANLANIR (Resend scheduled_at), geçmişse hemen.
                               Zamanlanan yazının bir kopyası "[Önizleme]" başlığıyla hemen ilk alıcıya gider (deneme olarak
                               daha önce gitmediyse): sahibi saatinden önce okuyup durdurabilsin.
              Aynı yazı aynı kipte bir alıcıya ikinci kez gitmez (Idempotency-Key + analiz/durum.json kaydı).
  --iptal     ayar.json → "durdur" listesindeki yazıların ZAMANLANMIŞ e-postalarını Resend'de iptal eder, yazıyı siteden gizler
              (deneme + durduruldu). Saati geçmiş (gönderilmiş) e-posta geri alınamaz.
              DİKKAT: GitHub'daki RESEND_API_KEY yalnız gönderime yetkili olduğu için iptal isteği 401 döner (02.12.2026 sınaması);
              yani bu komut bugünkü anahtarla ÇALIŞMAZ ve zamanlanan e-posta geri alınamaz. Kullanıcı kararı (02.12.2026):
              "böyle kalsın" — durdurma düğmesi istenmiyor. Tam yetkili anahtar konursa komut olduğu gibi çalışır.
  --iptal-sina  Resend'de zamanlama ve iptalin çalıştığını dener: ilk alıcıya 25 dakika sonrasına bir sınama e-postası
              zamanlar ve hemen iptal eder (iptal başarısızsa o e-posta sahibine ulaşır).
  --kuru DOSYA  göndermeden HTML önizlemeyi dosyaya yazar

Ortam: RESEND_API_KEY, BULTEN_ALICILAR (secret — adresler ASLA yazdırılmaz), ABONE_ANAHTARI (siteden abone olanlar; haberler/aboneler.py),
BULTEN_YANIT, BULTEN_GONDEREN. Alıcılar = sabit liste + onaylı aboneler; deneme ve önizleme yalnız sabit listenin İLK adresine gider.
"""
import argparse
import datetime as dt
import hashlib
import html as htmllib
import json
import os
import re
import sys
import time
from pathlib import Path

DIZIN = Path(__file__).resolve().parent
sys.path.insert(0, str(DIZIN))
import derle as D        # noqa: E402
sys.path.insert(0, str(DIZIN.parent / "haberler"))
import aboneler as AB    # noqa: E402  (sabit liste + siteden abone olanlar)

KOK = DIZIN.parent
CIKTI = KOK / "site" / "data" / "analiz"
TR = dt.timezone(dt.timedelta(hours=3))
SITE = "https://ekordion.com.tr/"
# Resend adresi yalnız yerel sınamada (127.0.0.1'deki sahte sunucu) değiştirilebilir; başka hiçbir adrese anahtar gönderilmez.
RESEND = os.environ.get("RESEND_URL", "").strip() if re.fullmatch(r"http://127\.0\.0\.1:\d+", os.environ.get("RESEND_URL", "").strip()) else "https://api.resend.com"
ADRES_DESENI = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$")
RENK = ["#D40031", "#1C3044", "#5E8BC5", "#B99464", "#9AA4B2", "#2E7D5B"]
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


def buyuk(s):
    """Türkçe büyük harf: i → İ, ı → I (Python'un upper() işlevi "FAIZ" üretir)."""
    return s.replace("i", "İ").replace("ı", "I").upper()


def temiz(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", h or "")).replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").strip()


def tarih_yazi(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {D.AYLAR[d.month - 1]} {d.year}, {GUNLER[d.weekday()]}"


def bugunun_yazilari(gun):
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(CIKTI.glob(f"{gun}-*.json"))]


# ── grafikler ───────────────────────────────────────────────────────────────────────────────────────────────────────
def grafik_png(b, yol):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    fig, ax = plt.subplots(figsize=(7.2, 3.5), dpi=170)
    for i, s in enumerate(b["seriler"]):
        x = [dt.date.fromisoformat(t) for t in s["x"]]
        r = RENK[i % len(RENK)]
        if b["cizim"] == "sutun":
            gen = max(1.0, (x[-1] - x[0]).days / max(1, len(x)) * 0.7)
            ax.bar(x, s["y"], width=gen, color=r, label=s["ad"])
        else:
            ax.plot(x, s["y"], color=r, linewidth=2.2 if i == 0 else 1.8, linestyle="--" if s.get("kesikli") else "-", label=s["ad"])
            if b["cizim"] == "alan":
                ax.fill_between(x, s["y"], 0, color=r, alpha=0.10)
    for i, m in enumerate(b.get("isaretler", [])):
        r = ["#D40031", "#2E7D5B", "#1C3044"][i % 3]
        x = dt.date.fromisoformat(m["x"])
        ax.scatter([x], [m["y"]], marker="D", s=46, color=r, edgecolors="white", linewidths=1, zorder=5, label=m["ad"])
        ax.annotate(m["metin"], (x, m["y"]), xytext=(8, 7), textcoords="offset points", va="bottom", fontsize=9, fontweight="bold", color=r, zorder=6,
                    bbox=dict(boxstyle="round,pad=0.18", fc="white", ec="none", alpha=0.88))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}".replace(",", ".") if abs(v) >= 100 or float(v).is_integer() else f"{v:.1f}".replace(".", ",")))
    tum_x = [dt.date.fromisoformat(t) for s_ in b["seriler"] for t in (s_["x"][0], s_["x"][-1])]
    kisa = (max(tum_x) - min(tum_x)).days <= 200          # kısa dönemde gün-ay-yıl, uzun dönemde ay-yıl (ay etiketi yinelenmesin)
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=6 if kisa else 8))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m.%Y" if kisa else "%m.%Y"))
    for k in ("top", "right"):
        ax.spines[k].set_visible(False)
    for k in ("left", "bottom"):
        ax.spines[k].set_color("#1C3044")
    ax.tick_params(colors="#1C3044", labelsize=9)
    ax.grid(axis="y", color="#EDEFF3", linewidth=1)
    ax.set_axisbelow(True)
    tum = [v for s_ in b["seriler"] for v in s_["y"]]
    if b["cizim"] in ("alan", "sutun") or min(tum) < 0 < max(tum):      # sıfır çizgisi yalnız anlamlıysa (ölçeği sıfıra zorlamasın)
        ax.axhline(0, color="#1C3044", linewidth=0.8)
    ax.margins(x=0.02)
    if len(b["seriler"]) + len(b.get("isaretler", [])) > 1:
        ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, frameon=False, fontsize=8.5, labelcolor="#1C3044")
    fig.text(0.995, 0.01, "ekordion.com.tr", ha="right", va="bottom", fontsize=7.5, color="#B8C0CC")
    fig.savefig(yol, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def hazirla(gun, kip, ayar=None):
    n = 0
    for Y in bugunun_yazilari(gun):
        degisti = False
        oz = next((o for o in (ayar or {}).get("ozel", []) if o.get("tarih") == Y["tarih"] and o.get("tur") == Y["tur"]), None)
        if oz is not None and (str(oz["not"])[:600] if oz.get("not") else None) != Y.get("duyuru"):     # özel günün notu değiştiyse yazıya işle
            if oz.get("not"):
                Y["duyuru"] = str(oz["not"])[:600]
            else:
                Y.pop("duyuru", None)
            degisti = True
            print(f"  {Y['id']}: duyuru notu güncellendi")
        if kip == "yayin" and Y.get("deneme") and not Y.get("durduruldu"):
            Y.pop("deneme")
            degisti = True
            print(f"  {Y['id']}: deneme işareti kaldırıldı (kip: yayin)")
        if degisti:
            (CIKTI / f"{Y['id']}.json").write_text(json.dumps(Y, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        g = 0
        for b in Y["bloklar"]:
            if b["tip"] == "grafik":
                g += 1
                grafik_png(b, CIKTI / f"{Y['id']}-g{g}.png")
        n += 1
        print(f"  {Y['id']}: {g} grafik görseli hazır")
    if n:
        D.dizini_yaz()
    else:
        print(f"  {gun} için yazı yok")
    return n


# ── e-posta gövdesi ─────────────────────────────────────────────────────────────────────────────────────────────────
def html_yap(Y, bicim, durdurulabilir=False):
    """bicim: 'yayin' (listeye giden) · 'deneme' (yalnız sahibine, liste almadı) · 'onizleme' (sahibine; listeye saatinde gidecek).
    durdurulabilir: Resend'de iptalin çalıştığı sınandıysa (durum.json → resend_sinama) önizlemede durdurma yolu söylenir."""
    bag = f"{SITE}analiz.html#{Y['id']}"
    P = [f"""<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{temiz(Y['baslik'])}</title></head>
<body style="margin:0;padding:0;background:#F3F5F9;">
<span style="display:none;max-height:0;overflow:hidden;opacity:0;color:#F3F5F9;">{temiz(Y['spot'])[:150]}</span>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#F3F5F9;">
<tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="width:100%;max-width:640px;background:#FFFFFF;border-radius:10px;overflow:hidden;font-family:Arial,Helvetica,sans-serif;">
<tr><td style="background:#0B0E14;padding:22px 28px;">
  <div style="color:#FF9E1B;font-size:20px;font-weight:700;letter-spacing:.2px;">Ekordion · {Y['tur_ad']}</div>
  <div style="color:#9AA4B2;font-size:13px;margin-top:4px;">{tarih_yazi(Y['tarih'])}</div>
</td></tr>
<tr><td style="padding:26px 28px 6px;">"""]
    kutu = '<div style="background:#FFF4E0;border:1px solid #FFCF87;border-radius:8px;padding:10px 14px;font-size:13px;line-height:1.5;color:#7A4B00;margin-bottom:18px;">'
    if bicim == "deneme":
        P.append(kutu + '<b>Deneme gönderimi.</b> Bu e-posta yalnız size geldi; liste henüz almadı. Uygun bulursanız Claude oturumunda '
                 '“analiz yazılarını listeye aç” yazmanız yeterli.</div>')
    elif bicim == "onizleme":
        saat = Y.get("yayin", "")[11:16]
        P.append(kutu + f'<b>Önizleme.</b> Bu yazı bugün saat {saat} için listeye zamanlandı; bu kopya yalnız size geldi. '
                 + ('Durdurmak isterseniz o saatten önce Claude oturumunda “analiz yazısını durdur” yazmanız yeterli.' if durdurulabilir
                    else 'Zamanlanan e-posta geri alınamaz.') + '</div>')
    if Y.get("duyuru"):
        P.append('<div style="background:#EEF3FA;border:1px solid #C9D7EA;border-radius:8px;padding:11px 14px;font-size:14px;line-height:1.55;color:#1C3044;margin-bottom:18px;">'
                 + htmllib.escape(Y["duyuru"]) + "</div>")
    P.append(f'<h1 style="margin:0 0 12px;font-size:25px;line-height:1.3;color:#1A2233;">{Y["baslik"]}</h1>'
             f'<p style="margin:0 0 20px;padding-left:12px;border-left:3px solid #D40031;font-size:16px;line-height:1.6;color:#1A2233;">{Y["spot"]}</p>')
    g = 0
    for b in Y["bloklar"]:
        if b["tip"] == "h":
            P.append(f'<h2 style="margin:24px 0 8px;font-size:18px;line-height:1.35;color:#1A2233;">{b["metin"]}</h2>')
        elif b["tip"] == "p":
            P.append(f'<p style="margin:0 0 13px;font-size:15px;line-height:1.7;color:#27303F;">{b["metin"]}</p>')
        elif b["tip"] == "kutu":
            P.append('<div style="border:1px solid #E4E9F2;border-left:4px solid #D40031;border-radius:8px;padding:12px 16px;margin:20px 0;">'
                     f'<div style="font-size:15px;font-weight:700;color:#1A2233;margin-bottom:6px;">{b["baslik"]}</div>'
                     + "".join(f'<div style="font-size:14.5px;line-height:1.6;color:#27303F;margin-bottom:5px;">• {m}</div>' for m in b["maddeler"]) + "</div>")
        elif b["tip"] == "tablo":
            P.append(f'<div style="margin:18px 0 6px;font-size:15px;font-weight:700;color:#1A2233;">{b["baslik"]}</div>'
                     + (f'<div style="font-size:12px;color:#6B7689;margin-bottom:6px;">{b["aciklama"]}</div>' if b.get("aciklama") else "")
                     + '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;font-size:13px;margin-bottom:16px;"><tr>'
                     + "".join(f'<td style="padding:6px 8px;border-bottom:1px solid #C9D2E0;color:#55627A;font-size:11.5px;font-weight:700;text-align:{"left" if j == 0 else "right"};">{c}</td>'
                               for j, c in enumerate(b["sutunlar"])) + "</tr>"
                     + "".join("<tr>" + "".join(
                         f'<td style="padding:6px 8px;border-bottom:1px solid #EDF0F4;text-align:{"left" if j == 0 else "right"};'
                         f'color:{"#D40031" if j == b.get("vurgu") else "#1A2233"};font-weight:{"700" if (j == b.get("vurgu") or i == len(b["satirlar"]) - 1) else "400"};">{c}</td>'
                         for j, c in enumerate(s)) + "</tr>" for i, s in enumerate(b["satirlar"])) + "</table>")
        elif b["tip"] == "resim":
            P.append(f'<div style="margin:18px 0 4px;font-size:15px;font-weight:700;color:#1A2233;">{b["baslik"]}</div>'
                     + (f'<div style="font-size:12px;color:#6B7689;margin-bottom:6px;">{b["aciklama"]}</div>' if b.get("aciklama") else "")
                     + f'<a href="{bag}"><img src="{SITE}data/analiz/{b["dosya"]}" alt="{temiz(b["baslik"])}" width="584" '
                       'style="display:block;width:100%;max-width:584px;height:auto;border:1px solid #EDF0F4;border-radius:6px;margin-bottom:16px;"></a>')
        elif b["tip"] == "grafik":
            g += 1
            P.append(f'<div style="margin:18px 0 4px;font-size:15px;font-weight:700;color:#1A2233;">{b["baslik"]}</div>'
                     + (f'<div style="font-size:12px;color:#6B7689;margin-bottom:6px;">{b["aciklama"]}</div>' if b.get("aciklama") else "")
                     + f'<a href="{bag}"><img src="{SITE}data/analiz/{Y["id"]}-g{g}.png" alt="{temiz(b["baslik"])}" width="584" '
                       'style="display:block;width:100%;max-width:584px;height:auto;border:1px solid #EDF0F4;border-radius:6px;margin-bottom:16px;"></a>')
    dg = Y["dogrulama"]
    pdf_satiri = f' <a href="{SITE}data/analiz/{Y["pdf"]}" style="color:#8A93A6;">Yazının PDF sürümü</a>.' if Y.get("pdf") else ""
    P.append(f"""</td></tr>
<tr><td align="center" style="padding:14px 28px 24px;">
  <a href="{bag}" style="display:inline-block;background:#FF9E1B;color:#0B0E14;font-size:14px;font-weight:700;text-decoration:none;padding:11px 22px;border-radius:7px;">Yazıyı sitede aç →</a>
</td></tr>
<tr><td style="background:#F8F9FC;padding:16px 28px;color:#8A93A6;font-size:11.5px;line-height:1.6;">
  Bu yazıdaki {dg['olgu']} rakamın tamamı yayımlanmadan önce kaynağındaki veriyle otomatik olarak karşılaştırıldı; her rakamın
  kaynağı sitedeki sürümde listelenir. {"" if Y.get("ozel") else "Yazı otomatik üretilir; "}{"B" if Y.get("ozel") else "b"}ilgi amaçlıdır, yatırım tavsiyesi değildir.{pdf_satiri}
  Veriler ve grafikler: <a href="https://ekordion.com.tr" style="color:#8A93A6;">ekordion.com.tr</a><br>
  Kaynaklar: {" · ".join(f'<a href="{k["url"]}" style="color:#8A93A6;">{k["ad"]}</a>' for k in Y["kaynaklar"])}<br>
  Bu e-postaları almak istemiyorsanız yanıtlayarak bildirmeniz yeterli.
</td></tr>
</table></td></tr></table></body></html>""")
    return "".join(P)


def metin_yap(Y):
    P = [f"Ekordion · {Y['tur_ad']} · {tarih_yazi(Y['tarih'])}", ""] + ([Y["duyuru"], ""] if Y.get("duyuru") else []) + [buyuk(temiz(Y["baslik"])), "", temiz(Y["spot"]), ""]
    for b in Y["bloklar"]:
        if b["tip"] == "h":
            P += ["", buyuk(temiz(b["metin"]))]
        elif b["tip"] == "p":
            P += [temiz(b["metin"]), ""]
        elif b["tip"] == "kutu":
            P += [temiz(b["baslik"]) + ":"] + ["- " + temiz(m) for m in b["maddeler"]] + [""]
        elif b["tip"] == "tablo":
            P += [temiz(b["baslik"])] + ["  " + " | ".join(temiz(c) for c in s) for s in b["satirlar"]] + [""]
        elif b["tip"] in ("grafik", "resim"):
            P += [f"[Grafik: {temiz(b['baslik'])} — sitede]", ""]
    P += [f"Yazının grafikli sürümü: {SITE}analiz.html#{Y['id']}", "",
          "Rakamlar yayımlanmadan önce veriyle otomatik karşılaştırılmıştır. Yatırım tavsiyesi değildir."]
    return "\n".join(P)


def durum_oku():
    try:
        return json.loads((DIZIN / "durum.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def _gonderen():
    return os.environ.get("BULTEN_GONDEREN", "").strip() or "Ekordion Analiz <bulten@ekordion.com.tr>"


def _postala(anahtar, yuk, alici, iz):
    """Tek alıcıya tek istek → ("tamam" | "yinelenen" | "hata", Resend e-posta kimliği ya da None). Adres ASLA yazdırılmaz."""
    import requests
    r = sorun = None
    for deneme in range(3):                # oran sınırı (429) ya da geçici sunucu hatasında aynı anahtarla yeniden dene (çift gönderim olmaz)
        try:
            r = requests.post(f"{RESEND}/emails", json={**yuk, "to": [alici]}, timeout=30,
                              headers={"Authorization": f"Bearer {anahtar}", "Idempotency-Key": iz})
        except requests.RequestException as e:
            r, sorun = None, f"bağlantı hatası ({type(e).__name__})"
        if r is not None and r.status_code not in (429, 500, 502, 503, 504):
            break
        time.sleep(float(os.environ.get("ANALIZ_BEKLE", "2")) * (deneme + 1))
    if r is None:
        return "hata", sorun
    if r.status_code in (200, 201):
        try:
            return "tamam", r.json().get("id")
        except Exception:
            return "tamam", None
    if r.status_code == 409:              # aynı anahtarla daha önce kabul edilmiş istek: yeniden gönderilmez
        return "yinelenen", None
    try:
        tur = r.json().get("name") or r.json().get("error") or ""
    except Exception:
        tur = ""
    return "hata", f"HTTP {r.status_code} {str(tur)[:60]}"       # yanıt gövdesi adres içerebilir: yazdırma


def gonder(gun, kip):
    anahtar = os.environ.get("RESEND_API_KEY", "").strip()
    yazilar = bugunun_yazilari(gun)
    if not yazilar:
        print(f"  {gun} için yazı yok — e-posta gönderilmiyor"); return 0
    alicilar, bilgi = AB.alicilar() if anahtar else ([], {})       # [(adres, çıkış anahtarı | None)]; ilk alıcı = site sahibi
    if not anahtar or not alicilar:
        print("  E-posta atlandı: RESEND_API_KEY ve/veya BULTEN_ALICILAR tanımlı değil."); return 0
    durum = durum_oku()
    kayitlar = durum.setdefault("eposta", {})
    kod = 0
    for Y in yazilar:
        k = kayitlar.setdefault(Y["id"], {})
        if Y.get("durduruldu") or k.get("durduruldu"):
            print(f"  {Y['id']}: durdurulmuş — gönderilmiyor"); continue
        if k.get(kip):
            print(f"  {Y['id']}: bu kipte ({kip}) daha önce gönderilmiş — atlanıyor"); continue
        deneme = kip != "yayin"
        hedef = alicilar[:1] if deneme else alicilar
        surum = k.get("surum", 0)             # durdurulup yeniden gönderilen yazıda anahtarlar yenilensin
        konu = f"{Y['tur_ad']}: {temiz(Y['baslik'])}"
        yuk0 = {"from": _gonderen(), "subject": ("[Deneme] " if deneme else "") + konu, "html": html_yap(Y, "deneme" if deneme else "yayin"), "text": metin_yap(Y)}
        if os.environ.get("BULTEN_YANIT", "").strip():
            yuk0["reply_to"] = os.environ["BULTEN_YANIT"].strip()
        zaman = None
        if not deneme and Y.get("yayin"):
            y = dt.datetime.fromisoformat(Y["yayin"])
            if y > dt.datetime.now(TR) + dt.timedelta(minutes=3):
                zaman = y.isoformat()
                yuk0["scheduled_at"] = y.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")      # Resend belgelerindeki biçim (UTC, Z)
        print(f"  {Y['id']}: kip {kip} · gönderilecek {len(hedef)} · {AB.ozet(bilgi)} · " + (f"{zaman} için zamanlanıyor" if zaman else "hemen gönderiliyor"))
        tamam = yinelenen = hata = 0
        kimlikler = []
        for i, (alici, cikis) in enumerate(hedef, 1):
            iz = hashlib.sha256(f"{Y['id']}|{kip}|{alici.lower()}|{surum}".encode()).hexdigest()[:32]
            h, d, basliklar = AB.kisisellestir(yuk0["html"], yuk0["text"], cikis)      # aboneye kendi "abonelikten çık" bağlantısı
            sonuc, ek = _postala(anahtar, {**yuk0, "html": h, "text": d, **({"headers": basliklar} if basliklar else {})}, alici, f"analiz-{Y['id'][:40]}-{iz}")
            if sonuc == "tamam":
                tamam += 1
                if ek:
                    kimlikler.append(ek)
            elif sonuc == "yinelenen":
                yinelenen += 1
            else:
                hata += 1
                print(f"    ✗ alıcı {i}: {ek}")
            time.sleep(0.6)       # Resend oran sınırı
        print(f"    {tamam} kabul edildi · {yinelenen} yinelenen atlandı · {hata} hata")
        if tamam or yinelenen:
            k[kip] = {"zaman": dt.datetime.now(TR).strftime("%d.%m.%Y %H:%M"), "adet": tamam + yinelenen, "hata": hata, "zamanlandi": zaman}
            if zaman:
                k[kip]["kimlikler"] = kimlikler      # Resend e-posta kimlikleri: saatinden önce durdurabilmek için (adres içermez)
        if hata and not tamam and not yinelenen:
            kod = 1
        # Zamanlanan yazının önizlemesi: sahibi saatinden önce okuyup durdurabilsin (deneme olarak zaten aldıysa yinelenmez)
        if zaman and (tamam or yinelenen) and not k.get("deneme") and not k.get("onizleme"):
            iz = hashlib.sha256(f"{Y['id']}|onizleme|{alicilar[0][0].lower()}|{surum}".encode()).hexdigest()[:32]
            sonuc, ek = _postala(anahtar, {**{a: b for a, b in yuk0.items() if a != "scheduled_at"}, "subject": "[Önizleme] " + konu,
                                           "html": html_yap(Y, "onizleme", durum.get("resend_sinama", {}).get("sonuc") == "calisiyor")},
                                 alicilar[0][0], f"analiz-{Y['id'][:40]}-{iz}")
            print("    önizleme (yalnız ilk alıcıya, hemen): " + (sonuc if sonuc != "hata" else f"hata — {ek}"))
            if sonuc != "hata":
                k["onizleme"] = {"zaman": dt.datetime.now(TR).strftime("%d.%m.%Y %H:%M")}
    (DIZIN / "durum.json").write_text(json.dumps(durum, ensure_ascii=False, indent=1), encoding="utf-8")
    return kod


def iptal(kimlikler):
    """ayar.json → "durdur" listesindeki yazılar: zamanlanmış e-postalar Resend'de iptal edilir, yazı siteden gizlenir.
    Saati geçmiş e-posta gönderilmiştir, geri alınamaz (o durumda iptal isteği hata döner ve kayda geçer)."""
    import requests
    anahtar = os.environ.get("RESEND_API_KEY", "").strip()
    durum = durum_oku()
    kayitlar = durum.setdefault("eposta", {})
    kod, islenen = 0, 0
    for kid in kimlikler:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}-[a-z0-9-]{3,80}", str(kid)):
            print("  geçersiz yazı kimliği — atlandı"); continue
        k = kayitlar.setdefault(kid, {})
        if k.get("durduruldu"):
            continue                              # daha önce işlendi
        zamanli = (k.get("yayin") or {}).get("kimlikler", [])
        tamam = hata = 0
        if zamanli and not anahtar:
            print(f"  {kid}: RESEND_API_KEY yok — zamanlanmış {len(zamanli)} e-posta iptal EDİLEMEDİ"); hata = len(zamanli)
        else:
            for eid in zamanli:
                try:
                    r = requests.post(f"{RESEND}/emails/{eid}/cancel", timeout=30, headers={"Authorization": f"Bearer {anahtar}"})
                    if r.status_code in (200, 201, 202, 204):
                        tamam += 1
                    else:
                        hata += 1
                        if hata <= 3:
                            print(f"    ✗ iptal: HTTP {r.status_code}")
                except requests.RequestException as e:
                    hata += 1
                    print(f"    ✗ iptal: bağlantı hatası ({type(e).__name__})")
                time.sleep(0.6)
        k["durduruldu"] = {"zaman": dt.datetime.now(TR).strftime("%d.%m.%Y %H:%M"), "zamanlanmis": len(zamanli), "iptal_edilen": tamam, "hata": hata}
        k["surum"] = k.get("surum", 0) + 1
        p = CIKTI / f"{kid}.json"
        if p.is_file():
            Y = json.loads(p.read_text(encoding="utf-8"))
            Y["deneme"], Y["durduruldu"] = True, True          # listede görünmez; sonraki koşular yeniden açmaz ve göndermez
            p.write_text(json.dumps(Y, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        islenen += 1
        print(f"  {kid}: durduruldu · zamanlanmış {len(zamanli)} e-postanın {tamam} tanesi iptal edildi" + (f" · {hata} İPTAL EDİLEMEDİ" if hata else ""))
        if hata:
            kod = 1
    if islenen:
        D.dizini_yaz()
        (DIZIN / "durum.json").write_text(json.dumps(durum, ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        print("  durdurulacak yeni yazı yok")
    return kod


def iptal_sina():
    """Resend'de zamanlama + iptal gerçekten çalışıyor mu? İlk alıcıya 25 dk sonrasına bir sınama e-postası zamanlar, hemen iptal eder."""
    import requests
    anahtar, alicilar = os.environ.get("RESEND_API_KEY", "").strip(), AB.sabit_liste()
    if not anahtar or not alicilar:
        print("  sınama atlandı: RESEND_API_KEY ve/veya BULTEN_ALICILAR tanımlı değil"); return 1
    simdi = dt.datetime.now(TR)
    zaman = (simdi + dt.timedelta(minutes=25)).astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    kayit = {"zaman": simdi.strftime("%d.%m.%Y %H:%M"), "zamanlama": None, "iptal": None}
    try:
        r = requests.post(f"{RESEND}/emails", timeout=30,
                          json={"from": _gonderen(), "to": [alicilar[0]], "subject": "[Sınama] Ekordion zamanlama denemesi", "scheduled_at": zaman,
                                "text": "Bu bir sınama e-postasıdır: zamanlanıp hemen iptal edilmesi gerekiyordu. Size ulaştıysa iptal çalışmamıştır."},
                          headers={"Authorization": f"Bearer {anahtar}", "Idempotency-Key": "analiz-sinama-" + simdi.strftime("%Y%m%d%H%M%S")})
        kayit["zamanlama"] = r.status_code
        eid = r.json().get("id") if r.status_code in (200, 201) else None
        if eid:
            time.sleep(1.5)
            r2 = requests.post(f"{RESEND}/emails/{eid}/cancel", timeout=30, headers={"Authorization": f"Bearer {anahtar}"})
            kayit["iptal"] = r2.status_code
    except requests.RequestException as e:
        kayit["hata"] = type(e).__name__
    tamam = kayit["zamanlama"] in (200, 201) and kayit["iptal"] in (200, 201, 202, 204)
    kayit["sonuc"] = "calisiyor" if tamam else "SORUN"
    durum = durum_oku()
    durum["resend_sinama"] = kayit
    (DIZIN / "durum.json").write_text(json.dumps(durum, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  Resend sınaması: zamanlama HTTP {kayit['zamanlama']} · iptal HTTP {kayit['iptal']} → {kayit['sonuc']}")
    return 0 if tamam else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hazirla", action="store_true")
    ap.add_argument("--gonder", action="store_true")
    ap.add_argument("--iptal", action="store_true")
    ap.add_argument("--iptal-sina", action="store_true")
    ap.add_argument("--kuru", metavar="DOSYA")
    ap.add_argument("--gun", default=dt.datetime.now(TR).strftime("%Y-%m-%d"))
    a = ap.parse_args()
    ayar = json.loads((DIZIN / "ayar.json").read_text(encoding="utf-8"))
    kip = os.environ.get("ANALIZ_KIP", "").strip() or ayar["kip"]
    print(f"Analiz e-postası — {a.gun} · kip: {kip}")
    kod = 0
    if a.iptal:
        kod = iptal(ayar.get("durdur", [])) or kod
    if a.iptal_sina:
        kod = iptal_sina() or kod
    if a.hazirla:
        hazirla(a.gun, kip, ayar)
    if a.kuru:
        y = bugunun_yazilari(a.gun)
        if not y:
            print("  yazı yok"); return 1
        Path(a.kuru).write_text(html_yap(y[0], "deneme" if kip != "yayin" else "yayin"), encoding="utf-8")
        print(f"  önizleme yazıldı: {a.kuru}")
    if a.gonder:
        kod = gonder(a.gun, kip) or kod
    return kod


if __name__ == "__main__":
    sys.exit(main())
