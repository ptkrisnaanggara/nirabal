"""Skor 0-100 untuk data pendaftaran yang tampak dummy atau spam (prototipe).

Skor ini aturan praktis, bukan peluang. Pakai untuk mengurutkan antrean tinjauan.
Butuh: pip install nirnama
"""

import json
import re
import sys
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from itertools import pairwise

from nirnama.identifiers import normalize_mobile

DUMMY = re.compile(
    r"\b(?:tes|test|testing|tester|coba|dummy|probe|sample|example|contoh|fake|palsu|lorem|ipsum|foo|asdf\w*|qwerty\w*)\b",
    re.IGNORECASE,
)
MASH = re.compile(r"asdf|sdfg|dfgh|fghj|ghjk|hjkl|qwer|wert|erty|zxcv|xcvb|cvbn|([a-z])\1{3}", re.IGNORECASE)
NO_VOWEL = re.compile(r"\b[bcdfghjklmnpqrstvwxz]{6,}\b", re.IGNORECASE)
# Daftar contoh; di produksi pakai daftar yang rutin diperbarui.
DISPOSABLE = {"mailinator.com", "guerrillamail.com", "yopmail.com", "10minutemail.com", "tempmail.com"}
RESERVED = {"example.com", "example.org", "example.net", "test.com"}
FREE = {"gmail.com", "yahoo.com", "yahoo.co.id", "outlook.com", "hotmail.com", "icloud.com"}
LEGAL_ENTITY = {"PT", "CV"}


@dataclass(frozen=True)
class Reason:
    field: str
    weight: float
    text: str


@dataclass(frozen=True)
class Result:
    score: int
    level: str  # rendah, sedang, tinggi
    reasons: list[Reason]


def _digits(value: str) -> str:
    return re.sub(r"[^0-9]", "", value)


def _fake_number(number: str) -> str | None:
    if len(number) < 6:
        return None
    steps = {(int(b) - int(a)) % 10 for a, b in pairwise(number)}
    if steps in ({1}, {9}):
        return "angka berurutan"
    if len(set(number)) <= 2:
        return "hampir semua angkanya sama"
    return None


def normalize_email(email: str) -> str:
    """Samakan alias: Gmail mengabaikan titik dan teks setelah tanda +."""
    name, _, domain = email.strip().lower().partition("@")
    if domain in ("gmail.com", "googlemail.com"):
        name, domain = name.split("+")[0].replace(".", ""), "gmail.com"
    return f"{name}@{domain}"


def _keys(record: Mapping[str, str]) -> dict[str, str]:
    """Pengenal untuk mencari kiriman lain dari orang yang sama."""
    keys = {k: _digits(record.get(k, "")) for k in ("nib", "npwp")}
    phone = record.get("phone", "")
    keys["phone"] = normalize_mobile(phone) or _digits(phone)
    keys["email"] = normalize_email(record["email"]) if record.get("email") else ""
    return {k: v for k, v in keys.items() if v}


def score(record: Mapping[str, str], history: Iterable[Mapping[str, str]] = ()) -> Result:
    """Nilai satu data. Field: merchant, company, company_type, nib, npwp, email, phone."""
    found: list[Reason] = []

    def add(field: str, weight: float, text: str) -> None:
        found.append(Reason(field, weight, text))

    names = f"{record.get('merchant', '')} {record.get('company', '')}"
    if match := DUMMY.search(names):
        add("nama", 0.5, f'mengandung kata uji coba "{match.group()}"')
    if MASH.search(names) or NO_VOWEL.search(names):
        add("nama", 0.5, "tampak seperti ketikan asal")

    for field, lengths in (("nib", (13,)), ("npwp", (15, 16))):
        if number := _digits(record.get(field, "")):
            if pattern := _fake_number(number):
                add(field, 0.85, pattern)
            elif len(number) not in lengths:
                add(field, 0.5, f"{len(number)} digit, seharusnya {' atau '.join(map(str, lengths))}")

    phone = re.sub(r"^(?:62|0)", "", _digits(record.get("phone", "")))
    if phone:
        if _fake_number(phone[1:]) or _fake_number(phone[2:]):
            add("phone", 0.6, "angka berurutan atau berulang")
        elif phone.startswith("8") and not normalize_mobile(record["phone"]):
            add("phone", 0.4, "bukan format nomor HP Indonesia")

    if email := record.get("email", ""):
        name, _, domain = email.strip().lower().partition("@")
        if domain in DISPOSABLE:
            add("email", 0.7, "domain email sekali pakai")
        elif domain in RESERVED:
            add("email", 0.8, "domain contoh, bukan email sungguhan")
        elif domain == "gmail.com" and name.count(".") >= 2 and min(map(len, name.split("."))) <= 2:
            add("email", 0.35, "titik Gmail tidak wajar, sering dipakai untuk membuat banyak akun")
        if domain in FREE and record.get("company_type", "").upper() in LEGAL_ENTITY:
            add("email", 0.1, "badan usaha memakai email gratis (lemah)")

    mine = _keys(record)
    company = record.get("company", "").strip().lower()
    for field in mine:
        others = {old.get("company", "").strip().lower() for old in history if _keys(old).get(field) == mine[field]} - {
            company
        }
        if others:
            add(field, 0.6, f"juga dipakai {len(others)} perusahaan lain")

    clean = 1.0
    for reason in found:
        clean *= 1 - reason.weight
    value = round(100 * (1 - clean))
    level = "tinggi" if value >= 70 else "sedang" if value >= 30 else "rendah"
    return Result(value, level, sorted(found, key=lambda r: -r.weight))


LABELS = {
    "merchant": "merchant",
    "company name": "company",
    "company type": "company_type",
    "nib number": "nib",
    "npwp number": "npwp",
    "business email": "email",
    "business phone": "phone",
}


def parse_notification(text: str) -> dict[str, str]:
    """Baca notifikasi "Label<tab atau beberapa spasi>nilai"."""
    pairs = (re.split(r"\t+|\s{2,}", line.strip(), maxsplit=1) for line in text.splitlines())
    return {LABELS[p[0].lower()]: p[1] for p in pairs if len(p) == 2 and p[0].lower() in LABELS}


if __name__ == "__main__":
    raw = sys.stdin.read()
    data = json.loads(raw) if raw.lstrip().startswith("{") else parse_notification(raw)
    if not data:
        sys.exit("nirabal: tidak ada field yang dikenali")
    result = score(data)
    print(f"Skor {result.score}/100 ({result.level})")
    for r in result.reasons:
        print(f"  {r.field:<6} +{r.weight:.2f}  {r.text}")
