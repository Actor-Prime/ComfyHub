# -*- coding: utf-8 -*-
"""工作台的「来源档案」与防篡改基线（0.8.48 `.workbench` 版权保护）

这个模块解决什么问题
--------------------
签名（cbench_sig）证明「这个包是谁发的」；但用户导入后**每次启动**都得重新
问一句「硬盘上这份东西还是作者发的那份吗」。两种做法都不行：

  · 每次启动去读 `.workbench` 原文 → 用户可能已经把包删了；
  · 每次启动去读 registry → 同上，注册表里不该塞几十 KB 的哈希表。

所以导入时把两样东西**就地落盘**到 `<工具台目录>/.cbench/origin.json`：

    {"version": 1,
     "provenance":   [...],        # 代价链（签名层的完整副本，供下一次导出继承）
     "source_hash":  "sha256:...", # 当初那个 .workbench 文件的指纹（换包时可核对）
     "files_sha256": {"app.py": "…"},   # 防篡改基线
     "mode": "locked" | "derivable" | "",
     "verify": "ok" | "none" | "bad",   # 导入那一次的验签结论（快照）
     "baseline": "signed" | "on_import" | "",  # 这份基线是谁算的（见 write_origin）
     "written_at": "ISO8601"}

`verify` 与 `baseline` 是**两件不同的事**，别混：
  · `verify == "none"`     → 不知道这包**是谁**发的（老包没签名）
  · `baseline == "on_import"` → 但从**导入这一刻**起内容没被动过
前者管「来源可信」，后者管「导入后有没有被改」。0.8.47 的老包没有哈希，
所以导入时现算一份。**注意**：基线只对 `mode == "locked"` 的包在启动时强制校验
（见 toolbench_ops 第 0 步）。`derivable` 与老包虽然也落基线，但改动能启动 ——
derivable 的定义就是「允许衍生」，而衍生的第一步就是改文件；老包作者没表态，
不该替他加锁。

【诚实的局限：origin.json 不是安全边界】
--------------------------------------
`origin.json` 是**本地明文、没有任何签名保护**的。所以「把里面的 mode 改成
derivable，再去改文件」就能绕开 locked 校验。这跟「防扩散无解」是同一类问题：
**单机没有可信根，本地文件防不了本地篡改。**
locked 挡的是**手滑和无心的修改**（"我就改一行试试"），不是有心人。
真正的证据链在 `.workbench` 包的签名里 —— 那才是别人拿到你的包时能验的东西。
别把它当成 DRM，也别在文案里承诺它挡得住谁。

为什么 `config.json` 不进基线（重要，别改回去）
----------------------------------------------
`config.json` 里的 `port` 和 `tool.url` 是**运行时**字段：端口被占时
toolbench_ops 会把 port 顺延并改写文件，启动前还会注入依赖实例的 tool.url。
把它们纳入基线，第一次换机启动就会「检测到被修改，无法启动」——正好把
锁死机制变成「装了就用不了」。设计决策 11 本来就把 port 排除在签名之外，
这里保持一致：**锁的是代码与界面，不是运行时配置**。

`.cbench/` 目录本身在导出时被排除（见 toolbench_pack._SKIP_DIRS），
否则会把上一层的 origin.json 塞进新包，衍生者一导出就把别人的档案带上车。
"""
import hashlib
import json
import os
import stat
import time

# 打包模式（设计决策 5）。**常量放在这里**是为了让 ops 能直接用而不必 import
# toolbench_pack（pack 依赖 reg/origin/sig/identity，ops 再依赖 pack 容易绕成环）。
# toolbench_pack 从本模块再导出同名常量，保证两处永远同值。
MODE_LOCKED = "locked"
MODE_DERIVABLE = "derivable"
MODES = (MODE_LOCKED, MODE_DERIVABLE)
# 注意 ""（空串）是合法取值：表示「包里没有声明模式」——
# 0.8.47 老包没有这个概念，无名导出也不该假装有约束力。

