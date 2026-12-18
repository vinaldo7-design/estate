"""DETERMINISTIC EVAL: every llm and tool trace line carries the OTel GenAI names (decision 0013).

The OpenTelemetry GenAI semantic conventions name a model call `chat` and a
tool call `execute_tool`, with the model, the token counts and the tool's name
under `gen_ai.*` keys. Each line keeps its old keys too, so every reader
written before this change still works, and the OTel export sends the same
names.
"""

from __future__ import annotations

import json

from estate.config import Settings
from estate.loop.agent import run_loop
from estate.ops import observability as obs
from estate.ops.tracing import Tracer
from estate.tools.registry import Tool, ToolRegistry
from evals.helpers import ScriptedClient, response, text_block, tool_block


def _turn(tmp_path):
    settings = Settings(home=tmp_path, provider="anthropic", model="claude-sonnet-5")
    settings.ensure_home()
    tracer = Tracer(settings)
    registry = ToolRegistry()
    registry.register(Tool(name="list_events", description="", input_schema={"type": "object"},
                           fn=lambda **kw: "Nothing on."))
    client = ScriptedClient([response([tool_block("list_events", {}, "tu_1")], "tool_use"),
                             response([text_block("Free all day.")])])
    with tracer.turn("am I free?"):
        run_loop(client, "claude-sonnet-5", "sys", [{"role": "user", "content": "x"}],
                 registry, observer=tracer.event)
    tracer.end_turn("Free all day.", 2)
    path = next((tmp_path / "traces").glob("*.jsonl"))
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_an_llm_line_carries_operation_model_and_tokens(tmp_path):
    llm = [e for e in _turn(tmp_path) if e["type"] == "llm"]
    assert llm
    for line in llm:
        assert line["gen_ai.operation.name"] == "chat"
        assert line["gen_ai.request.model"] == line["model"] == "claude-sonnet-5"
        assert line["gen_ai.usage.input_tokens"] == line["usage"]["in"]
        assert line["gen_ai.usage.output_tokens"] == line["usage"]["out"]


def test_a_tool_line_carries_operation_and_tool_name_beside_the_old_keys(tmp_path):
    (tool,) = [e for e in _turn(tmp_path) if e["type"] == "tool"]
    assert tool["gen_ai.operation.name"] == "execute_tool"
    assert tool["gen_ai.tool.name"] == tool["tool"] == "list_events"


def test_the_otel_export_uses_the_same_names(tmp_path):
    lines = _turn(tmp_path)
    llm = next(e for e in lines if e["type"] == "llm")
    tool = next(e for e in lines if e["type"] == "tool")
    llm_attrs, tool_attrs = obs.genai_attributes("llm", llm), obs.genai_attributes("tool", tool)
    assert llm_attrs["gen_ai.operation.name"] == "chat"
    assert llm_attrs["gen_ai.request.model"] == "claude-sonnet-5"
    assert "gen_ai.usage.input_tokens" in llm_attrs and "gen_ai.usage.output_tokens" in llm_attrs
    assert tool_attrs["gen_ai.operation.name"] == "execute_tool"
    assert tool_attrs["gen_ai.tool.name"] == "list_events"
