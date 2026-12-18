# Agent skills

Procedures each agent follows at a fixed moment, one folder per agent and one
`SKILL.md` per procedure (Anthropic's Agent Skills format: `name` and
`description` frontmatter, then the steps). Unlike `skills/` at the repo root,
these are not matched against a message: code loads the one a step needs
(decision 0271).

| Agent | Skill | Loaded when |
|---|---|---|
| Gordon | `review-pr` | every PR review and every second look |
| Fox | `answer-review` | a job starts a turn with Gordon's findings |
| Fox | `describe-pr` | Fox opens or updates a pull request |
| Donna | `write-finding` | Donna writes a finding or answers a request |
| Alfred | `explain-a-card` | Alfred raises a card for the owner to approve |

A persona file (`personas/*.md`) says who the agent is and is always loaded.
A skill says how to do one job well and is loaded only for that job. Keep each
under 600 words: the body is paid for as prompt tokens every time it loads.
