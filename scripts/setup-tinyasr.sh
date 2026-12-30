#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
home="${ARIA_TINYASR_HOME:-$root/.aria/tinyasr}"
mkdir -p "$home"
home="$(cd "$home" && pwd)"
if (( $# )); then
  echo "This setup installs the English/Persian and German packs. No arguments needed." >&2
  exit 1
fi
for tool in git cargo curl gzip python3; do
  command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
src="$home/source"
if [[ ! -d "$src/.git" ]]; then
  # Fetch source only. The upstream repository also contains many model packs.
  git clone --depth 1 --filter=blob:none --sparse https://github.com/dkaraush/tinyasr.git "$src"
  git -C "$src" sparse-checkout set src include
fi
# Upstream declares staticlib only. Add cdylib to this local checkout.
python3 - "$src/Cargo.toml" <<'PYCODE'
from pathlib import Path
import re, sys
p = Path(sys.argv[1])
s = p.read_text()
s, n = re.subn(r'^crate-type\s*=.*$', 'crate-type = ["rlib", "staticlib", "cdylib"]', s, count=1, flags=re.M)
if not n:
    raise SystemExit("Cannot find upstream crate-type declaration")
# The checkout may live inside A.R.I.A's Cargo workspace.
if not re.search(r'^\[workspace\]\s*$', s, flags=re.M):
    s += "\n[workspace]\n"
p.write_text(s)
PYCODE
(cd "$src" && cargo build --release --features c-api --lib)
case "$(uname -s)" in
  Linux) lib="$src/target/release/libtinyasr.so" ;;
  Darwin) lib="$src/target/release/libtinyasr.dylib" ;;
  *) echo "This setup script supports Linux and macOS." >&2; exit 1 ;;
esac
test -f "$lib" || { echo "Shared library not found: $lib" >&2; exit 1; }
python3 - "$lib" <<'PY'
import ctypes, sys
lib = ctypes.CDLL(sys.argv[1])
lib.tinyasr_version.restype = ctypes.c_uint32
version = lib.tinyasr_version()
if version != 10:
    raise SystemExit(f"TinyASR C API 10 required, got {version}")
PY

mkdir -p "$home/models"
download() {
  local name="$1" out="$home/models/${1%.gz}" tmp
  [[ -s "$out" ]] && return
  tmp="$(mktemp "$home/models/download.XXXXXX")"
  if curl --fail --location --retry 3 "https://huggingface.co/TelegramMessenger/TinyASR/resolve/main/models/$name" | gzip -dc > "$tmp"; then
    mv "$tmp" "$out"
  else
    rm -f "$tmp"
    echo "Download failed: $name" >&2
    return 1
  fi
}
download en-fa.tzf.gz
download fr-de.tzf.gz
download silero_vad.onnx.gz
git -C "$src" rev-parse HEAD > "$home/source-revision.txt"
{
  printf 'export ARIA_TINYASR_LIBRARY=%q\n' "$lib"
  printf 'export ARIA_TINYASR_MODEL=%q\n' "$home/models/en-fa.tzf"
  printf 'export ARIA_TINYASR_GERMAN_MODEL=%q\n' "$home/models/fr-de.tzf"
  printf 'export ARIA_TINYASR_VAD=%q\n' "$home/models/silero_vad.onnx"
} > "$home/env.sh"
echo "Setup complete. Run: source \"$home/env.sh\""
