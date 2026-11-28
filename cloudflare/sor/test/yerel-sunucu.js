// YALNIZ ARAYÜZ SINAMASI İÇİN: http://localhost:8790/sor — gerçek model yerine kural tabanlı sahte bir "model" kullanır.
// Plan ve yanıt adımlarının gerçek davranışını GÖSTERMEZ; sitedeki soru kutusunun gerçek veriyle, gerçek yanıt
// biçimiyle (kayıt bağlantıları, seri sayfaları, hata durumları) nasıl göründüğünü denemek içindir.
//   node test/yerel-sunucu.js      (site önizlemesi http://localhost:8503 üzerinden çağırır)
import http from "node:http";
import { cevapla, SoruHatasi, kucuk } from "../src/cekirdek.js";
import { getir, bosSuzgec } from "./sahte.js";

const sahteModel = {
  async olustur(istek) {
    const icerik = istek.messages[0].content;
    let v;
    if (!icerik.startsWith("SORU:")) {
      const s = kucuk(icerik);
      if (/faiz indir/.test(s)) v = { tur: "duzenleme", duzenleme: { ...bosSuzgec, kurum: ["TCMB"], konu: ["faiz"], baslangic: "2025-01-01", baslik_anahtar: ["politika faizi", "indirildi"] }, seriler: [], piyasa: false, neden: "" };
      else if (/fon/.test(s)) v = { tur: "duzenleme", duzenleme: { ...bosSuzgec, kurum: ["SPK"], baslangic: "2026-09-17", metin_anahtar: ["tasfiye", "tefas", "işleme kapat"] }, seriler: [], piyasa: false, neden: "" };
      else if (/kredi büyü/.test(s)) v = { tur: "veri", duzenleme: bosSuzgec, seriler: [{ id: "kredi_buyume", baslangic: "2025-11-29", bitis: "" }], piyasa: false, neden: "" };
      else if (/rezerv/.test(s)) v = { tur: "veri", duzenleme: bosSuzgec, seriler: [{ id: "rezerv_brut", baslangic: "", bitis: "" }, { id: "rezerv_swap_haric", baslangic: "", bitis: "" }], piyasa: false, neden: "" };
      else if (/dolar kaç/.test(s)) v = { tur: "veri", duzenleme: bosSuzgec, seriler: [], piyasa: true, neden: "" };
      else v = { tur: "kapsam_disi", duzenleme: bosSuzgec, seriler: [], piyasa: false, neden: "" };
    } else {
      const k = JSON.parse(icerik.split("GETİRİLEN KAYITLAR:\n")[1]);
      const satir = [];
      if (k.duzenleme) {
        satir.push(`[SINAMA YANITI] Program **${k.duzenleme.eslesen_sayisi}** kayıt buldu.`);
        for (const o of k.duzenleme.kayitlar.slice(-6)) satir.push(`- ${o.tarih}: ${o.baslik}`);
      }
      for (const s of k.seriler || []) satir.push(`[SINAMA YANITI] **${s.ad}**: ${s.ilk_deger.tarih} tarihinde ${s.ilk_deger.deger}, ${s.son_deger.tarih} tarihinde ${s.son_deger.deger} (${s.birim}); değişim ${s.degisim}.`);
      if (k.piyasa) satir.push(`[SINAMA YANITI] ${k.piyasa.degerler.slice(0, 3).map((p) => `${p.ad}: ${p.deger}`).join(", ")}`);
      v = { yanit: satir.join("\n"), olay_idleri: (k.duzenleme?.kayitlar || []).slice(-6).map((o) => o.id), seri_idleri: (k.seriler || []).map((s) => s.id) };
    }
    await new Promise((r) => setTimeout(r, 900)); // gerçek servisteki bekleme hissi
    return { stop_reason: "end_turn", content: [{ type: "text", text: JSON.stringify(v) }], usage: { input_tokens: 0, output_tokens: 0 } };
  },
};
const istemci = { beta: { messages: { create: sahteModel.olustur } }, messages: { create: sahteModel.olustur } };
const KOKEN = "http://localhost:8503";
let sayac = 0;

http.createServer(async (istek, yanit) => {
  const bas = { "content-type": "application/json; charset=utf-8", "access-control-allow-origin": KOKEN, "access-control-allow-headers": "content-type", "access-control-allow-methods": "POST, OPTIONS" };
  const gonder = (d, g) => { yanit.writeHead(d, bas); yanit.end(g ? JSON.stringify(g) : undefined); };
  if (istek.method === "OPTIONS") return gonder(204);
  if (istek.method !== "POST" || istek.url !== "/sor") return gonder(404, { hata: "Bulunamadı.", kod: "yol" });
  let govde = "";
  for await (const p of istek) govde += p;
  try {
    const { soru } = JSON.parse(govde);
    if (/sınır dene/.test(soru)) return gonder(429, { hata: "Kısa sürede çok soru sordunuz; bir saat sonra yeniden deneyin.", kod: "ip" });
    const s = await cevapla({ soru, istemci, getir, bugun: "2026-11-29" });
    gonder(200, { yanit: s.yanit, olaylar: s.olaylar, seriler: s.seriler, arama: s.arama, kalan: 9 - sayac++ % 10 });
  } catch (e) {
    gonder(e instanceof SoruHatasi ? 400 : 500, { hata: e instanceof SoruHatasi ? e.message : "Şu anda yanıt üretilemedi; biraz sonra yeniden deneyin.", kod: e.kod || "sunucu" });
  }
}).listen(8790, () => console.log("sahte soru servisi: http://localhost:8790/sor"));
