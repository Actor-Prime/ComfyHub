# -*- coding: utf-8 -*-
"""T08 工具台 AI 生成管线回归（offscreen，桩 AI 零网络）

覆盖（设计 §7-T08 验收）：
1. 提示词：system 含三条硬规矩/九端点/config.json 外置/输出格式；user 含
   描述+端口+依赖实例信息
2. parse_files 五级：①围栏 JSON ②杂字包 JSON ③尾逗号正则提字段
   ④三围栏逐文件 ⑤全失败抛 GenParseError（含空输入/截断）
3. stage_and_validate：合格 → (staging, warnings) 且三件套落盘；缺件/坏 py/
   缺 fatal 端点 → GenValidationError 且 staging 零残留；缺 warn 端点 → 警告通过
4. generate 一站式（桩 _post_chat 返回样例 JSON）：staging 校验 → 原子改名
   入册（source=generated、depends_inst、port）；坏 py/截断/垃圾输出 → 回滚 +
   raw 留档可查；入册失败反删目录；AI 未开/空描述人话报错
5. _archive_raw 落 .gen_logs/；_pick_port 跳过注册表已占
6. ToolbenchGenerateWorker：sig_log 流式、sig_done 回传、异常兜底

用法：APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen python tests/test_toolbench_gen.py
"""
import json
import os
import sys
import tempfile
from contextlib import contextmanager

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from _qa_exit import clean_exit      # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + (f"  [{detail}]" if detail and not cond else ""))


from app import toolbench_gen as GEN            # noqa: E402
from app import toolbench_registry as REG       # noqa: E402

# ------------------------------------------------ 隔离：注册表进临时目录
_TMP = tempfile.mkdtemp(prefix="tbgen_")
TB_ROOT = os.path.join(_TMP, "toolbenches")
REG.root = lambda: TB_ROOT

_SETTINGS = {"ai_enabled": True, "ai_base_url": "http://llm.local/v1",
             "ai_api_key": "sk-test", "ai_model": "deepseek-chat",
             "ai_think": ""}
_INST = {"id": "inst_ab12", "name": "我的ComfyUI", "port": 8188}


@contextmanager
def _stub(obj, name, value):
    old = getattr(obj, name, None)
    setattr(obj, name, value)
    try:
        yield value
    finally:
        setattr(obj, name, old)


# ------------------------------------------------ 样例输出
SAMPLE_CFG = json.dumps(
    {"host": "127.0.0.1", "port": 8770, "name": "批量抠图台",
     "token": "", "llm": {"base": "", "key": "", "model": "",
                          "timeout_sec": 240},
     "tool": {"url": "", "timeout_sec": 900},
     "matting_params": {"steps": 25}}, ensure_ascii=False)

SAMPLE_APP = '''\
from http.server import BaseHTTPRequestHandler, HTTPServer
import json, os, threading

class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        with open(os.path.join("data", "app.log"), "a", encoding="utf-8") as f:
            f.write(fmt % args + "\\n")

    def _ok(self, obj):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/status":
            self._ok({"ok": True, "llm": {"ok": True, "model": "m"},
                      "tool": {"ok": True, "url": "", "queue": 0}})
        elif self.path.startswith("/api/task"):
            self._ok({"status": "done", "msg": "", "elapsed": 1,
                      "meta": {}, "err": ""})
        elif self.path == "/api/versions":
            self._ok({"versions": []})
        else:
            self._ok({"ok": False, "error": "not found"})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n)
        if self.path == "/api/generate":
            self._ok({"id": "t1", "seed": 1})
        elif self.path == "/api/analyze":
            self._ok({"intent": {}, "suggestions": []})
        elif self.path == "/api/compose":
            self._ok({"blocks": []})
        elif self.path == "/api/revise":
            self._ok({"blocks": []})
        elif self.path == "/api/polish":
            self._ok({"blocks": []})
        elif self.path == "/api/suggest":
            self._ok({"suggestions": []})
        else:
            self._ok({"ok": False, "error": "not found"})

if __name__ == "__main__":
    os.makedirs("data", exist_ok=True)
    HTTPServer(("127.0.0.1", 8770), Handler).serve_forever()
'''

