# Ekordion e-posta aboneliği (Cloudflare Worker)

`abone.ekordion.com.tr` — sitedeki abonelik kutusunun sunucusu. Kod: `src/worker.js`, ayarlar: `wrangler.toml`.

- **Kayıt:** `site/abone.html` → `POST /abone` → onay e-postası → kişi onaylayınca listeye girer.
- **Çıkış:** her e-postadaki bağlantı → `/cik` (düğmeli sayfa; e-posta istemcilerinin tek tıkla çıkışı da çalışır).
- **Yönetim:** `https://abone.ekordion.com.tr/yonetim` (şifreyle) — listeyi gör, adres ekle, sil.
- **Gönderim:** bülten ve analiz iş akışları listeyi `GET /liste` ucundan okur (`haberler/aboneler.py`, GitHub secret `ABONE_ANAHTARI`).
- **Sınır:** `ABONE_SINIRI` (38). E-posta servisinin ücretsiz planı günde 100 e-posta; dolunca yeni kayıt sıraya alınır.
  Ücretli plana geçilirse `wrangler.toml`'da sınır yükseltilip yeniden yayımlanır.

Adresler yalnız Worker'ın KV deposunda durur. Bu depo herkese açıktır: buraya adres, anahtar ya da şifre YAZILMAZ.

## Sınama (Cloudflare'e bağlanmadan)

    node --test cloudflare/abone/test.mjs
    python3 kontrol/analiz_sinama/sina.py        # gönderim tarafı: sahte abone sunucusu ve sahte e-posta servisiyle

## Kurulum / güncelleme

    cd cloudflare/abone
    npx wrangler login                            # tarayıcı açılır; site sahibi "Allow" der (bir kez)
    npx wrangler kv namespace create ABONE        # yalnız ilk kurulumda; verdiği id wrangler.toml'a yazılır
    npx wrangler deploy                           # kodu yayımlar, abone.ekordion.com.tr adresini bağlar
    npx wrangler secret put YONETIM_SIFRESI       # site sahibi kendi şifresini yazar
    npx wrangler secret put RESEND_API_KEY        # e-posta servisinden "sending access" anahtarı (site sahibi yapıştırır)
    npx wrangler secret put LISTE_ANAHTARI        # rastgele üretilir; aynısı GitHub'a ABONE_ANAHTARI secret'ı olarak girilir

Kod değişince yalnız `npx wrangler deploy` yeter; gizli değerler ve depo yerinde kalır.
