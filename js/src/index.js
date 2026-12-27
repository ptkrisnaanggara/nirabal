// Nilai data pendaftaran yang tampak dummy atau spam.
import {
  canonicalEmail, cleanName, digitBits, digits, field, free, lower, nameBits, nationalPhone,
  scriptAgents, splitEmail, strip, wordBits,
} from './bukti.js';
import { ENOUGH, History, poissonBits } from './riwayat.js';

export { History };

const PRIOR_BITS = -6;
const SHARED_IP = 0.5;
const JUNK_SHARE = 0.3;
const SLOTS = 65_536;
const SMOOTHING = 0.1;
const MAX_LEARNED = 15;
const OVERLAP = 3;
const LINKS = { email: 'email', phone: 'nomor HP', nib: 'NIB', npwp: 'NPWP', device: 'perangkat' };

const clip = (value, low, high) => Math.max(low, Math.min(high, value));
const countText = (n) => (n >= ENOUGH ? `${n} atau lebih` : String(n));

function nameOf(record) {
  const merchant = field(record, 'merchant');
  const company = field(record, 'company');
  if (merchant && cleanName(company).includes(cleanName(merchant))) return merchant;
  return strip(`${merchant} ${company}`);
}

function gather(record, history) {
  const found = [];
  const add = (kind, bits, text) => found.push({ kind, bits, text });

  const nib = digits(field(record, 'nib'));
  const npwp = digits(field(record, 'npwp'));
  for (const [kind, raw, number, widths] of [
    ['nib', nib, nib.replace(/^0+/, ''), [13]],
    ['npwp', npwp, npwp.replace(/000$/, '').replace(/^0+/, ''), [15, 16]],
  ]) {
    if (!raw) continue;
    if (!widths.includes(raw.length)) {
      add(kind, 4, `${raw.length} digit, seharusnya ${widths.join(' atau ')}`);
    } else if (number.length < 4) {
      add(kind, 20, 'hampir semuanya nol');
    } else {
      const bits = digitBits(number);
      if (bits > 3) add(kind, Math.min(bits, 20), 'angkanya berpola, bukan acak');
    }
  }
  const phone = digitBits(nationalPhone(field(record, 'phone')).slice(3));
  if (phone > 5) add('phone', clip(phone / 4, 0, 4), 'nomor HP berpola');

  const name = nameOf(record);
  if (name) {
    const ratio = 2 ** clip(nameBits(name), -50, 12);
    const bits = Math.log2(JUNK_SHARE * ratio + 1 - JUNK_SHARE);
    add('nama', bits, bits > 0 ? 'nama mirip ketikan asal' : 'nama wajar');
    const word = wordBits(name);
    if (word) add('kata', word, 'nama memakai kata uji coba');
  }

  const [local, domain] = splitEmail(field(record, 'email'));
  const parts = local.split('.');
  if (domain === 'gmail.com' && parts.length >= 3 && parts.some((x) => Array.from(x).length <= 2)) {
    add('email', 2, 'titik Gmail tidak wajar');
  }
  if (domain && domain.split('.')[0] === local && !free.has(domain)) {
    add('email', 3, 'nama email sama dengan domainnya');
  }

  for (const [key, n] of history.shared(record)) {
    add('tautan', Math.min(4 + 2 * n, 12), `${LINKS[key]} juga dipakai ${countText(n)} usaha lain`);
  }
  const similar = history.similar(record);
  if (similar >= 2) add('tautan', 2 * similar, `namanya mirip ${countText(similar)} kiriman lain`);

  if (record.user_agent !== undefined && record.user_agent !== null) {
    const agent = lower(strip(field(record, 'user_agent')));
    if (!agent) add('agen', 3, 'user agent kosong');
    else if (scriptAgents.some((tool) => agent.includes(tool))) {
      add('agen', 5, 'dikirim skrip, bukan browser biasa');
    }
  }
  const sameIp = history.sameIp(record);
  if (sameIp) {
    const text = `${countText(sameIp)} usaha lain dari IP yang sama dalam 24 jam`;
    add('ip', Math.min(poissonBits(sameIp, SHARED_IP), 10), text);
  }
  const [now, surge] = history.surge(record);
  if (surge > 7) add('lonjakan', 3, `${now} kiriman dalam satu jam, jauh di atas biasanya`);
  return found;
}

const CRC = Uint32Array.from({ length: 256 }, (_, n) => {
  for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1;
  return n;
});
const encoder = new TextEncoder();

