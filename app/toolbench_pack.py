# -*- coding: utf-8 -*-
"""工具台打包格式 `.workbench`（0.8.47 客户需求，原名 `.cbench`）

客户原话：「可以导出工作台，要打包成一个特殊格式（其实就是压缩包加密后然后
改后缀）……这个密码不是真的密码，而是只有我们软件能读到的专属格式」。

于是这里**不是**标准加密 zip，而是自有的单文件容器：

    [8 字节魔数 "CHBENCH1"] [1 字节格式版本] [12 字节 nonce] [AES-256-GCM 密文]

明文是**完整的 zip 包**（deflate），所以：
  · 7-Zip / WinRAR 打不开（客户要「独属生态」，不让随手改）；
  · 只有 ComfyHub 能读，且带 GCM 认证——改一个字节就报「文件已损坏」，
    不会出现「改坏了还能导入一半」的脏状态。

为什么要加密而不是简单改后缀：工具台包里 app.py 是能直接跑的 Python、web/ 是
完整前端、manifest 里还有作者的说明。裸 zip 改后缀，谁都能解开改一手再传出去，
出了问题用户以为是我们发的。AES-GCM 至少保证「内容与作者导出的那份完全一致」。

包里放什么（客户要求「必须带网页 UI 样式，别的电脑导入能直接打开」）：
    三件套（config.json / app.py / web/**）+ 绑定工作流 + manifest
**不放**：history 类运行数据、logs/、__pycache__（含隐私、且换机器无意义）。

0.8.48 追加：数字签名（版权保护，见 cbench_sig / cbench_identity / toolbench_origin）
----------------------------------------------------------------------------------
客户第二个需求：「包传出去以后，得让人看得出来是谁做的，而且别人改了我的包
一眼能发现」。这跟加密是两件不同的事——口令内置在 exe 里，谁都能解开重打一个包，
所以加密只能防「改坏了/随手改」，防不了「冒名重发」。

于是 manifest 升到 `format = 2`，新增：
  · `author` / `author_device` / `version` / `mode` / `license`
  · `files_sha256`   每个文件的 sha256（防篡改基线，导入后落到 origin.json）
  · `provenance`     代价链，每层一条记录（作者、版本、设备、公钥、签名、parent）
  · `author_pubkey` / `signature`  便利镜像（验签以 provenance 末条为准）
  · `verify`         **不参与签名**，是 read_manifest 算出来的验签结论

签名只覆盖**不可变区**（cbench_sig.SIGNED_KEYS）：`port` / `depends_inst` / `id` /
`exported_at` 明确不入签名——它们换机器必然变，纳进去就会让每次正常启动都
「验签失败」，警告立刻变成噪音。

**容器字节版本 `FORMAT_VER` 故意保持 1**：那个字节是 AES-GCM 的附加认证数据，
也是密钥派生的一部分，动一下 0.8.47 的老包就全打不开了。升的是 manifest 里的
`format` 字段（`MANIFEST_VER`）。老包（format=1、无 provenance）读进来验签结论
是 "none"，导入流程与旧版完全一致。

【规矩：zip 条目名只认 `_norm_entry()`】
----------------------------------------
凡是拿 zip 条目名做判断的地方（存在性、哈希比对、是不是 pack.json、解压前的
安全判定），**都必须先过 `_norm_entry()`**。原因是 zip 里的名字和落盘后的名字
不是一回事：Windows 会折叠大小写、折叠重复的 `./`、忽略段尾的空格与点、把
反斜杠当正斜杠；zip 却允许两个"名字不同"的条目落到同一个文件，**后写的赢**。

这已经是第二次在名字语义上翻车了：
  · 第一次 `pack.json`（`./pack.json` 落盘成了内容，再导出时出现两个同名条目，
    读到的是旧的 manifest）—— 危害只在元数据；
  · 第二次（2026-12 QA 实测）落在**安全边界**上：合法包解密后加一条 `APP.PY`
    或 `./app.py`（正文是恶意代码），manifest 一字不动 → 校验看到的是"好"的
    那条，落盘时"坏"的那条覆盖上去 → `verify=ok`、`content_ok=True`、
    commit 正常通过。**校验读 A，落盘 B**，整条签名链就只剩一个说明性字段。

所以现在是两道：
  1. `_scan_names()` 在读包时做全局规范化 + 冲突检测（早退，明确恶意）；
  2. `PendingPack.commit()` 对**磁盘上真正落下的字节**再算一遍哈希（兜底，
     判据是"用户最终拿到的字节"，不信任 zip 里的字节）。
"""
import hashlib
import io
import json
import os
import re
import shutil
import time
import zipfile

from app import cbench_identity as identity
from app import cbench_sig as sigmod
from app import toolbench_origin as origin
from app import toolbench_registry as reg
# 2026-12 客户反馈：英文界面下导入工作台包失败的弹窗还是中文。根因是这个模块
# 从来没 import 过 i18n —— 异常文案在 raise 的地方就是中文字面量，UI 层拿到
# 的 `str(e)` 已经没有"原文 key"可查了（带变量的句子在 UI 层 `T(str(e))` 永远
# 查不到表）。所以**在 raise / return msg 的地方翻**，UI 层保持 `str(e)` 直传。
from app.i18n import T

EXT = ".workbench"
# 0.8.47 用过的后缀：只在**读取/识别**侧兼容（老包要能导入），导出不再产出。
# 判包一律看 MAGIC，不看后缀 —— 用户把 .workbench 改成 .zip 也能认出来。
LEGACY_EXT = ".cbench"
# 后缀只是给人看的标签，**不是**判据：read_manifest / PendingPack 一律嗅 MAGIC，
# 所以把 .workbench 改名成 .zip、.rar、无后缀，照样能导入。导出侧会顺手把
# .cbench 改成 .workbench（见 export_bench 末尾），不让新旧后缀混着流出去。
EXT_ALIASES = (EXT, LEGACY_EXT)
MAGIC = b"CHBENCH1"
# 容器字节版本：**只增不改**（改了老包全解不开，见模块 docstring）
FORMAT_VER = 1
# manifest 内的格式版本：2 起带签名与哈希基线
MANIFEST_VER = 2
NONCE_LEN = 12

