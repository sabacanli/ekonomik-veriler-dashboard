# TCMB Doğrudan Alım Verileri

## Proje Açıklaması
TCMB'nin ihale ile gerçekleştirilen doğrudan alım işlemleri verilerini çekip Excel'e aktaran ve analiz eden proje.

## Güncelleme
Kullanıcı "güncelle" dediğinde `python3 guncelle.py` scriptini çalıştır. Bu script:
- TCMB sitesinden güncel veriyi çeker
- Veri sayfasını sıfırdan yazar
- Tüm analiz sayfalarını güncel satır aralığıyla yeniden oluşturur
- Çıktı dosyası: `tcmb_dogrudan_alim.xlsx`
- Çekilen liste denetimden geçmezse (yarım sayfa, kaymış sütun, eldeki dosyadan az işlem) dosyaya DOKUNMAZ ve
  `HATA: … dosya YAZILMADI` yazıp 1 ile çıkar (betikte ADIM 1b). TCMB listeden gerçekten satır sildiyse:
  `python3 guncelle.py --zorla` (yalnız "geriye gidiş" kuralını atlar).
