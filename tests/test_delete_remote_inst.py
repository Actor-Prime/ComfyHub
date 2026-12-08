# -*- coding: utf-8 -*-
"""删除实例的三态回归（2026-12-08）

客户现场：远程实例点「彻底删除」→ 弹「目录不存在」→ 怎么点都删不掉。
根因：删除流程只有「本地目录」一种形态，远程实例没有本地目录，路径校验
一失败就 return，用户被钉死在弹窗里。同一个死路还有第二种触发：本地实例的
目录被手动删/移走了。

修法：按「有没有本地文件可删」分三态
  · 远程实例        → 只给「移出管理」
  · 本地但目录丢失  → 只给「移出管理」（并说明没有文件可删）
  · 本地且目录存在  → 保留「仅移出管理 / 彻底删除 / 取消」

用法：.venv_build/Scripts/python.exe tests/test_delete_remote_inst.py
"""
import os
import shutil
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QMessageBox

app = QApplication([])

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}"
          + (f"  [{detail}]" if detail and not cond else ""))


def pump(sec=0.15):
    t0 = time.time()
    while time.time() - t0 < sec:
        app.processEvents()
        time.sleep(0.02)


class FakeProcs:
    def is_running(self, inst):
        return False

    def is_own(self, inst):
        return False

    def running_pids(self):
        return set()

    def get(self, inst):
        raise RuntimeError("远程实例不该走到进程对象")   # 故意炸，验证被 try 吞掉


class FakeMain:
    def __init__(self, cfg):
        self.cfg = cfg
        self.procs = FakeProcs()
        self.cur = (cfg.get("instances") or [None])[0]

    def current_inst(self):
        return self.cur

    def _sync_instances(self):
        pass


class BoxSpy:
    """拦 QMessageBox.exec：记录按钮文案，并「点」指定文案的按钮"""

    def __init__(self):
        self.texts = []
        self.body = ""
        self.pick = ""
        self.clicked = None
        self._orig_exec = QMessageBox.exec
        self._orig_clicked = QMessageBox.clickedButton

    def __enter__(self):
        spy = self

        def fake_exec(box):
            spy.texts = [b.text() for b in box.buttons()]
            spy.body = box.text()
            for b in box.buttons():
                if b.text() == spy.pick:
                    spy.clicked = b
                    break
            return 0

        QMessageBox.exec = fake_exec
        QMessageBox.clickedButton = lambda box: spy.clicked
        return self

    def __exit__(self, *a):
        QMessageBox.exec = self._orig_exec
        QMessageBox.clickedButton = self._orig_clicked


