#!/bin/bash
# Called from the reviewed checkout. Only write into the new staging directory.
set -euo pipefail
out="${1:?provide a new icon directory}"
mkdir "$out"
set_dir="$out/TollGate.iconset"
mkdir "$set_dir"
/usr/bin/shasum -a 256 -c native/macos/intel-icons.sha256
for n in 16 32 128 256 512; do
    for scale in 1 2; do
        suffix=""
        if [[ $scale == 2 ]]; then suffix="@2x"; fi
        cp "assets/design/icons/dark/TollGate-dark-$((n*scale)).png" \
           "$set_dir/icon_${n}x${n}${suffix}.png"
    done
done
/usr/bin/iconutil -c icns "$set_dir" -o "$out/TollGate.icns"
(cd "$out" && echo 'b89fb85cfa4a0e9d6dcd432307adc9ef9063513283ec32fe416035ae8de57e7b  TollGate.icns' | /usr/bin/shasum -a 256 -c -)
