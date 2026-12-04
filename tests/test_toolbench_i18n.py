# -*- coding: utf-8 -*-
"""第二项回归：工具台**导入/导出链路**异常文案英文化（2026-12）

## 为什么有这个测试

客户反馈：英文界面下导入工作台包失败的弹窗里是中文。根因不是「忘了翻译」，
而是 `toolbench_pack.py` / `toolbench_registry.py` 从来没 import 过 i18n ——
异常源字符串在 raise 的地方就是中文字面量，UI 层拿到 `str(e)` 时已经没有
「原文 key」可查了（带变量的句子在 UI 层 `T(str(e))` 永远查不到表）。

所以修法是**在 raise / return msg 的地方翻**（`T("模板 %s") % 参数`，先 T 后 %）。
本测试守四件事：

  A. **词条完整性**：源码里每一个 `T("...")` 字面量都必须在 `EN_DICT` 里，
     且译文不含中文、`%s`/`%d` 个数与原文一致（漏翻 / 翻坏都红）。
     —— 用 `ast` 而不是正则扫：本仓库文案大量跨行隐式拼接，ast 会把它们折成
     一个常量，正则则漏；注释里出现的 `T(` 也不会误报。

  B. **英文模式实际输出**：英文模式下真去构造那些异常，`str(e)` 里不许出现
     任何 `[\\u4e00-\\u9fff]`。测的是真实产物，不是词表。

  C. **变量插值没坏**：先 T 后 %，数字必须出现在英文句子里。

  D. **不误伤**：中文模式下这些句子**逐字**等于改前的原文；`_norm_entry` /
     `_unsafe_zip_name` 这类纯判定函数行为不变；别的模块的既有词条照旧。

用法（纯 Python，不建窗口）：

    APPDATA=<临时>/AppData/Roaming .venv_build/Scripts/python.exe tests/test_toolbench_i18n.py
"""
import ast
import io
import json
import os
import re
import sys
import tempfile
import warnings
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)
sys.path.insert(0, _ROOT)
sys.path.insert(0, _HERE)

# 数据根隔离：registry.root() 走 app.paths.data_root()，别往真实配置里写东西。
# APPDATA 必须落在 .../AppData/Roaming 下面（app.paths 的判定口径）。
_APPDATA = os.path.join(tempfile.mkdtemp(prefix="tbi18n_"), "AppData", "Roaming")
os.makedirs(_APPDATA, exist_ok=True)
os.environ["APPDATA"] = _APPDATA

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


from _qa_exit import clean_exit                        # noqa: E402

from app import i18n                                   # noqa: E402
from app.i18n_en import EN_DICT                        # noqa: E402
from app import toolbench_pack as pack                 # noqa: E402
from app import toolbench_registry as reg              # noqa: E402

_CJK = re.compile(r"[\u4e00-\u9fff]")


def has_cjk(s) -> bool:
    return bool(_CJK.search(str(s or "")))


def set_lang(lang: str) -> None:
    """切语言。

    这里用 `i18n.set_lang()` 而不是 `apply_language(None, lang)`：后者设完语言
    会继续 `root.findChildren(...)` 扫控件树，root=None 直接 AttributeError
    （本用例不建窗口，也不需要扫控件树）。`apply_language` 第一步就是
    `set_lang(lang)`，两者对 `T()` 的效果一致。
    """
    i18n.set_lang(lang)


_TMP = tempfile.mkdtemp(prefix="tbi18n_work_")


# ---------------------------------------------------------------- 造包工具

def _encrypt_zip(zpath: str, entries) -> str:
    """把 entries（[(名字, 内容)]）打成 zip，再按 .workbench 格式加密落盘

    只用生产侧同款口径（MAGIC + 版本字节 + nonce + AES-GCM，AAD 一致），
    不复制任何判定逻辑 —— 造出来的东西 read_manifest 自己读得懂。
    """
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    buf = io.BytesIO()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")      # 同名条目 zipfile 会告警，故意的
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for name, data in entries:
                zf.writestr(name, data)
    plain = buf.getvalue()
    nonce = os.urandom(pack.NONCE_LEN)
    blob = AESGCM(pack._key()).encrypt(
        nonce, plain, pack.MAGIC + bytes([pack.FORMAT_VER]))
    with open(zpath, "wb") as f:
        f.write(pack.MAGIC + bytes([pack.FORMAT_VER]) + nonce + blob)
    return zpath


