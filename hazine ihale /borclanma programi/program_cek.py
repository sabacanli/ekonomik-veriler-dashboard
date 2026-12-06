#!/usr/bin/env python3
"""HMB'nin aylık "İç Borçlanma Stratejisi" duyurularını izler; yeni baskıyı indirip program.json'a işler.

Veri güncellemesinin bir adımıdır (veri_cek.py → MODULLER) ve her koşuda çalışır: HMB'nin duyuru listesine bakar (tek
küçük istek); pakette olmayan bir baskı listelenmişse PDF'ini indirir, okur (program_parse.baski_oku), denetler (denetle)
ve pakete ekler (ekle). Yeni baskı yoksa hiçbir şey indirmez, hiçbir şey yazmaz.

HMB baskıyı, ilk ayından önceki ayın son iş günü 17:00'de yayımlar → ertesi günkü koşuda, yani en geç ayın ilk günü
tabloya girer (06.12.2026'ya kadar PDF'ler elle, harici diskten kopyalanıyordu; Nisan ve Mayıs 2026 baskıları aylarca
fark edilmeden eksik kalmıştı).

Bu belge yılda bir çıkan "Hazine Finansman Programı" duyurusu DEĞİLDİR; o belge sitede kullanılmıyor.

Ya hep ya hiç: bir baskı indirilemez / okunamaz / denetimden geçmezse O BASKI pakete girmez (öbür yeni baskılar girer),
betik "HATA" satırıyla ve 1 koduyla biter — veri_cek bunu koşu kaydına işler, sabah kontrolcüsü söyler. Paket hiçbir
zaman geriye gitmez. PDF'ler pdf/ klasörüne iner (depoya girmez).

Sessiz kalınmayan iki durum daha (ikisi de "HATA" ile biter, paket olduğu gibi kalır, elle bakılır):
  • başlığı anlaşılamayan YENİ bir strateji duyurusu (yeni baskı kaçıyor olabilir);
  • pakete işlenmiş bir dönemin HMB'de başka bir dosyayla durması (belge düzeltilip yeniden yüklenmiş demektir —
    pakette eski belgenin rakamları vardır; düzeltme: eski PDF'i pdf/ klasöründen sil, --arsiv, sonra program_parse.py).

    python3 "hazine ihale /borclanma programi/program_cek.py"          yeni baskı varsa işle
    python3 "hazine ihale /borclanma programi/program_cek.py" --kuru   yalnız listele (indirmez, yazmaz)
    python3 "hazine ihale /borclanma programi/program_cek.py" --arsiv  paketteki baskıların eksik PDF'lerini indir (yazmaz;
                                                                       paketi program_parse.py ile baştan kurmadan önce)
"""
import datetime as dt
import html
import importlib.util
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent

spec = importlib.util.spec_from_file_location("program_parse", HERE / "program_parse.py")
pp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pp)

# HMB'nin herkese açık duyuru uç noktası (www.hmb.gov.tr sayfaları düz istekte boş kabuk döner; bu uç nokta JSON verir).
LISTE_API = "https://www.hmb.gov.tr/portal/v2/posts"
LISTE_PARAM = {"search": "İç Borçlanma Stratejisi", "per_page": 40}
PDF_URL = re.compile(r"https://ms\.hmb\.gov\.tr/uploads/\d{4}/\d{2}/[A-Za-z0-9._-]+\.pdf")     # yalnız bu kalıptaki bağlantı indirilir
UA = {"User-Agent": "Mozilla/5.0"}
EN_AZ_BAYT, EN_COK_BAYT = 50_000, 20_000_000      # baskılar ~0,5 MB; bunun dışı PDF değil / yanlış dosya demektir
TARIH_PAYI_GUN = 10                               # duyurunun tarihi ile belgenin üstündeki tarih arasındaki en çok fark



def duz(s):
    """Karşılaştırma biçimi: büyük/küçük harf ve Türkçe İ / I / ı ayrımı yok sayılır ('ARALIK' = 'Aralık' = 'aralik')."""
    return (s or "").replace("İ", "i").replace("I", "i").replace("ı", "i").lower()


AY_DUZ = {duz(a): n for a, n in pp.AY_NO.items()}
BASLIK = re.compile(r"^\s*([a-zçğöşü]+)(?:\s+(\d{4}))?\s*[–—-]\s*([a-zçğöşü]+)\s+(\d{4})\s+iç borçlanma stratejisi\s*$")


