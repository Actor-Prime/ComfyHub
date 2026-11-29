# -*- coding: utf-8 -*-
"""T06 工具台注册表 + 导入校验（offscreen，纯 Python 无 Qt 依赖）

覆盖（设计 §7-T06 验收）：
1. registry CRUD：load/add/update/remove/get/resolve_dir + 归一化
2. registry 损坏自愈（坏 json → 当空）、原子写（无 .tmp 残留）
3. validate_dir 三件套：合法通过；缺 config/坏 json/坏 port/缺 host/
   缺 app.py/语法错误/缺 index/过小 index 全拒绝；多 html → 警告通过
4. import_folder：合法入册 + 复制到位；校验失败零残留
5. import_zip：合法入册、GitHub 外层单目录下钻、zip-slip 拒绝（../、
   绝对路径、盘符）零残留、坏 zip 拒绝、缺件 zip 拒绝零残留
6. validate_generated 五道：三件套/端口/编译/4 fatal 端点/前端非空
   + 5 warn 端点缺失只警告 + 违禁词只警告
7. inject_tool_url：写 tool.url、保留其余键、目录缺失抛 RuntimeError
8. shell.trash_path 存在且 plugins_page._trash_dir 委托（签名稳定）

用法：APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen python tests/test_toolbench_registry.py
"""
import json
import os
import sys
import tempfile
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from _qa_exit import clean_exit      # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


from app import toolbench_registry as TB      # noqa: E402

# ------------------------------------------------ 隔离：root 指到临时目录
_TMP = tempfile.mkdtemp(prefix="tbreg_")
TB_ROOT = os.path.join(_TMP, "toolbenches")
TB.root = lambda: TB_ROOT


def reset_registry():
    """清掉注册表（保留 root 指向）"""
    p = os.path.join(TB_ROOT, "registry.json")
    if os.path.exists(p):
        os.remove(p)


