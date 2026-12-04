# -*- coding: utf-8 -*-
"""工作台包的数字签名与验签（0.8.48 `.workbench` 版权保护）

这个模块解决什么问题
--------------------
`.workbench` 是自研 AES-256-GCM 容器：改一个字节就打不开。但**能打开不等于可信**
——口令是内置在 exe 里的，谁想解都能解出来，然后打一个自己的包传出去。
所以两件事必须分开：

  · 加密 → 解决「传输中坏了/被随手改」（已有，见 toolbench_pack）
  · 签名 → 解决「谁发的、内容是不是他发的那份」（本模块）

本模块只用 Ed25519 非对称签名：公钥随包走，私钥留在作者本机。全离线验证，
没有服务端、没有吊销列表（设计决策 3）。它**不阻止**别人照抄重做一个
（设计决策 1 已明确放弃防扩散），只保证「冒名」和「偷改」能被发现。

为什么签名范围要挑着切（设计决策 11）
------------------------------------
`port` / `depends_inst` / `id` / `exported_at` 是**换机器必然变**的字段：
同一个包在 A 机绑 8770，到 B 机端口被占就顺延成 8771 并改写 config.json。
把它们纳入签名的话，每次正常启动都会「验签失败」——签名就成了每天误报的噪音，
用户学会的第一件事是忽略警告，防篡改也就等于没有。所以 SIGNED_KEYS 只覆盖
**不可变区**：作者、版本、模式、文件清单与哈希、工作流元数据。

provenance 链（设计决策 2）
--------------------------
每层改动一条记录，`parent` 指向上一条在数组里的下标（首条为 None）。
第 i 层的 `sig` 覆盖 `scope_digest(manifest, prev_sig)`，prev_sig 是第 i-1 层的
sig。被签的内容有两块跟链有关：

  · `provenance_last`（末层本体，去掉 sig 字段）—— 末层是 UI 显示
    「已验证签名 · 作者 v版本」的来源，必须逐字段受保护；
  · `provenance_head` = 历史层（除末层）的摘要 —— 最后一层的签名因此**间接
    锚定整条链**：改任何一层的历史字段 → head 变 → 末层 scope 变 → 验签失败。

局限（写在这里免得后面的人踩）：我们没有历史版本的 manifest，所以只能重验
**最后一层**（早期层当初是对另一份 manifest 签的，那份已经不存在了）。上面的
哈希链就是为了在「不保存历史 manifest」的前提下仍然能防住「改历史」。

本模块**禁止 import PySide6**：要能在没有 Qt 的环境里跑测试。
"""
import base64
import hashlib
import json

# 参与签名的键（**白名单**，不是黑名单：以后加字段必须显式列进来，
# 免得顺手加了个运行时字段就把签名搞成永远验不过）
#
# `provenance_head` / `provenance_last` 是**推导值**（签名与验签两边都重算），
# 不在 manifest 里存，见同名函数。缺了 provenance_last 是致命的：UI 显示的
# 作者名读的正是最后一层的 author，而它一旦不受签名约束，攻击者改这一个字段
# 就能把包「过户」到自己名下、验签还照样通过（2026-12 QA 实测复现）。
SIGNED_KEYS = (
    "format", "name", "desc", "author", "author_device", "version", "mode",
    "license", "files", "files_sha256", "workflow",
    "provenance_head", "provenance_last",
)

_PUB_PREFIX = "ed25519:"
_PUB_RAW_LEN = 32
_SIG_RAW_LEN = 64
_PRIV_RAW_LEN = 32

_B64_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                 "abcdefghijklmnopqrstuvwxyz"
                 "0123456789-_")


# ------------------------------------------------------------------ 序列化

def canonical(obj) -> bytes:
    """规范化序列化：**签名的唯一事实来源**

    必须是确定性的——键排序、无多余空格、中文不转义。同一个 dict 在任何机器、
    任何 Python 版本上都要产出同一串字节，否则「作者签名、别人验签」必然失败。
    """
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def b64e(raw: bytes) -> str:
    """urlsafe base64，去掉尾部 '='（塞进 JSON 更短、不会和路径字符打架）"""
    return base64.urlsafe_b64encode(bytes(raw or b"")).decode("ascii").rstrip("=")


