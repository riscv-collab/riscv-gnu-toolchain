#!/bin/bash
# Print a --with-multilib-generator string without the code models that
# test/allowlist/multilib/cmodel.txt lists.
# Usage: filter-multilib.sh <generator string>
set -euo pipefail

list="$(dirname "$0")/../test/allowlist/multilib/cmodel.txt"
generator=$1

while read -r cmodel; do
  # The string ends with "--cmodel;medany,large" or "--cmodel=medany,large".
  filtered=$(sed -E -e "s/(--cmodel[;=]([^;]*,)?)$cmodel,/\1/" \
                    -e "s/(--cmodel[;=][^;]*),$cmodel(;|\$)/\1\2/" <<< "$generator")
  if [ "$filtered" != "$generator" ]; then
    echo "Skip code model $cmodel, see test/allowlist/multilib/cmodel.txt" >&2
  fi
  generator=$filtered
done < <(sed -e 's/#.*//' -e '/^[[:space:]]*$/d' "$list")

echo "$generator"
