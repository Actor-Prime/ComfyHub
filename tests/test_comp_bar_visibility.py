# -*- coding: utf-8 -*-
"""选装组件包默认隐藏回归（2026-12-03 客户反馈「刚装就跳出 28.2GB 下载卡」）

背景：0.8.45 客户装完打开「模型库」，页面顶部常驻一张
`MiniMax H3 · W4A8 低显存文生视频 [待下载] 0/5 · 还需 28.2 GB [一键下载]`
大卡片，用户以为软件有问题 / 被塞了广告。该包是 2026-11-15 加的选装组件包
（app/component_packs.py 的 PACKS，共 5 个文件 ≈28.2GB，普通出图完全不需要）。

改法（不动下载逻辑、不删功能）：
  · 模型库标题行加一个低调的「选装组件」chip（默认不勾）→ 本次会话临时显隐
  · 设置页加持久开关 show_comp_packs（默认关）→ 下次打开模型库生效
  · 隐藏时 refresh() 直接返回：不去扫模型目录（「刷新」不再白卡）

覆盖：
  1. 老配置（无 show_comp_packs）→ 默认隐藏、按钮未勾
  2. 点按钮 → 显示且勾上；再点 → 隐藏
  3. 配置 show_comp_packs=True → 构造后即显示、按钮已勾
  4. 隐藏时 refresh_stats() 不触发 component_packs.state（不扫盘）
  5. 设置页：_collect_settings() 含 show_comp_packs(bool)，勾选后为 True
  6. config 自愈：非 bool 值归一
  7. QA 复查 R1/R3：字符串 "false" 不能当 True；comp_bar 构造即带 parent（不是顶层窗）
  8. QA 复查 R2：设置页保存后**立即**同步模型库标题行按钮（不用重启）
  9. QA 复查 R1 判别性护栏：构造返回那一刻就不是顶层窗口（spy 取样；事后直查无效，
     见 [9] 段注释 —— QA2 变异实测：去掉 parent 参数后 [7c]/[7d] 仍全绿）

用法：
  APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen \
    .venv_build/Scripts/python.exe tests/test_comp_bar_visibility.py
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

PASS = 0
FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}  {detail}")


class FakeMain:
    """最小主窗替身：ModelsPage / SettingsPage 只用到 current_inst()"""

    def __init__(self, root: str):
        self.root = root

    def current_inst(self):
        return {"name": "测试实例", "comfyui_path": self.root}

    # 设置页保存后会做主题刷新，测试不点保存，这里留个空实现防意外
    def apply_theme(self, *_a, **_k):
        return None


def _ui_dir():
    """ui_state 落盘隔离（同 tests/test_models_page.py 的做法）"""
    d = tempfile.mkdtemp(prefix="ch_compbar_ui_")
    from app import ui_state
    ui_state.data_root = lambda: d
    ui_state._ready = False
    ui_state.set_value("model_scope", "local")
    ui_state.set_value("model_source", "all")
    return d


def main():
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv[:1])
    from app import component_packs as cp
    from app.ui.pages.models_page import ModelsPage
    from app.ui.pages.settings_page import SettingsPage

    root = tempfile.mkdtemp(prefix="ch_compbar_")
    ui_dir = _ui_dir()
    for sub in ("checkpoints", "loras"):
        os.makedirs(os.path.join(root, "models", sub), exist_ok=True)
    open(os.path.join(root, "models", "checkpoints", "sdxl.safetensors"),
         "wb").write(b"0")

    # ---------- 1. 默认关（老配置里压根没有 show_comp_packs 这个键）
    print("\n[1] 老配置（无 show_comp_packs）→ 默认隐藏")
    cfg1 = {"settings": {}}
    page = ModelsPage(cfg1, FakeMain(root))
    page.show()
    for _ in range(20):
        app.processEvents()
    check("1a comp_bar 不可见", page.comp_bar.isVisible() is False,
          f"visible={page.comp_bar.isVisible()}")
    check("1b 标题行按钮未勾选", page.b_comp.isChecked() is False,
          str(page.b_comp.isChecked()))
    check("1c 按钮文案=选装组件", page.b_comp.text() == "选装组件",
          page.b_comp.text())
    check("1d 按钮高度 24（chip 尺寸）", page.b_comp.height() == 24,
          str(page.b_comp.height()))

    # ---------- 2. 点按钮临时显隐（不落盘）
    print("\n[2] 点标题行按钮 → 临时显隐")
    page.b_comp.click()
    for _ in range(10):
        app.processEvents()
    check("2a 点一次 → comp_bar 可见", page.comp_bar.isVisible() is True,
          f"visible={page.comp_bar.isVisible()}")
    check("2b 点一次 → 按钮已勾选", page.b_comp.isChecked() is True)
    check("2c 没写到配置里（临时看一眼不改用户设置）",
          bool(cfg1["settings"].get("show_comp_packs", False)) is False,
          str(cfg1["settings"].get("show_comp_packs")))
    page.b_comp.click()
    for _ in range(10):
        app.processEvents()
    check("2d 再点一次 → comp_bar 不可见", page.comp_bar.isVisible() is False,
          f"visible={page.comp_bar.isVisible()}")
    check("2e 再点一次 → 按钮未勾选", page.b_comp.isChecked() is False)

    # ---------- 4. 隐藏时刷新不扫盘（放在页面还活着的时候测，省一次构造）
    print("\n[4] 隐藏时 refresh_stats() 不触发 component_packs.state")
    calls = {"n": 0}
    real_state = cp.state

    def counting_state(*a, **k):
        calls["n"] += 1
        return real_state(*a, **k)

    cp.state = counting_state
    try:
        page.b_comp.setChecked(False)
        for _ in range(5):
            app.processEvents()
        calls["n"] = 0
        page.refresh_stats()
        for _ in range(5):
            app.processEvents()
        check("4a 隐藏状态 refresh_stats → 0 次 state", calls["n"] == 0,
              f"calls={calls['n']}")
        page.b_comp.setChecked(True)          # 打开后再刷，必须真去扫（对照）
        for _ in range(5):
            app.processEvents()
        calls["n"] = 0
        page.refresh_stats()
        for _ in range(5):
            app.processEvents()
        check("4b 显示状态 refresh_stats → 有调用 state", calls["n"] > 0,
              f"calls={calls['n']}")
    finally:
        cp.state = real_state
    page.close()

    # ---------- 3. 配置 True → 构造后即显示
    print("\n[3] 配置 show_comp_packs=True → 默认显示")
    cfg3 = {"settings": {"show_comp_packs": True}}
    page3 = ModelsPage(cfg3, FakeMain(root))
    page3.show()
    for _ in range(20):
        app.processEvents()
    check("3a comp_bar 可见", page3.comp_bar.isVisible() is True,
          f"visible={page3.comp_bar.isVisible()}")
    check("3b 按钮已勾选", page3.b_comp.isChecked() is True)
    page3.close()

    # ---------- 5. 设置页开关
    print("\n[5] 设置页 show_comp_packs 收集")
    cfg5 = {"settings": {}}
    sp = SettingsPage(cfg5, FakeMain(root))
    got = sp._collect_settings()
    check("5a _collect_settings 含 show_comp_packs 键", "show_comp_packs" in got,
          str(sorted(got.keys()))[:120])
    check("5b 默认值为 False 且是 bool",
          got.get("show_comp_packs") is False, repr(got.get("show_comp_packs")))
    sp.ck_comp_bar.setChecked(True)
    got2 = sp._collect_settings()
    check("5c 勾选后收集为 True 且是 bool",
          got2.get("show_comp_packs") is True, repr(got2.get("show_comp_packs")))
    check("5d 保存确认框有中文标签",
          sp._SAVE_LABELS.get("show_comp_packs") == "模型库选装组件包",
          str(sp._SAVE_LABELS.get("show_comp_packs")))
    sp.close()

    # ---------- 6. config 自愈：非 bool 值归一（手改配置 "false" 不能变 True）
    print("\n[6] config 自愈归一")
    from app import config as cfg_mod
    c = {"settings": {"show_comp_packs": "false"}}
    cfg_mod._sanitize_settings(c)
    check('6a "false" → False', c["settings"]["show_comp_packs"] is False,
          repr(c["settings"]["show_comp_packs"]))
    c2 = {"settings": {}}
    cfg_mod._sanitize_settings(c2)
    check("6b 缺键补 False", c2["settings"].get("show_comp_packs") is False,
          repr(c2["settings"].get("show_comp_packs")))

    # ---------- 7. QA 复查 R1/R3
    print("\n[7] R3 字符串 \"false\" + R1 构造即带 parent")
    page7 = ModelsPage({"settings": {"show_comp_packs": "false"}},
                       FakeMain(root))
    page7.show()
    for _ in range(20):
        app.processEvents()
    check('7a 配置是字符串 "false" → 按钮未勾（bool("false") 是 True 的坑）',
          page7.b_comp.isChecked() is False, str(page7.b_comp.isChecked()))
    check('7b 配置是字符串 "false" → comp_bar 隐藏',
          page7.comp_bar.isVisible() is False, f"visible={page7.comp_bar.isVisible()}")
    check("7c comp_bar 构造时就是子控件（isWindow False）",
          page7.comp_bar.isWindow() is False, f"isWindow={page7.comp_bar.isWindow()}")
    check("7d comp_bar.parent() 就是模型库页",
          page7.comp_bar.parent() is page7,
          f"parent={type(page7.comp_bar.parent()).__name__}")
    page7.close()

    # ---------- 8. QA 复查 R2：保存后立即同步（不重启）
    print("\n[8] R2 设置页保存 → 模型库按钮立即同步")
    import app.ui.pages.settings_page as sp_mod
    from app.ui import changes_dialog as cd_mod

    class FakeBar:
        """模型库标题行按钮替身（保留：验证只依赖 setChecked/isChecked 的接口面）"""

        def __init__(self):
            self.on = False

        def setChecked(self, v):
            self.on = bool(v)

        def isChecked(self):
            return self.on

    class FakeModelsPage:
        def __init__(self):
            self.b_comp = FakeBar()

    fm2 = FakeMain(root)
    fm2.models_page = FakeModelsPage()      # 主窗上的模型库页（real 主窗就是这个属性名）

    # 配置先过一遍 load_config 里的自愈（真实启动一定走这条路），键才会落在
    # settings 里；否则 _save 的「基线兜底」会把 False→True 当成本来就这样
    # （既有启发式，0.8.42 显卡监控栏同理，不在本次范围）
    cfg8 = {"settings": {}}
    cfg_mod._sanitize_settings(cfg8)
    sp8 = sp_mod.SettingsPage(cfg8, fm2)
    real_confirm = cd_mod.confirm_changes
    real_save_cfg = sp_mod.save_config
    cd_mod.confirm_changes = lambda *a, **k: True   # 跳过「本次将保存 X 处修改」
    sp_mod.save_config = lambda *_a, **_k: None     # 本测试不写盘
    try:
        sp8.ck_comp_bar.setChecked(True)
        sp8._save()
        check("8a 保存后模型库按钮被勾上（无需重启）",
              fm2.models_page.b_comp.isChecked() is True)
        check("8b 同时写进了配置 show_comp_packs=True",
              cfg8["settings"].get("show_comp_packs") is True,
              repr(cfg8["settings"].get("show_comp_packs")))
        sp8.ck_comp_bar.setChecked(False)
        sp8._save()
        check("8c 取消勾选再保存 → 按钮同步取消",
              fm2.models_page.b_comp.isChecked() is False)
    finally:
        cd_mod.confirm_changes = real_confirm
        sp_mod.save_config = real_save_cfg
        sp8.close()

    # 8d：老主窗/测试替身没有 models_page 时不能炸（_save 里那段 try/except）
    cfg8b = {"settings": {}}
    cfg_mod._sanitize_settings(cfg8b)
    sp8b = sp_mod.SettingsPage(cfg8b, FakeMain(root))     # 没有 models_page 属性
    cd_mod.confirm_changes = lambda *a, **k: True
    sp_mod.save_config = lambda *_a, **_k: None
    try:
        sp8b.ck_comp_bar.setChecked(True)
        sp8b._save()
        ok8d = cfg8b["settings"].get("show_comp_packs") is True
    except Exception as e:                      # noqa: BLE001 —— 这里就是要它不抛
        ok8d = False
        print("    异常：%s: %s" % (type(e).__name__, e))
    finally:
        cd_mod.confirm_changes = real_confirm
        sp_mod.save_config = real_save_cfg
        sp8b.close()
    check("8d 无 models_page 的主窗不炸，配置照旧写入", ok8d)

    # 8e/8f：接**真**模型库页走一遍（按钮 → toggled → _on_comp_toggled → 显隐）
    cfg8c = {"settings": {}}
    cfg_mod._sanitize_settings(cfg8c)
    fm3 = FakeMain(root)
    fm3.models_page = ModelsPage(cfg8c, fm3)
    sp8c = sp_mod.SettingsPage(cfg8c, fm3)
    cd_mod.confirm_changes = lambda *a, **k: True
    sp_mod.save_config = lambda *_a, **_k: None
    try:
        sp8c.ck_comp_bar.setChecked(True)
        sp8c._save()
        for _ in range(10):
            app.processEvents()
        # 用 isHidden() 而不是 isVisible()：模型库页此刻不是当前页，
        # 祖先不可见时 isVisible() 恒为 False，看不出「显式 show 过」
        check("8e 真模型库页：保存后组件包被显式显示",
              fm3.models_page.comp_bar.isHidden() is False,
              f"hidden={fm3.models_page.comp_bar.isHidden()}")
        sp8c.ck_comp_bar.setChecked(False)
        sp8c._save()
        for _ in range(10):
            app.processEvents()
        check("8f 真模型库页：取消勾选保存后组件包被隐藏",
              fm3.models_page.comp_bar.isHidden() is True,
              f"hidden={fm3.models_page.comp_bar.isHidden()}")
    finally:
        cd_mod.confirm_changes = real_confirm
        sp_mod.save_config = real_save_cfg
        sp8c.close()
        fm3.models_page.close()

    # ---------- 9. R1 判别性护栏：构造返回那一刻取样
    print("\n[9] R1 护栏：ComponentBar 构造返回那一刻已不是顶层窗口")
    # 为什么不能只用事后的 isWindow()/parent()（即 [7c]/[7d]）：_build() 里
    # `ComponentBar(self._inst, ...)` 的下一行 `root.addWidget(self.comp_bar)`
    # 会把「没有 parent 的顶层窗口」立刻 reparent 回模型库页 —— 等测试拿到
    # page.comp_bar 时，无论构造时有没有传 parent，isWindow() 都是 False、
    # parent() 都是模型库页。QA2 变异实测：把 models_page.py:129 的 `self,`
    # 去掉（回退 R1 修复）后，29 条用例仍然全绿 —— 也就是说 [7c]/[7d] 对
    # 这条修复没有判别力。只有在「构造返回那一刻」取样才能拦住回退：
    # 没传 parent 时得到 (True, True, False) —— 既是顶层窗口，而且因为
    # visible_by_default=True 会 setVisible(True)，已经真的 show 出一帧浮窗。
    import app.ui.pages.models_page as mp_mod
    _real_cb = mp_mod.ComponentBar
    _samples = []

    def _spy_cb(inst_provider, parent=None, **kw):
        w = _real_cb(inst_provider, parent, **kw)
        # 取样点紧跟构造之后、addWidget 之前
        _samples.append((w.isWindow(), w.isVisible(), parent is not None))
        return w

    mp_mod.ComponentBar = _spy_cb      # _build() 按模块全局名查找，替换即可拦截
    try:
        page9 = ModelsPage({"settings": {"show_comp_packs": True}},
                           FakeMain(root))
    finally:
        mp_mod.ComponentBar = _real_cb      # 必须还原：别把补丁泄漏到其它用例
    # bool(_samples) 一起判：spy 没被调用时 all([]) 恒 True，会变成假绿
    check("9a 构造返回那一刻 isWindow() 已是 False（不是顶层窗口）",
          bool(_samples) and all(s[0] is False for s in _samples),
          f"samples={_samples}")
    check("9b 构造返回那一刻 isVisible() 为 False（没抢先 show，不闪一帧浮窗）",
          bool(_samples) and all(s[1] is False for s in _samples),
          f"samples={_samples}")
    check("9c 构造时 parent 已非空（构造即 reparent，不靠后面 addWidget）",
          bool(_samples) and all(s[2] for s in _samples),
          f"samples={_samples}")
    page9.deleteLater()

    shutil.rmtree(root, ignore_errors=True)
    shutil.rmtree(ui_dir, ignore_errors=True)
    print(f"\nPASS {PASS} / FAIL {FAIL}")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
