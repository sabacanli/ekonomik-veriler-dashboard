#!/usr/bin/env python3
"""Analiz yazısı üretici — Pazartesi "Haftanın Analizi", Cuma "Hafta Sonu Okuması"  (bulutta, analiz.yml)

Akış:
  1. Bağlam kurulur: Grafik Atölyesi kataloğundaki her serinin özeti (son değer, değişimler, iki yıllık aralık), öne çıkan
     hareketler, EK VERİ (katalogda olmayan ama yol ile okunabilen değerler), sayfa özetleri, haftanın haberleri ve
     düzenlemeleri, takvim, son yazılar.
  2. Model konuyu seçer ve ayrıntısını görmek istediği serileri söyler (plan).
  3. Model yazıyı JSON olarak yazar (kılavuz: analiz/KILAVUZ.md; örnek: analiz/ornek.json).
  4. analiz/derle.py yazıyı denetler: metinde elle rakam yok, her olgu veriyle tutuyor. Hata varsa hata iletisi modele
     verilir ve yazı düzeltilir (toplam en çok 4 yazım denemesi).
  5. Editör denetimi: ayrı bir çağrı, bitmiş yazıyı veriyle karşılaştırıp yanlış okunan gösterge, zamanlama hatası, dayanaksız
     yorum, tavsiye ya da taraflı ifade arar (analiz/OKUMA.md). Sorun bulursa yazı düzelttirilir; üçüncü okumada da uygun
     değilse yazı YAYIMLANMAZ.
  6. Geçen yazı analiz/yazilar/<id>.json (kaynak) ve site/data/analiz/<id>.json (yayım) olarak yazılır.
  Yayımlanamayan her durumda analiz/durum.json'a neden yazılır; sabah kontrolcüsü okur.

O günün tarihiyle hazır bir taslak (analiz/yazilar/<bugün>-*.json) varsa konu seçilmez: taslak denetlenir, veri
değiştiği için tutmuyorsa model taslağı güncel veriye göre düzeltir.

Maliyet: her çağrının belirteç sayısı analiz/kullanim.json'a yazılır (anahtar ya da adres içermez).

Kullanım:  python analiz/uret.py [--tur haftanin-analizi|hafta-sonu] [--gun YYYY-AA-GG] [--kuru] [--sahte DOSYA] [--editor-sina KİMLİKLER]
           --kuru    model çağrılmaz; bağlam kurulur ve boyutu yazdırılır
           --sahte   model yerine bu dosyadaki JSON yazı kullanılır (yerel deneme; editör denetimi atlanır)
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

DIZIN = Path(__file__).resolve().parent
sys.path.insert(0, str(DIZIN))
import derle as D        # noqa: E402

KOK = DIZIN.parent
DATA = KOK / "site" / "data"
YAZILAR = DIZIN / "yazilar"
TR = dt.timezone(dt.timedelta(hours=3))
MODEL = os.environ.get("ANALIZ_MODEL", "").strip() or "claude-opus-5-5"
FIYAT = {"claude-opus-5-5": (4, 20), "claude-opus-5": (5, 25), "claude-sonnet-5-5": (2, 10), "claude-fable-5-2": (8, 40)}   # USD / milyon belirteç (girdi, çıktı)
DIS_ALAN = ("tcmb.gov.tr", "bddk.org.tr", "tuik.gov.tr", "data.tuik.gov.tr", "hmb.gov.tr", "spk.gov.tr", "imf.org", "bis.org")
# Çıktı sınırları: Opus 5.5'te düşünme kapatılamaz ve düşünme belirteçleri de bu sınıra sayılır; dar sınır yazıyı yarıda keser.
YAZI_AZAMI, KISA_AZAMI = 40000, 16000
EDITOR_TUR = 3           # editör en çok üç kez okur; üçüncüde de uygun bulmazsa yazı o gün çıkmaz
USD_SINIR = float(os.environ.get("ANALIZ_USD_SINIR", "").strip() or 3.0)      # tek koşunun harcama tavanı (aşılırsa o gün yazı çıkmaz)
EK_VERI = {          # katalogda olmayan ama yol olgusuyla okunabilen değerler: dosya → gösterilecek yollar
    "carry.json": ["son", "resmi.-1"],
    "rezerv.json": ["son"],
}
PLAN_SEMA = {
    "type": "object",
    "properties": {
        "konu": {"type": "string", "description": "yazının konusu, bir cümle"},
        "bulgu": {"type": "string", "description": "yazının söyleyeceği tek bulgu, bir cümle"},
        "gerekce": {"type": "string", "description": "neden bu konu; hangi veri hareketine ya da gündeme dayanıyor"},
        "seriler": {"type": "array", "items": {"type": "string"}, "description": "ayrıntılı geçmişi istenen seri kimlikleri, en çok 10"},
    },
    "required": ["konu", "bulgu", "gerekce", "seriler"],
    "additionalProperties": False,
}
EDITOR_SEMA = {
    "type": "object",
    "properties": {
        "uygun": {"type": "boolean", "description": "yazı bu hâliyle yayımlanabilir mi"},
        "sorunlar": {"type": "array", "items": {"type": "string"}, "description": "yayımlanmasına engel her sorun: hangi cümle, neden"},
    },
    "required": ["uygun", "sorunlar"],
    "additionalProperties": False,
}


class Durdur(Exception):
    """Yazı bu koşuda yayımlanamaz; ileti durum.json'a yazılır."""


class Kesildi(Durdur):
    """Model yanıtı uzunluk sınırında kesildi: yazım turunda yeniden denenir, öteki çağrılarda koşuyu durdurur."""