# 打包模式（设计决策 5）。常量本体在 toolbench_origin（ops 也要用，放这里会
# 逼 ops 反过来 import 本模块）；这里只做再导出，保证两处永远同值。
MODE_LOCKED = origin.MODE_LOCKED
MODE_DERIVABLE = origin.MODE_DERIVABLE
MODES = origin.MODES

# 锁死模式下允许「作者替用户签个名」的许可证标识（写给外部看，不参与校验）
_LICENSE = {MODE_LOCKED: "all-rights-reserved",
            MODE_DERIVABLE: "derivative-allowed-with-attribution"}

# 内置口令：**不是给用户输入的密码**，只是让容器格式私有。
# 拿到 exe 的人总能解出来——这里防的是「随手改、随手传」，不是防逆向前辈。
_PASSPHRASE = b"ComfyHub/toolbench-pack/2026"
_SALT = b"cbench-v1-salt"

# 导出时跳过的名字（目录或文件）
# `.cbench` 必须跳过：那是导入端写的「来源档案」（origin.json + 基线哈希），
# 属于上一手的事实记录。跟着包走会把别人的档案塞进新包，衍生者的导出就变成
# 「我在替原作者发言」。
_SKIP_DIRS = {"__pycache__", ".git", ".staging", "node_modules", ".cbench"}
_SKIP_FILES = {"app.log", "console.log"}
_SKIP_EXT = (".log", ".pyc", ".tmp", ".part")
# 运行数据目录（客户明确说不要：别人的对话历史不该跟着包走）
_HISTORY_HINTS = ("history", "sessions", "cache")


def _key() -> bytes:
    """固定派生 32 字节密钥（格式版本变了就跟着变）"""
    import hashlib
    return hashlib.sha256(_PASSPHRASE + _SALT
                          + bytes([FORMAT_VER])).digest()


def _aes():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM
    except Exception as e:          # noqa: BLE001
        raise RuntimeError(T("缺少加密组件（cryptography），无法读写 .workbench 包")) from e


# ---------------------------------------------------------------- 导出

def _skip_dir(name: str) -> bool:
    low = name.lower()
    if low in _SKIP_DIRS:
        return True
    return any(h in low for h in _HISTORY_HINTS)


def _norm_entry(name: str) -> str:
    """zip 条目名 → **落盘后的实际相对路径**（唯一的名字判据，见模块头）

    Windows 落盘会折叠的东西：大小写、重复的 `./`、段尾的空格与点、
    反斜杠与正斜杠。zip 允许两个名字不同的条目落到同一个文件，后写的赢 ——
    攻击者就用这一点让「校验的那条」和「落盘的那条」不是同一个文件。

    返回小写、正斜杠、无空段、无段尾空格/点 的相对路径；目录条目（`web/`）
    返回 `web`，空名字返回 `""`。
    """
    n = str(name or "").replace("\\", "/")
    parts = []
    for seg in n.split("/"):
        seg = seg.rstrip(" .")          # NTFS 忽略段尾空格与点
        if seg in ("", "."):
            continue
        parts.append(seg.casefold())    # NTFS 大小写不敏感
    return "/".join(parts)


