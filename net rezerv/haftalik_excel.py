#!/usr/bin/env python3
"""Haftalık rezerv Excel'i — her Cuma 10:00'da YALNIZ site sahibine e-postayla gider (kullanıcı isteği, 25.12.2026).

Özet sayfasında tablo + üç Excel grafiği bulunur (25.12.2026: kullanıcı grafiklerin Excel'de de olmasını istedi).
Rezerv sayfasındaki "Rezerv, YP Mevduat ve Likidite — Ay Sonları" tablosunun ve üç grafiğin (net rezerv yurt içi swap hariç,
birikimli satış/değerleme etkisi, altın fiyat etkisinden arındırılmış günlük değişim) arkasındaki rakamlar tek dosyada.
Veri ÇEKMEZ: sitedeki son paketlerden okur (rezerv_ozet.json, rezerv.json, dolarizasyon.json, tcmb_faiz.json) — sitede ne
görünüyorsa Excel'de o vardır. Tutarlar Excel'de MİLYON (USD / TL) birimindedir.

Kullanım:
  python "net rezerv/haftalik_excel.py" --yaz DOSYA.xlsx       yalnız dosyayı üretir
  python "net rezerv/haftalik_excel.py" --gonder               üretir, ilk alıcıya gönderir, durum dosyasına işler
  … --gonder --yeniden   aynı gün bir kez daha gönderir (iş akışı, haftalik_excel_istek.json'daki tarih bugünse bunu kullanır)
Ortam: RESEND_API_KEY, BULTEN_ALICILAR (İLK adres = site sahibi; adres ASLA yazdırılmaz), BULTEN_GONDEREN (isteğe bağlı).
Aynı gün ikinci kez gönderilmez (durum dosyası + Resend yineleme anahtarı). Paketlerden biri bayatsa (6 günden eski) gönderilmez.
"""
import base64
import datetime as dt
import io
import json
import os
import re
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
DATA = KOK / "site" / "data"
DURUM = Path(__file__).resolve().parent / "haftalik_excel_durum.json"
TR = dt.timezone(dt.timedelta(hours=3))
ADRES = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$")


class Hata(Exception):
    pass


def oku(ad):
    return json.loads((DATA / ad).read_text(encoding="utf-8"))


def veri(bugun):
    oz, rz, dz, fz = oku("rezerv_ozet.json"), oku("rezerv.json"), oku("dolarizasyon.json"), oku("tcmb_faiz.json")
    son = dt.datetime.strptime(oz["son"], "%d.%m.%Y").date()
    if (bugun - son).days > 6:
        raise Hata(f"rezerv özeti bayat: son ortak gün {oz['son']}")
    gun = (rz.get("alim") or {}).get("gun")
    if not gun or not rz["seri"].get("net_yi"):
        raise Hata("rezerv paketinde günlük ayrıştırma yok (altın fiyatı dosyası bayat olabilir)")
    if len(oz["satirlar"]) < 3 or any(r[k] is None for r in oz["satirlar"] for k in ("dth", "rez", "api")):
        raise Hata("özet tablosu eksik")
    return oz, rz, dz, fz


