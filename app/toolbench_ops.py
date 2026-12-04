# -*- coding: utf-8 -*-
"""工具台启停运行时（0.8.42 T07，纯 Python + stdlib/psutil，可被脚本测试直测）

启动四步（手册 §10.2 / 设计 §4.5.5），start() 内按序执行：
  ① probe_status(port) → 200 已在跑（坑 #13）→ 不重复起：回填 pid、开浏览器、返回；
  ② 未响应但端口被占 → pick_free_port(prefer..prefer+10) 顺延 →
     改写工具台 config.json 的 port 并同步 registry（失败则报错中止）；
  ③ 依赖实例存在 → inject_tool_url(bench, api_base(inst)) 刷 tool.url ——
     工具台与 ComfyUI 实例的**唯一**运行期耦合点；实例已被删 → 不注入、
     warn 提示「依赖实例已缺失」，仍允许启动（工具台可降级运行）；
  ④ Popen([pythonw, app.py], cwd=dir, CREATE_NO_WINDOW|DETACHED) →
     轮询 /api/status ≤10s（0.5s 间隔）→ 成功：registry 记 pid/status、
     webbrowser.open；超时：kill_tree 防半死进程、status=error、
     错误里附 tail_log() 尾 50 行。

状态对账（status_of）：pid 活 + 探活 200 → running；pid 活无响应 → error；
pid 死/0 → 先探活（ComfyHub 重启过 pid 丢失但服务还在 → running 并借道
pid_listening_on 回填），否则 stopped。

停止（stop）：pid>0 且 process_image_name basename 为 python* 才 kill_tree
（防 pid 复用误杀）；pid 已死 → 直接复位 stopped。

测试打桩点：probe_status / subprocess.Popen / proc.* / psutil.pid_exists /
webbrowser.open / _POLL_* 常量 / resolve_python 依赖的 tools_root。

0.8.48 追加第 0 步（在四步之前）：**锁死的工作台先验内容**。
`<工具台>/.cbench/origin.json` 里存着基线（签名包用作者给的那份，0.8.47 老包用
导入时现算的那份），算一遍对不上就拒绝启动。为什么不是「只靠文件只读属性」：
只读属性改一下 chmod 就没了，它只是让人「手滑改不动」，真正拦人的是哈希校验
（设计决策 8）。**只管 locked**：derivable 与老包允许就地改（详见 start 里的注释）。
"""
import json
import os
import subprocess
import sys
import time
import urllib.request
import webbrowser

import psutil

from app import process as proc
from app import toolbench_origin as origin
from app import toolbench_registry as reg

# ---- 时序常量（测试打桩：缩到毫秒级） ----
_PROBE_TIMEOUT = 1.0        # 启动前首探
_POLL_TIMEOUT = 10.0        # 启动后就绪轮询上限（秒）
_POLL_INTERVAL = 0.5        # 轮询间隔（秒）
_STATUS_TIMEOUT = 0.4       # status_of 对账探活超时（页刷新顺序探用）

# CREATE_NO_WINDOW(0x08000000) | DETACHED_PROCESS(0x00000008)：
# pythonw 无控制台、进程不随 ComfyHub 退出被带走（手册 §10.2）
_CREATEFLAGS = (0x08000000 | 0x00000008) if os.name == "nt" else 0

_NO_PYTHON_MSG = "未找到可用的 Python，请先到环境管理安装共享 Python"


# ============================ 探活 / 端口 ============================

def probe_status(port: int, timeout: float = 1.0) -> bool:
    """GET http://127.0.0.1:<port>/api/status → 是否 200（任何异常按不通）"""
    r = None
    try:
        r = urllib.request.urlopen(
            "http://127.0.0.1:%d/api/status" % int(port), timeout=timeout)
        return getattr(r, "status", None) == 200
    except Exception:               # noqa: BLE001 - 探活失败一律当不通
        return False
    finally:
        if r is not None:
            try:
                r.close()
            except Exception:       # noqa: BLE001
                pass


def pick_free_port(prefer: int) -> "int | None":
    """prefer..prefer+10 里第一个空闲端口；全占 → None"""
    prefer = int(prefer)
    for p in range(prefer, prefer + 11):
        if not proc.port_in_use(p):
            return p
    return None


# ============================ 内部小工具 ============================

