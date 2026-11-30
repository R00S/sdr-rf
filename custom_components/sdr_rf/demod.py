"""OOK demodulation: IQ samples in, frames of signed microsecond timings out.

This is the heart of the provider.  It is deliberately free of Home Assistant,
``asyncio`` and hardware imports so it can be unit-tested with synthetic IQ
(``tests/test_demod.py``) and reused whatever the sample source is.

The contract of the output is the one ``RadioFrequencyReceivedSignal`` uses:
alternating mark/space durations in microseconds, mark first and positive,
spaces negative.

    [240, -2550, 240, -240, ...]

A "frame" is one transmission: pulses separated by a gap shorter than
``frame_gap_us``.  Two remote presses therefore produce two frames.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

#: Frames below this many pulses are noise rather than a transmission.
MIN_FRAME_PULSES = 12
#: Frames above this are split (a stuck carrier, or several codes glued).
MAX_FRAME_PULSES = 600


@dataclass(frozen=True)
class DemodConfig:
    """Settings that shape slicing and framing."""

    sample_rate: int = 1_024_000
    #: A run shorter than this is a glitch and is folded into its neighbour.
    min_pulse_us: int = 80
    #: An off-run at least this long ends a frame.
    frame_gap_us: int = 12_000
    #: A mark longer than this cannot be part of an OOK frame.
    max_mark_us: int = 30_000
    #: The slicer sits this far between the noise floor and the peak.
    threshold_ratio: float = 0.5
    #: The peak must stand this far above the floor for a block to carry signal.
    min_signal_ratio: float = 4.0
    min_signal_absolute: float = 64.0


def magnitude(iq: bytes | np.ndarray) -> np.ndarray:
    """Return ``I^2 + Q^2`` for interleaved uint8 IQ samples.

    Squaring avoids a square root per sample while keeping the ordering the
    slicer needs: louder is bigger.  ``uint8`` is what ``rtl_tcp`` and
    ``pyrtlsdr`` both hand over (128 is zero).
    """
    samples = (
        np.frombuffer(iq, dtype=np.uint8)
        if isinstance(iq, (bytes, bytearray, memoryview))
        else np.asarray(iq, dtype=np.uint8)
    )
    if samples.size < 4:
        return np.empty(0, dtype=np.int32)
    values = samples.astype(np.int32) - 127
    return values[0::2] ** 2 + values[1::2] ** 2


def slice_level(block: np.ndarray, config: DemodConfig) -> float | None:
    """Return the on/off threshold for one block, or None when it is all noise.

    Slicing against the block's own floor and peak means AGC drift, a different
    dongle gain or a weak remote do not need recalibrating.  When the peak
    barely stands above the floor there is no signal, and slicing anyway would
    manufacture pulses out of noise.
    """
    if block.size == 0:
        return None
    floor = float(np.percentile(block, 50))
    peak = float(np.percentile(block, 99.5))
    span = peak - floor
    if span < max(floor * config.min_signal_ratio, config.min_signal_absolute):
        return None
    return floor + span * config.threshold_ratio


def runs_from_levels(levels: np.ndarray) -> list[tuple[bool, int]]:
    """Turn a boolean on/off sequence into ``(is_mark, sample_count)`` runs."""
    if levels.size == 0:
        return []
    changes = np.flatnonzero(levels[1:] != levels[:-1]) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes, [levels.size]))
    return [(bool(levels[start]), int(end - start)) for start, end in zip(starts, ends)]


class OokDemodulator:
    """Slice IQ blocks into frames of signed microsecond timings.

    Feed it blocks of any size; it keeps the run that is still open across the
    block boundary, so a pulse is never cut in half.  Call :meth:`flush` when
    the stream ends.
    """

    def __init__(self, config: DemodConfig | None = None) -> None:
        """Initialise with slicer settings and an empty frame buffer."""
        self.config = config or DemodConfig()
        self._pending: list[int] = []
        self._ready: list[list[int]] = []
        self._carry: tuple[bool, int] | None = None
        self.frames = 0

    # -- public --------------------------------------------------------
    def feed(self, iq: bytes | np.ndarray) -> list[list[int]]:
        """Add one block of IQ and return the frames it completed."""
        block = magnitude(iq)
        if block.size:
            for is_mark, samples in self._runs(block):
                self._push(is_mark, self._to_us(samples))
        return self._drain()

    def flush(self) -> list[list[int]]:
        """Close whatever frame is open and return it (end of stream)."""
        self._close()
        return self._drain()

    # -- slicing -------------------------------------------------------
    def _runs(self, block: np.ndarray) -> list[tuple[bool, int]]:
        """Return this block's runs, joining a run split by the boundary."""
        threshold = slice_level(block, self.config)
        if threshold is None:
            levels = np.zeros(block.size, dtype=bool)
        else:
            levels = block > threshold

        runs = runs_from_levels(levels)
        if self._carry is not None:
            carry_level, carry_samples = self._carry
            if runs and runs[0][0] == carry_level:
                runs[0] = (carry_level, runs[0][1] + carry_samples)
            else:
                runs.insert(0, (carry_level, carry_samples))
            self._carry = None

        # Hold back a run that touches the end of the block, unless it is a gap
        # long enough to close a frame: that must be acted on straight away.
        if runs:
            is_mark, samples = runs[-1]
            if is_mark or self._to_us(samples) < self.config.frame_gap_us:
                self._carry = runs.pop()
        return runs

    def _to_us(self, samples: int) -> int:
        """Convert a sample count to microseconds."""
        return int(round(samples * 1_000_000 / self.config.sample_rate))

    # -- framing -------------------------------------------------------
    def _push(self, is_mark: bool, duration_us: int) -> None:
        """Add one pulse or gap to the frame being assembled."""
        if duration_us <= 0:
            return
        if duration_us < self.config.min_pulse_us:
            self._absorb_glitch(duration_us)
            return
        if not is_mark and duration_us >= self.config.frame_gap_us:
            self._close()
            return
        if is_mark and duration_us > self.config.max_mark_us:
            self._close()
            return
        self._pending.append(duration_us if is_mark else -duration_us)
        if len(self._pending) >= MAX_FRAME_PULSES:
            self._close()

    def _absorb_glitch(self, duration_us: int) -> None:
        """Fold a too-short run into the pulse before it."""
        if not self._pending:
            return
        previous = self._pending[-1]
        if previous > 0:
            self._pending[-1] = previous + duration_us
        elif previous < 0:
            self._pending[-1] = previous - duration_us

    def _close(self) -> None:
        """Finish the frame being assembled, if it is worth keeping."""
        pending = self._pending
        self._pending = []
        while pending and pending[0] < 0:
            pending.pop(0)
        if not pending or pending[0] <= 0:
            return
        if len(pending) < MIN_FRAME_PULSES:
            return
        del pending[MAX_FRAME_PULSES:]
        self.frames += 1
        self._ready.append(pending)

    def _drain(self) -> list[list[int]]:
        """Return the completed frames and forget them."""
        ready = self._ready
        self._ready = []
        return ready
