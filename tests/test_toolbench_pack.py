# -*- coding: utf-8 -*-
"""工具台包 `.workbench`（0.8.47 客户需求，0.8.48 由 `.cbench` 改名）

客户原话：「可以导出工作台，要打包成一个特殊格式（其实就是压缩包加密后然后
改后缀）……必须要带有网页的 UI 样式，就是其他电脑导入这个工作台包，能直接
打开对应的工作台」。

所以这里要守住三条底线：
  1. **不是 zip**：改后缀的裸 zip 谁都能解开改一手再传出去，用户以为是我们发的；
     自研 AES-256-GCM 容器，改一个字节就报损坏，绝不半导入。
  2. **带网页 UI**：web/ 整目录进包（html + css + js + 图片），不只是 index.html
     孤零零一个文件。导入后 validate_dir 通过、index.html 能直接打开。
  3. **不带别人的运行数据**：history/ sessions/ cache/ logs/ 一律不打包。

覆盖：
  1. 密钥派生 / 目录跳过判定
  2. _collect 边界：运行数据、日志、缓存被剔除，前端资源完整保留
  3. export_bench：成功、自动补后缀、目录不存在、三件套不全
  4. 容器外形：魔数开头、zipfile 认不出、read_manifest 能读回
  5. GCM 认证：改字节 / 改魔数 / 改版本 / 截断 / 裸 zip 改后缀 全部拒绝
  6. zip-slip：包内 `../` 逃逸被拦，且临时目录零残留
  7. PendingPack：preview 字段、commit 绑定实例与工作流路径还原、discard 清理
  8. 客户硬要求：导入后 web/index.html 与 css/js/图片 全在，可直接打开

用法：APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen python tests/test_toolbench_pack.py
"""
import io
import json
import os
import sys
import tempfile
import zipfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import toolbench_pack as pack  # noqa: E402
from app import toolbench_registry as reg  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


# ============================================================ 0. 隔离环境
TMP_ROOT = tempfile.mkdtemp(prefix="cbench_root_")
_orig_root = reg.root
reg.root = lambda: TMP_ROOT


def write(path, text):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def make_bench(bid="tb_orig", complete=True):
    """造一个合规工具台：三件套 + 前端资源 + 该被跳过的脏东西"""
    d = os.path.join(TMP_ROOT, bid)
    write(os.path.join(d, "config.json"),
          json.dumps({"name": "封面生成器", "desc": "客户定制",
                      "host": "127.0.0.1", "port": 8771}, ensure_ascii=False))
    write(os.path.join(d, "app.py"), "print('ok')\n")
    web = os.path.join(d, "web")
    if complete:
        write(os.path.join(web, "index.html"),
              "<!doctype html><html><head>"
              "<link rel='stylesheet' href='style.css'></head><body>"
              + ("<p>封面生成器</p>" * 120)
              + "<script src='app.js'></script></body></html>")
        write(os.path.join(web, "style.css"), "body{background:#1D4F91}\n")
        write(os.path.join(web, "app.js"), "console.log('hi')\n")
        with open(os.path.join(web, "logo.png"), "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n" + b"0" * 64)
    # ---- 以下都不该进包 ----
    write(os.path.join(d, "history", "conv.json"), '{"turns":[]}')
    write(os.path.join(d, "sessions", "s1.json"), "{}")
    write(os.path.join(d, "runtime_cache", "blob.bin"), "x")
    write(os.path.join(d, "logs", "run.log"), "trace")
    write(os.path.join(d, "app.log"), "trace")
    write(os.path.join(d, "__pycache__", "app.cpython-311.pyc"), "bin")
    write(os.path.join(d, "web", "build.tmp"), "tmp")
    return d


BENCH_DIR = make_bench()
WF_SRC = os.path.join(TMP_ROOT, "_wf", "封面流.wf.json")
write(WF_SRC, '{"nodes": []}')

