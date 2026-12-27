"""Waktu menilai satu data saat riwayatnya membesar."""

import random
import time

from evaluasi import COMPANIES, PEOPLE, real

from nirabal import History, Scorer

r = random.Random(1)
WORDS = sorted({w for n, _ in COMPANIES for w in n.split()} | {w for n in PEOPLE for w in n.split()})


def record(i):
    x = real(r, (" ".join(r.sample(WORDS, 2)), ""))
    return x | {"submitted_at": str(1.7e9 + i * 60), "ip": f"36.{r.randint(64, 95)}.{r.randint(0, 255)}.9"}


scorer, history, i = Scorer(), History(), 0
for size in (1_000, 10_000, 50_000):
    while i < size:
        history.add(record(i))
        i += 1
    new = [record(i) for _ in range(100)]
    start = time.perf_counter()
    for x in new:
        scorer.score(x, history)
    print(f"riwayat {size:>6}: {(time.perf_counter() - start) * 10:.2f} ms per data", flush=True)
