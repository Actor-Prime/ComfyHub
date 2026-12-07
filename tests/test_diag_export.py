# -*- coding: utf-8 -*-
"""导出日志包回归测试（2026-12-02）

用户需求：「设置页加一个导出日志，包含软件运行、ComfyUI 运行、各组件运行情况，
发回来能判断问题」。

覆盖：
  1. 包内必备条目齐全（摘要/环境组件/运行记录/配置/控制台/各类日志/ComfyUI 日志）
  2. 隐私：路径脱敏、api_key/token/password 打码、远程地址只留协议端口
  3. 组件信息：内核版本、torch 变体、插件破损目录、模型目录统计
  4. 容错：实例目录不存在、日志缺失、超长日志截断，都不能抛也不能丢整包
  5. 控制台落盘（app/console_log.py）：追加 + 按天文件 + 超限轮转

跑法：APPDATA=$(mktemp -d) QT_QPA_PLATFORM=offscreen \
      .venv_build/Scripts/python.exe tests/test_diag_export.py
"""
import json
import os
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PASS = FAIL = 0


def check(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS  {name}")
    else:
        FAIL += 1
        print(f"FAIL  {name}  {extra}")


def _write(path, text, mode="w"):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, mode, **({"encoding": "utf-8"} if "b" not in mode else {})) as f:
        f.write(text)


def _read_zip(zp):
    with zipfile.ZipFile(zp) as z:
        return {n: z.read(n).decode("utf-8", "replace") for n in z.namelist()}


