"""HA automations can use these known subtotals and coverage together."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from . import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        LivingSensor(hass.data[DOMAIN], *fields)
        for fields in [
            ("subtotal", "生活缴费 本月已知费用", "CNY", "mdi:calculator"),
            ("due", "生活缴费 登记待缴", "CNY", "mdi:receipt"),
            ("coverage", "生活缴费 本月已有金额项目数", "项", "mdi:counter"),
            ("gas", "生活缴费 本月燃气估算", "CNY", "mdi:fire"),
            ("water", "生活缴费 本月水费", "CNY", "mdi:water"),
            ("power", "生活缴费 本月家庭电费", "CNY", "mdi:home-lightning-bolt"),
            ("charger", "生活缴费 本月充电桩电费", "CNY", "mdi:ev-station"),
            ("electricity", "生活缴费 本月已知电费合计", "CNY", "mdi:lightning-bolt"),
        ]
    )


class LivingSensor(SensorEntity):
    _attr_should_poll = False

    def __init__(self, ledger, key, name, unit, icon):
        self.ledger = ledger
        self.key = key
        self._attr_name = name
        self._attr_unique_id = DOMAIN + "_" + key
        self._attr_suggested_object_id = self._attr_unique_id
        self._attr_native_unit_of_measurement = unit
        self._attr_icon = icon

    @property
    def native_value(self):
        data = self.ledger.snapshot
        if self.key == "gas":
            return data["gas"].get(data["today"][:7], {}).get("total")
        if self.key in ("power", "charger", "water"):
            return data["months"].get(data["today"][:7], {}).get(self.key, {}).get("total")
        return data[self.key]

    @callback
    def _refresh(self):
        self.async_write_ha_state()

    async def async_added_to_hass(self):
        self.async_on_remove(async_dispatcher_connect(self.hass, DOMAIN, self._refresh))