def getir(url, params=None, ikili=False, deneme=3):
    """HTTP GET (3 deneme, 5 ve 10 sn arayla) → JSON ya da bayt. Sınamalar bu işlevi sahteler."""
    import requests
    son = None
    for i in range(deneme):
        try:
            r = requests.get(url, params=params, headers=UA if ikili else dict(UA, Accept="application/json"), timeout=60)
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}")
            return r.content if ikili else r.json()
        except Exception as e:      # ağ hatası, zaman aşımı, JSON olmayan yanıt
            son = e
            if i < deneme - 1:
                time.sleep(5 * (i + 1))
    raise RuntimeError(f"{type(son).__name__}: {str(son)[:120]}")


def donem(baslik):
    """Duyuru başlığı → baskının ilk ayı ('Aralık 2026 – Şubat 2027 İç Borçlanma Stratejisi' → '2026-12'); anlaşılmazsa None."""
    m = BASLIK.match(duz(html.unescape(baslik or "").replace("\xa0", " ")))
    if not m or m.group(1) not in AY_DUZ or m.group(3) not in AY_DUZ:
        return None
    a1, a2, y2 = AY_DUZ[m.group(1)], AY_DUZ[m.group(3)], int(m.group(4))
    y1 = int(m.group(2)) if m.group(2) else (y2 - 1 if a1 > a2 else y2)
    ilk = f"{y1}-{a1:02d}"
    return ilk if pp.ay_ekle(ilk, 2) == f"{y2}-{a2:02d}" else None      # baskı tam üç ayı kapsar


def liste_coz(kayitlar):
    """Uç noktanın yanıtı → ([{'ilk_ay', 'baslik', 'tarih', 'url'}] ilk aya göre sıralı, [anlaşılamayan baskı duyuruları]).
    Aylık baskı duyurusu = başlığında 'Borçlanma Stratejisi' VE bir ay adı geçen duyuru. Aramaya takılan öbür duyurular
    (basın açıklamaları, yıllık program) yok sayılır; baskıya benzeyip de çözülemeyenler ikinci listede döner."""
    if not isinstance(kayitlar, list):
        raise RuntimeError("duyuru listesi beklenen biçimde değil")
    iyi, kotu = {}, []
    for k in kayitlar:
        try:
            baslik = html.unescape(k["title"]["rendered"]).strip()
            tarih = str(k["date"])[:10]
            icerik = k["content"]["rendered"]
        except (KeyError, TypeError):
            continue
        d = duz(baslik)
        if "borçlanma stratejisi" not in d or not any(a in d for a in AY_DUZ):
            continue
        ilk = donem(baslik)
        baglar = sorted(set(PDF_URL.findall(icerik)))
        if ilk is None or len(baglar) != 1:
            kotu.append({"baslik": baslik, "tarih": tarih, "neden": "başlık anlaşılamadı" if ilk is None else f"{len(baglar)} PDF bağlantısı"})
            continue
        if ilk not in iyi or tarih > iyi[ilk]["tarih"]:      # aynı dönem iki kez duyurulduysa yenisi
            iyi[ilk] = {"ilk_ay": ilk, "baslik": baslik, "tarih": tarih, "url": baglar[0]}
    return [iyi[a] for a in sorted(iyi)], kotu


def eksikler(liste, paket):
    """Listelenen baskılardan pakete işlenmemiş olanlar (paketin ilk ayından sonrakiler; paket boşsa hepsi)."""
    islenen = pp.islenenler(paket)
    bas = min(paket.get("aylar") or {"0000-00": 0})
    return [k for k in liste if k["ilk_ay"] >= bas and k["ilk_ay"] not in islenen]


def degisenler(liste, paket):
    """Pakete işlenmiş bir dönemi HMB başka bir dosyayla yayımlıyorsa → [(duyuru kaydı, paketteki dosya adı)].
    06.12.2026'da 24 baskının hepsinde paketteki dosya adı HMB'deki bağlantıyla birebir aynıydı; fark, belgenin
    düzeltilip yeniden yüklendiğini gösterir. Eski paketlerde 'baskilar' listesi yoktur: denetlenemez, boş döner."""
    eldeki = {b.get("ilk_ay"): b.get("dosya") for b in paket.get("baskilar") or [] if isinstance(b, dict)}
    return [(k, eldeki[k["ilk_ay"]]) for k in liste
            if eldeki.get(k["ilk_ay"]) and k["url"].rsplit("/", 1)[1] != eldeki[k["ilk_ay"]]]


