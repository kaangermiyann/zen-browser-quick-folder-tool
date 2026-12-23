#!/bin/sh
set -e
cd "$(dirname "$0")"
rm -f quick-folder.xpi
zip -qX quick-folder.xpi manifest.json background.js options.html options.js experiment/api.js experiment/schema.json
unzip -l quick-folder.xpi
