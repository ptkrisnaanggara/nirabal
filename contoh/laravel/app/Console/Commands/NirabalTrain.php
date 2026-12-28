<?php

namespace App\Console\Commands;

use App\Services\SpamScorer;
use Illuminate\Console\Command;
use Illuminate\Support\Facades\File;
use Nirabal\Scorer;

class NirabalTrain extends Command
{
    // Batas 1% butuh paling sedikit 99 merchant asli.
    private const CALIBRATION = 300;

    private const MIN_CALIBRATION = 100;

    private const MIN_LEARNED = 50;

    protected $signature = 'nirabal:train';

    protected $description = 'Latih nirabal dari keputusan reviewer';

    public function handle(): int
    {
        $accepted = SpamScorer::table()->where('status', 'accepted')->latest('id')->limit(20_000)->get();
        $spam = SpamScorer::table()->where('status', 'spam')->latest('id')->limit(20_000)->get();
        if ($accepted->count() < self::MIN_CALIBRATION + self::MIN_LEARNED || $spam->count() < self::MIN_LEARNED) {
            $this->warn(sprintf(
                'Belum dilatih: ada %d diterima dan %d spam, butuh %d dan %d.',
                $accepted->count(), $spam->count(), self::MIN_CALIBRATION + self::MIN_LEARNED, self::MIN_LEARNED,
            ));

            return self::FAILURE;
        }

        // Merchant terbaru untuk kalibrasi, karena paling mirip dengan yang akan datang.
        $size = min(self::CALIBRATION, max(self::MIN_CALIBRATION, intdiv($accepted->count(), 3)));
        $scorer = new Scorer;
        foreach ($accepted->skip($size) as $row) {
            $scorer->learn(SpamScorer::record($row), false);
        }
        foreach ($spam as $row) {
            $scorer->learn(SpamScorer::record($row), true);
        }

        // Tiap merchant dikalibrasi dengan riwayat sebelum ia mendaftar, sama seperti saat dinilai.
        $values = [];
        foreach ($accepted->take($size) as $row) {
            $one = clone $scorer;
            $one->calibrate([SpamScorer::record($row)], SpamScorer::history($row));
            $values[] = $one->jsonSerialize()['calibration'][0];
        }
        $model = [...$scorer->jsonSerialize(), 'calibration' => $values];

        File::ensureDirectoryExists(dirname(SpamScorer::modelPath()));
        File::replace(SpamScorer::modelPath(), json_encode($model, JSON_THROW_ON_ERROR | JSON_PRESERVE_ZERO_FRACTION));
        $this->info(sprintf(
            'Selesai: belajar dari %d diterima dan %d spam, dikalibrasi dengan %d.',
            $accepted->count() - $size, $spam->count(), $size,
        ));

        return self::SUCCESS;
    }
}
