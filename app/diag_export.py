# -*- coding: utf-8 -*-
"""导出日志包：把排查问题需要的东西打成一个 zip（2026-12-02 用户需求）

客户原话：「加一个『导出日志』，日志里面包含软件的运行情况，ComfyUI 的运行情况，
各个组件的运行情况那些，以便用户发回来可以判断问题」。

所以产出不是一个文本，而是一包：

  00_清单.txt                  包内文件清单 + 现场摘要（先看这个）
  06_现场.txt                  失败现场：用户卡在哪一步、当时的报错原文
  01_诊断摘要.txt               feedback.collect() 的成品（版本/硬件/实例/运行记录）
  02_环境与组件.txt             ComfyHub 设置 + 每个实例的内核版本、已装 torch、
                                插件清单与破损目录、模型目录规模、组件包状态、
                                实时 /system_stats（正在跑的实例）
  03_运行记录.txt               启动/正常退出/异常退出/卡死 的会话流水
  04_配置快照_已脱敏.json       出问题时用户到底是什么配置（密钥/地址已抹）
  05_控制台_本次会话.log        控制台页内存里的全部行（进程启动、ComfyUI 输出）
  logs/app.log                  ComfyHub 自身日志（尾部）
  logs/console_*.log            历史控制台日志（按天，最近 7 天）
  logs/instance_*.log           CLI 启动的实例输出
  logs/install_*.log            最近两次安装日志（装不上时最有用）
  logs/repair_*.log             最近两次修复日志
  logs/crash.log / crash.log    崩溃栈
  logs/runtime.jsonl            原始会话事件（机器可读）
  ComfyUI_<id>/user/*.log       ComfyUI 自己写的日志（存在才带）

隐私铁律（与 feedback.py 同一套，复用其脱敏实现）：
  · 不采机器名 / MAC / IP / 硬件序列号 / 联系方式
  · 路径 → %USER% / %APPDATA% / %LOCALAPPDATA% / %INSTALLDIR%
  · api_key / token / password / Bearer → ***（再用配置里的真实值精确替换一遍）
  · 只在本地写文件，不上传；由用户自己发回来

性能：读日志一律只取尾部（单文件 ≤2MB），组件扫描只做有界遍历
（模型目录最多数 5000 个文件），全程在后台线程跑，不阻塞 UI。
"""
import datetime
import glob
import json
import os
import re
import sys
import time
import zipfile

from app.paths import data_root, exe_dir

PER_FILE_BYTES = 2 * 1024 * 1024        # 单个日志文件最多带 2MB（尾部）
INSTALL_FILE_BYTES = 1536 * 1024        # 安装日志 1.5MB
MAX_MODEL_FILES = 5000                  # 模型目录统计上限（防网络盘/巨库卡住）
MAX_MODEL_DIRS = 12                     # 最多统计多少个模型子目录
RECENT_INSTALL_LOGS = 2                 # 安装/修复日志各带最近两份

MANIFEST_NAME = "00_清单.txt"

# 关心的运行时包：装错版本/装成 CPU 版是最高频问题，必须先看这几个
KEY_PACKAGES = (
    "torch", "torchvision", "torchaudio", "numpy", "xformers",
    "sageattention", "triton-windows", "transformers", "accelerate",
    "diffusers", "safetensors", "gguf", "opencv-python",
    "comfyui-frontend-package", "comfyui-workflow-templates",
    "comfyui-workflow-templates-media-assets-02",
)

_SECRET_KEYS = ("api_key", "apikey", "token", "secret", "password", "passwd",
                "auth_value", "auth_pass", "ssh_password", "ssh_key_passphrase",
                "access_key", "private_key")


# ---------------------------------------------------------------- 脱敏
def clean(text: str) -> str:
    """路径脱敏 + 密钥打码（复用 feedback 的实现，避免两套规则打架）"""
    try:
        from app.feedback import sanitize
        return sanitize(text or "")
    except Exception:
        return text or ""


def _mask_host(url: str) -> str:
    """远程地址只留协议与端口：IP/域名属隐私，排障时知道「远程 + 端口」就够"""
    u = str(url or "").strip()
    if not u:
        return ""
    m = re.match(r"^([a-zA-Z]+)://([^/:]+)(:\d+)?", u)
    if not m:
        return "***"
    return f"{m.group(1)}://***{m.group(3) or ''}"


