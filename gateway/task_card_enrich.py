"""Human-facing fields for native task-card rows (Slack ``task_update`` chunks).

A row used to be ``"<tool_name> - <raw args preview>"``, which reads like a tool-call dump. This
module turns a tool call into the fields Slack's task card actually supports:

* ``title``   - the friendly, locale-overridable verb (``display.verb.<tool>``), or the tool name
* ``details`` - the human-sized target (query, path, command) shown under the title
* ``output``  - a one-line result (search hit count, or the failure reason)
* ``sources`` - clickable URL sources (pages read/opened, search hits)

Pure helpers with no gateway state, so the progress rail and its tests stay simple.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

MAX_SOURCES = 5
_SOURCE_TEXT_MAX = 80
_OUTPUT_MAX = 200


def url_source(url: Any, text: Any = None) -> dict[str, str] | None:
    """A Slack URL source element for an http(s) URL, else None."""
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return None
    host = urlparse(url).netloc
    if not host:
        return None
    label = " ".join(str(text or "").split()) or host
    if len(label) > _SOURCE_TEXT_MAX:
        label = label[: _SOURCE_TEXT_MAX - 1].rstrip() + "…"
    return {"type": "url", "url": url[:2000], "text": label}


def merge_sources(*groups: Any) -> list[dict[str, str]]:
    """Concatenate source lists, dropping duplicate URLs, capped at ``MAX_SOURCES``."""
    merged: list[dict[str, str]] = []
    seen: set[str] = set()
    for group in groups:
        for source in group or ():
            if isinstance(source, dict) and source.get("url") and source["url"] not in seen:
                seen.add(source["url"])
                merged.append(source)
    return merged[:MAX_SOURCES]


def start_fields(tool_name: str, args: Any) -> dict[str, Any]:
    """Row fields known when a tool call starts."""
    from agent.display import build_tool_preview, get_tool_emoji, get_tool_verb, verb_drops_preview
    from tools.tool_intent import read as read_intent, strip as strip_intent

    args = args if isinstance(args, dict) else {}
    intent = read_intent(args)
    args = strip_intent(tool_name, args)  # the intent is the title, not part of the target preview
    preview = build_tool_preview(tool_name, args, max_len=64) or ""
    verb = get_tool_verb(tool_name)
    title = verb or tool_name
    if intent:
        # Model-written purpose ("why"), keeping the verb's leading emoji as the category icon.
        lead = verb.split(" ", 1)[0] if verb and " " in verb and not verb[0].isalnum() else ""
        title = f"{lead or get_tool_emoji(tool_name)} {intent}"
    fields: dict[str, Any] = {"preview": preview, "title": title}
    if preview and not (verb and verb_drops_preview(tool_name)):
        fields["details"] = preview
    urls: list[Any] = []
    if tool_name == "web_extract":
        raw = args.get("urls")
        urls = list(raw) if isinstance(raw, (list, tuple)) else [raw]
    elif tool_name == "browser_navigate":
        urls = [args.get("url")]
    sources = merge_sources([s for s in (url_source(u) for u in urls) if s])
    if sources:
        fields["sources"] = sources
    return fields


def _search_hits(result: Any) -> list[dict] | None:
    from utils import safe_json_loads  # same parser the failure detector uses

    data = result if isinstance(result, dict) else safe_json_loads(result) if isinstance(result, str) else None
    if not isinstance(data, dict):
        return None
    hits = (data.get("data") or {}).get("web") if isinstance(data.get("data"), dict) else data.get("results")
    return [h for h in hits if isinstance(h, dict)] if isinstance(hits, list) else None


def complete_fields(tool_name: str, result: Any, is_error: bool, failure_suffix: str = "") -> dict[str, Any]:
    """Row fields known when a tool call finishes."""
    from agent.i18n import t

    if is_error:
        reason = failure_suffix.strip().removeprefix("[").removesuffix("]").strip()
        return {"output": reason[:_OUTPUT_MAX]} if reason else {}
    if tool_name == "web_search":
        hits = _search_hits(result)
        if hits is not None:
            fields: dict[str, Any] = {"output": t("gateway.progress.task_output_results", count=len(hits))}
            sources = merge_sources([s for s in (url_source(h.get("url"), h.get("title")) for h in hits) if s])
            if sources:
                fields["sources"] = sources
            return fields
    return {}
