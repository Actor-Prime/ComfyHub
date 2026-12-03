# -*- coding: utf-8 -*-
"""工具台打包格式 `.cbench`（0.8.47 客户需求）

客户原话：「可以导出工作台，要打包成一个特殊格式（其实就是压缩包加密后然后
改后缀）……这个密码不是真的密码，而是只有我们软件能读到的专属格式」。

于是这里**不是**标准加密 zip，而是自有的单文件容器：

    [8 字节魔数 "CHBENCH1"] [1 字节格式版本] [12 字节 nonce] [AES-256-GCM 密文]

明文是**完整的 zip 包**（deflate），所以：
  · 7-Zip / WinRAR 打不开（客户要「独属生态」，不让随手改）；
  · 只有 ComfyHub 能读，且带 GCM 认证——改一个字节就报「文件已损坏」，
    不会出现「改坏了还能导入一半」的脏状态。

为什么要加密而不是简单改后缀：工具台包里 app.py 是能直接跑的 Python、web/ 是
完整前端、manifest 里还有作者的说明。裸 zip 改后缀，谁都能解开改一手再传出去，
出了问题用户以为是我们发的。AES-GCM 至少保证「内容与作者导出的那份完全一致」。

包里放什么（客户要求「必须带网页 UI 样式，别的电脑导入能直接打开」）：
    三件套（config.json / app.py / web/**）+ 绑定工作流 + manifest
**不放**：history 类运行数据、logs/、__pycache__（含隐私、且换机器无意义）。
"""
import io
import json
import os
import re
import shutil
import time
import zipfile

from app import toolbench_registry as reg

EXT = ".cbench"
MAGIC = b"CHBENCH1"
FORMAT_VER = 1
NONCE_LEN = 12

# 内置口令：**不是给用户输入的密码**，只是让容器格式私有。
# 拿到 exe 的人总能解出来——这里防的是「随手改、随手传」，不是防逆向前辈。
_PASSPHRASE = b"ComfyHub/toolbench-pack/2026"
_SALT = b"cbench-v1-salt"

# 导出时跳过的名字（目录或文件）
_SKIP_DIRS = {"__pycache__", ".git", ".staging", "node_modules"}
_SKIP_FILES = {"app.log", "console.log"}
_SKIP_EXT = (".log", ".pyc", ".tmp", ".part")
# 运行数据目录（客户明确说不要：别人的对话历史不该跟着包走）
_HISTORY_HINTS = ("history", "sessions", "cache")


def _key() -> bytes:
    """固定派生 32 字节密钥（格式版本变了就跟着变）"""
    import hashlib
    return hashlib.sha256(_PASSPHRASE + _SALT
                          + bytes([FORMAT_VER])).digest()


def _aes():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM
    except Exception as e:          # noqa: BLE001
        raise RuntimeError("缺少加密组件（cryptography），无法读写 .cbench 包") from e


# ---------------------------------------------------------------- 导出

def _skip_dir(name: str) -> bool:
    low = name.lower()
    if low in _SKIP_DIRS:
        return True
    return any(h in low for h in _HISTORY_HINTS)


def _collect(bench_dir: str) -> list:
    """列出要打进去的相对路径（跳过运行数据/日志/缓存）"""
    out = []
    for root, dirs, files in os.walk(bench_dir):
        dirs[:] = [d for d in dirs if not _skip_dir(d)]
        for fn in files:
            if fn.lower() in _SKIP_FILES or fn.lower().endswith(_SKIP_EXT):
                continue
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, bench_dir).replace("\\", "/")
            out.append(rel)
    return sorted(out)