def make_manifest(**over) -> dict:
    """最小但结构合法的 manifest（字段按 read_manifest / preview 会读的给）"""
    m = {
        "format": 1,
        "name": "demo",
        "desc": "",
        "version": 1,
        "author": "",
        "mode": "derivable",
        "app_version": "0.8.48",
        "exported_at": "2026-12-01 00:00:00",
        "files": ["app.py"],
        "provenance": [],
    }
    m.update(over)
    return m


def _bench_entries() -> list:
    """一套合法的工具台三件套（config.json / app.py / web/index.html）"""
    cfg = json.dumps({"port": 8189, "host": "127.0.0.1"}, ensure_ascii=False)
    return [("config.json", cfg),
            ("app.py", "print('hi')\n"),
            ("web/index.html", "<html>" + "x" * 2048 + "</html>")]


def pack_full() -> str:
    """完全合法的包（三件套齐全、无签名 → verify=none，可以 commit 成功）"""
    ents = [("pack.json", json.dumps(make_manifest(), ensure_ascii=False))]
    ents.extend(_bench_entries())
    return _encrypt_zip(os.path.join(_TMP, "full.workbench"), ents)


def pack_multi_meta() -> str:
    """两份 pack.json（顶层只能有一份 → 结构性拒绝）"""
    return _encrypt_zip(
        os.path.join(_TMP, "multi.workbench"),
        [("pack.json", json.dumps(make_manifest(), ensure_ascii=False)),
         ("./pack.json", json.dumps(make_manifest(name="evil"),
                                    ensure_ascii=False)),
         ("app.py", "print('hi')\n")])


def pack_content_bad() -> str:
    """清单里的 sha256 与包里字节不符（「签名是真的、文件被换了」那种组合）"""
    m = make_manifest(files_sha256={"app.py": "0" * 64})
    return _encrypt_zip(
        os.path.join(_TMP, "bad.workbench"),
        [("pack.json", json.dumps(m, ensure_ascii=False)),
         ("app.py", "print('hi')\n")])


def bench_dir(cfg: bool = True) -> str:
    """造一个工具台目录；cfg=False 表示不写 config.json"""
    d = tempfile.mkdtemp(prefix="tbsrc_", dir=_TMP)
    if cfg:
        with open(os.path.join(d, "config.json"), "w", encoding="utf-8") as f:
            json.dump({"port": 8189, "host": "127.0.0.1"}, f)
    with open(os.path.join(d, "app.py"), "w", encoding="utf-8") as f:
        f.write("print('hi')\n")
    os.makedirs(os.path.join(d, "web"), exist_ok=True)
    with open(os.path.join(d, "web", "index.html"), "w", encoding="utf-8") as f:
        f.write("<html>" + "x" * 2048 + "</html>")
    return d


def msg_of(fn) -> str:
    """跑一个会抛异常的动作，返回它的文案；没抛异常 → 空串"""
    try:
        fn()
    except Exception as e:                  # noqa: BLE001 - 要的就是它的文案
        return str(e)
    return ""


def tuple_msg(fn) -> str:
    """跑一个返回 (ok, msg) 的动作，返回 msg"""
    try:
        return str((fn() or (False, ""))[1])
    except Exception as e:                  # noqa: BLE001
        return str(e)


def dict_msg(fn) -> str:
    """跑一个返回 {msg: ...} 的动作，返回 msg"""
    try:
        return str((fn() or {}).get("msg") or "")
    except Exception as e:                  # noqa: BLE001
        return str(e)


def commit_msg(p) -> str:
    """跑 commit()，返回它拒绝时的文案"""
    return msg_of(lambda: p.commit(""))


# ================================================================ A. 词条完整性
print("\n-- A. 词条完整性（源码 T() 字面量 ⊆ EN_DICT）")

_SOURCES = [os.path.join(_ROOT, "app", "toolbench_pack.py"),
            os.path.join(_ROOT, "app", "toolbench_registry.py")]