SAMPLE_HTML = ("<!doctype html><html><head><meta charset='utf-8'></head>"
               "<body><h1>批量抠图台</h1><script>"
               "const App = { run() {} };</script></body></html>"
               + "<!-- padding -->" * 40)

SAMPLE_FILES = {"config.json": SAMPLE_CFG, "app.py": SAMPLE_APP,
                "web/index.html": SAMPLE_HTML}
SAMPLE_RAW = json.dumps({"name": "批量抠图台", "desc": "一句话去除背景",
                         "files": SAMPLE_FILES}, ensure_ascii=False)


def staging_leftover():
    d = os.path.join(TB_ROOT, ".staging")
    return os.listdir(d) if os.path.isdir(d) else []


def bench_dirs():
    if not os.path.isdir(TB_ROOT):
        return []
    return [n for n in os.listdir(TB_ROOT)
            if n.startswith("tb_") and os.path.isdir(os.path.join(TB_ROOT, n))]


# ================================================== 1. 提示词
sp = GEN.build_system_prompt()
check("1a system 非空且稳定", isinstance(sp, str) and len(sp) > 1000
      and GEN.build_system_prompt() == sp, len(sp))
check("1b 含四层架构", "四层架构" in sp and "adapter" in sp)
check("1c 含三条硬规矩（KSampler 禁令）",
      "三条硬规矩" in sp and "KSampler" in sp)
check("1d 含九端点表（4 关键 + 5 次要）",
      all(e in sp for e in ("/api/status", "/api/generate", "/api/task",
                            "/api/versions", "/api/analyze", "/api/compose",
                            "/api/revise", "/api/polish", "/api/suggest")))
check("1e 含长任务约定", "1.5s" in sp and "94%" in sp)
check("1f 含 config.json 外置 + 单文件前端 + 坑#13",
      "config.json" in sp and "web/index.html" in sp and "坑 #13" in sp)
check("1g 含唯一输出格式", '"web/index.html"' in sp and "只输出一个 JSON" in sp)

u = GEN.build_user("做个批量抠图台", 8770)
check("2a user 含描述+端口", "批量抠图台" in u and "8770" in u, u[:120])
check("2b 无实例不提实例", "ComfyUI 实例" not in u)
u = GEN.build_user("抠图", 8770, _INST)
check("2c 有实例带名称与地址",
      "我的ComfyUI" in u and "8188" in u, u)
check("2d 提示 tool.url 由宿主注入", "tool.url" in u)

# ================================================== 3. parse_files 五级
# ① 纯 JSON / 围栏 JSON
res = GEN.parse_files(SAMPLE_RAW)
check("3a ① 纯 JSON", res["name"] == "批量抠图台"
      and set(res["files"]) == set(SAMPLE_FILES), res.keys())
res = GEN.parse_files("```json\n" + SAMPLE_RAW + "\n```")
check("3b ① 围栏 JSON", set(res["files"]) == set(SAMPLE_FILES))
res = GEN.parse_files("好的，结果如下：\n```json\n" + SAMPLE_RAW
                      + "\n```\n请查收。")
check("3c ① 杂字+围栏", set(res["files"]) == set(SAMPLE_FILES))

# ② 首个 { 末个 }
res = GEN.parse_files("先说两句。" + SAMPLE_RAW + "希望有帮助！")
check("3d ② 杂字包 JSON", set(res["files"]) == set(SAMPLE_FILES))

# ③ 尾逗号（JSON 非法）→ 正则提字段
broken = SAMPLE_RAW[:-1] + ",}"          # 破坏闭合（尾逗号）
res = GEN.parse_files(broken)
check("3e ③ 尾逗号容错", set(res["files"]) == set(SAMPLE_FILES)
      and res["name"] == "批量抠图台", list(res["files"]))

