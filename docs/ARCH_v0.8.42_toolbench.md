# ComfyHub v0.8.42 增量架构设计：显卡监控栏 · 插件更新回滚 · 端口误报修复 · H3 文案 · 工具台

> 本文只描述 0.8.41 → 0.8.42 的增量。六项任务规格由主理人与用户定稿，本文照此设计、不扩大范围。
>
> 上游输入：主理人任务说明（六项规格，验收语义以其中文案为准，本文不重复抄写，只引用要点）
> 设计蓝本：《AI 工具工作台 · 通用制作手册 v1》（`F:\WorkBuddy\2026-11-22-02-05-58\.workbuddy\tmp_ai_workbench_manual.txt`，3379 行，下称「手册」），参照实现 `F:\ComfyStudio`（app.py ~700 行后端 + web/ 单文件前端 + config.json + data/studio.db）
> 已核实的既有代码：`sysinfo.py`(128) / `process.py`(700+) / `proc_manager.py`(185) / `plugins_page.py`(1400+) / `plugin_log.py`(220) / `main_window.py`(1400+) / `settings_page.py`(1600+) / `config.py`(310) / `instance.py`(170) / `ai_assist.py`(430) / `nav.py`(8) / `i18n_en.py`(1908) / `README.md` / `.gitignore` / `workers.py`(438)
> HEAD = 34fb52a（v0.8.41 已发布），工作区干净。

---

## 0. 结论先行（10 条）

| # | 结论 | 影响 |
|---|---|---|
| 1 | **零新增第三方依赖**。六项全部用 PySide6 + stdlib（zipfile/urllib/subprocess/json）+ 既有 psutil/paramiko | requirements.txt 不动 |
| 2 | 显卡监控栏 = 独立顶层 `Qt.Tool` 窗口（新文件 `app/ui/gpu_monitor.py`），**不进 QStack、不进 NAV**；数据直接复用 `sysinfo.gpu_vram_usage()` 的 3s 缓存（与工作台显卡卡共享，nvidia-smi 不会双倍 spawn） | 主窗只负责装配/销毁，互不耦合 |
| 3 | 插件更新历史是**纯 Python 模块** `app/plugin_update_history.py`（无 Qt），按实例分组存单文件 `update_history.json`、每实例保留 20 批次、原子写；UI 侧新增独立弹窗 `plugin_history_dialog.py` | 可被脚本测试直测 |
| 4 | 端口误报修复**只改 `process.py` 一处启动分支**：占用 → 等 1.5s 重测 → 仍是「python 映像且不在管」→ `kill_tree` 清残留后**用回原端口** → 仍被占才顺延，且日志报出占用者映像名 | 与 `scan_orphans` 同一套判定，不引入新机制 |
| 5 | 工具台**不进 config.json**（v0.8.40 教训：配置只放全局开关）。数据全部落 `<数据根>/toolbenches/`：注册表 `registry.json` + 每台一个目录；config.json 由工具台自己持有（手册 §10.1） | config schema 零改动，升级不迁移 |
| 6 | 工具台生成用**既有 AI 通道**（settings 的 ai_base_url/key/model，走 `ai_assist._post_chat` 同链路，新包装 `toolbench_gen.ask()`），生成走「staging 目录 → 五道结构校验 → 原子改名入册」，失败删 staging 不留痕 | 半成品永不进注册表 |
| 7 | 工具台启停 = **pythonw 拉起 + `/api/status` 探活 + 端口预探测**（手册 §10.2 四步、坑 #13），pid 记进 registry；停止 = `kill_tree(pid)`（与实例同一清理原语） | 防重复启动靠探活而非 pid 记账（pid 会跨会话失真） |
| 8 | NAV 插入 `("🧰","工具台")` 于 AI 之后 → `nav.py` NAV 枚举同步扩为 `range(10)`；已核对全仓 `NAV.*` 引用均为符号化常量，仅 `tests/walk_model_download.py:107` 用了字面 `widget(4)`（MODELS 在插入点之前，索引不变，不受影响） | 导航改动是低风险的两文件同步 |
| 9 | 任务分解 9 个（T01 基建 + #1~#4 四个独立任务 + 工具台拆 T06~T09 四个子任务），T02~T06 可并行 | 见 §7/§8 |
| 10 | 每个新测试文件都在 T01 一次性补 `.gitignore` 的 `!tests/<名>` 例外（`.gitignore:22` 通配会吞文件） | 避免重复改 gitignore |

---

# Part A · 系统设计

## 1. 实现方案

### 1.1 核心技术难点（六项各自的难点）

| 项 | 难点 | 对策 |
|---|---|---|
| #1 显卡监控栏 | 无边框置顶小窗的三件事：不抢焦点、贴任务栏上方（不是屏幕下方）、多显示器记住停靠屏 | `Qt.Tool \| WindowStaysOnTopHint \| FramelessWindowHint \| WindowDoesNotAcceptFocus` + `WA_TranslucentBackground` + `WA_ShowWithoutActivating`；定位只认 `screen().availableGeometry()`（已扣除任务栏）；停靠屏记 `settings.gpu_monitor_screen`（QScreen.name()） |
| #2 更新记录 | 「更新前旧 commit」必须在 git pull **之前**抓（拉完旧值就丢了）；批次记录要跨 worker 生命周期合成 | UpdateAllWorker 循环前先 `git_repo_info()` 抓旧值，pull 后再抓新值，整个批次在 worker 末尾一次写盘 |
| #2 回滚 | 回滚到「任意旧 commit」要 fetch（对象可能不在本地）；回滚本身要记账（可再滚回去） | 复用既有 `git_checkout_ref`（内部已 fetch+checkout，接受 sha/ref），回滚作为 action="rollback" 的新批次入册 |
| #3 端口误报 | 启动在 **UI 线程同步路径**上，「等 1~2 秒重测」不能无限阻塞；「清残留」不能误杀手动启动的 python | 等待仅发生在「端口被占」这一低频分支（1.5s，可接受）；kill 判定 = python 映像 **且** PID 不在 `running_pids()`（与 `scan_orphans` 同一 exclude 集合） |
| #4 H3 文案 | `summarize()` 输出是动态拼接串，i18n 整句查表注定查不到 | 追加句作为**独立静态片段**入 EN_DICT；动态前半句不入表（既有惯例：表格行/日志等动态文案不翻译） |
| #5 工具台 | 最大风险是「AI 生成的半成品直接落盘」和「pythonw 孤儿进程」 | 生成走 staging + 五道结构校验 + 原子改名，失败即删；启停靠 `/api/status` 探活判定真实状态，pid 仅作 kill 线索 |

### 1.2 选型

| 关注点 | 选型 | 理由 |
|---|---|---|
| 监控栏窗口类型 | `Qt.Tool` 顶层 QWidget | 不占任务栏按钮、不进 Alt-Tab；无边框+半透明是既有主题体系支持的形态 |
| 更新历史存储 | 单 JSON 文件 + 原子写（tmp + `os.replace`） | 数据量极小（20 批次×每批 ~20 插件）；与 `update_history.json` 规格字面一致；无需 SQLite |
| 工具台注册表 | `<数据根>/toolbenches/registry.json` | 手册 §10.1「外置一切可变项」；与实例 config 分离，升级零迁移 |
| 工具台存储根 | `paths.data_root()/toolbenches/`（config 同级数据目录，任务已建议） | 便携模式随程序走、普通模式随 %APPDATA% 走，删数据即清空 |
| 工具台进程 | `subprocess.Popen(pythonw, app.py, cwd=dir, creationflags=CREATE_NO_WINDOW\|DETACHED)` | 手册 §10.2：pythonw 无控制台、DETACHED 不随 ComfyHub 退出被带走 |
| 工具台探活 | `urllib.request` GET `http://127.0.0.1:<port>/api/status`，1s 超时 | 手册坑 #13：先探活再决定起不起；stdlib 零依赖 |
| 工具台 AI 通道 | 复用 `ai_assist` 底层 `_post_chat`（新包装 `toolbench_gen.ask()`） | 与 AI 助手同通道同配置，无新配置面 |
| 生成产物校验 | `json.loads` + `compile(app.py)` + 路径/存在性断言 + 端点字符串检查 | 纯静态校验，不执行生成代码（安全底线） |
| 工具台删除 | 复用 `PluginsPage._trash_dir` 的 PowerShell 回收站原语（提升为 `app/shell.py::trash_path` 共享） | 与插件卸载一致：可恢复，不永久删 |

### 1.3 分层与边界约束（本版硬约束）

```
UI 层（Qt）                app/ui/pages/toolbench_page.py · app/ui/toolbench_gen_dialog.py
                            app/ui/gpu_monitor.py · app/ui/plugin_history_dialog.py
                            —— 只做展示/交互，业务一律下沉
────────────────────────────────────────────────────────
服务层（无 QtWidgets）       app/toolbench_registry.py   注册表/校验/导入（可 import app.process 的
                            QtCore 部分，因为 kill_tree/port_in_use 在同模块——见 §9 注）
                            app/toolbench_ops.py        端口探测/启停/探活
                            app/toolbench_gen.py        提示词/AI 调用/解析/落盘校验
                            app/plugin_update_history.py 更新历史读写（纯函数）
                            —— 禁止 import QtWidgets（widgets），可被脚本测试直测
────────────────────────────────────────────────────────
既有复用                    app/process.py（kill_tree/port_in_use/process_image_name）
                            app/instance.py（git_pull_dir/git_repo_info/git_checkout_ref）
                            app/sysinfo.py（gpu_vram_usage）  app/ai_assist.py（_post_chat）
                            app/paths.py（data_root）  app/workers.py（swap_worker）
```

