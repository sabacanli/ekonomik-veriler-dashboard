#!/usr/bin/env python3
"""YouTube piyasa notu — seçili kanalların son 24 saatteki videolarından ÖZEL günlük not (yalnız site sahibine e-posta).

Ne yapar:
  1. KANALLAR'daki kanalların pencere içindeki yüklemelerini listeler (YouTube Data API; anahtar: YOUTUBE_API_KEY).
  2. Başlık + açıklamaya bakıp yalnız ilgili olanları seçer (Gemini, metin): siyasi/ekonomik ANALİZ içeren, özellikle dolar,
     altın (XAU), gümüş (XAG), gelişen ülke para birimleri ve Türk lirası hakkındaki videolar. Her video özetlenmez.
  3. Seçilen videoları Gemini'ye doğrudan YouTube bağlantısıyla izletir, Türkçe yapılandırılmış özet alır.
  4. Notu Resend ile TEK alıcıya yollar (OZEL_ALICI; yoksa BULTEN_ALICILAR'ın ilk adresi = site sahibi). Liste abonelerine GİTMEZ, siteye YAZILMAZ.

Pencere durumsuzdur: her koşu, bitmiş son 24 saatlik dilimi işler (dilim sınırı her gün 04:00 UTC = 07:00 TR). Koşu gecikse de
aynı dilimi işler; iki koşu aynı videoyu iki ayrı güne yazmaz. Kaçan gün: --gun YYYY-AA-GG (dilimin BİTTİĞİ gün).

Gizlilik: depo ve Actions günlükleri herkese açıktır → günlüğe yalnız sayılar, video kimlikleri ve harcama yazılır;
özet metni ve alıcı adresi ASLA yazdırılmaz. Çıkan not bir dosyaya yalnız --kuru ile (yerel deneme) yazılır.

Özetler konuşmacıların görüşüdür; rakamlar doğrulanmaz. Not bunu açıkça söyler.

Kullanım:  python youtube_izle/izle.py                 (bulut: listele, seç, özetle, gönder)
           python youtube_izle/izle.py --kuru not.html  (göndermeden HTML'i dosyaya yaz)
           python youtube_izle/izle.py --gun 2026-12-07 --azami 4
"""
import argparse
import datetime as dt
import html
import json
import os
import re
import sys
from pathlib import Path

import requests

KOK = Path(__file__).resolve().parent.parent
KANALLAR = [                                   # (ad, kanal kimliği) — kullanıcının seçtiği kanallar (07.12.2026)
    ("Bianco Research", "UCsHvbh9xvK12_1-A6GeY3qQ"),
    ("Bloomberg Podcasts", "UChF5O40UBqAc82I7-i5ig6A"),
]
MODEL = os.environ.get("YOUTUBE_NOT_MODEL", "").strip() or "gemini-3.8-flash"
GEMINI = "https://generativelanguage.googleapis.com/v1beta/interactions"
YT = "https://www.googleapis.com/youtube/v3"
TR = dt.timezone(dt.timedelta(hours=3))
DILIM_SAAT = 4                                 # dilim sınırı (UTC saati) → 07:00 TR
AZAMI_VIDEO = 8                                # bir notta en çok bu kadar video özetlenir
AZAMI_DAKIKA = 240                             # … ve toplam en çok bu kadar dakika izlenir (harcama tavanı)
EN_KISA_SN = 75                                # bundan kısa videolar (Shorts) seçmeye girmez
EN_AZ_PUAN = 3                                 # seçmede 1–5 puan; bunun altı özetlenmez
KARE_HIZI = 0.2                                # saniyede kare (5 sn'de bir): ses tam, görüntü seyrek → saniyede ~39 belirteç (varsayılan ~93; ölçüm 06.12.2026)
FIYAT = (0.75, 3.75)                           # USD / milyon belirteç (girdi, çıktı) — gemini-3.8-flash, 31.12.2026'ya kadar

