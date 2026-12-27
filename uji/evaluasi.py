"""Bandingkan aturan lama dengan model statistik pada nama perusahaan asli.

Nama asli dibagi tiga: 50% melatih model bahasa, 25% kalibrasi, 25% uji.
Nomor untuk data asli buatan, karena NIB dan NPWP asli tidak tersedia untuk umum.
"""

import random
import re
import sys
from pathlib import Path

from faker import Faker

sys.path.insert(0, str(Path(__file__).parent))
from aturan_lama import score as rules

from nirabal import Scorer
from nirabal.bukti import LetterModel

DATA = Path(__file__).parent / "data"
COMPANIES = [line.split("\t") for line in (DATA / "perusahaan.tsv").read_text().splitlines()]
PEOPLE = (DATA / "orang.tsv").read_text().splitlines()
HALF, QUARTER = len(COMPANIES) // 2, len(COMPANIES) // 4
TRAIN, CALIBRATE, TEST = COMPANIES[:HALF], COMPANIES[HALF : HALF + QUARTER], COMPANIES[HALF + QUARTER :]


def number(r, n):
    return "".join(r.choices("0123456789", k=n))


def numbers(r):
    nib = r.choice(
        [
            str(r.randint(1, 9)) + number(r, 12),
            f"{r.randint(1, 28):02}{r.randint(1, 12):02}{r.randint(18, 26)}00{number(r, 5)}",
        ]
    )
    npwp = f"00{r.randint(10, 99)}{number(r, 6)}{r.randint(0, 9)}{r.randint(1, 999):03}000"[-16:]
    phone = "+628" + r.choice(["12", "13", "21", "57", "78"]) + number(r, 8)
    return {"nib": nib, "npwp": npwp, "phone": phone, "company_type": "PT"}


def gmail(r, name):
    slug = re.sub("[^a-z0-9]", "", name.lower())[:18] or "usaha"
    return slug + r.choice(["", "", number(r, 2)]) + "@gmail.com"


def real(r, row, own_domain=True):
    name, domain = row
    use = own_domain and domain and r.random() < 0.5
    email = f"{r.choice(['info', 'admin', 'finance'])}@{domain}" if use else gmail(r, name)
    return numbers(r) | {"merchant": name, "company": name, "email": email}


def mash(r):
    rows = ["qwertyuiop", "asdfghjkl", "zxcvbnm"]

    def word():
        if r.random() < 0.4:
            return "".join(r.choices("abcdefghijklmnopqrstuvwxyz", k=r.randint(5, 9)))
        row = r.choice(rows)
        i, out = r.randrange(len(row)), ""
        for _ in range(r.randint(5, 9)):
            out += row[i]
            i = max(0, min(len(row) - 1, i + r.choice([-2, -1, 1, 1, 2])))
        return out

    return " ".join(word() for _ in range(r.randint(1, 2)))


def lazy_number(r, n):
    start, kind = r.randrange(10), r.randrange(4)
    if kind == 0:
        return "".join(str((start + i) % 10) for i in range(n))
    if kind == 1:
        return "".join(str((start - i) % 10) for i in range(n))
    if kind == 2:
        unit = number(r, r.randint(1, 4))
        return (unit * n)[:n]
    return "".join(str((start + i // 2) % 10) for i in range(n))


def attacks(r, fake):
    def pack(name, nums=None):
        return numbers(r) | (nums or {}) | {"merchant": name, "company": name, "email": gmail(r, name)}

    written = []
    for line in (DATA / "spam_tulisan.tsv").read_text().splitlines():
        name, nib, npwp, email, phone = line.split("\t")
        written.append(
            {
                "merchant": name,
                "company": name,
                "company_type": "PT",
                "nib": nib,
                "npwp": npwp,
                "email": email,
                "phone": phone,
            }
        )
    names = [n for n, _ in TEST]
    return {
        "ketikan asal, nomor acak": [pack(mash(r)) for _ in range(400)],
        "nama asli, NIB+NPWP malas": [
            pack(r.choice(names), {"nib": lazy_number(r, 13), "npwp": lazy_number(r, 16)}) for _ in range(400)
        ],
        "nama asli, hanya NIB malas": [pack(r.choice(names), {"nib": lazy_number(r, 13)}) for _ in range(400)],
        "tulisan tangan (25)": written,
        "rapi buatan Faker": [pack(fake.company()) for _ in range(400)],
    }


def auc(good, bad):
    ranked = sorted([(s, 0) for s in good] + [(s, 1) for s in bad])
    total, seen, i = 0.0, 0, 0
    while i < len(ranked):
        j = i
        while j < len(ranked) and ranked[j][0] == ranked[i][0]:
            j += 1
        g = sum(1 for k in range(i, j) if not ranked[k][1])
        total += (j - i - g) * (seen + g / 2)
        seen, i = seen + g, j
    return total / (len(good) * len(bad))


def interval(k, n, z=1.96):
    """Selang kepercayaan Wilson 95%."""
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * (p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5 / d
    return f"{p:4.0%} [{max(0, mid - half):.0%}-{min(1, mid + half):.0%}]"


def main():
    r = random.Random(2026)
    fake = Faker("id_ID")
    fake.seed_instance(2026)
    scorer = Scorer(LetterModel.train([n for n, _ in TRAIN] + PEOPLE[:3000]))
    calibrate, test = [real(r, x) for x in CALIBRATE], [real(r, x) for x in TEST]
    scorer.calibrate(calibrate)
    good_new = [scorer.score(x) for x in test]
    good_bits = [scorer.bits(x)[0] for x in test]
    good_old = [rules(x).score for x in test]
    n = len(test)
    print(f"{n} perusahaan asli yang belum pernah dilihat model")
    print(f"  salah tuduh  aturan lama (>=30): {interval(sum(s >= 30 for s in good_old), n)}")
    print(f"  salah tuduh  model, p<=5%      : {interval(sum(x.p_value <= 0.05 for x in good_new), n)}")
    print(f"  salah tuduh  model, p<=1%      : {interval(sum(x.p_value <= 0.01 for x in good_new), n)}")
    print(f"\n{'serangan':28}{'aturan lama >=30':20}{'model p<=5%':20}{'model p<=1%':20}AUC lama / model")
    for kind, bad in attacks(r, fake).items():
        new, old = [scorer.score(x) for x in bad], [rules(x).score for x in bad]
        k = len(bad)
        print(
            f"{kind:28}{interval(sum(s >= 30 for s in old), k):20}"
            f"{interval(sum(x.p_value <= 0.05 for x in new), k):20}{interval(sum(x.p_value <= 0.01 for x in new), k):20}"
            f"{auc(good_old, old):.3f} / {auc(good_bits, [scorer.bits(x)[0] for x in bad]):.3f}"
        )
    worst = sorted(zip(good_new, test), key=lambda x: x[0].p_value)[:8]
    print("\nperusahaan asli paling dicurigai:", [x["company"] for _, x in worst])
    missed = [x["company"] for x in attacks(r, fake)["tulisan tangan (25)"] if scorer.score(x).p_value > 0.05]
    print("tulisan tangan yang lolos:", missed)


if __name__ == "__main__":
    main()