**三条硬规矩在本版的落点**（手册 §2，生成的工具台必须遵守，ComfyHub 侧负责在提示词与校验中强制）：
1. 前端无工具内部名 → 生成提示词明令 + 校验时对 `web/index.html` 做违禁词软检查（warning 不 fatal）；
2. 后端无界面文案 → 生成提示词明令（后端只回 `{ok, ...}` 结构化数据）；
3. 适配层唯一知情 → 生成提示词要求把节点/字段知识集中在 app.py 顶部表区。

---

## 2. 文件清单

### 2.1 新增（9 个源码 + 7 个测试）

| 相对路径 | 职责 | 所属任务 |
|---|---|---|
| `app/ui/gpu_monitor.py` | 显卡监控栏顶层窗口 GpuMonitor | T02 |
| `app/plugin_update_history.py` | 插件更新历史读写（纯 Python） | T03 |
| `app/ui/plugin_history_dialog.py` | 「📋 更新记录」批次弹窗 + 回滚入口 | T03 |
| `app/toolbench_registry.py` | 工具台注册表/目录校验/导入/回收站删除 | T06 |
| `app/toolbench_ops.py` | 工具台端口探测/pythonw 启停/探活/日志尾 | T07 |
| `app/toolbench_gen.py` | 一句话 → 完整工具台代码（AI + 校验 + 原子落盘） | T08 |
| `app/ui/pages/toolbench_page.py` | 「🧰 工具台」页（卡片列表/启停/管理） | T09 |
| `app/ui/toolbench_gen_dialog.py` | 生成工具台对话框（描述输入 + 流式日志） | T09 |
| `app/shell.py` | `trash_path()` 回收站原语（自 plugins_page 提升） | T06 |
| `tests/test_gpu_monitor.py` | 监控栏回归 | T02 |
| `tests/test_plugin_update_history.py` | 更新历史回归 | T03 |
| `tests/test_port_reclaim.py` | 端口顺延/残留清理回归 | T04 |
| `tests/test_plugin_log_hint.py` | H3 文案回归 | T05 |
| `tests/test_toolbench_registry.py` | 注册表/导入校验回归 | T06 |
| `tests/test_toolbench_ops.py` | 启停/探活回归（桩 urllib/subprocess） | T07 |
| `tests/test_toolbench_gen.py` | 生成解析/校验/回滚回归（桩 AI） | T08 |
| `tests/test_toolbench_ui.py` | 工具台页 + 导航回归 | T09 |

### 2.2 修改（9 个）

| 相对路径 | 改动点 | 所属任务 |
|---|---|---|
| `app/config.py` | `APP_VERSION="0.8.42"`（:1）；`_SETTINGS_DEFAULTS` 加 `gpu_monitor_enabled/gpu_monitor_screen`（:221）；`_sanitize_settings` 补 bool/str 归一（:231） | T01 |
| `README.md` | :40 承诺 portable.zip → 只提安装包（连同 :38-45 与「解压即用」冲突的措辞，最小一致化） | T01 |
| `.gitignore` | 批量补 `!tests/<新测试名>` 例外（:22 通配会吞） | T01 |
| `app/ui/pages/settings_page.py` | 「界面」组加 `ck_gpu_mon` 复选（:456 区域）；`_collect_settings` 加字段（:310）；`_SAVE_LABELS` 加标签（:1550） | T02 |
| `app/ui/main_window.py` | 装配/销毁 GpuMonitor、`sig_saved` 联动开关（:423/:438 区域）、`closeEvent` 收尾（:1410） | T02 |
| `app/ui/theme.py` | `#GpuMonitor` QSS（深/浅两套） | T02 |
| `app/ui/pages/plugins_page.py` | UpdateAllWorker 前后抓 commit + 记批次（:45-61）；工具栏加「📋 更新记录」（:298-314）；⚠ 悬停补回滚提示（:470-497）；切版本/回滚记账与「暂勿点更新」提示（:1016-1078） | T03 |
| `app/process.py` | `port_holders()`/`classify_port_holds()` 新助手；`ComfyProcess.start` 端口分支重写（:612-633）；`__init__` 加 `managed_pids` 回调（:519） | T04 |
| `app/proc_manager.py` | `ComfyProcess()` 构造传 `managed_pids=self.running_pids`（:30） | T04 |
| `app/plugin_log.py` | `summarize()` :218 追加模型仓库提示句 | T05 |
| `app/i18n_en.py` | 全部新增静态文案（各任务分别追加，见 §9.1） | 各任务 |
| `app/ui/nav.py` | NAV 枚举插 TOOLS → `range(10)`（:8） | T09 |
| `app/ui/main_window.py`（T09） | NAV_ITEMS 插 `("🧰","工具台")`（:28）；实例化 toolbench_page 并入 stack（:348-361）；控制台日志前缀正则加「工具台」 | T09 |

> 打包：`ComfyHub.spec` **无需改**——所有新模块都经 `main_window` 常规 import 链可达，PyInstaller 自动收；打包版需实测 `data_root()` 便携模式下 `toolbenches/` 落点（QA 项）。

---

## 3. 数据结构与接口

### 3.1 类图（数据模型 + 服务类 + 关系）

```mermaid
classDiagram
    class GpuMonitor {
        +__init__(mainwin, cfg)
        +show_dock() None
        +set_collapsed(bool) None
        -_poll() None
        -_reposition() None
        -_ctx_menu() None
        -_on_double_click() None
        +close() None
        -screen_name() str
    }
    class plugin_update_history {
        <<module functions>>
        +path(inst_id) str
        +load(inst_id) list~Batch~
        +begin_batch(inst_id, action) Batch
        +finish_batch(inst_id, batch) None
        +record_plugin(batch, name, dir, old, branch, new, result) None
        +prune(inst_id, keep~20~) None
    }
    class Batch {
        <<dict schema>>
        +id : str
        +ts : ISO8601
        +action : update_all|update|rollback|switch_version
        +plugins : PluginChange[]
    }
    class PluginChange {
        +name : str
        +dir : str
        +branch : str
        +old : str
        +new : str
        +result : ok|up_to_date|fail|rolled_back|switched
    }
    class ToolbenchRegistry {
        +root() str
        +load() list~Bench~
        +add(bench) None
        +update(bench_id, **fields) None
        +remove(bench_id) None
        +resolve_dir(bench_id) str
        +validate_dir(path) (bool, str)
        +import_folder(src) Bench
        +import_zip(src) Bench
        +validate_generated(files) (bool, str[])
        +inject_tool_url(bench, api_base) None
    }
    class Bench {
        <<dict schema>>
        +id : tb_xxxxxxxx
        +name : str
        +desc : str
        +dir : str
        +source : generated|imported
        +port : int
        +depends_inst : str
        +created_at : ISO8601
        +pid : int
        +status : starting|running|stopped|error|unknown
    }
    class ToolbenchOps {
        +status_of(bench) str
        +probe_status(port) bool
        +pick_free_port(prefer) int|None
        +start(bench, python_exe, open_browser) dict
        +stop(bench) dict
        +open_dir(bench) None
        +open_web(bench) None
        +tail_log(bench, n~200~) str
        +resolve_python() str|None
    }
    class ToolbenchGenerator {
        +build_system_prompt() str
        +build_user(desc, port) str
        +ask(settings, desc) dict
        +parse_files(raw) dict
        +stage_and_validate(files, staging) (bool, str[])
        +generate(settings, desc, port) dict
    }
    class ToolbenchPage {
        +on_show() None
        +refresh_list() None
        +_op_start(row) None
        +_op_stop(row) None
        +_op_import() None
        +_op_generate() None
        +_op_delete(row) None
        +_op_log(row) None
    }
    class ToolbenchGenerateWorker {
        <<QThread>>
        +sig_log Signal(str)
        +sig_done Signal(dict)
        +run() None
    }
    class ToolbenchStartWorker {
        <<QThread>>
        +sig_done Signal(dict)
        +run() None
    }
    class UpdateHistoryDialog {
        +__init__(inst_id, on_rollback)
        +load_batches() None
        +_rollback(plugin) None
    }
    class UpdateAllWorker {
        <<QThread>>
        +repos : list
        +run() None
        --抓旧commit/pull/抓新commit/写批次
    }

    GpuMonitor --> "1" sysinfo : gpu_vram_usage()
    GpuMonitor --> "1" mainwin : 打开主窗/读写cfg
    plugin_update_history --> "1..*" Batch : 每实例≤20
    Batch --> "1..*" PluginChange
    ToolbenchRegistry --> "1..*" Bench
    ToolbenchOps --> "1" ToolbenchRegistry : 读写pid/status
    ToolbenchOps --> "1" process : kill_tree/port_in_use
    ToolbenchGenerator --> "1" ToolbenchRegistry : 原子入册
    ToolbenchGenerator --> "1" ai_assist : _post_chat
    ToolbenchPage --> "1" ToolbenchRegistry
    ToolbenchPage --> "1" ToolbenchOps
    ToolbenchGenerateWorker --> "1" ToolbenchGenerator
    ToolbenchStartWorker --> "1" ToolbenchOps
    UpdateHistoryDialog --> "1" plugin_update_history
    UpdateAllWorker --> "1" plugin_update_history
```

