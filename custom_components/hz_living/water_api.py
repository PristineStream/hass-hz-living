"""Read-only billing client for Hangzhou Water's online service hall."""

import asyncio
import hashlib
import json
from calendar import monthrange
from datetime import datetime, timedelta
from time import monotonic, time
from zoneinfo import ZoneInfo

import aiohttp
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store

from .water import parse_bills, parse_readings

_ZONE = ZoneInfo("Asia/Shanghai")
_ORIGIN = "https://wt.hzwgc.com"
_PATHS = {
    "sms": "/iwater/v1/usercenter/nt/sendAuthCode/v2.json",
    "login": "/iwater/nt/wt/login.json",
    "accounts": "/iwater/v1/watermeter/queryUserMeterList/new.json",
    "bills": "/iwater/v1/watermeter/queryPayMentInfo/v2.json",
    "daily": "/iwater/water/nt/getWaterSupply.json",
}


class WaterError(Exception):
    """Only local error categories go to notifications and forms."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


class WaterAPI:
    def __init__(self, hass):
        self.hass = hass

    async def request(self, route, fields, *, token=None):
        args = {"token": token}
        if route != "daily":
            args.update(waterCorpId=3, UNID="", areaId=0, accountType="XJ",
                        apiType="PC", appVersion="1.0.2")
        args.update(fields)
        body = {"requestPara": json.dumps(args, separators=(",", ":"), ensure_ascii=False)}
        sms = route == "sms"
        try:
            async with async_get_clientsession(self.hass).request(
                "GET" if sms else "POST", _ORIGIN + _PATHS[route],
                **({"params": body} if sms else {"data": body}),
                timeout=aiohttp.ClientTimeout(total=12), allow_redirects=False,
            ) as response:
                if response.status == 403:
                    raise WaterError("blocked")
                if response.status == 429:
                    raise WaterError("rate_limit")
                if response.status == 401 and token:
                    raise WaterError("expired")
                if response.status >= 500:
                    raise WaterError("server")
                if response.status != 200:
                    raise WaterError("service")
                payload = await response.json(content_type=None)
        except (aiohttp.ClientError, TimeoutError):
            raise WaterError("network") from None
        except (ValueError, UnicodeError):
            raise WaterError("invalid_data") from None
        if not isinstance(payload, dict):
            raise WaterError("invalid_data")
        status = str(payload.get("status"))
        if token and status == "11":
            raise WaterError("expired")
        if route == "daily" and status == "None" and "code" in payload:
            return payload.get("data", payload)
        if status != "0":
            message = str(payload.get("message", ""))
            if any(w in message for w in ("频繁", "上限", "稍后再", "次数")):
                raise WaterError("rate_limit")
            if token and any(w in message for w in ("登录失效", "重新登录", "未登录", "登录过期")):
                raise WaterError("expired")
            raise WaterError("invalid_auth" if route == "login" else "service")
        return payload.get("data")

    async def authenticate(self, phone, password, code, timestamp):
        # The provider's login form requires the standard MD5 representation
        # over TLS. Neither the entered password nor its representation is cached.
        user = await self.request("login", {
            "userName": phone,
            "password": hashlib.md5(password.encode(), usedforsecurity=False).hexdigest(),
            "code": code, "timestamp": timestamp,
        })
        info = user.get("userInfo") if isinstance(user, dict) else None
        token = info.get("token") if isinstance(info, dict) else None
        if not isinstance(token, str) or not token or len(token) > 8192:
            raise WaterError("invalid_data")
        return token

    async def check_account(self, token, account):
        meters = await self.request("accounts", {"UNID": ""}, token=token)
        if not isinstance(meters, list):
            raise WaterError("invalid_data")
        if not any(isinstance(row, dict) and str(row.get("meterNumber")) == account for row in meters):
            raise WaterError("mismatch")

    async def readings(self, token, account):
        await self.check_account(token, account)
        today = datetime.now(_ZONE).date()
        try:
            start = today.replace(year=today.year - 1)
        except ValueError:  # Feb 29
            start = today.replace(year=today.year - 1, day=28)
        rows = await self.request("bills", {
            "meterNumber": account, "startDate": start.strftime("%Y%m%d"),
            "endDate": today.strftime("%Y%m%d"),
        }, token=token)
        try:
            bills = parse_bills(rows, account, today)
        except (ValueError, TypeError, ArithmeticError):
            raise WaterError("invalid_data") from None
        usage, counters = await self.daily_usage(token, account, today)
        return bills, usage, counters

    async def daily_window(self, token, account, today, start, end, size=31):
        """Query one inclusive date window, retaining only that meter's readings."""
        daily = await self.request("daily", {
            "pageNum": 1, "pageSize": size, "cardNo": account,
            "startDate": str(start), "endDate": str(end),
        }, token=token)
        if not isinstance(daily, dict):
            raise WaterError("invalid_data")
        if str(daily.get("code")) != "0":
            if str(daily.get("code")) in ("401", "11"):
                raise WaterError("expired")
            if str(daily.get("code")) == "429":
                raise WaterError("rate_limit")
            raise WaterError("daily_unavailable")
        records = daily.get("content")
        if records is None:
            return {}, {}
        if not isinstance(records, list):
            raise WaterError("invalid_data")
        if any(isinstance(row, dict) and str(row.get("cardNo", account)) != account
               for row in records):
            raise WaterError("mismatch")
        try:
            usage, counters = parse_readings(records, account, today)
        except (ValueError, TypeError, ArithmeticError):
            raise WaterError("invalid_data") from None
        if any(not str(start) <= day <= str(end) for day in usage.keys() | counters.keys()):
            raise WaterError("invalid_data")
        return usage, counters

    async def daily_usage(self, token, account, today):
        """Include the month so far and retain a rolling week across month ends."""
        recent = today - timedelta(days=7)
        first = min(today.replace(day=1), recent)
        usage, counters = {}, {}
        for start in dict.fromkeys((first, recent)):
            try:
                rows, indexes = await self.daily_window(
                    token, account, today, start, today, 10 if start == recent else 31
                )
                usage.update(rows)
                counters.update(indexes)
                if usage and max(usage) >= str(recent):
                    break
            except WaterError as err:
                # A failed optional request must not discard a valid statement.
                if err.code != "daily_unavailable":
                    break
        return usage, counters


