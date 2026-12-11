# Kibo Lite collector — source only

This is a minimal AzurLua module that reads the special-target HUD table already present in the client. Live collection has been exercised in a Chinese-server client with AzurLua 0.2.19, including one real HUD-table entry parsed by the viewer core for distance and bearing. The entity at that refresh position and real-world measurement accuracy have not been confirmed. The executable test suite uses only an in-memory mock adapter.

The collector contains no loader, injector, binary patch, network client, HUD/range write, AOI change, entity scan, or gameplay action. `g.invoke` is used only for metadata-backed getters, a local dictionary iterator, and `System.DateTime`/`System.Guid`. The target table is **not a guarantee that an entity exists or that every special target on the map has been received by the client**.

## Live validation scope

On 2026-12-12, a local Chinese-server client was started through its official launcher with AzurLua 0.2.19. Observations included native `LUA_READY`, module state `running`, actual snapshots with status `ready`, player coordinates updating during movement, and recovery to `ready` after `map_transition` and `world_unavailable`.

The final 120-second sample contained 106 live samples, 72 player-position updates, and one map change. At most one real game HUD-table entry was captured and parsed by the viewer core for distance and bearing; a subsequent map change cleared it. An actual disable/enable cycle produced `stopped` with zero targets, followed by a new session and recovery to `ready`; the final snapshot had no error.

This validates the observed collection and parsing path, not the presence of a live entity at the refresh position, its species, or whether it can be captured. No on-site distance/bearing accuracy measurement or manual confirmation of the target was performed. An empty list is not evidence that no special target exists elsewhere. Compatibility with other builds and main-thread cost have not been established by this check.

## Files and runtime contract

- `mod.ini`: `api=azlua1`, module ID `kibo.lite`, entry `main.lua`, initially disabled.
- `config.ui.json`: schema 1, requires AzurLua 0.2.19+ for the generated settings page. Default sample interval is 1 second; optional 0.5 second. This is a configuration descriptor, not an executable UI.
- `main.lua`: read-only source module.
- `snapshot.schema.json`: machine-readable exported schema, not required by the loader.
- `THIRD_PARTY_LICENSE.txt`: retained MIT attribution and permission notice.
- `tests/test_collector.py`: offline mock tests. Exclude `tests/.deps`, `tests/.tmp`, and all generated state from distribution.

The module calls `ctx.write_state('snapshot.json', text)`. AzurLua's host writes atomically under `<loaderRoot>/state/kibo.lite/snapshot.json`. There are no absolute output paths in the module. A successful write returns no value; `pcall` detects failure. No target/account data belongs in a release archive.

## Snapshot semantics

All snapshots have `schemaVersion: 1`. `sequence` increases within a module activation. `sessionId` is a new `System.Guid` for each activation, and is never derived from account identity. Failure to obtain a nonempty valid GUID keeps the module in `context_unavailable`, even if target data can be read. `generatedAtUnixMs` uses `System.DateTime.UtcNow.Ticks`, or is `null` if unavailable. Consumers should also enforce a 5-second file-mtime expiry because stopped/crashed games cannot refresh their output.

`context.accountToken` is an opaque **session-local** label such as `account-1`. The raw numeric account ID is used only in module memory to detect changes; it is not written to JSON, logs, or labels. It cannot connect history across module restarts. The consumer's isolation key is the tuple **`sessionId + accountToken + mapId`**. `mapId` and `worldMapId` are strings to preserve integer identity.

`player` is `{x,y,z}` from the current player's `mapData.m_PlayerPosition`. Each target contains `worldMapId`, `position: {x,y,z}`, and `consecutiveSamples`. Target positions come from **`RefreshPosition`**, not from a live monster transform. The explicit `positionKind: "refresh_position"` must not be relabeled as verified live entity position.

The status values are:

| Status | Meaning |
| --- | --- |
| `ready` | This sample has reliable session/account/map/player context and successful bounded enumeration. `targets` may still be empty. |
| `world_unavailable` | The host readiness gate is false or unavailable. |
| `context_unavailable` | Current identity/map/player or session could not be read reliably. |
| `map_transition` | Identity/map changed and a 2-second settling period is active, or context changed during the sample. |
| `error` | Enumeration or another sample operation failed. `error` contains only a fixed diagnostic code. |
| `stopped` | `on_stop` ran. Hide previous targets immediately. |

