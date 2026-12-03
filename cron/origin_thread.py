"""Pin a Slack origin's thread into ``deliver`` when the job is written.

A job created inside a Slack thread captures that thread as ``origin.thread_id``
(``cron/job_args.py::_origin_from_env`` has already dropped the synthetic
thread-per-message key a top-level message stamps). Left as ``deliver: origin``, the
thread is re-judged at every fire by ``scheduler_delivery._origin_thread_is_stale``,
which cannot tell that key from a real thread and treats every thread on the Slack
home chat as stale — so a report the user asked for in a home-channel thread landed
in the channel's top level instead.

Writing the concrete ``slack:<chat_id>:<thread_id>`` at create/update time keeps the
thread the capture already vetted and leaves the fire-time heuristic to the legacy
records it was written for. A top-level report stays addressable as ``slack`` (home)
or ``slack:<chat_id>``. Other platforms keep ``origin``: their fire-time path has no
thread heuristic to escape.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional

_PINNED_PLATFORMS = frozenset({"slack"})


def origin_thread_target(origin: Optional[Mapping[str, Any]]) -> Optional[str]:
    """``slack:<chat_id>:<thread_id>`` for a Slack origin captured inside a thread, else None."""
    if not isinstance(origin, Mapping):
        return None
    platform = str(origin.get("platform") or "").strip().lower()
    chat_id = str(origin.get("chat_id") or "").strip()
    thread_id = str(origin.get("thread_id") or "").strip()
    if platform not in _PINNED_PLATFORMS or not chat_id or not thread_id:
        return None
    return f"{platform}:{chat_id}:{thread_id}"


def pin_origin_thread(deliver: Any, origin: Optional[Mapping[str, Any]]) -> Any:
    """Replace each ``origin`` element of a comma-separated *deliver* with the origin's
    concrete thread target; any other value (no thread to pin, non-string) is returned as is."""
    target = origin_thread_target(origin)
    if target is None or not isinstance(deliver, str):
        return deliver
    parts = [part.strip() for part in deliver.split(",")]
    if "origin" not in parts:
        return deliver
    pinned = [target if part == "origin" else part for part in parts if part]
    return ",".join(dict.fromkeys(pinned))


def pin_deliver_updates(updates: dict[str, Any], job: Mapping[str, Any]) -> None:
    """Pin ``deliver``/``failure_deliver`` updates that newly select ``origin``, in place.

    A value equal to the stored one is not a change of destination (dashboard saves resend the
    whole record), so a legacy ``deliver: origin`` job keeps its stored routing until someone
    actually re-addresses it."""
    for key in ("deliver", "failure_deliver"):
        if key in updates and updates[key] != job.get(key):
            updates[key] = pin_origin_thread(updates[key], job.get("origin"))
