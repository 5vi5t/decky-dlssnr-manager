#!/usr/bin/env bash
# Build only the DXGI/ReShade route, in a disposable copy of the pinned tree.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
ref=5f099e2e4098c85ab79ca2c665aabdc9ac8d25bc
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
if [[ $# == 0 ]]; then
    git init -q "$work/source"
    git -C "$work/source" fetch --depth 1 https://github.com/mauri870/DLSSNR-RDNA3.git "$ref"
    set -- "$work/source"
fi
git -C "$1" archive "$ref" | tar -x -C "$work"
cd "$work"
patch -p1 < "$root/scripts/reshade-only.patch"
bash fetch_deps.sh
unset NR_MODEL NR_INT4 NR_PROGRAMS_ONLY
for gpu in rdna4 rdna3; do
    for arch in x86_64 i686; do
        NR_GPU=$gpu NR_ARCH=$arch bash linux/build/build_package.sh "artifacts/$gpu-$arch"
    done
done
python3 "$root/scripts/assemble-runtime.py" linux/package/decky-*.tar.gz --output "$root/runtime"
mkdir -p "$root/runtime/licenses"
cp LICENSE "$root/runtime/licenses/DLSSNR-AMD.txt"
cp linux/shaders/passes/include/fsr1/LICENSE.txt "$root/runtime/licenses/FSR1.txt"
for lib in minhook imgui; do
    cp "artifacts/ref/DLSS5-Feeder/external/$lib/LICENSE.txt" "$root/runtime/licenses/$lib.txt"
done
