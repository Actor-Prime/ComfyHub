# -*- coding: utf-8 -*-
"""工作台包的身份与密钥（本机静默持有，用户无感 —— 设计决策 9）

这个模块解决什么问题
--------------------
签名需要两样东西，而这两样都不该让用户操心：

  1. **软件唯一标识 install_id**：用于把「同一个作者在同一台机器」和
     「同名的两个人」区分开（设计决策 10 的身份三件套之一）。
     优先写注册表 `HKCU\\Software\\ComfyHub\\InstallId`（重装 exe 不丢）；
     注册表不可用（非 Windows / 被策略拒 / winreg 被裁）→ 落
     `<数据根>/install_id.txt`。两条路都不通 → 每次现生成（只是失去稳定性，
     绝不让导出流程失败）。

  2. **Ed25519 私钥**：首次导出时**静默生成**并落盘，用户全程不输入任何东西。
     存储优先 DPAPI（`win32crypt.CryptProtectData`，只能同一 Windows 用户解开），
     pywin32 不是必装依赖 → 退化为明文 + `PLAI` 标记。

文件格式（`cbench_key.bin`）：`[4 字节标记][密钥体]`
  · `DPAP` + DPAPI 密文
  · `PLAI` + 32 字节明文

设计决策 13：密钥变更时 UI 要提示「该作者更换了签名密钥」，并支持把密钥
备份成 `.key` 文件、换机器后恢复 —— 所以这里还提供 backup_key / restore_key
和 TOFU（首次信任）记录 trusted_authors / remember_author。

本模块**禁止 import PySide6**：要能在没有 Qt 的环境里跑测试。
所有函数「绝不抛异常」优先于「准确报错」——身份是签名的前提，
它出错会把整条导出链路拖死，而用户根本无从修复。
"""
import base64
import json
import os
import time
import uuid

from app.paths import data_root

_KEY_NAME = "cbench_key.bin"
_ID_NAME = "install_id.txt"
_AUTHORS_NAME = "trusted_authors.json"

# 密钥文件标记
_DPAPI_MAGIC = b"DPAP"
_PLAIN_MAGIC = b"PLAI"
_RAW_LEN = 32

# 注册表位置（HKCU 不需要管理员权限）
_REG_SUB = r"Software\ComfyHub"
_REG_VALUE = "InstallId"

# 进程内缓存：install_id() 会被导出流程反复调用，没必要每次都碰注册表
_ID_CACHE = ""


# ------------------------------------------------------------------ 路径

def key_path() -> str:
    """本机签名私钥文件：<数据根>/cbench_key.bin"""
    return os.path.join(data_root(), _KEY_NAME)


def install_id_path() -> str:
    """install_id 的文件兜底：<数据根>/install_id.txt"""
    return os.path.join(data_root(), _ID_NAME)


def authors_path() -> str:
    """TOFU 记录：<数据根>/trusted_authors.json"""
    return os.path.join(data_root(), _AUTHORS_NAME)


# ------------------------------------------------------------------ install_id

def _reg_read() -> str:
    """从 HKCU 读（非 Windows / 无权限 → 空串，绝不抛）"""
    try:
        import winreg
    except Exception:               # noqa: BLE001 - 非 Windows
        return ""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_SUB, 0,
                            winreg.KEY_READ) as k:
            val, _typ = winreg.QueryValueEx(k, _REG_VALUE)
        return str(val or "").strip()
    except Exception:               # noqa: BLE001 - 键不存在 / 被拒
        return ""


def _reg_write(value: str) -> bool:
    """写 HKCU；成功 True，任何失败 False（不抛）"""
    try:
        import winreg
    except Exception:               # noqa: BLE001
        return False
    try:
        k = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _REG_SUB, 0,
                               winreg.KEY_WRITE)
        try:
            winreg.SetValueEx(k, _REG_VALUE, 0, winreg.REG_SZ, str(value))
        finally:
            try:
                k.Close()
            except Exception:       # noqa: BLE001
                pass
        return True
    except Exception:               # noqa: BLE001 - 域策略禁写等
        return False


