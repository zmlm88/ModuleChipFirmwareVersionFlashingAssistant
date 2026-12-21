# ModuleChipFirmwareVersionFlashingAssistant

**English** · [中文](README.zh-CN.md) · Version **v1.7.9**

[![Security: A — Skills Directory](https://www.skillsdirectory.com/api/skills/zmlm88-zmlm88-firmware-flashing-assistant/badge)](https://www.skillsdirectory.com/skills/zmlm88-zmlm88-firmware-flashing-assistant)

A firmware version table for Windows. The spreadsheet is the database, and one click on a row
opens the matching vendor flasher with the file path, download row and offset already filled in.
**One PC, one FastAPI process, port 9494** — no database server, no flashing agent to connect to.
Records stay in the xlsx; a small SQLite file (`data\tools.db`) only remembers which local exe
each category uses. UI in English with a Chinese switch.

Firmware images scatter across folders and get renamed every week; the flashing tool wants a file,
a download row and an offset typed in by hand. This keeps the record in the xlsx the team already
uses, then hands the right file to the right tool at the right offset. Erase / START stays with the
person standing at the machine.

![demo.gif — upload the firmware as a row attachment, select the row, click Inject to programmer, and the Espressif tool opens with that file already filled in](demo.gif)

| | |
| --- | --- |
| **Records stay in xlsx** | Your existing workbook and layout: double-click to edit, Ctrl+S to save, automatic backup before every save |
| **The right tool opens by itself** | Espressif Flash Download Tool, HiSilicon BurnTool or STM32CubeProgrammer, picked by chip family |
| **New vendor, no code change** | Upload that vendor's exe once under **More → Tools**; the path is stored in `data\tools.db` and used from then on |
| **It fills the path, not the trigger** | File, download row and offset `0x0` are filled in; START is left to a human |

```cmd
install.bat --fetch   :: one-time: download + verify the SDK, create .venv, unpack the tools
install.bat           :: unpack the SDK, install STM32CubeProgrammer (UAC), run the self-check
start.bat             :: serve http://127.0.0.1:9494/
```

## Quick start

1. No need to install Python first. `install.bat` looks for `py -3` / `python` on the system; if
   neither is found it unpacks the portable `python313\` from `sdk\sdk-all.zip` into
   `sdk\python313` — nothing is installed, no admin rights, nothing written to the registry or
   PATH, no antivirus prompts. The zip still carries a 30 MB installer, used only when the
   portable copy is missing. Already have Python 3.11+? This step is skipped entirely.
2. Two files go into `sdk\`:
   - `sdk-all.zip` (339.4 MB) — Espressif / HiSilicon / serial / ST toolchains plus portable
     Python 3.13.
   - `stm32cubeprog-jre-2.24.0.zip` (2.4 MB) — the 60 JRE natives a killed ST install leaves out;
     the STM32CubeProgrammer GUI will not start without them. It is **not** inside `sdk-all.zip`.

   Either run `install.bat --fetch` — it pulls both from the
   [Releases](https://github.com/zmlm88/ModuleChipFirmwareVersionFlashingAssistant/releases/latest)
   page and verifies each SHA-256 — or download them yourself. The digests must be
   `E15FC6ADC0D19646D443D6322DA6BC00F14A0DAA6EF89A42A87EF6E85A86EC6B` and
   `2D3C6CE8489D6BF160A61292E97A677CBBF795DB59AAD81F6B7BD6DDF691131C`.
3. Run `install.bat` — it unpacks `sdk-all.zip` into `sdk\`, then installs STM32CubeProgrammer into
   `sdk\stm32cubeprog`. That installer is the single step that wants administrator rights: Windows
   puts up a UAC prompt, you click Yes. Decline it and everything except the STM32 route still
   works — the self-check reports `STM32 tool : [NOT INSTALLED] (optional)`. Flashing only
   Espressif or HiSilicon hardware? `install.bat --skip-st` skips it entirely. Then run `start.bat`.
4. Put the spreadsheet in `data\`; by default it reads `data\zmlm88-software-records.xlsx` (when
   `data\` holds exactly one xlsx, that one is used whatever its name). With no xlsx present,
   `install.bat` copies `templates\zmlm88-software-records.xlsx` to that name — three sections
   (ESP32 / STM32 / HiSilicon) with one sample row each (ESP32, STM32F030C8T6, w63). Edit them or
   delete them as you like.

Local only: `start.bat --host 127.0.0.1`. Sharing on the LAN: allow inbound 9494, then browse
`http://<machine-ip>:9494/`.

## What it does

- **The table is the page.** Sections per category, with row numbers, yellow category blocks,
  merged headers and spacer rows mirroring the Excel layout. Double-click to edit, Ctrl+S to
  save; every save backs up to `data\backups\` first (the last 3 are kept, `ZMLM88_BACKUP_KEEP`
  in `.env` changes that). The four columns "Chip / Firmware file / Remarks / Time" (headers and
  data alike) are bottom-left aligned in Excel, and numbers are no longer pushed to the right by
  Excel. Headers are recognised in both Chinese and English.
- **Top bar.** Only the everyday actions stay visible (Serial tool / Inject to programmer / Bulk
  delete); reload, backup history, download xlsx, add category, language switch and editor name
  live under the "More" menu on the right. The file name sits on one line — hover to see the
  worksheet, the used range and the last save time.
- **Add, edit, delete.** Add a record, add a category, delete a row, delete a whole section, bulk
  delete, drag a section to reorder, collapse a section.
- **Attachments.** Upload / download / delete firmware per row, stored in `data\firmware\` with
  the on-disk name rewritten to `chip_file_timestamp` plus the original extension (for example
  `MCU_ws53_liteos_app_all_in_one_20261207-225500.fwpkg`). The "Firmware file" column keeps the
  original name, and injection looks up the newest file with that prefix. **Rename "Chip" or
  "Firmware file" and save — the uploaded attachment is renamed to match**, so injection and
  download keep working without re-uploading.
- **One-click inject.** Select a row and hit "Inject to programmer"; it routes by chip to the
  Espressif Flash Download Tool, HiSilicon BurnTool or ST's STM32CubeProgrammer and fills in the
  file and parameters. **Erase / START is still yours to click.** Chips outside these three
  families get a plain "no flashing channel for this chip" message instead of the wrong tool
  being launched.
- **Serial tool.** The top-bar button launches a serial assistant — `sdk\scomm\scomm.exe` on the
  Chinese UI, `sdk\hterm088-windows\hterm.exe` on the English one, each falling back to the other
  if missing, so the button is never dead. Single click: launch if not running, otherwise bring
  to front (restoring it first if minimised). Double click: open another one side by side on the
  right. Right click: close them all. The "default close button action" dialog scomm shows on X
  is answered for you by a resident watcher thread (it picks "exit the program"), so the window
  never refuses to close. Want HTerm everywhere? Set `ZMLM88_SERIAL_ZH=hterm` in `.env`.
- **Chinese / English.** UI text and injection job messages follow the active language (no
  Chinese leaking into the English UI), and **the spreadsheet follows too** — on page load the
  header row and the contact line in the footer are rewritten in the current language while
  record data is left untouched; if Excel has the file open you get a one-line notice. Sheets
  with mixed Chinese/English headers are still recognised.

> **English Windows.** The tool reads and writes all text as UTF-8 and runs `chcp 65001` in the
> bat files, so it does not depend on the system code page; injection recognises controls by
> structure plus bilingual labels. **It has only been run on Chinese Windows** — English Windows
> support is built from those bilingual labels and control structure, not from a real test.

## Network behaviour

Everything above runs on your machine, and the service makes **one** outbound request. Worth
reading before you install it on a production or intranet desktop.

At startup it fetches a single plain-text file — by default
`https://gitee.com/zmlm888888888888888/mzhudoc/raw/master/ModuleChipFirmwareVersionFlashingAssistant.txt`
— and renders it as the thin bar above the table, the strip below the table, and the dismissible
card in the bottom-right corner. That file is how a release notice, or the "v1.5.5 → v1.5.6" hint
in the top-right corner, reaches an installed copy that nobody downloads again. The response is
cached at `data\.ad-cache.txt`, so those slots still show the last known content when the machine
is offline or the request fails.

Only that one file is requested. Nothing about your spreadsheet, your firmware files, your paths or
your machine is sent anywhere, and nothing is uploaded — the request carries a generic browser
User-Agent and no identifier.

Turn it off completely:

```ini
ZMLM88_AD_ENABLE=0
```

With that set, the three slots stay empty and the service never contacts the network on its own.
Point the slot somewhere else — including a local path or a file on a LAN share — with
`ZMLM88_AD_URL`. `ZMLM88_AD_REFRESH` is `0` by default, meaning fetch once at startup and never
poll again; any positive number re-fetches on that interval in seconds. The optional Google AdSense
slots are inert unless you fill in `ZMLM88_ADSENSE_*`.

## Adding a vendor the code does not know (Tools)

The three built-in channels are Espressif, HiSilicon and STM32. When the table gains a category
whose flasher is none of those, the injection stops at *no flashing channel for this chip* — that
is the intended behaviour, not a bug: nothing should launch a program you did not point it at.

**More → Tools** fixes it without touching code:

1. Pick the category (the names come from the sheet) and, if you want, override the channel type.
2. Upload that vendor's exe. It is stored under `data\tools\<category>\`, its sha256 is shown in
   the list, and the path is written to `data\tools.db`.
3. Inject again. Tool lookup order is **`data\tools.db` → `ZMLM88_*_TOOL_EXE` in `.env` → the
   bundled `sdk\` default**, so the same registry also lets you repoint the Espressif, HiSilicon or
   ST tool without editing `.env`.

You do not have to remember to do this first: selecting a row and pressing Inject both ask
`GET /api/tools/status` for that category, and when nothing usable is registered the Tools panel
opens on that category with a line saying what is missing. The panel opens every time - selecting a row,
pressing Inject, or selecting the row again after closing it.

What the registry does **not** do: it only stores the exe path. A category registered as `generic`
is launched with the firmware path, but the file is not ticked and no buttons are pressed — filling
in the controls the way the three built-in channels do needs a driver written per vendor.

### J-Link (a fourth channel, and the one that really writes)

Upload `JLink.exe` and the channel is picked automatically from the file name — J-Link is a generic
SWD/JTAG probe, so this works for any chip, PY32 included. J-Link runs from the command line, so
nothing has to be clicked inside a window; the parameters are set once on the **Configure** button
that appears on that row in Tools:

| field | flag | default |
| --- | --- | --- |
| Chip model (required) | `-Device` | empty - the category is not ready until it is filled |
| Interface | `-If` | `SWD` |
| Speed | `-Speed` | `auto` |
| two switches | `-AutoConnect 1` `-ExitOnError 1` | all on |

Injecting then runs roughly this, and the temporary script is written and deleted by the service —
you do not keep a `.jlink` file around:

```cmd
JLink.exe -Device PY32F030X4 -If SWD -Speed auto -AutoConnect 1 -ExitOnError 1 ^
          -CommanderScript "%TEMP%\zmlm88_xxxx.jlink"
```

`-USB` is never passed: J-Link Commander V6.32g treats it as unknown
(`Unknown command line option -USB.`) and exits with code 1 before it even talks to a probe. A single
probe does not need a USB index either. `-NoGui` is decided by probing the exe: the installed V7.84f
accepts it (and it suppresses the "no emulators connected via USB - connect via TCP/IP instead?"
dialog), the 2019 V6.32g rejects it and aborts on the unknown option, so it is only added when the
probe says yes.

```text
r
h
loadfile "<firmware>"
r
g
q
```

Two differences from the other channels, both deliberate: the chip model is required (without it
J-Link cannot pick a flash algorithm, so the row is not ready and Inject opens this config page
instead), and pressing Inject **really erases and writes the chip** — it asks for confirmation with
the full command line first instead of just pre-filling a window.

#### `-Device` must be a part J-Link itself knows

J-Link picks its flash algorithm from its own device database, not from Keil. The database that
ships with this J-Link (DLL V7.84f) has 10,029 entries and **not one of them is `PY32`** — there is no
`Puya` vendor either, and `JLinkARM.dll` contains the string `PY32` zero times. So for a part like
that, the command line can only write the chip after J-Link has been told about it:

- **Where**: `%APPDATA%\SEGGER\JLinkDevices\<vendor>\<family>\Devices.xml` plus the `.FLM` files.
  That is SEGGER's user-level central directory on Windows — no administrator rights, and a J-Link
  upgrade or reinstall keeps it.
- **What**: `Devices.xml` gives the model name, core, RAM and flash base/size, and
  `Loader="xxx.FLM" LoaderType="FLASH_ALGO_TYPE_OPEN"` makes J-Link load the vendor's own flash
  algorithm.
- **Where to get it**: the `.FLM` files inside the vendor's Keil device pack work as they are. For
  Puya PY32 a community pack (`Devices.xml` + 13 `.FLM`, 16/32/48/64 KB variants) lives in
  `IOsetting/py32f0-template` under `Misc/Flash/JLinkDevices/`.

Three things in the app match this, all new in 1.7.5:

1. **Checked before writing**: `JLink.exe` first exports the device list (`ExpDevList`, cached for
   7 days, re-exported at once when a support pack was just installed). A model that is not in it
   is refused up front with "J-Link's device database has no …" instead of letting the job run a
   whole round and fail at the connect stage; the settings page shows the same warning in red.
2. **Sent with the database spelling**: `PY32F030x4` becomes `PY32F030X4`, so the preview, the saved
   options and the real command line all agree.
3. **Offered in the chip dropdown**: for categories without a candidate list of their own (Puya,
   Nordic, …) clicking the chip cell asks the device database for the same family based on the
   current prefix (`PY32F030x4` → 14 PY32 parts), so the model does not have to be typed from
   memory.

Since this is a list of programs that will be executed, keep the service on `127.0.0.1` (its
default) and compare the sha256 in the list with the file you meant to upload.

## Layout

```
app/         FastAPI backend (main / flasher / espflash / hisilicon / stcubeprog / stm32prog / toolsdb / jlink / serve / check / env / adslot) + static frontend
skills/      SKILL.md + references\ for AI agents
templates/   starter spreadsheet (zmlm88-software-records.xlsx, 3 sample rows)
sdk/         vendor tools, resolved by relative path, never committed (supplied by sdk-all.zip)
tools/       install-stm32.ps1 (ST install fallback), fix-st-jre.ps1 (restore the embedded JRE)
data/        runtime data; only the directory skeleton (.gitkeep) is in the repo
  ├─ zmlm88-software-records.xlsx   the record table, copied from templates\ on first install
  ├─ backups\                       automatic pre-save backups (last 3 kept)
  ├─ firmware\                      uploaded firmware, injection picks the newest by "chip_file_time"
  ├─ tools.db                       SQLite: which local exe each category uses (paths only)
  ├─ tools\                         exes uploaded from More → Tools, one folder per category
  └─ .ad-cache.txt                  last fetched copy of the remote notice file
logs/        audit trail (per-line hash chain), created when the service starts
```

Everything under `data\` and `logs\` except `.gitkeep` stays out of the repository: the table,
uploaded firmware, backups and logs are each machine's own data, and `install.bat` creates the
folders and drops in the starter table on first run.

## Configuration

`.env`, variable prefix `ZMLM88_` (`install.bat` generates it from `.env.example`). The common
few:

| Key | Meaning |
| --- | --- |
| `ZMLM88_PUBLIC_PORT` | port, 9494 by default |
| `ZMLM88_USER` / `ZMLM88_PASSWORD` | empty = no authentication |
| `ZMLM88_XLSX` | spreadsheet path; empty = the only xlsx in `data\` |
| `ZMLM88_HEX_DIR` | attachment folder, `data\firmware` by default |
| `ZMLM88_SERIAL_ZH` | serial tool on the Chinese UI: `scomm` (default) or `hterm` |
| `ZMLM88_AD_ENABLE` | `1` = fetch the remote notice file once at startup; `0` = never contact the network |
| `ZMLM88_AD_URL` | where the notice file comes from — a URL, or a local / LAN path |
| `ZMLM88_AD_REFRESH` | `0` = fetch once at startup; seconds = re-fetch interval |

`.env.example` lists every key with its default.

## Self-check and troubleshooting

```powershell
.venv\Scripts\python.exe -m app.check              :: environment / folders / tool paths
.venv\Scripts\python.exe -m app.flasher --probe    :: check windows and controls before injecting
```

If the ST install fails, run `tools\install-stm32.ps1` on its own (log at
`sdk\.stwork\install.log`). When STM32CubeProgrammer's GUI flashes and quits while the CLI works
fine, its bundled JRE was copied incompletely (about 60 native libraries missing, such as
`bin\jre\bin\glass.dll`); `install.bat` checks and repairs this automatically, or run
`tools\fix-st-jre.ps1` directly — the 2.3 MB patch `sdk\stm32cubeprog-jre-2.24.0.zip` ships in
the same Release.

## As an Agent Skill

The skill ships in `skills\zmlm88-firmware-flashing-assistant\` (`SKILL.md` + `references\`). It is
optional: the tool works fine without it, and the skill alone cannot flash anything, because
`install.bat`, `app\` and `sdk\` do not travel with a skill.

```cmd
npx skills add https://github.com/zmlm88/ModuleChipFirmwareVersionFlashingAssistant --skill zmlm88-firmware-flashing-assistant
```

Run that **from the cloned repository root**. The CLI (`vercel-labs/skills`) installs into
`./.agents/skills/` — *relative to the current directory* — and links that copy into each agent it
detects; add `-g` for user scope, or `-a claude-code` (or another agent) if detection picks the
wrong one. Measured on this machine: with `--agent claude-code` a `-g` install lands in
`~\.claude\skills\`, and only without an explicit agent does it go to `~/.agents/skills/`.
Afterwards tell the agent where the clone is: every path in `SKILL.md` is relative to it, and a
skill installed from a different directory cannot guess.

Two more things bite on a fresh machine: the CLI shells out to `git` to clone, so a `git` missing
from `PATH` fails with `spawn git ENOENT`; and it waits for GitHub to confirm the repository is
public before running its security audit, which under a rate limit is skipped
(`SKILLS_AUDIT_SKIPPED`) unless you export `GITHUB_TOKEN` or run `gh auth login`.

The fastest route is to hand the agent one instruction. Paste this into the chat, verbatim:

```text
Install this Agent Skill and set the tool up for me.

Repository: https://github.com/zmlm88/ModuleChipFirmwareVersionFlashingAssistant
Skill:      skills/zmlm88-firmware-flashing-assistant/   (SKILL.md + references/)

Clone the repository somewhere permanent first - it holds install.bat, app\ and sdk\, none of which
travel with a skill. Then read skills/zmlm88-firmware-flashing-assistant/SKILL.md and install the
skill so you can use it. Every path in that document is relative to the clone.

Follow it end to end: fetch the SDK with "install.bat --fetch", run install.bat, start the service
with start.bat, confirm the port answers, give me the local address as a link card (not as inline
link text), and ask me once whether the service should start automatically at sign-in.
Nothing is flashed without my confirmation - I pick the row.
```

Copy the folder into the skill directory your client reads (Claude Code: `~/.claude/skills/`;
generic: `~/.agents/skills/`; Doubao Office: `<workspace>/.user_skills/`).

### Where each AI tool looks for a skill

| Tool | Directory / import route |
|---|---|
| Doubao Office (workbench) | `<workspace>\.user_skills\zmlm88-firmware-flashing-assistant\` |
| Codex (CLI / IDE / App) | user scope `~/.agents/skills/`; the older `~/.codex/skills/` is still read |
| WorkBuddy | Skills page -> "+ Add skill" -> "Upload skill", pick the folder or a zip of it, then restart the client |
| Claude Code | `~/.claude/skills/` |
| VS Code Copilot | project scope `.github/skills/` |

Three rules apply to all of them: the agent has to run on this machine (the service is on
`127.0.0.1:9494` and both the xlsx and the flashing tools are local, so a cloud-only chat cannot
reach it); every path in `SKILL.md` is relative to the clone, so the agent has to be told where the
clone is; and the skill carries no `app\` or `sdk\`, so `install.bat` has to have run once.

It is listed on Skills Directory with a security grade of **A (100/100)**, from a scan of
`SKILL.md` and the two `references` files: [the listing](https://www.skillsdirectory.com/skills/zmlm88-zmlm88-firmware-flashing-assistant).
The "Install with Pro" box on that page is the directory charging for its detail view and ZIP
bundling; it has nothing to do with this skill, and installing it needs no Pro - `npx skills add`
or a plain clone both work.


Publishing: `npm i -g
@smithery/cli` → `smithery auth login` → `smithery skill publish
skills/zmlm88-firmware-flashing-assistant --namespace <your-username>`. skillsmp.com crawls
`SKILL.md` in public repositories, so nothing else is needed after pushing.

## Version

Currently **v1.7.9** — the footer shows it. The full history, back to 1.0, is in
[`CHANGELOG.md`](CHANGELOG.md).

- **1.7.9** (2026-12-21): the record sheet gains a **Project** column, and rows can be filtered by it. On the web every data row renders that cell as an editable combo box - pick a project already used in the column or type a new one, Enter or blur saves it, Esc reverts, and a new project becomes a candidate on every row at once. The column header carries a funnel for a multi-select filter (row count per project, select-all / half-checked, one-click clear); the selection is kept in `localStorage`, hides rows only and never writes to the xlsx. The xlsx-side structure - borders, the 18-wide column, and extending every full-width banner merge to the new column - comes from the new idempotent `scripts/add-project-column.py`, which backs the workbook up to `data/backups/` before it writes.
- **1.7.8** (2026-12-18): the `-g` claim in the README was wrong and is now measured - with `--agent claude-code` the skills CLI lands in `~\.claude\skills\`, and only without an explicit agent in `~/.agents/skills/`. The same paragraph now names two traps on a fresh machine: the CLI clones through `spawn git` (a `git` missing from `PATH` fails with `spawn git ENOENT`), and it skips its security audit when GitHub rate-limits the public check (`SKILLS_AUDIT_SKIPPED`). No code change.
- **1.7.7** (2026-12-18): listed on Skills Directory with a security grade of A (100/100) and the badge now sits at the top of this README; the skill `description` was trimmed to 912 chars to fit the agent-skills cap of 1024 (it was 1439, which makes directory validation fail outright), and the `Chinese triggers: ...` colon was dropped because a `: ` inside `description` breaks YAML parsing. No code change.
- **1.7.6** (2026-12-17): the skill description now carries Chinese trigger words (烧录助手, 固件烧录工具, 烧录记录表, 注入到烧录程序, J-Link 烧录, the local page on port 9494), so Chinese-language clients actually match it instead of needing the English wording; the README gained a table of where each AI tool reads a skill from - Doubao Office, Codex, WorkBuddy, Claude Code, VS Code Copilot - plus the three rules that decide whether it works at all. No code change.
- **1.7.5** (2026-12-17): the J-Link channel now works against J-Link's own device database - the
  model is checked against the `ExpDevList` export before a write (an unknown part is refused up
  front instead of failing after a full round), `-Device` is sent with the database spelling
  (`PY32F030x4` → `PY32F030X4`), and the chip dropdown can list the same family from the database
  through the new `GET /api/jlink/devices`; `-NoGui` is decided by probing the exe (V7.84f accepts it,
  V6.32g does not) while `-USB` is still never passed.
- **1.7.4** (2026-12-17): fixed `Save failed: Cannot read properties of undefined (reading 'mcu')`
  on J-Link inject - 1.7.3 handed the confirmation page a trimmed context, so "Save and inject" saved
  the options but never started a job (`info` was undefined); `-USB` / `-NoGui` are also dropped now,
  since J-Link Commander V6.32g rejects them as unknown options.
- **1.7.3** (2026-12-17): Inject on a J-Link category now opens the settings page itself as the
  confirmation - titled "J-Link inject - confirm", showing the row, the chip and the firmware to be
  written, with the button reading "Save and inject"; Cancel does nothing at all.
- **1.7.2** (2026-12-16): pasting into a field on the J-Link settings page (Chip model / -Device and
  friends) no longer gets swallowed by the sheet - it used to land in whichever cell you had selected;
  and Ctrl+C on a selected cell copies its value, which never worked because the grid has no real text
  selection.
- **1.7.1** (2026-12-16): deleting a category (whole-section Delete, or a bulk delete that empties a
  section) now also drops its entry in `data\tools.db` and the uploaded exe copy, so no orphan record is
  left behind; renaming a category in the sheet moves its registration and copy folder along.
- **1.7.0** (2026-12-16): a fourth channel, J-Link. Upload JLink.exe and it drives itself from the
  command line - -Device / -If / -Speed set once on a Configure button, the CommanderScript written
  and deleted per run. This one really erases and writes, so Inject asks with the full command line first.
- **1.6.2** (2026-12-16): the Tools panel opens on every attempt while a category has no flasher.
- **1.6.1** (2026-12-16): selecting a row or pressing Inject now checks the tool first — if the
  category has no usable flasher, the Tools panel opens on it instead of ending in an error line.
- **1.6.0** (2026-12-16): a category the code does not know can now be pointed at its own flasher.
  **More → Tools** uploads the exe into `data\tools\<category>\` and records the path in a small
  SQLite registry (`data\tools.db`: `flasher_tool` + `flasher_tool_log`, paths and sha256 only —
  the sheet is still the record store). Lookup order for every channel is now
  `data\tools.db` → `ZMLM88_*_TOOL_EXE` → bundled `sdk\` default. Also fixed two things that sent
  people looking in the wrong place: injecting an entirely empty row used to say *no chip model
  found — check the Chip column* (it now says the row is empty), and the chip dropdown in a
  freshly added category came up blank because `/api/chip-list` only implemented `kind=hs`
  (`esp` / `stm32` / `gen` now return the models already used in the sheet).
- **1.5.7** (2026-12-10): `demo.gif` re-recorded on the current UI. The old clip was shot on v1.3.4
  and its attachment column stays empty in all 99 frames — the firmware file goes straight into the
  tool, so "upload this row's attachment, then hand it to the programmer" is never shown. The new
  clip starts at the row's ＋, uploads the firmware (the button turns into a green ✓ and the service
  reports where the file landed), selects the row, and ends with the Espressif tool open on that
  file at offset `0x0`.
- **1.5.6** (2026-12-10): README rebuilt for a first-time reader — positioning, demo and three
  install commands come first, the Agent Skill notes moved below Quick start, and the version
  history moved into `CHANGELOG.md`. Added a **Network behaviour** section, because the service
  fetches one remote text file at startup and only `.env.example` and a single changelog line said
  so. Added `README.zh-CN.md` with a language switch at the top of both files.
- **1.5.5** (2026-12-09): walked Quick start end to end on a fresh clone instead of reading it -
  clone, drop both assets into `sdk\`, `install.bat --skip-st` (84 s, exit 0, unpacks BurnTool /
  flash_download_tool / hterm088-windows / python313 / scomm), then `install.bat` itself (25 s,
  exit 0, ST lands in `sdk\stm32cubeprog`, 58 files in `bin`, the JRE patch takes `bin\jre` to 186
  files and 96 DLLs, the 170 MB installer folder removed), then `start.bat --port 9495`: HTTP 200,
  `/api/state` and `/api/groups` both answer, three sample sections present. Two gaps fell out.
  Step 3 called the ST installer "silent" when it actually asks for elevation, and a refused UAC
  prompt is a perfectly normal outcome nobody had written down. `--skip-st` was missing from Quick
  start entirely. Both are in step 3 now, and `SKILL.md` says the same.
## Contact

WeChat: scan the QR code below. Email: **zmlm88@126.com**.

![zmlm88 WeChat contact QR code](zmlm88.png)

Use it for hardware questions, new chip families, or a commercial licence.

## Ownership and licence

This work (all source code, scripts, documentation and UI of
`ModuleChipFirmwareVersionFlashingAssistant`) is copyright **zmlm88**, contact
**zmlm88@126.com**. Copyright (c) 2026 zmlm88. All rights reserved.

- Personal study, research, self-use and non-commercial internal evaluation: install, run and
  modify freely. Continued use or non-commercial sharing of a modified version requires keeping
  the copyright notice and the full [`LICENSE`](LICENSE), and stating that it is "based on
  zmlm88's ModuleChipFirmwareVersionFlashingAssistant".
- **Company-internal non-commercial use is free and needs no permission**: a company may install
  and run it on its own machines for evaluation, internal tooling or pilot production, and an
  email to the author is enough to confirm the terms in writing for a larger rollout.
- **Commercial use, redistribution (mirroring / public forks / repackaging) and offering an
  equivalent service require prior written permission** (zmlm88@126.com).
- Do not remove, hide or alter any copyright notice, authorship mark, build fingerprint, audit
  chain or the author property written into the spreadsheet, and do not strip the fingerprints
  and keep distributing.
- Third-party flashing tools (STM32CubeProgrammer / Espressif Flash Download Tool / HiSilicon
  BurnTool / hterm and others) are copyright their respective vendors and remain under their own
  licences. They are **not** part of this repository's source tree: `sdk-all.zip` is assembled
  from the vendors' own installers and published as a Release asset so that a fresh clone can be
  installed without hunting each vendor for a download. It is governed by the vendors' terms, not
  by this project's licence, and it is not offered as a redistribution of those tools.

For provenance, the work carries a few author marks that are independent of the UI and do not
affect function: the copyright header in every source file, a build fingerprint
`zmlm88:<build-id>` written to the log at startup, the per-line hash chain in the audit trail,
and the author and build information written into the xlsx properties on every save. Full terms
in [`LICENSE`](LICENSE).