#!/usr/bin/env python3
"""Çekilen TL + USD dosya çiftinin kısa özeti (deneme koşusunda bulut çekimini yerel çekimle karşılaştırmak için).
  python3 "bddk haftalik/parmak_izi.py" [klasör]     varsayılan klasör: bddk veri çekme
Çıktı tek satır: son hafta · hafta sayısı · TL÷USD oranı · bütün sayısal hücrelerin toplamı (TL, USD)."""
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KOK))
import bddk_analiz as ba      # noqa: E402
import pandas as pd           # noqa: E402


def toplam(dosya):
    t = 0.0
    for df in pd.read_excel(dosya, sheet_name=None, header=None).values():
        t += float(df.apply(pd.to_numeric, errors="coerce").sum().sum())
    return t


def main():
    kl = Path(sys.argv[1]) if len(sys.argv) > 1 else KOK / "bddk veri çekme"
    en = lambda pb: sorted(kl.glob(f"bddk_krediler_{pb}_*.xls*"), key=lambda p: p.stat().st_mtime)[-1]
    tl, usd = en("TL"), en("USD")
    o = ba.dogrula(ba._parse_blocks(tl), ba._parse_blocks(usd))
    print(f"son hafta {o['son'].strftime('%d.%m.%Y')} · {o['hafta']} hafta · TL÷USD {o['kur']:.4f} · toplam TL {toplam(tl):.1f} · USD {toplam(usd):.1f}")


if __name__ == "__main__":
    main()
