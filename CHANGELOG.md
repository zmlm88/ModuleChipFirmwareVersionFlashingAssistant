# Changelog

Every change to ModuleChipFirmwareVersionFlashingAssistant, newest first. The version number
here matches the footer of the web UI and `APP_VERSION` in `app/main.py`.

The list used to live at the bottom of the README. It was moved here unchanged so the README
can stay about what the tool is and how to install it.

## 1.7.9 (2026-12-21)

The record sheet gained a **Project** column, and rows can now be filtered by it.

- **New column**: headers named `Project` (or `所属项目` / `项目` / `项目名称`) are recognised. Each
  data row renders that cell as an editable combo box: pick a project already used in the column, or
  type a new one; Enter or blur saves it, Esc reverts to the stored value. A saved project is
  immediately a candidate on every row.
- **Header funnel**: the column header gets a small triangle that opens a multi-select filter - each
  item shows how many rows it holds, with select-all / half-checked on top and a one-click clear at
  the bottom; click outside or press Esc to close. Filtering only hides rows and never writes to the
  xlsx, and the selection sits in `localStorage` so it survives a reload. A category that lost rows
  says "filtered out N rows" next to its name and its block shrinks to match.
- **xlsx-side structure**: the save endpoint can write values only, not styles or merged ranges.
  Borders, the 18-wide column and the extension of every full-width banner merge (the title, the
  spacer rows between categories, the contact row at the bottom) are done by the new
  `scripts/add-project-column.py`: idempotent (a second run adds nothing) and it backs the workbook
  up to `data/backups/` before writing. Skipping it still works - the sheet just looks cut off on
  the right in Excel.
- The UI strings for the feature (`Project`, `Filter by project`, `Pick or type a project`,
  `Clear filter`, `picked`, `(empty)`, `No project has been filled in on this column yet`,
  `filtered out`) were added to the zh/en dictionary, so the English UI no longer leaks Chinese.

## 1.7.8 (2026-12-18)

Documentation only - not a line of code changed.