def _safe_name(s: str) -> str:
    s = re.sub(r"[^\w\-.]+", "_", str(s or ""), flags=re.UNICODE).strip("_")
    return s or "inst"


# ---------------------------------------------------------------- 文件工具
def _read_tail(path: str, limit: int = PER_FILE_BYTES) -> str:
    """读文件尾部（按字节截断再解码），带「已截断」说明；读不动如实返回空"""
    try:
        size = os.path.getsize(path)
    except OSError:
        return ""
    try:
        with open(path, "rb") as f:
            if size > limit:
                f.seek(size - limit)
                head = f"（文件共 {size / 1048576:.1f} MB，仅保留最后 {limit / 1048576:.1f} MB）\n"
            else:
                head = ""
            data = f.read()
        return head + data.decode("utf-8", "replace")
    except Exception:
        return ""


def _dir_stats(path: str, max_files: int = MAX_MODEL_FILES) -> tuple:
    """有界递归统计 (文件数, 字节数, 是否被截断)"""
    count = size = 0
    truncated = False
    try:
        for root, _dirs, files in os.walk(path):
            for fn in files:
                if count >= max_files:
                    truncated = True
                    break
                try:
                    size += os.path.getsize(os.path.join(root, fn))
                except OSError:
                    pass
                count += 1
            if truncated:
                break
    except Exception:
        return count, size, True
    return count, size, truncated


def _fmt_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if abs(n) < 1024 or unit == "GB":
            return f"{n:.1f} {unit}"
        n /= 1024.0
    return f"{n:.1f} GB"


def _git_commit(path: str) -> str:
    """读 .git/HEAD 拿短提交号（不走 git 子进程，避免拖慢导出）"""
    try:
        head_file = os.path.join(path, ".git", "HEAD")
        if not os.path.isfile(head_file):
            return ""
        head = open(head_file, encoding="utf-8", errors="replace").read().strip()
        if head.startswith("ref:"):
            ref = head.split(" ", 1)[1].strip()
            ref_file = os.path.join(path, ".git", ref.replace("/", os.sep))
            if os.path.isfile(ref_file):
                return open(ref_file, encoding="utf-8", errors="replace").read().strip()[:8]
            packed = os.path.join(path, ".git", "packed-refs")
            if os.path.isfile(packed):
                for line in open(packed, encoding="utf-8", errors="replace"):
                    parts = line.strip().split(" ")
                    if len(parts) == 2 and parts[1] == ref:
                        return parts[0][:8]
            return ""
        return head[:8]
    except Exception:
        return ""


def _site_packages(python_exe: str) -> str:
    """从解释器路径推断 site-packages（不启动 Python：启动要 2~10 秒）"""
    if not python_exe:
        return ""
    p = os.path.abspath(python_exe)
    home = os.path.dirname(p)
    cands = []
    if os.path.basename(home).lower() in ("scripts", "bin"):
        base = os.path.dirname(home)
        cands += [os.path.join(base, "Lib", "site-packages"),
                  os.path.join(base, "lib", "site-packages")]
    cands += [os.path.join(home, "Lib", "site-packages"),
              os.path.join(home, "lib", "site-packages")]
    for c in cands:
        if os.path.isdir(c):
            return c
    return ""


def _installed_packages(python_exe: str) -> tuple:
    """扫 dist-info 目录得到关键包版本 → (site_packages, {name: version})"""
    sp = _site_packages(python_exe)
    out = {}
    if not sp:
        return "", out
    want = {re.sub(r"[-_.]+", "-", k.lower()) for k in KEY_PACKAGES}
    try:
        for name in os.listdir(sp):
            low = name.lower()
            if not low.endswith(".dist-info"):
                continue
            stem = name[:-len(".dist-info")]
            if "-" not in stem:
                continue
            pkg, ver = stem.rsplit("-", 1)
            key = re.sub(r"[-_.]+", "-", pkg.lower())
            if key in want and key not in out:
                out[key] = ver
    except Exception:
        pass
    return sp, out