def b64d(s: str) -> bytes:
    """还原 urlsafe base64（补回填充）；非法输入抛 ValueError

    为什么不直接用 `base64.urlsafe_b64decode`：它默认**丢弃**非字母表字符，
    `"!!!"` 会安安静静解出 `b""`。签名校验里这种「安静的成功」最危险——
    一个坏掉的公钥会变成空公钥，错误信息指向完全不相干的地方。所以先自己
    校验字符集与长度，再解码。
    """
    if not isinstance(s, str):
        raise ValueError("不是合法的 base64 字符串")
    txt = s.strip()
    if not txt:
        return b""                  # 空串 ⇄ b""（b64e/b64d 互逆，含空值）
    # 宽容标准 base64 的 +/（手工抄写/别的工具导出的字符串），统一换成 urlsafe
    txt = txt.replace("+", "-").replace("/", "_")
    if len(txt) % 4 == 1 or any(c not in _B64_CHARS for c in txt):
        raise ValueError("不是合法的 base64 字符串")
    pad = (-len(txt)) % 4
    try:
        return base64.urlsafe_b64decode(txt + "=" * pad)
    except Exception as e:          # noqa: BLE001 - 统一收敛成 ValueError
        raise ValueError("不是合法的 base64 字符串") from e


# ------------------------------------------------------------------ 密钥

def _ed25519():
    """惰性导入 cryptography（缺依赖时给出人话错误，而不是 ImportError 栈）"""
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PrivateKey, Ed25519PublicKey)
        from cryptography.hazmat.primitives import serialization
        return Ed25519PrivateKey, Ed25519PublicKey, serialization
    except Exception as e:          # noqa: BLE001
        raise RuntimeError("缺少签名组件（cryptography），无法签名工作台包") from e


def gen_keypair() -> tuple:
    """生成密钥对 → (priv_32bytes, pub_32bytes)

    用 Raw 格式（不给口令、不用 PEM）——密钥最终由 cbench_identity 存进
    DPAPI 或明文文件，多一层 PEM 封装只增加出错面。
    """
    Ed25519PrivateKey, _Pub, serialization = _ed25519()
    key = Ed25519PrivateKey.generate()
    priv = key.private_bytes(serialization.Encoding.Raw,
                             serialization.PrivateFormat.Raw,
                             serialization.NoEncryption())
    pub = key.public_key().public_bytes(serialization.Encoding.Raw,
                                        serialization.PublicFormat.Raw)
    return bytes(priv), bytes(pub)


def pub_from_priv(priv_bytes: bytes) -> bytes:
    """从私钥推出公钥（本机只有一个私钥文件，公钥每次现算，不单独存）"""
    Ed25519PrivateKey, _Pub, serialization = _ed25519()
    raw = bytes(priv_bytes or b"")
    if len(raw) != _PRIV_RAW_LEN:
        raise ValueError("签名私钥长度必须是 32 字节")
    key = Ed25519PrivateKey.from_private_bytes(raw)
    return bytes(key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw))


def pub_to_str(pub) -> str:
    """公钥 → "ed25519:<b64>"（算法前缀写死在字符串里，将来换算法可共存）"""
    return _PUB_PREFIX + b64e(bytes(pub or b""))


def str_to_pub(s: str) -> bytes:
    """解析 "ed25519:<b64>" → 32 字节公钥；格式不对抛 ValueError"""
    txt = str(s or "").strip()
    if not txt.startswith(_PUB_PREFIX):
        raise ValueError("公钥格式不是 ed25519:...")
    raw = b64d(txt[len(_PUB_PREFIX):])
    if len(raw) != _PUB_RAW_LEN:
        raise ValueError("公钥长度不合法")
    return raw


