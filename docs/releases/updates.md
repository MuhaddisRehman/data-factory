# In-app updates

Handoff checks GitHub Releases each time it opens. When a newer version is out, it asks
"Handoff X is available. Install it now?" **Install and restart** downloads the new installer,
checks its signature, stops the engine, installs it and opens the new version. **Later** asks
again at the next launch. With no network, Handoff opens as usual and says nothing.

- **Windows:** the installer runs with a progress window and opens Handoff again.
- **Linux AppImage:** the AppImage file is replaced in place, then Handoff opens again.
- **Linux .deb:** Linux asks for the computer's password (`pkexec`), because `dpkg` installs it.

Testers on v0.1.0-alpha.1 or alpha.2 install the first release with updates by hand, once.
Those builds have no updater.

## How a release carries updates

A version tag (`v0.1.0-alpha.3`) runs the `desktop` workflow. It:

1. builds the Windows installer and the Linux AppImage and .deb with the tag's version, so the
   files are named `Handoff_0.1.0-alpha.3_x64-setup.exe` and so on (name them so in the notes);
2. signs each one with the updater key and builds the public key into the app;
3. after both builds are on the release, writes `latest.json` (the version and, for each system,
   the installer's address and signature), checks every signature against the public key, and
   adds `latest.json` to the release.

The app reads
`https://github.com/MuhaddisRehman/data-factory/releases/latest/download/latest.json`. GitHub's
"latest" skips pre-releases, so releases are now published as the latest release rather than as
pre-releases; the title still says "(test build)". Downloads need the repository, or at least its
releases, to be public. If the repository turns private, testers' apps can't see updates.

Pull requests and pushes to main build the same way with a throwaway key made inside the job and
version `0.1.0-ci.<run number>`, and check those signatures too. Those builds are given no
address to check, so they never look for updates.

## Setting up the signing key (once)

The updater key is separate from a Windows code-signing certificate. Keep the private key and its
password off the repository and out of chats. Whoever holds it can ship an update to every tester.

1. On your own computer, in the `desktop` folder, make the key. Choose a password when asked:

   ```
   pnpm tauri signer generate -w ~/.tauri/handoff-updater.key
   ```

   This writes `handoff-updater.key` (private) and `handoff-updater.key.pub` (public).
2. Back up `handoff-updater.key` and its password somewhere safe, such as a password manager. If
   either is lost, testers must reinstall by hand to get a build signed with a new key.
3. On GitHub, open the repository's **Settings › Secrets and variables › Actions**:
   - **Secrets** tab, **New repository secret**: `TAURI_SIGNING_PRIVATE_KEY`, with the whole
     contents of `handoff-updater.key`.
   - **Secrets** tab again: `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`, with the password.
   - **Variables** tab, **New repository variable**: `TAURI_UPDATER_PUBLIC_KEY`, with the whole
     contents of `handoff-updater.key.pub`. The public key isn't secret.

   Or, with the GitHub CLI from the repository folder:

   ```
   gh secret set TAURI_SIGNING_PRIVATE_KEY < ~/.tauri/handoff-updater.key
   gh secret set TAURI_SIGNING_PRIVATE_KEY_PASSWORD
   gh variable set TAURI_UPDATER_PUBLIC_KEY < ~/.tauri/handoff-updater.key.pub
   ```

A version tag pushed without these fails at the build step and says which are missing.

## Trying an update

An update can only be tried once two releases with updates exist. Install the first one, push the
next tag, wait for its `latest.json` to appear on the release, then open the installed app.
