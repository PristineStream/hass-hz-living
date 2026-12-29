"""Exercise a cold install and reload in a disposable Home Assistant container."""

import asyncio
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from homeassistant import bootstrap, loader
from homeassistant.components import frontend
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.core import HomeAssistant, SupportsResponse
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers.dispatcher import async_dispatcher_send


async def check_providers(hass, ledger):
    from custom_components.hz_living import accounts

    # This facade provides only public HA state access, with no integration memory.
    public = SimpleNamespace(states=hass.states)
    graph = [{"day": "20250201", "ele": 3, "v_ele": 1}]
    hass.states.async_set("sensor.days", "graph", {"graph": graph, "address": "ignored"})
    hass.states.async_set("sensor.amount", "1.23")
    hass.states.async_set("sensor.offline", "unavailable", {"graph": graph})
    fields = {
        "recent_30_daily_ele_list": "sensor.days",
        "recent_12_monthly_ele_list": "sensor.offline",
        "esti_amt": "sensor.amount",
    }
    assert accounts.grid_values(public, fields) == {
        "recent_30_daily_ele_list": graph, "esti_amt": "1.23",
    }
    hass.states.async_set("sensor.days", "graph", {"graph": {"malformed": True}})
    assert accounts.grid_values(public, fields) == {"esti_amt": "1.23"}
    assert accounts._grid_target({"month_ele_num": "sensor.amount"}) == "sensor.amount"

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


async def check_gas_push(hass, ledger):
    """A browser may supply a valid day before yesterday becomes available."""
    from custom_components.hz_living import accounts

    domain = "hangzhou_ranqi"
    signal = "hangzhou_ranqi_history_updated"
    rows = [{"date": "2025-02-02", "usage": 3.99}, {"date": "2025-02-03", "usage": None}]
    gas = SimpleNamespace(
        browser_received="2025-02-04T00:30:00+08:00",
        browser_latest=rows[0]["date"],
        direct_online=False,
        last_update_success=False,
    )

    async def history(call):
        assert call.data["config_entry_id"] == "example"
        return {"history_synced": True, **vars(gas), "records": rows}

    hass.services.async_register(domain, "get_history", history, supports_response=SupportsResponse.ONLY)
    with patch.object(accounts, "gas_entries", return_value={"example": "示例"}):
        first = await ledger.update()
        assert not first["warnings"], first["warnings"]
        assert first["gas"]["2025-02"]["last"] == "2025-02-02"
        assert "2025-02-03" not in first["calendar"]
        command = "hz_living/subscribe_gas"
        handler, _ = hass.data["websocket_api"][command]
        payload = {"id": 5, "type": command}
        client = SimpleNamespace(
            user=SimpleNamespace(is_admin=False, id="unlisted", is_active=True, system_generated=False),
            send_result=Mock(), send_message=Mock(), subscriptions={},
        )
        try:
            handler(hass, client, payload)
        except Unauthorized:
            pass
        else:
            raise AssertionError("An unlisted user subscribed without permission")
        client.user.is_admin = True
        handler(hass, client, payload)
        client.send_result.assert_called_once()
        rows[1]["usage"] = 0
        gas.browser_latest = rows[1]["date"]
        async_dispatcher_send(hass, signal, "other")
        await hass.async_block_till_done()
        assert ledger.snapshot is first
        async_dispatcher_send(hass, signal, "example")
        await hass.async_block_till_done()
        assert ledger.snapshot["gas"]["2025-02"]["last"] == "2025-02-03"
        assert ledger.snapshot["calendar"]["2025-02-03"]["gas"]["total"] == 0
        client.send_message.assert_called_once()
        assert client.send_message.call_args.args[0] == {"id": 5, "type": "event", "event": {}}
        # A late reading changes the running total, not the last available date.
        rows.append({"date": "2025-01-31", "usage": 1})
        async_dispatcher_send(hass, signal, "example")
        await hass.async_block_till_done()
        assert ledger.snapshot["calendar"]["2025-01-31"]["gas"]["total"] == 3.10
        assert client.send_message.call_count == 2
        async_dispatcher_send(hass, signal, "example")
        await hass.async_block_till_done()
        assert client.send_message.call_count == 2
        rows.append({"date": "2025-02-04", "usage": 1})
        gas.browser_latest = "2025-02-04"
        client.subscriptions.pop(5)()
        async_dispatcher_send(hass, signal, "example")
        await hass.async_block_till_done()
        assert client.send_message.call_count == 2
        assert ledger.snapshot["months"]["2025-02"]["gas"]["total"] == 17.02
        assert ledger.snapshot["calendar"]["2025-02-02"]["gas"]["total"] == 12.37
        result = await ledger.manual_refresh()
        assert result["refresh"]["sources"]["gas"]["status"] == "browser"
        gas.browser_received = None
        offline = await ledger.update()
        assert any("直连" in note for note in offline["warnings"])
        gas.browser_received = "2025-02-05T00:30:00+08:00"
        hass.services.async_remove(domain, "get_history")
        ledger.next_manual = 0
        cached = await ledger.manual_refresh()
        assert cached["refresh"]["sources"]["gas"]["status"] == "unavailable"
        assert cached["warnings"] and cached["gas"]["2025-02"]["total"] == 17.02
    print("Gas push, zero usage, selected account, browser refresh and retained cache OK")