def _open_url(port: int) -> None:
    """开浏览器访问工具台首页（失败静默——不阻断启动结果）"""
    try:
        webbrowser.open("http://127.0.0.1:%d/" % int(port))
    except Exception:               # noqa: BLE001
        pass


def _lookup_inst(dep_id: str) -> "dict | None":
    """按 depends_inst 从配置里取实例（找不到/读取失败 → None）

    测试可整体打桩本函数；正常路径走 config.load_config()。
    """
    if not dep_id:
        return None
    try:
        from app import config
        for i in (config.load_config().get("instances") or []):
            if str(i.get("id") or "") == str(dep_id):
                return i
    except Exception:               # noqa: BLE001 - 配置损坏当实例缺失
        return None
    return None


def _inject_step(bench: dict) -> str:
    """步骤③：依赖实例存在则刷 tool.url；返回 warn 文案（""=正常）。

    实例缺失/注入失败都**不阻断**启动（工具台自身可降级运行，
    /api/status 的 tool 灯会显示依赖不可用）。
    """
    dep = str((bench or {}).get("depends_inst") or "")
    if not dep:
        return ""                   # 导入台没依赖 → 静默
    inst = _lookup_inst(dep)
    if not inst:
        return "依赖实例已缺失，未注入 tool.url（工具台将降级运行）"
    try:
        from app.api_base import api_base
        url = api_base(inst)
        if not url:
            return "依赖实例地址为空，未注入 tool.url"
        reg.inject_tool_url(bench, url)
    except Exception as e:          # noqa: BLE001 - 注入失败不阻断
        return "注入 tool.url 失败：%s" % e
    return ""


def _rewrite_config_port(d: str, port: int) -> None:
    """改写工具台 config.json 的 port（原子写）；失败抛给调用方中止"""
    cfg_path = os.path.join(d, "config.json")
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    if not isinstance(cfg, dict):
        raise ValueError("config.json 结构异常")
    cfg["port"] = int(port)
    tmp = cfg_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, cfg_path)


def _backfill_pid(bench: dict) -> int:
    """回填/返回 pid：registry 的 pid 还活着 → 用它；否则借道端口监听者"""
    bid = str((bench or {}).get("id") or "")
    pid = int((bench or {}).get("pid") or 0)
    if pid > 0 and psutil.pid_exists(pid):
        return pid
    try:
        pids = proc.pid_listening_on(int((bench or {}).get("port") or 0))
    except Exception:               # noqa: BLE001
        pids = []
    new = int(pids[0]) if pids else 0
    if new > 0 and new != pid and bid:
        try:
            reg.update(bid, pid=new)
        except Exception:           # noqa: BLE001 - 回填失败不影响返回
            pass
    return new


# ============================ 依赖实例（0.8.47） ============================

_INST_BOOT_WAIT = 20.0      # 进程活着（pid 在）最多等多久
_INST_READY_WAIT = 90.0     # HTTP 就绪最多等多久——模型加载几十秒是常态


def instance_ready(inst: dict, timeout: float = 3.0) -> bool:
    """依赖实例的 HTTP 是否**真的就绪**（本机探 127.0.0.1，远程/隧道探 api_base）

    只探 TCP 会把「端口被别的程序占着」当成实例在跑（0.8.39 的老坑），
    所以统一走 api_base.probe()：GET /system_stats 且响应里有 ComfyUI 特征字段。
    """
    if not isinstance(inst, dict) or not inst.get("id"):
        return False
    try:
        from app.api_base import probe
        return bool(probe(inst, timeout=timeout))
    except Exception:               # noqa: BLE001 - 探活异常一律当未就绪
        return False