def sign(priv_bytes: bytes, msg: bytes) -> str:
    """签名 → "ed25519:<b64>"（64 字节裸签名）"""
    Ed25519PrivateKey, _Pub, serialization = _ed25519()
    raw = bytes(priv_bytes or b"")
    if len(raw) != _PRIV_RAW_LEN:
        raise ValueError("签名私钥长度必须是 32 字节")
    key = Ed25519PrivateKey.from_private_bytes(raw)
    sig = key.sign(bytes(msg or b""))
    return _PUB_PREFIX + b64e(sig)


def verify(pub_str: str, msg: bytes, sig_str: str) -> bool:
    """验签：**任何异常一律 False**

    刻意不抛异常：这个函数在导入流程的关键路径上，调用方只需要知道
    「过 / 不过」。抛异常会让「包被人动过」和「程序有 bug」长得一模一样，
    用户拿到的报错就不可读了。
    """
    try:
        _Priv, Ed25519PublicKey, serialization = _ed25519()
        pub_raw = str_to_pub(pub_str)
        sig_txt = str(sig_str or "").strip()
        if not sig_txt.startswith(_PUB_PREFIX):
            return False
        sig_raw = b64d(sig_txt[len(_PUB_PREFIX):])
        if len(sig_raw) != _SIG_RAW_LEN:
            return False
        key = Ed25519PublicKey.from_public_bytes(pub_raw)
        key.verify(sig_raw, bytes(msg or b""))
        return True
    except Exception:               # noqa: BLE001 - 见 docstring
        return False


# ------------------------------------------------------------------ 签名范围

def provenance_head(manifest) -> str:
    """历史层（除最后一层）的摘要 —— 把整条链压成 32 字节锚点

    只在**签名时和验签时都重算**，manifest 里存的那份仅作留档：
    要是信 manifest 里的字段，攻击者改完历史顺手改掉这个字段就绕过去了。
    """
    prov = (manifest or {}).get("provenance") if isinstance(manifest, dict) else None
    if not isinstance(prov, list) or len(prov) < 2:
        return ""                   # 首层没有历史
    base = [p for p in prov[:-1] if isinstance(p, dict)]
    return "sha256:" + b64e(hashlib.sha256(canonical(base)).digest())


def provenance_last(manifest) -> dict:
    """最后一层 provenance 的可见内容（**去掉 sig 字段**）

    为什么必须把它签进去：UI 显示的「已验证签名 · 作者 v版本」读的就是这一层。
    只签 `provenance_head`（历史层）的话，最后一层的 `author` / `version` /
    `device` / `changes` 完全裸奔 —— 改一下 author 就能把包过户给任何人，
    验签还通过、界面还是绿的。这是 2026-12 QA 实测出来的致命漏洞。

    为什么 pop 掉 sig：签名那一刻这一层还没有 sig（正在算），验签那一刻已经有了。
    两边必须看到同一份字节，所以统一剔除。`pubkey` **保留**——它属于身份，
    必须受签名保护（否则可以换成别人的公钥再伪造下游签名）。

    维护提醒：这里是**整层照抄**，所以以后往层里加任何字段都自动进签名（这是
    安全的方向）。如果哪天要加一个「允许事后变」的字段，必须在这里显式剔除，
    否则老签名会集体失效。
    """
    prov = (manifest or {}).get("provenance") if isinstance(manifest, dict) else None
    if not isinstance(prov, list) or not prov:
        return {}
    last = prov[-1]
    if not isinstance(last, dict):
        return {}
    return {k: v for k, v in last.items() if k != "sig"}


def signed_scope(manifest) -> dict:
    """从 manifest 里挑出**参与签名**的那部分（白名单）

    provenance_head / provenance_last 是推导值（见各自注释），不取 manifest
    里存的那份。`port` / `depends_inst` / `id` / `exported_at` 不在白名单里 ——
    见模块头。
    """
    m = manifest if isinstance(manifest, dict) else {}
    out = {}
    for k in SIGNED_KEYS:
        if k == "provenance_head":
            if "provenance" in m:
                out[k] = provenance_head(m)
            continue
        if k == "provenance_last":
            if "provenance" in m:
                out[k] = provenance_last(m)
            continue
        if k in m:
            out[k] = m[k]
    return out


