# Vendor tools: where they live, how they are driven, what bites

Every tool sits under `sdk\` in the project root and the code only looks for relative paths
(`app\flasher.py::_abs_path` resolves a relative value against the project root). `sdk\sdk-all.zip`
carries HiSilicon BurnTool, Espressif Flash Download Tool and the serial tools; `install.bat`
unpacks it into `sdk\`. Both the folders and the zip are in `.gitignore` and never enter the
repository.

## 1. HiSilicon BurnTool (Qt5, UIA only)

- Location: `sdk\BurnTool\BurnTool.exe` (override with `ZMLM88_HS_TOOL_EXE`; the older layout
  `sdk\BurnTool_26.03.3\` is also recognised).
- The folder inside the zip is called `BurnTool_26.03.3`; `install.bat` renames it to `BurnTool`
  after unpacking, so the version number never enters a path.
- The chip table comes from the tool's own `configure\config_all_chip_type.ini` (about 38 valid
  chips; entries such as `WS53=18` carry the ID).
- Picking a chip takes two steps: before launch, write
  `[ChipType] CurrentChipTypeId=N` into `configure\config_chip_type.ini`; after launch, click
  **Option → Change chip → Chip List → OK**. The main window is rebuilt after that click, so the
  window has to be located again (the class name flips between `BurnDlg::BurnDlg3X` and
  `BurnDlg::BurnDlg`).
- The Option dropdown is a Qt popup window of its own (`QMenu` /
  `…QWindowPopupDropShadowSaveBits`); it has to be found with `EnumWindows` filtered by pid.
- Adding a file goes through the native `#32770 'Select File'` dialog: the Edit control with
  `control_id=1148` plus `control_id=1` (“Open”), with three levels of fallback.
- The tool's file filter is `*.hbin *.hnv *.bin *.fwpkg`.
- Every injection starts by `taskkill`-ing any running BurnTool and launching it again (the tool
  wants one process per chip model).
- Self-check: `.venv\Scripts\python -m app.hisilicon --probe --file <absolute path to a hex file>`

## 2. Espressif Flash Download Tool

- Location: `sdk\flash_download_tool\flash_download_tool.exe` (override with
  `ZMLM88_ESP_TOOL_EXE`; the older `flash_download_tool_3.9.11.exe` is also recognised).
- The exe inside the zip carries its version (`flash_download_tool_3.9.11.exe`); `install.bat`
  renames it to `flash_download_tool.exe`, so the version never enters a path and upgrading the
  tool needs no code change.
- It can only be driven through Win32 messages plus ctypes (it is a wxPython program). The main
  window title always reads `ESP8266 FLASH DOWNLOAD TOOL V3.9.11`, so **never infer the chip from
  the title** — the chip is only selectable as `ChipType` in the startup dialog.
- The tick box on the download row is owner-drawn and must be really clicked; an empty address is
  filled in as `0x0`.
- Trap: the tool writes its last path into `configure\<model>\spi_download.conf` as GBK and then
  reads it back as UTF-8, so a Chinese file name raises `UnicodeDecodeError` and the main window
  never appears. Any non-UTF-8 `*download.conf` is renamed to `.bad-<time>` before launch; the
  tool's stderr goes to `%TEMP%\zmlm88_esp_flash_tool.log`.
- The window is woken up, placed at (40,30), sized 900×820 and pushed in front of the browser
  (a background process stealing the foreground needs `AttachThreadInput` as a fallback).
- Self-check: `.venv\Scripts\python -m app.espflash --probe --chip ESP32-S3`

## 3. ST's official STM32CubeProgrammer (`app\stcubeprog.py`)

The full STM32CubeProgrammer package is installed into `sdk\stm32cubeprog`, and injection uses
`bin\STM32CubeProgrammer.exe` (the GUI) from there.

- Install: ST only ships a self-extracting package, **there is no portable build**;
  `sdk\SetupSTM32CubeProgrammer_2.24.0_win-x86_64\` holds a single
  `SetupSTM32CubeProgrammer_2.24.0_win64.exe`.
  - GUI route (no admin needed): open it, and set the install folder to
    `<project root>\sdk\stm32cubeprog`.
  - Silent route (**requires an elevated window**): after unpacking, run the embedded
    `jre\bin\java.exe -DINSTALL_PATH="<project root>\sdk\stm32cubeprog" -jar st_setup.jar -console
    -options-system`; without elevation the install rolls itself back and leaves the folder empty.
  - Afterwards, self-check the bundled JRE with `tools\fix-st-jre.ps1` (`install.bat` already runs
    it). When the 60-odd native libraries such as `bin\jre\bin\glass.dll` are missing, the GUI
    closes instantly while the CLI works fine.
- Once the install and its JRE check out, `install.bat` deletes
  `sdk\SetupSTM32CubeProgrammer_2.24.0_win-x86_64\` (170 MB). To reinstall, unpack it from
  `sdk\sdk-all.zip` again (`install.bat` notices both `sdk\stm32cubeprog` and the installer are
  gone and unpacks the zip by itself).
- Tool lookup: `ZMLM88_STM32_GUI` in `.env`, otherwise
  `sdk\stm32cubeprog\bin\STM32CubeProgrammer.exe` (missing means an error — it never falls back to
  `%ProgramFiles%`).
- **No chip is selected**: the "Erasing & Programming" page only takes a file, and a hex carries
  its own addresses; the only field that needs filling is the file path.
- The path is not typed in: `lastDownloadFile` / `downloadFileList` are pre-written into
  `%USERPROFILE%\STMicroelectronics\STM32CubeProgrammer\config.properties`, so the field is already
  filled when the window appears.
  - In Java properties `\` is the escape character: write paths as `D:\\work\\…` and non-ASCII
    characters as `\uXXXX`; a single backslash is read as `D:work…` (measured).
  - Any running instance must be `taskkill`-ed first — it writes the old configuration back on
    exit and wipes the values just written.
- The UI is JavaFX (window class `GlassWndClass-GlassWindowClass-*`), and UIA cannot see the
  controls, so nothing simulates typing and no "Browse" dialog is opened.
  - Switching pages uses a real mouse click on the second icon in the left column:
    `AttachThreadInput` + `SetForegroundWindow` first, otherwise the click lands on the browser in
    front (measured: `PostMessage` has no effect on JavaFX).
  - After the click, the blue `#3AA8DB` of the "Start programming" button (around window
    coordinates `(469,366)`) tells whether the page really changed; retry once, and if it still
    fails, just tell the user to click it.
- It never clicks "Start programming": whether to burn, and which ST-LINK to use, stays a human
  decision.
- Self-check: `.venv\Scripts\python -m app.stcubeprog --probe`, or `--file <hex>` to run a full
  pre-fill and open the window.

---

© 2026 zmlm88 <zmlm88@126.com> · Licensed under the [`LICENSE`](../../../LICENSE) at the repository root (non-commercial self-use may be modified freely; commercial use and redistribution require written permission)