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

rm -rf "$dir/bin" "$dir/lib"
mkdir "$dir/bin" "$dir/lib"
# Libtool drops -static-libstdc++ for shared libraries, and Flang uses
# libquadmath. Let the linker find the static libraries first.
for name in libstdc++.a libquadmath.a; do
  file=$("$prefix"g++ -print-file-name=$name)
  # Not every host has libquadmath.
  if test -f "$file"; then ln -s "$file" "$dir/lib/"; fi
done

# wrap <name> <program> [<option>...]
wrap() {
  name=$1
  shift
  { echo '#!/bin/sh'
    printf 'exec'
    printf ' "%s"' "$@"
    echo ' "$@"'
  } > "$dir/bin/$name"
  chmod +x "$dir/bin/$name"
}

for name in cc gcc c++ g++; do
  case $name in
    c++ | g++) program=${prefix}g++; static=-static-libstdc++ ;;
    *) program=$gcc; static= ;;
  esac
  wrap $name "$program" "-specs=$specs" -static-libgcc $static \
    -isystem "$libs/include" "-L$libs/lib" "-L$dir/lib"
done
for name in addr2line ar as ld nm objcopy objdump ranlib readelf size strings \
    strip; do
  wrap $name "$prefix$name"
done
# The pkg-config of conda is a script that adds the libraries of the build
# tools. Call the real program, and let it find only our libraries.
wrap pkg-config env -u PKG_CONFIG_PATH "PKG_CONFIG_LIBDIR=$libs/lib/pkgconfig" \
  "$dir/.pixi/envs/tools/bin/pkg-config.bin"
