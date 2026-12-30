#!/bin/bash
# Build and install Oblique.app. Usage: macos/build.sh [all|env|app|update]
set -euo pipefail
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin"

project=$(cd "$(dirname "$0")/.." && pwd)
support="$HOME/Library/Application Support/Oblique App"
target="/Applications/Oblique.app"

env() {
  [ -x "$support/venv/bin/python" ] || uv venv --python 3.13 "$support/venv"
  uv pip install --python "$support/venv/bin/python" --editable "$project[mcp]"
}

app() {
  local stage
  stage=$(mktemp -d)
  local bundle="$stage/Oblique.app"
  mkdir -p "$bundle/Contents/MacOS" "$bundle/Contents/Resources"
  cp "$project/macos/Info.plist" "$bundle/Contents/Info.plist"
  cp "$project/macos/Oblique.icns" "$bundle/Contents/Resources/"
  plutil -insert ObliqueProject -string "$project" "$bundle/Contents/Info.plist"
  swiftc -O -target "$(uname -m)-apple-macos14.0" "$project/macos/Oblique.swift" -o "$bundle/Contents/MacOS/Oblique"
  xattr -cr "$bundle"
  codesign --force --sign - "$bundle"
  rm -rf "$target"
  ditto "$bundle" "$target"
  rm -rf "$stage"
  codesign --verify --strict "$target"
}

# What Oblique > Update Oblique runs. It follows `rework` until that is gone, then `main`, and stops
# with git's own words rather than touch work of yours that is in the way.
update() {
  local branch=main before
  if git -C "$project" ls-remote --exit-code --heads origin rework >/dev/null; then branch=rework; fi
  before=$(git -C "$project" rev-parse HEAD)
  git -C "$project" fetch origin "$branch"
  git -C "$project" merge --ff-only FETCH_HEAD
  env
  # Only when it has changed: macOS asks for its permissions again after a build.
  git -C "$project" diff --quiet "$before" HEAD -- macos || app
}

case "${1:-all}" in
  all) env; app ;;
  env | app | update) "$1" ;;
  *) echo "Usage: $0 [all|env|app|update]" >&2; exit 2 ;;
esac
echo "Done: ${1:-all}"