# ---------------------------------------------------------------- 环境
def collect_environment(cfg=None) -> str:
    from app.config import APP_VERSION
    from app import runtime_log

    cfg = cfg if cfg is not None else _load_cfg()
    L = ["===== 环境（自动采集，已脱敏）====="]
    L.append(f"生成时间: {datetime.datetime.now():%Y-%m-%d %H:%M:%S}")
    L.append(f"ComfyHub: v{APP_VERSION}")
    frozen = getattr(sys, "frozen", False)
    portable = frozen and os.path.isdir(os.path.join(exe_dir(), "data"))
    L.append(f"运行形态: {'便携模式' if portable else ('安装版' if frozen else '开发态')}")
    L.append(f"数据目录: {clean(data_root())}")
    L.append(f"程序目录: {clean(exe_dir())}")
    try:
        wv = sys.getwindowsversion()
        L.append(f"系统: Windows {wv.major}.{wv.minor} (build {wv.build}) "
                 f"{sys.maxsize > 2**32 and '64bit' or '32bit'}")
    except Exception:
        import platform
        L.append(f"系统: {platform.system()} {platform.release()} {platform.machine()}")
    L.append(f"Python: {sys.version.split()[0]}")
    try:
        import PySide6
        L.append(f"PySide6: {getattr(PySide6, '__version__', '?')}")
    except Exception:
        L.append("PySide6: ?")

    # ---- 硬件（型号与容量，不含序列号）----
    try:
        from app.sysinfo import cpu_info, ram_info
        c, r = cpu_info(), ram_info()
        L.append(f"CPU: {c['name']} ({c['cores_physical']}C/{c['cores_logical']}T)")
        L.append(f"内存: {r['total_gb']:.1f} GB")
    except Exception as e:
        L.append(f"CPU/内存: 检测失败 ({type(e).__name__})")
    try:
        from app.bootstrap import detect_gpu, pick_torch_variant
        g = detect_gpu()
        L.append(f"显卡: {getattr(g, 'label', g)}")
        try:
            variant, plan = pick_torch_variant(g)
            note = ""
            if plan:
                note = f"（ROCm {plan.get('note', '')}）"
            L.append(f"torch 变体: 应装 {variant}{note}")
        except Exception:
            pass
    except Exception as e:
        L.append(f"显卡: 检测失败 ({type(e).__name__})")

    # ---- 设置（只挑影响排障的项，敏感值不采）----
    try:
        st = (cfg or {}).get("settings") or {}
        L.append("")
        L.append("---- 全局设置 ----")
        for k in ("theme", "lang", "pypi_mirror", "github_proxy", "git_proxy",
                  "torch_variant", "update_auto_check", "gpu_monitor_enabled"):
            if k in st and st.get(k) not in (None, ""):
                L.append(f"{k}: {st.get(k)}")
        L.append(f"AI 接口: {st.get('ai_base') or '（未配置）'}"
                 f" / 模型 {st.get('ai_model') or '（默认）'}")
    except Exception as e:
        L.append(f"（设置读取失败：{type(e).__name__}）")

    # ---- 会话流水摘要 ----
    try:
        s = runtime_log.summary()
        L.append("")
        L.append(f"近 {s['days']} 天会话: 启动 {s['starts']} 次 / 正常退出 {s['exits']} 次 / "
                 f"异常退出 {s['crashes']} 次 / 卡死 {s['hangs']} 次"
                 + (f" / 平均运行 {s['avg_minutes']} 分钟" if s["avg_minutes"] else ""))
    except Exception:
        L.append("（运行记录读取失败）")
    return clean("\n".join(L))


def _load_cfg() -> dict:
    try:
        from app.config import load_config
        return load_config()
    except Exception:
        return {}