async def check_refresh(hass, ledger):
    """Manual refresh asks each selected provider once without locking local reads."""
    from custom_components.hz_living import accounts

    # No upstream accounts on a clean installation.
    local = await ledger.manual_refresh()
    assert local["refresh"]["sources"]["water"]["status"] == "manual"
    assert local["rev"] == ledger.data["rev"] and "refresh" not in ledger.snapshot
    fields = {
        key: {
            "daily_lasted_date": f"sensor.{key}_day",
            "recent_30_daily_ele_list": f"sensor.{key}_graph",
        }
        for key in ("home", "ev")
    }
    start = asyncio.Event()
    release = asyncio.Event()

    requests = []
    fail = {"sensor.selected_gas"}
    service_call = type(hass.services).async_call

    async def request(services, domain, service, data=None, **kwargs):
        if (domain, service) != ("homeassistant", "update_entity"):
            return await service_call(services, domain, service, data, **kwargs)
        assert kwargs["blocking"] is True
        targets = set(data["entity_id"])
        requests.append(targets)
        if targets & fail:
            raise RuntimeError("private")
        if targets == {"sensor.selected_gas"}:
            return
        assert targets == {"sensor.home_graph"}
        start.set()
        await release.wait()
        for key in fields:
            hass.states.async_set(
                f"sensor.{key}_graph", "graph",
                {"graph": [{"day": "20250202", "ele": 2, "v_ele": 1}]},
            )

    gas = SimpleNamespace(
        disabled_by=None, platform="hangzhou_ranqi",
        unique_id="test_daily_usage", entity_id="sensor.selected_gas",
    )
    entities = [SimpleNamespace(**{**vars(gas), "disabled_by": "user", "entity_id": "sensor.off"}), gas]
    registry = accounts.er.async_get(hass)
    # Both meters are on the same account. A single sensor is enough to
    # request the refresh. No provider objects are installed in hass.data.
    entry = SimpleNamespace(config_entry_id="account")
    original_get = type(registry).async_get

    def lookup(reg, entity_id):
        if entity_id in ("sensor.home_graph", "sensor.ev_graph"):
            return entry
        return original_get(reg, entity_id)

    with (
        patch.object(accounts, "grid_meters", return_value=fields),
        patch.object(accounts, "gas_entries", return_value={"example": "示例"}),
        patch.object(accounts.er, "async_entries_for_config_entry", return_value=entities),
        patch.object(type(registry), "async_get", lookup),
        patch.object(type(hass.services), "async_call", request),
    ):
        await ledger.update(
            account=("meters", {"power": "home", "charger": "ev"}, ledger.data["rev"])
        )
        await ledger.update()
        assert not requests
        job = asyncio.create_task(ledger.manual_refresh())
        await asyncio.wait_for(start.wait(), 2)
        await asyncio.wait_for(ledger.update(), 2)
        try:
            await ledger.manual_refresh()
        except ValueError:
            pass
        else:
            raise AssertionError("Duplicate request during refresh")
        release.set()
        result = await job
        sources = result["refresh"]["sources"]
        assert sources["power"]["last"] == sources["charger"]["last"] == "2025-02-02"
        assert sources["gas"]["status"] == "failed" and "private" not in str(result)
        assert sources["power"]["status"] == "entity"
        assert sources["power"]["advanced"] and sources["charger"]["advanced"]
        assert result["calendar"]["2025-02-02"]["power"]["qty"] == 2
        try:
            await ledger.manual_refresh()
        except ValueError as err:
            assert "秒" in str(err)
        else:
            raise AssertionError("Repeated refresh inside cooldown")
        assert len(requests) == 2 and {"sensor.selected_gas"} in requests
        ledger.next_manual = 0
        fail.clear()
        requests.clear()
        ledger.data["accounts"]["water"] = "example"
        result = await ledger.manual_refresh()
        sources = result["refresh"]["sources"]
        assert sources["water"]["status"] == "registered"
        assert sources["gas"]["status"] == sources["power"]["status"] == "entity"
        assert not sources["power"]["advanced"]
        assert len(requests) == 2 and {"sensor.home_graph"} in requests

        # A stalled provider must not hide another provider's update or discard a day.
        ledger.next_manual = 0
        release.clear()
        with patch.object(accounts, "REFRESH_TIMEOUT", 0.05):
            result = await ledger.manual_refresh()
        sources = result["refresh"]["sources"]
        assert sources["charger"]["status"] == "timeout"
        assert sources["gas"]["status"] == "entity"
        assert result["calendar"]["2025-02-02"]["power"]["qty"] == 2
        assert not ledger.manual_lock.locked()

        ledger.next_manual = 0
        release.set()
        fail.add("sensor.home_graph")
        result = await ledger.manual_refresh()
        assert result["refresh"]["sources"]["power"]["status"] == "failed"
        assert result["calendar"]["2025-02-02"]["power"]["qty"] == 2

        # A removed entry must not redirect a refresh to a different account.
        entities.clear()
        requests.clear()
        ledger.next_manual = 0
        result = await ledger.manual_refresh()
        assert result["refresh"]["sources"]["gas"]["status"] == "unavailable"
        assert requests == [{"sensor.home_graph"}]
    print("Public entity refresh, concurrent reads, partial failure and cooldown OK")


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