BENCH = {"id": "tb_orig", "name": "封面生成器", "desc": "客户定制",
         "dir": "tb_orig", "port": 8771, "depends_inst": "inst_a",
         "workflow": {"name": "cover", "title": "封面流",
                      "path": WF_SRC, "requires": ["CheckpointLoader"]}}
reg.add(BENCH)


def make_pack(dest, files, manifest=None):
    """手工造一个合法容器（zip 明文 + AES-GCM 封装）"""
    man = manifest if manifest is not None else {"name": "x", "files": []}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("pack.json", json.dumps(man, ensure_ascii=False))
        for n, c in files.items():
            zf.writestr(n, c)
    plain = buf.getvalue()
    AESGCM = pack._aes()
    nonce = b"\x07" * pack.NONCE_LEN
    blob = AESGCM(pack._key()).encrypt(nonce, plain,
                                       pack.MAGIC + bytes([pack.FORMAT_VER]))
    with open(dest, "wb") as f:
        f.write(pack.MAGIC + bytes([pack.FORMAT_VER]) + nonce + blob)
    return dest


def read_all(path):
    with open(path, "rb") as f:
        return f.read()


# ============================================================ 1. 基础
print("\n[1] 密钥与目录判定")
check("1a 密钥 32 字节", len(pack._key()) == 32, str(len(pack._key())))
check("1b 密钥稳定", pack._key() == pack._key())
for nm in ("__pycache__", ".git", "node_modules", "history", "sessions",
           "runtime_cache", "Cache"):
    check(f"1c 跳过目录 {nm}", pack._skip_dir(nm) is True)
for nm in ("web", "assets", "static", "src"):
    check(f"1d 保留目录 {nm}", pack._skip_dir(nm) is False)


# ============================================================ 2. _collect 边界
print("\n[2] 打包内容边界")
files = pack._collect(BENCH_DIR)
_up = [x.lower() for x in files]
check("2a 三件套都在", "config.json" in _up and "app.py" in _up
      and "web/index.html" in _up)
check("2b 前端资源全在",
      all(x in _up for x in ("web/style.css", "web/app.js", "web/logo.png")))
check("2c history 不进包", not any("history/" in x for x in _up), str(_up))
check("2d sessions 不进包", not any("sessions/" in x for x in _up))
check("2e cache 不进包", not any("cache/" in x for x in _up))
check("2f logs 不进包", not any(x.startswith("logs/") for x in _up))
check("2g app.log 不进包", "app.log" not in _up)
check("2h pyc/tmp 不进包",
      not any(x.endswith((".pyc", ".tmp")) for x in _up), str(_up))
check("2i 路径用正斜杠", all("\\" not in x for x in files))
check("2j 有序", files == sorted(files))


# ============================================================ 3. export_bench
print("\n[3] 导出")
out = os.path.join(TMP_ROOT, "_out", "封面生成器")
r = pack.export_bench(BENCH, out)
check("3a 导出成功", r.get("ok") is True, str(r))
check("3b 自动补 .workbench", r["path"].endswith(".workbench"), r.get("path", ""))
check("3c 文件真的写了", os.path.isfile(r["path"]) and r["bytes"] > 0,
      str(r.get("bytes")))
check("3d 文件数与收集一致", r["files"] == len(set(files)),
      f'{r.get("files")} vs {len(set(files))}')
check("3e manifest 带工作流",
      (r["manifest"].get("workflow") or {}).get("file", "").startswith(
          "_pack/workflow/"), str(r["manifest"].get("workflow")))
check("3f manifest 记录依赖实例",
      r["manifest"].get("depends_inst") == "inst_a")
check("3g manifest 记录版本", bool(r["manifest"].get("app_version")))
check("3h manifest 文件清单不含运行数据",
      not any("history" in x for x in r["manifest"]["files"]))

r2 = pack.export_bench({"id": "tb_nope"}, os.path.join(TMP_ROOT, "_out", "x"))
check("3i 目录不存在 → 失败", r2.get("ok") is False and r2.get("msg"),
      str(r2))

