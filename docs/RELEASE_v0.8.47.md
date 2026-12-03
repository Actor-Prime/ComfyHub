# ComfyHub v0.8.47

这一版是八条客户反馈：**修复窗口的下载进度不再刷屏**、**AMD 显卡不再被写成 CUDA**、
**点「后台运行」后还能把进度窗口找回来**、**修复时的 torch 下载真的能续传、也能暂停**、
**「安装组件」阶段 pip 自己下载时也有进度条**、**生成工具台改成「先选工作流」并处理模型缺失**、
**插件横幅不再把「可选节点没启用」报成「插件加载失败」**、
**设置页「模型库顶部常显选装组件包」开关删掉**。

---

# 一、下载进度改成命令行式单行刷新

客户场景：A 卡机器点「修复 PyTorch」，要下 608MB 的 ROCm torch wheel。客户截图里日志区是这样：

```
↓ torch-2.10.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl: 1.0/608.6 MB (0%)
↓ torch-2.10.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl: 2.0/608.6 MB (0%)
↓ torch-2.10.0+rocm7.14.0a20260611-cp313-cp313-win_amd64.whl: 3.0/608.6 MB (0%)
```

每 2 秒一行，10 分钟几百行；608MB 的 1~3MB 连 1% 都不到，百分比一直钉在 `(0%)`。
**实际在正常下载**，但用户看到的是「一屏一模一样的 0%、还在疯狂刷」——判定成卡死，
然后来反馈。这是显示问题，不是下载问题。

## 改后

同一行原地刷新，条 + 速度 + 预计剩余时间：

```
↓ torch-2.10.0+rocm7.14.0a…in_amd64.whl: 120.0/608.6 MB (19%) [███░░░░░░░░░░░] 5.4 MB/s ETA 01:30
```

- 日志区只留一条进度行，往下滚的是真正有信息量的行（换源、安装、自检）；
- **速度**取最近 12 秒滑动窗口，**ETA** = 剩余 ÷ 速度，超过 1 小时显示 `ETA >1h`；
- 换文件自动新起一行；换源重下导致进度回退时清空采样，不显示负速度、不给离谱 ETA；
- 中间夹了别的输出（如「== 安装组件」）后，同名进度再出现会新起一行，不覆盖那条输出；
- 文件名中间省略：前 24 格 + `…` + 后 12 格（扩展名连点一起留着），**按显示宽度算**，
  汉字算 2 格 —— 中文名、中英混排都不会撑破窗口；进度条 14 格。
  按实测算过预算：默认 760×430 窗口日志区视口 710px、Consolas 9pt 半角 7px/汉字 12px，
  最坏形态（100% + 速度 + ETA）= 98 字符 **686px ≤ 702px 预算**，右边界不会被裁、
  也不会冒出横向滚动条（初版文件名留 55 字符、条 18 格时是 117 字符 819px，速度和 ETA 正好被裁到屏幕外）；
- **拿不到 Content-Length 的镜像**（chunked，只报「↓ 文件: 12.3 MB」）同样原地刷新：
  画不出条、算不出 ETA，只显示已下载 MB 与速度，不会再变成每 2 秒追加一行。

## 不影响任何下载逻辑

- 下载本体（分段、多线程、断点续传、换源、暂停取消）一行没动；
- `app/bootstrap.py` 输出的日志格式**没动**，仍然是一行纯文本；
- 渲染后的行仍以 `↓ 文件名: 已下/总量 MB (p%)` 开头 —— 修复窗口的总体百分比
  （`FixWorker._DL_RE`）、阶段识别（`FixWorker._track`）、组件卡片下载提示
  （`ComponentCard._on_log`）三处解析全部照旧吃下，只是括号后面多了进度条/速度/ETA。

**显示改坏了大不了难看，坏不到下载。**

## 测试

`tests/test_dl_progress_bar.py`（104 条）：进度条渲染、进度行解析（含无总量 chunked 形态）、
**回归主项**——渲染行仍被 `_DL_RE` / `_track` / `ComponentCard._on_log` 正确吃掉、
速度与 ETA 数值（含 3599 / 3600 / 7260 边界）、换文件不串速度、回退不出负速度、噪声丢弃、
**像素级行宽**（真 Consolas 9pt + 真主题：64 字符 torch 名 686px、中文长名 662px、
中英混排 673px，全部 ≤ viewport-8 且 hscroll=0）、原地刷新（同文件多条只占 1 行、
逐 block 核对两条普通行没被吃掉、无总量 10 条只占 1 行、全程无 `\r`）。

