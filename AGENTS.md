# Agent Handover Document

> **FIRST: read the branch timeline file before doing anything.**
> Every branch has one at `docs/<branch-name>-<A.B.C.x>.md`
> (e.g. `docs/main-1.0.0.x.md`).
> Find it: `BRANCH=$(git branch --show-current | sed 's|.*/||'); VERSION=$(jq -r '.version' custom_components/sdr_rf/manifest.json | cut -d. -f1-3); echo "docs/${BRANCH}-${VERSION}.x.md"`

This document gives AI agents and new contributors the context to work on this
repository without rediscovering it: what it is, how it is wired, what has
already been decided and why, and which rules must not be broken.

## Repository Overview

**SDR RF** makes an RTL-SDR a **receiver** in Home Assistant's
`radio_frequency` building block (2026.5+). One integration owns the 433 MHz
hardware and others send and receive through it; receivers are rare, and
nothing exposed an SDR as one. This integration demodulates OOK itself and
publishes measured pulse timings, so the companion project TellStick Local
(§21 of its user guide, since 3.6.0.1) can consume real air instead of only
re-encoding what its own hardware heard.

**Deliberately not an add-on.** A USB-owning add-on plus a bridge was
considered and rejected: HAOS cannot open the USB device from Core, but
`rtl_tcp` already solves that and the integration can demodulate in-process.
One HACS install, no custom add-on, no MQTT.

## Architecture

```
custom_components/sdr_rf/   __init__.py  config_flow.py  const.py
                            demod.py     manager.py      radio_frequency.py
                            sources.py   manifest.json   strings.json
                            translations/en.json
tests/                      test_demod.py  test_rtl_tcp.py
docs/main-1.0.0.x.md        branch timeline
hacs.json  AGENTS.md  CHORES.md  README.md  LICENSE.md
```

Data flow: `sources.py` (rtl_tcp or local pyrtlsdr) yields interleaved uint8
IQ pairs, `demod.py` slices the envelope into frames, `manager.py` owns one
stream per entry and fans frames out, `radio_frequency.py` publishes each frame
as a `RadioFrequencyReceivedSignal` for any consumer integration.

Key decisions, not to be silently reversed:

1. Frames are **measured timings**, never reconstructions. `demod.py` output
   goes to the entity unmodified.
2. The frame contract is signed microseconds, mark first, spaces negative:
   `[240, -2550, 240, ...]`, exactly what `RadioFrequencyReceivedSignal` wants.
3. No add-on, by design; `rtl_tcp` covers HAOS, local USB is the exception.
4. **OOK only** - the slicer is an envelope demodulator, not an FSK front end.
5. Slicing is block-relative (median floor, 99.5th percentile peak, midpoint
   threshold), so gain and AGC need no calibration; a block without a real
   peak produces nothing.
6. Framing: runs under `min_pulse_us` are glitches folded into a neighbour; a
   space ≥ `frame_gap_us` ends a frame; a mark over `max_mark_us` cannot belong
   to one; fewer than 12 pulses is noise; more than 600 are split.

## Configuration

An entry stores `source`, `frequency`, `sample_rate`, `gain` and, for rtl_tcp,
`host`/`port`; defaults live in `const.py`. There is no options flow yet, so a
setting change means re-adding the entry - keep unique ids stable if one is
added. The flow probes rtl_tcp by reading the 12-byte `RTL0` header, because an
open port is not evidence of rtl_tcp.

## Common Issues and Solutions

- **`cannot_connect`** - nothing listens, or something else does. Check the
  host from the Core container's point of view; `localhost` is the container.
- **`usb_unavailable`** - local USB needs `librtlsdr` and `/dev/bus/usb`, which
  HAOS does not provide. Use rtl_tcp; do not "fix" it with an add-on.
- **Receiver never changes** - no frames reached the slicer. Watch
  `sdr_rf_frame` in Developer Tools → Events; if none arrive, check band,
  antenna, gain, and whether the transmitter is OOK at all.
- **Pulses too long or short** - `sample_rate` disagrees with the source; every
  timing scales by the ratio and looks like a protocol error downstream.

## Development Notes

```bash
python tests/test_demod.py     # synthetic IQ: timings, frames, glitches, noise
python tests/test_rtl_tcp.py   # rtl_tcp handshake, commands, byte alignment
python -m pyflakes custom_components/sdr_rf/demod.py custom_components/sdr_rf/sources.py tests/*.py
```

Both suites need only Python and `numpy`. `demod.py` and `sources.py` import
Home Assistant only for typing and fall back to plain imports, so the tests
load them straight from `custom_components/sdr_rf/`. Keep it that way.
Anything touching `manager.py` or `radio_frequency.py` needs a real Home
Assistant to exercise; verify it there and say plainly when a check was not run.

Known Home Assistant breaking changes: `radio_frequency`/`rf_protocols` exist
only from 2026.5 (guarded imports keep older Core loading), and an OptionsFlow
must not take `config_entry` in `__init__` (2025.12+).

## Changelog

Users see `README.md` (a HACS integration has no Supervisor changelog tab).
Keep it and the GitHub release notes agreeing with `manifest.json`. If a
`CHANGELOG.md` is added, its newest `## ` heading must match the manifest
version and every bump adds a section at the top.

## Version bumping - continue the fourth digit

The version is `X.Y.Z.W` in `custom_components/sdr_rf/manifest.json` (the load
gate: Home Assistant keeps old code until it changes).

- **Default for every change - fix, behaviour change or new feature - is
  `W + 1`.** `1.0.0.0` → `1.0.0.1` → `1.0.0.2`. A feature is **not** a reason
  to touch `Y` or `Z`.
- **A published version anchors the line.** Once `1.0.0.0` shipped, the next
  release is `1.0.0.1`. Never walk back; HACS compares versions.
- **Never raise `Y` or `Z` on your own initiative.** Promoting a line
  (`1.0.0.x` → `1.0.1.0`, or → `2.0.0.0`) is the maintainer's decision.
- The timeline follows the first three segments,
  `docs/<branch>-<A.B.C>.x.md`; patches in one line append a section.

## Related Resources

- [Home Assistant radio frequency platform](https://developers.home-assistant.io/)
- [rtl_tcp protocol](https://github.com/osmocom/rtl-sdr)
- [TellStick Local](https://github.com/R00S/addon-tellstick-local) - a consumer
  of this receiver (`docs/USER_GUIDE.md` §21)
