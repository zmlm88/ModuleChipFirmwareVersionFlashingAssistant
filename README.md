# ModuleChipFirmwareVersionFlashingAssistant

芯片固件版本记录表 + 一键把某一行填进本机厂商烧录工具。**全部跑在一台 Windows 上**：一个 FastAPI 进程同时提供网页、原地读写 xlsx、驱动各厂商烧录工具，不需要 nginx、不需要烧录 Agent、不用连服务器。端口 **9494**，界面默认英文、可切中文。版本 **v1.3.1**。

> **English**: a single-PC tool that serves an Excel-style firmware record table over HTTP and drives the
> vendor flashers (Espressif / HiSilicon / STM32CubeProgrammer) with the row you picked.

```cmd
install.bat      :: 一次性：建 .venv + 装依赖 + 生成 .env + 解 sdk 整包 + 自检
start.bat        :: 日常：起服务并打开 http://127.0.0.1:9494/
stop.bat         :: 停服务
```

## 快速开始

1. Python 不用先装：`install.bat` 会先找系统里的 `py -3` / `python`；找不到就把 `sdk\sdk-all.zip` 里的 `python-3.13.17-amd64.exe` 静默装进 `sdk\python313`（相对路径、只给当前用户、不写 PATH、不要管理员），装好顺手删掉这个 30 MB 安装包。机器上已有 Python 3.11+ 就完全跳过这一步。
2. 从本仓库 Release 下载 `sdk-all.zip`，放到 `sdk\` 下（304.6 MB，含乐鑫 / 海思 / 串口 / ST 四套工具 + Python 安装包）；SHA-256 应为 `FC8E22D88A4FBB137B69617F97F131BF6BD658218F35F6F21D8E174C3950DF47`。
3. 双击 `install.bat`（会把 `sdk-all.zip` 解到 `sdk\`，并把 STM32CubeProgrammer 静默装进 `sdk\stm32cubeprog`），再双击 `start.bat`。
4. 表格放 `data\`，默认读 `data\zmlm88-software-records.xlsx`（`data\` 里有且只有一份 xlsx 时自动用它，文件名不限）。`data\` 里还没有 xlsx 时，`install.bat` 会把 `templates\zmlm88-software-records.xlsx` 拷成上面这个名字 —— 三个段 ESP32 / STM32 / HiSilicon 各带一条示例记录（ESP32、STM32F030C8T6、w63），照着改或直接删掉都行。

只想本机用：`start.bat --host 127.0.0.1`。给别人用：放行 9494 入站，访问 `http://<本机IP>:9494/`。

## 能做什么

