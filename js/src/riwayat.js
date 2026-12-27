import {
  canonicalEmail, cleanName, digits, distinctive, field, nationalPhone, similarity, strip,
} from './bukti.js';

const HOUR = 3600;
const IP_WINDOW = 24 * HOUR;
const NAME_WINDOW = 7 * 24 * HOUR;
const BASELINE_HOURS = 7 * 24;
const MIN_BASELINE_HOURS = 3 * 24;
const SIMILAR = 0.5;
const RECENT = 2000;
export const ENOUGH = 5;

const MAKERS = Object.entries({
  email: canonicalEmail, phone: nationalPhone, nib: digits, npwp: digits, device: strip,
});
const ISO =
  /^([0-9]{4})-([0-9]{2})-([0-9]{2})(?:[T ]([0-9]{2}):([0-9]{2})(?::([0-9]{2})(\.[0-9]{1,9})?)?(Z|[+-][0-9]{2}:?[0-9]{2})?)?$/;
const EPOCH = /^-?[0-9]{1,15}(?:\.[0-9]{1,9})?$/;

/** Baca ISO 8601, Date, atau detik epoch. Waktu tanpa zona dianggap UTC. */
export function parseTime(value) {
  if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value.getTime() / 1000;
  const text = strip(String(value ?? ''));
  if (EPOCH.test(text)) return Number(text);
  const match = ISO.exec(text);
  if (!match) return null;
  const [year, month, day, hour, minute, second] = match.slice(1, 7).map((x) => Number(x ?? 0));
  const moment = new Date(0);
  moment.setUTCFullYear(year, month - 1, day);
  const valid =
    year > 0 && moment.getUTCMonth() === month - 1 && moment.getUTCDate() === day &&
    hour < 24 && minute < 60 && second < 60;
  if (!valid) return null;
  let seconds = moment.getTime() / 1000 + hour * HOUR + minute * 60 + second + Number(match[7] ?? 0);
  const zone = match[8];
  if (zone && zone !== 'Z') {
    const offset = Number(zone.slice(1, 3)) * HOUR + Number(zone.slice(-2)) * 60;
    seconds -= zone[0] === '+' ? offset : -offset;
  }
  return seconds;
}

function ipv4(text) {
  const parts = text.split('.');
  if (parts.length !== 4 || !parts.every((x) => /^(?:0|[1-9][0-9]{0,2})$/.test(x) && Number(x) < 256)) {
    return null;
  }
  return parts.map(Number);
}

/** Delapan kelompok 16 bit, atau null jika bukan IPv6. */
function ipv6(text) {
  const halves = text.split('::');
  if (halves.length > 2) return null;
  const groups = [];
  for (const [h, half] of halves.entries()) {
    const list = [];
    const parts = half === '' ? [] : half.split(':');
    for (const [i, part] of parts.entries()) {
      if (/^[0-9a-f]{1,4}$/i.test(part)) {
        list.push(parseInt(part, 16));
      } else {
        const tail = h === halves.length - 1 && i === parts.length - 1 ? ipv4(part) : null;
        if (!tail) return null;
        list.push(tail[0] * 256 + tail[1], tail[2] * 256 + tail[3]);
      }
    }
    groups.push(list);
  }
  if (halves.length === 1) return groups[0].length === 8 ? groups[0] : null;
  const missing = 8 - groups[0].length - groups[1].length;
  return missing < 1 ? null : [...groups[0], ...Array(missing).fill(0), ...groups[1]];
}

function internal([a, b]) {
  return (
    a === 0 || a === 10 || a === 127 || (a === 100 && b >= 64 && b < 128) || (a === 169 && b === 254) ||
    (a === 172 && b >= 16 && b < 32) || (a === 192 && b === 168)
  );
}

/** Alamat IPv4 apa adanya; IPv6 per /64. Alamat jaringan dalam menjadi teks kosong. */
export function network(value) {
  const text = strip(value);
  let four = ipv4(text);
  if (!four) {
    const six = text.includes(':') ? ipv6(text) : null;
    if (!six) return '';
    if (six.slice(0, 5).every((x) => x === 0) && six[5] === 0xffff) {
      four = [six[6] >> 8, six[6] & 255, six[7] >> 8, six[7] & 255];
    } else {
      const first = six[0];
      if (six.slice(0, 4).every((x) => x === 0)) return '';
      if ((first & 0xfe00) === 0xfc00 || (first & 0xffc0) === 0xfe80) return '';
      return `${six.slice(0, 4).map((x) => x.toString(16).padStart(4, '0')).join('')}/64`;
    }
  }
  return internal(four) ? '' : four.join('.');
}

const companyOf = (record) => cleanName(field(record, 'company') || field(record, 'merchant'));

/** Posisi pertama yang nilainya >= target (atau > target jika `after`). */
function search(list, target, after = false, key = (x) => x) {
  let low = 0;
  let high = list.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    const value = key(list[middle]);
    if (value < target || (after && value === target)) low = middle + 1;
    else high = middle;
  }
  return low;
}

function insert(list, item, key = (x) => x) {
  if (!list.length || key(list[list.length - 1]) <= key(item)) list.push(item);
  else list.splice(search(list, key(item), true, key), 0, item);
}

function bucket(map, key) {
  let list = map.get(key);
  if (!list) map.set(key, (list = []));
  return list;
}

/** Riwayat kiriman yang diindeks. Panggil add() setelah tiap kiriman dinilai. */
export class History {
  #size = 0;
  #names = new Map();
  #grams = [];
  #seen = [];
  #byGram = new Map();
  #byKey = new Map();
  #byIp = new Map();
  #times = [];

