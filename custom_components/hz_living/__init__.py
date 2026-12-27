"""Hangzhou private utility ledger and dashboard."""

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta
from math import ceil
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import callback
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from .accounts import (
    GAS_HISTORY_UPDATED,
    TOWNGAS,
    describe,
    gas_history,
    grid_values,
    meter_entity_ids,
    refresh_sources,
    selected_gas,
    towngas_history,
)
from .electricity import (
    GRID_KEYS,
    METER_KEYS,
    MODES,
    DuplicateSourceError,
    assign_meters,
    clear_snapshots,
    project_grid,
    update_grid,
)
from .ledger import (
    KINDS,
    bill,
    daily_date,
    daily_source,
    daily_value,
    month,
    overview,
    source_values,
)
from .water import import_yuhang_history, merge_water, water_months, yuhang_entry, yuhang_snapshot
from .water_api import WaterError, WaterSync

DOMAIN = "hz_living"
GAS_CHANGED = DOMAIN + "_gas_changed"
WATER_CHANGED = DOMAIN + "_water_changed"
ACCESS_CHANGED = DOMAIN + "_access_changed"
VIEW_FIELDS = (
    "today", "months", "calendar", "gas", "water_checks", "water_latest",
    "due", "subtotal", "coverage", "electricity", "power_mode", "charger_mode",
)
URL = "/hz_living_static/panel.js"
PATH = "hz-living"
ZONE = ZoneInfo("Asia/Shanghai")
NAMES = {"water": "水费", "power": "家庭电费", "charger": "充电桩"}
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
MANUAL_INTERVAL = 60


