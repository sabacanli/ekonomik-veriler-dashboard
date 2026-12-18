#!/usr/bin/env bash
# kontrol/veri_gonder.sh sınaması (ağ yok, geçici depolarda). Senaryo 18.12.2026'daki hatanın aynısı:
# veri koşusu eski kaynaktan paket üretirken araya "BDDK" gönderimi girer (kaynak + paket yeni haftaya geçer).
# Beklenen: gönderimden sonra paket YENİ haftayı gösterir, koşunun kendi çektiği veri durur, araya giren kod değişikliği kaybolmaz.
set -u
BETIK="$(cd "$(dirname "$0")/.." && pwd)/veri_gonder.sh"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
kalan=0; n=0
bak() { n=$((n+1)); if [ "$2" != "$3" ]; then kalan=$((kalan+1)); echo "✗ $1: beklenen [$3] gelen [$2]"; fi; }
g() { git -c user.name=t -c user.email=t@t "$@"; }
# "site_export" yerine: paket = kaynakların birleşimi
URET_SAHTE="bash $T/../uret_$$.sh"
printf '%s\n' 'printf "bddk=%s rezerv=%s\n" "$(cat bddk_kaynak)" "$(cat butce/rezerv_kaynak)" > site/paket.json' > "$T/../uret_$$.sh"
trap 'rm -rf "$T" "$T/../uret_$$.sh"' EXIT
kur() {
  rm -rf "$T"/*; cd "$T" && git init -q --bare -b main uzak.git && git clone -q uzak.git ilk 2>/dev/null && cd ilk
  mkdir -p site butce; echo 04.12 > bddk_kaynak; echo eski > butce/rezerv_kaynak; echo v1 > kod.py
  echo "bddk=04.12 rezerv=eski" > site/paket.json
  g add -A && g commit -qm ilk && g push -q origin HEAD:main
  cd "$T" && git clone -q uzak.git kosu && git clone -q uzak.git bddk
}
# 1) Araya gönderim girer
kur
cd "$T/kosu" && echo yeni > butce/rezerv_kaynak && echo "bddk=04.12 rezerv=yeni" > site/paket.json          # koşu: yeni rezerv çekti, paketi ESKİ bddk ile üretti
cd "$T/bddk" && echo 11.12 > bddk_kaynak && echo "bddk=11.12 rezerv=eski" > site/paket.json && echo v2 > kod.py \
  && g add -A && g commit -qm bddk && g push -q origin HEAD:main                                              # araya giren gönderim
cd "$T/kosu" && URET="$URET_SAHTE" bash "$BETIK" > "$T/cikti1" 2>&1; bak "çakışmada çıkış kodu" "$?" "0"
cd "$T" && git clone -q uzak.git son1 && cd son1
bak "paket birleşmiş kaynaklardan" "$(cat site/paket.json)" "bddk=11.12 rezerv=yeni"
bak "BDDK kaynağı yeni hafta" "$(cat bddk_kaynak)" "11.12"
bak "koşunun çektiği veri durur" "$(cat butce/rezerv_kaynak)" "yeni"
bak "araya giren kod değişikliği durur" "$(cat kod.py)" "v2"
# 2) Araya gönderim girmez: tek commit, yeniden üretim yok
kur
cd "$T/kosu" && echo yeni > butce/rezerv_kaynak && echo "bddk=04.12 rezerv=yeni" > site/paket.json
URET="false" bash "$BETIK" > "$T/cikti2" 2>&1; bak "olağan gönderim çıkış kodu" "$?" "0"
cd "$T" && git clone -q uzak.git son2 && cd son2
bak "olağan gönderim" "$(cat site/paket.json)" "bddk=04.12 rezerv=yeni"
bak "olağan gönderimde tek commit" "$(git rev-list --count HEAD)" "2"
# 3) Değişiklik yok: commit atılmaz
kur
cd "$T/kosu" && bash "$BETIK" > "$T/cikti3" 2>&1; bak "değişiklik yokken çıkış kodu" "$?" "0"
bak "değişiklik yokken commit yok" "$(git rev-list --count HEAD)" "1"
if [ "$kalan" = 0 ]; then echo "SONUÇ: hepsi geçti ($n denetim)"; else echo "SONUÇ: $kalan DENETİM KALDI ($n denetim)"; cat "$T"/cikti* 2>/dev/null | tail -20; exit 1; fi
