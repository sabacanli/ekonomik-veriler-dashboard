// Ekordion'a sor — Cloudflare Worker girişi.
//
//   POST /sor   { "soru": "2025'ten beri kaç faiz indirimi oldu?" }
//        → 200  { yanit, olaylar: [{id,tarih,kurum,baslik}], seriler: [{id,ad,sayfa,sayfa_ad}], arama, kalan }
//        → 4xx/5xx { hata, kod }
//   GET  /      → { durum: "hazir" }
//
// Bu uç herkese açıktır ve her soru API ücreti doğurur; bu yüzden üç koruma var:
//   - yalnız sitenin kendi sayfalarından gelen istekler (Origin denetimi — tarayıcı dışı araçlar bunu aşabilir, tek başına yetmez)
//   - IP başına saatlik ve tüm site için günlük soru sınırı (KV sayaçları)
//   - asıl tavan: API anahtarının bağlı olduğu Anthropic çalışma alanındaki aylık harcama sınırı (Console'da ayarlanır)
// Soru metni ve IP hiçbir yerde saklanmaz; sayaç anahtarı IP'nin günlük tuzlanmış özetidir, günlüğe yalnız süre ve
// belirteç sayısı yazılır.
import Anthropic from "@anthropic-ai/sdk";
import { cevapla, SoruHatasi, VARSAYILAN_MODEL } from "./cekirdek.js";

const VERI_OMRU_MS = 5 * 60 * 1000;
const onbellek = new Map(); // yol → { zaman, veri }  (aynı işleyici örneği yaşadıkça)

function veriGetirici(env) {
  const kok = (env.VERI_KOK || "https://ekordion.com.tr/data/").replace(/\/?$/, "/") + "sor/";
  return async (yol) => {
    const k = onbellek.get(yol);
    if (k && Date.now() - k.zaman < VERI_OMRU_MS) return k.veri;
    const r = await fetch(kok + yol, { cf: { cacheTtl: 300, cacheEverything: true } });
    if (!r.ok) throw new SoruHatasi("veri", `Site verisi okunamadı (${yol}: HTTP ${r.status}).`);
    const veri = await r.json();
    onbellek.set(yol, { zaman: Date.now(), veri });
    return veri;
  };
}

async function ozet(metin) {
  const d = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(metin));
  return [...new Uint8Array(d)].slice(0, 8).map((b) => b.toString(16).padStart(2, "0")).join("");
}

// KV sayaçları tam atomik değildir; amaç kötüye kullanımı ve masrafı sınırlamak, kuruşu kuruşuna saymak değil.
async function sinirDenetle(env, ip) {
  const gunSinir = parseInt(env.GUN_SINIR || "150", 10);
  const ipSinir = parseInt(env.IP_SAAT_SINIR || "10", 10);
  if (!env.SAYAC) {
    // Sayaç bağlı değilse soru sınırı uygulanamaz: herkese açık uçta bu sınırsız masraf demektir → servis kapalı kalır.
    // Yalnız yerel geliştirmede SINIRSIZ=1 ile açılabilir (.dev.vars).
    return env.SINIRSIZ === "1" ? { tamam: true, kalan: ipSinir } : { tamam: false, kod: "sayac", durum: 503, mesaj: "Servis henüz yapılandırılmadı." };
  }
  const simdi = new Date();
  const gun = simdi.toISOString().slice(0, 10);
  const gunAnahtar = `gun:${gun}`;
  const ipAnahtar = `ip:${await ozet(`${ip}|${gun}`)}:${simdi.toISOString().slice(11, 13)}`;
  const [g, i] = await Promise.all([env.SAYAC.get(gunAnahtar), env.SAYAC.get(ipAnahtar)]);
  const gunSay = parseInt(g || "0", 10);
  const ipSay = parseInt(i || "0", 10);
  if (gunSay >= gunSinir) return { tamam: false, kod: "gun", mesaj: "Bugünkü soru kotası doldu; yarın yeniden deneyin." };
  if (ipSay >= ipSinir) return { tamam: false, kod: "ip", mesaj: "Kısa sürede çok soru sordunuz; bir saat sonra yeniden deneyin." };
  await Promise.all([
    env.SAYAC.put(gunAnahtar, String(gunSay + 1), { expirationTtl: 2 * 86400 }),
    env.SAYAC.put(ipAnahtar, String(ipSay + 1), { expirationTtl: 2 * 3600 }),
  ]);
  return { tamam: true, kalan: ipSinir - ipSay - 1 };
}

