#!/usr/bin/env python3
"""Resmî Gazete Takibi — e-posta. İşlenmiş ama e-postası gönderilmemiş sayılardaki finans/bankacılık kararlarını abonelere gönderir.

Kullanıcı kararları (16.12.2026): ayrı e-posta, gece 01:00'de; YALNIZ ilgili karar olan günlerde (ilgili karar yoksa e-posta
gitmez, ücretsiz gönderim hakkı harcanmaz).

  python3 resmigazete/eposta.py            ayar.json'daki kipe göre gönder
      kip "deneme" → yalnız listenin İLK alıcısına (site sahibi), hemen; sayı "gönderildi" sayılmaz (yayına geçince listeye gider)
      kip "yayin"  → tüm listeye; saat 01:00'den önceyse Resend'de 01:00'e ZAMANLANIR (scheduled_at), sonraysa hemen gider
  python3 resmigazete/eposta.py --onizle   e-postanın HTML'ini resmigazete/onizleme.html'e yazar (gönderim yok)

Aynı sayı aynı kipte iki kez gönderilmez (durum.json + Resend Idempotency-Key). Zamanlanan e-posta geri alınamaz.
Adresler ASLA yazdırılmaz. Gizli değerler: RESEND_API_KEY, BULTEN_ALICILAR, ABONE_ANAHTARI, BULTEN_YANIT (ortamdan).
"""
import argparse
import datetime as dt
import hashlib
import html as H
import json
import os
import re
import sys
import time
from pathlib import Path

DIZIN = Path(__file__).resolve().parent
sys.path.insert(0, str(DIZIN))
sys.path.insert(0, str(DIZIN.parent / "haberler"))
import aboneler as AB  # noqa: E402
import rg as RG  # noqa: E402

SITE = "https://ekordion.com.tr/"
RESEND = os.environ.get("RESEND_URL", "").strip() if re.fullmatch(r"http://127\.0\.0\.1:\d+", os.environ.get("RESEND_URL", "").strip()) else "https://api.resend.com"
GONDERIM_SAATI = 1          # 01:00 TR
EN_ESKI_GUN = 3             # bundan eski sayının e-postası artık gönderilmez (bayat haber)
ONEM_AD = {3: "Önemli", 2: "", 1: "Teknik"}


def ayar():
    return RG.oku_json(DIZIN / "ayar.json", {"kip": "deneme"})


def bekleyen(durum, kip, an):
    """E-postası (bu kipte) gönderilmemiş, ilgili kararı olan sayı paketleri — eskiden yeniye."""
    out = []
    for kimlik, k in sorted(durum.get("islenen", {}).items()):
        if not k.get("adet") or durum.get("eposta", {}).get(kimlik, {}).get(kip):
            continue
        if (an.date() - dt.date.fromisoformat(kimlik[:10])).days > EN_ESKI_GUN:
            continue
        p = RG.oku_json(RG.VERI / f"{kimlik}.json", None)
        # Yalnız "metni okunamadı" notundan oluşan e-posta gönderilmez (17.12.2026'da öyle bir e-posta gitti): en az bir özet olmalı
        if p and any(k.get("durum") == "ozet" for k in p.get("kararlar", [])):
            out.append(p)
    return out


def duyuru_al(paketler):
    """ayar.json → "duyuru": {"kimlik": "<sayı>", "metin": "…"} — yalnız o sayının e-postasının başında gösterilen tek seferlik not."""
    d = ayar().get("duyuru") or {}
    return str(d.get("metin") or "").strip() if d.get("kimlik") in {p["kimlik"] for p in paketler} else ""


def sayi_adi(p):
    return f"{RG.tarih_yazi(p['tarih'])} · Sayı {p['sayi']}" + (f" ({p['mukerrer']})" if p.get("mukerrer") else "")


def konu_yap(paketler):
    n = sum(len(p["kararlar"]) for p in paketler)
    son = paketler[-1]
    ilk = next((k for p in reversed(paketler) for k in p["kararlar"] if k.get("durum") == "ozet"), None)
    kuyruk = f": {ilk['baslik']}" if ilk else ""
    konu = f"Resmî Gazete {RG.tarih_yazi(son['tarih'])} — finans ve bankacılıkta {n} karar{kuyruk}"
    return konu if len(konu) <= 150 else konu[:147].rsplit(" ", 1)[0] + "…"


