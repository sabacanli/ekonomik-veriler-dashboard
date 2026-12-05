"""Haftanın Veri Özeti (site/haftalik.html; ilk adı "Haftalık Veriler") — site/data/haftalik.json'un mantığı (çağıran: site_export.build_haftalik).

Sayfa (site/haftalik.html) bir haftanın veri özetidir:

  1. AÇIKLANAN VERİLER — dönemlik serilerde (haftalık / aylık / çeyreklik) yeni dönem siteye ilk girdiği gün bir kayıt
     düşülür: açıklanan değer, önceki dönem, değişim. Kayıt defteri dosyanın kendisindedir ("aciklanan" + "durum"); her
     koşu öncekinin üstüne ekler, eski kaydı silmez. Defter kaybolursa haftalik/gecmis_kur.py onu depo geçmişinden kurar.
  2. GÜNLÜK GÖSTERGELER — günlük serilerin her haftadaki son değeri ve bir önceki haftaya göre değişimi. Kayıt
     tutulmaz; her koşuda serinin o günkü hâlinden yeniden hesaplanır.

  Takvim bölümü burada değildir; sayfa onu site/data/takvim.json'dan okur.

Kurallar (05.12.2026 — sessiz eksik veri taramasından sonra yazıldı):
  - Yalnız sitede zaten yayımlanan seriler kullanılır: Grafik Atölyesi kataloğu (site_export._at_katalog) + BDDK haftalık
    tablosundan birkaç satır (EK_BDDK). Buraya yeni kaynak ya da başka sayfada doğrulanmamış rakam eklenmez.
  - Son dönemi ay içinde biriken ya da eksik gelebilen seriler alınmaz (DISARIDA): özet tablosunda "açıklanan veri" gibi
    görünürlerdi.
  - Geriye gitmez: bir serinin son dönemi defterdekinden eskiyse o seri için hiçbir şey değişmez (uyarı satırı yazılır).
  - Denetimden geçmeyen çıktı yazılmaz (ValueError) → site_export önceki dosyayı bırakır ve kosu.json'a işler.
  - Sayılar burada yuvarlanır ve değişimler burada hesaplanır; sayfa yalnız biçimlendirir. Değişim, sitedeki öbür
    sayfalarda olduğu gibi YUVARLANMAMIŞ iki değerden hesaplanıp sonra yuvarlanır (rezerv kartı "haftalık +4,0" derken
    burada 143,1 − 139,2 = "+3,9" çıkmasın). Bu yüzden görünen iki rakamın farkından son hanede ayrışabilir; sayfa dipnotu söyler.

Yalnız standart kitaplık kullanır (pandas / numpy yok): bulutta ve yerelde aynı sonucu verir.
"""
import datetime as dt
import html
import math
import re
from decimal import ROUND_HALF_UP, Decimal

AY = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
FREKANS = ("günlük", "haftalık", "aylık", "çeyreklik")
SAKLANAN_HAFTA = 52          # defterde ve sayfada tutulan geçmiş (hafta); daha eskisi düşer

# Sayfadaki grup sırası: önce makro açıklamalar, sonra dış denge ve bankacılık; günlük tabloda da aynı sıra.
# Grup ADLARI Grafik Atölyesi'yle aynıdır (site_export._AT_GRUP'tan gelir); burada yalnız sıra tutulur.
GRUP_SIRA = ["enflasyon", "buyume", "kamu", "rezerv", "yabanci", "kredi", "mevduat", "banka", "faiz", "piyasa"]

# Katalogda olup bu sayfaya ALINMAYAN seriler ve nedeni.
DISARIDA = {
    "tcmb_dibs_alim": "ay içinde ihale geldikçe büyür; son ay hep yarımdır",
    "hazine_satis": "HMB ihale dosyasını ayda bir yeniler; son ay eksik olabilir",
    "hazine_faiz": "HMB ihale dosyasını ayda bir yeniler; son ay eksik olabilir",
    "hazine_talep": "HMB ihale dosyasını ayda bir yeniler; son ay eksik olabilir",
    "api_portfoy": "ihale verisinden kurulan tahmindir (TCMB rakamından ~%1 düşük); özet tablosunda dipnotsuz durmaz",
}

