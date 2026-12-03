"""A cron job created inside a Slack thread reports back into that thread.

Bug: the user works with Hermes inside a thread of their Slack home channel and asks
for a watcher that reports there. With ``deliver`` omitted the job was stored as
``deliver: origin`` and, at every fire, ``_origin_thread_is_stale`` read any thread on
the home chat as a thread-per-message session key and dropped it, so each report
landed in the channel's top level. The creation path now pins the vetted origin thread
as ``slack:<chat>:<thread>``; top-level stays addressable as ``slack`` / ``slack:<chat>``.
"""

import json
from unittest.mock import patch

import pytest

from cron import jobs
from cron import scheduler_delivery as sd
from tools import cronjob_tools

HOME = "C0BEN6RJVAL"
THREAD = "1796311161.296119"
REPLY = "1796399999.000200"

_IN_HOME_THREAD = {
    "HERMES_SESSION_PLATFORM": "slack",
    "HERMES_SESSION_CHAT_ID": HOME,
    "HERMES_SESSION_THREAD_ID": THREAD,
    "HERMES_SESSION_MESSAGE_ID": REPLY,  # a reply inside the thread, not the thread root
}


@pytest.fixture
def store(tmp_path, monkeypatch, make_cron_provider):
    monkeypatch.setattr("cron.scheduler_provider.resolve_cron_scheduler", make_cron_provider)
    monkeypatch.setattr(sd, "_get_home_target_chat_id",
                        lambda platform: HOME if platform == "slack" else None)
    monkeypatch.setattr(sd, "_get_home_target_thread_id", lambda platform: None)
    with jobs.use_cron_store(tmp_path / "cron"):
        yield


def _tool(env: dict, **args) -> dict:
    with patch("gateway.session_context.get_session_env",
               side_effect=lambda name, default="": env.get(name, default)):
        result = json.loads(cronjob_tools.registry.dispatch("cronjob_manage", args))
    assert result["success"], result
    return result


def _create(env: dict = _IN_HOME_THREAD, **args) -> dict:
    return _tool(env, action="create", schedule="every 1h", prompt="watch the PR", **args)


def _lanes(job: dict, **kw) -> list[tuple]:
    return [(t["platform"], t["chat_id"], t.get("thread_id"))
            for t in sd._resolve_delivery_targets(job, **kw)]


def test_omitted_deliver_in_home_channel_thread_reports_into_the_thread(store):
    result = _create()
    stored = jobs.get_job(result["job_id"])
    assert stored["deliver"] == f"slack:{HOME}:{THREAD}"
    assert result["deliver"] == f"slack:{HOME}:{THREAD}"  # the agent sees the pin in the reply
    assert _lanes(stored) == [("slack", HOME, THREAD)]


def test_explicit_origin_is_pinned_like_the_default(store):
    stored = jobs.get_job(_create(deliver="origin")["job_id"])
    assert stored["deliver"] == f"slack:{HOME}:{THREAD}"


@pytest.mark.parametrize("deliver", ["slack", f"slack:{HOME}"])
def test_explicit_top_level_slack_target_stays_top_level(store, deliver):
    stored = jobs.get_job(_create(deliver=deliver)["job_id"])
    assert stored["deliver"] == deliver
    assert _lanes(stored) == [("slack", HOME, None)]


def test_failure_deliver_origin_is_pinned_too(store):
    stored = jobs.get_job(_create(deliver="slack", failure_deliver="origin")["job_id"])
    assert stored["failure_deliver"] == f"slack:{HOME}:{THREAD}"
    assert _lanes(stored, for_failure=True) == [("slack", HOME, THREAD)]


def test_top_level_creation_of_a_recurring_job_keeps_origin(store):
    """No thread survives capture (thread-per-message key dropped): nothing to pin."""
    env = dict(_IN_HOME_THREAD, HERMES_SESSION_MESSAGE_ID=THREAD)
    stored = jobs.get_job(_create(env)["job_id"])
    assert stored["deliver"] == "origin"
    assert _lanes(stored) == [("slack", HOME, None)]


def test_telegram_topic_job_keeps_origin(store):
    env = {"HERMES_SESSION_PLATFORM": "telegram", "HERMES_SESSION_CHAT_ID": "-1003941067111",
           "HERMES_SESSION_THREAD_ID": "2203", "HERMES_SESSION_MESSAGE_ID": "2210"}
    stored = jobs.get_job(_create(env)["job_id"])
    assert stored["deliver"] == "origin"
    assert _lanes(stored) == [("telegram", "-1003941067111", "2203")]


def test_update_to_origin_pins_the_stored_origin_thread(store):
    job_id = _create(deliver="slack")["job_id"]
    result = _tool({}, action="update", job_id=job_id, deliver="origin")
    stored = jobs.get_job(job_id)
    assert stored["deliver"] == f"slack:{HOME}:{THREAD}"
    assert result["job"]["deliver"] == f"slack:{HOME}:{THREAD}"
    assert _lanes(stored) == [("slack", HOME, THREAD)]


def test_resaving_a_legacy_origin_job_keeps_its_routing(store):
    """A record saved before the pin keeps ``origin`` when an edit (a dashboard save resends the
    whole record) writes the same value back: only re-addressing a job pins it."""
    job = jobs.create_job(prompt="legacy", schedule="every 1h", deliver="local",
                          origin={"platform": "slack", "chat_id": HOME, "thread_id": THREAD})
    with jobs._jobs_lock():
        records = jobs.load_jobs()
        next(r for r in records if r["id"] == job["id"])["deliver"] = "origin"
        jobs.save_jobs(records)
    assert jobs.update_job(job["id"], {"deliver": "origin", "name": "renamed"})["deliver"] == "origin"
