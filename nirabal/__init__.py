"""Nilai data pendaftaran yang tampak dummy atau spam."""

from .penilai import Evidence, Result, Scorer
from .riwayat import History

__all__ = ["Evidence", "History", "Result", "Scorer"]