### 3.2 配置字段（config.json · settings 扩展）

| 键 | 类型 | 默认 | 归一 | 可见于设置页 | 说明 |
|---|---|---|---|---|---|
| `gpu_monitor_enabled` | bool | `False` | `_as_bool` | ✅ 「显示显卡监控栏」复选 | 开关，默认关 |
| `gpu_monitor_screen` | str | `""` | str() | ❌（运行期由主窗写） | QScreen.name()；空=跟随主窗所在屏 |

> 扩展方式见 §9.2：`_SETTINGS_DEFAULTS` + 控件 + `_collect_settings` + `_SAVE_LABELS` 四处联动；`gpu_monitor_screen` 不进 `_collect_settings`（UI 不编辑），`st.update(pending)` 不会覆盖它——沿用 `remote_output_dir` 既有先例。

### 3.3 文件态 schema

**① `<数据根>/update_history.json`（插件更新历史，按实例分组）**

```json
{
  "version": 1,
  "instances": {
    "inst_ab12cd34": [
      {
        "id": "b_20261208_101502_7f3a",
        "ts": "2026-12-08T10:15:02",
        "action": "update_all",
        "plugins": [
          {"name": "ComfyUI-GGUF", "dir": "F:/.../custom_nodes/ComfyUI-GGUF",
           "branch": "main", "old": "a1b2c3d", "new": "e4f5a6b", "result": "ok"},
          {"name": "ComfyUI-Impact-Pack", "dir": "...",
           "branch": "main", "old": "c9d0e1f", "new": "c9d0e1f", "result": "up_to_date"},
          {"name": "坏插件", "dir": "...", "branch": "main",
           "old": "1112223", "new": "", "result": "fail"}
        ]
      }
    ]
  }
}
```

- `action` ∈ `update_all`（更新全部）/ `update`（单个更新）/ `rollback`（回滚）/ `switch_version`（手动切版本）
- `result` ∈ `ok`（有新提交）/ `up_to_date`（已是最新）/ `fail` / `rolled_back` / `switched`
- 每实例**保留最近 20 批**（超出按插入序裁剪）；写盘 = tmp + `os.replace` 原子替换；文件损坏 → 当空处理并重写。

**② `<数据根>/toolbenches/registry.json`（工具台注册表）**

```json
{
  "version": 1,
  "benches": [
    {"id": "tb_7f3a9c01", "name": "批量抠图台", "desc": "一句话去除背景",
     "dir": "tb_7f3a9c01", "source": "generated", "port": 8770,
     "depends_inst": "inst_ab12cd34", "created_at": "2026-12-08T11:00:00",
     "pid": 0, "status": "stopped"}
  ]
}
```

- `dir` 为相对 `toolbenches/` 的目录名；`pid=0` 表示未记录进程；`status` 为**声明值**，真实状态以 `/api/status` 探活为准（启动时对账，手册 §10.4「已在跑就不重启」）。

**③ 工具台目录布局（手册 §10.1，每台一目录）**

```
<数据根>/toolbenches/
  registry.json
  tb_7f3a9c01/
    config.json      ← 工具台自己的运行配置（host/port/token/llm/tool…），ComfyHub 只在启动前注入 tool.url
    app.py           ← stdlib 单进程后端（手册 §2：手写 if path == "/api/xxx" 路由）
    web/index.html   ← 单文件零构建前端
    data/app.log     ← 工具台自己的日志（pythonw 无 stdout，必须写文件，手册 §10.4）
  .staging/          ← 生成中的临时目录（校验通过才原子改名进上一级）
  .gen_logs/         ← 生成原始输出留档（失败排查用）
```

### 3.4 关键接口签名（服务层 API 契约）

```python
# app/plugin_update_history.py（纯函数，无线程锁：只在 UI 线程/单一 worker 写）
def load(inst_id: str) -> list[dict]                 # 返回批次列表（≤20，新在前）
def begin_batch(inst_id: str, action: str) -> dict   # 生成批次骨架（id/ts/action）
def record_plugin(batch: dict, name: str, dir: str, old: str,
                  branch: str, new: str, result: str) -> None
def finish_batch(inst_id: str, batch: dict) -> None  # 追加 + 裁剪 + 原子写盘

# app/toolbench_registry.py
def root() -> str
def load() -> list[dict];  add(b: dict) -> None;  update(bid: str, **kw) -> None;  remove(bid: str) -> None
def validate_dir(path: str) -> tuple[bool, str]      # config.json/app.py/web/index.html 三件套
def import_folder(src: str) -> dict;  import_zip(src: str) -> dict   # 含 zip-slip 防护
def validate_generated(files: dict) -> tuple[bool, list[str]]         # 五道校验，返回 (ok, warnings)
def inject_tool_url(bench: dict, api_base: str) -> None              # 启动前写 config.json 的 tool.url

# app/toolbench_ops.py
def probe_status(port: int, timeout: float = 1.0) -> bool             # GET /api/status → 200?
def pick_free_port(prefer: int) -> int | None                         # prefer..prefer+10
def start(bench: dict, python_exe: str, open_browser: bool = True) -> dict  # {ok, port, pid, msg}
def stop(bench: dict) -> dict                                         # {ok, msg}
def status_of(bench: dict) -> str                                     # running|stopped|error|unknown
def resolve_python() -> str | None                                    # 共享便携 pythonw → 系统 → None
def tail_log(bench: dict, n: int = 200) -> str

# app/toolbench_gen.py
def ask(settings: dict, desc: str, port: int, log=print) -> dict      # {ok, name, desc, files, msg}
def parse_files(raw: str) -> dict                                     # JSON → files；失败抛 GenParseError
def stage_and_validate(files: dict) -> tuple[str, list[str]]          # 返回 (staging_dir, warnings) 或抛错
def generate(settings: dict, desc: str, inst: dict | None) -> dict    # 一站式：ask→staging→校验→入册
```

---

## 4. 分项设计

### 4.1 #1 显卡监控栏（贴边小条）

**现状**：无任何顶层浮动窗口先例（全仓无 `Qt.Tool`/`WA_TranslucentBackground` 用例）；`sysinfo.gpu_vram_usage()`（`sysinfo.py:46-78`，3s 缓存 `_VRAM_CACHE` :43）自 v0.8.41（34fb52a）起返回 `{used_mb,total_mb,percent,gpu_percent}`，已供工作台显卡卡使用；设置页「界面」组（`settings_page.py:456-548`）无监控栏开关；`main_window.sig_saved`→`_apply_theme`（:423/:438）是设置保存的联动点；`closeEvent`（:1410）是退出收尾点。

**方案**：
1. 新文件 `app/ui/gpu_monitor.py`，类 `GpuMonitor(QWidget)`：
   - 窗口：`setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)`；`setAttribute(WA_TranslucentBackground)` + `WA_ShowWithoutActivating`（双保险不抢焦点）。
   - 定位：`s = self.screen()`（停靠屏解析见下），`avail = s.availableGeometry()`（已排除任务栏），窗口右下角对齐 `avail` 右下角：`move(avail.right()-w+1, avail.bottom()-h+1)`；收起/展开引起宽度变化时 `_reposition()` 重贴。
   - 内容：单行 `QLabel`，文案 `GPU 使用率 {gpu_percent:.0f}% · 显存 {used:.1f}/{total:.1f} GB`（GB = MB/1024，整数值省 .0）；`gpu_vram_usage()` 返回 `{}`（无 N 卡/查询失败）→ 显示 `GPU — · 显存 —`，tooltip「未检测到 NVIDIA 显卡或查询失败」。
   - 刷新：`QTimer(1000ms)` 调 `gpu_vram_usage()`——3s 缓存保证 nvidia-smi 最多 3s spawn 一次，与工作台显卡卡共享缓存不翻倍。
   - 交互：左键双击收起/展开（收起态只留 `14%` 圆角小片，宽度自适应后 `_reposition()`）；右键 `QMenu`：**退出监控**（关窗 + `settings.gpu_monitor_enabled=False` 落盘，防下次启动又出现）、**打开 ComfyHub**（`mainwin.showNormal(); raise_(); activateWindow()`）。
   - 停靠屏：`settings.gpu_monitor_screen` 非空且 `QGuiApplication.screens()` 中存在同名屏 → 用之；否则用主窗所在屏；首次创建且设置为空 → 由主窗把当前屏名写入 cfg。屏名用 `QScreen.name()`。
2. `settings_page.py`：「界面」组「关闭主窗口时」行后加 `ck_gpu_mon = QCheckBox("显示显卡监控栏")`；`_collect_settings` 加 `"gpu_monitor_enabled": bool(self.ck_gpu_mon.isChecked())`；`_SAVE_LABELS` 加 `"gpu_monitor_enabled": "显卡监控栏"`。
3. `main_window.py`：`_apply_theme()` 末尾（或新增 `_sync_gpu_monitor()` 并 connect 到同一 `sig_saved`）按 `settings.gpu_monitor_enabled` 创建/销毁 `GpuMonitor`；`closeEvent` 真正退出分支（`dlg.choice == close`/`_quit_direct`）与托盘退出路径显式 `monitor.close()`——**必须显式关**，否则 `quitOnLastWindowClosed` 下 Tool 窗口可能残留或反过来阻止退出。收进托盘（minimize 分支）**不关**监控条（假设：用户收托盘时仍想看 GPU）。
4. `theme.py`：`#GpuMonitor` 深/浅 QSS（背景 rgba 圆角、字号 11px、颜色随主题极性）。

