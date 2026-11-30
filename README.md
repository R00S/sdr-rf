# SDR RF

An RTL-SDR as a **receiver** in Home Assistant's Radio frequency building
block.

Home Assistant 2026.5 added `radio_frequency`: one integration owns the 433 MHz
hardware, and device integrations send and receive through it. Receivers are
rare — ESPHome and Broadlink provide some — and an RTL-SDR is not one of them
out of the box. This integration makes it one.

- **Measured, not reconstructed.** A TellStick receiver has to rebuild timings
  from an already decoded event; an SDR hears the air, so the pulse widths it
  publishes are what actually arrived.
- **Pure HACS install.** No add-on of its own: the integration demodulates in
  Home Assistant and takes samples either from `rtl_tcp` (works on HAOS) or
  from a dongle the Home Assistant container can open.
- **OOK only, deliberately.** 433.92 MHz on-off keying covers most TellStick
  gear, Nexa, Proove, Intertechno, Sartano, Waveman and friends. FSK remotes and
  weather stations are out of scope.

It is the giving end of the same idea as
[TellStick Local](https://github.com/R00S/addon-tellstick-local) §21: that
project can *consume* any RF receiver; this project makes an SDR one.

## Requirements

- Home Assistant **2026.5** or later (the `radio_frequency` building block).
- An RTL-SDR (RTL2832/RTL2838) dongle, and a way for Home Assistant to get
  samples from it:
  - **rtl_tcp** (recommended, the only way that works on Home Assistant OS):
    another process owns the USB device and serves IQ over TCP. An add-on that
    runs `rtl_tcp`, or a Raspberry Pi on the roof, both work.
  - **local USB**: only when the Home Assistant container can see
    `/dev/bus/usb` and has `librtlsdr` — i.e. Home Assistant Container with the
    device mapped, not HAOS. The integration installs `pyrtlsdr`, but the
    system library is yours to provide.

## Install

1. HACS → **Integrations** → ⋮ → **Custom repositories** → add
   `https://github.com/R00S/sdr-rf` as an **Integration**.
2. Install **SDR RF**, restart Home Assistant.
3. **Settings → Devices & services → Add integration → SDR RF**.
4. Pick the source, host and port of `rtl_tcp` (or *Dongle attached to Home
   Assistant*), the frequency (default 433 920 000 Hz) and the sample rate
   (default 1 024 000; one sample per microsecond).
5. The entry creates an **OOK receiver** entity in the `radio_frequency`
   domain. Any consumer integration can now subscribe to it.

## Using it

The receiver is a provider, not a remote control: it publishes, it does not
decode. Wire it into a consumer:

- **TellStick Local §21** — open the radio frequency entry's **Configure → RF
  receivers** and pick this receiver entity. Codes heard on air then update
  that entry's devices.
- **Any other `radio_frequency` consumer** — `async_subscribe_receiver` works
  exactly as it does for hardware receivers.

For debugging, every frame is also fired on the Home Assistant bus as
`sdr_rf_frame` (timings, frequency, entry id), visible in **Developer Tools →
Events**.

### Tuning

- **Sample rate:** 1.024 MS/s gives ~1 µs resolution, which is plenty for OOK
  symbols of 240 µs and 1270 µs. Higher rates cost CPU and buy little.
- **Gain:** 0 means automatic. A fixed 20–40 dB is often cleaner if the dongle
  overloads from a nearby transmitter.
- **Frequency:** 433 920 000 is the band most TellStick/Nexa gear uses. Some
  devices sit at 433 420 000 or 434 420 000; the demodulator is wide enough to
  hear them, but the published `frequency` is whatever you configured.
- **False frames:** a noisy band produces frames that decode to nothing. The
  slicer requires a real peak over the noise floor and at least 12 pulses, which
  removes most of it.

## Limits

- **OOK only**, and only what the dongle can hear. Weak remotes need antenna
  and gain attention, not software.
- **No decoding here.** Frames are published as timings; naming a protocol is
  the consumer's job.
- **Not tested against real air yet.** The demodulator is covered by synthetic
  IQ tests (timing recovery, block boundaries, glitches, noise, signal level)
  and the rtl_tcp client by a fake-server test; the first on-air run is still
  to be done. Treat accuracy and framing as experimental until then.
- **Timing jitter is real.** A capture is measured, so expect a few tens of
  microseconds of spread. Consumers that match timings must allow for it.

## Troubleshooting

| Symptom | Cause |
| --- | --- |
| `cannot_connect` when adding | No `rtl_tcp` on that host/port, or a port that is not rtl_tcp (the header is checked). |
| `usb_unavailable` | Local USB mode without `librtlsdr`; use rtl_tcp. |
| Receiver state never moves | No frames reached the slicer: check gain, antenna, and whether the transmitter is actually on 433.92 MHz; listen for `sdr_rf_frame` events. |
| Frames but nothing decodes | Protocol not OOK, or the consumer does not know that code. |

## Development

```bash
python tests/test_demod.py     # synthetic IQ → timings
python tests/test_rtl_tcp.py   # rtl_tcp client against a fake server
```

`AGENTS.md` documents the architecture, the frame contract and the rules for
agents working here; `CHORES.md` lists the mechanical release tasks.

## License

BSD 3-Clause. See `LICENSE.md`.
