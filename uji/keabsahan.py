"""Periksa janji kalibrasi: salah tuduh rata-rata tidak melebihi target."""

import random
import statistics
from bisect import bisect_left

from belajar import LANGUAGE
from evaluasi import CALIBRATE, TEST, real

from nirabal import Scorer

r = random.Random(1)
scorer = Scorer(LANGUAGE)
bits = [scorer.bits(real(r, x))[0] for x in CALIBRATE + TEST]
n = len(CALIBRATE)
for target in (0.01, 0.05):
    rates = []
    for _ in range(2000):
        r.shuffle(bits)
        known, new = sorted(bits[:n]), bits[n:]
        rates.append(sum((1 + n - bisect_left(known, x)) / (1 + n) <= target for x in new) / len(new))
    rates.sort()
    print(f"target {target:.0%}: rata-rata {statistics.mean(rates):.1%}, rentang 95% {rates[50]:.1%}-{rates[1950]:.1%}")
