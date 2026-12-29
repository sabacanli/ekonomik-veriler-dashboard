#!/usr/bin/env bash
# Veri koşusunun sonunda değişiklikleri depoya gönderir (veri-guncelle.yml çağırır).
# Araya başka gönderim girdiyse: commit yeni ucun üstüne taşınır, sonra site paketleri birleşmiş kaynaklardan yeniden üretilir.
# Ortam: URET (paketleri yeniden üreten komut; varsayılan "python site_export.py"), UZAK (varsayılan origin), DAL (main).
set -u
URET="${URET:-python site_export.py}"; UZAK="${UZAK:-origin}"; DAL="${DAL:-main}"
ekle() {
  for k in "tcmb haftalık stok/output" "net rezerv" "enflasyon" "kredi mevduat" "yabanci para hareketi" "cari acik" "butce" \
           "hazine nakit" "hazine ihale " "tcmb dogrudan alım" "tcmb faiz" "ic borc" "reel ekonomi" "dunya/dunya.json" "makro/makro.json" "ost/hazine_egri.json" "bddk haftalik/takip.json" dolarizasyon duzenleme carry site; do
    [ -e "$k" ] && git add "$k"
  done
}
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
ekle
if git diff --cached --quiet; then
  echo "Yeni veri yok — commit atlanıyor."
  exit 0
fi
git commit -q -m "Otomatik veri güncelleme ($(date -u '+%d.%m.%Y %H:%M') UTC)"
for deneme in 1 2 3; do
  git fetch -q "$UZAK" "$DAL"
  if ! git merge-base --is-ancestor "$UZAK/$DAL" HEAD; then
    echo "Araya gönderim girmiş (deneme $deneme) — commit yeni ucun üstüne taşınıyor, paketler yeniden üretilecek."
    if ! git rebase -q -X theirs "$UZAK/$DAL"; then
      git rebase --abort 2>/dev/null || true
      echo "::error::Taşıma yapılamadı — veri gönderilmedi."
      exit 1
    fi
    bash -c "$URET" || echo "::warning::Yeniden üretimde bazı paketler üretilemedi (önceki hâlleri duruyor)."
    ekle
    git diff --cached --quiet || git commit -q -m "Otomatik veri güncelleme — araya giren gönderimden sonra paketler yeniden üretildi"
  fi
  if git push -q "$UZAK" "HEAD:$DAL"; then
    echo "Gönderildi."
    exit 0
  fi
  sleep 5
done
echo "::error::Üç denemede gönderilemedi."
exit 1