def scope_digest(manifest, prev_sig) -> bytes:
    """被签名的那串字节：本层可见内容 + 前一层签名（把链串起来）"""
    return canonical({"scope": signed_scope(manifest),
                      "prev_sig": str(prev_sig or "")})


def sign_manifest(manifest: dict, priv, pub, prev_sig: str = "") -> dict:
    """给 manifest **最后一层** provenance 签名，返回新 manifest（不改入参）

    调用顺序（toolbench_pack.export_bench 负责）：先 append 本层 provenance
    （author/version/device/parent/at/changes，**不含 sig**），再调本函数。
    prev_sig 由调用方从「上一层的 sig」传进来（首层传空串）。
    没有 provenance 层 / 没给私钥 → 原样返回（对应「匿名导出」，见 export_bench）。
    """
    m = dict(manifest or {})
    prov = [dict(p) if isinstance(p, dict) else p
            for p in (m.get("provenance") or [])]
    pub_str = pub_to_str(pub) if isinstance(pub, (bytes, bytearray)) \
        else str(pub or "")
    if not prov or not isinstance(prov[-1], dict) or not pub_str or not priv:
        return m
    m["provenance"] = prov           # 让 signed_scope 能算 provenance_head
    m["author_pubkey"] = pub_str     # 便利镜像；验签一律以 provenance 里的为准
    prov[-1]["pubkey"] = pub_str
    sig = sign(priv, scope_digest(m, prev_sig))
    prov[-1]["sig"] = sig
    m["provenance"] = prov
    m["signature"] = sig             # 便利镜像（UI 快速判断「有没有签过」）
    return m


def verify_manifest(manifest) -> tuple:
    """验签 → (state, msg)

    state ∈ "ok" | "none" | "bad"：
      · "none"：manifest 里没有签名记录 → 0.8.47 老包，或签名被摘掉了。
        允许导入，但 UI 必须标黄「来源未经验证」（设计决策 4）。
      · "bad"：有签名但验不过 → **不存在良性解释**，UI 要两次确认才放行
        （设计决策 12）。
      · "ok"：通过，msg 里带作者名与版本供 UI 直接显示。

    msg 是给人看的中文串，UI 不必自己拼。
    """
    m = manifest if isinstance(manifest, dict) else {}
    prov = m.get("provenance")
    if not isinstance(prov, list) or not prov:
        return "none", "来源未经验证（无签名的老包，或签名已被移除）"
    if not all(isinstance(p, dict) for p in prov):
        return "bad", "签名记录结构异常，可能已被修改"
    last = prov[-1]
    sig = str(last.get("sig") or "")
    pub = str(last.get("pubkey") or "")
    if not sig or not pub:
        return "none", "来源未经验证（无签名的老包，或签名已被移除）"
    # 链结构自检：第 i 层 parent 必须指 i-1，首条 None。
    # 这一层是「便宜的早退」：链被人手工拼过就直接 bad，不必再算哈希。
    for i, layer in enumerate(prov):
        want = None if i == 0 else i - 1
        if layer.get("parent", want) != want:
            return "bad", "签名链已断裂，可能被替换过"
    prev_sig = str(prov[-2].get("sig") or "") if len(prov) >= 2 else ""
    if not verify(pub, scope_digest(m, prev_sig), sig):
        return "bad", "内容与作者签名不符，可能已被修改"
    author = str(last.get("author") or m.get("author") or "").strip()
    ver = m.get("version")
    if ver is None:
        ver = last.get("version")
    try:
        ver_txt = "v%d" % int(ver)
    except (TypeError, ValueError):
        ver_txt = "v?"
    return "ok", "已验证签名 · %s %s" % (author or "未署名", ver_txt)
