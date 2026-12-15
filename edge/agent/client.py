"""Small HTTP client for the InduHub edge agent API."""

from __future__ import annotations

from typing import Any, Self

import httpx

DEFAULT_TIMEOUT = 15.0


class EdgeClient:
    """Node-token authenticated client.

    Every call raises ``httpx.HTTPStatusError`` for a non-2xx response so the
    caller can treat any API failure as "offline and retry".
    """

    def __init__(
        self,
        api_url: str,
        edge_code: str,
        edge_token: str,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._client = httpx.Client(
            base_url=api_url.rstrip("/") + "/",
            timeout=timeout,
            transport=transport,
            headers={
                "X-Edge-Code": edge_code,
                "Authorization": f"Bearer {edge_token}",
            },
        )

    def _send(
        self, method: str, path: str, **kwargs: Any
    ) -> dict[str, Any]:
        response = self._client.request(method, path, **kwargs)
        response.raise_for_status()
        payload = response.json()
        return payload if isinstance(payload, dict) else {}

    def heartbeat(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._send("POST", "edge/agent/heartbeat", json=payload)

    def desired_state(self) -> dict[str, Any]:
        return self._send("GET", "edge/agent/desired-state")

    def tasks(self, status: str | None = "pending") -> dict[str, Any]:
        params = {"status": status} if status else None
        return self._send("GET", "edge/agent/tasks", params=params)

    def report(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._send("POST", "edge/agent/report", json=payload)

    def logs(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._send("POST", "edge/agent/logs", json=payload)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()
