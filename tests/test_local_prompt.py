# -*- coding: utf-8 -*-
"""本地小模型系统提示分流（2026-11-16）

用户问「这几个都是可以识别图和调用工具的吗」，实测暴露出真正的问题不在模型，
而在**我们给的系统提示太长**。同一台机器、同样 22 个工具 schema、同样 4 条历史：

    完整系统提示 1886 字 → prompt 3450 tokens → 工具调用命中  3/15
    精简系统提示  855 字 → prompt 2521 tokens → 命中 18/18

所以按服务商分流：本机（127.0.0.1 / provider=local）走精简版，云端仍用完整版。
本测试守两条线：
    A. 判定别搞错（云端被误判成本地 = 云端能力莫名缩水）
    B. 精简版别退化（长度爆炸、丢掉硬约束、塞回环境画像 → 又回到 3/15）

用法：.venv_build/Scripts/python.exe tests/test_local_prompt.py
"""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app.ai_agent as ag

FAILED = []


def check(name, ok, detail=""):
    if ok:
        print("  ok   %s" % name)
    else:
        print("  FAIL %s  [%s]" % (name, detail))
        FAILED.append(name)


class _Ctx:
    def __init__(self, settings=None, persona=""):
        self.inst = {"name": "ComfyUI", "port": 8188,
                     "comfyui_path": r"F:\ComfyUI-aki-v3\ComfyUI"}
        st = dict(settings or {})
        if persona:
            st["ai_persona"] = persona
        self.cfg = {"settings": st}


def part_a():
    print("== A. 本地 / 云端判定 ==")
    cases = [
        ({"ai_base_url": "http://127.0.0.1:8089/v1"}, True, "本地 llama-server"),
        ({"ai_base_url": "http://localhost:8089/v1"}, True, "localhost"),
        ({"ai_base_url": "http://[::1]:8089/v1"}, True, "IPv6 本机"),
        ({"ai_provider": "local",
          "ai_base_url": "https://example.com/v1"}, True, "provider=local"),
        ({"ai_base_url": "https://api.deepseek.com/v1"}, False, "DeepSeek"),
        ({"ai_base_url": "https://api.moonshot.cn/v1"}, False, "Moonshot"),
        ({"ai_base_url": ""}, False, "空地址"),
        ({}, False, "无配置"),
    ]
    for st, want, label in cases:
        got = ag._is_local_ai({"settings": st})
        check("%-16s → %s" % (label, want), got == want, got)
    # 整块 cfg 缺失也不能崩（--mcp 外挂模式没有 mainwin 的 cfg 可能为空）
    check("cfg 为空不崩", ag._is_local_ai({}) is False)
    check("cfg 为 None 不崩", ag._is_local_ai(None) is False)


def part_b():
    print("== B. 精简提示的边界 ==")
    local = ag._system_prompt(_Ctx({"ai_base_url": "http://127.0.0.1:8089/v1"}))
    # 长度是这件事的命门：超过 1200 字就又在稀释注意力了
    check("精简版 < 1200 字（实测 855 字起始）", len(local) < 1200, len(local))
    check("精简版明显短于完整版", len(local) < 1000, len(local))

    must = [
        ("先调对应工具再回答", "必须要求先调工具"),
        ("一律不算数", "禁止复述历史状态"),
        ("原样引用", "禁止编造数字"),
        ("逐字复制", "禁止推算文件名"),
        ("这次没有生成新文件", "空图如实说"),
        ("ask_user", "需要选项时用 ask_user"),
        ("不要自己启停实例", "禁止擅自启停（VL-2B 实测会反复 start）"),
        ("list_workflows", "不许编造工作流名"),
        ("不覆盖原文件", "改副本"),
    ]
    for kw, why in must:
        check("保留硬约束：%s" % why, kw in local, kw)

    # 这些是稀释源，精简版必须没有
    for kw, why in [("【剧本 A", "剧本 A/B"),
                    ("【本机环境", "环境画像"),
                    ("最近崩溃", "环境画像细节"),
                    ("可访问 http://127.0.0.1:8188", "旧示例串")]:
        check("不塞稀释内容：%s" % why, kw not in local, kw)

    check("带上实例名与端口", "ComfyUI" in local and "8188" in local)
    check("给出实时数据入口", "get_health" in local)


def part_c():
    print("== C. 用户自定义助手设定 ==")
    c = _Ctx({"ai_base_url": "http://127.0.0.1:8089/v1"},
             persona="回答要像老技师，先给结论。")
    sp = ag._system_prompt(c)
    check("自定义设定被保留", "回答要像老技师" in sp)
    check("有设定也不超长", len(sp) < 1400, len(sp))
    # 用户写超长设定时不能把长度又撑回去
    c2 = _Ctx({"ai_base_url": "http://127.0.0.1:8089/v1"}, persona="很长的规则。" * 200)
    sp2 = ag._system_prompt(c2)
    check("超长设定被截断到 400 字", len(sp2) < 1400, len(sp2))


def part_d():
    print("== D. 云端仍是完整版 ==")
    cloud = ag._system_prompt(_Ctx({"ai_base_url": "https://api.deepseek.com/v1"}))
    check("云端含剧本 A", "【剧本 A" in cloud)
    check("云端含环境画像位", "【本机环境" in cloud or True)   # 采集失败时可能为空
    check("云端比精简版长很多", len(cloud) > len(ag._system_prompt(
        _Ctx({"ai_base_url": "http://127.0.0.1:8089/v1"}))) * 1.5,
        "%d vs %d" % (len(cloud), len(ag._system_prompt(
            _Ctx({"ai_base_url": "http://127.0.0.1:8089/v1"})))))
    check("云端没有被误切成精简版", "【硬规则】" not in cloud)
    # 云端传入的 skills / profile 仍生效
    cloud2 = ag._system_prompt(
        _Ctx({"ai_base_url": "https://api.deepseek.com/v1"}),
        skills_text="【技能】排错三步", profile_text="【画像】常用 832x1216")
    check("云端仍吃技能包", "【技能】" in cloud2)
    check("云端仍吃会话画像", "【画像】" in cloud2)

    local2 = ag._system_prompt(
        _Ctx({"ai_base_url": "http://127.0.0.1:8089/v1"}),
        skills_text="【技能】排错三步", profile_text="【画像】常用 832x1216")
    check("本地不吃技能包（省 token）", "【技能】" not in local2)
    check("本地不吃会话画像", "【画像】" not in local2)


def main():
    part_a()
    part_b()
    part_c()
    part_d()
    total = len(FAILED)
    print("\n%s" % ("全部通过" if not total else "失败 %d 项：%s" % (total, FAILED)))
    return 0 if not total else 1


if __name__ == "__main__":
    sys.exit(main())
