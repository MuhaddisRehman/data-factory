#!/usr/bin/env bash
# Sourced by the installer jobs, from desktop/, just before `pnpm tauri build`, so the build makes
# signed update files. Afterwards TAURI_SIGNING_PRIVATE_KEY and TAURI_SIGNING_PRIVATE_KEY_PASSWORD
# hold the signing key, UPDATER_CONFIG names the extra Tauri configuration to pass with --config,
# and $RUNNER_TEMP/updater/public.key holds the public key the files can be checked with.
#
#     source engine/updater_signing.sh IS_RELEASE TAG
#
# On a release (a version tag), the build is signed with the key in the TAURI_SIGNING_PRIVATE_KEY
# secret, passed in as RELEASE_SIGNING_KEY and RELEASE_SIGNING_PASSWORD, takes its version from
# the tag and carries TAURI_UPDATER_PUBLIC_KEY, so the app it makes checks for updates. Any other
# build is signed with a throwaway key made here, so the signing is tested on every pull request,
# and is given no address to check, so it never looks for updates.

is_release="$1"
tag="$2"
updater_folder="$RUNNER_TEMP/updater"
mkdir -p "$updater_folder"

if [ "$is_release" = "true" ]; then
  if [ -z "$RELEASE_SIGNING_KEY" ] || [ -z "$TAURI_UPDATER_PUBLIC_KEY" ]; then
    echo "::error::A release needs the TAURI_SIGNING_PRIVATE_KEY secret and the" \
      "TAURI_UPDATER_PUBLIC_KEY variable in the repository's Actions settings." \
      "See docs/releases/updates.md."
    return 1
  fi
  version="${tag#v}"
  export TAURI_SIGNING_PRIVATE_KEY="$RELEASE_SIGNING_KEY"
  export TAURI_SIGNING_PRIVATE_KEY_PASSWORD="$RELEASE_SIGNING_PASSWORD"
  printf '%s\n' "$TAURI_UPDATER_PUBLIC_KEY" > "$updater_folder/public.key"
  checks=""
else
  base_version="$(uv run --no-project python -c \
    "import json; print(json.load(open('src-tauri/tauri.conf.json'))['version'])")" || return 1
  version="$base_version-ci.$GITHUB_RUN_NUMBER"
  pnpm tauri signer generate --ci --force -w "$updater_folder/throwaway.key" >/dev/null || return 1
  export TAURI_SIGNING_PRIVATE_KEY="$(cat "$updater_folder/throwaway.key")"
  export TAURI_SIGNING_PRIVATE_KEY_PASSWORD=""
  cp "$updater_folder/throwaway.key.pub" "$updater_folder/public.key"
  export TAURI_UPDATER_PUBLIC_KEY="$(cat "$updater_folder/public.key")"
  checks="--no-update-checks"
fi

export UPDATER_CONFIG="$updater_folder/updater.conf.json"
# shellcheck disable=SC2086 # $checks is empty or one flag
uv run --no-project python engine/updater_release.py config "$version" "$UPDATER_CONFIG" $checks \
  || return 1
echo "Building version $version with signed update files."
