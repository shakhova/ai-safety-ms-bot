"""
MCP client wrapper
==================

Connects the web app to `sandbox_mcp_server.py` as a genuine MCP client over
stdio, so scenario data and the gamification state (points / badges) flow
through the Model Context Protocol rather than being read directly.

Like the LLM layer, this degrades gracefully: if the MCP server can't be
launched, the app falls back to reading the JSON file and tracking state in
memory, so the demo always works.
"""

import os
import sys
import json
import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger("ai_sandbox.mcp")

_SERVER_PATH = os.path.join(os.path.dirname(__file__), "sandbox_mcp_server.py")


def _extract(result: Any) -> Any:
    """Pull a JSON/text payload out of an MCP CallToolResult."""
    # Newer MCP SDKs expose structured content directly.
    structured = getattr(result, "structuredContent", None)
    if structured is not None:
        return structured.get("result", structured) if isinstance(structured, dict) else structured
    content = getattr(result, "content", None)
    if content:
        text = getattr(content[0], "text", None)
        if text is not None:
            try:
                return json.loads(text)
            except (json.JSONDecodeError, TypeError):
                return text
    return None


class MCPGameClient:
    """Lazily-connected MCP client. Holds one long-lived stdio session for the
    lifetime of the web app."""

    def __init__(self) -> None:
        self.connected = False
        self._session = None
        self._stack = None

    async def connect(self) -> bool:
        try:
            from contextlib import AsyncExitStack
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client

            self._stack = AsyncExitStack()
            params = StdioServerParameters(
                command=sys.executable,
                args=[_SERVER_PATH],
                env=os.environ.copy(),
            )
            read, write = await self._stack.enter_async_context(stdio_client(params))
            self._session = await self._stack.enter_async_context(ClientSession(read, write))
            await self._session.initialize()
            self.connected = True
            logger.info("Connected to AI Teacher : Ms Bot MCP server over stdio.")
        except Exception as e:  # noqa: BLE001 — fall back to local data
            logger.warning("MCP server unavailable (%s) — using local fallback.", str(e)[:120])
            self.connected = False
        return self.connected

    async def close(self) -> None:
        if self._stack is not None:
            try:
                await self._stack.aclose()
            except Exception:  # noqa: BLE001
                pass

    async def _call(self, tool: str, args: Dict[str, Any]) -> Optional[Any]:
        if not self.connected or self._session is None:
            return None
        try:
            result = await self._session.call_tool(tool, args)
            return _extract(result)
        except Exception as e:  # noqa: BLE001
            logger.warning("MCP tool '%s' failed (%s).", tool, str(e)[:120])
            return None

    # ── Tool wrappers ──────────────────────────────────────────────────────
    async def get_all_scenarios(self) -> Optional[List[Dict[str, Any]]]:
        return await self._call("get_all_scenarios", {})

    async def award_points(self, amount: int, reason: str) -> Optional[Any]:
        return await self._call("award_points", {"amount": amount, "reason": reason})

    async def grant_badge(self, badge_name: str) -> Optional[Any]:
        return await self._call("grant_badge", {"badge_name": badge_name})

    async def get_user_state(self) -> Optional[Dict[str, Any]]:
        return await self._call("get_user_state", {})
