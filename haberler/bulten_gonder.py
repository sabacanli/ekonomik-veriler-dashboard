#!/usr/bin/env python3
"""Finans Gündemi e-posta bülteni — günün seçkisini (site/data/haber/<gün>.json) e-postaya çevirip gönderir.

Gönderim Resend API'si üzerinden yapılır. Ortam değişkenleri (GitHub Actions secret/variable):
  RESEND_API_KEY   — Resend API anahtarı (secret)
  BULTEN_ALICILAR  — sabit alıcılar; virgül, noktalı virgül veya satır sonuyla ayrılmış (secret). İLK adres site sahibidir.
  ABONE_ANAHTARI   — siteden abone olanların listesini okuma anahtarı (secret; cloudflare/abone). Tanımlıysa alıcılar =
                     sabit liste + onaylı aboneler; her aboneye kendi "abonelikten çık" bağlantısı konur (haberler/aboneler.py).
  BULTEN_YANIT     — isteğe bağlı yanıt adresi; alan adında posta kutusu olmadığından önerilir (secret)
  BULTEN_GONDEREN  — gönderen; varsayılan "Ekordion Gündem <bulten@ekordion.com.tr>"

GİZLİLİK: depo ve Actions logları herkese açıktır — bu script alıcı adreslerini ASLA yazdırmaz;
hata çıktıları da adres içerebileceğinden yalnız durum kodu ve hata türü loglanır.
Her alıcıya ayrı e-posta gider (alıcılar birbirini görmez). Idempotency-Key = gün + alıcı özeti:
aynı gün ikinci koşuda Resend aynı alıcıya ikinci kez göndermez. Aylık bültende anahtara PDF'in özeti de girer:
rapor yeniden üretilip değiştiyse (güncellenmiş sürüm) aynı ay için tekrar gönderilebilir; aynı PDF 24 saat içinde
ikinci kez gitmez. BULTEN_NOT (env) doluysa aylık e-postanın başına vurgulu bir not kutusu eklenir ve konuya
"güncellenmiş rapor" ibaresi gelir (iş akışındaki "aciklama" girdisi).

Kullanım:
  python haberler/bulten_gonder.py --mod test      # yalnız listedeki İLK alıcıya
  python haberler/bulten_gonder.py --tur haftalik  # Pazar "Haftaya Bakış" bülteni (hafta_ozeti.py çıktısı)
  python haberler/bulten_gonder.py --tur aylik     # Bankacılık Monitörü (aylık; PDF ekli; site/data/bankacilik.json)
  python haberler/bulten_gonder.py --mod evet      # tüm listeye
  python haberler/bulten_gonder.py --kuru out.html # göndermeden HTML önizleme yaz
  python haberler/bulten_gonder.py --denetle       # göndermeden alıcı listesini denetle (adres yazdırmaz)
"""
import argparse
import base64
import datetime as dt
import hashlib
import html
import json
import os
import re
import sys
import time
from pathlib import Path

import requests

BASE = Path(__file__).resolve().parent.parent
HABER_DIR = BASE / "site" / "data" / "haber"
TR = dt.timezone(dt.timedelta(hours=3))
SITE = "https://ekordion.com.tr/gundem.html"
KOK = "https://ekordion.com.tr/"
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim",
         "Kasım", "Aralık"]
KATEGORI_BASINA = 6       # e-postada kategori başına en çok haber; tamamı sitede

esc = lambda s: html.escape(str(s or ""), quote=True)
GUN_KISA = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]


def trn(v, ond=2, isaret=False):
    """Türkçe sayı biçimi: 1.234,56 (isaret=True → +/−)."""
    if v is None:
        return "—"
    s = f"{v:+,.{ond}f}" if isaret else f"{v:,.{ond}f}"
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def eksik_notu(PZ):
    """Rakam tablosunda alınamayan göstergeler varsa tablonun altına düşülecek not (yoksa boş metin)."""
    e = [str(x) for x in ((PZ or {}).get("eksik") or [])]
    return ("Alınamayan göstergeler: " + ", ".join(e) + ".") if e else ""


def gun_kisa(t):
    d = dt.date.fromisoformat(t)
    return f"{GUN_KISA[d.weekday()]} {d.day:02d}.{d.month:02d}"


def takvim_satir_html(o, tarihli=False):
    on = (gun_kisa(o["tarih"]) + " ") if tarihli else ""
    saat = o.get("saat") or "—"
    b = esc(o["baslik"])
    if o.get("onem", 1) >= 3:
        b = f"<b>{b}</b>"
    donem = f' <span style="color:#8A93A6;">— {esc(o["donem"])}</span>' if o.get("donem") else ""
    return (f'<div style="padding:6px 0;border-bottom:1px solid #EEF1F6;font-size:13.5px;line-height:1.5;color:#1A2233;">'
            f'<span style="color:#8A93A6;font-size:12.5px;">{esc(on)}{esc(saat)} · {esc(o["kurum"])}</span> · {b}{donem}</div>')


def guvenli_link(u):
    return esc(u) if re.match(r"^https?://", u or "", re.I) else SITE


def tarih_yazi(gun):
    d = dt.date.fromisoformat(gun)
    return f"{d.day} {AYLAR[d.month - 1]} {d.year} {GUNLER[d.weekday()]}"


IHRAC_SINIR = 12        # bültende en çok bu kadar ihraç satırı; kalanı sitede


def _ihrac_tutar(r):
    if not r.get("tutar"):
        return "—"
    return trn(r["tutar"] / 1e6, 0 if r["tutar"] >= 1e7 else 1) + (" mn TL" if r.get("para") == "TRY" else " mn " + str(r.get("para")))


def _ihrac_baslik(I):
    return (f"{tarih_yazi(I['tarih'])} akşamı KAP'a bildirilen {I['adet']} ihraç"
            + (f" · toplam {trn(I['toplam_tl'] / 1e9, 1)} milyar TL" if I.get("toplam_tl") else ""))


def ihrac_html(I):
    """Dünkü özel sektör tahvili / bono / kira sertifikası ihraçları (haber_topla.ihrac_bolumu)."""
    P = ['<div style="font-size:16px;font-weight:700;color:#1A2233;margin:18px 0 2px;">Dünkü Özel Sektör İhraçları</div>'
         f'<div style="font-size:12.5px;color:#8A93A6;margin:0 0 6px;">{esc(_ihrac_baslik(I))}</div>'
         '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;font-size:13px;">']
    for r in I["satirlar"][:IHRAC_SINIR]:
        vade = ".".join(reversed(r["vade"].split("-"))) if r.get("vade") else "—"
        P.append(f'<tr><td style="padding:6px 0;border-bottom:1px solid #EEF1F6;color:#1A2233;"><b>{esc(r["firma"])}</b>'
                 f'<div style="color:#8A93A6;font-size:12px;">{esc(r["tur"])} · vade {vade}' + (f' ({r["gun"]} gün)' if r.get("gun") else "") + '</div>'
                 + (f'<div style="color:#55627A;font-size:12px;">{esc(r["kiyas"])}</div>' if r.get("kiyas") else "") + '</td>'
                 f'<td align="right" style="padding:6px 0 6px 10px;border-bottom:1px solid #EEF1F6;color:#1A2233;white-space:nowrap;">{esc(_ihrac_tutar(r))}'
                 f'<div style="color:#55627A;font-size:12px;">{esc(r["faiz"].replace(" · " + r["spread"], "") if r.get("spread") else r["faiz"])}</div>'
                 + (f'<div style="color:#55627A;font-size:12px;">{esc(r["spread"])}</div>' if r.get("spread") else "") + '</td></tr>')
    P.append("</table>")
    kalan = I["adet"] - IHRAC_SINIR
    if any(r.get("spread") for r in I["satirlar"][:IHRAC_SINIR]):
        P.append('<div style="font-size:11.5px;color:#8A93A6;margin:6px 0 0;">Hazine + puan: ihracın faizi ile aynı vadedeki Hazine getirisi arasındaki fark; '
                 'ikisi de aynı vadede basit faize çevrilir, yüzde puan (sabit faizli ve iskontolu ihraçlar).</div>')
    P.append('<div style="font-size:11.5px;color:#8A93A6;margin:6px 0 0;">' + (f"+{kalan} ihraç daha — " if kalan > 0 else "")
             + f'<a href="{KOK}ozel-sektor-tahvilleri.html" style="color:#B86E00;">Tüm ihraçlar ve geçmiş: Özel Sektör Tahvilleri</a> · Kaynak: KAP</div>')
    return "".join(P)


def ihrac_metin(S, I):
    S.append("DÜNKÜ ÖZEL SEKTÖR İHRAÇLARI")
    S.append("  " + _ihrac_baslik(I))
    for r in I["satirlar"][:IHRAC_SINIR]:
        S.append(f"  • {r['firma']} — {r['tur']}, {_ihrac_tutar(r)}, vade {'.'.join(reversed(r['vade'].split('-'))) if r.get('vade') else '—'}, {r['faiz']}"
                 + (f" — {r['kiyas']}" if r.get("kiyas") else ""))
    if I["adet"] > IHRAC_SINIR:
        S.append(f"  +{I['adet'] - IHRAC_SINIR} ihraç daha")
    S += [f"    {KOK}ozel-sektor-tahvilleri.html", ""]


