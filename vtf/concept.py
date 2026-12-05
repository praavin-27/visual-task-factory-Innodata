"""Stage 1 concept demo: seed -> data -> question -> answer key.

No image is drawn yet (that is stage 2). The point is to show that the
answer comes from the DATA, so it is correct without looking at any picture.
"""
from .seeding import rng_for

FRUITS = ["Apple", "Banana", "Cherry", "Mango", "Grape", "Peach"]


def make_data(seed: int, n_bars: int = 4) -> dict:
    rng = rng_for(seed, "concept-data")
    labels = rng.sample(FRUITS, n_bars)
    values = rng.sample(range(10, 100), n_bars)  # distinct, so no ties
    return dict(zip(labels, values))


def make_task(seed: int, n_bars: int = 4) -> dict:
    data = make_data(seed, n_bars)
    answer = max(data, key=data.get)
    return {
        "seed": seed,
        "data": data,
        "question": "Which fruit has the tallest bar?",
        "answer": answer,
    }


def demo(seed: int = 42) -> str:
    t = make_task(seed)
    lines = [
        f"seed            : {t['seed']}",
        "data (hidden)   : " + ", ".join(f"{k} {v}" for k, v in t["data"].items()),
        f"question        : {t['question']}",
        f"answer key      : {t['answer']}   <- computed from data, not from an image",
    ]
    return "\n".join(lines)
