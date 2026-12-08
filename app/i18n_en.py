# -*- coding: utf-8 -*-
"""英文词表（完整版，2026-11-01 第二批）

键 = 源码里的中文原文，必须逐字一致（含标点、emoji、全角冒号）。
新增中文文案后，用 tests/_tmp_i18n_cover.py 复查漏译条数再补这里。
"""

EN_DICT = {
    # ================= 主窗 / 侧栏 / 顶栏 / 托盘 =================
    "ComfyHub — ComfyUI 多实例管理器": "ComfyHub — ComfyUI Multi-Instance Manager",
    "工作台": "Workbench",
    "插件管理": "Plugins",
    "环境管理": "Environment",
    "模型库": "Models",
    "工作流": "Workflows",
    "AI 助手": "AI Assistant",
    "控制台": "Console",
    "系统设置": "Settings",
    "当前实例": "Current instance",
    "外部模型库": "External model library",
    # ---- AI 助手页（2026-11-03）----
    "＋ 新建对话": "＋ New chat",
    "☰ 会话": "☰ Chats",
    "» 会话": "» Chats",
    "⚙ 会话设定": "⚙ Session",
    "发送": "Send",
    "清空对话": "Clear chat",
    "快捷体检": "Quick health check",
    "查看队列": "View queue",
    "列出工作流": "List workflows",
    "外部 Agent 接入（MCP）…": "External agent access (MCP)…",
    "复制方式一": "Copy option 1",
    "复制方式二": "Copy option 2",
    "已复制": "Copied",
    "＋ 添加 ComfyUI": "+ Add ComfyUI",
    "新装 ComfyUI": "Install ComfyUI",
    "（无实例，点右上角添加）": "(no instance yet — add one at the top right)",
    "显示主窗口": "Show main window",
    "退出 ComfyHub": "Quit ComfyHub",
    "自动": "Auto",

    # ================= 设置页 =================
    "设置": "Settings",
    "网络": "Network",
    "目录": "Directories",
    "界面": "Interface",
    "关于": "About",
    "PyPI 镜像:": "PyPI mirror:",
    "GitHub 代理:": "GitHub proxy:",
    "Git Clone 代理:": "Git Clone proxy:",
    "模型镜像端点:": "Model mirror endpoint:",
    "测试": "Test",
    "留空用默认镜像；可填自建反代或公司内网镜像":
        "Empty = default mirror; or use your own proxy / intranet mirror",
    "当前生效": "Active",
    "保存后生效": "Applies after save",
    "正在测试": "Testing",
    "（默认）": " (default)",
    "可用": "Available",
    "地址格式不对": "Bad address format",
    "地址格式不对，要像 https://hf-mirror.com 这样":
        "Bad address format, e.g. https://hf-mirror.com",
    "连接超时（网络不通或地址有误）":
        "Connection timed out (network unreachable or bad address)",
    "证书校验失败": "TLS certificate verification failed",
    "域名解析失败（地址拼错了？）": "DNS lookup failed (typo in the address?)",
    "连接被拒绝（端口/服务没起？）":
        "Connection refused (port or service not up?)",
    "留空直连；如 https://ghproxy.net/ （自动拼在 github URL 前）":
        "Empty = direct; e.g. https://ghproxy.net/ (prepended to GitHub URLs)",
    "git clone 专用代理（留空则同上）": "Proxy for git clone (empty = same as above)",
    "工具目录:": "Tools directory:",
    "留空 = 默认（%APPDATA%\\ComfyHub\\tools）": "Empty = default (%APPDATA%\\ComfyHub\\tools)",
    "浏览…": "Browse…",
    "恢复默认": "Reset to default",
    "语言:": "Language:",
    "English (Beta · 部分界面)": "English (Beta · partial UI)",
    "切换语言后需重启 ComfyHub 生效": "Restart ComfyHub to apply the language change",
    "主题:": "Theme:",
    "深色": "Dark",
    "浅色": "Light",
    "跟随系统": "Follow system",
    "自定义（半透明 + 背景图）": "Custom (translucent + wallpaper)",
    "「跟随系统」读取 Windows 深浅色设置，系统切换后自动跟着变":
        "“Follow system” reads the Windows light/dark setting and switches automatically",
    "关闭主窗口时:": "On window close:",
    "每次询问": "Ask every time",
    "直接退出程序": "Quit directly",
    "最小化到托盘": "Minimize to tray",
    "「每次询问」下首次点关闭按钮会弹窗选择，勾选『记住我的选择』后不再询问（随时可在此改回）":
        "With “Ask every time”, the first close click asks you; tick “Remember my choice” to stop asking (changeable here anytime)",
    "自定义背景": "Custom background",
    "背景图片:": "Background image:",
    "选择图片…": "Choose image…",
    "清除": "Clear",
    "（未选择，使用纯深色底）": "(none — plain dark background)",
    "面板不透明度:": "Panel opacity:",
    "知道了": "Got it",
    "ComfyHub 更新内容": "What's new in ComfyHub",
    "调整位置…": "Adjust position…",
    "背景图调整": "Adjust background image",
    "重置": "Reset",
    "确定": "OK",
    "取消": "Cancel",
    "拖动调整位置 · 滚轮缩放（以短边为基准等比放大，不会露边）":
        "Drag to reposition · scroll to zoom (scales from the short edge, never exposes borders)",
    "面板越透明，背景图越清晰；改完点『保存设置』立即生效":
        "More transparency reveals more of the image; click Save settings to apply",
    "AI 接入（可选）": "AI assist (optional)",
    "启用 AI 接入（仅确定性查不到时调用）":
        "Enable AI assist (only when deterministic lookup fails)",
    "接口地址:": "Endpoint:",
    "OpenAI 兼容端点，如 https://api.deepseek.com/v1":
        "OpenAI-compatible endpoint, e.g. https://api.deepseek.com/v1",
    "API Key（仅存本机 config.json）": "API Key (stored locally in config.json)",
    "测试接口": "Test connection",
    "正在连接…": "Connecting…",
    "模型名，如 mimo-v2.6-pro / deepseek-chat": "Model, e.g. mimo-v2.6-pro / deepseek-chat",
    "模型名:": "Model:",
    "模型名，如 deepseek-chat / glm-4-flash": "Model, e.g. deepseek-chat / glm-4-flash",
    "保存设置": "Save settings",

    # ================= 关闭询问框 =================
    "关闭 ComfyHub？": "Close ComfyHub?",
    "请选择点击关闭按钮时的行为：": "Choose what the close button does:",
    "· 退出程序：关闭 ComfyHub（正在运行的 ComfyUI 实例会一并停止）\n· 最小化到托盘：程序在后台继续运行，实例不受影响":
        "· Quit: closes ComfyHub (running ComfyUI instances stop too)\n"
        "· Minimize to tray: keeps running in the background, instances keep running",
    "记住我的选择（可在「系统设置」中更改）": "Remember my choice (changeable in Settings)",
    "记住我的选择（可在「系统设置」中更改），勾选后不再提醒未保存的修改":
        "Remember my choice (changeable in Settings); if checked, unsaved "
        "changes will no longer be reported",
    # ---- 未保存修改拦截（2026-12）----
    "有未保存的修改": "Unsaved changes",
    "确认保存": "Save",
    "放弃修改": "Discard changes",
    "先保存或放弃这些修改，才能继续；点「取消」留在此处。":
        "Save or discard these changes to continue; click “Cancel” to stay here.",
    "项修改未保存": "unsaved changes",
    "保存并继续": "Save and continue",
    "❌ 保存失败：": "❌ Save failed: ",
    "●": "●",
    "退出程序": "Quit",
    "取消": "Cancel",

    # ================= 工作台 =================
    "轻量 ComfyUI 多实例管理器 · 一键装环境 · 工作流智能安装":
        "Lightweight ComfyUI instance manager · one-click setup · smart workflow install",
    "当前实例: （未选择）": "Current instance: (none selected)",
    "实例目录": "Instance folder",
    "▶  启动": "▶  Start",
    "■  停止": "■  Stop",
    "🌐  打开网页": "🌐  Open Web UI",
    "⚙  管理此实例": "⚙  Manage this instance",

    # ================= ComfyUI 实例页 =================
    "▶ 启动": "▶ Start",
    "🌐 打开网页": "🌐 Open Web UI",
    "🔁 批量运行": "🔁 Batch run",
    "同一工作流跑多次，可设置每 N 次重启实例释放显存":
        "Run one workflow repeatedly, restarting every N runs to free VRAM",
    "未运行": "Stopped",
    "基础设置": "Basic settings",
    "修改目录": "Change folder",
    "高级设置": "Advanced settings",
    "CUDA：NVIDIA 显卡加速（推荐）\nDML：DirectML 后端（AMD/Intel 显卡可用；依赖 torch-directml）\nCPU：仅调试用，速度极慢":
        "CUDA: NVIDIA GPU acceleration (recommended)\n"
        "DML: DirectML backend (AMD/Intel GPUs; requires torch-directml)\n"
        "CPU: debugging only, extremely slow",
    "开启": "On",
    "例如: --reserve-vram 2": "e.g. --reserve-vram 2",
    "⚙️ 实例设置": "⚙️ Instance settings",
    "内核版本": "Kernel version",
    "🧬 内核版本": "🧬 Kernel version",
    "⬆ 更新至最新稳定版": "⬆ Update to latest stable",
    "刷新版本": "Refresh versions",
    "🗑 删除此实例（可选仅移出管理 / 彻底删除文件）":
        "🗑 Delete this instance (remove from list or delete files)",
    "正在拉取远端更新并加载版本列表…": "Fetching remote updates and loading versions…",
    "正在更新至最新稳定版…（含依赖安装，可能需要几分钟）":
        "Updating to the latest stable… (installs dependencies, may take minutes)",
    "自动（推荐）": "Auto (recommended)",
    "DML 设备检测中…": "Detecting DML devices…",
    "删除实例": "Delete instance",
    "⏳ 正在计算目录体积…": "⏳ Calculating folder size…",
    "🗑 正在后台删除，请勿关闭软件…": "🗑 Deleting in background — do not close the app…",
    "彻底删除实例": "Delete instance completely",
    "正在读取内核信息…": "Reading kernel info…",
    "切换并装依赖": "Switch & install deps",
    "该实例的 Python 环境未安装 torch-directml。\nAMD/Intel 显卡用户可安装后使用：pip install torch-directml":
        "torch-directml is not installed in this instance.\n"
        "AMD/Intel users can install it: pip install torch-directml",

    # ================= 控制台 =================
    "全局运行日志（全部实例）": "Global run log (all instances)",
    "自动滚动": "Auto scroll",
    "清屏": "Clear",
    "复制全部": "Copy all",

    # ================= 环境管理 =================
    "环境检测": "Environment check",
    "快照 / 备份": "Snapshots / Backups",
    "依赖管理": "Dependencies",
    "🔍 采集检测": "🔍 Run check",
    "快照/备份备注（可空）": "Snapshot/backup note (optional)",
    "创建环境备份": "Create backup",
    "创建救援快照": "Create rescue snapshot",
    "还原选中备份": "Restore selected backup",
    "回滚选中快照": "Roll back to selected snapshot",
    # ---- 快照 / 备份页重做（2026-12-05：客户反馈「界面没用懂 + 没有删除按钮」）----
    # 说明条是三行一个 QLabel：_tr() 对含 \n 的文案**逐行查表**，
    # 所以这里必须一行一条，不能写成整块多行键（写了也查不到）。
    "环境备份 = 一份 pip 依赖清单 + 插件清单，用来按原版本重装依赖（重装耗时较长）。":
        "Environment backup = a pip dependency list + a plugin list, used to reinstall "
        "the exact versions (reinstalling takes a while).",
    "救援快照 = 当前插件的启停状态，回滚只切换启停，不删除任何插件文件。":
        "Rescue snapshot = the current enabled/disabled state of plugins; rolling back "
        "only toggles them and never deletes any plugin file.",
    "两类都只存清单，不复制模型和插件本体，所以体积很小、可以随便建。":
        "Both store lists only — no models, no plugin bodies — so they are tiny and "
        "you can create them as often as you like.",
    "对选中的一项": "For the selected item",
    "这次改了什么？可空，比如：装完 Impact Pack":
        "What did you change? Optional, e.g. installed Impact Pack",
    "记录 pip 依赖清单 + 插件清单（只存清单，几 KB）":
        "Save the pip dependency list + plugin list (lists only, a few KB)",
    "记录当前插件的启停状态（只存清单，几 KB）":
        "Save the current enabled/disabled state of plugins (lists only, a few KB)",
    "按备份里的 pip 清单重装依赖（会联网下载，耗时较长）":
        "Reinstall dependencies from the backup's pip list (network download, slow)",
    "把插件启停状态切回快照那一刻（不删文件）":
        "Switch the plugin enabled state back to that moment (deletes no files)",
    "永久删除这一项清单，不可恢复":
        "Permanently delete this list entry, cannot be undone",
    "还没有备份或快照。改环境前先建一份，出问题能一键退回。":
        "No backups or snapshots yet. Create one before changing the environment, "
        "then you can roll back with one click.",
    "永久删除，不可恢复。删掉的是清单，不影响已装的插件和依赖。":
        "Permanently deleted, cannot be undone. Only the list is removed; "
        "installed plugins and dependencies are untouched.",
    "请先选中要删除的一行": "Select a row to delete first",
    "删除失败：": "Delete failed: ",
    # 列表「类型」列的值与弹窗正文里的类型词（2026-12-05 英文模式残留修复）
    "备份": "Backup",
    "快照": "Snapshot",
    "目标不存在": "Target not found",
    "名称非法": "Invalid name",
    # 详情面板正文（2026-12-05 QA 复验：英文模式「英文标题 + 中文正文」混排）
    # 纯标签 4 条 + %s 模板 1 条 + 整句 1 条，共 6 条
    "创建": "Created",
    "启用": "Enabled",
    "禁用": "Disabled",
    "无": "None",
    "共 %s": "%s total",
    # 三条是 tools.EVT_* 落盘枚举值（meta.json 里的 event 字段），只做显示翻译
    "手动创建": "Created manually",
    "插件安装前": "Before plugin install",
    "工作流执行前": "Before workflow run",
    # instance.read_comfyui_version 缺文件时的落盘返回值（meta.json 的 kernel 字段）
    "未知（无 comfyui_version.py）": "Unknown (no comfyui_version.py)",
    "<i>旧条目：创建于详情功能上线前，无环境清单记录。<br>"
    "还原/回滚功能不受影响。</i>":
        "<i>Legacy entry: created before the detail view shipped, so no "
        "environment manifest was recorded.<br>"
        "Restore/rollback still work normally.</i>",
    "选中上方条目查看环境详情": "Select an item above to see environment details",
    "📦 依赖检测": "📦 Check packages",
    "➕ 安装新依赖": "➕ Install packages",
    "🔍 搜索已装依赖…": "🔍 Search installed packages…",
    "依赖检测/安装日志…": "Package check / install log…",
    "首次加载需要点上方【依赖检测】；卸载前请先停止 ComfyUI。":
        "Click “Check packages” above on first load; stop ComfyUI before uninstalling.",
    "安装新依赖": "Install packages",
    "💡 温馨提示：可在【系统设置】切换国内镜像，提高安装速度！":
        "💡 Tip: switch to a China mirror in Settings to speed up installs!",
    "开始安装": "Start install",
    "输入依赖包名（空格分隔多个），如: opencv-python rembg":
        "Package names (space separated), e.g. opencv-python rembg",
    "根据名字安装": "Install by name",
    "requirements.txt 文件路径": "Path to requirements.txt",
    "根据 requirements.txt 安装": "Install from requirements.txt",
    "浏览轮子文件（.whl），如 torch-2.10.0+cu130-....whl":
        "Pick a wheel (.whl), e.g. torch-2.10.0+cu130-....whl",
    "浏览 .whl": "Choose .whl",
    "安装轮子文件": "Install wheel",
    "Python 脚本路径（如 get-pip.py）": "Path to a Python script (e.g. get-pip.py)",
    "通过 Python 文件安装": "Run Python script",
    "常用依赖": "Common packages",
    "pip 子命令与参数，如: install numpy --upgrade":
        "pip arguments, e.g. install numpy --upgrade",
    "执行命令": "Run command",
    "未检测": "Not checked",
    "检测中…": "Checking…",
    "卸载": "Uninstall",
    "等价于 pip install <包名>，走国内镜像。":
        "Same as pip install <package>, using the China mirror.",
    "等价于 pip install -r <文件>，适合批量补依赖。":
        "Same as pip install -r <file>, good for bulk installs.",
    "适合离线安装大包（torch 等），不受网络影响。":
        "Best for large offline packages (torch etc.), no network needed.",
    "以当前实例解释器运行该脚本（等价 python <文件>）。":
        "Run the script with this instance's interpreter (same as python <file>).",
    "以 python -m pip <你输入的内容> 执行，熟练玩家用。":
        "Runs python -m pip <your input> — for advanced users.",

    # ================= 模型库 =================
    "🔍 搜索": "🔍 Search",
    "📥 导入": "📥 Import",
    "把本地模型文件复制/剪切进当前类别的 models 目录":
        "Copy/move local model files into the current category folder",
    "📂 打开": "📂 Open",
    "打开当前类别（或 models 根）目录": "Open the current category (or models root) folder",
    "🔄 刷新": "🔄 Refresh",
    "直链下载（断点续传 · CivitAI / HuggingFace 链接）":
        "Direct download (resumable · CivitAI / HuggingFace links)",
    "模型直链 URL（CivitAI 直链带 &token=；HuggingFace 用 resolve/main 链接）":
        "Model direct URL (CivitAI needs &token=; HuggingFace uses resolve/main)",
    "导入方式": "Import mode",

    # ================= 模型市场 =================
    "开始下载": "Start download",
    "⬇ 下载": "⬇ Download",
    "🔗 复制": "🔗 Copy",
    "已入队 ✓": "Queued ✓",
    "已复制 ✓": "Copied ✓",
    "正在检索 HF 镜像社区同步仓库（模型名 + 文件名词组多策略）…":
        "Searching HF mirrors for synced repos (model + file-name keyword strategies)…",
    "输入关键词搜索，或点下方快捷词开始。":
        "Type a keyword, or pick a suggestion below.",
    "取消全部": "Cancel all",
    "📂 models 目录": "📂 models folder",
    "🛒 在线模型商店（免登录 · 直连可下）":
        "🛒 Online model store (no login · direct download)",
    "搜索 HuggingFace / CivitAI 模型仓库，勾选文件一键下到实例 models 目录":
        "Search HuggingFace / CivitAI repos and download files into the instance models folder",
    "中文搜索自动换词：写实→realistic · 二次元→anime · 国风→chinese style":
        "Chinese queries auto-map: 写实→realistic · 二次元→anime · 国风→chinese style",
    "加载更多 ↓": "Load more ↓",
    "加载中…": "Loading…",
    "勾选要下载的权重文件，选择目标分类目录：":
        "Select weight files to download and pick a target category:",
    "目标分类目录:": "Target category:",
    "（无模型名/文件名，无法自动检索，请手动在市场搜同名仓库）":
        "(No model/file name — search the same repo manually in the market)",
    "下载 ↓": "Download ↓",
    "HF 镜像暂未找到同步仓库——可点上方「🔗 复制」直链用工具下载":
        "No synced repo found on the HF mirror — use “🔗 Copy” above with another downloader",
    "已装": "Installed",

    # ================= 插件管理 =================
    "已安装": "Installed",
    "插件市场": "Marketplace",
    "启动模式:": "Startup profile:",
    "▶ 应用": "▶ Apply",
    "按此模式批量启用/停用插件（重启 ComfyUI 生效）":
        "Enable/disable plugins in bulk per this profile (restart ComfyUI to apply)",
    "💾 存为方案": "💾 Save as profile",
    "把当前插件的启停状态保存为一个模式":
        "Save the current plugin on/off state as a profile",
    "删除": "Delete",
    "当前 commit 短哈希；点「版本」可切换分支/tag":
        "Current short commit; click “Version” to switch branch/tag",
    "有节点冲突等故障时，「启用」后面会挂 ⚠ 图标，悬停可看详情":
        "On node conflicts a ⚠ icon follows “Enabled” — hover for details",
    "双击行 = 启用/禁用；调好后点「存为方案」保存成启动模式。":
        "Double-click a row to enable/disable; then “Save as profile”.",
    "🔍 检查节点冲突": "🔍 Check node conflicts",
    "🔄 更新全部": "🔄 Update all",
    "打开目录": "Open folder",
    "＋ Git URL 安装": "＋ Install from Git URL",
    "搜索插件名 / 作者 / 描述…（回车搜索）": "Search name / author / description… (Enter)",
    "刷新清单": "Refresh list",
    "尚未加载插件清单（切到此页会自动加载，首次约 10 秒）":
        "Plugin list not loaded yet (auto-loads on this page, ~10s the first time)",
    "热门优先": "Popular first",
    "名称 A→Z": "Name A→Z",
    "ComfyUI 官方 Registry 统计的下载量（万 = 10,000 次）\n无下载量数据的插件显示 GitHub 星数（⭐）或 —":
        "Download counts from the official ComfyUI Registry (万 = 10,000).\n"
        "Plugins without download data show GitHub stars (⭐) or —",
    "双击插件名可在浏览器打开仓库页面（单击仅选中）":
        "Double-click a plugin name to open its repo in the browser (single click selects)",
    "数据来源：ComfyUI-Manager 官方插件清单（6000+）。安装走 git clone，网络不佳时可在「系统设置」配置代理后点「刷新清单」。":
        "Source: official ComfyUI-Manager catalog (6000+). Installs use git clone; "
        "if the network is slow, set a proxy in Settings and click “Refresh list”.",
    "正在扫描节点冲突（只查已启用插件，静态解析不执行插件代码）…":
        "Scanning node conflicts (enabled plugins only, static parse, no code executed)…",
    "正在拉取插件清单…（首次约 10 秒，之后走缓存）":
        "Fetching plugin list… (~10s the first time, then cached)",
    "排序:": "Sort:",
    "（未选择实例）": "(no instance selected)",
    "这个实例还没有插件 —— 切到「插件市场」搜一个装上吧。":
        "No plugins in this instance yet — search one in “Marketplace”.",
    "获取远端版本失败": "Failed to get remote version",
    "该插件无 Git 地址（本地/手工安装）": "No Git URL for this plugin (local/manual install)",
    "该插件当前状态与所选启动模式不一致，点「▶ 应用」同步":
        "Plugin state differs from the selected profile — click “▶ Apply” to sync",
    "安装": "Install",

    # ================= 启动模式（profiles） =================
    "内核快照管理": "Kernel snapshots",
    "📥 从实例导入…": "📥 Import from instance…",
    "从 zip 导入…": "Import from zip…",
    "删除选中": "Delete selected",
    "从工作流创建启动模式": "Create profile from workflow",
    "—— 当前实例工作流目录 ——": "—— current instance workflows ——",
    "🔍 扫描节点": "🔍 Scan nodes",
    "启动模式名称（如：Qwen三视图）": "Profile name (e.g. Qwen turnarounds)",
    "模式名:": "Profile name:",
    "内核快照:": "Kernel snapshot:",
    "依赖模式:": "Dependency mode:",
    "L1=PYTHONPATH overlay（推荐）；L2=轻 venv 共享大件（冲突时兜底）":
        "L1 = PYTHONPATH overlay (recommended); L2 = light venv sharing big packages (fallback for conflicts)",
    "勾选要装进该模式的插件（核心节点无需安装）":
        "Pick the plugins to include in this profile (core nodes need no install)",
    "⚡ 创建启动模式": "⚡ Create profile",
    "⚡ 启动模式 · 快照隔离": "⚡ Startup profiles · snapshot isolation",
    "基础内核只存一份快照；每个工作流/插件集一个启动模式，插件与依赖互相隔离、模型全局共享":
        "One kernel snapshot; one profile per workflow/plugin set — plugins and deps isolated, models shared globally",
    "🧬 从工作流创建…": "🧬 Create from workflow…",
    "新建空白…": "New blank…",
    "复制…": "Duplicate…",
    "🔧 内核管理…": "🔧 Kernel manager…",
    "刷新模式列表": "Refresh profile list",
    "L1=PYTHONPATH overlay 压过共享包（推荐）；L2=轻 venv 共享 torch 大件（依赖冲突兜底）":
        "L1 = PYTHONPATH overlay overrides shared packages (recommended); L2 = light venv sharing torch (fallback for conflicts)",
    "隔离方式:": "Isolation:",
    "显存优化:": "VRAM optimization:",
    "额外参数:": "Extra arguments:",
    "空 = 全局共享模型目录": "Empty = globally shared models folder",
    "模型目录:": "Models folder:",
    "已装插件:": "Installed plugins:",
    "拷入工作流 JSON": "Copy workflow JSON in",
    "移除绑定（不删文件）": "Unbind (keeps files)",
    "绑定工作流:": "Bound workflow:",
    "备注:": "Note:",
    "💾 保存修改": "💾 Save changes",
    "💾 保存修改 *": "💾 Save changes *",
    "🩺 体检": "🩺 Health check",
    "临时端口起内核，核对绑定工作流节点是否全可加载":
        "Start the kernel on a temp port and verify every node in the bound workflow loads",
    "⏹ 停止": "⏹ Stop",

    # ================= 工作流 =================
    "🧬 工作流 · 智能安装": "🧬 Workflows · smart install",
    "⚡ 启动模式": "⚡ Startup profiles",
    "来源:": "Source:",
    "—— 从当前实例的工作流目录选择 ——": "—— pick from the current instance workflows ——",
    "刷新实例工作流列表": "Refresh instance workflow list",
    "浏览本地…": "Browse local…",
    "🔍 扫描依赖": "🔍 Scan dependencies",
    "💡 直接把 .json 工作流文件拖进窗口即可自动扫描；也可用上方下拉或「浏览本地…」选择":
        "💡 Drag a .json workflow into the window to scan automatically, or use the dropdown / “Browse local…”",
    "尚未生成计划": "No plan yet",
    "同时下载模型（有直链的才有效）": "Download models too (only those with direct links)",
    "⚡ 执行安装计划": "⚡ Run install plan",
    "停止": "Stop",
    "导入步骤清单…": "Import step list…",
    "🤖 AI 补全并执行": "🤖 AI complete & run",
    "按「内核 → 插件 → 模型」顺序补齐扫描出的全部缺口，执行前自动快照":
        "Fill every detected gap in order (kernel → plugins → models); a snapshot is taken first",
    "（实例工作流目录为空）": "(instance workflow folder is empty)",
    "⬇️ 下载": "⬇️ Download",

    # ================= 批量运行 =================
    "把同一个工作流连续跑多次；可设置每跑 N 次重启实例，释放显存碎片防 OOM。\n工作流需为 API 格式（ComfyUI 里 Workflow → Export (API)）。":
        "Run one workflow repeatedly; restart the instance every N runs to release VRAM "
        "fragmentation and avoid OOM.\nThe workflow must be in API format "
        "(Workflow → Export (API) in ComfyUI).",
    "选择工作流 JSON…": "Choose workflow JSON…",
    "实例未运行时自动启动": "Auto-start the instance if stopped",
    "▶ 开始": "▶ Start",
    "■ 停止": "■ Stop",
    "关闭": "Close",
    "工作流:": "Workflow:",
    "执行次数:": "Runs:",
    "每": "every",
    "次重启实例（0 = 不重启）": "runs restart the instance (0 = never)",

    # ================= 下载中心 =================
    "排队中": "Queued",
    "下载任务": "Downloads",
    "暂无下载任务": "No download tasks",
    "下载中": "Downloading",
    "已暂停": "Paused",
    "完成": "Done",
    "重试": "Retry",
    "清空已完成": "Clear finished",
    "已取消（断点保留，可重试）": "Cancelled (partial file kept, retryable)",
    "清掉完成 / 已取消 / 失败的任务记录":
        "Clear finished, cancelled and failed task records",
    "复制完整错误：": "Copy full error:",
    "进行中": "in progress",
    "失败": "failed",
    # ---- 失败原因人话化（download_center.friendly_error）----
    "连接超时（网络不通或镜像站无响应）":
        "Connection timed out (no network or mirror not responding)",
    "连接被拒绝（目标服务器未响应）":
        "Connection refused (target server not responding)",
    "域名解析失败（DNS 不可用）": "DNS lookup failed (resolver unavailable)",
    "连接被重置（代理或网络中断）":
        "Connection reset (proxy or network drop)",
    "文件不存在（可能已改名或删除）":
        "File not found (renamed or deleted?)",
    "需要授权（登录态或令牌无效）":
        "Authorization required (login or token invalid)",
    "证书校验失败（可换源或关闭校验）":
        "Certificate verification failed (switch source or disable check)",
    "请求超时（服务端响应过慢）": "Request timed out (server too slow)",
    "磁盘空间不足": "Not enough disk space",
    "文件不完整（可重试续传）": "Incomplete file (retry to resume)",

    # ================= 实例对话框 =================
    "例如: --reserve-vram 2 --fast": "e.g. --reserve-vram 2 --fast",
    "服务就绪后自动打开浏览器": "Open the browser once the server is ready",
    "实例名称:": "Instance name:",
    "ComfyUI 目录:": "ComfyUI directory:",
    "Python 路径:": "Python path:",
    "端口:": "Port:",
    "显存模式:": "VRAM mode:",
    "附加参数:": "Extra arguments:",
    "该目录下没有 main.py，不是有效的 ComfyUI 根目录。":
        "No main.py in that folder — not a valid ComfyUI root.",
    "请填写 Python 解释器路径。": "Please provide the Python interpreter path.",

    # ================= 安装向导 =================
    "正在安装环境": "Installing environment",
    "准备中…": "Preparing…",
    "跳过此步 ▶": "Skip this step ▶",
    "选择本地压缩包…": "Pick local zip…",
    "已手动下载 ComfyUI 源码 zip？选中它就不再联网下载":
        "Already downloaded the ComfyUI source zip? Pick it and skip the network",
    "修复模式：检测 → 补装 → 复验（自动连跑）…":
        "Repair mode: detect → install → re-verify (runs automatically)…",
    "全新安装（空目录）：自动执行全部步骤…":
        "Fresh install (empty folder): running all steps…",
    "执行完成，正在复验…": "Done, re-verifying…",
    "全部步骤完成 —— 正在进行最终验证…": "All steps done — running final verification…",
    "全部步骤完成，最终验证通过 ✅": "All steps done, final verification passed ✅",
    "一键安装 ComfyUI 环境": "One-click ComfyUI environment setup",
    "选择安装位置": "Choose install location",
    "安装到:": "Install to:",
    "不填则使用安装目录名": "Empty = use the install folder name",
    "仍要添加（跳过修复，稍后到主界面手动处理）":
        "Add anyway (skip repair, handle it later in the main UI)",
    "检测到:": "Detected:",
    "➕ 选择新增 Python 解释器…（如其他实例的 python_embeded）":
        "➕ Add another Python interpreter… (e.g. another instance's python_embeded)",
    "Python 环境:": "Python environment:",
    "留空 = 自动选择（共享便携 Python）；也可浏览选择已有 python.exe":
        "Empty = auto (shared portable Python); or browse for an existing python.exe",
    "[共享 Python]": "[shared Python]",
    "解释器路径:": "Interpreter path:",
    "留空直连；GitHub 下载慢可填 https://ghproxy.net/ 等":
        "Empty = direct; if GitHub is slow use https://ghproxy.net/ etc.",
    "自动安装 PyTorch（按显卡自动选 CUDA / ROCm / CPU 版，约 1.5~2.5GB）":
        "Install PyTorch automatically (CUDA/ROCm/CPU picked by GPU, ~1.5–2.5GB)",
    "正在扫描，请稍候…": "Scanning, please wait…",
    "🔗 已选择跳过修复：点「仍要添加」直接注册（之后到主界面「依赖管理」再补）":
        "🔗 Repair skipped: click “Add anyway” to register (fix deps later in Dependencies)",
    "🔗 该实例缺依赖：点「下一步：修复」自动补装后再验证":
        "🔗 Missing dependencies: click “Next: Repair” to install and re-verify",
    "重新安装": "Reinstall",
    "最终验证执行失败": "Final verification failed to run",
    "🔄 重新验证": "🔄 Re-verify",
    "最终验证未通过": "Final verification did not pass",
    "[共享] 使用 ComfyHub 共享便携 Python（已安装，实例共用）":
        "[shared] Use ComfyHub's shared portable Python (installed, shared by instances)",
    "[共享] 重新安装便携 Python（覆盖共享版本，可改安装路径）":
        "[shared] Reinstall portable Python (overwrites the shared copy, path can change)",
    "[共享] 自动安装便携 Python（推荐，不污染系统）":
        "[shared] Install portable Python automatically (recommended, no system pollution)",
    "➕ 新建新实例…": "➕ New instance…",
    "🔗 添加已有实例（验证通过，点「完成」直接注册，不会下载任何东西）":
        "🔗 Add existing instance (verified — click Finish to register, nothing is downloaded)",
    "🔗 该实例缺少 Python 环境：点「下一步：修复」自动补装":
        "🔗 No Python environment: click “Next: Repair” to install it",
    "✅ 安装完成！点击“完成”自动添加为实例。":
        "✅ Install complete! Click “Finish” to register it as an instance.",
    "📦 安装": "📦 Install",
    "📦 全新安装（将在下方选定位置创建环境）":
        "📦 Fresh install (creates the environment at the location below)",
    "请选择实例:": "Choose an instance:",
    "✅ 修复完成——正在返回并重新验证实例…":
        "✅ Repair done — returning and re-verifying the instance…",
    "🔧 强制重装": "🔧 Force reinstall",
    "⬆ 更新": "⬆ Update",
    "跳过（保留现状）▶": "Skip (keep as is) ▶",
    "🔄 重试": "🔄 Retry",

    # ================= 模型市场（文件行） =================
    "文件行「⬇ 下载」走直链直传（国内网络可能超时，失败可点「🔗 复制」拿直链用工具下载）；下方自动检索 HF 镜像社区同步仓库兜底：":
        "“⬇ Download” streams over the direct link (may time out in China; if it fails, "
        "use “🔗 Copy” with an external downloader). HF mirror repos are searched below as a fallback:",
    "CivitAI 原始文件（⬇ 直链下载 / 🔗 复制直链）":
        "CivitAI original files (⬇ direct download / 🔗 copy link)",
    "HF 镜像同名同步仓库（可下载）": "Same-name synced repos on HF mirrors (downloadable)",
    "正在搜索 HF 镜像…": "Searching HF mirrors…",

    # ================= 环境检测说明 =================
    "检测 Git，插件安装/更新的基础设施": "Checks Git — required for plugin install/update",
    "管理当前实例的 Python 运行环境": "Manages the Python runtime of the current instance",
    "深度学习框架的版本检测": "Deep-learning framework version check",
    "PyTorch CUDA": "PyTorch CUDA",
    "PyTorch ROCm": "PyTorch ROCm",
    "PyTorch 加速": "PyTorch acceleration",
    "检测 CUDA 是否可用 GPU 加速": "Checks whether CUDA GPU acceleration is available",
    "检测 ROCm（HIP）是否可用 GPU 加速":
        "Checks whether ROCm (HIP) GPU acceleration is available",
    "检测 PyTorch 是否可用 GPU 加速": "Checks whether PyTorch can use GPU acceleration",
    "显卡": "GPU",
    "检测显卡型号与显存": "Checks GPU model and VRAM",
    "显卡驱动": "GPU driver",
    "检测驱动版本，判断支持的 CUDA 上限":
        "Checks the driver version to infer the max supported CUDA",
    "检测驱动与 ROCm 状态，判断可用的加速后端":
        "Checks the driver and ROCm state to pick the available backend",
    "检测驱动版本，判断可用的加速后端":
        "Checks the driver version to pick the available backend",
    "处理器 (CPU)": "CPU",
    "处理器型号": "CPU model",

    # ================= ComfyUI 实例设置项 =================
    "内核版本管理": "Kernel version management",
    "一键更新到最新稳定版，或按版本回滚（切换后自动安装配套依赖）":
        "One-click update to the latest stable, or roll back to a tag (dependencies install automatically)",
    "实例名称": "Instance name",
    "实例显示名称": "Display name of the instance",
    "根目录": "Root folder",
    "包含 main.py 的 ComfyUI 目录": "ComfyUI folder containing main.py",
    "模型目录": "Models folder",
    "ComfyUI 的模型根目录；其他盘的模型用 extra_model_paths.yaml 挂载":
        "ComfyUI's model root; models on other drives go in extra_model_paths.yaml",
    # ---- 实例级挂载模型目录（2026-11-08）----
    "ComfyUI 的模型根目录（留空跟随 <根目录>/models）；"
    "其他盘的模型库用下面的开关单独挂载，按标准类别子目录自动映射":
        "ComfyUI's model root (empty = follow <root>/models); model libraries on "
        "other drives can be mounted separately with the switch below "
        "(standard subfolders are mapped automatically)",
    "启用挂载模型目录": "Mount model folder",
    "选择目录": "Pick folder",
    "未选择：开启开关后可选一个外部模型根目录":
        "Not selected — enable the switch, then pick an external model root",
    "请点右侧「选择目录」挑一个外部模型根目录":
        "Click \"Pick folder\" on the right to choose an external model root",
    "Python 路径": "Python path",
    "实例配套的解释器（建议用独立 venv）":
        "Interpreter for this instance (a dedicated venv is recommended)",
    "启动端口": "Launch port",
    "用于访问 ComfyUI 的 HTTP 端口（默认 8188）":
        "HTTP port for ComfyUI (default 8188)",
    "生成引擎": "Compute engine",
    "选择参与计算的硬件引擎：CUDA（NVIDIA 加速）/ DML（DirectML，AMD/Intel 可用）/ CPU（仅调试）":
        "Pick the compute backend: CUDA (NVIDIA) / DML (DirectML for AMD/Intel) / CPU (debug only)",
    "CPU/显存优化": "CPU/VRAM optimization",
    "按显存大小选择优化级别（低配选低显存）":
        "Optimization level by VRAM size (pick low VRAM on small cards)",
    "Cross Attention 优化": "Cross-attention optimization",
    "注意力算法：优先 xFormers（需环境已装），未装回落 SDP；Sage 需装 sageattention；省显存选 Quad":
        "Attention backend: xFormers if installed, else SDP; Sage needs sageattention; "
        "choose Quad to save VRAM",
    "采样预览": "Live preview",
    "出图过程中的实时预览画质（自动=ComfyUI 自己选；TAESD 更清晰但略耗性能）":
        "Preview quality while sampling (Auto = ComfyUI decides; TAESD is sharper but slower)",
    "计算精度": "Precision",
    "平衡性能与显存占用，缓解精度带来的黑图问题":
        "Balances speed and VRAM use; helps avoid black images caused by precision issues",
    "快速模式（激进提速）": "Fast mode (aggressive speed-up)",
    "启用 PyTorch 加速技巧，以一定质量代价换速度（新显卡提速明显，老卡慎用）":
        "Enables PyTorch speed tricks at some quality cost (great on new GPUs, risky on old ones)",
    "禁用智能显存（共享显存）": "Disable smart VRAM (shared memory)",
    "显存紧张/爆显存时开启，稍降速度换稳定（关闭可避免内存弥补导致的性能降级）":
        "Enable when VRAM is tight or OOM occurs — slightly slower but stable "
        "(disable to avoid slowdown from shared memory fallback)",
    "CPU 运行 VAE": "Run VAE on CPU",
    "显著降低峰值显存消耗，但会降低整体速度":
        "Greatly lowers peak VRAM use, but slows everything down",
    "稳定计算": "Deterministic",
    "使用速度较慢的确定性算法，保证结果可复现（可能无法让图像在所有情况下一致）":
        "Uses slower deterministic algorithms for reproducibility "
        "(images may still not be identical in every case)",
    "Channels-Last 优化": "Channels-Last",
    "改用 channels_last 内存格式，部分场景有推理提速（对性能影响未知）":
        "Uses the channels_last memory format; may speed up some cases (impact varies)",
    "CUDA 内存分配方案": "CUDA allocator",
    "更换底层 CUDA 内存分配器（内置异步分配器需 CUDA 11.4+）":
        "Switches the CUDA memory allocator (the built-in async one needs CUDA 11.4+)",
    "多用户模式": "Multi-user mode",
    "允许多个用户同时使用一个实例（每人独立存储空间）":
        "Let several users share one instance (separate storage per user)",
    "局域网访问": "LAN access",
    "允许同一局域网其他设备（手机/平板）打开 ComfyUI":
        "Let other devices on the LAN (phone/tablet) open ComfyUI",
    "允许同一局域网其他设备（手机/平板）打开 ComfyUI；该选项在实例启动时生效，实例运行中修改后需重启实例才能生效。":
        "Let other devices on the LAN (phone/tablet) open ComfyUI; this option "
        "takes effect when the instance starts — changes made while it runs "
        "require a restart",
    "Huggingface 离线模式": "Hugging Face offline mode",
    "关闭从 Huggingface 联网加载模型，启用后无法在线下载本地缺失的模型":
        "Disables online model loading from Hugging Face; missing models can't be downloaded while on",
    "自动打开": "Auto open",
    "启动成功后自动用浏览器打开 ComfyUI 界面":
        "Open the ComfyUI UI in the browser once it starts",
    "启动参数": "Launch arguments",
    "附加的命令行参数（空格分隔的高阶用法）":
        "Extra command-line arguments (space separated, advanced)",

    # ================= 工作台目录卡 =================
    "🗂️  根目录": "🗂️  Root",
    "实例根目录": "Instance root folder",
    "🧠  模型 models": "🧠  Models",
    "🧩  插件 custom_nodes": "🧩  Plugins (custom_nodes)",
    "📥  输入 input": "📥  Input",
    "📤  输出 output": "📤  Output",
    "🧬  工作流 workflows": "🧬  Workflows",

    # ================= 模型市场筛选 =================
    "本地": "Local",
    "HF 镜像": "HF mirror",
    "HF 官方": "HF official",
    "全部": "All",
    "搜索 HuggingFace 国内镜像：sdxl / flux lora / vae…（回车）":
        "Search the HuggingFace mirror: sdxl / flux lora / vae… (Enter)",

    # ================= 表格表头 =================
    "模式名": "Profile",
    "内核": "Kernel",
    "依赖": "Deps",
    "端口": "Port",
    "插件": "Plugins",
    "占用MB": "MB used",
    "状态": "Status",
    "条目": "Item",
    "来源/仓库": "Source/Repo",
    "操作": "Actions",
    "依赖名": "Package",
    "版本号": "Version",
    "类型": "Type",
    "事件": "Event",
    "名称（时间_备注）": "Name (time_note)",
    "选中上方条目查看环境详情（内核/插件/工作流/模型哈希）":
        "Select an entry above for details (kernel/plugins/workflows/model hashes)",
    "下载量": "Downloads",
    "作者": "Author",
    "说明": "Description",
    "插件名": "Plugin",
    "Git 地址": "Git URL",
    "分支": "Branch",

    # ================= 长说明 =================
    "便携 Python / MinGit / PyTorch 的安装位置，留空用默认。修改后旧目录原样保留（不会自动搬迁），下次装机/修复生效。⚠️ 自定义路径不在卸载器清理范围，删该目录即卸载工具。":
        "Where portable Python / MinGit / PyTorch are installed; leave empty for the default. "
        "The old folder is kept after changing (nothing is moved) and the new path applies on the "
        "next install/repair. ⚠️ Custom paths are not cleaned by the uninstaller — deleting that "
        "folder uninstalls the tools.",
    "用于「未识别节点 / 无直链模型」的疑难推断，结果标『🤖 待验证』需人工确认后再用。国内推荐 DeepSeek / 智谱 / 通义（均为 OpenAI 兼容接口）。不配置则完全走本地确定性识别，不影响其他功能。":
        "Used for tricky cases (unknown nodes / models without direct links); results are marked "
        "“🤖 unverified” and need manual confirmation. DeepSeek / Zhipu / Tongyi are recommended "
        "in China (all OpenAI-compatible). Leave empty to rely purely on local deterministic "
        "detection — other features are unaffected.",
    # 关于框：版本号由代码拼在前面，这里只翻下半段（升版本不会失配）
    "PySide6 轻量 ComfyUI 多实例管理器（46MB 便携包）\n\nPython 3.13 · PySide6 · MIT":
        "PySide6 lightweight ComfyUI multi-instance manager (46MB portable build)\n\n"
        "Python 3.13 · PySide6 · MIT",
    "Gitee 仓库": "Gitee repository",
    "GitHub 仓库": "GitHub repository",
    # 更新横幅（0.8.11 漏词表，2026-11-05 补）
    "立即更新": "Update now",
    "跳过此版本": "Skip this version",
    # ---------- 延迟更新提醒（2026-11-12）----------
    "每小时检查一次更新": "Check for updates every hour",
    "启动满 1 小时后，每隔 1 小时自动查一次更新；检测到新版本就弹窗提醒。\n"
    "弹窗里可选「延后提醒」（1 小时 / 4 小时 / 1 天 / 3 天 / 1 周，到点立刻再弹）"
    "或「不再提醒」——选不再提醒只在本次运行内静音，下次启动还会提示。\n"
    "这项依赖上面的「启动时自动检查」：总开关关掉，这里也一并停用。":
        "After the first hour, check for updates once every hour; a new version "
        "triggers a reminder dialog.\nThere you can snooze (1 hour / 4 hours / "
        "1 day / 3 days / 1 week — it pops again the moment the delay ends) or "
        "choose \"Don't remind me\" — that only mutes it for the current run, it "
        "comes back on next launch.\nThis depends on \"Check on startup\" above: "
        "turn the master switch off and this stops too.",
    "已随「启动时自动检查」一并停用（重新勾选上面的总开关即可恢复）":
        "Disabled together with \"Check on startup\" (re-tick the master switch "
        "above to restore).",
    "发现新版本": "New version found",
    "有新版本可用": "A new version is available",
    "现在更新会关闭正在运行的实例。延后到点会立刻再提醒一次；"
    "选「不再提醒」只在本次运行内静音，下次启动还会提示。":
        "Updating now will close the running instance. A snooze pops up again the "
        "moment it expires; \"Don't remind me\" only mutes it for this run — it "
        "comes back on next launch.",
    "现在更新会关闭正在运行的实例；也可以稍后提醒或跳过这个版本。":
        "Updating now closes running instances. You can also snooze the reminder "
        "or skip this version.",
    "延后提醒": "Remind me later",
    "不再提醒此版本": "Don't remind me for this version",
    "1 小时": "1 hour",
    "4 小时": "4 hours",
    "1 天": "1 day",
    "3 天": "3 days",
    "1 周": "1 week",
    "已延后提醒": "Reminder snoozed",
    "已清除「跳过版本」，下次检查会重新提示。":
        "\"Skip version\" cleared — the next check will prompt again.",
    "更新 ComfyHub": "Update ComfyHub",
    "正在取消…": "Cancelling…",
    "更新失败": "Update failed",
    "未知错误": "Unknown error",
    "新版本已就绪": "New version ready",
    "程序即将关闭，更新脚本会自动覆盖文件并重新启动。":
        "The app will close shortly; the update script will replace files and relaunch it.",
    "安装程序已启动": "Installer launched",
    "ComfyHub 即将关闭，安装完成后会自动重新打开。":
        "ComfyHub will close now and reopen automatically after installation.",
    "即将重启完成更新": "Restarting to finish the update",
    "（该版本没有填写说明）": "(No release notes for this version)",
    "便携": "Portable",

    # ================= 首页系统卡拼装词 =================
    "内存": "Memory",
    "处理器": "CPU",
    "F 盘空间": "Disk F:",
    "盘空间": "disk",          # 2026-11-10 磁盘卡动态盘符：f"{drive} {T('盘空间')}"
    "显存": "VRAM",            # 2026-11-10 显卡卡副标题拆词：f"{T('显存')} x / y GB · ..."
    "占用": "Used",
    "使用率": "Usage",         # 2026-11-22 显卡卡百分比改 GPU 使用率：f"... · {T('使用率')} x%"
    "核": "c",
    "线程": "t",
    "驱动": "Driver",
    "推荐": "recommended",
    "显存未知": "VRAM unknown",
    "未检测到": "not detected",
    "可用": "free",
    "共": "of",

    # ================= 0.8.11 存量补译（2026-11-05，i18n 静态扫描查出 20 条）=================
    "上下文:": "Context:",
    "思考强度:": "Thinking effort:",
    "最大输出:": "Max output:",
    "单次回复的最大 token。开思考时要给足，否则正文会被思考过程挤空":
        "Max tokens per reply. Leave enough headroom when thinking is on, "
        "otherwise the visible answer gets squeezed out.",
    "带多少历史消息进上下文。越多越慢也越贵，但多轮对话更连贯":
        "How many past messages go into the context. More = slower and pricier, "
        "but follow-ups stay coherent.",
    "两种方式二选一即可。配置写好后到 AI 客户端里重新加载/信任连接器才生效。":
        "Pick either method — no need for both. After saving, reload/trust the "
        "connector in your AI client for it to take effect.",
    "外部 Agent 接入（MCP）": "External agent access (MCP)",
    "方式二：comfyui-mcp（需已装 node 与 comfyui-mcp 包）——\n把路径改成实际安装位置后加入 mcp.json：":
        "Option 2: comfyui-mcp (requires node and the comfyui-mcp package) —\n"
        "point the paths at your actual install location, then add to mcp.json:",
    "生成 MCP 配置片段，让 WorkBuddy / Claude 等外部 AI 客户端通过 MCP 协议操作 ComfyHub 管理的实例":
        "Generate an MCP config snippet so external AI clients (WorkBuddy / Claude, etc.) "
        "can drive ComfyHub-managed instances over the MCP protocol",
    "检查更新": "Check for updates",
    "启动时自动检查": "Check on startup",
    "清除「跳过版本」": "Clear skipped version",
    "加载更多": "Load more",
    "复制": "Copy",
    "重跑": "Re-run",
    "耗时": "took",
    "未选择实例": "No instance selected",
    "移除这个附件": "Remove this attachment",
    "点右下 ✕ 或直接点这张卡片即可移除附件":
        "Click the ✕ at the lower right, or click the card itself, to remove the attachment",
    "问点什么…（回车发送，Shift+回车换行；可直接粘贴图片或工作流 JSON）":
        "Ask anything… (Enter sends, Shift+Enter adds a line; paste images or workflow JSON directly)",
    "思考中… 0.0s": "Thinking… 0.0s",

    # ================= 其余表头 =================
    "版本": "Version",
    "更新时间": "Updated",
    "版本 ID": "Version ID",
    "路径": "Path",
    "基座标志": "Base flag",
    "名称": "Name",
    "大小": "Size",
    "时间": "Time",
    "备注": "Note",
    "状态/备注": "Status/Note",
    "路径/说明": "Path/Note",
    "ComfyUI 目录": "ComfyUI folder",

    # ================= 杂项 =================
    '启用': 'Enabled',
    '更新': 'Update',
    '打开': 'Open',
    '类别': 'Category',
    '来源': 'Source',
    '内置': 'Built-in',
    '外部挂载': 'External',
    '实例内置': 'Instance',
    '实例内的 models 目录 + 外部挂载的模型库都显示':
        'Show both the instance models folder and mounted model libraries',
    '只看当前实例自己的模型目录': 'Only show the current instance models folder',
    '只看 extra_model_paths.yaml / 共享外挂库挂进来的目录':
        'Only show folders mounted via extra_model_paths.yaml or the shared library',
    # ---- 共享外挂模型库（2026-11-08）----
    '共享外挂模型库（可选）': 'Shared external model library (optional)',
    '共享外挂模型库': 'Shared external model library',
    '📚 共享外挂库': '📚 Shared library',
    '启用共享外挂库': 'Enable shared library',
    '开启后启动任意实例都会带上这张挂载表':
        'When on, every instance launches with this mount table',
    '挂载根目录': 'Mounted root',
    '目录下的标准子目录会自动映射进来，不用手写映射表':
        'Standard subfolders under it are mapped automatically - no mapping table to write',
    '保存共享库设置': 'Save shared library settings',
    '启用：所有实例共用同一个外部模型库':
        'Enable: all instances share one external model library',
    '挂载根目录:': 'Mounted root:',
    '如 D:\\ComfyUI-Models（标准子目录 checkpoints / loras / vae / unet …）':
        'e.g. D:\\ComfyUI-Models (standard subfolders checkpoints / loras / vae / unet ...)',
    '开启后，启动任意实例都会把该目录传给 ComfyUI（--extra-model-paths-config），'
    '不用给每个实例单独写 yaml。目录下的标准子目录自动映射；实例自己的 '
    'extra_model_paths.yaml 仍照旧生效，两者叠加。':
        'When enabled, this folder is passed to ComfyUI on every launch '
        '(--extra-model-paths-config), so you do not need a yaml per instance. '
        'Standard subfolders are mapped automatically; each instance\'s own '
        'extra_model_paths.yaml still applies on top.',
    '未启用（各实例仍按自己的 extra_model_paths.yaml 走）':
        'Disabled (each instance uses its own extra_model_paths.yaml)',
    '已启用，但还没选挂载根目录 —— 保存会被拦下':
        'Enabled, but no root selected yet - saving will be blocked',
    '目录不存在：': 'Folder not found: ',
    '已启用 · 将映射': 'Enabled - mapping',
    '个类别子目录：': 'category folders:',
    '（该目录下没有标准子目录，映射为空）':
        '(no standard subfolders found, nothing will be mapped)',
    '文件数': 'Files',
    '总体积': 'Total size',
    '实例': 'Instance',
    # 日志图例（整段 HTML 做键，避免拆散样式）
    "<span style='color:#e8635a;'>■ 错误</span>&nbsp;&nbsp;<span style='color:#e8a33d;'>■ 警告</span>&nbsp;&nbsp;<span style='color:#7fa8d9;'>■ 信息</span>&nbsp;&nbsp;<span style='color:#4cd47c;'>■ 成功/出图</span>&nbsp;&nbsp;<span style='color:#e8871e;'>■ ComfyHub</span>": "<span style='color:#e8635a;'>■ Error</span>&nbsp;&nbsp;<span style='color:#e8a33d;'>■ Warning</span>&nbsp;&nbsp;<span style='color:#7fa8d9;'>■ Info</span>&nbsp;&nbsp;<span style='color:#4cd47c;'>■ Success/Image</span>&nbsp;&nbsp;<span style='color:#e8871e;'>■ ComfyHub</span>",

    # ================= 实例前缀拼装 =================
    "（未选择）": "(none selected)",
    "检测完成": "check finished",

    # ================= 反馈与诊断（2026-11-06 方案A）=================
    "反馈与诊断…": "Feedback & diagnostics…",
    "反馈与诊断": "Feedback & diagnostics",

    # ---- 导出日志包（2026-12-02）----
    "导出日志包…": "Export log bundle…",
    "导出日志包": "Export log bundle",
    "正在收集日志…（日志较多时要几秒）": "Collecting logs… (a few seconds for large logs)",
    "日志包已导出": "Log bundle exported",
    "打开所在文件夹": "Open containing folder",
    "导出失败": "Export failed",
    "导出日志": "Export logs",
    # ---- AMD 加速失败后的降级出路（2026-12-07）----
    "继续（先用 CPU）▶": "Continue (CPU for now) \u25b6",
    "🔄 再试一次": "🔄 Try again",
    "再试一次": "Try again",
    "已装 CPU 版（加速未启用）": "CPU build installed (acceleration off)",
    "按同样的设置重跑这次修复（已下载的部分会续传）":
        "Re-run this repair with the same settings (downloaded parts resume)",
    "准备重试…": "Preparing retry\u2026",
    # ---- 失败现场弹窗（2026-12-07）----
    "安装失败": "Install failed",
    "环境修复没有完成。": "The environment repair did not finish.",
    "ComfyUI 环境没有装完。": "The ComfyUI environment was not fully installed.",
    "没有拿到可添加的实例信息（安装结果为空）。":
        "No usable instance info was produced (the install result is empty).",
    "可以点「< 上一步」重试；反复失败请把日志包发给我。":
        "Click \u201c< Back\u201d to retry; if it keeps failing, send me the log bundle.",
    "可以点「< 上一步」改安装位置后重试；反复失败请把日志包发给我。":
        "Click \u201c< Back\u201d to change the install location and retry; "
        "if it keeps failing, send me the log bundle.",
    "这就是「装完了点完成没反应」那种情况；导出的日志包能看出安装流程停在哪一步。":
        "This is the \u201cinstall finished but Finish does nothing\u201d case; "
        "the log bundle shows where the install flow stopped.",
    "导出日志包会把这次的完整过程（安装日志、ComfyUI 输出、"
    "环境与组件状态）打包，比截图有用得多；内容已脱敏，"
    "由你自己决定发给谁。":
        "The log bundle packs this run\u2019s full history (install log, ComfyUI "
        "output, environment and component status) \u2014 far more useful than a "
        "screenshot. It is anonymized; you decide who to send it to.",
    "把这次安装的完整过程打包（已脱敏），装不上时发给我":
        "Bundle this install run (anonymized); send it if the install fails",
    "把这次修复的完整过程打包（已脱敏），修不好时发给我":
        "Bundle this repair run (anonymized); send it if the repair fails",
    "打包本次的完整日志与状态（已脱敏），出问题时发给我":
        "Bundle this run\u2019s full logs and status (anonymized); send it if "
        "something goes wrong",
    "复制详情": "Copy details",
    "诊断文本在本机生成并已脱敏（路径与密钥已隐藏，不含机器名/IP）。\n"
    "可直接编辑，然后复制或保存发给开发者；不会自动上传任何内容。":
        "This report is generated locally and sanitized (paths & secrets hidden, "
        "no hostname/IP).\nEdit freely, then copy or save and send it to the "
        "developer yourself. Nothing is uploaded automatically.",
    "重新生成": "Regenerate",
    "复制到剪贴板": "Copy to clipboard",
    "保存为文件…": "Save as file…",
    "提交到 Gitee Issues": "Open Gitee Issues",
    "已复制到剪贴板，可直接粘贴到 Issues / 群聊 / 邮件":
        "Copied. Paste it into Issues / group chat / email",
    "已复制诊断文本，请在打开的页面粘贴（Ctrl+V）并提交":
        "Report copied. Paste (Ctrl+V) into the opened page and submit",
    "保存诊断文件": "Save diagnostics file",
    "保存失败": "Save failed",

    # ---- 匿名提交（2026-11-06 云函数中转）----
    "诊断文本在本机生成并已脱敏（路径与密钥已隐藏，不含机器名/IP）。\n"
    "可直接编辑；只有点「匿名提交」才会发送，其余操作都不联网。":
        "This report is generated locally and sanitized (paths & secrets hidden, "
        "no hostname/IP).\nEdit freely — it is sent only when you click Submit; "
        "nothing else goes online.",
    "邮箱 / QQ（选填，方便回访，可留空完全匿名）":
        "Email / QQ (optional, for follow-up; leave blank to stay anonymous)",
    "匿名提交": "Submit anonymously",
    "直接发送给开发者，无需登录；失败会自动保存到文件":
        "Send straight to the developer, no login needed. On failure it is saved to a file.",
    "内容太短，请补充问题描述后再提交":
        "Too short — please describe the problem before submitting",
    "提交中…": "Submitting…",
    "已提交，感谢反馈！开发者会尽快查看":
        "Submitted. Thanks! The developer will take a look soon",
    "未配置提交地址": "No submit endpoint configured",
    "问题描述 / 建议": "What happened / your suggestion",
    "请描述遇到的问题、期望的功能，或任何建议（至少 6 个字）…\n"
    "例如：启动实例后界面一直显示“未运行”，要手动刷新才正常。":
        "Describe the problem, a feature you want, or any suggestion (6+ characters)…\n"
        "e.g. after starting the instance the UI still says \"not running\" until I refresh.",
    "诊断信息（自动生成，已脱敏，可编辑）":
        "Diagnostics (auto-generated, sanitized, editable)",
    "请先填写问题描述或建议（至少 6 个字）":
        "Please describe the problem first (at least 6 characters)",

    # ---- 图片预览（2026-11-06）----
    "图片预览": "Image preview",
    "点击查看大图": "Click to view full size",

    # ---- AI 多会话（2026-11-06）----
    "＋ 新建": "+ New",
    "重命名": "Rename",
    "删除": "Delete",
    "（新对话）": "(new chat)",
    "选择历史对话；切换后当前对话会自动保存":
        "Pick a past conversation; the current one is saved automatically",
    "开一个新对话（当前对话自动保存）": "Start a new chat (current one is saved)",
    "给当前对话改个名字": "Rename this conversation",
    "删除当前对话": "Delete this conversation",
    "重命名对话": "Rename conversation",
    "对话名称：": "Conversation name:",
    "删除对话": "Delete conversation",
    "删除当前对话？此操作不可恢复。":
        "Delete this conversation? This cannot be undone.",

    # ---- 会话工作台设定（2026-11-11）----
    "会话设定": "Session setup",
    "用途": "Purpose",
    "实例": "Instance",
    "模型": "Model",
    "以此工作台新建": "New chat with this setup",
    "跟随当前实例": "Follow current instance",
    "不绑定（让 AI 自己找）": "Unbound (let the AI pick)",
    "本对话启用的技能：": "Skills enabled for this chat:",

    # ---- 上下文压缩（2026-11-06）----
    "关闭（只保留最近几条）": "Off (keep only recent messages)",
    "轻度（24 条触发，保留 14 条）": "Light (trigger 24, keep 14)",
    "中度（16 条触发，保留 9 条，推荐）": "Medium (trigger 16, keep 9) — recommended",
    "激进（10 条触发，保留 5 条）": "Aggressive (trigger 10, keep 5)",
    "上下文压缩:": "Context compression:",
    "对话变长时自动把较早内容压成摘要，之后只带摘要+最近几条原文；"
    "档位越高保留的原文越少、省得越多":
        "When the chat grows long, older turns are summarized automatically and only "
        "the summary plus recent messages are sent. Higher levels keep less raw text "
        "and save more tokens.",

    # ---- 助手设定 / 直连（2026-11-06）----
    "助手设定:": "Assistant persona:",
    "直连（不经过系统代理）": "Direct connection (bypass system proxy)",
    "会作为系统提示词的「角色与偏好」插到最前面；为空则使用内置默认设定。"
    "操作纪律（不许编造路径、报错要如实转述等）始终生效，不会被这里覆盖":
        "Inserted at the top of the system prompt as role and preferences. Leave empty "
        "to use the built-in default. Safety rules (no invented paths, report errors "
        "verbatim) always stay in effect and cannot be overridden here.",
    "国内接口（DeepSeek/智谱/通义/MiMo 等）建议保持勾选。"
    "如果你的电脑开着全局代理且接口在境外，取消勾选改走代理":
        "Keep this checked for China-based APIs (DeepSeek / Zhipu / Qwen / MiMo). "
        "If a global proxy is running and the API is overseas, uncheck it to use the proxy.",
    "恢复默认": "Restore default",    "把助手设定改回出厂默认内容": "Reset the assistant persona to the factory default",
    "保存本页所有设置（快捷键 Ctrl+S 也可）":
        "Save all settings on this page (Ctrl+S also works)",    "这里的内容会作为系统提示词的开头（角色与偏好）。"
    "操作纪律（不许编造路径、报错要如实转述等）始终生效，不会被这里覆盖":
        "This text is prepended to the system prompt as role and preferences. Safety "
        "rules (no invented paths, report errors verbatim) always stay in effect.",
    "没有改动，无需保存": "No changes — nothing to save",
    "已取消，未保存任何修改": "Cancelled — nothing was saved",
    "确认无误再保存；点「取消」不会写入任何内容。":
        "Review the changes before saving; clicking Cancel writes nothing.",
    # ---- 环境检测「一键修复」（2026-11-08）----
    "修复": "Fix",
    "修复中…": "Fixing…",
    "后台运行": "Run in background",
    "修复进度": "Fix progress",
    "修复完成": "Fix complete",
    "修复失败": "Fix failed",
    "修复进行中": "Fixing…",
    "正在修复中，完成后会自动重新检测":
        "A fix is running; the check re-runs automatically when it finishes",
    "安装转到后台继续；环境检测页顶部的「修复进度」可随时再打开":
        "The install continues in the background; use Fix progress at the top of "
        "the Environment page to reopen it.",
    "全局 · 所有实例共用": "Global · shared by all instances",
    "已继承全局共享库：": "Inheriting shared library: ",
    "（原 models 目录仍会扫描，这里只挂本实例专用的）":
        " (the instance models folder is still scanned; this mount is instance-only)",
    "本实例的模型根目录（留空跟随 <根目录>/models）；下面的开关只挂本实例专用库，与「共享外挂库」叠加生效":
        "This instance's model root (leave empty to follow <root>/models). "
        "The switch below mounts an instance-only library and stacks with the shared library.",
    "关掉这个窗口不会中断安装；环境检测页顶部会出现「修复进度」，随时可再打开":
        "Closing this window won't stop the install; a Fix progress button stays "
        "on the Environment page so you can reopen it anytime.",
    "准备中…": "Preparing…",
    # ---- 工作流「依赖清单 / 日志」双栏标题（2026-11-08）----
    "依赖清单": "Dependencies",
    "扫描 / 安装日志": "Scan / install log",
    # ---- 工作台「快捷操作」四宫格（2026-11-08 新增）----
    "快捷操作": "Quick actions",
    "启动当前实例": "Start this instance",
    "一键拉起 ComfyUI": "Launch ComfyUI in one click",
    "打开输出目录": "Open output folder",
    "直达出图结果": "Jump to generated images",
    "查看运行日志": "View run log",
    "排错从这里开始": "Start troubleshooting here",
    "添加 ComfyUI": "Add ComfyUI",
    "已有目录或全新安装": "Use an existing folder or install fresh",
    "启动前检查未通过，已阻止启动": "Pre-launch check failed, start blocked",
    "去修复（推荐）": "Fix it (recommended)",
    "仍以 CPU 模式启动": "Start in CPU mode anyway",
    "阶段": "Stage",
    "准备": "Preparing",
    "清理旧包": "Removing old packages",
    "下载组件": "Downloading",
    "安装组件": "Installing",
    "安装中": "Installing",
    "执行中": "running",
    "已用": "elapsed",
    "解压写入，大包需 1~3 分钟": "unpacking and writing files — big packages take 1-3 min",
    "装后验证": "Verifying",
    "该实例的 Python 装的是 CPU 版 torch，无法使用显卡加速，ComfyUI 启动会直接崩溃（Torch not compiled with CUDA enabled）。\n点「去修复」到环境检测页一键重装 CUDA 版 torch（约 6GB 磁盘空间），或临时以 CPU 模式启动。":
        "This instance's Python has a CPU-only torch build, so GPU acceleration\n"
        "is unavailable and ComfyUI will crash at startup (Torch not compiled with\n"
        "CUDA enabled).\n"
        "Click \"Fix it\" to reinstall CUDA torch (~6GB disk space), or start in\n"
        "CPU mode for now.",
    "torch 是 CPU 版，但生成引擎设置为 CUDA：ComfyUI 启动会直接崩溃。\n点「去修复」到环境检测页重装对应版本的 torch，或在实例设置里把生成引擎改为 CPU。":
        "torch is a CPU-only build but the engine is set to CUDA: ComfyUI will\n"
        "crash at startup.\n"
        "Click \"Fix it\" to reinstall the proper torch build, or switch the\n"
        "generation engine to CPU in instance settings.",

    # ---------- AI 服务商预设（2026-11-12）----------
    "服务商:": "Provider:",
    "AI 服务商": "AI provider",
    "国内": "China",
    "国际": "International",
    "选预设会自动填好接口地址与候选模型；你的服务商不在列表里就选最下面「自定义」，手动填地址":
        "Picking a preset fills the endpoint and candidate models. If your provider "
        "is not listed, choose \"Custom\" at the bottom and type the endpoint.",
    "选「自定义」后可修改。预设地址来自各家官方文档，出问题请对照官网":
        "Editable after choosing \"Custom\". Preset endpoints come from each "
        "vendor's official docs.",
    "请先填写接口地址（选一个服务商，或选「自定义」后手填）。":
        "Fill the endpoint first (pick a provider, or choose \"Custom\" and type it).",
    "请先填写 API Key。": "Fill in the API Key first.",
    "测连通 + 拉该 Key 可用的模型清单，并自动选中一个":
        "Test connectivity, fetch the models this key can use, and select one.",
    # 服务商名
    "DeepSeek 官方": "DeepSeek (official)",
    "小米 MiMo": "Xiaomi MiMo",
    "阿里百炼（通义千问）": "Alibaba Bailian (Qwen)",
    "智谱 GLM": "Zhipu GLM",
    "月之暗面 Kimi": "Moonshot Kimi",
    "MiniMax": "MiniMax",
    "硅基流动 SiliconFlow": "SiliconFlow",
    "火山方舟（豆包）": "Volcano Ark (Doubao)",
    "腾讯混元 Hunyuan": "Tencent Hunyuan",
    "百度千帆（文心）": "Baidu Qianfan (ERNIE)",
    "讯飞星火 Spark": "iFlytek Spark",
    "阶跃星辰 StepFun": "StepFun",
    "百川智能 Baichuan": "Baichuan",
    "魔搭 ModelScope": "ModelScope",
    "OpenAI 官方": "OpenAI (official)",
    "Google Gemini": "Google Gemini",
    "Anthropic Claude": "Anthropic Claude",
    "xAI Grok": "xAI Grok",
    "Mistral AI": "Mistral AI",
    "Groq": "Groq",
    "Together AI": "Together AI",
    "OpenRouter": "OpenRouter",
    "DeepInfra": "DeepInfra",
    "Cerebras": "Cerebras",
    "NVIDIA NIM": "NVIDIA NIM",
    "HuggingFace Router": "HuggingFace Router",
    "Novita AI": "Novita AI",
    "Fireworks AI": "Fireworks AI",
    "Kimi 国际版": "Kimi (international)",
    "智谱 GLM 国际版（z.ai）": "Zhipu GLM (z.ai)",
    "通义国际版（DashScope Intl）": "Qwen (DashScope Intl)",
    "MiniMax 国际版": "MiniMax (international)",
    "硅基流动国际版": "SiliconFlow (international)",
    "自定义（手动填写）": "Custom (manual entry)",
    # 各服务商提示
    "platform.deepseek.com 申请 Key。对话模型无思考开关":
        "Get a key at platform.deepseek.com. Chat models have no thinking switch.",
    "platform.xiaomimimo.com 申请 Key。thinking.type 开关实测有效":
        "Get a key at platform.xiaomimimo.com. The thinking.type switch works.",
    "bailian.console.aliyun.com 申请 Key。按量付费用「兼容模式」地址；买了 Coding Plan / Token Plan 请选下面套餐组里的条目":
        "Get a key at bailian.console.aliyun.com. Compatible-mode endpoint is for "
        "pay-as-you-go; for a Coding Plan / Token Plan pick the plan entry below.",
    "bigmodel.cn 申请 Key。这是按量付费端点；买了 GLM Coding Plan 请选套餐组里的条目":
        "Get a key at bigmodel.cn. This is the pay-as-you-go endpoint; for a GLM "
        "Coding Plan pick the plan entry in the group below.",
    "platform.moonshot.cn 申请 Key（开放平台按量付费）。Kimi Code 会员请选套餐组里的「Kimi Code 会员」":
        "Get a key at platform.moonshot.cn (pay-as-you-go). For a Kimi Code "
        "membership pick \"Kimi Code membership\" in the plan group.",
    "platform.minimaxi.com 申请 Key（海外站 api.minimax.io，Key 不通用）。Token Plan 订阅 Key（sk-cp-…）与按量 Key（sk-api-…）共用这个 /v1 地址，别配到别家端点，否则 401":
        "Get a key at platform.minimaxi.com (overseas site api.minimax.io uses a "
        "different key). Token Plan keys (sk-cp-…) and pay-as-you-go keys "
        "(sk-api-…) share this /v1 base; a key sent to another vendor's endpoint "
        "returns 401.",
    "cloud.siliconflow.cn 申请 Key。模型名带「厂商/」前缀":
        "Get a key at cloud.siliconflow.cn. Model names carry a \"vendor/\" prefix.",
    "console.volcengine.com/ark 创建「推理接入点」后用其 ID 作模型名。买了方舟 Coding Plan 请选套餐组里的条目":
        "Create an inference endpoint at console.volcengine.com/ark and use its ID "
        "as the model name. For an Ark Coding Plan pick the plan entry below.",
    "console.cloud.tencent.com/hunyuan 开通后申请 Key（OpenAI 兼容模式）。腾讯云 Coding Plan 请选套餐组里的条目":
        "Enable Hunyuan at console.cloud.tencent.com and request a key "
        "(OpenAI-compatible mode). For a Tencent Cloud Coding Plan pick the plan "
        "entry below.",
    "console.bce.baidu.com/qianfan 申请 Key（v2 接口是 OpenAI 兼容的）":
        "Get a key at console.bce.baidu.com/qianfan (the v2 API is "
        "OpenAI-compatible).",
    "console.xfyun.cn 申请 APIPassword 当 Key；点「测试接口」自动拉模型清单":
        "Get an APIPassword at console.xfyun.cn and use it as the key; "
        "\"Test\" fetches the model list.",
    "platform.stepfun.com 申请 Key": "Get a key at platform.stepfun.com",
    "platform.baichuan-ai.com 申请 Key；点「测试接口」自动拉模型清单":
        "Get a key at platform.baichuan-ai.com; \"Test\" fetches the model list.",
    "modelscope.cn 绑定阿里云账号拿免费额度；模型名形如 Qwen/Qwen3-32B":
        "Bind an Alibaba Cloud account at modelscope.cn for free quota; "
        "model ids look like Qwen/Qwen3-32B.",
    "境外服务，需能直连或走代理（下方「直连」勾选要取消）":
        "Overseas service — needs direct access or a proxy "
        "(uncheck \"Direct\" below).",
    "aistudio.google.com 申请 Key。走 Gemini 的 OpenAI 兼容端点":
        "Get a key at aistudio.google.com. Uses Gemini's OpenAI-compatible endpoint.",
    "console.anthropic.com 申请 Key。走 OpenAI 兼容层，部分参数不生效":
        "Get a key at console.anthropic.com. Uses the OpenAI-compat layer; "
        "some parameters are ignored.",
    "console.x.ai 申请 Key。境外服务，需代理":
        "Get a key at console.x.ai. Overseas service — proxy required.",
    "console.mistral.ai 申请 Key。境外服务，需代理":
        "Get a key at console.mistral.ai. Overseas service — proxy required.",
    "console.groq.com 申请 Key。超快推理，模型多为开源件":
        "Get a key at console.groq.com. Very fast inference on open models.",
    "api.together.ai 申请 Key。开源模型托管，模型名带组织前缀":
        "Get a key at api.together.ai. Open-model hosting; ids carry an org prefix.",
    "openrouter.ai 一个 Key 通吃各家；模型名形如 openai/gpt-5.4":
        "One key for many labs at openrouter.ai; ids look like openai/gpt-5.4.",
    "deepinfra.com 申请 Key。开源模型按量计费":
        "Get a key at deepinfra.com. Pay-as-you-go open models.",
    "cloud.cerebras.ai 申请 Key；点「测试接口」自动拉模型清单":
        "Get a key at cloud.cerebras.ai; \"Test\" fetches the model list.",
    "build.nvidia.com 申请 Key，有免费额度":
        "Get a key at build.nvidia.com (free tier available).",
    "huggingface.co/settings/tokens 申请 Token；模型名形如 Qwen/Qwen3-32B":
        "Create a token at huggingface.co/settings/tokens; ids look like Qwen/Qwen3-32B.",
    "novita.ai 申请 Key；点「测试接口」自动拉模型清单":
        "Get a key at novita.ai; \"Test\" fetches the model list.",
    "fireworks.ai 申请 Key；模型名形如 accounts/fireworks/models/…":
        "Get a key at fireworks.ai; ids look like accounts/fireworks/models/…",
    "platform.moonshot.ai 申请 Key（与国内 platform.moonshot.cn 账号不通用）":
        "Get a key at platform.moonshot.ai (separate from the China site).",
    "z.ai 申请 Key（与国内 bigmodel.cn 账号不通用）":
        "Get a key at z.ai (separate from bigmodel.cn).",
    "新加坡站点，与国内百炼账号不通用。用「兼容模式」地址":
        "Singapore region — separate from mainland Bailian accounts. "
        "Use the compatible-mode endpoint.",
    "platform.minimax.io 申请 Key（与国内站账号不通用）":
        "Get a key at platform.minimax.io (separate from the China site).",
    "siliconflow.com 申请 Key（与国内 .cn 账号不通用）":
        "Get a key at siliconflow.com (separate from the .cn site).",
    "填任意 OpenAI 兼容端点：中转站、Azure（…/openai/v1 + 部署名）、自建 vLLM / Ollama":
        "Any OpenAI-compatible endpoint: relays, Azure (…/openai/v1 + deployment), "
        "self-hosted vLLM / Ollama.",
    # ================= 下载中心（2026-11-12 AI 触发下载）=================
    "AI 已加入下载队列": "AI queued a model download",
    "进度见模型库右上角 ⬇": "Progress: Models page → ⬇ at top right",
    # ================= AI 页右侧概要抽屉（2026-11-12）=================
    "对话概要": "Chat overview",
    "对话概要：简介 / 产物 / 技能（点击展开）":
        "Chat overview: brief / artifacts / skills (click to open)",
    "收起面板": "Collapse panel",
    "简介": "Brief",
    "产物": "Artifacts",
    "技能": "Skills",
    "用途": "Purpose",
    "消息": "Messages",
    "压缩摘要": "Compressed summary",
    "对话变长后会自动把早期内容压缩成摘要":
        "Long chats get their early turns compressed into a summary.",
    "这条对话还没有产物": "No artifacts in this chat yet",
    "生成的图 / 写出的工作流 / 下载的模型都会列在这里":
        "Generated images, written workflows and downloaded models show up here.",
    "所在文件夹": "Folder",
    "这条对话还没挂技能": "No skills attached to this chat",
    "点输入框旁「⚙ 会话设定」添加": "Add some via ⚙ Session next to the input box.",
    "选一个技能查看正文": "Pick a skill to read its prompt body.",
    "未设定": "Not set",
    "跟随当前实例": "Follows current instance",
    "未指定": "Not specified",
    "打不开：": "Cannot open: ",
    # ---- Coding / Token 套餐（2026-11-12）----
    "Token/编程套餐": "Token / Coding plans",
    "智谱 GLM · 编程套餐": "Zhipu GLM · Coding Plan",
    "智谱 GLM 国际 · 编程套餐": "Zhipu GLM Intl · Coding Plan",
    "Kimi Code 会员": "Kimi Code membership",
    "Kimi Code 会员 · 海外": "Kimi Code membership · overseas",
    "阿里百炼 · Coding Plan": "Alibaba Bailian · Coding Plan",
    "阿里百炼 · Coding Plan 国际": "Alibaba Bailian · Coding Plan Intl",
    "阿里百炼 · Token Plan": "Alibaba Bailian · Token Plan",
    "火山方舟 · Coding Plan": "Volcengine Ark · Coding Plan",
    "腾讯云 · Coding Plan": "Tencent Cloud · Coding Plan",
    "MiniMax · Token Plan": "MiniMax · Token Plan",
    "Token Plan 订阅 Key（sk-cp-…）在 platform.minimaxi.com 的 Token Plan 页建；与按量 Key 共用这个 /v1 地址，区别只是计费资源（先扣套餐额度，再走余额）。不是套餐用户选上面的「MiniMax」即可":
        "Create the Token Plan subscription key (sk-cp-…) on the Token Plan page at "
        "platform.minimaxi.com. It shares this /v1 base with pay-as-you-go keys — "
        "only the billing resource differs (plan quota first, then balance). If you "
        "are not on a plan, just pick the plain \"MiniMax\" entry above.",
    "bigmodel.cn 的 GLM Coding Plan 专属端点。套餐 Key 打按量端点会 401，按量 Key 打这里也会 401 —— 两个 Key 不能混用":
        "Dedicated GLM Coding Plan endpoint. A plan key against the pay-as-you-go "
        "endpoint (or vice versa) returns 401 — the two key types are not "
        "interchangeable.",
    "z.ai 订阅的 Coding Plan 专用端点（与国内 bigmodel.cn 套餐不通用）":
        "Coding Plan endpoint for z.ai subscriptions (not interchangeable with "
        "the mainland bigmodel.cn plan).",
    "Kimi Code 会员在 Kimi Code 控制台建 Key。会员 Key 只能配这个地址，打到开放平台 api.moonshot.cn 会 401":
        "Create the key in the Kimi Code console. A membership key only works here; "
        "against the open platform (api.moonshot.cn) it returns 401.",
    "海外会员端点（api.kimi.ai/coding/v1），与国内 api.kimi.com 账号不通用":
        "Overseas membership endpoint (api.kimi.ai/coding/v1); not interchangeable "
        "with mainland api.kimi.com accounts.",
    "百炼 Coding Plan 专属端点。注意不是按量付费的兼容模式地址":
        "Dedicated Bailian Coding Plan endpoint — not the pay-as-you-go "
        "compatible-mode address.",
    "新加坡地域的 Coding Plan 端点（coding-intl.dashscope…），与国内套餐不通用":
        "Coding Plan endpoint for the Singapore region (coding-intl.dashscope…), "
        "not interchangeable with the mainland plan.",
    "Token Plan 订阅（北京地域）端点；新加坡账号把域名换成 token-plan.ap-southeast-1.maas.aliyuncs.com。模型名可填 auto 或点「测试接口」拉清单":
        "Token Plan subscription endpoint (Beijing region); for Singapore replace "
        "the host with token-plan.ap-southeast-1.maas.aliyuncs.com. Model name can "
        "be \"auto\", or hit \"Test connection\" to fetch the real list.",
    "方舟 Coding Plan 端点（/api/coding/v3）。按量付费的是 /api/v3，两者 Key 不通用":
        "Ark Coding Plan endpoint (/api/coding/v3). Pay-as-you-go uses /api/v3; the "
        "keys are not interchangeable.",
    "腾讯云 LKEAP Coding Plan 端点（/coding/v3）；按量付费走 /v1，Key 不同":
        "Tencent Cloud LKEAP Coding Plan endpoint (/coding/v3); pay-as-you-go uses "
        "/v1 with a different key.",
    # ---- AI 报错人话化（2026-11-12）----
    "请求超时：网络慢，或者接口一直没响应。\n境外服务需要能走代理（把「直连」取消勾选）；国内接口一般勾上「直连」更快更稳。":
        "Request timed out: the network is slow or the endpoint isn't responding.\nOverseas services need a working proxy (uncheck \"Direct\"); mainland endpoints are usually faster and steadier with \"Direct\" enabled.",
    "证书校验失败：网络中间有拦截（公司网关 / 代理），换个网络或关掉代理再试。":
        "Certificate verification failed: something on the network is intercepting (corporate gateway / proxy). Try another network or disable the proxy.",
    "连接被重置：代理或网络中途断开，重试一次；反复出现请换网络或关闭代理。":
        "Connection was reset: the proxy or network dropped mid-request. Retry once; if it keeps happening, change network or disable the proxy.",
    "连不上服务器：{r}\n检查接口地址是否写错、网络能否访问该站点；境外服务请确认代理已开启。":
        "Cannot reach the server: {r}\nCheck the base URL and whether this site is reachable; for overseas services make sure the proxy is on.",
    "连接被拒绝：目标端口没开（{r}）。检查接口地址和端口。":
        "Connection refused: the target port is closed ({r}). Check the base URL and port.",
    "服务端原文：":
        "Server said: ",
    "服务端出错（{s}）：厂商侧故障，不是你的配置问题。稍后重试；持续出现就换个模型或联系厂商。":
        "Server error ({s}): vendor-side failure, not your configuration. Retry later; if it persists, switch models or contact the vendor.",
    # 5xx 特例：坏工具参数（2026-11-17，本机小模型生成坏 JSON 致 500）
    "服务端出错（{s}）：模型生成的工具参数不是合法 JSON，"
    "服务端解析失败。已按空参数继续；反复出现说明当前模型"
    "写 JSON 不稳，建议换一个模型或点「新对话」重新开始。":
        "Server error ({s}): the model generated tool-call arguments that "
        "are not valid JSON, so the server failed to parse them. The call "
        "continued with empty arguments; if this keeps happening the model "
        "is unreliable at writing JSON — switch models or start a new chat.",
    "请求失败（HTTP {s}）。":
        "Request failed (HTTP {s}).",
    "（当前接口可能不支持 function calling，请换支持工具调用的模型，如 deepseek-chat / glm-4.7 等）":
        "(This endpoint may not support function calling. Switch to a model with tool-calling support, e.g. deepseek-chat / glm-4.7.)",
    "认证失败（401）：API Key 无效，或与所选服务商/套餐对不上。\n常见原因：① Key 没复制完整；② 套餐 Key 与按量 Key 不能混用（Coding Plan / Token Plan 的 Key 打到按量端点必 401，反之亦然）；③ Key 已停用或欠费。\n到「系统设置 → AI 接入」核对条目后点「测试接口」验证一次。":
        "Authentication failed (401): the API key is invalid, or it doesn't match the selected provider/plan.\nCommon causes: (1) the key was copied incompletely; (2) plan keys and pay-as-you-go keys are not interchangeable (a Coding Plan / Token Plan key against the pay-as-you-go endpoint always returns 401, and vice versa); (3) the key is disabled or out of credit.\nCheck the provider entry under Settings → AI access, then hit \"Test connection\".",
    "拒绝访问（403）：这个 Key 没有该模型或套餐的权限。\n确认模型在当前套餐内、套餐没过期，或者换一个模型名再试。":
        "Access denied (403): this key has no permission for that model or plan.\nMake sure the model is in your plan and the plan hasn't expired, or try another model.",
    "地址不对（404）：接口地址或模型名不存在。\n套餐端点和按量端点是两个不同地址（如 GLM 的 /api/coding/paas/v4 与 /api/paas/v4），确认服务商条目没选错；模型名可点「测试接口」自动拉取。":
        "Wrong endpoint (404): the base URL or model name doesn't exist.\nPlan endpoints and pay-as-you-go endpoints are different addresses (e.g. GLM's /api/coding/paas/v4 vs /api/paas/v4) — check the provider entry; for the model name, hit \"Test connection\" to fetch the real list.",
    "请求被限流（429）：调用太频繁，或套餐额度 / 账户余额已用尽。\n稍等一会儿再试，或去厂商控制台看额度与频率限制。":
        "Rate limited (429): too many calls, or the plan quota / account balance is used up.\nWait a moment and retry, or check quota and rate limits in the vendor console.",
    "余额不足（402）：账户欠费或本期额度已用完，去厂商控制台充值/续订。":
        "Insufficient balance (402): the account is out of credit or this period's quota is used up. Top up or renew in the vendor console.",
    "请求被拒绝（400）：参数或模型名有问题。\n"
    "多数是模型名不存在，或该模型不支持工具调用（本助手需要 function calling）。"
    "到「系统设置 → AI 接入」核对模型名，或换一个支持工具调用的模型。":
        "Request rejected (400): bad parameter or model name.\n"
        "Usually the model doesn't exist, or it doesn't support tool "
        "calling (this assistant needs function calling). Check the model "
        "name under Settings → AI access, or switch to a model with "
        "tool-calling support.",
    # 400 特例：上下文超限（2026-11-17 用户截图 8243 > 8192）
    "上下文已满{num}：这一轮携带的历史对话与工具返回超过了模型的上下文窗口，"
    "不是模型名的问题。\n"
    "建议：① 点「新对话」重新开始；② 到「系统设置 → AI 接入」把"
    "「上下文压缩」调到 strong，或减少带入的上下文条数；"
    "③ 别让工具一次读入超大 JSON / 长日志——那最占窗口。":
        "Context full{num}: this turn's history plus tool outputs exceed "
        "the model's context window — this is not a model-name problem.\n"
        "Try: (1) start a new chat; (2) under Settings → AI access set "
        "\"Context compression\" to strong or reduce the number of context "
        "messages; (3) don't let tools read huge JSON / long logs — they "
        "eat the window fastest.",
    "已中断": "interrupted",
    # ---- 会话检索 + 环境画像（2026-11-13）----
    "搜索对话内容": "Search chats",
    "仅当前实例": "Current instance only",
    "只看绑定到当前实例的对话；没设过「实例」的对话仍然显示":
        "Show only chats bound to the current instance; chats without an "
        "instance setting still appear.",
    # ---- token 用量（2026-11-14）----
    "用量": "Usage",
    "输入": "In",
    "输出": "Out",
    "缓存命中": "cache hit",
    "服务商未返回用量，为估算值": "provider returned no usage; estimated",
    "估算": "est.",
    "本会话累计输入/输出 token（含缓存命中比例）":
        "Cumulative input/output tokens for this chat (with cache-hit ratio).",
    # ---- 技能收窄工具表（2026-11-14）----
    "工具收窄": "narrow tools",
    "勾选后本对话只保留该技能声明的工具，外加 get_health / ask_user / recall_history 三个基础能力；工具表更短，模型更不容易选错。":
        "When checked, this chat keeps only the tools declared by the skill plus "
        "get_health / ask_user / recall_history. A shorter tool list means fewer "
        "wrong tool picks.",
    "本技能的声明会收窄本对话的工具表": "This skill narrows the tool list for this chat",
    # ---- 小米 MiMo Token Plan（2026-11-14 实测套餐 Key 打按量端点 401 后补）----
    "小米 MiMo · Token Plan（中国）": "Xiaomi MiMo · Token Plan (China)",
    "小米 MiMo · Token Plan（新加坡）": "Xiaomi MiMo · Token Plan (Singapore)",
    "小米 MiMo · Token Plan（欧洲）": "Xiaomi MiMo · Token Plan (Europe)",
    "Token Plan 专属端点，Key 形如 tp-…（个人）/ ttp-…（团队）。按量付费 Key（sk-…）打这里会 401，反之亦然。区域要和控制台一致：中国 / 新加坡 / 欧洲各一个域名":
        "Dedicated Token Plan endpoint. Keys look like tp-… (individual) or ttp-… "
        "(team); a pay-as-you-go key (sk-…) returns 401 here, and vice versa. Match "
        "the region shown in your console: China / Singapore / Europe each have "
        "their own host.",
    "新加坡区域的 Token Plan 端点，与中国区 Key 不通用":
        "Token Plan endpoint for the Singapore region; not interchangeable with "
        "China-region keys.",
    "欧洲区域的 Token Plan 端点，与中国区 Key 不通用":
        "Token Plan endpoint for the Europe region; not interchangeable with "
        "China-region keys.",
    "platform.xiaomimimo.com 申请 Key。thinking.type 开关实测有效。这是按量付费端点（Key 形如 sk-…）；买了 Token Plan 请选套餐组里的条目":
        "Get a key at platform.xiaomimimo.com. The thinking.type switch works here. "
        "This is the pay-as-you-go endpoint (keys look like sk-…); for a Token Plan "
        "pick the plan entry in the group below.",

    # ---- 本地模型（可选组件，2026-11-15）----
    "本地模型（可选组件）": "Local model (optional component)",
    # ---- 组件包卡片已删除（0.8.47 客户要求：功能与相关模块整体移除）----
    # 「已就绪」仍被 comfyui_page 的状态标签使用，保留
    "已就绪": "Ready",
    # ---- 残留模型清理（2026-11-16）----
    "清理残留模型": "Clean leftover models",
    "删除已不在模型清单里的权重文件": "Delete weight files no longer in the model list",
    "删除已不在模型清单里的权重文件：%s":
        "Delete weight files no longer in the model list: %s",
    "这些权重已不在模型清单里，删掉可释放 %s：\n\n%s\n\n确认删除？":
        "These weights are no longer in the model list. Deleting them frees "
        "%s:\n\n%s\n\nDelete them?",
    "已清理 %d 个文件，释放 %s": "Removed %d file(s), freed %s",
    "下载中…": "Downloading…",
    "本地模型（内置组件）": "Local model (built-in)",
    "在「本地模型（可选组件）」卡片里安装并启动；离线可用，不消耗任何 API 额度":
        "Install and start it from the “Local model (optional component)” card. "
        "Works offline and uses no API quota.",
    "安装组件": "Install component",
    "下载模型": "Download model",
    # 2026-12-02：下载可暂停/取消（客户「开始下载之后不能停止」）
    "暂停": "Pause",
    "继续下载": "Resume download",
    "继续安装": "Continue install",
    "正在暂停…": "Pausing…",
    "暂停下载：已下载的部分保留，之后可继续（断点续传）":
        "Pause: keep what has been downloaded and resume later (resumable)",
    "取消下载，并清理已下载的临时文件":
        "Cancel the download and delete the partial file",
    "下载中…可点「暂停」（断点保留）或「取消」（清掉临时文件）。":
        "Downloading… you can pause (partial file kept) or cancel (partial file deleted).",
    "组件上次没下完（已保存 %s），点「继续安装」接着下。":
        "The component download didn't finish last time (%s saved). "
        "Click “Continue install” to resume.",
    "上次没下完，已保存 %s。点「继续下载」从断点接着下；不想要了就点「取消」清掉临时文件。":
        "Last download didn't finish — %s saved. Click “Resume download” to continue "
        "from the breakpoint, or “Cancel” to delete the partial file.",
    "已暂停，断点已保存 %s。点「继续下载」接着下；软件关掉或闪退后重新打开也是从这里续传。":
        "Paused — %s saved. Click “Resume download” to continue; after closing or a "
        "crash, reopening the app resumes from here too.",
    "已取消下载，临时文件已清理（%s）":
        "Download cancelled, partial file removed (%s)",
    # 2026-12-03：修复窗口也能暂停/取消（客户问「这个没有做断点续传吗」）
    "继续修复": "Resume fix",
    "修复已取消": "Fix cancelled",
    "已暂停（断点已保留）": "Paused (resume point kept)",
    "已取消下载": "Download cancelled",
    "正在暂停…（已下载的部分会保留）": "Pausing… (downloaded data is kept)",
    "取消下载？已下载的临时文件会被清理，下次需要从头下载。":
        "Cancel the download? The partial file will be deleted and the next "
        "attempt starts from zero.",
    "已取消下载，临时文件已清理 —— 需要重新下载":
        "Download cancelled, partial file removed — it will download again from zero",
    "已暂停，断点已保留 —— 点「继续修复」接着下":
        "Paused, resume point kept — click “Resume fix” to continue",
    "继续下载…": "Resuming…",
    "停下下载，已下载的部分保留；点「继续修复」从断点接着下（不会从 0 开始）":
        "Stop downloading but keep what's already here; “Resume fix” continues "
        "from the breakpoint (not from zero)",
    "停止并清理没下完的临时文件（下次从头下载）":
        "Stop and delete the partial file (the next attempt starts from zero)",
    "已暂停，已下载的部分已保留（继续时会接着下）":
        "Paused — downloaded data kept; resuming continues from here",
    "已取消，临时文件已清理（%s）": "Cancelled, partial file removed (%s)",
    "已按要求停止（断点保留，下次接着下）":
        "Stopped as requested (resume point kept, continues next time)",
    "删除未完成的下载（%s）？已下载的部分会清空，下次从头下载。":
        "Delete the unfinished download (%s)? What has been downloaded will be "
        "removed and the next attempt starts from zero.",
    "已清理未完成的下载（%s）": "Removed the unfinished download (%s)",
    "模型已就绪": "Model ready",
    "启动本地服务": "Start local service",
    "停止本地服务": "Stop local service",
    # 2026-11-20：发送键兼停止键（tooltip 文案）
    "发送（回车）": "Send (Enter)",
    "停止生成": "Stop generating",
    # 2026-11-19：运行中切换模型 → 一键应用并重启（原先要用户自己按 停止→启动）
    "应用并重启（约 15 秒）": "Apply and restart (~15 s)",
    "已选择「%s」，点上方「应用并重启」生效（当前仍在用「%s」）。":
        "“%s” selected. Click “Apply and restart” above to switch — "
        "currently still running “%s”.",
    "已选择「%s」，但它还没下载，先点「下载模型」再重启服务。":
        "“%s” selected but not downloaded yet. Click “Download model” first, "
        "then restart the service.",
    # 2026-11-20：插件依赖告警条上的三个按钮/提示长期漏译（test_theme_i18n 6a 报出来）
    "一键补装": "Install missing",
    "日志": "Log",
    "看 ComfyUI 启动日志里报错的那几行": "Show the failing lines in the ComfyUI startup log",
    # 2026-11-20：状态条文案拆短，操作指引移到 tooltip
    "本地模型未启动": "Local model not started",
    "到「设置 → 本地模型」卡片里点「启动本地服务」":
        "Open Settings → Local model and click “Start local service”.",
    "关闭（本批插件失败不再提示）": "Dismiss (stop warning about this batch of plugin failures)",
    "插件加载失败的日志": "Plugin load-failure log",
    "收起/展开左侧会话列表": "Collapse/expand the chat list",
    # 2026-11-19：下载 0 字节时的提示，避免用户以为程序卡死
    "正在连接下载源…": "Connecting to download source…",
    "设为当前 AI 服务商": "Use as current AI provider",
    "移除组件": "Remove component",
    "下载中 %p%": "Downloading %p%",
    "下载失败": "Download failed",
    "启动失败": "Start failed",
    "启动失败：进程异常退出，详情见「控制台」日志":
        "Start failed: the process exited abnormally, see the Console log for details",
    "未安装": "Not installed",
    "组件已就绪": "Component ready",
    "本地服务运行中": "Local service running",
    # ---- 本地服务「当前加载」（2026-11-16）----
    "当前加载": "Loaded",
    # ---- 提示条（2026-11-16）----
    "连接失败": "Connection failed",
    "连接失败（详情见提示）": "Connection failed (see the notice)",
    # ---- AI 页服务状态与等待占位（2026-11-16）----
    "AI 未启用": "AI disabled",
    "⚠ 上面这句与实测不符：当前实例**并没有运行**（端口未监听）。"
    "以工作台底部的状态为准；我这可能是复述了历史里的旧结论，"
    "可以让我「用工具重新查一次」。":
        "Warning: the statement above does not match reality — the instance is "
        "**not running** (port not listening). Trust the status bar at the bottom "
        "of the Workbench; I may have repeated an old conclusion from history.",
    "⚠ 上面这句与实测不符：实例仍在运行。以工作台底部状态为准。":
        "Warning: the statement above does not match reality — the instance is "
        "still running. Trust the Workbench status bar.",
    "未配置 AI 服务商": "No AI provider configured",
    "本地 · %s": "Local · %s",
    " · 上下文 %s": " · %s ctx",
    "本地模型未启动（设置页 → 本地模型 → 启动本地服务）":
        "Local model not running (Settings → Local model → Start service)",
    "云端 · %s": "Cloud · %s",
    "未指定模型": "No model selected",
    "正在请求模型…": "Requesting model…",
    "正在请求模型… %s": "Requesting model… %s",
    "正在读取上下文并推理": "Reading context and reasoning",
    "本地 CPU 推理较慢，通常需要 30~60 秒，请稍等":
        "Local CPU inference is slow; usually 30-60s, please wait",
    "已等待 %s 秒。如果这条消息涉及启动实例，可能要 1~3 分钟；"
    "也可以点「停止」把问题拆小再问。":
        "Waited %s s. If this involves starting an instance it may take 1-3 "
        "minutes; you can also press Stop and ask in smaller steps.",
    "已等待 %s 秒仍未返回。建议点「停止」后重试，"
    "或到设置页换个小一点的模型。":
        "Waited %s s with no reply. Press Stop and retry, or pick a smaller "
        "model in Settings.",
    "已停止本轮回答（未完成的输出不保留）。"
    "可以点消息上的「重发」再试一次。":
        "Stopped this reply (partial output is discarded). "
        "Use Resend on the message to try again.",
    "读取中…": "Reading…",
    "（服务无响应）": "(server not responding)",
    "（未知模型）": "(unknown model)",
    "上下文 %s": "%s ctx",
    "可看图": "vision",
    "上下文只有 %s（内存不足已自动降级），长对话仍可能被拒（400）；"
    "关掉其他程序后重启服务可恢复 8192。":
        "Context is only %s (auto-reduced due to low memory); long chats may "
        "still be rejected (400). Close other apps and restart the service.",
    "配置完成 · 未启动": "Ready · not running",
    "可选组件：不进安装包，按需下载。纯 CPU 运行，不占用显存，出图时互不影响。":
        "Optional component: downloaded on demand, not bundled. Runs on CPU, uses no "
        "VRAM, so it never competes with image generation.",
    "请选择并下载一个模型，模型从 hf-mirror 下载，支持断点续传。":
        "Choose and download a model. Models come from hf-mirror with resume support.",
    "点「设为当前 AI 服务商」把地址填进上方表单，再点页面底部保存。":
        "Click “Use as current AI provider” to fill the form above, then save at the "
        "bottom of the page.",
    "启动后为纯 CPU 推理，不占用显存；端口被占用时自动顺延。":
        "Runs on CPU after start, using no VRAM; if the port is taken, the next free "
        "one is used.",
    "正在启动（首次加载模型约 10~30 秒）…":
        "Starting (first load takes about 10–30 s)…",
    "确定删除本地模型组件？将释放约 %s，已下载的模型会一并删除。":
        "Remove the local model component? This frees about %s and deletes all "
        "downloaded models.",
    # 纯文本 1.7B（严谨 / 创作向）已于 2026-11-16 移除：用户口径「不能识图的也删掉」。
    # 词表里的旧键一并清掉，避免以后加回同名模型时匹配到过期翻译。
    "能看报错截图/界面，也支持工具调用（22 工具实测 18/18）；内存约 3 GB":
        "Can read error screenshots and UI, and supports tool calls "
        "(18/18 with 22 tools); about 3 GB RAM.",
    "Qwen3-VL-2B（看图 + 工具）": "Qwen3-VL-2B (vision + tools)",
    "当前模型不支持看图，附图片会被忽略；需要看截图请换 Qwen3-VL-2B。":
        "This model cannot see images; attachments are ignored. Pick Qwen3-VL-2B to "
        "read screenshots.",
    "启动后为纯 CPU 推理，不占用显存；可看图、可调用工具。":
        "Runs on CPU after start with no VRAM use; can read images and call tools.",
    "启动后为纯 CPU 推理，不占用显存；该模型只能对话与调工具，不能看图。":
        "Runs on CPU after start with no VRAM use; this model can chat and call "
        "tools but cannot read images.",
    # ---- 推理后端（Vulkan / 核显）2026-11-19 ----
    # AMD / Intel 机器会装 Vulkan 包，文案不能再一律写「纯 CPU」。
    # 这几条必须是完整句：拼接出来的整句在词表里查不到，英文模式会漏译。
    "可选组件：不进安装包，按需下载。检测到核显，按 CPU 推理运行（核显 GPU 卸载实测更慢，不启用）。":
        "Optional component: downloaded on demand, not bundled. An integrated GPU "
        "was detected; it still runs on CPU because GPU offload is measurably "
        "slower on iGPUs.",
    "可选组件：不进安装包，按需下载。将用 Vulkan 后端在显卡上推理，占用少量显存；若与出图冲突可切回 CPU。":
        "Optional component: downloaded on demand, not bundled. Will run inference "
        "on your GPU through Vulkan and use a little VRAM; switch back to CPU if "
        "it competes with image generation.",
    "启动后按 CPU 推理（核显不启用 GPU 卸载）；可看图、可调用工具。":
        "Runs on CPU after start (GPU offload is off for integrated GPUs); can read "
        "images and call tools.",
    "启动后按 CPU 推理（核显不启用 GPU 卸载）；该模型只能对话与调工具，不能看图。":
        "Runs on CPU after start (GPU offload is off for integrated GPUs); this "
        "model can chat and call tools but cannot read images.",
    "启动后用 Vulkan 后端在显卡上推理；可看图、可调用工具。":
        "Runs on the GPU through Vulkan after start; can read images and call tools.",
    "启动后用 Vulkan 后端在显卡上推理；该模型只能对话与调工具，不能看图。":
        "Runs on the GPU through Vulkan after start; this model can chat and call "
        "tools but cannot read images.",
    "CPU 推理": "CPU inference",
    # —— 2026-11-21 补：AI 页左栏/工作台提示（6a 门禁扫出漏译）
    "收起左侧会话列表": "Collapse chat list",
    "给这条对话固定一套工作台：用途 / 实例 / 工作流 / 模型 / 技能":
        "Pin a workspace to this chat: purpose / instance / workflow / model / skills",
    "给这条对话固定一套工作台。不同对话各配各的——"
    "比如「H3 视频」挂视频工作流、「Qwen 生图」挂生图工作流，"
    "切换对话时配置与上下文互不影响。":
        "Pin a workspace to this chat. Each chat keeps its own — e.g. \"H3 video\" "
        "with a video workflow, \"Qwen image\" with an image workflow. Switching "
        "chats keeps configs and context separate.",
    # —— 2026-11-21 补：AI 页示例文案 / 环境页插件依赖自检 / 设置页背景模糊
    "例：H3 视频制作 / Qwen 生图 / minimax 音乐":
        "e.g. H3 video / Qwen image / minimax music",
    "例：qwen_image_2512.safetensors（可留空）":
        "e.g. qwen_image_2512.safetensors (optional)",
    "发送时间": "Sent at",
    "🔍 插件依赖自检": "🔍 Plugin dependency check",
    "插件依赖自检": "Plugin dependency check",
    "扫 custom_nodes 各插件的 requirements.txt，找出没装上的包"
    "（插件报 ModuleNotFoundError / 工作流 400 的根因）":
        "Scans requirements.txt of every plugin under custom_nodes to find packages "
        "that failed to install (the usual cause of ModuleNotFoundError / workflow "
        "400 errors).",
    "首次加载需要点上方【依赖检测】；卸载前请先停止 ComfyUI。"
    "插件节点报 ModuleNotFoundError 时，先跑【插件依赖自检】。":
        "Click [Dependency check] above on first load; stop ComfyUI before "
        "uninstalling. When a plugin node throws ModuleNotFoundError, run "
        "[Plugin dependency check] first.",
    "补装日志…": "Installing missing packages…",
    "全选": "Select all",
    "全不选": "Select none",
    "补装选中": "Install selected",
    "背景模糊:": "Background blur:",
    # —— 2026-11-22 补：补装对话框的流式/取消/停机处置文案
    "取消并终止": "Cancel and stop",
    "正在终止…": "Stopping…",
    "补装依赖": "Install dependencies",
    "ComfyUI 正在运行，pip 会去改被占用的文件，装一半就会失败。":
        "ComfyUI is running. pip would modify files that are in use and fail "
        "halfway.",
    "可以先由 ComfyHub 停止它，再继续补装。":
        "ComfyHub can stop it first, then continue installing.",
    "停止 ComfyUI 并继续": "Stop ComfyUI and continue",
    "先不装": "Not now",
    "已填入本地模型地址与模型名，点底部「保存设置」后生效":
        "Local model URL and name filled in; click [Save settings] at the bottom "
        "to apply.",

    # ================= 远程实例（2026-11-23，0.8.39）=================
    "连接方式": "Connection",
    "连接方式:": "Connection:",
    "本机实例": "Local instance",
    "远程实例": "Remote instance",
    "访问地址": "Address",
    "访问地址:": "Address:",
    "认证方式": "Authentication",
    "不需要认证": "No authentication",
    "账号密码（Basic）": "Username & password (Basic)",
    "自定义请求头": "Custom header",
    "凭证": "Credential",
    "请求头名称": "Header name",
    "账号密码": "Username & password",
    "TLS 证书": "TLS certificate",
    "校验 HTTPS 证书": "Verify HTTPS certificate",
    "测试连接": "Test connection",
    "测试中…": "Testing…",
    "用户名": "Username",
    "密码": "Password",
    "已保存（留空则不修改）": "Saved (leave blank to keep)",
    "粘贴平台给的 Token / 请求头的值":
        "Paste the token / header value from your platform",
    "http://192.168.1.20:8188 或 https://xxx.platform.com":
        "http://192.168.1.20:8188 or https://xxx.platform.com",
    "对方 ComfyUI 的 HTTP 地址（只写 IP:端口 也行，会自动补 http://）":
        "HTTP address of the remote ComfyUI (IP:port works too — http:// is added "
        "automatically)",
    "云平台多给 Token 或自定义请求头；自己内网裸 IP 直连一般选「不需要认证」":
        "Cloud platforms usually give a token or a custom header; a plain LAN "
        "address usually needs no authentication",
    "加密保存在本机（DPAPI），不会明文写进配置文件":
        "Encrypted on this machine (DPAPI); never stored in plain text",
    "选「自定义请求头」时的头名，如 X-API-KEY / X-Token":
        "Header name when using a custom header, e.g. X-API-KEY / X-Token",
    "HTTP Basic 认证（少数反代/平台使用）":
        "HTTP Basic authentication (used by some proxies/platforms)",
    "云平台用自签证书时取消勾选，否则会报证书校验失败":
        "Uncheck if the platform uses a self-signed certificate, otherwise "
        "verification fails",
    "本机实例=在这台电脑启动；远程实例=连另一台机器/云镜像上已运行的 ComfyUI"
    "（本机只负责提交任务、看队列、取结果，不能启停远端进程）":
        "Local = start ComfyUI on this PC; Remote = connect to a ComfyUI already "
        "running on another machine or cloud image (this PC only submits jobs, "
        "watches the queue and fetches results — it cannot start/stop the remote "
        "process)",
    "远程实例（内核版本请在该机器查看）":
        "Remote instance (check the kernel version on that machine)",
    "该实例不是本程序启动的，请到它的窗口/命令行停止":
        "This instance was not started by ComfyHub; stop it from its own window "
        "or command line",
    "远程实例请到那台机器（或云平台控制台）启动":
        "Start a remote instance on that machine (or in the platform console)",
    "远程实例请到那台机器（或云平台控制台）停止":
        "Stop a remote instance on that machine (or in the platform console)",
    "在浏览器打开远端 ComfyUI": "Open the remote ComfyUI in a browser",
    "连接成功：该地址上是一个运行中的 ComfyUI。":
        "Connected: a running ComfyUI responded at that address.",
    "请先填写访问地址，例如 http://192.168.1.20:8188":
        "Fill in the address first, e.g. http://192.168.1.20:8188",
    "远程实例还没填访问地址，无法打开网页。":
        "The remote instance has no address yet; cannot open the web UI.",
    # ---------- 0.8.40 远程运维页签（T05）----------
    "🛠 远程运维": "🛠 Remote ops",
    "SSH 连接": "SSH connection",
    "云平台开关机（HTTP）": "Cloud power on/off (HTTP)",
    "隧道": "Tunnel",
    "主机 / 端口 / 用户名": "Host / port / user",
    "云平台给的 SSH 地址（不含用户名部分）；端口不是 22 的填平台映射的端口":
        "The SSH address from your cloud console (without the user part); "
        "if the port is not 22, use the mapped port",
    "认证方式": "Authentication",
    "密码登录最省事；密钥更适合长期使用":
        "Password is the quickest; a key is better for long-term use",
    "密码": "Password",
    "加密保存在本机（DPAPI）": "Encrypted on this PC (DPAPI)",
    "加密保存在本机（DPAPI），不会明文写进配置文件":
        "Encrypted on this PC (DPAPI); never written to the config file in plain text",
    "密钥文件": "Key file",
    "OpenSSH 私钥（id_rsa / id_ed25519），不支持 PuTTY 的 .ppk":
        "OpenSSH private key (id_rsa / id_ed25519); PuTTY .ppk is not supported",
    "密钥口令": "Key passphrase",
    "私钥没设口令就留空；加密保存在本机（DPAPI）":
        "Leave empty if the key has no passphrase; encrypted on this PC (DPAPI)",
    "私钥没设口令就留空": "Leave empty if the key has no passphrase",
    "连通性": "Connectivity",
    "只复测 SSH，不改实例配置，也不影响 ComfyUI 本身":
        "Only re-tests SSH; does not change the instance or affect ComfyUI itself",
    "测试 SSH": "Test SSH",
    "测试中…": "Testing…",
    "启动命令": "Start command",
    "按自己的目录和解释器改（例如 ~/ComfyUI 或 /root/ComfyUI，python main.py 或 python3 main.py）":
        "Adjust to your own directory and interpreter (e.g. ~/ComfyUI or "
        "/root/ComfyUI, python main.py or python3 main.py)",
    "停止命令": "Stop command",
    "pkill -f 按命令行匹配，会杀掉远端所有匹配的进程；远端还有别的实例时请按实际路径收窄":
        "pkill -f matches by command line and kills every match on the remote "
        "host; narrow it by real path if other instances exist there",
    "执行后每 2 秒探测 /system_stats，最多等 5 分钟；命令退出码为 0 不等于启动成功，以探针就绪为准":
        "After dispatch /system_stats is probed every 2 seconds for up to 5 "
        "minutes; exit code 0 is not success — only a ready probe is",
    "只用于远程实例的运维命令，不参与 ComfyUI 本身的 HTTP 认证":
        "Only used for remote ops commands; not part of ComfyUI HTTP auth",
    "适用：只给 Web API、不给 SSH 的云镜像。填完先点「发开机请求」试一次":
        "For cloud images that only expose a web API (no SSH). "
        "Fill it in and try “Send start request” once",
    "平台模板": "Platform template",
    "套用后请按平台 API 文档核对参数":
        "After applying, check the parameters against the platform API docs",
    "套用": "Apply",
    "开机请求": "Start request",
    "关机请求": "Stop request",
    "请求 URL": "Request URL",
    "要填完整地址，包含 http:// 或 https://":
        "Use a full URL including http:// or https://",
    "方法": "Method",
    "平台文档里写的 HTTP 方法": "The HTTP method from the platform docs",
    "请求头": "Headers",
    "一行一个 Key: Value；空行与 # 开头的行会被忽略":
        "One Key: Value per line; blank lines and lines starting with # are ignored",
    "一行一个 Key: Value，例如 Authorization: Bearer <TOKEN>":
        "One Key: Value per line, e.g. Authorization: Bearer <TOKEN>",
    "请求体": "Request body",
    "填了就必须是合法 JSON（保存/发送前会校验行号）":
        "If filled in it must be valid JSON (validated with line number)",
    "试一次": "Try it",
    "和「远程启动」走同一条链路：发请求 → 等就绪 → 读状态":
        "Same chain as “Remote start”: send request → wait ready → read state",
    "发开机请求": "Send start request",
    "发关机请求": "Send stop request",
    "默认通道": "Default channel",
    "两个通道都配好时，「远程启动」默认走这里选的通道":
        "When both channels are configured, “Remote start” uses the channel "
        "selected here by default",
    "用 SSH 启动": "Start via SSH",
    "用云平台 API 启动": "Start via cloud API",
    "转发目标": "Forward target",
    "远端 ComfyUI 监听在哪，一般就是 127.0.0.1:8188；本地端口被占用会明确报错，不自动换端口":
        "Where the remote ComfyUI listens (usually 127.0.0.1:8188); a busy local "
        "port is reported clearly instead of switching ports silently",
    "本地端口": "Local port",
    "远端": "Remote",
    "隧道状态": "Tunnel status",
    "SSH 连接复用上面的配置与认证，不用重复填":
        "Reuses the SSH settings and credentials above; no need to retype them",
    "建立隧道": "Open tunnel",
    "断开": "Disconnect",
    "重连": "Reconnect",
    "隧道已断开": "Tunnel disconnected",
    "隧道激活期间，ComfyHub 访问这个实例会自动走 127.0.0.1:<本地端口>，已保存的访问地址不变；断开后自动恢复":
        "While the tunnel is up, ComfyHub reaches this instance through "
        "127.0.0.1:<local port>; the saved address is unchanged and resumes "
        "after disconnecting",
    "建议：只走隧道访问时，远端启动命令的 --listen 用 127.0.0.1 更安全":
        "Tip: when you only use the tunnel, --listen 127.0.0.1 in the start "
        "command is safer",
    "远程启动": "Remote start",
    "远程停止": "Remote stop",
    "启动中…": "Starting…",
    "还没配远程启动方式。到「ComfyUI → 🛠 远程运维」填 SSH 或云平台开关机接口":
        "No remote start method yet. Open ComfyUI → 🛠 Remote ops and fill in "
        "SSH or the cloud power API",
    "还没配远程停止方式。到「ComfyUI → 🛠 远程运维」填 SSH 停止命令或云平台关机接口":
        "No remote stop method yet. Open ComfyUI → 🛠 Remote ops and fill in an "
        "SSH stop command or the cloud shutdown API",
    "请先填主机地址（云平台给的 SSH 地址，不含用户名部分）。":
        "Fill in the host first (the SSH address from your cloud console, "
        "without the user part).",
    "请先填 SSH 用户名（如 root）。": "Fill in the SSH user first (e.g. root).",
    "启动命令不能为空。": "The start command cannot be empty.",
    "停止命令不能为空。": "The stop command cannot be empty.",
    # ---------- 0.8.40 明文告警 / 隧道（T06）----------
    "⚠ 这个实例走 http 明文：Token 和生成的图同网络可见。　加 HTTPS 或用隧道可避免。":
        "⚠ This instance uses plain HTTP: tokens and generated images are visible "
        "on the same network.　Add HTTPS or use a tunnel to avoid it.",
    "知道了": "Got it",
    "关闭本次提示；下次连接这个实例还会再提醒一次":
        "Dismiss this hint; it will appear again the next time you connect",
    "关闭这条提示": "Dismiss this hint",
    "恢复明文告警": "Restore plain-HTTP warning",
    "清空所有实例的「不再提示这个实例」标记，下次连接会重新提示":
        "Clear the “do not warn again” flag on every instance; the warning "
        "will show again on the next connection",
    "明文告警:": "Plain-HTTP warning:",
    "不再提示这个实例": "Do not warn again for this instance",
    "我知道了": "Got it",
    "改地址": "Change address",
    "正在请求平台开机…": "Requesting the platform to power on…",
    "正在请求平台关机…": "Requesting the platform to power off…",
    "平台已受理关机，正在确认实例已停止…":
        "The platform accepted the shutdown; confirming the instance is stopped…",
    "命令在远端执行，输出实时回显。关掉这个窗口不会中断任务":
        "The command runs on the remote host and its output is echoed live. "
        "Closing this window does not interrupt the task",
    "请求发往云平台接口，进度实时回显。关掉这个窗口不会中断任务":
        "The request goes to the cloud API and progress is echoed live. "
        "Closing this window does not interrupt the task",
    "停止等待": "Stop waiting",
    "只中止本轮就绪轮询，不会杀掉远端进程":
        "Only aborts this readiness polling round; never kills the remote process",
    "正在停止等待…": "Stopping the wait…",
    "正在准备…": "Preparing…",
    "✅ 已就绪": "✅ Ready",
    "已停止等待（远端进程未受影响，仍在继续启动）":
        "Stopped waiting (the remote process is untouched and keeps starting)",
    "🚀 隧道已连接": "🚀 Tunnel connected",
    # ---------- 0.8.40 远程产物清理（T07）----------
    "远程产物": "Remote artifacts",
    # 整句含动态路径会永远匹配不上，源码里拆成三段控件（铁律：翻译按控件逐字）
    "缓存在": "Cached in",
    "，删的是本地副本，远端原图不受影响":
        ", only the local copies are deleted; the originals on the remote host "
        "are untouched",
    "文件数": "Files",
    # 动态行文案用 `i18n.T()` 拼片段：「6 张」→「6 files」
    "张": "files",
    "总计": "Total",
    "动作": "Actions",
    "尚无缓存": "No cache yet",
    "清空": "Clear",
    "打开目录": "Open folder",
    "统计中…": "Scanning…",
    "已统计": "Scanned",
    "统计失败：": "Scan failed: ",
    "自动清理远程产物": "Auto-clean remote artifacts",
    "默认关闭；开启后每次取到远端产物时检查一次（10 分钟最多一次）":
        "Off by default; once enabled it checks each time a remote artifact is "
        "fetched (at most once per 10 minutes)",
    "保留最近": "Keep last",
    "天": "days",
    "总量不超过": "Total under",
    "GB": "GB",
    "超限时从最旧的文件开始删，跳过最近 1 小时内还在用的文件。删除后需要时重新取图":
        "When over the limit the oldest files are deleted first; files used "
        "within the last hour are skipped. Deleted images are downloaded again "
        "when needed",
    "还没有远程实例，暂无缓存": "No remote instances yet, nothing cached",
    "全部清空": "Clear all",
    "重新统计": "Rescan",
    "远程清理策略": "Remote cleanup policy",
    "远程产物保留天数": "Remote artifact retention (days)",
    "远程产物上限(GB)": "Remote artifact limit (GB)",
    # ---------- 0.8.40 T05 遗漏（test_theme_i18n 6a 抓到的三条）----------
    "请填写对方 ComfyUI 的访问地址，例：http://192.168.1.20:8188":
        "Fill in the address of the remote ComfyUI, e.g. "
        "http://192.168.1.20:8188",
    "■ 远程停止": "■ Remote stop",
    "正在启动，等待实例就绪（最多 5 分钟）":
        "Starting, waiting for the instance to be ready (up to 5 minutes)",
    "中止本轮等待并执行停止命令（不会杀无关进程）":
        "Abort this wait and run the stop command (unrelated processes are kept)",
    "在远端执行停止命令，或请求云平台关机":
        "Run the stop command on the remote host, or ask the cloud platform "
        "to power off",
    "实例已在运行，如需重启请先「远程停止」":
        "The instance is already running; use “Remote stop” first to restart",
    "在远端执行启动命令，或请求云平台开机":
        "Run the start command on the remote host, or ask the cloud platform "
        "to power on",
    "在远端执行的启动命令": "Start command to run on the remote host",
    "在远端执行的停止命令": "Stop command to run on the remote host",
    "如 C:\\Users\\你\\.ssh\\id_ed25519":
        "e.g. C:\\Users\\you\\.ssh\\id_ed25519",
    "JSON，可留空": "JSON, optional",
    "✅ SSH 连接与认证都正常": "✅ SSH connection and authentication OK",
    "隧道功能还没就绪：请重启 ComfyHub 后再试":
        "Tunnel support is not ready yet; restart ComfyHub and try again",
    "套用模板会覆盖当前已填的开机/关机请求，继续？":
        "Applying a template overwrites the current power-on/power-off "
        "requests. Continue?",
    "正在清理…": "Cleaning up…",
    # ---------- 0.8.40 D-03：「词表里有」但运行时翻不过来的那批（QA V6 复核） ----------
    # 之前只补了词、没补 T()/扫描类型，这些词条是补链路的配套。
    "▶ 远程启动": "▶ Remote start",
    "● 启动中…": "● Starting…",
    "● 停止中…": "● Stopping…",
    "● 运行中": "● Running",
    "（经隧道）": " (via tunnel)",
    "覆盖": "Overwrite",
    "已结束": "Finished",
    "先在上面填 SSH 主机与用户名":
        "Fill in the SSH host and user name above first",
    "SSH 连接成功：登录与认证都没问题。":
        "SSH connected: login and authentication are both fine.",
    "模板只是骨架，参数（实例 ID、区域、Token）请按平台 API 文档核对后再保存":
        "The template is only a skeleton — check the instance ID, region and "
        "token against the platform API docs before saving",
    "通用（自己填）": "Generic (fill in)",
    "表单 POST": "Form POST",
    "无鉴权 GET": "Unauthenticated GET",
    "打开当前实例网页（自动识别实际端口）":
        "Open the current instance in a browser (real port detected "
        "automatically)",
    "实例启动后可用": "Available once the instance is running",
    # 顶栏「＋ 添加 ComfyUI」的入口菜单（每次打开都重建，所以 T() 取当下语言）
    "新建本机实例…": "New local instance…",
    "添加远程实例…": "Add a remote instance…",
    # ---------- 0.8.40 D-02 ----------
    "已在运行": "is already running",
    "✅ 实例本来就在运行（启动命令已执行，未计入本次启动）":
        "✅ The instance was already running (the start command still ran; this "
        "was not counted as a fresh start)",
    # ---------- 0.8.40 D-05 ----------
    "请求头里的密钥会明文保存在配置文件中，建议用专用、可随时吊销的 Token。":
        "Keys in the request headers are stored in the config file in plain "
        "text — use a dedicated token you can revoke at any time.",
    # ---------- 0.8.42 T02 显卡监控栏 ----------
    # 「显存」已有（0.8.41 显卡卡副标题，同译 VRAM）；动态拼接的整句不入表，
    # 只入静态片段（GPU 使用率 / 显存），渲染时逐词 T()（§9.1）
    "显示显卡监控栏": "Show GPU monitor bar",
    "启动": "Startup",
    "开机时自动启动 ComfyHub": "Start ComfyHub when Windows starts",
    "开机后只驻留托盘，不弹窗口；点托盘图标再打开。移动程序目录后会自动更正路径。":
        "Stays in the system tray on boot without opening a window; "
        "click the tray icon to open. The path is fixed automatically if "
        "you move the program folder.",
    "开发模式下不写入系统启动项（打包版可用）":
        "Not written to Windows startup in dev mode (packaged build only)",
    "设置开机自启失败：\n%s": "Failed to change the startup setting:\n%s",
    "显卡监控栏": "GPU monitor bar",
    "退出监控": "Quit monitor",
    "打开 ComfyHub": "Open ComfyHub",
    "GPU 使用率": "GPU usage",
    "未检测到 NVIDIA 显卡或查询失败": "No NVIDIA GPU detected or query failed",
    # ---------- 0.8.42 T03 插件更新记录 + 回滚 ----------
    "📋 更新记录": "📋 Update history",
    "更新记录": "Update history",
    "更新全部": "Update all",
    "更新": "Update",
    "切换版本": "Switch version",
    "回滚": "Rollback",
    "回滚失败": "Rollback failed",
    "已是最新": "Already up to date",
    "已更新": "Updated",
    "已回滚": "Rolled back",
    "已切换": "Switched",
    "结果": "Result",
    "插件 / 批次": "Plugin / batch",
    "旧 → 新": "Old → New",
    "暂无更新记录": "No update history yet",
    "按实例记录最近 20 批更新/切换；回滚到旧提交后可再滚回去。":
        "Keeps the last 20 update/switch batches per instance; you can roll "
        "back to an old commit and roll forward again.",
    "回滚后暂勿点更新（会把版本拉回最新）":
        "After rolling back, don't click Update right away (it would pull "
        "the branch back to the newest commit)",
    "切换后暂勿点更新（会把版本拉回最新）":
        "After switching versions, don't click Update right away (it would "
        "pull the branch back to the newest commit)",
    "若刚更新过，可到「📋 更新记录」回滚最近一次更新":
        "If you just updated, you can roll back the last update from "
        "「📋 Update history」",
    "无可用历史 commit": "No historical commit available",
    "当前已是该版本": "Already at this version",
    "回滚到该插件本次更新前的提交": "Roll back to this plugin's pre-update commit",
    "先选择实例": "Select an instance first",
    "正在执行上一个操作，请稍候": "A previous operation is still running, please wait",
    # ---------- 0.8.42 T05 H3 横幅文案（summarize 追加句，静态整句片段） ----------
    "若该目录是从 GitHub 克隆的模型仓库而非插件，请直接删除，重装无效":
        "If this directory is a model repo cloned from GitHub rather than "
        "a plugin, delete it directly — reinstalling won't help",
    # ---------- 0.8.47 插件日志「软失败」文案（2026-12-03 客户误报） ----------
    # 「N 个插件的部分节点未启用（…），缺 xxx」前半句是运行期拼接，不入表；
    # 这里只收固定尾巴和分类词。
    "其余节点正常，可不处理": "Other nodes are fine — no action needed",
    "有插件部分节点未启用": "Some plugin nodes are not enabled",
    # ---------- 0.8.42 T09 工具台页签（NAV/卡片/生成对话框静态片段） ----------
    # 状态词在 _apply_statuses 渲染时过 T()（§9.1 动态展示文案）；行 3 的
    # 「端口 N · 目录」是运行期拼接不入表，只翻「端口」片段。
    "工具台": "Toolbench",
    "导入工具台": "Import toolbench",
    "生成工具台": "Generate toolbench",
    "还没有工具台。点「导入工具台」导入现成的，"
    "或点「生成工具台」让 AI 帮你做一个。":
        "No toolbenches yet. Click \u201cImport toolbench\u201d to import a "
        "ready-made one, or \u201cGenerate toolbench\u201d to have AI build "
        "one for you.",
    "打开网页": "Open in browser",
    "查看日志": "View log",
    "启动": "Start",
    "运行中": "Running",
    "已停止": "Stopped",
    "无响应": "Unresponsive",
    "未知": "Unknown",
    "启动中": "Starting",
    "从文件夹导入\u2026": "Import from folder\u2026",
    "从 zip 文件导入\u2026": "Import from zip file\u2026",
    "导入成功": "Imported successfully",
    "删除工具台": "Delete toolbench",
    "该工具台目录将移入回收站（运行中会先停止）：":
        "The toolbench directory will be moved to the recycle bin "
        "(running instances are stopped first):",
    "已删除": "Deleted",
    "暂无日志": "No log yet",
    # ---------- 0.8.47 AI 模型配置库（列表 + 添加模型弹窗） ----------
    "已保存的模型": "Saved models",
    "+ 添加模型": "+ Add model",
    "添加模型": "Add model",
    "编辑模型": "Edit model",
    "使用中": "In use",
    "能力：": "Capabilities: ",
    "不适合使用": "not usable",
    "该模型不适合使用": "This model is not suitable",
    "该模型不适合使用（缺 %s）": "Not suitable (missing %s)",
    "该模型不适合使用：不支持 %s": "Not suitable: no %s support",
    "检测发现这个模型不支持：": "This model does not support: ",
    "仍然保存": "Save anyway",
    "换个模型": "Pick another model",
    "至少要保留一个模型配置": "Keep at least one model profile",
    "删除模型配置": "Delete model profile",
    "确定删除「%s」？\n只删这条配置，不会动服务商那边的 Key。":
        "Delete \u201c%s\u201d?\nOnly this profile is removed; the key on the "
        "provider side stays untouched.",
    "已切换到「%s」，点底部「保存设置」后生效":
        "Switched to “%s”. Click Save at the bottom to apply.",
    "已添加「%s」并设为当前，点底部保存后生效":
        "Added “%s” and set it as active. Click Save to apply.",
    "已更新「%s」，点底部保存后生效":
        "Updated “%s”. Click Save to apply.",
    "已删除当前使用的配置，自动切到「%s」":
        "Removed the active profile; switched to “%s”.",
    "已填入本地模型地址与模型名，点底部「保存设置」后生效":
        "Local model address and name filled in. Click Save to apply.",
    "供应商:": "Provider:",
    "模型名称:": "Model name:",
    "默认思考强度:": "Default thinking:",
    "API Key:": "API Key:",
    "API Key（加密后仅存本机）": "API Key (encrypted, stored locally)",
    "模型名，如 mimo-v2.6-pro / deepseek-chat":
        "Model id, e.g. mimo-v2.6-pro / deepseek-chat",
    "测试连接": "Test connection",
    "检测能力": "Check capabilities",
    "实测该模型是否支持工具调用（MCP 的底座）与图片输入；"
    "各发一条极短请求，几乎不消耗额度":
        "Sends two tiny requests to verify tool calling (the base of MCP) and "
        "image input. Costs almost no tokens.",
    "先填接口地址与 API Key": "Fill in the endpoint and API key first",
    "先填接口地址、API Key 与模型名":
        "Fill in the endpoint, API key and model name first",
    "正在测试连接…": "Testing connection…",
    "连接正常，已拉取 %d 个可用模型": "Connected: %d models available",
    "连接正常": "Connected",
    "连接失败": "Connection failed",
    "连接失败（详情见提示）": "Connection failed (see the notice)",
    "正在检测模型能力（工具调用 / 识图）…":
        "Checking capabilities (tool calling / vision)…",
    "能力检测通过": "Capability check passed",
    "还差几项": "A few fields are missing",
    "请填写：": "Please fill in: ",
    "还没检测模型能力": "Capabilities not checked yet",
    "还没检测这个模型是否支持工具调用（MCP）与识图。\n"
    "现在检测吗？大约多花 20 秒、消耗几十个 token。":
        "This model has not been checked for tool calling (MCP) and vision "
        "support.\nCheck now? Takes about 20 seconds and a few dozen tokens.",
    "ComfyHub 的 AI 功能需要工具调用（MCP 的底座），识图用于看截图排错。"
    "缺这些能力时部分功能会失效。":
        "ComfyHub's AI features need tool calling (the base of MCP), and "
        "vision for reading screenshots. Without them some features break.",
    # ---------- 0.8.47 工具台启动前实例检查 ----------
    "实例未运行": "Instance not running",
    "工具台「%s」依赖 ComfyUI 实例「%s」，但它现在没有运行。":
        "The toolbench \u201c%s\u201d depends on ComfyUI instance \u201c%s\u201d, "
        "which is not running.",
    "直接启动工具台的话，网页能打开，但出图会全部失败。":
        "If you start the toolbench now, the page opens but every "
        "generation will fail.",
    "启动实例并继续": "Start instance and continue",
    "只启工具台": "Start toolbench only",
    "已跳过启动实例：工具台能打开，但出图会失败":
        "Skipped starting the instance: the toolbench opens but "
        "generation will fail",
    # ---------- 0.8.47 工具台打包 .workbench（导出 / 导入） ----------
    "重新打开修复进度窗口（后台安装仍在继续）":
        "Reopen the repair progress window (the background install is still "
        "running)",
    "打包软件日志、ComfyUI 输出、插件与组件状态（已脱敏），"
    "出问题时把这个 zip 发给开发者":
        "Bundle app logs, ComfyUI output, plugin and component status "
        "(anonymized). Send this zip to the developer if something goes wrong.",
    "导出": "Export",
    "导出工作台": "Export toolbench",
    "导出失败": "Export failed",
    "打包成 .workbench 工作台包，可在别的电脑导入（含网页界面与绑定工作流）":
        "Bundle this toolbench into a .workbench package that can be imported "
        "on another PC (web UI and bound workflow included)",
    "已导出 %d 个文件（%s KB）": "Exported %d files (%s KB)",
    "从工作台包导入（.workbench）…":
        "Import from toolbench package (.workbench)\u2026",
    "导入工作台包": "Import toolbench package",
    "导入失败": "Import failed",
    "导入": "Import",
    "工作台包": "Toolbench package",
    "名称：": "Name: ",
    "工作流：": "Workflow: ",
    "文件：": "Files: ",
    "导出于：": "Exported: ",
    "%d 个": "%d",
    "（需要 %d 个模型）": " (%d models required)",
    "绑定到哪个 ComfyUI 实例？": "Bind to which ComfyUI instance?",
    "暂不绑定（导入后在卡片上再说）":
        "Don't bind now (set it on the card later)",
    "工作流与网页界面都在包里，导入后点「启动」即可打开。":
        "The workflow and the web UI are inside the package. After importing, "
        "click Start to open it.",
    # ---------- 0.8.48 工作台包签名与版权保护（导出对话框 / 导入验签） ----------
    "导出工作台包": "Export toolbench package",
    "作者名": "Author name",
    "（必填）": " (required)",
    "你的名字或团队名": "Your name or team name",
    "此名称不经验证，仅作声明。包里的数字签名才证明「是谁发的」。":
        "This name is a plain declaration and is not verified. Only the "
        "digital signature in the package proves who published it.",
    "导入后": "After import",
    "锁死": "Locked",
    "允许衍生": "Allow derivatives",
    "原作者未开放二次修改":
        "The original author did not allow further modification",
    "导入后代码与界面不可修改（端口、监听地址等运行时配置除外，文件加只读属性并校验哈希）":
        "Code and UI cannot be modified after import (runtime config such as "
        "the port and listen address is excluded; files are read-only and "
        "hashes are checked)",
    "别人可以改，但改动必须留名（代价链会记下是谁改的）":
        "Others may modify it, but every change is attributed (the provenance "
        "chain records who changed what)",
    "（默认原版本 +1，可改）": " (defaults to previous version +1, editable)",
    "导出后可以用「导入工作台包」在别的电脑打开；"
    "签名与文件哈希会一起进包。":
        "After exporting you can open it on another PC with Import toolbench "
        "package. The signature and file hashes travel with the package.",
    "署名：": "Signed by: ",
    "未署名": "unnamed",
    "🟢 已验证签名 · %s v%d": "🟢 Signature verified · %s v%d",
    "🟡 来源未经验证（无签名的老包或签名已被移除）":
        "🟡 Origin unverified (an older package without a signature, or the "
        "signature was removed)",
    "🔴 内容与作者签名不符，可能已被修改":
        "🔴 Content does not match the author's signature — it may have been "
        "modified",
    "该作者更换了签名密钥，请确认来源":
        "This author has changed their signing key — please confirm the source",
    "此包为「锁死」模式：代码与界面不可修改（端口、监听地址等运行时配置除外），被改过将无法启动":
        "This package is Locked: its code and UI cannot be modified (runtime "
        "config such as the port and listen address is excluded), and it will "
        "not start once changed",
    "此包允许衍生：可以修改，改动会在你导出时记入来源链":
        "This package allows derivatives: you may modify it, and your changes "
        "are recorded in the provenance chain when you export",
    "此包没有声明是否可修改：导入时会记录一份内容基线":
        "This package does not declare whether it may be modified. A content "
        "baseline is recorded at import time",
    "签名校验失败": "Signature check failed",
    "包内容与签名清单不符":
        "The package content does not match the signed file list",
    "这个包带作者签名，但内容和签名对不上。\n"
    "可能是传输中损坏，也可能有人改过它。\n\n仍要继续导入吗？":
        "This package carries an author signature, but the content does not "
        "match it.\nIt may have been corrupted in transit, or someone modified "
        "it.\n\nImport it anyway?",
    "风险确认": "Confirm the risk",
    "导入后它的内容与作者发布的版本可能不一致。\n"
    "启动它等于运行一段来历不明的代码，确定知道风险吗？":
        "Its content may differ from what the author published.\nStarting it "
        "means running code of unknown origin. Do you understand the risk?",
    # ---------- 0.8.42 T09 AI 生成对话框 ----------
    "描述": "Description",
    "描述一句话你想做的工具\u2026":
        "Describe in one sentence what tool you want\u2026",
    # ---------- 0.8.47 生成工具台改为「先选工作流」 ----------
    "刷新": "Refresh",
    "不绑定工作流（不推荐）": "No workflow bound (not recommended)",
    "实例里还没有工作流：先到「工作流」页导入，再回来生成":
        "This instance has no workflow yet. Import one on the Workflows "
        "page, then come back.",
    "不绑定工作流时会由 AI 自己编节点与模型，生成后多半跑不起来":
        "Without a workflow the AI makes up nodes and model names, and the "
        "result usually won't run.",
    "读取工作流失败": "Failed to read the workflow",
    "%d 个节点 · %d 个模型": "%d nodes · %d models",
    "未核对实例里的模型": "models not checked against this instance",
    "缺 %d 个（悬停看清单）": "%d missing (hover for the list)",
    "模型齐全": "all models present",
    "缺 %d 个模型": "%d models missing",
    "缺 %d 个模型：%s（工具台能打开，但出不了图）":
        "%d models missing: %s (the toolbench opens but cannot generate)",
    "请先选择工作流，或填写一句话描述":
        "Pick a workflow first, or write a one-sentence description",
    "不依赖": "No dependency",
    "进度": "Progress",
    "进度日志将在这里滚动\u2026": "Progress log will scroll here\u2026",
    "查看原始输出": "View raw output",
    "开始生成": "Generate",
    "开始生成\u2026": "Generating\u2026",
    "请先填写一句话描述": "Please fill in a one-sentence description first",
    "正在生成中，请先停止": "Generation in progress — stop it first",
    "打开失败": "Failed to open",
    # plugin_history_dialog 早就在用但词表漏收（顺手补，T() 兜底不会炸）
    "提示": "Notice",
    # ---------- 0.8.43 MCP 远程接入 + 模型清单刷新 ----------
    "方式一：ComfyHub 自带 MCP 服务（推荐，零依赖）——\n"
    "把下面片段加进 AI 客户端的 mcp.json。当前实例：":
        "Option 1: ComfyHub's built-in MCP server (recommended, zero dependencies) —\n"
        "add the snippet below to your AI client's mcp.json. Current instance:",
    "方式二：comfyui-mcp（需 node ≥18，npx 首次运行自动下载）——\n"
    "已按远程地址生成，直接加入 mcp.json：":
        "Option 2: comfyui-mcp (requires Node ≥18; npx downloads it on first run) —\n"
        "already generated for the remote address; add it to mcp.json directly:",
    "远程模式注意：\n"
    "① 不要填 COMFYUI_CODE_PATH——远程没有本地代码目录，填了它会去扫本机空路径；\n"
    "② 生成、队列、工作流、Manager 装节点可用；装 ComfyUI 本体 / comfy-cli / "
    "读日志 / 删模型文件 会明确报错；\n"
    "③ 若走 SSH 隧道（127.0.0.1 转发），在 env 里加 "
    "\"COMFYUI_MCP_FORCE_REMOTE\": \"1\"，否则它当成本机安装。":
        "Remote mode notes:\n"
        "① Do NOT set COMFYUI_CODE_PATH — there is no local checkout for a remote "
        "instance; it would scan empty local paths;\n"
        "② Generation, queue, workflows and Manager node installs work; installing "
        "ComfyUI itself / comfy-cli / reading logs / deleting models report errors;\n"
        "③ Behind an SSH tunnel (127.0.0.1 forward), set "
        "\"COMFYUI_MCP_FORCE_REMOTE\": \"1\" in env, or it treats the host as local.",
    "立即从 git 重新拉取模型清单": "Re-fetch the model list from git now",
    "正在从 git 拉取模型清单…": "Fetching the model list from git…",
    "⚠ 清单拉取失败（网络或镜像不可用），当前仍是 %d 个模型的本地清单":
        "⚠ Could not fetch the list (network or mirror unavailable); still using the "
        "local list of %d models",
    "✅ 清单已更新，共 %d 个模型": "✅ List updated — %d models",
    "清单已是最新，共 %d 个模型": "List is up to date — %d models",
    "Qwen3.5-4B-Uncensored（HauhauCS · 看图 + 工具）":
        "Qwen3.5-4B-Uncensored (HauhauCS · vision + tools)",
    "Qwen3.6-35B-A3B Q6（HauhauCS 无审查 · 看图 大杯）":
        "Qwen3.6-35B-A3B Q6 (HauhauCS uncensored · vision, large)",
    # ---------- 2026-12-06：巡检 19 条收尾 ----------
    # 工作台快捷指令条（ai_page 用 "⚡ " + 中文 拼按钮文案，所以键带 emoji）
    "⚡ 体检": "⚡ Health check",
    "⚡ 队列": "⚡ Queue",
    "⚡ 工作流": "⚡ Workflows",
    "⚡ 最近报错": "⚡ Recent errors",
    # 插件表格状态格（行内 QLabel，不是 item）
    "已禁用": "Disabled",
    # 模型库搜索框占位符（按范围切换，三处调用都走 T()）
    "搜索本地模型文件名或类别名（实时过滤）":
        "Search local model name or category (live filter)",
    # AI 能力三态（ai_profiles.cap_text 的分词，拼成「工具调用 支持 · 识图 支持」）
    "工具调用": "tool calling",
    "识图": "vision",
    "支持": "supported",
    "不支持": "not supported",
    "未验证": "unverified",
    # AI 模型画像（ai_models.describe 的分词）
    "思考可调": "thinking adjustable",
    "未知": "unknown",
    "思考不可调": "thinking not adjustable",
    "无法关闭思考": "thinking cannot be disabled",
    "支持工具调用": "tool calling supported",
    "可能不支持工具调用": "tool calling may be unsupported",
    # 设置页「更新状态」条（静态段；带动态值的段走 EN_KEYED）
    "更新源：Gitee（主）→ GitHub（备用）":
        "Update source: Gitee (primary) → GitHub (fallback)",
    "便携版": "portable",
    "安装版": "installed",
    # 工作台「实例目录」卡片的名字（图标另行拼接，见 home_page._dir_card）
    "模型 models": "models",
    "插件 custom_nodes": "custom_nodes",
    "输入 input": "input",
    "输出 output": "output",
    "工作流 workflows": "workflows",
    "（未选择实例）": "(no instance selected)",
    # AI 配置行按钮（cap_text 的三态已在上面；「能力：」前缀早有词条）
    "编辑": "Edit",
    # AI 模型族显示名（ai_models._TABLE 的 label，数据层保持中文，显示处 T()）
    "小米 MiMo": "MiMo (Xiaomi)",
    "智谱 GLM": "GLM (Zhipu)",
    "通义 Qwen3": "Qwen3 (Tongyi)",
    "DeepSeek 推理版": "DeepSeek Reasoner",
    "OpenAI 推理系": "OpenAI reasoning",
    "未知模型": "Unknown model",
    # ---------- 2026-12-06：完整性自检（设置页关于区 + selfcheck.py）----------
    "完整性自检": "Integrity check",
    "核对程序签名与目录结构，确认没有被替换或装坏；出问题时把结果截图发回":
        "Verify the program signature and folder layout; if something is wrong, "
        "send a screenshot of the result back to us",
    "正在自检…": "Checking…",
    "✅ 自检通过：程序完整，签名与本体一致。":
        "✅ Self-check passed: the program is intact and the signature matches.",
    "⚠ 自检未通过：请把下面这段截图发给开发者。":
        "⚠ Self-check failed — please send a screenshot of this to the developer.",
    "ℹ 源码运行（开发态），已跳过签名与指纹自检。":
        "ℹ Running from source (development), signature and fingerprint checks skipped.",
    "本机无需自行比对任何 hash 文件；有问题把这段发回即可。":
        "You never need to compare hash files yourself; just send this back if "
        "something looks wrong.",
    "运行形态": "Build type",
    "源码运行（开发态），不做签名与指纹自检":
        "source run (development) — no signature or fingerprint check",
    "程序本体": "Program file",
    "找不到正在运行的 exe": "the running exe could not be found",
    "程序目录结构": "Program folder layout",
    "关键文件齐全": "all key files present",
    "缺少：": "missing: ",
    "数字签名": "Digital signature",
    "签名指纹与本软件一致": "signature thumbprint matches this build",
    "未配置预期签名指纹": "no expected thumbprint configured",
    "找不到程序本体": "the program file could not be found",
    "程序指纹（SHA256）": "Program fingerprint (SHA256)",
}