def _scan_names(names: list) -> tuple:
    """检查 zip 条目名的**结构合法性** → (ok, msg, bad_names)

    四类必须拒绝。它们都没有正当用途 —— 正常的导出只会产生 `_collect()` 那种
    干净的相对路径，能出现这些形态只有一种解释：包被构造过。

      1. 名字里带 NUL（`app.py\\x00.txt`）：有些解压实现会在 NUL 处**截断**，
         于是校验看到的名字和落盘的名字不是一个；Python 的 `extract` 则会抛
         `ValueError`，把结论搅成含糊的「解包失败」。
      2. 名字里带 `:`（`app.py::$DATA`）：NTFS 备用数据流 —— 文件正文可以藏在
         流里，`app.py` 与 `app.py::$DATA` 被当成两个东西，却指向同一份内容。
      3. 两个原始名规范化后撞到同一个落盘路径（`app.py` / `APP.PY` / `app.py ` /
         `app.py.` / `./app.py`）：落盘是同一个文件，后写的覆盖先写的。校验与
         落盘的错位就在这里，也是 QA 那条 P0 的全部内容。
      4. 越界路径（`app.py/../app.py`、`/abs/app.py`、`C:/x`）：`_unpack` 会以
         「包内路径非法」硬拒，但那是**解包阶段**的结论。这里也判一遍，是为了让
         `read_manifest` 的 `verify` 与最终结果方向一致 —— 否则 UI 会先显示
         「已验证签名 · ok」，用户点导入才报错，两个结论打架（QA Round-4 指出）。

    **不误伤**：`web/pack.json` 与 `pack.json` 规范化后不同，不判冲突；目录
    条目规范化后为空（`web/` → `web`，不会跟文件冲突）。

    **完全同名的两条不算歧义**，故意放行，两个原因：
      · 老版本导出时工作流副本可能被写进 zip 两次（同一路径、同一字节），
        这种包是干净的，判坏会破坏 0.8.47 兼容；
      · 同名两条时 `ZipFile.read()` 与 `extract()` **都取最后一条**，校验的与
        落盘的天然是同一份，没有错位。

    ⚠️ 上面第二条是**实现事实，不是协议保证**：它依赖 CPython 的 `NameToInfo`
    后写覆盖。换一个解压器（7-Zip / libarchive / 某些 Java 实现）完全可能取
    第一条，那时"同名两条"就会变成新的错位面。所以**导入必须永远走我们自己的
    `ZipFile` 路径**，不要为了省事换成外部解压工具或 `tarfile`。真正危险的一直
    是"名字不同、落盘同一个文件"，那才是校验 A、落盘 B。
    """
    bad = []
    conflicts = []                      # [(原始名A, 原始名B)]
    illegal = []                        # [原始名]（含 NUL / 冒号）
    unsafe = []                         # [原始名]（越界路径）
    seen = {}                           # 规范化名 → 第一次见到的原始名
    meta_count = 0                      # 顶层 pack.json 的条数（见下方「只能有一份」）
    for raw in (names or []):
        name = str(raw or "")
        # Python 3.12+ 在读回时就把条目名在 NUL 处截断了，走到这里的基本见不到
        # NUL；留着是给老解释器（3.8~3.11 会原样带出来）和别的读取路径兜底。
        if "\x00" in name:
            shown = name.replace("\x00", "<NUL>")
            illegal.append(shown)
            bad.append(shown)
            continue
        if ":" in name:
            illegal.append(name)
            bad.append(name)
            continue
        # 越界判定复用注册表那份（`..` 段 / 绝对路径 / 规范化后逃出目标目录），
        # 两处标准必须同一套，否则又是"两个结论打架"。
        if reg._unsafe_zip_name(name):
            unsafe.append(name)
            bad.append(name)
            continue
        norm = _norm_entry(name)
        if not norm:                    # 全是 "." 之类，没有实际路径
            continue
        # 顶层 pack.json 只能有一份 —— 且**只按条数判，不按内容判**。
        # 为什么按条数：多份时"读到哪一份"目前靠 `ZipFile` 取最后一条的实现
        # 巧合（见下），而攻击者只要追加一份「去掉 provenance/signature、
        # mode=derivable」的 pack.json，就能把「签名被破坏 = 🔴 bad」降级成
        # 「没签名 = 🟡 none」、顺手拆掉 locked（QA 实证）。
        # 为什么不按内容：**重复本身就是歧义**。一旦允许"相同就放过"，下一次
        # 就是两份差一个空格、差一个字段的变体 —— 那正是本轮在杀的那个口子。
        # 别把这条优化掉。`web/pack.json` 是合法的前端资源，它规范化后是
        # `web/pack.json`，不会进这个计数（见 _is_pack_meta 的顶层口径）。
        if norm == "pack.json":
            meta_count += 1
        first = seen.get(norm)
        if first is not None and first != name:
            conflicts.append((first, name))
            bad.extend([first, name])
            continue
        seen[norm] = name
    if meta_count >= 2:
        # 单独一条文案：用户/QA 看到"多份 pack.json"就知道发生了什么，
        # 比混在"路径异常"里更准。拒绝口径与其它结构性异常同级（都是 bad）。
        # bad_files 里也放一条 `pack.json`，免得上层拿到 `content_ok=False` 却
        # 看到空的 bad_files。
        bad.append("pack.json")
        # 文案三件事：讲事实（几份）、给结论（拒绝）、**给出路**（0.8.47 那批包真的
        # 存在，不是用户做错了什么）。不写「攻击」「篡改」「被构造过」—— 我们没法
        # 区分「旧 bug 产物」和「人为构造」，那就都别指控，只说"哪一份有效无法确定"。
        return False, (T("包内有 %d 份 pack.json（顶层只能有一份），无法确定哪一份"
                         "有效，已拒绝导入。如果是 0.8.47 及更早版本导出的包，"
                         "请让作者用新版重新导出。") % meta_count), sorted(set(bad))
    if not bad:
        return True, "", []
    # 文案按人能读懂的说法组织：用户看得懂"两个名字会被当成同一个文件"。
    parts = []
    if conflicts:
        a, b = conflicts[0]
        # 用「」把名字括起来：`app.py ` 的尾空格在提示里本来是看不见的。
        parts.append(T("「%s」与「%s」会被当成同一个文件") % (a, b))
    if illegal:
        parts.append(T("条目名含非法字符（「%s」）") % illegal[0])
    if unsafe:
        parts.append(T("条目名越出了包的范围（「%s」）") % unsafe[0])
    total = len(conflicts) + len(illegal) + len(unsafe)
    if total > 1:
        parts.append(T("另有 %d 处异常") % (total - 1))
    uniq = sorted(set(bad))
    # 同一条文案规矩：只说事实和后果，不指控来源（见上面 pack.json 那条的注释）。
    return False, (T("包内路径异常：%s —— 解包后会有文件写到同一个位置，"
                     "已拒绝导入") % "；".join(parts)), uniq


def _is_pack_meta(rel: str) -> bool:
    """是不是「包自己的元数据」（顶层的 pack.json）——**不属于工作台内容**

    这个文件只是容器里携带的 manifest。它一旦被当成内容：
      · 导入后留在工具台目录里（`.cbench/origin.json` 之外多一个孤立文件）；
      · 再导出时被 _collect 收进去 → zip 里出现两个 `pack.json` →
        `ZipFile.read("pack.json")` 取到**旧的**那份 → 新包读回来是上一手的
        manifest（作者/版本/链条全回退），而签名对旧 manifest 自洽 → 验签 ok。
    两处都要排除（这里 + _unpack），老版本导入留下的残留目录也能被兜住。

    名字判定走 `_norm_entry()`：`./pack.json` / `.\\pack.json` / `PACK.JSON`
    都是同一个落盘文件，不能只认字面 `pack.json`（见模块头那条规矩）。
    """
    return _norm_entry(rel) == "pack.json"


def _collect(bench_dir: str) -> list:
    """列出要打进去的相对路径（跳过运行数据/日志/缓存/包自身元数据）"""
    out = []
    for root, dirs, files in os.walk(bench_dir):
        dirs[:] = [d for d in dirs if not _skip_dir(d)]
        for fn in files:
            if fn.lower() in _SKIP_FILES or fn.lower().endswith(_SKIP_EXT):
                continue
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, bench_dir).replace("\\", "/")
            if _is_pack_meta(rel):      # 顶层 pack.json 不是内容，别打回去
                continue
            out.append(rel)
    return sorted(out)


