"""Trace — one trace per run (the LLM-Ops box, first step).

Two outputs from the same events:

1. JSONL, always on: every turn appends readable lines to
   .estate/traces/<date>.jsonl. A trace is just "what happened, in order" —
   open the file and read your agent's mind. Zero dependencies.

2. OpenTelemetry spans, when OTEL_EXPORTER_OTLP_ENDPOINT is set: the same
   events as a span tree any OTel backend can render. For a local dashboard:

       pip install 'alfred[tracing]'
       phoenix serve                                # localhost:6006
       OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4317 python -m estate

   Langfuse cloud speaks OTel too — point the endpoint + auth headers there
   instead. The instrumentation below doesn't know or care which.

What a line holds (spec 012, schema `v: 2`). A `tool` line carries the
turn's `turn_id`, the tool's `source` (`treg`, `shared_memory`, `local` or
`mcp:<server>`), `duration_ms`, `ok` and on a failure `error`, `cost_usd`,
`endpoint_id` and `provider` when the result names them, and for an Alfred
Memory call its `query`, `results`, `memory_ids` and `retrieval_trace_id`;
its `span` kind (`tool`, `retrieval` or `memory_write`); and the OTel GenAI
names `gen_ai.operation.name`, `gen_ai.tool.type` and `gen_ai.tool.call.id`.
Its `args` are redacted and trimmed to 500 characters
(`estate/ops/observability.py`); its `output` is kept whole, except a long\noutput of a builtin read tool (Read, Grep, WebFetch...), whose first 4,000\ncharacters stay and whose whole text goes to the blob store (`output_blob`).\nAn `llm` line
carries `turn_id`, `cost_usd` (the `pricing.py` estimate for its tokens),
`span: "llm"`, `gen_ai.operation.name: "chat"`, `gen_ai.request.model` and
`gen_ai.usage.input_tokens` / `output_tokens`; a `tool` line also carries
`gen_ai.tool.name` (decision 0013: added beside the old keys, never in place
of them). The OTel export uses the GenAI semantic-convention names
(`observability.GENAI`, the one mapping).

Dashboard v2 adds a second stream beside the day file. A `context_manifest`
event (estate/ops/manifest.py: the blocks of one model call) is large, so it
goes to .estate/traces/manifests/<date>.jsonl and nothing that reads the day
files has to parse it. The text of each block is in .estate/traces/blobs/
(estate/ops/blobs.py). `skill_match`, `gate_shadow`, `gate_retrieved` and
`consolidation` lines stay in the day file and carry the turn's `turn_id`.
"""

from __future__ import annotations

import json
import logging
import secrets
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from estate.config import Settings
from estate.ops import blobs, observability

# Decision 0075: Alfred and Fox now trace at the same time, from two threads
# and two Tracer objects, into the same day file. One lock for every append
# keeps each line whole.
WRITE_LOCK = threading.Lock()


def _append_line(path: Path, line: str) -> None:
    with WRITE_LOCK, path.open("a", encoding="utf-8") as f:
        f.write(line)

# Events the dashboard joins to a turn by id. `llm` and `tool` are stamped
# where they are handled below.
TURN_STAMPED = ("skill_match", "gate_shadow", "gate_retrieved", "consolidation", "search_route",
                "gate", "memory_query", "memory_injected")   # the last three: decision 0013
MANIFEST_EVENT = "context_manifest"


# A builtin tool that reads content (a file, a search, a web page) can return
# a whole file. Those outputs were half of all trace bytes (7.2 MB of 13.7 MB
# on 10 and 11 December). Past READ_KEEP characters the whole output goes to
# the blob store, kept once by content, and the trace line keeps its head
# and the blob's name in `output_blob`.
READ_TOOLS = frozenset({"Read", "Grep", "Glob", "WebFetch", "WebSearch", "NotebookRead"})
READ_KEEP = 4000