- **表就是网页**：按品类分段，行号 / 品类名黄块 / 合并表头 / 段间空行照 Excel 还原；双击改、Ctrl+S 存，每次保存前自动备份到 `data\backups\`（只留最近 3 份，`.env` 的 `ZMLM88_BACKUP_KEEP` 可改）。「Chip / Firmware file / Remarks / Time」四列（表头连同数据）在 Excel 里统一底端靠左，数字也不再被 Excel 推到右边；表头中英文都认。
- **顶栏**：常用动作只留「串口工具 / 注入到编程器 / 批量删除」，重载、历史备份、下载 xlsx、新增品类、语言切换、编辑者名字收进右侧「更多」菜单；文件名一行显示，悬停可看工作表、行列范围与最后保存时间。
- **增删改**：加记录、加品类、删一行、删整段、批量删、拖动整段调序、整段折叠。
- **附件**：每行上传 / 下载 / 删除固件，落在 `data\firmware\`，存盘名自动改成「芯片_文件_上传时间」+ 原后缀（如 `MCU_ws53_liteos_app_all_in_one_20261207-225500.fwpkg`）；表里「Firmware file」仍记原始文件名，注入时按这个前缀找最新那份。**改了「芯片」或「Firmware file」保存后，已上传的附件会跟着改名**，注入和下载都按新名字找，不用重传。
- **一键注入**：选中一行点「注入到编程器」，按芯片自动分流到乐鑫 Flash Download Tool、海思 BurnTool 或 ST 的 STM32CubeProgrammer，把文件与参数填好，**写入 / 开始烧录仍由人点**；三类之外的芯片会直接提示「没有对应的烧录通道」，不误启动软件。
- **广告位**：一份远端 txt 管三个地方——顶栏 30px 小条、表格下方整条通栏（118px，主位置）、右下角可关的小卡。换图换字不用改代码、不用重启：后端每 3 分钟拉一次，前端跟着刷；可标 `slot`（`top` / `bottom` / `corner`）与 `lang`（`zh` / `en`），中文界面出中文广告、英文界面出英文广告是同一套机制；写 `percent`（`80` + `20`）就按客户端分桶。通栏可交给 Google AdSense（txt 里写 `provider = adsense` + `client` + `unit`，`.env` 兜底），Google 没填充会自动退回自家广告、不留白。
- **串口工具**：顶栏按钮直接拉起串口助手——中文界面开 `sdk\scomm\scomm.exe`，英文界面开 `sdk\hterm088-windows\hterm.exe`，没放就互相退回，按钮不会点空。单击：没开就起、已开就置前（最小化会先还原）；双击：再开一个并排摆到右边；右键：一键全关。scomm 点 X 时的「关闭按钮默认操作」小框由常驻看门线程替你选「退出系统」，不会关不掉。想彻底换回 HTerm 就把 `.env` 的 `ZMLM88_SERIAL_ZH` 改成 `hterm`。
- **中英切换**：界面文案、注入任务的提示都按当前语言出（英文界面不掺中文），**表格文件跟着走**——页面加载时按当前语言把 xlsx 里的表头与表尾联系方式改写一遍，记录数据一格不动；文件正被 Excel 打开时只提示一句。老表里中英表头混着写也照样认。

> **英文版 Windows**：本工具自己按 UTF-8 读写所有文本、bat 里 `chcp 65001`，不依赖系统代码页；注入时认的是「控件结构 + 中英双语文案」。**真机只在中文 Windows 上跑过**，英文系统是按双语文案与结构识别做的兼容。

## 目录

```
app/         FastAPI 后端（main / flasher / espflash / hisilicon / stcubeprog / stm32prog / serve / check / env）+ static 前端
skills/      给 AI Agent 的 SKILL.md
templates/   初始记录表（zmlm88-software-records.xlsx，含 3 条示例记录）
sdk/         厂商工具，按相对路径找，整目录不进 git（由 sdk-all.zip 提供）
tools/       install-stm32.ps1（ST 安装兜底）、fix-st-jre.ps1（补内嵌 JRE）
data/        运行期数据，仓库里只留目录骨架（.gitkeep），数据文件不入库
  ├─ zmlm88-software-records.xlsx   记录表，首次安装从 templates\ 拷过来
  ├─ backups\                       每次保存前的自动备份（留最近 3 份）
  └─ firmware\                      上传的固件，注入时按「芯片_文件_时间」前缀找最新那份
