#!/usr/bin/env bash
# Puts installers on the GitHub release for a version tag, creating the release if it isn't there
# yet. The Windows and Linux jobs both call this, in either order, so a release made by one gets
# the other's files too. Needs GH_TOKEN and the notes in docs/releases/<tag>.md.
#
#     desktop/engine/publish_release.sh TAG FILE...
set -euo pipefail

tag="$1"
shift
notes="docs/releases/$tag.md"
if [ ! -f "$notes" ]; then
  echo "::error::Write $notes before pushing the tag."
  exit 1
fi
if ! gh release view "$tag" >/dev/null 2>&1; then
  # Another job may create it at the same moment; then uploading below is all that's left to do.
  gh release create "$tag" --verify-tag --prerelease --title "Handoff $tag (test build)" \
    --notes-file "$notes" || gh release view "$tag" >/dev/null
fi
gh release upload "$tag" "$@" --clobber
