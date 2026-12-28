#!/bin/sh
# build the PC renderer (Linux or WSL): build/roast (Freedoom art) and build/roast_plain
set -e
cd "$(dirname "$0")/.."
mkdir -p build
SRC="core/sb.c core/gfx.c core/roast.c core/assets.c native/main.c"
FLAGS="-O2 -Wall -Wextra -Wno-unused-parameter -std=gnu11"
gcc $FLAGS -DSB_FREEDOOM -o build/roast $SRC core/assets_fb.c -lm
gcc $FLAGS -o build/roast_plain $SRC -lm
echo built build/roast build/roast_plain