class Ledger:
    def __init__(self, hass, entry_id=None):
        self.entry_id = entry_id
        self.closing = False
        self.hass = hass
        self.disk = Store(hass, 1, DOMAIN, private=True)
        self.lock = asyncio.Lock()
        self.manual_lock = asyncio.Lock()
        self.next_manual = 0.0
        self.next_yuhang = 0.0
        self.snapshot = {}
        self.viewers = frozenset()
        self.water = WaterSync(self)

    async def load_store(self):
        self.data = await self.disk.async_load() or {
            "manual": {},
            "auto": {},
            "bindings": {},
            "rev": 0,
        }

    def read(self, key):
        state = self.hass.states.get(key)
        return state.state if state else None

    async def gas_updated(self, entry_id):
        """Read the committed history locally, even when the daily sensor is offline."""
        if not self.closing and entry_id == selected_gas(self.hass, self.data):
            await self.update()

    def edit(self, data, change, today):
        if change["rev"] != data["rev"]:
            raise ValueError("账本已被修改，请刷新后再试")
        kind = change["kind"]
        if kind not in KINDS:
            raise ValueError("项目有误")
        action = change["action"]
        if action == "rate" and kind in GRID_KEYS:
            if change["mode"] not in MODES:
                raise ValueError("电价模式无效")
            data[kind + "_mode"] = change["mode"]
        elif action in ("day_save", "day_remove"):
            key = daily_date(change["date"], today) + "/" + kind
            daily = data.setdefault("daily", {})
            if action == "day_save":
                daily[key] = daily_value(change["total"], change.get("qty"), "manual")
            else:
                daily.pop(key, None)
        elif action == "bind" and kind != "gas":
            config = {}
            for field in ("period", "total", "qty", "daily_total", "daily_date", "daily_qty"):
                entity = change.get(field)
                if not entity:
                    continue
                if (
                    not isinstance(entity, str)
                    or not entity.startswith(("sensor.", "input_number.", "input_datetime."))
                    or not self.hass.states.get(entity)
                ):
                    raise ValueError("请从现有 HA 实体中选择")
                from homeassistant.helpers import entity_registry as er

                reg = er.async_get(self.hass).async_get(entity)
                if reg and reg.platform == DOMAIN:
                    raise ValueError("不能引用生活缴费自身的实体")
                config[field] = entity
            if any(k.startswith("daily_") for k in config) and not (
                "daily_total" in config and "daily_date" in config
            ):
                raise ValueError("日费用和对应日期需要同时选择")
            if config and not (
                config.get("qty") or config.get("total") or config.get("daily_total")
            ):
                raise ValueError("请指定金额或用量实体")
            if config == data["bindings"].get(kind, {}):
                return
            if kind in GRID_KEYS:
                data.pop(METER_KEYS[kind], None)
                data.pop(GRID_KEYS[kind], None)
                data.setdefault("accounts", {})[kind] = None
            clear_snapshots(data, kind)
            if config:
                data["bindings"][kind] = config
            else:
                data["bindings"].pop(kind, None)
        else:
            key = month(change["month"]) + "/" + kind
            if change["action"] == "save":
                data["manual"][key] = bill(change, today)
            elif change["action"] == "remove":
                data["manual"].pop(key, None)
            else:
                raise ValueError("操作无效")
        data["rev"] += 1

    @staticmethod
    def check_sources(data, selected, meters):
        # Dates can be shared. Measured values must belong to just one bill.
        used = set()
        for kind in GRID_KEYS:
            fields = data["bindings"].get(kind, {})
            ids = {v for key, v in fields.items() if key not in ("daily_date", "period")}
            ids.update(meter_entity_ids(data, meters, kind, selected.get(kind)))
            if used.intersection(ids):
                raise DuplicateSourceError("家庭与充电桩不能共用电表或用量、费用实体")
            used.update(ids)

    def last_readings(self):
        # Manual calendar entries must never advance a provider's reading date.
        return {
            "gas": max(self.snapshot.get("days", {}), default=None),
            "water": self.snapshot.get("water_latest"),
            **{
                kind: max(self.data.get(key, {}).get("days", {}), default=None)
                for kind, key in GRID_KEYS.items()
            },
        }

    async def manual_refresh(self):
        """Fetch providers concurrently without blocking local ledger reads or edits."""
        if self.manual_lock.locked():
            raise ValueError("正在刷新，请稍候")
        async with self.manual_lock:
            if self.closing:
                raise ValueError("生活缴费正在重新加载")
            remaining = ceil(self.next_manual - monotonic())
            if remaining > 0:
                raise ValueError(f"请在 {remaining} 秒后再刷新")
            data = self.data
            _, gas_id, meters, selected = describe(self.hass, data)
            before = self.last_readings()
            status, water_queried = await asyncio.gather(
                refresh_sources(self.hass, data, gas_id, meters, selected),
                self.water.refresh(),
            )
            if water_queried or any(s not in ("manual", "registered", "local") for s in status.values()):
                self.next_manual = monotonic() + MANUAL_INTERVAL
            snap = await self.update()
            if self.closing:
                raise ValueError("生活缴费正在重新加载")
            if any(data.get(k) != self.data.get(k) for k in ("accounts", "bindings")):
                raise ValueError("刷新期间账号设置已更改，请重新读取账本")
            last = self.last_readings()
            if snap["gas_browser"] and status["gas"] in ("cached", "failed", "unavailable"):
                status["gas"] = "browser"
            state = snap["water_state"]
            if state != "unlinked":
                status["water"] = "water_bill" if state == "ready" else "water_" + state
            sources = {}
            for kind, state in status.items():
                day = last.get(kind)
                sources[kind] = {
                    "status": state,
                    "last": day,
                    "advanced": bool(day and day > (before.get(kind) or "")),
                }
            # Per-click feedback stays out of the persisted ledger and normal reads.
            return {
                **snap,
                "refresh": {"at": datetime.now(ZONE).strftime("%H:%M"), "sources": sources},
            }

    async def yuhang_history(self):
        """Use the bound provider's read client without copying its credentials."""
        if self.water.lock.locked() or monotonic() < self.next_yuhang:
            raise ValueError
        async with self.water.lock:
            entry = yuhang_entry(self.hass, self.data)
            coordinator = getattr(entry, "runtime_data", None)
            number = self.data.get("accounts", {}).get("water")
            if (self.closing or self.water.account or not number
                    or getattr(coordinator, "account", None) != number
                    or not getattr(coordinator, "last_update_success", False)):
                raise ValueError
            self.next_yuhang = monotonic() + MANUAL_INTERVAL
            api = coordinator.api
            if not any(row["account"] == number for row in await api.accounts()):
                raise ValueError
            response = await api._read("/mobile/buss/getWaterBill", {"hh": number})
            return await self.update(yuhang_batch=(coordinator, number, response.get("items")))

    async def update(self, now=None, change=None, *, account=None, water_batch=None, yuhang_batch=None):
        async with self.lock:
            if self.closing:
                if change is None and account is None and water_batch is None and yuhang_batch is None:
                    return self.snapshot
                raise ValueError("生活缴费正在重新加载，请刷新后再试")
            today = datetime.now(ZONE).date()
            data = deepcopy(self.data)
            receipt = None
            if water_batch is not None:
                number, bills, usage, counters = water_batch
                if not number or number != data.get("accounts", {}).get("water"):
                    raise ValueError("水费户号已变更")
                if bills:
                    receipt = merge_water(data, number, bills, today)
                if usage:
                    data.setdefault("water_days", {}).setdefault(number, {}).update(usage)
                if counters:
                    data.setdefault("water_counters", {}).setdefault(number, {}).update(counters)
                data.setdefault("water_received", {})[number] = datetime.now(ZONE).isoformat(
                    timespec="seconds"
                )
            if change is not None:
                self.edit(data, change, today)
            if account:
                kind, value, revision = account
                if revision != data["rev"]:
                    raise ValueError("账本已更新，请重新打开配置")
                selected = data.setdefault("accounts", {})
                if kind == "water" and self.water.lock.locked():
                    raise ValueError("正在核对水费，请稍后再修改户号")
                if kind == "meters":
                    assign_meters(data, value)
                elif value:
                    selected[kind] = value
                else:
                    selected.pop(kind, None)
                data["rev"] += 1
            labels, gas_id, meters, selected = describe(self.hass, data)
            warnings = []
            bindings = data["bindings"]
            projections = {}
            try:
                self.check_sources(data, selected, meters)
            except DuplicateSourceError:
                if (change and change["action"] == "bind" and change["kind"] in GRID_KEYS) or (
                    account and account[0] == "meters"
                ):
                    raise
                # A sensor can become identifiable only after the provider reloads.
                # Keep the explicit binding and pause the overlapping grid projection.
                for kind in GRID_KEYS:
                    if selected[kind]:
                        selected[kind] = None
                        labels[kind] = "电表重复，已暂停"
                warnings.append("家庭和充电桩数据源重复，请重新分配电表")
            for kind, meter in selected.items():
                if kind in bindings:
                    continue
                name, saved = NAMES[kind], data.get(METER_KEYS[kind])
                if meter in meters:
                    if saved != meter:
                        data.pop(GRID_KEYS[kind], None)
                        data[METER_KEYS[kind]] = meter
                    clear_snapshots(data, kind)
                    values = grid_values(self.hass, meters[meter], meter)
                    update_grid(data, values, today, kind)
                    data[GRID_KEYS[kind]]["entity_ids"] = sorted(
                        meter_entity_ids(data, meters, kind, meter)
                    )
                    if not values.get("recent_30_daily_ele_list") and not values.get(
                        "daily_bill_list"
                    ):
                        warnings.append(name + "日用量暂未同步，显示已有记录")
                elif saved and saved == meter:
                    warnings.append(name + "电表暂不可用，显示上次快照")
                else:
                    continue
                projections[kind] = project_grid(data, kind)
            if "water" in bindings:
                labels["water"] += " · 已选实体"
            entry = self.hass.config_entries.async_get_entry(gas_id) if gas_id else None
            town = None
            if entry and entry.domain == TOWNGAS:
                rows, gas_browser = [], False
                town = towngas_history(self.hass, data, gas_id, today, warnings)
            else:
                rows, gas_browser = await gas_history(self.hass, data, gas_id, today, warnings)
            for kind, binding in bindings.items():
                name = NAMES[kind]
                if "daily_total" in binding:
                    try:
                        day, daily = daily_source(binding, self.read, today)
                        data.setdefault("entity_days", {})[day + "/" + kind] = daily
                    except ValueError:
                        warnings.append(name + "日金额或日期暂不可用，保留已有记录")
                if "qty" not in binding and "total" not in binding:
                    continue
                try:
                    period, item = source_values(binding, self.read, today)
                    key = period + "/" + kind
                    if any(item[x] is None and x in binding for x in ("total", "qty")):
                        warnings.append(name + "实体暂缺，保留已有数据")
                        for field in ("qty", "total"):
                            if item[field] is None:
                                item[field] = data["auto"].get(key, {}).get(field)
                    if item["qty"] is not None or item["total"] is not None:
                        data["auto"][key] = item
                except ValueError:
                    warnings.append(name + "金额、用量或账期异常，请检查实体")
            number = data.get("accounts", {}).get("water")
            yuhang = None if self.water.account else yuhang_snapshot(self.hass, data, today)
            if yuhang_batch is not None:
                coordinator, original, items = yuhang_batch
                entry = yuhang_entry(self.hass, data)
                if (not yuhang or original != number
                        or getattr(entry, "runtime_data", None) is not coordinator):
                    raise ValueError
                receipt = import_yuhang_history(data, number, items, today)
            ledger_data = data
            if yuhang:
                labels["water"] += " · 余杭水务"
                ledger_data = dict(data, water_cache=data.get("yuhang", {}),
                                   water_days={}, water_counters={})
            water = water_months(ledger_data)
            snap = overview(
                ledger_data, rows, today, projections.get("power"), projections.get("charger"), water,
                towngas=town,
            )
            water_days = data.get("water_days", {}).get(number, {})
            snap["water_latest"] = max(water, default=None)
            snap["water_state"] = self.water.state if self.water.account == number else "unlinked"
            snap["water_received"] = data.get("water_received", {}).get(number)
            snap["yuhang_water"] = bool(yuhang)
            if yuhang:
                snap["water_received"] = None
                snap.update(yuhang)
            water_changed = (
                self.snapshot.get("water_received") != snap["water_received"]
                or self.snapshot.get("water_state", "unlinked") != snap["water_state"]
                or water_days != self.data.get("water_days", {}).get(number, {})
                or self.snapshot.get("water_checks", {}) != snap["water_checks"]
                or (receipt and (receipt["added"] or receipt["updated"]))
            )
            snap["towngas"] = town is not None
            snap["gas_panel"] = bool(
                gas_id and town is None and frontend.async_panel_exists(self.hass, "hangzhou-gas")
            )
            if data != self.data:
                await self.disk.async_save(data)
                self.data = data
            if account and account[0] == "water" and self.water.account and self.water.account != number:
                await self.water.clear()
            snap["active_sources"] = list(bindings) + list(projections)
            snap["gas_browser"] = gas_browser
            # Compare actual days, not just the maximum date. Zero usage and
            # filling a gap can affect the calendar without moving the cutoff.
            gas_changed = self.snapshot.get("days", {}) != snap["days"]
            self.snapshot = dict(
                **snap, rev=data["rev"], warnings=warnings, accounts=labels, entry_id=self.entry_id
            )
            async_dispatcher_send(self.hass, DOMAIN)
            if gas_changed:
                async_dispatcher_send(self.hass, GAS_CHANGED)
            if water_changed:
                async_dispatcher_send(self.hass, WATER_CHANGED)
            return receipt if receipt is not None else self.snapshot