bad_dir = make_bench("tb_bad", complete=False)
reg.add({"id": "tb_bad", "name": "坏台", "dir": "tb_bad", "port": 8772})
r3 = pack.export_bench({"id": "tb_bad", "name": "坏台"},
                       os.path.join(TMP_ROOT, "_out", "bad"))
check("3j 三件套不全 → 拒绝导出",
      r3.get("ok") is False and "web/index.html" in r3.get("msg", ""),
      str(r3))
check("3k 拒绝时不产出文件",
      not os.path.isfile(os.path.join(TMP_ROOT, "_out", "bad.workbench")))

# 0.8.48 改名：导出只产出 .workbench；老的 .cbench 只在**读取**侧兼容。
# 单独开目录，免得干扰 4d「目录里只有一个文件」。
_leg = os.path.join(TMP_ROOT, "_leg")
r4 = pack.export_bench(BENCH, os.path.join(_leg, "老名字.cbench"))
check("3l 调用方还传 .cbench → 落成 .workbench",
      r4.get("path", "").endswith(".workbench"), r4.get("path", ""))
check("3m 不会变成 .cbench.workbench 双后缀",
      not r4.get("path", "").lower().endswith(".cbench.workbench"),
      r4.get("path", ""))
_old = os.path.join(_leg, "别人给的老包.cbench")
with open(_old, "wb") as _f:
    _f.write(read_all(r4["path"]))
_man_old, _ = pack.read_manifest(_old)
check("3n 老后缀文件照样能读（判魔数，不判后缀）",
      _man_old.get("name") == "封面生成器", str(_man_old.get("name")))
check("3o 常量口径：EXT 新 / LEGACY_EXT 老",
      pack.EXT == ".workbench" and pack.LEGACY_EXT == ".cbench"
      and pack.EXT_ALIASES == (".workbench", ".cbench"),
      repr(pack.EXT_ALIASES))
check("3p 魔数不跟着改名（改了老包全解不开）",
      pack.MAGIC == b"CHBENCH1", repr(pack.MAGIC))


# ============================================================ 4. 容器外形
print("\n[4] 不是 zip")
blob = read_all(r["path"])
check("4a 魔数开头", blob.startswith(b"CHBENCH1"))
check("4b zipfile 认不出", zipfile.is_zipfile(r["path"]) is False)
check("4c 版本字节", blob[8] == pack.FORMAT_VER, str(blob[8]))
check("4d 只剩一个文件（不是一堆散文件）",
      os.listdir(os.path.dirname(r["path"])) == [os.path.basename(r["path"])],
      str(os.listdir(os.path.dirname(r["path"]))))

man, plain = pack.read_manifest(r["path"])
check("4e 读回 manifest", man.get("name") == "封面生成器", str(man.get("name")))
names = zipfile.ZipFile(io.BytesIO(plain)).namelist()
check("4f 明文 zip 里有 pack.json", "pack.json" in names)
check("4g 明文 zip 里有工作流",
      any(n.startswith("_pack/workflow/") for n in names), str(names))
check("4h 明文 zip 里没有 history", not any("history" in n for n in names))


# ============================================================ 5. 认证与拒绝
print("\n[5] 篡改与非法输入")
SRC = r["path"]


def tamper(name, mut):
    p = os.path.join(TMP_ROOT, "_out", name)
    d = bytearray(read_all(SRC))
    mut(d)
    with open(p, "wb") as f:
        f.write(bytes(d))
    try:
        pack.read_manifest(p)
        return "没报错"
    except pack.PackError as e:
        return str(e)
    except Exception as e:                       # noqa: BLE001
        return "非 PackError: %r" % e


