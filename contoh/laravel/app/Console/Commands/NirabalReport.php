<?php

namespace App\Console\Commands;

use App\Models\MerchantApplication;
use Illuminate\Console\Command;

class NirabalReport extends Command
{
    protected $signature = 'nirabal:report {--days=30 : Pengajuan beberapa hari terakhir}';

    protected $description = 'Bandingkan skor nirabal dengan keputusan reviewer';

    public function handle(): int
    {
        $rows = MerchantApplication::query()
            ->whereIn('status', ['accepted', 'spam'])
            ->whereNotNull('spam_level')
            ->where('created_at', '>=', now()->subDays((int) $this->option('days')))
            ->selectRaw('status, spam_level, count(*) as total')
            ->groupBy('status', 'spam_level')
            ->toBase()
            ->get();

        $table = [];
        foreach (['accepted' => 'Diterima', 'spam' => 'Spam'] as $status => $label) {
            $counts = $rows->where('status', $status)->pluck('total', 'spam_level');
            $sum = (int) $counts->sum();
            $cells = array_map(function (string $level) use ($counts, $sum) {
                $count = (int) $counts->get($level, 0);

                return $sum ? sprintf('%d (%.1f%%)', $count, 100 * $count / $sum) : '0';
            }, ['rendah', 'sedang', 'tinggi']);
            $table[] = [$label, $sum, ...$cells];
        }
        $this->table(['Keputusan reviewer', 'Jumlah', 'Rendah', 'Sedang', 'Tinggi'], $table);
        $this->line('Salah tuduh: baris Diterima, kolom Sedang dan Tinggi. Lolos: baris Spam, kolom Rendah.');

        return self::SUCCESS;
    }
}
