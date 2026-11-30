"""The stream manager: one IQ source, one demodulator, many listeners.

Kept separate from the entity so the radio can be described once and the rest
of the integration (the receiver entity, diagnostics, the bus event) only ever
sees finished frames.
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from contextlib import suppress

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady

from .const import (
    CONF_FREQUENCY,
    CONF_GAIN,
    CONF_HOST,
    CONF_PORT,
    CONF_SAMPLE_RATE,
    CONF_SOURCE,
    DEFAULT_FREQUENCY,
    DEFAULT_GAIN,
    DEFAULT_HOST,
    DEFAULT_PORT,
    DEFAULT_SAMPLE_RATE,
    DOMAIN,
    EVENT_FRAME,
    RECONNECT_SECONDS,
    SOURCE_USB,
)
from .demod import DemodConfig, OokDemodulator
from .sources import SdrRfError, async_iq_blocks, usb_import_error

_LOGGER = logging.getLogger(__name__)

FrameListener = Callable[[list[int]], None]


class SdrRfManager:
    """Own one SDR stream and hand finished frames to listeners."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Read the stream settings from the config entry."""
        self.hass = hass
        self.entry = entry
        self.source = str(entry.data.get(CONF_SOURCE, ""))
        self.frequency = int(entry.data.get(CONF_FREQUENCY, DEFAULT_FREQUENCY))
        self.host = str(entry.data.get(CONF_HOST, DEFAULT_HOST))
        self.port = int(entry.data.get(CONF_PORT, DEFAULT_PORT))
        self.gain = float(entry.data.get(CONF_GAIN, DEFAULT_GAIN))
        self.sample_rate = int(entry.data.get(CONF_SAMPLE_RATE, DEFAULT_SAMPLE_RATE))
        self.demod = OokDemodulator(DemodConfig(sample_rate=self.sample_rate))

        self.frames = 0
        self.last_frame: float | None = None
        self.last_frame_size = 0
        self.error: str | None = None

        self._task: asyncio.Task[None] | None = None
        self._listeners: set[FrameListener] = set()

    # -- lifecycle -----------------------------------------------------
    async def async_start(self) -> None:
        """Validate the source and start reading in the background."""
        if self.source == SOURCE_USB:
            problem = usb_import_error()
            if problem is not None:
                raise ConfigEntryNotReady(
                    "A locally attached SDR needs librtlsdr and pyrtlsdr, which"
                    f" this installation does not provide ({problem}). Use rtl_tcp"
                    " instead."
                )
        self._task = self.hass.async_create_background_task(
            self._async_run(), name=f"{DOMAIN} {self.entry.entry_id}"
        )

    async def async_stop(self) -> None:
        """Stop reading and release the source."""
        if self._task is None:
            return
        self._task.cancel()
        with suppress(asyncio.CancelledError):
            await self._task
        self._task = None
        for frame in self.demod.flush():
            self._dispatch(frame)

    # -- listeners -----------------------------------------------------
    @callback
    def async_add_listener(self, listener: FrameListener) -> Callable[[], None]:
        """Register a frame listener and return its unsubscribe callback."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    # -- stream --------------------------------------------------------
    async def _async_run(self) -> None:
        """Read forever, reconnecting after a failure."""
        while True:
            try:
                async for block in async_iq_blocks(
                    self.hass,
                    self.source,
                    self.host,
                    self.port,
                    self.frequency,
                    self.sample_rate,
                    self.gain,
                ):
                    for frame in self.demod.feed(block):
                        self._dispatch(frame)
            except asyncio.CancelledError:
                raise
            except (SdrRfError, OSError) as err:
                self._note_failure(str(err))
            except Exception as err:  # noqa: BLE001 - a broken stream must retry
                _LOGGER.exception("Unexpected SDR stream failure")
                self._note_failure(str(err))
            await asyncio.sleep(RECONNECT_SECONDS)

    def _note_failure(self, message: str) -> None:
        """Log a stream failure once, not on every retry."""
        if message != self.error:
            _LOGGER.warning(
                "SDR stream failed (%s); retrying every %d s",
                message, RECONNECT_SECONDS,
            )
        self.error = message

    @callback
    def _dispatch(self, frame: list[int]) -> None:
        """Record one frame and hand it to every listener."""
        self.frames += 1
        self.last_frame = time.monotonic()
        self.last_frame_size = len(frame)
        self.error = None
        _LOGGER.debug("frame of %d timings", len(frame))
        self.hass.bus.async_fire(
            EVENT_FRAME,
            {
                "entry_id": self.entry.entry_id,
                "frequency": self.frequency,
                "timings": frame,
            },
        )
        for listener in list(self._listeners):
            listener(frame)