SECME_SISTEM = """Türkiye'de bir bankanın hazine masasında çalışan bir profesyonel için YouTube videolarını eliyorsun. \
Sana son 24 saatte yüklenen videoların numaralı listesi verilecek (kanal, süre, başlık, açıklamanın başı).

Yalnız şunları seç: siyasi ya da ekonomik açıdan ANALİZ içeren ve piyasaları ilgilendiren videolar. Öncelik sırasıyla: \
ABD doları (dolar endeksi, Fed, ABD tahvil faizleri), altın (XAU), gümüş (XAG), gelişen ülke para birimleri, Türk lirası ve \
Türkiye; ardından küresel makro, merkez bankaları, petrol, jeopolitik riskin piyasa etkisi.

Seçme: tek bir şirketin haberi (bilanço, CEO, ürün), sektör/teknoloji sohbeti, yapay zekâ gündemi, kişisel finans, yaşam tarzı, \
spor, belgesel/dizi bölümü, piyasa etkisi anlatılmayan salt siyaset haberi. Aynı konunun birden çok kısa parçası varsa en \
kapsamlı olanı seç.

Her seçtiğin video için "puan": 5 = doğrudan dolar/altın/gümüş/gelişen ülke kurları/TL analizi; 4 = Fed, faiz, küresel makro \
analizi; 3 = piyasayı dolaylı ilgilendiren ekonomi-politik analizi. 3'ün altını listeye koyma. "konu": Türkçe en çok 8 kelime. \
Hiçbiri uymuyorsa boş liste döndür."""

SECME_SEMA = {"type": "object", "properties": {"secilenler": {"type": "array", "items": {
    "type": "object", "properties": {"no": {"type": "integer"}, "puan": {"type": "integer"}, "konu": {"type": "string"}},
    "required": ["no", "puan", "konu"]}}}, "required": ["secilenler"]}

OZET_ISTEK = """Bu videoyu, Türkiye'de bir bankanın hazine masasında çalışan bir profesyonel için Türkçe özetle. Yalnız \
videoda söylenenleri yaz; söylenmeyeni ekleme, kendi yorumunu katma. Rakamları konuşmacının verdiği gibi aktar. Bir alana, yalnız o konu videoda gerçekten konuşulduysa yaz; alanı doldurmak için ilgisiz bilgi koyma.

Alanlar:
- konusanlar: konuşan kişi(ler) ve kurumları, kısa.
- ana_tez: videonun ana savı, en çok 2 cümle.
- maddeler: en önemli 3–6 nokta; her biri tek cümle. Kimin söylediği önemliyse adını yaz.
- dolar: ABD doları, Fed ve ABD tahvil faizleri hakkında söylenen (1–2 cümle). Değinilmediyse boş bırak.
- altin: altın hakkında söylenen. Değinilmediyse boş bırak.
- gumus: gümüş hakkında söylenen. Değinilmediyse boş bırak.
- gop: gelişen ülkelerin PARA BİRİMLERİ, tahvilleri ya da sermaye akımları hakkında açıkça söylenen. Yalnız bir gelişen ülkenin
  siyaseti ya da ekonomisi anlatılıyorsa buraya yazma (o 'siyaset' ya da 'maddeler'e gider). Değinilmediyse boş bırak.
- tl: Türk lirası ya da Türkiye hakkında söylenen. Değinilmediyse boş bırak.
- siyaset: piyasayı ilgilendiren siyasi/jeopolitik değerlendirme. Yoksa boş bırak."""

OZET_ALAN = ["konusanlar", "ana_tez", "dolar", "altin", "gumus", "gop", "tl", "siyaset"]
OZET_SEMA = {"type": "object", "properties": {**{a: {"type": "string"} for a in OZET_ALAN},
                                              "maddeler": {"type": "array", "items": {"type": "string"}}},
             "required": OZET_ALAN + ["maddeler"]}
VARLIK_AD = [("dolar", "Dolar ve ABD faizleri"), ("altin", "Altın"), ("gumus", "Gümüş"), ("gop", "Gelişen ülke para birimleri"),
             ("tl", "Türk lirası / Türkiye"), ("siyaset", "Siyaset ve jeopolitik")]


