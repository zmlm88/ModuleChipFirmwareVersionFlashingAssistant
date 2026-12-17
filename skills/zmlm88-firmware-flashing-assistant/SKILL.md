---
name: zmlm88-firmware-flashing-assistant
description: Windows single-PC tool (FastAPI + WebUI, port 9494) that keeps a chip firmware version record table in xlsx and pushes one selected row into the local vendor flasher with a single click. Covers Espressif ESP32 and ESP8266 through Flash Download Tool, HiSilicon WS53 and WS63 through BurnTool, and STM32 through STM32CubeProgrammer; other families such as Bouffalo, LCM32 or XuanYuan can be recorded in the same table, and their own local exe can be registered through More -> Tools (data\tools.db), which launches it with the firmware path but does not drive its controls. Upload JLink.exe instead and the same category is driven over the SEGGER J-Link command line (device, interface and speed set once on a Configure button, a CommanderScript generated and deleted per run) - that channel really erases and writes the chip, unlike the three GUI channels that only pre-fill a window. Use it when the user wants to add, edit or delete firmware records (category sections, chip, firmware file, image number, time), upload or download a firmware file, click 'Inject to programmer' to open the matching tool with the file path and flash offset already filled in, diagnose a failed injection (job status, log tail), or install, migrate, self-check, auto-start this single-PC service at sign-in, and hand the user a clickable local address once it is up. Chinese triggers: 烧录助手 / 固件烧录工具 / 烧录记录表 / 芯片型号记录 / 注入到烧录程序 / J-Link 烧录 / 端口 9494 的本地烧录页面.
---

# ZMLM88 firmware records + injection (single-PC)

One Python process serves the web UI, reads and writes the xlsx, and drives the vendor flashing
tools on this machine. No server, no nginx, no remote agent.

