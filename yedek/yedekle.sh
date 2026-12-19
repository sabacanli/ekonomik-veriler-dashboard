#!/bin/zsh
# ekordion yedeği — GitHub'da OLMAYAN dosyaları (ve deponun tam bir kopyasını) iCloud Drive'a kopyalar.
#
# Neden var (19.12.2026): sitenin kodu ve verisi GitHub'da + bu bilgisayarda duruyor; ama banka veritabanı, KAP'tan indirilen
# rapor PDF'leri (~2 GB), Hazine strateji PDF'leri, podcast betikleri ve Claude'un bellek notları yalnız bu bilgisayardaydı
# (Time Machine kurulu değil). Bilgisayar bozulur/çalınırsa ya da GitHub hesabı ele geçirilirse üçüncü bir kopya olsun.
#
# Zamanlama: Claude zamanlanmış görevi "ekordion-yedek" (Pazartesi 10:15, yerel) bu betiği --simdi ile çalıştırır.
# launchd ile ÇALIŞMAZ: macOS arka plan işlerinin iCloud Drive klasörüne yazmasına izin vermiyor ("Operation not permitted",
# 19.12.2026'da denendi); Claude uygulamasının bu izni var. --simdi verilmezse son başarılı yedekten 7 gün geçmeden çıkar.
#   zsh yedek/yedekle.sh --simdi
#
# Yedeğe GİRMEYENLER (bilerek): anahtar dosyaları (.streamlit/secrets.toml, .dev.vars, podcast/yukle/istemci.json,
# .youtube_izin.json, .claude/settings.local.json) ve "gs not" klasörü (banka içerikleri yalnız orada durur).
# Yeniden indirilebilenler de girmez: duzenleme/onbellek/ham, site/data/fon, podcast ses/video dosyaları (YouTube'da).
#
# Hedef: iCloud Drive/ekordion-yedek  ·  durum: yedek/durum.json (sabah kontrolü 10 günden eski yedeği söyler)
set -u
REPO="/Users/sadettin/cowork/ekonomik veriler dashboard"
HEDEF="$HOME/Library/Mobile Documents/com~apple~CloudDocs/ekordion-yedek"
BANKA="$(ls -d "$HOME"/cowork/*/banka_dashboard 2>/dev/null | head -1)"
BELLEK="$HOME/.claude/projects/-Users-sadettin-cowork-ekonomik-veriler-dashboard/memory"
DURUM="$REPO/yedek/durum.json"
PY="/opt/anaconda3/bin/python3"
ARALIK_GUN=7
DB_SAKLA=6          # tarihli banka veritabanı kopyalarından kaç tanesi tutulur

log() { echo "[$(date '+%d.%m.%Y %H:%M:%S')] $1"; }

cd "$REPO" || { log "HATA: repo klasörü bulunamadı"; exit 1; }