def _shelve_long_read(home: Path, record: dict) -> None:
    out = record.get("output")
    if record.get("type") != "tool" or record.get("tool") not in READ_TOOLS \
            or not isinstance(out, str) or len(out) <= READ_KEEP:
        return
    try:
        name = blobs.put(home, out)
    except OSError:
        return   # keep the line whole rather than lose the output
    record["output"] = out[:READ_KEEP] + f"\n[... {len(out) - READ_KEEP:,} more characters in blob {name}]"
    record["output_blob"] = name
    record["output_chars"] = len(out)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _today() -> str:
    """The local date that names the day file."""
    return datetime.now().strftime("%Y-%m-%d")


def append(home: Path, kind: str, record: dict) -> None:
    """One line of `kind` to today's trace, outside any turn: for what happens
    before a turn exists, such as each end-of-turn decision on a call
    (decision 0049)."""
    path = Path(home) / "traces" / f"{_today()}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    _append_line(path, json.dumps({"type": kind, **record, "ts": _now()}, ensure_ascii=False,
                                  default=str) + "\n")


class TraceEncodingError(UnicodeError):
    """A legacy trace cannot be safely read or appended as UTF-8."""

    def __init__(self, path: Path):
        self.path = path
        super().__init__(
            f"Trace file is not valid UTF-8: {path}. It may have been written by an older "
            "Alfred version using the Windows system encoding. Move it out of the traces directory "
            "and keep it as a backup, then restart Alfred if it is today's trace. The file "
            "was not modified."
        )


def iter_trace_lines(path: Path) -> Iterator[str]:
    """Yield one UTF-8 trace line at a time with a useful legacy-file error."""
    try:
        with path.open("r", encoding="utf-8") as trace:
            yield from trace
    except UnicodeDecodeError as exc:
        raise TraceEncodingError(path) from exc


