#!/usr/bin/env python3
"""BDDK haftalık bülten — TL ve USD dosyalarını tarayıcısız çeker (bulutta bddk-haftalik.yml; yerelde de çalışır).

Neden var (11.12.2026): dosyalar yalnız yerel bilgisayarda Selenium + Chrome ile çekiliyordu ("bddk veri çekme" projesi);
bilgisayar kapalıyken hafta kaçıyordu. Görünmez (headless) Chrome'u BDDK'nın güvenlik duvarı engelliyor — o engel
AŞILMAZ. Bu betik tarayıcı sürmez: "Gelişmiş Gösterim" sayfasının kendi rapor formunu düz HTTP isteğiyle gönderir
(carry/carry_fetch.py ve "bddk aylik/fetch_bddk.py" ile aynı yöntem) ve dönen tabloyu, Selenium betiğinin ürettiği dosyayla
AYNI düzende Excel'e yazar. Seçimler Selenium betiğindekilerle birebir aynıdır (21 kalem, TP/YP/Toplam, sektör + dört grup,
bitiş = son hafta, başlangıç = bir yıl önceki aynı hafta). 04.12.2026 haftasında iki yolun dosyaları hücre hücre aynı çıktı.

  python3 "bddk haftalik/cek.py"            TL ve USD → BDDK_INDIR ya da "bddk veri çekme" klasörüne bddk_krediler_<PB>_<damga>.xlsx
  python3 "bddk haftalik/cek.py" --karsilastir bddk_data     çekileni o klasördeki son dosyalarla hücre hücre karşılaştırır (yazmaz)

Ya hep ya hiç: iki para biriminin tablosu da okunup biçim denetiminden geçmeden hiçbir dosya yazılmaz. İçerik denetimi
(bddk_analiz.dogrula) yayın adımında, bddk_yayinla.py içinde yapılır.
"""
import argparse
import datetime as dt
import os
import re
import sys
import time
from pathlib import Path

import lxml.html
import pandas as pd
import requests

DIZIN = Path(__file__).resolve().parent
KOK = DIZIN.parent
BUNDLE = str(KOK / "bddk aylik" / "bddk_ca_bundle.pem")      # BDDK sunucusu ara sertifikayı göndermiyor
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126.0 Safari/537.36"
SAYFA = "https://www.bddk.org.tr/BultenHaftalik/tr/Gelismis"

# Kalemler: (BDDK kimliği, sayfadaki ad) — sıra Selenium betiğinin tıklama sırasıdır ama tablo sırasını BDDK belirler.
# Ad tutmazsa BDDK kimlikleri değiştirmiştir: yanlış kalem çekilmez, betik durur.
KALEMLER = [
    ("5717", "Toplam Menkul Değerler (2+5+8)"),
    # Devlet tahvili üç portföyün altında ayrı ayrı durur (K/Z, diğer kapsamlı gelir, itfa edilmiş maliyet) — sitede toplamı yazılır
    ("5874", "- Devlet Tahvilleri (Bilgi için)"), ("5876", "- Devlet Tahvilleri (Bilgi için)"), ("5878", "- Devlet Tahvilleri (Bilgi için)"),
    ("5745", "Bankalardan Alacaklar (5+6)"), ("5747", "b) Yurtdışı Bankalar"),
    ("5687", "Toplam Krediler (2+10)"), ("5688", "Tüketici Kredileri ve Bireysel Kredi Kartları (3+7)"),
    ("5690", "a) Konut"), ("5691", "b) Taşıt"), ("5692", "c) İhtiyaç"), ("5694", "Bireysel Kredi Kartları (8+9)"),
    ("5698", "Ticari ve Diğer Krediler"), ("5705", "Kurumsal Kredi Kartları (17+18) (Bilgi)"),
    ("5882", "Kredili Mevduat Hesapları-Tüketici Kredileri (Bilgi)"), ("5883", "Kredili Mevduat Hesapları-Taksitli Ticari Krediler(Bilgi)"),
    ("5730", "Mevduat (Katılım Fonu) (2+5+8)"), ("5731", "Gerçek Kişiler (3+4)"), ("5734", "Ticari Kuruluşlar (6+7)"),
    ("5749", "Bankalara Borçlar (11+12)"), ("5751", "b) Yurtdışı Bankalar"), ("5870", "Repo İşl. Sağlanan Fonlar"),
    ("5752", "İhraç Edilen Menkul Kıymetler (Net)"),
]
TARAFLAR = [("10001", "Sektör"), ("10008", "Mevduat - Kamu"), ("10009", "Mevduat - Yabancı"), ("10010", "Mevduat - Yerli Özel"), ("10004", "Katılım")]
PARALAR = {"TL": "Milyon TL", "USD": "Milyon USD"}      # form değeri → tablonun "Birim:" satırında beklenen ifade
TARIH = re.compile(r"^\s*(\d{1,2})[./](\d{1,2})[./](\d{4})\s*$")


