"""Apakah riwayat kiriman membantu menangkap spam rapi yang dikirim beruntun?"""

import random

from belajar import LANGUAGE
from evaluasi import CALIBRATE, TEST, interval, numbers, real
from faker import Faker

from nirabal import Scorer


def dotted(r, local):
    return "".join(c + ("." if r.random() < 0.3 and i < len(local) - 1 else "") for i, c in enumerate(local))


def main():
    r = random.Random(7)
    fake = Faker("id_ID")
    fake.seed_instance(7)
    accepted, fresh = [real(r, x) for x in CALIBRATE], [real(r, x) for x in TEST]
    # Kalibrasi memakai riwayat sejenis dengan pemakaian nanti.
    scorer = Scorer(LANGUAGE)
    scorer.calibrate(accepted, history=accepted)
    wrong = sum(scorer.score(x, accepted).p_value <= 0.05 for x in fresh)
    print("salah tuduh dengan riwayat 363 usaha asli:", interval(wrong, len(fresh)))
    campaigns = {"satu Gmail, titik diacak": [], "satu nomor HP": [], "nama satu pola": [], "semua berbeda": []}
    for _ in range(30):
        phone, local = numbers(r)["phone"], fake.user_name().replace(".", "") + "usaha"
        stem = " ".join(fake.last_name() for _ in range(2))
        for kind, rows in campaigns.items():
            wave = []
            for i in range(8):
                name = f"PT {stem} {fake.last_name()}" if kind == "nama satu pola" else fake.company()
                x = numbers(r) | {"merchant": name, "company": name, "email": f"{fake.user_name()}{i}@gmail.com"}
                if kind == "satu nomor HP":
                    x["phone"] = phone
                if kind == "satu Gmail, titik diacak":
                    x["email"] = dotted(r, local) + "@gmail.com"
                wave.append(x)
            rows += [(x, accepted + wave[:i]) for i, x in enumerate(wave)]
    print(f"{'gelombang 8 kiriman rapi':28}{'kiriman ke-1':18}{'ke-2':18}{'ke-3 s.d. 8'}")
    for kind, rows in campaigns.items():
        hit = [scorer.score(x, h).p_value <= 0.05 for x, h in rows]
        parts = [hit[0::8], hit[1::8], [h for i, h in enumerate(hit) if i % 8 >= 2]]
        print(f"{kind:28}" + "".join(f"{interval(sum(p), len(p)):18}" for p in parts))


if __name__ == "__main__":
    main()