def main():
    from app.paths import data_root
    from app import config as cfgmod

    root = data_root()
    logs = os.path.join(root, "logs")
    os.makedirs(logs, exist_ok=True)

    # ---------------- 造数据：日志 ----------------
    _write(os.path.join(logs, "app.log"),
           "[2026-12-02 10:00:00] INFO comfyhub: boot\n"
           "api_key=SECRET_ABC_123456\n"
           "Authorization: Bearer TOKEN_XYZ_999\n")
    _write(os.path.join(logs, "instance_inst_demo.log"),
           "===== CLI start =====\nStarting server\n")
    _write(os.path.join(logs, "install_20261202_101500.log"),
           "# 安装日志\npip install torch 失败\n")
    _write(os.path.join(logs, "crash.log"),
           "Traceback...\npassword=CRASH_PWD_777\n")

    # ---------------- 造数据：假 ComfyUI ----------------
    cp = os.path.join(root, "FakeComfyUI")
    _write(os.path.join(cp, "main.py"), "print('x')\n")
    _write(os.path.join(cp, "comfyui_version.py"), '__version__ = "0.3.66"\n')
    _write(os.path.join(cp, "custom_nodes", "ComfyUI-OK", "__init__.py"), "")
    os.makedirs(os.path.join(cp, "custom_nodes", "BrokenNode"), exist_ok=True)
    _write(os.path.join(cp, "custom_nodes", "OffNode.disabled", "__init__.py"), "")
    _write(os.path.join(cp, "custom_nodes", "ComfyUI-Manager", "__init__.py"), "")
    sp = os.path.join(cp, "python_embeded", "Lib", "site-packages")
    os.makedirs(os.path.join(sp, "torch-2.15.0+cpu.dist-info"), exist_ok=True)
    os.makedirs(os.path.join(sp, "torchvision-0.24.0+cpu.dist-info"), exist_ok=True)
    _write(os.path.join(cp, "python_embeded", "python.exe"), "")
    _write(os.path.join(cp, "models", "diffusion_models", "a.safetensors"), "x" * 4096)
    _write(os.path.join(cp, "user", "comfyui_8188.log"),
           "ComfyUI startup log\nIMPORT FAILED: cv2\n")

    # ---------------- 造数据：配置 ----------------
    home = os.path.expanduser("~")
    cfg = {
        "version": 1,
        "last_instance_id": "inst_demo",
        "settings": {"theme": "dark", "lang": "zh",
                     "ai_api_key": "SECRET_ABC_123456",
                     "pypi_mirror": "https://mirrors.aliyun.com/pypi/simple/"},
        "instances": [{
            "id": "inst_demo", "name": "演示实例", "kind": "local",
            "comfyui_path": cp,
            "python_path": os.path.join(cp, "python_embeded", "python.exe"),
            "port": 8188, "vram_mode": "自动",
            "base_url": "", "auth_type": "none", "auth_value": "",
            "ssh_host": "192.168.1.50", "ssh_password": "PWD_SHOULD_HIDE",
        }, {
            "id": "inst_remote", "name": "远程", "kind": "remote",
            "base_url": "https://my-secret-host.example.com:8443",
            "port": 8188, "auth_type": "bearer", "auth_value": "BEARER_SHOULD_HIDE",
            "comfyui_path": os.path.join(root, "does_not_exist", "ComfyUI"),
        }],
    }
    _write(cfgmod.CONFIG_PATH, json.dumps(cfg, ensure_ascii=False), )

    from app import diag_export

    # ---------------- 1. 打包 ----------------
    out = os.path.join(root, "out", "bundle.zip")
    console = [("inst_demo", "Starting server"),
               ("inst_demo", "No module named 'cv2'"),
               ("inst_demo", f"workdir {home}\\ComfyUI")]
    info = diag_export.build_zip(out, cfg=cfg, procs=None, console_lines=console)
    check("生成 zip 成功", os.path.isfile(out), out)
    check("返回文件数 > 6", len(info["files"]) > 6, str(len(info["files"])))
    check("返回 zip 体积 > 0", info["zip_bytes"] > 0, str(info["zip_bytes"]))

    entries = _read_zip(out)
    must = ["00_清单.txt", "01_诊断摘要.txt", "02_环境与组件.txt", "03_运行记录.txt",
            "04_配置快照_已脱敏.json", "05_控制台_本次会话.log",
            "logs/app.log", "logs/instance_inst_demo.log",
            "logs/install_20261202_101500.log", "logs/crash.log",
            "ComfyUI_inst_demo/user/comfyui_8188.log"]
    for name in must:
        check(f"包内有 {name}", name in entries, "、".join(sorted(entries))[:300])

    alltext = "\n".join(entries.values())

    # ---------------- 2. 隐私 ----------------
    for secret in ("SECRET_ABC_123456", "TOKEN_XYZ_999", "CRASH_PWD_777",
                   "PWD_SHOULD_HIDE", "BEARER_SHOULD_HIDE",
                   "my-secret-host.example.com", "192.168.1.50"):
        check(f"密钥/地址未泄露：{secret}", secret not in alltext)
    check("密钥已打码（出现 ***）", "***" in alltext)
    check("家目录已脱敏为 %USER%", "%USER%" in alltext, home)
    check("日志里的家目录未原样出现",
          f"{home}\\ComfyUI" not in alltext and home + "/" not in alltext)
    check("包内文档声明了脱敏规则", "已替换为 ***" in entries["00_清单.txt"])

    # ---------------- 3. 组件信息 ----------------
    comp = entries["02_环境与组件.txt"]
    check("记录内核版本", "0.3.66" in comp, comp[:200])
    check("torch 变体写法正常（不是元组 repr）", "应装 ('" not in comp)
    check("硬件段有显卡与内存", "内存:" in comp and "显卡:" in comp)
    check("记录 torch 版本", "torch=2.15.0+cpu" in comp, comp[:400])
    check("记录 torchvision 版本", "torchvision=0.24.0+cpu" in comp)
    check("识别插件目录不完整", "BrokenNode" in comp and "目录不完整" in comp)
    check("统计禁用插件", "OffNode.disabled" in comp)
    check("识别 ComfyUI-Manager", "ComfyUI-Manager: 已安装" in comp)
    check("统计模型目录", "diffusion_models" in comp and "1 个" in comp, comp[-600:])
    check("远程实例只留协议端口", "https://***:8443" in comp, comp[-800:])
    check("远程实例不做本机目录扫描", "远程实例不做本机扫描" in comp)

    # 调用方（UI 线程）传入的运行状态优先于后台探测
    out_state = os.path.join(root, "out", "bundle_state.zip")
    diag_export.build_zip(out_state, cfg=cfg, console_lines=[],
                          states={"inst_demo": "运行中（本程序启动）"})
    comp_state = _read_zip(out_state)["02_环境与组件.txt"]
    check("采用调用方传入的运行状态",
          "运行中（本程序启动）" in comp_state, comp_state[:300])

    # ---------------- 4. 配置快照 ----------------
    snap = entries["04_配置快照_已脱敏.json"]
    check("配置快照可解析", isinstance(json.loads(snap), dict))
    check("快照里 ai_api_key 已抹", "SECRET_ABC_123456" not in snap)
    check("快照里 auth_value 已抹", "BEARER_SHOULD_HIDE" not in snap)
    check("快照里 ssh_host 已抹", "192.168.1.50" not in snap)

    # ---------------- 5. 控制台 + 截断 ----------------
    check("控制台含 ComfyUI 报错原文", "No module named 'cv2'" in
          entries["05_控制台_本次会话.log"])
    # 超长文件只带尾部
    big = os.path.join(logs, "instance_big.log")
    _write(big, "HEAD_MARK\n" + ("x" * (diag_export.PER_FILE_BYTES + 1024)) + "\nTAIL_MARK\n")
    out2 = os.path.join(root, "out", "bundle2.zip")
    diag_export.build_zip(out2, cfg=cfg, console_lines=[])
    e2 = _read_zip(out2)
    bigtxt = e2.get("logs/instance_big.log", "")
    check("超长日志保留尾部", "TAIL_MARK" in bigtxt, bigtxt[:80])
    check("超长日志丢弃头部", "HEAD_MARK" not in bigtxt)
    check("截断处有说明", "仅保留最后" in bigtxt)

    # ---------------- 6. 容错：目录全不存在 ----------------
    cfg_bad = {"instances": [{"id": "x", "name": "坏", "kind": "local",
                              "comfyui_path": os.path.join(root, "nope"),
                              "python_path": "", "port": 8188}]}
    out3 = os.path.join(root, "out", "bundle3.zip")
    info3 = diag_export.build_zip(out3, cfg=cfg_bad, console_lines=None)
    check("坏实例也能出包", os.path.isfile(out3))
    check("坏实例有明确提示",
          "目录不存在" in _read_zip(out3)["02_环境与组件.txt"])

    # ---------------- 7. 控制台落盘 ----------------
    from app import console_log
    console_log.close()
    for i in range(5):
        console_log.append("inst_demo", f"line {i}")
    p = console_log.path_for()
    check("控制台日志已落盘", os.path.isfile(p), p)
    body = open(p, encoding="utf-8").read()
    check("落盘内容含实例与原文", "[inst_demo] line 4" in body, body[-120:])
    check("files() 能列出当天文件", p in console_log.files(7))

    console_log.close()
    old = console_log.MAX_BYTES
    console_log.MAX_BYTES = 200
    try:
        for i in range(30):
            console_log.append("inst_demo", "rotate-" + "y" * 20)
        console_log.close()
        check("超过上限会轮转出 .1", os.path.isfile(p + ".1"), p + ".1")
    finally:
        console_log.MAX_BYTES = old
        console_log.close()

    # 空输入/坏输入不崩
    console_log.append("inst", None)
    console_log.append("inst", "ok")
    console_log.close()
    check("append 容错（None / 关闭状态）", True)

    # ---------------- 8. 默认路径 ----------------
    dp = diag_export.default_path()
    check("默认文件名是 zip 且在桌面/用户目录",
          dp.endswith(".zip") and "ComfyHub_日志_" in os.path.basename(dp), dp)

    # ---------------- 9. 设置页按钮接线 ----------------
    import time
    import types as _types
    from collections import deque
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv[:1])
    from app.ui.pages import settings_page as sp

    class _StubWin:
        procs = _types.SimpleNamespace(
            log_buffer=deque([("inst_demo", "ui-line-from-console")]))

    w = sp.SettingsPage(cfg, _StubWin())
    labels = [b.text() for b in w.findChildren(sp.QPushButton)]
    check("设置页有「导出日志包…」按钮", "导出日志包…" in labels, str(labels)[:200])

    target = os.path.join(root, "out", "ui.zip")
    # ★ 必须先删：上次运行留下的 zip 会让下面的等待循环第一次就 break，
    #   读到的是上一轮的包（2026-12-07 实测：误报「UI 导出缺控制台行」）
    if os.path.isfile(target):
        os.remove(target)
    orig_pick = sp.QFileDialog.getSaveFileName
    orig_exec = sp.QMessageBox.exec
    sp.QFileDialog.getSaveFileName = staticmethod(lambda *a, **k: (target, ""))
    sp.QMessageBox.exec = lambda self, *a, **k: 0
    try:
        w._export_logs()
        for _ in range(300):
            app.processEvents()
            if os.path.isfile(target) and os.path.getsize(target) > 0:
                break
            time.sleep(0.05)
    finally:
        sp.QFileDialog.getSaveFileName = orig_pick
        sp.QMessageBox.exec = orig_exec
    check("点按钮真的生成了 zip", os.path.isfile(target), target)
    if os.path.isfile(target):
        ui_entries = _read_zip(target)
        check("UI 导出包含控制台内存行",
              "ui-line-from-console" in ui_entries.get("05_控制台_本次会话.log", ""))
        check("UI 导出包含清单", "00_清单.txt" in ui_entries)
        _inc = ui_entries.get("06_现场.txt", "")
        check("UI 导出带「现场」文件", bool(_inc), str(sorted(ui_entries.keys()))[:200])
        check("现场写明从设置页导出", "设置 · 关于 · 手动导出" in _inc, _inc[:120])
        check("清单顶部含现场摘要", "设置 · 关于 · 手动导出"
              in ui_entries.get("00_清单.txt", ""))
    w.deleteLater()

    print(f"\n结果：{PASS} 通过，{FAIL} 失败")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
