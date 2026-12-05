# -*- coding: utf-8 -*-
"""备份/快照全场景测试：EnvBackup 创建/还原 + Rescue 快照/回滚 + 快照tab UI 集成

重点回归（v0.8.03 修复项）：
  1. Rescue.snapshot/rollback 传错路径（custom_nodes/custom_nodes 恒扫到 0 个插件）
  2. 快照名称带 .disabled 后缀 → 回滚改名成 xxx.disabled.disabled（双重禁用）
  3. PipListWorker(dict) 构造 TypeError（QThread.__init__(dict)）
  4. _RunTask 异常值被 handler 当成功（truthy 字符串）
  5. _log 在工作线程直碰 QWidget（跨线程未定义行为）

2026-12-05 追加（客户反馈「没有删除的按钮」）：
  6. EnvBackup.delete / Rescue.delete：白名单 + 路径穿越校验 + 真删干净
  7. 删除只作用于当前实例（不同 comfyui_path 互不影响）
  8. UI：按选中类型启用操作按钮、时间格式化、空态提示、删除二次确认（不真弹窗）

约定：APPDATA 重定向到临时目录，绝不污染真机 %APPDATA%\\ComfyHub 数据；
      pip 全部 monkeypatch，不真装包。
"""
import json
import os
import shutil
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ---- APPDATA 防污染：必须先于任何 EnvBackup/Rescue 构造 ----
BASE = r"F:\_bs_test"
APPDATA_DIR = os.path.join(BASE, "appdata")
shutil.rmtree(BASE, ignore_errors=True)
os.makedirs(APPDATA_DIR, exist_ok=True)
os.environ["APPDATA"] = APPDATA_DIR

from app.tools import EnvBackup, Rescue          # noqa: E402
from app import tools as tools_mod               # noqa: E402

CP = os.path.join(BASE, "ComfyUI")
NODES = os.path.join(CP, "custom_nodes")

res = []


def check(n, ok, d=""):
    res.append((n, ok, d))
    print(f"  {'✅' if ok else '❌'} {n}" + (f"  [{d}]" if d else ""))


logs = []


def log(m):
    logs.append(str(m))
    print("   |", m)


def set_nodes(names, files=()):
    shutil.rmtree(NODES, ignore_errors=True)
    os.makedirs(NODES, exist_ok=True)
    for n in names:
        os.makedirs(os.path.join(NODES, n))
    for f in files:
        open(os.path.join(NODES, f), "w").write("x")


def dirs():
    """与 list_custom_nodes 同口径：只看插件目录（跳过 __ 前缀与非目录）"""
    return sorted(n for n in os.listdir(NODES)
                  if os.path.isdir(os.path.join(NODES, n)) and not n.startswith("__"))


print("=== 1. 救援快照：记录数与名称规范化 ===")
set_nodes(["plugA", "plugB.disabled", "__pycache__"], files=["notes.txt"])
r = Rescue(CP)
ts1 = r.snapshot(log=log)
check("返回时间戳", bool(ts1), str(ts1))
check("日志报 2 个插件（修复前恒 0）", "2 个插件" in logs[-1], logs[-1])
p1 = os.path.join(r.snap_dir, ts1 + ".json")
check("快照文件已写", os.path.isfile(p1), p1)
data = json.load(open(p1, encoding="utf-8")) if os.path.isfile(p1) else {}
# 新 dict 格式（2026-11-02 详情化）：plugins 键存状态；旧 list 直接存
state = data["plugins"] if isinstance(data, dict) else data
names = [s["name"] for s in state]
check("名称剥离 .disabled 后缀", names == ["plugA", "plugB"], str(names))
check("启停状态正确", [s["enabled"] for s in state] == [True, False], str(state))
check("快照 dict 含 event 键", isinstance(data, dict) and "event" in data,
      str(type(data)))
check("跳过 __pycache__ 与非目录文件",
      "__pycache__" not in names and "notes.txt" not in names, str(names))

print("\n=== 2. 回滚：禁用新增 + 恢复启停 ===")
# 模拟：快照之后新装 plugNew、plugA 出问题被禁用
os.rename(os.path.join(NODES, "plugA"), os.path.join(NODES, "plugA.disabled"))
os.makedirs(os.path.join(NODES, "plugNew"))
ok, msg = r.rollback(ts1 + ".json", log=log)
check("回滚返回 True", ok, msg)
check("禁用了快照后新增的 plugNew", "禁用新增: plugNew" in msg, msg)
check("恢复启用 plugA", "恢复启用: plugA" in msg, msg)
d = dirs()
check("目录终态正确", d == ["plugA", "plugB.disabled", "plugNew.disabled"], str(d))
check("无 xxx.disabled.disabled 双重禁用",
      not any(x.endswith(".disabled.disabled") for x in d), str(d))

