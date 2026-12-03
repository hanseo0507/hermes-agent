"""Native task-card rows carry friendly titles, details, output and URL sources."""

import json

from gateway.run_turn_progress import GatewayTurnProgressMixin
from gateway.task_card_enrich import complete_fields, merge_sources, start_fields, url_source
from plugins.platforms.slack.adapter import SlackAdapter

State = GatewayTurnProgressMixin._TaskCardState


def test_start_fields_use_verb_title_and_preview_details():
    fields = start_fields("web_search", {"query": "slack api limits"})
    assert fields["title"] != "web_search"  # the curated verb, not the raw tool name
    assert "slack api limits" in fields["details"]
    assert "sources" not in fields


def test_start_fields_unknown_tool_keeps_name_as_title():
    fields = start_fields("mcp__x__do_thing", {"a": 1})
    assert fields["title"] == "mcp__x__do_thing"


def test_start_fields_collect_page_sources():
    fields = start_fields("web_extract", {"urls": ["https://docs.slack.dev/a", "ftp://nope", "https://docs.slack.dev/a"]})
    assert [s["url"] for s in fields["sources"]] == ["https://docs.slack.dev/a"]
    assert fields["sources"][0]["text"] == "docs.slack.dev"


def test_complete_fields_search_hits_become_output_and_sources():
    result = json.dumps({"success": True, "data": {"web": [
        {"title": "Rate limits", "url": "https://api.slack.com/limits"},
        {"title": "Other", "url": "https://example.com/x"},
    ]}})
    fields = complete_fields("web_search", result, False)
    assert "2" in fields["output"]
    assert [s["text"] for s in fields["sources"]] == ["Rate limits", "Other"]


def test_complete_fields_error_reason_is_output():
    assert complete_fields("terminal", "{}", True, " [exit 1]") == {"output": "exit 1"}
    assert complete_fields("terminal", "{}", True, "") == {}


def test_merge_sources_caps_and_dedupes():
    many = [url_source(f"https://e.com/{i}") for i in range(9)]
    assert len(merge_sources(many, many)) == 5


def test_state_applies_enriched_events_and_card_title_follows_running_row():
    st = State(adapter=None)
    st.apply_event({"type": "tool.started", "tool_call_id": "1", "tool_name": "web_search",
                    "title": "Searching", "details": "q", "preview": "q"})
    assert st.tasks["1"]["details"] == "q"
    assert st.card_title() == "Searching"
    st.apply_event({"type": "tool.completed", "tool_call_id": "1", "tool_name": "web_search", "is_error": False,
                    "output": "2 results", "sources": [url_source("https://a.com")]})
    task = st.tasks["1"]
    assert task["status"] == "complete" and task["output"] == "2 results"
    assert task["sources"][0]["url"] == "https://a.com"
    assert st.card_title() != "Searching"  # idle: back to the static title
    assert "Searching: q" in st.fallback_text()


def test_state_legacy_start_event_unchanged():
    st = State(adapter=None)
    st.apply_event({"type": "tool.started", "tool_call_id": "1", "tool_name": "terminal", "preview": "ls"})
    assert st.tasks["1"]["title"] == "terminal - ls"


def test_slack_chunk_forwards_details_output_sources():
    chunk = SlackAdapter._task_update_chunk({"id": "1", "title": "T", "status": "complete", "details": "d",
                                             "output": "o", "sources": [url_source("https://a.com"), "junk"]})
    assert chunk["details"] == "d" and chunk["output"] == "o"
    assert chunk["sources"] == [{"type": "url", "url": "https://a.com", "text": "a.com"}]
    bare = SlackAdapter._task_update_chunk({"id": "1", "title": "T", "status": "in_progress"})
    assert set(bare) == {"type", "id", "title", "status"}
