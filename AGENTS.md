# AGENTS.md

Guidelines for making changes and cutting releases in this repository.

## Identity & Naming

- Plugin ID: `io.github.gbordiga.nx-vpn-panel` (permanent once listed on the Omarchy Plugin Marketplace — do not rename).
- Marketplace listing name: `nx-vpn-panel` (`manifest.json` → `name`). Keep descriptions explicitly **unofficial** for SonicWall NetExtender (`nxcli`).
- UI title: `NetExtender` (`i18n/en.json`, `i18n/it.json`, and `manifest.json` → `barWidget.displayName`).
- Do **not** change `KEYRING_SERVICE = "gbordiga.netextender"` in `netextender-ctl.py` unless explicitly requested, or existing saved passwords will be orphaned.
- Default branch is `master` (there is no `main` branch). Keep `master` working, because `omarchy plugin add` installs from `master` HEAD.

## Omarchy & QML Rules

- Keep `manifest.json`, `README.md`, `LICENSE`, and `preview.png` at the repository root. Never commit symlinks.
- Use qualified `Commons.Color.*` (`import qs.Commons as Commons`) for Qt 6.12 compatibility.
- Keep `pragma ComponentBehavior: Bound` in `Panel.qml` and declare `required property` on every `Repeater` delegate.
- Never launch a second `quickshell`/`qs` process or call restricted host internals (`pluginRegistry.*`, `serviceFor("omarchy.*")`).
- Keep `i18n/en.json` and `i18n/it.json` key sets identical, and keep `Model.errorKey()` mapped to translation keys for helper error messages.
- Use only dummy data (`vpn.example.test`, `office`, `10.8.0.12`, `ada`) in `preview.png` and tests.

## Security & Marketplace Scanner Rules

- Never place profile, proxy, certificate, or login passwords in helper JSON output, command-line arguments, or logs.
- Never elevate privileges (no root wrappers).
- Keep the `NEService.service` `is-active` check strictly read-only.
- Never interpolate user/profile input into a shell; keep `SAFE_NAME` and input validation in `netextender-ctl.py`.
- Avoid pipe-to-shell downloads, unpinned remote builds, and bundled executable binaries.
- When documenting the lack of root privileges in `README.md`, keep exact negation wording (`does not require ...` or `does not use ...`) immediately before the privilege tool name so the marketplace scanner recognizes it as a negation.

## Verification

Always run:

```sh
python3 -m unittest discover -s tests
```

Tests must stay self-contained and pass on machines without `nxcli` installed (stub `ctl.NXCLI`, `ctl.cli_version`, `ctl.password_saved`, etc. as needed).

When working on an Omarchy machine, also run:

```sh
omarchy plugin validate "$PLUGIN_DIR"
qmllint -I "$OMARCHY_PATH/shell" "$PLUGIN_DIR"/*.qml
omarchy-shell shell rescanPlugins && omarchy plugin list --json
```

## Releases

- Versioning follows SemVer in `manifest.json` (`"version"`). Do not maintain a separate `CHANGELOG.md`; put concise notes directly in the GitHub Release.
- For each release:
  1. Bump `"version"` in `manifest.json` (patch for fixes, minor for compatible features, major for breaking changes).
  2. Commit and push to `master`; wait for `.github/workflows/test.yml` to pass.
  3. Create an annotated tag matching the manifest version (`git tag -a vX.Y.Z -m "nx-vpn-panel vX.Y.Z"`) and push it.
  4. Publish a GitHub Release `vX.Y.Z` with short bullet notes, including the tested `nxcli` version (currently `10.3.6`).
- Do not change the `vX.Y.Z` tag or move it after publishing a release.
- To update the verified snapshot on `plugins.omarchy.org`, use the **Plugin verification** issue form on `omacom/omarchy-plugin-marketplace` with the exact full 40-character commit SHA.
