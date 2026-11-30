"""Expose the SDR as a ``radio_frequency`` receiver.

This is the whole point of the integration: an SDR hears the air, so making it
a receiver in Home Assistant's Radio frequency building block lets any consumer
integration - TellStick Local, for one - use it exactly like a piece of
hardware that received the code itself.

The frames published here are measured, not reconstructed: they are the pulse
widths the dongle actually heard.
"""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

try:  # Home Assistant 2026.5+ ships the radio_frequency building block
    from homeassistant.components.radio_frequency import (
        RadioFrequencyReceivedSignal,
        RadioFrequencyReceiverEntity,
    )
    from rf_protocols import ModulationType

    RF_AVAILABLE = True
except ImportError:  # pragma: no cover - older Core, guarded like the consumer
    RF_AVAILABLE = False

    class RadioFrequencyReceiverEntity:  # type: ignore[no-redef]
        """Stand-in base so this module still imports on older Core."""

    RadioFrequencyReceivedSignal = Any  # type: ignore[misc,assignment]
    ModulationType = Any  # type: ignore[misc,assignment]

from .const import DOMAIN, MODULATION_NAME
from .manager import SdrRfManager

_LOGGER = logging.getLogger(__name__)

#: The band shown to consumers.  An RTL-SDR can tune far wider, but this entity
#: only reports what it is configured to demodulate.
BAND_HALF_WIDTH_HZ = 1_000_000


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the receiver entity for one SDR entry."""
    if not RF_AVAILABLE:
        _LOGGER.error(
            "This Home Assistant version has no radio_frequency support; the SDR"
            " cannot be published as a receiver (needs Home Assistant 2026.5+)"
        )
        return
    manager: SdrRfManager = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SdrRfReceiver(entry, manager)])


class SdrRfReceiver(RadioFrequencyReceiverEntity):
    """One SDR, published as an OOK receiver."""

    _attr_has_entity_name = True
    _attr_translation_key = "receiver"

    def __init__(self, entry: ConfigEntry, manager: SdrRfManager) -> None:
        """Initialise the receiver for one config entry."""
        super().__init__()
        self._manager = manager
        self._entry = entry
        self._attr_unique_id = f"{entry.entry_id}_receiver"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="RTL-SDR",
            model="OOK receiver",
        )

    @property
    def supported_frequency_ranges(self) -> list[tuple[int, int]]:
        """Return the band this receiver listens on."""
        return [
            (
                self._manager.frequency - BAND_HALF_WIDTH_HZ,
                self._manager.frequency + BAND_HALF_WIDTH_HZ,
            )
        ]

    async def async_added_to_hass(self) -> None:
        """Start forwarding demodulated frames as received signals."""
        await super().async_added_to_hass()
        self.async_on_remove(self._manager.async_add_listener(self._handle_frame))

    @callback
    def _handle_frame(self, timings: list[int]) -> None:
        """Publish one measured frame to every subscriber."""
        self._handle_received_signal(
            RadioFrequencyReceivedSignal(
                timings=timings,
                frequency=self._manager.frequency,
                modulation=ModulationType.OOK,
            )
        )
        self.async_write_ha_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return stream diagnostics (frames heard, source, last error)."""
        return {
            "source": self._manager.source,
            "frequency": self._manager.frequency,
            "modulation": MODULATION_NAME,
            "sample_rate": self._manager.sample_rate,
            "frames": self._manager.frames,
            "last_frame_timings": self._manager.last_frame_size,
            "stream_error": self._manager.error,
        }
