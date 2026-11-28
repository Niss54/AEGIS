import json
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mcp_hub.hub import app
from mcp_hub.registry import TOOLS_REGISTRY
from mcp_hub.stdio_server import handle_rpc_message
from mcp_hub.water import compare_water_plans

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = json.loads((ROOT / "frontend/src/examples/pump-schedules.json").read_text())


def test_npm_tool_contract_matches_hub():
    descriptor = json.loads((ROOT / "mcp_hub/compare-water-tool.json").read_text(encoding="utf-8"))
    tool = TOOLS_REGISTRY["compare_water_plans"]
    assert descriptor == {"name": tool["name"], "description": tool["description"], "inputSchema": tool["parameters"]}


def test_real_rpc_and_stdio_refuse_cheaper_schedule_that_owes_water():
    req = {"jsonrpc": "2.0", "id": 17, "method": "tools/call",
           "params": {"name": "compare_water_plans", "arguments": EXAMPLE}}
    reply = TestClient(app).post("/mcp/invoke", json=req).json()
    assert reply["id"] == 17 and "error" not in reply
    data = reply["result"]["data"]
    assert json.loads(handle_rpc_message(req)["result"]["content"][0]["text"]) == data
    assert data["recommended"] == ["shift-and-refill"] and data["settlement_eligible"] is False
    good, debt = data["schedules"]
    assert good["admissible_savings_grams"] == "1680000"
    assert int(debt["operated_co2_grams"]) < int(good["operated_co2_grams"])
    assert debt["water_debt_litres"] == "4000000" and debt["admissible_savings_grams"] is None
    assert debt["first_violation"]["code"] == "WATER_DEBT" and debt["first_violation"]["hour"] == 24


def test_ties_all_ineligible_and_unrounded_ranking():
    request = deepcopy(EXAMPLE)
    request["schedules"][1]["pumped_litres"] = request["schedules"][0]["pumped_litres"][:]
    assert len(compare_water_plans(request)["recommended"]) == 2
    request["policy"] = {"pump_max_m3": 1500}
    assert compare_water_plans(request)["recommended"] == []
    # Two feasible shifts both floor to zero grams. The larger unrounded gain wins.
    request = {"demand_litres": [2] + [0] * 23, "grid_intensity_gco2_kwh": [2, 1] + [0] * 22,
               "schedules": [{"name": "one", "pumped_litres": [1, 1] + [0] * 22},
                             {"name": "two", "pumped_litres": [0, 2] + [0] * 22}]}
    data = compare_water_plans(request)
    assert [s["admissible_savings_grams"] for s in data["schedules"]] == ["0", "0"]
    assert data["recommended"] == ["two"]


@pytest.mark.parametrize("change", [
    {"grid_intensity_gco2_kwh": [500] * 23}, {"demand_litres": [True] * 24},
    {"schedules": [EXAMPLE["schedules"][0]] * 2}, {"policy": {"pump_max_m3": True}},
    {"policy": {"unknown": 1}}, {"demand_litres": [2**53] * 24},
])
def test_invalid_input_never_yields_a_recommendation(change):
    with pytest.raises(ValueError):
        compare_water_plans({**EXAMPLE, **change})


def test_initialized_notification_is_silent_and_ping_echoes_numeric_id():
    assert handle_rpc_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    assert handle_rpc_message({"jsonrpc": "2.0", "method": "ping", "id": 0}) == {"jsonrpc": "2.0", "result": {}, "id": 0}