function slot(text) {
  let crc = 0xffffffff;
  for (const byte of encoder.encode(text)) crc = CRC[(crc ^ byte) & 255] ^ (crc >>> 8);
  return ((crc ^ 0xffffffff) >>> 0) % SLOTS;
}

/** Potongan 2-4 huruf dari nama dan email, di-hash supaya teks aslinya tidak disimpan. */
function pieces(record) {
  const email = canonicalEmail(field(record, 'email'));
  const at = email.indexOf('@');
  const local = email.slice(0, Math.max(at, 0));
  const domain = email.slice(at + 1);
  const words = cleanName(nameOf(record)).split(' ').filter(Boolean).map((word) => ['n', word]);
  if (local) words.push(['e', local]);
  const result = [];
  for (const [kind, word] of words) {
    const text = Array.from(` ${word} `);
    for (const n of [2, 3, 4]) {
      for (let i = 0; i + n <= text.length; i++) {
        result.push(slot(`${kind}:${text.slice(i, i + n).join('')}`));
      }
    }
  }
  if (domain && !free.has(domain)) result.push(slot(`d:${domain}`));
  return result;
}

const asHistory = (history) => (history instanceof History ? history : new History(history));

/** Penilai data. Tanpa pelatihan pun sudah bisa dipakai. */
export class Scorer {
  #counts = [new Map(), new Map()]; // asli, spam
  #totals = [0, 0];
  #calibration = [];

  #learned(record) {
    const [good, bad] = this.#totals;
    if (!good || !bad) return 0;
    const perGood = good + SMOOTHING * SLOTS;
    const perBad = bad + SMOOTHING * SLOTS;
    let ratio = 0;
    for (const key of pieces(record)) {
      const g = (this.#counts[0].get(key) ?? 0) + SMOOTHING;
      const b = (this.#counts[1].get(key) ?? 0) + SMOOTHING;
      ratio += Math.log2((b * perGood) / (g * perBad));
    }
    return clip(ratio / OVERLAP, -MAX_LEARNED, MAX_LEARNED);
  }

  #bits(record, history) {
    const evidence = gather(record, history);
    const learned = this.#learned(record);
    if (Math.abs(learned) >= 0.1) {
      const text = `mirip data yang ditandai ${learned > 0 ? 'spam' : 'asli'}`;
      evidence.push({ kind: 'belajar', bits: learned, text });
    }
    const total = evidence.reduce((sum, e) => sum + e.bits, 0);
    return [Math.floor(total * 1e9 + 0.5) / 1e9, evidence];
  }

  score(record, history = []) {
    const [total, evidence] = this.#bits(record, asHistory(history));
    const score = Math.floor(100 / (1 + 2 ** -clip(total + PRIOR_BITS, -50, 50)) + 0.5);
    let pValue = null;
    let level = score >= 90 ? 'tinggi' : score >= 30 ? 'sedang' : 'rendah';
    if (this.#calibration.length) {
      let above = this.#calibration.length;
      while (above > 0 && this.#calibration[this.#calibration.length - above] < total) above--;
      pValue = (1 + above) / (1 + this.#calibration.length);
      level = pValue <= 0.01 ? 'tinggi' : pValue <= 0.05 ? 'sedang' : 'rendah';
    }
    evidence.sort((a, b) => Math.abs(b.bits) - Math.abs(a.bits));
    return { score, level, pValue, evidence };
  }

  /** Catat satu keputusan reviewer. Panggil calibrate() lagi sesudahnya. */
  learn(record, spam) {
    const side = spam ? 1 : 0;
    for (const key of pieces(record)) {
      this.#counts[side].set(key, (this.#counts[side].get(key) ?? 0) + 1);
      this.#totals[side]++;
    }
    this.#calibration = [];
  }

  /** Atur batas dari merchant asli yang TIDAK dipakai di learn(). */
  calibrate(accepted, history = []) {
    const index = asHistory(history);
    this.#calibration = Array.from(accepted, (x) => this.#bits(x, index)[0]).sort((a, b) => a - b);
  }

  /** Dipakai JSON.stringify(). Modelnya bisa dibaca versi Python, PHP, dan Go. */
  toJSON() {
    const [asli, spam] = this.#counts.map((counts) => Object.fromEntries(counts));
    return { asli, spam, calibration: this.#calibration };
  }

  static fromJSON(state) {
    const scorer = new Scorer();
    [state.asli, state.spam].forEach((counts, side) => {
      for (const [key, n] of Object.entries(counts)) {
        scorer.#counts[side].set(Number(key), n);
        scorer.#totals[side] += n;
      }
    });
    scorer.#calibration = [...state.calibration].sort((a, b) => a - b);
    return scorer;
  }
}
