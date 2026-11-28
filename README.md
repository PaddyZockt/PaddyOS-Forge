# PaddyOS Forge 0.9.0

> **Entwicklungsfassung / work in progress.** Noch nicht erfolgreich an einem echten Server abgenommen – nur mit einem Testserver verwenden.
> Inoffizielles Projekt, nicht mit TeamSpeak Systems verbunden. Lizenz: [MIT](LICENSE).

Windows desktop manager for TeamSpeak 3 SSH ServerQuery. German/English interface, Light/Dark themes, declarative JSON templates, manual backups and protected object management.

## Complete template setup

The Setup preview / Apply setup buttons now use one transaction:

1. Validate template, server identity, protected Owner groups, memberships and relevant permissions.
2. Preview missing groups/channels, descriptions, hierarchy, server name, default channel, categories, AFK settings, declared access and supported group delegation.
3. Require explicit live confirmation and an integrity-checked pre-change snapshot.
4. Create missing objects. New private/category channels are staged with explicit zero capacity, verified before continuing.
5. Resolve actual server-assigned IDs. Recheck defaults and reject unreviewed effects.
6. Apply the reviewed configuration and ACLs, retain Owner group capabilities, and verify the resulting configured values.
7. On error stop; retain the backup. Restore is a separate, explicitly confirmed action.

Existing extra groups/channels are preserved. Ordinary private channels are made joinable with unlimited capacity after access restrictions are set; the schema does not support custom capacities. Group creation does not invent a full Administrator/Moderator profile. Explicit `group_grants` describe assignment rights only; unrelated visibility, kick/ban and other undeclared privileges are not inferred.

The built-in Paddy template passes an end-to-end simulated-server test, including starting from missing objects, recovering partial creation and applying without remaining plan differences. This is not a real TeamSpeak acceptance certificate.

## Desktop app

`py -3 manager.py` opens the app. **Einrichten** guides through four steps: connect and pick the owner group, choose a template, preview (read-only), apply after a confirmation. Progress, remaining time and a log are shown below. Passwords are never saved.

## Layout, team profiles and speed

- Templates can declare spacer headings (`spacer`), rename existing channels (`rename_from`) and enforce the listed channel order (`ordered`). Existing channels are renamed and moved, never deleted.
- `group_icons` assigns bundled 16x16 icons (`icons.py`), uploaded through TeamSpeak file transfer (port 30033 must be reachable). `rename_groups` renames existing groups.
- `owner_name` renames the one selected owner group; its permissions and members stay untouched.
- `group_profiles` gives a group the fixed `admin` or `moderator` profile from `profiles.py`, below owner values. Profiles never grant permission or group administration.
- After login Forge reads the server's query flood limit and shortens the pause between commands (never below 0.35 s). If the limit cannot be read, it stays at 2 s.
- The built-in Paddy template uses the flat spacer layout.

## Terminal tool

`py -3 tools/einrichten.py --host <address> --owner-gruppe <id>` shows the preview and applies the template only after typing `SETUP+SYNC`. It does not keep reconciling afterwards.

## Important: managed access

Paddy's independent Private Access / Stream Guest policies do not form a single native join-power ladder. This release preserves the requested access sets using per-client ACLs. It does not silently widen access or claim a service-free native conversion.

For policies needing reconciliation, the live confirmation is `SETUP+SYNC`. It explicitly starts reconciliation while Forge is open, connected and in live mode. Reconciliation runs serially, no more than once per minute; the reads themselves can take several minutes. Role removals and new users are therefore subject to reconciliation delay. Closing Forge, restarting it, changing target/template, enabling Dry-Run or a failed operation stops/pauses live reconciliation. Last stored ACLs remain on the server; later membership changes will not be reflected until a successful reconciliation. Reconciliation requires new approval after restart. No password is saved.

A separately prepared headless service remains available for continuous operation; it is not installed or enabled by setup. A zero-delay, offline-from-Forge solution for arbitrary role sets is not provided. If you require that, do not approve Managed mode.

Temporary-channel denial is also placed on current non-Owner server groups to cover future members. Template role management/removal thresholds are aligned to verified configured Owner powers, without editing Owner groups. Effective five-tier user permissions still need live acceptance, including any unusual direct/channel-group overrides.

## Run / build

- Python: `python manager.py` after installing `requirements.txt`.
- Windows build: run `EXE_erstellen.bat` and keep the complete generated `dist/PaddyOSForge` folder. The build runs the test suite before PyInstaller.
- This archive is source, not a prebuilt Windows executable.

Start with Dry-Run enabled. Activate the intended template, create Setup preview, save it with Save setup plan, and run Apply setup in Dry-Run mode first. See `ACCEPTANCE.md`.

Language, theme and the active template are remembered. Passwords, live mode and unattended write approval are not persisted. The legacy data folder name is retained to keep existing trust records/backups.

## Backups and restore

Manual and pre-change backups only; no scheduled backups. Snapshots contain sensitive server data. Existing backup files are never overwritten. Server identity is checked before/after capture. Restore creates a rescue snapshot, deploys once, then reselects the original server and checks its identity. An uncertain deployment is never retried automatically. An intact file and a matching server UID do not prove complete restorability. The historical real-server restore failure still needs live acceptance.

## Verification and limits

187 tests passed with the real localhost Paramiko integration and an opt-in graphical test under Linux/Xvfb. The GUI test drives the actual desktop controller through full Paddy setup and later role reconciliation against an in-memory Query implementation. Ordinary test runs skip the opt-in GUI test. Paramiko integration is skipped if its dependency is absent.

No connection to the user's LAN or real TeamSpeak was made. Windows rendering and actual server effective permissions/restore remain to be accepted. Some technical diagnostic text is still German. The program is a development build, not a security audit or a public release certification.

## 0.8.1 cleanup and performance

Retired the unused additive setup/management APIs, unreachable rights button handler, duplicate old UI builder and bundled legacy archive. The current template setup and protected CRUD workflows remain. Removed 22 tests of the retired APIs and added two regressions for preview read reuse/freshness (207 - 22 + 2 = 187).

A preview reuses channel information and the validated permission catalog already read during its own collection. No cache survives into another preview or write phase. Group safeguard verification reads its catalog once per phase instead of once per write. All backup, stale-plan, per-write identity and final verification boundaries remain. `query.py` and its two-second command flood protection are unchanged.

With the same existing-object test fixture, one preview uses 59 Query reads instead of 65 (channelinfo 5 instead of 10, permissionlist 1 instead of 2). This is a deterministic request-count comparison, not a measured real-server speedup. Old saved setup plans must be regenerated.