另跑 `tests/test_llm_download_ctl.py`（52）、`tests/test_local_llm.py`（48）、
`tests/test_comp_bar_visibility.py`（32）确认下载与组件卡片行为未被影响。

---

# 二、AMD 显卡显示 ROCm，不再显示 CUDA

客户场景（同一台 AMD Radeon 780M 核显机器）：环境管理页整列写着「PyTorch CUDA」，
显卡驱动项是红字「非 N 卡，暂用 CPU 模式」，可客户装的分明是
`torch-2.10.0+rocm7.14.0a...-win_amd64.whl`，于是他直接问「AMD 的显卡应该是显示 ROCm，不是 CUDA」。

## 为什么会这样

ROCm 版 torch 在 Python 侧**把 HIP 伪装成 CUDA**：`torch.cuda.is_available()` 为真、
`get_device_name(0)` 返回 AMD 卡名。原检测只看 `cuda.is_available()`，于是：

- ROCm 环境被显示成「CUDA 可用（AMD Radeon 780M Graphics）」；
- 检测项标题写死「PyTorch CUDA」，AMD 机器上怎么看怎么错；
- 驱动项对非 N 卡一律判「非 N 卡，暂用 CPU 模式」——可 780M 明明有 ROCm 路径
  （gfx1103 走 gfx1100 家族内核 + `HSA_OVERRIDE_GFX_VERSION`），等于把可用的加速藏起来。

## 改后

- **唯一判据是 torch 自己**：`torch.version.hip` 有版本号 = ROCm 版，`torch.version.cuda` 有版本号 = CUDA 版，
  两者都空 = CPU 版。显卡厂商只决定「默认该叫什么」，装错版本照样如实报（AMD 机器上装 CUDA 版也会说 CUDA）；
- 检测项标题/说明按后端换：AMD →「PyTorch ROCm · 检测 ROCm（HIP）是否可用 GPU 加速」，
  N 卡 →「PyTorch CUDA」（原文案），都没认出来 →「PyTorch 加速」；
- 检测结果：`ROCm 7.14.0a20260611 可用（AMD Radeon 780M Graphics）`；
  CPU 版 torch 落在 AMD 机器上会明确写「是 CPU 版 → 可装 ROCm 版」，而不是含糊的「仅 CPU」；
- 显卡驱动项按卡说话：
  - AMD 官方支持（RX 7000/9000 等）→ 绿「ROCm 官方支持（gfx1100）→ 可装 rocm wheel」
  - 780M 这类家族内核卡 → 绿「ROCm 可试（gfx1103 → gfx1100 家族内核，需实测）」
  - RDNA2 及更早（Windows 无 ROCm）→ 红「gfx1030 不支持 Windows ROCm → DirectML / CPU 模式」
  - 文案里**彻底删掉「非 N 卡」**这种以 NVIDIA 为默认视角的说法；
- 修复窗口标题也跟着走：AMD 机器是「正在修复：PyTorch ROCm」；
- 顺手修了 AI 环境摘要：原来只读 `version.py` 的 `cuda=`，AMD 机器的 ROCm 版被摘要成「CPU 版」，
  现在读 `hip=` 并显示「torch 2.10.0（ROCm 7.14）」。

## 不动安装逻辑

变体选择早在 0.8.44/0.8.45 就按显卡走 `rocm_plan`（AMD → `rocm-gfx1100` 等），
这次只改「显示出来的名字和判断文案」，装什么包、走哪个 index 一行没动。

## 测试

`tests/test_env_backend.py`（78 条）：后端判定（hip 优先、None/空串安全）、标题与说明文案、
检测结果五种形态、显卡驱动状态七种卡型（含 780M 真实链路 `amd_arch_of → rocm_plan → driver_status`）、
修复窗口标题、**检测线程的单行 `|` 解析**（ROCm / CUDA / CPU / 空输出四种输入，
防空行被过滤导致字段错位）、环境页标题动态改名（切 AMD/切 N 卡/预置，其它项不许动、
修复按钮仍绑索引 3）、ai_env 读 `hip=`。

变异验证：把 `accel_backend` 改成忽略 hip → 8 条红；把 `_apply_backend` 改成空操作 → 5 条红。

