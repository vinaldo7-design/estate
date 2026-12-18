"""Single registry for every user-configurable connection.

The declarations in this module intentionally have no I/O.  The read, write
and probe operations below the registry are added here too so all surfaces can
share one small public API.
"""

from __future__ import annotations

import importlib.util
import json
import os
import socket
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from urllib.parse import urlsplit

from estate.loop import plan_route
from estate.loop.models import PROVIDERS, Provider
from estate.memory.episodic.notion_store import normalize_database_id


class IntegrationState(StrEnum):
    """Where an integration stands, from empty to proven working.

    CONFIGURED exists because the other four could not tell two very different
    situations apart. "Discord is missing its token" and "Discord has
    everything and I simply have not probed it yet" both returned
    INSTALLED_BUT_UNCONFIGURED, and the dashboard renders that as "needs
    setup" — so a working Tavily key, a live Discord gateway and a connected
    Notion database all told the user they needed setting up. The health store
    is empty on a fresh checkout, which means EVERY user saw that on their
    first visit, about integrations that were already working.
    """

    NOT_CONFIGURED = "not_configured"                        # nothing filled in
    INSTALLED_BUT_UNCONFIGURED = "installed_but_unconfigured"  # something REQUIRED is missing
    CONFIGURED = "configured"                                # complete, never tested
    CONNECTED = "connected"                                  # probed, and it worked
    ERROR = "error"


class ReloadMode(StrEnum):
    LIVE = "live"
    AGENT = "agent"
    GATEWAY = "gateway"


class FieldKind(StrEnum):
    TEXT = "text"
    BOOL = "bool"
    CHOICE = "choice"


@dataclass(frozen=True)
class EnvField:
    name: str
    label: str
    kind: FieldKind = FieldKind.TEXT
    required: bool = False
    secret: bool = False
    default: str = ""
    options: tuple[str, ...] = ()
    placeholder: str = ""
    help: str = ""
    option_labels: tuple[str, ...] = ()


@dataclass(frozen=True)
class IntegrationStatus:
    state: IntegrationState
    message: str = ""
    checked_at: str | None = None


@dataclass(frozen=True)
class Integration:
    key: str
    group: str
    name: str
    what: str
    env: tuple[EnvField, ...]
    extra: str | None
    import_name: str | None
    setup_url: str
    reload: ReloadMode
    enabled: Callable[[Mapping[str, str]], bool]
    probe: Callable[[Mapping[str, str]], None] | None
    normalize: Callable[[dict[str, str]], dict[str, str]] | None = None


@dataclass(frozen=True)
class FieldView:
    name: str
    label: str
    kind: FieldKind
    required: bool
    secret: bool
    configured: bool
    last4: str
    options: tuple[str, ...] = ()
    value: str = ""
    help: str = ""
    option_labels: tuple[str, ...] = ()


@dataclass(frozen=True)
class IntegrationView:
    key: str
    group: str
    name: str
    what: str
    status: IntegrationStatus
    fields: tuple[FieldView, ...]
    install_command: str
    setup_url: str


@dataclass(frozen=True)
class ApplyResult:
    ok: bool
    view: IntegrationView | None = None
    error: str = ""
    can_force: bool = False


def _positive_int(values: dict[str, str]) -> dict[str, str]:
    value = values.get("DISCORD_MAX_TURNS_PER_HOUR", "")
    if value:
        try:
            if int(value) <= 0:
                raise ValueError
        except ValueError:
            raise ValueError("DISCORD_MAX_TURNS_PER_HOUR must be a positive integer") from None
    return values


def _notion_normalize(values: dict[str, str]) -> dict[str, str]:
    value = values.get("NOTION_EPISODES_DATABASE_ID", "")
    if value:
        values["NOTION_EPISODES_DATABASE_ID"] = normalize_database_id(value)
    return values


def _darwin(env: Mapping[str, str]) -> bool:
    return sys.platform == "darwin" and bool(env.get("ESTATE_APPLE_CALENDAR"))


def _darwin_tools(env: Mapping[str, str]) -> bool:
    return sys.platform == "darwin" and bool(env.get("ESTATE_APPLE_TOOLS"))


