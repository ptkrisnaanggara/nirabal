import random

import pytest

from nirabal import Scorer
from nirabal.__main__ import parse
from nirabal.bukti import canonical_email, digit_bits

# Pola sama dengan contoh spam asli; email dan HP diganti buatan.
SPAM = """New Merchant KYC Submission
Merchant    Probe Merchant
Company Name    PT Probe Merchant
Company Type    PT
NIB Number    1234567890123
NPWP Number    1234567890123456
Business Email    c.on.tohnirabal@gmail.com
Business Phone    +6281298430157
"""
GOOD = {
    "merchant": "Kopi Lereng",
    "company": "PT Lereng Sumber Rasa",
    "company_type": "PT",
    "nib": "9120304718265",
    "npwp": "0013121660091000",
    "email": "admin@lerengrasa.co.id",
    "phone": "+6281298430157",
}


def test_contoh_spam():
    assert Scorer().score(parse(SPAM)).level == "tinggi"


@pytest.mark.parametrize(
    "change",
    [
        {},
        {"email": "kopilereng@gmail.com"},
        {"phone": "021 5794 3821"},
        {"phone": "08111111222"},
        {"merchant": "Testindo", "company": "PT Testindo Jaya"},
        {"merchant": "ABC", "company": "PT ABC"},
        {"nib": "", "npwp": ""},
        {"nib": "0207220000123"},
    ],
)
def test_data_wajar(change):
    assert Scorer().score(GOOD | change).level == "rendah"


@pytest.mark.parametrize(
    "number",
    [
        "1234567890123",
        "9876543210987",
        "1111111111111",
        "1212121212121",
        "1231231231231",
        "1122334455667",
    ],
)
def test_angka_berpola(number):
    assert digit_bits(number) > 20


def test_batas_teori_angka_acak():
    r = random.Random(3)
    bits = [digit_bits("".join(r.choices("0123456789", k=13))) for _ in range(10_000)]
    for limit in (3, 5):
        assert sum(b >= limit for b in bits) / len(bits) <= 2**-limit


def test_belajar_simpan_dan_muat(tmp_path):
    scorer = Scorer()
    names = ["Zentrova Prima", "Zentrova Global", "Zentrova Abadi"]
    for name in names:
        scorer.learn(GOOD | {"merchant": name, "company": name}, spam=True)
        scorer.learn(GOOD, spam=False)
    new = GOOD | {"merchant": "Zentrova Mulia", "company": "Zentrova Mulia"}
    assert scorer.score(new).score > Scorer().score(new).score
    scorer.calibrate([GOOD] * 99)
    scorer.save(tmp_path / "m.json")
    assert "entrova" not in (tmp_path / "m.json").read_text().lower()
    assert Scorer.load(tmp_path / "m.json").score(new) == scorer.score(new)


def test_riwayat():
    old = [{"company": "PT Lain", "email": "a.bc@gmail.com"}]
    new = GOOD | {"email": "ab.c+1@gmail.com"}
    scorer = Scorer()
    assert canonical_email("A.b+x@gmail.com") == "ab@gmail.com"
    assert scorer.score(new, old).score > scorer.score(new).score
    assert scorer.score(GOOD, [GOOD]) == scorer.score(GOOD)  # kirim ulang usaha yang sama


@pytest.mark.parametrize("record", [{}, {"company": ""}, {"nib": "x"}, {"email": "@"}, {"company": "株式会社"}])
def test_data_aneh_tidak_error(record):
    Scorer().score(record, [record, GOOD])


def test_input_panjang_tetap_cepat():
    Scorer().score(dict.fromkeys(GOOD, "a1. " * 20_000), [GOOD])