def excel(oz, rz, dz, fz):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    kalin, beyaz = Font(bold=True), Font(bold=True, color="FFFFFF")
    dolgu = PatternFill("solid", fgColor="1C3044")
    cizgi = Border(bottom=Side(style="thin", color="B8C0CC"))
    tarih = lambda s: dt.datetime.strptime(s, "%Y-%m-%d").date()

    def baslik(ws, adlar, satir=1, genislik=None):
        for j, ad in enumerate(adlar, 1):
            h = ws.cell(row=satir, column=j, value=ad)
            h.font, h.fill, h.alignment = beyaz, dolgu, Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.column_dimensions[get_column_letter(j)].width = (genislik or {}).get(j, 20)
        ws.row_dimensions[satir].height = 34
        ws.freeze_panes = ws.cell(row=satir + 1, column=2)

    wb = Workbook()
    # 1) Özet — milyon birim (sayfadaki tablo milyar gösterir)
    ws = wb.active
    ws.title = "Özet"
    ws["A1"], ws["A1"].font = "TCMB Rezervleri — haftalık özet", Font(bold=True, size=13)
    ws["A2"] = f"Son ortak veri günü: {oz['son']} · tutarlar milyon USD / milyon TL · kaynak: TCMB, BDDK; hesaplama ekordion.com.tr"
    baslik(ws, ["", "YP mevduat (milyon USD)", "Net rezerv, yurt içi swap hariç (milyon USD)", "TCMB net fonlaması — APİ (milyon TL)",
                "YP mevduat veri günü", "Rezerv veri günü", "APİ veri günü"], satir=4, genislik={1: 26, 2: 18, 3: 24, 4: 24, 5: 16, 6: 16, 7: 16})
    # Rezerv günlük açıklanır, YP mevduat 3 gün geriden gelir: tablo son ORTAK günde biter, rezervin en yeni rakamı burada ayrıca yazılır
    S = rz["seri"]
    AD = ("brut", "nur", "net_ur", "net_yi", "swap_haric_g", "swap_haric_nur")
    ks = next((i for i in range(len(S["tarih"]) - 1, -1, -1) if all(S.get(a) and S[a][i] is not None for a in AD)), None)
    if ks is not None:
        tr_gun = ".".join(reversed(S["tarih"][ks].split("-")))
        ws["A3"] = (f"Rezervde en yeni gün: {tr_gun} — net rezerv, yurt içi swap hariç "
                    + f"{round(S['net_yi'][ks]):,}".replace(",", ".") + " milyon USD (öbür tanımlar 'Rezerv tanımları' sayfasında)")
    r0 = 5
    for i, r in enumerate(oz["satirlar"]):
        ws.cell(row=r0 + i, column=1, value=r["ad"])
        for j, k in enumerate(("dth", "rez", "api"), 2):
            c = ws.cell(row=r0 + i, column=j, value=round(r[k] * 1000))
            c.number_format = "#,##0"
        for j, k in enumerate(("dth", "rez", "api"), 5):
            ws.cell(row=r0 + i, column=j, value=r["t"][k]).alignment = Alignment(horizontal="center")
    rs = r0 + len(oz["satirlar"])
    ws.cell(row=rs, column=1, value=f"{oz['yil']} yılbaşından beri değişim").font = kalin
    for j in (2, 3, 4):
        # değer olarak yazılır: formül, telefondaki önizlemede (yeniden hesaplanmadığı için) 0 görünüyordu
        c = ws.cell(row=rs, column=j, value=round(oz["satirlar"][-1][("dth", "rez", "api")[j - 2]] * 1000) - round(oz["satirlar"][0][("dth", "rez", "api")[j - 2]] * 1000))
        c.number_format, c.font = "+#,##0;-#,##0;0", kalin
    for j in range(1, 8):
        ws.cell(row=rs - 1, column=j).border = cizgi

    # 1b) Rezerv tanımları — altı rakam yan yana (sitedeki "Kaç Rezerv Rakamı Var?" tablosu), milyon USD
    if ks is not None:
        wt = wb.create_sheet("Rezerv tanımları")
        baslik(wt, ["#", "Rakam", f"{tr_gun} (milyon USD)", "Nasıl bulunur"], genislik={1: 5, 2: 38, 3: 20, 4: 78})
        v = {a: S[a][ks] for a in AD}
        kamu, yi, yb = v["nur"] - v["net_ur"], v["net_ur"] - v["net_yi"], v["net_yi"] - v["swap_haric_g"]
        b = lambda x: f"{round(x):,}".replace(",", ".")
        for i, (ad, deger, nasil) in enumerate([
                ("Brüt rezerv", v["brut"], "TCMB'nin elindeki tüm döviz ve altın"),
                ("Net rezerv — piyasa tanımı (kamu mevduatı dahil)", v["nur"], "Brüt − bankalara ve yurt dışına döviz yükümlülükleri; TCMB'nin açıkladığı resmî net rezerv"),
                ("Net rezerv — kamu mevduatı düşülmüş", v["net_ur"], f"2 − Hazine'nin TCMB'deki döviz mevduatı ({b(kamu)})"),
                ("Yalnız yurt içi swap hariç (Özet sayfasındaki rakam)", v["net_yi"], f"3 − yurt içi bankalarla swap ({b(yi)})"),
                ("Swap hariç — kamu mevduatı düşülmüş", v["swap_haric_g"], f"4 − yabancı merkez bankalarıyla swap ({b(yb)})"),
                ("Swap hariç — kamu mevduatı dahil (piyasa tanımı) · AYRI HESAP", v["swap_haric_nur"],
                 f"2 − yurt içi swap ({b(yi)}) − yabancı merkez bankalarıyla swap ({b(yb)}). Hazine mevduatı düşülmez; 5 numaradan farkı o kadardır ({b(kamu)})")], 1):
            for j, x in enumerate((i, ad, round(deger), nasil), 1):
                c = wt.cell(row=i + 1, column=j, value=x)
                if j == 3:
                    c.number_format = "#,##0"

    # 2) Günlük rezerv ve ayrıştırma — milyon USD
    ws = wb.create_sheet("Rezerv günlük")
    baslik(ws, ["Tarih", "Net rezerv, yurt içi swap hariç", "Swap hariç net dış varlık değişimi", "Değerleme etkisi (altın fiyatı)",
                "Satış etkisi (tahmin; + alım, − satım)", "Birikimli satış etkisi (yılbaşından)", "Birikimli değerleme etkisi (yılbaşından)"],
           genislik={1: 13, 2: 20, 3: 20, 4: 20, 5: 22, 6: 22, 7: 22})
    ny = dict(zip(rz["seri"]["tarih"], rz["seri"]["net_yi"]))
    g = rz["alim"]["gun"]
    kum = {}
    for i, t in enumerate(g["tarih"]):
        a, al = g["alim"][i] * 1000, g["altin"][i] * 1000
        y = t[:4]
        kum[y] = (kum.get(y, (0, 0))[0] + a, kum.get(y, (0, 0))[1] + al)
        satir = [tarih(t), ny.get(t), round(a + al), round(al), round(a), round(kum[y][0]), round(kum[y][1])]
        for j, v in enumerate(satir, 1):
            c = ws.cell(row=i + 2, column=j, value=v)
            c.number_format = "dd.mm.yyyy" if j == 1 else "#,##0"

    # Grafikler — Özet sayfasında tablonun yanında (kullanıcı isteği, 25.12.2026: Cuma sayfasındaki üç grafik Excel'de de olsun).
    # Veri "Rezerv günlük" sayfasından okunur; yalnız içinde bulunulan yıl çizilir (birikimli sütunlar yılbaşında sıfırlanır).
    from openpyxl.chart import AreaChart, BarChart, LineChart, Reference
    gs = ws
    n_son = len(g["tarih"]) + 1
    n_ilk = next(i for i, t in enumerate(g["tarih"]) if t[:4] == g["tarih"][-1][:4]) + 2
    kat = Reference(gs, min_col=1, min_row=n_ilk, max_row=n_son)

    def seri(sutun):
        return Reference(gs, min_col=sutun, min_row=n_ilk, max_row=n_son)

    def bicim(ch, ad, en=17.5, boy=8.6):
        ch.title, ch.width, ch.height = ad, en, boy
        ch.x_axis.number_format, ch.x_axis.tickLblSkip, ch.x_axis.tickMarkSkip = "d mmm", 22, 22
        ch.x_axis.tickLblPos = "low"
        ch.y_axis.number_format, ch.y_axis.majorGridlines = "#,##0", None
        ch.x_axis.delete = ch.y_axis.delete = False
        return ch

    def ekle(ch, sutun, ad, renk):
        ch.add_data(seri(sutun), titles_from_data=False)
        s_ = ch.series[-1]
        from openpyxl.chart.series import SeriesLabel
        s_.tx = SeriesLabel(v=ad)
        s_.graphicalProperties.solidFill = renk
        s_.graphicalProperties.line.solidFill = renk
        return s_

    a1 = bicim(AreaChart(), "Net rezerv, yurt içi swap hariç (milyon USD)")
    ekle(a1, 2, "Net rezerv", "1C3044")
    a1.set_categories(kat)
    a1.legend = None

    b1 = bicim(BarChart(), "Birikimli değişim, yılbaşından beri (milyon USD)")
    b1.type, b1.grouping, b1.overlap, b1.gapWidth = "col", "stacked", 100, 0
    ekle(b1, 6, "Satış etkisi", "1C3044")
    ekle(b1, 7, "Değerleme etkisi (altın fiyatı)", "D40031")
    b1.set_categories(kat)
    b1.legend.position = "b"

    b2 = bicim(BarChart(), "Altın fiyatından arındırılmış günlük değişim (milyon USD)")
    b2.type, b2.gapWidth = "col", 30
    ekle(b2, 5, "Günlük değişim", "1C3044")
    b2.set_categories(kat)
    b2.legend = None

    oz_ws = wb["Özet"]
    oz_ws.page_setup.orientation, oz_ws.page_setup.fitToWidth, oz_ws.page_setup.fitToHeight = "landscape", 1, 1
    oz_ws.sheet_properties.pageSetUpPr.fitToPage = True          # yazdırınca tablo ve üç grafik tek sayfaya sığar
    oz_ws.add_chart(a1, "I4")
    oz_ws.add_chart(b1, f"A{rs + 3}")
    oz_ws.add_chart(b2, f"I{rs + 3}")

    # 3) YP mevduat (BDDK) — milyon USD ve pay
    ws = wb.create_sheet("YP mevduat")
    baslik(ws, ["Tarih", "YP mevduat (milyon USD)", "Gerçek kişiler", "Tüzel kişiler", "Mevduatta YP payı (%)"], genislik={1: 13})
    m = dz["mevduat"]
    for i, t in enumerate(m["tarih"]):
        satir = [tarih(t)] + [None if m[k][i] is None else round(m[k][i] * 1000) for k in ("yp_usd", "gk_yp_usd", "tk_yp_usd")] + [m["pay"][i]]
        for j, v in enumerate(satir, 1):
            c = ws.cell(row=i + 2, column=j, value=v)
            c.number_format = "dd.mm.yyyy" if j == 1 else ("0.00" if j == 5 else "#,##0")

    # 4) APİ — milyon TL
    ws = wb.create_sheet("APİ")
    baslik(ws, ["Tarih", "TCMB net fonlaması (milyon TL)"], genislik={1: 13, 2: 26})
    f = fz["gunluk"]
    i = 2
    for t, v in zip(f["tarih"], f["net_fonlama"]):
        if v is None or t[:4] < str(oz["yil"] - 1):
            continue
        ws.cell(row=i, column=1, value=tarih(t)).number_format = "dd.mm.yyyy"
        ws.cell(row=i, column=2, value=round(v * 1000)).number_format = "#,##0"
        i += 1

    # 5) Açıklama
    ws = wb.create_sheet("Açıklama")
    ws.column_dimensions["A"].width = 130
    for i, s in enumerate([
        "YP mevduat: bankacılık sektörü yabancı para mevduatı, altın hesapları dahil, bankalar arası hariç (BDDK). Günlük veri Aralık 2026'dan beri "
        "birikiyor; öncesinde yalnız Cuma günleri var. Özet tablosunda ay sonu yerine o ayın son verisi kullanılır (veri günü yanında yazılı).",
        "Net rezerv, yurt içi swap hariç: TCMB analitik bilançosundan dış varlıklar − toplam döviz yükümlülükleri − yurt içi bankalarla swap stoku. "
        "Yabancı merkez bankalarıyla yapılan swaplar düşülmez.",
        "TCMB net fonlaması (APİ): açık piyasa işlemleriyle sağlanan net fonlama. Eksi değer, piyasadaki fazla likiditenin TCMB tarafından çekildiğini gösterir.",
        "Satış etkisi ve değerleme etkisi TAHMİNDİR, resmî veri değildir. Swap hariç net dış varlıktaki günlük değişim, altın fiyatındaki değişimden "
        "gelen bölüm (değerleme etkisi) ve kalan (satış etkisi) olarak ikiye ayrılır. Değerleme etkisi yalnız TCMB'nin kendi altını üzerinden "
        "hesaplanır (bankaların ve Hazine'nin TCMB'deki altını hariç; 25.12.2026'da düzeltildi, önceki dosyalarda toplam altın kullanılmıştı). Parite etkisi, Hazine işlemleri ve faiz gelirleri ayıklanmaz.",
        "Birikimli sütunlar her takvim yılının başında sıfırdan başlar.",
        "Kaynak: TCMB (EVDS), BDDK. Hesaplama: ekordion.com.tr — Rezerv sayfası.",
    ], 1):
        ws.cell(row=i, column=1, value=s).alignment = Alignment(wrap_text=True, vertical="top")
    tampon = io.BytesIO()
    wb.save(tampon)
    return tampon.getvalue()