# Katalogda olmayan ek satırlar: BDDK haftalık bülten tablosu (site/data/bddk.json). Bu dosyada zaman serisi yoktur,
# yalnız son hafta vardır; "önceki" değer bu sayfanın kendi defterinden (durum) gelir.
#   (kimlik, tablo, bddk.json'daki satır adı, ad, uzun ad, grup)
EK_BDDK = [
    ("bddk_kredi_toplam", "tablo1", "Toplam Krediler (TL)", "Toplam krediler — haftalık değişim (BDDK)",
     "Bankacılık sektörü toplam kredileri (TL karşılığı), haftalık yüzde değişim — BDDK haftalık bülten", "kredi"),
    ("bddk_kredi_tl", "tablo1", "TL Krediler", "TL krediler — haftalık değişim (BDDK)",
     "TL krediler, haftalık yüzde değişim — BDDK haftalık bülten", "kredi"),
    ("bddk_kredi_tuketici", "tablo1", "Tüketici Kredileri ve B.K.K. (TL)", "Tüketici kredisi ve kartlar — haftalık değişim (BDDK)",
     "Tüketici kredileri ve bireysel kredi kartları (TL), haftalık yüzde değişim — BDDK haftalık bülten", "kredi"),
    ("bddk_kredi_ticari", "tablo1", "Ticari ve Diğer Krediler (TL)", "Ticari krediler — haftalık değişim (BDDK)",
     "Ticari ve diğer krediler (TL), haftalık yüzde değişim — BDDK haftalık bülten", "kredi"),
    ("bddk_kredi_yp", "tablo1", "YP Krediler (USD)", "YP krediler — haftalık değişim (BDDK)",
     "Yabancı para krediler (USD karşılığı), haftalık yüzde değişim — BDDK haftalık bülten", "kredi"),
    ("bddk_mevduat_toplam", "tablo2", "Toplam Mevduat (TL Cinsi)", "Toplam mevduat — haftalık değişim (BDDK)",
     "Bankacılık sektörü toplam mevduatı (TL karşılığı), haftalık yüzde değişim — BDDK haftalık bülten", "mevduat"),
    ("bddk_mevduat_tl", "tablo2", "TL Mevduat", "TL mevduat — haftalık değişim (BDDK)",
     "TL mevduat, haftalık yüzde değişim — BDDK haftalık bülten", "mevduat"),
    ("bddk_mevduat_yp", "tablo2", "YP Mevduat (USD)", "YP mevduat — haftalık değişim (BDDK)",
     "Yabancı para mevduat (USD karşılığı), haftalık yüzde değişim — BDDK haftalık bülten", "mevduat"),
]

# "Öne çıkanlar" görünümündeki seriler. Sıra aynı zamanda özet cümlesindeki önceliktir (ilk sıradakiler cümleye girer).
MANSET = [
    # dönemlik (açıklanan veriler)
    "tufe_yillik", "tufe_aylik", "gsyh_buyume", "butce_dengesi", "nakit_dengesi", "cari_12ay", "cari_gsyh",
    "rezerv_altin", "rezerv_doviz", "yabanci_toplam", "yabanci_hisse", "yabanci_dibs", "carry_gosterge", "carry_tcmb_haric",
    "dth_degisim", "tl_mevduat_payi", "kredi_buyume", "bddk_kredi_toplam", "kredi_faizi_ticari", "kredi_faizi_ihtiyac",
    "kredi_faizi_konut", "mevduat_faizi", "bddk_mevduat_toplam", "bek_piyasa", "redk",
    "banka_npl", "banka_syr", "banka_roe", "banka_nim", "banka_netKar_m",
    # günlük (haftalık değişim tablosu)
    "politika", "aofm", "tlref", "net_fonlama", "rezerv_brut", "rezerv_net", "rezerv_swap_haric",
    "usdtry", "eurtry", "bist100", "tr2y", "tr10y", "us10y", "brent", "altin",
]

# Türü "duzey" olduğu hâlde değişimi yüzde yerine KENDİ BİRİMİNDE gösterilen seriler: stok büyüklükleri
# ("rezerv 1,8 milyar USD arttı" denir, "%1,3 arttı" denmez). Öbür düzey serileri (kur, endeks, fiyat) yüzdeyle gösterilir.
STOK = {"rezerv_brut", "rezerv_altin", "rezerv_doviz", "yabanci_dibs_stok", "tcmb_swap_alim", "tcmb_swap_satim", "tcmb_vadeli_satim"}

_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ───────────────────────── sayı ve tarih yardımcıları ─────────────────────────