print("\n=== 3. 回滚：状态一致（幂等）===")
ok, msg = r.rollback(ts1 + ".json", log=log)
check("返回 True", ok, msg)
check("报状态一致", msg == "状态一致，无需回滚", msg)
check("目录未被改动", dirs() == ["plugA", "plugB.disabled", "plugNew.disabled"],
      str(dirs()))

print("\n=== 4. 快照不存在 ===")
ok, msg = r.rollback("no_such.json", log=log)
check("返回 False", not ok, msg)
check("提示快照不存在", msg == "快照不存在", msg)

print("\n=== 5. 旧格式快照（name 带 .disabled 后缀）防御 ===")
json.dump([{"name": "plugB.disabled", "enabled": False}],
          open(os.path.join(r.snap_dir, "old_fmt.json"), "w", encoding="utf-8"))
ok, msg = r.rollback("old_fmt.json", log=log)
check("返回 True", ok, msg)
d = dirs()
check("未产生 plugB.disabled.disabled", "plugB.disabled.disabled" not in d, str(d))
check("plugB.disabled 原样保留", "plugB.disabled" in d, str(d))
check("启用中的 plugA 不在旧快照 → 被禁用", "禁用新增: plugA" in msg, msg)
check("终态三个插件全禁用",
      d == ["plugA.disabled", "plugB.disabled", "plugNew.disabled"], str(d))

print("\n=== 6. 空实例（无 custom_nodes 目录）===")
CP2 = os.path.join(BASE, "空实例")
r2 = Rescue(CP2)
ts2 = r2.snapshot(log=log)
check("快照 0 插件不崩", "0 个插件" in logs[-1], logs[-1])
ok, msg = r2.rollback(ts2 + ".json", log=log)
check("回滚空快照返回 True", ok, msg)

print("\n=== 7. 中文实例名 ===")
CP3 = os.path.join(BASE, "测试实例")
os.makedirs(os.path.join(CP3, "custom_nodes", "plugX"), exist_ok=True)
r3 = Rescue(CP3)
ts3 = r3.snapshot(log=log)
check("中文实例独立快照目录",
      os.path.basename(r3.snap_dir).startswith("测试实例"),
      os.path.basename(r3.snap_dir))
check("中文快照文件已写", os.path.isfile(os.path.join(r3.snap_dir, ts3 + ".json")))
ok, msg = r3.rollback(ts3 + ".json", log=log)
check("中文实例回滚状态一致", "状态一致" in msg, msg)

print("\n=== 7b. 同名不同路径实例目录隔离 ===")
CP4 = os.path.join(BASE, "d1", "ComfyUI")
CP5 = os.path.join(BASE, "d2", "ComfyUI")
os.makedirs(CP4, exist_ok=True)
os.makedirs(CP5, exist_ok=True)
check("快照目录隔离", Rescue(CP4).snap_dir != Rescue(CP5).snap_dir,
      os.path.basename(Rescue(CP4).snap_dir) + " vs " + os.path.basename(Rescue(CP5).snap_dir))
check("备份目录隔离", EnvBackup(CP4, "py").backup_dir != EnvBackup(CP5, "py").backup_dir)

print("\n=== 8. 环境备份：创建（monkeypatch pip）===")
set_nodes(["plugA", "plugB.disabled"])
real_run = tools_mod.run


class _FakeR:
    def __init__(self, rc=0, out="numpy==1.26.0\nrequests==2.31.0\n", err=""):
        self.returncode = rc
        self.stdout = out
        self.stderr = err


calls = []


def fake_run(cmd, **kw):
    calls.append(list(cmd))
    return _FakeR()


tools_mod.run = fake_run
bk = EnvBackup(CP, os.path.join(BASE, "fake_python.exe"))
name = bk.create("测试", log=log)
check("返回备份名含备注", name.endswith("_测试"), name)
fdir = os.path.join(bk.backup_dir, name)
req = os.path.join(fdir, "requirements_freeze.txt")
check("freeze 文件已写", os.path.isfile(req), req)
check("freeze 内容正确",
      os.path.isfile(req) and open(req, encoding="utf-8").read().startswith("numpy==1.26.0"))
cn_path = os.path.join(fdir, "custom_nodes.json")
cn = json.load(open(cn_path, encoding="utf-8")) if os.path.isfile(cn_path) else []
check("插件清单含启停与禁用态",
      [(x["name"], x["enabled"]) for x in cn] == [("plugA", True), ("plugB", False)],
      str(cn))
