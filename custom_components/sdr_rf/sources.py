"""IQ sample sources.

The integration does not care where samples come from, only that they arrive as
interleaved unsigned 8-bit IQ pairs.  Two sources implement that:

``rtl_tcp``
    A tiny TCP protocol (the one ``rtl_tcp``, several add-ons and other
    machines speak).  This is the only source that can work on Home Assistant
    OS, because Core cannot open the USB device itself.

``usb``
    ``pyrtlsdr`` reading the dongle directly, for installations where Core can
    see it.  Requires ``librtlsdr`` in the Core container, which HAOS does not
    provide - hence the rtl_tcp default.

The rtl_tcp client is deliberately plain ``asyncio``: it is unit-tested against
a fake server in ``tests/test_rtl_tcp.py``.
"""
from __future__ import annotations

import asyncio
import importlib
import logging
import threading
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

try:  # package import (Home Assistant)
    from .const import (
        CONNECT_TIMEOUT,
        IQ_BLOCK_BYTES,
        SOURCE_RTL_TCP,
        SOURCE_USB,
    )
except ImportError:  # pragma: no cover - plain-Python test context
    from const import (  # type: ignore[no-redef]
        CONNECT_TIMEOUT,
        IQ_BLOCK_BYTES,
        SOURCE_RTL_TCP,
        SOURCE_USB,
    )

_LOGGER = logging.getLogger(__name__)

#: rtl_tcp files its commands as one byte plus a 4-byte big-endian argument.
CMD_SET_FREQUENCY = 0x01
CMD_SET_SAMPLE_RATE = 0x02
CMD_SET_GAIN_MODE = 0x03
CMD_SET_GAIN = 0x04
GAIN_MODE_MANUAL = 1
#: The server opens with "RTL0", the tuner type and the number of gains.
RTL_TCP_MAGIC = b"RTL0"
RTL_TCP_HEADER_BYTES = 12


class SdrRfError(Exception):
    """Raised when a source cannot deliver samples."""


def rtl_tcp_command(command: int, value: int) -> bytes:
    """Encode one rtl_tcp command."""
    return bytes([command]) + int(value).to_bytes(4, "big", signed=True)


async def async_rtl_tcp_blocks(
    host: str,
    port: int,
    frequency: int,
    sample_rate: int,
    gain: float,
) -> AsyncIterator[bytes]:
    """Stream IQ blocks from an rtl_tcp server.

    The server answers the three setup commands with samples, so the header is
    read first: a port that is open but is not rtl_tcp must fail loudly instead
    of feeding noise into the slicer.
    """
    try:
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), CONNECT_TIMEOUT
        )
    except (OSError, asyncio.TimeoutError) as err:
        raise SdrRfError(f"cannot reach rtl_tcp at {host}:{port}: {err}") from err

    try:
        try:
            header = await asyncio.wait_for(
                reader.readexactly(RTL_TCP_HEADER_BYTES), CONNECT_TIMEOUT
            )
        except (asyncio.IncompleteReadError, asyncio.TimeoutError, OSError) as err:
            raise SdrRfError(f"{host}:{port} did not send an rtl_tcp header") from err
        if not header.startswith(RTL_TCP_MAGIC):
            raise SdrRfError(f"{host}:{port} is not an rtl_tcp server")

        commands = [
            rtl_tcp_command(CMD_SET_FREQUENCY, frequency),
            rtl_tcp_command(CMD_SET_SAMPLE_RATE, sample_rate),
        ]
        if gain:
            commands.append(rtl_tcp_command(CMD_SET_GAIN_MODE, GAIN_MODE_MANUAL))
            # rtl_tcp takes tenths of a dB.
            commands.append(rtl_tcp_command(CMD_SET_GAIN, int(round(gain * 10))))
        writer.write(b"".join(commands))
        await writer.drain()
        _LOGGER.debug(
            "rtl_tcp %s:%s set to %d Hz at %d samples/s (gain %s)",
            host, port, frequency, sample_rate, gain or "auto",
        )

        pending = b""
        while True:
            block = await reader.read(IQ_BLOCK_BYTES)
            if not block:
                raise SdrRfError("rtl_tcp closed the connection")
            pending += block
            usable = len(pending) - len(pending) % 2
            if usable:
                yield pending[:usable]
                pending = pending[usable:]
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except (OSError, asyncio.TimeoutError):
            pass


def usb_import_error() -> str | None:
    """Return why the local USB source is unavailable, or None if it may work."""
    try:
        importlib.import_module("rtlsdr")
        return None
    except Exception as err:  # noqa: BLE001 - ImportError or missing librtlsdr
        return str(err)


async def async_usb_blocks(
    hass: HomeAssistant,
    frequency: int,
    sample_rate: int,
    gain: float,
) -> AsyncIterator[bytes]:
    """Stream IQ blocks from a locally attached dongle.

    ``pyrtlsdr`` blocks while it reads, so it runs on a worker thread and hands
    blocks over a small queue.  A full queue drops samples rather than growing
    without bound: a lagging consumer must never look like a stuck dongle.
    """
    loop = hass.loop
    queue: asyncio.Queue[bytes | BaseException | None] = asyncio.Queue(maxsize=16)
    stop = threading.Event()

    def _offer(item: bytes | BaseException | None) -> None:
        try:
            queue.put_nowait(item)
        except asyncio.QueueFull:
            pass

    def _worker() -> None:
        try:
            from rtlsdr import RtlSdr  # noqa: PLC0415 - only in this thread

            sdr = RtlSdr()
            sdr.sample_rate = sample_rate
            sdr.center_freq = frequency
            sdr.gain = gain or "auto"
        except BaseException as err:  # noqa: BLE001 - reported on the loop
            loop.call_soon_threadsafe(_offer, err)
            return
        try:
            while not stop.is_set():
                loop.call_soon_threadsafe(_offer, sdr.read_bytes(IQ_BLOCK_BYTES))
        except BaseException as err:  # noqa: BLE001
            loop.call_soon_threadsafe(_offer, err)
        finally:
            try:
                sdr.close()
            except Exception:  # noqa: BLE001 - closing must not mask the cause
                _LOGGER.debug("Closing the SDR failed", exc_info=True)
            loop.call_soon_threadsafe(_offer, None)

    worker = hass.async_add_executor_job(_worker)
    try:
        while True:
            item = await queue.get()
            if item is None:
                return
            if isinstance(item, BaseException):
                raise SdrRfError(f"local SDR failed: {item}")
            yield item
    finally:
        stop.set()
        try:
            await worker
        except Exception:  # noqa: BLE001 - the thread already reported its error
            _LOGGER.debug("SDR worker ended with an error", exc_info=True)


def async_iq_blocks(
    hass: HomeAssistant,
    source: str,
    host: str,
    port: int,
    frequency: int,
    sample_rate: int,
    gain: float,
) -> AsyncIterator[bytes]:
    """Return the configured IQ stream."""
    if source == SOURCE_USB:
        return async_usb_blocks(hass, frequency, sample_rate, gain)
    if source == SOURCE_RTL_TCP:
        return async_rtl_tcp_blocks(host, port, frequency, sample_rate, gain)
    raise SdrRfError(f"unknown sample source {source!r}")
