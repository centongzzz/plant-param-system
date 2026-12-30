#!/usr/bin/env bash
# GLB preview static server, launchd kept-alive.
#   ./tools/glb_preview.sh start
#   ./tools/glb_preview.sh status
#   ./tools/glb_preview.sh stop
#   ./tools/glb_preview.sh url exports/x.glb
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PORT="${PORT:-8911}"
LABEL="com.flash.plant.glb-preview"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

lan_ip(){
  ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo 127.0.0.1
}

launch_loaded(){ launchctl list 2>/dev/null | awk -v l="$LABEL" '$3==l{found=1} END{exit !found}'; }

case "${1:-status}" in
  start)
    if [ ! -f "$PLIST" ]; then echo "missing plist: $PLIST"; exit 1; fi
    if launch_loaded; then
      echo "kept-alive by launchd ($LABEL) port $PORT"
    else
      launchctl load "$PLIST"; sleep 1
      echo "started via launchd, port $PORT root $ROOT"
    fi
    echo "entry: http://$(lan_ip):$PORT/web/glb_preview/index.html"
    ;;
  stop)
    if launch_loaded; then launchctl unload "$PLIST"; echo "stopped ($LABEL)"; else echo "not running"; fi
    ;;
  status)
    IP="$(lan_ip)"
    if launch_loaded && lsof -ti:"$PORT" >/dev/null 2>&1; then
      PID="$(launchctl list | awk -v l="$LABEL" '$3==l{print $1}')"
      echo "running pid=$PID port=$PORT (launchd kept-alive)"
    else
      echo "not running"
    fi
    echo "entry: http://$IP:$PORT/web/glb_preview/index.html"
    echo "model: http://$IP:$PORT/web/glb_preview/index.html?model=<glb-relative-to-root>"
    echo "root: $ROOT"
    ;;
  url)
    [ $# -ge 2 ] || { echo "usage: $0 url <glb path>"; exit 1; }
    REL="${2#"$ROOT"/}"
    echo "http://$(lan_ip):$PORT/web/glb_preview/index.html?model=../../$REL"
    ;;
  *) echo "usage: $0 start|stop|status|url <glb>"; exit 1 ;;
esac
