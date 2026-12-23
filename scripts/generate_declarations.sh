#!/usr/bin/env bash
# The frontend's candid declarations (src/declarations/<canister>/) from the canisters' .did files, with didc: a copy of
# the .did, its JavaScript IDL (.did.js) and its TypeScript types (.did.d.ts). index.js and index.d.ts are kept as they
# are. Run it after changing a .did, and commit what it writes; CI runs it with --check.
#
#   scripts/generate_declarations.sh           write the declarations
#   scripts/generate_declarations.sh --check   fail if the committed ones are not what didc makes
#
# didc is DFINITY's candid tool (https://github.com/dfinity/candid/releases, CI pins its version): DIDC names the
# binary, default `didc` on the PATH. casals_backend's declarations come from Casals' .did and are not made here.
set -euo pipefail

cd "$(dirname "$0")/.."
DIDC="${DIDC:-didc}"
CANISTERS=(realm_registry_backend realm_installer)

check=false
case "${1:-}" in
  --check) check=true ;;
  "") ;;
  *) echo "usage: $0 [--check]" >&2; exit 2 ;;
esac

out_root=src/declarations
if $check; then
  out_root=$(mktemp -d)
  trap 'rm -rf "$out_root"' EXIT
fi

for c in "${CANISTERS[@]}"; do
  did="src/$c/$c.did"
  out="$out_root/$c"
  mkdir -p "$out"
  cp "$did" "$out/$c.did"
  "$DIDC" bind -t js "$did" > "$out/$c.did.js"
  "$DIDC" bind -t ts "$did" > "$out/$c.did.d.ts"
done

if $check; then
  stale=()
  for c in "${CANISTERS[@]}"; do
    for f in "$c.did" "$c.did.js" "$c.did.d.ts"; do
      if ! diff -q "$out_root/$c/$f" "src/declarations/$c/$f" > /dev/null; then
        stale+=("src/declarations/$c/$f")
        diff -u "src/declarations/$c/$f" "$out_root/$c/$f" | head -40 || true
      fi
    done
  done
  if [ "${#stale[@]}" -gt 0 ]; then
    echo "::error::The candid declarations are not what the .did files make: ${stale[*]}." \
      "Run scripts/generate_declarations.sh and commit the result." >&2
    exit 1
  fi
  echo "The candid declarations match the .did files."
fi