INTEGRATIONS: tuple[Integration, ...] = (
    Integration("discord", "Channels", "Discord", "Lets Alfred answer in a Discord server.",
                (EnvField("DISCORD_BOT_TOKEN", "Bot token", required=True, secret=True),
                 EnvField("DISCORD_ALLOWED_USER", "Allowed user"),
                 EnvField("DISCORD_ALLOWED_CHANNEL", "Allowed channel"),
                 EnvField("DISCORD_REQUIRE_MENTION", "Require mention", FieldKind.BOOL),
                 EnvField("DISCORD_MAX_TURNS_PER_HOUR", "Max turns per hour"),
                 EnvField("DISCORD_HOME", "Workspace directory")), "discord", "discord", "",
                ReloadMode.GATEWAY, lambda env: bool(env.get("DISCORD_BOT_TOKEN")), None,
                _positive_int),
    Integration("whatsapp", "Channels", "WhatsApp", "Lets Alfred answer WhatsApp messages via the Meta Cloud API.",
                (EnvField("WHATSAPP_TOKEN", "Access token", required=True, secret=True),
                 EnvField("WHATSAPP_PHONE_NUMBER_ID", "Phone number ID", required=True),
                 EnvField("WHATSAPP_APP_SECRET", "App secret", required=True, secret=True),
                 EnvField("WHATSAPP_VERIFY_TOKEN", "Webhook verify token", required=True, secret=True),
                 EnvField("WHATSAPP_ALLOWED_PHONE", "Allowed phone",
                          help="Without '+' prefix. Empty = answer anyone.")),
                "whatsapp", "httpx", "https://developers.facebook.com/apps",
                ReloadMode.GATEWAY, lambda env: bool(env.get("WHATSAPP_TOKEN")), None),
    Integration("google_calendar", "Calendar & Productivity", "Google Calendar",
                "Lets Alfred create and update Google Calendar events.",
                (EnvField("ESTATE_GOOGLE_CALENDAR", "Enable Google Calendar", FieldKind.BOOL),
                 EnvField("ESTATE_GOOGLE_CALENDAR_ID", "Calendar ID", default="primary")),
                "gcal", "googleapiclient", "https://developers.google.com/calendar/api/quickstart/python",
                ReloadMode.AGENT, lambda env: bool(env.get("ESTATE_GOOGLE_CALENDAR")), None),
    Integration("apple_calendar", "Calendar & Productivity", "Apple Calendar",
                "Lets Alfred work with Apple Calendar on this Mac.",
                (EnvField("ESTATE_APPLE_CALENDAR", "Enable Apple Calendar", FieldKind.BOOL),
                 EnvField("ESTATE_APPLE_CALENDAR_NAME", "Calendar events are written to",
                          default="Alfred",
                          help="Create it under iCloud in Calendar.app. Alfred never creates it."),
                 EnvField("ESTATE_APPLE_CALENDARS", "Calendars")), None, None, "", ReloadMode.AGENT,
                _darwin, None),
    Integration("apple_tools", "Calendar & Productivity", "Apple Tools",
                "Lets Alfred use Apple Mail and other local Apple tools.",
                (EnvField("ESTATE_APPLE_TOOLS", "Enable Apple tools", FieldKind.BOOL),), None, None,
                "", ReloadMode.AGENT, _darwin_tools, None),
    Integration("notion", "Memory & Storage", "Notion", "Stores episodic memory in a Notion database.",
                (EnvField("ESTATE_EPISODIC_STORE", "Episodic store", FieldKind.CHOICE,
                          default="sqlite", options=("sqlite", "notion")),
                 EnvField("NOTION_TOKEN", "Integration token", required=True, secret=True),
                 EnvField("NOTION_EPISODES_DATABASE_ID", "Episodes database ID", required=True)),
                "notion", "notion_client", "https://www.notion.so/my-integrations", ReloadMode.AGENT,
                lambda env: env.get("ESTATE_EPISODIC_STORE") == "notion", None, _notion_normalize),
    Integration("tavily", "Search & Observability", "Tavily", "Lets Alfred search the web.",
                (EnvField("TAVILY_API_KEY", "API key", secret=True),), None, None,
                "https://tavily.com", ReloadMode.LIVE, lambda env: bool(env.get("TAVILY_API_KEY")), None),
    # SearXNG: a metasearch engine you run yourself (docker, port 8888). Free
    # and keyless; search_web tries it after Tavily by default (estate/tools/search.py).
    Integration("searxng", "Search & Observability", "SearXNG",
                "Your own SearXNG instance. Free, no account, and it shows which engines answered.",
                (EnvField("ESTATE_SEARXNG_URL", "Instance URL", placeholder="http://localhost:8888",
                          help="Enable the json format under search.formats in its settings.yml."),
                 EnvField("ESTATE_SEARCH_ORDER", "Search order", placeholder="tavily,searxng,duckduckgo",
                          help="Backends to try, in order. Unset uses tavily, searxng, duckduckgo.")),
                None, None, "https://docs.searxng.org", ReloadMode.LIVE,
                lambda env: bool(env.get("ESTATE_SEARXNG_URL")), None),
    # Crawl4AI: a headless Chromium you run yourself (docker, port 11235).
    # read_page hands it a page only when a plain fetch comes back too thin,
    # which is what a JavaScript page looks like (estate/tools/read_page.py).
    Integration("crawl4ai", "Search & Observability", "Crawl4AI",
                "Your own Crawl4AI container. Reads pages that need JavaScript, on this Mac.",
                (EnvField("ESTATE_CRAWL4AI_URL", "Server URL", placeholder="http://127.0.0.1:11235",
                          help="Bind it to 127.0.0.1 only."),
                 EnvField("ESTATE_CRAWL4AI_TOKEN", "API token", secret=True,
                          help="The CRAWL4AI_API_TOKEN the container was started with.")),
                None, None, "https://github.com/unclecode/crawl4ai", ReloadMode.LIVE,
                lambda env: bool(env.get("ESTATE_CRAWL4AI_URL")), None),
    # Spec 014: a person's own treg key. Its card is treg's MCP card
    # (estate/tools/treg.py), which opens this row's dialog; views.js draws no
    # second card for it. Saving rebuilds the agent, which reconnects treg
    # with the key (treg.resolve), so the switch is live on the next message.
    Integration("treg", "Search & Observability", "treg",
                "Your own treg key. treg then bills your treg account, not your Alfred credits.",
                (EnvField("TREG_API_KEY", "API key", secret=True,
                          help="An org-scoped key from your treg dashboard. It is sent only to treg."),),
                None, None, "https://treg.to", ReloadMode.AGENT,
                lambda env: bool(env.get("TREG_API_KEY")), None),
    # Spec 005: Jev decides which memories earn a slot. Both fields, or it
    # stays off: ESTATE_SLOT_GATE=jev is the switch, the key is the credential.
    Integration("typesafe", "Memory & Storage", "TypeSafe Jev",
                "Lets Jev decide which memories earn a place in each answer.",
                (EnvField("TYPESAFE_API_KEY", "API key", secret=True),
                 EnvField("ESTATE_SLOT_GATE", "Set to jev to turn it on")), None, None,
                "https://typesafe.ai", ReloadMode.LIVE,
                lambda env: env.get("ESTATE_SLOT_GATE") == "jev" and bool(env.get("TYPESAFE_API_KEY")),
                None),
    Integration("otel", "Search & Observability", "OpenTelemetry", "Exports traces to an OTLP collector.",
                (EnvField("OTEL_EXPORTER_OTLP_ENDPOINT", "OTLP endpoint"),), "tracing", "opentelemetry",
                "", ReloadMode.AGENT, lambda env: bool(env.get("OTEL_EXPORTER_OTLP_ENDPOINT")), None),
    # Decision 0005: every write waits for the owner's Approve, Decline or Edit.
    # On unless set to 0, false, no or off (Settings.approvals).
    Integration("approvals", "Safety", "Write approvals",
                "Holds every tool call that writes until you approve it on the Approvals page.",
                (EnvField("ESTATE_APPROVALS", "Queue writes for approval", FieldKind.BOOL, default="1",
                          help="On by default. 0 runs writes at once, as before."),),
                None, None, "", ReloadMode.AGENT,
                lambda env: env.get("ESTATE_APPROVALS", "1").strip().lower()
                not in ("0", "false", "no", "off"), None),
    # Decision 0006: each class of write on its own rung, from refused to
    # earned. Off unless set to 1, true, yes or on (Settings.ladder).
    Integration("ladder", "Safety", "Permission ladder",
                "Puts each kind of write on its own rung, from refused to runs without asking.",
                (EnvField("ESTATE_LADDER", "Use the permission ladder", FieldKind.BOOL, default="0",
                          help="Off by default: every write waits for approval as before."),),
                None, None, "", ReloadMode.AGENT,
                lambda env: env.get("ESTATE_LADDER", "0").strip().lower()
                in ("1", "true", "yes", "on"), None),
    # Decision 0008: scheduled checks and nudges, on the Mac only. The thread
    # starts with the dashboard, so a change needs a dashboard restart.
    Integration("scheduler", "Safety", "Scheduled checks",
                "Runs the checks in checks.json inside the dashboard and keeps what they find as nudges.",
                (EnvField("ESTATE_SCHEDULER", "Run scheduled checks", FieldKind.BOOL, default="off",
                          help="Off by default. on starts one thread with the dashboard; restart it to apply."),
                 EnvField("ORACLE_DAY_TOKENS", "Donna's daytime research cap, in tokens", default="10000000",
                          help="What Donna's daytime research requests may use in one day. Needs scheduled checks on.")),
                None, None, "", ReloadMode.AGENT,
                lambda env: env.get("ESTATE_SCHEDULER", "off").strip().lower()
                in ("1", "true", "yes", "on"), None),
    Integration("notify", "Safety", "Mac notifications",
                "Shows each new nudge as a macOS notification. Nothing leaves the Mac.",
                (EnvField("ESTATE_NOTIFY", "Show nudges as notifications", FieldKind.BOOL, default="off",
                          help="Off by default: nudges show only on the dashboard."),),
                None, None, "", ReloadMode.AGENT,
                lambda env: env.get("ESTATE_NOTIFY", "off").strip().lower()
                in ("1", "true", "yes", "on"), None),
)