check("调了 pip freeze", bool(calls) and calls[0][1:4] == ["-m", "pip", "freeze"],
      str(calls[0] if calls else None))

print("\n=== 9. 环境备份：还原 ===")
n0 = len(calls)
ok = bk.restore(name, log=log)
check("还原成功返回 True", ok is True)
check("走了 pip install -r",
      any("-r" in c and c[1:3] == ["-m", "pip"] for c in calls[n0:]),
      str(calls[-1][:8] if calls else None))
check("日志记还原成功", "还原成功" in logs[-1], logs[-1])
ok2 = bk.restore("not_exist", log=log)
check("不存在的备份返回 False", ok2 is False)
check("提示缺 freeze", "备份不存在或缺 freeze 文件" in logs[-1], logs[-1])
bare = "20200101_000000_bare"
os.makedirs(os.path.join(bk.backup_dir, bare), exist_ok=True)
ok3 = bk.restore(bare, log=log)
check("缺 freeze 文件返回 False", ok3 is False, logs[-1])


def fail_run(cmd, **kw):
    calls.append(list(cmd))
    return _FakeR(rc=1, out="", err="boom")


tools_mod.run = fail_run
ok4 = bk.restore(name, log=log)
check("pip 失败返回 False", ok4 is False)
check("日志记还原失败", "还原失败" in logs[-1], logs[-1])


def raise_run(cmd, **kw):
    raise OSError("pip 挂了")


tools_mod.run = raise_run
name2 = bk.create("异常", log=log)
check("创建时 pip 异常仍返回备份名", bool(name2), name2)
check("日志记 pip freeze 失败", any("pip freeze 失败" in m for m in logs),
      str(logs[-3:]))
check("该备份无 freeze 文件",
      not os.path.isfile(os.path.join(bk.backup_dir, name2, "requirements_freeze.txt")))
ok5 = bk.restore(name2, log=log)
check("无 freeze 的备份还原返回 False", ok5 is False, logs[-1])
tools_mod.run = real_run

print("\n=== 10. 备份列表倒序 ===")
lst = bk.list_backups()
check("至少 3 个备份", len(lst) >= 3, str(lst))
check("倒序排列", lst == sorted(lst, reverse=True), str(lst))

print("\n=== 11. UI 集成（offscreen）===")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt                    # noqa: E402
from PySide6.QtWidgets import QApplication      # noqa: E402

qapp = QApplication(sys.argv[:1])
from app.config import load_config               # noqa: E402
from app.ui.pages.env_page import EnvPage, PipListWorker, _RunTask  # noqa: E402


def pump(sec):
    t = time.time()
    while time.time() - t < sec:
        qapp.processEvents()
        time.sleep(0.02)


class StubWin:
    """EnvPage 只用 current_inst() 与 procs.is_running()"""

    def __init__(self):
        self.procs = type("P", (), {"is_running": staticmethod(lambda inst: False)})()

    def current_inst(self):
        return {"id": "inst_bs", "name": "BS", "comfyui_path": CP,
                "python_path": sys.executable, "port": 8398, "vram_mode": "自动",
                "extra_args": "", "auto_open_browser": False}


page = EnvPage(load_config(), StubWin())
check("EnvPage 构建成功", page is not None)

# 11.1 PipListWorker 构造（修复前 TypeError: QThread.__init__(dict)）
try:
    w = PipListWorker({"python_path": sys.executable})
    check("PipListWorker(dict) 可构造", True)
    w.deleteLater()
except TypeError as e:
    check("PipListWorker(dict) 可构造", False, str(e))

# 11.2 _RunTask 异常走 sig_err（修复前伪装成 truthy 返回值）
done, errs = [], []
t = _RunTask(lambda: 1 / 0)
t.sig_done.connect(done.append)
t.sig_err.connect(errs.append)
t.start()
pump(2.0)
check("异常进 sig_err", bool(errs) and "division" in errs[0], str(errs))
check("sig_done 未被误发", not done, str(done))
done2, errs2 = [], []
t2 = _RunTask(lambda: False)
t2.sig_done.connect(done2.append)
t2.sig_err.connect(errs2.append)
t2.start()
pump(2.0)
check("falsy 成功值原样进 sig_done", done2 == [False], str(done2))
check("成功路径无 sig_err", not errs2, str(errs2))

