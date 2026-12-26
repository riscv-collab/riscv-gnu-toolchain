#!/bin/sh
# Install the host compiler and the build tools with pixi. Only for use by
# configure, so this must not need anything that pixi installs.
#
# Usage: setup.sh <directory> <library prefix>
#
# <directory>/bin gets the compiler under its usual names. It makes programs
# that run on old systems: it uses an old glibc, and links libgcc, libstdc++
# and the libraries in <library prefix> statically.
set -e

src=$(cd "$(dirname "$0")" && pwd)
dir=$1
libs=$2

command -v pixi >/dev/null || {
  echo "pixi not found, see https://pixi.sh for how to install it" >&2
  exit 1
}

mkdir -p "$dir"
cp "$src/pixi.toml" "$src/pixi.lock" "$dir/"
for env in compiler tools; do
  pixi install --quiet --frozen --manifest-path "$dir/pixi.toml" -e $env
done

env=$dir/.pixi/envs/compiler
gcc=$(echo "$env"/bin/*-conda-linux-gnu-gcc)
prefix=${gcc%gcc}
# The specs of conda add a run path to the environment. Use the ones of GCC.
specs=$(echo "$env"/lib/gcc/*/*/builtin.specs)
for file in "$gcc" "$specs" "$dir/.pixi/envs/tools/bin/pkg-config.bin"; do
  test -f "$file" || { echo "not found: $file" >&2; exit 1; }
done

# The pkg-config of conda is a script that adds the libraries of the build
# tools, so call the real program.
"$src/../host-libs/wrap.sh" "$dir" "$libs" \
  "$dir/.pixi/envs/tools/bin/pkg-config.bin" \
  "$gcc -specs=$specs" "${prefix}g++ -specs=$specs"
for name in addr2line ar as ld nm objcopy objdump ranlib readelf size strings \
    strip; do
  ln -s "$prefix$name" "$dir/bin/$name"
done
