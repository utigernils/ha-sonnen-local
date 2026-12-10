"""Async client for the local sonnenBatterie JSON API v2.

Endpoints (see http://<battery-ip>/api/doc.html on the battery itself):

Read API (Auth-Token header)
    GET  /api/v2/status                  (works without token)
    GET  /api/v2/latestdata
    GET  /api/v2/powermeter
    GET  /api/v2/battery
    GET  /api/v2/inverter
    GET  /api/v2/io
    GET  /api/v2/configurations
    GET  /api/v2/configurations/{name}

Write API (Auth-Token header, "Write API" must be enabled on the battery)
    PUT  /api/v2/configurations          body: {"EM_OperatingMode": "1", ...}
    POST /api/v2/setpoint/charge/{watt}
    POST /api/v2/setpoint/discharge/{watt}
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import aiohttp

from .const import EP_CONFIGURATIONS, LOGGER, REQUEST_TIMEOUT


class SonnenError(Exception):
    """Base error."""


class SonnenConnectionError(SonnenError):
    """The battery could not be reached."""


class SonnenAuthError(SonnenError):
    """The token was rejected (401/403)."""


class SonnenNotSupportedError(SonnenError):
    """The endpoint does not exist on this firmware (404)."""


class SonnenApiError(SonnenError):
    """The battery answered with an error."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"HTTP {status}: {message}")
        self.status = status
        self.message = message


def normalize_host(host: str) -> str:
    """Strip scheme, path and trailing slashes from a user supplied host."""
    host = host.strip()
    for prefix in ("http://", "https://"):
        if host.lower().startswith(prefix):
            host = host[len(prefix) :]
    return host.split("/", 1)[0].strip()


class SonnenApi:
    """Minimal async client for the sonnenBatterie API v2."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        host: str,
        token: str,
        port: int = 80,
        timeout: float = REQUEST_TIMEOUT,
    ) -> None:
        self._session = session
        self.host = normalize_host(host)
        self.port = port
        self._token = token.strip()
        self._timeout = aiohttp.ClientTimeout(total=timeout)
        # The embedded web server does not cope well with parallel requests.
        self._lock = asyncio.Lock()

    @property
    def base_url(self) -> str:
        """Base URL of the API."""
        if ":" in self.host and not self.host.startswith("["):  # IPv6 literal
            return f"http://[{self.host}]:{self.port}/api/v2/"
        return f"http://{self.host}:{self.port}/api/v2/"

    @property
    def web_url(self) -> str:
        """URL of the battery's local dashboard."""
        return self.base_url.removesuffix("api/v2/")

    async def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        form_body: dict[str, str] | None = None,
    ) -> Any:
        headers = {"Auth-Token": self._token, "Accept": "application/json"}
        kwargs: dict[str, Any] = {}
        if json_body is not None:
            kwargs["json"] = json_body
        elif form_body is not None:
            kwargs["data"] = form_body

        url = self.base_url + path
        async with self._lock:
            try:
                async with self._session.request(
                    method, url, headers=headers, timeout=self._timeout, **kwargs
                ) as resp:
                    text = await resp.text()
                    status = resp.status
            except TimeoutError as err:
                raise SonnenConnectionError(f"Timeout talking to {url}") from err
            except aiohttp.ClientError as err:
                raise SonnenConnectionError(f"Error talking to {url}: {err}") from err

        if status in (401, 403):
            raise SonnenAuthError(f"Token rejected by {url} (HTTP {status})")
        if status == 404:
            raise SonnenNotSupportedError(f"{url} not available on this battery")
        if status >= 400:
            raise SonnenApiError(status, text.strip()[:200])

        if not text.strip():
            return None
        try:
            return json.loads(text)
        except ValueError:
            # Some firmware answers setpoint calls with a bare "true"/"false"
            stripped = text.strip().lower()
            if stripped in ("true", "false"):
                return stripped == "true"
            LOGGER.debug("Non-JSON answer from %s: %s", url, text[:200])
            raise SonnenApiError(status, "invalid JSON in response") from None

    # ------------------------------------------------------------------ read
    async def get(self, endpoint: str) -> Any:
        """GET an endpoint below /api/v2/."""
        return await self._request("GET", endpoint)

    async def get_configuration(self, name: str) -> Any:
        """Read a single configuration value."""
        data = await self._request("GET", f"{EP_CONFIGURATIONS}/{name}")
        if isinstance(data, dict) and name in data:
            return data[name]
        return data

    # ----------------------------------------------------------------- write
    async def set_configurations(self, values: dict[str, Any]) -> dict[str, Any]:
        """PUT one or more configuration values; returns what the battery reports back.

        Values are sent as strings like the battery expects. JSON is tried first;
        older firmware only accepts form encoding (like `curl -d KEY=VALUE`).
        """
        payload = {str(k): v if isinstance(v, str) else json.dumps(v) if isinstance(v, (list, dict)) else str(v) for k, v in values.items()}
        try:
            result = await self._request("PUT", EP_CONFIGURATIONS, json_body=payload)
        except SonnenApiError as err:
            if err.status not in (400, 415, 422):
                raise
            LOGGER.debug("JSON PUT rejected (%s), retrying form encoded", err)
            result = await self._request("PUT", EP_CONFIGURATIONS, form_body=payload)
        return result if isinstance(result, dict) else payload

    async def set_setpoint(self, direction: str, watts: int) -> Any:
        """Send a charge or discharge setpoint (only honoured in manual mode)."""
        if direction not in ("charge", "discharge"):
            raise ValueError(direction)
        watts = max(0, int(watts))
        return await self._request("POST", f"setpoint/{direction}/{watts}")

    async def charge(self, watts: int) -> Any:
        """Charge the battery with the given power (W)."""
        return await self.set_setpoint("charge", watts)

    async def discharge(self, watts: int) -> Any:
        """Discharge the battery with the given power (W)."""
        return await self.set_setpoint("discharge", watts)
