#!/usr/bin/env python3
"""ozkaynak_cek.py sınaması (SH birikmiş değerleme farkı — özkaynak değişim tablosu). PDF ve veritabanı kullanılmaz: satır
çözücü (coz) elle kurulmuş satırlarla sınanır; sonda depodaki sh_deger.json ile yayımlanan paket karşılaştırılır."""
import importlib.util, json, sys
from _ortak import KOK      # noqa: E402

spec = importlib.util.spec_from_file_location("ozkaynak_cek", KOK / "banka kar" / "ozkaynak_cek.py")
oz = importlib.util.module_from_spec(spec)
spec.loader.exec_module(oz)
sonuc = []


def sina(kosul, ad, ek=""):
    sonuc.append(bool(kosul))
    print(f"   {'✔' if kosul else '✘'} {ad}" + (f"  → {ek}" if ek and not kosul else ""))


# Akbank 30.09.2026 (milyon TL basılmış): dönem sonu bakiyesi satırı
AK = [5200, 3506, 0, 1895, 29726, -3223, 68, 55382, -20789, -33073, 245588, 0, 45978, 330258]
H = {"ozk": 330258000.0, "k3": 26571000.0, "k4": 1520000.0}
sina(oz.coz(AK, H) == -20789000.0, "milyon TL basılmış satır: SH sütunu bin TL'ye çevrilerek okunur", str(oz.coz(AK, H)))
sina(oz.coz([v * 1000 for v in AK], H) == -20789000.0, "bin TL basılmış satır")
sina(oz.coz(AK + [9], H) == -20789000.0, "satır sonunda dipnot numarası kalsa da okunur")
sina(oz.coz(AK, dict(H, ozk=330258000.0 + 50000)) is None, "toplam özkaynak bilançoyu tutmuyorsa okunmaz")
sina(oz.coz(AK, dict(H, k4=1520000.0 + 90000)) is None, "üç sütunun toplamı 16.4'ü tutmuyorsa okunmaz")
sina(oz.coz(AK, dict(H, k3=1.0)) is None, "önceki üç sütun 16.3'ü tutmuyorsa okunmaz")
kayik = AK[:7] + [AK[8], AK[7]] + AK[9:]      # çevrim farkı ile SH yer değiştirmiş: toplamlar tutar, sıra denetlenemez
sina(oz.coz(kayik, H) == 55382000.0, "sütun sırası kaynaktan olduğu gibi alınır (BDDK düzeni: çevrim farkı, SH, diğer)")
bozuk = list(AK); bozuk[10] += 500
sina(oz.coz(bozuk, H) is None, "sütunlar toplamı toplam özkaynağı vermiyorsa okunmaz (eksik/fazla sütun)")
sina(oz.coz(AK[:13], H) is None and oz.coz([], H) is None and oz.coz(AK, {}) is None, "toplam sütunu olmayan satır, boş satır, denetimsiz banka okunmaz")
# sermaye sütunu üç olan düzen (İş Bankası 30.09.2026, milyon TL)
IS = [25000, 593, 3492, 47918, -4210, 57644, 26341, -29203, 25894, 261161, 2070, 40434, 457134]
HI = {"ozk": 457134000.0, "k3": 101352000.0, "k4": 23032000.0}
sina(oz.coz(IS, HI) == -29203000.0, "üç sermaye sütunlu düzen (16.3 ve 16.4 ikisi de denetlenebiliyorsa)")
sina(oz.coz(IS, {"ozk": 457134000.0, "k4": 23032000.0}) is None, "üç sermaye sütunlu düzen tek denetimle kabul edilmez")
# azınlık sütunlu düzen (toplamdan önce iki sütun daha)
AZ = AK[:13] + [330258, 0, 330258]
sina(oz.coz(AZ, H) == -20789000.0, "azınlık payı sütunlu düzen")
# 16.3 / 16.4 etiketi veritabanında okunamayan banka: yalnız toplam ve sütunlar toplamı denetlenir, standart 14 sütun
sina(oz.coz(AK, {"ozk": 330258000.0}) == -20789000.0, "16.3/16.4 bilinmiyorsa standart düzen + sütunlar toplamı ile okunur")
sina(oz.sayi("(20.789)") == -20789 and oz.sayi("1,234,567") == 1234567 and oz.sayi("-") == 0 and oz.sayi("30.09.2026") is None and oz.sayi("(III+IV)") is None,
     "sayı okuma: parantez eksi, nokta/virgül binlik, tire sıfır; tarih ve formül sayı değildir")