def durum_oku():
    try:
        return json.loads(DURUM.read_text(encoding="utf-8"))
    except Exception:
        return {}


def gonder(icerik, oz, bugun, sira=0):
    import hashlib
    import requests
    anahtar = os.environ.get("RESEND_API_KEY", "").strip()
    liste = [x.strip() for x in re.split(r"[,;\s]+", os.environ.get("BULTEN_ALICILAR", "")) if x.strip()]
    if not anahtar or not liste or not ADRES.match(liste[0]):
        raise Hata("RESEND_API_KEY ya da BULTEN_ALICILAR tanımlı değil / ilk adres geçersiz")
    alici = liste[0]                                    # yalnız site sahibi; adres yazdırılmaz
    son, onceki = oz["satirlar"][-1], oz["satirlar"][-2]
    f = lambda v, n=1: f"{v:,.{n}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    isr = lambda v, n=1: ("+" if v > 0 else "−" if v < 0 else "") + f(abs(v), n)
    td = 'style="padding:6px 12px;border-bottom:1px solid #E3E7ED;text-align:right;"'
    th = 'style="padding:6px 12px;border-bottom:2px solid #1C3044;text-align:right;font-size:12px;color:#5B6678;"'
    satirlar = "".join(
        f'<tr><td {td.replace("right", "left")}>{ad}</td><td {td}>{f(s["dth"])}</td><td {td}>{f(s["rez"])}</td><td {td}>{f(s["api"], 0)}</td></tr>'
        for ad, s in ((oz["satirlar"][0]["ad"], oz["satirlar"][0]), (onceki["ad"], onceki), (son["ad"], son)))
    d = oz["degisim"]
    html = (f'<div style="font-family:-apple-system,Segoe UI,Arial,sans-serif;font-size:14px;color:#1A2233;max-width:620px;">'
            f'<p>Günaydın,</p><p>haftalık rezerv Excel\'i ektedir. Son ortak veri günü {oz["son"]}.</p>'
            f'<table style="border-collapse:collapse;font-variant-numeric:tabular-nums;"><tr><th {th.replace("right", "left")}></th>'
            f'<th {th}>YP mevduat<br>(milyar USD)</th><th {th}>Net rezerv, yurt içi<br>swap hariç (milyar USD)</th><th {th}>TCMB net fonlaması<br>(milyar TL)</th></tr>'
            f'{satirlar}<tr><td {td.replace("right", "left")}><b>{oz["yil"]} yılbaşından beri</b></td><td {td}><b>{isr(d["dth"])}</b></td>'
            f'<td {td}><b>{isr(d["rez"])}</b></td><td {td}><b>{isr(d["api"], 0)}</b></td></tr></table>'
            f'<p style="color:#6B7689;font-size:12px;">Excel\'de tutarlar milyon birimindedir; satış ve değerleme etkisi tahmindir. '
            f'Grafikler: <a href="https://ekordion.com.tr/net-rezerv.html">ekordion.com.tr — Rezerv sayfası</a></p></div>')
    duz = (f"Haftalık rezerv Excel'i ektedir. Son ortak veri günü {oz['son']}.\n"
           f"YP mevduat {f(son['dth'])} milyar USD · net rezerv (yurt içi swap hariç) {f(son['rez'])} milyar USD · TCMB net fonlaması {f(son['api'], 0)} milyar TL\n"
           f"{oz['yil']} yılbaşından beri: {isr(d['dth'])} / {isr(d['rez'])} / {isr(d['api'], 0)}\nGrafikler: https://ekordion.com.tr/net-rezerv.html")
    ad = f"ekordion-rezerv-{bugun.isoformat()}.xlsx"
    yuk = {"from": os.environ.get("BULTEN_GONDEREN", "").strip() or "Ekordion Gündem <bulten@ekordion.com.tr>", "to": [alici],
           "subject": f"Haftalık rezerv Excel'i — {bugun:%d.%m.%Y}", "html": html, "text": duz,
           "attachments": [{"filename": ad, "content": base64.b64encode(icerik).decode()}]}
    iz = hashlib.sha256(f"rezerv-excel|{bugun.isoformat()}|{alici.lower()}|{sira}".encode()).hexdigest()[:32]     # sira: aynı gün yeniden gönderim
    r = requests.post("https://api.resend.com/emails", json=yuk, timeout=40,
                      headers={"Authorization": f"Bearer {anahtar}", "Idempotency-Key": f"rezerv-excel-{iz}"})
    if r.status_code not in (200, 201, 409):
        raise Hata(f"Resend {r.status_code}: {r.text[:160]}")
    return "yinelenen" if r.status_code == 409 else "gonderildi"