def _integration_from_provider(name: str, provider: Provider) -> Integration:
    fields = (EnvField(provider.key_env, "API Key", secret=True),)
    if provider.base_url_env and provider.endpoints:
        fields += (EnvField(provider.base_url_env, "Base URL", FieldKind.CHOICE,
                            default=provider.base_url or "",
                            options=tuple(endpoint.base_url for endpoint in provider.endpoints),
                            option_labels=tuple(endpoint.label for endpoint in provider.endpoints)),)
    # label_text() falls back to the title-cased row name, so this changes
    # nothing for a row that never sets `label` -- only alfred-platform does.
    label = provider.label_text(name)
    return Integration(name, "AI Providers", label,
                       f"Uses {label} models.",
                       fields, None, None, "",
                       ReloadMode.AGENT, lambda env, key=provider.key_env: bool(env.get(key)), _provider_probe)


def provider_integrations() -> tuple[Integration, ...]:
    # A hidden_unless_env row (the hosted free tier) must appear in no local
    # page or list — see Provider.is_visible().
    return tuple(_integration_from_provider(name, provider) for name, provider in PROVIDERS.items()
                 if provider.is_visible())


def registry() -> tuple[Integration, ...]:
    return provider_integrations() + INTEGRATIONS


def _env_example_provider_integrations() -> tuple[Integration, ...]:
    """Like provider_integrations(), but for the file that gets committed:
    .env.example must read the same on every machine, so a hidden_unless_env
    row is skipped unconditionally — even on a host where it happens to be
    visible right now (a tenant container generating its own copy)."""
    return tuple(_integration_from_provider(name, provider) for name, provider in PROVIDERS.items()
                 if not provider.hidden_unless_env)


# T2 implementation: the cache path mirrors estate.ops.catalog's .estate storage.
_IMPORT_OK: dict[str, bool] = {}
_HEALTH: dict[str, IntegrationStatus] | None = None
_gateway_status_provider: Callable[[str], IntegrationStatus | None] | None = None
_gateway_reloader: Callable[[set[str]], dict[str, IntegrationStatus]] | None = None


def _health_path() -> Path:
    # Keep CLI and Dashboard aligned with the rest of Alfred's runtime files.
    from estate.config import load_settings

    return load_settings().home / "connections_health.json"


def _reset_import_cache() -> None:
    _IMPORT_OK.clear()


def _extra_installed(import_name: str) -> bool:
    if import_name not in _IMPORT_OK:
        try:
            _IMPORT_OK[import_name] = importlib.util.find_spec(import_name) is not None
        except ValueError:
            # Test doubles and a few lazy optional packages can be present in
            # sys.modules without a spec; they are still importable in practice.
            _IMPORT_OK[import_name] = import_name in sys.modules
    return _IMPORT_OK[import_name]


def _health() -> dict[str, IntegrationStatus]:
    global _HEALTH
    if _HEALTH is not None:
        return _HEALTH
    _HEALTH = {}
    try:
        raw = json.loads(_health_path().read_text(encoding="utf-8"))
        for key, value in raw.items():
            _HEALTH[key] = IntegrationStatus(IntegrationState(value["state"]), value.get("message", ""),
                                             value.get("checked_at"))
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
        pass
    return _HEALTH


def _save_health() -> None:
    path = _health_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps({key: asdict(value) for key, value in _health().items()}), encoding="utf-8")
        temp.replace(path)
    except OSError:
        pass


def record_health(key: str, status: IntegrationStatus) -> None:
    checked_at = status.checked_at or datetime.now(UTC).isoformat()
    _health()[key] = IntegrationStatus(status.state, status.message, checked_at)
    _save_health()


def invalidate_health(key: str) -> None:
    _health().pop(key, None)
    _save_health()


def register_gateway_status_provider(fn: Callable[[str], IntegrationStatus | None]) -> None:
    global _gateway_status_provider
    _gateway_status_provider = fn


def register_gateway_reloader(fn: Callable[[set[str]], dict[str, IntegrationStatus]]) -> None:
    global _gateway_reloader
    _gateway_reloader = fn


def _configured(field: EnvField, value: str) -> bool:
    if field.kind is FieldKind.BOOL:
        return value not in ("", "0")
    return bool(value)


def _status(integration: Integration, env: Mapping[str, str]) -> IntegrationStatus:
    values = [env.get(field.name, "") for field in integration.env]
    enabled = integration.enabled(env)
    any_configured = any(_configured(field, value) for field, value in zip(integration.env, values, strict=True))
    if not enabled and not any_configured:
        message = "macOS only" if integration.key.startswith("apple_") and sys.platform != "darwin" else ""
        return IntegrationStatus(IntegrationState.NOT_CONFIGURED, message)
    missing = [field.name for field in integration.env if field.required and not env.get(field.name)]
    if missing:
        return IntegrationStatus(IntegrationState.INSTALLED_BUT_UNCONFIGURED, f"missing {', '.join(missing)}")
    if integration.import_name and not _extra_installed(integration.import_name):
        return IntegrationStatus(IntegrationState.INSTALLED_BUT_UNCONFIGURED, f"missing {integration.extra} extra")
    if integration.reload is ReloadMode.GATEWAY and _gateway_status_provider:
        status = _gateway_status_provider(integration.key)
        if status is not None:
            return status
    # Everything required is present and the extra is installed. Whether it
    # actually WORKS is a separate question, answered only by a probe — so the
    # honest answer when no probe has run is "configured", not "needs setup".
    return _health().get(integration.key, IntegrationStatus(IntegrationState.CONFIGURED,
                                                            "configured — not tested yet"))


