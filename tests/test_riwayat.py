import random
import time

import pytest

from nirabal import History, Scorer
from nirabal.bukti import canonical_email, clean_name, digits, national_phone, similarity
from nirabal.riwayat import RECENT, distinctive, network, parse_time

BASE = {"company": "PT Lereng Sumber Rasa", "submitted_at": "2026-12-27 15:00:00", "ip": "203.0.113.7"}
# 203.0.113.0/24 adalah alamat dokumentasi, yang dianggap privat oleh Python.
IP = "36.68.1.7"
WORDS = [
    "sumber",
    "karya",
    "mitra",
    "jaya",
    "abadi",
    "rasa",
    "boga",
    "tirta",
    "surya",
    "cipta",
    "graha",
    "sinar",
    "kopi",
    "roti",
]


def random_record(r):
    return {
        "company": "PT " + " ".join(r.choices(WORDS, k=r.randint(1, 3))),
        "email": f"{r.choice(['a.b', 'ab', 'c', 'd+1'])}@{r.choice(['gmail.com', 'contoh.id'])}",
        "phone": "0812" + str(r.randint(0, 60)),
        "nib": str(r.randint(0, 60)),
        "npwp": str(r.randint(0, 60)),
    }


def brute_force(record, records):
    """Cara lama: bandingkan dengan semua data satu per satu."""
    name, shared, similar = clean_name(record["company"]), {}, set()
    makers = {"email": canonical_email, "phone": national_phone, "nib": digits, "npwp": digits}
    for old in records:
        other = clean_name(old["company"])
        if other == name:
            continue
        for field, make in makers.items():
            if make(record[field]) and make(old[field]) == make(record[field]):
                shared.setdefault(field, set()).add(other)
        if similarity(distinctive(name), distinctive(other)) >= 0.5:
            similar.add(other)
    return {k: min(len(v), 5) for k, v in shared.items()}, min(len(similar), 5)


def test_indeks_sama_dengan_cara_lama():
    r = random.Random(4)
    for size in (0, 1, 5, 40, 300):
        records = [random_record(r) for _ in range(size)]
        history = History(records)
        assert len(history) == size
        for record in [random_record(r) for _ in range(150)] + records[:50]:
            assert (history.shared(record), history.similar(record)) == brute_force(record, records)


def test_kata_industri_bukan_kemiripan():
    history = History({"company": f"{n} Asset Management Indonesia"} for n in ("Narada", "Prospera", "Emco"))
    assert history.similar({"company": "Kresna Asset Management Indonesia"}) == 0
    history = History({"company": f"PT Zentrova Mandiri {n}"} for n in ("Satu", "Dua", "Tiga"))
    assert history.similar({"company": "PT Zentrova Mandiri Empat"}) == 3


def test_nama_lama_tidak_dibandingkan():
    history = History([{"company": "Zentrova"}] + [{"company": f"x{i}"} for i in range(RECENT)])
    assert history.similar({"company": "Zentrova Baru"}) == 0


def test_nama_mirip_hanya_tujuh_hari():
    old = [
        {"company": f"Zentrova {i}", "submitted_at": t}
        for i, t in enumerate(("2026-12-10", "2026-12-25", "2026-12-28"))
    ]
    assert History(old).similar({"company": "Zentrova Baru", "submitted_at": "2026-12-27"}) == 1
    assert History(old).similar({"company": "Zentrova Baru"}) == 3


def test_daftar_biasa_dan_history_setara():
    r = random.Random(5)
    records, scorer = [random_record(r) for _ in range(60)], Scorer()
    for record in records[:20]:
        assert scorer.score(record, records) == scorer.score(record, History(records))


def test_pencarian_tidak_melambat():
    r = random.Random(6)
    make = lambda: "".join(r.choices("abcdefghijklmnopqrstuvwxyz", k=12))
    history = History({"company": make(), "submitted_at": str(i), "ip": IP} for i in range(20_000))
    start = time.perf_counter()
    for i in range(200):
        record = {"company": make(), "submitted_at": str(20_000 + i), "ip": IP}
        history.shared(record), history.similar(record), history.same_ip(record), history.surge(record)
    assert time.perf_counter() - start < 2


def test_ip_hanya_dalam_24_jam_dan_bukan_masa_depan():
    now = BASE | {"ip": IP}
    others = [
        {"company": "A", "ip": IP, "submitted_at": "2026-12-27 14:00:00"},
        {"company": "B", "ip": IP, "submitted_at": "2026-12-26 14:59:59"},
        {"company": "C", "ip": IP, "submitted_at": "2026-12-27 15:00:01"},
        {"company": "D", "ip": "36.68.1.8", "submitted_at": "2026-12-27 14:00:00"},
        now,
    ]
    assert History(others).same_ip(now) == 1


@pytest.mark.parametrize(
    "value, expected",
    [
        ("36.68.1.7", "36.68.1.7"),
        ("::ffff:36.68.1.7", "36.68.1.7"),
        ("10.0.0.1", ""),
        ("127.0.0.1", ""),
        ("bukan ip", ""),
        ("", ""),
        ("2404:c0:1:2:3::1", "2404:c0:1:2::/64"),
        ("2404:c0:1:2:9::9", "2404:c0:1:2::/64"),
    ],
)
def test_alamat(value, expected):
    assert network(value) == expected


def test_waktu():
    assert parse_time("2026-12-27T15:00:00Z") == parse_time("2026-12-27 22:00:00+07:00")
    assert parse_time("1766800000") == parse_time(1766800000) == 1766800000
    assert [parse_time(x) for x in ("", "kemarin", None, "nan", "inf")] == [None] * 5


def test_lonjakan():
    hour = 3600
    history = History({"company": str(i), "submitted_at": str(i * 2 * hour)} for i in range(120))
    calm = {"company": "x", "submitted_at": str(240 * hour)}
    assert history.surge(calm)[1] < 7
    for i in range(30):
        history.add({"company": f"s{i}", "submitted_at": str(240 * hour - 60)})
    assert history.surge(calm)[1] > 7
    assert any(e.kind == "lonjakan" for e in Scorer().score(calm, history).evidence)
    assert History([calm]).surge(calm) == (0, 0.0)  # riwayat terlalu pendek


def test_agen():
    def kinds(agent):
        return [e.kind for e in Scorer().score(BASE | {"user_agent": agent}).evidence]

    assert "agen" in kinds("python-requests/2.32") and "agen" in kinds("")
    assert "agen" not in kinds("Mozilla/5.0 (Linux; Android 14)") and "agen" not in kinds("okhttp/4.12")
    assert "agen" not in [e.kind for e in Scorer().score(BASE).evidence]


def test_perangkat():
    old = [{"company": "PT Lain", "device": "abc"}]
    assert Scorer().score(BASE | {"device": "abc"}, old).score > Scorer().score(BASE | {"device": "z"}, old).score