# ---------------------------------------------------------------- 实例 / 组件
def _one_instance(inst: dict, procs=None, states: dict | None = None) -> list:
    from app.instance import read_comfyui_version

    L = []
    iid = inst.get("id", "?")
    remote = str(inst.get("kind") or "local") == "remote"
    L.append(f"---- 实例：{inst.get('name') or iid}（{iid}）----")
    L.append(f"类型: {'远程' if remote else '本机'}")
    if remote:
        from app.api_base import saved_api_base
        L.append(f"地址: {_mask_host(saved_api_base(inst))}")
        L.append(f"认证: {inst.get('auth_type') or 'none'}"
                 f"（TLS 校验 {'开' if inst.get('tls_verify', True) else '关'}）")
    L.append(f"端口: {inst.get('port')}")

    # 运行状态：优先用调用方在 UI 线程算好的 states（QProcess 状态不宜跨线程读），
    # 没有就在本线程读 ProcManager 的缓存（CLI / 测试路径）。
    state = "未知"
    try:
        if states and iid in states:
            state = str(states.get(iid) or "未知")
        elif procs is not None:
            own = getattr(procs, "is_own", None)
            running = getattr(procs, "is_running", None)
            if callable(own) and own(inst):
                state = "运行中（本程序启动）"
            elif callable(running) and running(inst):
                state = "运行中（外部进程/远程）"
            else:
                state = "未运行"
    except Exception:
        pass
    L.append(f"状态: {state}")

    if remote:
        L.append("目录/组件: 远程实例不做本机扫描（需在远端机器上查看）")
        if state == "未运行":
            L.append("实时状态: 跳过（实例未运行）")
        else:
            _append_live_stats(L, inst)
        return L

    cp = str(inst.get("comfyui_path") or "")
    L.append(f"ComfyUI 目录: {clean(cp) or '（未设置）'}")
    L.append(f"Python: {clean(inst.get('python_path') or '') or '（未设置）'}")
    if not cp or not os.path.isdir(cp):
        L.append("⚠ 目录不存在——实例可能已移动或未装好")
        return L

    L.append(f"内核版本: {read_comfyui_version(cp)}")
    commit = _git_commit(cp)
    if commit:
        L.append(f"内核提交: {commit}")

    # ---- 关键包（torch 装成 CPU 版是最常见问题）----
    sp, pkgs = _installed_packages(str(inst.get("python_path") or ""))
    L.append(f"site-packages: {clean(sp) or '（未找到）'}")
    if pkgs:
        L.append("关键包: " + "；".join(f"{k}={v}" for k, v in sorted(pkgs.items())))
    else:
        L.append("关键包: （未读到 dist-info，可能解释器路径不对）")

    # ---- 插件 ----
    nodes = os.path.join(cp, "custom_nodes")
    if os.path.isdir(nodes):
        names, broken, disabled = [], [], []
        try:
            for n in sorted(os.listdir(nodes)):
                p = os.path.join(nodes, n)
                if not os.path.isdir(p) or n.startswith("__"):
                    continue
                names.append(n)
                if n.endswith(".disabled"):
                    disabled.append(n)
                elif not os.path.isfile(os.path.join(p, "__init__.py")):
                    broken.append(n)
        except Exception:
            pass
        L.append(f"插件: 共 {len(names)} 个（启用 {len(names) - len(disabled)}，"
                 f"禁用 {len(disabled)}，目录不完整 {len(broken)}）")
        if broken:
            L.append("  目录不完整（缺 __init__.py，需重装）: " + "、".join(broken[:20])
                     + ("…" if len(broken) > 20 else ""))
        if disabled:
            L.append("  已禁用: " + "、".join(disabled[:20])
                     + ("…" if len(disabled) > 20 else ""))
        if any(n.lower().startswith("comfyui-manager") for n in names):
            L.append("  ComfyUI-Manager: 已安装")
    else:
        L.append("插件: （无 custom_nodes 目录）")

    # ---- 模型目录规模（有界统计，避免几十万文件的库卡住导出）----
    models_dir = str(inst.get("models_dir") or os.path.join(cp, "models"))
    if os.path.isdir(models_dir):
        rows = []
        try:
            subs = sorted(d for d in os.listdir(models_dir)
                          if os.path.isdir(os.path.join(models_dir, d)))[:MAX_MODEL_DIRS]
            for d in subs:
                cnt, size, trunc = _dir_stats(os.path.join(models_dir, d))
                if cnt:
                    rows.append(f"{d} {cnt} 个/{_fmt_size(size)}"
                                + ("(≥)" if trunc else ""))
        except Exception:
            pass
        L.append("模型目录: " + ("；".join(rows) if rows else "（空或未下载）"))

    # ---- ComfyUI 自己的日志（存在才记）----
    port = inst.get("port") or 8188
    cands = [os.path.join(cp, "user", f"comfyui_{port}.log"),
             os.path.join(cp, "comfyui.log")]
    for p in cands:
        if os.path.isfile(p):
            try:
                L.append(f"日志: {clean(p)}（{_fmt_size(os.path.getsize(p))}）")
            except OSError:
                L.append(f"日志: {clean(p)}")

    if state == "未运行":
        L.append("实时状态: 跳过（实例未运行）")
    else:
        _append_live_stats(L, inst)
    return L