# 11.3 跨线程 _log（修复前直碰 QWidget）
page.log.clear()
threading.Thread(target=lambda: page._log("线程日志OK"), daemon=True).start()
t0 = time.time()
while time.time() - t0 < 3 and "线程日志OK" not in page.log.toPlainText():
    pump(0.05)
check("工作线程 _log 安全送达", "线程日志OK" in page.log.toPlainText())

# 11.4 快照按钮（v0.8.10 起走 _RunTask 后台线程）+ 列表刷新 + 选中校验
page._snapshot()
t0 = time.time()
while time.time() - t0 < 10 and not any(
        page.tb.item(i, 0) and page.tb.item(i, 0).text() == "快照"
        for i in range(page.tb.rowCount())):
    pump(0.05)
kinds = [page.tb.item(i, 0).text() for i in range(page.tb.rowCount())]
check("快照行已入表", "快照" in kinds, str(kinds))
check("备份行也在表", "备份" in kinds, str(kinds))
snap_row = next((i for i in range(page.tb.rowCount())
                 if page.tb.item(i, 0).text() == "快照"), -1)
page.tb.selectRow(snap_row)
check("选中快照行可取名", page._selected("快照") is not None, str(page._selected("快照")))
bak_row = next((i for i in range(page.tb.rowCount())
                if page.tb.item(i, 0).text() == "备份"), -1)
page.tb.selectRow(bak_row)
check("选中备份行可取名", page._selected("备份") is not None, str(page._selected("备份")))
check("类型不符返回 None", page._selected("快照") is None)

# 11.5 异步创建备份全链路（_RunTask + 工作线程日志 + 完成刷新）
tools_mod.run = fake_run
n_before = page.tb.rowCount()
page.ed_label.setText("UI异步")
page._create_backup()
t0 = time.time()
while time.time() - t0 < 5 and page.tb.rowCount() <= n_before:
    pump(0.05)
check("异步备份完成并刷新列表", page.tb.rowCount() > n_before,
      f"{n_before} -> {page.tb.rowCount()}")
check("工作线程备份日志已送达", "备份完成" in page.log.toPlainText())
tools_mod.run = real_run

# ==================== 12. 删除备份 / 快照（2026-12-05 新增） ====================
from app.ui.pages.env_page import _fmt_ts, _note_of   # noqa: E402

print("\n=== 12.1 数据层：EnvBackup.delete ===")
tools_mod.run = fake_run
del_bk = EnvBackup(CP, os.path.join(BASE, "fake_python.exe"))
n_keep = del_bk.create("deleteKeep", log=log)
n_del = del_bk.create("deleteMe", log=log)
before = len(del_bk.list_backups())
ok, msg = del_bk.delete(n_del, log=log)
check("删除备份返回 True", ok is True, str(msg))
check("成功时回传被删名称", msg == n_del, str(msg))
check("列表少一项", len(del_bk.list_backups()) == before - 1,
      f"{before} -> {len(del_bk.list_backups())}")
check("备份目录真的没了", not os.path.exists(os.path.join(del_bk.backup_dir, n_del)))
check("同实例另一份备份安然无恙", n_keep in del_bk.list_backups(), str(del_bk.list_backups()))
check("日志记「已删除备份」", any("已删除备份" in m for m in logs[-3:]), str(logs[-2:]))

print("\n=== 12.2 数据层：Rescue.delete ===")
del_rs = Rescue(CP)
s_del = del_rs.snapshot(log=log) + ".json"
s_keep = "20200101_000000_keep.json"
json.dump([{"name": "plugA", "enabled": True}],
          open(os.path.join(del_rs.snap_dir, s_keep), "w", encoding="utf-8"))
before = len(del_rs.list_snapshots())
ok, msg = del_rs.delete(s_del, log=log)
check("删除快照返回 True", ok is True, str(msg))
check("列表少一项", len(del_rs.list_snapshots()) == before - 1,
      f"{before} -> {len(del_rs.list_snapshots())}")
check("快照文件真的没了", not os.path.exists(os.path.join(del_rs.snap_dir, s_del)))
check("同实例另一份快照安然无恙", s_keep in del_rs.list_snapshots(),
      str(del_rs.list_snapshots()))
check("日志记「已删除快照」", any("已删除快照" in m for m in logs[-3:]), str(logs[-2:]))

print("\n=== 12.3 删不存在的目标：返回 False、不抛异常 ===")
ok, msg = del_bk.delete("no_such_backup", log=log)
check("备份不存在 → False", ok is False, str(msg))
check("提示目标不存在", msg == "目标不存在", str(msg))
ok, msg = del_rs.delete("no_such.json", log=log)
check("快照不存在 → False", ok is False, str(msg))
for weird in (None, ""):
    try:
        ok, msg = del_bk.delete(weird, log=log)
        check(f"空名 {weird!r} → False 不抛异常", ok is False, str(msg))
    except Exception as e:                      # noqa: BLE001
        check(f"空名 {weird!r} → False 不抛异常", False, f"抛异常 {e}")