def odenmeyen_html(O):
    """Dünkü 'kupon / anapara ödenemedi' ve yeniden yapılandırma bildirimleri (haber_topla.odenmeyen_bolumu)."""
    alt = f"{tarih_yazi(O['tarih'])} · {O['adet']} kıymet" + (f" · ödenmeyen toplam {_ihrac_tutar({'tutar': O['toplam_tl'], 'para': 'TRY'})}" if O.get("toplam_tl") else "")
    P = ['<div style="font-size:16px;font-weight:700;color:#1A2233;margin:18px 0 2px;">Ödemesi Yapılmayan Özel Sektör Kıymetleri</div>'
         f'<div style="font-size:12.5px;color:#8A93A6;margin:0 0 6px;">{esc(alt)}</div>'
         '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;font-size:13px;">']
    for r in O["satirlar"][:IHRAC_SINIR]:
        tutar = ("≈ " if r.get("tahmini") else "") + _ihrac_tutar(r) if r.get("tutar") else "—"
        P.append(f'<tr><td style="padding:6px 0;border-bottom:1px solid #EEF1F6;color:#1A2233;"><b>{esc(r["firma"])}</b>'
                 f'<div style="color:#8A93A6;font-size:12px;">{esc(r["tur"])} · {esc(r.get("isin") or "")}</div></td>'
                 f'<td align="right" style="padding:6px 0 6px 10px;border-bottom:1px solid #EEF1F6;color:#B3261E;white-space:nowrap;">{esc(tutar)}'
                 f'<div style="color:#55627A;font-size:12px;">{esc(r["ne"])}</div></td></tr>')
    P.append("</table>")
    kalan = O["adet"] - IHRAC_SINIR
    P.append('<div style="font-size:11.5px;color:#8A93A6;margin:6px 0 0;">' + (f"+{kalan} kıymet daha — " if kalan > 0 else "")
             + f'<a href="{KOK}ozel-sektor-tahvilleri.html#sorun" style="color:#B86E00;">Ödenmeyenlerin tamamı ve ihraççının açıkladığı neden</a> · Kaynak: KAP bildirimleri</div>')
    return "".join(P)


def odenmeyen_metin(S, O):
    S.append("ÖDEMESİ YAPILMAYAN ÖZEL SEKTÖR KIYMETLERİ")
    for r in O["satirlar"][:IHRAC_SINIR]:
        S.append(f"  • {r['firma']} — {r['tur']} {r.get('isin') or ''}: {r['ne']}" + (f", {'≈ ' if r.get('tahmini') else ''}{_ihrac_tutar(r)}" if r.get("tutar") else ""))
    if O["adet"] > IHRAC_SINIR:
        S.append(f"  +{O['adet'] - IHRAC_SINIR} kıymet daha")
    S += [f"    {KOK}ozel-sektor-tahvilleri.html#sorun", ""]


def rezerv_takip_gecerli(Z):
    sayi = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    return bool(Z and Z.get("tarih") and isinstance(Z.get("satirlar"), list) and Z["satirlar"]
                and all(r.get("ad") and sayi(r.get("deger")) and sayi(r.get("degisim")) for r in Z["satirlar"])
                and (not Z.get("alim") or all(sayi(Z["alim"].get(k)) for k in ("son5", "ay", "yil")))
                and (not Z.get("dth") or all(sayi(Z["dth"].get(k)) for k in ("stok", "d_stok", "temel", "ytd_temel"))))


def _rezerv_takip_satirlar(Z):
    """(ad, değer metni, değişim metni, yön) — HTML ve düz metin aynı satırlardan kurulur."""
    L = [(r["ad"], trn(r["deger"], 1), "günlük " + trn(r["degisim"], 1, True), r["degisim"]) for r in Z["satirlar"]]
    A = Z.get("alim")
    if A:
        L += [(f"Net döviz alım (+) / satım (−) tahmini — son 5 iş günü", trn(A["son5"], 1, True), "", A["son5"]),
              (f"  {A['ay_ad']} ayı içinde", trn(A["ay"], 1, True), "", A["ay"]),
              (f"  {A['yil_ad']} yılbaşından beri", trn(A["yil"], 1, True), "", A["yil"])]
    K = Z.get("dth")
    if K:
        L += [(f"YP mevduat stoku ({K['tarih']}, haftalık)", trn(K["stok"], 1), "haftalık " + trn(K["d_stok"], 1, True), K["d_stok"]),
              ("  temel değişim (fiyat ve parite etkisi hariç)", trn(K["temel"], 1, True), "yılbaşından beri " + trn(K["ytd_temel"], 1, True), K["temel"])]
    return L


def rezerv_takip_html(Z):
    """TCMB Rezerv ve Döviz Takibi (haber_topla.rezerv_takip_bolumu) — her sabah sitedeki son veriden."""
    P = ['<div style="font-size:16px;font-weight:700;color:#1A2233;margin:18px 0 2px;">TCMB Rezerv ve Döviz Takibi</div>'
         f'<div style="font-size:12.5px;color:#8A93A6;margin:0 0 6px;">{esc(Z["tarih"])} analitik bilançosu · milyar USD</div>'
         '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;font-size:13.5px;">']
    for ad, deger, degisim, yon in _rezerv_takip_satirlar(Z):
        alt = ad.startswith("  ")
        tahmin = not degisim                      # tahmin satırlarında değer işaretlidir, rengi değer taşır
        renk = "#8A93A6" if not yon else ("#2E7D5B" if yon > 0 else "#C0392B")
        P.append(f'<tr><td style="padding:6px 0 6px {14 if alt else 0}px;border-bottom:1px solid #EEF1F6;color:{"#55627A" if alt else "#1A2233"};">{esc(ad.strip())}</td>'
                 f'<td align="right" style="padding:6px 0 6px 10px;border-bottom:1px solid #EEF1F6;color:{renk if tahmin else "#1A2233"};font-weight:700;white-space:nowrap;">{deger}</td>'
                 f'<td align="right" style="padding:6px 0 6px 14px;border-bottom:1px solid #EEF1F6;color:{renk};white-space:nowrap;font-size:12.5px;">{esc(degisim)}</td></tr>')
    P.append('</table><div style="font-size:11.5px;color:#8A93A6;margin:6px 0 0;">'
             + ('Net döviz alım/satım Ekordion tahminidir, resmî veri değildir: swap hariç net dış varlıktaki değişimden altın fiyat etkisi ayıklanır. ' if Z.get("alim") else "")
             + 'Swap hariç net rezerv: TCMB’nin resmî net uluslararası rezervi eksi swaplar. '
             + f'<a href="{KOK}net-rezerv.html" style="color:#B86E00;">Rezerv sayfası</a>'
             + (f' · <a href="{KOK}dth.html" style="color:#B86E00;">YP mevduat</a>' if Z.get("dth") else "") + ' · Kaynak: TCMB EVDS</div>')
    return "".join(P)


def rezerv_takip_metin(S, Z):
    S.append(f"TCMB REZERV VE DÖVİZ TAKİBİ ({Z['tarih']} · milyar USD)")
    for ad, deger, degisim, _ in _rezerv_takip_satirlar(Z):
        S.append(f"  {ad}: {deger}" + (f" ({degisim})" if degisim else ""))
    if Z.get("alim"):
        S.append("  Net döviz alım/satım Ekordion tahminidir, resmî veri değildir.")
    S += [f"    {KOK}net-rezerv.html", ""]


def odenmeyen_gecerli(O):
    return bool(O and isinstance(O.get("satirlar"), list) and O["satirlar"] and O.get("tarih") and all(r.get("firma") and r.get("ne") for r in O["satirlar"]))


def ihrac_gecerli(I):
    return bool(I and isinstance(I.get("satirlar"), list) and I["satirlar"] and I.get("tarih") and all(r.get("firma") for r in I["satirlar"]))


