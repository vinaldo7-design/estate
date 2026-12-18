"""The small Settings surface left after Connections owns integrations.

Provider credentials, models, memory backends, search and gateways are managed
by :mod:`estate.integrations`. This module retains the Experimental and
Graph-workflows toggles and the model pin action; catalog remains the sole
owner of pin persistence.
"""

from __future__ import annotations

import shutil

from estate.config import load_settings
from estate.loop import plan_route
from estate.loop.models import PROVIDERS, models_for
from estate.ops import catalog


def pin_action(payload: dict) -> dict:
    """Manage the curated model shortlist: pin / unpin / make-default."""
    action = payload.get("action")
    provider, model = payload.get("provider", ""), payload.get("model", "")
    if not provider or not model:
        return {"error": "provider and model required"}
    spec = f"{provider}:{model}"
    specs = [s for s in catalog.pinned_specs() if s != spec]
    if action == "pin":
        specs.append(spec)
    elif action == "default":
        # move to the front of its provider's group -> becomes that provider's default
        idx = next((i for i, s in enumerate(specs) if s.split(":", 1)[0] == provider), len(specs))
        specs.insert(idx, spec)
    elif action != "unpin":
        return {"error": f"unknown action {action}"}
    catalog.save_pinned(specs)
    return {"ok": True, **settings_info()}


def settings_info() -> dict:
    """Current provider/model + which keys are set — masked to last-4, never
    the full key. `pinned` is the user's curated model shortlist (the chat
    switcher shows exactly these, across providers)."""
    s = load_settings()
    # the curated shortlist, in order; the first pinned model per provider is
    # that provider's default (used when you switch providers).
    pinned, seen = [], set()
    for spec in catalog.pinned_specs():
        p, _, m = spec.partition(":")
        if m:
            pinned.append({"provider": p, "model": m, "default": p not in seen})
            seen.add(p)
    # Group by provider for display (so all of one lab's models sit together,
    # e.g. a late-added claude-fable-5 joins the other anthropic rows). A STABLE
    # sort by provider's first-appearance order keeps each provider's own order —
    # so its default (first pinned) stays on top and the 'default' flags above
    # still line up.
    prov_order: dict = {}
    for row in pinned:
        prov_order.setdefault(row["provider"], len(prov_order))
    pinned.sort(key=lambda row: prov_order[row["provider"]])
    # Resolve the model the same way the loop does. `estate/loop/models.py` fills a
    # blank ESTATE_MODEL from the provider's default at build time, so the agent is
    # always running SOMETHING — but this dict is what the nav pill and the Models
    # page render, and reporting "" made a fresh install display `anthropic ·`,
    # a trailing separator with no model name. The display must not claim less
    # than the agent actually has.
    prov = PROVIDERS.get(s.provider)
    # claude-plan is not a providers.toml row; its models are anthropic's,
    # resolved the way estate/loop/models.py's _plan_client resolves them.
    model, small_model = models_for("anthropic" if s.provider == plan_route.PROVIDER
                                    else s.provider, s.model, s.small_model)
    # A scoped_credentials row (the hosted free tier) never reports the global
    # BYOK overrides — a leftover ESTATE_BASE_URL/ESTATE_API_KEY from an earlier
    # custom key must not read back as if it belonged to this row.
    scoped = bool(prov and prov.scoped_credentials)
    return {
        "provider": s.provider,
        "model": model,
        "small_model": small_model,
        "base_url": "" if scoped else (s.base_url or ""),
        "custom_key_set": False if scoped else bool(s.api_key),
        # Ids of providers the user disabled in the Models grid; the frontend
        # derives each card's status (unconfigured / configured / enabled) and
        # hides disabled providers from the chat switcher.
        "disabled_providers": sorted(s.disabled_providers),
        # claude-plan has no key and no providers.toml row, so the Models grid
        # cannot colour it; setup.js's first-run gate asks this instead.
        "plan_ready": s.provider == plan_route.PROVIDER and plan_route.available(),
        # whether the plan could be switched to, and which route turns run on now
        "plan_available": plan_route.available(),
        "route": plan_route.route_of(s.provider),
        # whether turns are kept in the training record (ESTATE_RECORD,
        # /record); the chat dock shows a tag while it is off
        "record": s.record,
        "pinned": pinned,
        # A hidden_unless_env row (the hosted free tier) must never appear in a
        # local page, list or switcher — see Provider.is_visible().
        "providers": ([{"name": plan_route.PROVIDER}] if plan_route.available() else [])
                     + [{"name": name} for name in PROVIDERS if PROVIDERS[name].is_visible()],
        # experimental tools (run_command and the stubs). The chat agent reads it from
        # the environment, so without a toggle here the sidebar chat could never
        # delegate. See settings_save.
        "experimental": s.experimental,
        "pi_installed": bool(shutil.which("pi")),
        # graph workflows (triage-first turns) — same toggle contract as
        # experimental: the UI renders it, apply_settings writes it.
        "graph_workflows": s.graph_workflows,
    }


def apply_settings(payload: dict) -> dict:
    """Save the remaining Settings concerns: the experimental and graph-workflows
    toggles.

    Connection fields and provider changes deliberately live in integrations.
    """
    import os

    from dotenv import set_key

    from estate.config import env_write_path

    if "episodic_store" in payload:
        return {"error": "episodic_store is managed in Connections"}
    env_path = str(env_write_path())
    # NOT `if toggle:` — turning it OFF sends "", which is falsy. Absent (None)
    # means "don't touch"; "" means "switch it off".
    toggles = (("experimental", "ESTATE_EXPERIMENTAL"), ("graph_workflows", "ESTATE_GRAPH_WORKFLOWS"))
    for field, env_name in toggles:
        value = payload.get(field)
        if value is not None:
            value = "1" if str(value).strip() else ""
            set_key(env_path, env_name, value)
            os.environ[env_name] = value
    return {"ok": True, **settings_info()}