m1 = tamper("t1.cbench", lambda d: d.__setitem__(-1, d[-1] ^ 0xFF))
check("5a 密文改一字节 → 报损坏", "校验失败" in m1 or "损坏" in m1, m1)
m2 = tamper("t2.cbench", lambda d: d.__setitem__(0, ord("X")))
check("5b 魔数被改 → 不是工作台包", "不是 ComfyHub" in m2, m2)
m3 = tamper("t3.cbench", lambda d: d.__setitem__(8, 9))
check("5c 版本超前 → 不支持", "版本" in m3, m3)
m4 = tamper("t4.cbench", lambda d: d.__delitem__(slice(-10, None)))
check("5d 截断 → 校验失败", "校验失败" in m4 or "损坏" in m4, m4)

small = os.path.join(TMP_ROOT, "_out", "tiny.cbench")
with open(small, "wb") as f:
    f.write(b"CHBENCH1")
try:
    pack.read_manifest(small)
    check("5e 太小的文件被拒", False)
except pack.PackError as e:
    check("5e 太小的文件被拒", "太小" in str(e), str(e))

fakezip = os.path.join(TMP_ROOT, "_out", "justzip.cbench")
buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as zf:
    zf.writestr("pack.json", "{}")
with open(fakezip, "wb") as f:
    f.write(buf.getvalue())
try:
    pack.read_manifest(fakezip)
    check("5f 裸 zip 改后缀被拒", False)
except pack.PackError as e:
    check("5f 裸 zip 改后缀被拒", "不是 ComfyHub" in str(e), str(e))

try:
    pack.read_manifest(os.path.join(TMP_ROOT, "_out", "不存在.cbench"))
    check("5g 文件不存在 → PackError", False)
except pack.PackError as e:
    check("5g 文件不存在 → PackError", "打不开" in str(e), str(e))


# ============================================================ 6. zip-slip
print("\n[6] 包内路径逃逸")
_made = []
_orig_mkdtemp = tempfile.mkdtemp


def spy_mkdtemp(*a, **kw):
    p = _orig_mkdtemp(*a, **kw)
    _made.append(p)
    return p


slip = make_pack(os.path.join(TMP_ROOT, "_out", "slip.cbench"),
                 {"config.json": "{}", "../evil.txt": "pwn"})
tempfile.mkdtemp = spy_mkdtemp
try:
    try:
        pack.PendingPack(slip)
        check("6a ../ 逃逸被拦", False)
    except pack.PackError as e:
        check("6a ../ 逃逸被拦", "路径非法" in str(e), str(e))
finally:
    tempfile.mkdtemp = _orig_mkdtemp
check("6b 拦住后临时目录零残留",
      all(not os.path.isdir(p) for p in _made), str(_made))
check("6c 没有写出逃逸文件",
      not os.path.isfile(os.path.join(TMP_ROOT, "_out", "evil.txt")))


# ============================================================ 7. PendingPack 生命周期
print("\n[7] 解包 / 提交 / 丢弃")
p = pack.PendingPack(SRC)
pv = p.preview()
check("7a preview 名称", pv["name"] == "封面生成器", str(pv))
check("7b preview 带导出时间", bool(pv["exported_at"]))
check("7c preview 工作流标题", pv["workflow"] == "封面流", str(pv["workflow"]))
check("7d preview 依赖数", pv["requires"] == 1, str(pv["requires"]))
check("7e preview 依赖实例", pv["depends_inst"] == "inst_a")
check("7f preview 文件数 == 清单数", pv["files"] == len(man["files"]), str(pv))
check("7g 解到临时目录", os.path.isfile(os.path.join(p.dir, "config.json")))
check("7h 还没进正式目录（选实例前不落盘）",
      not any(os.path.isfile(os.path.join(TMP_ROOT, d, "config.json"))
              for d in os.listdir(TMP_ROOT) if d.startswith("tb_")
              and d not in ("tb_orig", "tb_bad")),
      str(os.listdir(TMP_ROOT)))

_tmpdir = p._tmp
bench2 = p.commit("inst_z")
check("7i commit 返回新 bench", bool(bench2.get("id"))
      and bench2["id"] != "tb_orig", str(bench2.get("id")))
