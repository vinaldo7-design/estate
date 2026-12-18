# The build journal

Each workshop session ends by writing one JSON file here and committing it with
the work. `estate/runtime/selfmem.py` imports each file once, when the store
opens, into the `journal` table of `~/.alfred/self/self.db`. The file name
without `.json` is the entry's key, so name it `YYYY-MM-DD-what-was-built`.

## The fields

```json
{
  "date": "2026-12-08",
  "asked": "The owner asked for a scoreboard of every eval run.",
  "changed": "Added the eval_runs table and a pytest hook that fills it.",
  "outcome": "Committed on the branch, waiting for review.",
  "hard": "The baseline was red until the provider was pinned.",
  "before": {"passed": 1687, "failed": 0},
  "after": {"passed": 1712, "failed": 0},
  "branch": "alfred/scoreboard",
  "commit": "125785c",
  "relates_to": ["estate/runtime/selfmem.py", "evals/conftest.py"],
  "lessons": [
    {"text": "Pin the provider in the evals before trusting a red baseline.",
     "evidence": "make eval went from 130 failures to 0 at commit 125785c.",
     "source": "test_result", "confidence": 0.8,
     "relates_to": ["evals/conftest.py"]}
  ],
  "skills": [
    {"name": "red-baseline", "when_to_use": "The first eval run is red.",
     "steps": ["Read one traceback.", "Fix the shared cause.", "Run make eval."],
     "evidence": "Worked at commit 125785c."}
  ]
}
```

`asked`, `changed` and `outcome` are required. Every other field is optional.

## The rules the import enforces

- **Nothing about a person.** Write "the owner", never a name. A file that
  holds a name, an email address, a phone number or a home-folder path is
  skipped whole.
- **A lesson is one sentence** of at most 240 characters, with evidence, a
  confidence from 0 to 1, and a `source` of `test_result`, `commit`, `merge`,
  `decline` or `owner_words`. A lesson with another source is skipped.
- **A lesson arrives as a candidate.** Only the owner confirms it.
- **`relates_to` holds paths inside the repo,** such as a file, a test or a
  decision record.

`evals/deterministic/test_self_journal.py` imports every file in this folder,
so a file that would be skipped fails `make eval`.
