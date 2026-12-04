# -*- coding: utf-8 -*-
"""工作台包签名 / 来源档案 / 身份（0.8.48 `.workbench` 版权保护）—— 纯 Python

覆盖：
  1. canonical 规范化序列化稳定（签名的地基：跨机器必须字节一致）
  2. base64 / 公钥字符串往返，非法输入被拒
  3. 签验往返；改一个字节即验不过
  4. verify_manifest 三态：ok / none / bad
  5. 签名范围：port / depends_inst / id / exported_at **不入签名**
  6. provenance 链的 parent 指针与「改历史必被发现」
  7. 改 port 后签名仍然有效（这正是排除它们的理由）
  8. origin.json 读写、坏文件兜底
  9. check_integrity 检出被改 / 被删的文件，且不误报运行时配置
 10. install_id() 幂等
 11. 导出 → 导入 全链路：签名通过、origin.json 落盘、锁死只读、改文件后拒启动
 12. 条目名歧义（`APP.PY` / `./app.py` / `app.py ` / `::$DATA` / NUL）：校验
     与落盘必须指向同一个文件；8 个变体全部拒绝，且不误伤 `web/pack.json`

用法：
  .venv_build/Scripts/python.exe tests/test_cbench_sig.py
也可以被 pytest 直接收集（本文件不像本目录里其它测试那样在 import 期 sys.exit）。
"""
import hashlib
import io
import json
import os
import stat
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# 隔离环境：身份（install_id / 密钥）会写 <数据根>，绝不能落到真实 APPDATA
_TMP_APPDATA = tempfile.mkdtemp(prefix="cbench_apdata_")
os.environ["APPDATA"] = _TMP_APPDATA

from app import cbench_identity as identity   # noqa: E402
from app import cbench_sig as sig            # noqa: E402
from app import toolbench_ops as ops         # noqa: E402
from app import toolbench_origin as origin   # noqa: E402
from app import toolbench_pack as pack       # noqa: E402
from app import toolbench_registry as reg    # noqa: E402

# 注册表隔离（同 test_toolbench_pack 的范式）
_TMP_ROOT = tempfile.mkdtemp(prefix="cbench_root_")
reg.root = lambda: _TMP_ROOT

RESULTS = []

# 被 pytest 收集时把首个失败变成真正的断言失败（脚本模式下则跑完全部再汇总）
_UNDER_PYTEST = "pytest" in sys.modules


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(("PASS  " if cond else "FAIL  ") + name
          + ("  [%s]" % detail if detail and not cond else ""))
    if not cond and _UNDER_PYTEST:
        raise AssertionError("%s  [%s]" % (name, detail))
    return bool(cond)


# ============================================================ 工具

def _manifest(**kw) -> dict:
    """造一份最小 manifest（只含签名会看的键）"""
    m = {
        "format": 2,
        "name": "封面生成器",
        "desc": "客户定制",
        "author": "",
        "author_device": "devA",
        "version": 1,
        "mode": "locked",
        "license": "all-rights-reserved",
        "files": ["app.py", "config.json", "web/index.html"],
        "files_sha256": {"app.py": "aa" * 32},
        "workflow": {"name": "cover", "title": "封面流",
                     "requires": [], "file": ""},
        "port": 8771,
        "depends_inst": "inst_a",
        "id": "tb_orig",
        "exported_at": "2026-01-01T00:00:00",
        "provenance": [],
    }
    m.update(kw)
    return m


def _append_layer(manifest: dict, priv: bytes, pub: bytes, author: str,
                  version: int, changes: str = "初版") -> dict:
    """完全模拟 toolbench_pack.export_bench 的追加 + 签名顺序"""
    prov = [dict(p) for p in (manifest.get("provenance") or [])]
    m = dict(manifest)
    m["author"] = author
    m["version"] = version
    m["provenance"] = prov + [{
        "author": author, "version": version, "device": "devA",
        "pubkey": sig.pub_to_str(pub), "sig": "",
        "at": "2026-01-01T00:00:00",
        "parent": (len(prov) - 1) if prov else None,
        "changes": changes,
    }]
    prev_sig = str(prov[-1].get("sig") or "") if prov else ""
    return sig.sign_manifest(m, priv, sig.pub_to_str(pub), prev_sig)


def _write(path: str, text: str) -> None:
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _make_bench(bid: str) -> str:
    """造一个合规工具台（三件套齐全）"""
    d = os.path.join(_TMP_ROOT, bid)
    _write(os.path.join(d, "config.json"),
           json.dumps({"name": "封面生成器", "desc": "客户定制",
                       "host": "127.0.0.1", "port": 8771}, ensure_ascii=False))
    _write(os.path.join(d, "app.py"), "print('ok')\n")
    _write(os.path.join(d, "web", "index.html"),
           "<!doctype html><html><body>" + ("<p>x</p>" * 300)
           + "</body></html>")
    return d


# ============================================================ 1. canonical

def test_canonical_stable():
    print("\n[1] 规范化序列化")
    a = {"b": 1, "a": [1, 2, {"z": "中文", "y": True}], "c": None}
    b = {"c": None, "a": [1, 2, {"y": True, "z": "中文"}], "b": 1}
    check("1a 键序无关", sig.canonical(a) == sig.canonical(b),
          repr(sig.canonical(a)))
    check("1b 无多余空格", b", " not in sig.canonical(a)
          and b": " not in sig.canonical(a), sig.canonical(a).decode())
    check("1c 中文不转义", "中文".encode("utf-8") in sig.canonical(a))
    check("1d 稳定复现", sig.canonical(a) == sig.canonical(dict(a)))


def test_b64_and_pubkey():
    print("\n[2] base64 / 公钥字符串")
    raw = bytes(range(32))
    enc = sig.b64e(raw)
    check("2a 去掉填充", "=" not in enc, enc)
    check("2b 往返一致", sig.b64d(enc) == raw)
    check("2c 空串往返", sig.b64e(b"") == "" and sig.b64d("") == b"")
    for bad in ("!!!", "a"):
        try:
            sig.b64d(bad)
            check("2d 非法 base64 被拒 (%r)" % bad, False)
        except ValueError:
            check("2d 非法 base64 被拒 (%r)" % bad, True)
    priv, pub = sig.gen_keypair()
    check("2e 私钥 32 字节", len(priv) == 32, str(len(priv)))
    check("2f 公钥 32 字节", len(pub) == 32, str(len(pub)))
    pstr = sig.pub_to_str(pub)
    check("2g 公钥带算法前缀", pstr.startswith("ed25519:"), pstr)
    check("2h 公钥串往返", sig.str_to_pub(pstr) == pub)
    check("2i 私钥可推公钥", sig.pub_from_priv(priv) == pub)
    try:
        sig.str_to_pub("rsa:abc")
        check("2j 非 ed25519 前缀被拒", False)
    except ValueError:
        check("2j 非 ed25519 前缀被拒", True)


# ============================================================ 3. 签验往返

