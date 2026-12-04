#!/usr/bin/env python3
"""Alıcı listesi — sabit liste + siteden abone olanlar. Bülten ve analiz e-postalarını gönderen betikler buradan okur.

  sabit liste : BULTEN_ALICILAR secret'ı (site sahibinin elle yazdığı adresler; İLK adres site sahibidir — deneme, test ve
                önizleme gönderimleri ona gider)
  aboneler    : abone.ekordion.com.tr (cloudflare/abone) — siteden kendi kaydolup e-postayla ONAYLAYANLAR ve site sahibinin
                yönetim sayfasından ekledikleri. ABONE_ANAHTARI secret'ı ile okunur.

Kurallar
- Adresler ASLA yazdırılmaz ve hiçbir dosyaya yazılmaz (depo ve Actions günlükleri herkese açık). Yalnız sayılar yazılır.
- Abone sunucusuna ulaşılamazsa yalnız sabit listeye gönderilir (bülten aksamaz); durum dosyasına "erisim: false" düşer.
- Abonelikten çıkan adres sabit listede olsa da gönderilmez (sunucu çıkanların özetini verir).
- Abone listesinden gelen her alıcının e-postasında kendi "abonelikten çık" bağlantısı ve tek tıkla çıkış başlığı bulunur.
- ABONE_ANAHTARI tanımlı değilse davranış eskisiyle aynıdır: yalnız sabit liste.

Sayılar haberler/abone_durum.json'a yazılır (adres içermez); sabah kontrolcüsü ücretsiz e-posta sınırına yaklaşılınca uyarır.
"""
import datetime as dt
import hashlib
import json
import os
import re
import time
from pathlib import Path

ADRES = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$")
VARSAYILAN_URL = "https://abone.ekordion.com.tr"
DURUM = Path(__file__).resolve().parent / "abone_durum.json"
SITE_ABONE = "https://ekordion.com.tr/abone.html"
TR = dt.timezone(dt.timedelta(hours=3))
# E-postaların altındaki eski "yanıtlayarak bildirin" cümleleri: abone listesinden gelen alıcıda çıkış bağlantısıyla değiştirilir
ESKI_CUMLELER = ("Bu bülteni almak istemiyorsanız bu e-postayı yanıtlayarak bildirmeniz yeterli.",
                 "Bu e-postaları almak istemiyorsanız yanıtlayarak bildirmeniz yeterli.")


def sabit_liste():
    ham = [x.strip() for x in re.split(r"[,;\s]+", os.environ.get("BULTEN_ALICILAR", "")) if x.strip()]
    return list(dict.fromkeys(x for x in ham if ADRES.match(x)))


def abone_url():
    """Abone sunucusunun adresi. Anahtar yalnız kendi alan adımıza (ya da yerel sınama sunucusuna) gönderilir."""
    u = os.environ.get("ABONE_URL", "").strip().rstrip("/")
    return u if re.fullmatch(r"https://[a-z0-9\-]+(\.[a-z0-9\-]+)*\.(ekordion\.com\.tr|workers\.dev)|http://127\.0\.0\.1:\d+", u) else VARSAYILAN_URL


def aboneleri_al():
    """→ {"aboneler": [(adres, çıkış anahtarı)], "cikanlar": {sha256}, "sayilar": {…}}
       · None: ABONE_ANAHTARI tanımlı değil (özellik kapalı) · False: tanımlı ama sunucuya ulaşılamadı / yetki reddedildi."""
    anahtar = os.environ.get("ABONE_ANAHTARI", "").strip()
    if not anahtar:
        return None
    import requests
    for deneme in range(3):
        try:
            r = requests.get(abone_url() + "/liste", timeout=20, headers={"Authorization": f"Bearer {anahtar}", "User-Agent": "ekordion-bulten"})
            if r.status_code == 200:
                v = r.json()
                return {"aboneler": [(x["e"], x["k"]) for x in v.get("aboneler", [])
                                     if isinstance(x, dict) and ADRES.match(str(x.get("e", ""))) and re.fullmatch(r"[0-9a-f]{32}", str(x.get("k", "")))],
                        "cikanlar": {str(c) for c in v.get("cikanlar", [])}, "sayilar": v.get("sayilar", {}) or {}}
            if r.status_code in (401, 403):
                print(f"  ~ abone listesi: yetki reddedildi (HTTP {r.status_code}) — ABONE_ANAHTARI sunucudakiyle aynı mı?")
                return False
        except Exception as e:
            print(f"  ~ abone listesi okunamadı ({type(e).__name__}), deneme {deneme + 1}/3")
        time.sleep(float(os.environ.get("ANALIZ_BEKLE", "3")) * (deneme + 1))
    return False