class YaridaKaldi(Exception):
    """Akış, bitiş bilgisi (stop_reason) gelmeden sona erdi: yanıt eksik olabilir; istek bir kez yeniden denenir."""


# ── bağlam ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def _onceki(s, gun_once):
    """s: [(iso, değer)] → gun_once gün önceki tarihte ya da öncesindeki son gözlem."""
    hedef = (dt.date.fromisoformat(s[-1][0]) - dt.timedelta(days=gun_once)).isoformat()
    aday = [x for x in s if x[0] <= hedef]
    return aday[-1] if aday else None


def seri_ozeti():
    """Katalogdaki her seri için tek satır + öne çıkan hareketler listesi."""
    satirlar, hareket = [], []
    for sid, k in D.katalog().items():
        try:
            s = D.seri_oku(sid)
        except Exception:
            continue
        if len(s) < 3:
            continue
        o = k["ondalik"] + 1
        f = lambda v: f"{v:.{o}f}".rstrip("0").rstrip(".") if v is not None else "—"
        son, onc = s[-1], s[-2]
        iki = [x for x in s if x[0] >= (dt.date.fromisoformat(son[0]) - dt.timedelta(days=730)).isoformat()]
        dus, yuk = min(iki, key=lambda x: x[1]), max(iki, key=lambda x: x[1])
        parca = [sid, k["ad"], k["birim"], k["frekans"], f"son {son[0]}: {f(son[1])}", f"önceki {onc[0]}: {f(onc[1])}"]
        for ad, gun in (("1 ay önce", 30), ("3 ay önce", 91), ("1 yıl önce", 365)):
            x = _onceki(s, gun)
            if x:
                parca.append(f"{ad} ({x[0]}): {f(x[1])}")
        parca.append(f"2 yılda en düşük {f(dus[1])} ({dus[0]}), en yüksek {f(yuk[1])} ({yuk[0]})")
        if k.get("not"):
            parca.append("not: " + k["not"])
        satirlar.append(" | ".join(parca))
        fark = [b[1] - a[1] for a, b in zip(iki, iki[1:])]
        if len(fark) >= 12:
            ort = sum(fark) / len(fark)
            ss = (sum((x - ort) ** 2 for x in fark) / len(fark)) ** 0.5
            if ss > 0:
                hareket.append((abs((fark[-1] - ort) / ss), sid, k["ad"], f"{son[0]}: {f(onc[1])} → {f(son[1])} {k['birim']}"))
    hareket.sort(reverse=True)
    return satirlar, [f"{sid} | {ad} | {metin} | olağan haftalık/aylık oynamanın {z:.1f} katı" for z, sid, ad, metin in hareket[:15]]


def ek_veri():
    out = []
    for dosya, yollar in EK_VERI.items():
        try:
            v = D.yukle(dosya)
        except Exception:
            continue
        for y in yollar:
            try:
                out.append(f'{dosya} · yol "{y}" →\n' + json.dumps(D.yol_oku(v, y), ensure_ascii=False, indent=1)[:5000])
            except Exception:
                pass
    return out


def _temiz(h):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", h or "")).strip()


def gundem(bugun):
    """Haftanın haberleri, düzenlemeleri, takvim ve sayfa özetleri — yalnız BAĞLAM (rakamları metne taşınmaz)."""
    P = []
    try:
        kartlar = json.loads((DATA / "home.json").read_text(encoding="utf-8"))["cards"]
        P.append("SAYFA ÖZETLERİ (sitedeki sayfaların güncel özet cümleleri):\n" + "\n".join(f"- {c['title']}: {_temiz(c['html'])[:420]}" for c in kartlar))
    except Exception:
        pass
    haber = []
    for i in range(7):
        g = (bugun - dt.timedelta(days=i)).isoformat()
        p = DATA / "haber" / f"{g}.json"
        if p.exists():
            try:
                for m in json.loads(p.read_text(encoding="utf-8")).get("ozet", [])[:5]:
                    haber.append(f"- {g}: {_temiz(m)[:260]}")
            except Exception:
                pass
    if haber:
        P.append("SON 7 GÜNÜN GÜNDEMİ (günlük bülten özetleri):\n" + "\n".join(haber))
    try:
        dz = json.loads((DATA / "duzenleme.json").read_text(encoding="utf-8"))["olaylar"]
        alt = (bugun - dt.timedelta(days=21)).isoformat()
        son = sorted((o for o in dz if o["tarih"] >= alt and o.get("onem", 0) >= 2), key=lambda o: o["tarih"], reverse=True)[:12]
        if son:
            P.append("SON ÜÇ HAFTANIN DÜZENLEME KARARLARI:\n" + "\n".join(f"- {o['tarih']} {o['kurum']}: {o['baslik']} — {o['ozet'][:200]}" for o in son))
    except Exception:
        pass
    try:
        tk = json.loads((DATA / "takvim.json").read_text(encoding="utf-8"))["olaylar"]
        ust = (bugun + dt.timedelta(days=10)).isoformat()
        yak = [o for o in tk if bugun.isoformat() <= o["tarih"] <= ust and o.get("onem", 0) >= 2][:14]
        if yak:
            P.append("ÖNÜMÜZDEKİ 10 GÜNÜN TAKVİMİ:\n" + "\n".join(f"- {o['tarih']} {o.get('saat', '')} {o['kurum']}: {o['baslik']} {('(' + o['donem'] + ')') if o.get('donem') else ''}" for o in yak))
    except Exception:
        pass
    return P