@callback
def can_read(hass, user):
    """HA authenticates the connection. Never accept a user ID from the panel."""
    if user is None:
        return False
    if user.is_admin:
        return True
    ledger = hass.data.get(DOMAIN)
    return bool(
        ledger and not ledger.closing and ledger.viewers
        and user.is_active and not user.system_generated and user.id in ledger.viewers
    )


@websocket_api.websocket_command(
    {vol.Required("type"): DOMAIN + "/ledger", vol.Optional("change"): dict}
)
@callback
def handle(hass, connection, msg):
    if not can_read(hass, connection.user):
        raise Unauthorized
    if connection.user.is_admin:
        handle_admin(hass, connection, msg)
        return
    if "change" in msg:
        raise Unauthorized
    # Reading never queries a supplier or writes a snapshot. Keep accounts,
    # configuration, balances and entity bindings out of shared responses.
    snap = hass.data[DOMAIN].snapshot
    view = {key: snap[key] for key in VIEW_FIELDS}
    connection.send_result(msg["id"], {**view, "read_only": True})


@websocket_api.require_admin
@websocket_api.async_response
async def handle_admin(hass, connection, msg):
    ledger = hass.data.get(DOMAIN)
    if ledger is None:
        connection.send_error(msg["id"], "not_ready", "生活缴费正在启动")
        return
    try:
        result = await ledger.update(change=msg.get("change"))
    except (KeyError, TypeError, ValueError) as err:
        connection.send_error(
            msg["id"], "invalid_update", str(err) if isinstance(err, ValueError) else "请检查输入"
        )
        return
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/refresh"})
@websocket_api.require_admin
@websocket_api.async_response
async def handle_refresh(hass, connection, msg):
    ledger = hass.data.get(DOMAIN)
    if ledger is None:
        connection.send_error(msg["id"], "not_ready", "生活缴费正在启动")
        return
    try:
        result = await ledger.manual_refresh()
    except ValueError as err:
        connection.send_error(msg["id"], "refresh_failed", str(err))
        return
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/water_history"})
@websocket_api.require_admin
@websocket_api.async_response
async def handle_water_history(hass, connection, msg):
    """Only the registered account can be queried. The browser supplies no data."""
    ledger = hass.data.get(DOMAIN)
    if ledger is None:
        connection.send_error(msg["id"], "not_ready", "生活缴费正在启动")
        return
    if ledger.snapshot.get("yuhang_water"):
        try:
            result = await ledger.yuhang_history()
        except Exception:
            # Do not expose provider exceptions, credentials or customer data.
            connection.send_error(msg["id"], "water_history_failed", "余杭水务补查失败，请检查登录状态并稍后重试")
            return
        connection.send_result(msg["id"], result)
        return
    try:
        result = await ledger.water.history()
    except WaterError as err:
        message = {
            "busy": "已有杭水查询正在进行",
            "rate_limit": "查询过于频繁，请稍后再试",
            "expired": "杭水登录已过期",
            "unlinked": "请先登录杭水",
            "mismatch": "杭水账号与当前户号不符",
        }.get(err.code, "杭水历史读数暂不可用，请稍后再试")
        connection.send_error(msg["id"], "water_" + err.code, message)
        return
    connection.send_result(msg["id"], result)


