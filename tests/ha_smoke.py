"""Exercise a cold install and reload in a disposable Home Assistant container."""

import asyncio
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from homeassistant import bootstrap, loader
from homeassistant.components import frontend
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant, SupportsResponse


async def check_providers(hass, ledger):
    from custom_components.hz_living import accounts

    # A new grid integration must not implicitly duplicate an existing charger sensor.
    single = {"one": {"month_ele_num": "sensor.meter"}}
    bound = {"bindings": {"charger": {"qty": "sensor.meter"}}}
    assert accounts.current_meters(bound, single)["power"] is None
    assert accounts.current_meters({"bindings": {}}, single)["power"] == "one"
    domain = "hangzhou_ranqi"
    hass.states.async_set(
        "sensor.gas", "0.5", {"use_time": "2025-02-01", "reading": 31, "address": "never-save-this"}
    )
    entity = SimpleNamespace(
        disabled_by=None, platform=domain, unique_id="test_daily_usage", entity_id="sensor.gas"
    )
    with (
        patch.object(accounts, "gas_entries", return_value={"example": "示例"}),
        patch.object(accounts.er, "async_entries_for_config_entry", return_value=[entity]),
    ):
        snap = await ledger.update()
        assert snap["calendar"]["2025-02-01"]["gas"]["total"] == 1.55
        assert "never-save-this" not in str(ledger.data)

        async def bad_history(call):
            return {"records": [None, {"date": "wrong"}]}

        hass.services.async_register(
            domain, "get_history", bad_history, supports_response=SupportsResponse.ONLY
        )
        hass.states.async_remove("sensor.gas")
        snap = await ledger.update()
        assert snap["warnings"] and snap["calendar"]["2025-02-01"]["gas"]["qty"] == 0.5
        hass.services.async_remove(domain, "get_history")
        with patch.object(accounts, "gas_entries", return_value={"different": "另一户"}):
            snap = await ledger.update()
            assert "2025-02-01" not in snap["calendar"]


async def check_meter_cache(hass, ledger):
    from custom_components.hz_living import accounts

    current = ledger.snapshot["today"]
    fields = {
        "esti_amt": "sensor.grid_fee",
        "month_ele_num": "sensor.grid_qty",
        "daily_lasted_date": "sensor.grid_date",
    }
    hass.states.async_set("sensor.grid_fee", "10")
    hass.states.async_set("sensor.grid_qty", "20")
    hass.states.async_set("sensor.grid_date", current)
    partial = {"one": {"month_ele_num": "sensor.grid_qty"}}
    with patch.object(accounts, "grid_meters", return_value={"one": fields}):
        first = await ledger.update()
        assert first["electricity"] == 10 and ledger.data["auto_meter"] == "one"
        bind = {
            "action": "bind",
            "kind": "charger",
            "total": "sensor.grid_fee",
            "rev": first["rev"],
        }
        snap = await ledger.update(change=bind)
        assert snap["electricity"] == 10 and "power" not in snap["active_sources"], snap[
            "electricity"
        ]
        hass.states.async_set("sensor.grid_fee", "unavailable")
        with patch.object(accounts, "grid_meters", return_value=partial):
            partial_snap = await ledger.update()
            assert partial_snap["electricity"] == 10, partial_snap["electricity"]
        # A previously explicit association must not block unrelated edits when the grid returns.
        ledger.data["accounts"]["power"] = "one"
        snap = await ledger.update()
        assert snap["electricity"] == 10 and "power" not in snap["active_sources"]
        unrelated = {
            "action": "save",
            "month": current[:7],
            "kind": "water",
            "status": "due",
            "total": 1,
            "rev": snap["rev"],
        }
        snap = await ledger.update(change=unrelated)
        assert snap["subtotal"] == 11
        with patch.object(accounts, "grid_meters", return_value=partial):
            assert (await ledger.update())["electricity"] == 10
    offline = await ledger.update()
    assert offline["electricity"] == 10


async def check(hass):
    manager = hass.config_entries
    flow = await manager.flow.async_init("hz_living", context={"source": SOURCE_USER})
    assert flow["type"] == "form", flow
    result = await manager.flow.async_configure(flow["flow_id"], {})
    assert result["type"] == "create_entry", result
    entry = result["result"]
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED, entry.state
    assert frontend.async_panel_exists(hass, "hz-living")
    ledger = hass.data["hz_living"]
    assert ledger.snapshot["warnings"] == [], ledger.snapshot["warnings"]
    assert ledger.snapshot["subtotal"] is None
    assert entry.title == "杭州生活缴费"
    opts = await manager.options.async_init(entry.entry_id)
    step = await manager.options.async_configure(opts["flow_id"], {"next_step_id": "power"})
    assert step["type"] == "abort" and step["reason"] == "missing_provider", step
    await check_providers(hass, ledger)
    current = ledger.snapshot["today"][:7]
    edit = {
        "action": "save",
        "rev": 0,
        "month": current,
        "kind": "water",
        "status": "due",
        "total": 15.32,
    }
    data = await ledger.update(change=edit)
    assert data["subtotal"] == data["due"] == 15.32
    try:
        await ledger.update(change=edit)
    except ValueError:
        pass
    else:
        raise AssertionError("An outdated write was accepted")
    assert await manager.async_reload(entry.entry_id)
    after = hass.data["hz_living"]
    assert after is not ledger and after.snapshot["subtotal"] == 15.32
    try:
        await ledger.update(change={**edit, "rev": 1, "total": 99})
    except ValueError:
        pass
    else:
        raise AssertionError("An unloaded ledger must not overwrite the new ledger")
    await check_meter_cache(hass, after)
    assert await manager.async_unload(entry.entry_id)
    assert not frontend.async_panel_exists(hass, "hz-living")
    assert "hz_living" not in hass.data
    print("Clean install, optional providers, billing, revision conflict, reload and unload OK")


async def main(config_dir):
    hass = HomeAssistant(config_dir)
    loader.async_setup(hass)
    hass.config.skip_pip = True
    try:
        config = {
            "homeassistant": {"time_zone": "Asia/Shanghai", "country": "CN"},
            "frontend": {},
            "http": {"server_host": ["127.0.0.1"]},
        }
        assert await bootstrap.async_from_config_dict(config, hass)
        await hass.async_start()
        await check(hass)
    finally:
        await hass.async_stop(force=True)


if __name__ == "__main__":
    with TemporaryDirectory() as cfg:
        shutil.copytree(
            Path(__file__).parents[1] / "custom_components", Path(cfg) / "custom_components"
        )
        asyncio.run(main(cfg))
