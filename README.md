# nirabal

**Saring data abal-abal sebelum masuk sistem.** nirabal menilai data pendaftaran yang tampak dummy atau spam, misalnya pengajuan KYC merchant, lalu menjelaskan alasannya. Tersedia untuk Python, JavaScript/TypeScript, PHP, dan Go.

**[Coba demonya di browser](https://ptkrisnaanggara.github.io/nirabal/)**, datanya tidak dikirim ke mana pun.

[![CI](https://github.com/ptkrisnaanggara/nirabal/actions/workflows/ci.yml/badge.svg)](https://github.com/ptkrisnaanggara/nirabal/actions/workflows/ci.yml) ![Lisensi MIT](https://img.shields.io/badge/lisensi-MIT-2ea44f) ![Status alfa](https://img.shields.io/badge/status-alfa-orange)

```console
$ echo '{"company": "PT Probe Merchant", "nib": "1234567890123"}' | python -m nirabal
Skor 100/100 (tinggi, belum dikalibrasi)
   +20.0 bit  nib     angkanya berpola, bukan acak
    +7.0 bit  kata    nama memakai kata uji coba
    -0.5 bit  nama    nama wajar
```

Namanya gabungan *nir* (tanpa) dan *abal* (dari "abal-abal"). Saudaranya, [nirnama](https://github.com/ptkrisnaanggara/nirnama), menyamarkan data pribadi.

**Status: alfa.** Akurasinya belum diukur pada data pendaftaran asli; lihat [batasan pengujian](#batasan-pengujian).

## Pasang

Tanpa dependensi dan tanpa koneksi jaringan.

| Bahasa | Butuh | Cara pasang |
|---|---|---|
| Python | 3.10+ | `pip install nirabal` |
| JavaScript/TypeScript | Node.js 20+ | `npm install nirabal` |
| PHP | 8.1+ | `composer require ptkrisnaanggara/nirabal` |
| Go | 1.21+ | `go get github.com/ptkrisnaanggara/nirabal/go` |

**Semua bahasa harus memberi hasil yang sama:** CI menguji keempatnya dengan [kasus yang sama](https://github.com/ptkrisnaanggara/nirabal/blob/main/spec/cases.json), dengan Python sebagai acuan. Bentuk modelnya juga sama, jadi model yang dilatih di Python bisa dipakai di bahasa lain. Perintah terminal hanya ada di Python.

## Pakai

### Python

```python
from nirabal import Scorer

penilai = Scorer()
hasil = penilai.score({"company": "PT Probe Merchant", "nib": "1234567890123"})
hasil.score, hasil.level, hasil.evidence

penilai.learn(data, spam=True)  # keputusan reviewer
penilai.calibrate(merchant_diterima)  # data asli yang TIDAK dipakai di learn()
penilai.save("model.json")
```

### JavaScript dan TypeScript

```js
import { History, Scorer } from 'nirabal';

const penilai = new Scorer(); // atau Scorer.fromJSON(JSON.parse(teksModel))
const riwayat = new History(kirimanLama);
const { score, level, evidence } = penilai.score(data, riwayat);
riwayat.add(data);
```

### PHP

```php
use Nirabal\History;
use Nirabal\Scorer;

$penilai = new Scorer(); // atau Scorer::fromJson($teksModel)
$hasil = $penilai->score($data, new History($kirimanLama));
echo $hasil->score, $hasil->level;
```

Di PHP-FPM, `History` hilang setelah tiap permintaan. Isi ulang dari basis data, cukup dengan kiriman tujuh hari terakhir ditambah kiriman lama yang email, nomor, atau perangkatnya sama.

Memakai Laravel? Lihat [contoh lengkapnya](https://github.com/ptkrisnaanggara/nirabal/tree/main/contoh/laravel): antrean, laporan, dan pelatihan dari keputusan reviewer.

### Go

```go
import nirabal "github.com/ptkrisnaanggara/nirabal/go"

var penilai nirabal.Scorer // atau json.Unmarshal(model, &penilai)
riwayat := nirabal.NewHistory(kirimanLama...)
hasil := penilai.Score(nirabal.Record{"company": "PT Probe Merchant"}, riwayat)
```

### Field

Field data: `merchant`, `company`, `nib`, `npwp`, `email`, `phone`. Semuanya boleh kosong. Dari terminal: `python -m nirabal model.json < data.json`.

### Riwayat dan perilaku

Spam yang isinya rapi baru terlihat dari cara pengirimannya. Simpan riwayat, lalu sertakan field berikut jika ada:

| Field | Isi |
|---|---|
| `submitted_at` | Waktu kirim, ISO 8601 atau detik epoch. Tanpa zona waktu dianggap UTC |
| `ip` | IP pengirim yang sebenarnya, bukan IP proxy atau load balancer |
| `user_agent` | User agent pengirim. Jangan kirim field ini jika tidak dicatat, karena nilai kosong dianggap mencurigakan |
| `device` | ID perangkat atau cookie, jika ada |

```python
from nirabal import History

riwayat = History(kiriman_lama)  # muat sekali saat aplikasi mulai
hasil = penilai.score(data, riwayat)
riwayat.add(data)  # setelah dinilai
```

Kalibrasi harus memakai field dan riwayat yang sejenis: `penilai.calibrate(merchant_diterima, history=riwayat)`. Lonjakan baru dihitung setelah riwayatnya mencakup tiga hari.

`History` menyimpan email, nomor, dan IP di memori, dan tidak menulisnya ke disk. IP dan ID perangkat dapat tergolong data pribadi.

**Pakai untuk mengurutkan antrean tinjauan, bukan menolak otomatis.**

## Metode

Setiap bukti dihitung sebagai log2 rasio kemungkinan (bit), lalu dijumlahkan.

| Lapisan | Metode | Dasar |
|---|---|---|
| NIB, NPWP, HP | Signifikansi algoritmik: angka yang bisa ditulis sebagai pola pendek hampir pasti bukan acak. Peluang angka acak mendapat >= b bit paling besar 2^-b | [Milosavljevic & Jurka 1993](https://www.bohrium.com/paper-details/discovering-simple-dna-sequences-by-the-algorithmic-significance-method/812030570472144898-9134) |
| Nama | Model bahasa huruf dari 4.455 nama Indonesia, dibandingkan dengan model ketikan asal di keyboard | n-gram dengan pemulusan Witten-Bell |
| Belajar dari reviewer | Naive Bayes potongan 2-4 huruf dari nama dan email | [Freeman 2013, LinkedIn](https://dsmfreeman.github.io/papers/namespam.pdf): salah tuduh 3,3%, sebelumnya 7,0% dengan regex |
| Kaitan antar kiriman | Email, HP, NIB, NPWP yang sama, dan nama yang mirip | Terinspirasi [Xiao, Freeman & Hwa 2015](https://dsmfreeman.github.io/papers/clustering.pdf): AUC 0,98 per kelompok |
| IP | Jumlah usaha lain dari IP yang sama dalam 24 jam, dengan uji Poisson. Bobotnya kecil di awal karena operator seluler sering membagi satu IP | Rata-rata wajarnya perkiraan kami |
| Lonjakan | Kiriman satu jam terakhir dibandingkan dengan tujuh hari sebelumnya, dengan sebaran binomial negatif | Statistik standar untuk data cacahan |
| Batas salah tuduh | p-value konformal dari merchant asli | [Bates dkk. 2023](https://arxiv.org/abs/2104.08279) |

Bobot kata uji coba, pola email, kaitan antar kiriman, dan perilaku masih perkiraan kami, belum diukur dari data KYC.

## Hasil uji

Diuji pada 365 nama perusahaan Indonesia asli yang tidak pernah dilihat model. Kurung siku: selang kepercayaan 95%.

| | Aturan lama | nirabal, p <= 1% |
|---|---:|---:|
| Perusahaan asli salah tuduh | 1% [0-2] | 2% [1-4] |
| Nama ketikan asal, nomor acak | 51% | 97% [95-98] |
| Nama asli, hanya NIB yang malas | 70% | 100% [99-100] |
| 25 contoh sulit tulisan tangan | 60% | 100% [87-100] |
| Spam rapi buatan Faker, tanpa label | 0% | 0% [0-2] |

Spam rapi baru tertangkap setelah belajar atau jika saling terkait (batas salah tuduh 5%):

- 100 label: 72%; 300 label: 86%. Setara naive Bayes dan regresi logistik scikit-learn pada titik ini, tetapi AUC-nya sedikit di bawah (0,957 dan 0,975 pada 300 label).
- Email Gmail atau HP yang sama: 100% mulai kiriman kedua. Nama satu pola: 72% mulai kiriman ketiga.
- Spam rapi yang isinya semua berbeda: 1%. **Isi data saja tidak cukup**, jadi perlu sinyal perilaku.

Gelombang 20 spam rapi yang isinya semua berbeda, dengan salah tuduh 5%:

| Cara mengirim | Tanpa perilaku | Dengan perilaku |
|---|---:|---:|
| Semua dari satu IP | 1% | 92% [87-96] |
| Satu perangkat, IP diganti-ganti | 1% | 95% [90-97] |
| Lewat skrip, IP diganti-ganti | 2% | 100% [98-100] |
| Semua diganti, dikirim dalam satu jam | 2% | 68% [61-75] |
| Semua diganti, disebar tiga hari | 1% | 1% [0-3] |

Yang terakhir tetap lolos. Untuk itu perlu OTP, dokumen, atau cek NIB ke OSS.

Menilai satu data butuh di bawah 1 ms, termasuk dengan riwayat 50.000 kiriman.

## Batasan pengujian

- Nama perusahaannya asli, tetapi **NIB, NPWP, HP, sebagian email, dan semua spamnya buatan**. Ini bukan akurasi di produksi.
- Contoh sulit ditulis oleh pembuat modelnya, dan perusahaan di Wikidata cenderung besar. Usaha kecil belum terwakili.
- Janji salah tuduh berlaku rata-rata dan hanya jika merchant baru serupa dengan data kalibrasi. Dengan `history`, teorinya tidak menjamin penuh. Hasil ukurnya rata-rata 4,4% untuk target 5% dan 0,8% untuk target 1% (30 simulasi), tetapi satu simulasi bisa mencapai 7,4%.
- IP, perangkat, dan jam kirim pada pengujian semuanya buatan. Promo atau acara pendaftaran dapat terbaca sebagai lonjakan.

Ulangi: `pip install faker scikit-learn nirnama`, lalu `PYTHONPATH=. python uji/evaluasi.py` (juga `belajar.py`, `kelompok.py`, `perilaku.py`, `kecepatan.py`, `keabsahan.py`, `keabsahan_riwayat.py`, `keabsahan_perilaku.py`).

## Kontribusi

Python adalah acuan: ubah di sana dulu, jalankan `PYTHONPATH=. python scripts/sync_ports.py`, lalu sesuaikan `js/`, `php/`, dan `go/` sampai tesnya lolos.

Contoh spam yang lolos atau data asli yang salah tuduh paling membantu. **Jangan kirim data milik orang sungguhan**; ganti dengan data buatan yang polanya sama.

## Lisensi

[MIT](https://github.com/ptkrisnaanggara/nirabal/blob/main/LICENSE). Nama perusahaan dan orang di `uji/data` berasal dari [Wikidata](https://www.wikidata.org/) (CC0). Data spamnya buatan.
