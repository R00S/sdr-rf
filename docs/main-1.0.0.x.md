# main — 1.0.0.x timeline

## 1.0.0.0 — an RTL-SDR as a radio_frequency receiver

**Branch:** `main` · **Date:** 2026-11-29
**Type:** new integration, experimental on air

### Why this repository exists

Home Assistant 2026.5 introduced the `radio_frequency` building block: one
integration owns the 433 MHz hardware, others send and receive through it.
TellStick Local (the companion project) implements both halves for TellStick
hardware, and since 3.6.0.1 it can *consume* any receiver the building block
offers. But no integration offers an SDR as a receiver, so a dongle on the desk
could not be used to hear what the integration sends. That was measured on the
box: the RTL2838 was present, no `radio_frequency` receiver entity existed for
it, and packaging the dongle as an add-on was the only suggestion — a large
detour for what should be one install.

This repository is the provider that closes the loop.

### Architecture, and what was rejected

Rejected: an add-on that owns the USB device, demodulates, and publishes over
MQTT, plus a bridge integration. It was rejected because it needs two installs,
an MQTT dependency and a protocol of its own, while `rtl_tcp` already solves
"Home Assistant OS cannot open the USB device" and the integration can
demodulate in-process with `numpy`.

Kept: a **HACS integration** with two sample sources

- `rtl_tcp` (default) — 12-byte `RTL0` header, 5-byte commands
  (frequency, sample rate, gain mode, gain in tenths of a dB), then raw uint8
  IQ. Works on HAOS with any rtl_tcp server.
- `usb` — `pyrtlsdr` on a worker thread, for containers that can pass
  `/dev/bus/usb` through. Fails setup with a clear message when `librtlsdr` is
  missing rather than pretending.

### The demodulator

`demod.py` is Home-Assistant-free and hardware-free so it can be tested with
synthetic IQ. It is an envelope slicer:

1. `I² + Q²` per sample (no square root; ordering is all the slicer needs).
2. Per block, threshold at the midpoint between the median floor and the 99.5th
   percentile peak. If the peak does not stand `4×` (and 64 counts) above the
   floor, the block carries no signal and produces nothing — noise must never
   become pulses.
3. Runs of on/off samples become durations in microseconds
   (`samples × 1e6 / rate`).
4. Framing: runs under 80 µs are glitches folded into the neighbouring pulse; a
   space of 12 ms or more ends a frame; a mark above 30 ms cannot belong to one;
   fewer than 12 pulses is noise; more than 600 are split.
5. The open run is carried across block boundaries, so a pulse is never cut in
   half, and the trailing gap is dropped instead of being carried forever.

Output is the contract `RadioFrequencyReceivedSignal` expects: signed
microseconds, mark first, spaces negative.

### Provider half

`radio_frequency.py` adds one `RadioFrequencyReceiverEntity` per entry
(`supported_frequency_ranges` = configured frequency ± 1 MHz) and calls
`_handle_received_signal()` for every demodulated frame. `manager.py` keeps the
stream alive with a 10 s backoff, exposes counters and the last error as
attributes, and fires `sdr_rf_frame` on the bus for debugging.

### Verification

- `python tests/test_demod.py` — ALL PASSED: single frame timing recovery,
  two frames from one stream, a frame split across 4096-byte blocks, a 20 µs
  glitch absorbed, noise rejected, short frames dropped, weak/strong levels.
- `python tests/test_rtl_tcp.py` — ALL PASSED: frequency/rate/gain commands,
  auto gain sends no gain commands, byte alignment with odd chunks, a foreign
  server rejected by the header check, connection refused reported.
- `pyflakes` clean on the modules that do not import Home Assistant.
- **Not verified on air.** There is no dongle in the development environment;
  the first real capture (a TellStick sending, this integration hearing) is
  still to be done, and the README says so.

### Deliberately not here

- No protocol decoding: frames are timings, naming them is the consumer's job.
- No add-on, no MQTT, no FSK.
- No options flow in 1.0.0.0; changing a setting means re-adding the entry.
