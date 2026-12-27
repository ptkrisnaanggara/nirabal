"""Bukti statistik untuk satu data, dalam bit.

Tiap bukti adalah log2 rasio kemungkinan: seberapa jauh data lebih cocok dengan
"dibuat asal" daripada "data asli". Nol berarti netral. Dasarnya ada di README.
"""

import json
import math
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from functools import cache, lru_cache
from pathlib import Path

LOG10 = math.log2(10)
COMMON = {"pt", "cv", "ud", "tbk", "persero", "perum", "perseroan", "terbatas"}
ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")


# --- Angka: signifikansi algoritmik (Milosavljevic & Jurka 1993) ---

# Ramalan digit berikutnya: digit pada `jarak` posisi sebelumnya, ditambah `selisih`.
PREDICTORS = [(1, 0), (1, 1), (1, -1), (2, 0), (2, 1), (3, 0), (3, 1), (3, -1), (4, 0), (4, 1), (5, 0)]
HIT = 0.91  # peluang ramalan pola tepat; sembilan digit lain masing-masing 0,01
SWITCH = 0.05  # peluang polanya berganti di tengah
ZERO_RUN = 0.3  # nomor resmi sering berisi nol beruntun: peluang 0 setelah 0


def digit_bits(number: str) -> float:
    """Penghematan bit jika angka ditulis sebagai pola, bukan digit acak.

    Untuk digit yang benar-benar acak, peluang mendapat >= b bit paling besar 2**-b.
    """
    values = [int(c) for c in number if c.isdigit()]
    if len(values) < 4:
        return 0.0
    share = [1 / len(PREDICTORS)] * len(PREDICTORS)
    bits = zeros = 0.0
    for i in range(1, len(values)):
        chance = [
            0.1 if i < lag else HIT if (values[i - lag] + step) % 10 == values[i] else 0.01 for lag, step in PREDICTORS
        ]
        total = sum(s * c for s, c in zip(share, chance))
        bits += math.log2(total) + LOG10
        if values[i - 1] == 0:
            zeros += math.log2((ZERO_RUN if values[i] == 0 else (1 - ZERO_RUN) / 9) * 10)
        share = [(1 - SWITCH) * s * c / total + SWITCH / len(PREDICTORS) for s, c in zip(share, chance)]
    return bits - max(zeros, 0.0)


# --- Nama: model bahasa huruf (n-gram dengan pemulusan Witten-Bell) ---


def lower(text: str) -> str:
    """Huruf kecil untuk A-Z saja, supaya hasilnya sama di semua bahasa pemrograman."""
    return re.sub("[A-Z]+", lambda m: m.group().lower(), text)


def strip(text: str) -> str:
    return text.strip(" \t\r\n")


def field(record: Mapping[str, object], name: str) -> str:
    value = record.get(name)
    return "" if value is None else str(value)


def clean_name(text: str) -> str:
    words = re.findall(r"[a-z0-9]+", lower(text))
    return " ".join(w for w in words if w not in COMMON)


class LetterModel:
    """Peluang tiap huruf berdasarkan paling banyak empat huruf sebelumnya."""

    ORDER = 5
    ALPHABET = 38  # a-z, 0-9, spasi, akhir

    def __init__(self, counts: Mapping[str, Mapping[str, int]] | None = None) -> None:
        self.counts: dict[str, dict[str, int]] = defaultdict(dict)
        for context, following in (counts or {}).items():
            self.counts[context] = dict(following)
        self.totals = {h: (sum(f.values()), len(f)) for h, f in self.counts.items()}

    @classmethod
    def train(cls, names: Iterable[str]) -> "LetterModel":
        counts: dict[str, dict[str, int]] = defaultdict(dict)
        for name in names:
            text = f"^{clean_name(name)}$"
            for i in range(1, len(text)):
                for n in range(min(cls.ORDER, i + 1)):
                    following = counts[text[i - n : i]]
                    following[text[i]] = following.get(text[i], 0) + 1
        return cls(counts)

    def probability(self, history: str, char: str) -> float:
        p = 1 / self.ALPHABET
        for n in range(min(self.ORDER, len(history) + 1)):
            context = history[len(history) - n :]
            if context not in self.totals:
                break
            total, kinds = self.totals[context]
            p = (self.counts[context].get(char, 0) + kinds * p) / (total + kinds)
        return p


@cache
def _neighbours(char: str) -> str:
    for r, row in enumerate(ROWS):
        if char in row:
            i = row.index(char)
            near = row[max(0, i - 1) : i + 2]
            for other in (r - 1, r + 1):
                if 0 <= other < 3:
                    near += ROWS[other][max(0, i - 1) : i + 2]
            return near
    return ""


def junk_probability(previous: str, char: str) -> float:
    """Model ketikan asal: huruf acak, tombol yang berdekatan, atau pengulangan."""
    p = 0.45 / 38
    near = _neighbours(previous)
    p += 0.45 * ((char in near) / len(near) if near else 1 / 38)
    return p + 0.10 * (char == previous)


def name_bits(name: str, model: LetterModel) -> float:
    """Rasio kemungkinan "ketikan asal" terhadap "nama usaha atau orang Indonesia"."""
    text = f"^{clean_name(name)}$"
    return sum(
        math.log2(junk_probability(text[i - 1], text[i]) / model.probability(text[max(0, i - 4) : i], text[i]))
        for i in range(1, len(text))
    )


# --- Kata uji coba ---

# Tidak satu pun muncul di 1.455 nama perusahaan asli (uji/data/perusahaan.tsv).
# fmt: off
TEST_WORDS = {
    "test", "tes", "testing", "tester", "coba", "percobaan", "dummy", "probe", "pentest", "sample",
    "contoh", "demo", "fake", "palsu", "lorem", "ipsum", "foo", "fulan", "placeholder", "merchant",
    "perusahaan", "company", "user", "null", "undefined",
}
# fmt: on
STRONG = TEST_WORDS - {"merchant", "perusahaan", "company", "user", "sample", "demo"}


def word_bits(name: str) -> float:
    words = set(re.findall(r"[a-z]+", lower(name)))
    return 7.0 if words & STRONG else 3.0 if words & TEST_WORDS else 0.0


# --- Identitas ---


def canonical_email(email: str) -> str:
    """Samakan alias Gmail, yang mengabaikan titik dan teks setelah tanda +."""
    local, _, domain = lower(strip(email)).partition("@")
    if domain in ("gmail.com", "googlemail.com"):
        local, domain = local.split("+")[0].replace(".", ""), "gmail.com"
    return f"{local}@{domain}" if domain else ""


def digits(value: str) -> str:
    return re.sub(r"[^0-9]", "", value)


def national_phone(value: str) -> str:
    return re.sub(r"^(?:62|0)+", "", digits(value))


@lru_cache(maxsize=20_000)
def trigrams(name: str) -> frozenset[str]:
    text = f"  {clean_name(name)} "
    return frozenset(text[i : i + 3] for i in range(len(text) - 2))


def similarity(a: frozenset[str], b: frozenset[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


@lru_cache(maxsize=1)
def default_model() -> LetterModel:
    path = Path(__file__).with_name("bahasa.json")
    return LetterModel(json.loads(path.read_text(encoding="utf-8")))