def build_manifest(bench: dict, bench_dir: str, files: list,
                   author: str = "", author_device: str = "",
                   version: int = 1, mode: str = MODE_LOCKED,
                   files_sha256: dict = None,
                   provenance: list = None) -> dict:
    """manifest：导入端靠它恢复「不是文件本身」的信息

    0.8.48 起它同时是**签名载荷**：只有 cbench_sig.SIGNED_KEYS 白名单里的键
    才会被签，所以这里每加一个字段都要去那边登记，否则签了等于没签。
    """
    from app.config import APP_VERSION
    wf = bench.get("workflow") if isinstance(bench.get("workflow"), dict) else {}
    wf_file = ""
    # 绑定工作流：把 json 复制进包（源机器绝对路径换机器必然失效）。
    # 放 _pack/ 下，避免和工具台自己可能存在的 workflow/ 目录撞名。
    src_path = str(wf.get("path") or "")
    if src_path and os.path.isfile(src_path):
        base = os.path.basename(src_path)
        wf_file = "_pack/workflow/" + re.sub(r"[\\/:*?\"<>|]+", "_", base)
    mode = str(mode or "")
    if mode and mode not in MODES:   # 非法值兜底成 locked；空串 = 未声明，保留
        mode = MODE_LOCKED
    return {
        "format": MANIFEST_VER,
        "app_version": APP_VERSION,
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "id": str(bench.get("id") or ""),
        "name": str(bench.get("name") or ""),
        "desc": str(bench.get("desc") or ""),
        "port": int(bench.get("port") or 0),
        "depends_inst": str(bench.get("depends_inst") or ""),
        "author": str(author or ""),
        "author_device": str(author_device or ""),
        "version": int(version or 1),
        "mode": mode,
        "license": _LICENSE.get(mode, ""),
        "workflow": {
            "name": str(wf.get("name") or ""),
            "title": str(wf.get("title") or ""),
            "requires": list(wf.get("requires") or []),
            "file": wf_file,
        } if wf else {},
        "files": files,
        "files_sha256": dict(files_sha256 or {}),
        "provenance": list(provenance or []),
        "author_pubkey": "",
        "signature": "",
    }


def _next_version(provenance: list) -> int:
    """版本号默认值 = 历史最后一层的 version + 1（无历史 → 1）

    设计决策 7：导入时读原 version +1，允许用户手改。这里只提供**默认值**，
    UI 的输入框预填它。
    """
    last = 0
    for p in (provenance or []):
        if not isinstance(p, dict):
            continue
        try:
            last = max(last, int(p.get("version") or 0))
        except (TypeError, ValueError):
            continue
    return last + 1