function yanitla(govde, durum, koken) {
  const basliklar = { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", vary: "Origin" };
  if (koken) {
    basliklar["access-control-allow-origin"] = koken;
    basliklar["access-control-allow-methods"] = "POST, OPTIONS";
    basliklar["access-control-allow-headers"] = "content-type";
    basliklar["access-control-max-age"] = "86400";
  }
  return new Response(govde === null ? null : JSON.stringify(govde), { status: durum, headers: basliklar });
}

export default {
  async fetch(istek, env) {
    const url = new URL(istek.url);
    const izinli = (env.IZINLI_KOKEN || "https://ekordion.com.tr").split(",").map((s) => s.trim()).filter(Boolean);
    const gelen = istek.headers.get("Origin") || "";
    const koken = izinli.includes(gelen) ? gelen : "";

    if (istek.method === "OPTIONS") return yanitla(null, koken ? 204 : 403, koken);
    if (istek.method === "GET" && url.pathname === "/") return yanitla({ durum: "hazir" }, 200, koken);
    if (istek.method !== "POST" || url.pathname !== "/sor") return yanitla({ hata: "Bulunamadı.", kod: "yol" }, 404, koken);
    if (!koken) return yanitla({ hata: "Bu servis yalnız ekordion.com.tr sayfalarından kullanılabilir.", kod: "koken" }, 403, "");
    if (!env.ANTHROPIC_API_KEY) return yanitla({ hata: "Servis henüz yapılandırılmadı.", kod: "anahtar" }, 503, koken);

    let soru;
    try {
      const govde = await istek.json();
      soru = typeof govde?.soru === "string" ? govde.soru : "";
    } catch {
      return yanitla({ hata: "Geçersiz istek.", kod: "bicim" }, 400, koken);
    }
    if (soru.trim().length < 3) return yanitla({ hata: "Lütfen bir soru yazın.", kod: "kisa" }, 400, koken);
    if (soru.length > 300) return yanitla({ hata: "Soru en çok 300 karakter olabilir.", kod: "uzun" }, 400, koken);

    const sinir = await sinirDenetle(env, istek.headers.get("CF-Connecting-IP") || "bilinmiyor");
    if (!sinir.tamam) return yanitla({ hata: sinir.mesaj, kod: sinir.kod }, sinir.durum || 429, koken);

    const basla = Date.now();
    try {
      const istemci = new Anthropic({ apiKey: env.ANTHROPIC_API_KEY, maxRetries: 1, timeout: 45_000 });
      const s = await cevapla({
        soru,
        istemci,
        getir: veriGetirici(env),
        bugun: new Date(Date.now() + 3 * 3600 * 1000).toISOString().slice(0, 10), // Türkiye saati (UTC+3)
        model: env.SORU_MODEL || VARSAYILAN_MODEL,
        efor: env.SORU_EFOR || "low",
      });
      console.log(JSON.stringify({ olay: "soru", tur: s.tur, ms: Date.now() - basla, giris: s.kullanim.giris, cikis: s.kullanim.cikis }));
      return yanitla({ yanit: s.yanit, olaylar: s.olaylar, seriler: s.seriler, arama: s.arama, kalan: sinir.kalan }, 200, koken);
    } catch (e) {
      // En özelden genele: bizim hatalarımız → anahtar → hız sınırı → diğer API hataları → beklenmeyen
      let durum = 500, kod = "sunucu", mesaj = "Şu anda yanıt üretilemedi; biraz sonra yeniden deneyin.";
      if (e instanceof SoruHatasi) {
        kod = e.kod;
        if (e.kod === "ret") { durum = 200; mesaj = "Bu soruyu yanıtlayamıyorum. Sitedeki veriler ya da düzenlemeler hakkında başka bir soru deneyin."; }
        else if (e.kod === "kisa" || e.kod === "uzun") { durum = 400; mesaj = e.message; }
        else if (e.kod === "veri") { durum = 502; mesaj = "Site verisine ulaşılamadı; biraz sonra yeniden deneyin."; }
      } else if (e instanceof Anthropic.AuthenticationError || e instanceof Anthropic.PermissionDeniedError) {
        durum = 503; kod = "anahtar"; mesaj = "Servis şu anda kullanılamıyor.";
      } else if (e instanceof Anthropic.RateLimitError) {
        durum = 429; kod = "yogun"; mesaj = "Servis şu anda yoğun; bir dakika sonra yeniden deneyin.";
      } else if (e instanceof Anthropic.APIError) {
        durum = 502; kod = "api";
      }
      console.log(JSON.stringify({ olay: "hata", kod, ms: Date.now() - basla, ad: e?.name, durum: e?.status }));
      if (durum === 200) return yanitla({ yanit: mesaj, olaylar: [], seriler: [], arama: "", kalan: sinir.kalan }, 200, koken);
      return yanitla({ hata: mesaj, kod }, durum, koken);
    }
  },
};
