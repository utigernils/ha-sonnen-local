"""Tests for the sonnen_local integration."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.sonnen_local.const import DOMAIN

from .conftest import BASE, HOST, TOKEN, mock_battery


async def _setup(hass: HomeAssistant, entry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _state(hass: HomeAssistant, entry, key: str, platform: str = "sensor"):
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(platform, DOMAIN, f"{entry.entry_id}_{key}")
    assert entity_id, f"no entity for {key}"
    return hass.states.get(entity_id)


# ------------------------------------------------------------------ config flow
async def test_user_flow(hass: HomeAssistant, aioclient_mock, api_data) -> None:
    mock_battery(aioclient_mock, api_data)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {"host": f"http://{HOST}/", "token": TOKEN, "port": 80, "name": "Keller"},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Keller"
    assert result["data"] == {"host": HOST, "token": TOKEN, "port": 80}
    await hass.async_block_till_done()


async def test_user_flow_invalid_auth(hass: HomeAssistant, aioclient_mock, api_data) -> None:
    aioclient_mock.get(BASE + "status", json=api_data["status"])
    aioclient_mock.get(BASE + "latestdata", status=401, text="Unauthorized")
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": HOST, "token": "bad", "port": 80}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_flow_cannot_connect(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(BASE + "status", exc=TimeoutError())
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": HOST, "token": TOKEN, "port": 80}
    )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_options_flow(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    mock_battery(aioclient_mock, api_data)
    await _setup(hass, config_entry)
    result = await hass.config_entries.options.async_init(config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"scan_interval": 30, "slow_scan_interval": 300, "auto_manual_mode": False},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert config_entry.options["scan_interval"] == 30
    assert config_entry.runtime_data.auto_manual is False


async def test_reconfigure_flow(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    mock_battery(aioclient_mock, api_data)
    await _setup(hass, config_entry)
    result = await config_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": HOST, "token": "new-token", "port": 80}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert config_entry.data["token"] == "new-token"


# ------------------------------------------------------------------- entities
async def test_sensors(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    mock_battery(aioclient_mock, api_data)
    await _setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED

    assert _state(hass, config_entry, "production_power").state == "3700.0"
    assert _state(hass, config_entry, "grid_export_power").state == "1200.0"
    assert _state(hass, config_entry, "grid_import_power").state == "0.0"
    assert _state(hass, config_entry, "battery_charge_power").state == "2000.0"
    assert _state(hass, config_entry, "battery_discharge_power").state == "0.0"
    assert _state(hass, config_entry, "state_of_charge").state == "50.0"
    # 50 % of 10 kWh, shown in kWh (suggested unit)
    assert float(_state(hass, config_entry, "usable_remaining_energy").state) == pytest.approx(5.0)
    # (10000 - 5000) Wh / 2000 W = 150 min
    assert _state(hass, config_entry, "time_to_full").state == "150"
    assert _state(hass, config_entry, "time_to_empty").state == "unknown"
    assert _state(hass, config_entry, "self_sufficiency").state == "100.0"
    assert _state(hass, config_entry, "battery_state").state == "charging"
    assert _state(hass, config_entry, "eclipse_led").state == "pulsing_white"
    assert _state(hass, config_entry, "system_status").state == "OnGrid"
    assert _state(hass, config_entry, "tou_schedule").state == "0"
    assert _state(hass, config_entry, "config_de_software").state == "1.18.4"
    assert _state(hass, config_entry, "battery_cyclecount").state == "321.0"
    assert _state(hass, config_entry, "inverter_tmax").state == "41.5"
    meter = _state(hass, config_entry, "meter_production_1_4_kwh_imported")
    assert meter.state == "12345.678"
    assert meter.attributes["device_class"] == "energy"
    assert meter.attributes["friendly_name"] == "sonnenBatterie Production meter energy imported"
    assert _state(hass, config_entry, "grid_import_energy").state == "0.0"

    assert _state(hass, config_entry, "grid_connected", "binary_sensor").state == STATE_ON
    assert _state(hass, config_entry, "charging", "binary_sensor").state == STATE_ON
    assert _state(hass, config_entry, "problem", "binary_sensor").state == "off"
    assert _state(hass, config_entry, "operating_mode", "select").state == "automatic"
    assert _state(hass, config_entry, "backup_reserve", "number").state == "10.0"
    charge = _state(hass, config_entry, "charge_power", "number")
    assert charge.attributes["max"] == 4600.0

    # disabled-by-default entities exist in the registry
    registry = er.async_get(hass)
    assert registry.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{config_entry.entry_id}_ic_dc_shutdown_reason_critical_bms_alarm"
    )
    assert registry.async_get_entity_id("binary_sensor", DOMAIN, f"{config_entry.entry_id}_io_do_11")
    assert registry.async_get_entity_id("sensor", DOMAIN, f"{config_entry.entry_id}_config_some_new_key")

    # unload
    assert await hass.config_entries.async_unload(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.NOT_LOADED


async def test_missing_optional_endpoints(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    mock_battery(aioclient_mock, api_data, missing=("battery", "inverter", "io", "powermeter"))
    await _setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED
    assert {"battery", "inverter", "io", "powermeter"} <= config_entry.runtime_data.unsupported
    assert _state(hass, config_entry, "production_power").state == "3700.0"
    # integrated production counter is enabled when there is no meter counter
    assert _state(hass, config_entry, "production_energy") is not None


async def test_auth_failure_starts_reauth(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    aioclient_mock.get(BASE + "status", json=api_data["status"])
    aioclient_mock.get(BASE + "latestdata", status=401, text="Unauthorized")
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert any(f["context"]["source"] == "reauth" for f in flows)


async def test_not_reachable(hass: HomeAssistant, aioclient_mock, config_entry) -> None:
    aioclient_mock.get(BASE + "status", exc=TimeoutError())
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


# ---------------------------------------------------------------------- writes
async def test_select_operating_mode(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    mock_battery(aioclient_mock, api_data)
    aioclient_mock.put(BASE + "configurations", json={"EM_OperatingMode": "10"})
    await _setup(hass, config_entry)
    entity_id = _state(hass, config_entry, "operating_mode", "select").entity_id
    await hass.services.async_call(
        "select", "select_option", {"entity_id": entity_id, "option": "time_of_use"}, blocking=True
    )
    put = [c for c in aioclient_mock.mock_calls if c[0] == "PUT"]
    assert put[-1][2] == {"EM_OperatingMode": "10"}
    assert put[-1][3]["Auth-Token"] == TOKEN
    assert config_entry.runtime_data.configurations["EM_OperatingMode"] == "10"


async def test_charge_number_switches_to_manual(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    mock_battery(aioclient_mock, api_data)
    aioclient_mock.put(BASE + "configurations", json={"EM_OperatingMode": "1"})
    aioclient_mock.post(BASE + "setpoint/charge/3000", status=201, text="true")
    await _setup(hass, config_entry)
    entity_id = _state(hass, config_entry, "charge_power", "number").entity_id
    await hass.services.async_call(
        "number", "set_value", {"entity_id": entity_id, "value": 3000}, blocking=True
    )
    methods = [(c[0], str(c[1])) for c in aioclient_mock.mock_calls if c[0] in ("PUT", "POST")]
    assert methods[0][0] == "PUT" and methods[0][1].endswith("/api/v2/configurations")
    assert methods[1][0] == "POST" and methods[1][1].endswith("/api/v2/setpoint/charge/3000")
    assert config_entry.runtime_data.charge_setpoint == 3000


async def test_charge_service_clamped_and_no_auto_manual(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    mock_battery(aioclient_mock, api_data)
    await _setup(hass, config_entry)
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            DOMAIN, "discharge", {"power": 9999, "switch_to_manual": False}, blocking=True
        )
    aioclient_mock.put(BASE + "configurations", json={"EM_OperatingMode": "1"})
    aioclient_mock.post(BASE + "setpoint/discharge/4600", status=201, text="true")
    await hass.services.async_call(DOMAIN, "discharge", {"power": 9999}, blocking=True)
    assert config_entry.runtime_data.discharge_setpoint == 4600


async def test_write_unauthorized(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    mock_battery(aioclient_mock, api_data)
    aioclient_mock.put(BASE + "configurations", status=401, text="Unauthorized")
    await _setup(hass, config_entry)
    with pytest.raises(HomeAssistantError) as err:
        await hass.services.async_call(DOMAIN, "set_backup_reserve", {"reserve": 20}, blocking=True)
    assert err.value.translation_key == "write_unauthorized"


async def test_tou_services(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    mock_battery(aioclient_mock, api_data)
    schedule = '[{"start":"02:00","stop":"05:00","threshold_p_max":4000}]'
    aioclient_mock.put(BASE + "configurations", json={"EM_ToU_Schedule": schedule})
    aioclient_mock.get(BASE + "configurations/EM_ToU_Schedule", json={"EM_ToU_Schedule": schedule})
    await _setup(hass, config_entry)

    response = await hass.services.async_call(
        DOMAIN,
        "set_tou_schedule",
        {"schedule": [{"start": "2:00", "stop": "05:00:00", "threshold_p_max": 4000}]},
        blocking=True,
        return_response=True,
    )
    put = [c for c in aioclient_mock.mock_calls if c[0] == "PUT"][-1]
    assert put[2] == {"EM_ToU_Schedule": schedule}
    assert response == {"schedule": [{"start": "02:00", "stop": "05:00", "threshold_p_max": 4000}]}
    assert _state(hass, config_entry, "tou_schedule").state == "1"

    response = await hass.services.async_call(
        DOMAIN, "get_tou_schedule", {}, blocking=True, return_response=True
    )
    assert response["schedule"][0]["threshold_p_max"] == 4000

    response = await hass.services.async_call(
        DOMAIN, "get_configurations", {}, blocking=True, return_response=True
    )
    assert response["configurations"]["DE_Software"] == "1.18.4"


async def test_problem_sensor(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    api_data["latestdata"]["ic_status"]["DC Shutdown Reason"]["HW_Shutdown"] = True
    api_data["status"]["SystemStatus"] = "CriticalError"
    mock_battery(aioclient_mock, api_data)
    await _setup(hass, config_entry)
    state = _state(hass, config_entry, "problem", "binary_sensor")
    assert state.state == STATE_ON
    assert "DC Shutdown Reason: HW_Shutdown" in state.attributes["problems"]
    assert _state(hass, config_entry, "grid_connected", "binary_sensor").state == "off"


async def test_powermeter_dict_format(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    api_data["powermeter"] = {"4_1": api_data["powermeter"][0], "4_2": api_data["powermeter"][1]}
    mock_battery(aioclient_mock, api_data)
    await _setup(hass, config_entry)
    assert _state(hass, config_entry, "meter_consumption_2_4_w_total").state == "500.0"


async def test_diagnostics(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    from custom_components.sonnen_local.diagnostics import async_get_config_entry_diagnostics

    mock_battery(aioclient_mock, api_data)
    await _setup(hass, config_entry)
    diag = await async_get_config_entry_diagnostics(hass, config_entry)
    assert diag["entry"]["token"] == "**REDACTED**"
    assert diag["data"]["status"]["USOC"] == 50


async def test_translations_complete(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    """Every translation_key used by an entity exists in en.json and de.json."""
    import json
    from pathlib import Path

    import yaml

    base = Path(__file__).parent.parent / "custom_components" / DOMAIN
    mock_battery(aioclient_mock, api_data)
    await _setup(hass, config_entry)
    for lang in ("en", "de"):
        strings = json.loads((base / "translations" / f"{lang}.json").read_text())
        for entry in er.async_entries_for_config_entry(er.async_get(hass), config_entry.entry_id):
            if entry.translation_key:
                assert entry.translation_key in strings["entity"][entry.domain], (lang, entry.translation_key)
        services = yaml.safe_load((base / "services.yaml").read_text())
        for name, spec in services.items():
            assert name in strings["services"], name
            for field in spec.get("fields", {}):
                assert field in strings["services"][name]["fields"], (name, field)


async def test_energy_integration(hass: HomeAssistant, aioclient_mock, api_data, config_entry, freezer) -> None:
    from unittest.mock import patch

    mock_battery(aioclient_mock, api_data)
    await _setup(hass, config_entry)
    coordinator = config_entry.runtime_data
    # pretend 1 hour passed between two samples at 2000 W charge power
    with patch("custom_components.sonnen_local.sensor.time.monotonic", return_value=10_000_000.0):
        coordinator.async_set_updated_data(coordinator.data)
    with patch("custom_components.sonnen_local.sensor.time.monotonic", return_value=10_000_000.0 + 200):
        coordinator.async_set_updated_data(coordinator.data)
    await hass.async_block_till_done()
    value = float(_state(hass, config_entry, "battery_charge_energy").state)
    assert value == pytest.approx(2000 * 200 / 3_600_000, abs=1e-3)


async def test_resume_automatic_button(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    api_data["configurations"]["EM_OperatingMode"] = "1"
    mock_battery(aioclient_mock, api_data)
    aioclient_mock.post(BASE + "setpoint/discharge/0", status=201, text="true")
    aioclient_mock.put(BASE + "configurations", json={"EM_OperatingMode": "2"})
    await _setup(hass, config_entry)
    entity_id = _state(hass, config_entry, "resume_automatic", "button").entity_id
    await hass.services.async_call("button", "press", {"entity_id": entity_id}, blocking=True)
    calls = [(c[0], str(c[1])) for c in aioclient_mock.mock_calls if c[0] in ("PUT", "POST")]
    assert calls[0][0] == "POST" and calls[0][1].endswith("setpoint/discharge/0")
    assert calls[1][0] == "PUT"


async def test_stop_in_automatic_sends_nothing(hass: HomeAssistant, aioclient_mock, api_data, config_entry) -> None:
    mock_battery(aioclient_mock, api_data)
    await _setup(hass, config_entry)
    await hass.services.async_call(DOMAIN, "stop", {}, blocking=True)
    assert not [c for c in aioclient_mock.mock_calls if c[0] in ("PUT", "POST")]
