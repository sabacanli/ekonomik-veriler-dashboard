#!/usr/bin/env python3
"""Haftalık rezerv Excel'i — her Cuma 10:00'da YALNIZ site sahibine e-postayla gider (kullanıcı isteği, 25.12.2026).

Rezerv sayfasındaki "Rezerv, YP Mevduat ve Likidite — Ay Sonları" tablosunun ve üç grafiğin (net rezerv yurt içi swap hariç,
birikimli satış/değerleme etkisi, altın fiyat etkisinden arındırılmış günlük değişim) arkasındaki rakamlar tek dosyada.
Veri ÇEKMEZ: sitedeki son paketlerden okur (rezerv_ozet.json, rezerv.json, dolarizasyon.json, tcmb_faiz.json) — sitede ne
görünüyorsa Excel'de o vardır. Tutarlar Excel'de MİLYON (USD / TL) birimindedir.

Kullanım:
  python "net rezerv/haftalik_excel.py" --yaz DOSYA.xlsx       yalnız dosyayı üretir
  python "net rezerv/haftalik_excel.py" --gonder               üretir, ilk alıcıya gönderir, durum dosyasına işler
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
        h = get_column_letter(j)
        c = ws.cell(row=rs, column=j, value=f"={h}{rs - 1}-{h}{r0}")       # son satır − önceki yıl sonu (formül: elle denetlenebilir)
        c.number_format, c.font = "+#,##0;-#,##0;0", kalin
    for j in range(1, 8):
        ws.cell(row=rs - 1, column=j).border = cizgi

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
        "gelen bölüm (değerleme etkisi) ve kalan (satış etkisi) olarak ikiye ayrılır. Parite etkisi, Hazine işlemleri ve faiz gelirleri ayıklanmaz.",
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


def gonder(icerik, oz, bugun):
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
    iz = hashlib.sha256(f"rezerv-excel|{bugun.isoformat()}|{alici.lower()}".encode()).hexdigest()[:32]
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
    if d.get("son_gonderim") == bugun.isoformat():
        print("Bugün zaten gönderilmiş — atlanıyor.")
        return 0
    kayit = {"zaman": dt.datetime.now(TR).strftime("%d.%m.%Y %H:%M"), "gun": bugun.isoformat()}
    try:
        oz, rz, dz, fz = veri(bugun)
        icerik = excel(oz, rz, dz, fz)
        sonuc = gonder(icerik, oz, bugun)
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
