# 0082: The builder's records are Fox's

Date: 2026-12-10. Written by Claude Code, not Fox. This is the last part of Phase 6 of the Fox plan. Mr Nair decided that the build lessons, the journal and the decisions become Fox's, and Alfred keeps only what he needs to know about his own capabilities.

## Chosen

- **The builder's section of Alfred's persona leaves his prompt.** `session.without_builder` drops the "Workshop (/workshop turns...)" section of SOUL.md and its bullet lines when the prompt is built. The file itself is never edited, so Mr Nair can delete the section himself, or keep it. A golden diff pins that Alfred's prompt loses exactly that section and gains nothing.
- **One line per shipped job in Alfred's history.** When a job goes live, `ship.shipped_line` writes "Fox shipped job N, PR P; it is live since T" into Alfred's newest conversation (source `fox_shipped`). The line is stored as consolidated, so it never becomes a memory fact, and it quotes no brief.
- **Where each record now lives:**
  - self.db (lessons, journal, retros, eval runs) and the self card already reach only Fox's turns. Alfred's chat prompt never read them, and his /workshop is retired (0073).
  - Retrospectives (0079) write Fox's lessons.
  - `own_work` stays as Alfred's read-only view of what Fox built. Its text is unchanged, so his prompt only loses words.

## Why

Alfred is the butler and Fox is the builder. Instructions for working on code in Alfred's prompt cost tokens on every turn and invite him to build. A line per shipped job lets him answer "what's new?" without holding the builder's records.

## Second choice

- **Edit `~/.alfred/SOUL.md` to delete the section.** It lost because SOUL.md is Mr Nair's own file, under the rule against changing runtime data without asking. Filtering at load gives the same prompt and leaves the file to him.
- **Rename `own_work` to say "what Fox built".** It lost because it adds words to Alfred's prompt, and the brief allows only removals.