class Hata(Exception):
    pass


def duz(s):
    return " ".join((s or "").replace("\xa0", " ").split())


def tekrarla(is_, n=3, bekle=5):
    for i in range(n):
        try:
            return is_()
        except Hata:
            raise
        except Exception:
            if i == n - 1:
                raise
            time.sleep(bekle * (i + 1))


def sayfa_al(S):
    """Form sayfası → (doğrulama anahtarı, bitiş değeri, başlangıç değeri). Kalem ve taraf kimlikleri sayfayla karşılaştırılır."""
    r = tekrarla(lambda: S.get(SAYFA, timeout=60))
    r.raise_for_status()
    doc = lxml.html.fromstring(r.text)
    form = doc.xpath('//form[contains(@action, "GelismisRaporGetir")]')
    if not form:
        raise Hata(f"rapor formu sayfada yok (başlık: {duz(''.join(doc.xpath('//title/text()')))[:80]!r}) — sayfa değişmiş ya da erişim engellenmiş")
    tok = form[0].xpath('.//input[@name="__RequestVerificationToken"]/@value')
    if not tok:
        raise Hata("formda doğrulama anahtarı yok — sayfa değişmiş")
    for kid, ad in KALEMLER:
        e = doc.xpath(f'//*[@id="Kalem-{kid}"]')
        gorunen = duz(e[0].text_content()) if e else None
        if gorunen is None or ad not in gorunen:
            raise Hata(f"kalem {kid} sayfada beklenen adla yok (beklenen {ad!r}, sayfada {gorunen!r}) — BDDK kimlikleri değişmiş olabilir")
    for tid, ad in TARAFLAR:
        e = doc.xpath(f'//*[@id="Taraf-{tid}"]')
        gorunen = duz(e[0].text_content()) if e else None
        if gorunen is None or gorunen.lower() != ad.lower():
            raise Hata(f"taraf {tid} sayfada beklenen adla yok (beklenen {ad!r}, sayfada {gorunen!r})")
    secenek = lambda sid: [(o.get("value"), duz(o.text)) for o in doc.xpath(f'//select[@id="{sid}"]//option')]
    bitisler, baslar = secenek("bitisTarih"), secenek("baslangicTarih")
    if not bitisler or not baslar:
        raise Hata("tarih listeleri sayfada yok — sayfa değişmiş")
    bitis_deger, bitis_ad = bitisler[0]                                   # ilk seçenek = son yayımlanan hafta
    m = re.search(r"(\d{1,2})\.(\d{1,2})\.(\d{4})\s*\((\d+)\.Hafta\)", bitis_ad)
    if not m:
        raise Hata(f"son hafta seçeneği okunamadı: {bitis_ad!r}")
    yil, hafta = int(m.group(3)), int(m.group(4))
    # başlangıç: bir yıl önceki aynı hafta numarası (Selenium betiğindeki kural); yoksa o yılın en yakın haftası
    aday = []
    for deger, ad in baslar:
        mm = re.search(r"\.(\d{4})\s*\((\d+)\)?\.Hafta\)", ad)
        if mm and int(mm.group(1)) == yil - 1:
            aday.append((abs(int(mm.group(2)) - hafta), deger, ad))
    if not aday:
        raise Hata(f"başlangıç listesinde {yil - 1} yılına ait hafta yok")
    _, bas_deger, bas_ad = min(aday)
    return tok[0], bitis_deger, bas_deger, f"{bas_ad} → {bitis_ad}"