async def check_viewer_access(hass, entry_id):
    """Use the installed handlers and options flow with users local to this test HA."""
    from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
    from custom_components.hz_living import GAS_CHANGED, WATER_CHANGED

    async def client(name, group):
        user = await hass.auth.async_create_user(name, group_ids=[group])
        return SimpleNamespace(
            user=user, hass=hass, subscriptions={}, send_message=Mock(), send_result=Mock(),
            send_error=Mock(), async_create_task=hass.async_create_task,
        )

    admin = await client("Test administrator", GROUP_ID_ADMIN)
    viewer = await client("Test viewer", GROUP_ID_USER)
    other = await client("Other household member", GROUP_ID_USER)
    assert admin.user.is_admin and not viewer.user.is_admin and not other.user.is_admin
    registry = hass.data["websocket_api"]

    def dispatch(connection, action, msg_id, **fields):
        command = "hz_living/" + action
        handler, _ = registry[command]
        handler(hass, connection, {"type": command, "id": msg_id, **fields})

    def denied(connection, action, **fields):
        before = connection.send_result.call_count
        try:
            dispatch(connection, action, 99, **fields)
        except Unauthorized:
            assert connection.send_result.call_count == before
            assert 99 not in connection.subscriptions
        else:
            raise AssertionError(f"Unauthorized {action} was accepted")

    async def set_viewers(ids):
        options = hass.config_entries.options
        menu = await options.async_init(entry_id, context={"user_id": admin.user.id})
        assert "viewers" in menu["menu_options"]
        step = await options.async_configure(menu["flow_id"], {"next_step_id": "viewers"})
        assert step["type"] == "form" and step["step_id"] == "viewers"
        done = await options.async_configure(step["flow_id"], {"viewers": ids})
        assert done["type"] == "create_entry", done.get("errors")
        await hass.async_block_till_done()

    def check_panel(require_admin):
        assert hass.data[frontend.DATA_PANELS]["hz-living"].require_admin is require_admin
        get_panels, _ = registry["get_panels"]
        get_panels(hass, viewer, {"id": 1, "type": "get_panels"})
        panels = viewer.send_message.call_args.args[0]["result"]
        assert ("hz-living" in panels) == (not require_admin)
        viewer.send_message.reset_mock()

    check_panel(True)
    denied(viewer, "ledger")
    denied(viewer, "subscribe_gas")
    await set_viewers([viewer.user.id])
    check_panel(False)
    denied(other, "ledger")
    denied(other, "subscribe_gas")
    current = hass.data["hz_living"].snapshot["today"][:7]
    dispatch(viewer, "ledger", 2)
    viewer.send_result.assert_called_once()
    readonly = viewer.send_result.call_args.args[1]
    assert readonly["read_only"] is True and readonly["today"][:7] == current
    assert readonly["months"][current]["water"]["total"] == 15.32
    assert "calendar" in readonly
    assert not {
        "accounts", "bindings", "entry_id", "rev", "manual", "daily", "balance"
    }.intersection(readonly)
    denied(viewer, "ledger", change={
        "action": "remove", "month": current, "kind": "water", "rev": hass.data["hz_living"].data["rev"]
    })
    denied(viewer, "refresh")
    denied(viewer, "water_history")
    dispatch(viewer, "subscribe_gas", 3)
    assert 3 in viewer.subscriptions
    async_dispatcher_send(hass, WATER_CHANGED)
    await hass.async_block_till_done()
    assert viewer.send_message.call_args.args[0]["event"] == {"kind": "water"}
    viewer.send_message.reset_mock()

    await set_viewers([])
    denied(viewer, "ledger")
    denied(viewer, "subscribe_gas")
    async_dispatcher_send(hass, GAS_CHANGED)
    async_dispatcher_send(hass, WATER_CHANGED)
    await hass.async_block_till_done()
    events = [call.args[0]["event"] for call in viewer.send_message.call_args_list]
    assert events in ([], [{"kind": "access"}]), events
    if 3 in viewer.subscriptions:
        viewer.subscriptions.pop(3)()
    check_panel(True)
    dispatch(admin, "ledger", 4)
    await hass.async_block_till_done()
    admin.send_error.assert_not_called()
    admin.send_result.assert_called_once()
    private = admin.send_result.call_args.args[1]
    assert private["entry_id"] == entry_id and private["subtotal"] == 15.32
    assert "rev" in private and not private.get("read_only")
    print("Default deny, viewer options, scoped reads, admin controls and revocation OK")