def yuvarla(x, d):
    """Ondalık gösterim üzerinde yarım yukarı — site_export.ht ve sayfadaki trNum ile aynı kural (39,15 → 39,2)."""
    x = float(x)
    if not math.isfinite(x):
        raise ValueError(f"sonlu olmayan sayı: {x!r}")
    y = float(Decimal(repr(x)).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP))
    return y + 0.0          # -0.0 → 0.0


def tr_sayi(v, d, isaret=False):
    """Türkçe sayı biçimi: 1.234,5 (site_export.ht ile aynı)."""
    y = yuvarla(v, d)
    s = f"{abs(y):,.{d}f}".replace(",", "\x00").replace(".", ",").replace("\x00", ".")
    return ("-" if y < 0 else ("+" if isaret else "")) + s


def deger_parca(v, birim, d):
    """Değerin (sayı, birim) parçaları: ('%30,08', '') · ('-%1,6', '') · ('136,7', 'milyar USD'). Yüzde işareti sayının parçasıdır."""
    if birim == "%":
        y = yuvarla(v, d)
        return ("-" if y < 0 else "") + "%" + tr_sayi(abs(y), d), ""
    return tr_sayi(v, d), birim


def deger_metni(v, birim, d):
    """Sayfadaki gösterimle aynı: yüzde başta (%30,08; eksi işareti yüzdenin önünde: -%1,6), öbür birimler sonda (136,7 milyar USD)."""
    sayi, b = deger_parca(v, birim, d)
    return sayi + (" " + b if birim != "%" else "")


def hafta_basi(gun):
    return gun - dt.timedelta(days=gun.weekday())


def hafta_kimlik(gun):
    """ISO haftası (Pazartesi–Pazar): 2026-W49 — haber/hafta-*.json dosyalarındaki kimlikle aynı biçim."""
    yil, hafta, _ = gun.isocalendar()
    return f"{yil}-W{hafta:02d}"


def hafta_aralik(bas):
    """'23–29 Kasım 2026' · '30 Kasım – 6 Aralık 2026' · '28 Aralık 2026 – 3 Ocak 2027' (Haftaya Bakış'taki biçim)."""
    bit = bas + dt.timedelta(days=6)
    if bas.year != bit.year:
        return f"{bas.day} {AY[bas.month - 1]} {bas.year} – {bit.day} {AY[bit.month - 1]} {bit.year}"
    if bas.month != bit.month:
        return f"{bas.day} {AY[bas.month - 1]} – {bit.day} {AY[bit.month - 1]} {bit.year}"
    return f"{bas.day}–{bit.day} {AY[bit.month - 1]} {bit.year}"


def donem_etiket(iso, frekans):
    """Dönem adı: aylık → 'Kasım 2026' · çeyreklik → '2026 3. çeyrek' · haftalık/günlük → '27.11.2026'.
    (Katalogdaki tarih kuralı: aylık veri ayın ilk günü, çeyreklik veri çeyreğin son ayının ilk günü.)"""
    yil, ay, gun = int(iso[:4]), int(iso[5:7]), int(iso[8:10])
    if frekans == "aylık":
        return f"{AY[ay - 1]} {yil}"
    if frekans == "çeyreklik":
        return f"{yil} {(ay - 1) // 3 + 1}. çeyrek"
    return f"{gun:02d}.{ay:02d}.{yil}"


def degisim_turu(m):
    """puan: oranlarda fark · birim: akım/denge ve stoklarda kendi biriminde fark · yuzde: fiyat/endeks düzeylerinde."""
    if m["tur"] == "oran":
        return "puan"
    if m["tur"] == "akim" or m["id"] in STOK:
        return "birim"
    return "yuzde"


def degisim(m, v, o):
    """Yuvarlanmamış iki değerden değişim (sonuç yuvarlanır); hesaplanamıyorsa None. Fark ondalık gösterim üzerinde alınır:
    ikili kayan nokta 1,115 − 1,0'ı 0,11499… yapıp bir alt basamağa yuvarlatmasın."""
    if v is None or o is None:
        return None
    v, o = float(v), float(o)
    if degisim_turu(m) == "yuzde":
        return yuvarla((v / o - 1) * 100, 1) if o > 0 else None
    fark = Decimal(repr(v)) - Decimal(repr(o))
    return float(fark.quantize(Decimal(1).scaleb(-m["ondalik"]), rounding=ROUND_HALF_UP)) + 0.0


# ───────────────────────── meta ─────────────────────────

