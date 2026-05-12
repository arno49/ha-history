#!/usr/bin/env sh
set -e

echo 'Copy exports from remote'
rsync -rltv --no-perms --no-owner --no-group \
  ha:/share/ha-history/ share/


echo 'Update addon source'
rsync -rltv --no-perms --no-owner --no-group --omit-dir-times --delete \
  --exclude '.git/' \
  --exclude 'share/' \
  ./ ha:/addons/ha-history-export/