def pdf_al(kayit, klasor):
    """Baskının PDF'ini klasöre indirir (aynı adla sağlam dosya varsa yeniden indirmez) → dosya yolu."""
    if not PDF_URL.fullmatch(kayit["url"]):
        raise pp.BaskiHatasi(f"{kayit['baslik']}: beklenmeyen bağlantı")
    yol = Path(klasor) / kayit["url"].rsplit("/", 1)[1]
    if yol.is_file() and yol.stat().st_size >= EN_AZ_BAYT and yol.read_bytes()[:4] == b"%PDF":
        return yol
    try:
        veri = getir(kayit["url"], ikili=True)
    except Exception as e:
        raise pp.BaskiHatasi(f"{pp.kisa_ad(yol.name)}: indirilemedi ({str(e)[:100]})") from e
    if veri[:4] != b"%PDF" or not EN_AZ_BAYT <= len(veri) <= EN_COK_BAYT:
        raise pp.BaskiHatasi(f"{pp.kisa_ad(yol.name)}: gelen dosya PDF değil ya da boyutu olağan dışı ({len(veri)} bayt)")
    Path(klasor).mkdir(parents=True, exist_ok=True)
    gecici = yol.with_suffix(".pdf.yeni")
    gecici.write_bytes(veri)
    os.replace(gecici, yol)
    return yol


def baski_al(kayit, klasor):
    """İndir → oku → denetle. Sorun varsa BaskiHatasi; yoksa pakete eklenecek baskı.
    Denetimden geçmeyen dosya klasörde kendi adıyla BIRAKILMAZ (adı .hatali olur): kalsaydı sonraki koşu, HMB belgeyi
    düzeltmiş olsa bile, indirmeden o dosyayı yeniden kullanırdı."""
    yol = pdf_al(kayit, klasor)
    try:
        b = pp.baski_oku(yol)
        sorun = pp.denetle(b, kayit["ilk_ay"])
        try:
            if abs((dt.date.fromisoformat(b["yayin"] or "") - dt.date.fromisoformat(kayit["tarih"])).days) > TARIH_PAYI_GUN:
                sorun.append(f"{pp.kisa_ad(b['dosya'])}: belgedeki tarih ({b['yayin']}) duyuru tarihiyle ({kayit['tarih']}) tutmuyor")
        except ValueError:
            pass                    # okunamayan yayın tarihini denetle zaten yazdı
        if sorun:
            raise pp.BaskiHatasi("; ".join(sorun[:3]) + (f" (+{len(sorun) - 3} sorun)" if len(sorun) > 3 else ""))
    except pp.BaskiHatasi:
        try:
            os.replace(yol, yol.with_name(yol.name + ".hatali"))
        except OSError:
            pass
        raise
    return b