def html_yap(D):
    gun_yazi = tarih_yazi(D["tarih"])
    toplam = D["sayilar"]["secilen"]
    on_baslik = esc((D.get("ozet") or ["Günün finans gündemi"])[0])[:140]
    P = []
    P.append(f"""<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Finans Gündemi</title></head>
<body style="margin:0;padding:0;background:#F3F5F9;">
<span style="display:none;max-height:0;overflow:hidden;opacity:0;color:#F3F5F9;">{on_baslik}</span>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#F3F5F9;">
<tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="width:100%;max-width:640px;background:#FFFFFF;border-radius:10px;overflow:hidden;font-family:Arial,Helvetica,sans-serif;">
<tr><td style="background:#0B0E14;padding:22px 28px;">
  <div style="color:#FF9E1B;font-size:20px;font-weight:700;letter-spacing:.2px;">Ekordion · Finans Gündemi</div>
  <div style="color:#9AA4B2;font-size:13px;margin-top:5px;">{esc(gun_yazi)} · son {D['pencere_saat']} saat · {D['sayilar']['kaynak']} kaynaktan {toplam} haber</div>
</td></tr>
<tr><td style="padding:24px 28px 8px;">""")
    if D.get("ozet"):
        P.append('<div style="font-size:16px;font-weight:700;color:#1A2233;margin:0 0 10px;">Günün Öne Çıkanları</div>'
                 '<ol style="margin:0 0 6px;padding-left:20px;color:#1A2233;font-size:14.5px;line-height:1.6;">')
        P += [f'<li style="margin-bottom:8px;">{esc(m)}</li>' for m in D["ozet"]]
        P.append("</ol>")
    PZ = D.get("piyasa")
    if PZ and PZ.get("satirlar"):
        P.append('<div style="font-size:16px;font-weight:700;color:#1A2233;margin:18px 0 6px;">Günün Rakamları</div>')
        P.append(rakam_tablo_html(PZ["satirlar"], False)[:-len("</table>")])
        P.append('</table><div style="font-size:11.5px;color:#8A93A6;margin:6px 0 0;">Sabah itibarıyla son değerler; tahvil faizleri önceki gün kapanışı. Gün: bir önceki kapanışa göre, Ay: son bir ay, Yıl: son 12 ay; faizlerde değişim puan (p), diğerlerinde yüzde. '
                 'TLREF, TCMB’nin yayımladığı son değerdir (bir iş günü gecikebilir). '
                 'Kaynak: TradingView, TCMB EVDS, Yahoo Finance.' + (" " + esc(eksik_notu(PZ)) if eksik_notu(PZ) else "") + '</div>')
    if makro_gecerli(D.get("makro")):
        P.append(makro_html(D["makro"]))
    if makro_gecerli(D.get("makro_abd")):
        P.append(makro_html(D["makro_abd"], MAKRO_ABD_BASLIK, MAKRO_ABD_DIPNOT))
    if rezerv_takip_gecerli(D.get("rezerv_takip")):
        P.append(rezerv_takip_html(D["rezerv_takip"]))
    T = D.get("takvim")
    if T is not None:
        P.append('<div style="font-size:16px;font-weight:700;color:#1A2233;margin:18px 0 6px;">Bugün Takvimde</div>')
        if T.get("bugun"):
            P += [takvim_satir_html(o) for o in T["bugun"]]
        else:
            P.append('<div style="font-size:13.5px;color:#8A93A6;padding:4px 0;">Bugün takvimde önemli bir veri açıklaması yok.</div>')
        if dt.date.fromisoformat(D["tarih"]).weekday() == 0 and T.get("hafta"):
            P.append('<div style="font-size:13px;font-weight:700;color:#55627A;margin:12px 0 2px;">Haftanın kalanı</div>')
            P += [takvim_satir_html(o, tarihli=True) for o in T["hafta"]]
    if D.get("veriler"):
        P.append('<div style="font-size:16px;font-weight:700;color:#1A2233;margin:18px 0 2px;">Yeni Açıklanan Veriler</div>'
                 '<div style="font-size:12.5px;color:#8A93A6;margin:0 0 6px;">Son bültenden bu yana güncellenen Ekordion serileri — rakamlar sitedeki grafiklerle aynı</div>')
        for v in D["veriler"]:
            P.append(
                f'<div style="padding:8px 0;border-bottom:1px solid #EEF1F6;">'
                f'<a href="{KOK}{esc(v["link"])}" style="color:#1A2233;font-size:14.5px;font-weight:700;text-decoration:none;">'
                f'{esc(v.get("ikon", ""))} {esc(v["baslik"])}</a>'
                f'<div style="color:#55627A;font-size:13.5px;line-height:1.55;margin-top:3px;">{esc(v["ozet"])}</div></div>')
    if ihrac_gecerli(D.get("ihraclar")):
        P.append(ihrac_html(D["ihraclar"]))
    if odenmeyen_gecerli(D.get("odenmeyenler")):
        P.append(odenmeyen_html(D["odenmeyenler"]))
    for k in D["kategoriler"]:
        P.append(f'<div style="font-size:12px;font-weight:700;letter-spacing:1px;text-transform:uppercase;'
                 f'color:#B86E00;border-bottom:2px solid #F1E3CC;padding:18px 0 6px;margin-bottom:4px;">'
                 f'{esc(k["ad"])}</div>')
        for h in k["haberler"][:KATEGORI_BASINA]:
            nokta = '<span style="color:#FF9E1B;">●</span> ' if h.get("onem", 0) >= 4 else ""
            diger = f' · +{len(h["diger"])} kaynak' if h.get("diger") else ""
            P.append(
                f'<div style="padding:10px 0;border-bottom:1px solid #EEF1F6;">'
                f'<a href="{guvenli_link(h["link"])}" style="color:#1A2233;font-size:15px;font-weight:700;'
                f'line-height:1.4;text-decoration:none;">{nokta}{esc(h["baslik"])}</a>'
                + (f'<div style="color:#55627A;font-size:13.5px;line-height:1.55;margin-top:4px;">{esc(h["ozet"])}</div>'
                   if h.get("ozet") else "")
                + f'<div style="color:#8A93A6;font-size:12px;margin-top:4px;">{esc(h["kaynak"])} · {esc(h["zaman"])}{diger}</div>'
                  f'</div>')
        kalan = len(k["haberler"]) - KATEGORI_BASINA
        if kalan > 0:
            P.append(f'<div style="font-size:12.5px;color:#8A93A6;padding:8px 0 0;">+{kalan} haber daha — '
                     f'<a href="{SITE}" style="color:#B86E00;">sitede</a></div>')
    if D.get("yabanci"):
        P.append(yabanci_html(D["yabanci"], "Yurt Dışı Gündemi",
                              f"Son 24 saatte uluslararası finans basınında en çok yankı bulan {len(D['yabanci'])} haber — Türkçe başlık ve özetler otomatik",
                              dunya=D.get("dunya"), grupla=True))
    P.append(f"""</td></tr>
<tr><td align="center" style="padding:20px 28px 26px;">
  <a href="{SITE}" style="display:inline-block;background:#FF9E1B;color:#0B0E14;font-size:14px;font-weight:700;text-decoration:none;padding:11px 22px;border-radius:7px;">Tüm gündemi sitede aç →</a>
</td></tr>
<tr><td style="background:#F8F9FC;padding:16px 28px;color:#8A93A6;font-size:11.5px;line-height:1.6;">
  Başlıklar ilgili yayıncılara aittir; bağlantılar haberin kaynağına gider. Seçki ve kısa özetler otomatik
  üretilir — yatırım tavsiyesi değildir. Veriler ve grafikler: <a href="https://ekordion.com.tr" style="color:#8A93A6;">ekordion.com.tr</a><br>
  Bu bülteni almak istemiyorsanız bu e-postayı yanıtlayarak bildirmeniz yeterli.
</td></tr>
</table></td></tr></table></body></html>""")
    return "".join(P)


def metin_yap(D):
    S = [f"EKORDION · FİNANS GÜNDEMİ — {tarih_yazi(D['tarih'])}", ""]
    if D.get("ozet"):
        S.append("GÜNÜN ÖNE ÇIKANLARI")
        S += [f"  {i}. {m}" for i, m in enumerate(D["ozet"], 1)]
        S.append("")
    PZ = D.get("piyasa")
    if PZ and PZ.get("satirlar"):
        S.append("GÜNÜN RAKAMLARI")
        for s in PZ["satirlar"]:
            dg = (trn(s["degisim"], 2, True) + " puan") if s.get("tur") == "faiz" and s.get("degisim") is not None else \
                 (trn(s["degisim_pct"], 2, True) + "%" if s.get("degisim_pct") is not None else "—")
            fz = s.get("tur") == "faiz"
            ek = "".join(f" · {e} {trn(v, 2 if fz else 1, True)}{' puan' if fz else '%'}"
                         for e, k in (("ay", "ay_pct"), ("yıl", "yil_pct")) for v in [donem_degisimi(s, k)] if v is not None)
            S.append(f"  {s['ad']}: {trn(s['deger'], s.get('ondalik', 2))} {s.get('birim', '')}".rstrip() + f" (gün {dg}{ek})")
        if eksik_notu(PZ):
            S.append("  " + eksik_notu(PZ))
        S.append("")
    if makro_gecerli(D.get("makro")):
        makro_metin(S, D["makro"])
    if makro_gecerli(D.get("makro_abd")):
        makro_metin(S, D["makro_abd"], MAKRO_ABD_BASLIK)
    if rezerv_takip_gecerli(D.get("rezerv_takip")):
        rezerv_takip_metin(S, D["rezerv_takip"])
    T = D.get("takvim")
    if T is not None:
        S.append("BUGÜN TAKVİMDE")
        S += [f"  {o.get('saat') or '—'} · {o['kurum']} · {o['baslik']}" + (f" — {o['donem']}" if o.get("donem") else "")
              for o in T.get("bugun", [])] or ["  Bugün takvimde önemli bir veri açıklaması yok."]
        if dt.date.fromisoformat(D["tarih"]).weekday() == 0 and T.get("hafta"):
            S.append("  Haftanın kalanı:")
            S += [f"    {gun_kisa(o['tarih'])} {o.get('saat') or ''} · {o['kurum']} · {o['baslik']}" for o in T["hafta"]]
        S.append("")
    if D.get("veriler"):
        S.append("YENİ AÇIKLANAN VERİLER (Ekordion)")
        for v in D["veriler"]:
            S.append(f"  • {v['baslik']}: {v['ozet']}")
            S.append(f"    {KOK}{v['link']}")
        S.append("")
    if ihrac_gecerli(D.get("ihraclar")):
        ihrac_metin(S, D["ihraclar"])
    if odenmeyen_gecerli(D.get("odenmeyenler")):
        odenmeyen_metin(S, D["odenmeyenler"])
    for k in D["kategoriler"]:
        S.append(k["ad"].upper())
        for h in k["haberler"][:KATEGORI_BASINA]:
            S.append(f"  • {h['baslik']} ({h['kaynak']})")
            if h.get("ozet"):
                S.append(f"    {h['ozet']}")
            S.append(f"    {h['link']}")
        S.append("")
    if D.get("yabanci"):
        yabanci_metin(S, D["yabanci"], f"YURT DIŞI GÜNDEMİ (son 24 saatte en çok yankı bulan {len(D['yabanci'])} haber)",
                      dunya=D.get("dunya"), grupla=True)
    S += [f"Tüm gündem: {SITE}", "",
          "Seçki ve özetler otomatik üretilir — yatırım tavsiyesi değildir.",
          "Bu bülteni almak istemiyorsanız bu e-postayı yanıtlayarak bildirmeniz yeterli."]
    return "\n".join(S)


