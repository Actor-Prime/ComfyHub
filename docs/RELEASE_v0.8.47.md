# ComfyHub v0.8.47

这一版是两条客户反馈：**修复窗口的下载进度不再刷屏**，**AMD 显卡不再被写成 CUDA**。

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

`tests/test_env_backend.py`（74 条）：后端判定（hip 优先、None/空串安全）、标题与说明文案、
检测结果五种形态、显卡驱动状态七种卡型（含 780M 真实链路 `amd_arch_of → rocm_plan → driver_status`）、
修复窗口标题、**检测线程的单行 `|` 解析**（ROCm / CUDA / CPU / 空输出四种输入，
防空行被过滤导致字段错位）、环境页标题动态改名（切 AMD/切 N 卡/预置，其它项不许动、
修复按钮仍绑索引 3）、ai_env 读 `hip=`。

变异验证：把 `accel_backend` 改成忽略 hip → 8 条红；把 `_apply_backend` 改成空操作 → 5 条红。

另跑 `tests/test_fix_start.py`（7/7，修复按钮接线）、`tests/test_dl_progress_bar.py`（104）、
`tests/test_lang_switch.py`（10/10，新增词条双语往返一致）。