def bench_dir_with(cfg=None, app_src=None, html=None, name=None):
    """在临时处造一个合法工具台目录，返回其路径"""
    d = tempfile.mkdtemp(prefix="tbsrc_", dir=_TMP)
    if cfg is None:
        cfg = {"port": 8189, "host": "127.0.0.1", "name": "测试台"}
    if cfg is not False:                    # False = 不写 config.json
        with open(os.path.join(d, "config.json"), "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False)
    if app_src is None:
        app_src = ("def app():\n"
                   "    return {'/api/status': 1, '/api/generate': 2,\n"
                   "            '/api/task': 3, '/api/versions': 4}\n")
    if app_src is not False:
        with open(os.path.join(d, "app.py"), "w", encoding="utf-8") as f:
            f.write(app_src)
    web = os.path.join(d, "web")
    os.makedirs(web, exist_ok=True)
    if html is None:
        html = "<!doctype html><html><body>" + "x" * 1500 + "</body></html>"
    if html is not False:
        with open(os.path.join(web, "index.html"), "w", encoding="utf-8") as f:
            f.write(html)
    return d


# ================================================== 1. registry CRUD + 归一
reset_registry()
check("1a 空注册表 load → []", TB.load() == [], TB.load())

TB.add({"id": "tb_aaaaaaaa", "name": "台A", "dir": "tb_aaaaaaaa",
        "source": "generated", "port": 8188, "status": "stopped"})
lst = TB.load()
check("1b add 后 1 条", len(lst) == 1, lst)
b = TB.get("tb_aaaaaaaa")
check("1c get 命中", b.get("name") == "台A", b)
check("1d get 不存在 → {}", TB.get("nope") == {})
check("1e resolve_dir 拼绝对路径",
      TB.resolve_dir("tb_aaaaaaaa")
      == os.path.join(TB_ROOT, "tb_aaaaaaaa"), TB.resolve_dir("tb_aaaaaaaa"))
check("1f resolve_dir 不存在 → 空串", TB.resolve_dir("nope") == "")

# 归一化：非法 status 兜底 unknown、port 字符串转 int、缺字段补默认
TB.add({"id": "tb_bbbbbbbb", "status": "weird", "port": "9000",
        "source": "whatever"})
b2 = TB.get("tb_bbbbbbbb")
check("1g 非法 status → unknown", b2["status"] == "unknown", b2)
check("1h port 字符串 → int", b2["port"] == 9000, b2)
check("1i 非法 source → imported", b2["source"] == "imported", b2)
check("1j created_at 已补", bool(b2.get("created_at")), b2)
check("1k pid 已补 0", b2.get("pid") == 0, b2)

# 同 id 覆盖
TB.add({"id": "tb_aaaaaaaa", "name": "台A改"})
lst = TB.load()
check("1l 同 id 覆盖不重复",
      len([x for x in lst if x["id"] == "tb_aaaaaaaa"]) == 1
      and TB.get("tb_aaaaaaaa")["name"] == "台A改", lst)

# update 合并 / 不存在静默
TB.update("tb_aaaaaaaa", status="running", pid=4242)
b = TB.get("tb_aaaaaaaa")
check("1m update 合并字段",
      b["status"] == "running" and b["pid"] == 4242 and b["name"] == "台A改", b)
TB.update("nope", status="running")          # 不应抛
check("1n update 不存在静默", True)
TB.update("", status="running")
check("1o update 空 id 静默", True)

# remove / 不存在 remove 不写盘
TB.remove("tb_bbbbbbbb")
check("1p remove 删除", TB.get("tb_bbbbbbbb") == {})
TB.remove("nope")
check("1q remove 不存在不抛", True)

# add 缺 id 抛 ValueError
try:
    TB.add({"name": "无id"})
    check("1r add 缺 id 抛 ValueError", False, "未抛")
except ValueError:
    check("1r add 缺 id 抛 ValueError", True)

# ================================================== 2. 自愈 + 原子写
reset_registry()
reg_p = os.path.join(TB_ROOT, "registry.json")
os.makedirs(TB_ROOT, exist_ok=True)
with open(reg_p, "w", encoding="utf-8") as f:
    f.write("{ this is NOT json !!!")
check("2a 损坏 registry → 当空自愈", TB.load() == [], TB.load())
# 修复：再 add 一次应正常写入（自愈重建）
TB.add({"id": "tb_cccccccc", "name": "台C"})
check("2b 自愈后可正常写入", TB.get("tb_cccccccc").get("name") == "台C")

# 非 dict 顶层 / benches 非 list
with open(reg_p, "w", encoding="utf-8") as f:
    json.dump([1, 2, 3], f)
check("2c 顶层数组 → 当空", TB.load() == [])
with open(reg_p, "w", encoding="utf-8") as f:
    json.dump({"version": 1, "benches": "oops"}, f)
check("2d benches 非 list → 当空", TB.load() == [])
# 坏条目（非 dict / 无 id）被过滤
with open(reg_p, "w", encoding="utf-8") as f:
    json.dump({"version": 1,
               "benches": ["str", {"name": "无id"}, {"id": "tb_ok1"}]}, f)
check("2e 坏条目过滤只留合法",
      [x.get("id") for x in TB.load()] == ["tb_ok1"], TB.load())

# 原子写：写完无 .tmp 残留
TB.add({"id": "tb_dddddddd", "name": "台D"})
tmps = [n for n in os.listdir(TB_ROOT) if n.endswith(".tmp")]
check("2f 原子写无 .tmp 残留", tmps == [], tmps)
with open(reg_p, "r", encoding="utf-8") as f:
    raw = f.read()
check("2g registry 是合法 json 且可回读",
      isinstance(json.loads(raw), dict) and json.loads(raw).get("version") == 1)

# ================================================== 3. validate_dir 矩阵
ok_src = bench_dir_with()
ok, msg = TB.validate_dir(ok_src)
check("3a 合法目录通过", ok is True and msg == "", (ok, msg))

d = bench_dir_with(cfg=False)
ok, msg = TB.validate_dir(d)
check("3b 缺 config.json 拒", ok is False and "config.json" in msg, msg)

d = bench_dir_with(cfg={"port": 8189, "host": "127.0.0.1"})
# 手写坏 json
with open(os.path.join(d, "config.json"), "w", encoding="utf-8") as f:
    f.write("{bad json")
ok, msg = TB.validate_dir(d)
check("3c 坏 json 拒", ok is False and "解析失败" in msg, msg)

d = bench_dir_with(cfg={"host": "127.0.0.1"})
ok, msg = TB.validate_dir(d)
check("3d 缺 port 拒", ok is False and "port" in msg, msg)

d = bench_dir_with(cfg={"port": 70000, "host": "127.0.0.1"})
ok, msg = TB.validate_dir(d)
check("3e port 越界拒", ok is False and "port" in msg, msg)

d = bench_dir_with(cfg={"port": "8189", "host": "127.0.0.1"})
ok, msg = TB.validate_dir(d)
check("3f port 字符串拒", ok is False and "port" in msg, msg)

d = bench_dir_with(cfg={"port": 8189})
ok, msg = TB.validate_dir(d)
check("3g 缺 host 拒", ok is False and "host" in msg, msg)

d = bench_dir_with(app_src=False)
ok, msg = TB.validate_dir(d)
check("3h 缺 app.py 拒", ok is False and "app.py" in msg, msg)

d = bench_dir_with(app_src="def broken(:\n  pass\n")
ok, msg = TB.validate_dir(d)
check("3i 语法错误拒", ok is False and "语法" in msg, msg)

d = bench_dir_with(html=False)
ok, msg = TB.validate_dir(d)
check("3j 缺 index.html 拒", ok is False and "index.html" in msg, msg)

d = bench_dir_with(html="<html></html>")     # 远小于 1KB
ok, msg = TB.validate_dir(d)
check("3k index 过小拒", ok is False and "过小" in msg, msg)

d = bench_dir_with()
with open(os.path.join(d, "web", "other.html"), "w", encoding="utf-8") as f:
    f.write("<html>x</html>")
ok, msg = TB.validate_dir(d)
check("3l 多 html → 通过但带警告",
      ok is True and "非单文件前端" in msg, (ok, msg))

ok, msg = TB.validate_dir(os.path.join(_TMP, "不存在目录"))
check("3m 目录不存在拒", ok is False and "不存在" in msg, msg)

# ================================================== 4. import_folder
reset_registry()
src = bench_dir_with()
before = set(os.listdir(TB_ROOT)) if os.path.isdir(TB_ROOT) else set()
bench = TB.import_folder(src)
check("4a 导入成功返回 Bench",
      bench["id"].startswith("tb_") and bench["source"] == "imported", bench)
check("4b 入册可查", TB.get(bench["id"]).get("name") == "测试台",
      TB.get(bench["id"]))
dest = os.path.join(TB_ROOT, bench["id"])
check("4c 目录已复制（三件套齐）",
      all(os.path.isfile(os.path.join(dest, p))
          for p in ("config.json", "app.py", "web/index.html")))
check("4d 端口来自 config", bench["port"] == 8189, bench)

# 校验失败 → ValueError + 零残留
bad = bench_dir_with(app_src=False)
n_before = len(TB.load())
try:
    TB.import_folder(bad)
    check("4e 缺 app.py 导入拒", False, "未抛")
except ValueError as e:
    check("4e 缺 app.py 导入拒", "app.py" in str(e), str(e))
check("4f 失败后注册表不变", len(TB.load()) == n_before, TB.load())
after = set(os.listdir(TB_ROOT))
# 目录层面零残留：bench 目录（tb_*）不多于成功那次的
tb_dirs = {n for n in after if n.startswith("tb_")}
check("4g 失败零残留（无新目录）", tb_dirs == {bench["id"]},
      (tb_dirs, bench["id"]))

# ================================================== 5. import_zip
reset_registry()


def make_zip(entries, path=None):
    """entries = {zip内路径: 内容str}"""
    path = path or os.path.join(_TMP, "tb%d.zip" % abs(hash(str(entries)) % 10**8))
    if os.path.exists(path):
        os.remove(path)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for n, content in entries.items():
            zf.writestr(n, content)
    return path


def good_entries(prefix=""):
    cfg = json.dumps({"port": 8190, "host": "127.0.0.1", "name": "zip台"},
                     ensure_ascii=False)
    app = ("def app():\n"
           "    return {'/api/status': 1}\n")
    html = "<!doctype html><html><body>" + "y" * 1500 + "</body></html>"
    return {prefix + "config.json": cfg,
            prefix + "app.py": app,
            prefix + "web/index.html": html}


# 5.1 顶层三件套直接成功
z = make_zip(good_entries())
bench = TB.import_zip(z)
check("5a zip 顶层导入成功",
      bench["source"] == "imported" and bench["name"] == "zip台"
      and bench["port"] == 8190, bench)
check("5b zip 目录落位",
      os.path.isfile(os.path.join(TB_ROOT, bench["id"], "config.json")))
staging = os.path.join(TB_ROOT, ".staging")
left = os.listdir(staging) if os.path.isdir(staging) else []
check("5c staging 清空无残留", left == [], left)

# 5.2 GitHub 外层单目录下钻
z = make_zip(good_entries(prefix="repo-main/"))
bench = TB.import_zip(z)
check("5d 外层单目录下钻成功", bool(bench.get("id")), bench)
check("5e 下钻后内容在根（不是套壳）",
      os.path.isfile(os.path.join(TB_ROOT, bench["id"], "config.json")))
left = os.listdir(staging) if os.path.isdir(staging) else []
check("5f 下钻外层残壳清空", left == [], left)

# 5.3 zip-slip：.. 条目 → 拒绝整个 zip
z = make_zip({**good_entries(), "../evil.txt": "hack"})
n_before = len(TB.load())
try:
    TB.import_zip(z)
    check("5g ../ 条目拒绝", False, "未抛")
except ValueError as e:
    check("5g ../ 条目拒绝", "非法" in str(e), str(e))
check("5h ../ 拒绝后注册表不变", len(TB.load()) == n_before)
check("5i ../ 拒绝无 staging 残留",
      not os.path.isdir(staging) or os.listdir(staging) == [])

# 5.4 zip-slip：绝对路径条目
z = make_zip({**good_entries(), "/abs/evil.txt": "hack"})
try:
    TB.import_zip(z)
    check("5j 绝对路径条目拒绝", False, "未抛")
except ValueError as e:
    check("5j 绝对路径条目拒绝", "非法" in str(e), str(e))

# 5.5 zip-slip：盘符路径
z = make_zip({**good_entries(), "C:/evil.txt": "hack"})
try:
    TB.import_zip(z)
    check("5k 盘符路径拒绝", False, "未抛")
except ValueError as e:
    check("5k 盘符路径拒绝", "非法" in str(e), str(e))

# 5.6 坏 zip
bad_z = os.path.join(_TMP, "broken.zip")
with open(bad_z, "wb") as f:
    f.write(b"this is not a zip file at all")
try:
    TB.import_zip(bad_z)
    check("5l 坏 zip 拒绝", False, "未抛")
except ValueError as e:
    check("5l 坏 zip 拒绝", "zip" in str(e), str(e))

# 5.7 缺件 zip → 拒绝且零残留
z = make_zip({"config.json": json.dumps({"port": 8190, "host": "h"})})
n_before = len(TB.load())
try:
    TB.import_zip(z)
    check("5m 缺件 zip 拒绝", False, "未抛")
except ValueError as e:
    check("5m 缺件 zip 拒绝", bool(str(e)), str(e))
check("5n 缺件 zip 注册表不变", len(TB.load()) == n_before)
check("5o 缺件 zip staging 清空",
      not os.path.isdir(staging) or os.listdir(staging) == [])

# ================================================== 6. validate_generated
GOOD_CFG = json.dumps({"port": 8189, "host": "127.0.0.1"})
GOOD_APP = ("from http.server import BaseHTTPRequestHandler\n"
            "class H(BaseHTTPRequestHandler):\n"
            "    def do_GET(self):\n"
            "        if self.path == '/api/status': pass\n"
            "        elif self.path == '/api/generate': pass\n"
            "        elif self.path == '/api/task': pass\n"
            "        elif self.path == '/api/versions': pass\n"
            "        elif self.path == '/api/analyze': pass\n"
            "        elif self.path == '/api/compose': pass\n"
            "        elif self.path == '/api/revise': pass\n"
            "        elif self.path == '/api/polish': pass\n"
            "        elif self.path == '/api/suggest': pass\n")
GOOD_HTML = "<!doctype html><html><body>" + "z" * 1500 + "</body></html>"


def gen(cfg=GOOD_CFG, app=GOOD_APP, html=GOOD_HTML):
    return {"config.json": cfg, "app.py": app, "web/index.html": html}


ok, probs = TB.validate_generated(gen())
check("6a 全绿通过且无警告", ok is True and probs == [], (ok, probs))

# ① 缺三件套
ok, probs = TB.validate_generated({"config.json": GOOD_CFG})
check("6b 缺两件 → 失败且列全",
      ok is False and any("app.py" in p for p in probs)
      and any("index.html" in p for p in probs), probs)
ok, probs = TB.validate_generated({})
check("6c 空 files → 三件套全报",
      ok is False and len(probs) == 3, probs)

# ② config 解析 / port
ok, probs = TB.validate_generated(gen(cfg="{bad"))
check("6d 坏 config → 失败",
      ok is False and any("解析" in p for p in probs), probs)
ok, probs = TB.validate_generated(gen(cfg=json.dumps({"host": "h"})))
check("6e 缺 port → 失败",
      ok is False and any("port" in p for p in probs), probs)
ok, probs = TB.validate_generated(gen(cfg=json.dumps({"port": 99999})))
check("6f port 越界 → 失败",
      ok is False and any("port" in p for p in probs), probs)

# ③ 编译
ok, probs = TB.validate_generated(gen(app="def broken(:\n"))
check("6g 语法错误 → 失败",
      ok is False and any("语法" in p for p in probs), probs)

# ④ 端点：缺 fatal → 失败；只缺 warn → 警告通过
app_no_fatal = GOOD_APP.replace("/api/versions", "/api/version")
ok, probs = TB.validate_generated(gen(app=app_no_fatal))
check("6h 缺 fatal 端点 → 失败",
      ok is False and any("/api/versions" in p for p in probs), probs)
app_no_warn = GOOD_APP.replace("'/api/analyze'", "'/x'") \
                      .replace("'/api/suggest'", "'/y'")
ok, probs = TB.validate_generated(gen(app=app_no_warn))
check("6i 只缺 warn 端点 → 通过带警告",
      ok is True and any("次要端点" in p for p in probs), (ok, probs))
check("6j 警告里点名缺失端点",
      ok is True and "/api/analyze" in " ".join(probs)
      and "/api/suggest" in " ".join(probs), probs)

# ⑤ 前端：空白 → 失败；违禁词 → 警告通过
# （纯空白在第①道就按「缺少 web/index.html」判 fatal，同样是失败）
ok, probs = TB.validate_generated(gen(html="   \n  "))
check("6k 空白 html → 失败",
      ok is False and any("index.html" in p for p in probs), probs)
ok, probs = TB.validate_generated(
    gen(html=GOOD_HTML.replace("<body>", "<body>KSampler")))
check("6l KSampler → 通过带警告",
      ok is True and any("KSampler" in p for p in probs), (ok, probs))
ok, probs = TB.validate_generated(
    gen(html=GOOD_HTML.replace("<body>", "<body>clip_type")))
check("6m clip_type → 通过带警告",
      ok is True and any("clip_type" in p for p in probs), (ok, probs))
ok, probs = TB.validate_generated(
    gen(html=GOOD_HTML.replace("<body>", "<body>node 452")))
check("6n node 编号 → 通过带警告",
      ok is True and any("node" in p for p in probs), (ok, probs))
# 非 dict 输入
ok, probs = TB.validate_generated(None)
check("6o None 输入 → 失败不抛", ok is False and len(probs) == 3, probs)

# ================================================== 7. inject_tool_url
reset_registry()
src = bench_dir_with(cfg={"port": 8189, "host": "127.0.0.1",
                          "timeout_sec": 30, "tool": {"mode": "local"}})
bench = TB.import_folder(src)
TB.inject_tool_url(bench, "http://127.0.0.1:8188")
cfg_p = os.path.join(TB_ROOT, bench["id"], "config.json")
with open(cfg_p, "r", encoding="utf-8") as f:
    cfg = json.load(f)
check("7a tool.url 已写入", cfg["tool"]["url"] == "http://127.0.0.1:8188", cfg)
check("7b 其余 tool 键保留", cfg["tool"].get("mode") == "local", cfg)
check("7c 其余顶层键保留", cfg.get("timeout_sec") == 30, cfg)
check("7d config.json 无 .tmp 残留",
      not os.path.exists(cfg_p + ".tmp"))

# 二次注入覆盖
TB.inject_tool_url(bench, "http://127.0.0.1:9000")
with open(cfg_p, "r", encoding="utf-8") as f:
    check("7e 二次注入覆盖", json.load(f)["tool"]["url"] == "http://127.0.0.1:9000")

# 目录缺失 → RuntimeError
try:
    TB.inject_tool_url({"id": "tb_ghost00"}, "http://x")
    check("7f 目录缺失抛 RuntimeError", False, "未抛")
except RuntimeError:
    check("7f 目录缺失抛 RuntimeError", True)

# config 损坏 → RuntimeError
bad_bench = {"id": "tb_badcfg0"}
os.makedirs(os.path.join(TB_ROOT, "tb_badcfg0"), exist_ok=True)
with open(os.path.join(TB_ROOT, "tb_badcfg0", "config.json"), "w",
          encoding="utf-8") as f:
    f.write("{oops")
TB.add(bad_bench)
try:
    TB.inject_tool_url(bad_bench, "http://x")
    check("7g 坏 config 抛 RuntimeError", False, "未抛")
except RuntimeError:
    check("7g 坏 config 抛 RuntimeError", True)

# ================================================== 8. shell + 委托关系
from app import shell                                     # noqa: E402
check("8a shell.trash_path 存在且可调用",
      callable(getattr(shell, "trash_path", None)))
# 不存在的路径 → 幂等直接返回（不抛不调 PowerShell）
shell.trash_path("")
shell.trash_path(os.path.join(_TMP, "绝对不存在的目录"))
check("8b 空/不存在路径幂等返回", True)

from app.ui.pages import plugins_page                     # noqa: E402
import inspect                                            # noqa: E402
src_code = inspect.getsource(plugins_page.PluginsPage._trash_dir)
check("8c _trash_dir 委托 shell.trash_path",
      "trash_path" in src_code and "SendToRecycleBin" not in src_code,
      src_code[:200])

# ================================================== 汇总
total = len(RESULTS)
passed = sum(1 for _, ok, _ in RESULTS if ok)
print(f"\n== 结果: {passed}/{total} 通过 ==")
if passed == total:
    print("ALL PASS")
    clean_exit(0)
else:
    for n, ok, d in RESULTS:
        if not ok:
            print("FAIL:", n, "|", d)
    clean_exit(1)
