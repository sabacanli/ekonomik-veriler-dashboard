// Cloudflare Worker — Finans Gündemi tetikleyicisi.
//
// GitHub'ın kendi zamanlayıcısı bu depoda saatlerce gecikebildiği için koşuları tam saatinde
// bu Worker başlatır: Cron Trigger → GitHub workflow_dispatch API → gundem.yml.
//
// Kurulum (Cloudflare panosu → Workers & Pages):
//   1. Worker oluştur, bu dosyanın içeriğini yapıştır, Deploy.
//   2. Settings → Variables and Secrets → Secret ekle:  GITHUB_TOKEN
//        = ince ayarlı (fine-grained) kişisel erişim anahtarı; yalnız bu depo,
//          Repository permissions → Actions: Read and write. (Süresi dolunca yenilenmeli.)
//   3. Settings → Triggers → Cron Triggers → İKİ tetik:
//        50 4 * * *   (UTC; her gün 07:50 TR — günlük Finans Gündemi; koşu ~4 dk, bülten ~08:00'de düşer)
//        0 16 * * SUN (UTC; Pazar 19:00 TR — haftalık "Haftaya Bakış": geçen hafta + gelecek hafta)
//        Not: Cloudflare gün alanında 0'ı kabul etmez; Pazar için SUN (veya 1) yazılır.
//        35 11 * * MON-FRI (UTC; hafta içi 14:35 TR — ÖĞLEDEN SONRA VERİ GÜNCELLEMESİ, 11.12.2026'da eklendi: TCMB'nin 14:00 faiz
//                      kararı ve 14:30 haftalık yayınları aynı gün siteye girsin; GitHub'ın kendi zamanlaması saatlerce gecikiyor.
//                      veri-guncelle.yml bitince BDDK Haftalık da kendiliğinden dener.) Bu tetik aynı GITHUB_TOKEN ile çalışır.
//
//   4. (18.12.2026) DÖRDÜNCÜ ve son tetik — yarım saatlik genel tetik:
//        5,35 * * * *   (UTC; her saatin 05. ve 35. dakikası)
//      Bu tek tetik aşağıdaki PLAN çizelgesine bakar ve yalnız çizelgede yazan saatlerde iş başlatır; öbür yarım
//      saatlerde hiçbir şey yapmaz. Başlattıkları: öğleden sonra veri güncellemesi (14:35), Yatırım Fonları (13:35),
//      Özel Sektör Tahvilleri (19:35 · 21:35 · 23:35) ve Resmî Gazete yoklaması (23:05 → 03:05, yarım saatte bir).
//      Bu tetik kurulunca yukarıdaki "35 11 * * MON-FRI" tetiğine GEREK YOKTUR (eklenmişse silinebilir; kalırsa
//      veri güncellemesi iki kez başlamaz — GitHub aynı işi sıraya koyar, ikincisi "yeni veri yok" der).
//      Neden: 17.12.2026'da GitHub'ın kendi zamanlayıcısı fon koşusunu 6 saat, tahvil koşularını 3–4 saat geç başlattı;
//      Resmî Gazete yoklaması gece boyunca tek kez çalıştı. GitHub'daki zamanlamalar yedek olarak duruyor.
//      Ücretsiz planda hesap başına 5 cron tetiği var: bu Worker 3 (bülten 2 + bu), abonelik Worker'ı 1 kullanır.
//
// Günlük bülten hafta içi (TR saatiyle Pzt–Cum) tüm listeye gönderilir; hafta sonu yalnız site güncellenir.
// Haftalık bülten Pazar akşamı tüm listeye gönderilir.
//
// NOT: Worker'daki kod ESKİ sürümse de (tur göndermeyen) sistem çalışır: gundem.yml, tür belirtilmeyen
// Pazar 17:00 TR sonrası tetikleri "haftalik" sayar ve bülteni gönderir. Yani panoda yapılması şart olan
// tek şey ikinci cron tetiğini (0 16 * * SUN) eklemektir; kod güncellemesi isteğe bağlıdır.
// Haftalık tetik cron dizesine değil TR saatine göre tanınır (Pazar 17:00 sonrası) — cron nasıl yazılırsa yazılsın.

const DEPO = "https://api.github.com/repos/sabacanli/ekonomik-veriler-dashboard/actions/workflows/";

