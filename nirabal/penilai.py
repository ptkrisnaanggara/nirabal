"""Gabungkan bukti menjadi skor, belajar dari reviewer, dan atur batas salah tuduh."""

import json
import math
import re
import zlib
from bisect import bisect_left
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .bukti import (
    LetterModel,
    canonical_email,
    clean_name,
    default_model,
    digit_bits,
    digits,
    field,
    lower,
    name_bits,
    national_phone,
    strip,
    word_bits,
)
from .riwayat import ENOUGH, History, Record, poisson_bits

FREE = {"gmail.com", "yahoo.com", "yahoo.co.id", "outlook.com", "hotmail.com", "icloud.com"}
PRIOR_BITS = -6.0  # anggapan awal: sekitar 1 dari 65 data adalah spam
# Rata-rata usaha lain di satu IP per hari. Sengaja tinggi, karena operator seluler
# di Indonesia sering membagi satu IP ke banyak pelanggan.
SHARED_IP = 0.5
# okhttp dan axios tidak dimasukkan, karena dipakai aplikasi ponsel yang sah.
SCRIPTS = ("curl/", "wget/", "python", "go-http-client", "node-fetch", "postman", "headless")
LINKS = {"email": "email", "phone": "nomor HP", "nib": "NIB", "npwp": "NPWP", "device": "perangkat"}
JUNK_SHARE = 0.3  # perkiraan bagian spam yang namanya ketikan asal
SLOTS = 65_536
SMOOTHING = 0.1


@dataclass(frozen=True)
class Evidence:
    kind: str
    bits: float  # positif mengarah ke spam, negatif ke data asli
    text: str


@dataclass(frozen=True)
class Result:
    score: int
    level: str  # rendah, sedang, tinggi
    p_value: float | None  # None jika belum dikalibrasi
    evidence: list[Evidence]


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _name(record: Record) -> str:
    merchant, company = field(record, "merchant"), field(record, "company")
    return merchant if clean_name(merchant) in clean_name(company) and merchant else strip(f"{merchant} {company}")


def gather(record: Record, history: History, model: LetterModel) -> list[Evidence]:
    """Kumpulkan bukti dari isi data dan kaitannya dengan data lain."""
    found: list[Evidence] = []

    nib = digits(field(record, "nib")).lstrip("0")
    npwp = re.sub(r"000$", "", digits(field(record, "npwp"))).lstrip("0")
    for kind, number, width, limit in (("nib", nib, (13,), 20), ("npwp", npwp, (15, 16), 20)):
        raw = digits(field(record, kind))
        if raw and len(raw) not in width:
            found.append(Evidence(kind, 4.0, f"{len(raw)} digit, seharusnya {' atau '.join(map(str, width))}"))
        elif raw and len(number) < 4:
            found.append(Evidence(kind, float(limit), "hampir semuanya nol"))
        elif (bits := digit_bits(number)) > 3:
            found.append(Evidence(kind, min(bits, limit), "angkanya berpola, bukan acak"))
    # Nomor cantik lazim dipakai usaha asli, jadi bobot HP dibatasi.
    if (bits := digit_bits(national_phone(field(record, "phone"))[3:])) > 5:
        found.append(Evidence("phone", _clip(bits / 4, 0, 4), "nomor HP berpola"))

    name = _name(record)
    if name:
        # Model campuran: sebagian spam memakai ketikan asal, sisanya nama yang wajar.
        # Jadi nama wajar hampir tidak membuktikan bahwa datanya asli.
        ratio = 2 ** _clip(name_bits(name, model), -50, 12)
        bits = math.log2(JUNK_SHARE * ratio + 1 - JUNK_SHARE)
        text = "nama mirip ketikan asal" if bits > 0 else "nama wajar"
        found.append(Evidence("nama", bits, text))
        if bits := word_bits(name):
            found.append(Evidence("kata", bits, "nama memakai kata uji coba"))

    email = field(record, "email")
    local, _, domain = lower(strip(email)).partition("@")
    if domain == "gmail.com" and local.count(".") >= 2 and min(map(len, local.split("."))) <= 2:
        found.append(Evidence("email", 2.0, "titik Gmail tidak wajar"))
    if domain and domain.split(".")[0] == local and domain not in FREE:
        found.append(Evidence("email", 3.0, "nama email sama dengan domainnya"))

    found.extend(_links(record, history))
    found.extend(_behaviour(record, history))
    return found


def _links(record: Record, history: History) -> list[Evidence]:
    """Kaitan identitas dan nama dengan kiriman lain."""
    found = [
        Evidence("tautan", min(4.0 + 2 * n, 12), f"{LINKS[key]} juga dipakai {_count(n)} usaha lain")
        for key, n in history.shared(record).items()
    ]
    if (n := history.similar(record)) >= 2:
        found.append(Evidence("tautan", 2.0 * n, f"namanya mirip {_count(n)} kiriman lain"))
    return found


def _behaviour(record: Record, history: History) -> list[Evidence]:
    """Cara data dikirim: alat, IP, dan lonjakan jumlah kiriman."""
    found = []
    if record.get("user_agent") is not None:
        agent = lower(strip(field(record, "user_agent")))
        if not agent:
            found.append(Evidence("agen", 3.0, "user agent kosong"))
        elif any(tool in agent for tool in SCRIPTS):
            found.append(Evidence("agen", 5.0, "dikirim skrip, bukan browser biasa"))
    if n := history.same_ip(record):
        bits = min(poisson_bits(n, SHARED_IP), 10.0)
        found.append(Evidence("ip", bits, f"{_count(n)} usaha lain dari IP yang sama dalam 24 jam"))
    now, bits = history.surge(record)
    if bits > 7:
        # Merchant asli yang kebetulan mendaftar saat lonjakan ikut terkena, jadi bobotnya kecil.
        found.append(Evidence("lonjakan", 3.0, f"{now} kiriman dalam satu jam, jauh di atas biasanya"))
    return found


