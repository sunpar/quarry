import json
from types import SimpleNamespace
from typing import Any

import anthropic
import httpx2 as httpx
import pytest

from quarry.agent.anthropic_provider import (
    AnthropicProvider,
    CreateFn,
    from_api_response,
    to_api_messages,
    to_api_tools,
)
from quarry.agent.types import Message, ProviderError, ToolCall, ToolDef, ToolResult


def _response(status: int) -> httpx.Response:
    return httpx.Response(status, request=httpx.Request("POST", "https://x"))


def test_to_api_messages_shapes() -> None:
    msgs = [
        Message(role="user", text="load it"),
        Message(
            role="assistant",
            text="ok",
            tool_calls=[ToolCall(id="c1", name="run_python", input={"code": "x=1"})],
        ),
        Message(role="user", tool_results=[ToolResult(call_id="c1", content="{}", is_error=True)]),
    ]
    assert to_api_messages(msgs) == [
        {"role": "user", "content": "load it"},
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "ok"},
                {"type": "tool_use", "id": "c1", "name": "run_python", "input": {"code": "x=1"}},
            ],
        },
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "c1", "content": "{}", "is_error": True}
            ],
        },
    ]


def test_to_api_tools_are_strict() -> None:
    tools = [
        ToolDef(
            name="t",
            description="d",
            input_schema={
                "type": "object",
                "properties": {"a": {"type": "string"}},
                "required": ["a"],
            },
        )
    ]
    [api] = to_api_tools(tools)
    assert api["strict"] is True
    assert api["input_schema"] == {
        "type": "object",
        "properties": {"a": {"type": "string"}},
        "required": ["a"],
        "additionalProperties": False,
    }


def test_from_api_response_tool_use() -> None:
    response = SimpleNamespace(
        stop_reason="tool_use",
        stop_details=None,
        content=[
            SimpleNamespace(type="text", text="running"),
            SimpleNamespace(type="tool_use", id="c1", name="run_python", input={"code": "x=1"}),
        ],
    )
    turn = from_api_response(response)
    assert turn.stop == "tool_use"
    assert turn.text == "running"
    assert turn.tool_calls == [ToolCall(id="c1", name="run_python", input={"code": "x=1"})]


def test_from_api_response_refusal() -> None:
    response = SimpleNamespace(
        stop_reason="refusal",
        stop_details=SimpleNamespace(type="refusal", category="cyber", explanation="declined"),
        content=[],
    )
    turn = from_api_response(response)
    assert turn.stop == "refusal"
    assert turn.refusal_reason == "declined"


def test_from_api_response_context_window_exceeded_is_truncation() -> None:
    response = SimpleNamespace(
        stop_reason="model_context_window_exceeded", stop_details=None, content=[]
    )
    assert from_api_response(response).stop == "max_tokens"


def test_complete_passes_required_parameters() -> None:
    captured: dict[str, object] = {}

    def create(**kwargs: object) -> object:
        captured.update(kwargs)
        return SimpleNamespace(
            stop_reason="end_turn",
            stop_details=None,
            content=[SimpleNamespace(type="text", text="done")],
        )

    provider = AnthropicProvider(model="claude-opus-5-6", create=create)
    turn = provider.complete(system="sys", messages=[Message(role="user", text="q")], tools=[])
    assert turn.stop == "end" and turn.text == "done"
    assert captured["model"] == "claude-opus-5-6"
    assert captured["max_tokens"] == 16000
    assert captured["output_config"] == {"effort": "medium"}
    assert captured["betas"] == ["server-side-fallback-2026-07-01"]
    assert captured["fallbacks"] == "default"
    assert captured["system"] == [
        {"type": "text", "text": "sys", "cache_control": {"type": "ephemeral"}}
    ]
    assert "thinking" not in captured
    assert "tool_choice" not in captured


def test_complete_sends_tools_when_present() -> None:
    captured: dict[str, object] = {}

    def create(**kwargs: object) -> object:
        captured.update(kwargs)
        return SimpleNamespace(
            stop_reason="end_turn",
            stop_details=None,
            content=[SimpleNamespace(type="text", text="ok")],
        )

    tool = ToolDef(name="t", description="d", input_schema={"type": "object", "properties": {}})
    provider = AnthropicProvider(model="m", create=create)
    provider.complete(system="s", messages=[Message(role="user", text="hi")], tools=[tool])
    assert captured["tools"] == to_api_tools([tool])


def test_empty_tools_are_omitted() -> None:
    captured: dict[str, object] = {}

    def create(**kwargs: object) -> object:
        captured.update(kwargs)
        return SimpleNamespace(
            stop_reason="end_turn",
            stop_details=None,
            content=[SimpleNamespace(type="text", text="ok")],
        )

    provider = AnthropicProvider(model="m", create=create)
    provider.complete(system="s", messages=[Message(role="user", text="hi")], tools=[])
    assert captured["model"] == "m"
    assert "tools" not in captured
    assert "cache_control" not in captured