def _append_live_stats(L: list, inst: dict) -> None:
    """正在跑的实例补一段 /system_stats（真实显存、torch、队列）"""
    try:
        from app import api_base as apib
        st = apib.request_json(inst, "/system_stats", timeout=4)
    except Exception as e:
        L.append(f"实时状态: 读取失败（{type(e).__name__}）")
        return
    try:
        sy = st.get("system") or {}
        dev = (st.get("devices") or [{}])[0] or {}
        L.append("实时状态: ComfyUI %s / Python %s / torch %s / 设备 %s / "
                 "显存 %.1f/%.1f GB" % (
                     sy.get("comfyui_version") or "?",
                     sy.get("python_version") or "?",
                     sy.get("pytorch_version") or "?",
                     dev.get("name") or "?",
                     (dev.get("vram_free") or 0) / 1024 ** 3,
                     (dev.get("vram_total") or 0) / 1024 ** 3))
        try:
            q = apib.request_json(inst, "/queue", timeout=4)
            L.append("队列: 运行 %d / 等待 %d" % (len(q.get("queue_running") or []),
                                                len(q.get("queue_pending") or [])))
        except Exception:
            pass
    except Exception:
        L.append("实时状态: 解析失败")


def collect_components(cfg=None, procs=None, states: dict | None = None) -> str:
    """逐实例的组件与运行情况（这是「各个组件的运行情况」那一节）"""
    cfg = cfg if cfg is not None else _load_cfg()
    L = ["===== 实例与组件 ====="]
    insts = cfg.get("instances") or []
    if not insts:
        L.append("（无实例）")
        return clean("\n".join(L))
    for inst in insts:
        L.append("")
        try:
            L.extend(_one_instance(inst, procs, states))
        except Exception as e:
            L.append(f"（该实例采集失败：{type(e).__name__}: {e}）")
    return clean("\n".join(L))


# ---------------------------------------------------------------- 配置快照
def _scrub(obj, key=""):
    """递归抹掉密钥与远程地址；保留结构，便于看「用户到底怎么配的」"""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            lk = str(k).lower()
            if lk.startswith("_"):           # 内部字段（_migrate_key 等）
                continue
            if lk in ("cloud_start", "cloud_stop") and isinstance(v, dict):
                out[k] = {"url": _mask_host(v.get("url", "")),
                          "method": v.get("method", ""),
                          "_note": "headers/body 已省略（可能含密钥）"}
                continue
            if lk == "base_url":
                out[k] = _mask_host(v)
                continue
            if lk == "ssh_host":
                out[k] = "***" if str(v or "").strip() else ""
                continue
            if any(s in lk for s in _SECRET_KEYS):
                out[k] = "***" if str(v or "").strip() else ""
                continue
            out[k] = _scrub(v, lk)
        return out
    if isinstance(obj, list):
        return [_scrub(x, key) for x in obj]
    if isinstance(obj, str):
        return clean(obj)
    return obj


def config_snapshot(cfg=None) -> str:
    cfg = cfg if cfg is not None else _load_cfg()
    try:
        return json.dumps(_scrub(cfg), ensure_ascii=False, indent=2)
    except Exception as e:
        return json.dumps({"error": f"{type(e).__name__}: {e}"}, ensure_ascii=False)


