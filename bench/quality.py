"""Detects frames slowed by the OS rather than by the simulation.

With the wall-time load, a frame's work is (1 + resimulated frames) x load plus ~0.1-1 ms of game
logic and bookkeeping. Anything more than HICCUP_MS above that was the process being preempted."""
BASE_MS = 2.0
HICCUP_MS = 10.0
RETRY_ABOVE = 20          # hiccup frames per run (both players) that trigger one automatic re-run


def is_hiccup(work_ms: float, resim_frames: int, load_ms: float) -> bool:
    return work_ms > (1 + resim_frames) * load_ms + BASE_MS + HICCUP_MS