> **Path convention**: every command and path below is relative to the **project root** (the
> cloned repository, the folder that holds `install.bat`). This `SKILL.md` lives in
> `skills\zmlm88-firmware-flashing-assistant\` and the `references\` folder beside it holds the
> detailed notes; installing it as a skill carries `SKILL.md` + `references\` along. The code
> stays in the repository, so run `install.bat` first and then follow this document.
>
> **If `install.bat` is not in the current directory, walk up before asking.** A skill installed
> with `npx skills add` carries no code: `SKILL.md` lands in
> `.agents\skills\zmlm88-firmware-flashing-assistant\`, three levels below the clone root, so from
> there the project root is `..\..\..`. Go up until you find `install.bat` and work from that
> directory. Only if nothing turns up — the skill was installed somewhere unrelated to the clone —
> ask the user where the clone is. Do not guess a path, and do not substitute the skill folder for
> the project root.

## Prerequisites

- Windows 10/11 — the service and all flashing tools must live on the same machine. Python 3.11+
  is taken from the system first; if absent, the portable `python313\` inside `sdk\sdk-all.zip`
  is used.
- Vendor tools go in `sdk\` under the project root and the code only resolves relative paths
  (see `references/vendors.md`).
  `install.bat` unpacks `sdk\sdk-all.zip` and installs STM32CubeProgrammer into `sdk\stm32cubeprog`.
  That install asks for elevation - a UAC prompt the user has to accept; if they refuse, only the
  STM32 route is missing and the self-check says so. Use `install.bat --skip-st` when they only
  flash Espressif / HiSilicon.
- **Those files are not in the repository** — they ship as Release assets, so a fresh clone has an
  empty `sdk\` and `install.bat` on its own stops at that step with a warning. Two files matter:
  - `sdk-all.zip` (339 MB) — the vendor toolchains plus portable Python 3.13. Required: without it
    every flashing route dies with `no …exe found`.
  - `stm32cubeprog-jre-2.24.0.zip` (2.4 MB) — 60 JRE natives that a killed or low-privilege
    STM32CubeProgrammer install leaves out. **It is not inside `sdk-all.zip`**; it is a separate
    asset. It matters because `install.bat` deletes the 170 MB ST installer folder once the install
    verifies, which is exactly the folder `tools\fix-st-jre.ps1` would otherwise use to rebuild a
    broken JRE.

  Two ways to get them:
  - `install.bat --fetch` — downloads both from the latest Release with curl and refuses each file
    unless its SHA-256 matches. The big one takes roughly 30 minutes on a slow line; run it in a
    window the user can see, do not hide it.
  - Download both from
    <https://github.com/zmlm88/ModuleChipFirmwareVersionFlashingAssistant/releases/latest> and drop
    them into `sdk\` before running `install.bat`.

  Check both exist before telling the user the install succeeded.
- The top-bar "Serial tool" button launches `sdk\hterm088-windows\hterm.exe` directly; no extra
  configuration needed.
- The spreadsheet is `data\*.xlsx` (with more than one present, `ZMLM88_XLSX` in `.env` is
  required). On first install `templates\zmlm88-software-records.xlsx` brings three sample rows
  (ESP32 / STM32F030C8T6 / w63) — samples, not real data; delete them freely.

## Start / self-check / stop

```cmd
install.bat                            :: create .venv, install deps, unpack sdk, generate .env, self-check
start.bat                              :: start the service and open the browser (default http://127.0.0.1:9494/)
stop.bat                               :: stop the service (kills by port)
.venv\Scripts\python.exe -m app.check  :: self-check any time: deps, folders, spreadsheet, tool paths, port
```

After changing Python code you must restart the service (`stop.bat` → `start.bat`), otherwise the
old logic keeps running.

## Hand the address to the user

The service is useless until the user can click into it. Once the port answers, deliver the
address as a **link card**, not as text in the reply body:

- In Work / Doubao, deliver the URL as an artifact: `present_files` with `source` set to
  `http://127.0.0.1:9494/` and `name` set to `ModuleChipFirmwareVersionFlashingAssistant`. That
  renders the rounded card with a link icon, the project name and a timestamp — which is what the
  user expects.
- **Do not settle for inline `[text](url)` in a paragraph.** It renders as blue underlined text
  in the middle of the answer. That is the "ugly" the user will complain about, even though the
  link technically works. Only fall back to a bare Markdown link on its own line when the client
  has no card channel at all.

Rules for the agent:

- **Prove it is up first.** `Invoke-RestMethod http://127.0.0.1:9494/api/version` must come back
  with `revision`, `version`, `build`, `sig` and `author`. No answer means the service is not
  running — say what failed and point at the log instead of handing over a dead link.
- **Use the real port.** `--port` on the command line wins, then `ZMLM88_PUBLIC_PORT` in `.env`,
  then the 9494 default. Do not print 9494 when the user started it with `start.bat --port 8088`.
- **The card title is exactly the project name**: `ModuleChipFirmwareVersionFlashingAssistant` — no
  version suffix, no "local", no "web UI", no port number. The page's own `<title>` carries the
  same string, so a client that reads the page title instead of the label still shows the same
  card. Do not rename it to "firmware table" or anything descriptive.
- **Never put the URL in a code block**, and never hand over an address that did not pass the
  health check above.
- **It is a local address.** `127.0.0.1` only works on this PC. From a phone or another machine
  the user needs `--host 0.0.0.0` plus an inbound firewall rule; that is a separate decision, so
  ask before exposing the port to the network.
- **Hand it over once per session**, right after the service came up, not as a banner on every
  reply. When it is already running and the user asks again, repeat it without restarting anything.

## Start automatically at sign-in (ask the user first)

Once `install.bat` has finished and `start.bat` has been proven to work, **ask the user once**
whether the service should come up by itself after a reboot. Phrase it as a plain yes/no
question, for example: *"The service works now. Do you want it to start automatically every time
this PC boots, or would you rather start it by hand with `start.bat`?"*

Rules for the agent:

- **Never register anything before the user answers yes.** No shortcut, no registry value, no
  scheduled task. If the answer is no or unclear, leave the machine exactly as it is and say so.
- Explain the trade-off in one line: auto-start keeps the page reachable at
  `http://127.0.0.1:9494/` right after boot, but the service then runs whenever the user is signed
  in, whether or not they are flashing anything.
- A shared or lab machine is a reason to decline — say it once, do not push.

### Enabling it (verified, no administrator rights needed)

A shortcut in the per-user Startup folder. This does not touch the registry, does not need
elevation, and is removed by deleting one file.

```powershell
$root = '<project root>'          # the folder that holds start.bat
$lnk  = Join-Path ([Environment]::GetFolderPath('Startup')) 'ZMLM88 Firmware Flashing.lnk'
$ws   = New-Object -ComObject WScript.Shell
$s    = $ws.CreateShortcut($lnk)
$s.TargetPath       = "$root\start.bat"
$s.Arguments        = '--no-browser'
$s.WorkingDirectory = $root
$s.WindowStyle      = 7          # 7 = minimized, the console waits in the taskbar
$s.Description      = 'Start the ZMLM88 firmware flashing service at sign-in'
$s.Save()
```

`--no-browser` is deliberate: at sign-in nobody wants a browser tab thrown at them. The page is
still reachable at `http://127.0.0.1:9494/` whenever they open it.

### Checking and removing it

```powershell
$lnk = Join-Path ([Environment]::GetFolderPath('Startup')) 'ZMLM88 Firmware Flashing.lnk'
Test-Path $lnk                                                  # is it registered
(New-Object -ComObject WScript.Shell).CreateShortcut($lnk).TargetPath   # where does it point
Start-Process $lnk                                              # run it once to prove it works
Remove-Item -LiteralPath $lnk                                   # turn auto-start off
```

The Startup folder is per user:
`%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup`. Registering for all users instead
(that path under `%ProgramData%`) needs an elevated shell — do not attempt it unasked.

### If the user needs it elevated

Some vendor tools refuse to run without administrator rights. Then a scheduled task is the right
shape, but registering one from a normal shell fails with `Access is denied` — the user must open
an **elevated** PowerShell and run it there. Show them the command, do not run it silently:

```powershell
$root = '<project root>'
$act  = New-ScheduledTaskAction -Execute 'cmd.exe' -WorkingDirectory $root `
          -Argument ('/c start "" "' + $root + '\start.bat" --no-browser')
$trg  = New-ScheduledTaskTrigger -AtLogOn
$set  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
          -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero)
