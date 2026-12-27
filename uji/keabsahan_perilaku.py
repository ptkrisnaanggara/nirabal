"""Salah tuduh saat semua sinyal dipakai, dirata-ratakan atas beberapa simulasi 30 hari."""

import random
import statistics
import sys

from belajar import LANGUAGE
from evaluasi import CALIBRATE, TEST
from perilaku import address, honest

from nirabal import History, Scorer

first = int(sys.argv[1]) if len(sys.argv) > 1 else 1
rates = {0.01: [], 0.05: []}
for seed in range(first, first + 10):
    r = random.Random(seed)
    pool = r.sample(CALIBRATE + TEST, len(CALIBRATE + TEST))
    shared = [address(r) for _ in range(40)]
    known = honest(r, pool[: len(CALIBRATE)], 0, shared)
    fresh = honest(r, pool[len(CALIBRATE) :], 15, shared)
    scorer = Scorer(LANGUAGE)
    scorer.calibrate(known, history=known)
    history = History(known + fresh)
    values = [scorer.score(x, history).p_value for x in fresh]
    for target, found in rates.items():
        found.append(sum(p <= target for p in values) / len(values))
for target, found in rates.items():
    print(f"target {target:.0%}: rata-rata {statistics.mean(found):.1%}, rentang {min(found):.1%}-{max(found):.1%}")