def son_yazilar():
    """Sitede duran (yayımlanmış ya da deneme olarak gönderilmiş) son yazılar. Henüz yayımlanmamış taslaklar ve siteden
    geri çekilen yazılar sayılmaz: okura ulaşmamış bir konu "işlendi" diye dışlanmasın."""
    out = []
    for p in sorted(D.CIKTI.glob("*.json"), reverse=True)[:14]:
        try:
            y = json.loads(p.read_text(encoding="utf-8"))
            out.append(f"- {y['tarih']} · {D.TURLER.get(y['tur'], y['tur'])}: {_temiz(y['baslik'])} — {_temiz(y['spot'])[:160]}")
        except Exception:
            pass
    return out


def seri_gecmisi(kimlikler):
    """Seçilen serilerin ayrıntılı geçmişi: son 30 gözlem + daha eskiler seyrekleştirilmiş (2 yıl)."""
    kat, P = D.katalog(), []
    for sid in kimlikler[:10]:
        if sid not in kat:
            continue
        s = D.seri_oku(sid)
        alt = (dt.date.fromisoformat(s[-1][0]) - dt.timedelta(days=760)).isoformat()
        s = [x for x in s if x[0] >= alt]
        eski, yeni = s[:-30], s[-30:]
        adim = max(1, len(eski) // 30)
        sec = eski[::adim] + yeni
        o = kat[sid]["ondalik"] + 1
        P.append(f"{sid} — {kat[sid]['uzun']} ({kat[sid]['birim']}, {kat[sid]['frekans']}; kaynak {kat[sid]['kaynak']}"
                 + (f"; not: {kat[sid]['not']}" if kat[sid].get("not") else "") + "):\n"
                 + "  ".join(f"{t}={v:.{o}f}".rstrip("0").rstrip(".") for t, v in sec))
    return "\n\n".join(P)


def okuma_metni():
    """Göstergelerin nasıl okunacağı (işaret, yön, zamanlama) — yazara da editöre de aynı metin verilir."""
    return (DIZIN / "OKUMA.md").read_text(encoding="utf-8")


def sistem_metni():
    ornek = json.loads((DIZIN / "ornek.json").read_text(encoding="utf-8"))
    return ((DIZIN / "KILAVUZ.md").read_text(encoding="utf-8") + "\n\n" + okuma_metni()
            + "\n\n## ÖRNEK YAZI (biçim ve üslup için; konusunu yineleme)\n\n```json\n" + json.dumps(ornek, ensure_ascii=False, indent=1) + "\n```\n")


def baglam_metni(bugun, tur):
    satirlar, hareket = seri_ozeti()
    gun_ad = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"][bugun.weekday()]
    P = [f"BUGÜN: {bugun.isoformat()} ({gun_ad}) · YAZILACAK TÜR: {D.TURLER[tur]}",
         "SERİ KATALOĞU (kimlik | ad | birim | sıklık | son değer | önceki | geçmiş | iki yıllık aralık):\n" + "\n".join(satirlar),
         "ÖNE ÇIKAN HAREKETLER (son gözlemdeki değişimi kendi geçmişine göre en büyük olanlar):\n" + "\n".join(hareket),
         "EK VERİ (yol olgusuyla kullanılabilir):\n" + "\n\n".join(ek_veri())]
    P += gundem(bugun)
    sy = son_yazilar()
    P.append("SON YAZILAR (konularını yineleme):\n" + ("\n".join(sy) if sy else "- henüz yok"))
    return "\n\n".join(P)


# ── model ───────────────────────────────────────────────────────────────────────────────────────────────────────────
class Model:
    def __init__(self):
        import anthropic
        self.anthropic = anthropic
        self.client = anthropic.Anthropic(timeout=580.0, max_retries=2)
        self.girdi = self.cikti = self.cagri = 0

    def _akis(self, istek):
        """Tek istek, AKIŞLI: düşünme + uzun yazı dakikalar sürer; akışsız istekte bağlantı zaman aşımına düşebilir."""
        try:
            # Güvenlik sınıflandırıcısı isteği geri çevirirse sunucu aynı isteği önerilen yedek modelde yeniden dener
            with self.client.beta.messages.stream(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **istek) as s:
                return s.get_final_message()
        except (self.anthropic.BadRequestError, TypeError):
            with self.client.messages.stream(**istek) as s:      # yedek özelliği yoksa yedeksiz (duzenleme/guncelle.py ile aynı düzen)
                return s.get_final_message()

    def _gecici(self, e):
        """Bir kez daha denemeye değer mi? Bağlantı koptu, zaman aşımı, sunucu yoğun (akış ortasındaki hata 200 koduyla gelir)."""
        a = self.anthropic
        if isinstance(e, (a.APIConnectionError, YaridaKaldi)):
            return True
        if isinstance(e, a.APIStatusError):
            return getattr(e, "status_code", 0) in (200, 408, 409, 429, 500, 502, 503, 504, 529)
        return type(e).__module__.split(".")[0] in ("httpx", "httpx2", "httpcore", "httpcore2")

    def sor(self, sistem, iletiler, efor="high", sema=None, azami=KISA_AZAMI):
        m = self.maliyet()
        if m is not None and m >= USD_SINIR:
            raise Durdur(f"koşunun harcama tavanı aşıldı ({m} USD; tavan {USD_SINIR} USD)")
        istek = dict(model=MODEL, max_tokens=azami, system=[{"type": "text", "text": sistem}], messages=iletiler,
                     output_config={"effort": efor, **({"format": {"type": "json_schema", "schema": sema}} if sema else {})})
        for tur in (1, 2):
            try:
                r = self._akis(istek)
                if getattr(r, "stop_reason", None) is None:
                    raise YaridaKaldi("akış bitiş bilgisi gelmeden sona erdi")
                break
            except Exception as e:
                if tur == 2 or not self._gecici(e):
                    raise
                print(f"  model çağrısı yarıda kaldı ({type(e).__name__}) — 20 sn sonra bir kez daha deneniyor")
                time.sleep(float(os.environ.get("ANALIZ_BEKLE", "20")))
        self.cagri += 1
        self.girdi += r.usage.input_tokens
        self.cikti += r.usage.output_tokens
        if r.stop_reason == "refusal":
            raise Durdur("model yanıt vermedi (refusal)")
        if r.stop_reason == "max_tokens":
            raise Kesildi("model yanıtı uzunluk sınırında kesildi")
        return next((b.text for b in r.content if b.type == "text"), "")

    def maliyet(self):
        f = FIYAT.get(MODEL)
        return round((self.girdi * f[0] + self.cikti * f[1]) / 1e6, 3) if f else None


def json_ayikla(metin):
    """Model yanıtından tek JSON nesnesini çıkarır (kod bloğu içinde de olabilir)."""
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", metin, flags=re.S)
    ham = m.group(1) if m else metin[metin.find("{"):metin.rfind("}") + 1]
    return json.loads(ham)


def yaziya_cevir(y, bugun, tur, izinli_dis=()):
    """Modelin verdiği nesne → derle.py'nin beklediği kaynak biçimi (kimlik, tür ve tarih burada konur).
    izinli_dis: elle hazırlanmış taslakta zaten bulunan (url, alıntı) çiftleri — resmî alan adı şartından muaftır."""
    if not isinstance(y, dict):
        raise D.Hata("yanıt bir JSON nesnesi değil")
    for alan in ("baslik", "spot", "olgular", "bloklar"):
        if alan not in y:
            raise D.Hata(f"zorunlu alan eksik: {alan}")
    if not isinstance(y["olgular"], dict) or not isinstance(y["bloklar"], list) or not isinstance(y["baslik"], str) or not isinstance(y["spot"], str):
        raise D.Hata("biçim hatası: olgular bir nesne (ad → tanım), bloklar bir liste, baslik ve spot metin olmalı")
    if any(not isinstance(o, dict) for o in y["olgular"].values()) or any(not isinstance(b, dict) for b in y["bloklar"]):
        raise D.Hata("biçim hatası: her olgu ve her blok bir nesne olmalı")
    kisa = re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9-]", "-", str(y.get("kisa_ad", "")).lower())).strip("-")[:60]
    if len(kisa) < 3:
        raise D.Hata("kisa_ad eksik ya da geçersiz (küçük harf, rakam, tire)")
    if len(y["baslik"]) > 90:
        raise D.Hata("başlık çok uzun (en çok 70–90 karakter)")
    for ad, o in y["olgular"].items():
        if isinstance(o, dict) and "dis" in o:
            alan = re.sub(r"^https://(www\.)?", "", str(o["dis"].get("url", ""))).split("/")[0].lower()
            if (o["dis"].get("url"), o["dis"].get("alinti")) not in izinli_dis and not any(alan == a or alan.endswith("." + a) for a in DIS_ALAN):
                raise D.Hata(f"olgu '{ad}': dış kaynak yalnız resmî kurum sayfası olabilir ({', '.join(DIS_ALAN)})")
        if isinstance(o, dict) and ("yol" in o or "dizi" in o) and o.get("dosya") not in EK_VERI:
            raise D.Hata(f"olgu '{ad}': yol olgusu yalnız EK VERİ bölümündeki dosyalardan okunabilir ({', '.join(EK_VERI)})")
    return {"id": f"{bugun.isoformat()}-{kisa}", "tur": tur, "tarih": bugun.isoformat(), "baslik": y["baslik"], "spot": y["spot"],
            "olgular": y["olgular"], "bloklar": y["bloklar"], "kaynaklar": y.get("kaynaklar", [])}