# ④ 三个独立围栏（无外层 JSON）
fenced = ("这是配置：\n```json\n" + SAMPLE_CFG + "\n```\n"
          "这是后端：\n```python\n" + SAMPLE_APP + "\n```\n"
          "这是前端：\n```html\n" + SAMPLE_HTML + "\n```\n")
res = GEN.parse_files(fenced)
check("3f ④ 三围栏逐文件", set(res["files"]) == set(SAMPLE_FILES),
      list(res["files"]))

# ⑤ 全失败 / 空 / 截断
for label, bad in [
        ("垃圾文本", "I cannot help with that."),
        ("空输入", ""),
        ("截断", SAMPLE_RAW[:60]),
        ("只有 name 没 files", '{"name": "台", "desc": "d"}'),
]:
    try:
        GEN.parse_files(bad)
        check("3g ⑤ %s → 抛 GenParseError" % label, False, "未抛")
    except GEN.GenParseError as e:
        check("3g ⑤ %s → 抛 GenParseError" % label,
              "无法解析" in str(e) or "为空" in str(e), str(e))

# ================================================== 4. stage_and_validate
stg, warns = GEN.stage_and_validate(dict(SAMPLE_FILES))
check("4a 合格 → 返回 staging", os.path.isdir(stg)
      and os.path.basename(stg).startswith("gen_"), stg)
check("4b 三件套已落盘",
      all(os.path.isfile(os.path.join(stg, p))
          for p in ("config.json", "app.py", "web/index.html")))
check("4c 无警告", warns == [], warns)
import shutil
shutil.rmtree(stg, ignore_errors=True)


def expect_validation_fail(label, files, must_contain):
    n_dirs = len(bench_dirs())
    raised = None
    try:
        GEN.stage_and_validate(files)
    except GEN.GenValidationError as e:
        raised = e
    except Exception as e:              # noqa: BLE001
        check(label, False, "抛错类型 %s: %s" % (type(e).__name__, e))
        return
    if raised is None:
        check(label, False, "未抛")
        return
    ok = any(must_contain in p for p in raised.problems)
    check(label, ok, raised.problems)
    check(label + " staging 零残留", staging_leftover() == [],
          staging_leftover())
    check(label + " 无注册目录", len(bench_dirs()) == n_dirs)


expect_validation_fail(
    "4d 缺件 fatal",
    {"config.json": SAMPLE_CFG, "app.py": SAMPLE_APP},
    "缺少 web/index.html")
expect_validation_fail(
    "4e 坏 py fatal",
    dict(SAMPLE_FILES, **{"app.py": "def broken(:\n  pass\n"}),
    "语法")
expect_validation_fail(
    "4f 缺 fatal 端点 fatal",
    dict(SAMPLE_FILES, **{"app.py": SAMPLE_APP.replace("/api/versions",
                                                        "/api/ver")}),
    "/api/versions")
expect_validation_fail(
    "4g 坏 config fatal",
    dict(SAMPLE_FILES, **{"config.json": "{not json"}),
    "解析失败")

# 缺 warn 端点 → 通过但带警告
warn_app = SAMPLE_APP.replace('"/api/analyze"', '"/api/x"') \
                     .replace('"/api/suggest"', '"/api/y"')
stg, warns = GEN.stage_and_validate(dict(SAMPLE_FILES,
                                         **{"app.py": warn_app}))
check("4h 缺次要端点 → 通过带警告",
      os.path.isdir(stg) and any("次要端点" in w for w in warns), warns)
shutil.rmtree(stg, ignore_errors=True)

# 违禁词 → 通过带警告
bad_html = SAMPLE_HTML.replace("<h1>", "<h1>KSampler ")
stg, warns = GEN.stage_and_validate(dict(SAMPLE_FILES,
                                         **{"web/index.html": bad_html}))
check("4i 违禁词 → 通过带警告",
      os.path.isdir(stg) and any("KSampler" in w for w in warns), warns)