def tablo_cek(S, tok, bas, bitis, para):
    """Rapor formunu gönderir → ham tablo satırları (her hücre metin). Kalem adı yalnız üç sütunluk grubun İLK sütununda
    durur (tarayıcının Excel dışa aktarımıyla aynı düzen)."""
    veri = ([("__RequestVerificationToken", tok), ("BaslangicTarihi", bas), ("BitisTarihi", bitis), ("dil", "tr")]
            + [("Kalemler", k) for k, _ in KALEMLER] + [("Taraflar", t) for t, _ in TARAFLAR]
            + [("SeciliParalar", para)] + [("kalemSutun", s) for s in ("TP", "YP", "Toplam")])
    r = tekrarla(lambda: S.post(SAYFA + "/GelismisRaporGetir", data=veri, timeout=240, headers={"Referer": SAYFA}))
    r.raise_for_status()
    doc = lxml.html.fromstring(r.text)
    tb = doc.xpath('//*[@id="TabloExcelGelismis"]')
    if not tb:
        raise Hata(f"{para}: yanıtta rapor tablosu yok (başlık: {duz(''.join(doc.xpath('//title/text()')))[:80]!r})")
    satirlar = []
    for tr in tb[0].xpath(".//tr"):
        hucreler = []
        for c in tr.xpath("./th|./td"):
            hucreler.append(duz(c.text_content()))
            hucreler += [""] * (int(c.get("colspan") or 1) - 1)
        if hucreler:
            satirlar.append(hucreler)
    return satirlar


def sayi(s):
    """'1.234,56' → 1234.56 (Selenium betiğindeki _parse_number ile aynı kurallar)."""
    s = (s or "").strip().replace("\xa0", "").replace(" ", "")
    if not s or s.lower() in ("nan", "none", "-"):
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    elif "." in s:
        p = s.split(".")
        if len(p) > 2 or (len(p) == 2 and len(p[1]) == 3):
            s = s.replace(".", "")
    try:
        return float(s)
    except ValueError:
        return None


def duzenle(satirlar, para):
    """Ham tablo → Selenium betiğinin yazdığı düzende DataFrame (başlık: 'Tablo / Kalem / TP', 'YP', 'TOPLAM', …; ilk sütun
    Tarih; sektörden sonraki her grubun adı kendi satırında). Biçim beklenenden farklıysa Hata."""
    n = 1 + 3 * len(KALEMLER)
    if not satirlar or PARALAR[para] not in satirlar[0][0]:
        raise Hata(f"{para}: tablo birimi beklenen değil ({(satirlar[0][0] if satirlar else '')!r}; beklenen {PARALAR[para]!r}) — para birimi seçimi tutmamış")
    ilk = next((i for i, s in enumerate(satirlar) if TARIH.match(s[0])), None)
    if ilk is None or ilk < 2:
        raise Hata(f"{para}: tabloda tarih satırı yok")
    for s in satirlar[:ilk]:
        s += [""] * (n - len(s))
    if any(len(s) != n for s in satirlar[:2]):
        raise Hata(f"{para}: başlık {len(satirlar[0])} sütun, beklenen {n} (kalem sayısı değişmiş)")
    basliklar, gorulen = [], {}
    for c in range(n):
        if c == 0:
            b = "Tarih"
        else:
            parca = []
            for s in satirlar[:ilk]:
                v = s[c].strip()
                if v and v not in parca:
                    parca.append(v)
            b = " / ".join(parca) if parca else f"Kolon_{c + 1}"
        if b in gorulen:
            gorulen[b] += 1
            b = f"{b}_{gorulen[b]}"
        else:
            gorulen[b] = 0
        basliklar.append(b)
    kalem_adlari = [satirlar[0][1 + 3 * i] for i in range(len(KALEMLER))]
    if any(not a for a in kalem_adlari) or [satirlar[1][c] for c in range(1, 4)] != ["TP", "YP", "TOPLAM"]:
        raise Hata(f"{para}: başlık düzeni beklenen değil (ikinci satır: {satirlar[1][1:4]})")
    kolon = {b: [] for b in basliklar}
    gruplar = [duz(s[0]) for s in satirlar[2:ilk] if s[0].strip()]
    for s in satirlar[ilk:]:
        if TARIH.match(s[0]):
            if len(s) != n:
                raise Hata(f"{para}: {s[0]} satırı {len(s)} sütun, beklenen {n}")
        else:
            gruplar.append(duz(s[0]))
            s = [s[0]] + [""] * (n - 1)
        for c, b in enumerate(basliklar):
            kolon[b].append(s[0].strip() if c == 0 else sayi(s[c]))
    beklenen = [ad for _, ad in TARAFLAR]
    if [g.lower() for g in gruplar] != [b.lower() for b in beklenen]:
        raise Hata(f"{para}: tablodaki gruplar beklenen değil ({gruplar}; beklenen {beklenen})")
    df = pd.DataFrame({b: (kolon[b] if c == 0 else pd.Series(kolon[b], dtype="float64")) for c, b in enumerate(basliklar)})
    haftalar = df["Tarih"].map(lambda v: bool(TARIH.match(v))).sum()
    if haftalar < 5 * 50:
        raise Hata(f"{para}: tabloda {haftalar} hafta satırı var (beş grup × en az 50 bekleniyordu)")
    return df


