# -*- coding: utf-8 -*-
"""安装完整性自检（2026-12-06）

为什么有这个模块
----------------
以前的做法是把 `ComfyHub_Setup_x.y.z.exe.sha256.txt` / `SHA256SUMS.txt` 当
Release 附件发出去，让客户自己 `certutil` 比对。这是**把软件该做的事推给用户**：
客户既不知道比对什么，也不理解 hash 不匹配意味着什么，只会觉得麻烦。

现在改由软件自己做，客户点一下「完整性自检」就看到结论：
  1. **签名**：正在运行的 exe 是否带我们自己的 Authenticode 签名。
     比对的是**指纹**而不是证书链是否受信 —— 自签名证书在客户机上本来就
     不受信（受信要导入根证书），但指纹比对同样能发现「被换成别的程序」。
  2. **结构**：onedir 的关键文件是否齐全（exe + `_internal` 里的 Qt 核心 DLL）。
     杀软删除、安装中断、手工挪动目录都会造成缺文件，而报错信息往往牛头不对马嘴。
  3. **指纹**：算出当前 exe 的 SHA256 一并显示。用户不需要拿它去比对任何文件，
     出问题时整屏截图发回来即可，开发者据此判断是不是同一份产物。

设计约束
--------
· 只读：不改任何文件、不联网、不写盘（自检失败也不该留下副作用）。
· 开发态（源码运行）不做自检，直接返回 skipped —— 那时 exe 是 python.exe，
  比对签名没有意义，硬判会在测试里制造噪音。
· 计算 44MB exe 的 SHA256 约 0.1~0.3 秒，只在用户点按钮时算，不在启动路径上做。
"""
import os
import sys

# onedir 打包版的关键文件（相对程序目录）。缺任何一个都说明装坏了：
#   exe 本体        —— 被换/被杀软隔离
#   Qt6Core         —— PySide6 运行时的地基，缺了连窗口都起不来
#   Qt6Widgets      —— 控件库
#   python3*.dll 是 PyInstaller 内嵌解释器，名字带小版本号，单独按前缀匹配
_REQUIRED = (
    ("ComfyHub.exe", "程序本体"),
    (os.path.join("_internal", "PySide6", "Qt6Core.dll"), "Qt 核心库"),
    (os.path.join("_internal", "PySide6", "Qt6Widgets.dll"), "Qt 控件库"),
)


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def app_root() -> str:
    """打包版：exe 所在目录；开发态：源码根目录"""
    if is_frozen():
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def own_exe() -> str:
    """打包版返回 exe 全路径；开发态返回空串"""
    return os.path.abspath(sys.executable) if is_frozen() else ""


def check_layout(root: str = "") -> dict:
    """检查 onedir 结构是否完整（只判存在与大小，不读内容）"""
    root = root or app_root()
    missing = []
    for rel, label in _REQUIRED:
        p = os.path.join(root, rel)
        if not os.path.isfile(p) or os.path.getsize(p) == 0:
            missing.append(rel)
    # PyInstaller 内嵌解释器：python3*.dll（可选，老版本可能叫 python311.dll 等）
    inner = os.path.join(root, "_internal")
    has_py = False
    if os.path.isdir(inner):
        for fn in os.listdir(inner):
            low = fn.lower()
            if low.startswith("python3") and low.endswith(".dll"):
                has_py = True
                break
    return {"ok": not missing, "missing": missing, "root": root,
            "has_embedded_python": has_py}


def check_signature(path: str = "") -> dict:
    """校验 exe 的 Authenticode 指纹（复用更新链路那套，口径一致）"""
    path = path or own_exe()
    if not path or not os.path.isfile(path):
        return {"ok": False, "detail": "找不到程序本体"}
    try:
        from app import updater
        r = updater.verify_signature(path)
    except Exception as e:                      # noqa: BLE001
        return {"ok": False, "detail": f"签名校验无法执行：{type(e).__name__}: {e}"}
    if r.get("ok") and r.get("thumbprint"):
        return {"ok": True, "detail": "签名指纹与本软件一致", "thumbprint": r["thumbprint"]}
    if r.get("ok"):
        # 未配置预期指纹 / 取不到签名：不判死，但要说清为什么
        return {"ok": True, "detail": r.get("detail") or "未配置预期签名指纹",
                "warned": True}
    return {"ok": False, "detail": r.get("error") or "签名指纹不符"}


def file_sha256(path: str = "") -> str:
    path = path or own_exe()
    if not path or not os.path.isfile(path):
        return ""
    try:
        from app import updater
        return updater.sha256_file(path)
    except Exception:                           # noqa: BLE001
        return ""


def report(with_hash: bool = True) -> dict:
    """跑一遍自检，返回结构化结果（UI 直接渲染，不做判断）

    返回：
        ok       总判定（签名 + 结构都过才算过；判定不了的不算失败）
        frozen   是否打包版
        skipped  开发态跳过
        checks   [{"name", "ok", "detail"}] —— 给 UI 逐条展示
        sha256   当前 exe 的 SHA256（with_hash=False 或开发态时为空）
    """
    from app.i18n import T
    checks = []
    frozen = is_frozen()
    exe = own_exe()

    if not frozen:
        checks.append({"name": T("运行形态"), "ok": True,
                       "detail": T("源码运行（开发态），不做签名与指纹自检")})
        return {"ok": True, "frozen": False, "skipped": True,
                "checks": checks, "sha256": "", "exe": ""}

    # 1) 程序本体
    size = os.path.getsize(exe) if os.path.isfile(exe) else 0
    checks.append({"name": T("程序本体"), "ok": size > 0,
                   "detail": f"{exe}（{size / 1048576:.1f} MB）" if size else
                             T("找不到正在运行的 exe")})

    # 2) 目录结构
    lay = check_layout()
    checks.append({"name": T("程序目录结构"), "ok": lay["ok"],
                   "detail": T("关键文件齐全") if lay["ok"]
                             else T("缺少：") + "、".join(lay["missing"])})

    # 3) 签名
    sig = check_signature(exe)
    checks.append({"name": T("数字签名"), "ok": sig["ok"], "detail": sig["detail"]})

    # 4) 指纹（给人看，不做判定）
    sha = file_sha256(exe) if with_hash else ""
    if sha:
        checks.append({"name": T("程序指纹（SHA256）"), "ok": True, "detail": sha})

    ok = all(c["ok"] for c in checks if c["name"] != T("程序指纹（SHA256）"))
    return {"ok": ok, "frozen": True, "skipped": False, "checks": checks,
            "sha256": sha, "exe": exe}
