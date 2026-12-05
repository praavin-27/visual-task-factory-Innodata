"""Seeded random streams.

Every stage asks for its OWN stream by name, so changing one stage never
changes the random numbers another stage sees. Same seed -> same output.
"""
import hashlib
import random


def rng_for(seed: int, key: str) -> random.Random:
    """Return an independent, repeatable random stream for (seed, key)."""
    digest = hashlib.sha256(f"{seed}:{key}".encode()).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def stable_int(text: str) -> int:
    """A repeatable integer from text.

    Python's built-in hash() is randomised per process, so it must never be
    used for anything we promise to reproduce.
    """
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:6], "big")