另跑 `tests/test_fix_start.py`（7/7，修复按钮接线）、`tests/test_dl_progress_bar.py`（104）、
`tests/test_lang_switch.py`（10/10，新增词条双语往返一致）。

---

# 三、「后台运行」之后能再把修复窗口打开

客户场景：ROCm torch 下到 8%，点了右下角「后台运行」——窗口关闭，之后**没有任何入口**能再看进度
（客户原话：「设置成后台之后，没办法再打开这个窗口，怎么解决」）。608MB 的包加上解压要十几分钟，
用户只能干等，还容易以为卡死。

## 改后

- 窗口只是**隐藏**，不销毁：日志、阶段、百分比全在，随时能原样叫回来；
- 环境检测页顶部常驻**「修复进度」入口**：
  - 修复中 → `⏳ 修复进度 28%`（跟着真实进度走）
  - 成功 → `✅ 修复完成`（绿）/ 失败 → `❌ 修复失败`（红），点一下看完整日志
- 收起窗口的瞬间弹一条提示：**「安装转到后台继续；环境检测页顶部的「修复进度」可随时再打开」**
  ——不让用户自己去猜入口在哪；
- 修复完成时窗口在后台：
  - 主窗可见 → 底部 toast 提示
  - 主窗已缩到托盘 → 托盘气泡提示（否则用户根本看不到完成）
- 顺手堵两个并发坑：
  - 修复中再点「修复」只把窗口叫回来，**不会起第二个 pip**（两个进程同时写同一个
    site-packages 会把环境装坏，事后极难查）；
  - 修复中点「采集检测」不再并发探测（会读到半装的 torch，测出「未安装/损坏」误导用户），
    改为提示「正在修复中，完成后会自动重新检测」。

## 测试

`tests/test_fix_reopen.py`（27 条）：开始即有入口、百分比跟着走、后台运行只是隐藏（对象/日志还在）、
入口能重新打开、X 关窗同一条路径、修复中重复点击不并发（worker 只跑 1 次）、
修复中不并发检测、完成/失败态留在入口上、后台完成提示（toast / 托盘两条分支）。

变异验证：`hideEvent` 不发信号 → 2d 红；去掉「修复中」早退 → 3a/5e 红
（第一版测试没恢复按钮 enabled，`click()` 根本不发信号，变异测不出来，已补）。

---

# 四、修复时的 torch 下载：续传真的生效，还能暂停/取消

客户截图里 608MB 的 ROCm torch 下到 8/609MB，问「这个没有做断点续传吗？」。
**断点本来就有**（`.part` + HTTP Range，落在 `<工具目录>/wheels/`，
关软件、断电、闪退都不会清），但有三处让它「看起来没有」。

## 1. ROCm 每天出新构建，断点被换文件名甩掉 ← 真正的原因

AMD nightlies 的 wheel 名字里带构建日期：`torch-2.10.0+rocm7.14.0a20260611-…whl`。
原来每次都从索引里取**最新构建**，于是：

- 今天下到 400MB 断网/关机；
- 明天再点「修复」，构建变成 `a20260612`，目标文件名变了；
- 昨天的 `torch-…a20260611….part` 谁都认不出来 → 从 0 开始。

现在：本地已有某个构建的 `.part`（≥8MB）或完整 wheel，就**锁定那个构建**，
不再追最新；日志直说「沿用上次没下完的构建」/「本地已有断点 40.0MB，接着续传」。
旧构建在 S3 上仍可下载（实测几个月前的都还在），下完这一次，下次自然用上最新。

## 2. 下好的 wheel 也不复用

ROCm 源不提供 sha256，而复用条件是 `sha and sha256 一致` —— 对 ROCm 恒假，
638MB 下完、装完，下次修复还重下一遍。现在 `dest` 存在即复用
（`dest` 只会在「长度校验通过」后才由 `.part` 改名而来，存在即完整）。

## 3. 窗口上没有暂停/取消

0.8.46 只给组件包/模型下载做了暂停取消，修复窗口还是只能干等。现在底部：

```
[进度条]  [暂停]  [取消]  [后台运行]
```

- **暂停**：协作式叫停（不是强杀线程），`.part` 原样保留；入口变成「▶ 继续修复」，
  点一下**同一个窗口**接着下，日志不清空；