def list_integrations() -> tuple[IntegrationView, ...]:
    env = os.environ
    views = []
    for integration in registry():
        fields = tuple(
            FieldView(field.name, field.label, field.kind, field.required, field.secret,
                      _configured(field, env.get(field.name, "")),
                      env.get(field.name, "")[-4:] if field.secret else "",
                      field.options, "" if field.secret else env.get(field.name, field.default), field.help,
                      field.option_labels)
            for field in integration.env
        )
        views.append(IntegrationView(integration.key, integration.group, integration.name, integration.what,
                                     _status(integration, env), fields,
                                     f"pip install -e '.[{integration.extra}]'" if integration.extra else "",
                                     integration.setup_url))
    return tuple(views)


def list_providers() -> tuple[IntegrationView, ...]:
    """AI Provider integrations only."""
    return tuple(view for view in list_integrations() if view.group == "AI Providers")


def list_connections() -> tuple[IntegrationView, ...]:
    """Non-provider integrations: channels, memory, search, observability, productivity."""
    return tuple(view for view in list_integrations() if view.group != "AI Providers")


def render_env_example_block() -> str:
    """Render the deterministic Connections section of ``.env.example``."""
    lines = [
        "# BEGIN GENERATED CONNECTIONS",
        "# Generated by scripts/generate_env_example.py; definitions live in estate/integrations.py",
        "",
        "ESTATE_PROVIDER=anthropic",
        "# ESTATE_PROVIDER=claude-plan runs turns on a Claude subscription, with no key:",
        "# uv sync --extra plan, then claude /login (estate/loop/plan_route.py)",
    ]
    group = ""
    for integration in _env_example_provider_integrations() + INTEGRATIONS:
        if integration.group != group:
            group = integration.group
            lines.extend(("", f"# ── {group} ──"))
        lines.extend(("", f"# ── {integration.name} ──", f"# {integration.what}"))
        if integration.extra:
            lines.append(f"# Install: pip install -e '.[{integration.extra}]'")
        if integration.setup_url:
            lines.append(f"# Setup: {integration.setup_url}")
        for field in integration.env:
            if field.help:
                lines.append(f"# {field.help}")
            if field.kind is FieldKind.BOOL:
                lines.append("# Set to 1 to enable.")
            elif field.kind is FieldKind.CHOICE:
                lines.append(f"# Choices: {', '.join(field.options)}.")
            lines.append(f"# {field.name}={field.default}")
    lines.extend(("", "# END GENERATED CONNECTIONS", ""))
    return "\n".join(lines)


def cli_main() -> int:
    """Print the current Connections surface and return a meaningful exit code."""
    from rich.console import Console

    console = Console()
    group = ""
    failed = False
    for view in list_integrations():
        if view.group != group:
            group = view.group
            console.print(f"\n[bold]{group}[/bold]")
        status = view.status
        label = status.state.replace("_", " ")
        detail = status.message if status.state is not IntegrationState.NOT_CONFIGURED else ""
        checked = f" (checked {status.checked_at})" if status.checked_at else ""
        console.print(f"  {view.name:<20} {label}{' · ' + detail if detail else ''}{checked}")
        if status.state is IntegrationState.ERROR and any(field.configured for field in view.fields):
            failed = True

    from estate.config import (
        DOTENV_PATH,
        HOME_DOTENV_PATH,
        describe_home,
        home_notice,
        load_settings,
        resolve_home,
    )
    from estate.tools.shared_memory import status as shared_memory_status
    from estate.tools.treg import status as treg_status

    # Where this run keeps its memory, and which .env files supplied the keys.
    console.print("\n[bold]Home[/bold]")
    console.print(f"  {'Memory folder':<20} {describe_home(resolve_home())}", markup=False)
    env_files = ", ".join(path for path in (DOTENV_PATH, HOME_DOTENV_PATH) if path) or "none found"
    console.print(f"  {'.env read':<20} {env_files}", markup=False)
    if notice := home_notice():
        console.print(f"  {notice}", markup=False)

    # Where a model key was looked for, in the order the places win (spec 013).
    # Paths and yes-or-no only: no value is printed.
    from estate.key_locations import cli_lines, model_key_locations

    console.print("\n[bold]Model key[/bold]")
    for line in cli_lines(model_key_locations()):
        console.print(f"  {line}", markup=False)

    # Shared Memory is not an .env field like the rows above: it is a server in
    # mcp.json with a sign-in token beside it, so its line comes from there.
    console.print("\n[bold]Shared memory[/bold]")
    console.print(f"  {'Shared Memory':<20} {shared_memory_status(load_settings().home)}", markup=False)
    # treg the same way: an MCP server with a sign-in, not an .env field.
    console.print("\n[bold]Live data[/bold]")
    console.print(f"  {'treg':<20} {treg_status(load_settings().home)}", markup=False)
    return int(failed)


def _find_integration(key: str) -> Integration | None:
    return next((item for item in registry() if item.key == key), None)


def _env_path() -> Path:
    from estate.config import env_write_path

    return env_write_path()


def _safe_error(exc: Exception, values: Mapping[str, str], integration: Integration) -> str:
    message = str(exc)
    for field in integration.env:
        if field.secret and (secret := values.get(field.name)):
            message = message.replace(secret, "***")
    return message or "connection test failed"


def _notion_probe(values: Mapping[str, str]) -> None:
    from estate.memory.episodic.notion_store import NotionEpisodeStore

    NotionEpisodeStore(values.get("NOTION_TOKEN"), values.get("NOTION_EPISODES_DATABASE_ID"))


def _google_calendar_probe(values: Mapping[str, str]) -> None:
    from estate.config import load_settings
    from estate.tools import calendar

    calendar.probe_google_calendar(
        load_settings().home,
        values.get("ESTATE_GOOGLE_CALENDAR_ID", "") or "primary",
    )


def _apple_calendar_probe(values: Mapping[str, str]) -> None:
    from estate.tools import calendar

    calendar.probe_apple_calendar(values.get("ESTATE_APPLE_CALENDAR_NAME") or None)


