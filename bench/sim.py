"""Minimal deterministic two-player fighting game, integer-only."""
import struct
import time
import zlib
from dataclasses import dataclass, fields

LEFT, RIGHT, JUMP, ATTACK, BLOCK = 1, 2, 4, 8, 16

IDLE, WALK, AIR, ATTACKING, BLOCKING, HITSTUN = range(6)

ARENA_W = 10_000
WALK_SPEED = 60
JUMP_VY = 200
GRAVITY = 15
MAX_HP = 1000
ATTACK_FRAMES = 20          # total recovery of an attack
ATTACK_ACTIVE = 15          # recovery value on which the hit is checked
ATTACK_RANGE = 900
ATTACK_HEIGHT = 300
DAMAGE = 50
BLOCK_DAMAGE = 10
HITSTUN_FRAMES = 12
KNOCKBACK = 300
P1_START, P2_START = 3000, 7000


@dataclass(frozen=True, slots=True)
class State:
    frame: int
    p1_x: int
    p1_y: int
    p1_vy: int
    p1_hp: int
    p1_action: int
    p1_recovery: int
    p2_x: int
    p2_y: int
    p2_vy: int
    p2_hp: int
    p2_action: int
    p2_recovery: int
    rounds: int


_N_FIELDS = len(fields(State))
_PACK = struct.Struct("<" + "q" * _N_FIELDS)


def initial_state() -> State:
    return State(0, P1_START, 0, 0, MAX_HP, IDLE, 0,
                 P2_START, 0, 0, MAX_HP, IDLE, 0, 0)


def spin(us: int) -> None:
    """Artificial simulation cost: keeps the CPU busy for exactly `us` microseconds of wall time.

    Wall-time based on purpose: a fixed iteration count drifted 2-3x on this laptop with CPU
    frequency and P/E-core placement. Never touches the state, so determinism is unaffected."""
    end = time.perf_counter() + us / 1e6
    x = 1
    while time.perf_counter() < end:
        for _ in range(50):
            x = (x * 1103515245 + 12345) & 0xFFFFFFFF


def _move(p: list, inp: int) -> None:
    """p = [x, y, vy, hp, action, recovery]; applies one player's own input."""
    x, y, vy, hp, action, rec = p
    if rec > 0:
        rec -= 1
        if rec == 0 and action in (ATTACKING, HITSTUN):
            action = IDLE
    if y > 0 or vy > 0:                     # airborne
        y += vy
        vy -= GRAVITY
        if inp & LEFT:
            x -= WALK_SPEED
        if inp & RIGHT:
            x += WALK_SPEED
        if y <= 0:
            y, vy = 0, 0
            if action == AIR:
                action = IDLE
    elif rec == 0:
        if inp & ATTACK:
            action, rec = ATTACKING, ATTACK_FRAMES
        elif inp & BLOCK:
            action = BLOCKING
        elif inp & JUMP:
            action, vy = AIR, JUMP_VY
            y += vy
        elif inp & (LEFT | RIGHT):
            action = WALK
            if inp & LEFT:
                x -= WALK_SPEED
            if inp & RIGHT:
                x += WALK_SPEED
        else:
            action = IDLE
    x = min(max(x, 0), ARENA_W)
    p[:] = [x, y, vy, hp, action, rec]


def _hit(att: list, dfn: list) -> None:
    if att[4] != ATTACKING or att[5] != ATTACK_ACTIVE:
        return
    if abs(att[0] - dfn[0]) > ATTACK_RANGE or abs(att[1] - dfn[1]) > ATTACK_HEIGHT:
        return
    if dfn[4] == BLOCKING:
        dfn[3] -= BLOCK_DAMAGE
        return
    dfn[3] -= DAMAGE
    dfn[4], dfn[5] = HITSTUN, HITSTUN_FRAMES
    push = KNOCKBACK if dfn[0] >= att[0] else -KNOCKBACK
    dfn[0] = min(max(dfn[0] + push, 0), ARENA_W)


def step(s: State, in1: int, in2: int, load_us: int = 0) -> State:
    p1 = [s.p1_x, s.p1_y, s.p1_vy, s.p1_hp, s.p1_action, s.p1_recovery]
    p2 = [s.p2_x, s.p2_y, s.p2_vy, s.p2_hp, s.p2_action, s.p2_recovery]
    _move(p1, in1)
    _move(p2, in2)
    _hit(p1, p2)
    _hit(p2, p1)
    rounds = s.rounds
    if p1[3] <= 0 or p2[3] <= 0:
        rounds += 1
        p1 = [P1_START, 0, 0, MAX_HP, IDLE, 0]
        p2 = [P2_START, 0, 0, MAX_HP, IDLE, 0]
    if load_us:
        spin(load_us)
    return State(s.frame + 1, *p1, *p2, rounds)


def checksum(s: State) -> int:
    return zlib.crc32(_PACK.pack(*(getattr(s, f) for f in s.__slots__)))