  constructor(records = []) {
    for (const record of records) this.add(record);
  }

  get size() {
    return this.#size;
  }

  add(record) {
    this.#size++;
    const name = companyOf(record);
    let number = this.#names.get(name);
    if (number === undefined) {
      number = this.#grams.length;
      this.#names.set(name, number);
      this.#grams.push(distinctive(name));
      this.#seen.push([]);
      for (const gram of this.#grams[number]) bucket(this.#byGram, gram).push(number);
    }
    for (const [key, make] of MAKERS) {
      const value = make(field(record, key));
      if (!value) continue;
      const owners = bucket(this.#byKey, `${key}\0${value}`);
      // Satu lebih banyak dari yang dibutuhkan, karena usaha sendiri tidak dihitung.
      if (owners.length <= ENOUGH && !owners.includes(number)) owners.push(number);
    }
    const time = parseTime(record.submitted_at);
    if (time === null) return;
    insert(this.#times, time);
    insert(this.#seen[number], time);
    const ip = network(field(record, 'ip'));
    if (ip) insert(bucket(this.#byIp, ip), [time, number], (row) => row[0]);
  }

  /** Jumlah usaha lain yang memakai identitas yang sama, per field (paling banyak 5). */
  shared(record) {
    const me = this.#names.get(companyOf(record));
    const result = [];
    for (const [key, make] of MAKERS) {
      const value = make(field(record, key));
      const owners = value ? (this.#byKey.get(`${key}\0${value}`) ?? []) : [];
      const others = owners.filter((number) => number !== me).length;
      if (others) result.push([key, Math.min(others, ENOUGH)]);
    }
    return result;
  }

  /** Jumlah usaha terbaru lain yang namanya mirip (paling banyak 5). */
  similar(record) {
    const name = companyOf(record);
    const grams = distinctive(name);
    const oldest = this.#grams.length - RECENT;
    const time = parseTime(record.submitted_at);
    const me = this.#names.get(name);
    const count = (gram) => this.#byGram.get(gram)?.length ?? 0;
    // Nama yang mirip pasti memuat salah satu dari beberapa potongan terlangka.
    const needed = grams.size - Math.ceil(SIMILAR * grams.size) + 1;
    const rarest = [...grams].sort((a, b) => count(a) - count(b) || (a < b ? -1 : 1)).slice(0, needed);
    const checked = new Set();
    let found = 0;
    for (const gram of rarest) {
      const numbers = this.#byGram.get(gram) ?? [];
      for (let i = numbers.length - 1; i >= 0 && numbers[i] >= oldest; i--) {
        const number = numbers[i];
        if (number === me || checked.has(number)) continue;
        checked.add(number);
        if (this.#active(number, time) && similarity(grams, this.#grams[number]) >= SIMILAR) found++;
        if (found === ENOUGH) return found;
      }
    }
    return found;
  }

  #active(number, time) {
    const seen = this.#seen[number];
    if (time === null || !seen.length) return true;
    const last = search(seen, time, true);
    return last > 0 && seen[last - 1] >= time - NAME_WINDOW;
  }

  /** Jumlah usaha lain dari IP yang sama dalam 24 jam terakhir (paling banyak 5). */
  sameIp(record) {
    const time = parseTime(record.submitted_at);
    const ip = network(field(record, 'ip'));
    if (time === null || !ip) return 0;
    const rows = this.#byIp.get(ip) ?? [];
    const me = this.#names.get(companyOf(record));
    const others = new Set();
    for (let i = search(rows, time, true, (row) => row[0]) - 1; i >= 0; i--) {
      if (rows[i][0] < time - IP_WINDOW || others.size === ENOUGH) break;
      if (rows[i][1] !== me) others.add(rows[i][1]);
    }
    return others.size;
  }

  /** Jumlah kiriman satu jam terakhir dan keanehannya dalam bit. */
  surge(record) {
    const time = parseTime(record.submitted_at);
    if (time === null || !this.#times.length) return [0, 0];
    const hours = Math.min(BASELINE_HOURS, Math.trunc((time - this.#times[0]) / HOUR) - 1);
    if (hours < MIN_BASELINE_HOURS) return [0, 0];
    const counts = [];
    let edge = search(this.#times, time);
    for (let h = 1; h < hours + 2; h++) {
      const next = search(this.#times, time - h * HOUR);
      counts.push(edge - next);
      edge = next;
    }
    const [now, ...past] = counts;
    const mean = Math.max(past.reduce((a, b) => a + b, 0) / past.length, 0.1);
    const variance = past.reduce((sum, c) => sum + (c - mean) ** 2, 0) / past.length;
    return [now, -Math.log2(Math.max(tail(now, mean, variance), 1e-12))];
  }
}

/** Peluang mendapat paling sedikit `count` pada sebaran binomial negatif. */
function tail(count, mean, variance) {
  const size = (mean * mean) / Math.max(variance - mean, mean * 0.01);
  const keep = size / (size + mean);
  let term = keep ** size;
  let below = 0;
  for (let k = 0; k < count; k++) {
    below += term;
    term *= ((k + size) / (k + 1)) * (1 - keep);
    if (term < 1e-15 && k > mean) break;
  }
  return Math.max(0, 1 - below);
}

export function poissonBits(count, mean) {
  let below = 0;
  let term = Math.exp(-mean);
  for (let k = 0; k < count; k++) {
    below += term;
    term *= mean / (k + 1);
  }
  return -Math.log2(Math.max(1 - below, 1e-12));
}