def t_literals(path: str):
    """AST 扫出所有 `T("字面量")` → [(原文, 行号)]

    用 ast 的理由（同文件头）：跨行隐式拼接会被折成一个 Constant，正则扫会漏；
    注释里的 `T(...)` 也不会误报。
    """
    src = io.open(path, encoding="utf-8").read()
    tree = ast.parse(src, filename=path)
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        if not (isinstance(fn, ast.Name) and fn.id == "T"):
            continue
        if not node.args:
            continue
        a0 = node.args[0]
        if isinstance(a0, ast.Constant) and isinstance(a0.value, str):
            out.append((a0.value, node.lineno))
    return out


_ALL_LIT = []
for _p in _SOURCES:
    _ALL_LIT.extend([(t, os.path.basename(_p), ln) for (t, ln) in t_literals(_p)])

_UNIQ = {t for t, _f, _ln in _ALL_LIT}
print(f"   （扫到 {len(_ALL_LIT)} 处 T() 调用，{len(_UNIQ)} 条不重复文案）")

_miss = [(t, f, ln) for (t, f, ln) in _ALL_LIT if t not in EN_DICT]
check("A1 每个 T() 字面量都在 EN_DICT 里",
      not _miss,
      "漏翻: " + "; ".join(f"{f}:{ln} {t!r}" for t, f, ln in _miss[:6]))

_bad_val = [(t, EN_DICT[t]) for t in sorted(_UNIQ)
            if t in EN_DICT and has_cjk(EN_DICT[t])]
check("A2 这些词条的译文里没有中文",
      not _bad_val,
      "仍是中文: " + "; ".join(repr(k) for k, _v in _bad_val[:6]))

_PH = re.compile(r"%[sd]")


def _ph_count(s: str) -> int:
    return len(_PH.findall(s or ""))


_ph_bad = [(t, EN_DICT[t]) for t in sorted(_UNIQ)
           if t in EN_DICT and _ph_count(t) != _ph_count(EN_DICT[t])]
check("A3 占位符个数原文/译文一致",
      not _ph_bad,
      "; ".join(f"{t!r}({_ph_count(t)}) vs {v!r}({_ph_count(v)})"
                for t, v in _ph_bad[:6]))

# 回归那个根因：这两个模块必须真的 import 了 T（以前一个都没有）
for _p in _SOURCES:
    _src = io.open(_p, encoding="utf-8").read()
    check(f"A4 {os.path.basename(_p)} 已 import T",
          "from app.i18n import T" in _src)

check("A5 两模块导出的 T 就是 i18n.T",
      pack.T is i18n.T and reg.T is i18n.T)


def _bare_raise_literals(path: str):
    """揪出「raise 里没包 T 的中文字面量」→ [(字面量, 行号)]

    只扫 `raise`：`T()` 的子树整棵跳过（那里本来就该是中文原文 key）。
    这一步防的是**漏翻**（A1 只能证明「写了的都进了词表」，证明不了「该翻的
    都写了」）。同类检查做过一次人工 grep，抓出两处漏网，所以固化成断言。
    """
    src = io.open(path, encoding="utf-8").read()
    tree = ast.parse(src, filename=path)
    found = []

    def walk(node):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.Call) and isinstance(child.func, ast.Name) \
                    and child.func.id == "T":
                continue                       # T(...) 里面是 key，不查
            if isinstance(child, ast.Constant) and isinstance(child.value, str) \
                    and has_cjk(child.value):
                found.append((child.value, getattr(child, "lineno", 0)))
            walk(child)

    for node in ast.walk(tree):
        if isinstance(node, ast.Raise) and node.exc is not None:
            walk(node.exc)
    return found


_bare = []
for _p in _SOURCES:
    _bare.extend([(t, os.path.basename(_p), ln)
                  for (t, ln) in _bare_raise_literals(_p)])

