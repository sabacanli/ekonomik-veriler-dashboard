// Sınama yardımcıları: yerel veri okuyucu ve API'ye gitmeyen sahte model istemcisi.
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import path from "node:path";

const VERI = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../../site/data/sor");
export const getir = async (yol) => JSON.parse(await readFile(path.join(VERI, yol), "utf8"));

// Sıradaki yanıtları döndüren istemci: yanitlar = [nesne | (istek) => nesne | Error, …]
export function sahteIstemci(yanitlar) {
  const cagrilar = [];
  const olustur = async (istek) => {
    cagrilar.push(istek);
    let y = yanitlar[Math.min(cagrilar.length - 1, yanitlar.length - 1)];
    if (typeof y === "function") y = y(istek);
    if (y instanceof Error) throw y;
    if (y?.stop_reason) return y;
    return { stop_reason: "end_turn", content: [{ type: "text", text: JSON.stringify(y) }], usage: { input_tokens: 100, output_tokens: 20 } };
  };
  return { cagrilar, beta: { messages: { create: olustur } }, messages: { create: olustur } };
}

export const bosSuzgec = { kurum: [], konu: [], baslangic: "", bitis: "", onem_en_az: 1, baslik_anahtar: [], metin_anahtar: [] };
