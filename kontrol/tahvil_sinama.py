#!/usr/bin/env python3
"""Tahvil Hesaplama (site/hesap-tahvil.html) çekirdek hesabının sınaması.

Sayfadaki hesap çekirdeğini (TahvilHesap) Node ile çalıştırır ve Hazine'nin ihale sonuçlarıyla karşılaştırır:
  • her sabit kuponlu ve kuponsuz ihalede, açıklanan dönem faizinden hesaplanan fiyat açıklanan ortalama fiyatı tutuyor mu,
  • açıklanan fiyattan hesaplanan bileşik faiz ve dönem faizi açıklananla aynı mı,
  • temiz fiyat + işlemiş faiz = kirli fiyat; fiyat → getiri → fiyat aynı sayıya dönüyor mu.
Fark, ihale faizinin iki haneye yuvarlanmasından ileri gelir (fiyatta en çok ~0,07; faizde ~0,006 puan).

Hesap makinesinin formüllerine dokunulduğunda çalıştırılır:   python3 kontrol/tahvil_sinama.py
Gerekenler: node, pandas, openpyxl ve yerelde "hazine ihale /hazine_ihale_verileri.xlsx".
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))

JS = r"""
const fs = require("fs");
const html = fs.readFileSync(process.argv[2], "utf8");
const a = html.indexOf("const TahvilHesap = (function () {"), b = html.indexOf("window.TahvilHesap = TahvilHesap;");
if (a < 0 || b < 0) { console.log("HATA: sayfada TahvilHesap çekirdeği bulunamadı"); process.exit(2); }
const T = new Function(html.slice(a, b) + "; return TahvilHesap;")();
const ornek = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
let enF = 0, enG = 0, enD = 0, hata = 0, say = { kuponlu: 0, kuponsuz: 0 };
for (const o of ornek) {
  const k = { tur: o.tur, valor: o.valor, itfa: o.itfa, kupon: o.kupon, dgs: 182, ygs: o.tur === "kuponsuz" ? 364 : 365 };
  try {
    const d = T.durum(k);
    const yb = (o.tur === "kuponsuz" || d.N === 1) ? Math.pow(1 + o.donem / 100, d.ygs / d.vkg) - 1 : Math.pow(1 + o.donem / 100, 2) - 1;
    const h = T.hesapla(k, "bilesik", yb * 100), g = T.hesapla(k, "kirli", o.fiyat);
    enF = Math.max(enF, Math.abs(h.kirli - o.fiyat)); enG = Math.max(enG, Math.abs(g.yb * 100 - o.bilesik)); enD = Math.max(enD, Math.abs(g.donem * 100 - o.donem));
    say[o.tur]++;
    if (Math.abs(g.temiz + g.islemis - g.kirli) > 1e-9 || Math.abs(T.fiyat(d, g.yb) - o.fiyat) > 1e-7) hata++;
  } catch (e) { hata++; console.log("  hata:", o.valor, o.itfa, e.message); }
}
// Süre: sayısal türevle bulunan Macaulay süresi kapalı formülle aynı mı
const k = { tur: "kuponlu", valor: "2026-11-11", itfa: "2031-04-16", kupon: 16.63, dgs: 182 };
const h = T.hesapla(k, "bilesik", 39.07), d = h.d;
let pay = 0;
for (let i = 0; i < d.N; i++) { const t = (d.kgs / d.dgs + i) / d.M, cf = d.c + (i === d.N - 1 ? 100 : 0); pay += t * cf / Math.pow(1 + h.donem, d.kgs / d.dgs + i); }
const macFark = Math.abs(pay / h.kirli - h.macaulay);
// Taşıma: getiri değişmezse 30 günlük getiri (1 + y)^(30/364) − 1 olmalı
const t = T.tasima(k, h.yb, 30, 0.38, h.yb), tasFark = Math.abs(t.getiri - (Math.pow(1 + h.yb, 30 / 364) - 1));
// Bireysel yatırımcı: stopaj sonrası net getiri ve mevduat karşılığı (beklenen değerleri Python ayrıca hesaplar)
const vergi = JSON.parse(fs.readFileSync(process.argv[4], "utf8")).map(o => {
  const n = T.netVade(o.k, o.yb, o.s);
  return { p0: n.p0, brut: n.brut, stopaj: n.stopaj, net: n.net, ybNet: n.ybNet, ybBrut: n.ybBrut, mk: T.mevduatKarsiligi(n.ybNet, o.mgun, o.sm) };
});
console.log(JSON.stringify({ say, enF, enG, enD, hata, macFark, tasFark, ornekFiyat: h.kirli, vergi }));
"""


def vergi_beklenen(k, yb, s, mgun, sm):
    """Sayfadaki netVade + mevduatKarsiligi'nin bağımsız (Python) karşılığı — aynı kurallar, ayrı kod."""
    import datetime as dt
    valor, itfa = dt.date.fromisoformat(k["valor"]), dt.date.fromisoformat(k["itfa"])
    vkg = (itfa - valor).days
    if k["tur"] == "kuponsuz":
        p0 = 100 / (1 + yb) ** (vkg / k.get("ygs", 365))
        akis = [(vkg, 100.0, max(0.0, 100 - p0) * s)]
    else:
        dgs, c = k["dgs"], k["kupon"]
        n = -(-vkg // dgs)
        kgs = vkg - (n - 1) * dgs
        isl = c * (dgs - kgs) / dgs
        if n == 1:
            p0 = (100 + c) / (1 + yb) ** (vkg / 365)
        else:
            v = 1 / (1 + yb) ** (1 / round(364 / dgs))
            p0 = sum(c * v ** (kgs / dgs + i) for i in range(n)) + 100 * v ** (kgs / dgs + n - 1)
        temiz = p0 - isl
        akis = []
        for i in range(n):
            matrah = max(0.0, c - (isl if i == 0 else 0)) + (max(0.0, 100 - temiz) if i == n - 1 else 0)
            akis.append((kgs + i * dgs, c + (100 if i == n - 1 else 0), matrah * s))

    def ic(tutarlar):
        a, b = -0.95, 60.0
        for _ in range(300):
            m = (a + b) / 2
            if sum(t / (1 + m) ** (g / 365) for g, t in tutarlar) > p0:
                a = m
            else:
                b = m
        return (a + b) / 2
    net = [(g, br - st) for g, br, st in akis]
    y_net = ic(net)
    return {"p0": p0, "brut": sum(a[1] for a in akis), "stopaj": sum(a[2] for a in akis), "net": sum(t for _, t in net), "ybNet": y_net,
            "ybBrut": ic([(g, br) for g, br, _ in akis]), "mk": ((1 + y_net) ** (mgun / 365) - 1) * 365 / mgun / (1 - sm)}


VERGI_ORNEK = [   # (kıymet, bileşik getiri, tahvil stopajı, mevduat vadesi, mevduat stopajı)
    ({"tur": "kuponsuz", "valor": "2026-08-12", "itfa": "2027-02-10", "kupon": 0, "dgs": 182, "ygs": 365}, 0.4113, 0.0, 181, 0.175),
    ({"tur": "kuponsuz", "valor": "2026-08-12", "itfa": "2027-02-10", "kupon": 0, "dgs": 182, "ygs": 365}, 0.4113, 0.10, 92, 0.175),
    ({"tur": "kuponlu", "valor": "2026-11-29", "itfa": "2028-09-13", "kupon": 18.0, "dgs": 182}, 0.3951, 0.0, 367, 0.10),
    ({"tur": "kuponlu", "valor": "2026-11-29", "itfa": "2028-09-13", "kupon": 18.0, "dgs": 182}, 0.3951, 0.10, 365, 0.15),
    ({"tur": "kuponlu", "valor": "2026-11-11", "itfa": "2031-04-16", "kupon": 16.63, "dgs": 182}, 0.3907, 0.10, 32, 0.175),
    ({"tur": "kuponlu", "valor": "2027-02-01", "itfa": "2027-03-17", "kupon": 20.0, "dgs": 182}, 0.40, 0.10, 44, 0.175),   # son kupon dönemi
]


def main():
    import pandas as pd
    import site_export as s
    fp, df = s._hazine_yukle()
    G = "Genel Bilgiler / "
    df["itfa"] = s._hazine_tarih(df[G + "İtfa Tarihi"])
    P, RD, RB, KUP = "Fiyat / İhraç Birim Fiyatı (Ort.)", "Kabul Edilen Faiz (%) / Ort. Dönem (Basit)", "Kabul Edilen Faiz (%) / Ort. Yıllık Bileşik", G + "Kupon Oranı (%)"
    for c in (P, RD, RB, KUP):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    tur = df[G + "Senet Türü"].astype(str)
    ornek = []
    for _, r in df[(tur.str.contains("Sabit Faizli Kuponlu") | tur.str.contains("Kuponsuz")) & df[P].notna() & df[RD].notna() & df[RB].notna()].iterrows():
        kuponlu = "Kuponlu" in r[G + "Senet Türü"]
        if kuponlu and pd.isna(r[KUP]):
            continue
        ornek.append({"tur": "kuponlu" if kuponlu else "kuponsuz", "valor": r[G + "Valör Tarihi"].strftime("%Y-%m-%d"), "itfa": r["itfa"].strftime("%Y-%m-%d"),
                      "kupon": float(r[KUP]) if kuponlu else 0, "donem": float(r[RD]), "bilesik": float(r[RB]), "fiyat": float(r[P])})
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "ornek.json").write_text(json.dumps(ornek), encoding="utf-8")
        (Path(tmp) / "sinama.js").write_text(JS, encoding="utf-8")
        (Path(tmp) / "vergi.json").write_text(json.dumps([{"k": k, "yb": yb, "s": st, "mgun": mg, "sm": sm} for k, yb, st, mg, sm in VERGI_ORNEK]), encoding="utf-8")
        r = subprocess.run(["node", str(Path(tmp) / "sinama.js"), str(BASE / "site" / "hesap-tahvil.html"), str(Path(tmp) / "ornek.json"), str(Path(tmp) / "vergi.json")],
                           capture_output=True, text=True, timeout=120)
    satirlar = (r.stdout or "").strip().splitlines()
    if r.returncode != 0 or not satirlar:
        print("SINAMA ÇALIŞMADI:", (r.stdout + r.stderr).strip()[:400])
        return 2
    for x in satirlar[:-1]:
        print(x)
    v = json.loads(satirlar[-1])
    print(f"örnek: {v['say']['kuponlu']} kuponlu + {v['say']['kuponsuz']} kuponsuz ihale")
    print(f"  fiyat farkı en çok {v['enF']:.4f} · bileşik faiz farkı en çok {v['enG']:.4f} puan · dönem faizi farkı en çok {v['enD']:.4f} puan")
    print(f"  iç tutarlılık hatası {v['hata']} · Macaulay kapalı formül farkı {v['macFark']:.2e} · taşıma farkı {v['tasFark']:.2e}")
    # Vergi sonrası net getiri ve mevduat karşılığı: sayfa (JS) ile bağımsız Python hesabı aynı sonucu vermeli
    en_vergi = 0.0
    for (k, yb, st, mg, sm), js in zip(VERGI_ORNEK, v["vergi"]):
        bek = vergi_beklenen(k, yb, st, mg, sm)
        fark = max(abs(js[a] - bek[a]) for a in bek)
        en_vergi = max(en_vergi, fark)
        print(f"  vergi örneği {k['tur']:8s} stopaj %{st * 100:4.1f}: fiyat {js['p0']:.4f} · stopaj {js['stopaj']:.4f} · net getiri %{js['ybNet'] * 100:.3f} · "
              f"{mg} günlük mevduat karşılığı %{js['mk'] * 100:.3f} · fark {fark:.1e}")
    gecti = (v["enF"] < 0.10 and v["enG"] < 0.02 and v["enD"] < 0.02 and v["hata"] == 0 and v["macFark"] < 1e-4 and v["tasFark"] < 1e-9
             and sum(v["say"].values()) > 300 and len(v["vergi"]) == len(VERGI_ORNEK) and en_vergi < 1e-8)
    print("SONUÇ:", "GEÇTİ" if gecti else "KALDI")
    return 0 if gecti else 1


if __name__ == "__main__":
    sys.exit(main())
