"""SDR RF - an RTL-SDR as a Home Assistant radio_frequency receiver.

The dongle hears on-off-keyed signals on 433.92 MHz (or any band it is
configured for); this integration slices the envelope into pulse widths and
publishes them through Home Assistant's Radio frequency building block.  A
consumer integration - TellStick Local, for example - can then decode real air
captures instead of only re-encoding what its own hardware heard.
"""
from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .const import DOMAIN, PLATFORMS
from .manager import SdrRfManager

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one SDR entry."""
    manager = SdrRfManager(hass, entry)
    await manager.async_start()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = manager
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _LOGGER.info(
        "SDR RF listening on %d Hz via %s", manager.frequency, manager.source
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload one SDR entry and stop its stream."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        manager: SdrRfManager = hass.data[DOMAIN].pop(entry.entry_id)
        await manager.async_stop()
    return unloaded