- **取消**：确认后停下并删掉 `.part`（完整 wheel 不动 —— 那是值得留的缓存）；
- 暂停/取消**不再走「修复失败」分支**（原来会被当成失败弹红警告，还触发自动重测）；
- 暂停后不会顺手回退 CPU 版（那会真的装个 CPU 包，把刚下的进度上下文全烧掉）；
- 阶段 4/5（pip 安装、自检）暂停按钮自动禁用 —— pip 自身没有协作式停止点，
  给了按钮也是骗人。

## 4. 顺带：AMD 源开分段下载

实测 `rocm.nightlies.amd.com` 是 S3 + CloudFront，`Accept-Ranges: bytes`、
Range 请求正常返回 206，加入分段白名单。638MB 的包不再单连接跑十几分钟。

## 测试

`tests/test_torch_resume.py`（49 条）：本地断点优先锁定旧构建（8MB 阈值、完整 wheel、
最新构建自己有断点、单候选/目录缺失等边界）、`control` 透传到下载器、
无 sha 也复用完整 wheel、半截 `.part` 不算完整、暂停不回退 CPU（带「真失败仍回退」对照）、
暂停/取消按钮与信号、安装阶段禁用暂停、暂停与取消文案不混、**页面级**暂停后
「继续修复」确实起了新线程且换了新的控制对象。

变异验证：不锁定本地断点 → 3 红；无 sha 不复用 → 1 红；worker 不区分暂停 → 2 红；
暂停仍回退 CPU → 2 红。

回归：`test_fix_reopen` 27、`test_env_backend` 78、`test_dl_progress_bar` 104、
`test_lang_switch` 10/10、`test_fix_start` 7/7、`ui_click_matrix` 70/70。

---

# 五、「安装组件」阶段 pip 自己下载时，界面上看不到进度

客户截图（2026-12-03）：阶段 **4/5 安装组件 78%**，日志最后一行是
`Downloading torch-2.15.0-cp313-cp313-win_amd64.whl (126.7 MB)`，
之后画面一动不动 —— 126MB 从公网拉，客户完全不知道下了多少，问
「这个没有进度条不知道下载了多少，你看看之前那个修复有没有解决这个问题」。

**没有解决，而且是两条不同的链路：**

| 下载来源 | 日志样子 | 之前的状态 |
|---|---|---|
| 我们自己的 download_multi（预下载 wheel） | `↓ 文件: 已下/总量 MB (p%)` | 0.8.47 第一条已改成单行进度条 ✅ |
| **pip 自己下载**（依赖、预下载没覆盖到的包） | `Progress <字节> of <字节>` | 这些行被**直接丢弃** ❌ |

`bootstrap.pip_install()` 早就支持了：`--progress-bar raw` 让 pip 输出逐行
`Progress <got> of <total>`，再由 `_ProgFeed` 节流渲染成
`↓ 53% 68.2/126.7 MB 3.4 MB/s`，交给 `prog` 回调。
但 `FixWorker` 调 `install_torch_for_gpu()` 时**压根没传 prog** —— 整条通路
等于没接，进度行全被扔掉。

## 改法

- `FixWorker` 把 `prog=self._on_pip_prog` 传下去；
- `_on_pip_prog` 把 pip 自己的百分比映射到总进度 78%→92%（阶段 4→5 这一段），
  顶部实时显示 `↓ 53%  68.2/126.7 MB  3.4 MB/s`，总进度条跟着动；
- pip 换下一个包（pip 自己从 0% 重新数）时总进度**不回退**，只换文案；
- `Downloading xxx.whl (126.7 MB)` 这行给一条无百分比的占位
  （`安装中 · torch-2.15.0 126.7 MB`），免得 pip 出第一条 Progress 之前还是空窗；
- 顶部是 UI 字体，`░` 在部分字体里缺字会渲染成空方框，所以 bar 段在顶部被剥掉，
  只留数字，进度由下面的总进度条表达（日志区是等宽字体，照旧带 bar）；
- **顺带修一条静默路径**：清单解析失败时的「回退直连 pip」原来是
  `subprocess.run(capture_output=True)` —— 整个 pip（含几百 MB 下载）期间
  日志区一个字都不出，结束后才一次性吐 10 行。现在也走 `pip_install`
  （流式 + 进度条）。

## 测试

