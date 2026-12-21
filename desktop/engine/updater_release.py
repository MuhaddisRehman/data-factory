"""The release side of Handoff's in-app updater.

    python desktop/engine/updater_release.py config VERSION OUT_FILE [--no-update-checks]
    python desktop/engine/updater_release.py manifest --tag TAG --repo OWNER/NAME \\
        --public-key KEY --out latest.json INSTALLER...

`config` writes the extra Tauri configuration a build uses: the version (taken from the tag on a
release), signed updater files, and the updater's public key from `TAURI_UPDATER_PUBLIC_KEY`, which
the Tauri CLI needs in order to sign. With `--no-update-checks` the app is also given no address to
check, for builds signed with a throwaway key.

`manifest` writes `latest.json`, the file the app reads to learn of a new version. Each installer
needs its `.sig` next to it. Every signature is verified against the public key, and must name the
version, before it goes in, so a release signed with the wrong key or for another version fails
here rather than on a tester's computer. Verifying needs the `cryptography` package:

    uv run --with cryptography python desktop/engine/updater_release.py manifest ...
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

# Semantic version, as Tauri and the updater compare it: 0.1.0, 0.1.0-alpha.3, ...
VERSION_PATTERN = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
PUBLIC_KEY_VARIABLE = "TAURI_UPDATER_PUBLIC_KEY"
# The updater looks for "{os}-{arch}-{bundle type}" first, then "{os}-{arch}".
TARGETS_BY_SUFFIX = {
    "-setup.exe": ["windows-x86_64-nsis", "windows-x86_64"],
    ".AppImage": ["linux-x86_64-appimage", "linux-x86_64"],
    ".deb": ["linux-x86_64-deb"],
}
KEY_ID_BYTES = 8
SIGNATURE_BYTES = 64
PREHASHED_ALGORITHM = b"ED"
PLAIN_ALGORITHM = b"Ed"
KEY_ALGORITHM = b"Ed"


class ReleaseError(Exception):
    """A release that would not update testers correctly."""


def version_from_tag(tag: str) -> str:
    """`v0.1.0-alpha.3` -> `0.1.0-alpha.3`, refusing anything the updater could not compare."""
    version = tag.removeprefix("v")
    if not VERSION_PATTERN.match(version):
        raise ReleaseError(f"{tag} is not a version tag like v0.1.0-alpha.3")
    return version


def build_config(version: str, public_key: str, checks_for_updates: bool) -> dict[str, Any]:
    """The Tauri configuration merged over tauri.conf.json for a build with updater files."""
    if not VERSION_PATTERN.match(version):
        raise ReleaseError(f"{version} is not a version like 0.1.0-alpha.3")
    if not public_key.strip():
        raise ReleaseError(f"{PUBLIC_KEY_VARIABLE} is empty; the Tauri CLI needs it to sign")
    updater: dict[str, Any] = {"pubkey": public_key.strip()}
    if not checks_for_updates:
        updater["endpoints"] = []
    return {
        "version": version,
        "bundle": {"createUpdaterArtifacts": True},
        "plugins": {"updater": updater},
    }


def targets_for(file_name: str) -> list[str]:
    for suffix, targets in TARGETS_BY_SUFFIX.items():
        if file_name.endswith(suffix):
            return targets
    raise ReleaseError(f"{file_name} is not an installer the updater knows")


def _lines(base64_text: str) -> list[str]:
    try:
        text = base64.b64decode(base64_text.strip(), validate=True).decode()
    except (ValueError, UnicodeDecodeError) as error:
        raise ReleaseError(f"not a Tauri key or signature: {error}") from error
    return [line for line in text.splitlines() if line.strip()]


def read_public_key(public_key: str) -> tuple[bytes, bytes]:
    """The key id and Ed25519 key in a Tauri public key (base64 of a minisign .pub file)."""
    lines = _lines(public_key)
    if len(lines) < 2:
        raise ReleaseError("the public key is incomplete")
    raw = base64.b64decode(lines[1])
    if len(raw) != 2 + KEY_ID_BYTES + 32 or raw[:2] != KEY_ALGORITHM:
        raise ReleaseError("the public key is not a minisign Ed25519 key")
    return raw[2 : 2 + KEY_ID_BYTES], raw[2 + KEY_ID_BYTES :]


def verify_signature(installer: Path, signature: str, public_key: str, version: str) -> None:
    """Checks a Tauri `.sig` the way the updater will, and that it was made for `version`."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    key_id, key = read_public_key(public_key)
    lines = _lines(signature)
    if len(lines) < 4 or not lines[2].startswith("trusted comment: "):
        raise ReleaseError(f"{installer.name}.sig is incomplete")
    raw = base64.b64decode(lines[1])
    algorithm = raw[:2]
    signed_key_id = raw[2 : 2 + KEY_ID_BYTES]
    file_signature = raw[2 + KEY_ID_BYTES :]
    if signed_key_id != key_id:
        raise ReleaseError(
            f"{installer.name} was signed with another key than {PUBLIC_KEY_VARIABLE}"
        )
    if algorithm == PREHASHED_ALGORITHM:
        message = hashlib.blake2b(installer.read_bytes(), digest_size=64).digest()
    elif algorithm == PLAIN_ALGORITHM:
        message = installer.read_bytes()
    else:
        raise ReleaseError(f"{installer.name}.sig uses an unknown algorithm")
    trusted_comment = lines[2].removeprefix("trusted comment: ")
    verifier = Ed25519PublicKey.from_public_bytes(key)
    try:
        verifier.verify(file_signature, message)
        verifier.verify(base64.b64decode(lines[3]), file_signature + trusted_comment.encode())
    except InvalidSignature as error:
        raise ReleaseError(f"{installer.name}.sig does not match the file") from error
    # The app refuses an update whose signature names no version or another one
    # (requireSignedVersion), which stops an old signed build being offered as new.
    signed_versions = [
        field.removeprefix("version:")
        for field in trusted_comment.split("\t")
        if field.startswith("version:")
    ]
    if signed_versions[:1] != [version]:
        raise ReleaseError(
            f"{installer.name}.sig is not signed for version {version}: {trusted_comment}"
        )