if [ "${1:-}" != "--simdi" ] && [ -f "$DURUM" ]; then
  GECEN=$("$PY" -c "
import json,datetime as d
try:
    t=d.datetime.fromisoformat(json.load(open('$DURUM'))['son_basari']); print((d.datetime.now()-t).days)
except Exception: print(999)")
  [ "$GECEN" -lt "$ARALIK_GUN" ] && exit 0
fi

[ -d "$HOME/Library/Mobile Documents/com~apple~CloudDocs" ] || { log "HATA: iCloud Drive klasörü yok/erişilemiyor"; exit 1; }
mkdir -p "$HEDEF" || { log "HATA: hedef klasör açılamadı (iCloud Drive erişim izni?)"; exit 1; }
log "Yedek başladı"
HATA=0
kopya() {   # kopya <kaynak> <hedef alt klasör> [rsync seçenekleri…]
  local kaynak="$1" alt="$2"; shift 2
  [ -e "$kaynak" ] || { log "UYARI: kaynak yok, atlandı: $kaynak"; HATA=1; return; }
  mkdir -p "$HEDEF/$alt"
  rsync -a --exclude '__pycache__' --exclude '.DS_Store' --exclude '*.pyc' --exclude 'settings.local.json' --exclude 'secrets.toml' --exclude '.dev.vars' --exclude '.env*' "$@" "$kaynak" "$HEDEF/$alt/" \
    || { log "HATA: kopyalanamadı: $kaynak"; HATA=1; }
}

# 1) Deponun tamamı, tüm geçmişiyle tek dosya (geri kurma: git clone depo.bundle ekordion)
git bundle create "$HEDEF/depo.bundle.yeni" --all >/dev/null 2>&1 && git bundle verify "$HEDEF/depo.bundle.yeni" >/dev/null 2>&1 \
  && mv -f "$HEDEF/depo.bundle.yeni" "$HEDEF/depo.bundle" || { log "HATA: depo paketi üretilemedi"; rm -f "$HEDEF/depo.bundle.yeni"; HATA=1; }

# 2) Banka analiz klasörünün tamamı: uygulama, veritabanı, KAP'tan indirilen rapor PDF'leri (PDF_ISLENDI, ~2 GB)
if [ -n "$BANKA" ] && [ -f "$BANKA/data/banka.db" ]; then
  kopya "$(dirname "$BANKA")/" "banka_analiz" --exclude 'secrets.toml'
  # veritabanının tarihli, tutarlı kopyası (bozulma bir sonraki yedeğe taşınırsa eskisine dönülebilsin)
  mkdir -p "$HEDEF/banka_db"
  DB="$HEDEF/banka_db/banka_$(date +%Y%m%d).db"
  rm -f "$DB"
  if sqlite3 "$BANKA/data/banka.db" ".backup '$DB'" && [ "$(sqlite3 "$DB" 'PRAGMA integrity_check;' 2>/dev/null)" = "ok" ]; then
    ls -t "$HEDEF"/banka_db/banka_*.db | tail -n +$((DB_SAKLA + 1)) | while read -r eski; do rm -f "$eski"; done
  else
    log "HATA: banka veritabanı kopyalanamadı ya da bütünlük denetiminden geçmedi"; rm -f "$DB"; HATA=1
  fi
else
  log "UYARI: banka_dashboard/data/banka.db bulunamadı"; HATA=1
fi

# 3) Depoda izlenmeyen, yeniden üretmesi zahmetli dosyalar
kopya "$REPO/hazine ihale /borclanma programi/pdf/" "depo_disi/hazine_strateji_pdf"
kopya "$REPO/duzenleme/onbellek/metin/" "depo_disi/duzenleme_metin"
kopya "$REPO/bddk veri çekme/" "depo_disi/bddk_veri_cekme" --exclude 'venv' --exclude '.venv'
kopya "$REPO/podcast/" "depo_disi/podcast" --exclude 'istemci.json' --exclude '.youtube_izin.json' \
  --exclude '*.wav' --exclude '*.mp4' --exclude '*.m4a' --exclude '*.mp3'

# 4) Claude'un bellek notları, zamanlanmış görev tanımları, zamanlayıcılar
kopya "$BELLEK/" "claude/bellek"
kopya "$HOME/.claude/scheduled-tasks/" "claude/zamanlanmis_gorevler"
mkdir -p "$HEDEF/zamanlayicilar"
cp -f "$HOME"/Library/LaunchAgents/com.ekordion.*.plist "$HEDEF/zamanlayicilar/" 2>/dev/null

# 5) Acil durum planı (telefondan da açılabilsin)
[ -f "$REPO/yedek/acil-durum-plani.pdf" ] && cp -f "$REPO/yedek/acil-durum-plani.pdf" "$HEDEF/"

BOYUT=$(du -sm "$HEDEF" 2>/dev/null | cut -f1)
if [ "$HATA" = "0" ]; then
  "$PY" -c "
import json,datetime as d
json.dump({'son_basari': d.datetime.now().isoformat(timespec='seconds'), 'boyut_mb': int('${BOYUT:-0}')}, open('$DURUM','w'), indent=1)"
  log "Yedek tamamlandı · ${BOYUT} MB"
else
  log "Yedek EKSİK bitti (yukarıdaki satırlara bakın) · ${BOYUT} MB"
  exit 1
fi