def test_sign_roundtrip():
    print("\n[3] 签验往返")
    priv, pub = sig.gen_keypair()
    msg = sig.canonical({"hello": "世界"})
    s = sig.sign(priv, msg)
    check("3a 签名带算法前缀", s.startswith("ed25519:"), s[:20])
    check("3b 验签通过", sig.verify(sig.pub_to_str(pub), msg, s) is True)
    check("3c 改一个字节验不过",
          sig.verify(sig.pub_to_str(pub), msg[:-1] + b"!", s) is False)
    check("3d 换一把公钥验不过",
          sig.verify(sig.pub_to_str(sig.gen_keypair()[1]), msg, s) is False)
    check("3e 乱码签名不抛异常",
          sig.verify(sig.pub_to_str(pub), msg, "ed25519:@@@@") is False)
    check("3f 空签名不抛异常", sig.verify(sig.pub_to_str(pub), msg, "") is False)
    check("3g 空公钥不抛异常", sig.verify("", msg, s) is False)


# ============================================================ 4. 三态

def test_verify_manifest_tristate():
    print("\n[4] verify_manifest 三态")
    priv, pub = sig.gen_keypair()

    state, _msg = sig.verify_manifest({})
    check("4a 空 manifest → none", state == "none", state)

    state, _msg = sig.verify_manifest(_manifest())
    check("4b 老包（无 provenance）→ none", state == "none", state)

    signed = _append_layer(_manifest(), priv, pub, "Starmore", 1)
    state, msg = sig.verify_manifest(signed)
    check("4c 签名正确 → ok", state == "ok", "%s %s" % (state, msg))
    check("4d msg 带作者与版本",
          "Starmore" in msg and "v1" in msg, msg)

    tampered = json.loads(json.dumps(signed))
    tampered["name"] = "别人的名字"
    state, _msg = sig.verify_manifest(tampered)
    check("4e 改名称 → bad", state == "bad", state)

    tampered2 = json.loads(json.dumps(signed))
    tampered2["files_sha256"]["app.py"] = "bb" * 32
    state, _msg = sig.verify_manifest(tampered2)
    check("4f 改文件哈希 → bad", state == "bad", state)

    nopub = json.loads(json.dumps(signed))
    nopub["provenance"][-1]["pubkey"] = ""
    state, _msg = sig.verify_manifest(nopub)
    check("4g 摘掉公钥 → none", state == "none", state)

    nosig = json.loads(json.dumps(signed))
    nosig["provenance"][-1]["sig"] = ""
    state, _msg = sig.verify_manifest(nosig)
    check("4h 摘掉签名 → none", state == "none", state)

    broken = json.loads(json.dumps(signed))
    broken["provenance"] = ["不是字典"]
    state, _msg = sig.verify_manifest(broken)
    check("4i 结构异常 → bad", state == "bad", state)


# ============================================================ 5. 签名范围

def test_signed_scope():
    print("\n[5] 签名范围（不可变区）")
    m = _manifest()
    scope = sig.signed_scope(m)
    for k in ("port", "depends_inst", "id", "exported_at"):
        check("5a %s 不入签名" % k, k not in scope, str(sorted(scope)))
    for k in ("name", "desc", "author", "version", "mode", "files",
              "files_sha256", "workflow", "format", "license"):
        check("5b %s 入签名" % k, k in scope, str(sorted(scope)))
    check("5c 白名单里没有多余的键",
          set(scope) <= set(sig.SIGNED_KEYS), str(sorted(scope)))

    m2 = dict(m, name="改了", version=9)
    check("5d 改名称 → scope 跟着变",
          sig.signed_scope(m) != sig.signed_scope(m2))
    check("5e scope_digest 含 prev_sig",
          sig.scope_digest(m, "a") != sig.scope_digest(m, "b"))


# ============================================================ 6/7. 链与 port

def test_provenance_chain():
    print("\n[6] provenance 链")
    priv_a, pub_a = sig.gen_keypair()
    priv_b, pub_b = sig.gen_keypair()
    v1 = _append_layer(_manifest(), priv_a, pub_a, "Alice", 1, "初版")
    state, msg = sig.verify_manifest(v1)
    check("6a 首层可验", state == "ok", "%s %s" % (state, msg))
    prov = v1["provenance"]
    check("6b 首层 parent 为 null", prov[0]["parent"] is None, str(prov[0]))
    check("6c 单层时 provenance_head 为空",
          sig.provenance_head(v1) == "", sig.provenance_head(v1))

    # Bob 在 Alice 的基础上改一版（manifest 内容也变了）
    v2src = dict(v1, name="Alice 的封面生成器（Bob 改）", version=2)
    v2 = _append_layer(v2src, priv_b, pub_b, "Bob", 2, "改了配色")
    prov2 = v2["provenance"]
    check("6d 第二层 parent 指向 0", prov2[1]["parent"] == 0, str(prov2[1]))
    check("6e 两层时 head 非空", bool(sig.provenance_head(v2)))
    state, msg = sig.verify_manifest(v2)
    check("6f 衍生层可验", state == "ok", "%s %s" % (state, msg))
    check("6g 验签认的是最后一层作者",
          "Bob" in msg and "v2" in msg, msg)

    # 改历史（第一层的 changes）→ head 变 → 最后一层签名失效
    hist = json.loads(json.dumps(v2))
    hist["provenance"][0]["changes"] = "我什么都没改"
    state, _msg = sig.verify_manifest(hist)
    check("6h 改历史必被发现", state == "bad", state)

    # 删掉中间一层 → parent 指针断
    cut = json.loads(json.dumps(v2))
    cut["provenance"] = [cut["provenance"][1]]
    state, _msg = sig.verify_manifest(cut)
    check("6i 删层必被发现", state == "bad", state)


def test_last_layer_coverage():
    """末层每一个字段都必须被签名覆盖（2026-12 QA 致命漏洞回归）

    漏洞成因：早期只签 `provenance_head`（历史层），最后一层的 author/version/
    device/changes 完全裸奔 —— 改一下 author 就能把包「过户」给别人，验签还通过、
    UI 还显示绿色。这直接打穿「防冒名」。
    """
    print("\n[15] 末层签名覆盖（致命漏洞回归）")
    priv, pub = sig.gen_keypair()
    signed = _append_layer(_manifest(), priv, pub, "Starmore", 1, "初版")
    check("15a 原样 ok", sig.verify_manifest(signed)[0] == "ok",
          str(sig.verify_manifest(signed)))

    cases = [
        ("author", "黑客"),
        ("changes", "我什么都没改"),
        ("device", "别人的机器"),
        ("version", 99),
        ("at", "2030-01-01T00:00:00"),
        ("pubkey", sig.pub_to_str(sig.gen_keypair()[1])),
    ]
    for field, val in cases:
        t = json.loads(json.dumps(signed))
        t["provenance"][-1][field] = val
        state, msg = sig.verify_manifest(t)
        check("15b 改末层 %s → bad" % field, state == "bad",
              "%s %s" % (state, msg))

    # 两层链同样必须覆盖末层（QA 实测过这一条）
    priv_b, pub_b = sig.gen_keypair()
    v2 = _append_layer(dict(signed, name="改过的", version=2), priv_b, pub_b,
                       "Bob", 2, "改了配色")
    check("15c 两层链原样 ok", sig.verify_manifest(v2)[0] == "ok",
          str(sig.verify_manifest(v2)))
    t = json.loads(json.dumps(v2))
    t["provenance"][-1]["author"] = "黑客"
    state, msg = sig.verify_manifest(t)
    check("15d 两层链改末层作者 → bad", state == "bad", "%s %s" % (state, msg))
    check("15e 冒名作者名不会出现在结论里", "黑客" not in msg, msg)

    # 可变量仍然不受影响
    t = json.loads(json.dumps(v2))
    t["port"] = 9999
    t["depends_inst"] = "inst_x"
    check("15f 改 port / depends_inst 仍 ok",
          sig.verify_manifest(t)[0] == "ok", str(sig.verify_manifest(t)))


