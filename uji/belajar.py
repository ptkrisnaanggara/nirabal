"""Seberapa cepat model belajar mengenali spam rapi, dibanding algoritma standar.

Nomor dan email data asli dan spam dibuat dengan cara yang sama, jadi satu-satunya
pembeda adalah nama. Batas tiap metode dikalibrasi ke salah tuduh 5% pada data terpisah.
Pakai: python uji/belajar.py [seed awal]
"""

import random
import statistics as st
import sys

from evaluasi import CALIBRATE, PEOPLE, TEST, TRAIN, auc, gmail, numbers, real
from faker import Faker
from sklearn.ensemble import RandomForestClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import make_pipeline

from nirabal import Scorer
from nirabal.bukti import LetterModel, clean_name

LANGUAGE = LetterModel.train([n for n, _ in TRAIN] + PEOPLE[:3000])


def text(x):
    # Tanpa PT/CV: Faker selalu memakainya, sedangkan nama asli sering tidak.
    return f"{clean_name(x['company'])} | {x['email'].split('@')[0]}"


def run(seed, labels):
    r = random.Random(seed)
    fake = Faker("id_ID")
    fake.seed_instance(seed)

    def spam():
        name = clean_name(fake.company()).title()
        return numbers(r) | {"merchant": name, "company": name, "email": gmail(r, name)}

    def plain(rows):
        return [real(r, (clean_name(n).title(), ""), own_domain=False) for n, _ in rows]

    pool = plain(r.sample(CALIBRATE, len(CALIBRATE)))
    bad = labels // 5
    good_train, good_cal = pool[: labels - bad], pool[labels - bad :]
    rows = [(x, False) for x in good_train] + [(spam(), True) for _ in range(bad)]
    r.shuffle(rows)
    good, attack = plain(TEST), [spam() for _ in range(300)]
    scorer = Scorer(LANGUAGE)
    for x, y in rows:
        scorer.learn(x, y)
    methods = {"nirabal": lambda xs: [scorer.bits(x)[0] for x in xs]}

    def tfidf():
        return TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)

    for name, model in {
        "naive bayes": MultinomialNB(alpha=0.1),
        "reg. logistik": LogisticRegression(class_weight="balanced", max_iter=500),
        "random forest": RandomForestClassifier(200, class_weight="balanced", random_state=seed),
    }.items():
        pipe = make_pipeline(tfidf(), model).fit([text(x) for x, _ in rows], [y for _, y in rows])
        methods[name] = lambda xs, pipe=pipe: list(pipe.predict_proba([text(x) for x in xs])[:, 1])
    out = {}
    for name, f in methods.items():
        cal, g, a = sorted(f(good_cal), reverse=True), f(good), f(attack)
        limit = cal[int(0.05 * (len(cal) + 1)) - 1]
        out[name] = (auc(g, a), sum(s >= limit for s in a) / len(a), sum(s >= limit for s in g) / len(g))
    return out


if __name__ == "__main__":
    first = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    print("label  metode          AUC            tertangkap      salah tuduh   (rata-rata +- simpangan, 5 ulangan)")
    for labels in map(int, sys.argv[2:] or (25, 50, 100, 300)):
        runs = [run(seed, labels) for seed in range(first, first + 5)]
        for m in runs[0]:
            cols = [[x[m][i] for x in runs] for i in range(3)]
            print(f"{labels:<7}{m:15}" + "  ".join(f"{st.mean(c):.3f} +- {st.stdev(c):.3f}" for c in cols), flush=True)
