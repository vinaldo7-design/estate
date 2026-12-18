# 0034: Heavy helpers start on demand, and the voice server decodes in a stream

**Date:** 2026-12-08

## Why

The owner asked whether the helper services on the Mac Studio slow Alfred
down. They were measured idle and under load on 2026-12-08:

| Service | Idle | Under load |
|---|---|---|
| Dashboard, with Whisper inside it | 0.5 GB | Whisper adds 0.4 GB and loads in under a second |
| Voice server (MLX-Audio, Qwen3-TTS 1.7B 8-bit) | 3.4 GB | 8 GB for one sentence, 12 GB for a one-minute line, 25 GB for eight lines at once, 44 GB once |
| SearXNG container | 120 MB | a search takes 1.2 s |
| Crawl4AI container | 360 MB (3 GB cap) | ready 5 s after a start |
| OrbStack, which runs both containers | 2 to 5 GB | |

The voice server's idle 3.4 GB is its model weights (2.95 GB in MLX) and
nothing else. It loads no model it does not use: `/v1/models` lists only the
Qwen3-TTS model, and Whisper runs in the dashboard, not in this server. The
cache MLX keeps after a request is under 0.15 GB.

Two things made the peaks:

1. **The whole line is decoded in one pass.** When it clones a voice,
   Qwen3-TTS in MLX-Audio decodes the reference clip's codes and every
   generated code through the speech tokenizer at once
   (`_decode_icl_generated_codes`). That pass grows with the length of the
   line. With `stream: true` the same model decodes a few seconds at a time,
   and its peak stays at 4.7 GB for a 4-second line and for a 50-second one.
2. **The server batches lines that arrive together.** Its default
   `--tts-max-batch-size` is 8. Eight lines at once took it to 25 GB. The 44 GB
   peak came from bursts of requests during voice testing, as the server log
   shows: runs of consecutive connections.

## Chosen

1. **Alfred asks for a streamed reply** (`stream: true` in
   `mlx_speech_request`) and joins the WAV parts the server sends back to back
   (`join_wavs` in `estate/gateway/voice.py`). The caller still gets one WAV.
2. **The server takes one line at a time.** `scripts/voice_server.sh start`
   runs it with `--tts-max-batch-size 1`. Alfred never sends two lines at once:
   the phone and the dashboard speak a reply line by line, in order.
3. **Heavy helpers start on demand.** With `ALFRED_ON_DEMAND=on`,
   `estate/services.py` starts a service listed in `estate/services.toml` when
   Alfred needs it, and the dashboard stops it once it has gone unused for 30
   minutes. The voice server and Crawl4AI are listed. Valhalla and a local
   model have commented entries to fill in when they land. The dashboard,
   SearXNG, Tailscale and madhuram stay up: they are cheap, and search runs on
   most turns.
4. **The voice cold start is hidden.** Transcribing speech and opening the
   phone app both start a stopped voice server in the background, and it
   loads its model as soon as it answers. A reply usually takes longer than
   that 10-second start.

## Measured after

The same three lines and the same burst of eight, on a test server on port
8881 started the new way:

| | Before | After |
|---|---|---|
| Idle | 3.4 GB | 3.5 GB |
| One sentence | 8 to 10 GB | 7.4 GB peak, which is the model load |
| One-minute line | 12 GB | 7.4 GB |
| Eight lines at once | 25 GB | 7.4 GB, spoken one after another in 17 s |
| A 17-second line | 3.5 s | 2.1 s |

The voice sounds the same. For one 12-second line with the same seed, the
streamed and the whole-line audio have the same length and a correlation of
0.994, and neither has clicks at the joins.

## Second choice

- **A smaller model.** MLX-Audio publishes Qwen3-TTS 1.7B at 4, 5 and 6 bits
  and a 0.6B model. A 4-bit model would save about 1.3 GB while it is loaded,
  and with on-demand stopping it is loaded only during use. Changing the model
  changes the voice, so it waits for the owner to hear samples.
- **Patching MLX-Audio** to decode in chunks when it is not streaming. The
  server lives outside this repo, and a patch would be lost on its next
  upgrade.
- **An MLX memory limit.** Streaming already keeps the peak flat. A limit set
  with `mx.set_memory_limit` would need a wrapper around the server's own
  entry point.

## Risks, and the fallback

A service stopped by the idle check makes its next user wait for the start.
If a start fails, Alfred behaves as when the service is down today: the voice
falls back to macOS `say` or the phone's own voice, and `read_page` keeps the
plain fetch. Unset `ALFRED_ON_DEMAND` to keep every service up, as before.
