"""Hangzhou private utility ledger and dashboard."""

import asyncio
from copy import deepcopy
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from .accounts import describe, gas_history, grid_values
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

DOMAIN = "hz_living"
URL = "/hz_living_static/panel.js"
PATH = "hz-living"
ZONE = ZoneInfo("Asia/Shanghai")
NAMES = {"water": "水费", "power": "家庭电费", "charger": "充电桩"}
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


class Ledger:
    def __init__(self, hass, entry_id=None):
        self.entry_id = entry_id
        self.closing = False
        self.hass = hass
        self.disk = Store(hass, 1, DOMAIN, private=True)
        self.lock = asyncio.Lock()
        self.snapshot = {}

    async def start(self):
        self.data = await self.disk.async_load() or {
            "manual": {},
            "auto": {},
            "bindings": {},
            "rev": 0,
        }
        await self.update()

    def read(self, key):
        state = self.hass.states.get(key)
        return state.state if state else None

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
            meter = selected.get(kind)
            if meter in meters:
                ids.update(meters[meter].values())
            elif meter and data.get(METER_KEYS[kind]) == meter:
                ids.update(data.get(GRID_KEYS[kind], {}).get("entity_ids", ()))
            if used.intersection(ids):
                raise DuplicateSourceError("家庭与充电桩不能共用电表或用量、费用实体")
            used.update(ids)

    async def update(self, now=None, change=None, *, account=None):
        async with self.lock:
            if self.closing:
                if change is None and account is None:
                    return self.snapshot
                raise ValueError("生活缴费正在重新加载，请刷新后再试")
            today = datetime.now(ZONE).date()
            data = deepcopy(self.data)
            if change is not None:
                self.edit(data, change, today)
            if account:
                kind, value, revision = account
                if revision != data["rev"]:
                    raise ValueError("账本已更新，请重新打开配置")
                selected = data.setdefault("accounts", {})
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
                    data[GRID_KEYS[kind]]["entity_ids"] = sorted(meters[meter].values())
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
            rows = await gas_history(self.hass, data, gas_id, today, warnings)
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
            snap = overview(data, rows, today, projections.get("power"), projections.get("charger"))
            snap["gas_panel"] = bool(
                gas_id and frontend.async_panel_exists(self.hass, "hangzhou-gas")
            )
            if data != self.data:
                await self.disk.async_save(data)
                self.data = data
            snap["active_sources"] = list(bindings) + list(projections)
            self.snapshot = dict(
                **snap, rev=data["rev"], warnings=warnings, accounts=labels, entry_id=self.entry_id
            )
            async_dispatcher_send(self.hass, DOMAIN)
            return self.snapshot


@websocket_api.websocket_command(
    {vol.Required("type"): DOMAIN + "/ledger", vol.Optional("change"): dict}
)
@websocket_api.require_admin
@websocket_api.async_response
async def handle(hass, connection, msg):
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


async def async_setup(hass, config):
    await hass.http.async_register_static_paths(
        [StaticPathConfig(URL, str(Path(__file__).with_name("panel.js")), False)]
    )
    websocket_api.async_register_command(hass, handle)
    return True


async def async_setup_entry(hass, entry):
    ledger = Ledger(hass, entry.entry_id)
    await ledger.start()
    hass.data[DOMAIN] = ledger
    entry.async_on_unload(async_track_time_interval(hass, ledger.update, timedelta(minutes=5)))
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PATH,
        webcomponent_name="hz-living-panel-v220",
        sidebar_title="生活缴费",
        sidebar_icon="mdi:receipt-text-outline",
        module_url=URL + "?v=2.2.0",
        require_admin=True,
    )
    await hass.config_entries.async_forward_entry_setups(entry, ["sensor"])
    return True


async def async_unload_entry(hass, entry):
    if not await hass.config_entries.async_unload_platforms(entry, ["sensor"]):
        return False
    ledger = hass.data[DOMAIN]
    ledger.closing = True
    # Drain in-flight saves before a new instance opens the same store.
    async with ledger.lock:
        frontend.async_remove_panel(hass, PATH)
        hass.data.pop(DOMAIN, None)
    return True
