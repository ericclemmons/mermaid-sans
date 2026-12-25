#!/bin/sh
# Builds tools/meter: HarfBuzz as Chrome 159 and Firefox 162 have it, plus a counter for the work it does.
set -e
cd "$(dirname "$0")"
commit=c8f3caa93552614c7f2dac71d506671fbe07dacf
if [ ! -d harfbuzz ]; then
  mkdir harfbuzz
  curl -sL "https://github.com/harfbuzz/harfbuzz/archive/$commit.tar.gz" | tar xz --strip-components 1 -C harfbuzz
fi
c++ -std=c++17 -O2 -fno-exceptions -Iharfbuzz/src meter.cc -o meter
echo "built tools/meter"