def build_manifest(bench: dict, bench_dir: str, files: list) -> dict:
    """manifest：导入端靠它恢复「不是文件本身」的信息"""
    from app.config import APP_VERSION
    wf = bench.get("workflow") if isinstance(bench.get("workflow"), dict) else {}
    wf_file = ""
    # 绑定工作流：把 json 复制进包（源机器绝对路径换机器必然失效）。
    # 放 _pack/ 下，避免和工具台自己可能存在的 workflow/ 目录撞名。
    src_path = str(wf.get("path") or "")
    if src_path and os.path.isfile(src_path):
        base = os.path.basename(src_path)
        wf_file = "_pack/workflow/" + re.sub(r"[\\/:*?\"<>|]+", "_", base)
    return {
        "format": FORMAT_VER,
        "app_version": APP_VERSION,
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "id": str(bench.get("id") or ""),
        "name": str(bench.get("name") or ""),
        "desc": str(bench.get("desc") or ""),
        "port": int(bench.get("port") or 0),
        "depends_inst": str(bench.get("depends_inst") or ""),
        "workflow": {
            "name": str(wf.get("name") or ""),
            "title": str(wf.get("title") or ""),
            "requires": list(wf.get("requires") or []),
            "file": wf_file,
        } if wf else {},
        "files": files,
    }


def export_bench(bench: dict, dest: str) -> dict:
    """把工具台导出成 .cbench；返回 {ok, path, bytes, files, msg}"""
    bid = str((bench or {}).get("id") or "")
    src_dir = reg.resolve_dir(bid)
    if not src_dir or not os.path.isdir(src_dir):
        return {"ok": False, "msg": "工具台目录不存在", "path": "", "bytes": 0,
                "files": 0}
    # 导出前再校验一次三件套（目录被人手改坏时别把坏的打出去）
    ok, why = reg.validate_dir(src_dir)
    if not ok:
        return {"ok": False, "msg": "工具台目录不完整：%s" % why,
                "path": "", "bytes": 0, "files": 0}
    files = _collect(src_dir)
    manifest = build_manifest(bench, src_dir, files)
    buf = io.BytesIO()
    try:
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("pack.json", json.dumps(manifest, ensure_ascii=False,
                                                indent=2))
            for rel in sorted(set(files)):
                full = os.path.join(src_dir, rel.replace("/", os.sep))
                if os.path.isfile(full):
                    zf.write(full, rel)
            wf_file = (manifest.get("workflow") or {}).get("file") or ""
            if wf_file:
                src_wf = str((bench.get("workflow") or {}).get("path") or "")
                if os.path.isfile(src_wf):
                    zf.write(src_wf, wf_file)
    except Exception as e:              # noqa: BLE001
        return {"ok": False, "msg": "打包失败：%s" % e, "path": "", "bytes": 0,
                "files": 0}

    plain = buf.getvalue()
    AESGCM = _aes()
    nonce = os.urandom(NONCE_LEN)
    blob = AESGCM(_key()).encrypt(nonce, plain, MAGIC + bytes([FORMAT_VER]))
    data = MAGIC + bytes([FORMAT_VER]) + nonce + blob

    dest = str(dest or "")
    if not dest.lower().endswith(EXT):
        dest += EXT
    try:
        d = os.path.dirname(dest)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = dest + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, dest)
    except OSError as e:
        return {"ok": False, "msg": "写文件失败：%s" % e, "path": "", "bytes": 0,
                "files": 0}
    return {"ok": True, "msg": "已导出", "path": dest, "bytes": len(data),
            "files": len(set(files)), "manifest": manifest}


# ---------------------------------------------------------------- 读取

class PackError(ValueError):
    """包不合法（魔数/版本/认证/内容）—— 消息可直接给用户看"""


def read_manifest(src: str) -> tuple:
    """读包头与 manifest，不做落盘。返回 (manifest, zip_bytes)"""
    try:
        with open(src, "rb") as f:
            data = f.read()
    except OSError as e:
        raise PackError("打不开文件：%s" % e)
    if len(data) < len(MAGIC) + 1 + NONCE_LEN + 16:
        raise PackError("文件太小，不像是工作台包")
    if not data.startswith(MAGIC):
        raise PackError("不是 ComfyHub 工作台包（扩展名对不上内容）")
    ver = data[len(MAGIC)]
    if ver != FORMAT_VER:
        raise PackError("包格式版本 %d 不被当前版本支持" % ver)
    head = len(MAGIC) + 1
    nonce = data[head:head + NONCE_LEN]
    blob = data[head + NONCE_LEN:]
    AESGCM = _aes()
    try:
        plain = AESGCM(_key()).decrypt(nonce, blob, MAGIC + bytes([ver]))
    except Exception as e:              # noqa: BLE001
        raise PackError("包内容校验失败（文件被改动过或已损坏）") from e
    try:
        zf = zipfile.ZipFile(io.BytesIO(plain))
        with zf:
            names = zf.namelist()
            if "pack.json" not in names:
                raise PackError("包里缺少 pack.json")
            manifest = json.loads(zf.read("pack.json").decode("utf-8"))
    except PackError:
        raise
    except Exception as e:              # noqa: BLE001
        raise PackError("包内容不是合法的 zip：%s" % e) from e
    if not isinstance(manifest, dict):
        raise PackError("pack.json 结构异常")
    return manifest, plain


