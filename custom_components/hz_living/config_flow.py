"""HA-native provider setup. Forward credentials only to the provider's config flow."""

import re
from contextlib import suppress

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResultType, UnknownFlow, UnknownHandler
from homeassistant.helpers.selector import selector
from homeassistant.loader import async_get_custom_components

from . import DOMAIN
from .accounts import GAS, POWER, current_meters, gas_entries, grid_meters, masked
from .electricity import DuplicateSourceError


class LivingFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return AccountFlow()

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        if user_input is None:
            return self.async_show_form(step_id="user", data_schema=vol.Schema({}))
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="杭州生活缴费", data={})


class AccountFlow(config_entries.OptionsFlow):
    pending = None

    @callback
    def async_remove(self):
        if self.pending:
            with suppress(UnknownFlow):
                self.hass.config_entries.flow.async_abort(self.pending)
            self.pending = None

    async def async_step_init(self, user_input=None):
        ledger = self.hass.data.get(DOMAIN)
        if not ledger:
            return self.async_abort(reason="not_ready")
        self.revision = ledger.data["rev"]
        self.current = dict(ledger.data.get("accounts", {}))
        return self.async_show_menu(
            step_id="init", menu_options=["power", "charger", "water", "gas"]
        )

    async def finish(self, kind, value):
        try:
            await self.hass.data[DOMAIN].update(account=(kind, value, self.revision))
        except DuplicateSourceError:
            return self.async_abort(reason="duplicate_source")
        except ValueError:
            return self.async_abort(reason="conflict")
        return self.async_create_entry(title="", data=dict(self.config_entry.options))

    async def async_step_water(self, user_input=None):
        existing = self.current.get("water")
        errors = {}
        if user_input is not None:
            number = user_input.get("water_number", "").strip()
            if user_input.get("clear"):
                return await self.finish("water", None)
            if re.fullmatch(r"[a-zA-Z0-9-]{5,32}", number):
                return await self.finish("water", number)
            errors["base"] = "invalid_water"
        fields = {vol.Optional("water_number") if existing else vol.Required("water_number"): str}
        if existing:
            fields[vol.Optional("clear", default=False)] = bool
        return self.async_show_form(
            step_id="water",
            data_schema=vol.Schema(fields),
            errors=errors,
            description_placeholders={"status": masked(existing) if existing else "尚未登记"},
        )

    async def async_step_charger(self, user_input=None):
        return await self.async_step_power(user_input)

    async def async_step_power(self, user_input=None):
        if self.hass.config_entries.async_entries(POWER):
            return await self.async_step_meter()
        if POWER not in await async_get_custom_components(self.hass):
            return self.async_abort(reason="missing_provider")
        if user_input is not None:
            if not re.fullmatch(r"1[0-9]{10}", user_input["phone"].strip()):
                return self.login_form("invalid_phone")
            return await self.start_provider(POWER, user_input)
        return self.login_form()

    def login_form(self, error=None):
        return self.async_show_form(
            step_id="power",
            data_schema=vol.Schema(
                {
                    vol.Required("phone"): str,
                    vol.Required("password"): selector({"text": {"type": "password"}}),
                }
            ),
            errors={"base": error} if error else {},
        )

    async def async_step_meter(self, user_input=None):
        meters = grid_meters(self.hass)
        if not meters:
            return self.async_abort(reason="syncing")
        ledger = self.hass.data[DOMAIN]
        current = current_meters(ledger.data, meters)
        opts = {"none": "不使用国网电表"}
        for i, (key, fields) in enumerate(meters.items(), 1):
            qty = ledger.read(fields.get("month_ele_num")) if "month_ele_num" in fields else None
            text = f"电表 {i} · {masked(key)}"
            if qty and re.fullmatch(r"[0-9]{1,7}(?:[.][0-9]+)?", qty):
                text += " · " + qty + " 度"
            opts[key] = text
        for key in current.values():
            if key and key not in opts:
                opts[key] = masked(key) + " · 暂不可用"
        errors = {}
        if user_input is not None:
            home, charger = user_input["meter"], user_input["charger_meter"]
            if home == charger and home != "none":
                errors["base"] = "duplicate_meter"
            elif home in opts and charger in opts:
                return await self.finish(
                    "meters",
                    {
                        "power": None if home == "none" else home,
                        "charger": None if charger == "none" else charger,
                    },
                )
            else:
                errors["base"] = "cannot_connect"
        schema = {}
        for key, kind in (("meter", "power"), ("charger_meter", "charger")):
            active = (user_input or {}).get(key) or current.get(kind) or "none"
            schema[vol.Required(key, default=active)] = vol.In(opts)
        return self.async_show_form(step_id="meter", data_schema=vol.Schema(schema), errors=errors)

    async def async_step_gas(self, user_input=None):
        entries = gas_entries(self.hass)
        if not entries:
            return await self.async_step_new_gas()
        if user_input is not None:
            key = user_input["gas_id"]
            if key == "new":
                return await self.async_step_new_gas()
            if key in entries:
                return await self.finish("gas", key)
        active = self.current.get("gas")
        if active not in entries and len(entries) == 1:
            active = next(iter(entries))
        field = (
            vol.Required("gas_id", default=active) if active in entries else vol.Required("gas_id")
        )
        return self.async_show_form(
            step_id="gas",
            data_schema=vol.Schema({field: vol.In({**entries, "new": "添加杭州燃气账户"})}),
        )

    async def async_step_new_gas(self, user_input=None):
        if GAS not in await async_get_custom_components(self.hass):
            return self.async_abort(reason="missing_provider")
        if user_input is not None:
            return await self.start_provider(GAS, user_input)
        return self.gas_form()

    def gas_form(self, error=None):
        return self.async_show_form(
            step_id="new_gas",
            data_schema=vol.Schema(
                {
                    vol.Required("user_number"): str,
                    vol.Required("address"): str,
                }
            ),
            errors={"base": error} if error else {},
        )

    async def start_provider(self, domain, values):
        self.async_remove()
        try:
            result = await self.hass.config_entries.flow.async_init(
                domain, context={"source": config_entries.SOURCE_USER}
            )
        except UnknownHandler:
            return self.async_abort(reason="missing_provider")
        self.pending = result.get("flow_id")
        if result["type"] != FlowResultType.FORM or result["step_id"] != "user":
            self.async_remove()
            return self.async_abort(reason="provider_busy")
        return await self.forward(domain, values)

    async def forward(self, domain, values):
        try:
            result = await self.hass.config_entries.flow.async_configure(self.pending, values)
        except UnknownFlow:
            return self.async_abort(reason="provider_busy")
        if result["type"] == FlowResultType.CREATE_ENTRY:
            self.pending = None
            if domain == GAS:
                return await self.finish("gas", result["result"].entry_id)
            return await self.async_step_meter()
        if result["type"] == FlowResultType.ABORT:
            self.pending = None
            return self.async_abort(reason="provider_busy")
        if result.get("step_id") == "device_verification" and not result.get("errors"):
            return await self.async_step_sms()
        error = (result.get("errors") or {}).get("base", "cannot_connect")
        self.async_remove()
        if domain == GAS:
            return self.gas_form(
                error if error in ("invalid_auth", "cannot_connect") else "cannot_connect"
            )
        return self.login_form(
            error
            if error
            in (
                "invalid_auth",
                "invalid_phone",
                "invalid_verification_code",
                "rk001_rate_limit",
                "cannot_connect",
            )
            else "grid_login"
        )

    async def async_step_sms(self, user_input=None):
        if user_input is not None:
            return await self.forward(POWER, user_input)
        return self.async_show_form(
            step_id="sms", data_schema=vol.Schema({vol.Required("verification_code"): str})
        )