print("\n=== 12.4 路径穿越 / 跨目录：一律拒绝，外部文件不动 ===")
evil_outside = os.path.join(BASE, "evil_target")
os.makedirs(evil_outside, exist_ok=True)
open(os.path.join(BASE, "evil.txt"), "w").write("keep")
sibling = os.path.join(os.path.dirname(del_bk.backup_dir), "sibling_keep")
os.makedirs(sibling, exist_ok=True)
bad_names = ["../evil.txt", "a/b", "..", ".", "", "..\\evil.txt",
             os.path.join(BASE, "evil_target")]
for bad in bad_names:
    for obj, tag in ((del_bk, "备份"), (del_rs, "快照")):
        try:
            ok, msg = obj.delete(bad, log=log)
        except Exception as e:                  # noqa: BLE001
            ok, msg = True, f"抛异常 {e}"
        check(f"{tag}拒绝非法名 {bad!r}", ok is False, str(msg))
check("根目录外文件未被删除", os.path.isfile(os.path.join(BASE, "evil.txt")))
check("外部目录未被删除", os.path.isdir(evil_outside))
check("兄弟目录未被删除", os.path.isdir(sibling))
# _safe_child 直测：兄弟前缀目录不算「直接子项」（startswith 会被骗）
from app.tools import _safe_child                 # noqa: E402
check("_safe_child 拒绝兄弟前缀目录",
      _safe_child(del_bk.backup_dir,
                  "..\\" + os.path.basename(del_bk.backup_dir) + "_evil") == "")
check("_safe_child 接受合法单段名",
      _safe_child(del_bk.backup_dir, n_keep) != "")

print("\n=== 12.5 rmtree：子目录里的文件一并删干净 ===")
n_deep = del_bk.create("deep", log=log)
d_deep = os.path.join(del_bk.backup_dir, n_deep)
os.makedirs(os.path.join(d_deep, "sub", "deeper"), exist_ok=True)
open(os.path.join(d_deep, "sub", "deeper", "f.txt"), "w").write("x" * 4096)
check("size_of 递归统计子目录", del_bk.size_of(n_deep) >= 4096,
      str(del_bk.size_of(n_deep)))
s_one = del_rs.snapshot(log=log) + ".json"
check("快照 size_of > 0", del_rs.size_of(s_one) > 0, str(del_rs.size_of(s_one)))
ok, _msg = del_bk.delete(n_deep, log=log)
check("含子文件的目录已彻底删除", ok and not os.path.exists(d_deep))
check("删除后 size_of 归零", del_bk.size_of(n_deep) == 0)
check("size_of 非法名返回 0", del_bk.size_of("../x") == 0 and del_rs.size_of("..") == 0)

print("\n=== 12.6 实例隔离：删 A 的不影响 B ===")
bkA = EnvBackup(CP, "py")
bkB = EnvBackup(os.path.join(BASE, "other", "ComfyUI"), "py")
check("两实例备份目录不同", bkA.backup_dir != bkB.backup_dir,
      os.path.basename(bkA.backup_dir) + " vs " + os.path.basename(bkB.backup_dir))
nB = bkB.create("b_keep", log=log)
nA = bkA.create("a_del", log=log)
ok, _msg = bkA.delete(nA, log=log)
check("删 A 的备份成功", ok is True)
check("B 的备份完好", nB in bkB.list_backups()
      and os.path.isdir(os.path.join(bkB.backup_dir, nB)), str(bkB.list_backups()))
check("A 列表里看不到 B 的东西", nB not in bkA.list_backups(), str(bkA.list_backups()))
tools_mod.run = real_run

print("\n=== 12.7 UI：未选中 → 三个操作按钮全部 disabled ===")
page.show()
pump(0.2)
page.tb.clearSelection()
page.tb.setCurrentCell(-1, -1)
pump(0.1)
check("未选中 → 还原禁用", not page.b_restore.isEnabled())
check("未选中 → 回滚禁用", not page.b_rb.isEnabled())
check("未选中 → 删除禁用", not page.b_delete.isEnabled())

print("\n=== 12.8 UI：按选中行类型启用按钮 ===")


def row_of(kind):
    return next((i for i in range(page.tb.rowCount())
                 if page.tb.item(i, 0).text() == kind), -1)