def duz_metin(out):
    """Derlenmiş yazı → editör denetimi için düz metin (rakamlar yerinde)."""
    P = [out["baslik"], _temiz(out["spot"]), ""]
    for b in out["bloklar"]:
        if b["tip"] == "h":
            P.append("\n## " + _temiz(b["metin"]))
        elif b["tip"] == "p":
            P.append(_temiz(b["metin"]))
        elif b["tip"] == "kutu":
            P.append(f"[{_temiz(b['baslik'])}] " + " / ".join(_temiz(m) for m in b["maddeler"]))
        elif b["tip"] == "tablo":
            P.append(f"[TABLO: {_temiz(b['baslik'])}] " + " ; ".join(" | ".join(_temiz(c) for c in s) for s in b["satirlar"]))
        elif b["tip"] == "grafik":
            P.append(f"[GRAFİK: {_temiz(b['baslik'])} — " + ", ".join(s["ad"] for s in b["seriler"]) + "]")
    P.append("\nRAKAMLARIN KAYNAĞI:\n" + "\n".join(f"- {o['deger']} ← {o['kaynak']} {o['tarih']}" for o in out["dogrulama"]["liste"]))
    return "\n".join(P)


EDITOR_SISTEM = """Sen ekordion.com.tr'nin yayın editörüsün; hazine ve para piyasalarını iyi bilen, kuşkucu bir okursun. Sana
yayımlanmak üzere olan bir analiz yazısı ve yazının dayandığı veri verilecek. Yazıdaki rakamlar başka bir sistemce veriyle tek
tek karşılaştırıldı; rakamların doğruluğunu yeniden denetleme. Senin işin rakamlardan ÇIKARILAN SONUÇLARI ve rakam dışındaki
her şeyi denetlemek. Şunlardan biri varsa yazı uygun DEĞİLDİR:
1. Veri özetiyle çelişen ya da veride hiçbir dayanağı olmayan olgu iddiası (bir olayın olduğu, bir kurumun bir şey yaptığı,
   bir serinin belli bir yönde gittiği gibi) — bağlamda (haberler, düzenlemeler) geçen olaylar dayanak sayılır.
2. Kesin dille kurulmuş nedensellik ya da kesin dille yapılmış tahmin ve öngörü.
3. Yatırım tavsiyesi, alım-satım yönlendirmesi, hedef düzey.
4. Siyasi ya da taraflı yorum; bir kurumu ya da kişiyi öven ya da yeren ifade; banka adı.
5. Bir rakamın yanlış adlandırılması (rakamın kaynağı ile metinde ona verilen ad uyuşmuyorsa).
6. Başlık ya da spotun yazının içeriğinden fazlasını iddia etmesi.
7. Yanlış okuma: rakam doğru ama ondan çıkarılan sonuç göstergenin tanımıyla çelişiyor ya da rakam o sonucu desteklemiyor
   (aşağıdaki "Göstergeleri doğru oku" kuralları). Yazıdaki her ara başlığı ve "yani", "bu yüzden", "demek ki", "gösteriyor",
   "işaret ediyor" diyen her cümleyi tek tek ele al: dayandığı rakam bu sonucu gerçekten destekliyor mu, tersini de söylüyor
   olabilir mi?
8. Zamanlama hatası: bir rakamdaki değişim bir olaya bağlanmış ama seri geçmişine göre rakam o olaydan ÖNCE değişmiş.
9. Elle yazılmış bir olay tarihi bağlamdaki olayın tarihiyle tutmuyor.
Üslup, uzunluk ve küçük anlatım kusurları engel değildir; onları sorun olarak yazma. Ama bir SONUCUN veriyle desteklendiğinden
emin değilsen bunu sorun olarak yaz: yazar o cümleyi yumuşatır ya da çıkarır. Yanlış bir yorumun yayımlanması, yazının bir
cümle eksik çıkmasından çok daha kötüdür.
Her sorunu ilgili cümleyi anarak ve nedenini söyleyerek bir maddede yaz."""


