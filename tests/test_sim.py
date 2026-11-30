import time

from bench.sim import initial_state, step, checksum, LEFT, RIGHT, ATTACK
from bench.bot import input_sequence


def test_step_is_deterministic():
    a = b = initial_state()
    seq1, seq2 = input_sequence(1, 600), input_sequence(2, 600)
    for i in range(600):
        a = step(a, seq1[i], seq2[i])
        b = step(b, seq1[i], seq2[i])
    assert checksum(a) == checksum(b)


def test_state_has_only_ints():
    s = initial_state()
    assert all(type(getattr(s, f)) is int for f in s.__slots__)


def test_inputs_change_state():
    a = step(initial_state(), RIGHT, 0)
    b = step(initial_state(), LEFT, 0)
    assert checksum(a) != checksum(b)


def test_game_is_not_trivial_over_time():
    # over a long run with bots, someone must take damage
    s = initial_state()
    seq1, seq2 = input_sequence(1, 3000), input_sequence(2, 3000)
    for i in range(3000):
        s = step(s, seq1[i], seq2[i])
    assert s.p1_hp < 1000 or s.p2_hp < 1000


def test_load_changes_cost_not_logic():
    s1 = step(initial_state(), ATTACK, 0, load_us=0)
    s2 = step(initial_state(), ATTACK, 0, load_us=3000)
    assert s1 == s2


def test_load_costs_exact_wall_time_in_a_60hz_loop():
    # regression: iteration-based load drifted 2-3x with CPU frequency / P vs E cores
    s, costs = initial_state(), []
    nxt = time.perf_counter()
    for _ in range(60):
        rem = nxt - time.perf_counter()
        if rem > 0:
            time.sleep(rem)
        t = time.perf_counter()
        s = step(s, RIGHT, LEFT, load_us=2000)
        costs.append((time.perf_counter() - t) * 1000)
        nxt += 1 / 60
    costs.sort()
    assert costs[0] >= 2.0
    assert costs[30] < 2.3


def test_bot_reproducible_and_holds():
    a, b = input_sequence(7, 1000), input_sequence(7, 1000)
    assert a == b
    changes = sum(1 for i in range(1, 1000) if a[i] != a[i - 1])
    assert 1000 / 30 <= changes <= 1000 / 5 + 1
    assert input_sequence(8, 1000) != a