def alicilar():
    """→ ([(adres, çıkış anahtarı | None)], bilgi). Sıra: önce sabit liste (ilk alıcı = site sahibi), sonra aboneler."""
    sabit = sabit_liste()
    ab = aboneleri_al()
    bilgi = {"sabit": len(sabit), "abone": 0, "toplam": len(sabit), "erisim": None if ab is None else bool(ab), "sayilar": {}}
    if not ab:
        return [(e, None) for e in sabit], bilgi
    anahtar = {e.lower(): k for e, k in ab["aboneler"]}
    out, gorulen = [], set()
    for e in sabit:
        if hashlib.sha256(e.lower().encode()).hexdigest() in ab["cikanlar"]:
            continue                                  # sabit listede duruyor ama kendisi abonelikten çıkmış
        out.append((e, anahtar.get(e.lower())))
        gorulen.add(e.lower())
    n_sabit = len(out)
    for e, k in ab["aboneler"]:
        if e.lower() not in gorulen:
            out.append((e, k))
            gorulen.add(e.lower())
    bilgi.update(sabit=n_sabit, abone=len(out) - n_sabit, toplam=len(out), sayilar=ab["sayilar"])
    return out, bilgi


def cikis_url(k):
    return f"{abone_url()}/cik?k={k}"


def kisisellestir(html, duz, k):
    """Alıcıya özel alt bilgi → (html, düz metin, e-posta başlıkları). k yoksa (yalnız sabit listede) e-posta olduğu gibi kalır."""
    if not k:
        return html, duz, {}
    url = cikis_url(k)
    yeni_html = (f'Bu e-postaları almak istemiyorsanız <a href="{url}" style="color:inherit;">abonelikten çıkabilirsiniz</a>. '
                 f'Size iletildiyse <a href="{SITE_ABONE}" style="color:inherit;">buradan abone olabilirsiniz</a>.')
    yeni_duz = f"Abonelikten çıkmak için: {url}\nSize iletildiyse abone olmak için: {SITE_ABONE}"
    for c in ESKI_CUMLELER:
        html, duz = html.replace(c, yeni_html), duz.replace(c, yeni_duz)
    if url not in html:                               # şablonda o cümle yoksa çıkış bağlantısı yine de eklenir (bağlantısız e-posta gitmez)
        ek = f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:11.5px;color:#8A93A6;text-align:center;padding:10px 12px;">{yeni_html}</div>'
        html = html.replace("</body>", ek + "</body>") if "</body>" in html else html + ek
    if url not in duz:
        duz = duz.rstrip("\n") + "\n\n" + yeni_duz
    return html, duz, {"List-Unsubscribe": f"<{url}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}


def durum_yaz(bilgi, kota_hatasi=0):
    """Sayıları haberler/abone_durum.json'a yazar (adres yok). Sayılar değişmediyse dosyaya dokunmaz (boş commit olmasın)."""
    s = bilgi.get("sayilar", {})
    yeni = {"toplam": bilgi["toplam"], "sabit": bilgi["sabit"], "abone": bilgi["abone"], "erisim": bilgi["erisim"],
            "onayli": s.get("onayli"), "bekliyor": s.get("bekliyor"), "sirada": s.get("sirada"), "sinir": s.get("sinir"), "kota_hatasi": kota_hatasi}
    try:
        eski = json.loads(DURUM.read_text(encoding="utf-8"))
    except Exception:
        eski = {}
    if {k: eski.get(k) for k in yeni} == yeni:
        return False
    DURUM.write_text(json.dumps({**yeni, "zaman": dt.datetime.now(TR).strftime("%d.%m.%Y %H:%M")}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return True


def ozet(bilgi):
    """Günlüğe yazılacak tek satır (yalnız sayılar)."""
    if bilgi["erisim"] is None:
        return f"alıcı {bilgi['toplam']} (sabit liste; abone listesi tanımlı değil)"
    if bilgi["erisim"] is False:
        return f"alıcı {bilgi['toplam']} (yalnız sabit liste — ABONE LİSTESİNE ULAŞILAMADI)"
    s = bilgi["sayilar"]
    return (f"alıcı {bilgi['toplam']} (sabit {bilgi['sabit']} + abone {bilgi['abone']}; defterde onaylı {s.get('onayli', 0)}, "
            f"onay bekleyen {s.get('bekliyor', 0)}, sırada {s.get('sirada', 0)}, sınır {s.get('sinir', '?')})")
