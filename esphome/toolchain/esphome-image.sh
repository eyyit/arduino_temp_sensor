#!/bin/sh
# POSIX shell loader for toolchain/esphome-image.lock.
# Source this file and call: esphome_image=$(load_esphome_image "$repo_dir")

load_esphome_image() {
  if [ "$#" -ne 1 ] || [ -z "$1" ]; then
    printf 'load_esphome_image requires an explicit repository directory\n' >&2
    return 1
  fi
  _lockfile="$1/toolchain/esphome-image.lock"
  if [ ! -f "$_lockfile" ] || [ ! -r "$_lockfile" ]; then
    printf 'Missing or unreadable ESPHome image lockfile: %s\n' "$_lockfile" >&2
    return 1
  fi
  if [ ! -s "$_lockfile" ]; then
    printf 'Empty ESPHome image lockfile: %s\n' "$_lockfile" >&2
    return 1
  fi
  _last_byte=$(tail -c 1 "$_lockfile" | od -An -tx1 | tr -d '[:space:]')
  if [ "$_last_byte" != "0a" ]; then
    printf 'ESPHome image lockfile must be LF-terminated: %s\n' "$_lockfile" >&2
    return 1
  fi
  _line_count=$(wc -l < "$_lockfile" | tr -d '[:space:]')
  if [ "$_line_count" != "1" ]; then
    printf 'ESPHome image lockfile must contain exactly one line: %s\n' "$_lockfile" >&2
    return 1
  fi
  IFS= read -r _pin < "$_lockfile"
  if ! printf '%s\n' "$_pin" | grep -Eq '^[a-z0-9]+([._-][a-z0-9]+)*(/[a-z0-9]+([._-][a-z0-9]+)*)+@sha256:[0-9a-f]{64}$'; then
    printf 'Invalid digest-qualified ESPHome image pin in %s: %s\n' "$_lockfile" "$_pin" >&2
    return 1
  fi
  if [ "${ESPHOME_IMAGE+set}" = set ] && [ "$ESPHOME_IMAGE" != "$_pin" ]; then
    printf 'Conflicting ESPHOME_IMAGE override: %s (expected %s from %s)\n' \
      "$ESPHOME_IMAGE" "$_pin" "$_lockfile" >&2
    return 1
  fi
  printf '%s\n' "$_pin"
}

case "${0:-}" in
  */esphome-image.sh|esphome-image.sh)
    set -eu
    _self_repo=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
    load_esphome_image "${1:-$_self_repo}"
    ;;
esac