# ── elle yazılmış tarihler ──────────────────────────────────────────────────────────────────────────────────────────
# Veri tarihleri olgudan gelir ({ad:tarih}); ama olay tarihleri ("26 Kasım'da alınan karar", "10 Aralık'taki toplantı") elle
# yazılır ve rakam denetiminden geçmez. Kural: elle yazılan her gün-ay tarihi modele verilen bağlamda (düzenlemeler, takvim,
# haberler, seri geçmişi) geçmelidir; geçmiyorsa uydurma olabilir, yazı reddedilir.
_AY_NO = {a: i + 1 for i, a in enumerate(D.AYLAR)}
ELLE_TARIH = re.compile(rf"\b(\d{{1,2}})\s+({D.AY_DESENI})(?:\s+((?:19|20)\d{{2}}))?|\b(\d{{1,2}})\.(\d{{1,2}})\.((?:19|20)\d{{2}})\b")


def _tarihler(metin):
    """Metinde geçen tarihler → {(gün, ay, yıl ya da None)}: 2026-11-26 · 26.11.2026 · 26 Kasım 2026 · 26 Kasım"""
    s = {(int(g), int(a), int(y)) for y, a, g in re.findall(r"\b((?:19|20)\d{2})-(\d{2})-(\d{2})\b", metin)}
    for m in ELLE_TARIH.finditer(metin):
        s.add((int(m.group(1)), _AY_NO[m.group(2)], int(m.group(3)) if m.group(3) else None) if m.group(1)
              else (int(m.group(4)), int(m.group(5)), int(m.group(6))))
    return s


def _metinler(o, atla=("tip", "seri", "olgu", "cizim", "bas", "bit", "url")):
    if isinstance(o, str):
        yield o
    elif isinstance(o, list):
        for x in o:
            yield from _metinler(x, atla)
    elif isinstance(o, dict):
        for k, v in o.items():
            if k not in atla:
                yield from _metinler(v, atla)


def tarih_denetimi(aday, baglam, bugun):
    var = _tarihler(baglam)
    yakin = set()                                   # yılı yazılmamış tarihler için: bugünün bir yıl öncesi–sonrası arasındaki gün-aylar
    for g, a, y in var:
        try:
            if y is None or abs((dt.date(y, a, g) - bugun).days) <= 370:
                yakin.add((g, a))
        except ValueError:
            pass
    for metin in _metinler([aday.get("baslik"), aday.get("spot"), aday.get("bloklar")]):
        for g, a, y in _tarihler(D.YER.sub(" ", metin)):
            if not ((g, a, y) in var if y else (g, a) in yakin):
                raise D.Hata(f"metindeki “{g} {D.AYLAR[a - 1] if 1 <= a <= 12 else a}{' ' + str(y) if y else ''}” tarihi sana verilen veride ve bağlamda "
                             "geçmiyor. Veri tarihini {ad:tarih} ile yaz; olay tarihini ancak bağlamda (düzenlemeler, takvim, haberler, seri "
                             "geçmişi) görüyorsan yaz, görmüyorsan tarihi çıkar")



