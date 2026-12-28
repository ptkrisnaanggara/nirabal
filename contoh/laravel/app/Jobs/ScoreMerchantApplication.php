<?php

namespace App\Jobs;

use App\Models\MerchantApplication;
use App\Services\SpamScorer;
use Illuminate\Contracts\Queue\ShouldQueue;
use Illuminate\Foundation\Queue\Queueable;

/** Hanya mencatat skor. Status pengajuan tetap diputuskan reviewer. */
class ScoreMerchantApplication implements ShouldQueue
{
    use Queueable;

    public int $tries = 3;

    public bool $deleteWhenMissingModels = true;

    public function __construct(public MerchantApplication $application)
    {
        $this->afterCommit();
    }

    public function handle(SpamScorer $scorer): void
    {
        $result = $scorer->score($this->application->id);
        $this->application->forceFill([
            'spam_score' => $result->score,
            'spam_level' => $result->level,
            'spam_evidence' => $result->evidence,
        ])->save();
    }
}