# 已知「故意不翻」的 raise（每条都是判断过的，不是漏的）。键 = 字面量本身，
# 不用行号：行号会随无关改动漂移，字面量不会。
_BARE_OK = {
    "注册项缺少 id":
        "内部编程错误（add() 收到没 id 的 dict），UI 造不出来，翻了对用户无意义",
}
_bare_bad = [(t, f, ln) for (t, f, ln) in _bare if t not in _BARE_OK]
check("A6 raise 里没有漏翻的中文字面量",
      not _bare_bad,
      "未包 T: " + "; ".join(f"{f}:{ln} {t!r}" for t, f, ln in _bare_bad[:6]))
# 白名单也要失效：这些字面量真被翻了/删了，就要把条目一起删掉，免得藏住漏翻
_seen = {t for (t, _f, _ln) in _bare}
check("A7 白名单里没有过期条目",
      all(t in _seen for t in _BARE_OK),
      "已不存在: " + repr([t for t in _BARE_OK if t not in _seen]))


# ================================================================ B. 英文实际输出
print("\n-- B. 英文模式：真实异常里不含中文")

set_lang(i18n.EN)

_no_file = os.path.join(_TMP, "nope.workbench")
_tiny = os.path.join(_TMP, "tiny.workbench")
with open(_tiny, "wb") as _f:
    _f.write(b"abc")
_notmagic = os.path.join(_TMP, "notmagic.workbench")
with open(_notmagic, "wb") as _f:
    _f.write(b"Z" * 200)
_badver = os.path.join(_TMP, "badver.workbench")
with open(_badver, "wb") as _f:
    _f.write(pack.MAGIC + bytes([9]) + b"\x00" * (pack.NONCE_LEN + 16))

_out_dest = os.path.join(_TMP, "out.workbench")

_B_CASES = [
    # (用例名, 取文案, 必须出现的英文片段)
    ("B1 打不开文件", lambda: msg_of(lambda: pack.read_manifest(_no_file)),
     "Cannot open the file"),
    ("B2 文件太小", lambda: msg_of(lambda: pack.read_manifest(_tiny)),
     "too small"),
    ("B3 不是工作台包", lambda: msg_of(lambda: pack.read_manifest(_notmagic)),
     "Not a ComfyHub Workbench package"),
    ("B4 格式版本不支持", lambda: msg_of(lambda: pack.read_manifest(_badver)),
     "is not supported by this version"),
    ("B5 缺 config.json",
     lambda: tuple_msg(lambda: reg.validate_dir(bench_dir(cfg=False))),
     "config.json is missing"),
    ("B6 目录不存在",
     lambda: tuple_msg(lambda: reg.validate_dir(os.path.join(_TMP, "ghost"))),
     "The folder does not exist"),
    ("B7 导出：工具台目录不存在",
     lambda: dict_msg(lambda: pack.export_bench(
         {"id": "tb_ghost000"}, os.path.join(_TMP, "o.workbench"))),
     "The Workbench folder does not exist"),
]
for _name, _get, _must in _B_CASES:
    _txt = _get()
    check(_name + "（英文、无中文）",
          (not has_cjk(_txt)) and (_must in _txt), _txt)

# 多份 pack.json：read_manifest 不抛，结论写在 manifest["verify"]["msg"]
_multi = pack_multi_meta()
_m_manifest, _m_plain = pack.read_manifest(_multi)
_m_verify = _m_manifest.get("verify") or {}
_m_msg = str(_m_verify.get("msg") or "")
check("B8 多份 pack.json（英文、无中文）",
      (not has_cjk(_m_msg)) and ("pack.json files" in _m_msg)
      and ("refused" in _m_msg), _m_msg)
check("B8b 多份 pack.json 被判 bad 且 content_ok=False",
      str(_m_verify.get("state")) == "bad" and _m_verify.get("content_ok") is False,
      str(_m_verify))

# 内容与签名清单不符
_bad = pack_content_bad()
_b_manifest, _b_plain = pack.read_manifest(_bad)
_b_msg = str((_b_manifest.get("verify") or {}).get("msg") or "")
check("B9 与签名清单不符（英文、无中文）",
      (not has_cjk(_b_msg)) and ("do not match the signed list" in _b_msg)
      and ("1 file" in _b_msg), _b_msg)

# commit() 拒绝：两条路径 —— 结论已含 refused 的不重复追加；没说的补一句英文
_cm_multi = commit_msg(pack.PendingPack(_multi))
check("B10 commit 拒绝（结论已含 refused，不重复追加）",
      (not has_cjk(_cm_multi)) and _cm_multi.count("refused") == 1, _cm_multi)