def editor_denetle(model, baglam, kaynak, out):
    """Bitmiş yazıyı ayrı bir çağrıyla okutur → {"uygun": bool, "sorunlar": [...]}. Yazıda kullanılan serilerin geçmişi de verilir
    (zamanlama ve yanlış okuma denetimi için)."""
    kullanilan = sorted({o["seri"] for o in kaynak["olgular"].values() if isinstance(o, dict) and "seri" in o}
                        | {s["seri"] for b in kaynak["bloklar"] if b.get("tip") == "grafik" for s in b.get("seriler", [])})
    return json.loads(model.sor(EDITOR_SISTEM + "\n\n" + okuma_metni(),
                                [{"role": "user", "content": "VERİ ÖZETİ VE BAĞLAM:\n" + baglam + "\n\nYAZIDA KULLANILAN SERİLERİN GEÇMİŞİ "
                                  "(tarih=değer):\n" + seri_gecmisi(kullanilan) + "\n\n=== YAZI ===\n" + duz_metin(out)}],
                                efor="high", sema=EDITOR_SEMA))


def editor_sina(kimlikler):
    """Var olan yazı(lar)da YALNIZ editör denetimini çalıştırır; hiçbir şey yayımlanmaz ve değişmez. Kılavuz ya da editör
    yönergesi değişince etkisini ucuza görmek içindir. Sonuç analiz/durum.json → editor_sinama altına yazılır."""
    simdi, model, sonuclar, kod = dt.datetime.now(TR), Model(), [], 0
    for kid in kimlikler:
        try:
            kaynak = json.loads((YAZILAR / f"{kid}.json").read_text(encoding="utf-8"))
            out, _ = D.derle(kaynak)
            e = editor_denetle(model, baglam_metni(simdi.date(), kaynak["tur"]), kaynak, out)
            s = {"id": kid, "uygun": bool(e["uygun"] or not e["sorunlar"]), "sorunlar": [x[:500] for x in e["sorunlar"][:8]]}
        except Exception as e:
            s, kod = {"id": kid, "hata": f"{type(e).__name__}: {str(e)[:200]}"}, 1
        sonuclar.append(s)
        print(f"  {kid}: " + (s.get("hata") or ("uygun" if s["uygun"] else "UYGUN DEĞİL — " + " | ".join(x[:160] for x in s["sorunlar"]))))
    p = DIZIN / "durum.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    d["editor_sinama"] = (d.get("editor_sinama", []) + [{"zaman": simdi.strftime("%d.%m.%Y %H:%M"), "model": MODEL, "sonuclar": sonuclar}])[-10:]
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    kullanim_yaz({"zaman": simdi.strftime("%d.%m.%Y %H:%M"), "tur": "editor-sinama", "model": MODEL, "cagri": model.cagri, "girdi": model.girdi,
                  "cikti": model.cikti, "usd": model.maliyet(), "sonuc": "sinama"})
    print(f"  kullanım: {model.cagri} çağrı · {model.girdi:,} girdi + {model.cikti:,} çıktı belirteci · yaklaşık {model.maliyet()} USD")
    return kod


