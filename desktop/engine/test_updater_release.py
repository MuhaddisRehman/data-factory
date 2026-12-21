"""Tests for updater_release.py. They sign files the way the Tauri CLI does, with a throwaway key.

    uv run --no-project --with cryptography \
        python -m unittest desktop/engine/test_updater_release.py
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parent))

import updater_release  # noqa: E402

KEY_ID = b"\x01\x02\x03\x04\x05\x06\x07\x08"
REPO = "owner/handoff"


def make_key(key_id: bytes = KEY_ID) -> tuple[Ed25519PrivateKey, str]:
    """A private key and its Tauri public key (base64 of a minisign .pub file)."""
    private_key = Ed25519PrivateKey.generate()
    raw = private_key.public_key().public_bytes_raw()
    line = base64.b64encode(b"Ed" + key_id + raw).decode()
    text = f"untrusted comment: minisign public key: test\n{line}\n"
    return private_key, base64.b64encode(text.encode()).decode()


def sign(path: Path, private_key: Ed25519PrivateKey, version: str, key_id: bytes = KEY_ID) -> str:
    """A Tauri .sig for `path`: prehashed minisign, the version in the trusted comment."""
    digest = hashlib.blake2b(path.read_bytes(), digest_size=64).digest()
    file_signature = private_key.sign(digest)
    trusted = f"timestamp:1797830456\tfile:{path.name}\tversion:{version}"
    global_signature = private_key.sign(file_signature + trusted.encode())
    text = (
        "untrusted comment: signature from tauri secret key\n"
        f"{base64.b64encode(b'ED' + key_id + file_signature).decode()}\n"
        f"trusted comment: {trusted}\n"
        f"{base64.b64encode(global_signature).decode()}\n"
    )
    signature = base64.b64encode(text.encode()).decode()
    path.with_name(path.name + ".sig").write_text(signature)
    return signature


class VersionTests(unittest.TestCase):
    def test_a_tag_gives_its_version(self) -> None:
        self.assertEqual(updater_release.version_from_tag("v0.1.0-alpha.3"), "0.1.0-alpha.3")
        self.assertEqual(updater_release.version_from_tag("v1.2.0"), "1.2.0")

    def test_a_tag_that_is_not_a_version_is_refused(self) -> None:
        for tag in ["v0.1", "release-3", "v0.1.0-", "vlatest"]:
            with self.assertRaises(updater_release.ReleaseError):
                updater_release.version_from_tag(tag)


class ConfigTests(unittest.TestCase):
    def test_a_release_build_carries_the_key_and_makes_signed_files(self) -> None:
        config = updater_release.build_config("0.1.0-alpha.3", " KEY \n", checks_for_updates=True)
        self.assertEqual(config["version"], "0.1.0-alpha.3")
        self.assertTrue(config["bundle"]["createUpdaterArtifacts"])
        self.assertEqual(config["plugins"]["updater"], {"pubkey": "KEY"})

    def test_a_build_with_a_throwaway_key_never_checks_for_updates(self) -> None:
        config = updater_release.build_config("0.1.0-ci.4", "KEY", checks_for_updates=False)
        self.assertEqual(config["plugins"]["updater"]["endpoints"], [])

    def test_a_build_without_a_key_is_refused(self) -> None:
        with self.assertRaisesRegex(updater_release.ReleaseError, "is empty"):
            updater_release.build_config("0.1.0", " ", checks_for_updates=True)

    def test_the_command_reads_the_key_from_the_environment(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "updater.conf.json"
            os.environ[updater_release.PUBLIC_KEY_VARIABLE] = "KEY"
            try:
                arguments = ["config", "0.1.0-ci.4", str(out), "--no-update-checks"]
                self.assertEqual(updater_release.main(arguments), 0)
            finally:
                del os.environ[updater_release.PUBLIC_KEY_VARIABLE]
            updater = json.loads(out.read_text())["plugins"]["updater"]
            self.assertEqual(updater, {"pubkey": "KEY", "endpoints": []})


class ManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.private_key, self.public_key = make_key()
        self.windows = self.installer("Handoff_0.1.0-alpha.3_x64-setup.exe")
        self.appimage = self.installer("Handoff_0.1.0-alpha.3_amd64.AppImage")
        self.deb = self.installer("Handoff_0.1.0-alpha.3_amd64.deb")

    def installer(self, name: str) -> Path:
        path = Path(self.folder.name) / name
        path.write_bytes(name.encode() * 100)
        return path

    def manifest(self, *installers: Path, tag: str = "v0.1.0-alpha.3") -> dict:
        return updater_release.build_manifest(tag, REPO, self.public_key, list(installers))

    def test_every_platform_points_at_its_signed_installer(self) -> None:
        signatures = {
            path: sign(path, self.private_key, "0.1.0-alpha.3")
            for path in (self.windows, self.appimage, self.deb)
        }
        manifest = self.manifest(self.windows, self.appimage, self.deb)
        self.assertEqual(manifest["version"], "0.1.0-alpha.3")
        platforms = manifest["platforms"]
        self.assertEqual(
            sorted(platforms),
            [
                "linux-x86_64",
                "linux-x86_64-appimage",
                "linux-x86_64-deb",
                "windows-x86_64",
                "windows-x86_64-nsis",
            ],
        )
        self.assertEqual(
            platforms["windows-x86_64-nsis"]["url"],
            "https://github.com/owner/handoff/releases/download/v0.1.0-alpha.3/"
            "Handoff_0.1.0-alpha.3_x64-setup.exe",
        )
        self.assertEqual(platforms["linux-x86_64"], platforms["linux-x86_64-appimage"])
        self.assertEqual(platforms["linux-x86_64-deb"]["signature"], signatures[self.deb])

    def test_a_changed_installer_is_refused(self) -> None:
        sign(self.windows, self.private_key, "0.1.0-alpha.3")
        self.windows.write_bytes(b"something else")
        with self.assertRaisesRegex(updater_release.ReleaseError, "does not match"):
            self.manifest(self.windows)

    def test_a_signature_from_another_key_is_refused(self) -> None:
        other_key, _ = make_key(b"\x09" * 8)
        sign(self.windows, other_key, "0.1.0-alpha.3", key_id=b"\x09" * 8)
        with self.assertRaisesRegex(updater_release.ReleaseError, "another key"):
            self.manifest(self.windows)

    def test_a_forged_signature_with_the_right_key_id_is_refused(self) -> None:
        other_key, _ = make_key()
        sign(self.windows, other_key, "0.1.0-alpha.3")
        with self.assertRaisesRegex(updater_release.ReleaseError, "does not match"):
            self.manifest(self.windows)

    def test_a_signature_for_another_version_is_refused(self) -> None:
        sign(self.windows, self.private_key, "0.1.0-alpha.2")
        with self.assertRaisesRegex(updater_release.ReleaseError, "not signed for version"):
            self.manifest(self.windows)

    def test_an_installer_without_a_signature_is_refused(self) -> None:
        with self.assertRaisesRegex(updater_release.ReleaseError, "no .sig"):
            self.manifest(self.windows)

    def test_an_empty_public_key_is_refused(self) -> None:
        sign(self.windows, self.private_key, "0.1.0-alpha.3")
        with self.assertRaisesRegex(updater_release.ReleaseError, "is empty"):
            updater_release.build_manifest("v0.1.0-alpha.3", REPO, " ", [self.windows])

    def test_an_unknown_file_is_refused(self) -> None:
        other = self.installer("Handoff.msi")
        sign(other, self.private_key, "0.1.0-alpha.3")
        with self.assertRaisesRegex(updater_release.ReleaseError, "not an installer"):
            self.manifest(other)


if __name__ == "__main__":
    unittest.main()