`tests/test_pip_torch_progress.py`（26 条）：prog 是否真的传给
`install_torch_for_gpu`、prog 事件是否到 UI、78/85/92 三个点的映射、
换包不回退、空输入不炸、`Downloading` 行识别与文案（去掉 `-cp313…` 噪音）、
顶部不出现 `█░` 方块、`Progress 123 of 456` 不被误当成我们的 `↓` 行、
回退路径必须走 `pip_install` 且透传 prog。

变异验证：不传 prog → 3 红；回退路径改回 `subprocess.run` → 4 红；
`_on_pip_prog` 不映射百分比 → 3 红。

（`test_pip_progress.py` 38 条同步把断言从 `⏳` 改成 `↓`。）

---

# 六、生成工具台：先选工作流，再谈界面；模型缺失不再靠猜

客户提问（2026-12-03）：**「工作台是基于工作流来的，工作流又要根据模型来，要是工作流的
模型缺失，那怎么办？要不做一个流程，生成里面是选择工作流来生成，而不是直接生成。」**

这是老流程的硬伤：只给一句描述，AI 只能**自己编**节点和模型名。生成出来的工具台看着
挺像，一跑就崩——节点参数对不上、模型根本不存在。客户还得回来问「为什么出不了图」。

## 改法：把工作流当事实，AI 只写外壳

```
选工作流（扫描实例里已跑通的）→ 立刻算模型是否齐全 → 描述界面 → 生成
```

- 「生成工具台」对话框新增**工作流下拉**（本地 user/default/workflows + 官方模板，
  最多 200 项，默认选中最近改过的那个，不再默认停在「不依赖」——那会让下拉空成
  「还没有工作流」，看起来像软件坏了）；
- 选完当场显示 `9 个节点 · 3 个模型 · 缺 3 个（悬停看清单）`，清单给到
  「文件名 → models/哪个子目录」；
- 系统提示词追加一段**硬约束**：节点图照抄、class_type 与连线不许改、模型名只能从
  实例里真实存在的清单里挑、缺失的模型原样保留而不是换个"差不多的"顶替；
- 生成结果写进注册表：`workflow: {name, title, requires:[{file,dir,ok}], missing:[]}`。

## 模型缺失的三个处置点

| 时机 | 行为 |
|---|---|
| 生成前 | 立刻算出缺哪些、该放哪个目录；**不阻断生成**（工具台是外壳，模型可以后补），日志里明写缺几个 |
| 卡片上 | 多一行 `工作流 Krea2 Turbo 文生图 · 缺 2 个模型`，黄色；悬停看完整清单 |
| 启动时 | 实时重新比对（模型可能后来补上了，注册表快照会过期），缺则 toast 说明「能打开但出不了图」，并把快照改准；工具台自己也必须报 `model.missing`，页首黄条直接写「缺 1 个模型：xxx → 放到 models/vae」 |

## 顺带做个样板

`Krea2 灵感工坊`（`toolbenches/tb_krea2`）就是按这套流程做出来的：Krea 2 Turbo/Raw
两个版本、10 个灵感模板、画幅/分辨率/创造力/种子/张数、单行进度、历史与种子复现。
它的适配层严格按官方 Krea2 模板的节点拼图，`config.json` 里带 `workflow.requires`，
所以模型缺了页首会直接点名。

## 测试

`tests/test_toolbench_wf.py`（27 条）：提示词是否真的加了硬约束段、user 里是否带
节点构成/模型清单/槽位、`workflow_context` 的三种状态（齐全 / 缺失 / 未核对——没有实例
目录时**不许谎报缺**）、`bench["workflow"]` 落库、缺模型不阻断、空描述+工作流放行、
空描述+无工作流仍报错。

变异验证：不判缺失模型 → 6 红；忽略工作流提示词段 → 2 红；不写 `bench.workflow` → 3 红。

回归：`test_toolbench_gen` 76、`test_toolbench_ui` 92/92、`test_lang_switch` 10/10。

---

# 七、插件横幅误报：把「节点没启用」报成「插件加载失败」

客户截图：启动后横幅写「2 个插件加载失败（ComfyUI-KJNodes、comfyui_controlnet_aux），
缺 onnx、sageattention、triton · 多半是插件依赖没装全，可一键补装」。

进日志核对，**两个插件都加载成功了**：

```
[WARNING] KJNodes: PatchTritonVAE node could not be imported. PatchTritonVAE will be unavailable.
[WARNING] Warning: Could not load sageattention: No module named 'sageattention'
[WARNING] WanVideoWrapper WARNING: FantasyPortrait nodes not available: No module named 'onnx'
...
0.2 seconds: F:\ComfyUI-aki-v3\ComfyUI\custom_nodes\comfyui_controlnet_aux
```