shutil.rmtree(stg, ignore_errors=True)
check("4j 用后 staging 清空", staging_leftover() == [], staging_leftover())

# ================================================== 5. generate 一站式
# 5.1 AI 未开 → 人话
res = GEN.generate({"ai_enabled": False}, "做个台")
check("5a AI 未开人话报错",
      not res["ok"] and "设置" in res["msg"] and "AI" in res["msg"], res)
res = GEN.generate({}, "做个台")
check("5b 空 settings 同样报", not res["ok"] and "设置" in res["msg"], res)
res = GEN.generate(_SETTINGS, "   ")
check("5c 空描述报错", not res["ok"] and "描述" in res["msg"], res)

# 5.2 happy path：桩 _post_chat → 全链路入册
logs = []
with _stub(GEN.ai_assist, "_post_chat",
           lambda *a, **k: SAMPLE_RAW), \
     _stub(GEN, "_pick_port", lambda: 8770):
    res = GEN.generate(_SETTINGS, "一句话去除背景", _INST, log=logs.append)
check("5d 生成成功", res["ok"], res)
bench = res.get("bench") or {}
check("5e 入册 source=generated", bench.get("source") == "generated", bench)
check("5f depends_inst 来自实例", bench.get("depends_inst") == "inst_ab12",
      bench)
check("5g port 用建议端口", bench.get("port") == 8770, bench)
check("5h name/desc 来自 AI", bench.get("name") == "批量抠图台"
      and bench.get("desc") == "一句话去除背景", bench)
bdir = os.path.join(TB_ROOT, bench.get("id") or "")
check("5i 目录原子落盘（三件套齐）",
      all(os.path.isfile(os.path.join(bdir, p))
          for p in ("config.json", "app.py", "web/index.html")))
check("5j staging 清空无残留", staging_leftover() == [], staging_leftover())
check("5k registry 可回读", REG.get(bench["id"]).get("source") == "generated")
check("5l 进度日志流式", any("AI" in m for m in logs) and
      any("入册" in m for m in logs), logs)
check("5m 成功不 raw 留档", res.get("raw_path") == "", res)
check("5n 成功无警告（9 端点齐）", res.get("warnings") == [], res)

# 5.3 坏 py → 回滚 + raw 留档
bad_raw = json.dumps({"name": "坏台", "desc": "d", "files": dict(
    SAMPLE_FILES, **{"app.py": "def broken(:\n"})}, ensure_ascii=False)
n_before = len(bench_dirs())
with _stub(GEN.ai_assist, "_post_chat", lambda *a, **k: bad_raw), \
     _stub(GEN, "_pick_port", lambda: 8771):
    res = GEN.generate(_SETTINGS, "坏代码台")
check("5o 坏 py 生成失败", not res["ok"], res)
check("5p 报语法错误", any("语法" in m for m in res["problems"]), res)
check("5q raw 留档可查",
      os.path.isfile(res.get("raw_path") or "")
      and "def broken" in open(res["raw_path"], encoding="utf-8").read(),
      res.get("raw_path"))
check("5r 零残留（无新目录）", len(bench_dirs()) == n_before, bench_dirs())
check("5s staging 清空", staging_leftover() == [], staging_leftover())

# 5.4 截断输出 → 解析失败 + raw 留档
with _stub(GEN.ai_assist, "_post_chat", lambda *a, **k: SAMPLE_RAW[:80]), \
     _stub(GEN, "_pick_port", lambda: 8772):
    res = GEN.generate(_SETTINGS, "截断台")
check("5t 截断失败人话", not res["ok"] and "无法解析" in res["msg"], res)
check("5u 截断 raw 留档",
      os.path.isfile(res.get("raw_path") or ""), res.get("raw_path"))
check("5v 截断零残留",
      len(bench_dirs()) == n_before and staging_leftover() == [])

