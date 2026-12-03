"""display.tool_intent: optional per-call intent, advertised then stripped before execution."""

from gateway.task_card_enrich import start_fields
from tools import tool_intent


def _td(name, props, **extra):
    return {"type": "function", "function": {"name": name, "parameters": {"type": "object", "properties": props, **extra}}}


def test_inject_adds_optional_intent_without_mutating_input():
    original = _td("terminal", {"command": {"type": "string"}}, required=["command"])
    [out] = tool_intent.inject([original])
    params = out["function"]["parameters"]
    assert "intent" in params["properties"]
    assert params["required"] == ["command"]  # optional
    assert "intent" not in original["function"]["parameters"]["properties"]


def test_inject_skips_tools_that_declare_intent_or_have_no_object_schema():
    own = _td("x", {"intent": {"type": "integer"}})
    bare = {"type": "function", "function": {"name": "y"}}
    assert tool_intent.inject([own, bare]) == [own, bare]


def test_strip_removes_intent_for_registry_tools():
    assert tool_intent.strip("terminal", {"command": "ls", "intent": "목록 보기"}) == {"command": "ls"}
    assert tool_intent.strip("not_a_registered_tool", {"intent": "x"}) == {}
    args = {"command": "ls"}
    assert tool_intent.strip("terminal", args) is args


def test_read_cleans_and_caps():
    assert tool_intent.read({"intent": "  세션   상태\n확인 "}) == "세션 상태 확인"
    assert tool_intent.read({"intent": 3}) == ""
    assert len(tool_intent.read({"intent": "가" * 200})) == tool_intent.INTENT_MAX


def test_task_card_row_uses_intent_as_title_and_keeps_target_details():
    fields = start_fields("terminal", {"command": "pytest tests/gateway", "intent": "고친 테스트 다시 돌려 보기"})
    assert fields["title"].endswith("고친 테스트 다시 돌려 보기")
    assert fields["title"] != "고친 테스트 다시 돌려 보기"  # led by a category emoji
    assert "pytest tests/gateway" in fields["details"]
    assert "고친" not in fields["details"]
