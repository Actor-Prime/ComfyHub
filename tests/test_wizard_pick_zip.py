# -*- coding: utf-8 -*-
"""向导「选择本地压缩包…」用例（2026-12-07 客户「几个源都无法使用」现场）

背景：客户的网络到 GitHub 与所有加速镜像都不通，向导第 2 步永远下不来 13MB 的
源码 zip。软件再快也变不出网络，所以必须给一个**不需要改网络**的出路：让他在别的
设备上下好 zip，用本机文件选择器指过来。

这一条守三件事：
  A. 按钮只在第 2 步（源码下载）出现，别的步骤不露（避免误导成万能按钮）
  B. 选中 zip 后确实把它放到 `<target_dir>_src.zip`，且非 zip 会被拒
  C. 放好之后立刻重跑本步（install 入口看到合格 zip 会跳过联网下载）

用法：cd F:/ComfyHub && .venv_build/Scripts/python tests/test_wizard_pick_zip.py
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("  [PASS] " if cond else "  [FAIL] ") + name +
          ("" if cond else "   ← " + str(detail)[:160]))


def main():
    app = QApplication.instance() or QApplication([])
    from app import i18n
    i18n.set_lang("zh")
    from app.ui.setup_wizard import _LogPage

    td = tempfile.mkdtemp(prefix="wizpick_")
    good = os.path.join(td, "ComfyUI-master.zip")
    # 造一个**真** zip（GitHub 那种带一层根目录的结构），否则解压那步测不到
    import zipfile
    with zipfile.ZipFile(good, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("ComfyUI-master/main.py", "print('hi')\n")
        z.writestr("ComfyUI-master/comfy/__init__.py", "")
        # 真源码包 13MB，install 入口按「≥1MB 且 PK 头」判合格，所以这里塞够体积
        # （随机字节压不动，保证压缩后仍 >1MB）
        z.writestr("ComfyUI-master/models/put_models_here.txt", os.urandom(2 * 1048576))
    bad = os.path.join(td, "not_a_zip.zip")
    with open(bad, "wb") as f:
        f.write(b"<html>login</html>")                   # 镜像返回的登录页

    p = _LogPage()
    p.show()
    p.state = {"target_dir": os.path.join(td, "inst", "ComfyUI"), "total": 4}

    # ---------- A. 显隐 ----------
    p.cur = 1
    p.worker = None
    p._sync_pick()
    check("A1 第 2 步（源码下载）露出「选择本地压缩包」", p.b_pick.isVisible())
    check("A2 按钮文案可读", "本地压缩包" in p.b_pick.text(), p.b_pick.text())
    p.cur = 0
    p._sync_pick()
    check("A3 其他步骤不露出（第 1 步）", not p.b_pick.isVisible())
    p.cur = 2
    p._sync_pick()
    check("A4 其他步骤不露出（第 3 步）", not p.b_pick.isVisible())

    # ---------- B. 选非 zip 必须拒绝 ----------
    p.cur = 1
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (bad, ""))
    warned = {}
    QMessageBox.warning = staticmethod(
        lambda *a, **k: warned.setdefault("n", 0) or 1)
    p._on_pick_zip()
    check("B1 非 zip（登录页 HTML）被拒绝", bool(warned))
    check("B2 被拒绝时没有往安装位写文件",
          not os.path.isfile(p.state["target_dir"] + "_src.zip"))

    # ---------- C. 选合格 zip → 就位 + 立刻重跑 ----------
    QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: (good, ""))
    acted = []
    p._on_act = lambda: acted.append(1)
    p._on_pick_zip()
    zpath = p.state["target_dir"] + "_src.zip"
    check("C1 zip 已复制到 <安装目录>_src.zip", os.path.isfile(zpath))
    check("C2 复制后字节数与源一致",
          os.path.getsize(zpath) == os.path.getsize(good),
          (os.path.getsize(zpath) if os.path.isfile(zpath) else -1))
    check("C3 内容以 PK 开头（install 入口按这个判合格）",
          open(zpath, "rb").read(2) == b"PK")
    check("C4 选完自动重跑本步（不需要用户再点安装）", len(acted) == 1)
    check("C5 日志说明了去向（路径可见）",
          "已就位" in p.log.toPlainText() and zpath in p.log.toPlainText(),
          p.log.toPlainText()[:140])

    # ---------- D. 装库入口真会吃这个包（不再联网） ----------
    from app import bootstrap
    calls = []
    orig = bootstrap.download_multi
    bootstrap.download_multi = lambda *a, **k: calls.append("download")
    try:
        dest = os.path.join(td, "inst", "ComfyUI")
        logs = []
        out = bootstrap.install_comfyui_source(dest, log=logs.append)
        check("D1 有合格 zip 时完全不走网络下载", not calls)
        check("D2 解压出 main.py（strip_root 去掉外层目录）",
              os.path.isfile(os.path.join(out, "main.py")), out)
        check("D3 日志写明「跳过下载」",
              any("跳过下载" in l for l in logs), str(logs)[:160])
    finally:
        bootstrap.download_multi = orig

    bad_n = [r for r in RESULTS if not r[1]]
    print("结果：%d/%d 通过" % (len(RESULTS) - len(bad_n), len(RESULTS)))
    return 0 if not bad_n else 1


if __name__ == "__main__":
    sys.exit(main())