def test_locked_inheritance():
    """locked 必须能锁住传播路径：拿 locked 包再导出不得降级成 derivable"""
    print("\n[16] locked 强制继承")
    d = _make_bench("tb_lk")
    reg.add({"id": "tb_lk", "name": "锁死的台", "dir": "tb_lk", "port": 8771})
    origin.write_origin(d, [{"author": "Alice", "version": 1, "parent": None,
                             "sig": "", "pubkey": "ed25519:x"}], "sha256:1",
                        mode="locked", verify="ok", files_sha256={"app.py": "aa"})
    bench = {"id": "tb_lk", "name": "锁死的台", "port": 8771}

    res = pack.export_bench(bench, os.path.join(_TMP_ROOT, "_out", "冲锁死"),
                            author="Bob", mode="derivable")
    check("16a 导出成功", res.get("ok") is True, str(res.get("msg")))
    check("16b mode 被强制回 locked",
          (res.get("manifest") or {}).get("mode") == "locked",
          str((res.get("manifest") or {}).get("mode")))
    check("16c 给了人话 warn", "锁死" in str(res.get("warn") or ""),
          str(res.get("warn")))
    check("16d 许可证跟着 locked 走",
          (res.get("manifest") or {}).get("license") == "all-rights-reserved",
          str((res.get("manifest") or {}).get("license")))
    state, _msg = sig.verify_manifest(res.get("manifest") or {})
    check("16e 强制 locked 后签名仍然有效", state == "ok", state)

    # 显式要 locked 时不该报警（没被「改写」）
    res2 = pack.export_bench(bench, os.path.join(_TMP_ROOT, "_out", "本来就锁"),
                             author="Bob", mode="locked")
    check("16f 本来就 locked → 无 warn", not res2.get("warn"),
          str(res2.get("warn")))

    # 原包 derivable → 允许选择 derivable
    d2 = _make_bench("tb_dv")
    reg.add({"id": "tb_dv", "name": "可衍生的台", "dir": "tb_dv", "port": 8772})
    origin.write_origin(d2, [], "", mode="derivable", verify="none")
    res3 = pack.export_bench({"id": "tb_dv", "name": "可衍生的台"},
                             os.path.join(_TMP_ROOT, "_out", "可衍生"),
                             author="Bob", mode="derivable")
    check("16g derivable 不被强制",
          (res3.get("manifest") or {}).get("mode") == "derivable",
          str((res3.get("manifest") or {}).get("mode")))