logs/        审计流水（逐行哈希链），随服务启动生成
```

`data\` 与 `logs\` 里除了 `.gitkeep` 之外的东西都不进版本库：记录表、上传的固件、备份、日志都是各自机器上的数据，`install.bat` 首次运行时会建齐目录并放入初始表。

## 配置

`.env`，变量前缀 `ZMLM88_`（`install.bat` 会从 `.env.example` 生成）。常用几项：

| 键 | 说明 |
| --- | --- |
| `ZMLM88_PUBLIC_PORT` | 端口，默认 9494 |
| `ZMLM88_USER` / `ZMLM88_PASSWORD` | 留空 = 不鉴权 |
| `ZMLM88_XLSX` | 表格路径，留空 = `data\` 里唯一那份 |
| `ZMLM88_HEX_DIR` | 附件目录，默认 `data\firmware` |

旧版 `SEEKCO_*` 变量会自动映射并改写，老 `.env` 直接拷过来就能用。

## 自检与排错

```powershell
.venv\Scripts\python.exe -m app.check              :: 环境 / 目录 / 各工具路径
.venv\Scripts\python.exe -m app.flasher --probe    :: 注入前先看能不能找到窗口和控件
```

ST 装不上就单独跑 `tools\install-stm32.ps1`（日志在 `sdk\.stwork\install.log`）。STM32CubeProgrammer 的图形界面一闪就退、CLI 却正常，是它自带的 JRE 没拷全（缺 `bin\jre\bin\glass.dll` 等 60 个本地库）；`install.bat` 会自检并自动补，也可单独跑 `tools\fix-st-jre.ps1`，补丁 `sdk\stm32cubeprog-jre-2.24.0.zip` 在 Release 里。

## 作为 Agent Skill

入口是 [`skills/zmlm88-firmware-flashing-assistant/SKILL.md`](skills/zmlm88-firmware-flashing-assistant/SKILL.md)，把该目录拷到客户端认的 skill 目录即可（Claude Code：`~/.claude/skills/`；通用：`~/.agents/skills/`；豆包办公：`<workspace>/.user_skills/`）。

发布：GitHub 建 public 仓库 → `git remote add origin <url>` → `git push -u origin main` → 在 Release 传 `sdk-all.zip`；Smithery 用 `npm i -g @smithery/cli` → `smithery auth login` → `smithery skill publish skills/zmlm88-firmware-flashing-assistant --namespace <你的用户名>`；skillsmp.com 只爬公开仓库里的 `SKILL.md`，push 后等索引即可。

## 版本

当前 **v1.3.1**。页脚显示版本号；远端广告 txt 里写一行 `version = 1.4`，页脚就会变成「v1.3.1 → v1.4」的可点提示，指向那条广告的 url（一般放 Release 页）。

- **1.3.1**（2026-12-08）：安装与自检输出全部改成英文，自检里不再打印广告位那一行；修复 STM32 静默安装脚本在 Windows PowerShell 5.1 下解析失败（脚本原为 UTF-8 无 BOM，中文被按 GBK 解码，引号配对错位）；`install.bat` 的中文注释在 `chcp 65001` 下会被 cmd 截断成命令，已全部换成英文；pip 安装加「默认源 → 清华镜像 → 阿里云镜像」三级回退并放宽重试。
- **1.3**（2026-12-08）：英文界面（国外）的表格下方通栏可以交给 Google AdSense —— 远端 txt 里写 `provider = adsense` + `client` + `unit` + `lang = en` 即可，`txt` 优先、`.env` 兜底；Google 没填充（没过审 / 域名没加 / 被拦 / 断网）会**自动退回自家广告**，不会留白；中英文界面各配一套文案，英文界面不再出现中文广告；发布整理：补齐 LICENSE、README 权属声明与全部源码版权头，打发布 tag 并做带时间戳的基线归档。
- **1.2**（2026-12-08）：时间列精确到秒；附件按「芯片 + 烧录文件 + 时间」改名存盘，改芯片或固件文件名后附件自动跟着改名；海思注入按芯片表选准芯片（`w63`→`WS63` 这种少打字母也能认），STM32 注入把文件路径填进 CubeProgrammer 并自动切到「擦除和编程」页；广告位从一个顶栏小条扩成三个位置，支持 `slot` 分位置、`lang` 分语言投放，可选把通栏交给 Google AdSense；许可收紧为专有许可、各文件补版权头，加构建指纹 / 审计哈希链 / xlsx 作者属性三处来源标记。
- **1.1**（2026-12-08）：附件改存 `data\firmware`；STM32 不再选芯片，注入时只填文件路径；海思 / STM32 补回芯片下拉；界面可中英切换；广告位支持长文本走马灯与版本提示。
- **1.0**：单机版首发 —— 表格在线编辑、一键注入、串口工具。

## 权属与许可

本作品（`ModuleChipFirmwareVersionFlashingAssistant` 的全部源码、脚本、文档与界面）著作权归
**zmlm88** 所有，联系方式 **zmlm88@126.com**。Copyright (c) 2026 zmlm88. All rights reserved.

- 个人学习、研究、自用和非商业内部评估可以自由安装、运行、修改；修改后继续使用或非商业分享，须保留版权声明与 [`LICENSE`](LICENSE) 全文，并注明「基于 zmlm88 的 ModuleChipFirmwareVersionFlashingAssistant 修改」。
- **商业使用、再分发（镜像 / fork 公开 / 二次打包）、对外提供同等功能的服务，需事先取得书面授权**（zmlm88@126.com）。
- 不得删除、隐藏或篡改任何版权声明、作者署名、构建指纹、审计链与表格文件里的作者属性，也不得移除指纹后继续分发。
- 第三方烧录工具（STM32CubeProgrammer / 乐鑫 Flash Download Tool / 海思 BurnTool / hterm 等）版权归各厂商，本仓库不重新分发，各自适用其许可。

为便于鉴别来源，本作品内置了几处作者标记（不依赖界面、不影响功能）：源码各文件的版权头、启动时写入日志的构建指纹 `zmlm88:<build-id>`、审计流水里逐行串接的哈希链，以及每次保存 xlsx 时写进文件属性的作者与构建信息。完整条款见 [`LICENSE`](LICENSE)。