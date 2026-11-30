"""Synchronization logic, free of sockets and sleeping, so it can be tested in-process.

A session owns the simulation for one player. The peer process calls, every tick:
make_packet() -> send; on_packet() for each received packet; try_tick() until it
returns a TickResult (None means the session is stalled waiting for remote input).
"""
import math
from dataclasses import dataclass
from typing import Callable

from bench.protocol import FRAME_MS, MAX_INPUTS, Packet
from bench.sim import checksum, initial_state, step


@dataclass
class TickResult:
    frame: int
    work_ms: float
    rollback_depth: int
    resim_frames: int
    correction: bool


def lockstep_delay_frames(delay_ms: float) -> int:
    return math.ceil(delay_ms / FRAME_MS - 1e-9) + 1


class Session:
    def __init__(self, player: int, local_inputs: list[int], load_us: int,
                 clock: Callable[[], float]):
        assert player in (1, 2)
        self.player = player
        self.local_inputs = local_inputs
        self.load_us = load_us
        self.clock = clock
        self.frame = 0                    # next frame to simulate
        self.state = initial_state()
        self.local: dict[int, int] = {}   # frame -> local bits scheduled for that frame
        self.remote: dict[int, int] = {}  # frame -> remote bits received
        self.remote_contig = -1           # all remote frames <= this have arrived
        self.remote_ack = -1              # remote has all our frames <= this
        self.last_confirmed = -1
        self.checksums: dict[int, int] = {}
        self.commands: list[tuple[int, float, float]] = []
        self.command_frames: list[tuple[int, int]] = []
        self._pending: dict[int, tuple[int, float]] = {}  # effect frame -> (sample frame, t_sample)
        self._sampled = -1                # last frame whose local input was sampled

    # -- network ---------------------------------------------------------
    def make_packet(self) -> Packet:
        start = self.remote_ack + 1
        inputs = [(f, self.local[f]) for f in range(start, start + MAX_INPUTS) if f in self.local]
        chk = self.checksums.get(self.last_confirmed, 0)
        return Packet(self.frame, self.remote_contig, inputs, self.last_confirmed, chk)

    def on_packet(self, p: Packet) -> None:
        for f, bits in p.inputs:
            if f > self.remote_contig and f not in self.remote:
                self.remote[f] = bits
        while self.remote_contig + 1 in self.remote:
            self.remote_contig += 1
        if p.ack > self.remote_ack:
            self.remote_ack = p.ack

    # -- helpers ---------------------------------------------------------
    def _bits(self, f: int) -> int:
        return self.local_inputs[f] if 0 <= f < len(self.local_inputs) else 0

    def _sample(self, delay: int) -> None:
        """Samples this tick's local input once, scheduling it `delay` frames ahead."""
        f = self.frame
        if self._sampled >= f:
            return
        self._sampled = f
        t = self.clock()
        self.local[f + delay] = self._bits(f)
        if f > 0 and self._bits(f) != self._bits(f - 1):
            self._pending[f + delay] = (f, t)

    def _order(self, local_bits: int, remote_bits: int) -> tuple[int, int]:
        return (local_bits, remote_bits) if self.player == 1 else (remote_bits, local_bits)

    def _record_effect(self, f: int) -> None:
        if f in self._pending:
            f_sample, t_sample = self._pending.pop(f)
            self.commands.append((f_sample, t_sample, self.clock()))
            self.command_frames.append((f_sample, f))

    def try_tick(self) -> TickResult | None:
        raise NotImplementedError


class LockstepSession(Session):
    def __init__(self, player: int, local_inputs: list[int], load_us: int,
                 clock: Callable[[], float], delay_frames: int):
        super().__init__(player, local_inputs, load_us, clock)
        self.delay_frames = delay_frames
        for f in range(delay_frames):     # both sides agree the first D frames are empty
            self.local[f] = 0
            self.remote[f] = 0
        self.remote_contig = delay_frames - 1

    def try_tick(self) -> TickResult | None:
        self._sample(self.delay_frames)
        f = self.frame
        if f > self.remote_contig:
            return None
        t0 = self.clock()
        self.state = step(self.state, *self._order(self.local[f], self.remote[f]), self.load_us)
        work = (self.clock() - t0) * 1000
        self._record_effect(f)
        self.checksums[f] = checksum(self.state)
        self.last_confirmed = f
        self.frame = f + 1
        return TickResult(f, work, 0, 0, False)


class RollbackSession(Session):
    """Input delay 0; missing remote input predicted as the last contiguous remote input."""

    def __init__(self, player: int, local_inputs: list[int], load_us: int,
                 clock: Callable[[], float], window: int = 8):
        super().__init__(player, local_inputs, load_us, clock)
        self.window = window
        self.snaps: dict = {}             # frame g -> state before simulating g
        self.used: dict[int, int] = {}    # frame g -> remote bits used when g was last simulated
        self.verified = -1                # frames <= this were simulated with true remote input
        self.rollbacks = 0
        self.resim_total = 0

    def _remote_or_predict(self, g: int) -> int:
        if g in self.remote:
            return self.remote[g]
        return self.remote.get(self.remote_contig, 0)

    def _sim(self, g: int) -> None:
        self.snaps[g] = self.state
        r = self._remote_or_predict(g)
        self.used[g] = r
        self.state = step(self.state, *self._order(self.local[g], r), self.load_us)

    def try_tick(self) -> TickResult | None:
        self._sample(0)
        f = self.frame
        if f - self.remote_contig > self.window:
            return None
        t0 = self.clock()

        # 1. earliest simulated frame whose remote input arrived and differs from the guess
        bad = next((g for g in range(self.verified + 1, f)
                    if g in self.remote and self.remote[g] != self.used[g]), None)
        depth, correction = 0, False
        if bad is not None:
            shown = checksum(self.state)
            self.state = self.snaps[bad]
            for g in range(bad, f):
                self._sim(g)
            depth = f - bad
            correction = checksum(self.state) != shown
            self.rollbacks += 1
            self.resim_total += depth

        # 2. this frame
        self._sim(f)
        work = (self.clock() - t0) * 1000
        self._record_effect(f)
        self.frame = f + 1

        # 3. frames whose inputs are now all known are final
        new_verified = min(self.remote_contig, f)
        for h in range(self.last_confirmed + 1, new_verified + 1):
            after = self.snaps[h + 1] if h + 1 <= f else self.state
            self.checksums[h] = checksum(after)
        if new_verified > self.last_confirmed:
            self.last_confirmed = new_verified
        self.verified = max(self.verified, new_verified)
        for g in [g for g in self.snaps if g < f - self.window - 1]:
            del self.snaps[g]
        return TickResult(f, work, depth, depth, correction)