class WaterSync:
    """One selected account, a separate private session and no unattended logins."""

    def __init__(self, ledger):
        self.ledger = ledger
        self.api = WaterAPI(ledger.hass)
        self.store = Store(ledger.hass, 1, "hz_living.water_session", private=True)
        self.lock = asyncio.Lock()
        self.account = self._token = None
        self.next_sms = 0
        self.next_history = 0
        self.state = "unlinked"

    def current(self):
        return self.ledger.data.get("accounts", {}).get("water")

    def _check(self, account):
        if not account or self.current() != account or self.ledger.closing:
            raise WaterError("conflict")

    async def restore(self):
        saved = await self.store.async_load() or {}
        if self.current() and self.current() == saved.get("account"):
            self.account = self.current()
            self._token = saved.get("session")
            self.state = "ready" if self._token else "expired"
        elif saved:
            await self.store.async_remove()

    async def send_code(self, phone, account):
        self._check(account)
        if self.lock.locked():
            raise WaterError("busy")
        if monotonic() < self.next_sms:
            raise WaterError("rate_limit")
        async with self.lock:
            self.next_sms = monotonic() + 60
            stamp = int(time() * 1000)
            await self.api.request("sms", {"mobile": phone, "type": 2})
            return stamp

    async def login(self, phone, account, password, code, timestamp):
        self._check(account)
        if self.lock.locked():
            raise WaterError("busy")
        async with self.lock:
            token = await self.api.authenticate(phone, password, code, timestamp)
            bills, usage, counters = await self.api.readings(token, account)
            self._check(account)
            await self.store.async_save({"account": account, "session": token})
            self.account, self._token = account, token
            await self._publish(account, bills, usage, counters)

    async def _publish(self, account, bills, usage, counters):
        self._check(account)
        self.state = "ready" if bills else "no_bills"
        try:
            await self.ledger.update(water_batch=(account, bills, usage, counters))
        except ValueError:
            self.state = "failed"
            raise WaterError("invalid_data") from None

    async def history(self):
        """Fill gaps in the current year's closed months on an explicit request."""
        if self.lock.locked():
            raise WaterError("busy")
        async with self.lock:
            account = self.account
            if not account or not self._token:
                raise WaterError("expired" if account else "unlinked")
            self._check(account)
            if monotonic() < self.next_history:
                raise WaterError("rate_limit")
            today = datetime.now(_ZONE).date()
            known = self.ledger.data.get("water_days", {}).get(account, {})
            meters = self.ledger.data.get("water_counters", {}).get(account, {})
            windows = []
            missing = 0
            for month in range(today.month - 1, 0, -1):
                start = today.replace(month=month, day=1)
                count = monthrange(today.year, month)[1]
                days = {str(start.replace(day=i)) for i in range(1, count + 1)}
                missing += len(days - known.keys())
                if not days.issubset(known) or not days.issubset(meters):
                    windows.append((start, start.replace(day=count)))

            usage, counters = {}, {}
            months = 0
            if windows:
                self.next_history = monotonic() + 60
                await self.api.check_account(self._token, account)
            for start, end in windows:
                if months:
                    await asyncio.sleep(1)
                self._check(account)
                try:
                    rows, indexes = await self.api.daily_window(self._token, account, today, start, end)
                except WaterError as err:
                    if not months or err.code == "mismatch":
                        raise
                    break
                months += 1
                usage.update({d: v for d, v in rows.items() if d not in known})
                counters.update({d: v for d, v in indexes.items() if d not in meters})
            self._check(account)
            if usage or counters:
                try:
                    await self.ledger.update(water_batch=(account, [], usage, counters))
                except ValueError:
                    raise WaterError("invalid_data") from None
            return {"added": len(usage), "months": months, "missing": missing - len(usage),
                    "partial": months < len(windows)}

    async def disconnect(self, account):
        async with self.lock:
            self._check(account)
            await self.clear()
            await self.ledger.update()

    async def clear(self):
        self._token = self.account = None
        self.state = "unlinked"
        await self.store.async_remove()

    async def refresh(self, now=None) -> bool:
        """Report whether a portal request was attempted for the manual cooldown."""
        if self.lock.locked() or not self._token or self.ledger.closing:
            return False
        async with self.lock:
            account = self.account
            if not account or self.current() != account:
                return False
            try:
                bills, usage, counters = await self.api.readings(self._token, account)
                await self._publish(account, bills, usage, counters)
            except WaterError as err:
                if self.ledger.closing or self.current() != account:
                    return True
                self.state = err.code if err.code in ("expired", "mismatch") else "failed"
                if self.state == "expired":
                    self._token = None
                    await self.store.async_save({"account": account})
                await self.ledger.update()
            return True