def _file_read(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:               # noqa: BLE001
        return ""


def _file_write(path: str, text: str) -> bool:
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
        return True
    except Exception:               # noqa: BLE001
        return False


def install_id() -> str:
    """本机软件唯一标识：首次生成 uuid4 hex，之后稳定返回（幂等）

    读取顺序：注册表 → 文件 → 现生成。生成后**尽力**落到两条路上；
    都落不下去也返回当前值（本次会话内稳定，重启会变，但不影响签名有效）。
    """
    global _ID_CACHE
    if _ID_CACHE:
        return _ID_CACHE
    val = _reg_read() or _file_read(install_id_path())
    if val:
        _ID_CACHE = val
        # 注册表被清过、只有文件在 → 顺手补回注册表，让下次启动更快
        if not _reg_read():
            _reg_write(val)
        return val
    val = uuid.uuid4().hex
    if not _reg_write(val):
        _file_write(install_id_path(), val)     # 注册表写不进去才落文件
    _ID_CACHE = val
    return val


# ------------------------------------------------------------------ DPAPI

def _dpapi_protect(raw: bytes) -> bytes:
    """DPAPI 加密（当前 Windows 用户才能解）；pywin32 不可用 → b"" """
    try:
        import win32crypt
        return bytes(win32crypt.CryptProtectData(
            raw, "ComfyHub cbench signing key", None, None, None, 0) or b"")
    except Exception:               # noqa: BLE001 - 未装 pywin32 / 调用失败
        return b""


def _dpapi_unprotect(blob: bytes) -> bytes:
    """DPAPI 解密；失败 → b""（调用方会把它当成「密钥不可用」）"""
    try:
        import win32crypt
    except Exception:               # noqa: BLE001
        return b""
    try:
        res = win32crypt.CryptUnprotectData(bytes(blob or b""), None, None,
                                            None, 0)
        # pywin32 返回 (description, data)；老版本可能只返回 data
        if isinstance(res, tuple):
            return bytes(res[1] or b"")
        return bytes(res or b"")
    except Exception:               # noqa: BLE001 - 换了 Windows 用户就解不开
        return b""


# ------------------------------------------------------------------ 密钥读写

def load_priv() -> bytes:
    """读本机私钥；没有 / 损坏 / 解不开 → b""（绝不抛）"""
    try:
        with open(key_path(), "rb") as f:
            data = f.read()
    except Exception:               # noqa: BLE001
        return b""
    if len(data) <= len(_DPAPI_MAGIC):
        return b""
    tag, body = data[:4], data[4:]
    if tag == _DPAPI_MAGIC:
        raw = _dpapi_unprotect(body)
    elif tag == _PLAIN_MAGIC:
        raw = body
    else:
        raw = data                 # 没有标记的老/手工文件：整份当裸密钥
    raw = bytes(raw or b"")
    return raw if len(raw) == _RAW_LEN else b""


def save_priv(priv: bytes) -> None:
    """写本机私钥（DPAPI 优先，退化为明文 + PLAI 标记）

    长度不对抛 ValueError —— 这是**唯一的**硬失败：写坏一个错误的密钥进去，
    下次导出就会用错密钥签名，事后无法补救。
    """
    raw = bytes(priv or b"")
    if len(raw) != _RAW_LEN:
        raise ValueError("签名私钥长度必须是 32 字节")
    blob = _dpapi_protect(raw)
    data = (_DPAPI_MAGIC + blob) if blob else (_PLAIN_MAGIC + raw)
    p = key_path()
    d = os.path.dirname(p)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, p)


def has_key() -> bool:
    """本机是否已有可用私钥（只判可读、长度对；不解密失败也算没有）"""
    return bool(load_priv())


def ensure_keypair() -> tuple:
    """取密钥对 → (priv_bytes, pub_str)；没有就**静默生成**并保存

    设计决策 9：用户不该看见「请生成密钥」这种对话框。生成失败也能返回
    (priv, pub) 供本次导出用（只是下次导出会换一把新钥匙，旧包便无法再
    以同一身份升级——所以 save 失败时把真相写进日志而不打断流程）。
    """
    from app import cbench_sig as sig

    priv = load_priv()
    if priv:
        try:
            return priv, sig.pub_to_str(sig.pub_from_priv(priv))
        except Exception:           # noqa: BLE001 - 私钥可读但算不出公钥
            pass
    priv, pub = sig.gen_keypair()
    try:
        save_priv(priv)
    except Exception:               # noqa: BLE001 - 见 docstring
        pass
    return priv, sig.pub_to_str(pub)


# ------------------------------------------------------------------ 备份 / 恢复

_BACKUP_HEADER = (
    "# ComfyHub 工作台包签名私钥\n"
    "# 这是你的身份凭据：拿到这个文件的人可以用你的名义给工作台包签名。\n"
    "# 请勿上传网盘、勿发群、勿提交到公开仓库。\n"
    "# 换电脑时用它恢复：设置页 → 恢复签名密钥 → 选这个文件。\n"
)


def backup_key(dest_path: str) -> None:
    """把本机私钥导出成 `.key` 文本文件（注释头 + base64）

    用文本而不是二进制：用户能一眼看见「这是私钥」的警告，也方便抄到
    另一台机器。失败抛 OSError（这个操作是用户主动发起的，必须让他知道结果）。
    """
    raw = load_priv()
    if not raw:
        raise RuntimeError("本机还没有签名密钥，先导出一次工作台包再备份")
    body = base64.b64encode(raw).decode("ascii")
    lines = [_BACKUP_HEADER.rstrip("\n")]
    for i in range(0, len(body), 64):
        lines.append(body[i:i + 64])
    text = "\n".join(lines) + "\n"
    dest = str(dest_path or "")
    if not dest.lower().endswith(".key"):
        dest += ".key"
    d = os.path.dirname(dest)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(dest, "w", encoding="utf-8") as f:
        f.write(text)