async def check_water_transport(hass):
    """Exercise HTTP request and error handling without touching the service."""
    import json
    from contextlib import asynccontextmanager
    from custom_components.hz_living import water_api

    client = water_api.WaterAPI(hass)
    reply = SimpleNamespace(status=200, json=AsyncMock())
    calls = []

    @asynccontextmanager
    async def request(method, url, **kwargs):
        assert url.startswith("https://wt.hzwgc.com/") and "?" not in url
        assert kwargs["allow_redirects"] is False and kwargs["timeout"].total == 12
        body = kwargs["params" if method == "GET" else "data"]
        calls.append((method, json.loads(body["requestPara"])))
        yield reply

    with patch.object(water_api, "async_get_clientsession", return_value=SimpleNamespace(request=request)):
        reply.json.return_value = {"status": 0, "data": {}}
        await client.request("sms", {"mobile": "13000000001", "type": 2})
        assert calls[0][0] == "GET" and calls[0][1]["token"] is None
        reply.json.return_value = {"status": "0", "data": [{"meterNumber": "00000042"}]}
        try:
            await client.readings("fake", "00000043")
        except water_api.WaterError as err:
            assert err.code == "mismatch"
        else:
            raise AssertionError("Unbound meter was accepted")
        assert len(calls) == 2 and calls[1][0] == "POST" and calls[1][1]["token"] == "fake"
        for status, payload, expected in (
            (302, {}, "service"), (401, {}, "expired"), (403, {}, "blocked"),
            (429, {}, "rate_limit"), (503, {}, "server"), (200, [], "invalid_data"),
            (200, {"status": 11}, "expired"),
            (200, {"status": 1, "message": "fake private information"}, "service"),
        ):
            reply.status, reply.json.return_value = status, payload
            try:
                await client.request("bills", {}, token="fake")
            except water_api.WaterError as err:
                assert str(err) == expected
            else:
                raise AssertionError("Provider error was ignored")
        assert sum(method == "GET" for method, _ in calls) == 1
    print("Water HTTP errors, redirects, session expiry and unbound account OK")

    from datetime import date
    today = date(2026, 3, 27)
    rows = [{"copy_date": "2026-03-01", "water": .3, "meter_num": 3.6},
            {"copy_date": "2026-03-26", "water": .12, "meter_num": 7.1}]
    with patch.object(client, "request", new_callable=AsyncMock) as read:
        read.return_value = {"code": 0, "content": rows}
        result = await client.daily_usage("fake", "00000042", today)
        assert result == ({"2026-03-01": .3, "2026-03-26": .12},
                          {"2026-03-01": 3.6, "2026-03-26": 7.1})
        fields = read.call_args.args[1]
        assert fields["startDate"] == "2026-03-01" and fields["pageSize"] >= 27
        read.reset_mock()
        read.side_effect = [{"code": 1}, {"code": 0, "content": rows[1:]}]
        assert await client.daily_usage("fake", "00000042", today) == (
            {"2026-03-26": .12}, {"2026-03-26": 7.1}
        )
        assert read.call_count == 2 and read.call_args.args[1]["startDate"] == "2026-03-20"
        read.reset_mock()
        read.side_effect = water_api.WaterError("rate_limit")
        assert await client.daily_usage("fake", "00000042", date(2026, 4, 2)) == ({}, {})
        assert read.call_count == 1 and read.call_args.args[1]["startDate"] == "2026-03-26"
    print("Water billing month, short reporting window and fallback OK")


