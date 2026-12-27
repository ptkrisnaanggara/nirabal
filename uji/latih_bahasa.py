"""Buat nirabal/bahasa.json dari nama perusahaan dan orang di uji/data."""

import json
from pathlib import Path

from nirabal.bukti import LetterModel

ROOT = Path(__file__).parent
names = [line.split("\t")[0] for line in (ROOT / "data/perusahaan.tsv").read_text().splitlines()]
names += (ROOT / "data/orang.tsv").read_text().splitlines()[:3000]
model = LetterModel.train(names)
target = ROOT.parent / "nirabal/bahasa.json"
target.write_text(json.dumps(model.counts, sort_keys=True, separators=(",", ":")))
print(f"{len(names)} nama, {target.stat().st_size / 1024:.0f} KB")