class Harcama:
    girdi = cikti = 0

    @classmethod
    def ekle(cls, kullanim):
        cls.girdi += int((kullanim or {}).get("total_input_tokens") or 0)
        cls.cikti += int((kullanim or {}).get("total_output_tokens") or 0) + int((kullanim or {}).get("total_thought_tokens") or 0)

    @classmethod
    def usd(cls):
        return round((cls.girdi * FIYAT[0] + cls.cikti * FIYAT[1]) / 1e6, 3)


# ── YouTube ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
def yt_yetki():
    """Bulutta API anahtarı; yerel denemede (anahtar yoksa) yükleme betiğinin OAuth izni. → (params, headers)"""
    k = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if k:
        return {}, {"X-Goog-Api-Key": k}                 # anahtar adres satırına girmez (hata iletisine sızmasın)
    yerel = KOK / "podcast" / "yukle"
    if (yerel / "youtube_yukle.py").exists():
        sys.path.insert(0, str(yerel))
        import youtube_yukle
        return {}, youtube_yukle.erisim()
    raise SystemExit("HATA: YOUTUBE_API_KEY tanımlı değil")


def yt_al(yol, params, yetki):
    try:
        r = requests.get(f"{YT}/{yol}", params={**params, **yetki[0]}, headers=yetki[1], timeout=30)
    except requests.RequestException as e:
        raise RuntimeError(f"YouTube {yol}: {type(e).__name__}") from None
    if r.status_code != 200:
        raise RuntimeError(f"YouTube {yol}: HTTP {r.status_code}")      # yanıt gövdesi yazdırılmaz (anahtar izi kalmasın)
    return r.json()


def sure_sn(iso):
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    g, s, d, sn = (int(x or 0) for x in m.groups())
    return g * 86400 + s * 3600 + d * 60 + sn


def videolar(bas, bit, yetki):
    """Pencere içindeki yüklemeler: [{id, kanal, baslik, aciklama, zaman, sure}] — canlı yayın ve çok kısa videolar hariç."""
    out = []
    for ad, kimlik in KANALLAR:
        liste, sayfa = [], None
        for _ in range(8):                      # en çok 400 yükleme geriye bakılır
            p = {"part": "snippet", "playlistId": "UU" + kimlik[2:], "maxResults": 50}
            if sayfa:
                p["pageToken"] = sayfa
            j = yt_al("playlistItems", p, yetki)
            ogeler = j.get("items", [])
            for o in ogeler:
                s = o["snippet"]
                z = dt.datetime.fromisoformat(s["publishedAt"].replace("Z", "+00:00"))
                if bas <= z < bit:
                    liste.append({"id": s["resourceId"]["videoId"], "kanal": ad, "baslik": s.get("title", ""),
                                  "aciklama": s.get("description", ""), "zaman": z})
            sayfa = j.get("nextPageToken")
            eski = [o for o in ogeler if dt.datetime.fromisoformat(o["snippet"]["publishedAt"].replace("Z", "+00:00")) < bas]
            if not sayfa or len(eski) == len(ogeler) and ogeler:      # sayfanın tamamı pencereden eski → dur
                break
        for i in range(0, len(liste), 50):
            j = yt_al("videos", {"part": "contentDetails,snippet", "id": ",".join(v["id"] for v in liste[i:i + 50])}, yetki)
            ek = {o["id"]: o for o in j.get("items", [])}
            for v in liste[i:i + 50]:
                o = ek.get(v["id"], {})
                v["sure"] = sure_sn(o.get("contentDetails", {}).get("duration"))
                v["canli"] = o.get("snippet", {}).get("liveBroadcastContent", "none") != "none"
        uygun, gorulen = [], set()
        for v in sorted(liste, key=lambda v: v["zaman"]):
            ad_ = " ".join(v["baslik"].lower().split())
            if v.get("sure", 0) >= EN_KISA_SN and not v.get("canli") and ad_ not in gorulen:   # aynı başlıkla iki kez yüklenen bir kez
                gorulen.add(ad_)
                uygun.append(v)
        print(f"  {ad}: pencerede {len(liste)} yükleme · {len(uygun)} tanesi seçmeye girdi")
        out += uygun
    return sorted(out, key=lambda v: v["zaman"])


