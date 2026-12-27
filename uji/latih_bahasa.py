"""Buat nirabal/bahasa.json dan kata_umum.json dari nama perusahaan dan orang di uji/data."""

import json
from collections import Counter
from pathlib import Path

from nirabal.bukti import LetterModel, clean_name

ROOT = Path(__file__).parent
names = [line.split("\t")[0] for line in (ROOT / "data/perusahaan.tsv").read_text().splitlines()]
names += (ROOT / "data/orang.tsv").read_text().splitlines()[:3000]
model = LetterModel.train(names)
target = ROOT.parent / "nirabal/bahasa.json"
target.write_text(json.dumps(model.counts, sort_keys=True, separators=(",", ":")))
print(f"{len(names)} nama, {target.stat().st_size / 1024:.0f} KB")

# Kata umum hanya dari separuh data yang dipakai melatih, supaya evaluasi tetap jujur.
companies = [clean_name(line.split("\t")[0]) for line in (ROOT / "data/perusahaan.tsv").read_text().splitlines()]
seen = Counter(word for name in companies[: len(companies) // 2] for word in set(name.split()))
common = sorted(word for word, n in seen.items() if n >= 5)
(ROOT.parent / "nirabal/kata_umum.json").write_text(json.dumps(common))
print(f"{len(common)} kata umum")
