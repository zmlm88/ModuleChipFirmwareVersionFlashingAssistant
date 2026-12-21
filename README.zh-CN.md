# ModuleChipFirmwareVersionFlashingAssistant

[English](README.md) · **中文** · 版本 **v1.7.9**

[![Security: A — Skills Directory](https://www.skillsdirectory.com/api/skills/zmlm88-zmlm88-firmware-flashing-assistant/badge)](https://www.skillsdirectory.com/skills/zmlm88-zmlm88-firmware-flashing-assistant)

一个跑在 Windows 上的固件版本表。表格就是数据库，点一下行，对应的厂商烧录工具自己弹出来，
文件路径、下载行号和偏移地址已经填好。**单机、单进程、端口 9494** —— 不装数据库服务端、
不连烧录代理。记录留在 xlsx 里，另有一个很小的 SQLite 文件（`data\tools.db`）只记「哪个品类
用哪个本地 exe」。界面默认英文，可切中文。

固件散在各个文件夹里，每周还换名字；烧录工具又要人手工敲文件、下载行和偏移。这个工具把记录留在
团队本来就在用的 xlsx 里，然后把对的文件、交给对的工具、填在对的偏移上。**擦除和 START 仍然留给
站在机器前的人点。**

![demo.gif —— 把固件传成这一行的附件，选中该行点「注入到编程器」，乐鑫工具带着这个文件打开](demo.gif)

| | |
| --- | --- |
| **记录还是留在 xlsx** | 用你现有的表格和版式：双击编辑，Ctrl+S 保存，每次保存前自动备份 |
| **该弹的工具自己弹** | 按芯片选乐鑫 Flash Download Tool、海思 BurnTool 或 STM32CubeProgrammer |
| **只填路径，不代按扳机** | 文件、下载行和偏移 `0x0` 填好，START 留给人 |

```cmd
install.bat --fetch   :: 一次性：下载并校验 SDK、建 .venv、解压工具
install.bat           :: 解压 SDK、装 STM32CubeProgrammer（UAC）、自检
start.bat             :: 起服务，打开 http://127.0.0.1:9494/
```

## 快速开始

1. 不用先装 Python。`install.bat` 会先找系统的 `py -3` / `python`；都没有时，从
   `sdk\sdk-all.zip` 里解出便携版 `python313\` 到 `sdk\python313` —— 不装任何东西、不要管理员
   权限、不写注册表也不改 `PATH`、不触发杀软提示。压缩包里那个 30 MB 安装器只在便携版缺失时
   才用。系统已有 Python 3.11+？这步整个跳过。
2. 两个文件放进 `sdk\`：
   - `sdk-all.zip`（339.4 MB）—— 乐鑫 / 海思 / 串口 / ST 的工具链，外加便携 Python 3.13。
   - `stm32cubeprog-jre-2.24.0.zip`（2.4 MB）—— ST 安装被杀掉时漏掉的那 60 个 JRE 本地库，
     没有它 STM32CubeProgrammer 的界面起不来。它**不在** `sdk-all.zip` 里。

   要么跑 `install.bat --fetch`（从
   [Releases](https://github.com/zmlm88/ModuleChipFirmwareVersionFlashingAssistant/releases/latest)
   页拉这两个文件并各自校验 SHA-256），要么自己下载。摘要必须是
   `E15FC6ADC0D19646D443D6322DA6BC00F14A0DAA6EF89A42A87EF6E85A86EC6B` 和
   `2D3C6CE8489D6BF160A61292E97A677CBBF795DB59AAD81F6B7BD6DDF691131C`。
3. 跑 `install.bat` —— 它把 `sdk-all.zip` 解到 `sdk\`，再把 STM32CubeProgrammer 装进
   `sdk\stm32cubeprog`。**只有这一步需要管理员权限**：Windows 弹 UAC，点「是」。点「否」也不会
   全废，除了 STM32 通道之外都正常，自检会写 `STM32 tool : [NOT INSTALLED] (optional)`。只烧
   乐鑫或海思？`install.bat --skip-st` 直接跳过。然后跑 `start.bat`。
4. 表格放 `data\`，默认读 `data\zmlm88-software-records.xlsx`（`data\` 里只有一个 xlsx 时，
   不管叫什么名都用它）。没有 xlsx 时，`install.bat` 会把 `templates\zmlm88-software-records.xlsx`
   复制成那个名字 —— 三个分区（ESP32 / STM32 / 海思），每区一行示例（ESP32、STM32F030C8T6、w63）。
   改掉或删掉都行。

只本机访问：`start.bat --host 127.0.0.1`。要在局域网里用：放行 9494 入站，然后访问
`http://<机器IP>:9494/`。

## 能做什么

- **表格即页面。** 按分类分区，带行号、黄色分类块、合并表头和占位空行，版式跟 Excel 对齐。
  双击编辑，Ctrl+S 保存；每次保存前先备份到 `data\backups\`（保留最近 3 份，`.env` 里的
  `ZMLM88_BACKUP_KEEP` 可改）。「芯片 / 固件文件 / 备注 / 时间」四列（表头和数据一致）在 Excel
  里是左下对齐，数字不会再被 Excel 推到右边。表头中英文都认。
- **顶栏。** 只留日常动作用（串口工具 / 注入烧录器 / 批量删除）；刷新、备份历史、下载 xlsx、
  新增分类、语言切换、编辑者名字都收在右边「更多」菜单里。文件名占一行，悬停能看到工作表名、
  已用区域和最后保存时间。
- **增删改。** 新增记录、新增分类、删行、删整段、批量删除、拖动分类排序、折叠分类。
- **附件。** 每行可上传 / 下载 / 删除固件，存在 `data\firmware\`，落盘名改写成
  `芯片_文件_时间` 加原扩展名（例如 `MCU_ws53_liteos_app_all_in_one_20261207-225500.fwpkg`）。
  「固件文件」列保留原名，注入时按这个前缀找最新的那个文件。**改了「芯片」或「固件文件」再保存，
  已上传的附件会跟着改名**，所以不用重传，注入和下载照样能用。
- **一键注入。** 选中一行点「注入烧录器」，按芯片路由到乐鑫 Flash Download Tool、海思 BurnTool
  或 ST 的 STM32CubeProgrammer，把文件和参数填进去。**擦除 / START 还是你点。** 不属于这三家的
  芯片会明确提示「该芯片没有匹配的烧录通道」，不会乱弹别的工具 —— 要让它也能用，见下面
  「给不认识的厂商加通道」。
- **串口工具。** 顶栏按钮调起串口助手 —— 中文界面用 `sdk\scomm\scomm.exe`，英文界面用
  `sdk\hterm088-windows\hterm.exe`，缺哪个就退到另一个，按钮永远不会是死的。单击：没开就开，
  开了就激活（最小化了先还原）。双击：在右侧并排再开一个。右键：全部关掉。scomm 点 X 时弹的
  「关闭按钮默认动作」对话框由常驻线程替你答（选「退出程序」），窗口不会关不掉。想全用 HTerm？
  `.env` 里设 `ZMLM88_SERIAL_ZH=hterm`。
- **中英切换。** 界面文字和注入任务消息跟着当前语言走（英文界面里不混中文），**表格也跟着切** ——
  页面加载时表头行和页脚联系方式行按当前语言重写，记录数据不动；Excel 正开着这个文件时会提示
  一行。中英混写的表头照样能识别。

> **英文 Windows。** 工具全程按 UTF-8 读写，bat 里跑 `chcp 65001`，不依赖系统代码页；注入靠控件
> 结构加双语标签识别。**只在中文 Windows 上实际跑过** —— 英文 Windows 的支持是根据那些双语标签和
> 控件结构写的，没做过真机测试。

## 联网说明

上面的东西都在本机跑，但服务会发出**一个**对外请求。装到生产机或内网机之前值得先看一眼。

启动时它拉一个纯文本文件 —— 默认是
`https://gitee.com/zmlm888888888888888/mzhudoc/raw/master/ModuleChipFirmwareVersionFlashingAssistant.txt`
—— 然后渲染成表格上方那条细栏、表格下方那条通栏，以及右下角可关的小卡片。这个文件是用来把版本
通告、以及右上角那个「v1.5.5 → v1.5.6」的升级提示，送到一个没人会再去下载新版的已装副本上。响应
缓存在 `data\.ad-cache.txt`，所以断网或请求失败时，这几个位置仍然显示上一次拿到的内容。

只请求这一个文件。表格内容、固件文件、路径、机器信息都不会发出去，也不上传任何东西 —— 请求带的是
一个通用浏览器 User-Agent，不带标识。

彻底关掉：

```ini
ZMLM88_AD_ENABLE=0
```

设了之后三个位置保持空白，服务不会再自己联网。想把内容来源换到别处（包括本地路径或局域网共享）
用 `ZMLM88_AD_URL`。`ZMLM88_AD_REFRESH` 默认 `0`，意思是启动拉一次、之后不再轮询；写成正数就按
那个秒数重拉。可选的 Google AdSense 广告位不填 `ZMLM88_ADSENSE_*` 就不启用。

## 给不认识的厂商加通道

内置通道只有乐鑫、海思、STM32 三家。表里新加的品类如果不是这三家，注入会停在「该芯片没有匹配的
烧录通道」—— 这是故意的，不会拿一个你没指过的程序去启动。

**更多 → 烧录程序** 就是给这种品类用的，不用改代码：

1. 选品类（名字取自表里），需要的话把通道类型从「自动」改掉。
2. 上传那个厂商的 exe。文件落在 `data\tools\<品类>\`，列表里显示它的 sha256，路径写进
   `data\tools.db`。
3. 再点注入。找工具的顺序是 **`data\tools.db` → `.env` 里的 `ZMLM88_*_TOOL_EXE` → 内置
   `sdk\` 默认路径**，所以乐鑫 / 海思 / ST 想换路径也可以直接在这里登记，不必改 `.env`。

不必先记着做这一步：选中一行、点「注入到编程器」时都会问一次 `GET /api/tools/status`，这个品类
没有能用的工具就直接把配置页弹出来、停在该品类上，并说明缺什么。每次点都会弹：选行、点注入、关掉之后再选，
都会重新打开。

它**不**做的事：这张表只存 exe 路径。登记成 `generic` 的品类只会「带固件路径启动」，不会替你勾
文件、不会点按钮 —— 想像内置三家那样把控件填好，得单独给那个厂商写驱动。

### J-Link（第四条通道，也是唯一一条真写芯片的）

上传 `JLink.exe`，通道会按文件名自动认出来 —— J-Link 是通用 SWD/JTAG 调试器，什么芯片都能烧，
PY32 也一样。它是命令行工具，不用在窗口里点按钮：参数在「烧录程序」里那条记录上的**配置**按钮上
设一次就存住了。

| 字段 | 对应开关 | 默认 |
| --- | --- | --- |
| 芯片型号（必填） | `-Device` | 空 —— 不填这个品类就不算就绪 |
| 接口 | `-If` | `SWD` |
| 速率 | `-Speed` | `auto` |
| 两个开关 | `-AutoConnect 1` `-ExitOnError 1` | 全开 |

注入时执行的就是下面这条；`-CommanderScript` 那个临时脚本由程序按固件路径现写、跑完就删，
你不用留 `D:\fw\flash_py32.jlink` 这种文件：

```cmd
JLink.exe -Device PY32F030X4 -If SWD -Speed auto -AutoConnect 1 -ExitOnError 1 ^
          -CommanderScript "%TEMP%\zmlm88_xxxx.jlink"
```

`-USB` 一律不传：J-Link Commander V6.32g 把它当未知参数（`Unknown command line option -USB.`）
直接以退出码 1 结束，连调试器都没开始连；单台调试器也不需要选 USB 序号。`-NoGui` 则是**实测决定**：
装好的 V7.84f 认它（还能压住没插调试器时那个「要不要改用 TCP/IP」的图形框），2019 年的 V6.32g
不认、塞进去整条命令报未知参数退出，所以程序先探一次再决定传不传。

```text
r
h
loadfile "<固件>"
r
g
q
```

跟另外三条通道有两处刻意的不同：芯片型号必填（没有型号 J-Link 选不了 flash 算法，所以这个品类
不算就绪，点注入会先弹回配置页）；点注入**真的会擦写芯片** —— 所以动手前会用完整的命令行再问你
一次，而不是像那三家只把窗口填好等人点开始。

#### `-Device` 必须是 J-Link 自己认得的型号

J-Link 只按自己那份设备表挑 flash 算法，跟 Keil 无关。实测这套 J-Link（DLL V7.84f）内置的
10,029 条器件里 `PY32` 一条都没有，`Puya` 也没有，`JLinkARM.dll` 里搜 `PY32` 是 0 次 —— 所以
这类片子，命令行想烧就得先给 J-Link 补一份设备描述：

- **放哪**：`%APPDATA%\SEGGER\JLinkDevices\<厂商>\<系列>\Devices.xml` 加若干 `.FLM`。这是
  SEGGER 规定的用户级中央目录，不需要管理员权限，重装或升级 J-Link 也不会丢。
- **写什么**：`Devices.xml` 里写型号、内核、RAM 和 flash 基址/容量，
  `Loader="xxx.FLM" LoaderType="FLASH_ALGO_TYPE_OPEN"` 让 J-Link 直接加载芯片厂的 flash 算法。
- **哪来的**：芯片厂 Keil 器件包里的 `.FLM` 就能直接用。普冉 PY32 有一套社区整理好的包
  （`Devices.xml` + 13 个 `.FLM`，16/32/48/64 KB 版本齐全），见
  `IOsetting/py32f0-template` 仓库的 `Misc/Flash/JLinkDevices/`。

程序这边配合做了三件事，都在 1.7.5：

1. **注入前预检**：先让 `JLink.exe` 导出一遍设备表（`ExpDevList`，缓存 7 天；发现装了新支持包
   会即时重导一次），型号不在表里就直接回「J-Link 的设备库里没有「xxx」」并说明为什么烧不了，
   配置页对应位置同时显红字。
2. **按库里原拼写下发**：`PY32F030x4` 会变成 `PY32F030X4`，预览、存库、真下发三者一致。
3. **芯片下拉带上设备库**：新建品类点芯片格，会按当前型号的前缀把同族型号列出来
   （`PY32F030x4` → PY32 家族 14 个），不用凭记忆敲。

既然这是一张「会被执行的程序」的清单，服务就留在 `127.0.0.1`（默认），上传完顺手对一下列表里的
sha256 和你打算用的那份文件。

## 目录

```
app/         FastAPI 后端（main / flasher / espflash / hisilicon / stcubeprog / stm32prog / toolsdb / jlink / serve / check / env / adslot）+ 静态前端
skills/      SKILL.md + references\，给 AI Agent 用
templates/   起始表格（zmlm88-software-records.xlsx，3 行示例）
sdk/         厂商工具，全走相对路径，不入库（由 sdk-all.zip 提供）
tools/       install-stm32.ps1（ST 安装兜底）、fix-st-jre.ps1（补回内置 JRE）
data/        运行时数据；仓库里只有目录骨架（.gitkeep）
  ├─ zmlm88-software-records.xlsx   记录表，首次安装从 templates\ 复制
  ├─ backups\                       保存前自动备份（保留最近 3 份）
  ├─ firmware\                      上传的固件，注入按「芯片_文件_时间」取最新
  ├─ tools.db                       SQLite：哪个品类用哪个本地 exe（只存路径）
  ├─ tools\                         「更多 → 烧录程序」上传的 exe，按品类分目录
  └─ .ad-cache.txt                  远端通告文件的上一次缓存
logs/        审计日志（逐行哈希链），服务启动时创建
```

`data\` 和 `logs\` 里除 `.gitkeep` 之外都不进仓库：表格、上传的固件、备份、日志都是各机器自己的
数据，`install.bat` 首次运行会建目录并放上起始表格。

## 配置

`.env`，前缀 `ZMLM88_`（`install.bat` 从 `.env.example` 生成）。常用的几个：

| 键 | 含义 |
| --- | --- |
| `ZMLM88_PUBLIC_PORT` | 端口，默认 9494 |
| `ZMLM88_USER` / `ZMLM88_PASSWORD` | 留空 = 不鉴权 |
| `ZMLM88_XLSX` | 表格路径；留空 = `data\` 里唯一的那个 xlsx |
| `ZMLM88_HEX_DIR` | 附件目录，默认 `data\firmware` |
| `ZMLM88_SERIAL_ZH` | 中文界面的串口工具：`scomm`（默认）或 `hterm` |
| `ZMLM88_AD_ENABLE` | `1` = 启动时拉一次远端通告；`0` = 完全不联网 |
| `ZMLM88_AD_URL` | 通告文件来源 —— URL，或本地 / 局域网路径 |
| `ZMLM88_AD_REFRESH` | `0` = 启动拉一次；秒数 = 重拉间隔 |

全部键和默认值见 `.env.example`。

## 自检与排错

```powershell
.venv\Scripts\python.exe -m app.check              :: 环境 / 目录 / 工具路径
.venv\Scripts\python.exe -m app.flasher --probe    :: 注入前先看窗口和控件对不对
```

ST 装失败，单独跑 `tools\install-stm32.ps1`（日志在 `sdk\.stwork\install.log`）。
STM32CubeProgrammer 的界面一闪就退、命令行却正常，说明它自带的 JRE 复制不全（大约缺 60 个本地
库，比如 `bin\jre\bin\glass.dll`）；`install.bat` 会自动检查和修复，也可以直接跑
`tools\fix-st-jre.ps1` —— 那个 2.3 MB 的补丁 `sdk\stm32cubeprog-jre-2.24.0.zip` 在同一个
Release 里。

## 作为 Agent Skill

Skill 在 `skills\zmlm88-firmware-flashing-assistant\`（`SKILL.md` + `references\`）。它是可选的：
不用它工具也照跑；而光有 skill 也烧不了东西，因为 `install.bat`、`app\` 和 `sdk\` 不会跟着 skill
走。

```cmd
npx skills add https://github.com/zmlm88/ModuleChipFirmwareVersionFlashingAssistant --skill zmlm88-firmware-flashing-assistant
```

**在克隆下来的仓库根目录**跑这条。这个 CLI（`vercel-labs/skills`）装到 `./.agents/skills/` ——
*相对当前目录* —— 再把那份复制链接到它探测到的每个 agent；加 `-g` 装到用户级，实测带
`--agent claude-code` 时落到 `~\.claude\skills\`，不指定 agent 才落到 `~/.agents/skills/`；
探测错了 agent 用 `-a claude-code`（或别的）。装完要告诉 agent 克隆在哪：`SKILL.md` 里每个路径
都是相对它的，从别的目录装出来的 skill 猜不到。

新机器上还有两处会绊住：这个 CLI 是 `spawn git` 去克隆的，`git` 不在 `PATH` 里就报
`spawn git ENOENT`；它还要 GitHub 先确认仓库是 public 才跑安全审计，限流时会被跳过
（`SKILLS_AUDIT_SKIPPED`），除非先导出 `GITHUB_TOKEN` 或 `gh auth login`。

最省事的办法是把下面这段原样贴给 agent：

```text
安装这个 Agent Skill，并把工具给我配好。

仓库：https://github.com/zmlm88/ModuleChipFirmwareVersionFlashingAssistant
Skill：skills/zmlm88-firmware-flashing-assistant/   (SKILL.md + references/)

先把仓库克隆到一个长期目录 —— install.bat、app\ 和 sdk\ 都在那里，这些不会跟着 skill 走。
然后读 skills/zmlm88-firmware-flashing-assistant/SKILL.md，把 skill 装好以便你能用。
那份文档里每个路径都是相对克隆目录的。

从头到尾照着做：用 "install.bat --fetch" 取 SDK，跑 install.bat，用 start.bat 起服务，确认
端口能应答，把本机地址以链接卡片的形式给我（不要写成行内链接文字），并问我一次服务要不要
开机自启。没有我确认不许烧录 —— 行由我来选。
```

把那个文件夹复制到客户端读的 skill 目录（Claude Code：`~/.claude/skills/`；通用：
`~/.agents/skills/`；豆包办公：`<workspace>/.user_skills/`）。

### 各家 AI 工具装哪儿

| 工具 | 技能目录 / 导入方式 |
|---|---|
| 豆包办公（工作台） | `<workspace>\.user_skills\zmlm88-firmware-flashing-assistant\` |
| Codex（CLI / IDE / App） | 用户级 `~/.agents/skills/`；旧的 `~/.codex/skills/` 也认 |
| WorkBuddy | 技能页 →「+ 添加技能」→「上传技能」，选这个目录或它的 zip，装完重启客户端 |
| Claude Code | `~/.claude/skills/` |
| VS Code Copilot | 项目级 `.github/skills/` |

三条共同前提：Agent 必须跑在这台电脑上（服务在 `127.0.0.1:9494`，xlsx 和烧录工具都在本机，
纯云端的对话框够不到这个地址）；`SKILL.md` 里每条路径都相对克隆目录，装完得告诉 Agent 克隆
在哪儿；技能不带 `app\` 和 `sdk\`，所以先得跑过一次 `install.bat`。

技能描述里带了中文触发词（烧录助手、固件烧录工具、烧录记录表、注入到烧录程序、J-Link 烧录），
中文客户端可以直接按这些词命中，不必再记英文的类目名。

已经收录进 Skills Directory，安全评级 **A / 100**（扫的就是 `SKILL.md` 和两个 `references`）：
[条目页](https://www.skillsdirectory.com/skills/zmlm88-zmlm88-firmware-flashing-assistant)。那一页上的 “Install with Pro” 是站方对详情和
ZIP 打包收的费，跟这个技能无关 —— 装它不需要 Pro，`npx skills add` 或直接克隆仓库都行。


要发布到 Smithery：`npm i -g
@smithery/cli` → `smithery auth login` → `smithery skill publish
skills/zmlm88-firmware-flashing-assistant --namespace <你的用户名>`。skillsmp.com 会自动抓公开
仓库里的 `SKILL.md`，推上去之后不用做别的。

## 版本

当前 **v1.7.9** —— 页脚会显示。完整历史（可追到 1.0）在 [`CHANGELOG.md`](CHANGELOG.md)。

- **1.7.9**（2026-12-21）：记录表多一列「所属项目」，而且能按它筛行。这一列在网页上是可输入的下拉框（从已有项目里选，或直接敲新的，回车/失焦就存，Esc 还原，新项目自动进候选），表头多一个小三角做按项目多选筛选（带每项行数、全选/半选、一键清除，选择记在 localStorage，只影响显示不动 xlsx）。xlsx 里这一列的样式和整行横幅的合并区，新增幂等脚本 `scripts/add-project-column.py` 一次做好，跑前自动备份到 `data/backups/`。
- **1.7.8**（2026-12-18）：实测 `npx skills add … -g` 到底装哪儿，把 README 里那句说错的改了 —— 带 `--agent claude-code` 时落到 `~\.claude\skills\`，不指定 agent 才落到 `~/.agents/skills/`。同处补上两个新机器上会遇到的坑：CLI 靠 `spawn git` 克隆（`PATH` 里没 `git` 就报 `spawn git ENOENT`），以及它在 GitHub 限流时会跳过安全审计（`SKILLS_AUDIT_SKIPPED`）。代码无改动。
- **1.7.7**（2026-12-18）：收录进 Skills Directory（安全评级 A / 100），README 顶部挂上它的徽标；skill 的 `description` 压到 912 字符，符合 agent skills 规范的 1024 上限（原 1439，超限会让目录校验直接不通过），同时把 `Chinese triggers: …` 的冒号去掉，避免 `description` 里的 `: ` 让 YAML 解析失败。代码无改动。
- **1.7.6**（2026-12-17）：Skill 的 `description` 补上中文触发词（烧录助手 / 固件烧录工具 / 烧录记录表 / 注入到烧录程序 / J-Link 烧录 / 端口 9494 的本地烧录页面），中文 AI 客户端按这些词就能命中，不再只认英文描述；README 增「各家 AI 工具装哪儿」——豆包办公、Codex、WorkBuddy、Claude Code、VS Code Copilot 各自读哪个目录，连同「必须跑在本机」「必须先过 `install.bat`」两条前提。代码无改动。
- **1.7.5**（2026-12-17）：J-Link 通道补上「设备库」这层 —— 注入前先用 `ExpDevList` 导出的设备表核对型号（认不出就直接说烧不了，不再等一趟空跑），型号按库里的原拼写下发（`PY32F030x4` → `PY32F030X4`），芯片下拉能按前缀列出设备库里的同族型号（新接口 `GET /api/jlink/devices`）；`-NoGui` 改成实测决定（V7.84f 认、V6.32g 不认），`-USB` 仍然一律不传。

- **1.7.4**（2026-12-17）：修掉 J-Link 注入时报的 `Save failed: Cannot read properties of undefined (reading 'mcu')` —— 1.7.3 把残缺上下文交给确认页，点「保存并注入」后参数写进了库但任务根本没发出去（`info` 是空的）；顺带去掉 `-USB` / `-NoGui`，这两个参数 J-Link Commander V6.32g 不认，会让命令行解析直接失败。

- **1.7.3**（2026-12-17）：J-Link 注入前弹的是参数页本身（标题「J-Link 注入确认」，写着行号、芯片和要烧的固件，按钮「保存并注入」），不再是只有一行字的确认框；改完参数点「保存并注入」才真写芯片，「取消」什么都不做。
- **1.7.2**（2026-12-16）：在 J-Link 配置页往「芯片型号 -Device」粘贴时，内容不会再被表格抢走写进选中的单元格；选中一格按 Ctrl+C 可以把这一格的值复制走（原来格子是画出来的，复制不到）。
- **1.7.1**（2026-12-16）：删品类（整段 Delete，或批量删记录把某段删空）时，`data\tools.db` 里那条登记和上传的 exe 副本一起清掉，不再留查不到的孤儿记录；在表里改品类名并保存，登记和副本目录跟着改名。
- **1.7.0**（2026-12-16）：新增第四条通道 J-Link —— 上传 JLink.exe 后由命令行驱动（-Device / -If / -Speed 在「配置」里设一次，CommanderScript 每次现写现删）。这条是真擦写芯片，注入前会先用完整命令行确认一次。
- **1.6.2**（2026-12-16）：只要这个品类还没有能用的烧录程序，每次点都会弹配置页（选行、注入、关掉再点）。
- **1.6.1**（2026-12-16）：选中一行或点「注入到编程器」时先问一次这个品类有没有能用的烧录程序，
  没有就把「烧录程序」配置页弹出来并停在那个品类上，不再只留一句报错。
- **1.6.0**（2026-12-16）：代码不认识的品类，现在可以指给它自己的烧录程序了。**更多 → 烧录程序**
  把 exe 传进 `data\tools\<品类>\`，路径记进一个小 SQLite 登记表（`data\tools.db`：
  `flasher_tool` + `flasher_tool_log`，只存路径和 sha256，表格仍然是记录主源）。所有通道找工具的
  顺序变成 `data\tools.db` → `ZMLM88_*_TOOL_EXE` → 内置 `sdk\` 默认路径。顺手改掉两个把人带偏
  的地方：注入一条全空的行，以前报「没读到芯片型号，检查芯片那一列」（其实这一行是空的，现在
  直说）；新加的品类点「芯片」格弹空下拉，因为 `/api/chip-list` 只实现了 `kind=hs`
  （`esp` / `stm32` / `gen` 现在会回表里已经用过的型号）。
- **1.5.7**（2026-12-10）：`demo.gif` 按当前界面重录。旧动图录于 v1.3.4，99 帧里「附件」列始终是空的，固件文件直接进工具，看不到「把固件作为这一行的附件传上去、再交给编程器」这一步。新动图从这一行的 ＋ 开始：上传固件（按钮变绿 ✓，界面上会提示文件落在哪里）、选中该行，最后乐鑫工具带着这个文件、偏移 `0x0` 打开。
- **1.5.6**（2026-12-10）：README 按「第一次看的人」重写 —— 定位、动图、三行安装命令放到最前，
  Agent Skill 的说明移到快速开始之后，版本史搬进 `CHANGELOG.md`。新增**联网说明**一节：服务
  启动时会拉一个远端文本文件，之前只有 `.env.example` 和一条更新日志提过。补了 `README.zh-CN.md`，
  两个文件顶部都有语言切换。
- **1.5.5**（2026-12-09）：在一个全新克隆上把快速开始真跑了一遍，而不是读一遍 —— 克隆、两个附件
  放进 `sdk\`、`install.bat --skip-st`（84 秒，退出码 0，解出 BurnTool / flash_download_tool /
  hterm088-windows / python313 / scomm），再跑完整 `install.bat`（25 秒，退出码 0，ST 落到
  `sdk\stm32cubeprog`，`bin` 下 58 个文件，JRE 补丁把 `bin\jre` 补到 186 文件 / 96 DLL，170 MB
  的安装器目录被删掉），然后 `start.bat --port 9495`：HTTP 200，`/api/state` 和 `/api/groups`
  都应答，三个示例分区都在。暴露出两个缺口：第 3 步把 ST 安装说成「静默」，实际它会请求提权，
  而「点否」是完全正常的结果却没人写；`--skip-st` 在快速开始里压根没出现。两点现在都在第 3 步，
  `SKILL.md` 同步了。
## 联系

微信：扫下面的二维码。邮箱：**zmlm88@126.com**。

![zmlm88 微信联系二维码](zmlm88.png)

硬件问题、新增芯片型号、商业授权都可以用它。

## 权属与许可

本作品（`ModuleChipFirmwareVersionFlashingAssistant` 的全部源码、脚本、文档和界面）版权归
**zmlm88** 所有，联系方式 **zmlm88@126.com**。Copyright (c) 2026 zmlm88. All rights reserved.

- 个人学习、研究、自用和非商业内部评估：可自由安装、运行和修改。修改后的版本继续使用或非商业
  分享，需要保留版权声明和完整 [`LICENSE`](LICENSE)，并注明「基于 zmlm88 的
  ModuleChipFirmwareVersionFlashingAssistant」。
- **商业使用、再分发（镜像 / 公开 Fork / 重新打包）以及提供同类服务，需事先取得书面授权**
  （zmlm88@126.com）。
- 不得移除、隐藏或篡改任何版权声明、作者标记、构建指纹、审计链，也不得抹掉写进表格的作者属性后
  继续分发。
- 第三方烧录工具（STM32CubeProgrammer / 乐鑫 Flash Download Tool / 海思 BurnTool / hterm 等）
  版权归各厂商，仍适用各自的许可。它们**不在**本仓库源码树里：`sdk-all.zip` 是由厂商自己的安装包
  组装、作为 Release 附件发布，让全新克隆的仓库不必挨个去厂商站点找下载。它受厂商条款约束，不受本
  项目许可约束，也不构成对这些工具的再分发。

关于来源标识：作品带有几处与界面无关、不影响功能的作者标记 —— 每个源文件头部的版权声明、启动时写进
日志的构建指纹 `zmlm88:<build-id>`、审计日志里逐行的哈希链，以及每次保存写进 xlsx 属性的作者和
构建信息。完整条款见 [`LICENSE`](LICENSE)。