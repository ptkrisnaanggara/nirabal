"""Salah tuduh saat riwayat kiriman dipakai, dirata-ratakan atas pembagian acak."""

import random
import statistics

from belajar import LANGUAGE
from evaluasi import CALIBRATE, TEST, real

from nirabal import Scorer

r = random.Random(11)
rows = [real(r, x) for x in CALIBRATE + TEST]
scorer, rates = Scorer(LANGUAGE), []
for _ in range(15):
    r.shuffle(rows)
    known, new = rows[: len(CALIBRATE)], rows[len(CALIBRATE) :]
    scorer.calibrate(known, history=known)
    rates.append(sum(scorer.score(x, known).p_value <= 0.05 for x in new) / len(new))
print(f"target 5%, dengan riwayat: rata-rata {statistics.mean(rates):.1%}, rentang {min(rates):.1%}-{max(rates):.1%}")
