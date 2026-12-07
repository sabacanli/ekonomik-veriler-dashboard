"""
DİBS kimin elinde? — TCMB haftalık Menkul Kıymet İstatistikleri (EVDS, "DİBS, Yazılı Değer": bie_dibsyazdeg).
==============================================================================================================
Devlet iç borçlanma senetlerinin elinde tutan kesime göre yazılı (nominal) değeri; haftalık (Cuma), milyon TL, 11.09.2020'den beri.
İç Borç Stoku sayfasındaki "yabancı ve hanehalkı payı" grafiği ile "kimin elinde" tablosu bundan kurulur.

Pay = kesimin stoku / toplam DİBS stoku (TP.DIBSYAZDEG.ST). Payda döviz ve altın cinsi kâğıtları da içerir; TCMB bu veriyi
para birimine ya da kâğıt türüne göre AYIRMAZ (yabancının elindeki kâğıdın türü kamuya açık değildir).
Yurt dışı yerleşikler (S.2), Türkiye'deki bankaların yurt dışı şubelerini de içerir; şubeler ayrıca saklanır.

Çıktı: sahiplik.json — {"tarih": [...], "toplam": [...], "kesim": {kimlik: [...]}} (milyar TL). Her koşuda baştan çekilir
(TCMB geçmiş haftaları düzeltebilir); kayıttaki hafta sayısı azalamaz, son hafta geriye gidemez.

YA HEP YA HİÇ: denetim tutmazsa dosya YAZILMAZ (çıkış 1, önceki dosya durur):
  • her haftada bütün kesimler ve toplam doludur (boş hafta atılmaz, hata sayılır — son haftalar dâhil);
  • kesimlerin toplamı o haftanın toplamını tutar (binde 2 pay; alt kırılımlar üst kalemi aşmaz);
  • haftalar Cuma'dır, sıralıdır, aralarında 10 günden uzun boşluk yoktur; ilk hafta 2020'dedir;
  • son hafta bugünden ileri ya da 35 günden eski değildir; önceki kayıttan geriye gidilmez.
"""
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import requests

EVDS_URL = "https://evds3.tcmb.gov.tr/igmevdsms-dis"
SCRIPT_DIR = Path(__file__).parent
CIKTI = SCRIPT_DIR / "sahiplik.json"
BAS = dt.date(2020, 9, 11)      # serinin ilk haftası

ON = "TP.DIBSYAZDEG."
TOPLAM = ON + "ST"
# kimlik → (seri, sitede görünen ad). Bu on bir kesim toplamı verir (S.1'in alt kalemleri + S.2).
KESIM = {
    "banka": (ON + "S122", "Bankalar"),
    "tcmb": (ON + "S121", "Merkez Bankası"),
    "emeklilik": (ON + "S129", "Emeklilik fonları"),
    "hanehalki": (ON + "S14", "Hanehalkı"),
    "yurtdisi": (ON + "S2", "Yurt dışı yerleşikler"),
    "fon": (ON + "S1234", "Yatırım fonları"),
    "genel_yonetim": (ON + "S13", "Genel yönetim"),
    "reel": (ON + "S11", "Finansal olmayan kuruluşlar"),
    "sigorta": (ON + "S128", "Sigorta şirketleri"),
    "diger_fin": (ON + "S125", "Diğer finansal aracılar"),
    "fin_yardimci": (ON + "S126", "Finansal yardımcılar"),
    "kak": (ON + "S15", "Kâr amacı gütmeyen kuruluşlar"),
}
EK = {"yurtdisi_sube": ON + "S228"}      # Türkiye'deki bankaların yurt dışı şubeleri (yurt dışı yerleşiklerin içinde)
TOPLAM_TOL = 0.002
EN_ESKI_GUN = 35


def evds(kodlar, bas, son, anahtar):
    url = f"{EVDS_URL}/series={'-'.join(kodlar)}&startDate={bas:%d-%m-%Y}&endDate={son:%d-%m-%Y}&type=json"
    hata = None
    for deneme in range(3):
        try:
            r = requests.get(url, headers={"key": anahtar, "User-Agent": "Mozilla/5.0"}, timeout=90)
            r.raise_for_status()
            ogeler = r.json().get("items") or []
            if not ogeler:
                raise RuntimeError(f"EVDS boş yanıt verdi ({bas:%d.%m.%Y} → {son:%d.%m.%Y})")
            return ogeler
        except Exception as e:      # anahtar başlıkta gider; adres satırında yoktur
            hata = RuntimeError(f"{type(e).__name__}: {str(e)[:120]}")
            time.sleep(3)
    raise hata


