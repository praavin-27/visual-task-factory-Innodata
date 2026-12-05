from vtf.concept import make_data, make_task
from vtf.seeding import rng_for


def test_same_seed_same_task():
    assert make_task(42) == make_task(42)


def test_different_seed_differs():
    assert make_task(1) != make_task(2)


def test_answer_is_max_of_data():
    for seed in range(50):
        t = make_task(seed)
        assert t["data"][t["answer"]] == max(t["data"].values())


def test_no_ties():
    for seed in range(200):
        vals = list(make_data(seed).values())
        assert len(vals) == len(set(vals))


def test_streams_are_independent():
    a = rng_for(7, "data").random()
    b = rng_for(7, "render").random()
    assert a != b
    assert rng_for(7, "data").random() == a