def html_yap(paketler, bicim):
    e = H.escape
    n = sum(len(p["kararlar"]) for p in paketler)
    son = paketler[-1]
    on = next((k.get("ozet", "") for p in reversed(paketler) for k in p["kararlar"] if k.get("durum") == "ozet"), "")
    P = [f"""<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Resmî Gazete Takibi</title></head>
<body style="margin:0;padding:0;background:#F3F5F9;">
<span style="display:none;max-height:0;overflow:hidden;opacity:0;color:#F3F5F9;">{e(on[:150])}</span>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#F3F5F9;">
<tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="width:100%;max-width:640px;background:#FFFFFF;border-radius:10px;overflow:hidden;font-family:Arial,Helvetica,sans-serif;">
<tr><td style="background:#0B0E14;padding:22px 28px;">
  <div style="color:#FF9E1B;font-size:20px;font-weight:700;letter-spacing:.2px;">Ekordion · Resmî Gazete Takibi</div>
  <div style="color:#9AA4B2;font-size:13px;margin-top:4px;">{e(RG.tarih_yazi(son['tarih']))} · finans ve bankacılıkla ilgili {n} karar</div>
</td></tr>
<tr><td style="padding:22px 28px 4px;">"""]
    if bicim == "deneme":
        P.append('<div style="background:#FFF4E0;border:1px solid #FFCF87;border-radius:8px;padding:10px 14px;font-size:13px;line-height:1.5;color:#7A4B00;margin-bottom:16px;">'
                 '<b>Deneme gönderimi.</b> Bu e-posta yalnız size geldi; liste henüz almadı.</div>')
    duyuru = duyuru_al(paketler)
    if duyuru:
        P.append('<div style="background:#EEF3FA;border:1px solid #C9D7EA;border-radius:8px;padding:11px 14px;font-size:14px;line-height:1.55;color:#1C3044;margin-bottom:16px;">'
                 + e(duyuru) + "</div>")
    for p in paketler:
        P.append(f'<div style="font-size:12.5px;font-weight:700;color:#55627A;letter-spacing:.3px;text-transform:uppercase;margin:6px 0 10px;">'
                 f'<a href="{e(p["url"])}" style="color:#55627A;text-decoration:none;">{e(sayi_adi(p))}</a> · {p["toplam"]} karardan {len(p["kararlar"])}\'i ilgili</div>')
        for k in p["kararlar"]:
            P.append('<div style="border:1px solid #E4E9F2;border-left:4px solid ' + ("#D40031" if k.get("onem") == 3 else "#1C3044" if k.get("durum") == "ozet" else "#C9D2E0")
                     + ';border-radius:8px;padding:14px 16px;margin:0 0 14px;">')
            rozet = " · ".join(x for x in [k.get("kurum", ""), k.get("tur", ""), ONEM_AD.get(k.get("onem"), "")] if x)
            if rozet:
                P.append(f'<div style="font-size:11.5px;color:#6B7689;margin-bottom:5px;">{e(rozet)}</div>')
            if k.get("durum") == "ozet":
                P.append(f'<div style="font-size:17px;line-height:1.35;font-weight:700;color:#1A2233;margin-bottom:7px;">{e(k["baslik"])}</div>'
                         f'<div style="font-size:14.5px;line-height:1.6;color:#27303F;margin-bottom:8px;">{e(k["ozet"])}</div>')
                P += [f'<div style="font-size:14px;line-height:1.55;color:#27303F;margin-bottom:4px;">• {e(d)}</div>' for d in k["detay"]]
                if k.get("yururluk"):
                    P.append(f'<div style="font-size:13px;color:#55627A;margin-top:7px;"><b>Yürürlük:</b> {e(k["yururluk"])}</div>')
                if k.get("atiflar"):
                    P.append('<div style="background:#F6F8FB;border-radius:6px;padding:10px 12px;margin-top:11px;">'
                             '<div style="font-size:12px;font-weight:700;color:#1C3044;margin-bottom:6px;">Atıf yapılan mevzuat ne diyor?</div>')
                    for a in k["atiflar"]:
                        ad = f'<a href="{e(a["url"])}" style="color:#1C3044;">{e(a["kunye"])}</a>' if a.get("url") else e(a["kunye"])
                        P.append(f'<div style="font-size:13px;line-height:1.55;color:#27303F;margin-bottom:5px;"><b>{ad}:</b> {e(a["aciklama"])}</div>')
                    P.append("</div>")
            else:
                P.append(f'<div style="font-size:15px;line-height:1.45;font-weight:700;color:#1A2233;margin-bottom:6px;">{e(k["ad"])}</div>'
                         f'<div style="font-size:13px;line-height:1.5;color:#6B7689;">{e(k.get("not", ""))}</div>')
            P.append(f'<div style="font-size:12.5px;margin-top:10px;color:#6B7689;">Resmî metin: <a href="{e(k["url"])}" style="color:#1F5FA8;">{e(k["ad"][:110] + ("…" if len(k["ad"]) > 110 else ""))}</a></div></div>')
    P.append(f"""</td></tr>
<tr><td align="center" style="padding:8px 28px 22px;">
  <a href="{SITE}resmi-gazete.html#{e(son['kimlik'])}" style="display:inline-block;background:#FF9E1B;color:#0B0E14;font-size:14px;font-weight:700;text-decoration:none;padding:11px 22px;border-radius:7px;">Sitede aç ve arşive bak →</a>
</td></tr>
<tr><td style="background:#F8F9FC;padding:16px 28px;color:#8A93A6;font-size:11.5px;line-height:1.6;">
  Bu özet, Resmî Gazete'nin o günkü sayısından otomatik üretilir: kararlar finans ve bankacılık sektörüyle ilgisine göre seçilir,
  atıf yapılan kanun ve düzenlemelerin güncel metni mevzuat.gov.tr'den okunur, özetteki sayılar kaynak metinle otomatik karşılaştırılır.
  Bağlayıcı olan Resmî Gazete'deki metindir; bu özet bilgi amaçlıdır, hukuki görüş değildir. Yalnız ilgili karar olan günlerde gönderilir.<br>
  Kaynak: <a href="https://www.resmigazete.gov.tr" style="color:#8A93A6;">resmigazete.gov.tr</a> ·
  <a href="https://www.mevzuat.gov.tr" style="color:#8A93A6;">mevzuat.gov.tr</a> · <a href="https://ekordion.com.tr" style="color:#8A93A6;">ekordion.com.tr</a><br>
  Bu e-postaları almak istemiyorsanız yanıtlayarak bildirmeniz yeterli.
</td></tr>
</table></td></tr></table></body></html>""")
    return "".join(P)