def uret(bugun, tur, model, taslak=None, sahte=None):
    """→ (kaynak sözlük, derlenmiş çıktı). Yayımlanamıyorsa Durdur fırlatır."""
    sistem, baglam = sistem_metni(), baglam_metni(bugun, tur)
    izinli = tuple((o["dis"].get("url"), o["dis"].get("alinti")) for o in (taslak or {}).get("olgular", {}).values() if isinstance(o, dict) and "dis" in o)
    if sahte is not None:
        kaynak = yaziya_cevir(sahte, bugun, tur)
        out, _ = D.derle(kaynak)
        return kaynak, out
    iletiler = []
    if taslak is None:
        plan = json.loads(model.sor(sistem, [{"role": "user", "content": baglam + "\n\nGÖREV 1/2: Konuyu seç. Yazının söyleyeceği tek bulguyu ve "
                                                                                  "ayrıntılı geçmişini görmek istediğin serileri (en çok 10 kimlik) ver."}],
                                    efor="medium", sema=PLAN_SEMA))
        print(f"  konu: {plan['konu']}\n  bulgu: {plan['bulgu']}\n  seriler: {', '.join(plan['seriler'][:10])}")
        iletiler = [{"role": "user", "content": baglam + f"\n\nSEÇİLEN KONU: {plan['konu']}\nBULGU: {plan['bulgu']}\n\nSEÇİLEN SERİLERİN GEÇMİŞİ "
                     f"(tarih=değer; `tarih` olgularında yalnız burada gördüğün tarihleri kullan):\n{seri_gecmisi(plan['seriler'])}\n\n"
                     "GÖREV 2/2: Yazıyı kılavuzdaki biçimde tek bir JSON nesnesi olarak yaz."}]
    else:
        seriler = sorted({o["seri"] for o in taslak["olgular"].values() if isinstance(o, dict) and "seri" in o}
                         | {s["seri"] for b in taslak["bloklar"] if b.get("tip") == "grafik" for s in b["seriler"]})
        t = {k: taslak[k] for k in ("baslik", "spot", "olgular", "bloklar", "kaynaklar") if k in taslak}
        t["kisa_ad"] = taslak["id"][11:]
        iletiler = [{"role": "user", "content": baglam + f"\n\nKULLANILAN SERİLERİN GEÇMİŞİ:\n{seri_gecmisi(seriler)}\n\n"
                     "Aşağıda bu yazı için önceden hazırlanmış bir TASLAK var. Taslak yazıldıktan sonra veri güncellendi. Konuyu, yapıyı ve "
                     "anlatımı koru; olguları ve gerekiyorsa cümleleri güncel veriye göre düzelt (son değerler, tarihler, yön). Dış kaynak "
                     "olgularına ve kisa_ad'a dokunma. Yazının tamamını tek bir JSON nesnesi olarak ver.\n\nTASLAK:\n```json\n"
                     + json.dumps(t, ensure_ascii=False, indent=1) + "\n```"}]
    # Her çağrı TEK iletilik bir istektir: düzeltme turlarında önceki yanıt ve hata aynı iletiye eklenir (önceki tur yeniden
    # oynatılmaz; düşünme bloklarının konuşmaya bağlı olduğu modellerde geçmişi düzenleme sorunu doğmaz).
    temel = iletiler[0]["content"]
    kaynak = out = hata = None
    onceki_yanit, editor_turu = None, 0
    for deneme in range(1, 6):
        yanit = None
        if taslak is not None and deneme == 1:
            aday = dict(taslak)                               # önce taslağın kendisi denenir (veri değişmediyse yazım çağrısı yapılmaz)
        else:
            icerik = temel
            if hata:
                if onceki_yanit:
                    icerik += "\n\nÖNCEKİ DENEMEN:\n" + onceki_yanit[:40000]
                icerik += ("\n\nBu deneme reddedildi. Neden:\n" + hata +
                           "\n\nYalnız bu sorunu gider; yazının TAMAMINI yeniden tek bir JSON nesnesi olarak ver.")
            try:
                yanit = model.sor(sistem, [{"role": "user", "content": icerik}], efor="high", azami=YAZI_AZAMI)
                aday = yaziya_cevir(json_ayikla(yanit), bugun, tur, izinli)
                if taslak is not None:
                    aday["id"] = taslak["id"]
            except Kesildi:
                aday, hata = None, ("yanıt uzunluk sınırında kesildi: yazıyı kılavuzdaki uzunlukta tut, gereğinden çok olgu tanımlama "
                                    "ve yanıt olarak yalnız JSON nesnesini ver")
            except D.Hata as e:
                aday, hata = None, str(e)
            except (json.JSONDecodeError, ValueError) as e:
                aday, hata = None, f"yanıt geçerli bir JSON nesnesi değil ({str(e)[:80]})"
        if aday is not None:
            try:
                out, _ = D.derle(aday, dis_atla=False)
                tarih_denetimi(aday, temel, bugun)
                kaynak, hata = aday, None
            except D.Hata as e:
                hata = str(e)
            except Exception as e:      # eksik alan, yanlış tür, sayı yerine metin, bozuk hesap ifadesi: biçime uymuyor → modele düzelttirilir
                hata = f"biçim hatası (kılavuzdaki blok ve olgu biçimine uy): {type(e).__name__}: {str(e)[:120]}"
        if yanit is not None:
            onceki_yanit = yanit
        elif hata:                                            # taslak tutmadı: güncelleme isteğine taslağın hatası eklenir
            onceki_yanit = None
        if hata is None:
            if taslak is not None and deneme == 1:
                print("  taslak güncel veriyle tutuyor")
            editor_turu += 1                                  # editör denetimi (en çok EDITOR_TUR tur)
            e = editor_denetle(model, baglam, kaynak, out)
            if e["uygun"] or not e["sorunlar"]:
                print(f"  editör denetimi: uygun ({editor_turu}. tur)")
                return kaynak, out
            print("  editör denetimi: " + " | ".join(x[:140] for x in e["sorunlar"][:4]))
            if editor_turu >= EDITOR_TUR:
                raise Durdur("editör denetiminden geçemedi: " + " | ".join(x[:160] for x in e["sorunlar"][:3]))
            hata = ("Editör denetimi şu sorunları buldu:\n- " + "\n- ".join(e["sorunlar"]) +
                    "\n\nHer itirazı gider. Düzeltemeyeceğin cümleyi ya da bölümü ÇIKAR. Düzeltirken yeni yorum, yeni olay ya da gereksiz yeni "
                    "rakam ekleme: eklediğin her şey yeniden denetlenecek. İtiraz edilmeyen yerlere dokunma.")
            if onceki_yanit is None:                          # reddedilen metin taslağın kendisiyse onu "önceki deneme" olarak göster
                t = {k: kaynak[k] for k in ("baslik", "spot", "olgular", "bloklar", "kaynaklar") if k in kaynak}
                t["kisa_ad"] = kaynak["id"][11:]
                onceki_yanit = json.dumps(t, ensure_ascii=False)
            kaynak = out = None
        else:
            print(f"  denetleyici ({deneme}. deneme): {hata[:200]}")
        if deneme >= 4:
            break
    raise Durdur("denetleyiciden geçen bir yazı üretilemedi: " + (hata or "")[:300])


def durum_yaz(kayit):
    p = DIZIN / "durum.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        d = {}
    d.setdefault("kosular", []).append(kayit)
    d["kosular"] = d["kosular"][-40:]
    d["son"] = kayit
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")