@websocket_api.websocket_command({vol.Required("type"): DOMAIN + "/subscribe_gas"})
@callback
def subscribe_gas(hass, connection, msg):
    """Notify open panels to read the new ledger without broadcasting account data."""
    if not can_read(hass, connection.user):
        raise Unauthorized
    subscription = msg["id"]

    @callback
    def notify():
        if can_read(hass, connection.user):
            connection.send_message(websocket_api.event_message(subscription, {}))

    @callback
    def notify_water():
        if can_read(hass, connection.user):
            connection.send_message(websocket_api.event_message(subscription, {"kind": "water"}))

    @callback
    def notify_access():
        if not can_read(hass, connection.user):
            connection.send_message(websocket_api.event_message(subscription, {"kind": "access"}))

    stop_gas = async_dispatcher_connect(hass, GAS_CHANGED, notify)
    stop_water = async_dispatcher_connect(hass, WATER_CHANGED, notify_water)
    stop_access = async_dispatcher_connect(hass, ACCESS_CHANGED, notify_access)

    @callback
    def unsubscribe():
        stop_gas()
        stop_water()
        stop_access()

    connection.subscriptions[subscription] = unsubscribe
    connection.send_result(subscription)


async def async_setup(hass, config):
    await hass.http.async_register_static_paths(
        [StaticPathConfig(URL, str(Path(__file__).with_name("panel.js")), False)]
    )
    websocket_api.async_register_command(hass, handle)
    websocket_api.async_register_command(hass, handle_refresh)
    websocket_api.async_register_command(hass, handle_water_history)
    websocket_api.async_register_command(hass, subscribe_gas)
    return True