def ensure_instance(bench: dict, procs, timeout_s: float = _INST_READY_WAIT,
                    prog=None) -> dict:
    """启动工具台**之前**确保依赖实例在跑（未跑则拉起并等就绪）。

    为什么要有这一步（2026-12-03 客户现场）：旧流程里 `_inject_step` 只在实例
    「配置里存在」时注入 tool.url，实例根本没启动也照常把工具台拉起来 ——
    网页能打开、界面正常，但每张图都失败，客户以为工具台坏了。

    返回 {ok, msg, warn, started}：
      · 无 depends_inst（纯前端工具台）→ ok=True，什么都不做；
      · 实例已从配置里删掉 → ok=True + warn（仍允许降级启动，别把人卡死）；
      · 已在跑且 HTTP 就绪 → ok=True，零等待；
      · 拉起后进程没起来 / 起来了但 HTTP 超时 → ok=False（**别再启工具台**，
        否则又是「能开不能用」）。
    """
    dep = str((bench or {}).get("depends_inst") or "")
    if not dep:
        return {"ok": True, "msg": "", "warn": "", "started": False}
    inst = _lookup_inst(dep)
    if not inst:
        return {"ok": True, "msg": "", "started": False,
                "warn": "依赖实例已不存在，工具台将降级启动"}
    if instance_ready(inst):
        return {"ok": True, "msg": "", "warn": "", "started": False}
    if procs is None:               # 测试替身/无主窗时别硬拦
        return {"ok": True, "msg": "", "started": False,
                "warn": "未拿到实例管理器，未启动实例"}
    name = str(inst.get("name") or dep)
    if callable(prog):
        prog("正在启动 ComfyUI 实例「%s」…" % name)
    try:
        procs.get(inst).start(inst, open_browser=False)
    except Exception as e:          # noqa: BLE001 - 人话报给调用方
        return {"ok": False, "msg": "启动实例失败：%s" % e,
                "warn": "", "started": False}

    # ① 先等进程活着（Popen 成功 ≠ 能起来：缺依赖会秒退）
    deadline = time.time() + min(_INST_BOOT_WAIT, max(1.0, timeout_s))
    alive = False
    while time.time() < deadline:
        try:
            if procs.is_running(inst):
                alive = True
                break
        except Exception:           # noqa: BLE001
            pass
        time.sleep(0.5)
    if not alive:
        return {"ok": False, "started": True, "warn": "",
                "msg": "实例「%s」没有启动成功（常见原因：Python 路径无效、"
                       "端口被占用）" % name}

    # ② 再等 HTTP 就绪（模型导入/编译可能要几十秒）
    if callable(prog):
        prog("实例已启动，正在等待 ComfyUI 就绪…")
    deadline = time.time() + max(1.0, timeout_s)
    while time.time() < deadline:
        if instance_ready(inst, timeout=3.0):
            return {"ok": True, "msg": "已启动实例「%s」" % name,
                    "warn": "", "started": True}
        time.sleep(1.0)
    return {"ok": False, "started": True, "warn": "",
            "msg": "实例「%s」已启动但 %d 秒内没有就绪（可能还在加载模型），"
                   "稍后再启动工具台" % (name, int(timeout_s))}


# ============================ 启动（四步） ============================

