# 0048: Hearing as he talks: Parakeet streaming, Smart Turn for the end, the gate started early

**Date:** 2026-12-09

## Spec

A call transcribes while the owner talks and decides he has finished from how he
speaks, not from a fixed quiet. Three parts, each pinned by a deterministic eval
with fakes (no model is downloaded in the workshop):

1. **Streaming speech-to-text.** `parakeet-mlx` (Apache-2.0) runs NVIDIA's
   Parakeet TDT 0.6B v3 (CC-BY-4.0). The dashboard call sends a piece of audio
   every 320 ms while he speaks (clamped to 200 to 500 ms); the server keeps
   one running transcript per call. Whisper is removed everywhere: the
   dependency, `Ears`, the wake-word scout, the dashboard's model, its settings
   and docs. Without the `[voice]` extra a call says speech is off.
2. **End of turn.** After 200 ms of quiet, Pipecat's Smart Turn v3 (BSD-2-Clause)
   is asked whether he has finished. A score of 0.5 or more ends the turn;
   below that the call keeps listening, up to a hard cap of 2 s of quiet.
3. **The gate early.** Once the running transcript is four words or more and
   the same on two pieces in a row, the memory gate (decision 0044's
   `start_gate`) starts on it. At the end, if the final words are the same
   (ignoring case, punctuation and fillers) the early decision is kept for the
   final text; otherwise the gate runs again on the final text.

Files: `estate/gateway/hearing.py` (new), `estate/gateway/voice.py`,
`estate/ops/dashboard.py`, `estate/memory/__init__.py`,
`estate/ops/static/js/call.js`, `pyproject.toml`, docs. `estate/loop/agent.py`
is untouched: the gate runs in `Memory`, before the loop. Done means the new
evals pass and `make eval` is green.

## Chosen

- **Parakeet weights: the 8-bit MLX build**,
  `transcriber-app/parakeet-tdt-0.6b-v3-mlx-8bit` (744 MB, a third-party
  quantisation of `mlx-community/parakeet-tdt-0.6b-v3`; its card reports WER
  within noise of fp32). `mlx-community` publishes no int8 build, and
  `parakeet_mlx.from_pretrained` does not read the card's `quantization`
  block, so `hearing.load_parakeet` builds the model from its config, applies
  `mlx.nn.quantize` to the layers whose weights carry `.scales`, then loads
  the weights. `ALFRED_PARAKEET_MODEL=mlx-community/parakeet-tdt-0.6b-v3`
  switches to the official 2.5 GB build if the 8-bit load fails.
- **Smart Turn through onnxruntime, not Pipecat.** Pipecat pulls its whole
  framework; the model is one ONNX file. Its input is Whisper's 80-bin
  log-mel of the last 8 s; that is computed with numpy in `hearing.log_mel`,
  so `transformers` is not needed either. File: `smart-turn-v3.0.onnx` from
  `pipecat-ai/smart-turn-v3` (`ALFRED_SMART_TURN_FILE` changes it).
- **The end-of-turn decision is a pure function**, `end_of_turn(silence_ms,
  score)`: under 200 ms, listen; at 2000 ms or more, end; with a score,
  end at 0.5 or more, else hold; with no score (the turn model would not
  load), end at 700 ms, the old fixed wait, so a broken download never hangs
  a call.
- **The page still finds quiet with its level check** (the VAD here). It
  sends a piece every 320 ms of audio, and one at once when quiet first
  reaches 200 ms, so the first question is asked on time. If the server does
  not answer, the page ends the turn itself at 2 s of quiet.
- **Models download on first use**, by the dashboard process, into the
  Hugging Face cache, through `huggingface_hub` (declared in `[voice]`).
- **One speech model.** The mic button, the phone's `/phone/api/voice` and
  `make voice` (with its wake-word scout) use the same Parakeet, whole-clip.

## Why

Real assistants stream recognition and use a learned end-of-turn model because
a fixed quiet is wrong both ways: too long after a finished question, too short
for a pause mid-thought. Parakeet emits words as audio arrives, so the final
transcript is ready one short piece after he stops, instead of after a whole
clip is decoded. Starting the gate during speech removes its ~2 s from the
critical path when the words do not change at the end.

## Second choice

- **Official bf16 weights (2.5 GB).** Loads with `from_pretrained` as is, but
  three times the download and memory for no measured accuracy gain.
- **Pipecat's `LocalSmartTurnAnalyzerV3`.** The reference code, but it brings
  the framework and `transformers` for one feature extractor.
- **A WebSocket for the pieces.** Lower overhead per piece, but the dashboard
  is stdlib `http.server`; one JSON POST per 320 ms is fine on localhost.
- **Streaming on the phone call too.** The phone page has its own barge-in
  and handset logic (decision 0047), so it was left for a follow-up. Done
  since, in decision 0049.

## Before and after, on the fixture

Measured by `evals/deterministic/test_hearing.py::test_latency_on_the_fixture`
on a fixture WAV built in the test (1.2 s of voiced tone, then 2.5 s of quiet,
16 kHz), with fakes that charge fixed costs on a fake clock. The costs are
stated, not measured on this Mac: no model can be downloaded in the workshop.
Assumed: Whisper `base` decodes a 1.2 s clip in 300 ms; a Parakeet piece
decodes in 30 ms; Smart Turn takes 65 ms; the gate takes 2100 ms (decision
0046's traces). The level check steps every 85 ms on both.

| From end of speech to | Before (700 ms wait, Whisper) | After (Smart Turn, Parakeet, early gate) |
|---|---|---|
| final transcript | 1065 ms | 350 ms |
| turn handed to the model, one breath | 3165 ms | 2385 ms |
| turn handed to the model, a 600 ms pause mid-thought, then "um" | 3165 ms | 1450 ms |
| turn handed to the model, words changed after the early gate | 3165 ms | 2450 ms (350 + a fresh 2100 ms gate) |

What the early gate can and cannot do: "stable" means the same words on two
pieces in a row, which happens when he pauses, not while he is talking. In one
breath the transcript is first stable on the quiet piece that also ends the
turn, so the gate starts with the end decision: 715 ms earlier than before,
but not overlapping his speech. It overlaps only a pause mid-thought (Smart
Turn says "hold"), as in the second row. Starting it on a still-growing
transcript would almost always need a second run, which costs a model call and
saves nothing.

## Not checked

- No model has run: the 8-bit load path (`nn.quantize` before `load_weights`),
  `parakeet_mlx.utils.from_config`, the streaming API and Smart Turn's file
  name and input name (`input_features`) are written from their docs and
  cards, not tried. `log_mel` is checked for shape only, not against
  transformers' extractor. If the 8-bit load fails, set
  `ALFRED_PARAKEET_MODEL=mlx-community/parakeet-tdt-0.6b-v3`.
- MLX is run from one request thread at a time (`_model_lock`); whether it
  minds the model being loaded on the warm thread is untested.
- `call.js` was not run: the workshop machine has no `node` or browser.
- `.env.example` is protected in the workshop, so its Whisper lines
  (`ALFRED_WHISPER_MODEL`, `ALFRED_WHISPER_LANG`, `ALFRED_WHISPER_PROMPT`,
  `ALFRED_WAKE_LANG`) are still there and the two new settings are not.

The real numbers come from a real call: each `/api/voice/stream` answer that
ends a turn carries `timing` (ms from the first quiet piece to the final
text), which the page logs to the console.