def rakam_tablo_html(satirlar, haftalik):
    """Piyasa tablosu (e-posta): günlük → Son/Değişim; haftalık → Son/Hafta/Ay/Yılbaşı."""
    hucre = 'padding:6px 0 6px 12px;border-bottom:1px solid #EEF1F6;white-space:nowrap;text-align:right;'
    def renkli(v, metin):
        renk = "#8A93A6" if not v else ("#2E7D5B" if v > 0 else "#C0392B")
        return f'<td style="{hucre}color:{renk};">{metin}</td>'
    P = ['<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;font-size:13.5px;">']
    P.append('<tr>' + ''.join(f'<th style="{hucre}color:#8A93A6;font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;'
                                  f'{"text-align:left;padding-left:0;" if i == 0 else ""}">{b}</th>'
                                  for i, b in enumerate(["Gösterge", "Son", "Hafta", "Ay", "Yılbaşı"] if haftalik else ["Gösterge", "Son", "Gün", "Ay", "Yıl"])) + '</tr>')
    for r in satirlar:
        faiz = r.get("tur") == "faiz"
        birim = f' <span style="color:#8A93A6;font-size:12px;">{esc(r["birim"])}</span>' if r.get("birim") else ""
        satir = (f'<tr><td style="padding:6px 0;border-bottom:1px solid #EEF1F6;color:#1A2233;">{esc(r["ad"])}</td>'
                 f'<td style="{hucre}color:#1A2233;font-weight:700;">{trn(r["deger"], r.get("ondalik", 2))}{birim}</td>')
        if haftalik:
            hp = r.get("hafta_puan") if faiz else None
            hafta = ("—" if hp is None else trn(hp, 2, True) + " p") if faiz else ("—" if r.get("hafta_pct") is None else trn(r["hafta_pct"], 2, True) + "%")
            satir += renkli(hp if faiz else r.get("hafta_pct"), hafta)
            satir += renkli(r.get("ay_pct"), "—" if r.get("ay_pct") is None else trn(r["ay_pct"], 1, True) + "%")
            satir += renkli(r.get("ytd_pct"), "—" if r.get("ytd_pct") is None else trn(r["ytd_pct"], 1, True) + "%")
        else:
            v = r.get("degisim") if faiz else r.get("degisim_pct")
            satir += renkli(v, "—" if v is None else (trn(v, 2, True) + (" p" if faiz else "%")))
            for k in ("ay_pct", "yil_pct"):
                v = donem_degisimi(r, k)
                satir += renkli(v, "—" if v is None else (trn(v, 2 if faiz else 1, True) + (" p" if faiz else "%")))
        P.append(satir + "</tr>")
    P.append("</table>")
    return "".join(P)


