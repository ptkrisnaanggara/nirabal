// Bukti statistik dari isi satu data, dalam bit. Penjelasan metodenya ada di README.
// Acuannya versi Python (nirabal/bukti.py); hasilnya harus sama.
import data from './data.js';

const PREDICTORS = [
  [1, 0], [1, 1], [1, -1], [2, 0], [2, 1], [3, 0], [3, 1], [3, -1], [4, 0], [4, 1], [5, 0],
];
const HIT = 0.91;
const SWITCH = 0.05;
const ZERO_RUN = 0.3;
const ORDER = 5;
const ALPHABET = 38;
const ROWS = ['qwertyuiop', 'asdfghjkl', 'zxcvbnm'];

const legal = new Set(data.legal_words);
const common = new Set(data.common_words);
const testWords = new Set(data.test_words);
const strongWords = new Set(data.strong_words);

export const free = new Set(data.free_domains);
export const scriptAgents = data.script_agents;

export const lower = (text) => text.replace(/[A-Z]+/g, (x) => x.toLowerCase());
export const strip = (text) => text.replace(/^[ \t\r\n]+/, '').replace(/[ \t\r\n]+$/, '');
export const digits = (text) => text.replace(/[^0-9]/g, '');
export const nationalPhone = (text) => digits(text).replace(/^(?:62|0)+/, '');

export function field(record, name) {
  const value = record[name];
  return value === undefined || value === null ? '' : String(value);
}

export function cleanName(text) {
  return (lower(text).match(/[a-z0-9]+/g) ?? []).filter((word) => !legal.has(word)).join(' ');
}

/** Pisahkan email di tanda @ pertama. */
export function splitEmail(email) {
  const text = lower(strip(email));
  const at = text.indexOf('@');
  return at < 0 ? [text, ''] : [text.slice(0, at), text.slice(at + 1)];
}

/** Samakan alias Gmail, yang mengabaikan titik dan teks setelah tanda +. */
export function canonicalEmail(email) {
  let [local, domain] = splitEmail(email);
  if (domain === 'gmail.com' || domain === 'googlemail.com') {
    local = local.split('+')[0].replaceAll('.', '');
    domain = 'gmail.com';
  }
  return domain ? `${local}@${domain}` : '';
}

/** Penghematan bit jika angka ditulis sebagai pola, bukan digit acak. */
export function digitBits(number) {
  const values = Array.from(number, Number);
  if (values.length < 4) return 0;
  const size = PREDICTORS.length;
  let share = PREDICTORS.map(() => 1 / size);
  let bits = 0;
  let zeros = 0;
  for (let i = 1; i < values.length; i++) {
    const chance = PREDICTORS.map(([lag, step]) => {
      if (i < lag) return 0.1;
      return (values[i - lag] + step + 10) % 10 === values[i] ? HIT : 0.01;
    });
    const total = share.reduce((sum, s, k) => sum + s * chance[k], 0);
    bits += Math.log2(total) + Math.log2(10);
    if (values[i - 1] === 0) {
      zeros += Math.log2((values[i] === 0 ? ZERO_RUN : (1 - ZERO_RUN) / 9) * 10);
    }
    share = share.map((s, k) => ((1 - SWITCH) * s * chance[k]) / total + SWITCH / size);
  }
  return bits - Math.max(zeros, 0);
}

const totals = new Map(
  Object.entries(data.language).map(([context, following]) => {
    const counts = Object.values(following);
    return [context, [counts.reduce((a, b) => a + b, 0), counts.length]];
  }),
);

/** Peluang satu huruf menurut model nama Indonesia (Witten-Bell). */
function languageProbability(history, char) {
  let p = 1 / ALPHABET;
  for (let n = 0; n < Math.min(ORDER, history.length + 1); n++) {
    const context = history.slice(history.length - n);
    const found = totals.get(context);
    if (!found) break;
    const [total, kinds] = found;
    p = ((data.language[context][char] ?? 0) + kinds * p) / (total + kinds);
  }
  return p;
}

const neighbours = new Map();
ROWS.forEach((row, r) => {
  for (let i = 0; i < row.length; i++) {
    const from = Math.max(0, i - 1);
    let near = row.slice(from, i + 2);
    for (const other of [r - 1, r + 1]) near += (ROWS[other] ?? '').slice(from, i + 2);
    neighbours.set(row[i], near);
  }
});

function junkProbability(previous, char) {
  const near = neighbours.get(previous);
  let p = 0.45 / 38;
  p += 0.45 * (near ? Number(near.includes(char)) / near.length : 1 / 38);
  return p + 0.1 * Number(char === previous);
}

/** Rasio kemungkinan "ketikan asal" terhadap "nama usaha atau orang Indonesia". */
export function nameBits(name) {
  const text = `^${cleanName(name)}$`;
  let bits = 0;
  for (let i = 1; i < text.length; i++) {
    const p = languageProbability(text.slice(Math.max(0, i - 4), i), text[i]);
    bits += Math.log2(junkProbability(text[i - 1], text[i]) / p);
  }
  return bits;
}

export function wordBits(name) {
  const words = lower(name).match(/[a-z]+/g) ?? [];
  if (words.some((word) => strongWords.has(word))) return 7;
  return words.some((word) => testWords.has(word)) ? 3 : 0;
}

/** Potongan 3 huruf dari kata yang khas. `name` sudah melewati cleanName(). */
export function distinctive(name) {
  const words = name.split(' ').filter((word) => word && !common.has(word));
  const result = new Set();
  if (words.length) {
    const text = `  ${words.join(' ')} `;
    for (let i = 0; i < text.length - 2; i++) result.add(text.slice(i, i + 3));
  }
  return result;
}

export function similarity(a, b) {
  if (!a.size || !b.size) return 0;
  let both = 0;
  for (const gram of a) if (b.has(gram)) both++;
  return both / (a.size + b.size - both);
}
