<?php

declare(strict_types=1);

namespace Nirabal;

final class Evidence
{
    /** @param float $bits positif mengarah ke spam, negatif ke data asli */
    public function __construct(
        public readonly string $kind,
        public readonly float $bits,
        public readonly string $text,
    ) {
    }
}