def kullanim_yaz(kayit):
    p = DIZIN / "kullanim.json"
    try:
        k = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        k = []
    k.append(kayit)
    p.write_text(json.dumps(k[-200:], ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tur", choices=list(D.TURLER))
    ap.add_argument("--gun")
    ap.add_argument("--kuru", action="store_true")
    ap.add_argument("--sahte")
    ap.add_argument("--editor-sina", metavar="KİMLİKLER", help="virgülle ayrılmış yazı kimlikleri: yalnız editör denetimi; hiçbir şey yayımlanmaz")
    a = ap.parse_args()
    if a.editor_sina:
        print(f"Editör sınaması — model: {MODEL}")
        return editor_sina([x for x in a.editor_sina.split(",") if x])
    ayar = json.loads((DIZIN / "ayar.json").read_text(encoding="utf-8"))
    kip = os.environ.get("ANALIZ_KIP", "").strip() or ayar["kip"]       # bulut sınamasında iş akışı 'deneme'ye zorlar
    simdi = dt.datetime.now(TR)
    bugun = dt.date.fromisoformat(a.gun) if a.gun else simdi.date()
    # ayar.json → "ozel": tek seferlik yayın günü (ör. "bu haftaya özel Çarşamba"); o gün olağan analiz günü gibi işler.
    ozeller = [o for o in ayar.get("ozel", []) if o.get("tarih") == bugun.isoformat() and o.get("tur") in ayar["turler"]]
    tur = (a.tur or next((t for t, v in ayar["turler"].items() if v["gun"] == bugun.isoweekday()), None)
           or next((o["tur"] for o in ozeller), None))
    if not tur:
        print(f"Bugün ({bugun}) analiz günü değil — çıkılıyor."); return 0
    oz = next((o for o in ozeller if o["tur"] == tur), {})
    saat = oz.get("saat") or ayar["turler"][tur]["saat"]
    yayin = f"{bugun.isoformat()}T{saat}:00+03:00"
    print(f"Analiz yazısı — {D.TURLER[tur]} · {bugun} · yayın {saat} · kip: {kip} · model: {MODEL}")

    mevcut = [p for p in sorted((DATA / "analiz").glob(f"{bugun.isoformat()}-*.json")) if json.loads(p.read_text(encoding="utf-8")).get("tur") == tur]
    if mevcut and not a.kuru:
        print(f"  bugünün yazısı zaten yayımlanmış: {mevcut[0].stem} — yeniden üretilmiyor"); return 0
    taslak = None
    for p in sorted(YAZILAR.glob(f"{bugun.isoformat()}-*.json")):
        y = json.loads(p.read_text(encoding="utf-8"))
        if y.get("tur") == tur:
            taslak = y
            print(f"  hazır taslak bulundu: {p.name}")
            break
    if a.kuru:
        s, b = sistem_metni(), baglam_metni(bugun, tur)
        print(f"  kılavuz + örnek: {len(s):,} karakter · bağlam: {len(b):,} karakter · kabaca {(len(s) + len(b)) // 3:,} belirteç (tek çağrının girdisi)")
        print("  --- bağlamın başı ---\n" + b[:1500] + "\n  …")
        return 0

    sahte = json.loads(Path(a.sahte).read_text(encoding="utf-8")) if a.sahte else None
    model = None
    kayit = {"zaman": simdi.strftime("%d.%m.%Y %H:%M"), "gun": bugun.isoformat(), "tur": tur, "kip": kip}
    try:
        if sahte is None:
            try:
                import anthropic  # noqa: F401
            except ImportError:
                raise Durdur("`anthropic` paketi kurulu değil")
            if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
                raise Durdur("ANTHROPIC_API_KEY tanımlı değil")
            model = Model()
        try:
            kaynak, out = uret(bugun, tur, model, taslak=taslak, sahte=sahte)
        except Durdur:
            raise
        except D.Hata as e:
            raise Durdur(f"denetleyici: {e}")
        except Exception as e:              # hangi hata olursa olsun neden durum.json'a yazılsın (sabah kontrolcüsü okur)
            if model and isinstance(e, model.anthropic.APIError):
                raise Durdur(f"Claude API hatası: {type(e).__name__}: {str(getattr(e, 'message', e))[:160]}")
            traceback.print_exc()
            raise Durdur(f"beklenmeyen hata: {type(e).__name__}: {str(e)[:160]}")
        out["yayin"] = yayin
        if oz.get("not"):
            out["duyuru"] = str(oz["not"])[:600]          # e-postanın başında gösterilen not (ör. "bundan sonra Pazartesi ve Cuma")
        if kip != "yayin":
            out["deneme"] = True
        YAZILAR.mkdir(exist_ok=True)
        (YAZILAR / f"{kaynak['id']}.json").write_text(json.dumps(kaynak, ensure_ascii=False, indent=1), encoding="utf-8")
        D.CIKTI.mkdir(parents=True, exist_ok=True)
        (D.CIKTI / f"{out['id']}.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        n = D.dizini_yaz()
        kayit.update(sonuc="yayimlandi", id=out["id"], baslik=_temiz(out["baslik"]), rakam=out["dogrulama"]["olgu"], yayin=yayin)
        print(f"✓ {out['id']} — “{_temiz(out['baslik'])}” · {out['dogrulama']['olgu']} rakam denetlendi · dizinde {n} yazı")
        kod = 0
    except Durdur as e:
        kayit.update(sonuc="uretilemedi", neden=str(e)[:400])
        print(f"✗ yazı yayımlanmadı: {e}", file=sys.stderr)
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::warning::Analiz yazısı yayımlanmadı — {str(e)[:200]}")
        kod = 1
    if model:
        kayit.update(model=MODEL, cagri=model.cagri, girdi=model.girdi, cikti=model.cikti, usd=model.maliyet())
        kullanim_yaz({k: kayit.get(k) for k in ("zaman", "tur", "model", "cagri", "girdi", "cikti", "usd", "sonuc")})
        print(f"  kullanım: {model.cagri} çağrı · {model.girdi:,} girdi + {model.cikti:,} çıktı belirteci" + (f" · yaklaşık {model.maliyet()} USD" if model.maliyet() is not None else ""))
    if not a.sahte:
        durum_yaz(kayit)
    return kod


if __name__ == "__main__":
    sys.exit(main())
