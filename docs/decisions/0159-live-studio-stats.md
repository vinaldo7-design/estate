# 0159: live Mac Studio stats on the Command page

Date: 2026-12-11

The owner asked to see the Mac Studio's stats live on the dashboard. The Studio
panel already shows processor, memory and storage, and the Command page already
asks for its data every five seconds. The panel gains four things: the macOS
memory pressure level beside the used percentage, GPU use, the models loaded in
memory with their sizes, and the job Fox is building with its elapsed time.

Files: `estate/ops/macstats.py` (new, every read), `estate/ops/command.py` and
`estate/ops/dashboard.py` (wiring), `estate/ops/static/views/command.js` and
`command.css` (drawing), and one eval for each part.

Done means: each reader parses a faked source, a missing source shows as
absent, nothing raises, every read has a time limit, nothing is started or
stopped, and no dependency is added.

## Chosen

The new fields travel in the `studio` block of `GET /api/command`:

| Field | Shape | Source |
|---|---|---|
| `pressure` | `"normal"`, `"warning"`, `"critical"` or null | `sysctl -n kern.memorystatus_vm_pressure_level` (1, 2, 4) |
| `gpu` | 0 to 100, or null | `ioreg`, AGXAccelerator, `"Device Utilization %"`, no sudo |
| `models` | list of `{"name", "from", "bytes"}`, empty when nothing is loaded | below |
| `job` | `{"id", "title", "elapsed_s"}` or null | table `jobs` in `state.db`, opened read-only |

The models come from three places, each asked only with a read:

- Voice: `GET http://127.0.0.1:8880/v1/models`, which lists what the voice
  server has loaded (decision 0034). Never `POST`, which loads a model.
- Speech to text: the dashboard holds it in its own process, so it passes the
  model's name when it is loaded.
- Ollama: `GET http://127.0.0.1:11434/api/ps`, which gives each model's size.

Ollama reports its own size. For the other two the size is that of the model's
files in the Hugging Face cache on disk, which is close to what the weights take
in memory but is not a measure of the process. It is null when the files are not
found.

## Why

- The page already polls, so no new route, request or timer is needed.
- `command.py` is already over the size limit, so the reads get their own module.
- The sysctl value is the level macOS itself acts on. `memory_pressure` prints a
  free percentage and `vm_stat` prints page counts, so either would mean
  inventing the thresholds.
- A field that cannot be read is null and the page leaves it out, which is how
  the rest of the page already behaves.

## Second choice

A separate `GET /api/studio` polled every two seconds. It would be a little
fresher, but it adds a route and a second timer for a panel whose numbers do not
change meaningfully inside five seconds.
