/* ---------------------------------------------------------------------------
 * ModuleChipFirmwareVersionFlashingAssistant · app/static/i18n.js
 * Copyright (c) 2026 zmlm88 <zmlm88@126.com>   All rights reserved.
 * Licensed under the ZMLM88 Software License (see LICENSE):
 *   非商业自用可自由修改；商用、再分发需书面授权；不得移除版权声明与构建指纹。
 * --------------------------------------------------------------------------- */
/* 前端多语言（默认英文）。
 *
 * 做法：页面上的文案仍然按中文写（xlsx 里的内容是中文，改不了也没必要改），
 * 这里在渲染后把「界面文案」翻成英文——只翻界面，不动表格里的数据。
 *
 * 数据保护：凡是来自 xlsx 的单元格（品类名、表头、芯片、烧录文件、时间…）都带
 * data-no-i18n，翻译时整块跳过，所以中文数据在英文界面里照原样显示。
 *
 * 用法：
 *   zmlm88T("保存")                    → "Save"（zh 模式原样返回）
 *   zmlm88SetLang("zh")                → 切中文并记住
 *   <select id="langSel">              → 工具栏的语言开关，靠 i18n.js 自己接线
 */
(function () {
  "use strict";

  const KEY = "zmlm88.lang";
  const DEFAULT_LANG = "en";
  const LANGS = ["en", "zh"];

  /* ---------------- 词典：中文原文 → 英文 ---------------- */
  const DICT = {
    /* 顶栏 / 工具栏 */
    "编辑者：未署名": "Editor: unnamed",
    "未署名": "unnamed",
    "＋ 新增品类": "+ New category",
    "新增品类": "New category",
    "注入到编程器": "Inject to programmer",
    "串口工具": "Serial tool",
    "串口工具：单击打开，已开着就切到最前面（最小化会先还原）；双击再开一个；右键全部关闭":
      "Serial tool: click to open, or bring it back to the front (restores if minimized); double-click to open a second window; right-click to close them all",
    "关掉所有串口工具窗口？": "Close all serial tool windows?",
    "已关闭串口工具": "Serial tool closed",
    "串口工具本来就没开着": "The serial tool was not running",
    "已打开串口工具": "Serial tool opened",
    "串口工具已经开着，切到那个窗口就行": "Serial tool is already running - switch to that window",
    "打开串口工具失败": "Could not open the serial tool",
    "没找到 scomm.exe，先用 hterm 顶上": "scomm.exe is missing - opened hterm instead",
    "重载": "Reload",
    "历史备份": "Backups",
    "下载 xlsx": "Download xlsx",
    "批量删除": "Bulk delete",
    "更多": "More",

    /* 烧录程序登记（data\tools.db） */
    "烧录程序": "Tools",
    "给某个品类登记/更换本地烧录程序（exe），路径记进 data\\tools.db":
      "Register or change the local flasher exe for a category - the path goes into data\\tools.db",
    "给某个品类登记它的本地 exe。注入时按「本表登记 → .env → sdk\\ 默认」找工具；这里的记录只存路径，不动表格里的数据。":
      "Register the local exe a category uses. When injecting, the tool is looked up as this list first, then .env, then the bundled sdk\\ default. Only the path is stored here - the sheet is untouched.",
    "登记一个新 exe": "Register a new exe",
    "品类取表里的品类名；类型不确定就留「自动」。":
      "The category is one of the sheet's category names; leave the type on Auto if unsure.",
    "自动": "Auto",
    "选择 exe 上传": "Pick exe and upload",
    "还没登记过烧录程序。下面选个品类，把它的 exe 传上来就行。":
      "No flasher registered yet. Pick a category below and upload its exe.",
    "文件在": "file present",
    "文件不在了": "file missing",
    "取消登记": "Unregister",
    "已取消登记": "Unregistered",
    "乐鑫 esp": "Espressif esp",
    "海思 hs": "HiSilicon hs",
    "通用 generic": "generic",

    /* J-Link 命令行通道（JLink.exe + 现生成的 CommanderScript） */
    "J-Link（命令行）": "J-Link (CLI)",
    "J-Link 配置": "J-Link settings",
    "配置": "Configure",
    "取消": "Cancel",
    "未填": "not set",
    "芯片型号 -Device": "Chip model -Device",
    "接口 -If": "Interface -If",
    "速率 -Speed": "Speed -Speed",
    "会执行的命令": "Command it will run",
    "给这个品类的 J-Link 注入填参数。芯片型号必填（-Device），不填就不算就绪，注入会先弹回这里。":
      "J-Link settings for this category. -Device is required: without it the category is not ready and Inject bounces back here.",
    "给「{vendor}」的 J-Link 注入填参数。芯片型号必填（-Device），不填就不算就绪，注入会先弹回这里。":
      "J-Link settings for \"{vendor}\". -Device is required: without it the category is not ready and Inject bounces back here.",
    "读不到 J-Link 参数：": "Cannot read the J-Link settings: ",
    "J-Link 的设备库里没有「{dev}」——命令行烧不了这一片：认不出型号就选不到 flash 算法，loadfile 到 flash 必然失败。Keil 里能烧，是因为它用芯片厂 pack 的 FLM 算法，J-Link 只当探针。":
      "J-Link's device database has no \"{dev}\" - this part cannot be flashed from the command line: without a known device there is no flash algorithm and loadfile into flash always fails. Keil manages it because it uses the vendor pack's FLM algorithm and J-Link only acts as the probe.",
    "保存失败：": "Save failed: ",
    "先填芯片型号（-Device），比如 PY32F030x4 —— 不知道型号 J-Link 选不了 flash 算法":
      "Fill in the chip model (-Device) first, e.g. PY32F030x4 - without it J-Link cannot pick a flash algorithm",
    "已保存「{vendor}」的 J-Link 参数：-Device {dev}":
      "Saved the J-Link settings for \"{vendor}\": -Device {dev}",
    "「{vendor}」用的是 J-Link 命令行，还差芯片型号（-Device）：填好再点「注入到编程器」。":
      "\"{vendor}\" runs J-Link from the command line and still needs the chip model (-Device): fill it in, then press Inject again.",
    "这是 J-Link 命令行通道：接着填芯片型号（-Device）等参数，填好才能注入":
      "That is the J-Link CLI channel: now fill in the chip model (-Device) and the other options - it can only inject once they are set",
    "（J-Link 命令行：会真的擦写、复位并运行，不是只填参数）":
      "(J-Link CLI: it really erases, writes, resets and runs - not just filling in parameters)",
    "取消失败：": "Could not unregister: ",
    "先选一个品类；表里还没有品类就在表尾「新增品类」":
      "Pick a category first - if the sheet has none yet, add one via New category",
    "语言": "Language",
    "保存": "Save",
    "就绪": "Ready",
    "已就绪": "Ready",
    "加载中…": "Loading…",
    "准备中…": "Preparing…",
    "正在操作烧录软件…": "Working on the programmer…",
    "保存中…": "Saving…",
    "未保存": "Unsaved",
    "已保存": "Saved",
    "已同步": "Synced",
    "已同步其他人的修改": "Synced changes from others",
    "没有可撤销的操作": "Nothing to undo",
    "已撤销": "Undone",
    "没有可重做的操作": "Nothing to redo",
    "已重做": "Redone",
    "已粘贴": "Pasted",
    "个单元格": "cells",

    /* 广告位（表格下方通栏 / 右下角小卡）：广告文案本身不翻译，只翻这几个界面字 */
    "广告": "Ad",
    "查看详情": "Open",
    "关闭广告": "Close this ad",
    "赞助内容": "Sponsored",
    "复制内容": "Copy text",
    "已复制": "Copied",
    "访问链接": "Visit site",

    /* 顶栏提示（title） */
    "点击修改名字": "Click to change your name",
    "在表尾加一个新品类（照最后一个品类的样式）": "Append a new category at the bottom (same style as the last one)",
    "进入批量删除：每行前面出勾选框，勾好一起删": "Bulk delete: tick rows on the left, then delete them together",
    "整表缩放": "Zoom the sheet",
    "前端版本号，用于确认没有吃到旧缓存": "Front-end build, useful to confirm you are not seeing a cached page",
    "当前版本": "Current version",
    "发现新版本": "New version available",
    "点这里下载": "click to download",
    "输入你的名字，保存时会记录修改人": "Type your name; it is recorded on every save",
    "把这条卡住的任务标成失败，好接下一单": "Mark this stuck job as failed so a new one can start",
    "点一下选芯片，也可以直接敲型号": "Click to pick a chip, or just type the model",
    "这一行在 data\\firmware 目录里还没有文件（先点「附件」列的 ＋ 上传）":
      "No file for this row in data\\firmware yet (click + in the Attachment column to upload)",

    /* 副标题 */
    "工作表": "sheet",
    "行": "row",
    "列": "col",
    "最后保存": "last saved",
    "尚未在线保存": "not saved from the web yet",

    /* 批量删除条 */
    "已勾选": "selected",
    "（在每行最前面的方框里打勾）": "(tick the box at the left of each row)",
    "全选": "All",
    "清空": "Clear",
    "删除所选": "Delete selected",
    "退出": "Exit",

    /* 表格骨架 */
    "注入": "Inject",
    "附件": "File",
    "选芯片": "Pick chip",
    "敲芯片名，或从下面选": "Type a chip name, or pick below",
    "敲型号，或从下面选": "Type a part number, or pick below",
    "芯片空着就用": "Leave empty to reuse",
    "上次那颗": "the last chip",
    "，点下面换": ", pick another below",
    "＋ 记录": "+ Record",
    "展开": "Expand",
    "隐藏": "Hide",
    "删除": "Delete",
    "把这个品类展开": "Expand this category",
    "把这个品类折叠起来，只留一行": "Collapse to a single row",
    "按住这里（或这一整行）拖动整个品类段，放到别的品类上/下":
      "Hold here (or anywhere on this row) to drag the whole category block up or down",
    "勾上这一行，最后一起删": "Tick this row; delete them together at the end",
    "上传附件到本机 data\\firmware 目录": "Upload a file into the local data\\firmware folder",

    /* 「所属项目」列与表头筛选 */
    "所属项目": "Project",
    "项目": "Project",
    "选或填项目": "Pick or type a project",
    "按项目筛选": "Filter by project",
    "已选": "picked",
    "（未填）": "(empty)",
    "这一列还没填过项目": "No project has been filled in on this column yet",
    "清除筛选": "Clear filter",
    "筛掉": "filtered out",
    "从本机 data\\firmware 目录下载这一行的文件": "Download this row's file from the local data\\firmware folder",
    "删除这一条记录": "Delete this record",
    "表里还没认出品类块。组织方式：最左一列竖排合并写品类名": 
      "No category block recognised yet. Layout: put the category name in the left-most merged column",
    "（STM32 / ESP32-乐鑫 …），它上面一行写表头（芯片 / 编译烧录文件 / 时间），下面若干行记录。":
      "(STM32 / ESP32-…), one header row above it (chip / firmware file / time), records below.",

    /* 底部提示 */
    "双击或 F2 编辑 · Enter 确认并下移 · Shift+Enter 换行 · Tab 向右 · Ctrl+S 保存 · Ctrl+Z 撤销 · Ctrl+C 复制选中格 · 点「注入」列的圆点选中该行后「注入到编程器」 · 按住品类名／表头行／左边行号，把整段拖到别的品类上/下":
      "Double-click or F2 to edit · Enter commits and moves down · Shift+Enter newline · Tab right · Ctrl+S save · Ctrl+Z undo · Ctrl+C copies the selected cell · click the dot in the Inject column to select a row, then Inject to programmer · hold the category name / header row / row numbers to drag the whole block",

    /* 烧录任务弹窗 */
    "烧录任务": "Flashing job",
    /* 表头（xlsx 里的列名，用户改过的列名不会被翻） */
    "烧录文件": "Firmware file",
    "时间": "Time",
    "关闭": "Close",
    "产品": "Product",
    "镜像号": "Image no.",
    "芯片": "Chip",
    "镜像的注释": "Image note",
    "还没有任务": "No job yet",
    "任务详情": "Job details",
    "重新唤出": "Reopen tool",
    "强制结束": "Force stop",
    "烧录软件": "Programmer",
    "本机负责打开软件、填好 芯片 / 镜像号 / 注释，并把这一行上传的固件填进去；核对无误后请在烧录工具里点「注入 / 开始」。":
      "This machine opens the vendor tool, fills in chip / image no. / note and loads this row's firmware. Check it, then press Inject in the vendor tool.",
    "暂无备份。每次保存前系统会自动生成一份。": "No backups yet. One is created automatically before every save.",
    "恢复到此版本": "Restore this version",
    "任务": "Job",
    "状态": "Status",
    "开始": "Started",
    "结束": "Finished",
    "耗时": "Elapsed",
    "通道": "Channel",
    "注释": "Note",
    "（空）": "(empty)",
    "说明": "Message",
    "下载": "Download",
    "已完成": "Done",
    "失败": "Failed",
    "已取消": "Cancelled",

    /* 提示语 */
    "上传失败": "Upload failed",
    "保存失败": "Save failed",
    "删除失败：": "Delete failed: ",
    "添加失败：": "Add failed: ",
    "删除品类失败": "Deleting the category failed",
    "可按 Ctrl+F5 刷新后重试": "Press Ctrl+F5 to refresh and retry",
    "批量删除失败": "Bulk delete failed",
    "如果表正在 Excel 里打开，请先关掉再删。": "If the workbook is open in Excel, close it first.",
    "唤出失败": "Could not open the tool",
    "唤出失败，看右下角的说明": "Could not open the tool — see the note at the bottom right",
    "还在等烧录软件": "Still waiting for the programmer",
    "任务没在 4 分钟内结束，去烧录软件窗口看一眼是不是卡在弹窗上了。":
      "The job did not finish within 4 minutes. Check the programmer window — it may be stuck on a dialog.",
    "任务已强制结束": "Job force-stopped",
    "现在可以重新点一次「注入到编程器」或重传附件。": "You can press Inject to programmer again, or re-upload the file.",
    "强制结束失败": "Force stop failed",
    "没有正在进行的任务": "No running job",
    "这条任务还挂着。点下面的「强制结束」清掉它，再点一次「注入到编程器」。":
      "This job is still hanging. Press Force stop below, then press Inject to programmer again.",
    "请先点「注入」那一列的圆点，选中要注入的那一行": "First click the dot in the Inject column to select the row",
    "这一行还没有烧录文件": "This row has no firmware file yet",
    "这一行还没有烧录文件（先在「附件」列传一个）": "This row has no firmware file yet (upload one in the File column first)",
    "这一行在 data\\firmware 目录里还没有文件（先点「附件」列的 ＋ 上传）":
      "No file for this row in the data\\firmware folder yet (use + in the File column to upload)",
    "先点「附件」列的 ＋ 把烧录文件传上来（会按「芯片 + 烧录文件 + 时间」改名），再点「注入到编程器」。":
      "Use + in the File column to upload the firmware (it is renamed to chip + firmware file + time), then press Inject to programmer.",
    "页面里没有上传控件，请硬刷新 Ctrl+Shift+R": "No upload control on the page — hard-refresh with Ctrl+Shift+R",
    "正在上传附件…": "Uploading…",
    "附件已放到 data\\firmware 目录": "The file is now in the data\\firmware folder",
    "附件已跟着改名": "Attachment renamed to match the row",
    "正在唤出烧录软件…": "Opening the programmer…",
    "（会一起带进去）": "(carried over)",
    "乐鑫工具已打开，": "Espressif tool opened, ",
    "的烧录文件也填进第一行了": "'s file is in the first download row",
    "海思工具已打开，文件也加进列表了（": "HiSilicon tool opened, file added to the list (",
    "已在烧录软件里打开并填好：": "Opened in the programmer and filled in: ",
    "/ 镜像号": "/ image no.",
    "已就绪：乐鑫工具已打开，文件也填好了": "Ready: Espressif tool opened and the file is filled in",
    "已就绪：海思工具已打开，文件也加进列表了": "Ready: HiSilicon tool opened and the file is listed",
    "已就绪：软件已打开，配置也填好了": "Ready: programmer opened and the config is filled in",
    "到工具里点 START 开始烧。工具标题固定写 ESP8266，属正常":
      "Press START in the tool to burn. The window title always says ESP8266 — that is normal.",
    "到工具里点 Start burn 开始烧（无线芯片那版是 Connect / Multiple burn）":
      "Press Start burn in the tool (the wireless build calls it Connect / Multiple burn).",
    "（空着，沿用工具上次的）": "(empty — reuse what the tool used last time)",
    "：已填进第一个下载行，地址 0x0，已勾上": ": filled into the first download row at 0x0 and ticked",
    "：已加进文件列表，勾选也打上了": ": added to the file list, checkbox ticked",
    "（会打开乐鑫烧录工具：按这一行的芯片选好，把烧录文件填进第一个下载行并勾上，不点 START）":
      "(opens the Espressif tool: picks this row's chip, fills the file into the first download row and ticks it — START is left to you)",
    "（会打开华为海思 BurnTool：按这一行的芯片选好，把烧录文件加进文件列表，不点 Start burn）":
      "(opens HiSilicon BurnTool: picks this row's chip and adds the file to the list — Start burn is left to you)",
    "（这一步只打开软件填配置，不写编程器）": "(this only opens the tool and fills the config; nothing is written)",
    "未上传（点这一行的 ＋ 上传）": "Not uploaded (use + on this row)",
    "下载失败：": "Download failed: ",
    "读取失败：": "Load failed: ",
    "已重新载入": "Reloaded",
    "重载失败：": "Reload failed: ",
    "恢复失败：": "Restore failed: ",
    "加载失败": "Load failed",
    "无法读取表格：": "Cannot read the workbook: ",

    /* 交互确认（confirm / prompt） */
    "保存失败：": "Save failed: ",
    "修改仍保留在页面上，可点右上角「保存」重试。": "Your edits are still on the page; press Save at the top right to retry.",
    "丢弃本地未保存的修改并从文件重载？": "Discard unsaved local edits and reload from the file?",
    "有未保存的修改，重载会丢弃它们，继续？": "There are unsaved edits. Reloading discards them — continue?",
    "删除这一条记录？": "Delete this record?",
    "保存前会自动备份，误删可从「历史备份」找回。": "A backup is taken before saving; you can restore it from Backups.",
    "没有这个品类": "No such category",
    "会连同表头一起删掉": "the header row goes with it: ",
    "条记录）。": " records).",
    "其中「": " of them belong to ",
    "」的记录被全部勾中，整段品类会一起删掉。": " — all its records are ticked, so the whole category is removed.",
    "新品类名称（例如 涂鸦智能、芯科科技）": "New category name (e.g. Tuya, Silicon Labs)",
    "会照最后一个品类的样式在表尾加一段：空行 + 表头 + 1 行记录，不够再按「+ Record」。":
      "A block is appended in the style of the last category: blank rows + header + 1 record; press + Record for more.",
    "还没勾选记录：在这一行的任意一格上点一下（或最左边的行号），框里出现勾再点「删除所选」":
      "Nothing ticked yet: click any cell of the row (or its row number), then press Delete selected",
    "[zmlm88] 页面里没有 #btnFlash，index.html 可能还是旧缓存；请硬刷新 Ctrl+Shift+R":
      "[zmlm88] #btnFlash is missing — index.html may be a cached copy; hard-refresh with Ctrl+Shift+R",
    "已在「": "\"",
    "」加一条（第": "\" got a new record (row ",
    "这一行不属于任何品类": "This row does not belong to any category",
    "条记录一起删（会先备份）": " records, after a backup\">Delete</button>",

    /* ---- 原生弹窗（confirm / prompt）的整句：这些字不进 DOM，靠 zmlm88Msg 翻 ---- */
    "删除「{name}」第 {row} 行这条记录？\n\n保存前会自动备份，误删可从「历史备份」找回。":
      "Delete record {row} in \"{name}\"?\n\nA backup is taken before saving; you can restore it from Backups.",
    "删除整个品类「{name}」？\n\n会连同表头一起删掉 {total} 行（{n} 条记录）。\n它在「烧录程序」里的登记（data\\tools.db）会一起清掉；上传的 exe 副本也删，指向 Program Files 那种外部路径不动。\n保存前会自动备份，误删可从「历史备份」找回。":
      "Delete the whole category \"{name}\"?\n\nIt deletes {total} rows including the header ({n} records).\nIts entry in the Tools registry (data\\tools.db) is removed too, along with the uploaded exe copy; a path pointing outside (e.g. Program Files) is left alone.\nA backup is taken before saving; you can restore it from Backups.",
    "这一格是空的，没有可复制的": "This cell is empty - nothing to copy",    "已复制 {ref}：{val}": "Copied {ref}: {val}",
    "复制失败：浏览器没让写剪贴板": "Copy failed: the browser refused clipboard access",
    "（登记表里那条也清了）": " (its registry entry is gone too)",
    "，登记表里那些也清了": " - their registry entries are gone too",
    "品类改名「{from}」→「{to}」，烧录程序登记也跟着改了":
      "Category renamed \"{from}\" -> \"{to}\"; its flasher registration moved with it",
    "J-Link 注入确认": "J-Link inject - confirm",
    "保存并注入": "Save and inject",
    "固件 ": "Firmware ",
    "固件 {file}": "Firmware {file}",
    "注入上下文丢了，请重新点一次「注入到编程器」":
      "Lost the inject context - press \"Inject to programmer\" again",
    "这一下会真的写进芯片：第 {row} 行，芯片 {chip}，固件 {file}。\n参数确认无误就点「保存并注入」；点「取消」什么都不做。":
      "This really writes the chip: row {row}, chip {chip}, firmware {file}.\nCheck the parameters, then press \"Save and inject\"; Cancel does nothing.",
    "删除勾选的 {count} 行（第 {rows} 行）？{extra}\n\n保存前会自动备份，误删可从「历史备份」找回。":
      "Delete the {count} ticked rows (row {rows})?{extra}\n\nA backup is taken before saving; you can restore it from Backups.",
    "其中「{names}」的记录被全部勾中，整段品类会一起删掉。":
      "\n\nEvery record of \"{names}\" is ticked, so those categories are deleted as well.",
    "新品类名称（例如 涂鸦智能、芯科科技）\n\n会照最后一个品类的样式在表尾加一段：空行 + 表头 + 1 行记录，不够再按「+ Record」。":
      "New category name (e.g. Tuya, Silicon Labs)\n\nA block is appended at the bottom in the style of the last category: blank rows + header + 1 record; press + Record for more.",
    "把任务 {id}（{status}）强制结束？\n\n结束之后就能接新任务；如果烧录软件那边其实还在动，要自己看住。":
      "Force-stop job {id} ({status})?\n\nA new job can start afterwards; if the flashing tool is still working you have to watch it yourself.",
    "用备份「{name}」覆盖当前文件？当前内容会先自动备份。":
      "Overwrite the current file with backup \"{name}\"? The current content is backed up first.",
    "把「{name}」登记成「{vendor}」的烧录程序？\n\n登记后注入这个品类时会启动它，只填固件路径，点不点开始还是你自己决定。":
      "Register \"{name}\" as the flasher for \"{vendor}\"?\n\nInjecting that category will launch it and fill in the firmware path; pressing Start is still up to you.",
    "取消「{vendor}」的烧录程序登记？\n\n只删登记，exe 文件不动。":
      "Unregister the flasher for \"{vendor}\"?\n\nOnly the entry is removed — the exe file stays where it is.",
    "已登记「{vendor}」的烧录程序": "Registered the flasher for \"{vendor}\"",
    "「{vendor}」还没有配置烧录程序：下面是给它登记本地 exe 的地方。\n选它的 exe 传上来（或指到已经在磁盘上的那个），登记完再点「注入到编程器」。":
      "\"{vendor}\" has no flasher configured yet — this is where you register its local exe.\nUpload its exe below (or point at the one already on disk), then press Inject again.",
    "「{vendor}」登记的烧录程序不在了：{path}\n在下面重新传一次，登记好了再点「注入到编程器」。":
      "The flasher registered for \"{vendor}\" is gone: {path}\nUpload it again below, then press Inject.",
    "输入你的名字，保存时会记录修改人": "Enter your name — it is recorded as the editor when saving",
    "文件被占用（可能正被 Excel 打开），请关闭后重试": "File is in use (probably open in Excel) — close it and try again.",
    "重载表格 / 历史备份 / 下载 xlsx / 新增品类 / 编辑者名字":
      "Reload sheet / Backups / Download xlsx / New category / Editor name",
    "语言 / Language": "Language",
    "表里还没认出品类块。组织方式：最左一列竖排合并写品类名（STM32 / ESP32-乐鑫 …），它上面一行写表头（芯片 / 编译烧录文件 / 时间），下面若干行记录。":
      "No category block recognised in the sheet. Layout: the leftmost column holds the category name in a vertical merge (STM32 / ESP32-Espressif …), the row above it is the header (Chip / Firmware file / Time), and the records go below.",
  };

  /* ---------------- 规则：带数字/名字的句子（无法逐字对上词典） ---------------- */
  const RULES = [
    /* 注入提示条 / 任务卡片是好几行拼的，逐行翻，规则按「越具体越靠前」排 */
    [/^第\s*(\d+)\s*行　芯片\s*(.+?)　镜像号\s*(\d+)　([AB])\s*通道$/,
      (m) => `Row ${m[1]} · chip ${m[2]} · image no. ${m[3]} · channel ${m[4]}`],
    [/^第\s*(\d+)\s*行　芯片\s*(.+?)　([AB])\s*通道$/,
      (m) => `Row ${m[1]} · chip ${m[2]} · channel ${m[3]}`],
    [/^第\s*(\d+)\s*行　芯片\s*(.+)$/, (m) => `Row ${m[1]} · chip ${m[2]}`],
    [/^第\s*(\d+)\s*行还是空的：先填「芯片」，再点「附件」列的 ＋ 传烧录文件$/,
      (m) => `Row ${m[1]} is still empty — fill in the chip first, then use ＋ in the File column to upload the firmware`],
    [/^第\s*(\d+)\s*行没读到芯片型号，检查「芯片」那一列$/,
      (m) => `No chip model on row ${m[1]} — check the Chip column`],
    [/^镜像号\s*(\d+)$/, (m) => `image no. ${m[1]}`],
    [/^([AB])\s*通道$/, (m) => `channel ${m[1]}`],
    [/^注释\s*（空）$/, () => "Note: (empty)"],
    [/^注释\s*(.+)$/, (m) => `Note: ${translateLineZMLM88(m[1])}`],
    [/^烧录文件\s+(.+?)（会一起带进去）$/, (m) => `Firmware file ${m[1]} (carried over)`],
    [/^烧录文件\s+(.+?)：已填进第一个下载行，地址 0x0，已勾上$/,
      (m) => `Firmware file ${m[1]}: filled into the first download row, offset 0x0, ticked`],
    [/^烧录文件\s+(.+?)：已加进文件列表，勾选也打上了$/,
      (m) => `Firmware file ${m[1]}: added to the file list and ticked`],
    [/^烧录文件\s+(.+)$/, (m) => `Firmware file ${m[1]}`],
    [/^任务\s+(\S+)\s*　\s*(.+)$/, (m) => `Job ${m[1]} · ${translateLineZMLM88(m[2])}`],
    [/^第\s*(\d+)\s*行　(.+?)（(\d+)\s*KB）$/, (m) => `Row ${m[1]} · ${m[2]} (${m[3]} KB)`],
    [/^第\s*(\d+)\s*行　(.+)$/, (m) => `Row ${m[1]} · ${m[2]}`],
    [/^正在下载\s+(.+?)（(\d+)\s*KB）$/, (m) => `Downloading ${m[1]} (${m[2]} KB)`],
    [/^已恢复\s+(.+)$/, (m) => `Restored ${m[1]}`],
    [/^把卡住的\s*(.+?)（(.+?)）\s*标成失败，好接下一单$/,
      (m) => `Mark stuck ${m[1]} (${m[2]}) as failed so a new job can start`],
    [/^乐鑫工具已打开，(.+?)\s*的烧录文件也填进第一行了$/,
      (m) => `The Espressif tool is open and ${m[1]}'s firmware is in the first download row`],
    [/^海思工具已打开，文件也加进列表了（(.+?)）$/,
      (m) => `The HiSilicon tool is open and the file is in the list (${m[1]})`],
    [/^已在烧录软件里打开并填好：(.+?)\s*\/\s*镜像号\s*(.+)$/,
      (m) => `Opened and filled in the programmer: ${m[1]} / image no. ${m[2]}`],
    [/^「(.+?)」已挪到第\s*(\d+)\s*段(?:（挪了\s*(\d+)\s*步）)?$/,
      (m) => `“${m[1]}” moved to block ${m[2]}${m[3] ? ` (moved ${m[3]} step(s))` : ""}`],
    [/^其中「(.+?)」的记录被全部勾中，整段品类会一起删掉。$/,
      (m) => `Every record of "${m[1]}" is ticked, so that category is deleted as well.`],
    [/^已删除\s*(\d+)\s*行（含整段：(.+?)）$/, (m) => `Deleted ${m[1]} row(s) (whole category: ${m[2]})`],
    [/^已粘贴\s*(\d+)\s*个单元格$/, (m) => `Pasted ${m[1]} cell(s)`],
    [/^打开串口工具失败：(.+)$/, (m) => `Could not open the serial tool: ${translateLineZMLM88(m[1])}`],
    [/^删除品类失败（HTTP\s*(\d+)）：(.+?)　可按 Ctrl\+F5 刷新后重试$/,
      (m) => `Deleting the category failed (HTTP ${m[1]}): ${translateLineZMLM88(m[2])} — press Ctrl+F5 to refresh and retry`],
    [/^已保存\s+(\d{1,2}:\d{2}(?::\d{2})?)$/, (m) => `Saved ${m[1]}`],
    [/^已同步\s+(\d{1,2}:\d{2}(?::\d{2})?)$/, (m) => `Synced ${m[1]}`],
    [/^已勾选\s+(\d+)\s+行$/, (m) => `${m[1]} row${+m[1] === 1 ? "" : "s"} selected`],
    [/^删除所选\s+(\d+)\s+行$/, (m) => `Delete ${m[1]} row${+m[1] === 1 ? "" : "s"}`],
    [/^已隐藏\s+(\d+)\s+行$/, (m) => `${m[1]} row(s) hidden`],
    [/^已删除第\s+(\d+)\s+行$/, (m) => `Deleted row ${m[1]}`],
    [/^已删除\s+(\d+)\s+行$/, (m) => `Deleted ${m[1]} row(s)`],
    [/^选中第\s+(\d+)\s+行去注入$/, (m) => `Select row ${m[1]} for injection`],
    [/^删除勾选的\s+(.+?)\s+行（第\s*(.+?)\s*行）？$/, (m) => `Delete ${m[1]} selected row(s) — row(s) ${m[2]}?`],
    [/^删除勾选的\s+(.+?)\s+行$/, (m) => `${m[1]} selected row(s)`],
    [/^在「(.+?)」最后加一条记录$/, (m) => `Add a record at the end of "${m[1]}"`],
    [/^删除整个「(.+?)」品类：表头 \+ 全部\s*(\d+)\s*条记录一起删（会先备份）$/,
      (m) => `Delete the whole "${m[1]}" category: header row + all ${m[2]} records (backed up first)`],
    [/^已在「(.+?)」加一条（第\s*(\d+)\s*行），填芯片和文件吧$/,
      (m) => `Added a record to "${m[1]}" (row ${m[2]}) — fill in the chip and the file`],
    [/^删除「(.+?)」第\s*(\d+)\s*行这条记录？$/, (m) => `Delete row ${m[2]} of "${m[1]}"?`],
    [/^已删除第\s*(\d+)\s*行$/, (m) => `Deleted row ${m[1]}`],
    [/^已删除品类：(.+)$/, (m) => `Category deleted: ${m[1]}`],
    [/^已删除\s*(.+?)（含整段：(.+?)）$/, (m) => `Deleted ${m[1]} (whole category: ${m[2]})`],
    [/^已新增品类：(.+)$/, (m) => `Category added: ${m[1]}`],
    [/^新增失败：(.+)$/, (m) => `Add failed: ${m[1]}`],
    [/^拖动失败：(.+)$/, (m) => `Drag failed: ${m[1]}`],
    [/^移动整段：(.+)$/, (m) => `Moving: ${m[1]}`],
    [/^（挪了\s*(\d+)\s*步）$/, (m) => `(moved ${m[1]} step(s))`],
    [/^」已挪到第\s*(\d+)\s*段$/, (m) => `" moved to block ${m[1]}`],
    [/^上次上传：(.+)$/, (m) => `Last upload: ${m[1]}`],
    [/^正在上传附件…$/, () => "Uploading…"],
    [/^正在下载\s+(.+?)…?$/, (m) => `Downloading ${m[1]}…`],
    [/^data\\firmware 目录里没有这一行的附件（第\s*(\d+)\s*行还没上传过）$/,
      (m) => `No attachment in data\\firmware for row ${m[1]} (nothing uploaded yet)`],
    [/^data\\firmware 目录里没有(.+)$/, (m) => `Not in the data\\firmware folder: ${m[1]}`],
    [/^（这一行还没上传过附件）$/, () => "(nothing uploaded for this row yet)"],
    [/^第\s*(\d+)\s*行还没填「编译烧录文件 \/ 镜像的注释」，不知道该下哪个文件$/,
      (m) => `Row ${m[1]} has no file name yet, so there is nothing to download`],
    [/^(.+?)\s+行还没填「编译烧录文件 \/ 镜像的注释」，不知道该下哪个文件$/,
      (m) => `Row ${m[1]} has no file name yet, so there is nothing to download`],
    [/^已把文件名写进「烧录文件」那一格（(.+?)）$/, (m) => `File name written into the firmware-cell (${m[1]})`],
    [/^点「注入到编程器」时会把它载入烧录文件。$/, () => "Inject to programmer will load it as this row's firmware."],
    [/^「注入到编程器」和「附件下载」都按新名字找，不用重新上传。$/,
      () => "Inject to programmer and the download button both look for the new name — no need to upload again."],
    [/^把卡住的(.+?)）标成失败，好接下一单$/, (m) => `Mark stuck ${m[1]}) as failed so a new job can start`],
    [/^把任务(.+?)）强制结束？$/, (m) => `Force-stop job ${m[1]})?`],
    [/^上一条任务（(.+?)）还在开工具，等它结束（几秒）再点$/,
      (m) => `Job ${m[1]} is still opening the tool — wait a few seconds and press again`],
    [/^第?\s*(\d+)\s*行没读到芯片型号，检查「芯片」那一列$/, (m) => `Row ${m[1]}: no chip model found — check the Chip column`],
    [/^第?\s*(\d+)\s*行的镜像号不是数字（现在是「(.+?)」），没法定位槽位$/,
      (m) => `Row ${m[1]}: image no. is not a number ("${m[2] === "空" ? "empty" : m[2]}") — cannot locate the slot`],
    [/^(\d+)\s*行　芯片\s*(.*)$/, (m) => `Row ${m[1]} · chip ${m[2]}`.trim()],
    [/^已把\s*(.+?)\s*的烧录文件也填进第一行了$/, (m) => ` — ${m[1]}'s file is in the first download row`],
    [/^恢复「(.+?)」覆盖当前文件？当前内容会先自动备份。$/,
      (m) => `Restore "${m[1]}" over the current file? The current content is backed up first.`],
    [/^用备份「(.+?)」覆盖当前文件？当前内容会先自动备份。$/,
      (m) => `Overwrite the current file with backup "${m[1]}"? The current content is backed up first.`],
    [/^已恢复到(.+)$/, (m) => `Restored ${m[1]}`],
    [/^已有新版本（(.+?)）$/, (m) => `A newer version exists (${m[1]})`],
    [/^（(.+?) 于 (.+?)）$/, (m) => `(${m[1]} at ${m[2]})`],
    [/^下载失败：(.+)$/, (m) => `Download failed: ${translateLineZMLM88(m[1])}`],
    [/^读取失败：(.+)$/, (m) => `Load failed: ${translateLineZMLM88(m[1])}`],
    [/^重载失败：(.+)$/, (m) => `Reload failed: ${translateLineZMLM88(m[1])}`],
    [/^保存失败：(.+)$/, (m) => `Save failed: ${translateLineZMLM88(m[1])}`],
    [/^删除失败：(.+)$/, (m) => `Delete failed: ${translateLineZMLM88(m[1])}`],
    [/^恢复失败：(.+)$/, (m) => `Restore failed: ${translateLineZMLM88(m[1])}`],
    [/^上传失败：(.+)$/, (m) => `Upload failed: ${translateLineZMLM88(m[1])}`],
    [/^添加失败：(.+)$/, (m) => `Add failed: ${translateLineZMLM88(m[1])}`],
    [/^新增失败：(.+)$/, (m) => `Add failed: ${translateLineZMLM88(m[1])}`],
    [/^删除品类失败：(.+)$/, (m) => `Deleting the category failed: ${translateLineZMLM88(m[1])}`],
    [/^无法读取表格：(.+)$/, (m) => `Cannot read the workbook: ${translateLineZMLM88(m[1])}`],
    [/^(\d+)\s*个单元格$/, (m) => `${m[1]} cells`],
    [/^编辑者：(.+)$/, (m) => `Editor: ${m[1]}`],
    [/^下载\s*(.+?)（(\d+)\s*KB，(.+?)）$/, (m) => `Download ${m[1]} (${m[2]} KB, ${m[3]})`],
    [/^下载\s*(.+?)（(.+?)）$/, (m) => `Download ${m[1]} (${m[2]})`],
  ];

  /* ---------------- 运行时 ---------------- */
  let lang = DEFAULT_LANG;
  try {
    const saved = localStorage.getItem(KEY);
    if (saved && LANGS.indexOf(saved) >= 0) lang = saved;
  } catch (_) {}
  /* 网址后面带 ?lang=zh / ?lang=en 时以网址为准（方便存书签、发链接，也方便排查双语问题） */
  try {
    const q = (new URLSearchParams(location.search).get("lang") || "").toLowerCase();
    if (LANGS.indexOf(q) >= 0 && q !== lang) {
      lang = q;
      localStorage.setItem(KEY, lang);
    }
  } catch (_) {}

  const ATTRS = ["title", "placeholder", "aria-label", "alt"];

  function translateText(s) {
    if (lang === "zh") return s;
    const raw = s;
    const lead = (raw.match(/^\s*/) || [""])[0];
    const tail = (raw.match(/\s*$/) || [""])[0];
    const core = raw.slice(lead.length, raw.length - tail.length);
    if (!core) return s;
    if (DICT[core] !== undefined) return lead + DICT[core] + tail;
    // 多行的话逐行翻：日报条、任务说明都是一整段多行的，整段正则对不上
    if (core.indexOf("\n") >= 0) {
      const parts = core.split("\n").map((line) => translateLineZMLM88(line));
      return lead + parts.join("\n") + tail;
    }
    return lead + translateLineZMLM88(core) + tail;
  }

  function translateLineZMLM88(core) {
    if (!core) return core;
    if (DICT[core] !== undefined) return DICT[core];
    // 「保存失败：文件被占用…（HTTP 423：…）」这种，先剥掉尾部的 HTTP 括号再逐段翻
    const http = core.match(/^(.*?)（HTTP\s*(\d+)：([\s\S]*)）$/);
    if (http) {
      return translateLineZMLM88(http[1]) + " (HTTP " + http[2] + ": " + translateLineZMLM88(http[3]) + ")";
    }
    for (const [re, fn] of RULES) {
      const m = core.match(re);
      if (m) return fn(m);
    }
    return core;
  }

  /* 带 {占位符} 的整句：先按词典翻，再把值填进去。
     confirm/prompt 的文案不在 DOM 里，翻译器扫不到，只能走这里。 */
  function messageText(template, vars) {
    let out = translateText(template);
    if (vars) {
      for (const k of Object.keys(vars)) {
        out = out.split("{" + k + "}").join(String(vars[k]));
      }
    }
    return out;
  }

  function translatable(node) {
    const el = node.nodeType === 1 ? node : node.parentElement;
    if (!el) return true;
    if (el.closest("[data-no-i18n]")) return false;
    const tag = el.tagName;
    if (tag === "SCRIPT" || tag === "STYLE" || tag === "TEXTAREA" || tag === "OPTION") return false;
    return true;
  }

  function walk(node) {
    if (node.nodeType === 3) {
      if (!translatable(node)) return;
      const out = translateText(node.nodeValue);
      if (out !== node.nodeValue) node.nodeValue = out;
      return;
    }
    if (node.nodeType !== 1) return;
    if (node.tagName === "SCRIPT" || node.tagName === "STYLE") return;
    if (ATTRS.length && node.hasAttribute && !node.closest("[data-no-i18n]")) {
      for (const a of ATTRS) {
        if (node.hasAttribute(a)) {
          const v = node.getAttribute(a);
          const out = translateText(v);
          if (out !== v) node.setAttribute(a, out);
        }
      }
    }
    for (const child of Array.from(node.childNodes)) walk(child);
  }

  let pending = false;
  function apply() {
    pending = false;
    if (!document.body) return;
    walk(document.body);
    fixBatchBar();
    syncSelect();
  }

  /* 批量删除条是「已勾选 <b>N</b> 行」拆成几段写的，按节点翻会出来
     "Selected 1 row(tick…)" 这种夹生的句子，这里按整句重写一遍 */
  function fixBatchBar() {
    const bar = document.getElementById("batchBar");
    if (!bar) return;
    const mid = bar.querySelector(".bb-mid");
    if (mid) {
      const texts = Array.from(mid.childNodes).filter(x => x.nodeType === 3);
      const raw = ((document.getElementById("batchCount") || {}).textContent || "0").trim();
      const n = Number(raw) || 0;
      if (texts[0]) texts[0].nodeValue = lang === "zh" ? "已勾选 " : "Selected ";
      if (texts[1]) texts[1].nodeValue = lang === "zh" ? " 行" : (n === 1 ? " row" : " rows");
    }
    const dim = bar.querySelector(".bb-dim");
    if (dim) dim.textContent = lang === "zh"
      ? "（在每行最前面的方框里打勾）"
      : " (tick the box at the left of each row)";
  }
  function schedule() {
    if (pending) return;
    pending = true;
    requestAnimationFrame(apply);
  }

  function syncSelect() {
    const sel = document.getElementById("langSel");
    if (sel && sel.value !== lang) sel.value = lang;
  }

  function setLang(next) {
    if (LANGS.indexOf(next) < 0) next = DEFAULT_LANG;
    lang = next;
    try { localStorage.setItem(KEY, lang); } catch (_) {}
    document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
    syncSelect();
    // 已经翻译过的节点没法再翻回中文，直接重载最省事也最不会出错
    if (lang === "zh" || lang === "en") {
      const hasTranslated = document.body && document.body.dataset.i18nApplied === lang;
      if (!hasTranslated) location.reload();
    }
  }

  window.zmlm88T = translateText;
  window.zmlm88Msg = messageText;
  window.zmlm88GetLang = () => lang;
  window.zmlm88SetLang = setLang;
  window.zmlm88ApplyI18n = apply;

  document.addEventListener("DOMContentLoaded", function () {
    document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
    const sel = document.getElementById("langSel");
    if (sel) {
      sel.value = lang;
      sel.addEventListener("change", () => setLang(sel.value));
    }
    apply();
    if (document.body) document.body.dataset.i18nApplied = lang;
    const mo = new MutationObserver(schedule);
    mo.observe(document.body, { childList: true, subtree: true, characterData: true });
  });
})();