Register-ScheduledTask -TaskName 'ZMLM88 Firmware Flashing' -Action $act -Trigger $trg `
  -Settings $set -Description 'Starts start.bat --no-browser at logon' -Force
```

Remove it with `Unregister-ScheduledTask -TaskName 'ZMLM88 Firmware Flashing' -Confirm:$false`.

### After it is on

- `stop.bat` still works: it kills whatever listens on the port, no matter who started it.
- Auto-start does **not** survive moving the folder. If the project is relocated, delete the old
  shortcut and create a new one — the `.lnk` stores an absolute path and will silently point at a
  folder that no longer exists.
- If the page does not answer after a reboot, the service probably died on startup (missing
  `.venv`, occupied port). Run `start.bat` by hand once to see the error, then fix it before
  re-registering.

## Injection routing (`app\flasher.py::run`)

| Test | Backend | Behaviour |
|---|---|---|
| Chip starts with `ESP`, or the category name mentions Espressif | `app\espflash.py` | Opens Flash Download Tool, picks the ChipType, fills the file into the first download row and ticks it, **never clicks START** |
| Chip is `WS53/WS63/Sparta/TG0/TG1/TG2/XILING…`, or the category name mentions HiSilicon | `app\hisilicon.py` | Opens BurnTool, writes `configure\config_chip_type.ini` first, then goes Option→Change chip, adds the file to the file list, **never clicks Start burn** |
| Chip starts with `STM32`, or the category name mentions STM32 | `app\stcubeprog.py` | Opens STM32CubeProgrammer (`sdk\stm32cubeprog\bin\`), fills the file path on the "erasing and programming" page, **selects no chip and starts no burn** |
| The category's registered tool is `JLink.exe` (driver `jlink`) | `app\jlink.py` | Runs the command line and **really erases and writes**: `JLink.exe -Device <canonical> -If <if> -Speed <speed> -AutoConnect 1 -ExitOnError 1 [-NoGui 1] -CommanderScript <temp>`, script = `r` / `h` / `loadfile "<fw>"` / `r` / `g` / `q`, deleted after the run. Before that it checks the device against J-Link's own device list (`ExpDevList`, cached 7 days) and refuses with "J-Link's device database has no …" when the part is unknown, because no known device means no flash algorithm. `-NoGui` is probed per exe (V7.84f accepts it, the 2019 V6.32g does not); `-USB` is never passed |
| Anything else | `app\flasher.py` (fallback) | No flashing channel available: returns the "No flashing channel for this chip / contact the author" message and launches nothing |

Parts missing from J-Link's built-in device table (for example Puya PY32, which is not in the 10,029
built-in entries) are supported through SEGGER's user-level extension point: put the vendor's
`Devices.xml` plus `.FLM` files under `%APPDATA%\SEGGER\JLinkDevices\<vendor>\<family>\` with
`LoaderType="FLASH_ALGO_TYPE_OPEN"`. No admin rights are needed, a J-Link upgrade keeps the files,
and no service restart is needed - the pre-check re-exports the list once when it cannot find the
part and the support pack is newer than 10 minutes.

`mode=prepare` only prepares, without writing (STM32 is the exception: it opens the UI without
filling the file); `mode=inject` actually fills the file in. The "Inject to programmer" button
submits `inject`.

## A normal injection, step by step

1. Upload the firmware: click "+" on the row → the file lands in `data\firmware\`, renamed on
   disk to `chip_file_YYYYMMDD-HHMMSS` plus the original extension (for example
   `MCU_ws53_liteos_app_all_in_one_20261207-225500.fwpkg`), while the cell keeps the original
   file name. An older file with the same name is backed up as `*.bak`.
2. Select the row: click the dot in the "Inject" column (or the row number at the far left); the
   whole row highlights.
3. Click "Inject to programmer" → it first looks for the newest file in `data\firmware\` matching
   the `chip_file_` prefix (falling back to a plain file-name match), then creates a job
   `J<date>-<time>-<hex>`. Only one job may run at a time.
4. Read the result: `GET /api/flash/jobs?limit=1` and inspect `status` / `message` / `log_tail`.
5. On failure read `log_tail` first: when it names the exact file and line (`file.py:NN` inside a
   function), go straight to that line. If `log_tail` is empty and `message` holds a single
   exception, the job thread died very early — check the fallback in `app\main.py::_run_job`.

## Spreadsheet rules (read before touching table logic)

- One sheet is laid out in "category sections": a header row (chip / firmware file / image
  remarks / time …) plus data rows, with exactly **3 blank rows** between sections
  (`SPACER_ROWS=3`), merged across B:F.
- Category blocks are **detected dynamically**: never hard-code category names, row numbers or
  chip tables. Adding a category means appending a block styled like the last one.
- Every save backs up to `data\backups\` first (`ZMLM88_BACKUP_KEEP` sets how many are kept);
  "backup history" (under the "More" menu) rolls back.
- Do not create blank cells with `ws.cell()` when writing an empty value — it drags
  `min_column` off target (`_purge_empty_cells` already guards against this).

## Common problems

| Symptom | Cause | Fix |
|---|---|---|
| `no …exe found` / injection fails immediately | The tool in `sdk\` was deleted or never unpacked | Run `install.bat` (unpacks `sdk\sdk-all.zip`), or check `ZMLM88_HS_TOOL_EXE` / `ZMLM88_ESP_TOOL_EXE` in `.env` |
| `No flashing channel for this chip` | The chip neither starts with `ESP` nor appears in the HiSilicon / STM32 lists | Follow the on-page hint and contact the author for more support (zmlm88@126.com); a new chip family needs a new branch from the author |
| The HiSilicon chip was not switched | The Option menu was blocked / the ini write failed | The job log reports that the chip switch through the Option menu failed, and continues with the chip written at startup; make sure `configure\config_chip_type.ini` is writable |
| The Espressif main window never appears and the log has a `UnicodeDecodeError` | The tool wrote its last Chinese path as GBK | Self-healed already (a non-UTF-8 `*download.conf` is renamed to `.bad-*`); if it keeps happening, check `%TEMP%\zmlm88_esp_flash_tool.log` |
| STM32 reports `…STM32CubeProgrammer.exe not found` | The ST tool is not installed, or not under `sdk\stm32cubeprog` | Run `install.bat`, or set `ZMLM88_STM32_GUI` in `.env` |
| STM32 reports the bundled JRE is incomplete | About 60 native libraries such as `bin\jre\bin\glass.dll` are missing | Run `tools\fix-st-jre.ps1`, then inject again |
| The STM32 window sits on the "memory and file editing" page with no visible path | The click did not take effect (window was not raised) | Click the second icon in the left column — the path is already filled in, just hit "Start programming" |
| `STM32CubeProgrammer.exe` flashes and quits while the CLI works | The embedded JRE was copied incompletely: `bin\jre\bin` misses 60 native libraries (`glass.dll`, `awt.dll`, `api-ms-win-*.dll`) and JavaFX cannot start | Run `tools\fix-st-jre.ps1` (`install.bat` already self-checks and repairs); the patch is `sdk\stm32cubeprog-jre-2.24.0.zip`, otherwise unpack the original installer on the spot |
| Port 9494 is taken | An old process never exited | `stop.bat`, or `start.bat --port 8088` |
| J-Link says "J-Link's device database has no …" | The part is not in J-Link's device list (the built-in table has no `PY32` / `Puya` at all), so no flash algorithm can be picked | Add the vendor device description under `%APPDATA%\SEGGER\JLinkDevices\<vendor>\<family>\` (`Devices.xml` + `.FLM`, `LoaderType="FLASH_ALGO_TYPE_OPEN"`), no restart needed; if the category is meant to be flashed by Keil instead, J-Link is only the probe there and this channel cannot write it |
| J-Link inject hangs until the 120 s timeout with no log | The old Commander (V6.32g) has no `-NoGui` and puts up the "no emulators connected via USB, use TCP/IP instead?" dialog when no probe is attached | Attach the probe, or register `C:\Program Files\SEGGER\JLink\JLink.exe` (V7.84f) so `-NoGui 1` is passed and it fails within a second instead of waiting |
| The page still looks like the old build | Front-end cache | The version lives in `app\static\index.html` (four `?v=` spots plus the `.ver` label at the bottom right must all change together) |

## Code map

- `app\main.py` — every HTTP endpoint, xlsx reading and writing, job scheduling (`_run_job`)
- `app\flasher.py` — backend dispatch (Espressif / HiSilicon / STM32, everything else rejected);
  `_abs_path()` is the single entry point for relative-path resolution
- `app\espflash.py` / `app\hisilicon.py` / `app\stcubeprog.py` — the three vendor backends
  (`app\stm32prog.py` only locates the ST installation, used by the self-check)
- `app\serve.py` — launcher (reads .env, starts uvicorn, opens the browser); `app\env.py` — .env parsing
- `app\static\` — `index.html` / `app.js` / `style.css` / `i18n.js` (the table page, no framework)
- UI language: English by default, switched through the `#langSel` dropdown in the "More" menu.
  `i18n.js` walks the DOM after render and translates UI text, while `data-no-i18n` protects the
  xlsx data. Add words to `DICT`, add sentences carrying numbers or names to `RULES`; switching
  reloads via `location.reload()`.

## Further reading

- Where each vendor tool lives, its launch arguments and the traps hit along the way:
  `references/vendors.md`
- Every HTTP endpoint and request body: `references/api.md`

---

© 2026 zmlm88 <zmlm88@126.com> · Licensed under the [`LICENSE`](../../LICENSE) at the repository root (non-commercial self-use may be modified freely; commercial use and redistribution require written permission)