The README claimed `-g` installs into `~/.agents/skills/`. Running it shows otherwise: `npx -y skills add <repo> --skill <name> --agent claude-code -g` copies the skill into `~\.claude\skills\zmlm88-firmware-flashing-assistant\`, and `-g` only lands in `~/.agents/skills/` when no agent is named. Fixed in all three READMEs.

The same paragraph now names two traps found while measuring it:

1. The CLI clones through `spawn git`, so a `git` missing from `PATH` fails with `spawn git ENOENT` - and all the error says is "Failed to clone repository".
2. Before installing it asks GitHub to confirm the repository is public, then runs a security audit; when the API rate-limits, the audit is skipped with `SKILLS_AUDIT_SKIPPED` unless you export `GITHUB_TOKEN` or run `gh auth login`.

Worth recording as well: what gets installed is three files - `SKILL.md` and the two under `references\` - and `install.bat`, `app\` and `sdk\` do not travel with it, so a user-scope install sits outside the clone and the agent has to be told where the clone is.

Version stubs moved to 1.7.8, static asset stamp `20261217z08` -> `20261218z01`.

## 1.7.7 (2026-12-18)

Listed on [Skills Directory](https://www.skillsdirectory.com/skills/zmlm88-zmlm88-firmware-flashing-assistant) with a security grade of
A (100/100) - it scans the `SKILL.md` and both `references` files, three in total - and the badge now
sits at the top of the README.

Preparing the submission turned up a hard blocker: the agent-skills spec caps `description` at 1024
characters and wants both what it does and when to use it. Ours was 1439, so directory validation
rejects it outright; it is now 912, keeping all four channels (ESP32 / HiSilicon / STM32 / J-Link),
injection, troubleshooting and the Chinese triggers. The colon in `Chinese triggers: ...` also went
away - a `: ` inside `description` makes YAML read it as a mapping and the whole frontmatter dies
with `mapping values are not allowed here`, which is exactly how a submission fails while the file
looks fine by eye.

No code change; version stubs moved to 1.7.7 and the static asset stamp from `20261217z07` to
`20261217z08`.

## 1.7.6 (2026-12-17)

Documentation only; not a line of code changed. The skill's `description` was English end to end,
which meant a Chinese-language client could not tell that this skill is the flashing assistant -
installed, but never picked. The description now carries Chinese trigger words (烧录助手 /
固件烧录工具 / 烧录记录表 / 芯片型号记录 / 注入到烧录程序 / J-Link 烧录 / the local page on port
9494).

The README gained a table under "As an Agent Skill" for where each AI tool reads a skill from:
Doubao Office `<workspace>\.user_skills\`, Codex user scope `~/.agents/skills/` (the older
`~/.codex/skills/` is still read), WorkBuddy through its Skills page with a folder or zip upload
plus a client restart, Claude Code `~/.claude/skills/`, VS Code Copilot project scope
`.github/skills/`. Plus the three rules that decide whether any of it works: the agent has to run
on this machine (a cloud-only chat cannot reach `127.0.0.1:9494`), it has to be told where the
clone is, and `install.bat` has to have run once.

## 1.7.5 (2026-12-17)

The J-Link channel learned about J-Link's device database: whether the part is known, how it is
spelled, and what the chip dropdown offers now all follow that list. Parts the database does not
carry (Puya PY32 and friends) need the vendor device description dropped into
`%APPDATA%\SEGGER\JLinkDevices` first, as described in the README.

- **The device database is checked before a write**: without a known device J-Link cannot pick a
  flash algorithm and `loadfile` into flash always fails, yet Commander does not validate `-Device`
  at startup (a bogus model still exits 0), so the mistake only surfaced after the target had been
  addressed. The device list is now exported once through J-Link's own `ExpDevList` (cached for
  7 days, re-exported at once when a support pack has just been installed); a model missing from it
  is refused with "J-Link's device database has no …", together with why it cannot be written and
  what the two options are. The settings page shows the same warning in red.
- **The model is sent with the database spelling**: `PY32F030x4` → `PY32F030X4`. The settings page
  fixes it up when opened, and the preview, the stored options and the real command line agree, so
  a lowercase preview no longer looks like a typo.
- **The chip dropdown offers the database entries**: a new category (Puya, Nordic, …) used to have
  only "models already used in this section" as candidates, so installing a support pack changed
  nothing on screen. Clicking the chip cell now asks the new `GET /api/jlink/devices?q=<prefix>`
  endpoint for the same family (`PY32F030x4` → 14 PY32 parts), preferring the database spelling.
- **`-NoGui` is decided by probing**: V7.84f accepts it (and it suppresses the "no emulators
  connected, connect via TCP/IP instead?" dialog), the 2019 V6.32g rejects it and aborts on the
  unknown option. A probe runs once per exe and the result is cached; `-USB` is still never passed.

## 1.7.4 (2026-12-17)

Fixed `Save failed: Cannot read properties of undefined (reading 'mcu')` on J-Link inject, and
dropped the two options the bundled J-Link Commander does not accept.

- **The inject context is no longer lost**: 1.7.3 handed only `{row, chip, file}` to the
  confirmation page, and "Save and inject" then started the job with that trimmed object, so `info`
  was undefined, reading `info.mcu` threw, and the outer `catch` turned it into "Save failed". The
  options were in fact saved; no job was ever created and J-Link was never called. The
  confirmation page now carries the full context and continues straight into the real write. If the
  context really is missing, it says "Lost the inject context - press Inject to programmer again"
  instead of throwing on undefined.
- **`-USB` / `-NoGui` are not passed any more**: J-Link Commander V6.32g answers both with
  `Unknown command line option -USB.` and exit code 1, so command-line parsing died before the probe
  was even addressed. The command is now `JLink.exe -Device … -If … -Speed … -AutoConnect 1
  -ExitOnError 1 -CommanderScript <temp script>`, and the settings page no longer shows the USB
  index and `-NoGui 1` rows (stale `usb` / `nogui` keys in the db are dropped on the next save).

## 1.7.3 (2026-12-17)

Injecting on a J-Link category no longer stops at a one-line `confirm()` - the settings page becomes
the confirmation.

- Pressing Inject with a J-Link category opens the settings panel itself, titled **J-Link inject -
  confirm**, saying which row, which chip and which firmware it is about to write, with the
  `-Device` / `-USB` / `-If` / `-Speed` fields and the three switches still editable and the command
  preview live. The button reads **Save and inject** and only that starts the write; Cancel does
  nothing (no half-created job).
- The panel gained a "Firmware …" line showing the file for this run.
- Closing the panel (Cancel / Close / backdrop / Esc) cancels the pending confirmation, so a later
  plain save is not mistaken for one.

## 1.7.2 (2026-12-16)

Copying a chip model into the `-Device` field, in both directions.

- **Paste no longer gets stolen by the sheet**: the page-level paste handler used to write into the
  currently selected cell no matter where the focus was, so pasting a model into Chip model / `-Device`
  on the J-Link settings page left the input empty and dropped the text into the grid. Paste now
  belongs to the control that has focus (any input, textarea, select or popup).
- **Ctrl+C works on a selected cell**: the grid draws its cells, so there was never a real text
  selection to copy - pressing Ctrl+C copied nothing. A selected cell now goes to the clipboard
  (`execCommand` first, so no permission prompt; the async clipboard API as a fallback) with a
  "Copied C22: PY32F030x4" toast.
- The keyboard hint at the bottom mentions Ctrl+C.

## 1.7.1 (2026-12-16)

Deleting a category, or renaming one, no longer leaves a registry record with no category behind it.

- **Delete takes the registration with it**: a whole-section Delete, or a bulk delete that empties a
  section, also removes that category's row from `data\tools.db`. The uploaded exe copy under
  `data\tools\<category>\` goes too; a registration pointing outside the tool (Program Files and the
  like) only loses the row - the original file is left alone.
- **Rename follows**: change a category name (the first cell in column B) and save, and the registry
  row and the upload folder are renamed with it, the relative `exe_path` rewritten, and a `(rename)`
  line appended to the history log. It refuses to overwrite a name that is already registered.
- Front end: the delete confirmation spells out that the registry entry goes too; the toast says
  whether a registration was removed; a rename toasts that the registration moved with it and drops
  the cached tool status so the next row-pick or Inject looks it up again.

## 1.7.0 (2026-12-16)

A fourth channel: **J-Link**. Upload `JLink.exe` under Tools and the category is driven from the
command line instead of a GUI. The channel is picked from the file name, so it works for any chip -
the point of a J-Link is that it is not tied to one family.

- **Configure button** on the J-Link row in Tools: chip model (`-Device`, required), USB index
  (`-USB`), interface (`-If`), speed (`-Speed`) and the three switches (`-AutoConnect` / `-NoGui` /
  `-ExitOnError`), plus a live preview of the command line. Stored in `data\tools.db` as
  `flasher_tool.opts`; the exe path is still the only thing the row is about.
- **The CommanderScript is generated per run**: `r` / `h` / `loadfile "<firmware>"` / `r` / `g` / `q`,
  written to a temp file, used, deleted. No `.jlink` file to keep around.
- **`-Device` is required**: without it the category is not `ready` (J-Link cannot pick a flash
  algorithm), so selecting the row or pressing Inject opens this config page instead of starting
  anything. Compared with 1.6.2, this is the one path that has a second gate.
- **This channel really writes.** The other three only pre-fill a window and leave START to you;
  J-Link runs to completion in one call, so Inject first shows the full command line and asks.
- New `GET/POST /api/tools/options` for those settings; `GET /api/tools/status` gains `opts` and
  `configured`. `data\tools.db` gains an `opts` column - old databases are migrated in place on
  startup, so nothing to do when upgrading.

## 1.6.2 (2026-12-16)

The Tools panel now opens on every attempt, not once per page load. v1.6.1 suppressed repeat pops
for the same category so they would not interrupt typing; that read as "the second click does
nothing", which is worse than the interruption it avoided.

- Selecting a row, pressing Inject, or selecting the row again after closing the panel all open
  Tools on that category while it still has no usable flasher.
- The only case that still does nothing extra is the panel already being open on that same
  category — no re-render, no second toast.

## 1.6.1 (2026-12-16)

Selecting a row is now also a check: when that category has no flasher yet, the Tools panel opens on
it instead of leaving a dead end behind one line of error text.

- **New `GET /api/tools/status`.** Answers "can this category start a tool right now?" for one
  category or for all of them: `registered`, `exists`, `ready`, plus `builtin` when the bundled
  Espressif, HiSilicon or ST channel finds its own exe. A registered file that was deleted since
  comes back as `exists: false`, which is what makes re-uploading the only sensible next step.
- **Selecting a row checks the tool.** The dot in the Inject column and the row number both open
  Tools, pre-selected on that category, with a line saying what is missing. Once per category per
  page load, so it does not pop again while you are filling the row in.
- **Inject checks before it posts, not after.** With no usable tool the config panel opens and no
  job is submitted; an empty row no longer reaches the "row is still empty" message first, because
  the category name is known from the block, not from the chip cell.
- The Tools list is translated now (empty state, file present / missing, unregister). Those lines
  are injected after the translation pass, so they used to stay Chinese in the English UI.

## 1.6.0 (2026-12-16)

A category the code does not know can now be pointed at its own flasher, and the two messages that
sent people to the wrong place are fixed.

- **`data\tools.db` (SQLite) — flasher path registry.** New module `app/toolsdb.py`, two tables:
  `flasher_tool` (vendor + driver + exe_path + sha256 + size + updated_at, one row per category and
  channel) and `flasher_tool_log` (old path → new path, when, who). It stores paths only; the xlsx
  is still the record store. Defaults to `data\tools.db`, `ZMLM88_TOOLS_DB` overrides.
- **More → Tools in the UI.** Lists the registry (path, sha256, whether the file is still there,
  when it was registered), uploads an exe into `data\tools\<category>\`, and unregisters an entry
  without deleting the file. Endpoints: `GET /api/tools`, `POST /api/tools` (raw body, no
  python-multipart dependency), `POST /api/tools/register` (point at an exe already on disk),
  `DELETE /api/tools`. Every change goes into the audit chain.
- **Tool lookup order is now `data\tools.db` → `ZMLM88_*_TOOL_EXE` → bundled `sdk\` default** for
  the Espressif (`app/espflash.py`), HiSilicon (`app/hisilicon.py`) and ST (`app/stcubeprog.py`)
  channels, so all three can be repointed from the UI instead of `.env`.
- `app/flasher.py` no longer answers everything with "no flashing channel for this chip". A
  category with a registered tool says so and explains that generic categories only launch the
  program; a category with no tool says which page registers one; a registered-but-missing exe
  names the path.
- **Row 22 class of confusion fixed.** Injecting an entirely empty row used to report "no chip
  model found — check the Chip column". It now says the row is empty and what to fill in first.
- **Chip dropdown no longer blank in a new category.** `/api/chip-list` only implemented `kind=hs`
  and returned an empty list for `esp` / `stm32` / `gen`; the three now return the models already
  used in the sheet, so a freshly added category has something to pick from.
- `data\tools.db`, `data\tools\` are runtime data and stay out of the repository (`data/*` in
  `.gitignore` already covered them).

## 1.5.7 (2026-12-10)

Documentation and demo only; no code change.

- `demo.gif` re-recorded on v1.5.7. The previous clip dated from v1.3.4: its attachment column is
  empty in every frame, so the step that matters - upload the firmware as a row attachment, then
  inject it into the programmer - was not visible. The new clip uploads an attachment, selects the
  row, and ends with the Espressif tool open on that file at offset `0x0`.
- The demo caption in `README.md` and `README.zh-CN.md` now describes what the clip shows.

## 1.5.6 (2026-12-10)

README rebuilt for a first-time reader instead of for the person who wrote it: one-line
positioning, the demo and three install commands now come before anything else, and the Agent
Skill notes moved below Quick start where they belong.

- Added a **Network behaviour** section. The service fetches one remote text file at startup and
  renders it in three places in the UI; this was only described in the changelog entry for 1.3.3
  and in .env.example, so anyone installing the tool had no way to know. The section names the
  URL, the cache file, what is not sent, and the two variables that turn it off or move it.
- `ZMLM88_AD_ENABLE` / `ZMLM88_AD_URL` / `ZMLM88_AD_REFRESH` added to the configuration
  table; previously the README listed four variables and implied that was all of them.
- Full version history moved to this file. The README now keeps the last three entries.
- The licence section said third-party flashers are not redistributed while a 339 MB archive
  containing their installers sits in the Release. Reworded to say what is actually true: they
  are not in the source tree, the archive is assembled from the vendors' own installers, and
  their own terms apply to it.
- Added `README.zh-CN.md`. The project is built around HiSilicon parts, `scomm` and Chinese
  Windows, and the Chinese README was dropped in 1.3.6; it is back as a translated copy with a
  language switch at the top of both files.
- Licence 1.2: company-internal non-commercial use is now explicitly permitted without asking.
  It sat in a grey area - section 1 allowed use on the team's own machines for non-commercial
  purposes while 2.1 required permission for use in a revenue-generating production process
  inside a company, and a pilot line could be read either way. 1.3 now says evaluation,
  internal tooling and pilot production are free; selling, bundling and hosted services stay
  under section 2.

---

## Earlier versions

- **1.5.5** (2026-12-09): walked Quick start end to end on a fresh clone instead of reading it -
  clone, drop both assets into `sdk\`, `install.bat --skip-st` (84 s, exit 0, unpacks BurnTool /
  flash_download_tool / hterm088-windows / python313 / scomm), then `install.bat` itself (25 s,
  exit 0, ST lands in `sdk\stm32cubeprog`, 58 files in `bin`, the JRE patch takes `bin\jre` to 186
  files and 96 DLLs, the 170 MB installer folder removed), then `start.bat --port 9495`: HTTP 200,
  `/api/state` and `/api/groups` both answer, three sample sections present. Two gaps fell out.
  Step 3 called the ST installer "silent" when it actually asks for elevation, and a refused UAC
  prompt is a perfectly normal outcome nobody had written down. `--skip-st` was missing from Quick
  start entirely. Both are in step 3 now, and `SKILL.md` says the same.
- **1.5.4** (2026-12-09): tested the previous wording for real instead of trusting it. Installed
  the skill from the published tag into an empty directory: it lands in
  `.agents\skills\zmlm88-firmware-flashing-assistant\` with `SKILL.md` + `references/` only -
  no `install.bat`, no `app\`, no `sdk\`, no `requirements.txt` - so all 35 relative paths in
  `SKILL.md` pointed at nothing, and the text matched the repo byte for byte once line endings were
  normalised. A second install inside a clone showed the project root is `..\..\..` from the skill
  folder, so 1.5.3's 'stop and ask' would have interrupted the user while the answer sat three levels
  up. It now says to walk up until `install.bat` appears and only ask when it does not.
- **1.5.3** (2026-12-09): the Path convention in `SKILL.md` assumed the reader was already standing
  in the project root. A skill installed with `npx skills add` sits in `.agents\skills\...` with no
  code beside it, so every relative path resolved into the skill folder and `install.bat` was never
  there. It now says to stop and ask for the clone path when `install.bat` is absent, rather than
  guess one. Found while checking that: the working copy's `SKILL.md` was still the pre-1.4.9 text
  and had lost the `stm32cubeprog-jre-2.24.0.zip` paragraph entirely, so the two copies disagreed
  on which files ship in the Release. Both are byte-identical again.
- **1.5.2** (2026-12-09): the `npx skills add` line near the top was a bare command with no
  context. The CLI installs *project-scoped* - relative to wherever you run it - and a skill
  carries only `SKILL.md` + `references/`, never `install.bat`, `app\` or `sdk\`. Verified the
  real behaviour instead of guessing: `--list` prints "Found 1 skill" and writes nothing; an install
  puts the folder at `./.agents/skills/`, symlinks it into the 14 agents it detected, and drops a
  `skills-lock.json`. README and the paste instruction now say to clone first, run the command from
  the clone, and tell the agent where that clone is.
- **1.5.1** (2026-12-09): README now carries a copy-paste install instruction for the Agent Skill -
  repository, skill folder, and the order to do things in (`--fetch`, `install.bat`, `start.bat`,
  prove the port, hand over a link card, ask once about sign-in, never flash without a pick).
  Also fixed the "Currently v1.3.9" line at the bottom, which had not moved since 1.3.9.
- **1.5.0** (2026-12-09): `install.bat` now creates `sdk\` even when it downloads nothing. Every
  document says "drop the file into `sdk\`", yet a fresh clone has no such folder and the script
  only made one inside `--fetch`, so the instruction could not be followed without creating the
  directory by hand. Checked by exporting HEAD to an empty folder and running the installer: exit
  code 0, and `sdk\` now exists and is empty. Also rewrote the `[STM32] installer not found`
  message, which said "again" and "back" to people who had never installed it.
- **1.4.9** (2026-12-09): `--fetch` now pulls `stm32cubeprog-jre-2.24.0.zip` too. It is a separate
  Release asset and was never inside `sdk-all.zip`, yet three places claimed otherwise (the
  `fix-st-jre.ps1` header, its offline hint, and a comment in `install.bat`), so anyone following
  those instructions went hunting for a file that was not there. Downloading is now one shared
  subroutine, `:fetch_one`; the 339 MB zip is required, the 2.4 MB patch is a warning only.
- **1.4.8** (2026-12-09): `install.bat --fetch` downloads `sdk-all.zip` from the Release and
  verifies the SHA-256, so a fresh clone no longer needs a manual download. Without the flag the
  script prints the URL and stops at the vendor-tools step. Fixed a real bug found while testing:
  with no arguments `set "ARGS=%*"` left `ARGS` undefined, so `%ARGS:--fetch=%` was never expanded
  and cmd aborted with "goto was unexpected at this time" - i.e. plain double-click broke.
- **1.4.7** (2026-12-09): `sdk-all.zip` (339.4 MB) and `stm32cubeprog-jre-2.24.0.zip` are now
  published as Release assets, so a clone can actually be installed. Quick start links to the
  Releases page instead of saying "this repository's Release", and the SHA-256 in the README was
  verified against the uploaded file.
- **1.4.6** (2026-12-09): the skill delivers the local address as a link card (an artifact carrying
  the project name) instead of an inline Markdown link, which renders as blue underlined text
  inside the paragraph.
- **1.4.5** (2026-12-09): the page `<title>` is `ModuleChipFirmwareVersionFlashingAssistant`, matching
  the link label the skill hands over, so a client that reads the page title still shows the
  right card. The e-mail signature stays inside the page and at the table footer.
- **1.4.4** (2026-12-09): the skill now tells the agent to prove the port answers and then hand
  over a clickable `ModuleChipFirmwareVersionFlashingAssistant` link to `http://127.0.0.1:9494/`,
  using the real port and keeping the link out of code blocks so it renders as a card.
- **1.4.3** (2026-12-09): the skill now asks whether the service should start automatically at
  sign-in, and registers it only after a yes — a per-user Startup shortcut with `--no-browser`
  (needs no administrator rights), plus how to check, run and remove it, and the elevated
  scheduled-task variant for tools that demand admin.
- **1.4.2** (2026-12-09): the skill now ships its references — `references/api.md` (every endpoint,
  request body and the job contract) and `references/vendors.md` (where each vendor tool lives,
  how it is driven, the traps), both English. SKILL.md gained a Code map and a Further reading
  section, and the directory tree mentions the folder.
- **1.4.1** (2026-12-09): fixed a doc/code mismatch — SKILL.md quoted "this chip has no matching
  flashing channel", but `app\flasher.py` actually returns "No flashing channel for this chip";
  the work copy got the same wording, the sample-row note and the binary rules for gif/png.
- **1.4.0** (2026-12-09): the skill installs straight from the repository (`npx skills add`), and
  its description now names ESP32 / ESP8266 / WS53 / WS63 literally, so searching a chip family finds it.
- **1.3.9** (2026-12-08): README gained a Demo section labelling the screen recording, and a
  Contact section with the WeChat QR code (zmlm88.png). SKILL.md wording fixes: licence link
  depth, the plus sign on the upload button, and the copyright line's spelling.
- **1.3.8** (2026-12-08): a category named Espressif now routes to the Espressif flasher exactly
  like the Chinese name does. Only the Chinese name was recognised before, so an English sheet fell
  through to the fallback.
- **1.3.7** (2026-12-08): SKILL.md is English-only too, so README, LICENSE and the Agent Skill
  description all read in one language.
- **1.3.6** (2026-12-08): README and LICENSE are English-only now — the Chinese copy and the
  "Chinese text prevails" summary are gone.
- **1.3.5** (2026-12-08): dropped the legacy `.env` prefix compatibility layer — configuration
  recognises `ZMLM88_` only, and no second prefix is kept in the code.
- **1.3.4** (2026-12-08): job messages no longer mix Chinese into the English UI —
  "Opening the programmer tool…" and the job status text follow the interface language.
- **1.3.3** (2026-12-08): remote content is now fetched once when the service starts —
  synchronously, so the first paint already has it; no longer re-fetched every 3 minutes by
  default (set an interval in `.env` to restore polling). The startup banner reports the fetch
  status without printing the source URL.
- **1.3.2** (2026-12-08): `sdk-all.zip` now ships a ready-to-unpack portable `python313\`, so
  first-time installs no longer depend on the Python installer running silently (on some machines
  `/quiet` fails and the run stops at `[1]`); the silent install is kept as a fallback, with
  installer exit codes, `logs\python-install.log` and an automatic GUI-installer fallback. pip
  installs now prefer a China mirror (Tsinghua → Aliyun → official), since direct PyPI
  connections often drop mid-download.
- **1.3.1** (2026-12-08): all installer and self-check output is now English; fixed the STM32
  silent-install script failing to parse under Windows PowerShell 5.1 (it was UTF-8 without BOM,
  so its Chinese text was decoded as GBK and quotes paired up wrong); Chinese comments in
  `install.bat` were being cut into commands under `chcp 65001` and are all English now; pip
  installs fall back "default index → Tsinghua mirror → Aliyun mirror" with more retries.
- **1.3** (2026-12-08): release tidy-up — added LICENSE, ownership statements in the README and
  copyright headers in every source file, tagged the release and made a timestamped baseline
  archive.
- **1.2** (2026-12-08): time column down to seconds; attachments are stored as "chip + firmware
  file + time" and renamed automatically when the chip or firmware file name changes; HiSilicon
  injection picks the exact chip from the chip table (`w63` → `WS63`, so a short name still
  matches) and STM32 injection fills the path into CubeProgrammer and switches to the "erase and
  program" page; licence tightened to proprietary, copyright headers everywhere, and three
  provenance marks added (build fingerprint / audit hash chain / xlsx author property).
- **1.1** (2026-12-08): attachments moved to `data\firmware`; STM32 no longer asks for a chip,
  injection only fills the file path; chip dropdowns restored for HiSilicon / STM32; UI
  switchable between Chinese and English.
- **1.0**: first single-PC release — online table editing, one-click injection, serial tool.