def metin_yap(paketler):
    P = ["Ekordion · Resmî Gazete Takibi", ""] + ([duyuru_al(paketler), ""] if duyuru_al(paketler) else [])
    for p in paketler:
        P += [sayi_adi(p).upper(), ""]
        for k in p["kararlar"]:
            if k.get("durum") == "ozet":
                P += [k["baslik"], k["ozet"]] + ["- " + d for d in k["detay"]]
                if k.get("yururluk"):
                    P.append("Yürürlük: " + k["yururluk"])
                P += [f"  {a['kunye']}: {a['aciklama']}" for a in k.get("atiflar", [])]
            else:
                P += [k["ad"], k.get("not", "")]
            P += ["Resmî metin: " + k["url"], ""]
    P += [f"Sitede: {SITE}resmi-gazete.html", "", "Bağlayıcı olan Resmî Gazete'deki metindir; bu özet bilgi amaçlıdır.",
          "Bu e-postaları almak istemiyorsanız yanıtlayarak bildirmeniz yeterli."]
    return "\n".join(P)


def _postala(anahtar, yuk, alici, iz):
    """→ ("tamam" | "yinelenen" | "hata", açıklama). Adres ASLA yazdırılmaz."""
    import requests
    r = sorun = None
    for deneme in range(3):
        try:
            r = requests.post(f"{RESEND}/emails", json={**yuk, "to": [alici]}, timeout=30, headers={"Authorization": f"Bearer {anahtar}", "Idempotency-Key": iz})
        except requests.RequestException as e:
            r, sorun = None, f"bağlantı hatası ({type(e).__name__})"
        if r is not None and r.status_code not in (429, 500, 502, 503, 504):
            break
        time.sleep(float(os.environ.get("ANALIZ_BEKLE", "2")) * (deneme + 1))
    if r is None:
        return "hata", sorun
    if r.status_code in (200, 201):
        return "tamam", None
    if r.status_code == 409:
        return "yinelenen", None
    try:
        tur = r.json().get("name") or r.json().get("error") or ""
    except Exception:
        tur = ""
    return "hata", f"HTTP {r.status_code} {str(tur)[:60]}"