def export_bench(bench: dict, dest: str, author: str = "",
                 mode: str = MODE_LOCKED, version=None,
                 encrypt: bool = True) -> dict:
    """把工具台导出成 .workbench；返回 {ok, path, bytes, files, msg, warn, manifest}

    新增参数都带默认值，0.8.47 的老调用（`export_bench(bench, dest)`）照旧可用：
      author  : 作者署名。**明文声明**，真实性由签名背书（设计决策 6）。
                空串 → 不签名（结果是 "none" 状态的老式包）。
      mode    : locked（默认，导入后内容不可改）/ derivable（允许衍生）
      version : 版本号；None 或空 → 继承来源档案最后一层 +1
      encrypt : False → 只产出裸 zip（**仅调试用**，read_manifest 不认这种文件）

    provenance 继承（设计决策 2）：导出前从 `<工具台>/.cbench/origin.json` 读
    历史链**原样保留**，再追加自己这一层（parent 指向最后一条下标）。
    这样衍生者的包导出去，链条上是「Alice v1 → Bob v2」，改动自然留痕。
    """
    bid = str((bench or {}).get("id") or "")
    src_dir = reg.resolve_dir(bid)
    if not src_dir or not os.path.isdir(src_dir):
        return {"ok": False, "msg": T("工具台目录不存在"), "path": "", "bytes": 0,
                "files": 0, "warn": ""}
    # 导出前再校验一次三件套（目录被人手改坏时别把坏的打出去）
    ok, why = reg.validate_dir(src_dir)
    if not ok:
        return {"ok": False, "msg": T("工具台目录不完整：%s") % why,
                "path": "", "bytes": 0, "files": 0, "warn": ""}
    files = _collect(src_dir)

    # ---- 防篡改基线：除 config.json（运行时可变）外每个文件的 sha256 ----
    hashes = origin.hash_files(src_dir, files)

    state = origin.read_origin(src_dir)
    prov_in = [p for p in (state.get("provenance") or [])
               if isinstance(p, dict)]
    prev_mode = str(state.get("mode") or "")
    author = str(author or "").strip()
    mode = mode if mode in MODES else MODE_LOCKED
    warn = ""
    # 没有署名 → 也不声明模式：签不了名的约束没有可信根（导入方可随手改
    # origin.json），写个 "locked" 上去只是句好听的话，反而误导人。
    if not author:
        mode = ""
    # locked 是**传播性**的：原包作者选了「导入后内容不可修改」，那么任何拿到
    # 它的人都不该能改一手再以「允许衍生」发出去 —— 否则 locked 就只是个标签，
    # 谁都能绕过（2026-12 QA 指出）。所以这里忽略入参，强制按 locked 导出。
    elif prev_mode == MODE_LOCKED and mode != MODE_LOCKED:
        mode = MODE_LOCKED
        warn = T("原包为锁死模式，不能导出为允许衍生")
    try:
        ver = int(version) if version not in (None, "") else _next_version(prov_in)
    except (TypeError, ValueError):
        ver = _next_version(prov_in)
    ver = max(1, ver)
    device = identity.install_id()

    manifest = build_manifest(bench, src_dir, files, author=author,
                              author_device=device, version=ver, mode=mode,
                              files_sha256=hashes, provenance=prov_in)

    # 工作流副本也要进基线：它在导入后确实落在工具台目录里，
    # 漏掉它就等于给「改工作流」留了个后门。
    wf_rel = str((manifest.get("workflow") or {}).get("file") or "")
    src_wf = str((bench.get("workflow") or {}).get("path") or "")
    if wf_rel and src_wf and os.path.isfile(src_wf):
        wf_hash = origin.sha256_file(src_wf)
        if wf_hash:
            manifest["files_sha256"][wf_rel] = wf_hash

    if author:
        priv, pub_str = identity.ensure_keypair()
        manifest["provenance"] = prov_in + [{
            "author": author,
            "version": ver,
            "device": device,
            "pubkey": pub_str,
            "sig": "",
            "at": manifest["exported_at"],
            "parent": (len(prov_in) - 1) if prov_in else None,
            "changes": "重新导出" if prov_in else "初版",
        }]
        prev_sig = str(prov_in[-1].get("sig") or "") if prov_in else ""
        manifest = sigmod.sign_manifest(manifest, priv, pub_str, prev_sig)
    else:
        # 没有署名 → 不签名。**绝不能**把继承来的 provenance 原样留下：
        # 那一层的签名是对「上一手那份 manifest」做的，而这里的文件、版本、时间
        # 都变了，留下它只会让新包一导入就被判成 "bad"（内容与签名不符）。
        manifest["provenance"] = []
        if prov_in:
            label = T("未填写作者名，本次导出不含签名（来源链已断开）")
            warn = (warn + " · " + label) if warn else label

    buf = io.BytesIO()
    try:
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("pack.json", json.dumps(manifest, ensure_ascii=False,
                                                indent=2))
            # 先算好「zip 内路径 → 磁盘源文件」再逐条写，**保证每个规范化路径
            # 只出现一次**。原因：衍生再导出时，绑定工作流的副本已经在工具台
            # 目录里（上一手导入时落到了 `<bench>/_pack/workflow/x.json`），
            # _collect 会把它收进去，下面再补写一次就变成同名两条 —— Python
            # 会告警 "Duplicate name"，而"同名两条靠后写的赢"正是这一轮漏洞
            # 的同族现象，写的时候就不该制造它。
            entries = []
            for rel in sorted(set(files)):
                full = os.path.join(src_dir, rel.replace("/", os.sep))
                if os.path.isfile(full):
                    entries.append((rel, full))
            if wf_rel and src_wf and os.path.isfile(src_wf):
                # 以 bench["workflow"]["path"] 为准：就地**替换**目录里的同名
                # 副本（那里可能是旧的），而不是追加第二条。
                wf_norm = _norm_entry(wf_rel)
                entries = [(r, s) for (r, s) in entries
                           if _norm_entry(r) != wf_norm]
                entries.append((wf_rel, src_wf))
            for rel, full in entries:
                zf.write(full, rel)
    except Exception as e:              # noqa: BLE001
        return {"ok": False, "msg": T("打包失败：%s") % e, "path": "", "bytes": 0,
                "files": 0, "warn": warn}

    plain = buf.getvalue()
    if encrypt:
        AESGCM = _aes()
        nonce = os.urandom(NONCE_LEN)
        blob = AESGCM(_key()).encrypt(nonce, plain, MAGIC + bytes([FORMAT_VER]))
        data = MAGIC + bytes([FORMAT_VER]) + nonce + blob
    else:
        data = plain                    # 仅调试用：read_manifest 读不了裸 zip

    dest = str(dest or "")
    # 后缀收敛（0.8.48 改名）：用户/调用方可能还拿着 0.8.47 的 `.cbench` 名字，
    # 这里**顺手换成** `.workbench` 而不是追加，避免产出 `x.cbench.workbench`
    # 这种双后缀。导出永远只产出新后缀，老后缀只活在「读进来的老包」里。
    _low = dest.lower()
    if _low.endswith(LEGACY_EXT):
        dest = dest[: -len(LEGACY_EXT)] + EXT
    elif not _low.endswith(EXT):
        dest += EXT
    try:
        d = os.path.dirname(dest)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = dest + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, dest)
    except OSError as e:
        return {"ok": False, "msg": T("写文件失败：%s") % e, "path": "", "bytes": 0,
                "files": 0, "warn": warn}
    return {"ok": True, "msg": T("已导出"), "path": dest, "bytes": len(data),
            "files": len(set(files)), "manifest": manifest, "warn": warn}


# ---------------------------------------------------------------- 读取

class PackError(ValueError):
    """包不合法（魔数/版本/认证/内容）—— 消息可直接给用户看"""


# `commit()` 判断「这句文案里是不是已经说过"拒绝导入"了」用的标记词。
# **两种语言都要认**：英文界面下 `verify_msg` 已经是被翻译过的英文，
# 只查中文会让英文句子尾巴上多粘一句中文「，已拒绝导入」。
_REFUSE_MARKS = ("拒绝导入", "refused")


def _check_content(zip_bytes: bytes, manifest: dict) -> tuple:
    """包内**实际字节** vs manifest["files_sha256"] → (ok, bad_files)

    这是「签名覆盖文件清单」真正生效的地方。没有这一步，`files_sha256` 只是
    写进签名里给未来看的一句声明 —— 攻击者可以用内置口令解密、只替换 zip 里的
    app.py、再原样加密回去：manifest 一个字节没变，验签当然还是 ok，而解出来的
    app.py 已经是恶意代码（2026-12 team-lead 指出，防篡改的最后一公里）。

    口径：
      · 只校验清单里列出的条目。包里**多出来**的条目不管（工作台自带的资源、
        以后新增的文件都不该因此被判坏）；
      · 清单为空（0.8.47 老包没有哈希）→ (True, [])，不能因此把老包判坏；
      · 条目在清单里但包里没有 → 算不符（删文件同样是篡改）。

    **名字一律过 `_norm_entry()`**：`APP.PY` / `./app.py` / `app.py ` 在 Windows
    上落盘都是 `app.py`，按字面匹配会漏掉它们（QA 那条 P0）。走到这里时
    `_scan_names()` 已经保证「一个规范化名只对应一个条目」，所以下面这层
    反查是一对一的，不存在"到底取到哪一条"的歧义。

    比的是**包里的字节**，所以不用解压、也不经过 PendingPack —— 读包时就能拦。
    """
    want = (manifest or {}).get("files_sha256")
    if not isinstance(want, dict) or not want:
        return True, []
    bad = []
    try:
        with zipfile.ZipFile(io.BytesIO(bytes(zip_bytes or b""))) as zf:
            by_norm = {}
            for raw in zf.namelist():
                key = _norm_entry(raw)
                if key:
                    by_norm.setdefault(key, raw)
            for rel, expect in want.items():
                key = _norm_entry(rel)
                if not key:
                    continue
                raw = by_norm.get(key)
                if raw is None:         # 清单里有、包里没有
                    bad.append(str(rel or "").replace("\\", "/").strip("/"))
                    continue
                got = hashlib.sha256(zf.read(raw)).hexdigest()
                if got != str(expect or "").lower():
                    bad.append(str(rel or "").replace("\\", "/").strip("/"))
    except Exception:               # noqa: BLE001 - 读不动 = 不可信，整体判不符
        return False, sorted(_norm_entry(k) for k in want.keys())
    bad.sort()
    return (not bad), bad