def main():
    from app import config as ACFG
    from app.ui.pages import comfyui_page as CP

    root = tempfile.mkdtemp(prefix="ch_del_")
    real_dir = os.path.join(root, "ComfyUI")
    os.makedirs(os.path.join(real_dir, "models"), exist_ok=True)

    ACFG.save_config = lambda c: None
    CP.save_config = ACFG.save_config
    QMessageBox.information = staticmethod(lambda *a, **k: QMessageBox.Ok)
    QMessageBox.warning = staticmethod(lambda *a, **k: QMessageBox.Ok)
    QMessageBox.critical = staticmethod(lambda *a, **k: QMessageBox.Ok)

    inst_remote = {"id": "ir", "name": "远程", "kind": "remote",
                   "base_url": "http://1.2.3.4:8188",
                   "comfyui_path": r"C:\Users\x\AppData\Roaming\ComfyHub\does_not_exist\ComfyUI"}
    inst_gone = {"id": "ig", "name": "目录没了",
                 "comfyui_path": os.path.join(root, "never_existed")}
    inst_ok = {"id": "io", "name": "正常实例", "comfyui_path": real_dir}

    cfg = {"instances": [inst_remote, inst_gone, inst_ok], "settings": {}}
    fake = FakeMain(cfg)
    page = CP.ComfyuiPage(cfg, fake)
    page.show()
    pump(0.2)
    # 隧道/注册表/SSH 与本次改动无关，且会碰真实环境
    page._drop_remote_resources = lambda inst: None

    def pick(inst, text):
        """把当前实例切到 inst，点删除并选 text，返回 (按钮文案, 弹窗正文)"""
        fake.cur = inst
        # 防回归：必须确认页面真的拿到这个实例，而不是靠列表顺序碰巧对上
        assert page._current_inst() is inst, "页面当前实例不是目标实例"
        with BoxSpy() as spy:
            spy.pick = text
            page._delete()
        pump(0.1)
        return spy.texts, spy.body

    # ---------- 1. 远程实例 ----------
    texts, body = pick(inst_remote, "移出管理")
    check("1a 远程实例不给「彻底删除」",
          "彻底删除（含磁盘文件）" not in texts, texts)
    check("1b 远程实例只有「移出管理 / 取消」",
          sorted(texts) == sorted(["移出管理", "取消"]), texts)
    check("1c 弹窗说明是远程、没有本地文件",
          "远程连接" in body and "没有它的文件" in body, body[:120])
    check("1d 弹窗带上远端地址",
          "http://1.2.3.4:8188" in body, body[:160])
    check("1e 点「移出管理」后实例被移除",
          inst_remote not in cfg["instances"], cfg["instances"])

    # ---------- 2. 本地实例但目录不存在 ----------
    texts, body = pick(inst_gone, "移出管理")
    check("2a 目录丢失时不给「彻底删除」",
          "彻底删除（含磁盘文件）" not in texts, texts)
    check("2b 目录丢失时只有「移出管理 / 取消」",
          sorted(texts) == sorted(["移出管理", "取消"]), texts)
    check("2c 弹窗说明目录已不存在",
          "该目录已不存在" in body, body[:120])
    check("2d 点「移出管理」后实例被移除",
          inst_gone not in cfg["instances"], cfg["instances"])

    # ---------- 3. 本地实例目录正常 ----------
    texts, body = pick(inst_ok, "取消")
    check("3a 目录正常时三个按钮都在",
          sorted(texts) == sorted(["仅移出管理", "彻底删除（含磁盘文件）", "取消"]),
          texts)
    check("3b 目录正常时正文带根目录",
          real_dir in body, body[:160])
    check("3c 点「取消」后实例保留",
          inst_ok in cfg["instances"], cfg["instances"])

    # ---------- 4. _delete_files 兜底：路径不存在也不许死路 ----------
    cfg2 = {"instances": [dict(inst_gone)], "settings": {}}
    fake2 = FakeMain(cfg2)
    page2 = CP.ComfyuiPage(cfg2, fake2)
    page2.show()
    pump(0.2)
    page2._drop_remote_resources = lambda inst: None
    page2._delete_files(cfg2["instances"][0])
    pump(0.1)
    check("4 直接调 _delete_files 也会移出管理（不再弹错误就 return）",
          len(cfg2["instances"]) == 0, cfg2["instances"])

    # ---------- 5. 进程对象抛异常也不影响移出管理 ----------
    inst_x = {"id": "ix", "name": "进程炸了", "kind": "remote",
              "base_url": "http://h:1", "comfyui_path": ""}
    cfg3 = {"instances": [inst_x], "settings": {}}
    fake3 = FakeMain(cfg3)
    page3 = CP.ComfyuiPage(cfg3, fake3)
    page3.show()
    pump(0.2)
    page3._drop_remote_resources = lambda inst: None
    fake3.cur = inst_x
    with BoxSpy() as spy:
        spy.pick = "移出管理"
        page3._delete()
    pump(0.1)
    check("5 procs.get() 抛异常仍能移出管理（被 try 吞掉）",
          inst_x not in cfg3["instances"], cfg3["instances"])

    shutil.rmtree(root, ignore_errors=True)
    ok = sum(1 for _n, c, _d in RESULTS if c)
    print(f"\n结果：{ok}/{len(RESULTS)} 通过")
    return 0 if ok == len(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