// Yarım saatlik tetiğin çizelgesi — saatler TÜRKİYE saatiyle. gun: 0 = Pazar … 6 = Cumartesi (yoksa her gün).
const PLAN = [
  { is: "veri-guncelle.yml", gun: [1, 2, 3, 4, 5], saat: ["14:35"] },
  { is: "fon.yml", gun: [1, 2, 3, 4, 5], saat: ["13:35"] },
  { is: "ozel-sektor-tahvilleri.yml", saat: ["19:35", "21:35", "23:35"] },
  { is: "resmi-gazete.yml", saat: ["23:05", "23:35", "00:05", "00:35", "01:05", "01:35", "02:05", "02:35", "03:05"] },
];

export default {
  async scheduled(event, env, ctx) {
    ctx.waitUntil(tetikle(env, event.cron, event.scheduledTime));
  },

  // Worker adresi herkese açık olduğundan HTTP isteği tetikleme YAPMAZ; yalnız ayakta olduğunu söyler.
  async fetch() {
    return new Response("gundem-tetik ayakta — tetikleme yalnız zamanlayıcıyla yapılır.\n");
  },
};

async function baslat(env, is, girdiler) {
  const r = await fetch(DEPO + is + "/dispatches", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "ekordion-gundem-tetik",
    },
    body: JSON.stringify(girdiler ? { ref: "main", inputs: girdiler } : { ref: "main" }),
  });
  if (!r.ok) throw new Error(`GitHub workflow_dispatch (${is}) başarısız: HTTP ${r.status}`);
}

// Bu tetikte ne başlatılacak? Saf işlev (ağ yok) — sınaması: kontrol/tetik_sinama.mjs
export function karar(zamanMs) {
  const tr = new Date(zamanMs + 3 * 3600 * 1000);                // Türkiye saati (UTC+3, yaz saati yok)
  const gun = tr.getUTCDay(), saat = tr.getUTCHours(), dk = tr.getUTCMinutes();
  // Yarım saatlik genel tetik (05 ve 35. dakikalar): yalnız çizelgedeki işler. Bülten bu dakikalarda ASLA başlamaz.
  if (dk === 5 || dk === 35) {
    const simdi = String(saat).padStart(2, "0") + ":" + String(dk).padStart(2, "0");
    return PLAN.filter(p => p.saat.includes(simdi) && (!p.gun || p.gun.includes(gun))).map(p => ({ is: p.is }));
  }
  // Eski öğleden sonra veri tetiği (35 11 * * MON-FRI dışında bir dakikayla kurulmuşsa): hafta içi 13:00–16:59 TR.
  if (gun >= 1 && gun <= 5 && saat >= 13 && saat <= 16) return [{ is: "veri-guncelle.yml" }];
  // Bülten tetikleri: Pazar 17:00 sonrası → Haftaya Bakış; sabah 06:00–09:59 → günlük Finans Gündemi.
  // Bu pencerelerin dışındaki (yanlış yazılmış) bir tetik bülten BAŞLATMAZ — listeye istenmeyen e-posta gitmesin.
  if (gun === 0 && saat >= 17) return [{ is: "gundem.yml", girdiler: { tur: "haftalik", bulten: "evet" } }];
  if (saat >= 6 && saat <= 9) return [{ is: "gundem.yml", girdiler: { tur: "gunluk", bulten: gun >= 1 && gun <= 5 ? "evet" : "hayir" } }];
  return [];
}

async function tetikle(env, cron, zamanMs) {
  const isler = karar(zamanMs || Date.now());
  if (!isler.length) return;                                     // çizelgede bu saate iş yok (yarım saatlik tetiğin olağan hali)
  const sonuc = await Promise.allSettled(isler.map(k => baslat(env, k.is, k.girdiler)));
  isler.forEach((k, i) => console.log(`${k.is} ${sonuc[i].status === "fulfilled" ? "tetiklendi" : "TETİKLENEMEDİ"}` +
    (k.girdiler ? ` (tür: ${k.girdiler.tur}, bülten: ${k.girdiler.bulten})` : "") + ` · cron: ${cron}`));
  const hata = sonuc.find(x => x.status === "rejected");
  if (hata) throw hata.reason;
}