# origin.json 相对工具台目录的位置
# ⚠️ `.cbench` 是**协议**的一部分，不是给人看的后缀（包后缀 0.8.48 已改叫
# `.workbench`，两者名字不同是**有意的**，别以为漏改）。它是已导入工作台在
# 盘上的目录：改这个常量不会报错，只会让所有老用户读不到 origin.json →
# `check_integrity` 按「验不了就不拦」静默返回 ok → **locked 集体悄悄失效**。
# 真要改，必须连 origin.json 的迁移一起做（把老目录的内容搬到新目录）。
ORIGIN_DIR = ".cbench"
ORIGIN_NAME = "origin.json"

# 永不设只读的文件：运行时必须改写（见模块头）
# ⚠️ 已知取舍（不是 bug，别再提 issue）：因为整个 config.json 被排除，它的 `host`
# 也可以被静默改成 0.0.0.0 而不会被启动校验发现。能改这个文件的人本来就能整包
# 重做，档得住的是手滑、挡不住有心人；用户看到的文案必须是「代码与界面」不可改，
# **不是**「整个工作台」不可改。
NEVER_READONLY = ("config.json",)

_CHUNK = 1024 * 256


# ------------------------------------------------------------------ 路径

def origin_path(bench_dir: str) -> str:
    """`<bench_dir>/.cbench/origin.json` 的绝对路径"""
    return os.path.join(str(bench_dir or ""), ORIGIN_DIR, ORIGIN_NAME)


def _rel_key(rel: str) -> str:
    """统一成 zip 里的正斜杠写法（manifest 与磁盘路径的唯一差异就是分隔符）"""
    return str(rel or "").replace("\\", "/").strip("/")


def _abs(bench_dir: str, rel: str) -> str:
    return os.path.join(str(bench_dir or ""), _rel_key(rel).replace("/", os.sep))


# ------------------------------------------------------------------ 哈希

def sha256_file(path: str) -> str:
    """文件 sha256 十六进制；读不了 → 空串（调用方按「不一致」处理）"""
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            while True:
                buf = f.read(_CHUNK)
                if not buf:
                    break
                h.update(buf)
    except OSError:
        return ""
    return h.hexdigest()


def hash_files(bench_dir: str, files: list) -> dict:
    """{相对路径: sha256}；跳过运行时可变文件与读不到的文件"""
    out = {}
    skip = {x.lower() for x in NEVER_READONLY}
    for rel in (files or []):
        key = _rel_key(rel)
        if not key or os.path.basename(key).lower() in skip:
            continue
        digest = sha256_file(_abs(bench_dir, key))
        if digest:
            out[key] = digest
    return out


# ------------------------------------------------------------------ 读写