async def register_panel(hass, shared):
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PATH,
        webcomponent_name="hz-living-panel-v230b9",
        sidebar_title="生活缴费",
        sidebar_icon="mdi:receipt-text-outline",
        module_url=URL + "?v=2.3.0b9",
        require_admin=not shared,
    )


async def update_viewers(hass, entry):
    """Apply changes without reloading utility providers or their sessions."""
    ledger = hass.data.get(DOMAIN)
    if not ledger or ledger.closing or ledger.entry_id != entry.entry_id:
        return
    before = ledger.viewers
    ledger.viewers = frozenset(entry.options.get("viewers", ()))
    if before - ledger.viewers:
        async_dispatcher_send(hass, ACCESS_CHANGED)
    if bool(before) != bool(ledger.viewers):
        frontend.async_remove_panel(hass, PATH)
        await register_panel(hass, bool(ledger.viewers))


async def async_setup_entry(hass, entry):
    ledger = Ledger(hass, entry.entry_id)
    await ledger.load_store()
    await ledger.water.restore()
    # Subscribe before the first history read so an import during startup
    # queues behind the same ledger lock, instead of waiting for the timer.
    entry.async_on_unload(async_dispatcher_connect(hass, GAS_HISTORY_UPDATED, ledger.gas_updated))
    await ledger.update()
    ledger.viewers = frozenset(entry.options.get("viewers", ()))
    hass.data[DOMAIN] = ledger
    entry.async_on_unload(entry.add_update_listener(update_viewers))
    entry.async_on_unload(async_track_time_interval(hass, ledger.update, timedelta(minutes=5)))
    entry.async_on_unload(
        async_track_time_interval(hass, ledger.water.refresh, timedelta(hours=12))
    )
    if ledger.water.account:
        entry.async_create_background_task(hass, ledger.water.refresh(), "核对杭水账单")
    await register_panel(hass, bool(ledger.viewers))
    await hass.config_entries.async_forward_entry_setups(entry, ["sensor"])
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, ["sensor"]):
        return False
    ledger = hass.data[DOMAIN]
    ledger.closing = True
    # Drain in-flight saves before a new instance opens the same store.
    async with ledger.manual_lock, ledger.water.lock, ledger.lock:
        frontend.async_remove_panel(hass, PATH)
        hass.data.pop(DOMAIN, None)
    return True


async def async_remove_entry(hass, entry):
    """Forget portal authorization when the integration is removed."""
    await Store(hass, 1, "hz_living.water_session", private=True).async_remove()
