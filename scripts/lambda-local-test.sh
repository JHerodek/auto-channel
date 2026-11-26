#!/usr/bin/env bash
# Teste local da imagem do render Lambda (F6-T03a) com o emulador de runtime (RIE) do contêiner.
# Sem AWS, sem banco e sem credenciais: o contêiner recebe só o evento e URLs de loopback.
#
# Uso (na raiz do repositório, com a imagem já construída ou construindo-a aqui):
#   bash scripts/lambda-local-test.sh
# Pré-requisitos: docker, python3, curl e um ffmpeg para gerar o clipe de entrada
# (usa tools/ffmpeg/bin/ffmpeg do scripts/fetch-ffmpeg, ou o ffmpeg do sistema).
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="autochannel-lambda-render"
CONTAINER="ac-lambda-render-test"
PORT=9000
FRAMES=90
WORK="$(mktemp -d)"
PIDS=()

cleanup() {
  docker rm -f "$CONTAINER" >/dev/null 2>&1 || true
  for pid in "${PIDS[@]:-}"; do kill "$pid" 2>/dev/null || true; done
  rm -rf "$WORK"
}
trap cleanup EXIT

FFMPEG_BIN="$ROOT/tools/ffmpeg/bin/ffmpeg"
[ -x "$FFMPEG_BIN" ] || FFMPEG_BIN="ffmpeg"

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  docker build -f "$ROOT/infra/lambda-render/Dockerfile" -t "$IMAGE" "$ROOT"
fi

# Os servidores de teste escutam só no IP da rede bridge do Docker (não em 0.0.0.0).
# No Docker Desktop (Windows/macOS) esse IP não existe no host: defina BIND_IP=127.0.0.1 e
# URL_HOST=host.docker.internal (o contêiner alcança o host por esse nome).
HOST_IP="$(docker network inspect bridge -f '{{(index .IPAM.Config 0).Gateway}}')"
BIND_IP="${BIND_IP:-$HOST_IP}"
URL_HOST="${URL_HOST:-$HOST_IP}"
mkdir -p "$WORK/in" "$WORK/out"

"$FFMPEG_BIN" -y -hide_banner -loglevel error \
  -f lavfi -i "testsrc=duration=3:size=320x240:rate=30" \
  -c:v libx264 -pix_fmt yuv420p "$WORK/in/clip.mp4"

# Receptor PUT mínimo: grava o corpo da requisição em $WORK/out/output.mp4.
cat > "$WORK/put_receiver.py" <<'PY'
import http.server, os, sys

class Receiver(http.server.BaseHTTPRequestHandler):
    def do_PUT(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        with open(os.path.join(sys.argv[2], "output.mp4"), "wb") as out:
            out.write(body)
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass

http.server.ThreadingHTTPServer((sys.argv[1], int(sys.argv[3])), Receiver).serve_forever()
PY

python3 -m http.server 8801 --bind "$BIND_IP" --directory "$WORK/in" >/dev/null 2>&1 &
PIDS+=($!)
python3 "$WORK/put_receiver.py" "$BIND_IP" "$WORK/out" 8802 &
PIDS+=($!)

# Nenhuma variável de ambiente AWS é passada ao contêiner.
docker run -d --name "$CONTAINER" -p "$PORT:8080" "$IMAGE" >/dev/null

for _ in $(seq 1 30); do
  if curl -s -o /dev/null "http://localhost:$PORT/2015-03-31/functions/function/invocations" -XPOST -d '{}'; then
    break
  fi
  sleep 1
done

cat > "$WORK/evento.json" <<JSON
{"job_id": "local-test",
 "args": ["-i", "{input0}", "-frames:v", "$FRAMES", "-c:v", "libx264", "-pix_fmt", "yuv420p", "{output}"],
 "inputs": [{"name": "input0", "url": "http://$URL_HOST:8801/clip.mp4"}],
 "output": {"url": "http://$URL_HOST:8802/output.mp4", "key": "render/local/local-test/output.mp4"},
 "expect": {"frame_count": $FRAMES, "segment_hash": null}}
JSON

curl -s -XPOST "http://localhost:$PORT/2015-03-31/functions/function/invocations" \
  -d @"$WORK/evento.json" > "$WORK/resposta.json"
cat "$WORK/resposta.json"
echo

python3 - "$WORK/resposta.json" "$FRAMES" "$WORK/out/output.mp4" <<'PY'
import json, os, sys
resposta = json.load(open(sys.argv[1], encoding="utf-8"))
esperado = int(sys.argv[2])
if resposta.get("status") != "ok" or resposta.get("frame_count") != esperado:
    sys.exit(f"falhou: {resposta}")
if not os.path.getsize(sys.argv[3]) > 0:
    sys.exit("falhou: o receptor não gravou a saída")
print(f"status: {resposta['status']}")
print(f"frame_count: {resposta['frame_count']} (esperado {esperado})")
PY
