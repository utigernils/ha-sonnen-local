"""Fixtures for sonnen_local tests."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.sonnen_local.const import CONF_TOKEN, DOMAIN

HOST = "192.168.1.35"
BASE = f"http://{HOST}:80/api/v2/"
TOKEN = "secret-token"

STATUS = {
    "Apparent_output": 226,
    "BackupBuffer": "10",
    "BatteryCharging": True,
    "BatteryDischarging": False,
    "Consumption_Avg": 480,
    "Consumption_W": 500,
    "Fac": 50.02,
    "FlowConsumptionBattery": False,
    "FlowConsumptionGrid": False,
    "FlowConsumptionProduction": True,
    "FlowGridBattery": False,
    "FlowProductionBattery": True,
    "FlowProductionGrid": True,
    "GridFeedIn_W": 1200,
    "IsSystemInstalled": 1,
    "OperatingMode": "2",
    "Pac_total_W": -2000,
    "Production_W": 3700,
    "RSOC": 55,
    "RemainingCapacity_Wh": 5500,
    "Sac1": 226,
    "Sac2": None,
    "Sac3": None,
    "SystemStatus": "OnGrid",
    "Timestamp": "2026-12-10 14:00:00",
    "USOC": 50,
    "Uac": 238,
    "Ubat": 209,
    "dischargeNotAllowed": False,
    "generator_autostart": False,
}

LATEST = {
    "Consumption_W": 500,
    "FullChargeCapacity": 10000,
    "GridFeedIn_W": 1200,
    "Pac_total_W": -2000,
    "Production_W": 3700,
    "RSOC": 55,
    "SetPoint_W": -2000,
    "Timestamp": "2026-12-10 14:00:00",
    "USOC": 50,
    "UTC_Offet": 1,
    "ic_status": {
        "DC Shutdown Reason": {"Critical BMS Alarm": False, "HW_Shutdown": False},
        "Eclipse Led": {"Pulsing White": True, "Pulsing Green": False, "Solid Red": False, "Brightness": 100},
        "MISC Status Bits": {"Discharge not allowed": False, "Min User SOC": False},
        "Microgrid Status": {"Microgrid Enabled": False, "Min User SOC": False},
        "Setpoint Priority": {"BMS": False, "Energy Manager": True},
        "System Validation": {"Self test successful finished": True},
        "nrbatterymodules": 4,
        "secondssincefullcharge": 3600,
        "statebms": "ready",
        "statecorecontrolmodule": "ongrid",
        "stateinverter": "running",
        "timestamp": "Thu Dec 10 14:00:00 2026",
    },
}

POWERMETER = [
    {
        "a_l1": 5.1, "a_l2": 0, "a_l3": 0, "channel": 1, "deviceid": 4,
        "direction": "production", "error": 0, "kwh_exported": 0, "kwh_imported": 12345.678,
        "v_l1_l2": 0, "v_l1_n": 230.1, "v_l2_l3": 0, "v_l2_n": 0, "v_l3_l1": 0, "v_l3_n": 0,
        "va_total": 3700, "var_total": 10, "w_l1": 3700, "w_l2": 0, "w_l3": 0, "w_total": 3700,
    },
    {
        "a_l1": 1.1, "a_l2": 0.5, "a_l3": 0.6, "channel": 2, "deviceid": 4,
        "direction": "consumption", "error": 0, "kwh_exported": 0, "kwh_imported": 23456.7,
        "v_l1_l2": 400, "v_l1_n": 230.1, "v_l2_l3": 400, "v_l2_n": 230.2, "v_l3_l1": 400, "v_l3_n": 230.3,
        "va_total": 510, "var_total": 5, "w_l1": 250, "w_l2": 120, "w_l3": 130, "w_total": 500,
    },
]

BATTERY = {
    "balancechargerequest": 0, "chargecurrentlimit": 39.97, "cyclecount": 321,
    "dischargecurrentlimit": 39.97, "fullchargecapacity": 201.98, "maximumcelltemperature": 22.95,
    "maximumcellvoltage": 3.33, "maximumcellvoltagenum": 0, "maximummodulecurrent": 0,
    "maximummoduledcvoltage": 106.6, "maximummoduletemperature": 23.0, "minimumcelltemperature": 21.9,
    "minimumcellvoltage": 3.32, "minimumcellvoltagenum": 0, "minimummodulecurrent": 0,
    "minimummoduledcvoltage": 106.5, "minimummoduletemperature": 22.0, "relativestateofcharge": 55,
    "remainingcapacity": 110.3, "systemalarm": 0, "systemcurrent": -9.6, "systemdcvoltage": 209.1,
    "systemstatus": 49, "systemtime": 0, "systemwarning": 0,
}

INVERTER = {
    "fac": 50.02, "iac_total": 8.5, "ibat": -9.6, "ipv": 0, "pac_microgrid": 0, "pac_total": -2000,
    "pbat": -2006, "phi": 0.99, "ppv": 0, "sac_total": 2010, "tmax": 41.5, "uac": 238, "ubat": 209, "upv": 0,
}

IO = {
    "DI_10": {"connector": "X1", "status": 0, "usage": "Input"},
    "DO_11": {"connector": "X2", "status": 1, "usage": "Relay"},
}

CONFIGURATIONS = {
    "CM_MarketingModuleCapacity": "2500",
    "CN_CascadingRole": "none",
    "DE_Software": "1.18.4",
    "EM_OperatingMode": "2",
    "EM_Prognosis_Charging": "0",
    "EM_RE_ENABLE_MICROGRID": "false",
    "EM_ToU_Schedule": "[]",
    "EM_USOC": "10",
    "IC_BatteryModules": "4",
    "IC_InverterMaxPower_w": "4600",
    "NVM_PfcFixedCosPhi": "1",
    "SH_HeaterOperatingMode": "0",
    "Some_New_Key": "abc",
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations."""
    return


@pytest.fixture
def api_data() -> dict[str, Any]:
    return {
        "status": copy.deepcopy(STATUS),
        "latestdata": copy.deepcopy(LATEST),
        "powermeter": copy.deepcopy(POWERMETER),
        "battery": copy.deepcopy(BATTERY),
        "inverter": copy.deepcopy(INVERTER),
        "io": copy.deepcopy(IO),
        "configurations": copy.deepcopy(CONFIGURATIONS),
    }


def mock_battery(aioclient_mock: AiohttpClientMocker, data: dict[str, Any], missing=()) -> None:
    for endpoint, value in data.items():
        if endpoint in missing:
            aioclient_mock.get(BASE + endpoint, status=404, text="not found")
        else:
            aioclient_mock.get(BASE + endpoint, json=value)


@pytest.fixture
def config_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="sonnenBatterie",
        unique_id=f"{HOST}:80",
        data={"host": HOST, "port": 80, CONF_TOKEN: TOKEN},
    )