def gonder():
    kip = os.environ.get("RG_KIP", "").strip() or ayar().get("kip", "deneme")
    kip = kip if kip in ("deneme", "yayin") else "deneme"
    an = RG.simdi()
    durum = RG.oku_json(RG.DURUM, {})
    paketler = bekleyen(durum, kip, an)
    if not paketler:
        print("  Gönderilecek yeni Resmî Gazete özeti yok (ilgili karar yok ya da zaten gönderildi)."); return 0
    anahtar = os.environ.get("RESEND_API_KEY", "").strip()
    alicilar, bilgi = AB.alicilar() if anahtar else ([], {})
    if not anahtar or not alicilar:
        print("  E-posta atlandı: RESEND_API_KEY ve/veya BULTEN_ALICILAR tanımlı değil."); return 0
    deneme = kip != "yayin"
    hedef = alicilar[:1] if deneme else alicilar
    konu = konu_yap(paketler)
    yuk0 = {"from": os.environ.get("BULTEN_GONDEREN", "").strip() or "Ekordion <bulten@ekordion.com.tr>",
            "subject": ("[Deneme] " if deneme else "") + konu, "html": html_yap(paketler, "deneme" if deneme else "yayin"), "text": metin_yap(paketler)}
    if os.environ.get("BULTEN_YANIT", "").strip():
        yuk0["reply_to"] = os.environ["BULTEN_YANIT"].strip()
    # Zamanlama: son sayının günü 01:00 TR. O saat henüz gelmediyse zamanla; geçtiyse hemen gönder.
    saat = dt.datetime.combine(dt.date.fromisoformat(paketler[-1]["tarih"]), dt.time(GONDERIM_SAATI, 0), TR_)
    zaman = None
    if not deneme and saat > an + dt.timedelta(minutes=3):
        zaman = saat.isoformat()
        yuk0["scheduled_at"] = saat.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    kimlikler = "+".join(p["kimlik"] for p in paketler)
    print(f"  {kimlikler}: kip {kip} · gönderilecek {len(hedef)} · {AB.ozet(bilgi)} · " + (f"{zaman} için zamanlanıyor" if zaman else "hemen gönderiliyor"))
    tamam = yinelenen = hata = 0
    for i, (alici, cikis) in enumerate(hedef, 1):
        iz = hashlib.sha256(f"{kimlikler}|{kip}|{alici.lower()}".encode()).hexdigest()[:32]
        h, d, basliklar = AB.kisisellestir(yuk0["html"], yuk0["text"], cikis)
        sonuc, ek = _postala(anahtar, {**yuk0, "html": h, "text": d, **({"headers": basliklar} if basliklar else {})}, alici, f"rg-{iz}")
        if sonuc == "tamam":
            tamam += 1
        elif sonuc == "yinelenen":
            yinelenen += 1
        else:
            hata += 1
            print(f"    ✗ alıcı {i}: {ek}")
        time.sleep(0.6)
    print(f"    {tamam} kabul edildi · {yinelenen} yinelenen atlandı · {hata} hata")
    if tamam or yinelenen:
        kayit = {"zaman": an.strftime("%d.%m.%Y %H:%M"), "adet": tamam + yinelenen, "hata": hata, "zamanlandi": zaman}
        for p in paketler:
            durum.setdefault("eposta", {}).setdefault(p["kimlik"], {})[kip] = kayit
        for k in sorted(durum["eposta"])[:-120]:
            del durum["eposta"][k]
        RG.yaz_json(RG.DURUM, durum)
    return 1 if hata and not tamam and not yinelenen else 0


TR_ = RG.TR


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--onizle", action="store_true")
    a = ap.parse_args()
    if a.onizle:
        durum = RG.oku_json(RG.DURUM, {})
        paketler = bekleyen({**durum, "eposta": {}}, "deneme", RG.simdi()) or [p for p in (RG.oku_json(f, None) for f in sorted(RG.VERI.glob("*.json"))[-2:]) if p and p.get("kararlar")]
        if not paketler:
            print("  Önizlenecek sayı yok."); return 0
        (DIZIN / "onizleme.html").write_text(html_yap(paketler, "deneme"), encoding="utf-8")
        print("  konu:", konu_yap(paketler)); print("  →", DIZIN / "onizleme.html")
        return 0
    return gonder()


if __name__ == "__main__":
    sys.exit(main())
