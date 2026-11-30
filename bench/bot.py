"""Seeded input generators standing in for human players."""
import random

from bench.sim import LEFT, RIGHT, JUMP, ATTACK, BLOCK

_COMBOS = [0, LEFT, RIGHT, JUMP, ATTACK, BLOCK,
           RIGHT | JUMP, LEFT | JUMP, RIGHT | ATTACK, LEFT | ATTACK]


def input_sequence(seed: int, n_frames: int) -> list[int]:
    """Hold a random button combo for 5-30 frames, then switch to a different one."""
    rng = random.Random(seed)
    out: list[int] = []
    cur = rng.choice(_COMBOS)
    while len(out) < n_frames:
        out.extend([cur] * rng.randint(5, 30))
        cur = rng.choice([c for c in _COMBOS if c != cur])
    return out[:n_frames]