def start(bench: dict, python_exe: str, open_browser: bool = True) -> dict:
    """启动工具台（手册 §10.2 四步，见模块 docstring）。

    返回 {ok: bool, port: int, pid: int, msg: str, warn: str}：
      · ok=True 且 msg 含「已在运行」→ 步骤①命中，未重复启动；
      · warn 非空 → 依赖实例侧问题（缺失/注入失败），不影响 ok；
      · ok=False → msg 为人话原因（端口全占/无 Python/超时+日志尾…）。
    """
    bid = str((bench or {}).get("id") or "")
    warn = ""
    d = reg.resolve_dir(bid)
    if not d or not os.path.isdir(d):
        return {"ok": False, "port": 0, "pid": 0,
                "msg": "工具台目录不存在", "warn": ""}
    # ---- 0. 锁死的工作台：启动前先校验内容（设计决策 8 的第二半）----
    # 只读属性挡不住改（chmod 回来就行），所以每次启动都拿 origin.json 的基线
    # 重算一遍哈希。基线就存在工作台目录里，不再去读 .workbench 原文——
    # 用户可能早把包删了。
    #
    # 判据是 `mode == "locked"`，**不是**「有没有基线」：
    #   · derivable 的定义就是「允许衍生」，而衍生的第一步就是改文件。
    #     改一行就起不来，那它和 locked 没区别，决策 5 的 B 选项就成了空壳。
    #   · 老包（0.8.47 没有 mode）作者没表态，不该替他加锁 —— 升级后突然
    #     起不来是兼容性事故。
    # 两者的改动痕迹由导出时的 provenance 层负责留，不靠本地拦。
    o = origin.read_origin(d)
    if o.get("mode") == origin.MODE_LOCKED:
        ok, bad = origin.check_integrity(d, o.get("files_sha256") or {})
        if not ok:
            return {"ok": False, "port": 0, "pid": 0, "warn": "",
                    "msg": "此工作台已被修改，与导入时的内容不一致，"
                           "无法启动（涉及 %d 个文件）" % len(bad)}
    port = int((bench or {}).get("port") or 0)
    if port <= 0:
        return {"ok": False, "port": 0, "pid": 0,
                "msg": "端口未配置", "warn": ""}

    # ---- ① 探活：已在跑 → 不重启（坑 #13） ----
    if probe_status(port, _PROBE_TIMEOUT):
        pid = _backfill_pid(bench)
        if open_browser:
            _open_url(port)
        return {"ok": True, "port": port, "pid": pid,
                "msg": "已在运行，未重复启动", "warn": ""}

    # ---- ② 端口被占 → 顺延并同步 config.json + registry ----
    if proc.port_in_use(port):
        new_port = pick_free_port(port)
        if not new_port:
            return {"ok": False, "port": port, "pid": 0,
                    "msg": "端口 %d 起连续 10 个均被占用" % port, "warn": ""}
        try:
            _rewrite_config_port(d, new_port)
            reg.update(bid, port=new_port)
        except Exception as e:      # noqa: BLE001 - 失败则报错中止
            return {"ok": False, "port": port, "pid": 0,
                    "msg": "改写端口失败：%s" % e, "warn": ""}
        port = new_port

    # ---- ③ 依赖实例注入 tool.url（唯一耦合点，失败不阻断） ----
    warn = _inject_step(bench)

    # ---- ④ 拉起 + 轮询 ----
    py = python_exe or resolve_python()
    if not py:
        return {"ok": False, "port": port, "pid": 0,
                "msg": _NO_PYTHON_MSG, "warn": warn}
    app_py = os.path.join(d, "app.py")
    if not os.path.isfile(app_py):
        return {"ok": False, "port": port, "pid": 0,
                "msg": "缺少 app.py，无法启动", "warn": warn}
    try:
        p = subprocess.Popen(
            [py, app_py], cwd=d, creationflags=_CREATEFLAGS,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL)
    except Exception as e:          # noqa: BLE001
        return {"ok": False, "port": port, "pid": 0,
                "msg": "启动失败：%s" % e, "warn": warn}
    pid = int(p.pid or 0)

    deadline = time.time() + _POLL_TIMEOUT
    while True:
        if probe_status(port, _STATUS_TIMEOUT):
            try:
                reg.update(bid, pid=pid, status="running")
            except Exception as e:  # noqa: BLE001
                return {"ok": True, "port": port, "pid": pid,
                        "msg": "已启动（注册表回写失败：%s）" % e, "warn": warn}
            if open_browser:
                _open_url(port)
            return {"ok": True, "port": port, "pid": pid,
                    "msg": "已启动", "warn": warn}
        if time.time() >= deadline:
            break
        time.sleep(_POLL_INTERVAL)

    # 超时：杀半步进程、记 error、附日志尾
    try:
        proc.kill_tree(pid)
    except Exception:               # noqa: BLE001
        pass
    try:
        reg.update(bid, pid=0, status="error")
    except Exception:               # noqa: BLE001
        pass
    msg = "启动超时：%d 秒内 /api/status 无响应，已终止进程" % int(_POLL_TIMEOUT)
    tail = tail_log(bench, 50)
    if tail.strip():
        msg += "\n—— 日志尾部 ——\n" + tail
    return {"ok": False, "port": port, "pid": pid, "msg": msg, "warn": warn}


# ============================ 停止 / 状态对账 ============================