# ---------------------------------------------------------------- 日志清单
def log_sources(cfg=None) -> list:
    """[(zip 内路径, 磁盘路径, 单文件字节上限)] —— 只列存在的"""
    cfg = cfg if cfg is not None else _load_cfg()
    root = data_root()
    logs = os.path.join(root, "logs")
    out = []

    def add(arc, path, limit=PER_FILE_BYTES):
        try:
            if path and os.path.isfile(path):
                out.append((arc, path, limit))
        except Exception:
            pass

    add("logs/app.log", os.path.join(logs, "app.log"))
    add("logs/crash.log", os.path.join(logs, "crash.log"))
    add("crash.log", os.path.join(root, "crash.log"))
    add("logs/runtime.jsonl", os.path.join(logs, "runtime.jsonl"))

    # 控制台日志（本次改动新增的按天落盘）——最近 7 天全带
    try:
        from app import console_log
        for p in console_log.files(7):
            add("logs/" + os.path.basename(p), p)
    except Exception:
        pass

    for p in sorted(glob.glob(os.path.join(logs, "instance_*.log"))):
        add("logs/" + os.path.basename(p), p)

    for pat, limit in (("install_*.log", INSTALL_FILE_BYTES),
                       ("repair_*.log", INSTALL_FILE_BYTES)):
        found = sorted(glob.glob(os.path.join(logs, pat)),
                       key=lambda x: os.path.getmtime(x), reverse=True)
        for p in found[:RECENT_INSTALL_LOGS]:
            add("logs/" + os.path.basename(p), p, limit)

    # 自动更新日志
    try:
        from app.updater import updates_dir
        add("logs/update.log", os.path.join(updates_dir(), "update.log"),
            INSTALL_FILE_BYTES)
    except Exception:
        pass

    # ComfyUI 自己的日志（本机实例）
    for inst in (cfg.get("instances") or []):
        if str(inst.get("kind") or "local") == "remote":
            continue
        cp = str(inst.get("comfyui_path") or "")
        if not cp:
            continue
        tag = _safe_name(inst.get("id") or "inst")
        port = inst.get("port") or 8188
        add(f"ComfyUI_{tag}/user/comfyui_{port}.log",
            os.path.join(cp, "user", f"comfyui_{port}.log"))
        add(f"ComfyUI_{tag}/comfyui.log", os.path.join(cp, "comfyui.log"))
    return out


def _console_text(console_lines) -> str:
    """控制台内存行 → 文本（最多 4000 行，超出给提示）"""
    if not console_lines:
        return ""
    total = len(console_lines)
    rows = list(console_lines)[-4000:]
    head = (f"（本次会话控制台共 {total} 行，"
            + (f"仅保留最后 {len(rows)} 行）\n" if total > len(rows) else "全部如下）\n"))
    return head + clean("\n".join(f"[{iid}] {line}" for iid, line in rows))