# 符号键词表：带 {占位符} 的多行模板（PRD 5.1.3 的 SSH 失败引导文案）。
# 中文原文在 app/ui/pages/remote_ops_page.py 的 _SSH_FAIL_TPL / _SSH_FAIL_GENERIC /
# _SSH_FAIL_SHORT 里；这里只放译文，改中文不会让词表静默失配。
# 占位符必须原样保留：{host} {port} {user} {path} {detail}
EN_KEYED = {
    "ssh_fail.auth_password": (
        "SSH authentication failed: wrong user name or password.\n"
        "First make sure you can log in from this same PC with "
        "`ssh {user}@{host}`. Some cloud platforms hand out a temporary "
        "password, or require resetting it on first use."),
    "ssh_fail.auth_passphrase": (
        "SSH authentication failed: wrong passphrase for the private key.\n"
        "This key is protected by a passphrase, and it must match the one used "
        "when the key was created. If you have forgotten it, generate a new key "
        "pair and copy the new public key to the remote host."),
    "ssh_fail.auth_key": (
        "SSH authentication failed: the remote host does not accept this key.\n"
        "Check that `~/.ssh/authorized_keys` on the remote host contains the "
        "public key of this private key (the `.pub` file), and check the "
        "permissions: `~/.ssh` 700, `authorized_keys` 600."),
    "ssh_fail.key_missing": (
        "Can't read the key file: `{path}`. Check that the path still exists "
        "and has not been moved, and that the key is not a PuTTY `.ppk` "
        "(not supported in this version — use an OpenSSH key)."),
    "ssh_fail.fingerprint": (
        "The SSH host key of this machine differs from the one recorded last "
        "time.\nThe machine may have been reinstalled, or someone may be "
        "impersonating it (man-in-the-middle).\nOnly click “Trust new "
        "fingerprint” if you know it was reinstalled; otherwise stop and "
        "verify first."),
    "ssh_fail.sudo": (
        "SSH works, but the remote command needs an interactive sudo "
        "password. ComfyHub does not do interactive privilege escalation."),
    "ssh_fail.timeout": (
        "Can't reach SSH: `{host}:{port}` is not responding (timed out).\n"
        "Check three things: the host address; the port (some platforms map "
        "SSH to a non-22 port); and whether the machine is powered on and its "
        "security group / firewall allows the connection."),
    "ssh_fail.generic": (
        "Can't reach SSH: `{host}:{port}` is not responding.\n"
        "Check three things: the host address; the port (some platforms map "
        "SSH to a non-22 port); and whether the machine is powered on and its "
        "security group / firewall allows the connection.\n"
        "Click “Test SSH” to retest it alone — this does not touch the "
        "instance config."),
    "ssh_fail.short": "Can't reach SSH: `{host}:{port}` is not responding.",
    # 附在通用长文末尾的异常原文（一般是英文）
    "ssh_fail.detail": "({detail})",
    # ---------- 2026-12-06：拼接行（带动态值，中文原文在调用点）----------
    # 键的用法：`(TK("ai.profile") or "中文模板").format(...)`；
    # 占位符必须原样保留，否则 .format() 会抛 KeyError。
    "ai.ctx": "context ≈ {v}",
    "ai.profile": ("Model: {desc}\u3000·\u3000active: thinking={think}, "
                   "output cap={max}\u3000·\u3000capabilities: {caps}"),
    "upd.mode": "Build: {v}",
    "upd.last": "Last check: {v}",
    "upd.skip": "Skipped version: {v}",
    "upd.snooze": "Reminder snoozed until: {v}",
}



