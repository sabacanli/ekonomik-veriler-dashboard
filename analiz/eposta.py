#!/usr/bin/env python3
"""Analiz yazısı — e-posta  (bulutta, analiz.yml; uret.py'den ve site yayınından SONRA çalışır)

  --hazirla   bugünün yazısındaki grafikleri e-posta için PNG'ye çevirir (site/data/analiz/<id>-g<n>.png); kip 'yayin' ise
              deneme işaretini kaldırır ve dizini yeniler. Dosyalar commit'lenip siteyle birlikte yayımlanır.
  --gonder    yazıyı Resend ile gönderir:
                kip 'deneme' → yalnız listenin İLK alıcısına (site sahibi), hemen, konu "[Deneme] …"
                kip 'yayin'  → tüm listeye; yayın saati gelecekteyse o saate ZAMANLANIR (Resend scheduled_at), geçmişse hemen
              Aynı yazı aynı kipte bir alıcıya ikinci kez gitmez (Idempotency-Key + analiz/durum.json kaydı).
  --kuru DOSYA  göndermeden HTML önizlemeyi dosyaya yazar

Ortam: RESEND_API_KEY, BULTEN_ALICILAR (secret — adresler ASLA yazdırılmaz), BULTEN_YANIT, BULTEN_GONDEREN.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

DIZIN = Path(__file__).resolve().parent
sys.path.insert(0, str(DIZIN))
import derle as D        # noqa: E402

KOK = DIZIN.parent
CIKTI = KOK / "site" / "data" / "analiz"
TR = dt.timezone(dt.timedelta(hours=3))
SITE = "https://ekordion.com.tr/"
ADRES_DESENI = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$")
RENK = ["#D40031", "#1C3044", "#5E8BC5", "#B99464", "#9AA4B2", "#2E7D5B"]
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]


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
        ax.annotate(m["metin"], (x, m["y"]), xytext=(7, 0), textcoords="offset points", va="center", fontsize=9, fontweight="bold", color=r)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}".replace(",", ".") if abs(v) >= 100 or float(v).is_integer() else f"{v:.1f}".replace(".", ",")))
    ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=8))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%m.%Y"))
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


def hazirla(gun, kip):
    n = 0
    for Y in bugunun_yazilari(gun):
        if kip == "yayin" and Y.get("deneme"):
            Y.pop("deneme")
            (CIKTI / f"{Y['id']}.json").write_text(json.dumps(Y, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            print(f"  {Y['id']}: deneme işareti kaldırıldı (kip: yayin)")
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
def html_yap(Y, deneme):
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
    if deneme:
        P.append('<div style="background:#FFF4E0;border:1px solid #FFCF87;border-radius:8px;padding:10px 14px;font-size:13px;color:#7A4B00;margin-bottom:18px;">'
                 '<b>Deneme gönderimi.</b> Bu e-posta yalnız size geldi; liste henüz almadı. Uygun bulursanız Claude oturumunda '
                 '“analiz yazılarını listeye aç” yazmanız yeterli.</div>')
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
        elif b["tip"] == "grafik":
            g += 1
            P.append(f'<div style="margin:18px 0 4px;font-size:15px;font-weight:700;color:#1A2233;">{b["baslik"]}</div>'
                     + (f'<div style="font-size:12px;color:#6B7689;margin-bottom:6px;">{b["aciklama"]}</div>' if b.get("aciklama") else "")
                     + f'<a href="{bag}"><img src="{SITE}data/analiz/{Y["id"]}-g{g}.png" alt="{temiz(b["baslik"])}" width="584" '
                       'style="display:block;width:100%;max-width:584px;height:auto;border:1px solid #EDF0F4;border-radius:6px;margin-bottom:16px;"></a>')
    dg = Y["dogrulama"]
    P.append(f"""</td></tr>
<tr><td align="center" style="padding:14px 28px 24px;">
  <a href="{bag}" style="display:inline-block;background:#FF9E1B;color:#0B0E14;font-size:14px;font-weight:700;text-decoration:none;padding:11px 22px;border-radius:7px;">Yazıyı sitede aç →</a>
</td></tr>
<tr><td style="background:#F8F9FC;padding:16px 28px;color:#8A93A6;font-size:11.5px;line-height:1.6;">
  Bu yazıdaki {dg['olgu']} rakamın tamamı yayımlanmadan önce kaynağındaki veriyle otomatik olarak karşılaştırıldı; her rakamın
  kaynağı sitedeki sürümde listelenir. Yazı otomatik üretilir; bilgi amaçlıdır, yatırım tavsiyesi değildir.
  Veriler ve grafikler: <a href="https://ekordion.com.tr" style="color:#8A93A6;">ekordion.com.tr</a><br>
  Kaynaklar: {" · ".join(f'<a href="{k["url"]}" style="color:#8A93A6;">{k["ad"]}</a>' for k in Y["kaynaklar"])}<br>
  Bu e-postaları almak istemiyorsanız yanıtlayarak bildirmeniz yeterli.
