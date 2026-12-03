"""Optional per-call ``intent``: a short model-written purpose shown as a progress step.

With ``display.tool_intent: true`` every advertised tool schema gains an optional ``intent``
string ("why this call", in the user's language). Progress surfaces (Slack native task cards)
show it instead of the tool name + raw arguments; :func:`strip` removes it again before the
call reaches the tool, unless the tool itself declares an ``intent`` parameter.
"""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)

INTENT_ARG = "intent"
INTENT_MAX = 80
_INTENT_SCHEMA = {
    "type": "string",
    "description": (
        "Optional. A short phrase (about 4-10 words) saying WHY you are making this call, written "
        "in the user's language, shown to the user as a progress step. Describe the purpose, not "
        "the command or arguments. Example: '재시작 뒤 세션 상태 다시 확인'."
    ),
}


def enabled() -> bool:
    """``display.tool_intent`` from config.yaml (default off)."""
    try:
        from hermes_cli.config import load_config

        display = (load_config() or {}).get("display") or {}
        return bool(display.get("tool_intent", False))
    except Exception as exc:  # never break tool loading
        logger.debug("tool_intent config read failed: %s", exc)
        return False


def _declares_intent(params: Any) -> bool:
    props = params.get("properties") if isinstance(params, dict) else None
    return isinstance(props, dict) and INTENT_ARG in props


def inject(tool_defs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Copy of *tool_defs* with an optional ``intent`` property on every object schema.

    Copy-on-write: registry schema dicts are shared and cached, so they are never mutated.
    """
    out: list[dict[str, Any]] = []
    for td in tool_defs:
        fn = td.get("function") if isinstance(td, dict) else None
        params = fn.get("parameters") if isinstance(fn, dict) else None
        if (not isinstance(params, dict) or params.get("type") != "object"
                or not isinstance(params.get("properties"), dict) or _declares_intent(params)):
            out.append(td)
            continue
        new_params = {**params, "properties": {**params["properties"], INTENT_ARG: dict(_INTENT_SCHEMA)}}
        out.append({**td, "function": {**fn, "parameters": new_params}})
    return out


def strip(function_name: str, args: Any) -> Any:
    """*args* without the display-only ``intent`` (kept when the tool really takes one)."""
    if not isinstance(args, dict) or INTENT_ARG not in args:
        return args
    try:
        from tools.registry import registry

        schema = registry.get_schema(function_name)
    except Exception:
        schema = None
    if isinstance(schema, dict) and _declares_intent(schema.get("parameters")):
        return args
    return {k: v for k, v in args.items() if k != INTENT_ARG}


def read(args: Any) -> str:
    """The cleaned intent text from a call's arguments, or ``""``."""
    value = args.get(INTENT_ARG) if isinstance(args, dict) else None
    if not isinstance(value, str):
        return ""
    text = " ".join(value.split())
    return text if len(text) <= INTENT_MAX else text[: INTENT_MAX - 1].rstrip() + "…"