# ---------------------------------------------------------------- 追加（2026-12）
# 工具台**导入 / 导出链路**的用户可见异常文案（客户反馈：英文界面下导入失败
# 的弹窗还是中文）。只增不改：上面的词条一条没动、顺序没变。
#
# 规矩与别处一致：key 必须与源码里的中文原文**逐字一致**（含全角标点、
# 空格、`%d` / `%s` 占位符位置）。源码侧写法是 `T("模板 %s") % 参数`
# （先 T 后 %，T() 本身不做插值），所以这里的译文也必须保留同名占位符。
# 出处：app/toolbench_pack.py、app/toolbench_registry.py。
EN_DICT.update({
    # ---------- toolbench_pack.py：包的读取 / 解包 / 提交 ----------
    "缺少加密组件（cryptography），无法读写 .workbench 包":
        "The encryption component (cryptography) is missing, so .workbench "
        "packages cannot be read or written",
    "打不开文件：%s": "Cannot open the file: %s",
    "文件太小，不像是工作台包":
        "The file is too small to be a Workbench package",
    "不是 ComfyHub 工作台包（扩展名对不上内容）":
        "Not a ComfyHub Workbench package (the extension does not match the "
        "content)",
    "包格式版本 %d 不被当前版本支持":
        "Package format version %d is not supported by this version",
    "包内容校验失败（文件被改动过或已损坏）":
        "Package content check failed (the file was modified or is corrupted)",
    "包里缺少 pack.json": "The package is missing pack.json",
    "包内容不是合法的 zip：%s": "The package content is not a valid zip: %s",
    "pack.json 结构异常": "pack.json has an unexpected structure",
    "包内路径非法": "Illegal path inside the package",
    "解包失败：%s": "Unpacking failed: %s",
    "包内 %d 个文件与签名清单不符（%s），已拒绝导入":
        "%d file(s) in the package do not match the signed list (%s), so the "
        "import was refused",
    "包内有 %d 个文件与签名清单不符（%s），已拒绝导入":
        "%d file(s) in the package do not match the signed list (%s), so the "
        "import was refused",
    "包内有 %d 个文件与签名清单不符（%s），可能已被替换":
        "%d file(s) in the package do not match the signed list (%s) and may "
        "have been replaced",
    "包内工具台不完整：%s": "The Workbench inside the package is incomplete: %s",
    "写入工具台目录失败：%s": "Failed to write into the Workbench folder: %s",
    # 多份 pack.json（顶层只能有一份）
    "包内有 %d 份 pack.json（顶层只能有一份），无法确定哪一份有效，已拒绝导入。"
    "如果是 0.8.47 及更早版本导出的包，请让作者用新版重新导出。":
        "The package contains %d pack.json files (only one is allowed at the "
        "top level), so it is unclear which one is valid and the import was "
        "refused. If this package was exported by 0.8.47 or earlier, please "
        "ask the author to re-export it with a newer version.",
    # 条目名异常（合并成一句拼给人看）
    "包内路径异常：%s —— 解包后会有文件写到同一个位置，已拒绝导入":
        "Unsafe paths in the package: %s — unpacking would make several files "
        "land in the same place, so the import was refused",
    "「%s」与「%s」会被当成同一个文件":
        "“%s” and “%s” would be treated as the same file",
    "条目名含非法字符（「%s」）": "An entry name contains illegal characters (“%s”)",
    "条目名越出了包的范围（「%s」）":
        "An entry name points outside the package (“%s”)",
    "另有 %d 处异常": "%d more problem(s)",
    # commit() 拼在已有结论后面的补语（英文要能被 _REFUSE_MARKS 里的 "refused" 认出来）
    "，已拒绝导入": ", so the import was refused.",
    # ---------- toolbench_pack.py：导出 ----------
    "工具台目录不存在": "The Workbench folder does not exist",
    "工具台目录不完整：%s": "The Workbench folder is incomplete: %s",
    "原包为锁死模式，不能导出为允许衍生":
        "The original package is locked, so it cannot be exported as "
        "derivable",
    "未填写作者名，本次导出不含签名（来源链已断开）":
        "No author name was given, so this export carries no signature "
        "(the provenance chain is broken here)",
    "打包失败：%s": "Packing failed: %s",
    "写文件失败：%s": "Writing the file failed: %s",
    "已导出": "Exported",
    # ---------- toolbench_registry.py：validate_dir 三件套 ----------
    "目录不存在": "The folder does not exist",
    "缺少 config.json": "config.json is missing",
    "config.json 解析失败": "config.json could not be parsed",
    "config.json 缺少合法的 port（1-65535）":
        "config.json has no valid port (1-65535)",
    "config.json 缺少 host 字段": "config.json is missing the host field",
    "缺少 app.py": "app.py is missing",
    "app.py 语法错误": "app.py has a syntax error",
    "app.py 读取失败": "app.py could not be read",
    "缺少 web/index.html": "web/index.html is missing",
    "web/index.html 过小（需大于 1KB）":
        "web/index.html is too small (it must be larger than 1 KB)",
    "web/index.html 读取失败": "web/index.html could not be read",
    "非单文件前端（web/ 下有多个 html 文件）":
        "Multi-file front end (web/ contains more than one html file)",
    # ---------- toolbench_registry.py：文件夹 / zip 导入 ----------
    "复制目录失败：%s": "Copying the folder failed: %s",
    "不是合法的 zip 压缩包": "Not a valid zip archive",
    "压缩包路径非法": "Illegal path inside the zip archive",
    "解压失败：%s": "Extracting failed: %s",
    "移入目录失败：%s": "Moving into the Workbench folder failed: %s",
    # ---------- toolbench_registry.py：启动前注入 tool.url ----------
    # 这两条属「启动工具台」链路（不是导入/导出），但同样是用户可见的异常：
    # 工具台目录在启动前被删 / config.json 被改坏时，toast 里就是这两句。
    "工具台目录不存在，无法注入 tool.url":
        "The Workbench folder no longer exists, so tool.url cannot be injected",
    "config.json 读取失败，无法注入 tool.url":
        "config.json could not be read, so tool.url cannot be injected",
})

