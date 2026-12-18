"""The alfred -> estate rename, as one ordered, repeatable script (docs/PORT_LOG.md).

The house is now called Estate; the butler is still Alfred. The word "alfred"
means both in this repo (the package folder and the agent's id), so nothing
here replaces the bare word. Each rule below names one unambiguous shape.

    python scripts/rename_to_estate.py            apply to this checkout
    python scripts/rename_to_estate.py --count    print each rule's hit count, change nothing
    python scripts/rename_to_estate.py --files a.py b.md
                                                  only these files: for text a merge brought in
                                                  under the old names, after the package has moved

Run it once, on a branch cut before the rename, to bring that branch across.
It stops if the package has already moved: a second pass would rewrite the few
lines that name the old data folder on purpose (estate/config.py). Standard
library only.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# The record of the past, sample data, and files a rename must never touch.
SKIP = ("LICENSE", "uv.lock", "docs/PORT_LOG.md", "evals/fixtures/", "scripts/rename_to_estate.py")
# The record of decisions and builds keeps its words (Selina, ALFRED_HOME,
# ~/.alfred: that is what was true then), but the files it points at have
# moved, and the self graph joins a decision to the files it names. So here
# only the package's paths and module names are brought across.
HISTORY = ("docs/decisions/", "docs/journal/", "docs/build-logs/")
PATH_RULES = ("runtime/estate.py -> roster.py", "ops/estate.py -> housekeeping.py",
              "estate.runtime.estate", "estate.ops.estate", "from/import alfred", "-m alfred", "alfred.<module>", "'alfred.<memory|tools>'",
              "alfred/<path>", "a/alfred/<path>", "/alfred/<module>")

# (old path, new path), moved with git before any text changes.
MOVES = (
    ("alfred", "estate"),
    ("scripts/launchd/com.alfred.supervisor.plist", "scripts/launchd/com.estate.supervisor.plist"),
    ("estate/ops/static/phone/selina.js", "estate/ops/static/phone/donna.js"),
    ("estate/ops/static/phone/selina.css", "estate/ops/static/phone/donna.css"),
    ("evals/deterministic/test_phone_selina.py", "evals/deterministic/test_phone_donna.py"),
    ("evals/deterministic/test_alfred_home.py", "evals/deterministic/test_estate_home.py"),
)

# Names that keep ALFRED_: the butler's own wake word, and Python constants
# about the agent that are not settings at all.
KEEP_UPPER = "KEYWORDS|STORES|KEYS|WAKE_WORD|WAKE_ACK|WAKE_LANG"
# What sits directly inside the package folder.
TOP = ("app|config|connect|db|gateway|graph|integrations|key_locations|loop|memory|ops|"
       "runtime|services|tools|__main__|__init__|__version__")
# The app object is also called `alfred` in code, and it has these attributes.
OBJECT_ATTRS = "memory|tools"
LOOSE = "|".join(n for n in TOP.split("|") if n not in OBJECT_ATTRS.split("|"))
SUBCOMMANDS = ("dashboard|connections|connect|voice|discord|whatsapp|brief|gather|mcp|skill|"
               "evals|golden|checks|pair|phone|doctor|backup|corpus|style|import")

# A file that binds the name `alfred` to the app object: there, `alfred.memory`
# is an attribute, so only quoted module paths are renamed.
BINDS = re.compile(r"\balfred\s*(?:=[^=]|:\s*\w|,|\))|\bas alfred\b|\bfor alfred\b|\(alfred\b")

RULES: tuple[tuple[str, str, str], ...] = (
    # --- Selina is now Donna (the agent id stays "oracle") ---
    ("Selina -> Donna", r"Selina", "Donna"),
    ("selina -> donna", r"selina", "donna"),
    ("SELINA -> DONNA", r"SELINA", "DONNA"),
    # --- settings ---
    ("ALFRED_* -> ESTATE_*", rf"(?<![A-Z0-9_])ALFRED_(?!(?:{KEEP_UPPER})\b)", "ESTATE_"),
    # --- the background service ---
    ("com.alfred. -> com.estate.", r"\bcom\.alfred\.", "com.estate."),
    # --- the data folder ---
    (".alfred -> .estate", r"(?<![A-Za-z0-9_)\]])\.alfred(?![A-Za-z0-9_])", ".estate"),
    # --- the package ---
    ("from/import alfred", r"\b(from|import)(\s+)alfred\b", r"\1\2estate"),
    ("-m alfred", r"(-m\s+|\"-m\",\s*\")alfred\b", r"\1estate"),
    ("alfred.<module>", rf"(?<![\w.])alfred\.(?=(?:{LOOSE})\b)", "estate."),
    ("'alfred.<memory|tools>'", rf"(?<=[\"'`])alfred\.(?=(?:{OBJECT_ATTRS})\b)", "estate."),
    ("alfred/<path>", rf"(?<![\w./-])alfred/(?=(?:{TOP})\b|[a-z_0-9]+\.(?:py|toml|json|md)\b|\*|[`\"'\s),:;]|$|\.\s|\.$)",
     "estate/"),
    ("/alfred/<module>", rf"(?<!agents)/alfred/(?=(?:{TOP})\b)", "/estate/"),
    # a git diff's a/ and b/, ./, an f-string's {repo}/, and a tab or newline escape
    ("a/alfred/<path>", r"(?:(?<=\ba)|(?<=\bb)|(?<=\.)|(?<=\}))/alfred/(?=[a-z_0-9]+[./])", "/estate/"),
    ("\\talfred/<path>", r"(?<=\\[tn])alfred/(?=[a-z_0-9]+[./])", "estate/"),
    ('/ "alfred"', r"(?<!\"agents\" )(?<!\"code\" )(?<!harness )/ (['\"])alfred\1", r"/ \1estate\1"),
    # --- two modules that shared the house's new name (Vinay's pick, 2026-12-10) ---
    ("runtime/estate.py -> roster.py", r"\bestate/runtime/estate\.py", "estate/runtime/roster.py"),
    ("ops/estate.py -> housekeeping.py", r"\bestate/ops/estate\.py", "estate/ops/housekeeping.py"),
    ("estate.runtime.estate", r"\bestate\.runtime\.estate\b", "estate.runtime.roster"),
    ("estate.ops.estate", r"\bestate\.ops\.estate\b", "estate.ops.housekeeping"),
    # --- the house's command (bare `alfred` stays: it is the butler's) ---
    ("alfred <subcommand>", rf"(?<![\w./-])alfred (?=(?:{SUBCOMMANDS})\b)", "estate "),
    # --- small labels ---
    ("alfred-sandbox-", r"\balfred-sandbox-", "estate-sandbox-"),
    ("backup file name", r"\balfred-(?=<time>|YYYYMMDD|\{stamp\})", "estate-"),
    ("alfred-dashboard", r"\"alfred-dashboard\"", '"estate-dashboard"'),
    ("service.name", r"\"service\.name\": \"alfred\"", '"service.name": "estate"'),
)
# In a file with no `alfred` object, an unquoted alfred.memory / alfred.tools
# is a module path too (comments and docstrings name them that way).
UNBOUND = ("alfred.<memory|tools>, no app object", rf"(?<![\w.])alfred\.(?=(?:{OBJECT_ATTRS})\.[a-z_])", "estate.")


def tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout
    return [p for p in out.decode().split("\0") if p]


def move() -> None:
    for old, new in MOVES:
        if (ROOT / old).exists() and not (ROOT / new).exists():
            subprocess.run(["git", "mv", old, new], cwd=ROOT, check=True)


def rewrite(apply: bool, only: list[str] | None = None) -> dict[str, int]:
    counts: dict[str, int] = {}
    for rel in only if only is not None else tracked():
        if rel.startswith(SKIP) or rel in SKIP:
            continue
        path = ROOT / rel
        if not path.is_file() or path.is_symlink():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue   # a font, an image, a sound
        new = text
        rules = [r for r in RULES if r[0] in PATH_RULES] if rel.startswith(HISTORY) else list(RULES)
        if not (rel.endswith(".py") and BINDS.search(text)):
            rules.append(UNBOUND)
        for name, pattern, repl in rules:
            new, n = re.subn(pattern, repl, new, flags=re.MULTILINE)
            if n:
                counts[name] = counts.get(name, 0) + n
        if apply and new != text:
            path.write_text(new, encoding="utf-8")
    return counts


def main(argv: list[str]) -> int:
    apply = "--count" not in argv
    if "--files" in argv:
        for name, n in rewrite(apply, argv[argv.index("--files") + 1:]).items():
            print(f"{n:6d}  {name}")
        return 0
    if not (ROOT / "alfred").is_dir():
        print("Already renamed: there is no alfred/ folder here. Nothing was changed.")
        return 0
    if apply:
        move()
    for name, n in rewrite(apply).items():
        print(f"{n:6d}  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