def read_manifest(src: str) -> tuple:
    """读包头与 manifest，不做落盘。返回 (manifest, zip_bytes)"""
    try:
        with open(src, "rb") as f:
            data = f.read()
    except OSError as e:
        raise PackError(T("打不开文件：%s") % e)
    if len(data) < len(MAGIC) + 1 + NONCE_LEN + 16:
        raise PackError(T("文件太小，不像是工作台包"))
    if not data.startswith(MAGIC):
        raise PackError(T("不是 ComfyHub 工作台包（扩展名对不上内容）"))
    ver = data[len(MAGIC)]
    if ver != FORMAT_VER:
        raise PackError(T("包格式版本 %d 不被当前版本支持") % ver)
    head = len(MAGIC) + 1
    nonce = data[head:head + NONCE_LEN]
    blob = data[head + NONCE_LEN:]
    AESGCM = _aes()
    try:
        plain = AESGCM(_key()).decrypt(nonce, blob, MAGIC + bytes([ver]))
    except Exception as e:              # noqa: BLE001
        raise PackError(T("包内容校验失败（文件被改动过或已损坏）")) from e
    # 条目名检查的结论（失败会抛异常，走不到后面；这里给个安全初值）
    n_ok, n_msg, n_bad = True, "", []
    try:
        zf = zipfile.ZipFile(io.BytesIO(plain))
        with zf:
            names = zf.namelist()
            # 名字结构检查必须排在**任何依赖名字的判断之前**：一旦条目名有歧义
            # （`app.py` 与 `APP.PY` 落盘是同一个文件），后面所有按名字做的
            # 读取都可能是"读到 A、落盘 B"。见 _scan_names / _norm_entry。
            n_ok, n_msg, n_bad = _scan_names(names)
            # 多份 pack.json：**不能靠「ZipFile.read 取最后一条」这种巧合来选**
            # （QA Round-4 实测）。追加一份「去掉 provenance/signature、
            # mode 改成 derivable」的 pack.json，就能把「签名被破坏 = 红色 bad」
            # 降级成「没有签名 = 黄色 none」，顺带把 locked 拆掉 —— 而包里那份
            # 原始的、签名完好的 pack.json 还在，看起来更像是"只是没签名"。
            #
            # 口径：**顶层 pack.json 只能有一份**，多份即拒（相同内容也拒，按条数判，
            # 判据在 _scan_names）。为什么不做"相同就放过"：没有合法生产者会产出两份
            # 一模一样的 pack.json（0.8.47 那个 bug 产出的是内容**不同**的两份），
            # 宽容口径救不了真实用户，只多一条需要维护的分支。
            #
            # 注意必须按 ZipInfo 读，不能按名字读：同名时 zf.read(名字) 永远给最后一条。
            infos = [zi for zi in zf.infolist() if _is_pack_meta(zi.filename)]
            if not infos:
                raise PackError(T("包里缺少 pack.json"))
            # 多份的判定在 `_scan_names` 里（按**条数**判，内容相同也拒），
            # 走到这里说明结论已经注定是 bad，只需要挑一份"稳定可复现"的
            # 读出来拼文案。优先取字面最正的 `pack.json`，其次名字最短的。
            infos.sort(key=lambda zi: (zi.filename != "pack.json",
                                       len(zi.filename)))
            with zf.open(infos[0]) as fp:
                manifest = json.loads(fp.read().decode("utf-8"))
    except PackError:
        raise
    except Exception as e:              # noqa: BLE001
        raise PackError(T("包内容不是合法的 zip：%s") % e) from e
    if not isinstance(manifest, dict):
        raise PackError(T("pack.json 结构异常"))
    # 验签结论附在返回值里。**不写进包、不参与签名**：它是本地现算的结论，
    # 写进包里只会让「同一份 manifest 在不同机器有不同的 canonical 字节」。
    state, vmsg = sigmod.verify_manifest(manifest)
    # 两道检查，顺序不能换：
    #   1. 名字结构（有没有歧义/非法条目）—— 有歧义时内容校验的结论**本身没有
    #      意义**，因为它读到的那条不一定是落盘的那条；
    #   2. 内容字节（签名覆盖的清单 vs 包里真实的字节）。
    if not n_ok:
        state = "bad"
        vmsg = n_msg
        c_ok, c_bad = False, list(n_bad)
    else:
        c_ok, c_bad = _check_content(plain, manifest)
        if not c_ok:
            # 签名 ok 但内容对不上，只可能是「签名是真的、文件被换了」——正是最该
            # 报出来的组合，必须把结论升级成 bad（UI 的三色标识会跟着变）。
            state = "bad"
            vmsg = (T("包内有 %d 个文件与签名清单不符（%s），可能已被替换")
                    % (len(c_bad), "、".join(c_bad[:3])))
    manifest["verify"] = {"state": state, "msg": vmsg,
                          "content_ok": c_ok, "bad_files": c_bad}
    return manifest, plain


