"""Config flow: URL + optional token, validation, duplicates and reauth."""
from __future__ import annotations

from aiohttp.test_utils import TestServer
from homeassistant import config_entries
from homeassistant.const import CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.open_house.api import DEFAULT_URL
from custom_components.open_house.const import CONF_TOKEN, DOMAIN

from .fake_server import FakeOpenHouse


async def _start(hass: HomeAssistant):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})


async def test_form_suggests_default_url(hass: HomeAssistant) -> None:
    result = await _start(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    key = next(k for k in result["data_schema"].schema if k == CONF_URL)
    assert key.description == {"suggested_value": DEFAULT_URL}


async def test_user_flow_creates_entry(hass: HomeAssistant, server: TestServer, base_url: str) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: base_url + "/"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Open House"
    assert result["data"] == {CONF_URL: base_url}
    assert result["result"].unique_id == base_url


async def test_user_flow_with_token(hass: HomeAssistant, server: TestServer, fake: FakeOpenHouse,
                                    base_url: str) -> None:
    fake.token = "s3cret"
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: base_url})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_URL: base_url, CONF_TOKEN: "s3cret"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_URL: base_url, CONF_TOKEN: "s3cret"}


async def test_user_flow_cannot_connect(hass: HomeAssistant, socket_enabled: None) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: "http://127.0.0.1:9"})
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_invalid_url(hass: HomeAssistant) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: "ftp://nope"})
    assert result["errors"] == {CONF_URL: "invalid_url"}


async def test_user_flow_already_configured(hass: HomeAssistant, entry: MockConfigEntry, base_url: str) -> None:
    result = await _start(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_URL: base_url})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_updates_token(hass: HomeAssistant, loaded: MockConfigEntry, fake: FakeOpenHouse) -> None:
    fake.token = "new-token"
    result = await loaded.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_TOKEN: "wrong"})
    assert result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_TOKEN: "new-token"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert loaded.data[CONF_TOKEN] == "new-token"
    await hass.async_block_till_done()
    assert loaded.state is config_entries.ConfigEntryState.LOADED