_cm_bad = commit_msg(pack.PendingPack(_bad))
check("B11 commit 拒绝（内容不符 → 补英文补语）",
      (not has_cjk(_cm_bad)) and ("refused" in _cm_bad), _cm_bad)

# zip 导入：zip-slip / 坏 zip（两条判定都在 makedirs 之前，不落任何盘）
_slip = os.path.join(_TMP, "slip.zip")
with zipfile.ZipFile(_slip, "w") as _zf:
    _zf.writestr("../evil.py", "x")
_notzip = os.path.join(_TMP, "notzip.zip")
with open(_notzip, "wb") as _f:
    _f.write(b"not a zip at all")
_slip_msg = msg_of(lambda: reg.import_zip(_slip))
_notzip_msg = msg_of(lambda: reg.import_zip(_notzip))
check("B12 zip 路径非法（英文、无中文）",
      (not has_cjk(_slip_msg)) and ("Illegal path inside the zip archive" in _slip_msg),
      _slip_msg)
check("B13 不是合法 zip（英文、无中文）",
      (not has_cjk(_notzip_msg)) and ("Not a valid zip archive" in _notzip_msg),
      _notzip_msg)

# 启动前注入 tool.url（team-lead 复核后并入本单的两条）
_inj_dir = os.path.join(_TMP, "injdir")
os.makedirs(_inj_dir, exist_ok=True)
with open(os.path.join(_inj_dir, "config.json"), "w", encoding="utf-8") as _f:
    _f.write("{bad json")                  # 解析失败 → 第二条 RuntimeError
_orig_resolve = reg.resolve_dir
reg.resolve_dir = lambda bid: "" if str(bid) == "tb_nope" else _inj_dir
try:
    _inj_gone = msg_of(lambda: reg.inject_tool_url({"id": "tb_nope"}, "http://x"))
    _inj_bad = msg_of(lambda: reg.inject_tool_url({"id": "tb_any"}, "http://x"))
finally:
    reg.resolve_dir = _orig_resolve
check("B16 注入 tool.url：目录不存在（英文、无中文）",
      (not has_cjk(_inj_gone)) and ("no longer exists" in _inj_gone), _inj_gone)
check("B17 注入 tool.url：config 读不动（英文、无中文）",
      (not has_cjk(_inj_bad)) and ("could not be read" in _inj_bad), _inj_bad)

# 整条链路走完一遍（合法包 → commit → export），确认英文模式下全程无中文异常
_full = pack_full()
try:
    _bench = pack.PendingPack(_full).commit("")
    _commit_ok = bool(_bench.get("id"))
except Exception as e:                      # noqa: BLE001
    _commit_ok, _bench = False, {"id": "", "err": str(e)}
check("B14 合法包 commit 成功（英文模式）", _commit_ok, _bench)
_ex = pack.export_bench(_bench, _out_dest, author="", mode="derivable", version=2)
check("B15 合法包 export 成功（英文模式）", _ex.get("ok") is True, _ex.get("msg"))
check("B15b 导出成功的 msg 也是英文（T(\"已导出\")）",
      _ex.get("msg") == "Exported", _ex.get("msg"))


# ================================================================ C. 插值没坏
print("\n-- C. 变量插值（先 T 后 %）")

check("C1 「包格式版本 %d」的数字出现在英文句子里",
      "version 9" in msg_of(lambda: pack.read_manifest(_badver)),
      msg_of(lambda: pack.read_manifest(_badver)))
check("C2 「包内有 %d 份 pack.json」的数字是 2",
      "2 pack.json files" in _m_msg, _m_msg)
check("C3 内容不符那句子里的文件数 = 1", "1 file" in _b_msg, _b_msg)
check("C4 commit 补语跟在英文结论后面（不粘中文）",
      _cm_bad.endswith("so the import was refused."), _cm_bad)


# ================================================================ D. 不误伤
print("\n-- D. 不误伤（中文逐字等于原文 / 纯函数不变 / 别人的词条照旧）")

