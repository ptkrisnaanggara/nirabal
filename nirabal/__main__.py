"""python -m nirabal [model.json] < data   (JSON atau teks notifikasi "Label    nilai")"""

import json
import re
import sys

from .penilai import Scorer

LABELS = {
    "merchant": "merchant",
    "company name": "company",
    "company type": "company_type",
    "nib number": "nib",
    "npwp number": "npwp",
    "business email": "email",
    "business phone": "phone",
    "submitted at": "submitted_at",
    "ip address": "ip",
    "user agent": "user_agent",
}


def parse(text: str) -> dict[str, str]:
    if text.lstrip().startswith("{"):
        return {k: str(v) for k, v in json.loads(text).items() if v is not None}
    pairs = (re.split(r"\t+|\s{2,}", line.strip(), maxsplit=1) for line in text.splitlines())
    return {LABELS[p[0].lower()]: p[1] for p in pairs if len(p) == 2 and p[0].lower() in LABELS}


def main() -> None:
    record = parse(sys.stdin.read())
    if not record:
        sys.exit("nirabal: tidak ada data yang dikenali")
    scorer = Scorer.load(sys.argv[1]) if len(sys.argv) > 1 else Scorer()
    result = scorer.score(record)
    p = "belum dikalibrasi" if result.p_value is None else f"p = {result.p_value:.3f}"
    print(f"Skor {result.score}/100 ({result.level}, {p})")
    for e in result.evidence:
        print(f"  {e.bits:+6.1f} bit  {e.kind:<7} {e.text}")


if __name__ == "__main__":
    main()