def ek_meta():
    """BDDK ek satırlarının katalog biçimindeki tanımı (değerler haftalık yüzde değişimdir)."""
    return [{"id": kid, "ad": ad, "uzun": uzun, "grup": grup, "birim": "%", "ondalik": 1, "tur": "oran", "frekans": "haftalık",
             "kaynak": "BDDK", "sayfa": "bddk.html", "ek": 1} for kid, _, _, ad, uzun, grup in EK_BDDK]


def ek_oku(bddk):
    """site/data/bddk.json içeriğinden ek satırların son değeri → {kimlik: (ISO tarih, değer)}. Bulunamayan satır atlanır."""
    son = str(bddk.get("son", ""))
    m = re.match(r"^(\d{2})\.(\d{2})\.(\d{4})$", son)
    if not m:
        raise ValueError(f"bddk.json 'son' tarihi tanınmadı: {son!r}")
    iso = f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    dt.date.fromisoformat(iso)
    out = {}
    for kid, tablo, etiket, _, _, _ in EK_BDDK:
        satir = next((r for r in bddk.get(tablo, []) if r.get("label") == etiket), None)
        v = None if satir is None else satir.get("hafta")
        if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
            out[kid] = (iso, float(v))
    return out


def meta_kur(katalog, sayfa_ad):
    """Sayfada gösterilecek serilerin sıralı listesi: katalog (DISARIDA hariç) + BDDK ek satırları; grup sırası GRUP_SIRA."""
    hepsi = [dict(s) for s in katalog if s["id"] not in DISARIDA] + ek_meta()
    gorulen = set()
    for m in hepsi:
        for a in ("id", "ad", "uzun", "grup", "birim", "ondalik", "tur", "frekans", "kaynak", "sayfa"):
            if a not in m:
                raise ValueError(f"seri tanımında '{a}' yok: {m.get('id')}")
        if m["id"] in gorulen:
            raise ValueError(f"seri kimliği yineleniyor: {m['id']}")
        gorulen.add(m["id"])
        if m["frekans"] not in FREKANS:
            raise ValueError(f"{m['id']}: tanınmayan sıklık {m['frekans']!r}")
        if m["tur"] not in ("oran", "duzey", "akim"):
            raise ValueError(f"{m['id']}: tanınmayan tür {m['tur']!r}")
        if m["grup"] not in GRUP_SIRA:
            raise ValueError(f"{m['id']}: sayfada yeri olmayan grup {m['grup']!r} (GRUP_SIRA'ya eklenmeli)")
        m["sayfa_ad"] = sayfa_ad.get(m["sayfa"], m["sayfa"])
    hepsi.sort(key=lambda m: GRUP_SIRA.index(m["grup"]))      # kararlı sıralama: grup içinde katalog sırası korunur
    return hepsi


# ───────────────────────── asıl hesap ─────────────────────────

def _bos_durum():
    return {"durum": {}, "aciklanan": [], "ilk_hafta": None}