bak_row2 = row_of("备份")
snap_row2 = row_of("快照")
page.tb.selectRow(bak_row2)
pump(0.15)
check("选中备份 → 还原可用", page.b_restore.isEnabled())
check("选中备份 → 回滚禁用", not page.b_rb.isEnabled())
check("选中备份 → 删除可用", page.b_delete.isEnabled())
page.tb.selectRow(snap_row2)
pump(0.15)
check("选中快照 → 回滚可用", page.b_rb.isEnabled())
check("选中快照 → 还原禁用", not page.b_restore.isEnabled())
check("选中快照 → 删除可用", page.b_delete.isEnabled())

print("\n=== 12.9 时间/备注格式化（异常输入不崩）===")
check("时间戳 → 友好时间",
      _fmt_ts("20261108_161529") == "2026-11-08 16:15:29", _fmt_ts("20261108_161529"))
check("带备注的时间戳也能解析",
      _fmt_ts("20261108_161529_装完 Impact Pack") == "2026-11-08 16:15:29",
      _fmt_ts("20261108_161529_装完 Impact Pack"))
check("快照文件名（.json 后缀）",
      _fmt_ts("20261108_161529.json") == "2026-11-08 16:15:29",
      _fmt_ts("20261108_161529.json"))
check("非法时间原样返回", _fmt_ts("old_list.json") == "old_list.json")
check("越界日期原样返回", _fmt_ts("20261399_999999") == "20261399_999999")
check("空名不崩", _fmt_ts("") == "" and _fmt_ts(None) == "")
check("备注取时间戳之后的部分",
      _note_of("20261108_161529_装完 Impact Pack") == "装完 Impact Pack",
      _note_of("20261108_161529_装完 Impact Pack"))
check("无备注 → —",
      _note_of("20261108_161529") == "—" and _note_of("20261108_161529.json") == "—",
      _note_of("20261108_161529"))

print("\n=== 12.10 空态提示：0 条可见 / 有内容隐藏 ===")


class StubWinEmpty(StubWin):
    """指向一个还没有任何备份/快照的实例（路径必须是全文件里没用过的，
    否则 6. 那节给 BASE\\空实例 建的快照会跑到这里来）"""

    def current_inst(self):
        inst = dict(super().current_inst())
        inst["comfyui_path"] = os.path.join(BASE, "空态实例_ui")
        inst["id"] = "inst_empty"
        return inst


old_win = page.mainwin
page.mainwin = StubWinEmpty()
page._refresh_snapshots()
pump(0.15)
check("0 条时表格为空", page.tb.rowCount() == 0, str(page.tb.rowCount()))
check("0 条时空态提示可见", not page.lb_empty.isHidden())
page.mainwin = old_win
page._refresh_snapshots()
pump(0.15)
check("有内容时空态提示隐藏", page.tb.rowCount() > 0 and page.lb_empty.isHidden(),
      f"rows={page.tb.rowCount()} hidden={page.lb_empty.isHidden()}")

print("\n=== 12.11 UI：删除全链路（确认框 monkeypatch，不真弹）===")
page._confirm_delete = lambda kind, when, size: False      # 先测「取消」
tools_mod.run = fake_run
before_n = page.tb.rowCount()
page.ed_label.setText("要删的")
page._create_backup()
t0 = time.time()
while time.time() - t0 < 5 and page.tb.rowCount() <= before_n:
    pump(0.05)
check("待删备份已入表", page.tb.rowCount() == before_n + 1, str(page.tb.rowCount()))
del_row = next((i for i in range(page.tb.rowCount())
                if page.tb.item(i, 2).text() == "要删的"), -1)
check("按备注能定位到行", del_row >= 0, str(del_row))
del_name = page.tb.item(del_row, 1).data(Qt.UserRole)
del_dir = os.path.join(EnvBackup(CP, "py").backup_dir, del_name)
check("原始名称存在 UserRole", bool(del_name) and del_name.endswith("_要删的"),
      str(del_name))
page.tb.selectRow(del_row)
pump(0.1)
page._delete_snapshot()
pump(0.2)
check("点「取消」不删除", page.tb.rowCount() == before_n + 1
      and os.path.isdir(del_dir), str(page.tb.rowCount()))
page._confirm_delete = lambda kind, when, size: True       # 再测「删除」
page.tb.selectRow(del_row)
pump(0.1)
log_mark = page.log.toPlainText()
page._delete_snapshot()
pump(0.3)
check("确认后行消失", page.tb.rowCount() == before_n, str(page.tb.rowCount()))
check("确认后目录被删", not os.path.exists(del_dir), del_dir)
check("日志记删除", "已删除备份" in page.log.toPlainText()[len(log_mark):])
check("删除后按钮回到禁用", not page.b_delete.isEnabled())
tools_mod.run = real_run
del page._confirm_delete

