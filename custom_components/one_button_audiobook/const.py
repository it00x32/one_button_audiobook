"""Constants for the One Button Audiobook integration."""

from __future__ import annotations

DOMAIN = "one_button_audiobook"
STORAGE_VERSION = 1
STORAGE_KEY_PREFIX = f"{DOMAIN}_data"

CONF_NAME = "name"
CONF_MA_CONFIG_ENTRY_ID = "ma_config_entry_id"
CONF_ARTIST_NAME = "artist_name"
CONF_ARTIST_URI = "artist_uri"
CONF_ARTIST_ITEM_ID = "artist_item_id"
CONF_ARTIST_PROVIDER = "artist_provider"
CONF_SPEAKER_ENTITY_ID = "speaker_entity_id"
CONF_USE_START_VOLUME = "use_start_volume"
CONF_START_VOLUME = "start_volume"
CONF_START_EPISODE = "start_episode"

DEFAULT_NAME = "One Button Audiobook"
DEFAULT_USE_START_VOLUME = False
DEFAULT_START_VOLUME = 25
DEFAULT_START_EPISODE = 1

PLATFORMS = ["button", "number", "sensor"]