async def check_water_history(hass):
    """Backfill only closed months, including leap day. Existing days win."""
    from datetime import datetime
    from custom_components.hz_living import water_api

    account = "00000042"
    full = {f"2024-01-{n:02}": 0 for n in range(1, 32)}
    known = {**full, "2024-03-01": .5}
    data = {"accounts": {"water": account}, "water_days": {account: known},
            "water_counters": {account: full}}
    ledger = SimpleNamespace(hass=hass, data=data, closing=False, update=AsyncMock())
    sync = water_api.WaterSync(ledger)
    sync.account, sync._token, sync.state = account, "fake", "ready"
    bound = [{"meterNumber": account}]
    march = {"code": 0, "content": [
        {"copy_date": "2024-03-01", "water": .6},
        {"copy_date": "2024-03-02", "water": 0, "meter_num": 12},
        {"copy_date": "2024-03-03", "water": None, "meter_num": 12.7},
    ]}
    feb = {"code": 0, "content": [{"copy_date": "2024-02-29", "water": .25}]}
    with (
        patch.object(water_api, "datetime") as clock,
        patch.object(water_api, "asyncio") as tasks,
        patch.object(sync.api, "request", new_callable=AsyncMock) as request,
    ):
        clock.now.return_value = datetime(2024, 4, 5)
        tasks.sleep = AsyncMock()
        request.side_effect = [bound, march, feb]
        result = await sync.history()
        assert result == {"added": 2, "months": 2, "missing": 57, "partial": False}, result
        assert sync.state == "ready"
        assert [call.args[0] for call in request.await_args_list] == ["accounts", "daily", "daily"]
        for call, start, end in zip(request.await_args_list[1:],
                                    ["2024-03-01", "2024-02-01"], ["2024-03-31", "2024-02-29"]):
            assert call.args[1] == {"pageNum": 1, "pageSize": 31, "startDate": start,
                                    "endDate": end, "cardNo": account}
        ledger.update.assert_awaited_once_with(water_batch=(
            account, [], {"2024-03-02": 0, "2024-02-29": .25},
            {"2024-03-02": 12, "2024-03-03": 12.7},
        ))
        try:
            await sync.history()
        except water_api.WaterError as err:
            assert err.code == "rate_limit"
        else:
            raise AssertionError("Repeated backfill was accepted")
        sync.next_history = 0
        request.side_effect = [bound, march, water_api.WaterError("network")]
        result = await sync.history()
        assert result == {"added": 1, "months": 1, "missing": 58, "partial": True}, result
        ledger.update.reset_mock()
        for response, code in [
            ([[]], "mismatch"), ([bound, water_api.WaterError("expired")], "expired"),
            ([bound, {"code": 0, "content": [{"copy_date": "2024-03-01",
                                             "water": 0, "cardNo": "00000022"}]}], "mismatch"),
        ]:
            sync.next_history = 0
            request.side_effect = response
            try:
                await sync.history()
            except water_api.WaterError as err:
                assert err.code == code
            else:
                raise AssertionError("Invalid backfill request succeeded")
        ledger.update.assert_not_awaited()
    print("Hangshui history, partial results, existing days, nulls and account isolation OK")