# ── Gemini ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
def metinler(o):
    if isinstance(o, dict):
        if o.get("type") == "text" and isinstance(o.get("text"), str):
            yield o["text"]
        for k, v in o.items():
            if k not in ("signature", "usage"):
                yield from metinler(v)
    elif isinstance(o, list):
        for v in o:
            yield from metinler(v)


def gemini(girdi, sema, sistem=None, sure=900):
    govde = {"model": MODEL, "input": girdi,
             "response_format": {"type": "text", "mime_type": "application/json", "schema": sema}}
    if sistem:
        govde["system_instruction"] = sistem
    son = None
    for deneme in (1, 2):
        try:
            r = requests.post(GEMINI, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, json=govde, timeout=sure)
            if r.status_code != 200:
                raise RuntimeError(f"Gemini HTTP {r.status_code}")      # gövde yazdırılmaz
            j = r.json()
            Harcama.ekle(j.get("usage"))
            metin = "".join(metinler({k: v for k, v in j.items() if k not in ("usage",)})).strip()
            metin = re.sub(r"^```(?:json)?\s*|\s*```$", "", metin)
            return json.loads(metin)
        except Exception as e:
            son = e
            if deneme == 1:
                print(f"    ~ yeniden deneniyor ({type(e).__name__}: {str(e)[:60]})")
    raise son


def sec(liste):
    """→ [(video, puan, konu)] puana göre sıralı; tavanlar uygulanmış."""
    if not liste:
        return [], []
    satirlar = "\n".join(
        f"[{i}] {v['kanal']} · {v['sure'] // 60} dk · {v['baslik']}" + (f" — {' '.join(v['aciklama'].split())[:350]}" if v["aciklama"] else "")
        for i, v in enumerate(liste))
    yanit = gemini([{"type": "text", "text": "Video listesi:\n\n" + satirlar}], SECME_SEMA, SECME_SISTEM, sure=300)
    gorulen, secim = set(), []
    for s in yanit.get("secilenler", []):
        i, p = s.get("no"), s.get("puan")
        if isinstance(i, int) and 0 <= i < len(liste) and i not in gorulen and isinstance(p, int) and p >= EN_AZ_PUAN:
            gorulen.add(i)
            secim.append((liste[i], min(p, 5), str(s.get("konu", "")).strip()))
    secim.sort(key=lambda s: (-s[1], s[0]["sure"]))
    out, dakika = [], 0
    for s in secim:
        d = s[0]["sure"] / 60
        if len(out) < AZAMI_VIDEO and dakika + d <= AZAMI_DAKIKA:
            out.append(s)
            dakika += d
    return out, secim


def ozetle(v):
    girdi = [{"type": "text", "text": OZET_ISTEK},
             {"type": "video", "uri": "https://www.youtube.com/watch?v=" + v["id"], "processing": {"type": "static", "fps": KARE_HIZI}}]
    o = gemini(girdi, OZET_SEMA)                # kare hızı ayarı reddedilirse varsayılana DÖNÜLMEZ (harcama 2,5 katına çıkar) — video hatalı sayılır
    temiz = {a: str(o.get(a) or "").strip() for a in OZET_ALAN}
    temiz["maddeler"] = [str(m).strip() for m in (o.get("maddeler") or []) if str(m).strip()][:6]
    if not temiz["ana_tez"] and not temiz["maddeler"]:
        raise RuntimeError("boş özet")
    return temiz


# ── Not ──────────────────────────────────────────────────────────────────────────────────────────────────────────────────
def esc(t):
    return html.escape(str(t), quote=True)


def bag(v):
    return "https://www.youtube.com/watch?v=" + v["id"]