set_lang(i18n.ZH)
check("D1 文件太小 = 原文",
      msg_of(lambda: pack.read_manifest(_tiny)) == "文件太小，不像是工作台包",
      msg_of(lambda: pack.read_manifest(_tiny)))
check("D2 缺 config.json = 原文",
      tuple_msg(lambda: reg.validate_dir(bench_dir(cfg=False))) == "缺少 config.json")
check("D3 目录不存在 = 原文",
      tuple_msg(lambda: reg.validate_dir(os.path.join(_TMP, "ghost"))) == "目录不存在")
check("D4 导出缺目录 = 原文",
      dict_msg(lambda: pack.export_bench(
          {"id": "tb_ghost000"}, os.path.join(_TMP, "o2.workbench")))
      == "工具台目录不存在")
_zh_m = str((pack.read_manifest(_multi)[0].get("verify") or {}).get("msg") or "")
check("D5 多份 pack.json 中文仍是「份 pack.json」+「拒绝导入」",
      ("份 pack.json" in _zh_m) and ("拒绝导入" in _zh_m), _zh_m)
_zh_commit = commit_msg(pack.PendingPack(_bad))
check("D6 commit 中文补语仍是「，已拒绝导入」",
      _zh_commit.endswith("，已拒绝导入"), _zh_commit)
check("D7 zip 非法路径 = 原文",
      msg_of(lambda: reg.import_zip(_slip)) == "压缩包路径非法",
      msg_of(lambda: reg.import_zip(_slip)))
check("D7b 导出成功 msg 中文仍是「已导出」",
      pack.export_bench(pack.PendingPack(pack_full()).commit(""),
                        os.path.join(_TMP, "o3.workbench"),
                        author="", mode="derivable", version=3).get("msg") == "已导出")
_orig_resolve2 = reg.resolve_dir
reg.resolve_dir = lambda bid: ""
try:
    check("D7c 注入 tool.url 中文原文不变",
          msg_of(lambda: reg.inject_tool_url({"id": "tb_nope"}, "http://x"))
          == "工具台目录不存在，无法注入 tool.url",
          msg_of(lambda: reg.inject_tool_url({"id": "tb_nope"}, "http://x")))
finally:
    reg.resolve_dir = _orig_resolve2

# 纯判定函数一个字节没动：翻译时最容易顺手改坏的就是这些
check("D8 _norm_entry 归一化不变",
      pack._norm_entry("./pack.json") == "pack.json"
      and pack._norm_entry("APP.PY") == "app.py"
      and pack._norm_entry("web/") == "web"
      and pack._norm_entry("") == "",
      (pack._norm_entry("./pack.json"), pack._norm_entry("web/")))
check("D9 _unsafe_zip_name 判定不变",
      reg._unsafe_zip_name("../a") is True
      and reg._unsafe_zip_name("/a") is True
      and reg._unsafe_zip_name("C:/a") is True
      and reg._unsafe_zip_name("web/index.html") is False)
check("D10 正常导出仍写得出文件（T() 没碰流程）",
      (lambda r: r.get("ok") is True and os.path.isfile(r.get("path") or ""))(
          pack.export_bench(pack.PendingPack(pack_full()).commit(""),
                            os.path.join(_TMP, "o4.workbench"),
                            author="A", mode="derivable", version=1)))

# 别人的词条照旧：本单只「追加」，不改已有译文
set_lang(i18n.EN)
check("D11 既有词条未被改动",
      i18n.T("导入失败") == "Import failed" and i18n.T("工作台") == "Workbench",
      (i18n.T("导入失败"), i18n.T("工作台")))
check("D12 查不到的词条原样返回（fallback 还在）",
      i18n.T("这个词条一定不存在-xyz") == "这个词条一定不存在-xyz")
set_lang(i18n.ZH)

# ================================================== 汇总
_total = len(RESULTS)
_passed = sum(1 for _, ok, _ in RESULTS if ok)
print(f"\n== 结果: {_passed}/{_total} 通过 ==")
if _passed == _total:
    print("ALL PASS")
    clean_exit(0)
else:
    for _n, _ok, _d in RESULTS:
        if not _ok:
            print("FAIL:", _n, "|", _d)
    clean_exit(1)