sina(oz.onceki_yil("2026Q3") == "2025Q3", "önceki yıl dönemi")

# depodaki kayıt ↔ yayımlanan paket
K = json.loads((KOK / "banka kar" / "sh_deger.json").read_text(encoding="utf-8"))["deger"]
P = json.loads((KOK / "site" / "data" / "banka_kar.json").read_text(encoding="utf-8"))
sina(sum(len(v) for v in K.values()) >= 460 and len(K) >= 28, "kayıtta en az 28 banka, 460 banka-dönem", f"{len(K)} banka, {sum(len(v) for v in K.values())}")
sina(K["Akbank"]["2026Q3"] == -20789000.0, "Akbank 2026 Ç3: −20.789 milyon TL (özkaynak değişim tablosundaki rakam)")
# Yayımlanan paket dondurulmuş veridir: oran eklenmeden önceki bir sürüme dondurulmuşsa (rasyo tanımı yok) paket denetimleri
# yapılamaz — o durumda kaydın kendi iç tutarlılığına bakılır. Yeniden dondurulunca paket denetimleri kendiliğinden devreye girer.
if any(r["key"] == "sh_deger_oran" for r in P["ratios"]):
    son = P["son_tam"]; dolu = [b for b, r in P["ytd"][son].items() if r.get("sh_deger_oran") is not None]
    sina(len(dolu) >= 25, "son tam dönemde en az 25 bankanın oranı var", str(len(dolu)))
    uyusmayan = [(b, p) for b, d in K.items() for p, v in d.items() if p in P["ytd"] and b in P["ytd"][p] and abs((P["ytd"][p][b].get("sh_deger") or 0) - v / 1000) > 0.06]
    sina(not uyusmayan, "paketteki tutarlar kayıtla aynı (milyon TL)", str(uyusmayan[:5]))
    sina(all(abs(r["sh_deger_oran"]) < 1 for p in P["ytd"].values() for r in p.values() if r.get("sh_deger_oran") is not None), "oranlar ±%100 içinde")
    sina(any(r["key"] == "sh_deger_oran" and r["good"] == "high" and r["fmt"] == "pct" for r in P["ratios"]), "rasyo tanımı pakette (yüksek = iyi, yüzde)")
else:
    son = P["son_tam"]
    sina(sum(1 for d in K.values() if son in d) >= 25, "kayıtta son tam dönem için en az 25 banka var (paket eski sürüme dondurulmuş)")
    sina(all(isinstance(v, (int, float)) and abs(v) < 5e8 for d in K.values() for v in d.values()), "kayıttaki tutarlar sayı ve akla yatkın büyüklükte (bin TL)")
    sina(all(p[:4].isdigit() and p[4] == "Q" and p[5] in "1234" for d in K.values() for p in d), "kayıttaki dönem adları YYYYQn")
    X = importlib.util.spec_from_file_location("bke", KOK / "banka kar" / "banka_kar_export.py").loader.get_data(str(KOK / "banka kar" / "banka_kar_export.py")).decode("utf-8")
    sina('("sh_deger_oran", ' in X and '"pct", "high")' in X.split('("sh_deger_oran", ')[1][:160], "rasyo tanımı dışa aktarım kodunda (yüksek = iyi, yüzde)")
sina('"sh_deger_oran"' in (KOK / "site" / "banka-kar.html").read_text(encoding="utf-8"), "Rasyolar tablosunda sütun olarak yer alıyor")

print("\nSONUÇ:", "hepsi geçti" if all(sonuc) else f"{sonuc.count(False)} DENETİM KALDI", f"({len(sonuc)} denetim)")
sys.exit(0 if all(sonuc) else 1)