def not_html(bit, ozetler, hatali, elenen, tavan_disi):
    gun = bit.astimezone(TR).strftime("%d.%m.%Y")
    P = [f'<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8"></head><body style="margin:0;background:#F3F5F8;">'
         f'<div style="max-width:680px;margin:0 auto;background:#FFFFFF;padding:22px 26px;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;color:#1A2233;">'
         f'<div style="font-size:20px;font-weight:700;">YouTube piyasa notu — {gun}</div>'
         f'<div style="font-size:12.5px;color:#8A93A6;margin:3px 0 14px;">Son 24 saat · {", ".join(k for k, _ in KANALLAR)} · '
         f'{len(ozetler)} video özetlendi · yalnız size gönderilir</div>']
    for v, puan, konu, o in ozetler:
        P.append(f'<div style="border-top:2px solid #1C3044;padding:14px 0 6px;">'
                 f'<a href="{bag(v)}" style="font-size:16px;font-weight:700;color:#1A2233;text-decoration:none;line-height:1.35;">{esc(v["baslik"])}</a>'
                 f'<div style="font-size:12px;color:#8A93A6;margin:3px 0 8px;">{esc(v["kanal"])} · {v["sure"] // 60} dk · '
                 f'{v["zaman"].astimezone(TR).strftime("%d.%m %H:%M")}' + (f' · {esc(o["konusanlar"])}' if o["konusanlar"] else "") + '</div>'
                 + (f'<div style="font-size:14px;line-height:1.55;margin:0 0 8px;"><b>Ana tez:</b> {esc(o["ana_tez"])}</div>' if o["ana_tez"] else "")
                 + ('<ul style="margin:0 0 8px;padding-left:20px;font-size:13.5px;line-height:1.55;">' + "".join(f"<li>{esc(m)}</li>" for m in o["maddeler"]) + "</ul>" if o["maddeler"] else "")
                 + "".join(f'<div style="font-size:13.5px;line-height:1.55;margin:4px 0;"><b style="color:#B86E00;">{ad}:</b> {esc(o[a])}</div>' for a, ad in VARLIK_AD if o[a])
                 + '</div>')
    if not ozetler:
        P.append('<div style="font-size:14px;padding:10px 0;">Bugün ölçütlere uyan video özetlenemedi.</div>')

    def liste(baslik, ogeler):
        if ogeler:
            P.append(f'<div style="font-size:13px;font-weight:700;color:#55627A;margin:16px 0 4px;">{baslik}</div>'
                     + "".join(f'<div style="font-size:12.5px;line-height:1.5;"><a href="{bag(v)}" style="color:#55627A;">{esc(v["baslik"])}</a> '
                               f'<span style="color:#8A93A6;">· {esc(v["kanal"])} · {v["sure"] // 60} dk</span></div>' for v in ogeler))
    liste("Özetlenemeyen videolar (teknik hata)", hatali)
    liste("İlgili bulundu ama günlük sınır nedeniyle özetlenmedi", tavan_disi)
    liste(f"Konu dışı bulunup özetlenmeyenler ({len(elenen)})", elenen)
    P.append('<div style="font-size:12px;color:#8A93A6;line-height:1.5;margin-top:18px;border-top:1px solid #EEF1F6;padding-top:10px;">'
             'Özetler videodaki konuşmacıların görüşüdür ve yapay zekâ ile çıkarılmıştır; rakamlar doğrulanmamıştır, hata içerebilir. '
             'Yatırım tavsiyesi değildir. Bu not yalnız size gönderilir; sitede ve bültende yer almaz.</div></div></body></html>')
    return "".join(P)


