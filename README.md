# ModuleChipFirmwareVersionFlashingAssistant

A firmware version record table, plus one click to push a row into the vendor flashing tool on
this machine. **Everything runs on a single Windows PC**: one FastAPI process serves the web UI,
reads and writes the xlsx in place, and drives each vendor's flasher — no nginx, no flashing
agent, no server to connect to. Port **9494**, UI in English by default with a Chinese switch.
Version **v1.5.5**.

> **Also installable as an Agent Skill**:
> `npx skills add https://github.com/zmlm88/ModuleChipFirmwareVersionFlashingAssistant --skill zmlm88-firmware-flashing-assistant`
>
> Run that **from the cloned repository root**. The CLI (`vercel-labs/skills`) installs into
> `./.agents/skills/` — *relative to the current directory* — and then links that copy into each
> agent it detects; add `-g` to put it in `~/.agents/skills/` instead, and `-a claude-code` (or
> another agent) if detection picks the wrong one.
>
> It copies the skill folder — `SKILL.md` plus `references/` — and nothing else. `install.bat`,
> `app\`, `data\` and `sdk\` are **not** part of a skill, so clone the repository and finish Quick
> start first. Afterwards tell the agent where that clone is: every path in `SKILL.md` is relative
> to it, and a skill installed from a different directory has no way to guess.

## Demo

The animation below is a real screen recording, not a mock-up. Select a row and hit **Inject to
programmer**: the Espressif tool opens by itself with the file path, download row and offset
`0x0` already filled in — only START is left for a human to click.

![demo.gif — select a row, click Inject to programmer, and the Espressif tool opens with the file already filled in](demo.gif)

```cmd
install.bat      :: one-time: create .venv + install deps + generate .env + unpack sdk + self-check
start.bat        :: daily: start the service and open http://127.0.0.1:9494/
stop.bat         :: stop the service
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

## Layout

```
app/         FastAPI backend (main / flasher / espflash / hisilicon / stcubeprog / stm32prog / serve / check / env) + static frontend
skills/      SKILL.md + references\ for AI agents
templates/   starter spreadsheet (zmlm88-software-records.xlsx, 3 sample rows)
sdk/         vendor tools, resolved by relative path, never committed (supplied by sdk-all.zip)
tools/       install-stm32.ps1 (ST install fallback), fix-st-jre.ps1 (restore the embedded JRE)
data/        runtime data; only the directory skeleton (.gitkeep) is in the repo
  ├─ zmlm88-software-records.xlsx   the record table, copied from templates\ on first install
  ├─ backups\                       automatic pre-save backups (last 3 kept)
  └─ firmware\                      uploaded firmware, injection picks the newest by "chip_file_time"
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

If your client has no skill mechanism, the same result comes from pointing the agent at the
repository and telling it to read `SKILL.md` first, then follow it.

The entry point is
[`skills/zmlm88-firmware-flashing-assistant/SKILL.md`](skills/zmlm88-firmware-flashing-assistant/SKILL.md).
Copy that folder into the skill directory your client reads (Claude Code: `~/.claude/skills/`;
generic: `~/.agents/skills/`; Doubao Office: `<workspace>/.user_skills/`).

Publishing: create a public GitHub repo → `git remote add origin <url>` → `git push -u origin
main` → upload `sdk-all.zip` to the Release. For Smithery: `npm i -g @smithery/cli` →
`smithery auth login` → `smithery skill publish skills/zmlm88-firmware-flashing-assistant
--namespace <your-username>`. skillsmp.com crawls `SKILL.md` in public repositories, so just wait
for indexing after pushing.

## Version

Currently **v1.5.5**. The footer shows the version.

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
- **Commercial use, redistribution (mirroring / public forks / repackaging) and offering an
  equivalent service require prior written permission** (zmlm88@126.com).
- Do not remove, hide or alter any copyright notice, authorship mark, build fingerprint, audit
  chain or the author property written into the spreadsheet, and do not strip the fingerprints
  and keep distributing.
- Third-party flashing tools (STM32CubeProgrammer / Espressif Flash Download Tool / HiSilicon
  BurnTool / hterm and others) are copyright their respective vendors; this repository does not
  redistribute them and their own licences apply.

For provenance, the work carries a few author marks that are independent of the UI and do not
affect function: the copyright header in every source file, a build fingerprint
`zmlm88:<build-id>` written to the log at startup, the per-line hash chain in the audit trail,
and the author and build information written into the xlsx properties on every save. Full terms
in [`LICENSE`](LICENSE).