</td></tr>
</table></td></tr></table></body></html>""")
    return "".join(P)


def metin_yap(Y):
    P = [f"Ekordion · {Y['tur_ad']} · {tarih_yazi(Y['tarih'])}", "", temiz(Y["baslik"]).upper(), "", temiz(Y["spot"]), ""]
    for b in Y["bloklar"]:
        if b["tip"] == "h":
            P += ["", temiz(b["metin"]).upper()]
        elif b["tip"] == "p":
            P += [temiz(b["metin"]), ""]
        elif b["tip"] == "kutu":
            P += [temiz(b["baslik"]) + ":"] + ["- " + temiz(m) for m in b["maddeler"]] + [""]
        elif b["tip"] == "tablo":
            P += [temiz(b["baslik"])] + ["  " + " | ".join(temiz(c) for c in s) for s in b["satirlar"]] + [""]
        elif b["tip"] == "grafik":
            P += [f"[Grafik: {temiz(b['baslik'])} — sitede]", ""]
    P += [f"Yazının grafikli sürümü: {SITE}analiz.html#{Y['id']}", "",
          "Rakamlar yayımlanmadan önce veriyle otomatik karşılaştırılmıştır. Yatırım tavsiyesi değildir."]
    return "\n".join(P)


def alicilari_oku():
    ham = [x.strip() for x in re.split(r"[,;\s]+", os.environ.get("BULTEN_ALICILAR", "")) if x.strip()]
    return list(dict.fromkeys(x for x in ham if ADRES_DESENI.match(x)))


def durum_oku():
    try:
        return json.loads((DIZIN / "durum.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def gonder(gun, kip):
    import requests
    anahtar, alicilar = os.environ.get("RESEND_API_KEY", "").strip(), alicilari_oku()
    yazilar = bugunun_yazilari(gun)
    if not yazilar:
        print(f"  {gun} için yazı yok — e-posta gönderilmiyor"); return 0
    if not anahtar or not alicilar:
        print("  E-posta atlandı: RESEND_API_KEY ve/veya BULTEN_ALICILAR tanımlı değil."); return 0
    durum = durum_oku()
    kayitlar = durum.setdefault("eposta", {})
    kod = 0
    for Y in yazilar:
        if kayitlar.get(Y["id"], {}).get(kip):
            print(f"  {Y['id']}: bu kipte ({kip}) daha önce gönderilmiş — atlanıyor"); continue
        deneme = kip != "yayin"
        hedef = alicilar[:1] if deneme else alicilar
        konu = ("[Deneme] " if deneme else "") + f"{Y['tur_ad']}: {temiz(Y['baslik'])}"
        yuk0 = {"from": os.environ.get("BULTEN_GONDEREN", "").strip() or "Ekordion Analiz <bulten@ekordion.com.tr>",
                "subject": konu, "html": html_yap(Y, deneme), "text": metin_yap(Y)}
        if os.environ.get("BULTEN_YANIT", "").strip():
            yuk0["reply_to"] = os.environ["BULTEN_YANIT"].strip()
        zaman = None
        if not deneme and Y.get("yayin"):
            y = dt.datetime.fromisoformat(Y["yayin"])
            if y > dt.datetime.now(TR) + dt.timedelta(minutes=3):
                zaman = y.isoformat()
                yuk0["scheduled_at"] = zaman
        print(f"  {Y['id']}: kip {kip} · alıcı {len(hedef)} (listede {len(alicilar)}) · " + (f"{zaman} için zamanlanıyor" if zaman else "hemen gönderiliyor"))
        tamam = yinelenen = hata = 0
        for i, alici in enumerate(hedef, 1):
            iz = hashlib.sha256(f"{Y['id']}|{kip}|{alici.lower()}".encode()).hexdigest()[:32]
            try:
                r = requests.post("https://api.resend.com/emails", json={**yuk0, "to": [alici]}, timeout=30,
                                  headers={"Authorization": f"Bearer {anahtar}", "Idempotency-Key": f"analiz-{Y['id'][:40]}-{iz}"})
                if r.status_code in (200, 201):
                    tamam += 1
                elif r.status_code == 409:
                    yinelenen += 1
                else:
                    hata += 1
                    try:
                        tur = r.json().get("name") or r.json().get("error") or ""
                    except Exception:
                        tur = ""
                    print(f"    ✗ alıcı {i}: HTTP {r.status_code} {str(tur)[:60]}")       # yanıt gövdesi adres içerebilir: yazdırma
            except requests.RequestException as e:
                hata += 1
                print(f"    ✗ alıcı {i}: bağlantı hatası ({type(e).__name__})")
            time.sleep(0.6)       # Resend oran sınırı
        print(f"    {tamam} kabul edildi · {yinelenen} yinelenen atlandı · {hata} hata")
        if tamam or yinelenen:
            kayitlar.setdefault(Y["id"], {})[kip] = {"zaman": dt.datetime.now(TR).strftime("%d.%m.%Y %H:%M"), "adet": tamam + yinelenen,
                                                     "hata": hata, "zamanlandi": zaman}
        if hata and not tamam and not yinelenen:
            kod = 1
    (DIZIN / "durum.json").write_text(json.dumps(durum, ensure_ascii=False, indent=1), encoding="utf-8")
    return kod


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hazirla", action="store_true")
    ap.add_argument("--gonder", action="store_true")
    ap.add_argument("--kuru", metavar="DOSYA")
    ap.add_argument("--gun", default=dt.datetime.now(TR).strftime("%Y-%m-%d"))
    a = ap.parse_args()
    kip = os.environ.get("ANALIZ_KIP", "").strip() or json.loads((DIZIN / "ayar.json").read_text(encoding="utf-8"))["kip"]
    print(f"Analiz e-postası — {a.gun} · kip: {kip}")
    if a.hazirla:
        hazirla(a.gun, kip)
    if a.kuru:
        y = bugunun_yazilari(a.gun)
        if not y:
            print("  yazı yok"); return 1
        Path(a.kuru).write_text(html_yap(y[0], kip != "yayin"), encoding="utf-8")
        print(f"  önizleme yazıldı: {a.kuru}")
    if a.gonder:
        return gonder(a.gun, kip)
    return 0


if __name__ == "__main__":
    sys.exit(main())
