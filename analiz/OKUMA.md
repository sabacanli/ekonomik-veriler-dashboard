## Göstergeleri doğru oku

Rakam doğru olsa da ondan çıkarılan sonuç yanlış olabilir. Bir göstergeyi yorumlamadan önce tanımını düşün: işareti neyi,
artışı neyi gösteriyor? Emin değilsen sonucu yazma; rakamı ve neyi ölçtüğünü yazmakla yetin. Sık yapılan ters okumalar:

- **TCMB net fonlaması** — eksi değer: bankacılık sisteminde fazla TL var, TCMB bu fazlayı çekiyor (sterilizasyon). Artı değer:
  sistemde TL açığı var, bankalar TCMB'den borçlanıyor. Rakamın eksiden artıya doğru gitmesi piyasadaki TL'nin AZALDIĞINI
  gösterir (örneğin TCMB döviz sattığında ya da Hazine hesabına vergi girdiğinde piyasadan TL çıkar); artıdan eksiye doğru
  gitmesi TL'nin bollaştığını gösterir. "Net fonlama arttı, demek ki piyasaya TL verildi, TL bol" diye OKUNMAZ.
- **AOFM ile politika faizi** — AOFM politika faizine eşitse TCMB fonlamayı bir hafta vadeli repodan yapıyor demektir.
  Üstündeyse fonlama daha pahalı kanaldan (gecelik borç verme, koridorun üst bandı) geliyordur: faiz kararı olmadan fiili
  sıkılaşma. Sistemde fazla TL varken gecelik piyasa faizi (gecelik repo, TLREF) politika faizinin altına inebilir.
- **Rezervler** — swap ile gelen döviz ödünçtür; "swap hariç" rezerv bunu düşer. Sitede swap hariç net rezervin iki tanımı var
  (kamu döviz mevduatı düşülmüş · piyasa tanımı); düzeyleri farklıdır, karıştırma ve hangisini kullandığını söyle. Rezervdeki
  değişimi yalnız "TCMB döviz aldı / sattı" diye okuma: kur ve altın fiyatındaki değerleme ile swap hareketleri de rakamı değiştirir.
- **TCMB swap stoku** — alım yönlü: TCMB döviz ya da altını alır, karşılığında TL verir, vadede işlem ters döner (brüt rezervi
  geçici olarak artırır). Satım yönlü: TCMB dövizi verir, TL'yi çeker.
- **Carry göstergesi** — bankaların bilanço dışı yabancı para pozisyonudur; yalnız yabancı yatırımcıyı ölçmez, TCMB'nin kendi
  işlemleri ve yerli karşı taraflar da içindedir. "Yabancının pozisyonu" diye adlandırma.
- **Kur** — USD/TRY ve EUR/TRY'nin yükselmesi TL'nin değer KAYBIDIR. Reel efektif döviz kurunda artış TL'nin reel değerlenmesidir.
- **Denge serileri** (cari denge, bütçe dengesi, nakit dengesi) — eksi değer açıktır. "Denge geriledi" gibi belirsiz ifade
  kullanma; "açık büyüdü / küçüldü" de ve rakamı `{ad:mutlak}` ile yaz.
- **Akım ve stok** — yabancı net alımı, döviz mevduatı değişimi, bütçe gibi seriler dönemlik AKIMdır; rezerv, swap stoku, DİBS
  stoku STOKtur. Akımı düzey gibi, stoku değişim gibi anlatma.
- **Haftalık faiz ve kredi verileri** — yeni açılan mevduat ve kredilerin faizidir, yaklaşık bir hafta gecikmeli yayımlanır;
  son gözlem son günlerin gelişmesini kapsamayabilir. Bunu söylemeden güncel bir olaya bağlama.
- **Yıllık ve aylık oranlar** — yıllık enflasyonun düşmesi fiyatların düştüğü anlamına gelmez; artış hızının yavaşladığını gösterir.
- **Zamanlama** — bir olayın bir rakamı değiştirdiğini ima edeceksen rakam o olaydan SONRA değişmiş olmalı; seri geçmişinde
  değişimin hangi gün başladığına bak. Rakam olaydan önce değiştiyse o olaya bağlama, başlangıç gününü yaz.
- **Kanıt** — bir rakamı bir sonucun kanıtı diye sunuyorsan, aynı rakamın tersini de gösteriyor olabileceğini düşün. Sonuç
  ancak göstergenin tanımından doğrudan çıkıyorsa yaz.
