"""Config flow and options flow for One Button Audiobook."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResult
from homeassistant.helpers import selector

from .const import (
    CONF_ARTIST_ITEM_ID,
    CONF_ARTIST_NAME,
    CONF_ARTIST_PROVIDER,
    CONF_ARTIST_URI,
    CONF_MA_CONFIG_ENTRY_ID,
    CONF_SPEAKER_ENTITY_ID,
    CONF_START_EPISODE,
    CONF_START_VOLUME,
    CONF_USE_START_VOLUME,
    DEFAULT_START_EPISODE,
    DEFAULT_START_VOLUME,
    DEFAULT_USE_START_VOLUME,
    DOMAIN,
)
from .ma_client import ArtistCandidate, async_search_artists

_LOGGER = logging.getLogger(__name__)

CONF_SEARCH_QUERY = "artist_search"


class OneButtonAudiobookConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for One Button Audiobook."""

    VERSION = 1

    def __init__(self) -> None:
        self._ma_entry_id: str | None = None
        self._candidates: dict[str, ArtistCandidate] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 1: Choose Music Assistant instance and search for an artist."""
        errors: dict[str, str] = {}

        ma_entries = self.hass.config_entries.async_entries("music_assistant")
        if not ma_entries:
            return self.async_abort(reason="music_assistant_not_configured")

        if user_input is not None:
            ma_entry_id = user_input[CONF_MA_CONFIG_ENTRY_ID]
            query = str(user_input[CONF_SEARCH_QUERY]).strip()
            if not query:
                errors[CONF_SEARCH_QUERY] = "empty_query"
            else:
                try:
                    artists = await async_search_artists(self.hass, ma_entry_id, query)
                except Exception as err:  # noqa: BLE001
                    _LOGGER.exception("Failed searching Music Assistant artists: %s", err)
                    errors["base"] = "cannot_connect"
                else:
                    if not artists:
                        errors[CONF_SEARCH_QUERY] = "no_artists_found"
                    else:
                        self._ma_entry_id = ma_entry_id
                        self._candidates = {artist.uri: artist for artist in artists}
                        return await self.async_step_select_artist()

        default_ma_id = ma_entries[0].entry_id
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_MA_CONFIG_ENTRY_ID, default=default_ma_id
                ): selector.ConfigEntrySelector(
                    selector.ConfigEntrySelectorConfig(integration="music_assistant")
                ),
                vol.Required(CONF_SEARCH_QUERY): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT)
                ),
            }
        )

        return self.async_show_form(
            step_id="user",
            data_schema=schema,
            errors=errors,
        )

    async def async_step_select_artist(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 2: Select artist, target speaker, optional start volume, and starting episode."""
        errors: dict[str, str] = {}

        if user_input is not None:
            artist_uri = user_input[CONF_ARTIST_URI]
            candidate = self._candidates.get(artist_uri)
            if candidate is None or self._ma_entry_id is None:
                errors["base"] = "unknown"
            else:
                await self.async_set_unique_id(f"{self._ma_entry_id}_{candidate.uri}")
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=candidate.name,
                    data={
                        CONF_MA_CONFIG_ENTRY_ID: self._ma_entry_id,
                        CONF_ARTIST_NAME: candidate.name,
                        CONF_ARTIST_URI: candidate.uri,
                        CONF_ARTIST_ITEM_ID: candidate.item_id,
                        CONF_ARTIST_PROVIDER: candidate.provider,
                        CONF_SPEAKER_ENTITY_ID: user_input[CONF_SPEAKER_ENTITY_ID],
                        CONF_USE_START_VOLUME: user_input[CONF_USE_START_VOLUME],
                        CONF_START_VOLUME: int(user_input[CONF_START_VOLUME]),
                        CONF_START_EPISODE: int(user_input[CONF_START_EPISODE]),
                    },
                )

        artist_options = [
            selector.SelectOptionDict(
                value=candidate.uri,
                label=f"{candidate.name} ({candidate.provider})",
            )
            for candidate in self._candidates.values()
        ]

        schema = vol.Schema(
            {
                vol.Required(CONF_ARTIST_URI): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=artist_options,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(CONF_SPEAKER_ENTITY_ID): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain="media_player",
                        integration="music_assistant",
                    )
                ),
                vol.Optional(
                    CONF_USE_START_VOLUME, default=DEFAULT_USE_START_VOLUME
                ): selector.BooleanSelector(),
                vol.Optional(
                    CONF_START_VOLUME, default=DEFAULT_START_VOLUME
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0,
                        max=100,
                        step=1,
                        unit_of_measurement="%",
                        mode=selector.NumberSelectorMode.SLIDER,
                    )
                ),
                vol.Optional(
                    CONF_START_EPISODE, default=DEFAULT_START_EPISODE
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=1,
                        max=9999,
                        step=1,
                        mode=selector.NumberSelectorMode.BOX,
                    )
                ),
            }
        )

        return self.async_show_form(
            step_id="select_artist",
            data_schema=schema,
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: config_entries.ConfigEntry,
    ) -> OneButtonAudiobookOptionsFlow:
        """Return the options flow handler."""
        return OneButtonAudiobookOptionsFlow(config_entry)


class OneButtonAudiobookOptionsFlow(config_entries.OptionsFlow):
    """Handle options for One Button Audiobook."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage speaker and optional start volume."""
        if user_input is not None:
            return self.async_create_entry(
                title="",
                data={
                    CONF_SPEAKER_ENTITY_ID: user_input[CONF_SPEAKER_ENTITY_ID],
                    CONF_USE_START_VOLUME: user_input[CONF_USE_START_VOLUME],
                    CONF_START_VOLUME: int(user_input[CONF_START_VOLUME]),
                },
            )

        current_speaker = self._entry.options.get(
            CONF_SPEAKER_ENTITY_ID, self._entry.data.get(CONF_SPEAKER_ENTITY_ID, "")
        )
        current_use_vol = self._entry.options.get(
            CONF_USE_START_VOLUME,
            self._entry.data.get(CONF_USE_START_VOLUME, DEFAULT_USE_START_VOLUME),
        )
        current_vol = self._entry.options.get(
            CONF_START_VOLUME,
            self._entry.data.get(CONF_START_VOLUME, DEFAULT_START_VOLUME),
        )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SPEAKER_ENTITY_ID, default=current_speaker
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        domain="media_player",
                        integration="music_assistant",
                    )
                ),
                vol.Optional(
                    CONF_USE_START_VOLUME, default=current_use_vol
                ): selector.BooleanSelector(),
                vol.Optional(
                    CONF_START_VOLUME, default=current_vol
                ): selector.NumberSelector(
                    selector.NumberSelectorConfig(
                        min=0,
                        max=100,
                        step=1,
                        unit_of_measurement="%",
                        mode=selector.NumberSelectorMode.SLIDER,
                    )
                ),
            }
        )

        return self.async_show_form(step_id="init", data_schema=schema)
