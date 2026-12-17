# HTTP endpoints (single-PC, default `http://127.0.0.1:9494`)

Everything returns JSON, except the page itself and file downloads. The front end is built on
exactly this set of endpoints — read `app\static\app.js` before changing any of them.

## Page and health

| Method | Path | Notes |
|---|---|---|
| GET | `/` | The table page (`app\static\index.html`) |
| GET | `/healthz` | Health check |
| GET | `/api/version` | Data revision number, editor and time, release `version`, build fingerprint `build` (changes whenever the source changes), author signature `sig`, and copyright holder `author` (`zmlm88 <zmlm88@126.com>`) |
| GET | `/api/state` | Whole-sheet snapshot: rows, merges, styles, category sections, upload folder, chip candidates |

## Table editing

| Method | Path | Body / query |
|---|---|---|
| POST | `/api/save` | `{updates:[{ref:"C12",value:"WS63"}], editor}` — batch write; backs up before saving. When "Chip" or "Firmware file" changes, the file already uploaded on that row is renamed to match and comes back as `renamed:[{row,from,to}]`. When the category-name cell (first cell in column B) changes, that category's row in `data\tools.db` and its upload folder are renamed with it and come back as `tools_renamed:[{from,to}]` |
| POST | `/api/insert-row` | `{row}` — insert at that row |
| POST | `/api/delete-row` | `{row}` — delete a single row |
| POST | `/api/chip-list` | GET `/api/chip-list?group=` returns the chip candidates for that category (HiSilicon reads BurnTool's ini, Espressif uses a built-in table) |
| POST | `/api/sheet-lang` | `{lang:"zh"\|"en"}` rewrites the header row and the footer contact line inside the xlsx to that language (the "chip / Chip" row, record data untouched) and returns `{ok,lang,changed}`; the page calls it once per load with the current UI language, and `changed:0` means nothing was written. Returns 423 when Excel holds the file |

## Category sections (detected dynamically, never hard-coded)

| Method | Path | Notes |
|---|---|---|
| GET | `/api/groups` | All current sections (header row, data range, hidden or not) plus `footer` (the footer rows at the bottom) |
| POST | `/api/groups/add` | Append a category, styled like the last one, including the 3 blank spacer rows |
| POST | `/api/groups/add-row` | Add one record inside a section |
| POST | `/api/groups/delete-row` | Delete one record inside a section |
| POST | `/api/groups/delete` | Delete a whole section. That category's row in `data\tools.db` is removed as well, together with the uploaded copy under `data\tools\<category>\` (a path outside the tool is left alone); returns `tool_removed:true` when a row went |
| POST | `/api/groups/delete-rows` | Bulk delete (tick several, delete together); a section emptied by it is deleted whole, and the registrations of the names in `groups_removed` go with it |
| POST | `/api/groups/reorder` | Move a whole section (header + records + spacers travel together) |
| POST | `/api/groups/fix-spacers` | Repair the spacer between sections back to 3 rows |

## Backups and download

| Method | Path | Notes |
|---|---|---|
| GET | `/api/backups` | List of historical backups |
| POST | `/api/restore` | `{name}` — roll back to one backup |
| GET | `/api/download` | Download the current xlsx |

## Flasher registry (`data\tools.db`)

Paths only — the sheet stays the record store. Lookup order at injection time is this registry →
`ZMLM88_*_TOOL_EXE` in `.env` → the bundled `sdk\` default.

| Method | Path | Notes |
|---|---|---|
| GET | `/api/tools` | Registry dump: `db`, `dir`, `drivers` (`esp`/`hs`/`stm32`/`jlink`/`generic`) and `tools[]` with `vendor`, `driver`, `exe_path`, `sha256`, `size_now`, `exists`, `updated_at`, `opts` |
| GET | `/api/tools/status?vendor=` | "Can this category start a tool right now?" One vendor, or every sheet category plus every registered vendor when `vendor` is omitted. Each entry has `registered`, `exists`, `ready`, `builtin` (bundled channel found its own exe), `path`, `default_path`, `driver`, `automation`, `opts`, `configured`. The web UI calls this when a row is selected and before pressing Inject |
| POST | `/api/tools?vendor=&driver=&name=&editor=` | Body is the exe bytes (no multipart). Stored as `data\tools\<vendor>\<name>`; `.exe`/`.bat`/`.cmd`/`.com` only, 512 MB cap. Driver is guessed from the file name first, so `JLink.exe` lands on the `jlink` channel |
| POST | `/api/tools/register` | `{vendor, driver, exe_path, editor}` — point at an exe already on disk, no copy |
| GET | `/api/tools/options?vendor=` | Run options for that category: `opts`, `defaults`, `interfaces`, `configured`, `preview` (the command line that would be executed), `device_supported` (is `-Device` in J-Link's device database: `true` / `false` / `null` when the list cannot be obtained). Only the `jlink` channel has options today |
| POST | `/api/tools/options` | `{vendor, opts:{device, interface, speed, autoconnect, exitonerror}, editor}` — saves them into `flasher_tool.opts` and returns the refreshed `status`. `device` is the J-Link `-Device` and must not be empty for the category to be ready. The older `usb` / `nogui` keys are no longer accepted and get dropped on save |
| GET | `/api/jlink/devices?q=&limit=` | Look up chip models in J-Link's device database (built-in table plus any support pack under `%APPDATA%\SEGGER\JLinkDevices`, exported through `ExpDevList` and cached for 7 days) by prefix; returns `chips[]`, `count`, `device_supported`. With an empty `q` it only returns the `-Device` values stored in the registry instead of tens of thousands of names; `limit` defaults to 80 (max 300). Used by the chip-cell dropdown of categories that have no candidate list of their own |
| DELETE | `/api/tools?vendor=&driver=&editor=` | Drop the registry entry only; the file is left alone |

Registering a category with driver `generic` only launches the exe with the firmware path; it does
not tick files or press buttons the way the three built-in channels do.

The `jlink` channel is the one that runs to completion: it builds a temporary CommanderScript
(`r` / `h` / `loadfile "<firmware>"` / `r` / `g` / `q`), calls
`JLink.exe -Device … -If … -Speed … -AutoConnect 1 -ExitOnError 1 -CommanderScript <temp>`
and deletes the script afterwards. **`-USB` is never passed**: Commander V6.32g treats it as an
unknown option and exits with code 1 before parsing anything else. `-NoGui 1` is probed per exe once
(V7.84f accepts it and stops the "no emulators connected, use TCP/IP instead?" dialog from appearing;
the 2019 V6.32g rejects it), and only added when accepted. Timeout is
`ZMLM88_JLINK_TIMEOUT` (default 120s); the exe is
resolved as registry → `ZMLM88_JLINK_EXE` → `sdk\JLink\JLink.exe` → `C:\Program Files\SEGGER\JLink\JLink.exe`.

J-Link only knows the parts that are in its own device database (about 10,029 built-in entries, none
of them `PY32` / `Puya`), and without a known device there is no flash algorithm, so `loadfile` into
flash always fails. Before a write the device is checked against that list and an unknown part is
reported immediately as "J-Link's device database has no …"; the `-Device` value is also replaced by
the spelling used in the database (`PY32F030x4` → `PY32F030X4`). Parts missing from the built-in table
are supported through SEGGER's user-level extension point: drop the vendor's `Devices.xml` plus `.FLM`
files into `%APPDATA%\SEGGER\JLinkDevices\<vendor>\<family>\` with
`LoaderType="FLASH_ALGO_TYPE_OPEN"` so J-Link loads the vendor flash algorithm directly. No admin
rights are needed, a J-Link upgrade keeps the files, and no service restart is needed.

## Firmware files (`data\firmware\`)

| Method | Path | Notes |
|---|---|---|
| GET | `/api/flash/hex?chip=&note=` | List firmware files; pass `chip`/`note` to get only the ones whose `chip_file_` prefix matches, and the response carries `prefix` so you can verify it |
| POST | `/api/flash/hex?name=&note=&chip=&time=` | Body is the file bytes. `note` is the "Firmware file" cell, `chip` is "Chip", `time` is "Time"; when given, the file is stored as `chip_file_YYYYMMDD-HHMMSS` plus the original extension (without `chip`/`time` it falls back to storing under `name`). An older file with the same name is kept as `.bak` |
| GET | `/api/flash/file?path=hex/xxx` | Download one firmware file |

## Injection jobs

| Method | Path | Notes |
|---|---|---|
| POST | `/api/flash/jobs` | Create a job — body below |
| GET | `/api/flash/jobs?limit=20&job_id=` | Query jobs (`status` / `message` / `log_tail` / `elapsed`) |
| POST | `/api/flash/jobs/{job_id}/cancel` | Force-stop the job (status becomes `canceled`) |

Request body for creating a job:

```json
{
  "mode": "inject",              // inject actually writes / prepare only prepares
  "editor": "name",
  "row": 7,                      // Excel row number
  "mcu": "WS53",
  "group": "Hisilicon",
  "note": "",
  "channel": "A",                // A / B (only the XW16Pro path uses this)
  "file": "hex/xxx.fwpkg",       // must live under hex\, the hex/ prefix is fixed
  "image_no": null               // null when the sheet has no such column
}
```

- Only one job may be `pending` or `running` at a time; a second one gets 409 (use `cancel` to
  clear a stuck job).
- Job records are stored in `data\.flash-jobs.json` and trimmed by `ZMLM88_JOBS_KEEP`.
- On restart, jobs that never finished are marked `failed` by `_reap_on_boot`, so there is no need
  to guess a timeout from timestamps.

## Internal contract between the endpoint and the backends

`POST /api/flash/jobs` only validates and stores; the real work happens in a background thread
calling `flasher.run(job)`:

- `job["file"]` has the shape `hex/<file name>`; `flasher.resolve_hex()` validates it stays inside
  the folder and returns an absolute path.
- Backend selection is the routing table in `SKILL.md`; the difference between `prepare` and
  `inject` lives inside each backend.
- Every backend must return
  `{"status": "ok"|"failed", "elapsed": seconds, "message": text, "tail": log tail}`.

---

© 2026 zmlm88 <zmlm88@126.com> · Licensed under the [`LICENSE`](../../../LICENSE) at the repository root (non-commercial self-use may be modified freely; commercial use and redistribution require written permission)