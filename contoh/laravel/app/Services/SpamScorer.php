<?php

namespace App\Services;

use Generator;
use Illuminate\Database\Query\Builder;
use Illuminate\Support\Carbon;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\File;
use Nirabal\History;
use Nirabal\Result;
use Nirabal\Scorer;

class SpamScorer
{
    private const FIELDS = ['merchant', 'company', 'nib', 'npwp', 'email', 'phone', 'ip', 'user_agent', 'device'];

    private const KEYS = ['email_key', 'phone_key', 'nib', 'npwp', 'device'];

    // Lonjakan dibandingkan dengan tujuh hari sebelumnya, ditambah jam yang sedang berjalan.
    private const DAYS = 8;

    public static function modelPath(): string
    {
        return storage_path('app/private/nirabal.json');
    }

    public function score(int $id): Result
    {
        $row = self::table()->find($id) ?? throw new \RuntimeException("Pengajuan $id tidak ada.");
        // Model dibaca tiap kali, supaya worker yang lama hidup ikut memakai hasil latihan terbaru.
        $path = self::modelPath();
        $scorer = is_file($path) ? Scorer::fromJson(File::get($path)) : new Scorer;

        return $scorer->score(self::record($row), self::history($row));
    }

    /**
     * Data untuk nirabal, dengan waktu apa adanya dari basis data.
     *
     * @return array<string, string>
     */
    public static function record(object $row): array
    {
        // Kolom NULL dibuang, karena user agent kosong berarti "dikirim tanpa user agent".
        return array_filter(
            [...array_intersect_key((array) $row, array_flip(self::FIELDS)), 'submitted_at' => $row->created_at],
            fn ($value) => $value !== null,
        );
    }

    /** Riwayat sampai sebelum kiriman ini: yang terbaru, ditambah kiriman lama yang identitasnya sama. */
    public static function history(object $row): History
    {
        return new History((function () use ($row): Generator {
            $since = Carbon::parse($row->created_at)->subDays(self::DAYS)->toDateTimeString();
            foreach (self::KEYS as $key) {
                if ($row->$key !== null) {
                    $old = self::table()->where($key, $row->$key)->where('created_at', '<', $since);
                    yield from $old->where('id', '<', $row->id)->latest('id')->limit(50)->get()->map(self::record(...));
                }
            }
            $recent = self::table()->where('created_at', '>=', $since)->where('id', '<', $row->id);
            foreach ($recent->orderBy('id')->cursor() as $earlier) {
                yield self::record($earlier);
            }
        })());
    }

    public static function table(): Builder
    {
        return DB::table('merchant_applications')
            ->select(['id', 'created_at', 'email_key', 'phone_key', ...self::FIELDS]);
    }
}