def test_complete_maps_sdk_errors() -> None:
    def rate_limited(**kwargs: object) -> object:
        raise anthropic.RateLimitError("slow down", response=_response(429), body=None)

    with pytest.raises(ProviderError) as info:
        AnthropicProvider(model="m", create=rate_limited).complete(
            system="s", messages=[], tools=[]
        )
    assert info.value.retryable is True

    def bad_request(**kwargs: object) -> object:
        raise anthropic.BadRequestError("nope", response=_response(400), body=None)

    with pytest.raises(ProviderError) as info2:
        AnthropicProvider(model="m", create=bad_request).complete(system="s", messages=[], tools=[])
    assert info2.value.retryable is False

    def malformed(**kwargs: object) -> object:
        raise anthropic.APIResponseValidationError(response=_response(200), body=None)

    with pytest.raises(ProviderError) as info3:
        AnthropicProvider(model="m", create=malformed).complete(system="s", messages=[], tools=[])
    assert info3.value.retryable is False


def _ended(*blocks: SimpleNamespace) -> SimpleNamespace:
    return SimpleNamespace(stop_reason="end_turn", stop_details=None, content=list(blocks))


@pytest.mark.parametrize(
    "create",
    [
        lambda **kwargs: "<html>oops</html>",
        lambda **kwargs: SimpleNamespace(stop_reason="end_turn", content=None),
        lambda **kwargs: SimpleNamespace(
            stop_reason=None, content=[SimpleNamespace(type="text", text="hi")]
        ),
        lambda **kwargs: SimpleNamespace(
            stop_reason="pause_turn", content=[SimpleNamespace(type="text", text="hi")]
        ),
        lambda **kwargs: SimpleNamespace(
            stop_reason="schema_enforcement_failed",
            content=[SimpleNamespace(type="tool_use", id="c1", name="t", input={})],
        ),
        lambda **kwargs: _ended(SimpleNamespace(type="text", text=None)),
        lambda **kwargs: _ended(SimpleNamespace(type="tool_use", id=None, name="t", input={})),
        lambda **kwargs: _ended(SimpleNamespace(type="tool_use", id="c1", name=None, input={})),
        lambda **kwargs: json.loads("<html>oops</html>"),
        lambda **kwargs: json.loads("[" * 100000),
        lambda **kwargs: json.loads(b"\xff"),
    ],
    ids=[
        "html",
        "no content",
        "no stop reason",
        "unknown stop reason",
        "output fails the tool schema",
        "no text",
        "no id",
        "no name",
        "not json",
        "too deep",
        "not utf-8",
    ],
)
def test_complete_maps_malformed_responses(create: CreateFn) -> None:
    with pytest.raises(ProviderError) as info:
        AnthropicProvider(model="m", create=create).complete(system="s", messages=[], tools=[])
    assert info.value.retryable is False


def test_complete_lets_client_errors_through() -> None:
    def streaming_required(**kwargs: object) -> object:
        raise ValueError("Streaming is required for operations that may take longer than 10 min")

    with pytest.raises(ValueError, match="Streaming is required"):
        AnthropicProvider(model="m", create=streaming_required).complete(
            system="s", messages=[], tools=[]
        )

    def renamed_keyword(**kwargs: object) -> object:
        raise TypeError("create() got an unexpected keyword argument 'fallbacks'")

    with pytest.raises(TypeError, match="unexpected keyword argument"):
        AnthropicProvider(model="m", create=renamed_keyword).complete(
            system="s", messages=[], tools=[]
        )


def test_tool_loop_caches_messages_and_replays_thinking_unchanged() -> None:
    reply = [
        {"type": "thinking", "thinking": "", "signature": "sig-1"},
        {"type": "text", "text": "running"},
        {"type": "thinking", "thinking": "", "signature": "sig-2"},
        {"type": "tool_use", "id": "c1", "name": "run_python", "input": {"code": "x=1"}},
    ]
    sent: list[dict[str, Any]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "m",
                "content": reply,
                "stop_reason": "tool_use",
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )

    client = anthropic.Anthropic(
        api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(handle))
    )
    provider = AnthropicProvider(model="m", create=client.beta.messages.create)
    question = Message(role="user", text="q")
    tool = ToolDef(
        name="run_python", description="d", input_schema={"type": "object", "properties": {}}
    )
    turn = provider.complete(system="s", messages=[question], tools=[tool]).as_message()
    result = Message(role="user", tool_results=[ToolResult(call_id="c1", content="{}")])
    provider.complete(system="s", messages=[question, turn, result], tools=[tool])

    assert [body["cache_control"] for body in sent] == [{"type": "ephemeral"}] * 2
    # The cache matches a prefix, so the second call must repeat the first one exactly.
    assert sent[1]["messages"][:1] == sent[0]["messages"]
    assert (sent[1]["tools"], sent[1]["system"]) == (sent[0]["tools"], sent[0]["system"])
    assert sent[1]["messages"][1] == {"role": "assistant", "content": reply}
    assert "raw_content" not in turn.model_dump()
