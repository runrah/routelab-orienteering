#!/bin/sh
# Builds dist/site/gen, the part of the website that makes maps from laser data. Run after `npm run build`.
#   sh tools/build_generator.sh [folder with trees.json, trees.bin, unet.json and unet.onnx]
set -eu
root=$(cd "$(dirname "$0")/.." && pwd)
version=314.0.8
sum=ce4ac9b450c22b1cee278ddda7c12ee5b83acb1f967d0675fff189be6739e574
cache="$root/node_modules/.cache/pyodide-$version"
if [ ! -f "$cache/pyodide/pyodide-lock.json" ]; then
  mkdir -p "$cache"
  curl -fL --retry 3 -o "$cache/release.tar.bz2" "https://github.com/pyodide/pyodide/releases/download/$version/pyodide-$version.tar.bz2"
  echo "$sum  $cache/release.tar.bz2" | sha256sum -c -
  tar -xjf "$cache/release.tar.bz2" -C "$cache"
fi
python3 "$root/tools/pack_generator.py" "$cache/pyodide" "$root/dist/site/gen" "$@"