def build_manifest(
    tag: str, repo: str, public_key: str, installers: list[Path], notes: str = ""
) -> dict[str, Any]:
    version = version_from_tag(tag)
    if not public_key.strip():
        raise ReleaseError(f"{PUBLIC_KEY_VARIABLE} is empty")
    platforms: dict[str, dict[str, str]] = {}
    for installer in installers:
        signature_file = installer.with_name(installer.name + ".sig")
        if not signature_file.is_file():
            raise ReleaseError(f"{installer.name} has no .sig next to it")
        signature = signature_file.read_text().strip()
        verify_signature(installer, signature, public_key, version)
        url = f"https://github.com/{repo}/releases/download/{quote(tag)}/{quote(installer.name)}"
        for target in targets_for(installer.name):
            if target in platforms:
                raise ReleaseError(f"two installers for {target}")
            platforms[target] = {"signature": signature, "url": url}
    if not platforms:
        raise ReleaseError("no installers given")
    return {
        "version": version,
        "notes": notes,
        "pub_date": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "platforms": platforms,
    }


def main(arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    config = commands.add_parser("config")
    config.add_argument("version")
    config.add_argument("out", type=Path)
    config.add_argument("--no-update-checks", action="store_true")
    manifest = commands.add_parser("manifest")
    manifest.add_argument("--tag", required=True)
    manifest.add_argument("--repo", required=True)
    manifest.add_argument("--public-key", required=True)
    manifest.add_argument("--notes", default="")
    manifest.add_argument("--out", type=Path, required=True)
    manifest.add_argument("installers", nargs="+", type=Path)
    options = parser.parse_args(arguments)
    try:
        if options.command == "config":
            public_key = os.environ.get(PUBLIC_KEY_VARIABLE, "")
            content = build_config(
                options.version, public_key, checks_for_updates=not options.no_update_checks
            )
        else:
            content = build_manifest(
                options.tag, options.repo, options.public_key, options.installers, options.notes
            )
    except ReleaseError as error:
        print(f"::error::{error}", file=sys.stderr)
        return 1
    options.out.write_text(json.dumps(content, indent=2) + "\n")
    print(f"Wrote {options.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
