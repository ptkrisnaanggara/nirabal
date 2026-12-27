/** Semua field boleh kosong. Jangan isi `user_agent` jika tidak dicatat. */
export interface SubmissionRecord {
  merchant?: string | null;
  company?: string | null;
  nib?: string | null;
  npwp?: string | null;
  email?: string | null;
  phone?: string | null;
  /** ISO 8601, Date, atau detik epoch. Tanpa zona waktu dianggap UTC. */
  submitted_at?: string | number | Date | null;
  /** IP pengirim yang sebenarnya, bukan IP proxy. */
  ip?: string | null;
  user_agent?: string | null;
  device?: string | null;
}

export interface Evidence {
  kind: string;
  /** Positif mengarah ke spam, negatif ke data asli. */
  bits: number;
  text: string;
}

export interface Result {
  score: number;
  level: 'rendah' | 'sedang' | 'tinggi';
  /** null jika belum dikalibrasi. */
  pValue: number | null;
  evidence: Evidence[];
}

export interface ModelState {
  asli: { [slot: string]: number };
  spam: { [slot: string]: number };
  calibration: number[];
}

export class History {
  constructor(records?: Iterable<SubmissionRecord>);
  readonly size: number;
  /** Panggil setelah tiap kiriman dinilai. */
  add(record: SubmissionRecord): void;
}

export class Scorer {
  score(record: SubmissionRecord, history?: History | Iterable<SubmissionRecord>): Result;
  /** Catat keputusan reviewer. Panggil calibrate() lagi sesudahnya. */
  learn(record: SubmissionRecord, spam: boolean): void;
  /** Pakai merchant asli yang tidak dipakai di learn(). */
  calibrate(accepted: Iterable<SubmissionRecord>, history?: History | Iterable<SubmissionRecord>): void;
  toJSON(): ModelState;
  static fromJSON(state: ModelState): Scorer;
}