def gonder(konu, govde):
    anahtar = os.environ.get("RESEND_API_KEY", "").strip()
    # Alıcı: OZEL_ALICI varsa o; yoksa bülten listesinin İLK adresi (site sahibi — bulten_gonder.py ile aynı kural).
    alici = os.environ.get("OZEL_ALICI", "").strip() or next(
        (x for x in re.split(r"[,;\s]+", os.environ.get("BULTEN_ALICILAR", "")) if x.strip()), "")
    if not anahtar or not re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[^@\s,;]+", alici):
        raise SystemExit("HATA: RESEND_API_KEY ya da alıcı (OZEL_ALICI / BULTEN_ALICILAR'ın ilk adresi) tanımlı değil ya da geçersiz")
    r = requests.post("https://api.resend.com/emails", headers={"Authorization": "Bearer " + anahtar}, timeout=30,
                      json={"from": "Ekordion Not <bulten@ekordion.com.tr>", "to": [alici], "subject": konu, "html": govde})
    if r.status_code not in (200, 201):
        raise SystemExit(f"HATA: e-posta gönderilemedi (HTTP {r.status_code})")
    print("  e-posta gönderildi (1 alıcı)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gun", help="dilimin bittiği gün (YYYY-AA-GG); varsayılan: bitmiş son dilim")
    ap.add_argument("--kuru", metavar="DOSYA", help="göndermeden notu bu dosyaya yaz (yerel deneme)")
    ap.add_argument("--azami", type=int, help="en çok kaç video özetlensin")
    a = ap.parse_args()
    global AZAMI_VIDEO
    if a.azami:
        AZAMI_VIDEO = a.azami
    if not os.environ.get("GEMINI_API_KEY", "").strip():
        raise SystemExit("HATA: GEMINI_API_KEY tanımlı değil")

    simdi = dt.datetime.now(dt.timezone.utc)
    if a.gun:
        bit = dt.datetime.fromisoformat(a.gun).replace(hour=DILIM_SAAT, tzinfo=dt.timezone.utc)
    else:
        bit = simdi.replace(hour=DILIM_SAAT, minute=0, second=0, microsecond=0)
        if bit > simdi:
            bit -= dt.timedelta(days=1)
    bas = bit - dt.timedelta(days=1)
    print(f"YouTube piyasa notu — dilim {bas.strftime('%d.%m %H:%M')} → {bit.strftime('%d.%m %H:%M')} UTC")

    liste = videolar(bas, bit, yt_yetki())
    if not liste:
        print("Pencerede video yok — not gönderilmedi.\nBAŞARILI")
        return
    secilen, ilgili = sec(liste)
    tavan_disi = [s[0] for s in ilgili if s not in secilen]
    elenen = [v for v in liste if all(v is not s[0] for s in ilgili)]
    print(f"  seçme: {len(liste)} videodan {len(ilgili)} ilgili · {len(secilen)} özetlenecek "
          f"({sum(s[0]['sure'] for s in secilen) // 60} dk): " + ", ".join(f"{s[0]['id']}({s[1]})" for s in secilen))
    ozetler, hatali = [], []
    for v, puan, konu in secilen:
        try:
            ozetler.append((v, puan, konu, ozetle(v)))
            print(f"    ✓ {v['id']} · {v['sure'] // 60} dk")
        except Exception as e:
            hatali.append(v)
            print(f"    ✗ {v['id']} · {type(e).__name__}: {str(e)[:60]}")
    print(f"  harcama: {Harcama.girdi:,} girdi + {Harcama.cikti:,} çıktı belirteci · en çok {Harcama.usd()} USD")
    if not ozetler and not hatali:
        print("İlgili video yok — not gönderilmedi.\nBAŞARILI")
        return
    govde = not_html(bit, ozetler, hatali, elenen, tavan_disi)
    konu = f"YouTube piyasa notu — {bit.astimezone(TR).strftime('%d.%m.%Y')} ({len(ozetler)} video)"
    if a.kuru:
        Path(a.kuru).write_text(govde, encoding="utf-8")
        print(f"  kuru: not dosyaya yazıldı ({len(govde):,} bayt) — gönderilmedi")
    else:
        gonder(konu, govde)
    if secilen and not ozetler:
        raise SystemExit("HATA: seçilen videoların hiçbiri özetlenemedi")
    print("BAŞARILI")


if __name__ == "__main__":
    main()