def cek():
    S = requests.Session()
    S.headers.update({"User-Agent": UA, "Accept-Language": "tr-TR,tr;q=0.9"})
    S.verify = BUNDLE
    tok, bitis, bas, aralik = sayfa_al(S)
    print(f"BDDK haftalık: {aralik}")
    out = {}
    for para in PARALAR:
        out[para] = duzenle(tablo_cek(S, tok, bas, bitis, para), para)
        print(f"  {para}: {out[para].shape[0]} satır × {out[para].shape[1]} sütun · son hafta {out[para]['Tarih'].iloc[0]}")
        time.sleep(2)
    if list(out["TL"]["Tarih"]) != list(out["USD"]["Tarih"]):
        raise Hata("TL ve USD tablolarının hafta listeleri aynı değil")
    return out


def karsilastir(out, klasor):
    """Çekilen tabloları klasördeki en yeni dosyalarla hücre hücre karşılaştırır → fark sayısı."""
    fark = 0
    for para, df in out.items():
        dosyalar = sorted(Path(klasor).glob(f"bddk_krediler_{para}_*.xlsx"), key=lambda p: p.stat().st_mtime)
        if not dosyalar:
            print(f"  {para}: karşılaştırılacak dosya yok"); fark += 1; continue
        eski = pd.read_excel(dosyalar[-1], sheet_name=0)
        if list(eski.columns) != list(df.columns) or eski.shape != df.shape:
            print(f"  {para}: düzen farklı — dosya {eski.shape}, çekilen {df.shape}; farklı başlıklar: "
                  f"{[(a, b) for a, b in zip(eski.columns, df.columns) if a != b][:4]}")
            fark += 1; continue
        n = 0
        for c in df.columns:
            a, b = eski[c], df[c]
            if c == "Tarih":
                n += int((a.astype(str).str.strip() != b.astype(str).str.strip()).sum())
            else:
                n += int((~((a.isna() & b.isna()) | ((a - b).abs() < 1e-9))).sum())
        print(f"  {para}: {dosyalar[-1].name} ile {df.shape[0] * df.shape[1]} hücreden {n} fark")
        fark += n
    return fark


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--karsilastir", metavar="KLASÖR", help="dosya yazma; çekileni bu klasördeki son dosyalarla karşılaştır")
    a = ap.parse_args()
    try:
        out = cek()
    except Hata as e:
        print(f"HATA: BDDK haftalık çekilemedi — {e} — dosyalar YAZILMADI")
        return 1
    except Exception as e:
        print(f"HATA: BDDK haftalık çekilemedi — {type(e).__name__}: {str(e)[:200]} — dosyalar YAZILMADI")
        return 1
    if a.karsilastir:
        f = karsilastir(out, a.karsilastir)
        print("KARŞILAŞTIRMA: " + ("birebir aynı" if f == 0 else f"{f} fark"))
        return 0 if f == 0 else 1
    hedef = Path(os.environ.get("BDDK_INDIR") or KOK / "bddk veri çekme")
    hedef.mkdir(parents=True, exist_ok=True)
    damga = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    gecici = []
    for para, df in out.items():                      # önce ikisi de geçici adla yazılır, sonra birlikte yerine konur
        g = hedef / f".yaziliyor_{para}_{damga}.xlsx"
        with pd.ExcelWriter(g, engine="openpyxl") as w:
            df.to_excel(w, sheet_name="Veri", index=False)
        gecici.append((g, hedef / f"bddk_krediler_{para}_{damga}.xlsx"))
    for g, son in gecici:
        os.replace(g, son)
        print(f"BAŞARILI: {son.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