def write_origin(bench_dir: str, provenance: list, source_hash: str,
                 files_sha256: dict = None, mode: str = "",
                 verify: str = "", baseline: str = "") -> None:
    """写 origin.json（原子写）；失败抛 OSError

    前三个参数是核心（设计约定），后面几个是导入流程顺带要落盘的信息，
    都有默认值 —— 只想要最小档案时按 `write_origin(d, prov, hash)` 调即可。

    `baseline` 说明这份 `files_sha256` 是**谁算的**：
      · "signed"    包自带（作者导出时算的，且受签名保护）
      · "on_import" 导入时现算（0.8.47 老包没有哈希，但「导入这一刻」是可信现场）
      · ""          没有基线（文件夹/zip 导入），启动校验跳过
    """
    base = str(bench_dir or "")
    if not base or not os.path.isdir(base):
        raise OSError("工具台目录不存在，无法写入来源档案")
    data = {
        "version": 1,
        "provenance": [p for p in (provenance or []) if isinstance(p, dict)],
        "source_hash": str(source_hash or ""),
        "files_sha256": {str(k): str(v)
                         for k, v in (files_sha256 or {}).items()},
        "mode": str(mode or ""),
        "verify": str(verify or ""),
        "baseline": str(baseline or ""),
        "written_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    }
    p = origin_path(base)
    d = os.path.dirname(p)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def read_origin(bench_dir: str) -> dict:
    """读 origin.json；缺失/损坏 → 空档案（**绝不抛**）

    返回的 dict 一定含 provenance / source_hash / files_sha256 / mode / verify /
    baseline，调用方不必做 None 判断。
    """
    empty = {"provenance": [], "source_hash": "", "files_sha256": {},
             "mode": "", "verify": "", "baseline": "", "written_at": ""}
    try:
        with open(origin_path(bench_dir), "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:               # noqa: BLE001 - 缺失/损坏都当空档案
        return empty
    if not isinstance(data, dict):
        return empty
    prov = data.get("provenance")
    hashes = data.get("files_sha256")
    out = dict(empty)
    out["provenance"] = [p for p in prov if isinstance(p, dict)] \
        if isinstance(prov, list) else []
    out["source_hash"] = str(data.get("source_hash") or "")
    out["files_sha256"] = {str(k): str(v) for k, v in hashes.items()} \
        if isinstance(hashes, dict) else {}
    out["mode"] = str(data.get("mode") or "")
    out["verify"] = str(data.get("verify") or "")
    out["baseline"] = str(data.get("baseline") or "")
    out["written_at"] = str(data.get("written_at") or "")
    return out


# ------------------------------------------------------------------ 完整性

def check_integrity(bench_dir: str, files_sha256: dict) -> tuple:
    """比对基线哈希 → (ok, bad_files)

    · 只看基线里有的条目；磁盘上**多出来的**文件不算问题——导入后工具台会
      自己写 data/app.log、日志、缓存，这些天然不在基线里。
    · 基线为空（老包没有 files_sha256）→ (True, [])：验不了就别拦人。
    · 文件缺失或哈希对不上 → 进 bad_files。

    **全量比，不跳过 config.json**（和 hash_files 的区别就在这里）。所以它有两个
    调用者，语义刚好都对得上：
      · 启动时（toolbench_ops）：基线里本来就没有 config.json，跳过与否无差别；
      · 导入时（toolbench_pack.PendingPack.commit）：对**刚落盘的文件**重算，
        作为「校验的就是拿到的」这条保证的兜底。
    """
    base = files_sha256 if isinstance(files_sha256, dict) else {}
    bad = []
    for rel, want in base.items():
        key = _rel_key(rel)
        if not key:
            continue
        got = sha256_file(_abs(bench_dir, key))
        if not got or got.lower() != str(want or "").lower():
            bad.append(key)
    bad.sort()
    return (not bad), bad


def mark_readonly(bench_dir: str, files: list) -> None:
    """给文件去掉写权限（设计决策 8 的第一半：锁死 = 只读属性 + 哈希校验）

    · 失败静默：某些文件可能正被占用（工具台在跑），拦不住也不能让启动流程炸；
      哈希校验那一道仍然有效。
    · `config.json` 永远跳过——见模块头（运行时必须能改 port / tool.url）。
    """
    skip = {x.lower() for x in NEVER_READONLY}
    for rel in (files or []):
        key = _rel_key(rel)
        if not key or os.path.basename(key).lower() in skip:
            continue
        try:
            os.chmod(_abs(bench_dir, key), stat.S_IREAD)
        except OSError:
            pass


def mark_writable(bench_dir: str) -> None:
    """把整棵树的写权限还回来（删除前必须调）

    只读文件在 Windows 上会让「移入回收站」失败（DeleteDirectory 遇到只读项
    直接报错），锁死的包就删不掉了。删除流程先调本函数再走 trash_path。
    """
    base = str(bench_dir or "")
    if not base or not os.path.isdir(base):
        return
    for root, _dirs, names in os.walk(base):
        for fn in names:
            try:
                p = os.path.join(root, fn)
                os.chmod(p, stat.S_IREAD | stat.S_IWRITE)
            except OSError:
                pass


def is_locked(bench_dir: str) -> bool:
    """该工作台是不是「锁死」模式（导入后内容不可改）"""
    return read_origin(bench_dir).get("mode") == "locked"