class Tracer:
    """Doubles as a loop Observer: pass `tracer.event` anywhere an observer
    goes and every loop step lands in the trace."""

    def __init__(self, settings: Settings):
        self.settings = settings
        # The day file of the turn in progress; None between turns.
        self._turn_path: Path | None = None
        self._otel_tracer = self._init_otel(settings)
        self._span_ctx = None
        self._trace_encoding_checked: set[Path] = set()
        # Spec 011 A1: the turn in progress, so a ledger row and a trace event
        # can be joined to it. Empty between turns.
        self.turn_id = ""
        # Decision 0070: which agent's turn this is. Every line written and
        # every usage row carries it; a Fox turn sets "fox" while it runs.
        self.agent = "alfred"
        # Decision 0160: who the work is for, when one agent asked another.
        self.asker = ""
        # Spec 012: the MCP server names, so a tool line can say which server
        # answered it. Read once; a server added later reads as "local".
        self._mcp_servers = observability.mcp_servers(settings.home)
        # Prompt-block text nothing has used for ESTATE_BLOB_RETENTION_DAYS goes,
        # at most once a day. Only files in traces/blobs/ are ever deleted.
        try:
            blobs.sweep(settings.home, settings.blob_retention_days)
        except Exception as exc:   # tracing goes on; the blobs wait for the next sweep
            logging.getLogger(__name__).warning("the trace blob sweep failed: %s: %s",
                                                type(exc).__name__, exc)

    @property
    def path(self) -> Path:
        """The day file the next line goes to: today's, chosen per turn.

        The dashboard keeps one Tracer for days, so the date is read at each
        turn's start, never once at build. A turn that crosses midnight stays
        in the file its turn_start went to."""
        return self._turn_path or self.settings.home / "traces" / f"{_today()}.jsonl"

    def _write_manifest(self, event: dict) -> None:
        """One model call's blocks, to the manifest stream. The event has its
        own `ts` (when the call returned) and `turn_id`."""
        path = self.path.parent / "manifests" / self.path.name
        path.parent.mkdir(parents=True, exist_ok=True)
        # the provider is stamped here because the recorder does not know
        # it: cost by block prices a call by it, ablation reruns only on it
        # and the agent, as every day-file line has it (decision 0072)
        _append_line(path, json.dumps({"type": MANIFEST_EVENT, "provider": self.settings.provider,
                                       "agent": self.agent, **event},
                                      ensure_ascii=False, default=str) + "\n")

    def _init_otel(self, settings: Settings):
        if not settings.otel_endpoint:
            return None
        try:
            from opentelemetry import trace
            from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
            from opentelemetry.sdk.resources import Resource
            from opentelemetry.sdk.trace import TracerProvider
            from opentelemetry.sdk.trace.export import BatchSpanProcessor

            provider = TracerProvider(resource=Resource.create({"service.name": "estate"}))
            provider.add_span_processor(
                BatchSpanProcessor(OTLPSpanExporter(endpoint=settings.otel_endpoint, insecure=True))
            )
            trace.set_tracer_provider(provider)
            self._otel_provider = provider
            return trace.get_tracer("alfred")
        except ImportError:
            print("(tracing) OTEL endpoint set but opentelemetry not installed — "
                  "pip install 'alfred[tracing]'. JSONL tracing still on.")
            return None

    def _write(self, record: dict) -> None:
        # An older Windows release may have created this daily file in GBK.
        # Refuse to make a mixed-encoding JSONL file: validate once, explain how
        # to preserve the old file, and never guess or rewrite user data.
        path = self.path
        if path not in self._trace_encoding_checked:
            if path.exists():
                for _ in iter_trace_lines(path):
                    pass
            self._trace_encoding_checked.add(path)
        record["ts"] = _now()
        record.setdefault("agent", self.agent)
        _shelve_long_read(self.settings.home, record)
        _append_line(path, json.dumps(record, ensure_ascii=False, default=str) + "\n")

    def _record_usage(self, event: dict) -> None:
        """Append one LLM call's token usage to a PERMANENT ledger (usage.jsonl).
        Unlike traces (which can be reset for a clean demo), this is the running
        record of what you've actually spent — never wiped, summarized per day on
        the dashboard. Tokens are the ground truth; dollar cost is derived from
        them (pricing can change), so we store tokens + provider/model.

        Every model call a turn makes lands here (spec 011 A2): the loop's
        own (`kind` "loop"), and the side calls `metered()` reports with
        their own `kind` and model: "gate", "consolidation", "report",
        "triage" and "quick". Each row carries the turn's `turn_id`."""
        usage = event.get("usage", {})
        record = {"ts": _now(), "provider": self.settings.provider,
                  "model": event.get("model") or self.settings.model or "",
                  "kind": event.get("kind", "loop"), "turn_id": self.turn_id,
                  "in": usage.get("in", 0), "out": usage.get("out", 0), "agent": self.agent,
                  # decision 0080: which subagent spent it; "" for the agent itself
                  "subagent": event.get("subagent", "")}
        if self.asker:
            record["asker"] = self.asker   # decision 0160: whose research this was
        if usage.get("cached"):
            # the part of "in" read back from the prompt cache (plan route)
            record["cached"] = int(usage["cached"])
        _append_line(self.settings.home / "usage.jsonl", json.dumps(record) + "\n")

    # ---- the Observer: called by the loop for every llm/tool/gate/... event
    def event(self, kind: str, event: dict) -> None:
        if kind in ("text", "step"):
            return  # token deltas and tool starts are for the live UI, not the trace
        if kind == MANIFEST_EVENT:
            self._write_manifest(event)
            return  # its own stream; too large for the day file or a span
        if kind in TURN_STAMPED:
            event = {**event, "turn_id": self.turn_id}
            if kind == "consolidation" and "turn_ids" in event and self.turn_id:
                # the batch ends with this turn, whose chat row has no turn id
                # yet (consolidation.py `_turn_ids`)
                event["turn_ids"] = [*(t for t in event["turn_ids"] if t != self.turn_id),
                                     self.turn_id]
        if kind == "subagent_llm":
            self._record_usage({**event, "kind": "subagent"})
            return   # a subagent's tokens: the ledger only, not a step of the turn
        if kind == "compact":
            # Claude Code's summary of a long build turn: the tokens it read
            # go to the ledger; what it wrote is not reported to us.
            self._record_usage({"kind": "compact", "usage": {"in": event.get("pre_tokens", 0)}})
        if kind == "llm":
            self._record_usage(event)
            # stamp WHICH brain answered — in a multi-model world (shootouts,
            # live model switching) a trace without the model is half a trace
            event = {"provider": self.settings.provider,
                     "model": self.settings.model or "", **event}
            # Spec 012: join the call to its turn and say what it cost
            event["turn_id"] = self.turn_id
            event["cost_usd"] = observability.llm_cost(
                event["provider"], event.get("model") or "", event.get("usage") or {})
            event["span"] = "llm"
            # Decision 0013: the GenAI names beside the old keys, never instead
            event.update(observability.llm_genai(event))
        elif kind == "tool":
            # Spec 012: what the call did, where it went and what it cost;
            # its arguments redacted and trimmed
            event = observability.trace_record(event, turn_id=self.turn_id,
                                               servers=self._mcp_servers)
        self._write({"type": kind, **event})
        if self._otel_tracer and self._span_ctx is not None:
            with self._otel_tracer.start_as_current_span(
                f"{kind}.{event.get('tool', event.get('decision', ''))}".rstrip("."),
                attributes={
                    "openinference.span.kind": {"llm": "LLM", "tool": "TOOL"}.get(kind, "CHAIN"),
                    **{f"alfred.{k}": json.dumps(v, default=str) for k, v in event.items()
                       if not k.startswith("gen_ai.") and k != "cost_usd"},
                    # spec 012: the OTel GenAI names, mapped in one place
                    **observability.genai_attributes(kind, event),
                },
            ):
                pass

    # ---- one run = one root span + turn_start/turn_end JSONL markers
    @contextmanager
    def turn(self, user_message: str, config: dict | None = None):
        """`config` is `{"config_hash", "model"}` (decision 0013), written on
        the turn_start line."""
        self.turn_id = "t_" + secrets.token_hex(8)
        self._turn_path = None
        self._turn_path = self.path
        self._write({"type": "turn_start", "turn_id": self.turn_id,
                     "user_message": user_message, **(config or {})})
        if self._otel_tracer:
            with self._otel_tracer.start_as_current_span(
                "agent_run",
                attributes={"openinference.span.kind": "AGENT", "alfred.user_message": user_message},
            ) as span:
                self._span_ctx = span
                try:
                    yield self
                finally:
                    self._span_ctx = None
        else:
            yield self

    def end_turn(self, reply: str, iterations: int, served: dict | None = None) -> None:
        """`served` is what served the turn (decision 0218): the route, plan or
        api, and the model, read while the router's pick is still in place."""
        self._write({"type": "turn_end", "turn_id": self.turn_id, "reply": reply,
                     "iterations": iterations, **(served or {})})
        self.turn_id = ""
        self._turn_path = None
        if getattr(self, "_otel_provider", None):
            # flush per turn: the trace should survive even a killed process
            self._otel_provider.force_flush(timeout_millis=2000)


