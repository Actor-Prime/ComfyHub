# -*- coding: utf-8 -*-
"""压缩按窗口占比 + 压缩后可回查（2026-11-14）

两件事一起测，因为它们是同一条链路的两端：
  ① 触发条件从「消息条数」改成「模型窗口占比」——同样 16 条消息，8k 窗口早爆、
     128k 窗口纯浪费，按条数判断根本不成立；
  ② 被压缩掉的原文落盘，AI 用 recall_history 按关键词查回来——所以摘要可以压得狠。

断言：
  A. est_tokens / needed / split_point 的窗口语义
  B. 摘要时间戳的稳定与幂等（重复 strip/make 不会叠加）
  C. save_part / search_parts 往返
  D. recall_history 工具：无会话、无命中、有命中
  E. summary_inst：换实例后旧摘要作废
"""
import json
import os
import sys
import tempfile

_TMP = tempfile.mkdtemp(prefix="ch_cwin_")
os.environ["COMFYHUB_CHAT_DIR"] = os.path.join(_TMP, "chats")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app import ai_chat_store, ai_context as C  # noqa: E402

PASS, FAIL = 0, 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  ok  " + name)
    else:
        FAIL += 1
        print(" FAIL " + name + ("  ← " + str(detail) if detail else ""))


def msgs(n, chars=1000, role="user"):
    body = "测试内容" * (chars // 4)
    return [{"role": role, "content": body[:chars]} for _ in range(n)]


class _Ctx:
    """最小上下文替身：只用到 chat_id / ok / fail"""
    def __init__(self, cid=""):
        self.chat_id = cid

    def ok(self, **kw):
        kw.setdefault("ok", True)
        return kw

    def fail(self, msg, **kw):
        kw.update({"ok": False, "error": msg})
        return kw


def main():
    print("== A. 按窗口占比触发 ==")
    m10 = msgs(10, 1000)
    check("中文 1000 字 ≈ 750 token", 700 < C.est_tokens("测试" * 500) < 800,
          C.est_tokens("测试" * 500))
    check("英文/ASCII 按 0.3 估", 80 < C.est_tokens("a" * 300) < 110,
          C.est_tokens("a" * 300))

    check("8k 窗口：10 条长消息触发压缩", C.needed(m10, 0, "mid", 8192), "")
    check("128k 窗口：同样的消息不触发（按条数会误判成该压）",
          not C.needed(m10, 0, "mid", 131072), "")
    check("off 档永不触发", not C.needed(m10, 0, "off", 4096), "")
    check("未摘要部分为空时不触发（upto 已覆盖全部）",
          not C.needed(m10, 10, "mid", 4096), "")

    cut = C.split_point(m10, 0, "mid", 8192)
    check("8k 窗口切点不会切到 0（至少压掉一部分）", cut > 0, cut)
    check("保留原文不少于 2 条", len(m10) - cut >= C.MIN_KEEP_MSGS, len(m10) - cut)
    big = C.split_point(msgs(40, 2000), 0, "strong", 8192)
    check("激进档保留得更少", big > cut, f"{big} vs {cut}")

    print("== B. 摘要时间戳稳定且幂等 ==")
    s1 = C.make_stamp({"name": "实例甲"}, ts=1_700_000_000)
    check("戳里带实例名", "实例甲" in s1, s1)
    check("戳里有时间", "截至" in s1, s1)
    body = "用户要生成 30 秒视频；模型用 h3；路径 F:\\x"
    once = C.strip_stamp(s1 + body)
    twice = C.strip_stamp(C.make_stamp({"name": "实例乙"}, ts=1_700_000_100) + once)
    check("strip 去掉了旧戳", once == body, once)
    check("再压一次不会把戳叠起来", twice == body, twice)
    check("同一时间生成的戳逐字相同（前缀稳定）",
          C.make_stamp({"name": "A"}, ts=1) == C.make_stamp({"name": "A"}, ts=1), "")

    print("== C. 原文落盘与回查 ==")
    cid = "ctest1"
    chunk = [{"role": "user", "content": "模型放在 F:\\models\\h3_bf16.safetensors，报错 OutOfMemory"},
             {"role": "assistant", "content": "显存不够，建议 fp8"},
             {"role": "user", "content": "那就换 fp8 试试"}]
    path = ai_chat_store.save_part(cid, 3, chunk)
    check("落盘成功", bool(path) and os.path.isfile(path), path)
    check("目录名带 .parts", ".parts" in os.path.basename(os.path.dirname(path)), path)

    rows = ai_chat_store.search_parts(cid, "fp8")
    check("按关键词命中", len(rows) == 2, len(rows))
    check("命中带角色与原文", rows[0].get("role") in ("user", "assistant")
          and "fp8" in rows[0].get("text", ""), rows[0])
    check("大小写不敏感", len(ai_chat_store.search_parts(cid, "OUTOFMEMORY")) == 1,
          ai_chat_store.search_parts(cid, "OUTOFMEMORY"))
    check("命中为空返回 []", ai_chat_store.search_parts(cid, "不存在的词") == [], "")
    check("limit 生效", len(ai_chat_store.search_parts(cid, "e", limit=1)) == 1, "")

    print("== D. recall_history 工具 ==")
    from app.ai_tools import _t_recall_history
    r0 = _t_recall_history({"keyword": "fp8"}, _Ctx(""))
    check("无会话 → 明确失败", r0.get("ok") is False and "回查" in r0.get("error", ""),
          r0.get("error"))
    r1 = _t_recall_history({}, _Ctx(cid))
    check("缺 keyword → 失败并给提示", r1.get("ok") is False and "keyword" in r1.get("error", ""),
          r1.get("error"))
    r2 = _t_recall_history({"keyword": "fp8"}, _Ctx(cid))
    check("有命中 → ok + 条数", r2.get("ok") and r2.get("matches") == 2, r2.get("matches"))
    check("提示模型别再去问用户", "不必再问用户" in str(r2.get("note")), r2.get("note"))
    r3 = _t_recall_history({"keyword": "完全不存在"}, _Ctx(cid))
    check("无命中 → 失败但给出下一步", r3.get("ok") is False and "更短" in r3.get("error", ""),
          r3.get("error"))

    print("== E. summary_inst：换实例后作废 ==")
    ai_chat_store.save("c_inst", [{"role": "user", "content": "hi"}],
                       summary="旧摘要（端口 8188）", upto=1, summary_inst="i1")
    d = ai_chat_store.load("c_inst")
    check("写入时记下实例 id", d.get("summary_inst") == "i1", d.get("summary_inst"))
    check("普通保存沿用旧值（None 不清空）",
          (ai_chat_store.save("c_inst", [{"role": "user", "content": "hi"}])
           or ai_chat_store.load("c_inst")).get("summary_inst") == "i1", "")
    ai_chat_store.save("c_inst", [{"role": "user", "content": "hi"}],
                       summary_inst="i2")
    check("切实例后可以覆盖", ai_chat_store.load("c_inst").get("summary_inst") == "i2", "")

    print("== F. 删除会话时清掉原文副本 ==")
    ai_chat_store.save("cdel", [{"role": "user", "content": "x"}])
    ai_chat_store.save_part("cdel", 5, chunk)
    pdir = ai_chat_store.parts_dir("cdel")
    check("删除前目录存在", os.path.isdir(pdir), pdir)
    ai_chat_store.delete("cdel")
    check("删除后目录一起清掉", not os.path.isdir(pdir), pdir)

    print("\nPASS %d / FAIL %d" % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