def _say(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def donem_degisimi(r, anahtar):
    """Günlük tabloda ay / yıl sütunu: fiyatlarda yüzde değişim; faizlerde PUAN (yüzde değişimden geri hesaplanır)."""
    v = r.get(anahtar)
    if not _say(v):
        return None
    if r.get("tur") != "faiz":
        return v
    if not _say(r.get("deger")) or v <= -100:
        return None
    return round(r["deger"] - r["deger"] / (1 + v / 100), 2)


MAKRO_BASLIK = "Makro Görünüm"
MAKRO_ABD_BASLIK = "ABD Makro Görünüm"
MAKRO_DIPNOT = ("Değişim değil, o tarihteki değer gösterilir: oranlar yüzde, rezerv, dış ticaret ve borç milyar dolar. "
                "Önceki: bir önce açıklanan veri. Kaynak: TÜİK, TCMB, HMB.")
MAKRO_ABD_DIPNOT = ("Değişim değil, o tarihteki değer gösterilir. Yayımlanmayan ayın (Ekim 2025) karşılığı boş kalır. "
                    "Kaynak: BLS, BEA, Census, Fed (FRED üzerinden).")


def makro_gecerli(M):
    return bool(isinstance(M, dict) and isinstance(M.get("satirlar"), list) and len(M["satirlar"]) >= 5 and M.get("yilsonu")
                and all(isinstance(r, dict) and r.get("ad") and _say(r.get("son")) and r.get("donem") for r in M["satirlar"]))


def makro_html(M, baslik=MAKRO_BASLIK, dipnot=MAKRO_DIPNOT):
    """Başlıca makro göstergeler: son veri · önceki veri · bir ay önce · geçen yıl sonu · bir yıl önce (düzeyler)."""
    hucre = 'padding:5px 0 5px 8px;border-bottom:1px solid #EEF1F6;white-space:nowrap;text-align:right;'
    P = [f'<div style="font-size:16px;font-weight:700;color:#1A2233;margin:20px 0 6px;">{esc(baslik)}</div>'
         '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;font-size:12.5px;">'
         '<tr>' + ''.join(f'<th style="{hucre}color:#8A93A6;font-size:10.5px;font-weight:600;text-transform:uppercase;letter-spacing:.3px;'
                          f'{"text-align:left;padding-left:0;" if i == 0 else ""}">{esc(b)}</th>'
                          for i, b in enumerate(["Gösterge", "Son", "Önceki", "1 ay önce", M["yilsonu"], "1 yıl önce"])) + '</tr>']
    grup = None
    for r in M["satirlar"]:
        if r.get("grup") != grup:
            grup = r.get("grup")
            P.append(f'<tr><td colspan="6" style="padding:9px 0 3px;color:#C77700;font-size:11px;font-weight:700;text-transform:uppercase;'
                     f'letter-spacing:.5px;border-bottom:1px solid #EEF1F6;">{esc(grup or "")}</td></tr>')
        o = r.get("ondalik", 1)
        h = lambda v: trn(v, o) if _say(v) else "—"
        birim = "" if r.get("birim") in ("%", "", None) else " · " + r["birim"]
        P.append(f'<tr><td style="padding:5px 0;border-bottom:1px solid #EEF1F6;color:#1A2233;">{esc(r["ad"])}'
                 f'<div style="color:#8A93A6;font-size:10.5px;">{esc(r["donem"] + birim)}</div></td>'
                 f'<td style="{hucre}color:#1A2233;font-weight:700;">{trn(r["son"], o)}</td>'
                 + "".join(f'<td style="{hucre}color:#5B6577;">{h(r.get(k))}</td>' for k in ("onceki", "ay", "yilsonu", "yil")) + '</tr>')
    P.append(f'</table><div style="font-size:11.5px;color:#8A93A6;margin:5px 0 0;">{esc(dipnot)}</div>')
    return "".join(P)


def makro_metin(S, M, baslik=MAKRO_BASLIK):
    S.append(tr_buyuk(baslik) + f" (son · önceki · 1 ay önce · {M['yilsonu']} · 1 yıl önce)")
    for r in M["satirlar"]:
        o = r.get("ondalik", 1)
        h = lambda v: trn(v, o) if _say(v) else "—"
        S.append(f"  {r['ad']} ({r['donem']}): {trn(r['son'], o)} · " + " · ".join(h(r.get(k)) for k in ("onceki", "ay", "yilsonu", "yil")))
    S.append("")


# ── Haftanın Veri Özeti tablosu (Pazar "Haftaya Bakış") ──
# Kaynak: haftalık dosyadaki "veri_tablosu" (hafta_ozeti.py → haftalik_veri.hafta_tablosu). Satırlar ve metinler sitedeki
# haftalik.html'in "Öne çıkanlar" görünümüyle aynıdır; burada yalnız çizilir, hesap yapılmaz.
VERI_OZETI = KOK + "haftalik.html"
_TABLO_ALAN = ("ad", "donem", "sayi", "onceki", "degisim")
_TABLO_SATIR_SINIRI = 60
GMAIL_SINIRI = 98_000        # Gmail 102 KB'yi aşan iletiyi keser ("İletinin tamamını görüntüle"); pay bırakılır


def tr_buyuk(s):
    """Türkçe büyük harf (i → İ, ı → I). CSS text-transform e-posta programlarında dile bakmaz: "KREDILER" yazardı."""
    return str(s).replace("i", "İ").replace("ı", "I").upper()


def tablo_gecerli(T):
    """'veri_tablosu' çizilebilir mi? Ya hep ya hiç: tek satırı bozuksa tablo hiç çizilmez (yarım tablo eksik veriyi gizlerdi);
    e-posta tablosuz gider. Geçerliyse T'nin kendisi, değilse None."""
    try:
        if not isinstance(T, dict) or not isinstance(T.get("gruplar"), list) or not T["gruplar"]:
            return None
        if not re.fullmatch(r"\d{4}-W\d{2}", str(T.get("hafta", ""))):
            return None
        n = 0
        for g in T["gruplar"]:
            if not isinstance(g, dict) or not isinstance(g.get("ad"), str) or not isinstance(g.get("satirlar"), list) or not g["satirlar"]:
                return None
            for r in g["satirlar"]:
                if not isinstance(r, dict) or any(not isinstance(r.get(a), str) or not r[a].strip() for a in _TABLO_ALAN):
                    return None
                if any(not isinstance(r.get(a, ""), str) for a in ("birim", "degisim_birim", "sayfa")) or r.get("yon", 0) not in (-1, 0, 1):
                    return None
                n += 1
        return T if 0 < n <= _TABLO_SATIR_SINIRI else None
    except Exception:
        return None


def veri_tablosu_html(T):
    """Tablo (e-posta): Gösterge + dönem | Açıklanan (altında önceki) | Değişim. Üç sütun: telefonda gösterge adına yer kalsın.
    Stil satır içi ve tablo tabanlıdır (e-posta programları <style> ve esnek kutu desteklemez)."""
    sag = 'padding:6px 0 6px 10px;border-bottom:1px solid #EEF1F6;white-space:nowrap;text-align:right;vertical-align:top;'
    alt = 'color:#8A93A6;font-size:11px;font-weight:400;line-height:1.35;'
    bas = 'color:#8A93A6;font-size:11px;font-weight:600;letter-spacing:.5px;'      # büyük harf metinde (tr_buyuk): CSS dile bakmaz
    satir_say = sum(len(g["satirlar"]) for g in T["gruplar"])
    toplam, gost = T.get("toplam"), T.get("gosterilen")
    kapsam = (f"öne çıkan {gost} seri; bu hafta {toplam} seride yeni veri var" if isinstance(toplam, int) and isinstance(gost, int) and toplam > gost
              else f"{satir_say} satır")
    P = [f'<div style="font-size:12.5px;color:#8A93A6;margin:0 0 6px;">Açıklanan değer, önceki dönem ve değişim — {esc(kapsam)}</div>',
         '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;font-size:13.5px;">',
         f'<tr><th style="padding:6px 0;border-bottom:1px solid #EEF1F6;text-align:left;{bas}">{tr_buyuk("Gösterge")}</th>'
         f'<th style="{sag}{bas}">{tr_buyuk("Açıklanan")}</th><th style="{sag}{bas}">{tr_buyuk("Değişim")}</th></tr>']
    duzeltme = False
    for g in T["gruplar"]:
        P.append(f'<tr><td colspan="3" style="padding:10px 0 2px;font-size:11.5px;font-weight:700;color:#B86E00;letter-spacing:.5px;">{esc(tr_buyuk(g["ad"]))}</td></tr>')
        for r in g["satirlar"]:
            ad = esc(r["ad"])
            if re.fullmatch(r"[a-z0-9-]+\.html", r.get("sayfa") or ""):
                ad = f'<a href="{KOK}{r["sayfa"]}" style="color:#1A2233;text-decoration:none;">{ad}</a>'
            birim = f'<div style="{alt}">{esc(r["birim"])}</div>' if r.get("birim") else ""
            dbirim = f'<div style="{alt}">{esc(r["degisim_birim"])}</div>' if r.get("degisim_birim") else ""
            isaret = ' <span style="color:#8A93A6;font-weight:400;">↻</span>' if r.get("duzeltme") else ""
            duzeltme = duzeltme or bool(r.get("duzeltme"))
            renk = "#8A93A6" if not r.get("yon") else ("#2E7D5B" if r["yon"] > 0 else "#C0392B")
            P.append(f'<tr><td style="padding:6px 0;border-bottom:1px solid #EEF1F6;color:#1A2233;vertical-align:top;line-height:1.4;">{ad}'
                     f'<div style="{alt}">{esc(r["donem"])}</div></td>'
                     f'<td style="{sag}color:#1A2233;"><b>{esc(r["sayi"])}</b>{isaret}{birim}<div style="{alt}">önceki {esc(r["onceki"])}</div></td>'
                     f'<td style="{sag}color:{renk};">{esc(r["degisim"])}{dbirim}</td></tr>')
    P.append("</table>")
    kirpilan = T.get("kirpilan") if isinstance(T.get("kirpilan"), int) else 0
    P.append('<div style="font-size:11.5px;color:#8A93A6;line-height:1.55;margin:6px 0 0;">“Önceki” bir önceki dönemin değeridir; yeşil artışı, kırmızı azalışı gösterir. '
             'Değişim yuvarlanmamış değerlerden hesaplanır.'
             + (" ↻: değer ilk girişten sonra düzeltildi." if duzeltme else "")
             + (f" {kirpilan} satır daha sitede." if kirpilan else "")
             + f' Tüm seriler ve önceki haftalar: <a href="{VERI_OZETI}#h={esc(T["hafta"])}" style="color:#B86E00;font-weight:700;text-decoration:none;">Haftanın Veri Özeti →</a></div>')
    return "".join(P)


def veri_tablosu_metin(T):
    """Tablonun düz metin karşılığı (HTML göstermeyen e-posta programları için)."""
    S = []
    for g in T["gruplar"]:
        S.append(f"  {tr_buyuk(g['ad'])}")
        for r in g["satirlar"]:
            b = (" " + r["birim"]) if r.get("birim") else ""
            db = (" " + r["degisim_birim"]) if r.get("degisim_birim") else ""
            S.append(f"    • {r['ad']} ({r['donem']}): {r['sayi']}{b} · önceki {r['onceki']} · değişim {r['degisim']}{db}")
    S.append(f"  Tüm seriler ve önceki haftalar: {VERI_OZETI}#h={T['hafta']}")
    return S


def guvenli_tablo(H, ciz):
    """Tabloyu çizer; herhangi bir hata e-postayı düşürmez — tablo atlanır (None)."""
    try:
        T = tablo_gecerli(H.get("veri_tablosu"))
        return ciz(T) if T else None
    except Exception as e:
        print(f"  ~ veri tablosu çizilemedi ({type(e).__name__}) — e-posta tablosuz gidiyor")
        return None


def veri_html(veriler, baslik, alt):
    P = [f'<div style="font-size:16px;font-weight:700;color:#1A2233;margin:18px 0 2px;">{baslik}</div>'
         f'<div style="font-size:12.5px;color:#8A93A6;margin:0 0 6px;">{alt}</div>']
    for v in veriler:
        P.append(f'<div style="padding:8px 0;border-bottom:1px solid #EEF1F6;">'
                 f'<a href="{KOK}{esc(v["link"])}" style="color:#1A2233;font-size:14.5px;font-weight:700;text-decoration:none;">'
                 f'{esc(v.get("ikon", ""))} {esc(v["baslik"])}</a>'
                 f'<div style="color:#55627A;font-size:13.5px;line-height:1.55;margin-top:3px;">{esc(v["ozet"])}</div></div>')
    return "".join(P)


BOLGE_SIRA = ["ABD", "Avrupa", "Asya", "Emtia ve Enerji", "Küresel"]      # haber_topla.YABANCI_BOLGE ile aynı sıra


def yabanci_gruplar(liste, grupla):
    """→ [(başlık ya da None, haberler)]. Bölgesi yazılmamış (eski) kayıt varsa ya da grupla istenmediyse tek, başlıksız grup."""
    if not grupla or not liste or any(h.get("bolge") not in BOLGE_SIRA for h in liste):
        return [(None, liste)]
    return [(b, [h for h in liste if h["bolge"] == b]) for b in BOLGE_SIRA if any(h["bolge"] == b for h in liste)]


def dunya_cumleler(dunya):
    c = (dunya or {}).get("cumleler") if isinstance(dunya, dict) else None
    return [x for x in c if isinstance(x, str) and x.strip()] if isinstance(c, list) else []


def yabanci_html(liste, baslik, alt, dunya=None, grupla=False):
    P = [f'<div style="font-size:16px;font-weight:700;color:#1A2233;margin:20px 0 2px;">{baslik}</div>'
         f'<div style="font-size:12.5px;color:#8A93A6;margin:0 0 6px;">{alt}</div>']
    cumleler = dunya_cumleler(dunya)
    if cumleler:
        P.append('<div style="background:#F5F7FA;border-left:3px solid #FF9E1B;border-radius:4px;padding:10px 14px;margin:8px 0 6px;">'
                 '<div style="font-size:12px;font-weight:700;color:#55627A;letter-spacing:.4px;margin-bottom:4px;">DÜNYA PİYASALARI</div>'
                 + "".join(f'<div style="color:#1A2233;font-size:13.5px;line-height:1.6;margin-top:2px;">{esc(c)}</div>' for c in cumleler)
                 + '</div>')
    for grup, haberler in yabanci_gruplar(liste, grupla):
        if grup:
            P.append(f'<div style="font-size:12px;font-weight:700;color:#B86E00;letter-spacing:.5px;margin:14px 0 0;">{esc(tr_buyuk(grup))}</div>')
        for h in haberler:
            diger = f' · +{len(h["diger"])} kaynak' if h.get("diger") else ""
            alt_baslik = (f'<div style="color:#8A93A6;font-size:12px;margin-top:2px;">{esc(h["baslik_orj"])}</div>'
                          if h.get("baslik_orj") and h["baslik_orj"] != h["baslik"] else "")
            P.append(f'<div style="padding:10px 0;border-bottom:1px solid #EEF1F6;">'
                     f'<a href="{guvenli_link(h["link"])}" style="color:#1A2233;font-size:15px;font-weight:700;line-height:1.4;text-decoration:none;">{esc(h["baslik"])}</a>'
                     + alt_baslik
                     + (f'<div style="color:#55627A;font-size:13.5px;line-height:1.55;margin-top:4px;">{esc(h["ozet"])}</div>' if h.get("ozet") else "")
                     + f'<div style="color:#8A93A6;font-size:12px;margin-top:4px;">{esc(h["kaynak"])} · {esc(h.get("zaman", ""))}{diger}</div></div>')
    return "".join(P)


def yabanci_metin(S, liste, baslik, dunya=None, grupla=False):
    S.append(baslik)
    cumleler = dunya_cumleler(dunya)
    if cumleler:
        S.append("  Dünya piyasaları:")
        S += [f"    {c}" for c in cumleler]
    for grup, haberler in yabanci_gruplar(liste, grupla):
        if grup:
            S.append(f"  — {grup} —")
        for h in haberler:
            S.append(f"  • {h['baslik']} ({h['kaynak']}, {h.get('zaman', '')})")
            if h.get("ozet"):
                S.append(f"    {h['ozet']}")
            S.append(f"    {h['link']}")
    S.append("")


def html_hafta(H, tablosuz=False):
    """Pazar 'Haftaya Bakış' e-postası. tablosuz: veri tablosu çizilmez (yalnız boyut sınırı aşılınca, kendi içinden çağrılır)."""
    P = [f"""<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Haftaya Bakış</title></head>
<body style="margin:0;padding:0;background:#F3F5F9;">
<span style="display:none;max-height:0;overflow:hidden;opacity:0;color:#F3F5F9;">{esc(H["baslik"])[:140]}</span>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#F3F5F9;">
<tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="width:100%;max-width:640px;background:#FFFFFF;border-radius:10px;overflow:hidden;font-family:Arial,Helvetica,sans-serif;">
<tr><td style="background:#0B0E14;padding:22px 28px;">
  <div style="color:#FF9E1B;font-size:20px;font-weight:700;letter-spacing:.2px;">Ekordion · Haftaya Bakış</div>
  <div style="color:#9AA4B2;font-size:13px;margin-top:5px;">{esc(H["aralik"])} · geçen haftanın özeti ve gelecek hafta neler bekliyor</div>
</td></tr>
<tr><td style="padding:24px 28px 8px;">
<div style="font-size:19px;font-weight:700;color:#1A2233;line-height:1.35;margin:0 0 14px;">{esc(H["baslik"])}</div>
<div style="font-size:16px;font-weight:700;color:#1A2233;margin:0 0 8px;">Haftanın Özeti</div>
<ol style="margin:0 0 6px;padding-left:20px;color:#1A2233;font-size:14.5px;line-height:1.6;">"""]
    P += [f'<li style="margin-bottom:8px;">{esc(m)}</li>' for m in H["hafta_ozeti"]]
    P.append("</ol>")
    PZ = H.get("piyasa")
    if PZ and PZ.get("satirlar"):
        P.append('<div style="font-size:16px;font-weight:700;color:#1A2233;margin:18px 0 6px;">Piyasalarda Hafta</div>')
        P.append(rakam_tablo_html(PZ["satirlar"], True))
        if H.get("piyasa_yorumu"):
            P.append(f'<div style="font-size:13.5px;color:#55627A;line-height:1.55;margin:8px 0 0;">{esc(H["piyasa_yorumu"])}</div>')
        P.append('<div style="font-size:11.5px;color:#8A93A6;margin:6px 0 0;">Cuma kapanışı; faizlerde hafta sütunu puan, diğerleri yüzde değişim. Kaynak: TradingView, TCMB EVDS, Yahoo Finance.'
                 + (" " + esc(eksik_notu(PZ)) if eksik_notu(PZ) else "") + '</div>')
    tablo = None if tablosuz else guvenli_tablo(H, veri_tablosu_html)
    if tablo:
        P.append('<div style="font-size:16px;font-weight:700;color:#1A2233;margin:18px 0 2px;">Bu Hafta Açıklanan Veriler</div>' + tablo)
        if H.get("veriler"):
            P.append(veri_html(H["veriler"], "Sayfa Sayfa Özetler", "Hafta içinde güncellenen Ekordion sayfalarının özet cümleleri — rakamlar sitedeki grafiklerle aynı"))
    elif H.get("veriler"):
        P.append(veri_html(H["veriler"], "Bu Hafta Açıklanan Veriler", "Hafta içinde güncellenen Ekordion serileri — rakamlar sitedeki grafiklerle aynı"))
    P.append(f'<div style="font-size:16px;font-weight:700;color:#1A2233;margin:18px 0 2px;">Gelecek Hafta: {esc(H["sonraki_aralik"])}</div>')
    if H.get("gelecek_hafta"):
        P.append('<ul style="margin:6px 0 10px;padding-left:20px;color:#1A2233;font-size:14px;line-height:1.6;">'
                 + "".join(f'<li style="margin-bottom:6px;">{esc(m)}</li>' for m in H["gelecek_hafta"]) + "</ul>")
    gun_onceki = None
    for o in H.get("takvim", []):
        if o["tarih"] != gun_onceki:
            d = dt.date.fromisoformat(o["tarih"])
            P.append(f'<div style="font-size:12.5px;font-weight:700;color:#B86E00;letter-spacing:.5px;text-transform:uppercase;margin:10px 0 2px;">{GUNLER[d.weekday()]} {d.day:02d}.{d.month:02d}</div>')
            gun_onceki = o["tarih"]
        P.append(takvim_satir_html(o))
    if H.get("one_cikan"):
        P.append('<div style="font-size:16px;font-weight:700;color:#1A2233;margin:20px 0 4px;">Haftanın Öne Çıkan Haberleri</div>')
        for h in H["one_cikan"][:8]:
            P.append(f'<div style="padding:8px 0;border-bottom:1px solid #EEF1F6;">'
                     f'<a href="{guvenli_link(h["link"])}" style="color:#1A2233;font-size:14.5px;font-weight:700;line-height:1.4;text-decoration:none;">{esc(h["baslik"])}</a>'
                     + (f'<div style="color:#55627A;font-size:13.5px;line-height:1.55;margin-top:3px;">{esc(h["ozet"])}</div>' if h.get("ozet") else "")
                     + f'<div style="color:#8A93A6;font-size:12px;margin-top:3px;">{esc(h["kaynak"])} · {h["gun"][8:]}.{h["gun"][5:7]} · {esc(h["kategori"])}</div></div>')
    if H.get("yabanci"):
        P.append(yabanci_html(H["yabanci"], "Haftanın Yurt Dışı Gündemi",
                              "Hafta boyunca uluslararası finans basınında en çok yankı bulan haberler",
                              dunya=H.get("dunya"), grupla=True))
    P.append(f"""</td></tr>
<tr><td align="center" style="padding:20px 28px 26px;">
  <a href="{SITE}?hafta={esc(H["hafta"])}" style="display:inline-block;background:#FF9E1B;color:#0B0E14;font-size:14px;font-weight:700;text-decoration:none;padding:11px 22px;border-radius:7px;">Haftaya Bakış'ı sitede aç →</a>
</td></tr>
<tr><td style="background:#F8F9FC;padding:16px 28px;color:#8A93A6;font-size:11.5px;line-height:1.6;">
  Başlıklar ilgili yayıncılara aittir; bağlantılar haberin kaynağına gider. Özet ve yorumlar otomatik
  üretilir — yatırım tavsiyesi değildir. Veriler ve grafikler: <a href="https://ekordion.com.tr" style="color:#8A93A6;">ekordion.com.tr</a><br>
  Bu bülteni almak istemiyorsanız bu e-postayı yanıtlayarak bildirmeniz yeterli.
</td></tr>
</table></td></tr></table></body></html>""")
    govde = "".join(P)
    if tablo and len(govde.encode("utf-8")) > GMAIL_SINIRI:
        print(f"  ~ e-posta {len(govde.encode('utf-8')) // 1024} KB: Gmail kesme sınırını aşıyor — veri tablosu çıkarıldı (tablo sitede: {VERI_OZETI})")
        return html_hafta(H, tablosuz=True)
    return govde


def metin_hafta(H):
    S = [f"EKORDION · HAFTAYA BAKIŞ — {H['aralik']}", "", H["baslik"], "", "HAFTANIN ÖZETİ"]
    S += [f"  {i}. {m}" for i, m in enumerate(H["hafta_ozeti"], 1)]
    PZ = H.get("piyasa")
    if PZ and PZ.get("satirlar"):
        S += ["", "PİYASALARDA HAFTA (son · hafta · ay · yılbaşı)"]
        for r in PZ["satirlar"]:
            faiz = r.get("tur") == "faiz"
            hafta = (trn(r["hafta_puan"], 2, True) + " p") if faiz and r.get("hafta_puan") is not None else \
                    (trn(r["hafta_pct"], 2, True) + "%" if r.get("hafta_pct") is not None else "—")
            S.append(f"  {r['ad']}: {trn(r['deger'], r.get('ondalik', 2))} {r.get('birim', '')} · {hafta} · "
                     f"{'—' if r.get('ay_pct') is None else trn(r['ay_pct'], 1, True) + '%'} · "
                     f"{'—' if r.get('ytd_pct') is None else trn(r['ytd_pct'], 1, True) + '%'}".replace("  ·", " ·"))
        if eksik_notu(PZ):
            S.append("  " + eksik_notu(PZ))
        if H.get("piyasa_yorumu"):
            S += ["", f"  {H['piyasa_yorumu']}"]
    tablo = guvenli_tablo(H, veri_tablosu_metin)
    if tablo:
        S += ["", "BU HAFTA AÇIKLANAN VERİLER (açıklanan · önceki · değişim)"] + tablo
    if H.get("veriler"):
        S += ["", "SAYFA SAYFA ÖZETLER (Ekordion)" if tablo else "BU HAFTA AÇIKLANAN VERİLER (Ekordion)"]
        for v in H["veriler"]:
            S += [f"  • {v['baslik']}: {v['ozet']}", f"    {KOK}{v['link']}"]
    S += ["", f"GELECEK HAFTA: {H['sonraki_aralik']}"]
    S += [f"  • {m}" for m in H.get("gelecek_hafta", [])]
    gun_onceki = None
    for o in H.get("takvim", []):
        if o["tarih"] != gun_onceki:
            d = dt.date.fromisoformat(o["tarih"]); S.append(f"  {GUNLER[d.weekday()]} {d.day:02d}.{d.month:02d}"); gun_onceki = o["tarih"]
        S.append(f"    {o.get('saat') or '—'} · {o['kurum']} · {o['baslik']}" + (f" — {o['donem']}" if o.get("donem") else ""))
    if H.get("one_cikan"):
        S += ["", "HAFTANIN ÖNE ÇIKAN HABERLERİ"]
        for h in H["one_cikan"][:8]:
            S += [f"  • {h['baslik']} ({h['kaynak']}, {h['gun'][8:]}.{h['gun'][5:7]})", f"    {h['link']}"]
    if H.get("yabanci"):
        S.append("")
        yabanci_metin(S, H["yabanci"], "HAFTANIN YURT DIŞI GÜNDEMİ", dunya=H.get("dunya"), grupla=True)
    S += ["", f"Sitede: {SITE}?hafta={H['hafta']}", "",
          "Özet ve yorumlar otomatik üretilir — yatırım tavsiyesi değildir.",
          "Bu bülteni almak istemiyorsanız bu e-postayı yanıtlayarak bildirmeniz yeterli."]
    return "\n".join(S)


def html_aylik(B, notu=""):
    """Bankacılık Monitörü aylık e-postası (PDF ekte); notu: alıcılara vurgulu kısa açıklama (ör. güncellenmiş sürüm)."""
    k = B["kpi"]["S"]; G = B.get("gorunum") or {}
    kutu = lambda ad, deger, alt: (f'<td style="padding:6px 6px;width:33%;vertical-align:top;"><div style="background:#F8F9FC;border-left:4px solid #1C3044;padding:10px 12px;border-radius:6px;">'
                                   f'<div style="font-size:11px;color:#8A93A6;text-transform:uppercase;letter-spacing:.4px;">{esc(ad)}</div>'
                                   f'<div style="font-size:18px;font-weight:700;color:#1A2233;margin-top:2px;">{esc(deger)}</div>'
                                   f'<div style="font-size:11.5px;color:#55627A;margin-top:2px;">{esc(alt)}</div></div></td>')
    kart = [("Toplam aktif", f"{trn(k['aktif'], 1)} trilyon ₺", f"yıllık {trn(k['g_aktif'], 1, True)}%"),
            ("TP canlı kredi büyümesi", f"{trn(k['g_canliTP'], 1)}%", f"3 aylık yıllıklandırılmış {trn(k['g3_canliTP'], 1)}%"),
            ("Toplanan fonlar", f"{trn(k['mevduat'], 1)} trilyon ₺", f"TP ağırlığı {trn(k['fonTPag'], 1)}%"),
            ("Aylık net kâr", f"{trn(k['netKar_m'], 1)} milyar ₺", f"önceki ay {trn(k['netKar_m_onceki'], 1)} · yıl içi {trn(k['netKar'], 0)}"),
            ("NPL / SYR", f"{trn(k['npl'], 2)}% / {trn(k['syr'], 1)}%", f"önceki ay {trn(k['npl_onceki'], 2)}% / {trn(k['syr_onceki'], 1)}%"),
            ("ROE / NIM", f"{trn(k['roe'], 1)}% / {trn(k['nim'], 2)}%", "12 aylık yıllıklandırılmış")]
    P = [f"""<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Bankacılık Monitörü</title></head>
<body style="margin:0;padding:0;background:#F3F5F9;">
<span style="display:none;max-height:0;overflow:hidden;opacity:0;color:#F3F5F9;">{esc(G.get("baslik", B["donem_ad"]))[:140]}</span>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#F3F5F9;">
<tr><td align="center" style="padding:24px 12px;">
<table role="presentation" width="640" cellpadding="0" cellspacing="0" style="width:100%;max-width:640px;background:#FFFFFF;border-radius:10px;overflow:hidden;font-family:Arial,Helvetica,sans-serif;">
<tr><td style="background:#1C3044;padding:22px 28px;border-bottom:4px solid #D40031;">
  <div style="color:#FFFFFF;font-size:20px;font-weight:700;letter-spacing:.2px;">Ekordion · Bankacılık Monitörü</div>
  <div style="color:#C9D3E0;font-size:13px;margin-top:5px;">{esc(B["donem_ad"])} · BDDK Aylık Bülten verileriyle yedi banka grubunun görünümü · PDF rapor ekte</div>
</td></tr>
<tr><td style="padding:24px 28px 8px;">"""]
    if notu:
        P.append(f'<div style="background:#FFF4E5;border-left:4px solid #D40031;padding:10px 14px;border-radius:6px;font-size:13.5px;color:#1A2233;line-height:1.5;margin:0 0 16px;">{esc(notu)}</div>')
    if G.get("baslik"):
        P.append(f'<div style="font-size:19px;font-weight:700;color:#1A2233;line-height:1.35;margin:0 0 12px;">{esc(G["baslik"])}</div>')
    P.append('<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr>' + "".join(kutu(*kart[i]) for i in range(3)) + "</tr><tr>" + "".join(kutu(*kart[i]) for i in range(3, 6)) + "</tr></table>")
    if G.get("maddeler"):
        P.append('<div style="font-size:16px;font-weight:700;color:#1A2233;margin:18px 0 8px;">Ayın Görünümü</div>'
                 '<ol style="margin:0 0 6px;padding-left:20px;color:#1A2233;font-size:14.5px;line-height:1.6;">'
                 + "".join(f'<li style="margin-bottom:8px;">{esc(m)}</li>' for m in G["maddeler"]) + "</ol>")
    P.append('<div style="font-size:16px;font-weight:700;color:#1A2233;margin:18px 0 8px;">Grup Karnesi (seçili göstergeler)</div>'
             '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;font-size:12.5px;">')
    gruplar = [g for g in B["gruplar"]]
    P.append('<tr><th style="text-align:left;padding:5px 4px;border-bottom:2px solid #E3E7EE;color:#8A93A6;font-size:11px;">Gösterge</th>'
             + "".join(f'<th style="text-align:right;padding:5px 4px;border-bottom:2px solid #E3E7EE;color:#8A93A6;font-size:11px;">{esc(g["kisa"])}</th>' for g in gruplar) + "</tr>")
    secili = {"g_aktif", "g_canliTP", "npl", "syr", "roe", "nim", "fonTPag", "giderGelir"}
    for r in B["karne"]:
        if r["kol"] not in secili:
            continue
        P.append(f'<tr><td style="padding:5px 4px;border-bottom:1px solid #EEF1F6;color:#1A2233;">{esc(r["ad"])}</td>'
                 + "".join(f'<td style="text-align:right;padding:5px 4px;border-bottom:1px solid #EEF1F6;color:#1A2233;{"font-weight:700;" if g["kod"] == "S" else ""}">'
                           f'{"—" if r["deger"].get(g["kod"]) is None else trn(r["deger"][g["kod"]], r["ondalik"])}</td>' for g in gruplar) + "</tr>")
    P.append("</table>")
    P.append(f"""</td></tr>
<tr><td align="center" style="padding:20px 28px 26px;">
  <a href="{KOK}bankacilik.html" style="display:inline-block;background:#D40031;color:#FFFFFF;font-size:14px;font-weight:700;text-decoration:none;padding:11px 22px;border-radius:7px;">İnteraktif paneli aç →</a>
  &nbsp; <a href="{KOK}{esc(B.get("pdf") or "bankacilik.html")}" style="display:inline-block;background:#1C3044;color:#FFFFFF;font-size:14px;font-weight:700;text-decoration:none;padding:11px 22px;border-radius:7px;">PDF raporu indir</a>
</td></tr>
<tr><td style="background:#F8F9FC;padding:16px 28px;color:#8A93A6;font-size:11.5px;line-height:1.6;">
  Kaynak: BDDK Aylık Bülten. Yorumlar otomatik üretilir; bilgilendirme amaçlıdır, yatırım tavsiyesi değildir. Veriler ve grafikler:
  <a href="https://ekordion.com.tr" style="color:#8A93A6;">ekordion.com.tr</a><br>
  Bu bülteni almak istemiyorsanız bu e-postayı yanıtlayarak bildirmeniz yeterli.
</td></tr>
</table></td></tr></table></body></html>""")
    return "".join(P)


def metin_aylik(B, notu=""):
    k = B["kpi"]["S"]; G = B.get("gorunum") or {}
    S = [f"EKORDION · BANKACILIK MONİTÖRÜ — {B['donem_ad']}", ""]
    if notu:
        S += [f"NOT: {notu}", ""]
    if G.get("baslik"):
        S += [G["baslik"], ""]
    S += [f"Toplam aktif: {trn(k['aktif'], 1)} trilyon TL (yıllık {trn(k['g_aktif'], 1, True)}%)",
          f"TP canlı kredi büyümesi: {trn(k['g_canliTP'], 1)}% (3 aylık yıllıklandırılmış {trn(k['g3_canliTP'], 1)}%)",
          f"Toplanan fonlar: {trn(k['mevduat'], 1)} trilyon TL (TP ağırlığı {trn(k['fonTPag'], 1)}%)",
          f"Aylık net kâr: {trn(k['netKar_m'], 1)} milyar TL (önceki ay {trn(k['netKar_m_onceki'], 1)})",
          f"NPL {trn(k['npl'], 2)}% · SYR {trn(k['syr'], 1)}% · ROE {trn(k['roe'], 1)}% · NIM {trn(k['nim'], 2)}%", ""]
    if G.get("maddeler"):
        S += ["AYIN GÖRÜNÜMÜ"] + [f"  {i}. {m}" for i, m in enumerate(G["maddeler"], 1)] + [""]
    S += [f"İnteraktif panel: {KOK}bankacilik.html", f"PDF: {KOK}{B.get('pdf') or ''}", "",
          "Kaynak: BDDK Aylık Bülten. Yorumlar otomatik üretilir — yatırım tavsiyesi değildir.",
          "Bu bülteni almak istemiyorsanız bu e-postayı yanıtlayarak bildirmeniz yeterli."]
    return "\n".join(S)


sys.path.insert(0, str(Path(__file__).resolve().parent))
import aboneler as AB        # noqa: E402  (sabit liste + siteden abone olanlar)
# Resend adresi yalnız yerel sınamada (127.0.0.1'deki sahte sunucu) değiştirilebilir; başka hiçbir adrese anahtar gönderilmez.
RESEND = os.environ.get("RESEND_URL", "").strip() if re.fullmatch(r"http://127\.0\.0\.1:\d+", os.environ.get("RESEND_URL", "").strip()) else "https://api.resend.com"


def alicilari_oku():
    ham = [x.strip() for x in re.split(r"[,;\s]+", os.environ.get("BULTEN_ALICILAR", "")) if x.strip()]
    return ham


ADRES_DESENI = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(\.[A-Za-z0-9\-]+)+$")


def denetle():
    """Secret'lardaki alıcı listesini göndermeden denetler. Adresler ASLA yazdırılmaz — yalnız sıra
    numarası ve sayılar. Sonuç ayrıca GitHub 'notice' ek açıklaması olarak da verilir."""
    ham = alicilari_oku()
    gecerli = [x for x in ham if ADRES_DESENI.match(x)]
    hatali = [i for i, x in enumerate(ham, 1) if not ADRES_DESENI.match(x)]
    yinelenen = len(gecerli) - len({x.lower() for x in gecerli})
    yanit = os.environ.get("BULTEN_YANIT", "").strip()
    satirlar = [
        f"alıcı listesi: {len(ham)} öğe · biçimce geçerli {len(gecerli)} · hatalı {len(hatali)}"
        + (f" (sıra: {', '.join(map(str, hatali))})" if hatali else "") + f" · yinelenen {yinelenen}",
        "yanıt adresi (BULTEN_YANIT): " + ("tanımlı, biçimi geçerli" if ADRES_DESENI.match(yanit)
                                          else "tanımlı ama biçimi HATALI" if yanit else "tanımlı değil"),
        "Resend anahtarı (RESEND_API_KEY): " + ("tanımlı" if os.environ.get("RESEND_API_KEY", "").strip() else "TANIMLI DEĞİL"),
        "abone listesi: " + AB.ozet(AB.alicilar()[1]),
    ]
    for t in satirlar:
        print(t)
    print("::notice title=Bülten listesi::" + " | ".join(satirlar))
    if hatali or not gecerli:
        sys.exit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mod", choices=["test", "evet"], default="test")
    ap.add_argument("--tur", choices=["gunluk", "haftalik", "aylik"], default="gunluk", help="günlük gündem, Pazar 'Haftaya Bakış' veya aylık Bankacılık Monitörü")
    ap.add_argument("--hafta", help="haftalık bülten için ISO hafta (ör. 2026-W39); varsayılan: içinde bulunulan hafta")
    ap.add_argument("--gun", default=dt.datetime.now(TR).strftime("%Y-%m-%d"))
    ap.add_argument("--kuru", metavar="DOSYA", help="göndermeden HTML önizlemeyi bu dosyaya yaz")
    ap.add_argument("--denetle", action="store_true", help="göndermeden alıcı listesini denetle")
    a = ap.parse_args()
    if a.denetle:
        denetle()
        return

    ekler = []
    if a.tur == "aylik":
        fp = BASE / "site" / "data" / "bankacilik.json"
        if not fp.exists():
            print("Bülten atlandı: bankacilik.json yok (bddk aylik/update.py çalışmamış).")
            return
        B = json.loads(fp.read_text(encoding="utf-8"))
        notu = os.environ.get("BULTEN_NOT", "").strip()
        kimlik = "bankacilik-" + B["donem"]
        govde, duz = html_aylik(B, notu), metin_aylik(B, notu)
        konu = f"Bankacılık Monitörü · {B['donem_ad']}" + (" · güncellenmiş rapor" if notu else "")
        pdf = BASE / "site" / (B.get("pdf") or "")
        if B.get("pdf") and pdf.exists() and pdf.stat().st_size < 20_000_000:
            veri = pdf.read_bytes()
            kimlik += "-" + hashlib.sha256(veri).hexdigest()[:8]   # PDF değiştiyse yeni anahtar → güncellenmiş sürüm tekrar gönderilebilir
            ekler = [{"filename": f"Bankacilik_Monitoru_{B['donem']}.pdf",
                      "content": base64.b64encode(veri).decode("ascii")}]
    elif a.tur == "haftalik":
        yil, w, _ = dt.datetime.now(TR).date().isocalendar()
        kimlik = a.hafta or f"{yil}-W{w:02d}"
        fp = HABER_DIR / f"hafta-{kimlik}.json"
        if not fp.exists():
            print(f"Bülten atlandı: {kimlik} için Haftaya Bakış verisi yok (hafta_ozeti.py çalışmamış).")
            return
        H = json.loads(fp.read_text(encoding="utf-8"))
        govde, duz = html_hafta(H), metin_hafta(H)
        konu = f"Haftaya Bakış · {H['aralik']}"
    else:
        kimlik = a.gun
        fp = HABER_DIR / f"{a.gun}.json"
        if not fp.exists():
            print(f"Bülten atlandı: {a.gun} için gündem verisi yok.")
            return
        D = json.loads(fp.read_text(encoding="utf-8"))
        govde, duz = html_yap(D), metin_yap(D)
        konu = f"Finans Gündemi · {tarih_yazi(a.gun)}"

    if a.kuru:
        Path(a.kuru).write_text(govde, encoding="utf-8")
        print(f"Önizleme yazıldı: {a.kuru} ({len(govde) // 1024} KB) · konu: {konu}")
        return

    anahtar = os.environ.get("RESEND_API_KEY", "").strip()
    alicilar, bilgi = AB.alicilar() if anahtar else ([], {})       # [(adres, çıkış anahtarı | None)]: sabit liste + onaylı aboneler
    if not anahtar or not alicilar:
        print("Bülten atlandı: RESEND_API_KEY ve/veya BULTEN_ALICILAR tanımlı değil.")
        return
    toplam = len(alicilar)
    if a.mod == "test":
        alicilar = alicilar[:1]
    gonderen = os.environ.get("BULTEN_GONDEREN", "").strip() or "Ekordion Gündem <bulten@ekordion.com.tr>"
    yanit = os.environ.get("BULTEN_YANIT", "").strip()

    print(f"Bülten gönderiliyor — mod: {a.mod} · gönderilecek alıcı: {len(alicilar)} (listede {toplam}) · {AB.ozet(bilgi)} · konu: {konu}")
    tamam = atlanan = hata = kota = 0
    for i, (alici, cikis) in enumerate(alicilar, 1):
        g, d, basliklar = AB.kisisellestir(govde, duz, cikis)     # aboneye kendi "abonelikten çık" bağlantısı
        yuk = {"from": gonderen, "to": [alici], "subject": konu, "html": g, "text": d}
        if basliklar:
            yuk["headers"] = basliklar
        if ekler:
            yuk["attachments"] = ekler
        if yanit:
            yuk["reply_to"] = yanit
        iz = hashlib.sha256(f"{kimlik}|{a.mod}|{alici.lower()}".encode()).hexdigest()[:32]
        try:
            r = requests.post(f"{RESEND}/emails", json=yuk, timeout=30,
                              headers={"Authorization": f"Bearer {anahtar}",
                                       "Idempotency-Key": f"gundem-{kimlik}-{iz}"})
            if r.status_code in (200, 201):
                tamam += 1
                print(f"  ✓ alıcı {i}: gönderildi")
            elif r.status_code == 409:
                atlanan += 1
                print(f"  ~ alıcı {i}: bugün zaten gönderilmiş (yinelenen istek atlandı)")
            else:
                hata += 1
                try:
                    tur = r.json().get("name") or r.json().get("error") or ""
                except Exception:
                    tur = ""
                kota += "quota" in str(tur)                     # e-posta servisinin günlük / aylık payı doldu
                print(f"  ✗ alıcı {i}: HTTP {r.status_code} {str(tur)[:60]}")   # yanıt gövdesi adres içerebilir: yazdırma
        except requests.RequestException as e:
            hata += 1
            print(f"  ✗ alıcı {i}: bağlantı hatası ({type(e).__name__})")
        time.sleep(0.6)   # Resend oran sınırı (saniyede ~2 istek)
    print(f"Bitti: {tamam} gönderildi · {atlanan} yinelenen atlandı · {hata} hata")
    if kota:
        print(f"::warning::E-posta servisinin payı doldu: {kota} alıcıya gönderilemedi (ücretsiz plan günde 100 e-posta).")
    if a.mod == "evet" and a.tur == "gunluk" and AB.durum_yaz(bilgi, kota):
        print("  abone sayıları güncellendi (haberler/abone_durum.json)")
    if hata and not tamam and not atlanan:
        sys.exit(1)


if __name__ == "__main__":
    main()
