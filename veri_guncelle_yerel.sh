#!/bin/zsh
# Toplu yerel veri güncelleme — bulut workflow'unun (veri-guncelle.yml) yerel eşi.
# Buluttaki "Verileri çek" adımıyla AYNI betikleri çalıştırır: liste tek yerde, veri_cek.py içindedir (05.12.2026;
# eskiden burada ve workflow'da iki ayrı kopya elle eş tutuluyordu). Sonra site paketlerini üretir, commit + push eder
# (push, sitenin yeniden yayınını da tetikler). BDDK hariç (bddk_otomatik.sh).
# Çekilemeyen modül ve üretilemeyen paket site/data/kosu.json'a yazılır (sabah kontrolcüsü okur).
#
# Burada ÇALIŞMAYANLAR ve nedeni:
#   - Düzenleme çizelgesi ve PPK metni: yalnız bulutta (Claude API anahtarı ister).
#   - Ekonomik takvim ve gündem (haberler): bülten iş akışının (gundem.yml) işidir. Bu betikte dururlarken yerelde,
#     Claude anahtarı olmadan çalışan haber_topla.py o günün yapay zekâ seçkili gündem sayfasını kural tabanlı
#     sürümle ezebiliyor ve ertesi sabahın "yeni açıklanan veriler" karşılaştırmasını bozabiliyordu; 04.12.2026'da çıkarıldı.
#
# Kullanım:  zsh veri_guncelle_yerel.sh
# Detay log: ~/Library/Logs/ekordion-veri-detay.log
set -u
REPO="/Users/sadettin/cowork/ekonomik veriler dashboard"
PY="/opt/anaconda3/bin/python3"
LOG="$HOME/Library/Logs/ekordion-veri-detay.log"
: > "$LOG"

cd "$REPO" || exit 1
export EVDS_API_KEY=$("$PY" -c "import tomllib;print(tomllib.load(open('.streamlit/secrets.toml','rb'))['EVDS_API_KEY'])")
export TCMB_API_KEY="$EVDS_API_KEY"

echo "[$(date '+%d.%m.%Y %H:%M:%S')] Toplu güncelleme başladı"

# Yayındaki son sürümün üstüne çalış: eskiden önce üretilip sonra çekildiği için, arada bulut koşusu commit atmışsa
# site/data/home.json çakışıyor ve gönderim başarısız oluyordu.
if [ -z "$(git status --porcelain --untracked-files=no)" ]; then
  git pull --rebase -q origin main >> "$LOG" 2>&1 || { git rebase --abort >> "$LOG" 2>&1; echo "UYARI: depo güncellenemedi (git pull) — eldeki sürümle devam"; }
else
  echo "UYARI: depoda kaydedilmemiş değişiklik var — git pull atlandı"
fi

# Modül çıktıları günlük dosyasına gider; ekrana OK / FAIL satırları ve özet yazılır
"$PY" veri_cek.py --gunluk "$LOG"

# Bir paket üretilemezse önceki dosyası yerinde kalır, öbürleri yayımlanır (hangi paket: günlükte "✗" satırı ve kosu.json)
if "$PY" site_export.py >> "$LOG" 2>&1; then
  echo "OK: site_export"
else
  echo "FAIL: site_export — bazı paketler üretilemedi, o sayfalar önceki hâliyle kalıyor:"
  grep "✗" "$LOG" | tail -5
fi

git add "tcmb haftalık stok/output" "net rezerv" "enflasyon" "kredi mevduat" \
        "yabanci para hareketi" "cari acik" "butce" "hazine nakit" \
        "hazine ihale " "tcmb dogrudan alım" "tcmb faiz" "ic borc" "reel ekonomi" dunya/dunya.json makro/makro.json \
        ost/hazine_egri.json dolarizasyon carry site 2>> "$LOG"   # liste kontrol/veri_gonder.sh ile eş (01.01.2027: reel, dunya, makro her koşuda dışarıda kalıyordu)
if git diff --cached --quiet; then
  echo "Yeni veri yok — commit atlandı."
else
  git commit -q -m "Toplu veri güncelleme (yerel, $(date '+%d.%m.%Y %H:%M'))" >> "$LOG" 2>&1
  # Dayanıklı yayın: pull çakışırsa rebase'i iptal et (repo asla yarım kalmasın), 3 kez dene
  PUSH_OK=""
  for i in 1 2 3; do
    if ! git pull --rebase -q origin main >> "$LOG" 2>&1; then
      git rebase --abort >> "$LOG" 2>&1
    fi
    if GIT_TERMINAL_PROMPT=0 git push -q origin main >> "$LOG" 2>&1; then
      PUSH_OK=1; break
    fi
    sleep 20
  done
  [ -n "$PUSH_OK" ] && echo "PUSH: tamam" || echo "PUSH: BAŞARISIZ"
fi
echo "[$(date '+%d.%m.%Y %H:%M:%S')] SONUC — ayrıntı: $LOG · durum kaydı: $("$PY" kontrol/kosu_durumu.py | tr '\n' ' ')"
