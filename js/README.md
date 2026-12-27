# nirabal

Menilai data pendaftaran yang tampak dummy atau spam, misalnya pengajuan KYC merchant. Tanpa dependensi dan tanpa koneksi jaringan.

```js
import { Scorer } from 'nirabal';

const { score, level, evidence } = new Scorer().score({
  company: 'PT Probe Merchant',
  nib: '1234567890123',
}); // 100, 'tinggi', [...]
```

Status: alfa. Pakai untuk mengurutkan antrean tinjauan, bukan menolak otomatis.

[Dokumentasi lengkap](https://github.com/ptkrisnaanggara/nirabal#readme) · MIT
