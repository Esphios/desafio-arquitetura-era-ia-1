#!/bin/sh
# Sobe o proxy e, em paralelo, cria as chaves. O healthcheck só passa depois das chaves.
set -eu
rm -f /tmp/keys-ready
python /gateway/bootstrap.py &
exec litellm --config /gateway/config.yaml --port 4000 --telemetry False