def stop(bench: dict) -> dict:
    """停止工具台（image 校验防 pid 复用误杀）。

    pid≤0 → 复位 stopped；pid 已死 → 复位 stopped；
    pid 活且映像非 python* → **不杀**（被别的程序复用了 pid），复位并说明；
    pid 活且映像为 python*/查不到 → kill_tree → pid=0、stopped。
    """
    bid = str((bench or {}).get("id") or "")
    pid = int((bench or {}).get("pid") or 0)
    if pid <= 0:
        if bid:
            try:
                reg.update(bid, pid=0, status="stopped")
            except Exception:       # noqa: BLE001
                pass
        return {"ok": True, "msg": "未在运行"}
    if not psutil.pid_exists(pid):
        if bid:
            try:
                reg.update(bid, pid=0, status="stopped")
            except Exception:       # noqa: BLE001
                pass
        return {"ok": True, "msg": "进程已退出，状态已复位"}
    img = proc.process_image_name(pid)
    name = os.path.basename(img).lower() if img else ""
    if img and not name.startswith("python"):
        # pid 被无关程序复用 → 绝不误杀；原服务实际已不在
        if bid:
            try:
                reg.update(bid, pid=0, status="stopped")
            except Exception:       # noqa: BLE001
                pass
        return {"ok": True,
                "msg": "原进程已退出（PID %d 已被 %s 复用，未误杀）"
                       % (pid, name or "其他程序")}
    try:
        proc.kill_tree(pid)
    except Exception as e:          # noqa: BLE001
        return {"ok": False, "msg": "停止失败：%s" % e}
    if bid:
        try:
            reg.update(bid, pid=0, status="stopped")
        except Exception:           # noqa: BLE001
            pass
    return {"ok": True, "msg": "已停止"}


def status_of(bench: dict) -> str:
    """状态对账 → running | stopped | error | unknown（设计 §4.5.5）

    pid 活 + 探活 200 → running；pid 活无响应 → error（无响应）；
    pid 死/0 → 先探活，200 → running（回填 pid），否则 stopped。
    """
    pid = int((bench or {}).get("pid") or 0)
    port = int((bench or {}).get("port") or 0)
    if port <= 0:
        return "unknown"
    if pid > 0 and psutil.pid_exists(pid):
        return "running" if probe_status(port, _STATUS_TIMEOUT) else "error"
    if probe_status(port, _STATUS_TIMEOUT):
        _backfill_pid(bench)        # ComfyHub 重启过：pid 丢了服务还在
        return "running"
    return "stopped"


# ============================ 解析 / 日志 / 打开 ============================

def resolve_python() -> "str | None":
    """三级回落：共享便携 tools_root()/python/pythonw.exe →
    开发态 sys.executable 同目录 pythonw.exe → None（人话报错在 start）"""
    # ① 共享便携 Python（工具台零依赖，任何 3.10+ 都能跑）
    try:
        from app.bootstrap import tools_root
        cand = os.path.join(tools_root(), "python", "pythonw.exe")
        if os.path.isfile(cand):
            return cand
    except Exception:               # noqa: BLE001
        pass
    # ② 开发态：当前解释器同目录的 pythonw
    try:
        d = os.path.dirname(os.path.abspath(sys.executable))
        cand = os.path.join(d, "pythonw.exe")
        if os.path.isfile(cand):
            return cand
    except Exception:               # noqa: BLE001
        pass
    # ③ 都没有 → 调用方报「请先到环境管理安装共享 Python」
    return None


def tail_log(bench: dict, n: int = 200) -> str:
    """工具台自己的日志尾（<bench>/data/app.log，pythonw 无 stdout 的唯一来源）

    文件不存在/读失败 → 空串（不抛——日志辅助不该打断主流程）。
    """
    d = reg.resolve_dir(str((bench or {}).get("id") or ""))
    if not d:
        return ""
    p = os.path.join(d, "data", "app.log")
    if not os.path.isfile(p):
        return ""
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except OSError:
        return ""
    try:
        n = max(1, int(n))
    except (TypeError, ValueError):
        n = 200
    return "".join(lines[-n:])


def open_web(bench: dict) -> None:
    """打开工具台首页浏览器（卡片「打开网页」按钮）"""
    port = int((bench or {}).get("port") or 0)
    if port > 0:
        _open_url(port)


def open_dir(bench: dict) -> None:
    """在资源管理器里打开工具台目录（卡片「打开目录」按钮）"""
    d = reg.resolve_dir(str((bench or {}).get("id") or ""))
    if not d or not os.path.isdir(d):
        raise RuntimeError("工具台目录不存在")
    if hasattr(os, "startfile"):    # Windows
        os.startfile(d)
    else:                           # 非 Windows 兜底（开发机偶发）
        raise RuntimeError("当前系统不支持打开目录")