**涉及文件**：`app/ui/gpu_monitor.py`（新）、`app/ui/main_window.py`、`app/ui/pages/settings_page.py`、`app/ui/theme.py`、`app/config.py`（T01 已加字段）、`app/i18n_en.py`、`tests/test_gpu_monitor.py`（新）。

**数据结构/接口**：见 §3.2 配置两键；`GpuMonitor` 类图见 §3.1。纯函数 `dock_pos(avail: QRect, size: QSize) -> QPoint` 抽出便于测试。

**边界与失败路径**：
| 场景 | 行为 |
|---|---|
| 无 N 卡 / nvidia-smi 失败 | 显示 `GPU — · 显存 —`，不隐藏（用户能看见开关生效了） |
| 停靠屏被拔掉 | 回落主窗所在屏，下次启动重选 |
| 设置开关切换 | `sig_saved` 即时创建/销毁，无需重启 |
| 程序退出 | closeEvent/托盘退出两处显式 close；双保险 |
| 收起态宽度变化 | `_reposition()` 重新贴角 |
| offscreen 测试环境 | 构造不 show 或 `QT_QPA_PLATFORM=offscreen` 下几何断言用注入的 avail |

---

### 4.2 #2 插件更新记录 + 一键回滚

**现状**：
- `plugins_page.py:45-61` `UpdateAllWorker.run()` 逐插件 `inst_lib.git_pull_dir(path)`（`instance.py:49`，返回 `(ok, msg)`，"Already up to date" → `(True,"已是最新")`），拉完即止、旧 commit 丢弃；
- `plugins_page.py:973-989` `_update_all()` 组装 repos 起 worker；`:992-1014` `_op_update()` 单插件更新复用同一 worker；
- `:142-154` `CheckoutWorker` → `git_checkout_ref(repo_dir, ref)`（`instance.py:138`，内部 fetch+checkout，ref 支持分支/tag/**sha**）；`:1016-1078` `_op_switch_version`/`_on_checked_out` 手动切版本；
- `:298-314` 工具栏按钮排布（b_dup/b_upd/b_open/b_git）；`:470-497` `_make_status` ⚠ 悬停提示；
- `git_repo_info(repo_path)`（`instance.py:84`）返回 `{branch, commit(短哈希), date}`——**旧值抓取直接复用它**。

**方案**：
1. 新模块 `app/plugin_update_history.py`（纯 Python）：schema 见 §3.3①，接口见 §3.4。要点：
   - `finish_batch` = 追加到该实例列表头部 → 裁到 20 → tmp+`os.replace` 原子写；
   - 文件损坏/字段缺失 → 当空列表继续（不抛、不阻断更新主流程）；
   - 写失败（磁盘满等）→ 仅 `log_exc`，更新结果照常返回（历史是辅助功能，不能反过来弄挂更新）。
2. `UpdateAllWorker.run()` 改造：
   ```
   for (name, path) in repos:
       old_info = git_repo_info(path)            # pull 前抓旧 commit/branch
       ok, msg = git_pull_dir(path)
       new_info = git_repo_info(path)            # pull 后抓新 commit
       result = "fail" if not ok else ("up_to_date" if msg=="已是最新" else ("ok" if new!=old else "up_to_date"))
       record_plugin(batch, name, path, old, branch, new, result)
   finish_batch(inst_id, batch)                  # 一次写盘
   ```
   - worker 需新增 `inst_id` 构造参数（`__init__(self, repos, inst_id="")`，空则不记账，兼容既有测试）。
   - 单插件 `_op_update` 走同一 worker → 自动记 `action="update"`。
3. 工具栏加 `b_hist = QPushButton("📋 更新记录")`（b_upd 之后）→ `UpdateHistoryDialog(inst_id, on_rollback=...)`：
   - 弹窗：`QTreeWidget` 顶层 = 批次（`{ts} · {action中文} · {n} 个插件`），子项 = 每插件 `旧commit → 新commit` + result 徽标；
   - 每个插件子项带「回滚」按钮（仅当 `old` 非空、且与当前 `git_repo_info().commit` 不同）→ 确认框（含**「回滚后暂勿点更新（会把版本拉回最新）」**）→ `CheckoutWorker(dir, old)`（sha 直接可用）→ 成功后记 `action="rollback"` 批次（old=当前, new=回滚目标, result="rolled_back"）→ **因此可再滚回去**；
   - 非 git 插件/旧 commit 为空 → 回滚按钮禁用，tooltip「无可用历史 commit」。
4. `_op_switch_version` 成功回调 `_on_checked_out`（:1073）补记 `action="switch_version"` 批次；确认框（:1052-1055）文案追加「回滚后暂勿点更新」同款提示（切版本后同理）。
5. 联动：`_make_status` ⚠ 悬停 tip 末尾追加静态行「若刚更新过，可到「📋 更新记录」回滚最近一次更新」。

**涉及文件**：`app/plugin_update_history.py`（新）、`app/ui/plugin_history_dialog.py`（新）、`app/ui/pages/plugins_page.py`、`app/i18n_en.py`、`tests/test_plugin_update_history.py`（新）。

**数据结构/接口**：§3.3①、§3.4。

**边界与失败路径**：
| 场景 | 行为 |
|---|---|
| history 文件损坏 | 当空处理，正常重建；不阻断更新 |
| git_repo_info 失败（无 git） | old/new 记 `""`，批次仍写，回滚按钮禁用 |
| pull 失败 | result="fail"，new=""，批次照记 |
| 「已是最新」 | result="up_to_date"（git_pull_dir msg 判定） |
| 回滚 fetch 失败（断网） | `git_checkout_ref` 返回 `(False,msg)` → 弹警告，不记批次 |
| 回滚目标 commit 已被 gc（fetch 后仍不存在） | checkout 失败走同上 |
| 并发更新（worker 未结束又点回滚） | 既有 `_worker` 单飞锁（:1004/:1058）已挡，沿用 |
| 20 批次裁剪 | finish_batch 内裁，先进先出 |

---

### 4.3 #3 端口占用误报修复

**现状**：`process.py:612-633` `ComfyProcess.start()` 启动前一次 `_netstat_listening()` 快照（:157，返回 `(pid, port)`），发现配置端口被占 → 直接在 `orig+1..+10` 顺延；日志只报 `PID {holder}` 不报占用者映像名；「等待重测」不存在；孤儿检测仅 `main_window.py:1287` 启动 0.8s 后 `_check_orphans`（:1289）跑一次、且只弹窗不与启动路径联动。`process_image_name(pid)`（:207，QueryFullProcessImageNameW）、`kill_tree(pid)`（:32，taskkill /T /F）、`scan_orphans`（:227，python 映像 + 不在 exclude → 残留）均已存在。

**方案**（`process.py` 内聚改造）：
1. 新助手：
   ```python
   def port_holders(port: int) -> list[dict]:
       """[{pid, image, name}] — 占用 port 的监听进程及映像（name=basename）"""

   def reclaim_port(port: int, exclude_pids: set) -> tuple[list, list]:
       """对每个占用者：是 python 映像且 pid∉exclude → kill_tree 清理。
          返回 (cleared:[{pid,image}], remaining:[{pid,image,name}])"""
   ```
2. `ComfyProcess.__init__(self, parent=None, managed_pids=None)`：`managed_pids` 为 `callable -> set`（在管实例运行中 pid 集合）；`None` → 空集（兼容既有无参构造与测试）。`proc_manager.py:30` 构造处传 `managed_pids=self.running_pids`。
3. `start()` 端口分支重写（:612-633）：
   ```
   port = inst.port; listening = 快照
   if port in listening:
       ① time.sleep(_PORT_RETEST_WAIT=1.5) 重测      # 只在被占分支阻塞，消进程退出瞬间误报
          → 已释放 → 日志「占用已自行释放，沿用原端口」，直接用原端口
       ② 仍占 → reclaim_port(port, managed_pids())
          → 清掉残留 python → 再快照；已空 → 日志「已清理残留进程 PID x（映像路径），
            沿用原端口 {port}」，用回原端口
       ③ 仍被占（真外部程序 / 在管实例）→ 顺延，日志改为：
          「⚠️ 配置端口 {orig} 已被 {desc} 占用，已自动顺延到 {port}；打开网页将按实际端口 {port} 走。」
          desc = "、".join(f"{name}（PID {pid}）")，name 取映像 basename，取不到映像时退化为 "PID {pid}"
       ④ orig..orig+10 全满 → 既有报错不变
   ```
   - `_PORT_RETEST_WAIT` 提为模块常量，测试桩成 0。
   - **等待策略**：1.5s 同步 sleep 只发生在「端口被占」低频分支（最坏 1.5s+两次 netstat≈60ms×2 的 UI 停顿）；若 QA 实测不可接受，回退方案是把 ①② 挪进 `QTimer.singleShot` 异步状态机（成本 +1 任务，本文不默认做，见 §11-6）。
   - **误杀防护**：只杀 `basename(image).lower().startswith("python")` **且** `pid ∉ managed_pids()` 的监听者——与 `scan_orphans:244` 完全同判；用户手动启动的非 python 程序、其他在管实例一律不碰。清掉后 `kill_tree` 是同步 taskkill（自带等待），紧接一次快照即可判定。

**涉及文件**：`app/process.py`、`app/proc_manager.py`、`tests/test_port_reclaim.py`（新）。日志为控制台动态拼接行，**不入 i18n**（既有惯例）。

**数据结构/接口**：`port_holders`/`reclaim_port` 签名见上；不新增类。

**边界与失败路径**：
| 场景 | 行为 |
|---|---|
| 端口被占但持有者瞬间退出 | ① 重测释放 → 用原端口，无误报 |
| 残留 python 占端口 | ② kill 后用回原端口 |
| python 占端口但在管（用户双开同端口的另一实例） | 不杀 → ③ 顺延，desc 报其映像名 |
| 外部程序（nginx/浏览器扩展等） | ③ 顺延 + 报映像名 |
| 映像查询失败（权限） | desc 退化 "PID x"，不阻断 |
| kill 后端口未立即释放 | 再快照仍占 → 走 ③ 顺延（不重试 kill） |
| 非 Windows（netstat 空） | `_netstat_listening` 返回 [] → 分支不触发，行为同旧版 |

---

### 4.4 #4 H3 横幅文案优化

**现状**：`plugin_log.py:198-220` `summarize()`，:216-219 当 `hit["incomplete"]` 非空时追加 `"{names} 目录不完整（缺 __init__.py），需重装插件"`；调用点 `main_window.py:904`（顶部横幅 + 状态栏）。`plugin_log.py` 无 i18n import（纯函数）。全仓无针对 `summarize` 的测试。

**方案**：纯文案追加——`plugin_log.py:218` 改为：

```python
if broken:
    head += ("　·　%s 目录不完整（缺 __init__.py），需重装插件；"
             "若该目录是从 GitHub 克隆的模型仓库而非插件，请直接删除，重装无效"
             % "、".join(broken[:max_plugins]))
```

- 追加句是**静态整句片段**，在 `i18n_en.py` 加键：`"若该目录是从 GitHub 克隆的模型仓库而非插件，请直接删除，重装无效": "If this directory is a model repo cloned from GitHub rather than a plugin, delete it directly — reinstalling won't help"`（含分号的整句作为 key 的前半段单独再入一份键，按拼接方式取舍；实现时以「能被整句查表命中的最大静态片段」为准）。
- `main_window.py:919` 既有后缀「插件没装好（目录不完整），去依赖自检删掉后重装」**不在本项范围**（规格只点名 :218），不动。

**涉及文件**：`app/plugin_log.py`、`app/i18n_en.py`、`tests/test_plugin_log_hint.py`（新）。

**数据结构/接口**：无结构变更；`summarize(hit, max_plugins=3, max_mods=3) -> str` 签名不变。

**边界与失败路径**：
- `incomplete` 为空 → 文案与现状逐字一致（回归断言锁死）；
- 多个 broken → 仍只拼一次追加句（names 用 `、` 连接、截断 max_plugins）；
- i18n：动态前半句不入表（惯例），追加入表的仅静态片段。

---

### 4.5 #5 工具台（左侧导航新页签，本版最大功能）

#### 4.5.1 导航与页面装配

- `nav.py:8`：`HOME, COMFYUI, PLUGINS, ENV, MODELS, WORKFLOW, AI, TOOLS, CONSOLE, SETTINGS = range(10)`；
- `main_window.py:28` NAV_ITEMS 在 `("🤖","AI 助手")` 后插 `("🧰", "工具台")`；`:348-361` 实例化 `ToolbenchPage(self.cfg, self)` 并在元组中插到 `ai_page` 与 `console_page` 之间（**stack 顺序必须与 NAV_ITEMS 同步**，`_on_nav:883` 按行号取页）；
- 已核对：全仓 `NAV.*` 引用符号化，`walk_model_download.py:107` 的 `widget(4)`=MODELS 在插入点前不受影响；`shoot_theme.py:42` NAMES 字典需 QA 补 TOOLS 条目（测试脚本，非阻塞）。

#### 4.5.2 存储位置与注册表（关键设计决策 ①）

- **存储根 = `paths.data_root()/toolbenches/`**（config 同级数据目录，任务建议采纳）：便携模式随程序目录、普通模式随 %APPDATA%，与实例 config.json 彻底分离 → config schema 零改动、升级零迁移；
- 注册表 `registry.json`（schema §3.3②）是列表的**唯一真相源**；工具台自己的 `config.json` 是其运行时配置（手册 §10.1），ComfyHub 只在启动前注入 `tool.url`，不接管其余键；
- 生成中的半成品只进 `.staging/`，**不进 registry、不被列表扫描**。

#### 4.5.3 导入工具台（选文件夹或 zip）

校验三件套（`validate_dir`，对应任务规格「按规格校验 config.json + app.py + web/ 单文件前端」）：
1. `config.json` 存在且 `json.loads` 成功、含 int `port`(1-65535) 与 `host`；
2. `app.py` 存在且 `compile(src, "app.py", "exec")` 成功（**只编译不执行**）；
3. `web/index.html` 存在且 >1KB；`web/` 下 html 文件数 >1 → warning「非单文件前端」。

导入流程：`QFileDialog` 选文件夹/zip → 校验 → 分配 `id = "tb_" + uuid4().hex[:8]`、name 取 config.json `name` 字段或目录名 → 文件夹则复制、zip 则解压（**zip-slip 防护**：拒绝 `..` 条目与绝对路径、解压前成员路径规范化检查）到 `toolbenches/<id>/` → `registry.add(source="imported")`。校验失败：弹错误原因，**不产生任何目录/注册项**。

#### 4.5.4 生成工具台（关键设计决策 ②③）

- **AI 通道（决策②）**：复用 `settings` 的 `ai_enabled/ai_base_url/ai_api_key/ai_model`（与 AI 助手同链路），底层走 `ai_assist._post_chat`（:303，含思维链截断自动加倍重试）——`toolbench_gen.ask()` 是其面向本场景的包装；`ai_enabled` 未开 → 生成对话框明确提示去设置页开启，不静默降级。
- **提示词**：system prompt 内嵌手册要点（常量字符串，代码注释标注手册章节号）：四层架构图 + 三条硬规矩（§2）+ 九端点 API 契约表（§7，`{ok:true}/{ok:false,error:人话}`、长任务提交返回 id 轮询 1.5s、进度封顶 94%）+ config.json 外置（§10.1）+ stdlib 单进程零依赖 + 单文件前端零构建 + 坑 #13（启动器先探活）；user prompt = 一句话描述 + 建议端口 + 依赖实例信息。输出格式强制单 JSON：`{"name":..., "desc":..., "files":{"config.json":"...","app.py":"...","web/index.html":"..."}}`。
- **解析容错（手册 §6.2 五级）**：① 去 markdown 围栏 json.loads → ② 截取首个 `{`…末个 `}` 再 loads → ③ 正则提字段 → ④ 逐文件 ``` 围栏提取 → ⑤ 报错并把 raw 存 `.gen_logs/<ts>.txt`。
- **半成品回滚（决策③，五道结构校验）**：staging 目录写齐后依次验：files 含三件套 → config.json 可解析且 port 合法 → `compile(app.py)` → app.py 含 fatal 端点子串（`/api/status`、`/api/generate`、`/api/task`、`/api/versions`，其余 5 端点缺失只记 warning）→ `web/index.html` 非空 + 违禁词软检查（warning）。**任一 fatal 失败 → `shutil.rmtree(staging)`、不入册、对话框给结构化错误 + 「查看原始输出」**；全部通过 → `os.replace(staging, toolbenches/<id>)` 原子改名 → `registry.add(source="generated")`（入册失败则反删目录回滚，保证两处一致）。
- **对话框**：描述输入 + 依赖 ComfyUI 实例下拉（可选「不依赖」）+ 「开始生成」→ `ToolbenchGenerateWorker(QThread)`（经 `swap_worker` 挂载）→ `sig_log` 流式打进度 → `sig_done` 成功则关窗刷新列表，失败留在窗内展示原因。生成中禁用按钮（防双提交，同款惯例）。

#### 4.5.5 启停（关键设计决策 ④ + 手册 §10 落地）

**启动（`ToolbenchStartWorker` 线程内执行，不占 UI）**，严格按手册 §10.2 四步：
1. `probe_status(port)` 1s → 200 → **已在跑**（可能上一次 ComfyHub 退出后残留）→ 只开浏览器、回填 pid 不重启（坑 #13）；
2. 未响应但 `port_in_use(port)` → 端口被**别的**东西占 → `pick_free_port(port)`（port..port+10）选空闲 → 改写工具台 config.json 的 `port` 并同步 registry（失败则报错中止）；
3. `inject_tool_url(bench, api_base(inst))`：依赖实例存在则把 `tool.url` 刷成该实例**当前** api_base（含隧道基址覆盖，复用 `api_base(inst)`）——工具台与 ComfyUI 实例的耦合点只在这一行；实例已被删 → 不注入、卡片标「依赖实例已缺失」，仍允许启动（工具台自身可降级运行，`/api/status` 会回 `tool.ok=false` 三灯之一）；
4. `subprocess.Popen([pythonw, "app.py"], cwd=dir, creationflags=CREATE_NO_WINDOW|DETACHED_PROCESS)` → 轮询 `/api/status` 最多 10s（0.5s 间隔）→ 成功：registry 记 pid、`webbrowser.open(url)`；超时：`kill_tree(刚起的 pid)` 防半死进程、status="error"、错误里附 `tail_log()` 尾 50 行。
- **python 解析（resolve_python）**：优先共享便携 `bootstrap.tools_root()/python/pythonw.exe` → 开发态 `sys.executable` 同目录 pythonw → 都无则报「请先到环境管理安装共享 Python」（工具台零依赖，任何 Python 3.10+ 都能跑）。

**停止**：registry.pid > 0 → `psutil.pid_exists` + `process_image_name(pid)` basename 为 python*（防 pid 复用误杀）→ `kill_tree(pid)` → pid=0、status="stopped"。pid 已死 → 直接记 stopped。

**状态对账（list/reconcile）**：`status_of` = pid 活且 `probe_status` 200 → running；pid 活但无响应 → error「无响应」；pid 死/为 0 → 先 probe（有 200 说明 ComfyHub 重启过、pid 丢失但服务还在）→ running（回填新 pid 需借道端口监听者 `pid_listening_on(port)`），否则 stopped。探活统一在页刷新 worker 里做（0.4s 超时顺序探，避免 UI 卡）。

**与 ComfyUI 实例启停的关系（决策④总结）**：工具台启停**完全独立**于 ComfyUI 实例启停——不自动拉起依赖实例、不随实例停止而停止；唯一的运行期耦合是启动瞬间注入 `tool.url`。实例没起时工具台照常启动，靠 `/api/status` 的 `tool` 灯显示依赖不可用（手册 §7 顶部三灯语义）。

#### 4.5.6 管理

- **删除**：确认框（列明目录路径）→ 运行中先 stop → `app/shell.py::trash_path()` 进回收站（与插件卸载一致）→ registry.remove；
- **打开目录**：`os.startfile(dir)`（复用 `instance.open_in_explorer` 同款）；
- **查看日志**：读 `data/app.log` 尾 200 行，弹 `QPlainTextEdit` 只读窗（pythonw 无 stdout，文件日志是唯一来源，手册 §10.4）。

#### 4.5.7 手册章节 → 本设计落地对照

| 手册章节 | 本设计落点 |
|---|---|
| §2 四层架构 + 三条硬规矩 | 生成 system prompt 强制；前端违禁词软检查（4.5.4） |
| §3 九步人机闸门 | 属**生成出的工具台内部**流程，经提示词传达；ComfyHub 不实现闸门，校验侧以附录 B checklist 做静态核对（fatal=结构、warning=语义） |
| §7 API 契约 9 端点 | system prompt 内嵌端点表；`validate_generated` fatal 查 4 个关键端点 + warning 查余 5 个 |
| §9 前端零构建单文件 | `web/index.html` 校验（>1KB、单 html 软检查） |
| §10.1 config.json 外置 | 工具台目录布局 + 只注入 `tool.url` |
| §10.2 启动器四步 | `ToolbenchStartWorker` 四步（4.5.5） |
| §10.4 常驻进程姿势 | 探活不重启 / 文件日志 / registry 落盘 pid |
| §12 坑 #13 服务重复启动 | 步骤 1 探活优先 |
| 附录 A system prompt 范式 | `toolbench_gen` 的提示词结构照抄其「只输出 JSON + 完整样例」写法 |

**涉及文件**：见 §2.1/2.2 中 T06~T09 行。

**边界与失败路径（汇总）**：
| 场景 | 行为 |
|---|---|
| AI 未配置 / 超时 / 输出非 JSON | 对话框报人话错误 + raw 留档 `.gen_logs/`，staging 删除，无残留 |
| 校验 fatal 失败 | 同上（五道校验任一失败即回滚） |
| registry 写失败（入册阶段） | 反删已改名目录，报错，保持一致 |
| zip 含 `..`/绝对路径条目 | 拒绝整个 zip，报「压缩包路径非法」 |
| 端口被外部占用 | 自动 +1..+10 选空闲并改写 config.json |
| 探活超时（生成的 app.py 起不来） | kill 子进程、status=error、展示 data/app.log 尾部 |
| ComfyHub 重启后旧 pid 失效 | status_of 探活对账 + pid_listening_on 回填 |
| 依赖实例被删 | tool.url 不注入，卡片警示，仍可启动 |
| 删除运行中的台 | 先 stop 再进回收站 |
| offscreen 测试 | 服务层直测；UI 测试构造不 show |

---

### 4.6 #6 README 文案修复（极小）

**现状**：`README.md:40`「从 Releases 下载 `ComfyHub-portable.zip`（约 47MB）」+ :41-45 解压/双击/「无需安装，删除目录即卸载」——与近 10 版实际（Release 只挂 Setup exe，见 :47 发布策略）不符。

**方案**：最小一致化改写 :38-45 段：标题「方式一：下载安装包」→ :40 改「从 [Releases](../../releases) 下载最新安装包（`ComfyHub-Setup-*.exe`）」→ :41-43 改为「双击运行安装包 → 按向导安装 → 从开始菜单/桌面启动」→ 删除「无需安装…删除目录即卸载」blockquote（与安装包语义冲突）。:47-48 发布策略句已提「安装包」，不动。**不扩写任何新承诺**。

**涉及文件**：`README.md`（无测试；QA 人工过目）。

**边界**：只动方式一段落，功能详解/其余章节零改动。

---

## 5. 关键调用流程

### 5.1 插件「更新全部」→ 快照 → 记账 → 弹窗回滚

```mermaid
sequenceDiagram
    participant UI as PluginsPage
    participant W as UpdateAllWorker(QThread)
    participant H as plugin_update_history
    participant G as instance.git_*
    participant D as UpdateHistoryDialog

    UI->>W: __init__(repos, inst_id) + start()
    W->>H: begin_batch(inst_id, "update_all")
    loop 每个插件
        W->>G: git_repo_info(path)  # 旧 commit/branch（pull 前）
        W->>G: git_pull_dir(path)
        W->>G: git_repo_info(path)  # 新 commit（pull 后）
        W->>W: 合成 result(ok/up_to_date/fail)
        W->>H: record_plugin(batch, ...)
    end
    W->>H: finish_batch(inst_id, batch)  # 原子写 update_history.json
    W-->>UI: sig_done(ok, total)
    UI->>UI: refresh_list()
    UI->>D: 点「📋 更新记录」→ D(inst_id)
    D->>H: load(inst_id) → 批次树渲染
    Note over D: 用户点某插件「回滚」
    D->>D: 确认框（含「回滚后暂勿点更新」）
    D->>G: CheckoutWorker(dir, old_sha) → git_checkout_ref
    G-->>D: (ok, msg)
    D->>H: 批次 action="rollback" 入册（可再滚回去）
    D-->>UI: lb_tip 提示
```

### 5.2 启动实例时的端口占用处置

```mermaid
sequenceDiagram
    participant U as 用户点▶启动
    participant P as ComfyProcess.start (UI线程)
    participant N as _netstat_listening
    participant M as proc_manager.running_pids
    participant K as kill_tree/process_image_name

    U->>P: start(inst)
    P->>N: 快照 → port 被占?
    alt 未被占
        P->>P: 直接用原端口启动（现状路径，零改动）
    else 被占
        P->>P: sleep(_PORT_RETEST_WAIT=1.5)
        P->>N: 重测
        alt 已释放
            P->>P: 日志「占用已自行释放」→ 用原端口
        else 仍占
            P->>M: 取在管 pid 集
            P->>K: port_holders → 逐个 process_image_name
            Note over P,K: python 映像 且 pid∉在管 → 判残留
            P->>K: kill_tree(残留 pid) → 再快照
            alt 已清空
                P->>P: 日志「已清理残留(PID+映像)」→ 用回原端口
            else 仍被占（外部程序/在管实例）
                P->>P: 日志「被 {映像名}(PID x) 占用，已顺延到 N」
                P->>P: orig+1..+10 选空闲（全满则报错）
            end
        end
    end
    P->>P: QProcess.start(实际端口)
```

### 5.3 工具台生成（staging → 五道校验 → 原子入册）

```mermaid
sequenceDiagram
    participant D as ToolbenchGenDialog
    participant W as ToolbenchGenerateWorker(QThread)
    participant G as toolbench_gen
    participant A as ai_assist._post_chat
    participant R as ToolbenchRegistry

    D->>W: 描述 + 依赖实例 + start()
    W->>G: ask(settings, desc, port)
    G->>A: system(手册契约) + user(desc) → raw JSON
    G->>G: parse_files(raw) 五级容错
    G->>G: 写 toolbenches/.staging/<id>/
    G->>G: 五道校验(config/app.py compile/端点/前端/违禁词)
    alt 任一 fatal 失败
        G->>G: rmtree(staging) + raw 存 .gen_logs/
        G-->>W: {ok:false, stage, msg}
        W-->>D: sig_done → 展示错误 + 查看原始输出
    else 全过
        G->>G: os.replace(staging → toolbenches/<id>)
        G->>R: add(source="generated")（失败则反删目录）
        G-->>W: {ok:true, bench}
        W-->>D: sig_done → 关窗 + 刷新卡片
    end
```

### 5.4 工具台启动（手册 §10.2 四步）

```mermaid
sequenceDiagram
    participant P as ToolbenchPage
    participant W as ToolbenchStartWorker
    participant O as toolbench_ops
    participant C as 工具台 config.json
    participant B as 浏览器

    P->>W: start(bench, open_browser) → start()
    W->>O: probe_status(port) 1s
    alt 200 已在跑
        O-->>W: running → 直接 open_web（不重启，坑#13）
    else 未响应但端口被占
        O->>O: pick_free_port → 改写 C.port + registry
    end
    W->>O: inject_tool_url(bench, api_base(inst))  # 唯一耦合点
    W->>O: resolve_python() → pythonw
    O->>O: Popen(pythonw, app.py, cwd, DETACHED)
    loop 最多 10s / 0.5s
        O->>O: probe_status(port)
    end
    alt 就绪
        O->>O: registry 记 pid, status=running
        O->>B: webbrowser.open(http://127.0.0.1:port/)
    else 超时
        O->>O: kill_tree(刚起的 pid) + status=error
        O-->>W: 错误 + tail_log(data/app.log)
    end
```

---

# Part B · 任务分解

## 6. 依赖包

**零新增第三方依赖**（requirements.txt 不动）：

```
PySide6>=6.6        既有：UI 框架（监控栏/弹窗/页）
psutil>=5.9         既有：pid 存活判定（工具台停止/对账）
paramiko>=5.1.0     既有：本版不涉（列出仅为完整性）
```

新增能力全部来自 stdlib：`zipfile`（导入解压）、`urllib.request`（/api/status 探活）、`subprocess`（pythonw 拉起/netstat）、`json`/`os.replace`（注册表与历史原子写）、`webbrowser`（开浏览器）、`compile()`（生成代码静态校验）。

## 7. 任务列表（按实现顺序；T02~T06 相互独立可并行）

### T01 项目基线与配置层【P0，无依赖，必须最先】

- **内容**：
  1. `app/config.py`：`APP_VERSION="0.8.42"`；`_SETTINGS_DEFAULTS` 加 `gpu_monitor_enabled: False`、`gpu_monitor_screen: ""`；`_sanitize_settings` 对两键补归一（bool 走 `_as_bool`、screen 走 str()）。
  2. `README.md`：方式一段落最小一致化（见 §4.6）。
  3. `.gitignore`：一次性补全本版全部新测试例外：
     ```
     # v0.8.42 显卡监控栏 / 插件更新回滚 / 端口误报 / 工具台
     !tests/test_gpu_monitor.py
     !tests/test_plugin_update_history.py
     !tests/test_port_reclaim.py
     !tests/test_plugin_log_hint.py
     !tests/test_toolbench_registry.py
     !tests/test_toolbench_ops.py
     !tests/test_toolbench_gen.py
     !tests/test_toolbench_ui.py
     ```
- **源文件**：`app/config.py`、`README.md`、`.gitignore`、`tests/test_config_v0842.py`（新，验证旧 config 加载自愈出两新键、版本号断言）。
- **依赖**：无。**验收**：旧 config.json 加载 → 两键自动补齐且不覆盖已有值；`git check-ignore tests/test_gpu_monitor.py` 不再被忽略；README 无 portable.zip 字样。

### T02 显卡监控栏【P0，依赖 T01】

- **内容**：`GpuMonitor` 窗口（flags/贴角/轮询/双击/右键菜单/停靠屏）；设置页复选 + collect + labels；主窗装配与退出收尾；`#GpuMonitor` QSS；i18n。
- **源文件**：`app/ui/gpu_monitor.py`（新）、`app/ui/main_window.py`、`app/ui/pages/settings_page.py`、`app/ui/theme.py`、`app/i18n_en.py`、`tests/test_gpu_monitor.py`（新）。
- **依赖**：T01（配置键）。**验收**：开关默认关；开→条贴 `availableGeometry` 右下角且在任务栏上方；双击收/展；右键两项齐全且「退出监控」落盘关闭；无 N 卡显示占位；offscreen 下几何断言过。

### T03 插件更新记录 + 一键回滚【P0，依赖 T01】

- **内容**：`plugin_update_history` 纯模块（20 批次/原子写/损坏自愈）；UpdateAllWorker 前后抓 commit 记账；工具栏「📋 更新记录」弹窗；回滚（CheckoutWorker+记账+暂勿更新提示）；切版本记账；⚠ 悬停补提示；i18n。
- **源文件**：`app/plugin_update_history.py`（新）、`app/ui/plugin_history_dialog.py`（新）、`app/ui/pages/plugins_page.py`、`app/i18n_en.py`、`tests/test_plugin_update_history.py`（新）。
- **依赖**：T01。**验收**：更新全部后 update_history.json 出现批次且每插件含旧/新 commit；已是最新记 up_to_date；回滚可用且再记一批次；损坏文件不阻断更新；20 批次裁剪生效。

### T04 端口占用误报修复【P0，依赖 T01】

- **内容**：`port_holders`/`reclaim_port`；1.5s 重测；残留 python 清理后用回原端口；顺延日志报映像名；`ComfyProcess(managed_pids=...)` + proc_manager 接线。
- **源文件**：`app/process.py`、`app/proc_manager.py`、`tests/test_port_reclaim.py`（新）。
- **依赖**：T01。**验收**：瞬时占用→用原端口；残留 python→kill 后原端口+日志含映像名；外部程序→顺延且文案「被 XXX 占用，已顺延」；在管实例 pid 绝不被杀；`_PORT_RETEST_WAIT` 可桩掉。

### T05 H3 横幅文案【P2，依赖 T01】

- **内容**：`summarize()` :218 追加句；i18n 静态片段键。
- **源文件**：`app/plugin_log.py`、`app/i18n_en.py`、`tests/test_plugin_log_hint.py`（新）。
- **依赖**：T01。**验收**：incomplete 场景输出含新句；无 incomplete 时与旧输出逐字一致；i18n 键存在。

### T06 工具台数据层：注册表 + 导入校验【P1，依赖 T01】

- **内容**：`toolbench_registry`（路径/registry.json 原子读写/validate_dir/import_folder/import_zip 含 zip-slip 防护/validate_generated 结构部分/inject_tool_url）；`app/shell.py::trash_path`（自 plugins_page `_trash_dir` 提升，plugins_page 改为调用）。
- **源文件**：`app/toolbench_registry.py`（新）、`app/shell.py`（新）、`app/ui/pages/plugins_page.py`（仅 _trash_dir 改调用，可选微改）、`tests/test_toolbench_registry.py`（新）。
- **依赖**：T01。**验收**：合法文件夹/zip 导入成功入册；缺件/坏 json/编译失败/zip-slip 全部拒绝且零残留；registry 原子写、损坏自愈；validate_generated 五道校验行为符合 §4.5.4。

### T07 工具台启停运行时【P1，依赖 T06】

- **内容**：`toolbench_ops`（probe_status/pick_free_port/start/stop/status_of/resolve_python/tail_log）；`ToolbenchStartWorker` 入 `workers.py`；pid 对账。
- **源文件**：`app/toolbench_ops.py`（新）、`app/workers.py`（改）、`tests/test_toolbench_ops.py`（新）。
- **依赖**：T06。**验收**：桩 urllib/subprocess 下——探活 200 不重复起；端口被占自动改端口；超时 kill 子进程并带日志尾；stop 走 image 校验防 pid 复用；resolve_python 三级回落。

### T08 工具台 AI 生成管线【P1，依赖 T06】

- **内容**：`toolbench_gen`（system/user 提示词、ask、parse_files 五级、stage_and_validate、generate 一站式）；`ToolbenchGenerateWorker` 入 `workers.py`。
- **源文件**：`app/toolbench_gen.py`（新）、`app/workers.py`（改）、`tests/test_toolbench_gen.py`（新）。
- **依赖**：T06（与 T07 并行）。**验收**：桩 AI 返回样例 JSON → staging 校验 → 原子入册；五类坏输出（围栏/截断/缺件/坏 py/缺端点）各自被对应级别接住并回滚；raw 留档可查；AI 未配置时人话报错。

### T09 工具台页签 + 主窗集成【P1，依赖 T06/T07/T08】

- **内容**：`ToolbenchPage`（卡片列表/状态点/启停/导入/生成/删除/日志/打开目录）；`ToolbenchGenDialog`；nav.py NAV 枚举 + main_window NAV_ITEMS/页面装配/日志前缀正则加「工具台」；theme QSS；i18n 全量；集成测试。
- **源文件**：`app/ui/pages/toolbench_page.py`（新）、`app/ui/toolbench_gen_dialog.py`（新）、`app/ui/nav.py`、`app/ui/main_window.py`、`app/ui/theme.py`、`app/i18n_en.py`、`tests/test_toolbench_ui.py`（新）。
- **依赖**：T06、T07、T08。**验收**：导航第 8 位出「🧰 工具台」且 `goto(NAV.TOOLS)` 切页正确；`NAV.CONSOLE/SETTINGS` 符号引用全部随枚举自动后移（跑 test_ai_assistant 的 6c 断言 + walk 脚本）；卡片启停/生成/导入/删除全链路通；英文模式关键文案命中 EN_DICT。

## 8. 任务依赖图

```mermaid
graph TD
    T01["T01 基线与配置层<br/>config/README/gitignore/test_config_v0842<br/>P0"] --> T02["T02 显卡监控栏<br/>gpu_monitor.py + 设置页 + 主窗 + QSS<br/>P0"]
    T01 --> T03["T03 插件更新记录+回滚<br/>plugin_update_history + 弹窗 + plugins_page<br/>P0"]
    T01 --> T04["T04 端口误报修复<br/>process.py + proc_manager<br/>P0"]
    T01 --> T05["T05 H3 横幅文案<br/>plugin_log + i18n<br/>P2"]
    T01 --> T06["T06 工具台数据层<br/>toolbench_registry + shell<br/>P1"]
    T06 --> T07["T07 工具台启停运行时<br/>toolbench_ops + workers<br/>P1"]
    T06 --> T08["T08 工具台 AI 生成管线<br/>toolbench_gen + workers<br/>P1"]
    T07 --> T09["T09 工具台页签+主窗集成<br/>toolbench_page + 导航 + i18n<br/>P1"]
    T08 --> T09

    style T01 fill:#2d5a3d,stroke:#4caf50,color:#fff
    style T09 fill:#5a3d2d,stroke:#ff9800,color:#fff
```

- **并行窗口**：T02 / T03 / T04 / T05 / T06 五路可同时开工（仅依赖 T01）；T07 与 T08 可并行；T09 收口。
- **实现顺序建议**：T01 → （T02 ∥ T03 ∥ T04 ∥ T05 ∥ T06）→ （T07 ∥ T08）→ T09 → 全量回归。

## 9. 跨文件约定（给 Engineer）

### 9.1 i18n（`app/i18n_en.py`，键 = 中文原文逐字）

各任务新增键（键必须与源码中文**逐字一致**，含标点/emoji/全角冒号）：

| 任务 | 新增键（示例，以实现时源码实际文案为准） |
|---|---|
| T02 | `显示显卡监控栏` `退出监控` `打开 ComfyHub` `GPU 使用率` `显存` `未检测到 NVIDIA 显卡或查询失败` `显卡监控栏`(SAVE_LABELS) |
| T03 | `📋 更新记录` `回滚` `更新记录` `回滚后暂勿点更新（会把版本拉回最新）` `若刚更新过，可到「📋 更新记录」回滚最近一次更新` `已是最新` `更新失败` 等弹窗/按钮整句 |
| T05 | `若该目录是从 GitHub 克隆的模型仓库而非插件，请直接删除，重装无效` |
| T09 | `工具台`(导航) `🧰 工具台` `导入工具台` `生成工具台` `启动` `停止` `查看日志` `打开目录` `删除工具台` `描述一句话你想做的工具…` 等 |

- **规则**：动态拼接整句不入表（惯例），只入**静态片段**；含 `%s` 拼出来的占位整句禁入（placeholder 会导致查表永不命中）；T01 后每任务自己补键，QA 的 `tests/i18n_leftover.py` 收口核对。
- 控制台日志行（`[ComfyHub] …`、`[工具台] …`）为动态文案，**一律不入 i18n**。

### 9.2 config schema 扩展方式（settings 新键四处联动）

1. `config.py::_SETTINGS_DEFAULTS` 加默认值（`_sanitize_settings` 的循环会自动补键）；bool 类键在 `_sanitize_settings` 显式 `_as_bool` 归一（照 `remote_cleanup_enabled` :255-257 抄）；
2. `settings_page.py` 加控件；
3. `_collect_settings()` 加收集项（**UI 不编辑的运行期键不加**——`gpu_monitor_screen` 即此类，`st.update(pending)` 不会覆盖它，先例 `remote_output_dir`）；
4. `_SAVE_LABELS` 加中文标签（保存确认对话框显示用）。

实例级新键（本版无）才走五处（+`_INST_DEFAULTS`+`_normalize_inst_ops`）。

### 9.3 测试约定

- **脚本式**，非 pytest：`python tests/test_xxx.py` 逐个跑，末尾 `sys.exit(1)` 汇总失败；头部 `os.environ.setdefault("QT_QPA_PLATFORM","offscreen")`；需要弹窗一律打桩 `QMessageBox.*`；结束还原 config 原状（照 `test_tools_dir.py` 模板）。
- 每个新测试文件**必须**在 T01 的 `.gitignore` 里有 `!tests/<文件名>`（:22 `test_*.py` 通配会吞）；提交前 `git check-ignore -v tests/<文件名>` 自查。
- 外部依赖（nvidia-smi / urllib / subprocess / AI 接口）一律桩掉，测试机零环境要求。

### 9.4 其余

- 日志前缀：工具台用 `[工具台]`；`console_noise._SELF_PREFIX` 正则需把「工具」扩成 `工具[^\]]*`（现模式只匹配精确 `[工具]`），否则工具台日志会被当 ComfyUI 日志污染控制台。
- 后台线程一律经 `workers.swap_worker` 挂载（三原则，见 `workers.py` 头注）；长任务（生成/启动轮询）必须 QThread，禁 UI 线程 sleep/网络。
- 所有 JSON/registry/history 落盘 = tmp 文件 + `os.replace` 原子写。
- 无新增打包改动：新模块经 `main_window` import 链被 PyInstaller 收集；QA 打包版需验证 `data_root()` 下 `toolbenches/` 落点。

## 10. 最大技术风险 Top 3

| # | 风险 | 影响 | 缓解（已写入设计） |
|---|---|---|---|
| **1** | **AI 生成工具台的代码质量与契约漂移**：生成是黑盒，结构校验只能拦「缺件/语法错/缺端点」，拦不住语义错误（路由 500、前端白屏）；大 JSON 输出可能被 max_tokens 截断或推理模型烧完额度 | 生成功能差评、用户以为功能坏了 | staging+五道校验+失败即删（零残留）；raw 全量留档 `.gen_logs/` 可复盘；`_post_chat` 既有「长度截断自动加倍重试」复用；对话框明确「生成结果请先预览」；附录 B checklist 作为 QA 手工核对清单 |
| **2** | **pythonw 后台进程生命周期**：pid 跨会话失真/复用（ComfyHub 重启后旧 pid 可能是别人的）；双开竞态（探活与 Popen 之间另一实例起了同端口）；残留半死进程 | 误杀用户进程、端口错乱、进程泄漏 | 状态以 `/api/status` 探活为准、pid 仅作 kill 线索且 kill 前查 `process_image_name` 是 python*；探活优先于起（坑 #13）；超时必 kill 自己刚起的 pid；status_of 用 `pid_listening_on` 对账回填 |
| **3** | **端口修复在 UI 线程引入 1.5s 阻塞 + 误杀边界**：「等 1~2 秒重测」落在启动点击的同步路径上；kill 判定若与真实场景有出入（用户手动用便携 python 起的 ComfyUI 不在管）会杀掉用户进程 | 启动瞬间界面卡顿；极端场景误杀 | 等待只在「被占」低频分支；kill 双条件（python 映像 ∉ running_pids）与 `scan_orphans` 同一语义、同一 exclude 集合；日志明确报「已结束残留」可追溯；若 QA 报卡顿 → §11-6 的异步回退方案 |

（次级风险：监控栏 topmost 与全屏应用抢层——已用 `WindowDoesNotAcceptFocus`+`WA_ShowWithoutActivating` 且用户可一键退出；update_history 原子写防半写坏——已设计。）

## 11. 待明确事项

| # | 事项 | 本文假设（如与定稿不符请指出） |
|---|---|---|
| 1 | 监控栏**停靠屏的初始选择**与换屏方式 | 假设：首次 = 主窗所在屏并写入 `gpu_monitor_screen`，此后固定；规格「记住停靠屏」未给换屏 UI——**不做**换屏入口（右键仅两项）。若需右键加「停靠到屏幕 ▸」子菜单请补充 |
| 2 | 监控栏**收起态**是否跨会话记忆 | 假设：仅会话内记忆，不落盘（默认展开） |
| 3 | 主窗**收进托盘**时监控栏是否保留 | 假设：保留（只在真正退出时关闭） |
| 4 | 生成**单请求还是分文件多请求** | 假设：单请求返回整包 JSON + 截断重试一次；若实测主流模型整包超限，再拆「先 app.py 后前端」两段（+0.5 任务，不在本版） |
| 5 | 工具台**删除**是否进回收站 | 假设：进回收站（与插件卸载一致、可恢复） |
| 6 | 端口 1.5s UI 阻塞是否可接受 | 假设：可接受（低频分支）；不可接受则改 QTimer 异步状态机，**需 +1 任务** |
| 7 | README 方式一段落改动幅度 | 假设：:38-45 整段最小一致化（约 6-8 行）；若要求绝对最小可只改 :40 一行，但会留下「解压即用」自相矛盾 |
| 8 | 依赖实例被删/换端口后台卡的展示 | 假设：卡片标「依赖实例已缺失」警示但**允许启动**；若要求「依赖实例没起就禁用启动」请明确 |
| 9 | 手册九步闸门是否要求 ComfyHub 侧可见 | 假设：闸门是**生成出的工具台内部**机制，ComfyHub 只经提示词传达 + 附录 B 静态核对，不在本版 UI 实现任何闸门步骤 |

---

*本文为设计文档，未改动任何源码；git 提交由主理人审后处理。*
