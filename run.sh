#!/usr/bin/with-contenv bashio
set -euo pipefail

cd /opt/ha-history
exec /opt/venv/bin/python -m ha_history.addon