def main():
    bugun = dt.datetime.now(TR).date()
    if "--yaz" in sys.argv:
        hedef = Path(sys.argv[sys.argv.index("--yaz") + 1])
        oz, rz, dz, fz = veri(bugun)
        hedef.write_bytes(excel(oz, rz, dz, fz))
        print(f"yazıldı: {hedef} · son ortak gün {oz['son']} · {len(oz['satirlar'])} satır")
        return 0
    if "--gonder" not in sys.argv:
        print(__doc__)
        return 0
    d = durum_oku()
    yeniden = "--yeniden" in sys.argv          # istek dosyasıyla (haftalik_excel_istek.json) aynı gün bir kez daha gönderim
    try:                                       # istek değeri "YYYY-AA-GG" ya da aynı gün birden çok kez için "YYYY-AA-GG#2", "#3" …
        istek = str(json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "haftalik_excel_istek.json"), encoding="utf-8")).get("yeniden") or "")
    except Exception:
        istek = ""
    if not istek.startswith(bugun.isoformat()):
        istek = bugun.isoformat()
    if yeniden and d.get("yeniden") == istek:
        print("Bugünkü yeniden gönderim isteği zaten işlenmiş — atlanıyor.")
        return 0
    if not yeniden and d.get("son_gonderim") == bugun.isoformat():
        print("Bugün zaten gönderilmiş — atlanıyor.")
        return 0
    kayit = {"zaman": dt.datetime.now(TR).strftime("%d.%m.%Y %H:%M"), "gun": bugun.isoformat()}
    try:
        oz, rz, dz, fz = veri(bugun)
        icerik = excel(oz, rz, dz, fz)
        sonuc = gonder(icerik, oz, bugun, sira=istek if yeniden else 0)
        if yeniden:
            d["yeniden"] = istek
        d.update(son_gonderim=bugun.isoformat(), son_veri=oz["son"], boyut=len(icerik))
        d.pop("hata", None)
        kayit.update(sonuc=sonuc, veri=oz["son"])
        print(f"Excel {sonuc} · 1 alıcı (site sahibi) · son ortak gün {oz['son']} · {len(icerik) // 1024} KB")
        kod = 0
    except Hata as e:
        d["hata"] = {"gun": bugun.isoformat(), "neden": str(e)[:300]}
        kayit.update(sonuc="gonderilemedi", neden=str(e)[:300])
        print(f"::error::Haftalık rezerv Excel'i gönderilemedi: {e}")
        kod = 1
    d["kosular"] = (d.get("kosular", []) + [kayit])[-12:]
    DURUM.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    return kod


if __name__ == "__main__":
    sys.exit(main())
