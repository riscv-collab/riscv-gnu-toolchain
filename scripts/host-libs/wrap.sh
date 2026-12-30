#!/bin/sh
# Write wrappers for the host compiler, so that every package uses the static
# host libraries of the build. Only for use by configure.
#
# Usage: wrap.sh <directory> <library prefix> <pkg-config> <CC> <CXX>
#
# <directory>/bin gets the compilers under their usual names. They find the
# libraries in <library prefix> before those of the host, and link libgcc and
# libstdc++ statically. <directory>/pkg-config gets a pkg-config that only finds
# these libraries, unless <pkg-config> is empty.
set -e

dir=$1
libs=$2
pkg_config=$3
cc=$4
cxx=$5

rm -rf "$dir/bin" "$dir/lib" "$dir/pkg-config"
mkdir -p "$dir/bin" "$dir/lib" "$dir/pkg-config"

# Libtool drops -static-libstdc++ for shared libraries, and Flang uses
# libquadmath. Let the linker find the static libraries first.
for name in libstdc++.a libquadmath.a; do
  file=$($cxx -print-file-name=$name)
  if test -f "$file"; then
    ln -s "$file" "$dir/lib/"
  elif test $name = libstdc++.a; then
    echo "the C++ compiler has no $name: install it" \
      "(libstdc++-static on Fedora), or use --with-host-libs=system" >&2
    exit 1
  fi
done

# wrap <file> <command> <option>...
wrap() {
  name=$1
  command=$2
  shift 2
  { echo '#!/bin/sh'
    printf 'exec %s' "$command"
    printf ' "%s"' "$@"
    echo ' "$@"'
  } > "$dir/$name"
  chmod +x "$dir/$name"
}

# Clang warns about link options when it does not link.
quiet=
if $cc --version | grep -q clang; then quiet=-Qunused-arguments; fi

for name in cc gcc c++ g++; do
  case $name in
    c++ | g++) command=$cxx; static=-static-libstdc++ ;;
    *) command=$cc; static= ;;
  esac
  wrap bin/$name "$command" $quiet -static-libgcc $static \
    -isystem "$libs/include" "-L$libs/lib" "-L$dir/lib"
done

# This one is in PATH, because not every package looks at $PKG_CONFIG.
if test -n "$pkg_config"; then
  wrap pkg-config/pkg-config "env -u PKG_CONFIG_PATH" \
    "PKG_CONFIG_LIBDIR=$libs/lib/pkgconfig" "$pkg_config"
fi
