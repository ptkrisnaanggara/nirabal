<?php

declare(strict_types=1);

namespace Nirabal;

final class Result
{
    /**
     * @param string $level rendah, sedang, atau tinggi
     * @param float|null $pValue null jika belum dikalibrasi
     * @param list<Evidence> $evidence
     */
    public function __construct(
        public readonly int $score,
        public readonly string $level,
        public readonly ?float $pValue,
        public readonly array $evidence,
    ) {
    }
}