def cek(bugun, anahtar):
    """→ {iso tarih: {seri kodu: milyon TL ya da None}}"""
    kodlar = [TOPLAM] + [k for k, _ in KESIM.values()] + list(EK.values())
    out = {}
    for yil in range(BAS.year, bugun.year + 1):
        a, z = max(BAS, dt.date(yil, 1, 1)), min(bugun, dt.date(yil, 12, 31))
        if a > z:
            continue
        try:
            ogeler = evds(kodlar, a, z, anahtar)
        except RuntimeError:
            if yil == bugun.year and (bugun - a).days <= 10:      # yılın ilk günleri: henüz hafta yayımlanmamış olabilir
                continue
            raise
        for it in ogeler:
            g, ay, y = it["Tarih"].split("-")
            out[f"{y}-{int(ay):02d}-{int(g):02d}"] = {k: (None if it.get(k.replace(".", "_")) in (None, "", "ND") else float(it[k.replace(".", "_")])) for k in kodlar}
    return out


def denetle(ham, bugun, onceki=None):
    """Ham haftalık kayıt → yayımlanacak paket (milyar TL). Tutarsızlıkta ValueError."""
    sorun = []
    tarihler = sorted(ham)
    if len(tarihler) < 200:
        raise ValueError(f"yalnız {len(tarihler)} hafta geldi")
    gun = [dt.date.fromisoformat(t) for t in tarihler]
    if gun[0].year != 2020:
        sorun.append(f"ilk hafta {tarihler[0]} — seri baştan gelmedi")
    if gun[-1] > bugun or (bugun - gun[-1]).days > EN_ESKI_GUN:
        sorun.append(f"son hafta {tarihler[-1]} (bugün {bugun})")
    for a, b in zip(gun, gun[1:]):
        if (b - a).days > 10:
            sorun.append(f"{a} ile {b} arasında boşluk")
    for t, g in zip(tarihler, gun):
        if g.weekday() != 4:
            sorun.append(f"{t} Cuma değil")
        k = ham[t]
        bos = [kod for kod in [TOPLAM] + [s for s, _ in KESIM.values()] + list(EK.values()) if k.get(kod) is None]
        if bos:
            sorun.append(f"{t}: boş seri {', '.join(x.replace(ON, '') for x in bos[:4])}")
            continue
        top = sum(k[s] for s, _ in KESIM.values())
        if not k[TOPLAM] > 0 or abs(top / k[TOPLAM] - 1) > TOPLAM_TOL:
            sorun.append(f"{t}: kesimlerin toplamı {top:,.0f} ≠ toplam {k[TOPLAM]:,.0f}")
        if k[EK["yurtdisi_sube"]] > k[KESIM["yurtdisi"][0]] + 0.5 or min(k[s] for s, _ in KESIM.values()) < -0.5:
            sorun.append(f"{t}: alt kırılım üst kalemi aşıyor ya da eksi değer")
    if onceki and onceki.get("tarih"):
        if tarihler[-1] < onceki["tarih"][-1]:
            sorun.append(f"GERİYE GİDEN veri: son hafta {tarihler[-1]}, kayıtta {onceki['tarih'][-1]}")
        if len(tarihler) < len(onceki["tarih"]):
            sorun.append(f"hafta sayısı azaldı: {len(onceki['tarih'])} → {len(tarihler)}")
    if sorun:
        raise ValueError("; ".join(sorun[:6]) + (f" … (+{len(sorun) - 6})" if len(sorun) > 6 else ""))
    mr = lambda v: round(v / 1000, 3)
    return {"tarih": tarihler, "toplam": [mr(ham[t][TOPLAM]) for t in tarihler],
            "kesim": {kid: [mr(ham[t][s]) for t in tarihler] for kid, (s, _) in KESIM.items()},
            "ek": {kid: [mr(ham[t][s]) for t in tarihler] for kid, s in EK.items()},
            "ad": {kid: ad for kid, (_, ad) in KESIM.items()}}


def main():
    anahtar = os.environ.get("EVDS_API_KEY") or os.environ.get("TCMB_API_KEY")
    if not anahtar:
        print("HATA: DİBS sahipliği YAZILMADI — EVDS_API_KEY tanımlı değil")
        return 1
    bugun = dt.date.today()
    try:
        onceki = json.loads(CIKTI.read_text(encoding="utf-8")) if CIKTI.exists() else None
        paket = denetle(cek(bugun, anahtar), bugun, onceki)
    except Exception as e:
        print(f"HATA: DİBS sahipliği YAZILMADI — {type(e).__name__}: {e}")
        return 1
    if onceki and all(onceki.get(k) == paket[k] for k in ("tarih", "toplam", "kesim", "ek")):
        print(f"DİBS sahipliği: değişiklik yok (son hafta {paket['tarih'][-1]})")
        return 0
    paket["guncelleme"] = dt.datetime.now().strftime("%d.%m.%Y %H:%M")
    gecici = CIKTI.with_suffix(".tmp")
    gecici.write_text(json.dumps(paket, ensure_ascii=False), encoding="utf-8")
    gecici.replace(CIKTI)
    i = -1
    print(f"DİBS sahipliği: {len(paket['tarih'])} hafta (son {paket['tarih'][i]}) · toplam {paket['toplam'][i]:,.1f} milyar TL · "
          f"yurt dışı %{100 * paket['kesim']['yurtdisi'][i] / paket['toplam'][i]:.2f} · hanehalkı %{100 * paket['kesim']['hanehalki'][i] / paket['toplam'][i]:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