class PendingPack:
    """已解到临时目录、等用户选实例的包（commit 或 discard）"""

    def __init__(self, src: str):
        self.src = str(src or "")
        self.manifest, self._zip = read_manifest(self.src)
        self._tmp = None
        self.dir = ""
        self._unpack()

    def _unpack(self):
        import tempfile
        self._tmp = tempfile.mkdtemp(prefix="cbench_")
        self.dir = os.path.join(self._tmp, "content")
        try:
            with zipfile.ZipFile(io.BytesIO(self._zip)) as zf:
                for n in zf.namelist():
                    if reg._unsafe_zip_name(n):        # 复用注册表的 zip-slip 判定
                        raise PackError("包内路径非法")
                zf.extractall(self.dir)
        except PackError:
            self.discard()
            raise
        except Exception as e:          # noqa: BLE001
            self.discard()
            raise PackError("解包失败：%s" % e) from e

    # ---- 预览信息（导入确认框用）----
    def preview(self) -> dict:
        m = self.manifest
        wf = m.get("workflow") or {}
        return {
            "name": str(m.get("name") or ""),
            "desc": str(m.get("desc") or ""),
            "app_version": str(m.get("app_version") or ""),
            "exported_at": str(m.get("exported_at") or ""),
            "files": len(m.get("files") or []),
            "workflow": str(wf.get("title") or wf.get("name") or ""),
            "requires": len(wf.get("requires") or []),
            "depends_inst": str(m.get("depends_inst") or ""),
        }

    def commit(self, bind_inst: str = "") -> dict:
        """校验 → 移入 toolbenches/<新id>/ → 还原工作流路径 → 入册。

        三件套不完整时抛 PackError（零残留）。
        """
        ok, why = reg.validate_dir(self.dir)
        if not ok:
            self.discard()
            raise PackError("包内工具台不完整：%s" % why)
        bid = reg._new_id()
        dest = os.path.join(reg.root(), bid)
        os.makedirs(reg.root(), exist_ok=True)
        m = self.manifest
        try:
            shutil.move(self.dir, dest)
        except Exception as e:          # noqa: BLE001
            raise PackError("写入工具台目录失败：%s" % e) from e
        finally:
            self._cleanup_tmp()

        wf = m.get("workflow") or {}
        wf_meta = {}
        if isinstance(wf, dict) and (wf.get("name") or wf.get("title")):
            wf_file = str(wf.get("file") or "")
            path = os.path.join(dest, wf_file.replace("/", os.sep)) if wf_file else ""
            wf_meta = {"name": str(wf.get("name") or ""),
                       "title": str(wf.get("title") or ""),
                       "path": path if path and os.path.isfile(path) else "",
                       "requires": list(wf.get("requires") or []),
                       "missing": []}
        bench = {
            "id": bid,
            "name": str(m.get("name") or bid),
            "desc": str(m.get("desc") or ""),
            "dir": bid,
            "source": "imported",
            "port": int(m.get("port") or 0) or 8770,
            "depends_inst": str(bind_inst or ""),
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "pid": 0,
            "status": "stopped",
        }
        if wf_meta:
            bench["workflow"] = wf_meta
        try:
            reg.add(bench)
        except Exception:
            reg._cleanup(dest)
            raise
        return reg.get(bid) or bench

    def _cleanup_tmp(self):
        if self._tmp and os.path.isdir(self._tmp):
            shutil.rmtree(self._tmp, ignore_errors=True)
        self._tmp = ""

    def discard(self):
        self._cleanup_tmp()