def _sayi_mi(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _kayit_sina(e, on=""):
    """Tek bir açıklama kaydının biçimi: alanlar tam, tarihler ISO, sayılar sonlu sayı. Tutmuyorsa ValueError."""
    if not isinstance(e, dict):
        raise ValueError(f"{on}açıklama kaydı sözlük değil: {e!r}")
    for a in ("s", "g", "t", "d", "v"):
        if a not in e:
            raise ValueError(f"{on}açıklama kaydında '{a}' yok: {e}")
    if not (isinstance(e["s"], str) and isinstance(e["g"], str) and isinstance(e["t"], str) and _ISO.match(e["g"]) and _ISO.match(e["t"])):
        raise ValueError(f"{on}açıklama kaydında tarih bozuk: {e}")
    if not _sayi_mi(e["v"]):
        raise ValueError(f"{on}açıklama kaydında sayı bozuk (v): {e}")
    for a in ("o", "dg", "oh"):
        if e.get(a) is not None and not _sayi_mi(e[a]):
            raise ValueError(f"{on}açıklama kaydında sayı bozuk ({a}): {e}")


def kur(meta, seriler, ek, onceki, bugun, grup_ad, damga):
    """Yeni haftalik.json içeriğini kurar.

    meta     meta_kur() çıktısı
    seriler  {kimlik: [(ISO tarih, değer), …]}  eskiden yeniye, sınanmış (site_export._at_seri) — katalog serileri
    ek       {kimlik: (ISO tarih, değer)}       ek_oku() çıktısı
    onceki   bir önceki haftalik.json (dict) ya da None (ilk kuruluş: bütün seriler sessizce taban alınır)
    bugun    datetime.date (Türkiye saatiyle bugün) — yeni dönemler bu günle kaydedilir
    grup_ad  {grup kodu: ad}
    damga    "05.12.2026 15:02"

    Döner: (paket, rapor). Denetimden geçmezse ValueError (çağıran dosyayı YAZMAZ)."""
    onceki = onceki or _bos_durum()
    for a in ("durum", "aciklanan"):
        if a not in onceki:
            raise ValueError(f"önceki haftalik.json'da '{a}' yok — dosya bozuk; haftalik/gecmis_kur.py ile yeniden kurulmalı")
    for e in onceki["aciklanan"]:           # bozuk defterle hesaba girilmez (ileride anlaşılmaz bir hatayla düşmek yerine burada durur)
        _kayit_sina(e, "önceki haftalik.json bozuk (haftalik/gecmis_kur.py ile yeniden kurulmalı) — ")
    for k, d in onceki["durum"].items():
        if not (isinstance(d, dict) and isinstance(d.get("t"), str) and _ISO.match(d["t"]) and _sayi_mi(d.get("v")) and (d.get("h") is None or _sayi_mi(d["h"]))):
            raise ValueError(f"önceki haftalik.json bozuk (haftalik/gecmis_kur.py ile yeniden kurulmalı) — durum kaydı: {k} {d}")
    sira = {m["id"]: i for i, m in enumerate(meta)}
    tanim = {m["id"]: m for m in meta}
    durum = {k: dict(v) for k, v in onceki["durum"].items()}
    akis = [dict(e) for e in onceki["aciklanan"]]
    rapor = {"yeni": [], "revize": [], "geri": [], "okunamayan": [], "taban": []}

    # 1) Dönemlik seriler: yeni dönem → kayıt
    okunan = 0
    for m in meta:
        if m["frekans"] == "günlük":
            continue
        kid, ond = m["id"], m["ondalik"]
        if kid in seriler:
            c = seriler[kid]
            if len(c) < 2:
                rapor["okunamayan"].append(kid)
                continue
            (ot, oham), (t, ham) = c[-2], c[-1]
        elif kid in ek:
            (t, ham), ot, oham = ek[kid], None, None
        else:
            rapor["okunamayan"].append(kid)
            continue
        okunan += 1
        v, hm = yuvarla(ham, ond), round(float(ham), 6)      # v: görünen değer · h: yuvarlanmamış (değişim hesabı için)
        d = durum.get(kid)
        if d is None:                       # ilk kez görülen seri: taban alınır, "açıklandı" denmez
            durum[kid] = {"t": t, "v": v, "h": hm}
            rapor["taban"].append(kid)
        elif t > d["t"]:                    # yeni dönem
            if oham is None:                # ek satır: önceki değer defterden
                ot, oham = d["t"], d.get("h", d["v"])
            akis.append({"s": kid, "g": bugun.isoformat(), "t": t, "d": donem_etiket(t, m["frekans"]), "v": v,
                         "o": yuvarla(oham, ond), "od": donem_etiket(ot, m["frekans"]), "dg": degisim(m, ham, oham),
                         "oh": round(float(oham), 6)})
            durum[kid] = {"t": t, "v": v, "h": hm}
            rapor["yeni"].append(kid)
        elif t == d["t"]:                   # aynı dönem: değer düzeltilmişse kayıt da düzeltilir
            durum[kid] = {"t": t, "v": v, "h": hm}
            if v != d["v"]:
                for e in akis:
                    if e["s"] == kid and e["t"] == t:
                        e["v"], e["dg"], e["r"] = v, degisim(m, ham, e.get("oh", e.get("o"))), 1
                rapor["revize"].append(kid)
        else:                               # geriye gitmiş kaynak: defter değişmez
            rapor["geri"].append(f"{kid} ({t} < {d['t']})")

    # 2) Saklanan dönem
    bu_hafta = hafta_basi(bugun)
    ilk = onceki.get("ilk_hafta")
    ilk_bas = dt.date.fromisoformat(ilk) if ilk else bu_hafta
    ilk_bas = max(hafta_basi(ilk_bas), bu_hafta - dt.timedelta(weeks=SAKLANAN_HAFTA))
    dusen = [e for e in akis if e["g"] < ilk_bas.isoformat()]
    akis = [e for e in akis if e["g"] >= ilk_bas.isoformat()]
    akis.sort(key=lambda e: (-dt.date.fromisoformat(e["g"]).toordinal(), sira.get(e["s"], 10 ** 6), e["t"]))

    # 3) Günlük seriler: her haftanın son değeri
    gunluk = {}
    for m in meta:
        if m["frekans"] != "günlük" or m["id"] not in seriler:
            if m["frekans"] == "günlük":
                rapor["okunamayan"].append(m["id"])
            continue
        okunan += 1
        son, onceki_kap = {}, None
        for iso, ham in seriler[m["id"]]:
            g = dt.date.fromisoformat(iso)
            if g > bugun:
                continue
            hb = hafta_basi(g)
            if hb < ilk_bas:
                onceki_kap = (iso, ham)
            else:
                son[hb] = (iso, ham)
        satirlar = []
        for hb in sorted(son):
            iso, ham = son[hb]
            e = {"h": hafta_kimlik(hb), "t": iso, "v": yuvarla(ham, m["ondalik"])}
            if onceki_kap is not None:
                e.update({"o": yuvarla(onceki_kap[1], m["ondalik"]), "od": onceki_kap[0], "dg": degisim(m, ham, onceki_kap[1])})
            satirlar.append(e)
            onceki_kap = (iso, ham)
        gunluk[m["id"]] = satirlar[::-1]          # en yeni hafta başta

    # 4) Haftalar (en yeni başta)
    haftalar, hb = [], bu_hafta
    while hb >= ilk_bas:
        bit = hb + dt.timedelta(days=6)
        haftalar.append({"id": hafta_kimlik(hb), "bas": hb.isoformat(), "bit": bit.isoformat(), "aralik": hafta_aralik(hb),
                         "n": sum(1 for e in akis if hb.isoformat() <= e["g"] <= bit.isoformat() and e["s"] in tanim)})
        hb -= dt.timedelta(weeks=1)

    kullanilan = [g for g in GRUP_SIRA if any(m["grup"] == g for m in meta)]
    paket = {
        "updated": damga,
        "bugun": bugun.isoformat(),
        "ozet_html": "",
        "ilk_hafta": ilk_bas.isoformat(),
        "haftalar": haftalar,
        "gruplar": [{"kod": g, "ad": grup_ad.get(g, g)} for g in kullanilan],
        "seriler": {m["id"]: {k: v for k, v in (
            ("ad", m["ad"]), ("uzun", m["uzun"]), ("grup", m["grup"]), ("birim", m["birim"]), ("ondalik", m["ondalik"]),
            ("frekans", m["frekans"]), ("kaynak", m["kaynak"]), ("sayfa", m["sayfa"]), ("sayfa_ad", m["sayfa_ad"]),
            ("dt", degisim_turu(m)), ("m", 1 if m["id"] in MANSET else 0), ("ek", 1 if m.get("ek") else 0),
            ("not", m.get("not", ""))) if v != ""} for m in meta},
        "aciklanan": akis,
        "gunluk": gunluk,
        "durum": durum,
    }
    paket["ozet_html"] = ozet_html(paket)
    rapor["dusen"] = len(dusen)
    rapor["okunan"] = okunan
    denetle(paket, onceki, bugun, okunan, len(dusen), tanim)
    return paket, rapor


def ozet_html(paket):
    """Sayfanın ve ana sayfa kartının özet cümlesi: en son verisi olan hafta + öne çıkan birkaç rakam. Yalnız <b> içerir."""
    akis = paket["aciklanan"]
    if not akis:
        return ("Her hafta açıklanan veriler tek tabloda: açıklanan değer, önceki dönem ve değişim yan yana. "
                "Kur, faiz ve rezervlerin haftalık değişimi ile haftanın takvimi de bu sayfada.")
    hafta = next((h for h in paket["haftalar"] if h["n"]), None)
    if hafta is None:
        return "Her hafta açıklanan veriler tek tabloda: açıklanan değer, önceki dönem ve değişim yan yana."
    S = paket["seriler"]
    buhafta = [e for e in akis if hafta["bas"] <= e["g"] <= hafta["bit"] and e["s"] in S]
    oncelik = {k: i for i, k in enumerate(MANSET)}
    secilen, grup_sayisi, gorulen = [], {}, set()
    for e in sorted((e for e in buhafta if e["s"] in oncelik), key=lambda e: (oncelik[e["s"]], e["t"])):
        g = S[e["s"]]["grup"]
        if e["s"] in gorulen or grup_sayisi.get(g, 0) >= 2:      # aynı konudan en çok iki rakam: cümle tek konuya yığılmasın
            continue
        gorulen.add(e["s"])
        grup_sayisi[g] = grup_sayisi.get(g, 0) + 1
        secilen.append(max((x for x in buhafta if x["s"] == e["s"]), key=lambda x: x["t"]))   # seri iki dönem girdiyse en yenisi
        if len(secilen) == 5:
            break
    kac = html.escape
    parca = []
    for e in secilen:
        s = S[e["s"]]
        metin = f"{kac(s['ad'], quote=False)}, {kac(e['d'], quote=False)}: <b>{kac(deger_metni(e['v'], s['birim'], s['ondalik']), quote=False)}</b>"
        if e.get("o") is not None:
            metin += f" (önceki {kac(deger_metni(e['o'], s['birim'], s['ondalik']), quote=False)})"
        parca.append(metin)
    bas = f"<b>{kac(hafta['aralik'], quote=False)}</b> haftasında <b>{len({e['s'] for e in buhafta})} seride</b> yeni dönem verisi siteye girdi"
    return bas + (". Öne çıkanlar: " + "; ".join(parca) + "." if parca else ".")


def degisim_parca(s, dg):
    """'Değişim' hücresinin (sayı, birim) parçaları — sayfadaki gösterimle aynı: ('+0,31', 'puan') · ('-%0,3', '') ·
    ('-5,3', 'milyar USD') · değişim yoksa ('—', ''). s: paket["seriler"] girdisi (dt, birim, ondalik)."""
    if dg is None:
        return "—", ""
    if s["dt"] == "yuzde":
        return ("" if dg == 0 else "-" if dg < 0 else "+") + "%" + tr_sayi(abs(dg), 1), ""
    sayi = tr_sayi(0, s["ondalik"]) if dg == 0 else tr_sayi(dg, s["ondalik"], True)
    return sayi, ("puan" if s["dt"] == "puan" else s["birim"])


def degisim_metni(s, dg):
    """'Değişim' hücresinin tek parça metni: '+0,31 puan' · '-%0,3' · '-5,3 milyar USD' · '—'."""
    sayi, b = degisim_parca(s, dg)
    return sayi + (" " + b if b else "")


def hafta_tablosu(paket, hafta_id, tum=False, en_cok=40):
    """Bir haftanın 'Açıklanan Veriler' tablosu — sayfanın (site/haftalik.html) o haftadaki görünümüyle AYNI satırlar, aynı
    sıra, aynı metinler. tum=False: 'Öne çıkanlar' (sayfanın açılış görünümü) · tum=True: 'Tüm seriler'.

    Pazar 'Haftaya Bakış' e-postası bu tabloyu taşır (haberler/hafta_ozeti.py kaydeder, bulten_gonder.py çizer): e-postadaki
    rakam sayfadakiyle birebir aynı olsun diye metinler burada, sayfanın biçimiyle kurulur. Yalnız sözlük / liste / metin /
    sayı döner (JSON'a yazılır). Hafta pakette yoksa ya da gösterilecek kaydı yoksa None.
    en_cok: en çok satır (e-posta uzamasın; olağan haftada 15–25 satır çıkar) — aşan satır sayısı 'kirpilan'da."""
    h = next((x for x in paket.get("haftalar", []) if x.get("id") == hafta_id), None)
    if h is None:
        return None
    S = paket["seriler"]
    sira = {k: i for i, k in enumerate(S)}
    hafta = [e for e in paket["aciklanan"] if h["bas"] <= e["g"] <= h["bit"] and e["s"] in S]
    kayit = [e for e in hafta if tum or S[e["s"]].get("m")]
    if not kayit:
        return None
    kayit.sort(key=lambda e: e["t"], reverse=True)            # aynı serinin iki dönemi girdiyse yenisi üstte
    kayit.sort(key=lambda e: sira[e["s"]])                    # kararlı sıralama: seri sırası sayfadakiyle aynı
    grup_ad = {g["kod"]: g["ad"] for g in paket.get("gruplar", [])}
    gruplar = []
    for e in kayit[:en_cok]:
        s = S[e["s"]]
        birim, ond = s.get("birim", ""), s["ondalik"]
        if not gruplar or gruplar[-1]["kod"] != s["grup"]:
            gruplar.append({"kod": s["grup"], "ad": grup_ad.get(s["grup"], s["grup"]), "satirlar": []})
        sayi, b = deger_parca(e["v"], birim, ond)
        o = e.get("o")
        dsayi, db = degisim_parca(s, e.get("dg"))
        dg = e.get("dg")
        gruplar[-1]["satirlar"].append({
            "s": e["s"], "ad": s["ad"], "donem": e["d"], "sayi": sayi, "birim": b,
            "onceki": "—" if o is None else deger_parca(o, birim, ond)[0], "onceki_donem": e.get("od") or "",
            "degisim": dsayi, "degisim_birim": db, "yon": 0 if not dg else (1 if dg > 0 else -1),
            "duzeltme": 1 if e.get("r") else 0, "kaynak": s.get("kaynak", ""), "sayfa": s.get("sayfa", ""), "giris": e["g"],
        })
    return {"hafta": h["id"], "aralik": h["aralik"], "bas": h["bas"], "bit": h["bit"], "tum": bool(tum),
            "toplam": len({e["s"] for e in hafta}), "gosterilen": len({e["s"] for e in kayit[:en_cok]}),
            "kirpilan": max(0, len(kayit) - en_cok), "gruplar": gruplar}


def denetle(paket, onceki, bugun, okunan, dusen, tanim):
    """Yazmadan önceki son denetim. Tutmuyorsa ValueError: dosya yazılmaz, önceki sürüm yayında kalır."""
    if okunan < 40:
        raise ValueError(f"yalnız {okunan} seri okunabildi (beklenen 100'ün üstünde) — veri paketleri eksik; dosya yazılmadı")
    gorulen = set()
    for e in paket["aciklanan"]:
        _kayit_sina(e)
        if e["g"] > bugun.isoformat():
            raise ValueError(f"açıklama kaydı ileri tarihli: {e}")
        if (e["s"], e["t"]) in gorulen:
            raise ValueError(f"aynı seri ve dönem iki kez kayıtlı: {e['s']} {e['t']}")
        gorulen.add((e["s"], e["t"]))
    # Kayıt silinmez (yalnız saklama süresini aşan düşer), dönem geriye gitmez
    eski = {(e["s"], e["t"]) for e in onceki["aciklanan"]}
    kayip = eski - gorulen
    if len(kayip) != dusen:
        raise ValueError(f"defterden {len(kayip)} kayıt eksildi, süresi dolan {dusen} — kayıt silinmez; dosya yazılmadı")
    for k, d in onceki["durum"].items():
        y = paket["durum"].get(k)
        if y is None or y["t"] < d["t"]:
            raise ValueError(f"{k}: defterdeki dönem geriye gidiyor ({d['t']} → {y['t'] if y else 'yok'}); dosya yazılmadı")
    for k, satirlar in paket["gunluk"].items():
        if k not in tanim:
            raise ValueError(f"günlük tabloda tanımsız seri: {k}")
        for e in satirlar:
            for a in ("v", "o", "dg"):
                if e.get(a) is not None and not _sayi_mi(e[a]):
                    raise ValueError(f"günlük tabloda sayı bozuk ({k}): {e}")
    if not paket["haftalar"] or paket["haftalar"][0]["bas"] != hafta_basi(bugun).isoformat():
        raise ValueError("hafta listesi bu haftayla başlamıyor")
    if not paket["ozet_html"] or re.search(r"<(?!/?b>)", paket["ozet_html"]):
        raise ValueError("özet cümlesi boş ya da <b> dışında etiket içeriyor")


def rapor_metni(rapor):
    """Koşu çıktısına yazılan tek satırlık özet + (varsa) uyarı satırları."""
    satir = [f"{rapor['okunan']} seri okundu, {len(rapor['yeni'])} yeni dönem" +
             (f", {len(rapor['revize'])} düzeltme" if rapor["revize"] else "") +
             (f", {len(rapor['taban'])} seri ilk kez tabana alındı" if rapor["taban"] else "") +
             (f", süresi dolan {rapor['dusen']} kayıt düştü" if rapor["dusen"] else "")]
    if rapor["yeni"]:
        satir.append("yeni: " + ", ".join(rapor["yeni"]))
    if rapor["geri"]:
        satir.append("GERİYE GİDEN kaynak (defter değişmedi): " + "; ".join(rapor["geri"]))
    if rapor["okunamayan"]:
        satir.append("okunamayan seri (bu koşuda atlandı): " + ", ".join(rapor["okunamayan"]))
    return satir
