"""Synthetic IQ checks for the OOK demodulator.

Run with::

    python tests/test_demod.py

No dongle: a frame is rendered into IQ samples the way an OOK signal looks
after the tuner, and the demodulator has to recover the pulse widths, the
frame boundaries and the glitch handling from that.
"""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "custom_components", "sdr_rf"))

from demod import (  # noqa: E402
    DemodConfig,
    OokDemodulator,
    magnitude,
)

FAILED: list[str] = []
SAMPLE_RATE = 1_024_000
SAMPLES_PER_US = SAMPLE_RATE / 1_000_000

# A plausible arctech self-learning frame: short mark + long sync gap, then
# long/short symbols at 240 us and 1270 us.
ARCTECH_ON = [
    240, -2550, 240, -2550, 240, -240, 240, -1270, 240, -240,
    240, -240, 240, -1270, 240, -240, 240, -2550, 240,
]


def check(name: str, condition: bool, detail: str = "") -> None:
    """Record one assertion."""
    if condition:
        print(f"  PASS  {name}")
    else:
        print(f"  FAIL  {name} {detail}")
        FAILED.append(name)


def render(timings: list[int], *, gap_us: int = 0, level: int = 60) -> bytes:
    """Render signed microsecond timings as interleaved uint8 IQ."""
    levels: list[int] = []
    for timing in timings:
        count = max(1, int(round(abs(timing) * SAMPLES_PER_US)))
        levels.extend([1 if timing > 0 else 0] * count)
    if gap_us:
        levels.extend([0] * int(round(gap_us * SAMPLES_PER_US)))
    values = np.where(np.asarray(levels, dtype=np.uint8) == 1, level, 2)
    iq = np.empty(values.size * 2, dtype=np.uint8)
    iq[0::2] = 127 + values
    iq[1::2] = 127
    return iq.tobytes()


def demod() -> OokDemodulator:
    """Return a demodulator configured for the synthetic sample rate."""
    return OokDemodulator(DemodConfig(sample_rate=SAMPLE_RATE))


def test_single_frame() -> None:
    """One transmission decodes to its own pulse widths."""
    print("single frame")
    frames = demod().feed(render(ARCTECH_ON, gap_us=50_000))
    check("one frame", len(frames) == 1, f"got {len(frames)}")
    if not frames:
        return
    frame = frames[0]
    check("length", len(frame) == len(ARCTECH_ON), f"{len(frame)} != {len(ARCTECH_ON)}")
    check("preamble mark", abs(frame[0] - 240) <= 25, f"first={frame[0]}")
    check("sync gap", abs(frame[1] + 2550) <= 60, f"second={frame[1]}")
    check("long symbol", abs(frame[7] + 1270) <= 60, f"eighth={frame[7]}")
    check(
        "alternating signs",
        all((a > 0) != (b > 0) for a, b in zip(frame, frame[1:])),
        str(frame),
    )


def test_two_frames() -> None:
    """A long silence splits two transmissions into two frames."""
    print("two frames")
    iq = render(ARCTECH_ON, gap_us=20_000) + render(ARCTECH_ON, gap_us=20_000)
    frames = demod().feed(iq)
    check("two frames", len(frames) == 2, f"got {len(frames)}")
    if len(frames) == 2:
        check("same shape", len(frames[0]) == len(frames[1]), f"{len(frames[0])}/{len(frames[1])}")


def test_block_boundaries() -> None:
    """A frame cut into small blocks still comes out whole."""
    print("block boundaries")
    iq = render(ARCTECH_ON, gap_us=40_000)
    device = demod()
    frames: list[list[int]] = []
    step = 4096
    for start in range(0, len(iq), step):
        frames.extend(device.feed(iq[start : start + step]))
    frames.extend(device.flush())
    check("one frame across blocks", len(frames) == 1, f"got {len(frames)}")
    if frames:
        check("not truncated", len(frames[0]) >= len(ARCTECH_ON) - 1, str(frames[0]))


def test_glitch_absorbed() -> None:
    """A 20 us dropout inside a mark does not become a pulse."""
    print("glitch")
    glitched = [240, -2550, 240, -240, 240, -20, 240] + [240, -240] * 10 + [240]
    frames = demod().feed(render(glitched, gap_us=40_000))
    check("frame survives", len(frames) == 1, f"got {len(frames)}")
    if frames:
        widths = [abs(t) for t in frames[0]]
        check("no tiny pulses", min(widths) >= 80, str(widths[:8]))


def test_noise_only() -> None:
    """A block of noise produces nothing."""
    print("noise")
    rng = np.random.default_rng(7)
    noise = (127 + rng.integers(0, 4, size=1 << 14)).astype(np.uint8).tobytes()
    check("no frames", demod().feed(noise) == [], "noise produced a frame")
    check("magnitude shape", magnitude(noise).size == 1 << 13)


def test_short_frame_dropped() -> None:
    """Too few pulses is noise, not a frame."""
    print("short frame")
    frames = demod().feed(render([240, -2550, 240, -240, 240, -240, 240], gap_us=40_000))
    check("dropped", frames == [], f"got {frames}")


def test_weak_and_strong_levels() -> None:
    """The block-relative slicer works at different signal levels."""
    print("levels")
    for level in (12, 60, 120):
        frames = demod().feed(render(ARCTECH_ON, gap_us=40_000, level=level))
        check(f"level {level}", len(frames) == 1, f"got {len(frames)}")


def main() -> int:
    """Run every case."""
    test_single_frame()
    test_two_frames()
    test_block_boundaries()
    test_glitch_absorbed()
    test_noise_only()
    test_short_frame_dropped()
    test_weak_and_strong_levels()
    print()
    if FAILED:
        print(f"{len(FAILED)} FAILED: {', '.join(FAILED)}")
        return 1
    print("ALL PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