# ==================== 13. 显示层：i18n 残留 + 大小/备注格式（2026-12-05 QA 验收）====================
from app.i18n import set_lang, T                        # noqa: E402
import app.ui.pages.env_page as env_page                 # noqa: E402
from app.ui.pages.env_page import (_fmt_size, _kv, _render_meta)  # noqa: E402

print("\n=== 13.1 _fmt_size：<1024 字节显示 B（不再写 0 KB）===")
check("0 字节 → 0 B", _fmt_size(0) == "0 B", _fmt_size(0))
check("502 字节 → 502 B（曾显示 0 KB）", _fmt_size(502) == "502 B", _fmt_size(502))
check("1023 字节 → 1023 B", _fmt_size(1023) == "1023 B", _fmt_size(1023))
check("1024 字节 → 1 KB", _fmt_size(1024) == "1 KB", _fmt_size(1024))
check("3.4MB 仍走 MB", _fmt_size(int(3.4 * 1024 ** 2)) == "3.4 MB",
      _fmt_size(int(3.4 * 1024 ** 2)))
check("GB 档不变", _fmt_size(2 * 1024 ** 3) == "2.00 GB", _fmt_size(2 * 1024 ** 3))
check("None/负数不崩", _fmt_size(None) == "0 B" and _fmt_size(-5) == "0 B",
      f"{_fmt_size(None)}/{_fmt_size(-5)}")

print("\n=== 13.2 _note_of：备注里的 .json 不被吃掉 ===")
check("纯时间戳快照名 → 无备注",
      _note_of("20261108_161529.json") == "—", _note_of("20261108_161529.json"))
check("备注自身带 .json 要保留",
      _note_of("20261205_231411_v1.json") == "v1.json",
      _note_of("20261205_231411_v1.json"))
check("普通备注不受影响",
      _note_of("20261205_231411_装完 Impact Pack") == "装完 Impact Pack",
      _note_of("20261205_231411_装完 Impact Pack"))
check("无时间戳的手工文件仍剥后缀",
      _note_of("old_list.json") == "old_list", _note_of("old_list.json"))

print("\n=== 13.3 英文模式：类型列/确认框/详情标题不露中文 ===")
set_lang("en")
try:
    check("_kv 英文用半角冒号 + 英文标签",
          _kv("备份", "2026-12-05 23:14:11") == "Backup: 2026-12-05 23:14:11",
          _kv("备份", "2026-12-05 23:14:11"))
    check("大小标签也是英文", _kv("大小", "502 B") == "Size: 502 B", _kv("大小", "502 B"))
    check("删除失败文案英文拼装",
          T("删除失败：") + T("目标不存在") == "Delete failed: Target not found",
          T("删除失败：") + T("目标不存在"))
    check("英文详情标题不含「备份」",
          "备份" not in _render_meta("备份", "2026_x", None)
          and "Backup" in _render_meta("备份", "2026_x", None),
          _render_meta("备份", "2026_x", None)[:60])
    # 列表填充：显示文本走 T()，UserRole 仍存中文（_row_info 的比较逻辑不变）
    page._refresh_snapshots()
    pump(0.1)
    texts = [page.tb.item(i, 0).text() for i in range(page.tb.rowCount())]
    roles = [page.tb.item(i, 0).data(Qt.UserRole) for i in range(page.tb.rowCount())]
    check("英文模式类型列显示英文",
          bool(texts) and all(t in ("Backup", "Snapshot") for t in texts), str(texts))
    check("UserRole 仍存中文（逻辑不受语言影响）",
          set(roles) <= {"备份", "快照"} and bool(roles), str(roles))
    page.tb.selectRow(0)
    pump(0.1)
    kind0, name0 = page._row_info(0)
    check("英文模式下仍能取到中文 kind + 名称", kind0 in ("备份", "快照") and bool(name0),
          f"kind={kind0} name={name0}")
finally:
    set_lang("zh")
page._refresh_snapshots()          # 恢复中文列表：后面收尾按中文口径断言
pump(0.1)
check("切回中文后类型列恢复",
      all(page.tb.item(i, 0).text() in ("备份", "快照")
          for i in range(page.tb.rowCount())),
      str([page.tb.item(i, 0).text() for i in range(page.tb.rowCount())]))

