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
    CONF_ANNOUNCE_ENABLED,
    CONF_ANNOUNCE_PRE_CHIME,
    CONF_ANNOUNCE_TEMPLATE,
    CONF_ARTIST_ITEM_ID,
    CONF_ARTIST_NAME,
    CONF_ARTIST_PROVIDER,
    CONF_ARTIST_URI,
    CONF_MA_CONFIG_ENTRY_ID,
    CONF_NAME,
    CONF_SPEAKER_ENTITY_ID,
    CONF_START_EPISODE,
    CONF_START_VOLUME,
    CONF_TTS_ENTITY_ID,
    CONF_USE_START_VOLUME,
    DEFAULT_ANNOUNCE_ENABLED,
    DEFAULT_ANNOUNCE_PRE_CHIME,
    DEFAULT_ANNOUNCE_TEMPLATE,
    DEFAULT_NAME,
    DEFAULT_START_EPISODE,
    DEFAULT_START_VOLUME,
    DEFAULT_TTS_ENTITY_ID,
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
        self._base_data: dict[str, Any] = {}
        self._entry_title: str = DEFAULT_NAME
        self._candidates: dict[str, ArtistCandidate] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 1: Set general device name, MA instance, speaker, optional volume, and optional artist search."""
        errors: dict[str, str] = {}

        ma_entries = self.hass.config_entries.async_entries("music_assistant")
        if not ma_entries:
            return self.async_abort(reason="music_assistant_not_configured")

        if user_input is not None:
            name = str(user_input.get(CONF_NAME, DEFAULT_NAME)).strip() or DEFAULT_NAME
            ma_entry_id = user_input[CONF_MA_CONFIG_ENTRY_ID]
            query = str(user_input.get(CONF_SEARCH_QUERY, "") or "").strip()

            self._entry_title = name
            self._base_data = {
                CONF_MA_CONFIG_ENTRY_ID: ma_entry_id,
                CONF_SPEAKER_ENTITY_ID: user_input[CONF_SPEAKER_ENTITY_ID],
                CONF_USE_START_VOLUME: user_input[CONF_USE_START_VOLUME],
                CONF_START_VOLUME: int(user_input[CONF_START_VOLUME]),
            }

            if not query:
                # Create general instance without an artist yet; artist can be set anytime in Options.
                return self.async_create_entry(
                    title=self._entry_title,
                    data=self._base_data,
                )

            try:
                artists = await async_search_artists(self.hass, ma_entry_id, query)
            except Exception as err:  # noqa: BLE001
                _LOGGER.exception("Failed searching Music Assistant artists: %s", err)
                errors["base"] = "cannot_connect"
            else:
                if not artists:
                    errors[CONF_SEARCH_QUERY] = "no_artists_found"
                else:
                    self._candidates = {artist.uri: artist for artist in artists}
                    return await self.async_step_select_artist()

        default_ma_id = ma_entries[0].entry_id
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=DEFAULT_NAME): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT)
                ),
                vol.Required(
                    CONF_MA_CONFIG_ENTRY_ID, default=default_ma_id
                ): selector.ConfigEntrySelector(
                    selector.ConfigEntrySelectorConfig(integration="music_assistant")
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
                vol.Optional(CONF_SEARCH_QUERY, default=""): selector.TextSelector(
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
        """Step 2 (optional): Select initial artist and starting episode."""
        errors: dict[str, str] = {}

        if user_input is not None:
            artist_uri = user_input[CONF_ARTIST_URI]
            candidate = self._candidates.get(artist_uri)
            if candidate is None:
                errors["base"] = "unknown"
            else:
                data = dict(self._base_data)
                data.update(
                    {
                        CONF_ARTIST_NAME: candidate.name,
                        CONF_ARTIST_URI: candidate.uri,
                        CONF_ARTIST_ITEM_ID: candidate.item_id,
                        CONF_ARTIST_PROVIDER: candidate.provider,
                        CONF_START_EPISODE: int(user_input[CONF_START_EPISODE]),
                    }
                )
                return self.async_create_entry(
                    title=self._entry_title,
                    data=data,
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
    """Handle options for One Button Audiobook, including changing the artist anytime."""

    def __init__(self, config_entry: config_entries.ConfigEntry) -> None:
        self._entry = config_entry
        self._pending_options: dict[str, Any] = {}
        self._candidates: dict[str, ArtistCandidate] = {}

    def _current(self, key: str, default: Any = "") -> Any:
        if key in self._entry.options:
            return self._entry.options[key]
        return self._entry.data.get(key, default)

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Manage speaker, optional start volume, and optional artist change."""
        errors: dict[str, str] = {}

        current_artist_name = str(self._current(CONF_ARTIST_NAME, "") or "")

        if user_input is not None:
            query = str(user_input.get(CONF_SEARCH_QUERY, "") or "").strip()
            announce_enabled = bool(
                user_input.get(CONF_ANNOUNCE_ENABLED, DEFAULT_ANNOUNCE_ENABLED)
            )
            tts_entity_id = str(user_input.get(CONF_TTS_ENTITY_ID, "") or "").strip()
            announce_template = (
                str(
                    user_input.get(CONF_ANNOUNCE_TEMPLATE, DEFAULT_ANNOUNCE_TEMPLATE)
                    or DEFAULT_ANNOUNCE_TEMPLATE
                ).strip()
                or DEFAULT_ANNOUNCE_TEMPLATE
            )
            announce_pre_chime = bool(
                user_input.get(CONF_ANNOUNCE_PRE_CHIME, DEFAULT_ANNOUNCE_PRE_CHIME)
            )

            base_options: dict[str, Any] = {
                CONF_SPEAKER_ENTITY_ID: user_input[CONF_SPEAKER_ENTITY_ID],
                CONF_USE_START_VOLUME: user_input[CONF_USE_START_VOLUME],
                CONF_START_VOLUME: int(user_input[CONF_START_VOLUME]),
                CONF_ANNOUNCE_ENABLED: announce_enabled,
                CONF_TTS_ENTITY_ID: tts_entity_id,
                CONF_ANNOUNCE_TEMPLATE: announce_template,
                CONF_ANNOUNCE_PRE_CHIME: announce_pre_chime,
                CONF_ARTIST_NAME: current_artist_name,
                CONF_ARTIST_URI: str(self._current(CONF_ARTIST_URI, "") or ""),
                CONF_ARTIST_ITEM_ID: str(self._current(CONF_ARTIST_ITEM_ID, "") or ""),
                CONF_ARTIST_PROVIDER: str(self._current(CONF_ARTIST_PROVIDER, "") or ""),
                CONF_START_EPISODE: int(
                    self._current(CONF_START_EPISODE, DEFAULT_START_EPISODE)
                ),
            }

            if announce_enabled and not tts_entity_id:
                errors[CONF_TTS_ENTITY_ID] = "tts_entity_required"
            elif not query:
                return self.async_create_entry(title="", data=base_options)
            else:
                ma_entry_id = self._entry.data[CONF_MA_CONFIG_ENTRY_ID]
                try:
                    artists = await async_search_artists(self.hass, ma_entry_id, query)
                except Exception as err:  # noqa: BLE001
                    _LOGGER.exception("Failed searching Music Assistant artists: %s", err)
                    errors["base"] = "cannot_connect"
                else:
                    if not artists:
                        errors[CONF_SEARCH_QUERY] = "no_artists_found"
                    else:
                        self._pending_options = base_options
                        self._candidates = {artist.uri: artist for artist in artists}
                        return await self.async_step_select_artist()

        current_speaker = self._current(CONF_SPEAKER_ENTITY_ID, "")
        current_use_vol = self._current(CONF_USE_START_VOLUME, DEFAULT_USE_START_VOLUME)
        current_vol = self._current(CONF_START_VOLUME, DEFAULT_START_VOLUME)
        current_announce_enabled = bool(
            self._current(CONF_ANNOUNCE_ENABLED, DEFAULT_ANNOUNCE_ENABLED)
        )
        current_tts = str(self._current(CONF_TTS_ENTITY_ID, DEFAULT_TTS_ENTITY_ID) or "")
        current_template = str(
            self._current(CONF_ANNOUNCE_TEMPLATE, DEFAULT_ANNOUNCE_TEMPLATE)
            or DEFAULT_ANNOUNCE_TEMPLATE
        )
        current_pre_chime = bool(
            self._current(CONF_ANNOUNCE_PRE_CHIME, DEFAULT_ANNOUNCE_PRE_CHIME)
        )

        tts_key = (
            vol.Optional(CONF_TTS_ENTITY_ID, description={"suggested_value": current_tts})
            if current_tts
            else vol.Optional(CONF_TTS_ENTITY_ID)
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
                vol.Optional(
                    CONF_ANNOUNCE_ENABLED, default=current_announce_enabled
                ): selector.BooleanSelector(),
                tts_key: selector.EntitySelector(
                    selector.EntitySelectorConfig(domain="tts")
                ),
                vol.Optional(
                    CONF_ANNOUNCE_TEMPLATE, default=current_template
                ): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT)
                ),
                vol.Optional(
                    CONF_ANNOUNCE_PRE_CHIME, default=current_pre_chime
                ): selector.BooleanSelector(),
                vol.Optional(CONF_SEARCH_QUERY, default=""): selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.TEXT)
                ),
            }
        )

        return self.async_show_form(
            step_id="init",
            data_schema=schema,
            errors=errors,
            description_placeholders={
                "current_artist": current_artist_name or "—",
                "artist": "{artist}",
                "title": "{title}",
                "episode": "{episode}",
                "total": "{total}",
            },
        )

    async def async_step_select_artist(
        self, user_input: dict[str, Any] | None = None
    ) -> FlowResult:
        """Step 2 of Options Flow: Pick the new artist (reloads albums & starts at episode 1)."""
        errors: dict[str, str] = {}

        if user_input is not None:
            artist_uri = user_input[CONF_ARTIST_URI]
            candidate = self._candidates.get(artist_uri)
            if candidate is None:
                errors["base"] = "unknown"
            else:
                options = dict(self._pending_options)
                options.update(
                    {
                        CONF_ARTIST_NAME: candidate.name,
                        CONF_ARTIST_URI: candidate.uri,
                        CONF_ARTIST_ITEM_ID: candidate.item_id,
                        CONF_ARTIST_PROVIDER: candidate.provider,
                        CONF_START_EPISODE: int(user_input[CONF_START_EPISODE]),
                    }
                )
                return self.async_create_entry(title="", data=options)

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
