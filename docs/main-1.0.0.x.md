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

## 1.0.0.1 — hassfest and the HACS store checks

**Branch:** `main` · **Date:** 2026-12-01
**Type:** packaging metadata, no runtime change

Run #6 of `Validate` (commit `254b1c1`, the weekly `schedule` cron) failed two
of its three jobs while the code itself passed: `tests` was green.

### hassfest — `Invalid manifest: not a valid option at 'homeassistant'`

`manifest.json` carried `"homeassistant": "2026.5.0"` to state the minimum
Core. Home Assistant validates a custom manifest against
`CUSTOM_INTEGRATION_MANIFEST_SCHEMA` in `script/hassfest/manifest.py`, and that
schema has no `homeassistant` key at all, so every unknown key is rejected with
that message. The key had also broken the required order (`domain`, `name`,
then alphabetical: it sat after `issue_tracker`).

Removed. The minimum version lives in `hacs.json` — where HACS and the
Marketplace read it — and was already there, still `2026.5.0`.

### HACS — 2 of 10 checks failed

- `topics`: the repository had none. Set to `home-assistant`, `hacs`,
  `integration`, `radio-frequency`, `rtl-sdr`, `433mhz`, `ook` (repository
  settings, not a file).
- `brands`: no brand assets. Added
  `custom_components/sdr_rf/brand/icon.png` (256×256): a white antenna with
  three wave arcs and a teal accent on a navy disc, no text.

One warning is left on purpose: the manifest has no `categories`. For a custom
integration it is optional and hassfest only warns; a guessed category would
warn as unknown instead, so nothing is gained by inventing one.

### Verification

- `manifest.json` parses, has no `homeassistant` key, and its keys are
  `domain`, `name`, then alphabetical — the order hassfest enforces.
- `python tests/test_demod.py` — ALL PASSED.
- `python tests/test_rtl_tcp.py` — ALL PASSED.
- `python -m pyflakes …` on `demod.py`, `sources.py`, `const.py` and both test
  files — clean.
- `hassfest` on the pushed manifest: green (run #7).

Integration code, `strings.json`, `translations/en.json` and the entity
behaviour are untouched; version is `1.0.0.1` so Home Assistant and HACS see a
new load gate.

## 1.0.0.2 — an integration category

**Branch:** `main` · **Date:** 2026-12-01
**Type:** manifest metadata, no runtime change

1.0.0.1 left the HACS and hassfest runs green, except for one warning: the
manifest had no `categories`, so the catalog had nothing to file the
integration under.

`categories: ["hubs_protocols"]` — Hubs & protocols, "smart home hubs and radio
protocols that each bring in many kinds of devices". That is what this is: one
radio receiver that any consumer integration subscribes to. The value is a key
from `integration_category` in
`homeassistant/components/homeassistant/strings.json`. A subcategory is only
used when one clearly fits, and none does here — `wireless_protocols` would
name a protocol this repository does not implement.

### Verification

- `manifest.json` parses; keys are `domain`, `name`, then alphabetical, with
  `categories` first.
- `categories` holds one known key, so hassfest has nothing to warn about and
  the HACS `integration_categories` check stops warning too.
- No code touched, so both test suites and pyflakes behave exactly as in
  1.0.0.1.

Version `1.0.0.2` so Home Assistant and HACS see a new load gate.
