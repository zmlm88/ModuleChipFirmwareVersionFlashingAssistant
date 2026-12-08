---
name: zmlm88-firmware-flashing-assistant
description: 维护「芯片固件版本记录表」并把某一行固件一键注入本机编程器/厂商烧录工具的 Windows 单机工具（FastAPI + WebUI，默认端口 9494）。当用户要新增/修改/删除固件记录（品类段、芯片、烧录文件、镜像号、时间）、上传或下载固件、点「注入到编程器」打开华为海思 BurnTool / 乐鑫 Flash Download Tool / ST 官方 STM32CubeProgrammer 并把文件填进去、排查注入失败（任务状态与日志尾部）、或部署迁移自检这套单机服务时使用。
---

# ZMLM88 固件版本记录 + 注入（单机版）

一个 Python 进程同时提供网页、读写 xlsx、操作本机烧录软件。没有服务器、没有 nginx、没有远程 Agent。

> **路径约定**：下文所有命令与路径都相对**项目根**（`git clone` 下来的仓库目录，也就是放 `install.bat` 的那一层）。
> 这份 `SKILL.md` 位于 `skills\zmlm88-firmware-flashing-assistant\`，装成 skill 后只带走它一个文件；
> 业务代码仍在仓库里，先 `install.bat` 再按本文操作。

## 前置条件

- Windows 10/11 + Python 3.11+（服务与所有烧录软件都必须在这台机器上）
- 厂商工具放项目根的 `sdk\`，代码只按相对路径找；`install.bat` 会自动解 `sdk\sdk-all.zip` 并静默装 STM32CubeProgrammer 到 `sdk\stm32cubeprog`（只烧乐鑫/海思就 `install.bat --skip-st`）
- 顶栏「串口工具 / Serial tool」按钮直接起 `sdk\hterm088-windows\hterm.exe`，不用额外配置
- 数据表在 `data\*.xlsx`（多份时必须在 `.env` 写 `ZMLM88_XLSX`）；首次安装由 `templates\zmlm88-software-records.xlsx` 带出 3 条示例记录（ESP32 / STM32F030C8T6 / w63），是示例不是真数据，可删

## 启动 / 自检 / 停止

```cmd
install.bat                          :: 建 .venv、装依赖、解压 sdk、生成 .env、自检
start.bat                            :: 起服务并开浏览器（默认 http://127.0.0.1:9494/）
stop.bat                             :: 停服务（按端口杀进程）
.venv\Scripts\python.exe -m app.check :: 随时自检：依赖、目录、表格、各工具路径、端口
```

改完 Python 代码必须重启服务（`stop.bat` → `start.bat`），否则跑的还是旧逻辑。

## 注入分派（`app\flasher.py::run`）

| 判据 | 后端 | 行为 |
|---|---|---|
| 芯片以 `ESP` 开头，或品类名含「乐鑫」 | `app\espflash.py` | 开 Flash Download Tool，按芯片选 ChipType，把文件填进第一个下载行并勾上，**不点 START** |
| 芯片是 `WS53/WS63/Sparta/TG0/TG1/TG2/XILING…`，或品类名含「海思」 | `app\hisilicon.py` | 开 BurnTool，先写 `configure\config_chip_type.ini` 再走 Option→Change chip，把文件加进文件列表，**不点 Start burn** |
| 芯片以 `STM32` 开头，或品类名含 `STM32` | `app\stcubeprog.py` | 开 STM32CubeProgrammer（`sdk\stm32cubeprog\bin\`），把文件填进「擦除和编程」页的文件路径，**不选芯片、不点开始烧录** |
| 其余（不在上面三类里） | `app\flasher.py`（兜底） | 没有可用烧录通道，直接返回「这颗芯片没有对应的烧录通道 / 请联系作者」，不启动任何软件 |

`mode=prepare` 只准备不写（STM32 例外：只开界面、不填文件），`mode=inject` 才把文件填进去。前端点「注入到编程器」提交的是 `inject`。

## 一次注入的标准动作

1. 上传固件：点该行「＋」→ 落到 `data\firmware\`，存盘名改成「芯片_烧录文件_YYYYMMDD-HHMMSS」+ 原后缀（如 `MCU_ws53_liteos_app_all_in_one_20261207-225500.fwpkg`），表里那格仍写原始文件名；同名旧文件备份成 `*.bak`
2. 选行：点「注入」列的圆点（或最左行号），整行变选中
3. 点「注入到编程器」→ 先按 `芯片_文件_` 前缀在 `data\firmware\` 里找最新那份（找不到再按老式纯文件名匹配），然后生成任务 `J<日期>-<时间>-<hex>`，同一时间只允许一条
4. 查结果：`GET /api/flash/jobs?limit=1`，看 `status` / `message` / `log_tail`
5. 失败先读 `log_tail`：里面有「出错位置：xxx.py:NN 函数()」就直接去那一行；`log_tail` 为空而 `message` 只有一句异常，说明在建任务线程很早期就崩了，看 `app\main.py::_run_job` 的兜底

## 数据表规则（改表逻辑前必看）

- 一张表按「品类段」排：表头行（芯片 / 烧录文件 / 镜像的注释 / 时间…）+ 若干数据行，段与段之间固定 **3 行空行**（`SPACER_ROWS=3`），空行在 B:F 合并
- 品类块是**动态识别**的：不要写死品类名、行号、芯片表；新增品类 = 照最后一段的样式追加
- 保存前自动备份到 `data\backups\`（`ZMLM88_BACKUP_KEEP` 控制保留份数），「历史备份」（顶栏「更多」菜单里）可回滚
- 单元格写空值时别用 `ws.cell()` 造空 Cell，会把 `min_column` 带偏（已有 `_purge_empty_cells` 兜着）

## 常见故障

| 现象 | 原因 | 处置 |
|---|---|---|
| `没找到 …exe` / 一注入就失败 | `sdk\` 里的工具被删或没解压 | 跑 `install.bat`（会自动解 `sdk\sdk-all.zip`），或看 `.env` 里的 `ZMLM88_HS_TOOL_EXE` / `ZMLM88_ESP_TOOL_EXE` |
| `这颗芯片没有对应的烧录通道` | 芯片既不以 `ESP` 开头，也不在海思/STM32 名单里 | 页面上按提示联系作者获取更多支持（zmlm88@126.com）；有新的芯片线要接，需要作者补一条分支 |
| 海思芯片没切过去 | Option 菜单被挡 / ini 写失败 | 任务日志会写「用 Option 换芯片没成(…)」，此时按启动时写入的芯片继续；确认 `configure\config_chip_type.ini` 可写 |
| 乐鑫主界面不出来、日志有 `UnicodeDecodeError` | 工具按 GBK 写了上次的中文路径 | 已自愈（把非 UTF-8 的 `*download.conf` 改名 `.bad-*`）；仍反复就看 `%TEMP%\zmlm88_esp_flash_tool.log` |
| STM32 报「没找到 …STM32CubeProgrammer.exe」 | 没装 ST 官方工具，或没装在 `sdk\stm32cubeprog` | 跑 `install.bat`，或在 `.env` 写 `ZMLM88_STM32_GUI` |
| STM32 报「自带 JRE 不全」 | `bin\jre\bin\glass.dll` 那 60 个本地库缺 | 跑 `tools\fix-st-jre.ps1`，再点一次注入 |
| STM32 界面停在「内存和文件编辑」页、看不到路径 | 点击没生效（窗口没被提到最前） | 点左栏第二个图标，路径已经填好了，直接点「开始烧录」 |
| `STM32CubeProgrammer.exe` 一闪就退、CLI 却正常 | 内嵌 JRE 没拷全：`bin\jre\bin` 少 60 个本地库（`glass.dll`、`awt.dll`、`api-ms-win-*.dll`），JavaFX 起不来 | 跑 `tools\fix-st-jre.ps1`（`install.bat` 已自检自动补）；补丁 `sdk\stm32cubeprog-jre-2.24.0.zip`，没有就用原安装包现场解 |
| 端口 9494 被占 | 旧进程没退 | `stop.bat`，或 `start.bat --port 8088` |
| 页面看着是旧版 | 前端缓存 | 版本号在 `app\static\index.html`（`?v=` 四处 + 右下角 `.ver` 要一起改） |

## 代码地图

- `app\main.py` — 全部 HTTP 接口 + xlsx 读写 + 任务调度（`_run_job`）
- `app\flasher.py` — 后端分派（乐鑫 / 海思 / STM32，其余芯片直接拒绝）；`_abs_path()` 是相对路径解析的唯一入口
- `app\espflash.py` / `app\hisilicon.py` / `app\stcubeprog.py` — 三家厂商后端（`app\stm32prog.py` 只管找 ST 的安装位置，体检用）
- `app\serve.py` — 启动器（读 .env、起 uvicorn、开浏览器）；`app\env.py` — .env 解析
- `app\static\` — `index.html` / `app.js` / `style.css` / `i18n.js`（表格页，无框架）
- 界面语言：默认英文，「更多」菜单里的 `#langSel` 下拉切换；`i18n.js` 在渲染后用 DOM 遍历翻界面文案，`data-no-i18n` 保护 xlsx 数据。加词改 `DICT`，带数字/名字的句子改 `RULES`；切换靠 `location.reload()`。
- `app\adslot.py` — 顶部广告位：后台线程每 `ZMLM88_AD_REFRESH`（默认 180 秒）拉一次远端 txt，解析成一条广告给 `/api/ad`；拉失败保留上次好数据，原文缓存在 `data\.ad-cache.txt`。前端 `adslot.js` 同节奏刷新，没内容/窗口太窄就整块隐藏。

---

© 2026 zmlm88 <zmlm88@126.com> · 许可见仓库根目录 [`LICENSE`](../../../LICENSE)（非商业自用可自由修改；商用、再分发需书面授权）
