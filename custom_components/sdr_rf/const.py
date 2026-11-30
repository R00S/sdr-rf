"""Constants for the SDR RF integration."""

from __future__ import annotations

DOMAIN = "sdr_rf"
PLATFORMS = ["radio_frequency"]

# -- configuration keys ------------------------------------------------
CONF_SOURCE = "source"
CONF_HOST = "host"
CONF_PORT = "port"
CONF_FREQUENCY = "frequency"
CONF_SAMPLE_RATE = "sample_rate"
CONF_GAIN = "gain"

#: The dongle is served by an rtl_tcp instance (add-on, another machine, or
#: rtl_tcp running next to Core).  This is the way that works on HAOS.
SOURCE_RTL_TCP = "rtl_tcp"
#: The dongle is attached to the machine running Core itself, which only works
#: when the container can see it (/dev/bus/usb) and librtlsdr is present.
SOURCE_USB = "usb"
SOURCES = [SOURCE_RTL_TCP, SOURCE_USB]

DEFAULT_HOST = "localhost"
DEFAULT_PORT = 1234
DEFAULT_FREQUENCY = 433_920_000
DEFAULT_SAMPLE_RATE = 1_024_000
#: 0 means automatic gain.
DEFAULT_GAIN = 0.0

#: Rates a common RTL2832/RTL2838 dongle can run at; 1.024 MS/s is one sample
#: per microsecond, which makes pulse widths easy to read in the log.
SAMPLE_RATES = [
    250_000,
    1_024_000,
    1_200_000,
    1_536_000,
    2_048_000,
    2_400_000,
]
MIN_FREQUENCY = 24_000_000
MAX_FREQUENCY = 1_766_000_000

#: Everything this integration publishes is OOK; the demodulator is an envelope
#: slicer, so FSK-style remotes are out of scope.
MODULATION_NAME = "OOK"

#: Size of one IQ read.  131072 bytes is 65536 IQ pairs: 64 ms at 1.024 MS/s.
IQ_BLOCK_BYTES = 1 << 17

#: How long to wait before reconnecting a stream that failed.
RECONNECT_SECONDS = 10
#: Give up on a connect/probe attempt after this long.
CONNECT_TIMEOUT = 10

#: Bus event fired for every decoded frame, for Developer Tools -> Events.
EVENT_FRAME = f"{DOMAIN}_frame"