class PendingPack:
    """已解到临时目录、等用户选实例的包（commit 或 discard）

    0.8.48 起还带着两样导入时就知道、落盘时要用的事实：
      · `verify_state`：验签结论 ok / none / bad（UI 据此上色 + 决定要不要二次确认）
      · `origin`      ：要写进 `<工具台>/.cbench/origin.json` 的来源档案
    """

    def __init__(self, src: str):
        self.src = os.path.abspath(str(src or ""))
        self.manifest, self._zip = read_manifest(self.src)
        self._tmp = None
        self.dir = ""
        self._unpack()
        self.origin = self._build_origin()

    def _build_origin(self) -> dict:
        """从 manifest 抽出「导入后要就地留档」的那几项

        source_hash 取 **.workbench 文件本身**的指纹：用来回答「我这个工作台是从
        哪个包装进来的」，换包/重复导入时可以核对，与文件基线是两回事。

        老包没有哈希基线 → **导入时现算一份**（baseline="on_import"）。
        它证明不了「是不是作者发的」（那要签名），但能证明「导入后没被改过」——
        用户真正怕的是后者（装到机器上以后被人动过手脚）。
        """
        m = self.manifest if isinstance(self.manifest, dict) else {}
        declared = m.get("files_sha256")
        hashes = {str(k): str(v) for k, v in declared.items()} \
            if isinstance(declared, dict) else {}
        baseline = "signed" if hashes else ""
        if not hashes and self.dir and os.path.isdir(self.dir):
            files = [str(x) for x in (m.get("files") or []) if x]
            if not files:               # manifest 没写清单就走一遍目录兜底
                files = _collect(self.dir)
            hashes = origin.hash_files(self.dir, files)
            baseline = "on_import" if hashes else ""
        mode = str(m.get("mode") or "")
        state = str(((m.get("verify") or {}) if isinstance(
            m.get("verify"), dict) else {}).get("state") or "")
        src_hash = ""
        if os.path.isfile(self.src):
            digest = origin.sha256_file(self.src)
            if digest:
                src_hash = "sha256:" + digest
        return {
            "provenance": [p for p in (m.get("provenance") or [])
                           if isinstance(p, dict)],
            "source_hash": src_hash,
            "files_sha256": hashes,
            "mode": mode if mode in MODES else "",
            "verify": state,
            "baseline": baseline,
        }

    @property
    def verify_state(self) -> str:
        """验签结论：ok / none / bad（老包没有签名字段 → "none"）"""
        v = (self.manifest or {}).get("verify")
        return str((v or {}).get("state") or "none") if isinstance(v, dict) \
            else "none"

    @property
    def content_ok(self) -> bool:
        """包内文件与 manifest 的文件清单是否一致（读包时就算好了）

        False = 签名覆盖的那份清单与实际字节对不上，纯粹是恶意/损坏信号，
        commit() 会直接拒绝，不走「两次确认」那条路。
        """
        v = (self.manifest or {}).get("verify")
        if not isinstance(v, dict):
            return True
        return bool(v.get("content_ok", True))

    @property
    def bad_files(self) -> list:
        """内容校验不符的文件（相对路径）；没问题是空列表"""
        v = (self.manifest or {}).get("verify")
        if not isinstance(v, dict):
            return []
        return [str(x) for x in (v.get("bad_files") or [])]

    @property
    def verify_msg(self) -> str:
        """验签 / 内容 / 名字校验给人看的那句结论（UI 弹的就是这段）

        结论来自 `read_manifest` 现算的 `verify.msg`，**不参与签名**。
        `commit()` 在拒绝时优先复用它，免得"读取时说 A、提交时说 B"。
        """
        v = (self.manifest or {}).get("verify")
        return str(v.get("msg") or "") if isinstance(v, dict) else ""

    def _unpack(self):
        import tempfile
        self._tmp = tempfile.mkdtemp(prefix="cbench_")
        self.dir = os.path.join(self._tmp, "content")
        try:
            with zipfile.ZipFile(io.BytesIO(self._zip)) as zf:
                for n in zf.namelist():
                    if reg._unsafe_zip_name(n):        # 复用注册表的 zip-slip 判定
                        raise PackError(T("包内路径非法"))
                # 逐个解，**跳过随包携带的 pack.json**：它是这个包的 manifest，
                # 不是工作台的内容。用 extractall 会把它落到工具台目录里，
                # 下一手再导出时被 _collect 当成普通文件写回 zip，ZipFile 读到
                # 的是同名的第二份（旧的），于是「再导出」出来的是上一手的
                # manifest —— 作者/版本/链条全部回退，签名却是自洽的（P0，
                # 2026-12 QA 实测）。见 _collect 里同样的排除，两处都做。
                for n in zf.namelist():
                    if _is_pack_meta(n):
                        continue
                    # 带 NUL / `:` 的条目一律不落盘（见 _scan_names）：前者会让
                    # extract 抛 ValueError 把结论搅成「解包失败」，后者是 NTFS
                    # 备用数据流。这类包在 read_manifest 阶段已经判 bad，
                    # 这里只是别让解压环节把明确的恶意结论变成含糊的错误。
                    raw = str(n or "")
                    if "\x00" in raw or ":" in raw:
                        continue
                    zf.extract(n, self.dir)
        except PackError:
            self.discard()
            raise
        except Exception as e:          # noqa: BLE001
            self.discard()
            raise PackError(T("解包失败：%s") % e) from e

    # ---- 预览信息（导入确认框用）----
    def preview(self) -> dict:
        m = self.manifest
        wf = m.get("workflow") or {}
        prov = [p for p in (m.get("provenance") or []) if isinstance(p, dict)]
        last = prov[-1] if prov else {}
        verify = m.get("verify") if isinstance(m.get("verify"), dict) else {}
        try:
            version = int(m.get("version") or 0)
        except (TypeError, ValueError):
            version = 0
        return {
            "name": str(m.get("name") or ""),
            "desc": str(m.get("desc") or ""),
            "app_version": str(m.get("app_version") or ""),
            "exported_at": str(m.get("exported_at") or ""),
            "files": len(m.get("files") or []),
            "workflow": str(wf.get("title") or wf.get("name") or ""),
            "requires": len(wf.get("requires") or []),
            "depends_inst": str(m.get("depends_inst") or ""),
            # ---- 0.8.48：署名与验签（**分行显示**，署名是声明、验签是结论）----
            "author": str(m.get("author") or last.get("author") or ""),
            "version": version,
            "mode": str(m.get("mode") or ""),
            "verify": str(verify.get("state") or "none"),
            "verify_msg": str(verify.get("msg") or ""),
            "pubkey": str(m.get("author_pubkey") or last.get("pubkey") or ""),
            "history": len(prov),
            # "signed"=作者给的基线 / "on_import"=导入时现算（老包）/ ""=没有基线
            "baseline": str((self.origin or {}).get("baseline") or ""),
        }

    def commit(self, bind_inst: str = "") -> dict:
        """校验 → 移入 toolbenches/<新id>/ → 还原工作流路径 → 入册。

        三件套不完整 / 内容与清单不符时抛 PackError（零残留）。
        """
        # 内容与签名清单不符是**明确的恶意信号**（签名覆盖的是清单，清单说文件
        # 长这样、包里却不是），不能只标黄让人「两次确认后放行」—— 放行就等于
        # 亲手把被换过的代码装到用户机器上。
        if not self.content_ok:
            bad = self.bad_files
            # 优先用 read_manifest 算好的那句：它说得出"是名字歧义、多份
            # pack.json 还是文件被换"，比这里拼一句泛泛的"与清单不符"准得多
            # （team-lead 要求 PackError 里点名「包内有 N 份 pack.json」）。
            msg = self.verify_msg
            self.discard()
            if not msg:
                msg = (T("包内有 %d 个文件与签名清单不符（%s），已拒绝导入")
                       % (len(bad), "、".join(bad[:3]) or "?"))
            elif not any(mark in msg for mark in _REFUSE_MARKS):
                msg = msg + T("，已拒绝导入")
            raise PackError(msg)
        # 第二道兜底：对**磁盘上真正落下的字节**再算一遍哈希。
        # 这是整条链上**唯一不依赖实现细节的判据** —— 第一道（_scan_names）
        # 要"把所有平台的名字折叠规则都想到了"，_check_content 要"按名字读到
        # 的就是落盘的那条"，两者都建立在 CPython `ZipFile` 的行为之上。
        # 只有这里比的是"用户最终拿到的字节"，与解压器实现无关（QA Round-4
        # 指出：同名放行的安全性依赖 NameToInfo 后写覆盖，那是实现事实，不是
        # 协议保证；这一道就是为了在实现变化时仍然兜得住）。
        # 用 check_integrity 而不是 hash_files：后者会跳过 config.json，
        # 而这里要全量比（基线里本来也不含 config.json）。
        want = (self.manifest or {}).get("files_sha256")
        if isinstance(want, dict) and want:
            disk_ok, disk_bad = origin.check_integrity(self.dir, want)
            if not disk_ok:
                self.discard()
                raise PackError(
                    T("包内 %d 个文件与签名清单不符（%s），已拒绝导入")
                    % (len(disk_bad), "、".join(disk_bad[:3]) or "?"))
        ok, why = reg.validate_dir(self.dir)
        if not ok:
            self.discard()
            raise PackError(T("包内工具台不完整：%s") % why)
        bid = reg._new_id()
        dest = os.path.join(reg.root(), bid)
        os.makedirs(reg.root(), exist_ok=True)
        m = self.manifest
        try:
            shutil.move(self.dir, dest)
        except Exception as e:          # noqa: BLE001
            raise PackError(T("写入工具台目录失败：%s") % e) from e
        finally:
            self._cleanup_tmp()

        wf = m.get("workflow") or {}
        wf_meta = {}
        if isinstance(wf, dict) and (wf.get("name") or wf.get("title")):
            wf_file = str(wf.get("file") or "")
            path = os.path.join(dest, wf_file.replace("/", os.sep)) if wf_file else ""
            wf_meta = {"name": str(wf.get("name") or ""),
                       "title": str(wf.get("title") or ""),
                       "path": path if path and os.path.isfile(path) else "",
                       "requires": list(wf.get("requires") or []),
                       "missing": []}
        bench = {
            "id": bid,
            "name": str(m.get("name") or bid),
            "desc": str(m.get("desc") or ""),
            "dir": bid,
            "source": "imported",
            "port": int(m.get("port") or 0) or 8770,
            "depends_inst": str(bind_inst or ""),
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "pid": 0,
            "status": "stopped",
        }
        if wf_meta:
            bench["workflow"] = wf_meta
        try:
            reg.add(bench)
        except Exception:
            reg._cleanup(dest)
            raise
        self._apply_origin(dest)
        return reg.get(bid) or bench

    def _apply_origin(self, dest: str) -> None:
        """把来源档案落到工作台目录；locked 模式再补上只读属性（设计决策 8）

        失败**不阻断导入**：丢掉的只是「以后能不能追溯来源、能不能校验完整性」，
        不是「这个工作台能不能用」。档案缺失时启动校验会自然退化成
        「基线为空 → 验不了就不拦」，比整单导入失败温和得多。
        """
        try:
            origin.write_origin(dest, self.origin["provenance"],
                                self.origin["source_hash"],
                                files_sha256=self.origin["files_sha256"],
                                mode=self.origin["mode"],
                                verify=self.origin["verify"],
                                baseline=self.origin["baseline"])
        except Exception:               # noqa: BLE001 - 见 docstring
            return
        if self.origin["mode"] == MODE_LOCKED:
            origin.mark_readonly(dest, list(self.origin["files_sha256"].keys()))

    def _cleanup_tmp(self):
        if self._tmp and os.path.isdir(self._tmp):
            shutil.rmtree(self._tmp, ignore_errors=True)
        self._tmp = ""

    def discard(self):
        self._cleanup_tmp()