def main(argv=None):
    arg = sys.argv[1:] if argv is None else argv
    try:
        eski = json.loads(pp.OUT.read_text(encoding="utf-8"))
        if not isinstance(eski, dict) or not isinstance(eski.get("aylar"), dict):
            raise ValueError("beklenen biçimde değil")
    except FileNotFoundError:
        eski = pp.bos_paket()
    except Exception as e:          # bozuk paketin üstüne yazılmaz, sessizce baştan da kurulmaz
        print(f"HATA: {pp.OUT.name} okunamadı ({type(e).__name__}: {str(e)[:80]}) — YAZILMADI")
        return 1
    try:
        liste, anlasilmayan = liste_coz(getir(LISTE_API, params=LISTE_PARAM))
    except Exception as e:
        print(f"HATA: HMB duyuru listesi okunamadı ({str(e)[:140]}) — YAZILMADI")
        return 1
    if not liste:
        print("HATA: HMB duyuru listesinde İç Borçlanma Stratejisi bulunamadı (uç nokta ya da başlık biçimi değişmiş olabilir) — YAZILMADI")
        return 1
    islenen = pp.islenenler(eski)
    son_islenen = max(islenen) if islenen else "0000-00"
    # Paketteki son baskıdan YENİ bir strateji duyurusu anlaşılamıyorsa yeni baskı kaçıyor olabilir: sessiz kalınmaz.
    son_yayin = max((v.get("yayin") or "" for v in (eski.get("aylar") or {}).values() if isinstance(v, dict)), default="")
    kacan = [k for k in anlasilmayan if k["tarih"] > son_yayin]
    eksik = eksikler(liste, eski)
    degisen = degisenler(liste, eski)
    son = liste[-1]
    if "--arsiv" in arg:      # paketi baştan kurmak (program_parse.py) için: işlenmiş baskıların klasörde olmayan PDF'leri
        istenen = [k for k in liste if k["ilk_ay"] in islenen]
        inen, kalan = 0, []
        for k in istenen:
            try:
                pdf_al(k, pp.PDF_DIR)
                inen += 1
            except pp.BaskiHatasi as e:
                kalan.append(str(e))
        listede_yok = sorted(islenen - {k["ilk_ay"] for k in liste})
        print(f"arşiv: paketteki {len(islenen)} baskının {inen} PDF'i {pp.PDF_DIR.name}/ klasöründe"
              + (f"; HMB listesinde artık olmayan {len(listede_yok)} baskı: {', '.join(listede_yok)}" if listede_yok else ""))
        if kalan:
            print(f"HATA: {len(kalan)} PDF indirilemedi — " + " | ".join(kalan[:3]))
            return 1
        return 0
    if not eksik and not kacan and not degisen:
        not_ = "" if son["ilk_ay"] >= son_islenen else f" (liste paketin gerisinde: pakette {son_islenen})"
        print(f"Yeni baskı yok — HMB'deki son baskı: {son['baslik']} ({son['tarih']}); pakette {len(islenen)} baskı{not_}.")
        return 0
    if "--kuru" in arg:
        for k in eksik:
            print(f"işlenecek: {k['baslik']} ({k['tarih']}) ← {k['url'].rsplit('/', 1)[1]}")
        for k in kacan:
            print(f"anlaşılamayan duyuru: {k['baslik']} ({k['tarih']}) — {k['neden']}")
        for k, eski_ad in degisen:
            print(f"yeniden yüklenmiş belge: {k['baslik']} ({k['tarih']}) — HMB'de {k['url'].rsplit('/', 1)[1]}, pakette {eski_ad}")
        print("(kuru koşu: indirilmedi, yazılmadı)")
        return 0
    paket, eklenen = eski, []
    hatalar = [f"{k['baslik']} ({k['tarih']}): {k['neden']}" for k in kacan]
    hatalar += [f"{k['ilk_ay']} baskısı HMB'de yeniden yüklenmiş — pakette eski belgenin rakamları duruyor, elle bakılmalı "
                f"(HMB'de {k['url'].rsplit('/', 1)[1]}, pakette {eski_ad})" for k, eski_ad in degisen]
    for k in eksik:
        try:
            b = baski_al(k, pp.PDF_DIR)
        except pp.BaskiHatasi as e:
            hatalar.append(str(e))
            print(f"✗ {k['baslik']}: {e}")
            continue
        paket = pp.ekle(paket, b)
        eklenen.append(k)
        print(f"✓ {k['baslik']} ({k['tarih']}) işlendi ← {b['dosya']}")
    if eklenen:
        geri = pp.geriye_gidis(eski, paket)
        if geri:
            print("HATA: GERİYE GİDEN paket — YAZILMADI: " + "; ".join(geri[:4]))
            return 1
        pp.yaz(paket)
        aylar = sorted({a for k in eklenen for a in (k["ilk_ay"], pp.ay_ekle(k["ilk_ay"]), pp.ay_ekle(k["ilk_ay"], 2))})
        print(f"{len(eklenen)} yeni baskı pakete işlendi → {pp.OUT.name} ({paket['baski_sayisi']} baskı, {len(paket['aylar'])} ay; "
              f"güncellenen aylar {aylar[0]} … {aylar[-1]})")
    if hatalar:
        print(f"HATA: İç Borçlanma Stratejisi — {len(hatalar)} sorun: " + " | ".join(h[:220] for h in hatalar[:3])
              + (f" · işlenebilen {len(eklenen)} baskı eklendi" if eklenen else " — YAZILMADI"))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
