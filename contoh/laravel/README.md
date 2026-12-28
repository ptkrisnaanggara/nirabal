# nirabal di Laravel

Contoh penilaian pendaftaran merchant untuk Laravel. Diuji di Laravel 13 dan PHP 8.3 dengan SQLite.

**Mode catat saja:** skor dihitung di antrean setelah data tersimpan, lalu dicatat. Status merchant tidak pernah diubah, dan pendaftar tidak melihat skornya.

## Pasang

```console
composer require ptkrisnaanggara/nirabal
```

Salin isi folder `app`, `database`, dan `tests` ke proyekmu, lalu tambahkan rute di `routes/web.php`:

```php
Route::post('/pengajuan-merchant', [MerchantApplicationController::class, 'store']);
```

```console
php artisan migrate
php artisan test --filter=NirabalTest
php artisan queue:work
```

Sudah punya tabel sendiri? Tambahkan saja kolom `email_key`, `phone_key`, `ip`, `user_agent`, `device`, dan `spam_*` beserta indeksnya, lalu ganti nama tabel dan model di contoh ini.

**Aplikasi di belakang Cloudflare, Nginx, atau load balancer:** atur [trusted proxies](https://laravel.com/docs/requests#configuring-trusted-proxies). Tanpa itu, semua pendaftar tampak memakai IP yang sama atau IP-nya bisa dipalsukan.

## Isi

| Berkas | Tugas |
|---|---|
| `MerchantApplicationController` | Menyimpan data, IP, user agent, dan cookie perangkat, lalu mengirim job |
| `ScoreMerchantApplication` | Menghitung dan mencatat skor di antrean |
| `SpamScorer` | Mengambil riwayat 8 hari terakhir, ditambah kiriman lama yang identitasnya sama |
| `nirabal:report` | Membandingkan skor dengan keputusan reviewer |
| `nirabal:train` | Melatih model dari keputusan reviewer |

## Pakai

1. Urutkan antrean tinjauan:

   ```php
   MerchantApplication::where('status', 'pending')->orderByDesc('spam_score')->paginate();
   ```

2. Reviewer mengisi `status` dengan `accepted`, `spam`, atau `rejected`. Pakai `rejected` untuk penolakan karena alasan lain, supaya tidak dipelajari sebagai spam.

   ```php
   $application->forceFill(['status' => 'spam'])->save();
   ```

3. Setelah beberapa minggu, lihat salah tuduh dan yang lolos dengan `php artisan nirabal:report`.
4. Setelah ada 150 merchant diterima dan 50 spam, jalankan `php artisan nirabal:train`. Jadwalkan mingguan jika hasilnya membaik. Modelnya disimpan di `storage/app/private/nirabal.json`; jika server lebih dari satu, salin ke semuanya.

## Kecepatan

Riwayat dibaca ulang dari basis data untuk tiap penilaian:

| Kiriman dalam 8 hari | Waktu per penilaian | Memori |
|---:|---:|---:|
| 2.000 | 50 ms | 58 MB |
| 20.000 | 0,6 detik | 122 MB |
| 50.000 | 1,5 detik | 221 MB |

Mulai sekitar 20.000, jalankan worker dengan `--memory=512`. Tanpa itu, worker berhenti dan harus dihidupkan lagi oleh Supervisor.

## Data pribadi

IP, user agent, dan ID perangkat dapat tergolong data pribadi. Sebutkan di kebijakan privasi dan hapus berkala. Model hasil latihan hanya menyimpan hitungan potongan huruf yang sudah di-hash, bukan teks aslinya.
