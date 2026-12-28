#!/bin/sh
# build the T48 tools (Linux or WSL). First get and build minipro:
#   git clone https://gitlab.com/DavidGriffith/minipro && make -C minipro
# then: MINIPRO=/path/to/minipro sh build.sh
set -e
cd "$(dirname "$0")"
M="${MINIPRO:-$HOME/src/minipro}/src"
mkdir -p build
for t in eprom_bb rtc_bb sst_id contact_scan; do
    gcc -O2 -I "$M" -o build/$t $t.c "$M/libminipro.a" $(pkg-config --cflags --libs libusb-1.0) -lz -lm
    echo built build/$t
done
