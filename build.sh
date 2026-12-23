#!/bin/sh
set -e
cd "$(dirname "$0")"
rm -f klasore-ekle.xpi
zip -qX klasore-ekle.xpi manifest.json background.js options.html options.js experiment/api.js experiment/schema.json
unzip -l klasore-ekle.xpi
