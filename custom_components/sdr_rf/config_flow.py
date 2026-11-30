"""Config flow for SDR RF."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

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
    MAX_FREQUENCY,
    MIN_FREQUENCY,
    SAMPLE_RATES,
    SOURCE_RTL_TCP,
    SOURCE_USB,
    SOURCES,
)
from .sources import (
    CONNECT_TIMEOUT,
    RTL_TCP_HEADER_BYTES,
    RTL_TCP_MAGIC,
    usb_import_error,
)

_LOGGER = logging.getLogger(__name__)

STEP_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_SOURCE, default=SOURCE_RTL_TCP): SelectSelector(
            SelectSelectorConfig(
                options=SOURCES,
                mode=SelectSelectorMode.DROPDOWN,
                translation_key="source",
            )
        ),
        vol.Optional(CONF_HOST, default=DEFAULT_HOST): cv.string,
        vol.Optional(CONF_PORT, default=DEFAULT_PORT): cv.port,
        vol.Required(CONF_FREQUENCY, default=DEFAULT_FREQUENCY): vol.All(
            vol.Coerce(int), vol.Range(min=MIN_FREQUENCY, max=MAX_FREQUENCY)
        ),
        vol.Required(CONF_SAMPLE_RATE, default=str(DEFAULT_SAMPLE_RATE)): (
            SelectSelector(
                SelectSelectorConfig(
                    options=[str(rate) for rate in SAMPLE_RATES],
                    mode=SelectSelectorMode.DROPDOWN,
                )
            )
        ),
        vol.Optional(CONF_GAIN, default=DEFAULT_GAIN): NumberSelector(
            NumberSelectorConfig(min=0, max=50, step=0.1, unit_of_measurement="dB")
        ),
    }
)


async def async_probe_rtl_tcp(host: str, port: int) -> None:
    """Raise when *host*:*port* is not a working rtl_tcp server."""
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(host, port), CONNECT_TIMEOUT
    )
    try:
        header = await asyncio.wait_for(
            reader.readexactly(RTL_TCP_HEADER_BYTES), CONNECT_TIMEOUT
        )
        if not header.startswith(RTL_TCP_MAGIC):
            raise ValueError("not an rtl_tcp server")
    finally:
        writer.close()
        try:
            await writer.wait_closed()
        except (OSError, asyncio.TimeoutError):
            pass


class SdrRfConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up an SDR receiver."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask where the samples come from and what to listen to."""
        errors: dict[str, str] = {}

        if user_input is not None:
            source = user_input[CONF_SOURCE]
            host = str(user_input.get(CONF_HOST, DEFAULT_HOST)).strip()
            port = int(user_input.get(CONF_PORT, DEFAULT_PORT))
            frequency = int(user_input[CONF_FREQUENCY])
            sample_rate = int(user_input[CONF_SAMPLE_RATE])
            gain = float(user_input.get(CONF_GAIN, DEFAULT_GAIN) or 0.0)

            if source == SOURCE_RTL_TCP:
                try:
                    await async_probe_rtl_tcp(host, port)
                except (OSError, asyncio.TimeoutError, ValueError) as err:
                    _LOGGER.debug("rtl_tcp probe failed: %s", err)
                    errors["base"] = "cannot_connect"
                else:
                    await self.async_set_unique_id(
                        f"rtl_tcp:{host}:{port}:{frequency}"
                    )
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=f"SDR {frequency / 1_000_000:.2f} MHz (rtl_tcp)",
                        data={
                            CONF_SOURCE: source,
                            CONF_HOST: host,
                            CONF_PORT: port,
                            CONF_FREQUENCY: frequency,
                            CONF_SAMPLE_RATE: sample_rate,
                            CONF_GAIN: gain,
                        },
                    )
            else:
                problem = usb_import_error()
                if problem is not None:
                    errors["base"] = "usb_unavailable"
                else:
                    await self.async_set_unique_id(f"usb:{frequency}")
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=f"SDR {frequency / 1_000_000:.2f} MHz (USB)",
                        data={
                            CONF_SOURCE: source,
                            CONF_FREQUENCY: frequency,
                            CONF_SAMPLE_RATE: sample_rate,
                            CONF_GAIN: gain,
                        },
                    )

        return self.async_show_form(
            step_id="user", data_schema=STEP_SCHEMA, errors=errors
        )
