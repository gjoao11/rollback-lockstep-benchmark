import time

from bench.bot import input_sequence
from bench.session import LockstepSession, lockstep_delay_frames
from bench.sim import checksum, initial_state, step
from tests.harness import run_pair


def reference_checksums(seq1, seq2, n):
    s, out = initial_state(), {}
    for f in range(n):
        s = step(s, seq1[f], seq2[f])
        out[f] = checksum(s)
    return out


def lockstep(player, delay_ms=50, n=600):
    return LockstepSession(player, input_sequence(player, n), 0, time.perf_counter,
                           delay_frames=lockstep_delay_frames(delay_ms))


def test_lockstep_delay_frames():
    assert lockstep_delay_frames(0) == 1
    assert lockstep_delay_frames(25) == 3
    assert lockstep_delay_frames(50) == 4
    assert lockstep_delay_frames(100) == 7


def test_lockstep_matches_shifted_reference():
    a, b = run_pair(lockstep(1), lockstep(2), delay_ticks=3, n_frames=600)
    d = lockstep_delay_frames(50)
    seq1 = [0] * d + input_sequence(1, 600)
    seq2 = [0] * d + input_sequence(2, 600)
    ref = reference_checksums(seq1, seq2, 600)
    assert len(a.checksums) == 600 and len(b.checksums) == 600
    assert all(a.checksums[f] == b.checksums[f] == ref[f] for f in range(600))


def test_lockstep_delay_zero():
    a, b = run_pair(lockstep(1, delay_ms=0), lockstep(2, delay_ms=0), delay_ticks=0, n_frames=300)
    assert a.frame == 300 and b.frame == 300


def test_lockstep_stalls_without_remote():
    s = LockstepSession(1, input_sequence(1, 100), 0, time.perf_counter, delay_frames=2)
    results = [s.try_tick() for _ in range(5)]
    assert results[0] is not None and results[1] is not None
    assert results[2:] == [None, None, None]
    assert s.frame == 2


def test_lockstep_stalls_when_network_slower_than_delay():
    # delay 0 ms nominal -> D=1, but the network takes 3 ticks: frames must stall, not desync
    a, b = run_pair(lockstep(1, delay_ms=0), lockstep(2, delay_ms=0), delay_ticks=3, n_frames=300)
    assert a.frame == 300 and all(a.checksums[f] == b.checksums[f] for f in range(300))


def test_lockstep_responsiveness_in_frames():
    a, _ = run_pair(lockstep(1), lockstep(2), delay_ticks=2, n_frames=600)
    assert len(a.command_frames) > 20
    assert all(eff - f == 4 for f, eff in a.command_frames)
    assert all(t_eff >= t_s for _, t_s, t_eff in a.commands)


def test_on_packet_idempotent_and_reordered():
    a, b = run_pair(lockstep(1), lockstep(2), delay_ticks=3, reorder=True, drop_every=7, n_frames=600)
    assert a.frame == 600 and b.frame == 600
    assert all(a.checksums[f] == b.checksums[f] for f in range(600))


# ---- Rollback ------------------------------------------------------------
from bench.session import RollbackSession  # noqa: E402


def rollback(player, n=600, window=8):
    return RollbackSession(player, input_sequence(player, n), 0, time.perf_counter, window=window)


def _ref600():
    return reference_checksums(input_sequence(1, 600), input_sequence(2, 600), 600)


def test_rollback_converges_to_reference():
    a, b = run_pair(rollback(1), rollback(2), delay_ticks=3, n_frames=600)
    ref = _ref600()
    for s in (a, b):
        assert len(s.checksums) > 550
        assert all(s.checksums[f] == ref[f] for f in s.checksums)


def test_rollback_zero_latency_only_depth_one():
    # remote input for frame f is sampled while f is simulated locally, so even a 0 ms network
    # leaves a 1-frame prediction gap: rollbacks may happen but never deeper than 1
    a, b = rollback(1), rollback(2)
    results = []
    orig = a.try_tick
    a.try_tick = lambda: results.append(orig()) or results[-1]
    run_pair(a, b, delay_ticks=0, n_frames=300)
    assert a.frame == 300
    assert max(r.rollback_depth for r in results if r) <= 1


def test_rollback_happens_with_latency():
    a, _ = run_pair(rollback(1), rollback(2), delay_ticks=3, n_frames=600)
    assert a.rollbacks > 0 and a.resim_total >= a.rollbacks


def test_rollback_tick_reports_depth():
    a, b = rollback(1), rollback(2)
    results = []
    orig = a.try_tick
    a.try_tick = lambda: results.append(orig()) or results[-1]
    run_pair(a, b, delay_ticks=3, n_frames=600)
    depths = [r.rollback_depth for r in results if r and r.rollback_depth]
    assert depths and all(1 <= d <= 8 for d in depths)
    assert all(r.resim_frames == r.rollback_depth for r in results if r)


def test_rollback_responsiveness_same_frame():
    a, _ = run_pair(rollback(1), rollback(2), delay_ticks=3, n_frames=600)
    assert len(a.command_frames) > 20
    assert all(eff == f for f, eff in a.command_frames)


def test_rollback_stalls_when_window_full():
    s = RollbackSession(1, input_sequence(1, 100), 0, time.perf_counter, window=8)
    results = [s.try_tick() for _ in range(12)]
    assert all(r is not None for r in results[:8])
    assert results[8] is None and s.frame == 8


def test_rollback_with_loss_and_reorder_converges():
    a, b = run_pair(rollback(1), rollback(2), delay_ticks=4, reorder=True, drop_every=5, n_frames=600)
    ref = _ref600()
    assert a.frame == 600 and b.frame == 600
    for s in (a, b):
        assert all(s.checksums[f] == ref[f] for f in s.checksums)


def test_rollback_long_delay_hits_window_but_finishes():
    a, b = run_pair(rollback(1), rollback(2), delay_ticks=10, n_frames=300)
    ref = _ref600()
    assert a.frame == 300 and all(a.checksums[f] == ref[f] for f in a.checksums)