# 5.5 AI 请求异常 → 人话
def _ai_boom(*a, **k):
    raise OSError("connection reset")

with _stub(GEN.ai_assist, "_post_chat", _ai_boom), \
     _stub(GEN, "_pick_port", lambda: 8773):
    res = GEN.generate(_SETTINGS, "断网台")
check("5w 请求失败人话", not res["ok"] and "AI 请求失败" in res["msg"], res)

# 5.6 入册失败 → 反删目录
def _add_boom(b):
    raise OSError("disk full")

with _stub(GEN.ai_assist, "_post_chat", lambda *a, **k: SAMPLE_RAW), \
     _stub(GEN, "_pick_port", lambda: 8774), \
     _stub(GEN.reg, "add", _add_boom):
    res = GEN.generate(_SETTINGS, "入册失败台")
check("5x 入册失败报错", not res["ok"] and "入册失败" in res["msg"], res)
check("5y 反删目录零残留",
      len(bench_dirs()) == n_before and staging_leftover() == [],
      bench_dirs())

# ================================================== 6. _archive_raw / _pick_port
p = GEN._archive_raw("hello raw")
check("6a archive 落 .gen_logs",
      p and os.path.isfile(p) and p.startswith(os.path.join(TB_ROOT,
                                                            ".gen_logs")))
check("6b archive 内容一致",
      open(p, encoding="utf-8").read() == "hello raw")
check("6c 空 raw → 空串", GEN._archive_raw("") == "")
check("6d 空 raw 不建目录", GEN._archive_raw("") == "")

# _pick_port 跳过注册表已占
REG.add({"id": "tb_p1", "dir": "tb_p1", "port": 8770})
with _stub(GEN._proc, "port_in_use", lambda p_: False):
    check("6e 跳过注册表已占端口", GEN._pick_port() == 8771,
          GEN._pick_port())
with _stub(GEN._proc, "port_in_use", lambda p_: p_ != 8780):
    check("6f 跳过实际监听端口", GEN._pick_port() == 8780, GEN._pick_port())
REG.remove("tb_p1")

# ================================================== 7. ToolbenchGenerateWorker
from PySide6.QtWidgets import QApplication       # noqa: E402

app = QApplication.instance() or QApplication([])
from app.workers import ToolbenchGenerateWorker   # noqa: E402

rec = {}
def _rec_generate(settings, desc, inst=None, log=print, wf=None):
    rec.update(settings=settings, desc=desc, inst=inst, wf=wf)
    log("进度一")
    log("进度二")
    return {"ok": True, "msg": "stub", "bench": {"id": "tb_w"},
            "warnings": [], "raw_path": "", "problems": []}

got, streamed = [], []
with _stub(GEN, "generate", _rec_generate):
    w = ToolbenchGenerateWorker(_SETTINGS, "做个台", _INST)
    w.sig_done.connect(got.append)
    w.sig_log.connect(streamed.append)
    w.run()
check("7a worker sig_done 回传", len(got) == 1 and got[0]["ok"], got)
check("7b sig_log 流式两条",
      streamed == ["进度一", "进度二"], streamed)
check("7c 透传 settings/desc/inst",
      rec.get("desc") == "做个台" and rec.get("inst") is _INST
      and rec.get("settings", {}).get("ai_enabled") is True, rec.keys())
check("7c2 不选工作流时 wf 传 None", rec.get("wf") is None, rec.get("wf"))

got2 = []
def _boom(*a, **k):
    raise RuntimeError("炸了")
with _stub(GEN, "generate", _boom):
    w = ToolbenchGenerateWorker(_SETTINGS, "x")
    w.sig_done.connect(got2.append)
    w.run()
check("7d 异常兜底不炸线程",
      len(got2) == 1 and not got2[0]["ok"] and "炸了" in got2[0]["msg"], got2)
check("7e 异常结果结构完整",
      set(got2[0]) == {"ok", "msg", "bench", "warnings", "raw_path",
                       "problems"} if got2 else False, got2)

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