def _count(n: int) -> str:
    return f"{n} atau lebih" if n >= ENOUGH else str(n)


def _index(history: History | Iterable[Record]) -> History:
    return history if isinstance(history, History) else History(history)


def _pieces(record: Record) -> list[int]:
    """Potongan 2-4 huruf dari nama dan email, di-hash supaya teks aslinya tidak disimpan."""
    local, _, domain = canonical_email(field(record, "email")).partition("@")
    pieces = []
    for kind, words in (("n", clean_name(_name(record)).split()), ("e", [local] if local else [])):
        for word in words:
            text = f" {word} "
            pieces += [f"{kind}:{text[i : i + n]}" for n in (2, 3, 4) for i in range(len(text) - n + 1)]
    # Gmail dan sejenisnya dipakai spam maupun usaha asli, jadi tidak dipelajari.
    if domain and domain not in FREE:
        pieces.append(f"d:{domain}")
    return [zlib.crc32(piece.encode(errors="replace")) % SLOTS for piece in pieces]


class Scorer:
    """Penilai data. Tanpa pelatihan pun sudah bisa dipakai."""

    MAX_LEARNED = 15.0  # bit; satu lapisan tidak boleh menghapus semua bukti lain
    OVERLAP = 3  # tiap huruf terhitung di potongan 2, 3, dan 4 huruf

    def __init__(self, language: LetterModel | None = None) -> None:
        self.language = language or default_model()
        self.counts: tuple[Counter[int], Counter[int]] = (Counter(), Counter())  # asli, spam
        self.calibration: list[float] = []

    def _learned(self, record: Record) -> float:
        """Naive Bayes multinomial: rasio kemungkinan spam terhadap asli, dalam bit."""
        good, bad = self.counts
        if not good or not bad:
            return 0.0
        per_good = good.total() + SMOOTHING * SLOTS
        per_bad = bad.total() + SMOOTHING * SLOTS
        ratio = sum(
            math.log2((bad[k] + SMOOTHING) * per_good / ((good[k] + SMOOTHING) * per_bad)) for k in _pieces(record)
        )
        return _clip(ratio / self.OVERLAP, -self.MAX_LEARNED, self.MAX_LEARNED)

    def bits(self, record: Record, history: History | Iterable[Record] = ()) -> tuple[float, list[Evidence]]:
        evidence = gather(record, _index(history), self.language)
        learned = self._learned(record)
        if abs(learned) >= 0.1:
            kind = "spam" if learned > 0 else "asli"
            evidence.append(Evidence("belajar", learned, f"mirip data yang ditandai {kind}"))
        total = 0.0
        for e in evidence:
            total += e.bits
        # Dibulatkan supaya nilai yang seri tetap seri di semua bahasa pemrograman.
        return math.floor(total * 1e9 + 0.5) / 1e9, evidence

    def score(self, record: Record, history: History | Iterable[Record] = ()) -> Result:
        total, evidence = self.bits(record, history)
        value = math.floor(100 / (1 + 2 ** -_clip(total + PRIOR_BITS, -50, 50)) + 0.5)
        p_value = None
        if self.calibration:
            above = len(self.calibration) - bisect_left(self.calibration, total)
            p_value = (1 + above) / (1 + len(self.calibration))
            level = "tinggi" if p_value <= 0.01 else "sedang" if p_value <= 0.05 else "rendah"
        else:
            level = "tinggi" if value >= 90 else "sedang" if value >= 30 else "rendah"
        evidence.sort(key=lambda e: -abs(e.bits))
        return Result(value, level, p_value, evidence)

    def learn(self, record: Record, spam: bool) -> None:
        """Catat satu keputusan reviewer. Panggil calibrate() lagi sesudahnya."""
        self.counts[spam].update(_pieces(record))
        self.calibration = []

    def calibrate(self, accepted: Iterable[Record], history: History | Iterable[Record] = ()) -> None:
        """Atur batas dari merchant asli yang TIDAK dipakai di learn().

        Untuk merchant baru yang serupa, peluang p_value <= a rata-rata tidak lebih dari a.
        Level "tinggi" (a = 1%) baru bisa tercapai jika datanya minimal 99.
        Jika score() nanti memakai history, berikan history yang sejenis di sini.
        """
        history = _index(history)
        self.calibration = sorted(self.bits(record, history)[0] for record in accepted)

    def state(self) -> dict[str, object]:
        """Hasil belajar dan kalibrasi. Bentuknya sama di Python, JavaScript, PHP, dan Go."""
        good, bad = ({str(k): n for k, n in sorted(c.items())} for c in self.counts)
        return {"asli": good, "spam": bad, "calibration": self.calibration}

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.state()))

    @classmethod
    def load(cls, path: str | Path, language: LetterModel | None = None) -> "Scorer":
        state = json.loads(Path(path).read_text())
        scorer = cls(language)
        for spam, key in enumerate(("asli", "spam")):
            scorer.counts[spam].update({int(k): v for k, v in state[key].items()})
        scorer.calibration = sorted(state["calibration"])
        return scorer