Only `ready` may contain targets. Non-ready context/session fields may be `null`. A failed context read never reuses an old scene/account label. Starting and stopping overwrite state immediately; normal heartbeat is once per second even without changes. A status transition can write sooner to invalidate stale output.

## Filtering and bounded work

The module enumerates only `SpecialMonsterHudManager.m_MainScreenTipsTargets.Values`. It decodes at most 64 entries and probes one extra `MoveNext` to detect truncation. `observedCount` means decoded dictionary entries (at most 64), **not** the full dictionary count. `truncated: true` means more entries existed beyond the cap; the displayed list is partial. `pendingCount` counts valid points not yet accepted by the stability filter.

An ID must occur in two consecutive samples with refresh positions no more than 1 metre apart to be emitted. A missing ID disappears immediately; a changed position restarts its count. This is a conservative transient filter, not proof that the entity spawned. Invalid/placeholder `(x=0,z=0)` positions are omitted. A dictionary iteration exception invalidates the entire sample instead of publishing partial success. Map/account/world changes clear the filter, and a callback gap over 2 seconds also resets it.

The module does not retain world objects across callbacks. It caches class metadata only. `on_start` does not access the game adapter; the readiness check precedes all world/manager reads in `on_tick`. Large time deltas do not trigger catch-up enumeration bursts. Compatibility beyond the observed client and main-thread cost require separate evaluation.

## API evidence

- [AzurLua module API](https://github.com/horizon8964/AzurLua/blob/main/docs/MODULE-API.md): manifest format, lifecycle, Unity main-thread callbacks, readiness gate, sandbox, settings, and `write_state`.
- [AzurLua configuration schema](https://github.com/horizon8964/AzurLua/blob/main/docs/MOD-CONFIG-UI.md): `config.ui.json` schema 1 and select control options/default.
- [Context bindings](https://github.com/horizon8964/AzurLua/blob/main/runtime/bootstrap.lua#L32-L61): `ctx.game`, readiness check and state output binding.
- [Native game adapter](https://github.com/horizon8964/AzurLua/blob/main/native/game.cpp#L128-L131): `find(namespace,className[,image])`; [`get(objectOrClass,field)`](https://github.com/horizon8964/AzurLua/blob/main/native/game.cpp#L248-L253); [`invoke(objectOrClass,method,{parameterTypes...},args...)`](https://github.com/horizon8964/AzurLua/blob/main/native/game.cpp#L217-L223). Structs are boxed and unboxed by the adapter.
- [Native VM host](https://github.com/horizon8964/AzurLua/blob/main/native/vm.cpp#L27-L30): bounded, module-local atomic state writes.
- [Reference collector](https://github.com/ZhuiLanMin/AzurLua-KIBO/blob/main/kibo.hudrange-0.5.29/main.lua): `AzurWorld`, player/map field paths, `get_SpecialMonsterHudManager`, `m_MainScreenTipsTargets`, `WorldMapId`, `RefreshPosition`, and DateTime reading. Only these read patterns informed this rewrite; that project's range/AOI modifications are excluded.

These public interfaces are verifiable source evidence, not proof that a particular game build retains every type/field/method. Runtime reads are guarded and fail closed.

## Offline tests

From this directory, with Python and an isolated Lupa interpreter:

```powershell
python -m pip install --disable-pip-version-check --no-cache-dir --target tests/.deps lupa
python tests/test_collector.py
```

The tests cover startup without native calls, world loss, map transitions, two-sample stability, transient disappearance, 64/65-entry boundary, iterator failure, account switching and raw-ID non-disclosure, failed context reads, unavailable session GUID, stop behavior, throttling, position changes, long callback gaps, and descriptor/manifest fields.

When the parent directory contains KiboLite `core.py`, three additional contract tests write the collector's actual unchanged JSON into unique temporary state directories and pass the loader-root path to `core.load_snapshot`. These verify loading/live/stale/error/stopped status mapping, horizontal distance and height delta, account/context isolation without raw-ID disclosure, map/world clearing, and truncation. They skip when testing the standalone collector without the reader. No files are written outside `collector/tests/.tmp` and no game is accessed.

These tests validate control flow, serialization, and the reader contract, not native adapter compatibility, actual game performance, or account safety.