def compose(*observers) -> callable:
    """Fan one loop event out to several observers (gateway display + tracer)."""
    active = [o for o in observers if o]
    def fanout(kind: str, event: dict) -> None:
        for obs in active:
            obs(kind, event)
    return fanout


class _MeteredMessages:
    def __init__(self, client, kind: str, notify, recorder=None) -> None:
        self._client, self._kind, self._notify = client, kind, notify
        self._recorder = recorder

    def create(self, **kwargs):
        response = self._client.messages.create(**kwargs)
        usage = getattr(response, "usage", None)
        self._notify("llm", {"kind": self._kind, "model": kwargs.get("model", ""),
                             "usage": {"in": getattr(usage, "input_tokens", 0) or 0,
                                       "out": getattr(usage, "output_tokens", 0) or 0}})
        if self._recorder is not None:
            # the call's blocks, for the context ledger; it never raises
            self._recorder.side_call(self._kind, kwargs, response)
        return response


class metered:  # noqa: N801 -- used like a function: metered(client, "gate", notify)
    """A model client whose `messages.create` also reports the call as an
    `llm` event with its `kind` and model (spec 011 A2).

    The loop reports its own calls. The small-model calls around it (the
    retrieval gate, consolidation, the report classifier, triage and the
    quick reply) reached no ledger before, while a metered provider still
    charged for them. A call that raises reports nothing and raises as before.

    `recorder` is the turn's manifest recorder (estate/ops/manifest.py), when
    there is one: it is shown the same request and response.
    """

    def __init__(self, client, kind: str, notify, recorder=None) -> None:
        self.messages = _MeteredMessages(client, kind, notify, recorder)