def _apple_tools_probe(values: Mapping[str, str]) -> None:
    from estate.tools import apple

    apple.probe_apple_tools()


def _tavily_probe(values: Mapping[str, str]) -> None:
    body = json.dumps({"api_key": values.get("TAVILY_API_KEY", ""), "query": "health check", "max_results": 1}).encode()
    request = urllib.request.Request("https://api.tavily.com/search", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - fixed provider endpoint
        if response.status >= 300:
            raise ValueError(f"Tavily returned HTTP {response.status}")


def _searxng_probe(values: Mapping[str, str]) -> None:
    """Read the instance's /config, then run one JSON search.

    /config lists every engine with an `enabled` flag. A reference engine
    that search_web's reference route asks for (estate/tools/search.py) but
    the instance has switched off or does not have fails the test with the
    names, so the person can enable them in settings.yml or save anyway. A
    403 on the search usually means the json format is not enabled under
    search.formats, or the instance's limiter is on."""
    from estate.tools.search import REFERENCE_ENGINES  # noqa: PLC0415 -- the route's own list

    base = values.get("ESTATE_SEARXNG_URL", "").rstrip("/")
    request = urllib.request.Request(f"{base}/config", headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - the person's own instance
        config = json.loads(response.read())
    engines = {e.get("name"): e for e in config.get("engines", []) if isinstance(e, dict)}
    wanted = REFERENCE_ENGINES.split(",")
    off = [name for name in wanted if not engines.get(name, {}).get("enabled")]
    request = urllib.request.Request(f"{base}/search?q=health+check&format=json",
                                     headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - the person's own instance
            json.loads(response.read())
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            raise ValueError("SearXNG refused format=json (HTTP 403). Add json under "
                             "search.formats in its settings.yml, and turn its limiter off.") from exc
        raise
    if off:
        raise ValueError("SearXNG answered, but these reference engines are disabled or missing: "
                         f"{', '.join(off)}. Set disabled: false for each under engines in its "
                         "settings.yml, or save anyway.")


def _treg_probe(values: Mapping[str, str]) -> None:
    """Ask treg whether the key is good: GET /tools lists the team's own tools,
    is free, writes nothing and answers 401 on a bad key. Straight to treg.to,
    never through a relay, and never `balance`."""
    request = urllib.request.Request("https://treg.to/tools",
                                     headers={"X-Treg-Token": values.get("TREG_API_KEY", ""),
                                              "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310 - fixed provider endpoint
            if response.status >= 300:
                raise ValueError(f"treg returned HTTP {response.status}")
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise ValueError("treg did not accept this key") from None
        raise ValueError(f"treg returned HTTP {exc.code}") from None


def _otel_probe(values: Mapping[str, str]) -> None:
    """Check that the configured OTLP/gRPC collector accepts TCP connections."""
    endpoint = values.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    parsed = urlsplit(endpoint if "://" in endpoint else f"//{endpoint}")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("OTLP endpoint must be a valid host:port") from exc
    if (not parsed.hostname or port is None or parsed.path not in ("", "/")
            or parsed.query or parsed.fragment or parsed.username or parsed.password):
        raise ValueError("OTLP endpoint must be host:port (for example localhost:4317)")
    connection = socket.create_connection((parsed.hostname, port), timeout=3)
    connection.close()


def _provider_probe(values: Mapping[str, str]) -> None:
    # Catalog has the provider-specific URL logic; a list operation is safe and
    # is deliberately the same non-writing check used by the existing UI.
    from estate.ops import catalog

    provider = next((name for name, item in PROVIDERS.items() if item.key_env in values), "")
    if not provider:
        return
    # A Save must validate the candidate key/endpoint, never a cached result
    # produced by a previous credential for the same URL.
    result = catalog.list_models(provider, use_cache=False)
    if result.get("error"):
        raise ValueError(result["error"])


def _probed(integration: Integration) -> Integration:
    if integration.key == "apple_calendar":
        return Integration(**{**integration.__dict__, "probe": _apple_calendar_probe})
    if integration.key == "apple_tools":
        return Integration(**{**integration.__dict__, "probe": _apple_tools_probe})
    if integration.key == "google_calendar":
        return Integration(**{**integration.__dict__, "probe": _google_calendar_probe})
    if integration.key == "notion":
        return Integration(**{**integration.__dict__, "probe": _notion_probe})
    if integration.key == "tavily":
        return Integration(**{**integration.__dict__, "probe": _tavily_probe})
    if integration.key == "searxng":
        return Integration(**{**integration.__dict__, "probe": _searxng_probe})
    if integration.key == "treg":
        return Integration(**{**integration.__dict__, "probe": _treg_probe})
    if integration.key == "otel":
        return Integration(**{**integration.__dict__, "probe": _otel_probe})
    return integration


def _current_view(key: str) -> IntegrationView | None:
    return next((view for view in list_integrations() if view.key == key), None)


def _write_updates(updates: Mapping[str, str], clear: tuple[str, ...]) -> None:
    from dotenv import set_key, unset_key

    path = _env_path()
    for name in clear:
        unset_key(str(path), name)
        os.environ.pop(name, None)
    for name, value in updates.items():
        set_key(str(path), name, value)
        os.environ[name] = value


def _restore(path: Path, contents: str | None, environment: Mapping[str, str | None]) -> None:
    if contents is None:
        try:
            path.unlink()
        except FileNotFoundError:
            pass
    else:
        path.write_text(contents, encoding="utf-8")
    for name, value in environment.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


def apply_integration(key: str, values: Mapping[str, str], clear: tuple[str, ...] = (), *, force: bool = False) -> ApplyResult:
    integration = _find_integration(key)
    if integration is None:
        return ApplyResult(False, error="unknown integration")
    # Providers have cross-field switching semantics and therefore their own API.
    if integration.group == "AI Providers":
        return ApplyResult(False, error="use apply_provider for AI Providers")
    fields = {field.name: field for field in integration.env}
    if any(name not in fields for name in values) or any(name not in fields for name in clear):
        return ApplyResult(False, error="unknown configuration field")
    merged = {field.name: os.environ.get(field.name, field.default) for field in integration.env}
    updates: dict[str, str] = {}
    clears = tuple(clear)
    for name, raw in values.items():
        field = fields[name]
        value = str(raw)
        if field.secret and not value:
            continue
        if field.kind is FieldKind.BOOL:
            value = "1" if value.strip() and value.strip() != "0" else ""
        elif field.kind is FieldKind.CHOICE and value not in field.options:
            return ApplyResult(False, error=f"{name} must be one of: {', '.join(field.options)}")
        merged[name] = value
        updates[name] = value
    for name in clears:
        merged[name] = ""
        updates.pop(name, None)
    try:
        if integration.normalize:
            merged = integration.normalize(dict(merged))
            updates = {name: merged[name] for name in updates}
        enabled = integration.enabled(merged)
        missing = [field.name for field in integration.env if field.required and enabled and not merged.get(field.name)]
        if missing:
            return ApplyResult(False, error=f"missing {', '.join(missing)}")
        if enabled and integration.import_name and not _extra_installed(integration.import_name):
            return ApplyResult(False, error=f"missing {integration.extra} extra")
        tested = False
        effective = _probed(integration)
        if enabled and effective.probe and not force:
            effective.probe(merged)
            tested = True
    except Exception as exc:
        return ApplyResult(False, error=_safe_error(exc, merged, integration), can_force=True)
    changed = set(updates) | set(clears)
    path = _env_path()
    contents = path.read_text(encoding="utf-8") if path.exists() else None
    before = {name: os.environ.get(name) for name in changed}
    try:
        invalidate_health(key)
        _write_updates(updates, clears)
        if integration.reload is ReloadMode.AGENT:
            from estate.ops import browser_agent

            if error := browser_agent.rebuild():
                raise RuntimeError(error)
        elif integration.reload is ReloadMode.GATEWAY and _gateway_reloader:
            statuses = _gateway_reloader({key})
            status = statuses.get(key)
            if status and status.state is IntegrationState.ERROR:
                raise RuntimeError(status.message or "gateway failed to start")
            if status:
                record_health(key, status)
        if force:
            record_health(key, IntegrationStatus(IntegrationState.ERROR, "Saved without a successful test"))
        elif tested or integration.reload is ReloadMode.GATEWAY:
            record_health(key, IntegrationStatus(IntegrationState.CONNECTED))
    except Exception as exc:
        _restore(path, contents, before)
        record_health(key, IntegrationStatus(IntegrationState.ERROR, _safe_error(exc, merged, integration)))
        if integration.reload is ReloadMode.GATEWAY and _gateway_reloader:
            _gateway_reloader({key})
        return ApplyResult(False, error=_safe_error(exc, merged, integration))
    return ApplyResult(True, _current_view(key))


def test_integration(key: str) -> IntegrationView:
    integration = _find_integration(key)
    if integration is None:
        raise ValueError("unknown integration")
    values = {field.name: os.environ.get(field.name, field.default) for field in integration.env}
    if not integration.enabled(values):
        view = _current_view(key)
        assert view is not None
        # Switched off. The two "not ready" states survive as they are — turning
        # a toggle off doesn't fill in a missing token. Anything that WAS ready
        # (configured / connected / error) drops to CONFIGURED, because a
        # disabled integration must never keep claiming it is connected.
        state = (
            view.status.state
            if view.status.state in (IntegrationState.NOT_CONFIGURED,
                                     IntegrationState.INSTALLED_BUT_UNCONFIGURED)
            else IntegrationState.CONFIGURED
        )
        status = IntegrationStatus(state, "integration is disabled", view.status.checked_at)
        return IntegrationView(view.key, view.group, view.name, view.what, status, view.fields,
                               view.install_command, view.setup_url)
    effective = _probed(integration)
    if effective.probe is None:
        view = _current_view(key)
        assert view is not None
        status = IntegrationStatus(view.status.state, "no test available", view.status.checked_at)
        return IntegrationView(view.key, view.group, view.name, view.what, status, view.fields,
                               view.install_command, view.setup_url)
    try:
        effective.probe(values)
    except Exception as exc:
        record_health(key, IntegrationStatus(IntegrationState.ERROR, _safe_error(exc, values, integration)))
    else:
        record_health(key, IntegrationStatus(IntegrationState.CONNECTED))
    view = _current_view(key)
    assert view is not None
    return view


def _provider_can_serve(name: str) -> bool:
    """Whether `name` could answer a turn right now: it exists, and it has a
    key. `bool(env.get(key_env))` is the same test the Models grid colours a
    card with, so the two cannot disagree about what "configured" means."""
    if name == plan_route.PROVIDER:
        # The Claude plan needs no key: it can serve when its SDK is installed.
        return plan_route.available()
    selected = PROVIDERS.get(name)
    if selected is None:
        # Names a provider this build does not have. A stored setting outlives
        # the code that gave it meaning: a row removed from a release leaves
        # every user who had selected it pointing at nothing.
        return False
    return bool(os.environ.get(selected.key_env, ""))


def _adoptable(selected: Provider, key: str | None) -> bool:
    """True when saving `selected` should also make it current.

    IT TAKES A KEY IN THIS CALL, not merely a key on file. The rule is "the
    first key you enter becomes your provider", and an adoption that fired on
    any save of an already-keyed provider is a wider rule than that sentence:
    test_saving_noncurrent_provider_does_not_activate_or_rebuild edits a base
    URL on a provider that happens to hold a key, while the current provider
    holds none, and that must stay a base-URL edit rather than a switch. The
    person is editing settings, not choosing a provider.

    Somebody already stranded on an unusable provider, who is not entering a
    key, is recovered by the dashboard's first-run gate instead
    (estate/ops/static/js/setup.js, needsSetup), which can ask rather than guess.
    """
    return bool(key) and not _provider_can_serve(
        os.environ.get("ESTATE_PROVIDER", ""))


def apply_provider(provider: str, *, key: str | None = None, model: str | None = None,
                   small_model: str | None = None, base_url: str | None = None,
                   custom_key: str | None = None, force: bool = False,
                   activate: bool = True) -> ApplyResult:
    """Save provider fields and optionally make that provider active."""
    if provider == plan_route.PROVIDER:
        return _apply_plan(model=model, small_model=small_model, activate=activate)
    if provider not in PROVIDERS:
        return ApplyResult(False, error="unknown provider")
    from estate.ops import browser_agent, catalog

    previous = os.environ.get("ESTATE_PROVIDER", "")
    selected = PROVIDERS[provider]
    # THE FIRST WORKING KEY BECOMES THE CURRENT PROVIDER, whatever the caller
    # asked for.
    #
    # The Models modal's save button sends activate=False on purpose: once you
    # have a provider that works, adding a second one should not silently move
    # your turns onto it. But that default is wrong in the one case where the
    # user has nothing -- they paste their first key, the save does not
    # activate, ESTATE_PROVIDER still names whatever it named before, and the
    # next message fails with no visible reason.
    #
    # It is not hypothetical. On 2026-09-28 a hosted tenant's ESTATE_PROVIDER
    # said `alfred-platform` -- the free tier, whose row had just been removed
    # from the build -- so the setting named a provider that no longer
    # existed. They pasted a valid Anthropic key, the dashboard showed it
    # configured, and every turn went nowhere, quietly.
    #
    # So: adopt when the CURRENT provider cannot serve a turn and the one
    # being saved can. Both halves matter. Without the first, adding a second
    # provider hijacks a working setup; without the second, a save that
    # carries no key moves the user from one dead provider to another.
    if not activate and _adoptable(selected, key):
        activate = True
    switching = activate and provider != previous
    updates: dict[str, str] = {"ESTATE_PROVIDER": provider} if activate else {}
    if model is not None:
        updates["ESTATE_MODEL"] = model
    elif switching:
        updates["ESTATE_MODEL"] = catalog.default_model_for(provider)
    if small_model is not None:
        updates["ESTATE_SMALL_MODEL"] = small_model
    elif switching:
        updates["ESTATE_SMALL_MODEL"] = ""
    if key:
        updates[selected.key_env] = key
    # Regional providers own their endpoint choice.  Keeping it beside that
    # provider's key prevents a MiniMax URL, for example, from leaking into Kimi
    # after a switch.  A legacy ESTATE_BASE_URL for the current provider is
    # migrated the next time its endpoint is saved.
    if selected.base_url_env and (base_url is not None or switching):
        legacy = os.environ.get("ESTATE_BASE_URL", "") if provider == previous else ""
        selected_base_url = (base_url or legacy or selected.configured_base_url() or "").strip()
        if selected_base_url:
            updates[selected.base_url_env] = selected_base_url
        updates["ESTATE_BASE_URL"] = ""
    elif base_url is not None:
        updates["ESTATE_BASE_URL"] = base_url
    if custom_key is not None:
        updates["ESTATE_API_KEY"] = custom_key
    # The modal always submits its selected Base URL.  Compare effective values
    # rather than field presence so reopening and saving an unchanged provider
    # does not perform a synchronous network probe every time.
    current_key = os.environ.get(selected.key_env, "")
    legacy_base_url = os.environ.get("ESTATE_BASE_URL", "") if provider == previous else ""
    current_base_url = legacy_base_url or selected.configured_base_url() or ""
    candidate_base_url = (
        updates.get(selected.base_url_env, current_base_url)
        if selected.base_url_env else updates.get("ESTATE_BASE_URL", current_base_url)
    )
    key_changed = bool(key and key != current_key)
    base_url_changed = (
        base_url is not None
        and candidate_base_url.rstrip("/") != current_base_url.rstrip("/")
    )
    changed_updates = {
        name: value for name, value in updates.items()
        if (os.environ.get(name) or "") != value
    }
    path = _env_path()
    contents = path.read_text(encoding="utf-8") if path.exists() else None
    before = {name: os.environ.get(name) for name in changed_updates}
    try:
        # Validate a newly supplied key before persisting it.  catalog's probe
        # intentionally reads environment variables, so expose only the
        # candidate values for the duration of this non-writing request.
        candidate_key = key or os.environ.get(selected.key_env, "")
        if candidate_key and (key_changed or base_url_changed) and not force:
            probe_names = {"ESTATE_PROVIDER", selected.key_env}
            if selected.base_url_env:
                probe_names.update({selected.base_url_env, "ESTATE_BASE_URL"})
            probe_before = {name: os.environ.get(name) for name in probe_names}
            os.environ["ESTATE_PROVIDER"] = provider
            os.environ[selected.key_env] = candidate_key
            if selected.base_url_env and selected.base_url_env in updates:
                os.environ[selected.base_url_env] = updates[selected.base_url_env]
                os.environ["ESTATE_BASE_URL"] = ""
            elif base_url is not None:
                os.environ["ESTATE_BASE_URL"] = base_url
            try:
                _provider_probe({selected.key_env: candidate_key})
            finally:
                for name, old in probe_before.items():
                    if old is None:
                        os.environ.pop(name, None)
                    else:
                        os.environ[name] = old
        if changed_updates:
            _write_updates(changed_updates, ())
        affects_active_agent = bool(changed_updates) and (provider == previous or activate)
        if affects_active_agent and browser_agent.current() is not None:
            if error := browser_agent.rebuild():
                raise RuntimeError(error)
            current_agent = browser_agent.current()
            if current_agent is not None:
                current_agent.tracer.event("config", {"from": {"provider": previous},
                                                       "to": {"provider": provider}})
        status = (IntegrationStatus(IntegrationState.ERROR, "Saved without a successful test")
                  if force else IntegrationStatus(IntegrationState.CONNECTED))
        record_health(provider, status)
    except Exception as exc:
        _restore(path, contents, before)
        result = _safe_error(exc, changed_updates, _find_integration(provider) or provider_integrations()[0])
        return ApplyResult(False, error=result, can_force=bool(key or os.environ.get(selected.key_env)))
    return ApplyResult(True, _current_view(provider))


def apply_provider_disabled(provider: str, *, disabled: bool) -> ApplyResult:
    """Toggle a provider's availability (the Models grid's enable/disable).

    Disabled providers are hidden from pickers/switchers but keep their key.
    The ACTIVE provider can't be disabled — switch to another provider first.
    """
    if provider not in PROVIDERS:
        return ApplyResult(False, error="unknown provider")
    if disabled and os.environ.get("ESTATE_PROVIDER", "") == provider:
        return ApplyResult(False, error="cannot disable the current provider — switch to another provider first")
    current = {p.strip() for p in os.environ.get("ESTATE_DISABLED_PROVIDERS", "").split(",") if p.strip()}
    updated = (current | {provider}) if disabled else (current - {provider})
    _write_updates({"ESTATE_DISABLED_PROVIDERS": ",".join(sorted(updated))}, ())
    return ApplyResult(True, _current_view(provider))


# ---- switching between the Claude plan and the API --------------------------
#
# Vinay switches by telling Alfred ("go back to the plan", "switch to the
# API"), by typing /route in the dashboard, or with the plan card on the
# Models page. All three come here. The switch is written to .env and takes
# effect from the next message: the dashboard rebuilds its agent after the
# turn that switched (estate/ops/dashboard.py).

ROUTE_API_PROVIDER = "ESTATE_API_PROVIDER"   # which API provider "the API" means
API_COST_WARNING = ("The API is billed per token to your API key, so it costs real money. "
                    "The Claude plan is already paid for.")


def current_route() -> str:
    """"plan" or "api", from the provider the next turn will use."""
    return plan_route.route_of(os.environ.get("ESTATE_PROVIDER", ""))


def switch_route(route: str, *, confirmed: bool = False) -> tuple[bool, str]:
    """Move the next turn onto the Claude plan or the API.

    Returns (switched, message). Going to the API spends money, so it happens
    only with `confirmed`; without it nothing changes and the message says
    what to confirm. Going back to the plan needs no confirmation."""
    route = (route or "").strip().lower()
    route = {"subscription": "plan", "claude-plan": "plan", "claude plan": "plan"}.get(route, route)
    if route not in ("plan", "api"):
        return False, f"Say which route: plan or api. You are on the {current_route()} now."
    now = os.environ.get("ESTATE_PROVIDER", "")
    if route == current_route():
        return False, f"Already on the {'Claude plan' if route == 'plan' else 'API'} ({now})."
    if route == "plan":
        if not plan_route.available():
            return False, f"The Claude plan is not installed here. {plan_route.INSTALL}."
        updates = {"ESTATE_PROVIDER": plan_route.PROVIDER}
        if now in PROVIDERS:
            updates[ROUTE_API_PROVIDER] = now   # remember which API to come back to
        _write_updates(updates, ())
        return True, "Switched to the Claude plan. It applies from your next message."
    provider = os.environ.get(ROUTE_API_PROVIDER, "") or "anthropic"
    selected = PROVIDERS.get(provider)
    if selected is None or not os.environ.get(selected.key_env, ""):
        key = selected.key_env if selected else "an API key"
        return False, f"There is no key for {provider}, so the API cannot answer. Add {key} first."
    if not confirmed:
        return False, (f"{API_COST_WARNING} Switching to the API means {provider}. "
                       "Confirm and I will switch.")
    _write_updates({"ESTATE_PROVIDER": provider}, ())
    return True, (f"Switched to the API ({provider}). It applies from your next message "
                  "and is billed to your key.")


def _apply_plan(*, model: str | None, small_model: str | None, activate: bool) -> ApplyResult:
    """apply_provider for the Claude plan: no key to check, only the route and
    its models to write. The model picker and the chat switcher send this."""
    from estate.ops import browser_agent

    if not plan_route.available():
        return ApplyResult(False, error=f"The Claude plan is not installed here. {plan_route.INSTALL}.")
    previous = os.environ.get("ESTATE_PROVIDER", "")
    updates = {"ESTATE_PROVIDER": plan_route.PROVIDER} if activate else {}
    if activate and previous in PROVIDERS:
        updates[ROUTE_API_PROVIDER] = previous
    if model is not None:
        updates["ESTATE_MODEL"] = model
    if small_model is not None:
        updates["ESTATE_SMALL_MODEL"] = small_model
    changed = {k: v for k, v in updates.items() if (os.environ.get(k) or "") != v}
    if changed:
        _write_updates(changed, ())
        if browser_agent.current() is not None and (error := browser_agent.rebuild()):
            return ApplyResult(False, error=error)
    return ApplyResult(True)


def route_models() -> dict:
    """The models the current route can use, read live: Claude Code's list on
    the plan, the provider's own catalog on the API (catalog.list_models)."""
    from estate.ops import catalog

    return catalog.list_models()


def switch_model(model: str, *, small: bool = False) -> tuple[bool, str]:
    """Use `model` from the next message, on the route you are on now. A name
    such as "haiku" or "opus 5.5" is matched against the live list; an id the
    list does not have is refused, so a typo never breaks the next turn."""
    want = (model or "").strip()
    if want.lower() == "auto":
        # Hand the choice back to model routing (estate/runtime/model_router.py).
        from estate.runtime import model_router  # noqa: PLC0415

        _write_updates({}, (model_router.MANUAL_ENV,))
        return False, model_router.describe()
    found = route_models()
    models = found.get("models") or []
    if not want:
        return False, models_text(found)
    pick = match_model(want, models)
    if pick is None:
        if models:
            return False, f"No model matches '{want}' on this route.\n\n" + models_text(found)
        pick = want   # the list could not be read: trust the id as given
    slot = "ESTATE_SMALL_MODEL" if small else "ESTATE_MODEL"
    if os.environ.get(slot, "") == pick:
        return False, f"Already using {pick}."
    # A model you chose wins over model routing until /model auto.
    _write_updates({slot: pick, **({} if small else {"ESTATE_ROUTING_MANUAL": "1"})}, ())
    return True, (f"Switched {'the gate model' if small else 'to'} {pick}. It applies from your "
                  "next message" + ("." if small else ", and stays until you type /model auto."))


def match_model(want: str, models: list[dict]) -> str | None:
    """The model id `want` names: an exact id, an alias (opus, haiku), or the
    words of a display name ("sonnet 5.5"). The newest match wins, which is
    the first in each list."""
    w = want.lower().replace("claude", "").replace("-", " ").replace(".", " ").split()
    if not w:
        return None
    for m in models:
        if want.lower() in (m["id"].lower(), (m.get("alias") or "").lower()):
            return m["id"]
    for m in models:
        words = f"{m['id']} {m.get('name', '')} {m.get('alias', '')}".lower()
        words = words.replace("-", " ").replace(".", " ").split()
        if all(part in words for part in w):
            return m["id"]
    return None


def models_text(found: dict) -> str:
    """The live list as a short reply: main models first, then the rest."""
    models = found.get("models") or []
    route = "the Claude plan" if found.get("provider") == plan_route.PROVIDER else found.get("provider", "")
    if not models:
        return f"I could not list the models on {route}: {found.get('error') or 'no list'}."
    def line(m):
        name = m.get("name") if m.get("name") and m.get("name") != m["id"] else ""
        now = " (in use)" if m["id"] == found.get("model") else ""
        return f"- {m['id']}{f' ({name})' if name else ''}{now}"
    main = [m for m in models if m.get("main", True)]
    more = [m for m in models if not m.get("main", True)]
    text = f"Models on {route}:\n" + "\n".join(line(m) for m in main)
    if more:
        text += "\n\nAlso available:\n" + "\n".join(line(m) for m in more)
    note = "" if found.get("listed", True) else f"\n\n(The live list could not be read, so this is the last one saved: {found.get('error')})"
    return text + note + "\n\nSay \"use haiku\" or type `/model <name>` to switch."