# ---------- settings_page.py：运行环境 / 指定解释器（0.8.59）----------
# 客户诉求「我装的到底是哪个 Python、哪个 torch」+「想自己换解释器」。
# 这一组全是设置页新增的只读文案与按钮，整句进表（拼接行由 retranslate 重算）。
EN_DICT.update({
    "运行环境": "Runtime",
    "指定解释器…": "Use existing interpreter…",
    "指定一个已有的 python.exe，新建实例和修复环境都会优先用它；"
    "留空则用 ComfyHub 共享便携 Python":
        "Point ComfyHub at an existing python.exe; new instances and repairs "
        "will prefer it. Leave empty to use ComfyHub's shared portable Python.",
    "清除指定": "Clear",
    "恢复成使用 ComfyHub 共享便携 Python":
        "Go back to ComfyHub's shared portable Python",
    "⚠ 指定的解释器不存在：{p}（已临时回落到共享便携 Python）":
        "⚠ The specified interpreter is missing: {p} "
        "(temporarily falling back to the shared portable Python)",
    "✔ 正在使用你指定的解释器（不是 ComfyHub 安装的，卸载 ComfyHub 不会删它）":
        "✔ Using the interpreter you specified (ComfyHub did not install it, "
        "so uninstalling ComfyHub will not delete it)",
    "未指定解释器 → 用 ComfyHub 共享便携 Python（所有实例共用，装一次全用）":
        "No interpreter specified → using ComfyHub's shared portable Python "
        "(shared by all instances, installed once)",
    "Python：未安装（首次安装时会自动下载便携版）":
        "Python: not installed (the portable build is downloaded on first install)",
    "PyTorch：—": "PyTorch: —",
    "PyTorch：未安装（新建实例时会装）":
        "PyTorch: not installed (installed when you create an instance)",
    "版本未知": "unknown version",
    "CPU 版（没有 GPU 加速）": "CPU build (no GPU acceleration)",
    "选择 Python 解释器": "Select Python interpreter",
    "请选择 python.exe 文件（如 …\\python\\python.exe）。":
        "Please pick a python.exe file (for example …\\python\\python.exe).",
    "这个解释器里没有装 PyTorch。\n\n"
    "继续指定的话，新建实例时会把依赖装进它；"
    "如果它是系统 Python 或别的软件正在用的，可能影响那些程序。\n\n"
    "仍然使用它吗？":
        "This interpreter has no PyTorch installed.\n\n"
        "If you continue, new instances will install dependencies into it. "
        "If it is your system Python or one used by other software, those "
        "programs may be affected.\n\nUse it anyway?",
    "已指定解释器": "Interpreter set",
    "已恢复用共享便携 Python": "Back to the shared portable Python",
})