- KJNodes 只是 `PatchTritonVAE` 一个节点 import 失败，`__init__.py` 里 try/except 住了，
  其余节点照常注册；
- onnx / sageattention 是 WanVideoWrapper 的可选节点/加速后端警告，被「就近归属」
  挂到后面刚启动的 controlnet_aux 头上（它连打三行 `<路径] | INFO -> Using ...`）；
- 这三个包**都不在插件 requirements.txt 里**，点「一键补装」等于点了个寂寞。

## 根因三条

1. **没区分「插件挂了」和「插件活着、个别节点没启用」**：`will be unavailable` /
   `nodes not available` / `Could not load <pkg>` 这类「软失败」被当成整插件失败；
2. **就近归属找过头**：向后扫 8 行遇到「正常启动信息」也不收手，撞上别的插件就认；
3. **ANSI 色码没剥**：日志行其实是 `\x1b[1m\x1b[33m[WARNING]\x1b[0m`，
   `^\[WARNING\]` 这类锚点全对不上，自报名（`WanVideoWrapper WARNING:`）也认不出。

顺带修掉目录名带尾巴：旧正则把 `comfyui_controlnet_aux]` 连右方括号一起当插件名。

## 改后

- **软失败单独归类**（`partial`）：整块 traceback 一起标记为已消费，不再反算成整插件失败；
- 软失败**不上横幅**、不推「一键补装」，只写进 `app.log`（客服排查「某个节点怎么没有」）
  和硬失败横幅的 tooltip；
- 硬失败（`Cannot import` / `IMPORT FAILED` / `Error loading` / `FATAL ERROR`）照报，
  XB_ToolBox 那种「插件自己 catch 后打 FATAL ERROR + 另一行模块名」的老现场仍然捞得到；
- 就近归属遇到 `| INFO ->` / `Loaded N nodes` / `已就绪` 这类正常启动信息就收手。

## 测试

`tests/test_plugin_log_soft.py`（37 条）：客户原样日志（带色码）→ 不再报失败、
不推补装、不牵连 controlnet_aux；triton/onnx/sageattention 落进 `partial` 且归属正确；
真失败（GGUF 缺 gguf、IMPORT FAILED、XB_ToolBox 缺 cv2）照报；软硬同名时软失败让位；
进程层端到端不触发横幅回调但写进 `app.log`。

回归：`test_plugin_log_hint` 28、`test_plugin_deps` 55、`test_plugin_ops` 15、
`test_plugin_deps_guard` 64（顺手修掉它两处陈旧桩：`prog=` 关键字、`win.close()` 弹模态卡死）。

---

# 八、删掉「模型库顶部常显选装组件包」开关

客户原话：「这个模型库顶部常显选装组件包删掉，用户需要他会自己下，没必要搞这些。」

0.8.46 的做法是把它藏起来（默认不展开 + 设置页给一个常显开关），这一版直接**去掉这个选项**：

- 设置页「外观」里那一行勾选框连同 `show_comp_packs` 一起删了（`_collect_settings`、
  `_SAVE_LABELS`、配置默认值与 sanitize 归一、保存后同步模型库按钮的那段，全部清掉）；
- 模型库标题行的「选装组件」chip 保留，但**每次都从收起状态开始**，只做本次会话临时显隐，
  不落盘；
- 老配置里残留的 `show_comp_packs` 原样留着不报错，但不再参与任何判定（谁也不会
  因为历史配置启动就冒出那张 28.2GB 卡片）。

## 测试

`tests/test_comp_bar_visibility.py` 改写成「开关已删」的语义（32 条）：老配置残留 `True`
也不显示、设置页没有 `ck_comp_bar` 且不再收集该键、默认配置无此键、`_save()` 不再动
模型库按钮、`ComponentBar` 构造即带 parent（仍不闪浮窗）；chip 点开/收起、
隐藏时刷新不扫盘等原有护栏全保留。

顺手修掉 `tests/test_config_guard.py` 的陈旧断言：它要求 `instances` 逐字 round-trip，
但 0.8.x 起 `_sanitize_instance` 会补默认字段 —— 现在只看 `id`（BOM 没让数据丢即可）。