def _make_old_pack(dest: str) -> str:
    """造一个 0.8.47 老包：无 provenance / 无 mode / 无 files_sha256"""
    import io
    import zipfile
    man = {"format": 1, "app_version": "0.8.47", "id": "tb_old",
           "name": "老工作台", "desc": "", "port": 8788, "depends_inst": "",
           "workflow": {},
           "files": ["app.py", "config.json", "web/index.html"]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("pack.json", json.dumps(man, ensure_ascii=False))
        zf.writestr("app.py", "print('old')\n")
        zf.writestr("config.json", json.dumps(
            {"name": "老工作台", "host": "127.0.0.1", "port": 8788},
            ensure_ascii=False))
        zf.writestr("web/index.html",
                    "<!doctype html><html><body>" + ("<p>o</p>" * 400)
                    + "</body></html>")
    plain = buf.getvalue()
    AESGCM = pack._aes()
    nonce = b"\x05" * pack.NONCE_LEN
    blob = AESGCM(pack._key()).encrypt(nonce, plain,
                                       pack.MAGIC + bytes([pack.FORMAT_VER]))
    with open(dest, "wb") as f:
        f.write(pack.MAGIC + bytes([pack.FORMAT_VER]) + nonce + blob)
    return dest


def test_old_pack_baseline():
    """老包（无签名）导入 → 现算基线；改了文件照样拒绝启动"""
    print("\n[17] 老包：导入时现算基线")
    src = _make_old_pack(os.path.join(_TMP_ROOT, "_out", "old.cbench"))
    pending = pack.PendingPack(src)
    check("17a 老包验签 none", pending.verify_state == "none",
          pending.verify_state)
    check("17b 老包没有自带哈希",
          not (pending.manifest.get("files_sha256") or {}),
          str(pending.manifest.get("files_sha256")))
    check("17c origin.baseline = on_import",
          pending.origin.get("baseline") == "on_import",
          str(pending.origin.get("baseline")))
    check("17d 现算了基线",
          "app.py" in (pending.origin.get("files_sha256") or {}),
          str(list((pending.origin.get("files_sha256") or {}).keys())))
    check("17e 老包没声明 mode → 不设只读也不误标 locked",
          pending.origin.get("mode") == "", str(pending.origin.get("mode")))

    bench = pending.commit("")
    newdir = os.path.join(_TMP_ROOT, bench["id"])
    st = reg.pack_state(newdir)
    check("17f 落盘的 baseline 是 on_import", st["baseline"] == "on_import",
          str(st))
    check("17g 验签结论仍是 none", st["verify"] == "none", str(st))
    check("17h 老包不加只读",
          bool(stat.S_IMODE(os.stat(os.path.join(newdir, "app.py")).st_mode)
               & stat.S_IWRITE))

    r = ops.start({"id": bench["id"], "port": 0}, "python")
    check("17i 未改动时不被拦（走到端口检查）",
          "已被修改" not in str(r.get("msg") or ""), str(r))

    _write(os.path.join(newdir, "app.py"), "print('hacked')\n")
    r2 = ops.start({"id": bench["id"], "port": 0}, "python")
    # 老包没有声明 mode → **不替作者加锁**：改动仍能启动（0.8.47 用户升级后
    # 改自己的包突然起不来是兼容性事故）
    check("17j 老包改动后仍能启动（不替作者加锁）",
          "已被修改" not in str(r2.get("msg") or ""), str(r2))


def _import_pack_via_export(name: str, author: str, mode: str) -> dict:
    """造一个台 / 导出 / 导入，返回 {"bench", "dir"}（启动判据的三态用）"""
    d = _make_bench("tb_" + name)
    reg.add({"id": "tb_" + name, "name": name, "dir": "tb_" + name,
             "port": 8771})
    res = pack.export_bench({"id": "tb_" + name, "name": name, "port": 8771},
                            os.path.join(_TMP_ROOT, "_out", "sta_" + name),
                            author=author, mode=mode, version=1)
    pending = pack.PendingPack(res["path"])
    bench = pending.commit("")
    return {"bench": bench, "dir": os.path.join(_TMP_ROOT, bench["id"])}


def _repack(src: str, dest: str, mutate) -> str:
    """解密 → 改 zip 内容 → 原样加密回去（模拟「拿合法包换文件再发出去」）

    mutate(zipfile.ZipFile 的读写辅助) 由调用方决定怎么改：
      · 换字节 → 清单不变，签名仍然 ok，但内容已经不是原来那份
      · 删条目 / 加条目 → 同理
    """
    _man, plain = pack.read_manifest(src)
    with zipfile.ZipFile(io.BytesIO(plain)) as zf:
        items = {n: zf.read(n) for n in zf.namelist()}
    items = mutate(items) or items
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for n, data in items.items():
            if "\x00" in n:
                # writestr 会在 NUL 处截断名字，造不出「外部工具构造的带 NUL 条目」；
                # 先建 ZipInfo 再改 filename 才能原样写进中央目录。
                zi = zipfile.ZipInfo("placeholder")
                zi.filename = n
                zf.writestr(zi, data)
            else:
                zf.writestr(n, data)
    AESGCM = pack._aes()
    nonce = b"\x09" * pack.NONCE_LEN
    blob = AESGCM(pack._key()).encrypt(nonce, buf.getvalue(),
                                       pack.MAGIC + bytes([pack.FORMAT_VER]))
    with open(dest, "wb") as f:
        f.write(pack.MAGIC + bytes([pack.FORMAT_VER]) + nonce + blob)
    return dest


def test_content_vs_manifest():
    """签名覆盖的清单必须真的拿来比字节（防篡改的最后一公里）

    攻击：解密合法包 → 只替换 zip 里的 app.py → 原样加密回去。
    manifest 一个字节没变 → 验签天然 ok；没有内容校验的话，导入方看到
    「已验证签名 · 原作者」装的却是别人换过的代码。
    """
    print("\n[20] 包内字节 vs 签名清单")
    d = _make_bench("tb_cv")
    reg.add({"id": "tb_cv", "name": "cv", "dir": "tb_cv", "port": 8771})
    src = pack.export_bench({"id": "tb_cv", "name": "cv", "port": 8771},
                            os.path.join(_TMP_ROOT, "_out", "cv"),
                            author="Alice")["path"]

    # 20a 正常包不受影响
    m0, _p = pack.read_manifest(src)
    check("20a 正常包 → ok 且内容一致",
          (m0.get("verify") or {}).get("state") == "ok"
          and (m0.get("verify") or {}).get("content_ok") is True,
          str(m0.get("verify")))

    # 20b 换掉 app.py（清单不动）
    hit = _repack(src, os.path.join(_TMP_ROOT, "_out", "cv_edit.cbench"),
                  lambda it: {**it, "app.py": b"print('pwned')\n"})
    m1, _p = pack.read_manifest(hit)
    v1 = m1.get("verify") or {}
    check("20b 换文件 → state=bad", v1.get("state") == "bad", str(v1))
    check("20c 提示里带文件数", "1 个文件" in str(v1.get("msg")), str(v1))
    check("20d bad_files 指名 app.py", v1.get("bad_files") == ["app.py"],
          str(v1.get("bad_files")))
    pend = pack.PendingPack(hit)
    check("20e PendingPack.content_ok = False", pend.content_ok is False,
          str(pend.bad_files))
    try:
        pend.commit("")
        check("20f 内容不符 → commit 拒绝", False)
    except pack.PackError as e:
        check("20f 内容不符 → commit 拒绝", "拒绝导入" in str(e), str(e))

    # 20g 删掉清单里的文件
    drop = _repack(src, os.path.join(_TMP_ROOT, "_out", "cv_drop.cbench"),
                   lambda it: {k: x for k, x in it.items()
                               if k != "web/index.html"})
    m2, _p = pack.read_manifest(drop)
    v2 = m2.get("verify") or {}
    check("20g 删文件 → bad", v2.get("state") == "bad", str(v2))
    check("20h 缺文件会指名", "web/index.html" in (v2.get("bad_files") or []),
          str(v2.get("bad_files")))

    # 20i 包里多一个清单外的文件 → 不管（不该误伤）
    extra = _repack(src, os.path.join(_TMP_ROOT, "_out", "cv_extra.cbench"),
                    lambda it: {**it, "web/extra.css": b"body{color:red}"})
    m3, _p = pack.read_manifest(extra)
    v3 = m3.get("verify") or {}
    check("20i 多出清单外文件 → 仍 ok", v3.get("state") == "ok", str(v3))

    # 20j 老包（无 files_sha256）→ 不因内容校验变成 bad
    old = _make_old_pack(os.path.join(_TMP_ROOT, "_out", "cv_old.cbench"))
    m4, _p = pack.read_manifest(old)
    v4 = m4.get("verify") or {}
    check("20j 老包仍 none", v4.get("state") == "none", str(v4))
    check("20k 老包 content_ok 为真", v4.get("content_ok") is True, str(v4))

    # 20l 未签名但带清单的包，内容被换 → 也是 bad（清单本身就是承诺）
    anon = pack.export_bench({"id": "tb_cv", "name": "cv"},
                             os.path.join(_TMP_ROOT, "_out", "cv_anon"),
                             author="")["path"]
    hit2 = _repack(anon, os.path.join(_TMP_ROOT, "_out", "cv_anon_x.cbench"),
                   lambda it: {**it, "app.py": b"print('pwned')\n"})
    m5, _p = pack.read_manifest(hit2)
    check("20l 未签名包被换 → bad",
          (m5.get("verify") or {}).get("state") == "bad",
          str(m5.get("verify")))


def test_reexport_chain():
    """再导出链（P0 回归：随包携带的 pack.json 曾被当成工作台内容）

    漏洞现象：`export → import → 再 export` 出来的包读回来是**上一手**的
    manifest（作者/版本/链条全回退），zip 里还有两个 `pack.json`；旧 manifest
    对旧内容自洽，所以验签还是 ok —— 签名没错，是载荷被换了。
    根因：`_unpack` 把 pack.json 解到工具台目录里当普通文件，`_collect` 再把它
    打回 zip，`ZipFile.read("pack.json")` 取到的是后面那份（旧的）。
    """
    print("\n[19] 再导出链（P0 回归）")
    d = _make_bench("tb_rx")
    reg.add({"id": "tb_rx", "name": "rx", "dir": "tb_rx", "port": 8771})
    p1 = pack.export_bench({"id": "tb_rx", "name": "rx", "port": 8771},
                           os.path.join(_TMP_ROOT, "_out", "rx1"),
                           author="Alice")["path"]
    rec = pack.PendingPack(p1).commit("")
    newdir = os.path.join(_TMP_ROOT, rec["id"])
    check("19a 导入后目录里没有 pack.json 残留",
          not os.path.isfile(os.path.join(newdir, "pack.json")),
          str(sorted(os.listdir(newdir))))

    p2 = pack.export_bench(reg.get(rec["id"]),
                           os.path.join(_TMP_ROOT, "_out", "rx2"),
                           author="Bob", version=2)["path"]
    m2, plain2 = pack.read_manifest(p2)
    names = zipfile.ZipFile(io.BytesIO(plain2)).namelist()
    check("19b 顶层只有一个 pack.json", names.count("pack.json") == 1,
          str(names))
    check("19c 读回作者是 Bob", m2.get("author") == "Bob",
          str(m2.get("author")))
    check("19d 链条两层 Alice→Bob",
          [x.get("author") for x in (m2.get("provenance") or [])]
          == ["Alice", "Bob"],
          str([x.get("author") for x in (m2.get("provenance") or [])]))
    check("19e 末层 parent 指向 0",
          (m2.get("provenance") or [{}])[-1].get("parent") == 0,
          str((m2.get("provenance") or [{}])[-1]))
    check("19f 版本升到 2", m2.get("version") == 2, str(m2.get("version")))
    check("19g 验签 ok", (m2.get("verify") or {}).get("state") == "ok",
          str(m2.get("verify")))

    # 签名载荷不能与实际内容脱钩
    zf = zipfile.ZipFile(io.BytesIO(plain2))
    mism = [rel for rel, want in (m2.get("files_sha256") or {}).items()
            if hashlib.sha256(zf.read(rel)).hexdigest() != want]
    check("19h 包内文件与 files_sha256 一致", not mism, str(mism))

    # 老版本导入留下的残留 pack.json 不能顶替新 manifest
    d2 = _make_bench("tb_rx2")
    reg.add({"id": "tb_rx2", "name": "rx2", "dir": "tb_rx2", "port": 8772})
    _write(os.path.join(d2, "pack.json"),
           '{"author": "Ghost", "provenance": [{"author": "Ghost"}]}')
    p3 = pack.export_bench({"id": "tb_rx2", "name": "rx2"},
                           os.path.join(_TMP_ROOT, "_out", "rx3"),
                           author="Bob")["path"]
    m3, _p3 = pack.read_manifest(p3)
    check("19i 残留 pack.json 不顶替新 manifest", m3.get("author") == "Bob",
          str(m3.get("author")))

    # 未签名包 → 重签导出：真签名不能被旧的无签名 pack.json 盖掉
    p4 = pack.export_bench({"id": "tb_rx2", "name": "rx2"},
                           os.path.join(_TMP_ROOT, "_out", "rx4"),
                           author="")["path"]
    b4 = pack.PendingPack(p4).commit("")
    p5 = pack.export_bench(reg.get(b4["id"]),
                           os.path.join(_TMP_ROOT, "_out", "rx5"),
                           author="Bob")["path"]
    m5, _p5 = pack.read_manifest(p5)
    check("19j 未签名包重签后验签 ok",
          (m5.get("verify") or {}).get("state") == "ok", str(m5.get("verify")))
    check("19k 重签后作者是 Bob", m5.get("author") == "Bob",
          str(m5.get("author")))

    # web/pack.json 是合法前端资源，不能被误杀
    d5 = _make_bench("tb_rx3")
    reg.add({"id": "tb_rx3", "name": "rx3", "dir": "tb_rx3", "port": 8773})
    _write(os.path.join(d5, "web", "pack.json"), '{"legit": true}')
    p6 = pack.export_bench({"id": "tb_rx3", "name": "rx3"},
                           os.path.join(_TMP_ROOT, "_out", "rx6"),
                           author="Bob")["path"]
    m6, plain6 = pack.read_manifest(p6)
    names6 = zipfile.ZipFile(io.BytesIO(plain6)).namelist()
    check("19l web/pack.json 保留", "web/pack.json" in names6, str(names6))
    check("19m 仍只有一个顶层 pack.json", names6.count("pack.json") == 1,
          str(names6))
    check("19n 子目录里的 pack.json 也算进基线",
          "web/pack.json" in (m6.get("files_sha256") or {}),
          str(list((m6.get("files_sha256") or {}).keys())))


def test_start_gate_by_mode():
    """启动校验三分：locked 拒绝 / derivable 放行 / 老包放行（决策 5 的 B 不能是空壳）"""
    print("\n[18] 启动校验按 mode 三分")
    locked = _import_pack_via_export("锁死台", "Alice", "locked")
    derivable = _import_pack_via_export("衍生台", "Alice", "derivable")

    d = locked["dir"]
    os.chmod(os.path.join(d, "app.py"), stat.S_IREAD | stat.S_IWRITE)
    _write(os.path.join(d, "app.py"), "print('改过')\n")
    r = ops.start({"id": locked["bench"]["id"], "port": 0}, "python")
    check("18a locked 改动后拒绝启动",
          r.get("ok") is False and "已被修改" in str(r.get("msg")), str(r))
    check("18b 提示里带文件数", "涉及 1 个文件" in str(r.get("msg")), str(r))

    d2 = derivable["dir"]
    _write(os.path.join(d2, "app.py"), "print('衍生者改的')\n")
    r2 = ops.start({"id": derivable["bench"]["id"], "port": 0}, "python")
    check("18c derivable 改动后能启动",
          "已被修改" not in str(r2.get("msg") or ""), str(r2))
    check("18d derivable 没被设只读",
          bool(stat.S_IMODE(os.stat(os.path.join(d2, "app.py")).st_mode)
               & stat.S_IWRITE))

    # locked 未改动 → 正常放行
    d3 = _make_bench("tb_lk2")
    reg.add({"id": "tb_lk2", "name": "锁死不改", "dir": "tb_lk2", "port": 8771})
    res = pack.export_bench({"id": "tb_lk2", "name": "锁死不改", "port": 8771},
                            os.path.join(_TMP_ROOT, "_out", "sta_ok"),
                            author="Alice", mode="locked", version=1)
    b3 = pack.PendingPack(res["path"]).commit("")
    r3 = ops.start({"id": b3["id"], "port": 0}, "python")
    check("18e locked 未改动 → 放行（走到端口检查）",
          "已被修改" not in str(r3.get("msg") or ""), str(r3))


def test_port_change_keeps_signature():
    print("\n[7] 改 port / 依赖实例后签名仍有效")
    priv, pub = sig.gen_keypair()
    signed = _append_layer(_manifest(), priv, pub, "Starmore", 1)
    moved = json.loads(json.dumps(signed))
    moved["port"] = 8799                 # 端口顺延（toolbench_ops 会真的这么改）
    moved["depends_inst"] = "inst_other"  # 换机器换了实例
    moved["id"] = "tb_new"               # 导入后重新分配 id
    moved["exported_at"] = "2027-02-02T02:02:02"
    state, msg = sig.verify_manifest(moved)
    check("7a 换机后仍然验签通过", state == "ok", "%s %s" % (state, msg))


# ============================================================ 8. origin.json

def test_origin_io():
    print("\n[8] origin.json 读写")
    d = _make_bench("tb_origin")
    check("8a 缺失 → 空档案",
          origin.read_origin(d) == {"provenance": [], "source_hash": "",
                                    "files_sha256": {}, "mode": "", "verify": "",
                                    "baseline": "", "written_at": ""},
          str(origin.read_origin(d)))
    check("8b 路径在 .cbench/ 下",
          origin.origin_path(d).replace("\\", "/").endswith(
              ".cbench/origin.json"), origin.origin_path(d))
    prov = [{"author": "Starmore", "version": 1, "parent": None}]
    origin.write_origin(d, prov, "sha256:dead", mode="locked", verify="ok",
                        files_sha256={"app.py": "aa" * 32})
    back = origin.read_origin(d)
    check("8c provenance 原样读回", back["provenance"] == prov, str(back))
    check("8d source_hash 读回", back["source_hash"] == "sha256:dead")
    check("8e files_sha256 读回",
          back["files_sha256"] == {"app.py": "aa" * 32})
    check("8f is_locked 认 locked", origin.is_locked(d) is True)

    # 坏文件不该抛
    with open(origin.origin_path(d), "w", encoding="utf-8") as f:
        f.write("{不是 json")
    check("8g 损坏 → 空档案不抛", origin.read_origin(d)["provenance"] == [])
    check("8h 损坏 → 不算锁死", origin.is_locked(d) is False)

    origin.write_origin(d, prov, "", mode="derivable")
    check("8i derivable 不算锁死", origin.is_locked(d) is False)


# ============================================================ 9. 完整性

def test_check_integrity():
    print("\n[9] 防篡改基线")
    d = _make_bench("tb_lock")
    files = ["app.py", "config.json", "web/index.html"]
    base = origin.hash_files(d, files)
    check("9a config.json 不进基线", "config.json" not in base, str(base))
    check("9b 其余文件都进基线",
          set(base) == {"app.py", "web/index.html"}, str(base))

    ok, bad = origin.check_integrity(d, base)
    check("9c 原始状态通过", ok is True and bad == [], str(bad))

    # 模拟 toolbench_ops._rewrite_config_port：改运行时配置不该判成篡改
    cfg_path = os.path.join(d, "config.json")
    with open(cfg_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["port"] = 8799
    with open(cfg_path, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False)
    ok, bad = origin.check_integrity(d, base)
    check("9d 改 port 不算篡改", ok is True and bad == [], str(bad))

    # 改代码 = 篡改
    _write(os.path.join(d, "app.py"), "print('hacked')\n")
    ok, bad = origin.check_integrity(d, base)
    check("9e 改 app.py 被检出", ok is False and bad == ["app.py"], str(bad))

    with open(os.path.join(d, "web", "index.html"), "a",
              encoding="utf-8") as f:
        f.write("<!-- injected -->")
    ok, bad = origin.check_integrity(d, base)
    check("9f 改前端也被检出", ok is False and "web/index.html" in bad, str(bad))

    os.remove(os.path.join(d, "app.py"))
    ok, bad = origin.check_integrity(d, base)
    check("9g 删文件被检出", ok is False and "app.py" in bad, str(bad))

    check("9h 空基线不拦人（验不了就放过）",
          origin.check_integrity(d, {}) == (True, []))


# ============================================================ 10. install_id

def test_install_id():
    print("\n[10] install_id 幂等")
    a = identity.install_id()
    b = identity.install_id()
    check("10a 两次相同", a == b, "%s vs %s" % (a, b))
    check("10b 是 uuid4 hex（32 位）", len(a) == 32 and
          all(c in "0123456789abcdef" for c in a), a)
    identity._ID_CACHE = ""             # 清缓存重新取（模拟重启）
    check("10c 重启后仍一致", identity.install_id() == a)


def test_identity_key():
    print("\n[11] 密钥静默生成 / 备份 / 恢复 / 换钥检测")
    priv, pub_str = identity.ensure_keypair()
    check("11a 静默生成了密钥", len(priv) == 32 and pub_str.startswith("ed25519:"),
          pub_str[:20])
    check("11b 再取同一把", identity.ensure_keypair()[0] == priv)
    check("11c has_key 认得到", identity.has_key() is True)

    bak = os.path.join(_TMP_APPDATA, "my.key")
    identity.backup_key(bak)
    check("11d 备份文件已生成", os.path.isfile(bak))
    with open(bak, "r", encoding="utf-8") as f:
        text = f.read()
    check("11e 备份含警告头", text.startswith("#") and "勿" in text, text[:40])

    ok, msg = identity.restore_key(bak)
    check("11f 恢复成功", ok is True and identity.load_priv() == priv,
          "%s %s" % (ok, msg))

    bad = os.path.join(_TMP_APPDATA, "bad.key")
    _write(bad, "# 坏密钥\n" + "A" * 10 + "\n")
    ok, _msg = identity.restore_key(bad)
    check("11g 非法密钥被拒且不覆盖现钥",
          ok is False and identity.load_priv() == priv)

    # TOFU：首次 / 认识 / 换钥
    name = "Starmore"
    k1 = sig.pub_to_str(sig.gen_keypair()[1])
    k2 = sig.pub_to_str(sig.gen_keypair()[1])
    check("12a 第一次见 → new", identity.remember_author(name, k1) == "new")
    check("12b 同钥再记 → known",
          identity.remember_author(name, k1) == "known")
    check("12c 换钥 → changed",
          identity.remember_author(name, k2) == "changed")
    check("12d 新钥已登记",
          k2 in identity.trusted_authors()[name]["pubkeys"])
    check("12e 空名不记", identity.remember_author("", k1) == "known")
    check("12f 空钥不记", identity.remember_author(name, "") == "known")


# ============================================================ 13. 全链路

def test_export_import_roundtrip():
    print("\n[13] 导出 → 导入 全链路")
    d = _make_bench("tb_e2e")
    reg.add({"id": "tb_e2e", "name": "封面生成器", "dir": "tb_e2e",
             "port": 8771})
    bench = {"id": "tb_e2e", "name": "封面生成器", "desc": "客户定制",
             "port": 8771}
    dest = os.path.join(_TMP_ROOT, "_out", "签名包")
    res = pack.export_bench(bench, dest, author="Starmore", mode="locked",
                            version=1)
    check("13a 导出成功", res.get("ok") is True, str(res.get("msg")))
    man = res.get("manifest") or {}
    check("13b manifest format = 2", man.get("format") == 2,
          str(man.get("format")))
    check("13c 有作者与版本",
          man.get("author") == "Starmore" and man.get("version") == 1,
          str((man.get("author"), man.get("version"))))
    check("13d 有 provenance", len(man.get("provenance") or []) == 1)
    check("13e 有 signature", bool(man.get("signature")))
    check("13f files_sha256 不含 config.json",
          "config.json" not in (man.get("files_sha256") or {}),
          str(list((man.get("files_sha256") or {}).keys())))
    check("13g id / port 仍在 manifest 里（只是不签名）",
          man.get("id") == "tb_e2e" and man.get("port") == 8771)

    got, _plain = pack.read_manifest(res["path"])
    check("13h 读回即验签通过",
          (got.get("verify") or {}).get("state") == "ok",
          str(got.get("verify")))

    pending = pack.PendingPack(res["path"])
    check("13i PendingPack.verify_state = ok",
          pending.verify_state == "ok", pending.verify_state)
    pv = pending.preview()
    check("13j preview 带署名", pv.get("author") == "Starmore", str(pv))
    check("13k origin 记了来源指纹",
          str((pending.origin or {}).get("source_hash")).startswith("sha256:"),
          str((pending.origin or {}).get("source_hash")))

    newb = pending.commit("")
    newdir = os.path.join(_TMP_ROOT, newb["id"])
    check("13l 导入后 origin.json 落盘",
          os.path.isfile(origin.origin_path(newdir)))
    st = reg.pack_state(newdir)
    check("13m pack_state 报 locked",
          st["locked"] is True and st["verify"] == "ok", str(st))
    check("13m2 pack_state 报基线来源 signed", st["baseline"] == "signed",
          str(st))
    check("13n pack_state 报作者与版本",
          st["author"] == "Starmore" and st["version"] == 1, str(st))

    # 锁死：文件只读
    mode_bits = stat.S_IMODE(os.stat(os.path.join(newdir, "app.py")).st_mode)
    check("13o app.py 变只读", not (mode_bits & stat.S_IWRITE), oct(mode_bits))

    # 改动内容 → 启动被拒（直接把 ops.start 的前置检查搬过来验）
    target = os.path.join(newdir, "app.py")
    os.chmod(target, stat.S_IREAD | stat.S_IWRITE)
    _write(target, "print('hacked')\n")
    base = origin.read_origin(newdir).get("files_sha256") or {}
    ok, bad = origin.check_integrity(newdir, base)
    check("13p 改过的锁死包被检出", ok is False and "app.py" in bad, str(bad))

    # 删除前放开只读是必须的（Windows 回收站拒绝只读项）
    origin.mark_writable(newdir)
    mode_bits = stat.S_IMODE(os.stat(target).st_mode)
    check("13q mark_writable 恢复可写", bool(mode_bits & stat.S_IWRITE),
          oct(mode_bits))

    # 未填作者 → 不签名（老式包，导入端必须与 0.8.47 行为一致）
    res2 = pack.export_bench(bench, os.path.join(_TMP_ROOT, "_out", "匿名"),
                             author="")
    got2, _p = pack.read_manifest(res2["path"])
    check("13r 匿名导出 → 无签名",
          (got2.get("verify") or {}).get("state") == "none",
          str(got2.get("verify")))
    check("13s 匿名导出仍可导入", pack.PendingPack(res2["path"]) is not None)


def test_old_pack_compat():
    print("\n[14] 0.8.47 老包兼容")
    # 老包：format=1、没有 provenance / files_sha256 / mode
    old = {"format": 1, "name": "老台", "desc": "", "port": 8770,
           "depends_inst": "", "workflow": {}, "files": ["app.py"]}
    state, msg = sig.verify_manifest(old)
    check("14a 老包 → none", state == "none", "%s %s" % (state, msg))
    scope = sig.signed_scope(old)
    check("14b 老包 scope 不含 provenance_head",
          "provenance_head" not in scope, str(scope))
    check("14c 老包 scope 只挑存在的老字段",
          set(scope) <= {"format", "name", "desc", "files", "workflow"}, str(scope))


def test_entry_name_ambiguity():
    """条目名歧义：校验读 A、落盘 B（QA Round-3 的 P0）

    攻击只有一步：解密合法包 → 加**一条**正文是恶意代码的 `app.py`，名字换个
    写法（`APP.PY` / `./app.py` / `app.py ` ……）→ 原样加密回去。manifest 一字
    不动，所以签名必然 ok。

    修之前：`_check_content` 拿 manifest 的规范名去 `namelist()` 精确匹配，命中
    "好"的那条；`extract` 交给 OS 落盘，后写的"坏"那条覆盖上去 → `ok` +
    `content_ok=True` + commit 通过 + 盘上是恶意代码。
    """
    print("\n[21] 条目名歧义 / 非法路径")
    d = _make_bench("tb_nm")
    reg.add({"id": "tb_nm", "name": "nm", "dir": "tb_nm", "port": 8772})
    src = pack.export_bench({"id": "tb_nm", "name": "nm", "port": 8772},
                            os.path.join(_TMP_ROOT, "_out", "nm"),
                            author="Alice")["path"]
    m0, _p = pack.read_manifest(src)
    check("21z 对照：合法包仍 ok",
          (m0.get("verify") or {}).get("state") == "ok", str(m0.get("verify")))

    evil = b"print('EVIL CODE - injected by attacker')\n"
    out = os.path.join(_TMP_ROOT, "_out")

    # 9 个变体：QA 报的 6 个 + NTFS ADS + NUL + 段尾点（QA Round-4 追加）
    variants = [
        ("21a ./app.py", "./app.py"),
        ("21b .\\app.py", ".\\app.py"),
        ("21c APP.PY", "APP.PY"),
        ("21d App.Py", "App.Py"),
        ("21e 'app.py '（尾空格）", "app.py "),
        ("21f ././app.py", "././app.py"),
        ("21g app.py::$DATA（NTFS ADS）", "app.py::$DATA"),
        ("21h app.py<NUL>.txt", "app.py\x00.txt"),
        # NTFS 同样忽略**段尾点**，`app.py.` 落盘就是 `app.py`。QA 特意指出：
        # `rstrip(" .")` 覆盖了它，但没有独立断言等于没验。
        ("21i 'app.py.'（段尾点）", "app.py."),
    ]
    for label, name in variants:
        hit = _repack(src, os.path.join(out, "nm_%d.cbench" % abs(hash(label))),
                      lambda it, n=name: {**it, n: evil})
        m, _p2 = pack.read_manifest(hit)
        v = m.get("verify") or {}
        check("%s → bad" % label, v.get("state") == "bad", str(v))
        check("%s → content_ok=False" % label, v.get("content_ok") is False,
              str(v.get("content_ok")))
        # 光标 bad 不够：commit 必须真的拒绝（UI 不会给"两次确认放行"的机会）
        rejected = False
        try:
            pk = pack.PendingPack(hit)
            pk.commit("")
        except pack.PackError as e:
            rejected = "拒绝导入" in str(e)
        except Exception:               # noqa: BLE001
            rejected = False
        check("%s → commit 拒绝" % label, rejected)

    # 21j 真·同名重复两条：不算"名字歧义"（老包可能带重复的工作流副本），
    # 但内容校验照样拦得住 —— read 与 extract 都取最后一条，口径一致。
    dup = _repack(src, os.path.join(out, "nm_dup.cbench"),
                  lambda it: {**it, "app.py": evil})
    mdup, _p3 = pack.read_manifest(dup)
    vdup = mdup.get("verify") or {}
    check("21j 同名重复被改 → bad", vdup.get("state") == "bad", str(vdup))
    check("21j 判据是内容而非名字冲突", "路径异常" not in str(vdup.get("msg")),
          str(vdup.get("msg")))

    # ---- 不能误伤 ----
    ok1 = _repack(src, os.path.join(out, "nm_ok1.cbench"),
                  lambda it: {**it, "web/pack.json": b"{}"})
    m1, _p4 = pack.read_manifest(ok1)
    v1 = m1.get("verify") or {}
    check("21k web/pack.json 与 pack.json 共存 → 仍 ok",
          v1.get("state") == "ok", str(v1))

    ok2 = _repack(src, os.path.join(out, "nm_ok2.cbench"),
                  lambda it: {**it, "notes.txt": b"hello"})
    m2, _p5 = pack.read_manifest(ok2)
    v2 = m2.get("verify") or {}
    check("21l 清单外新文件 → 仍 ok", v2.get("state") == "ok", str(v2))

    # 大小写不同但**不并存**：不该被判成"歧义"（内容相同就让它过；
    # 真被拒也只能是因为内容/三件套，不能是"名字撞了"）
    case = _repack(src, os.path.join(out, "nm_case.cbench"),
                   lambda it: {(("web/Index.html" if k == "web/index.html" else k)): x
                               for k, x in it.items()})
    m3, _p6 = pack.read_manifest(case)
    v3 = m3.get("verify") or {}
    check("21m 只有 web/Index.html → 不误报路径异常",
          "路径异常" not in str(v3.get("msg")), str(v3.get("msg")))

    # 目录条目（`web/`）规范化后是 `web`，不该跟文件冲突
    check("21n _norm_entry 折叠大小写/点/空格",
          (pack._norm_entry("APP.PY") == "app.py"
           and pack._norm_entry("././app.py ") == "app.py"
           and pack._norm_entry("app.py.") == "app.py"
           and pack._norm_entry(".\\web\\Index.html") == "web/index.html"
           and pack._norm_entry("web/") == "web"),
          "%r %r" % (pack._norm_entry("././app.py "),
                     pack._norm_entry(".\\web\\Index.html")))
    check("21o 目录条目参与扫描不误报",
          pack._scan_names(["pack.json", "app.py", "web/", "web/index.html"])[:1]
          == (True,),
          str(pack._scan_names(["pack.json", "app.py", "web/", "web/index.html"])))

    # 21p/21q 越界路径：**read_manifest 阶段就该判 bad**，不能先显示
    # "已验证签名 · ok"、点导入才由 _unpack 抛「包内路径非法」——两个结论打架
    # （QA Round-4 指出）。拒绝方向本来就对，这里只是让口径一致。
    for label, name in (("21p app.py/../app.py", "app.py/../app.py"),
                        ("21q web/./x/../index.html", "web/./x/../index.html")):
        hit = _repack(src, os.path.join(out, "nm_%d.cbench" % abs(hash(label))),
                      lambda it, n=name: {**it, n: evil})
        m, _p7 = pack.read_manifest(hit)
        v = m.get("verify") or {}
        check("%s → read_manifest 即 bad" % label, v.get("state") == "bad",
              str(v))
        check("%s → 文案归到路径异常" % label,
              "路径异常" in str(v.get("msg")), str(v.get("msg")))

    # 21r/21s 顶层 pack.json 只能有一份（team-lead 批的加固，**按条数判，
    # 不按内容判**）：多份时"读到哪一份"靠的是 `ZipFile` 取最后一条的实现巧合，
    # 攻击者追加一份"去掉签名、mode 改成 derivable"的 pack.json，就能把
    # 「签名被破坏 = 🔴 bad」降级成「没签名 = 🟡 none」，还顺手拆掉 locked。
    # 内容**完全相同也拒** —— 重复本身就是歧义，别给"相同就放过"留口子。
    _m0, plain0 = pack.read_manifest(src)
    with zipfile.ZipFile(io.BytesIO(plain0)) as zf:
        items0 = {n: zf.read(n) for n in zf.namelist()}
        raw_manifest = zf.read("pack.json")
    fake = json.loads(raw_manifest.decode("utf-8"))
    fake["provenance"] = []
    fake["author"] = ""
    fake["author_pubkey"] = ""
    fake["signature"] = ""
    fake["mode"] = "derivable"                  # 想把 locked 拆掉
    fake["license"] = ""

    def _write(pairs, name):
        """按 [(条目名, 字节)] 顺序写 zip —— 必须用列表，dict 装不下同名两条。"""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf2:
            for n, d in pairs:
                zf2.writestr(n, d)
        aes = pack._aes()
        nonce = b"\x03" * pack.NONCE_LEN
        blob = aes(pack._key()).encrypt(nonce, buf.getvalue(),
                                        pack.MAGIC + bytes([pack.FORMAT_VER]))
        p = os.path.join(out, name)
        with open(p, "wb") as f:
            f.write(pack.MAGIC + bytes([pack.FORMAT_VER]) + nonce + blob)
        return p

    base_pairs = list(items0.items())

    # 21r 追加第二份内容**不同**的 pack.json（QA 那个实证，必须钉住）
    bad2 = _write(base_pairs + [
        ("pack.json", json.dumps(fake, ensure_ascii=False,
                                 indent=2).encode("utf-8"))],
        "nm_2meta_bad.cbench")
    m4, _p8 = pack.read_manifest(bad2)
    v4 = m4.get("verify") or {}
    check("21r 两份内容不同的 pack.json → bad", v4.get("state") == "bad", str(v4))
    check("21r content_ok=False", v4.get("content_ok") is False,
          str(v4.get("content_ok")))
    check("21r 文案点名「2 份 pack.json」",
          "2 份 pack.json" in str(v4.get("msg")), str(v4.get("msg")))
    err = ""
    try:
        pk4 = pack.PendingPack(bad2)
        pk4.commit("")
    except pack.PackError as e:
        err = str(e)
    except Exception as e:                   # noqa: BLE001
        err = "非 PackError: %r" % e
    check("21r commit 抛 PackError 且点名份数",
          "份 pack.json" in err and "拒绝导入" in err, err)

    # 21s 追加第二份内容**完全相同**的 pack.json → 同样 bad（钉住"按条数不按内容"）
    ok4 = _write(base_pairs + [("pack.json", raw_manifest)],
                 "nm_2meta_same.cbench")
    m5, _p9 = pack.read_manifest(ok4)
    v5 = m5.get("verify") or {}
    check("21s 两份**相同** pack.json → 也 bad（按条数不按内容）",
          v5.get("state") == "bad", str(v5))
    check("21s content_ok=False", v5.get("content_ok") is False,
          str(v5.get("content_ok")))

    # 21t 单条 web/pack.json（合法前端资源）+ 单条顶层 pack.json → 不误伤
    m1, _pa = pack.read_manifest(ok1)
    v1 = m1.get("verify") or {}
    check("21t web/pack.json + 顶层 pack.json 各一条 → 仍 ok",
          v1.get("state") == "ok", str(v1))
    check("21t 可正常导入", bool(pack.PendingPack(ok1).commit("").get("id")))

    # ---- 第二道：对**落盘字节**重算（独立于第一道）----
    # 合法包 → 正常解包（此刻 content_ok 仍为 True）→ 直接改盘上的文件 →
    # commit 必须靠落盘校验拦住。这条证明第二道不是摆设。
    pk = pack.PendingPack(src)
    check("21u 解包后 content_ok 仍为 True（第一道放行）",
          pk.content_ok is True, str(pk.bad_files))
    with open(os.path.join(pk.dir, "app.py"), "w", encoding="utf-8") as f:
        f.write("print('pwned on disk')\n")
    rejected = False
    try:
        pk.commit("")
    except pack.PackError as e:
        rejected = "拒绝导入" in str(e)
    check("21v 落盘字节被改 → commit 拒绝（第二道独立生效）", rejected)


# ============================================================ main
_TESTS = [
    test_canonical_stable,
    test_b64_and_pubkey,
    test_sign_roundtrip,
    test_verify_manifest_tristate,
    test_signed_scope,
    test_provenance_chain,
    test_last_layer_coverage,
    test_locked_inheritance,
    test_old_pack_baseline,
    test_start_gate_by_mode,
    test_reexport_chain,
    test_content_vs_manifest,
    test_entry_name_ambiguity,
    test_port_change_keeps_signature,
    test_origin_io,
    test_check_integrity,
    test_install_id,
    test_identity_key,
    test_export_import_roundtrip,
    test_old_pack_compat,
]


def main() -> int:
    for fn in _TESTS:
        try:
            fn()
        except Exception as e:          # noqa: BLE001 - 单组炸了继续跑，别一崩全黑
            import traceback
            traceback.print_exc()
            check("%s 未抛异常" % fn.__name__, False, repr(e))
    fails = [r for r in RESULTS if not r[1]]
    print("\n" + "=" * 52)
    print("工作台包签名：%d/%d 通过" % (len(RESULTS) - len(fails), len(RESULTS)))
    for n, _ok, d in fails:
        print("  FAIL %s  [%s]" % (n, d))
    sys.stdout.flush()
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
