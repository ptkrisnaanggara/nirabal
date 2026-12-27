"""Riwayat kiriman yang diindeks, supaya pencarian tetap cepat saat datanya banyak.

Identitas disimpan apa adanya di memori dan tidak pernah ditulis ke disk oleh nirabal.
"""

import ipaddress
import json
import math
import re
from bisect import bisect_left, bisect_right, insort
from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

from .bukti import canonical_email, clean_name, digits, field, national_phone, similarity, strip, trigrams

Record = Mapping[str, str]
HOUR = 3600.0
IP_WINDOW = 24 * HOUR
NAME_WINDOW = 7 * 24 * HOUR
BASELINE_HOURS = 7 * 24
MIN_BASELINE_HOURS = 3 * 24
SIMILAR = 0.5
RECENT = 2_000  # nama hanya dibandingkan dengan sekian usaha terbaru
ENOUGH = 5  # bukti sudah mentok di jumlah ini, jadi pencarian boleh berhenti

MAKERS = {
    "email": canonical_email,
    "phone": national_phone,
    "nib": digits,
    "npwp": digits,
    "device": strip,
}


ISO = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})"
    r"(?:[T ]([0-9]{2}):([0-9]{2})(?::([0-9]{2})(\.[0-9]{1,9})?)?(Z|[+-][0-9]{2}:?[0-9]{2})?)?"
)
EPOCH = re.compile(r"-?[0-9]{1,15}(?:\.[0-9]{1,9})?")


def parse_time(value: object) -> float | None:
    """Baca ISO 8601, datetime, atau detik epoch. Waktu tanpa zona dianggap UTC."""
    if isinstance(value, datetime):
        return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).timestamp()
    text = strip(str(value))
    if EPOCH.fullmatch(text):
        return float(text)
    if not (match := ISO.fullmatch(text)):
        return None
    year, month, day, hour, minute, second = (int(x or 0) for x in match.groups()[:6])
    try:
        moment = datetime(year, month, day, hour, minute, second, tzinfo=timezone.utc)
    except ValueError:
        return None
    seconds = moment.timestamp() + float(match[7] or 0)
    zone = match[8]
    if zone and zone != "Z":
        offset = int(zone[1:3]) * 3600 + int(zone[-2:]) * 60
        seconds -= offset if zone[0] == "+" else -offset
    return seconds


# Alamat dalam jaringan biasanya milik proxy sendiri, bukan pengirim.
INTERNAL = [
    ipaddress.ip_network(block)
    for block in ("0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16")
    + ("172.16.0.0/12", "192.168.0.0/16", "::/64", "fc00::/7", "fe80::/10")
]


def network(value: str) -> str:
    """Alamat IPv4 apa adanya; IPv6 per /64, karena satu pelanggan mendapat satu blok."""
    try:
        address = ipaddress.ip_address(strip(value))
    except ValueError:
        return ""
    if isinstance(address, ipaddress.IPv6Address):
        address = address.ipv4_mapped or address
    if "%" in value or any(address.version == block.version and address in block for block in INTERNAL):
        return ""
    return str(address) if address.version == 4 else f"{int(address) >> 64:016x}/64"


def usaha(record: Record) -> str:
    return clean_name(field(record, "company") or field(record, "merchant"))


@lru_cache(maxsize=1)
def _common_words() -> frozenset[str]:
    return frozenset(json.loads(Path(__file__).with_name("kata_umum.json").read_text(encoding="utf-8")))


def distinctive(name: str) -> frozenset[str]:
    """Potongan huruf dari kata yang khas. Tanpa ini, semua "... Asset Management" tampak mirip."""
    words = [w for w in name.split() if w not in _common_words()]
    return trigrams(" ".join(words)) if words else frozenset()


