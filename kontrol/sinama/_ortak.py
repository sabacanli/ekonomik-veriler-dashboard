"""Sınama takımlarının ortak başlangıcı: depo kökü (KOK), kayıt klasörü (KAYIT) ve doğrudan çalıştırma koruması.

Takımlar kontrol/sina.py tarafından DONDURULMUŞ ağaçta çalıştırılır (neden: o dosyanın başı). Bir takım doğrudan
çağrılırsa (python3 kontrol/sinama/faiz_sinama.py) canlı veriye bakmasın diye iş kontrol/sina.py'ye devredilir.
Bilerek canlı depoda çalıştırmak için (çekim kaydı yenilerken): EKORDION_SINAMA=1 python3 kontrol/sinama/<ad>_sinama.py
"""
import os
import subprocess
import sys
from pathlib import Path

BURASI = Path(__file__).resolve().parent
KOK = BURASI.parents[1]
KAYIT = BURASI / "veri"          # çekim kayıtları ve öbür sabit girdiler

if os.environ.get("EKORDION_SINAMA") != "1":
    ad = Path(sys.argv[0]).stem
    sys.exit(subprocess.call([sys.executable, str(KOK / "kontrol" / "sina.py"), "--ayrinti", ad]))