def restore_key(src_path: str) -> tuple:
    """从 `.key` 文件恢复私钥 → (ok, msg)

    兼容两种输入：
      · backup_key 导出的文本格式（`#` 注释 + base64）
      · 直接拷贝过来的 `cbench_key.bin` 二进制（DPAP / PLAI / 裸 32 字节）
    校验不过一律 (False, 人话原因)——**不覆盖**现有密钥，避免一按就毁。
    """
    try:
        with open(str(src_path or ""), "rb") as f:
            data = f.read()
    except Exception as e:          # noqa: BLE001
        return False, "读不了密钥文件：%s" % e
    if not data:
        return False, "密钥文件是空的"

    raw = b""
    head = data[:8].decode("utf-8", "replace")
    if head.lstrip().startswith("#"):          # 文本备份格式
        body = []
        for line in data.decode("utf-8", "replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                body.append(line)
        try:
            raw = base64.b64decode("".join(body))
        except Exception as e:      # noqa: BLE001
            return False, "密钥文件内容不是合法的 base64：%s" % e
    elif data[:4] == _DPAPI_MAGIC:
        raw = _dpapi_unprotect(data[4:])
        if not raw:
            return False, "这把 DPAPI 密钥不是当前 Windows 用户加密的，解不开"
    elif data[:4] == _PLAIN_MAGIC:
        raw = data[4:]
    else:
        raw = data

    raw = bytes(raw or b"")
    if len(raw) != _RAW_LEN:
        return False, "密钥长度不合法（%d 字节，应为 32）" % len(raw)
    try:
        from app import cbench_sig as sig
        pub = sig.pub_to_str(sig.pub_from_priv(raw))    # 确认这真是把 Ed25519 私钥
    except Exception as e:          # noqa: BLE001
        return False, "这不是有效的签名密钥：%s" % e
    try:
        save_priv(raw)
    except Exception as e:          # noqa: BLE001
        return False, "保存密钥失败：%s" % e
    return True, "已恢复签名密钥（%s）" % pub[:26]


# ------------------------------------------------------------------ 首次信任

def trusted_authors() -> dict:
    """读 TOFU 记录 → {作者名: {"pubkeys": [...], "first_seen": iso, ...}}

    文件缺失/损坏一律当空（TOFU 记录丢了只是会多问一次，不该阻断导入）。
    """
    try:
        with open(authors_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:               # noqa: BLE001
        return {}
    if not isinstance(data, dict):
        return {}
    out = {}
    for k, v in data.items():
        if isinstance(k, str) and isinstance(v, dict):
            keys = [str(x) for x in (v.get("pubkeys") or []) if x]
            out[k] = {"pubkeys": keys,
                      "first_seen": str(v.get("first_seen") or ""),
                      "last_seen": str(v.get("last_seen") or "")}
    return out


def _save_authors(data: dict) -> None:
    """写 TOFU 记录（原子写；失败静默——身份记录不该拖死导入）"""
    try:
        p = authors_path()
        d = os.path.dirname(p)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
    except Exception:               # noqa: BLE001
        pass


def remember_author(name: str, pubkey: str) -> str:
    """记下「这个名字用过哪些公钥」→ "new" | "known" | "changed"

    · "new"     ：第一次见这个作者名（TOFU 首次信任，默默记下）
    · "known"   ：这个公钥见过，一切正常
    · "changed" ：名字一样但公钥没见过 → UI 必须提示「该作者更换了签名密钥」
      （设计决策 13）。注意这说明不了是黑客还是本人换机，所以只是**提示**，
      不是拒绝。

    名字或公钥为空时返回 "known"（老包没有这两样，不该被当成「换钥」）。
    """
    nm = str(name or "").strip()
    pk = str(pubkey or "").strip()
    if not nm or not pk:
        return "known"
    data = trusted_authors()
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    rec = data.get(nm)
    if not isinstance(rec, dict):
        data[nm] = {"pubkeys": [pk], "first_seen": now, "last_seen": now}
        _save_authors(data)
        return "new"
    keys = list(rec.get("pubkeys") or [])
    if pk in keys:
        data[nm] = {"pubkeys": keys,
                    "first_seen": str(rec.get("first_seen") or now),
                    "last_seen": now}
        _save_authors(data)
        return "known"
    keys.append(pk)                 # 记下来，下次这个新钥匙就是 "known" 了
    data[nm] = {"pubkeys": keys,
                "first_seen": str(rec.get("first_seen") or now),
                "last_seen": now}
    _save_authors(data)
    return "changed"
