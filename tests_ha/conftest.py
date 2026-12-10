"""Fixtures: a fake Open House server on 127.0.0.1 and a config entry pointing at it."""
from __future__ import annotations

from collections.abc import AsyncGenerator
from unittest.mock import patch

import pytest
from aiohttp.test_utils import TestServer
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.open_house.const import DOMAIN

from .fake_server import FakeOpenHouse


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let HA load custom_components/open_house."""


@pytest.fixture(autouse=True)
def fast_backoff() -> None:
    with patch("custom_components.open_house.coordinator.SSE_BACKOFF_MIN", 0.05), \
            patch("custom_components.open_house.coordinator.SSE_BACKOFF_MAX", 0.1):
        yield


@pytest.fixture
def fake() -> FakeOpenHouse:
    return FakeOpenHouse()


@pytest.fixture
async def server(fake: FakeOpenHouse, socket_enabled: None) -> AsyncGenerator[TestServer]:
    """The fake server on 127.0.0.1 (the HA test plugin blocks sockets unless asked)."""
    srv = TestServer(fake.app(), host="127.0.0.1")
    await srv.start_server()
    yield srv
    fake.drop_streams()
    await srv.close()


@pytest.fixture
def base_url(server: TestServer) -> str:
    return f"http://127.0.0.1:{server.port}"


@pytest.fixture
def entry(hass: HomeAssistant, base_url: str) -> MockConfigEntry:
    e = MockConfigEntry(domain=DOMAIN, title="Open House", data={CONF_URL: base_url}, unique_id=base_url)
    e.add_to_hass(hass)
    return e


@pytest.fixture
async def loaded(hass: HomeAssistant, entry: MockConfigEntry, fake: FakeOpenHouse) -> MockConfigEntry:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield entry
    await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
