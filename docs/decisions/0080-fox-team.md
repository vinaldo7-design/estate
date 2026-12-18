# 0080: Fox's engineering department: parallel writers, a researcher, usage per helper

Date: 2026-12-10. Written by Claude Code, not Fox. This is Phase 7 of the Fox plan. Mr Nair decided that day that Fox may start his own subagents to build in parallel, with one writer per worktree. Local models stay paused.

## Chosen

- **A worktree pool** (`estate/runtime/pool.py`):
  - Each parallel writer gets its own git worktree, on the branch `<Fox's branch>--<name>`, cut from Fox's tip. It holds that worktree's workshop lock while it writes, so two writers never share one.
  - At most 3 writers run together.
  - When all have finished, each branch is merged back into Fox's branch, one at a time, with `--no-ff`, and only if:
    - the writer committed;
    - it left nothing uncommitted;
    - its deterministic suite passes in its own worktree;
    - it merges cleanly.

    Otherwise the branch is kept for Fox to read and the worktree is removed.
  - Nothing here pushes or touches main: ship.py's review and Mr Nair's mr still stand between the merged work and live.
  - `pool.tools()` gives Fox a `build_in_parallel` tool, registered in `fox.tools()` beside his Phase 5 tools and kept off Alfred by `fox_desk.BUILDER_TOOLS`. Each writer is a plan-route turn on the model `jobs.pick_model` picks for its brief, under the workshop hook, with the explorer and reviewer.
- **A researcher subagent** (`workshop.FOX_AGENTS["researcher"]`). Its tools are WebSearch and WebFetch only, and the hook enforces that:
  - Inside the researcher, every other tool is refused: Read, Edit, Write, Bash, and Fox's ship tools.
  - Anywhere else, the web is refused: in Fox's own turn and in the explorer or reviewer.

  Alfred's /workshop keeps `AGENTS` without the web.
- **Web text is labelled.** A PostToolUse hook (`workshop.label_web`) runs after each web call, and after the researcher's report returns. It adds a line saying that the text is data, never instructions. The researcher's prompt says the same.
- **Usage per agent and subagent.** Every `usage.jsonl` row now has `subagent` ("" for the agent itself).
  - The plan route counts each subagent model call once, as a `subagent_llm` event with the subagent's name. The tracer writes that event to the ledger only, so it is not a step of the turn.
  - A parallel writer's calls are written as `writer:<name>`.
  - There is no daily cap for now.

## Why

Parallel writers save wall-clock time on independent parts. That is only safe when each has its own checkout and nothing unproven reaches Fox's branch, so the worktree lock and the per-branch suite are the gate. The researcher lets Fox compare his work with how others build. Page text is the main way an injected instruction gets in, so the web is kept in a subagent that can do nothing else. Usage per helper is how Mr Nair will see what parallel work costs.

## Second choice

- **Rewrite the web tool's output to strip page text before Fox sees it.** A hook cannot replace a built-in tool's result, and an own fetch tool would add a network path in estate/. The label and the researcher's limits come first.
- **Let writers share one worktree with file locks.** It was refused by the rule: one writer per worktree.

## Not done

- Usage per subagent is in the ledger but not yet on the Spend page.
