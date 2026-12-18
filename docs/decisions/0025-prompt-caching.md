# 0025: Prompt caching on Anthropic's own API

Status: accepted, 2026-12-08. The owner said yes to switching caching on.

## Chosen

Every call to Anthropic's first-party API sends the top-level
`cache_control: {"type": "ephemeral"}`, which caches the request up to its last
cacheable block. `get_client` wraps the client in `models.PromptCached`; the
loop in `estate/loop/agent.py` is unchanged, so every caller (the loop, the
gate, consolidation, the judges) gets it the same way.

## Why

Decision 0018 put the prompt in cache order (tools, SOUL.md and the rules
first, the clock last), so the stable prefix is byte-identical from step to
step. Cached reads cost a tenth of fresh input, and a long turn re-sends the
same prefix at every step.

## Limits

- Only `ALFRED_PROVIDER=anthropic` with no `ALFRED_BASE_URL`: another endpoint
  speaking the Anthropic wire may refuse the field.
- The Claude plan route (Agent SDK) already caches by itself; nothing changes
  there, and that is the route Alfred runs on day to day.
- Prefixes under the model's minimum cacheable size are not cached and cost
  nothing extra.
- Pinned by `evals/deterministic/test_prompt_cache.py`.

## Second choice

Block-level `cache_control` on the system prompt and the last tool. More
precise, but it would mean changing the guarded loop to send `system` as
blocks, for no gain over the top-level form.
