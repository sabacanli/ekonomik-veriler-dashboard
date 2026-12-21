#!/usr/bin/env python3
"""Yıllık takvim paketi → site/assets/yillik-takvim.json (site/yillik-takvim.html okur; sayfa yazdırılıp asılır).

Neden var (21.12.2026): kullanıcı iş yerine astığı 2026 takvimlerinin (Türkiye olay listesi + merkez bankası toplantı
çizelgesi) 2027'sini istedi; aynısı sitede de dursun dedi.

Kaynaklar
  takvim/sabit_takvim.json  TCMB (PPK, Enflasyon Raporu, Finansal İstikrar Raporu), Fed, ECB, ABD verileri — TEK KAYNAK;
                            bültenin takvimi de oradan beslenir. Orada tarih değişirse bu paket yeniden üretilir.
  takvim/yillik_ek.json     derecelendirme günleri, vergi son günleri, bayramlar, BoJ ve BoE (kaynakları dosyada).

Paket site/data altında DEĞİL, assets'tedir: veri koşularıyla değil kodla birlikte değişir (sınama takımı veri klasörünü
dondurur). Güncel mi diye kontrol/sinama/yillik_takvim_sinama.py bakar.

Kullanım:
  python3 takvim/yillik.py            # üret
  python3 takvim/yillik.py --denetle  # üretme; dosya güncel değilse 1 ile çık
"""
import datetime as dt
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
KOK = HERE.parent
HEDEF = KOK / "site" / "assets" / "yillik-takvim.json"
YIL = 2027

AYLAR = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]
SIRA = {"Para Politikası": 0, "Rapor": 1, "Kredi Derecelendirme": 2, "Vergi": 3, "Tatil": 4}


def uret(yil=YIL):
    sabit = json.loads((HERE / "sabit_takvim.json").read_text(encoding="utf-8"))["olaylar"]
    ek = json.loads((HERE / "yillik_ek.json").read_text(encoding="utf-8"))[str(yil)]
    y = [o for o in sabit if o["tarih"].startswith(str(yil))]

    # ── 1) Türkiye olay listesi ──
    olaylar = []
    for o in y:
        if o["kurum"] != "TCMB":
            continue
        if o["baslik"] == "PPK faiz kararı":
            olaylar.append({"tarih": o["tarih"], "baslik": "TCMB faiz kararı", "kategori": "Para Politikası"})
        elif o["baslik"].startswith("Enflasyon Raporu"):
            olaylar.append({"tarih": o["tarih"], "baslik": "Enflasyon Raporu " + o["baslik"].split("-")[-1], "kategori": "Rapor"})
        elif o["baslik"] == "Finansal İstikrar Raporu":
            olaylar.append({"tarih": o["tarih"], "baslik": "Finansal İstikrar Raporu", "kategori": "Rapor"})
    olaylar += [{k: v for k, v in o.items()} for o in ek["olaylar"]]
    olaylar.sort(key=lambda o: (o["tarih"], SIRA.get(o["kategori"], 9), o["baslik"]))

    # ── 2) Merkez bankası toplantı çizelgesi: kurum → 12 ay → [gün, işaret] ──
    def satir(gunler):
        s = [None] * 12
        for t, isaret in gunler:
            ay = int(t[5:7]) - 1
            if s[ay] is not None:
                raise ValueError(f"aynı ayda iki toplantı: {t}")
            s[ay] = [int(t[8:10]), isaret]
        return s

    tcmb = [(o["tarih"], "") for o in y if o["kurum"] == "TCMB" and o["baslik"] == "PPK faiz kararı"]
    fed = [(o["tarih"], "*" if "projeksiyon" in o["baslik"] else ("s" if "strateji" in o["baslik"] else ""))
           for o in y if o["kurum"] == "Fed"]
    ecb = [(o["tarih"], "*" if "projeksiyon" in o["baslik"] else "") for o in y if o["kurum"] == "ECB"]
    merkez = [["TCMB", satir(tcmb)], ["FED", satir(fed)], ["ECB", satir(ecb)],
              ["BOJ", satir([tuple(x) for x in ek["merkez"]["BOJ"]])], ["BOE", satir([tuple(x) for x in ek["merkez"]["BOE"]])]]

    # ── 3) ABD veri günleri: gösterge → 12 ay → gün (yayım ayına göre) ──
    def abd(desen):
        s = [None] * 12
        for o in y:
            if o["kurum"] == "ABD" and re.search(desen, o["baslik"]):
                ay = int(o["tarih"][5:7]) - 1
                if s[ay] is not None:
                    raise ValueError(f"aynı ayda iki yayın: {o['baslik']}")
                s[ay] = int(o["tarih"][8:10])
        return s

    veri = [["Tarım dışı istihdam", abd(r"tarım dışı istihdam")], ["ABD TÜFE", abd(r"^ABD TÜFE")], ["PCE / GSYH", abd(r"PCE")]]

    return json.dumps({"yil": yil, "aylar": AYLAR, "olaylar": olaylar, "bekleyen": ek.get("bekleyen", []),
                       "merkez": merkez, "veri": veri}, ensure_ascii=False, separators=(",", ":")) + "\n"


if __name__ == "__main__":
    yeni = uret()
    if "--denetle" in sys.argv:
        eski = HEDEF.read_text(encoding="utf-8") if HEDEF.exists() else ""
        if eski != yeni:
            print("yıllık takvim paketi güncel değil: python3 takvim/yillik.py")
            sys.exit(1)
        print("yıllık takvim paketi güncel")
    else:
        HEDEF.write_text(yeni, encoding="utf-8")
        d = json.loads(yeni)
        print(f"✓ {HEDEF.relative_to(KOK)} · {len(d['olaylar'])} olay")
        for ad, s in d["merkez"]:
            print(f"  {ad:5}", " ".join(f"{(str(x[0]) + x[1]) if x else '·':>4}" for x in s))
        for ad, s in d["veri"]:
            print(f"  {ad[:5]:5}", " ".join(f"{x if x else '·':>4}" for x in s))