print("\n=== 13.4 删除失败提示只有一层前缀 ===")
warns = []
_real_warning = env_page.QMessageBox.warning
env_page.QMessageBox.warning = staticmethod(
    lambda parent, title, text="", *a, **k: warns.append(text))
page._confirm_delete = lambda kind, when, size: True
try:
    page.tb.selectRow(0)
    pump(0.1)
    _k, _n = page._row_info(0)
    # 先在磁盘上把目标删掉，模拟「列表刷新前别人已经删了」→ delete() 返回目标不存在
    _target = (os.path.join(EnvBackup(CP, "py").backup_dir, _n) if _k == "备份"
               else os.path.join(Rescue(CP).snap_dir, _n))
    if os.path.isdir(_target):
        shutil.rmtree(_target, ignore_errors=True)
    elif os.path.isfile(_target):
        os.remove(_target)
    page._delete_snapshot()
    pump(0.2)
    check("删已被外部删掉的行 → 弹失败提示", bool(warns), str(warns))
    check("提示只有一层「删除失败」前缀（曾出现双前缀）",
          bool(warns) and warns[-1].count("删除失败") == 1, str(warns[-1:]))
    check("外部已删的行在列表里消失", _n not in
          [_n2 for _i in range(page.tb.rowCount())
           for _n2 in [page.tb.item(_i, 1).data(Qt.UserRole)]], str(_n))
finally:
    env_page.QMessageBox.warning = _real_warning
    del page._confirm_delete
    page._refresh_snapshots()
    pump(0.1)

print("\n=== 13.5 详情面板正文英文模式零 CJK（QTextBrowser 不在 i18n 扫描范围，必须自己测）===")
import re as _re                                       # noqa: E402

_CJK = _re.compile("[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")
set_lang("en")
try:
    legacy_html = _render_meta("备份", "20200101_000000_legacy", None)
    check("旧条目整句已英文化",
          "Legacy entry" in legacy_html and not _CJK.search(legacy_html),
          legacy_html[:80])
    page._refresh_snapshots()
    pump(0.15)
    leak = []
    for i in range(page.tb.rowCount()):
        page.tb.selectRow(i)
        pump(0.08)
        lines = page.detail.toPlainText().splitlines()
        # 第 1 行是标题，含用户原始备份名（CJK 合法，排障要原名）：不参与断言
        leak += [ln for ln in lines[1:] if _CJK.search(ln)]
    check("所有条目的详情正文零 CJK", not leak, str(leak[:3]))
    page.tb.selectRow(0)
    pump(0.1)
    txt = page.detail.toPlainText()
    check("详情正文是英文标签",
          "Event" in txt and "Kernel version" in txt, txt[:80])
    check("标题保留原始名称（排障用）",
          any(_CJK.search(ln) or "2020" in ln or "2026" in ln
              for ln in txt.splitlines()[:1]), txt.splitlines()[:1])
finally:
    set_lang("zh")
    page._refresh_snapshots()
    pump(0.15)
check("中文模式详情仍是中文（未被反转表打乱）",
      "内核版本" in _render_meta("备份", "x", {"kernel": "0.1"})
      and "Event" not in _render_meta("备份", "x", {"kernel": "0.1"}),
      _render_meta("备份", "x", {"kernel": "0.1"})[:60])

print("\n=== 13.6 详情面板空态：文案只有一份（placeholder），且随语言切换 ===")
from app.i18n import apply_language                      # noqa: E402
page.tb.clearSelection()
page.tb.setCurrentCell(-1, -1)
pump(0.15)
check("无选中时详情文档为空（空态交给 placeholder 兜底）",
      page.detail.toPlainText() == "", page.detail.toPlainText()[:40])
check("中文 placeholder 是中文",
      "选中上方条目" in page.detail.placeholderText(),
      page.detail.placeholderText())
apply_language(page, "en")          # 中文构建的页面切英文：走 i18n 框架白名单
pump(0.15)
check("切英文后详情占位符零 CJK",
      not _CJK.search(page.detail.placeholderText()),
      page.detail.placeholderText())
apply_language(page, "zh")
pump(0.15)
check("切回中文占位符恢复中文",
      "选中上方条目" in page.detail.placeholderText(),
      page.detail.placeholderText())

# 收尾：等待线程退出，避免 QThread destroyed while running
t = t2 = None
pump(0.3)

print("\n" + "=" * 46)
bad = [n for n, ok, _ in res if not ok]
print(f"结果: {len(res) - len(bad)}/{len(res)} 通过")
for n in bad:
    print("  ❌", n)
sys.exit(1 if bad else 0)