async def check_water_push(hass, ledger):
    """A login is interactive. Only the returned session survives, in a private store."""
    from custom_components.hz_living.water_api import WaterError, WaterAPI, WaterSync
    from datetime import datetime
    from zoneinfo import ZoneInfo

    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    account = "00000042"
    await ledger.update(account=("water", account, ledger.data["rev"]))
    manager = hass.config_entries
    options = manager.options
    rows = [{"costDate": "2025-10-02", "payablePrincipal": "19.64", "consumedVolume": 6,
             "payStatus": "已销帐", "paymentDate": "2025-11-04"},
            {"costDate": "2025-12-04", "payablePrincipal": "0.00", "consumedVolume": 0}]
    yesterday = (today - __import__("datetime").timedelta(days=1)).isoformat()
    updates = []
    sub, _ = hass.data["websocket_api"]["hz_living/subscribe_gas"]
    connection = SimpleNamespace(
        user=SimpleNamespace(is_admin=True), subscriptions={}, send_result=Mock(),
        send_message=updates.append,
    )
    sub(hass, connection, {"id": 42, "type": "hz_living/subscribe_gas"})
    assert "hz_living/water_sync" not in hass.data["websocket_api"]
    result = await options.async_init(ledger.entry_id)
    form = await options.async_configure(result["flow_id"], {"next_step_id": "water_login"})
    assert form["step_id"] == "water_login"
    calls = []
    expired = False
    async def request(self, route, fields, *, token=None):
        calls.append(route)
        if route == "sms":
            assert fields["type"] == 2 and token is None
            return {}
        if route == "login":
            assert token is None and fields["password"] != "fake-test-password"
            return {"userInfo": {"token": "test-session-value"}}
        assert token == "test-session-value"
        if expired:
            raise WaterError("expired")
        if route == "accounts":
            return [{"meterNumber": account}, {"meterNumber": "other"}]
        if route == "bills":
            assert fields["meterNumber"] == account
            return rows
        assert route == "daily" and fields["cardNo"] == account
        return {"code": 0, "content": [{"copy_date": yesterday, "water": "0.75", "meter_num": 9}]}

    with patch.object(WaterAPI, "request", request):
        assert not calls
        verify = await options.async_configure(form["flow_id"], {"phone": "13000000001"})
        assert verify["step_id"] == "water_verify", verify.get("errors")
        assert calls == ["sms"]
        result = await options.async_configure(
            verify["flow_id"], {"code": "123456", "password": "fake-test-password"}
        )
        assert result["type"] == "create_entry", result.get("errors")
        await hass.async_block_till_done()
        assert calls == ["sms", "login", "accounts", "bills", "daily"], calls
        snap = ledger.snapshot
        assert any(v["event"] == {"kind": "water"} for v in updates)
        assert snap["water_latest"] == "2025-12" and snap["water_received"]
        assert snap["water_state"] == "ready"
        assert snap["months"]["2025-10"]["water"] == {
            "status": "paid", "total": 19.64, "source": "water_bill", "qty": 6,
            "day": "2025-11-04",
        }
        assert "water" not in snap["months"].get("2025-11", {})
        assert snap["calendar"][yesterday]["water"] == {
            "qty": .75, "source": "estimate", "total": 2.18, "water_rate": 2.9
        }
        assert snap["months"]["2025-12"]["water"]["total"] == 0
        stored = await ledger.disk.async_load()
        assert stored["water_cache"][account]["2025-10"]["total"] == 19.64
        assert stored["water_counters"][account][yesterday] == 9
        for value in ("fake-test-password", "test-session-value", "13000000001"):
            assert value not in str(snap) and value not in str(stored)
            assert value not in str(manager.async_get_entry(ledger.entry_id).options)
        assert account not in str(snap)
        restored = WaterSync(ledger)
        await restored.restore()
        assert restored.state == "ready" and restored.account == account
        assert await restored.refresh()
        assert calls.count("sms") == calls.count("login") == 1
        rows[0]["payablePrincipal"] = "20.50"
        result = await ledger.manual_refresh()
        assert result["refresh"]["sources"]["water"]["status"] == "water_bill"
        assert result["months"]["2025-10"]["water"]["total"] == 20.5
        n = len(calls)
        try:
            await ledger.manual_refresh()
        except ValueError as err:
            assert "秒后再刷新" in str(err)
        else:
            raise AssertionError("Refreshing a water-only account bypassed the cooldown")
        assert n == len(calls)
        edit = {"action": "save", "month": "2025-10", "kind": "water", "status": "paid",
                "total": "21.00", "rev": ledger.data["rev"]}
        await ledger.update(change=edit)
        await ledger.water.refresh()
        assert ledger.snapshot["months"]["2025-10"]["water"]["total"] == 21
        await ledger.update(change=dict(edit, action="remove", rev=ledger.data["rev"]))
        assert ledger.snapshot["months"]["2025-10"]["water"]["total"] == 20.50
        expired = True
        await ledger.water.refresh()
        assert ledger.snapshot["water_state"] == "expired"
        assert ledger.snapshot["months"]["2025-10"]["water"]["total"] == 20.50
        restored = WaterSync(ledger)
        await restored.restore()
        assert restored.state == "expired" and not await restored.refresh()
        n = len(calls)
        await ledger.water.refresh()
        assert len(calls) == n and calls.count("sms") == 1 and calls.count("login") == 1
        await ledger.water.disconnect(account)
        assert ledger.snapshot["water_state"] == "unlinked"
        assert ledger.snapshot["water_latest"] == "2025-12"
        await ledger.update(account=("water", "00000043", ledger.data["rev"]))
        assert ledger.snapshot["water_latest"] is None and ledger.snapshot["water_received"] is None
        assert "water" not in ledger.snapshot["months"].get("2025-10", {})
        assert "water" not in ledger.snapshot["calendar"].get(yesterday, {})
    connection.subscriptions.pop(42)()
    print("Direct Hangshui login, daily usage, statements, manual override, expiry and disconnect OK")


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
    await check_gas_push(hass, ledger)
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
    await check_viewer_access(hass, entry.entry_id)
    after = hass.data["hz_living"]
    await check_water_transport(hass)
    await check_water_history(hass)
    await check_water_push(hass, after)
    await check_meter_cache(hass, after)
    # Use a fresh in-memory ledger so the meter tests cannot seed refresh results.
    from custom_components.hz_living import Ledger

    fresh = Ledger(hass)
    fresh.data = {"manual": {}, "auto": {}, "bindings": {}, "rev": 0}
    fresh.disk = AsyncMock()
    await fresh.update()
    await check_refresh(hass, fresh)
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