check("7j 绑定了选的实例", bench2.get("depends_inst") == "inst_z",
      str(bench2.get("depends_inst")))
check("7k 名字沿用包内", bench2.get("name") == "封面生成器")
check("7l 来源标记 imported", bench2.get("source") == "imported")
check("7m 端口沿用", bench2.get("port") == 8771, str(bench2.get("port")))
_dest = os.path.join(TMP_ROOT, bench2["id"])
check("7n 目录落在 toolbenches/<id>", os.path.isdir(_dest))
check("7o 临时目录已清", not os.path.isdir(_tmpdir), str(_tmpdir))
check("7p 已入册", reg.get(bench2["id"]).get("id") == bench2["id"])

wf2 = bench2.get("workflow") or {}
check("7q 工作流元数据还原", wf2.get("title") == "封面流", str(wf2))
check("7r 工作流文件路径指向包内副本",
      bool(wf2.get("path")) and os.path.isfile(wf2["path"]), str(wf2.get("path")))
check("7s 工作流路径在新目录下",
      os.path.normcase(os.path.abspath(wf2.get("path", ""))).startswith(
          os.path.normcase(os.path.abspath(_dest))), str(wf2.get("path")))
check("7t requires 保留",
      wf2.get("requires") == ["CheckpointLoader"], str(wf2.get("requires")))

# 8. 客户硬要求：网页 UI 必须能用
print("\n[8] 导入后能直接打开网页")
for rel in ("web/index.html", "web/style.css", "web/app.js", "web/logo.png"):
    check(f"8a 有 {rel}", os.path.isfile(os.path.join(_dest, *rel.split("/"))))
idx = os.path.join(_dest, "web", "index.html")
check("8b index.html 大于 1KB", os.path.getsize(idx) > 1024,
      str(os.path.getsize(idx)))
with open(idx, "r", encoding="utf-8") as f:
    html = f.read()
check("8c 引用的 css 确实存在", "style.css" in html)
check("8d 引用的 js 确实存在", "app.js" in html)
ok, why = reg.validate_dir(_dest)
check("8e 导入后三件套校验通过", ok is True, str(why))

# 9. 不绑实例 / 残留清理
print("\n[9] 边界与残留")
p2 = pack.PendingPack(SRC)
b3 = p2.commit("")
check("9a 不绑实例 → depends_inst 空", b3.get("depends_inst") == "")

p3 = pack.PendingPack(SRC)
_t3 = p3._tmp
p3.discard()
check("9b discard 清临时目录", not os.path.isdir(_t3), str(_t3))
check("9c discard 不入册", not reg.get(getattr(p3, "_id", "") or "__none__"))

incomplete = make_pack(os.path.join(TMP_ROOT, "_out", "incomplete.cbench"),
                       {"config.json": json.dumps(
                           {"name": "残包", "host": "127.0.0.1", "port": 8773}),
                        "app.py": "print(1)\n"},
                       {"name": "残包", "files": ["config.json", "app.py"]})
_before = set(os.listdir(TMP_ROOT))
p4 = pack.PendingPack(incomplete)
_t4 = p4._tmp
try:
    p4.commit("inst_a")
    check("9d 残包提交被拒", False)
except pack.PackError as e:
    check("9d 残包提交被拒", "不完整" in str(e), str(e))
check("9e 被拒后不留正式目录", set(os.listdir(TMP_ROOT)) == _before,
      str(set(os.listdir(TMP_ROOT)) - _before))
check("9f 被拒后清临时目录", not os.path.isdir(_t4))

# ============================================================ 汇总
reg.root = _orig_root
fails = [r for r in RESULTS if not r[1]]
print("\n" + "=" * 52)
print(f"工具台包 .workbench：{len(RESULTS) - len(fails)}/{len(RESULTS)} 通过")
for n, _, d in fails:
    print(f"  FAIL {n}  [{d}]")
sys.stdout.flush()
os._exit(1 if fails else 0)