# ---------------------------------------------------------------- 打包
def build_zip(out_path: str, cfg=None, procs=None, console_lines=None,
              states: dict | None = None, incident=None, log=print) -> dict:
    """生成日志包，返回 {"path", "files": [...], "bytes", "warnings": [...]}

    incident（2026-12-07）：失败现场的上下文——用户从哪个界面点的导出、
    界面当时显示的报错。有它才知道该往哪看：只有日志没有现场，等于把
    几万行输出丢给人猜。

    · 任何单个来源失败都只记 warning，不中断（少一个文件也要把包给出去）
    · 先写 .part 再 os.replace：中途失败不会留下半个 zip 给用户
    """
    cfg = cfg if cfg is not None else _load_cfg()
    started = time.time()
    warnings = []
    out_path = os.path.abspath(out_path)
    d = os.path.dirname(out_path)
    if d:
        os.makedirs(d, exist_ok=True)

    texts = []
    # 现场排最前：打开包第一件事就是看「用户当时在干什么、报了什么」
    if incident:
        try:
            texts.append(("06_现场.txt", _incident_text(incident)))
        except Exception as e:
            warnings.append(f"现场记录写入失败：{type(e).__name__}: {e}")
    try:
        from app.feedback import collect as _fb_collect
        texts.append(("01_诊断摘要.txt", _fb_collect()))
    except Exception as e:
        warnings.append(f"诊断摘要生成失败：{type(e).__name__}: {e}")
        texts.append(("01_诊断摘要.txt", f"（生成失败：{type(e).__name__}: {e}）"))
    try:
        texts.append(("02_环境与组件.txt",
                      collect_environment(cfg) + "\n\n"
                      + collect_components(cfg, procs, states)))
    except Exception as e:
        warnings.append(f"环境采集失败：{type(e).__name__}: {e}")
    try:
        from app import runtime_log
        texts.append(("03_运行记录.txt", clean(runtime_log.describe(limit=120))))
    except Exception as e:
        warnings.append(f"运行记录读取失败：{type(e).__name__}: {e}")
    texts.append(("04_配置快照_已脱敏.json", config_snapshot(cfg)))
    try:
        ct = _console_text(console_lines if console_lines is not None
                           else _buffer_lines(procs))
        if ct:
            texts.append(("05_控制台_本次会话.log", ct))
    except Exception as e:
        warnings.append(f"控制台日志收集失败：{type(e).__name__}: {e}")

    written = []
    tmp = out_path + ".part"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for arc, text in texts:
                try:
                    z.writestr(arc, text)
                    written.append((arc, len(text.encode("utf-8", "replace"))))
                except Exception as e:
                    warnings.append(f"{arc} 写入失败：{type(e).__name__}")
            for arc, path, limit in log_sources(cfg):
                try:
                    text = _read_tail(path, limit)
                    if not text:
                        continue
                    z.writestr(arc, clean(text))
                    written.append((arc, len(text.encode("utf-8", "replace"))))
                except Exception as e:
                    warnings.append(f"{arc} 读取失败：{type(e).__name__}")
            z.writestr(MANIFEST_NAME,
                       _manifest(cfg, written, warnings, started, incident))
        os.replace(tmp, out_path)
    except Exception:
        try:
            if os.path.isfile(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise

    total = sum(s for _n, s in written)
    try:
        log(f"日志包已生成：{out_path}（{len(written)} 个文件，{_fmt_size(os.path.getsize(out_path))}）")
    except Exception:
        pass
    return {"path": out_path, "files": written, "bytes": total,
            "zip_bytes": os.path.getsize(out_path) if os.path.isfile(out_path) else 0,
            "warnings": warnings}


def _buffer_lines(procs) -> list:
    try:
        return list(getattr(procs, "log_buffer", []) or [])
    except Exception:
        return []


def _incident_text(incident: dict) -> str:
    """把「用户当时卡在哪一步、界面报了什么」写成一段人话

    没有这一段，日志包就是几万行输出 + 一张不知道从哪来的报错；有了它，
    打开包三秒就能定位到该看哪个文件。
    """
    L = ["===== 失败现场（点「导出日志包」时界面上是什么）====="]
    L.append(f"导出时间: {datetime.datetime.now():%Y-%m-%d %H:%M:%S}")
    where = str(incident.get("where") or "").strip()
    if where:
        L.append(f"位置: {where}")
    summary = str(incident.get("summary") or "").strip()
    if summary:
        L.append(f"现象: {summary}")
    detail = str(incident.get("detail") or "").strip()
    if detail:
        L += ["", "---- 界面上的完整报错 ----", detail]
    extra = incident.get("extra") or {}
    if isinstance(extra, dict) and extra:
        L += ["", "---- 当时的参数 ----"]
        for k, v in extra.items():
            L.append(f"{k}: {v}")
    L += ["", "【怎么用】先按「位置 / 现象」确认卡在哪一步，"
          "再对照 logs/install_*.log、logs/repair_*.log 与 "
          "05_控制台_本次会话.log 找同一时刻的输出。"]
    return clean("\n".join(L))


def _manifest(cfg, written: list, warnings: list, started: float,
              incident=None) -> str:
    from app.config import APP_VERSION
    total = sum(s for _n, s in written)
    L = ["ComfyHub 日志包",
         "=" * 40,
         f"生成时间: {datetime.datetime.now():%Y-%m-%d %H:%M:%S}",
         f"软件版本: v{APP_VERSION}",
         f"内容: 除本清单外共 {len(written)} 个文件，原始 {_fmt_size(total)}"]
    if incident:
        where = str(incident.get("where") or "").strip()
        summary = str(incident.get("summary") or "").strip()
        if where or summary:
            L += ["", "---- 现场（详见 06_现场.txt）----"]
            if where:
                L.append(f"位置: {where}")
            if summary:
                L.append(f"现象: {summary}")
    L += ["",
         "【隐私】路径已替换为 %USER% / %APPDATA% 等变量，"
         "api_key / token / 密码已替换为 ***，不含机器名、IP、硬件序列号。",
         "【说明】本包只在本地生成，软件不会自动上传；请自行发给开发者。",
         "",
         "---- 文件清单 ----"]
    for name, size in written:
        L.append(f"{size:>10}  {name}")
    if warnings:
        L += ["", "---- 采集告警（不影响其余内容）----"] + [f"· {w}" for w in warnings]
    L += ["", f"耗时 {time.time() - started:.1f}s"]
    return "\n".join(L)


def default_path() -> str:
    """默认保存位置：桌面（没有就用户目录）"""
    home = os.path.expanduser("~")
    desk = os.path.join(home, "Desktop")
    base = desk if os.path.isdir(desk) else home
    return os.path.join(base, f"ComfyHub_日志_{datetime.datetime.now():%Y%m%d_%H%M%S}.zip")
