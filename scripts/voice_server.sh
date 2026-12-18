#!/bin/zsh
# Start or stop the cloned-voice server (MLX-Audio with Qwen3-TTS) on
# 127.0.0.1:8880. estate/services.toml runs it when ESTATE_ON_DEMAND=on; it
# also works by hand.
#
#   scripts/voice_server.sh start   start it unless it already answers
#   scripts/voice_server.sh stop    stop the server this script started
#
# ESTATE_TTS_HOME is the server's folder (default ~/.local/share/alfred-tts):
# its .venv, its hf model cache, server.pid and server.log.
#
# --tts-max-batch-size 1: Alfred sends one line at a time. The server's default
# of 8 batches lines that arrive together, and eight at once took the server
# to 25 GB (decision 0034).
set -e
D=${ESTATE_TTS_HOME:-$HOME/.local/share/alfred-tts}
PORT=8880
PID=$D/server.pid

case "$1" in
  start)
    curl -s -m2 -o /dev/null http://127.0.0.1:$PORT/docs && exit 0
    cd $D
    HF_HOME=$D/hf nohup $D/.venv/bin/mlx_audio.server --host 127.0.0.1 --port $PORT \
      --tts-max-batch-size 1 >> $D/server.log 2>&1 &
    echo $! > $PID
    ;;
  stop)
    [[ -f $PID ]] || exit 0
    P=$(cat $PID)
    # Only a process that is the voice server: a stale pid may be anything now.
    if ps -o command= -p $P 2>/dev/null | grep -q mlx_audio.server; then
      kill $P
      for _ in 1 2 3 4 5 6 7 8 9 10; do kill -0 $P 2>/dev/null || break; sleep 0.5; done
      kill -0 $P 2>/dev/null && kill -9 $P
    fi
    rm -f $PID
    ;;
  *)
    echo "Usage: $0 start|stop" >&2; exit 2
    ;;
esac