class History:
    """Kumpulan kiriman sebelumnya. Panggil add() setelah tiap kiriman dinilai."""

    def __init__(self, records: Iterable[Record] = ()) -> None:
        self._size = 0
        self._names: dict[str, int] = {}
        self._grams: list[frozenset[str]] = []
        self._seen: list[list[float]] = []  # waktu kiriman tiap usaha
        self._by_gram: dict[str, list[int]] = defaultdict(list)
        self._by_key: dict[tuple[str, str], list[int]] = defaultdict(list)
        self._by_ip: dict[str, list[tuple[float, int]]] = defaultdict(list)
        self._times: list[float] = []
        for record in records:
            self.add(record)

    def __len__(self) -> int:
        return self._size

    def add(self, record: Record) -> None:
        self._size += 1
        name = usaha(record)
        number = self._names.get(name)
        if number is None:
            number = self._names[name] = len(self._grams)
            self._grams.append(distinctive(name))
            self._seen.append([])
            for gram in self._grams[number]:
                self._by_gram[gram].append(number)
        for key, make in MAKERS.items():
            if value := make(field(record, key)):
                owners = self._by_key[key, value]
                # Satu lebih banyak dari yang dibutuhkan, karena usaha sendiri tidak dihitung.
                if number not in owners and len(owners) <= ENOUGH:
                    owners.append(number)
        time = parse_time(record.get("submitted_at"))
        if time is not None:
            insort(self._times, time)
            insort(self._seen[number], time)
            if ip := network(field(record, "ip")):
                insort(self._by_ip[ip], (time, number))

    def shared(self, record: Record) -> dict[str, int]:
        """Jumlah usaha lain yang memakai identitas yang sama, per field (paling banyak 5)."""
        me = self._names.get(usaha(record))
        result = {}
        for key, make in MAKERS.items():
            value = make(field(record, key))
            others = [n for n in self._by_key.get((key, value), ()) if n != me] if value else []
            if others:
                result[key] = min(len(others), ENOUGH)
        return result

    def similar(self, record: Record) -> int:
        """Jumlah usaha lain yang namanya mirip di antara yang terbaru (paling banyak 5).

        Penyaringan awalan: nama yang mirip pasti memuat salah satu dari beberapa
        potongan terlangka, jadi cukup itu yang dicari. Hasilnya tetap eksak.

        Jika waktunya diketahui, hanya tujuh hari terakhir yang dihitung. Tanpa batas ini,
        salah tuduh naik terus seiring bertambahnya riwayat.
        """
        name = usaha(record)
        grams = distinctive(name)
        oldest = len(self._grams) - RECENT
        time = parse_time(record.get("submitted_at"))
        me = self._names.get(name)
        needed = len(grams) - math.ceil(SIMILAR * len(grams)) + 1
        rarest = sorted(grams, key=lambda g: (len(self._by_gram.get(g, ())), g))[:needed]
        seen: set[int] = set()
        found = 0
        for gram in rarest:
            for number in reversed(self._by_gram.get(gram, ())):
                if number < oldest:
                    break
                if number != me and number not in seen:
                    seen.add(number)
                    if self._active(number, time) and similarity(grams, self._grams[number]) >= SIMILAR:
                        found += 1
                    if found == ENOUGH:
                        return found
        return found

    def _active(self, number: int, time: float | None) -> bool:
        """Apakah usaha ini mengirim dalam tujuh hari sebelum `time`."""
        seen = self._seen[number]
        if time is None or not seen:
            return True
        last = bisect_right(seen, time)
        return last > 0 and seen[last - 1] >= time - NAME_WINDOW

    def same_ip(self, record: Record) -> int:
        """Jumlah usaha lain dari IP yang sama dalam 24 jam terakhir (paling banyak 5)."""
        time, ip = parse_time(record.get("submitted_at")), network(field(record, "ip"))
        if time is None or not ip:
            return 0
        rows = self._by_ip.get(ip, [])
        me = self._names.get(usaha(record), -1)
        others: set[int] = set()
        for i in range(bisect_right(rows, (time, math.inf)) - 1, -1, -1):
            if rows[i][0] < time - IP_WINDOW or len(others) == ENOUGH:
                break
            if rows[i][1] != me:
                others.add(rows[i][1])
        return len(others)

    def surge(self, record: Record) -> tuple[int, float]:
        """Jumlah kiriman satu jam terakhir dan keanehannya dalam bit.

        Dibandingkan dengan jumlah per jam selama tujuh hari sebelumnya, memakai sebaran
        binomial negatif karena jam ramai dan sepi membuat datanya lebih menyebar.
        """
        time = parse_time(record.get("submitted_at"))
        if time is None or not self._times:
            return 0, 0.0
        hours = min(BASELINE_HOURS, int((time - self._times[0]) / HOUR) - 1)
        if hours < MIN_BASELINE_HOURS:
            return 0, 0.0
        edges = [bisect_left(self._times, time - h * HOUR) for h in range(hours + 2)]
        counts = [a - b for a, b in pairwise(edges)]
        now, past = counts[0], counts[1:]
        mean = max(sum(past) / len(past), 0.1)
        variance = sum((c - mean) ** 2 for c in past) / len(past)
        return now, -math.log2(max(_tail(now, mean, variance), 1e-12))


def _tail(count: int, mean: float, variance: float) -> float:
    """Peluang mendapat paling sedikit `count` pada sebaran binomial negatif."""
    size = mean * mean / max(variance - mean, mean * 0.01)
    keep = size / (size + mean)
    term, below = keep**size, 0.0
    for k in range(count):
        below += term
        term *= (k + size) / (k + 1) * (1 - keep)
        if term < 1e-15 and k > mean:
            break
    return max(0.0, 1 - below)


def poisson_bits(count: int, mean: float) -> float:
    """Keanehan `count` kejadian jika rata-ratanya `mean`, dalam bit."""
    below, term = 0.0, math.exp(-mean)
    for k in range(count):
        below += term
        term *= mean / (k + 1)
    return -math.log2(max(1 - below, 1e-12))
