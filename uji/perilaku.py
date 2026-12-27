"""Seberapa membantu sinyal perilaku untuk spam rapi yang isinya semua berbeda?

30 hari simulasi memakai nama perusahaan asli: 15 hari kalibrasi, 15 hari uji. Seperempat
merchant asli berbagi 40 IP operator seluler. IP, perangkat, dan jamnya buatan.
"""

import random
import sys

from belajar import LANGUAGE
from evaluasi import CALIBRATE, TEST, gmail, interval, numbers, real
from faker import Faker

from nirabal import History, Scorer

DAY = 86_400
START = 1_766_000_000
BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
FIELDS = ("ip", "device", "user_agent", "submitted_at")


def address(r):
    return f"36.{r.randint(64, 95)}.{r.randint(0, 255)}.{r.randint(1, 254)}"


def moment(r, first_day):
    hour = min(23.9, max(0.0, r.gauss(13, 4)))
    return START + (first_day + r.randrange(15)) * DAY + hour * 3600


def honest(r, rows, first_day, shared):
    out = []
    for row in rows:
        ip = r.choice(shared) if r.random() < 0.25 else address(r)
        extra = {"ip": ip, "device": f"{r.getrandbits(64):x}", "user_agent": BROWSER}
        out.append(real(r, row) | extra | {"submitted_at": str(moment(r, first_day))})
    return sorted(out, key=lambda x: float(x["submitted_at"]))


def main():
    r = random.Random(int(sys.argv[1]) if len(sys.argv) > 1 else 21)
    fake = Faker("id_ID")
    fake.seed_instance(21)
    pool = r.sample(CALIBRATE + TEST, len(CALIBRATE + TEST))
    shared = [address(r) for _ in range(40)]
    known = honest(r, pool[: len(CALIBRATE)], 0, shared)
    fresh = honest(r, pool[len(CALIBRATE) :], 15, shared)
    scorer = Scorer(LANGUAGE)
    scorer.calibrate(known, history=known)
    everyone = History(known + fresh)
    wrong = sum(scorer.score(x, everyone).p_value <= 0.05 for x in fresh)
    print("salah tuduh, target 5%:", interval(wrong, len(fresh)))
    kinds = [
        "satu IP",
        "satu perangkat, IP diganti",
        "skrip, IP diganti",
        "semua diganti, 1 jam",
        "semua diganti, 3 hari",
    ]
    print(f"\n{'gelombang 20 spam rapi':28}{'tanpa perilaku':18}{'dengan perilaku':18}kiriman ke-3 dst.")
    for kind in kinds:
        plain, full = [], []
        for _ in range(8):
            history, start = History(known + fresh), moment(r, 15) + 5 * DAY / 2
            ip, device = address(r), f"{r.getrandbits(64):x}"
            for i in range(20):
                name = fake.company()
                x = numbers(r) | {"merchant": name, "company": name, "email": gmail(r, name)}
                x |= {
                    "ip": ip if kind == "satu IP" else address(r),
                    "device": device if "satu perangkat" in kind else f"{r.getrandbits(64):x}",
                    "user_agent": "python-requests/2.32" if "skrip" in kind else BROWSER,
                    "submitted_at": str(start + i * (3 * DAY if "3 hari" in kind else 3600) / 20),
                }
                bare = {k: v for k, v in x.items() if k not in FIELDS}
                plain.append(scorer.score(bare, history).p_value <= 0.05)
                full.append(scorer.score(x, history).p_value <= 0.05)
                history.add(x)
        late = [h for i, h in enumerate(full) if i % 20 >= 2]
        print(f"{kind:28}" + "".join(f"{interval(sum(p), len(p)):18}" for p in (plain, full, late)))


if __name__ == "__main__":
    main()
