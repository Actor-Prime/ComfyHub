# -*- coding: utf-8 -*-
"""AI 服务商预设回归（2026-11-12 用户需求：能选就别手填，选不到再自定义）。

断言：
  A. 预设数据完整性：id 唯一、名称非空、非自定义项必须有 base 与候选模型，
     且 base 必须带版本段（/v1 /v3 /v4）——否则会被 _v1_base 再补一层
  B. 域名反查：各家 base_url → 正确 id；未知域名 → custom；
     空/None → custom（不抛异常）
  C. _v1_base：已带版本段原样返回（智谱 /v4、火山 /v3 不能被补成 /v4/v1）
  D. UI：选预设 → 地址自动填且只读、模型换成该家候选；
     切自定义 → 地址可编辑且不覆盖已有内容；
     旧配置（无 ai_provider 键）按域名落位；未知地址 → 自定义
  E. 保存：ai_provider 随保存写入 setting

用法：cd F:/ComfyHub && .venv_build/Scripts/python tests/test_ai_provider_ui.py
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

PASS, FAIL = 0, 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok  {name}")
    else:
        FAIL += 1
        print(f" FAIL {name}  {detail}")


def main():
    from app import ai_providers as prov
    from app import ai_assist

    # ---------- A. 预设数据 ----------
    print("== A. 预设数据 ==")
    ids = [p["id"] for p in prov.all_providers()]
    check("id 唯一", len(ids) == len(set(ids)), str(ids))
    check("末尾是自定义兜底", ids[-1] == prov.CUSTOM_ID)
    bad = [p["id"] for p in prov.all_providers()
           if p["id"] != prov.CUSTOM_ID and not p["base"]]
    check("非自定义项都有 base", not bad, str(bad))
    # 候选模型允许为空（靠「测试接口」拉清单），不能有「一半空」的脏数据
    check("有候选模型的项至少给 1 个", all(p["models"] for p in prov.all_providers()
                                      if p["models"]))
    # 最要命的坑：预设 base 被 _v1_base 二次加工（智谱 /v4、Gemini /openai 会 404）
    mutated = [(p["id"], ai_assist._v1_base(p["base"]))
               for p in prov.all_providers()
               if p["id"] != prov.CUSTOM_ID
               and ai_assist._v1_base(p["base"]) != p["base"]]
    check("所有预设 base 经 _v1_base 后保持不变", not mutated, str(mutated[:3]))
    check("每项都有 hint（动态文案已在 i18n 词表）",
          all(p.get("hint") for p in prov.all_providers()))
    # 分组：国内 / 国际 / Token·编程套餐 / 自定义 四段
    # （套餐是订阅制、多数有专属端点，套餐 Key 打按量端点会 401，必须单列）
    grouped = prov.grouped()
    check("分组为 国内 + 国际 + 套餐 + 自定义",
          [g for g, _ in grouped] == ["国内", "国际", "Token/编程套餐", ""],
          str([g for g, _ in grouped]))
    dom = dict((g, len(v)) for g, v in grouped)
    check("国内 ≥ 12 家、国际 ≥ 15 家（大全要求）",
          dom["国内"] >= 12 and dom["国际"] >= 15, str(dom))
    # 国内/国际成对：五家厂商的海外站必须单独存在且 Key 不通用
    pairs = ["kimi_intl", "zhipu_intl", "qwen_intl", "minimax_intl", "siliconflow_intl"]
    check("国内厂商海外站都单列", all(i in ids for i in pairs),
          str([i for i in pairs if i not in ids]))
    # 已下线的不收：零一万物 410、商汤 404
    check("未收录已下线的零一万物/商汤",
          not any("lingyiwanwu" in (p["base"] or "") or "sensenova" in (p["base"] or "")
                  for p in prov.all_providers()))

    # ---------- B. 域名反查 ----------
    print("== B. 域名反查 ==")
    cases = [
        ("https://api.deepseek.com/v1", "deepseek"),
        ("https://api.xiaomimimo.com/v1", "mimo"),
        ("https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen"),
        ("https://open.bigmodel.cn/api/paas/v4", "zhipu"),
        ("https://api.moonshot.cn/v1", "kimi"),
        ("https://api.minimaxi.com/v1", "minimax"),
        ("https://api.siliconflow.cn/v1", "siliconflow"),
        ("https://ark.cn-beijing.volces.com/api/v3", "ark"),
        ("https://api.openai.com/v1", "openai"),
        # 国内厂商海外站：不能被国内域名规则抢走
        ("https://api.moonshot.ai/v1", "kimi_intl"),
        ("https://api.z.ai/api/paas/v4", "zhipu_intl"),
        ("https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "qwen_intl"),
        ("https://api.minimax.io/v1", "minimax_intl"),
        ("https://api.siliconflow.com/v1", "siliconflow_intl"),
        # 新增国内厂商
        ("https://api.hunyuan.cloud.tencent.com/v1", "hunyuan"),
        ("https://qianfan.baidubce.com/v2", "qianfan"),
        ("https://spark-api-open.xf-yun.com/v1", "spark"),
        ("https://api.stepfun.com/v1", "stepfun"),
        ("https://api.baichuan-ai.com/v1", "baichuan"),
        ("https://api-inference.modelscope.cn/v1", "modelscope"),
        # 新增国际
        ("https://generativelanguage.googleapis.com/v1beta/openai", "gemini"),
        ("https://api.anthropic.com/v1", "anthropic"),
        ("https://api.x.ai/v1", "xai"),
        ("https://api.mistral.ai/v1", "mistral"),
        ("https://api.groq.com/openai/v1", "groq"),
        ("https://api.together.xyz/v1", "together"),
        ("https://openrouter.ai/api/v1", "openrouter"),
        ("https://api.deepinfra.com/v1/openai", "deepinfra"),
        ("https://api.cerebras.ai/v1", "cerebras"),
        ("https://integrate.api.nvidia.com/v1", "nvidia"),
        ("https://router.huggingface.co/v1", "hf"),
        ("https://api.novita.ai/openai", "novita"),
        ("https://api.fireworks.ai/inference/v1", "fireworks"),
        # 反例
        ("https://my-relay.example.com/v1", "custom"),
        ("https://x.openai.azure.com/openai/v1", "custom"),   # Azure 需资源名，只能自定义
        ("", "custom"),
        (None, "custom"),
        # ---- 顺序敏感组（2026-11-14 实测踩到才补的回归）----
        # 小米 MiMo 的套餐域名也含 "xiaomimimo"，必须排在按量键之前
        ("https://token-plan-cn.xiaomimimo.com/v1", "mimo_plan_cn"),
        ("https://token-plan-sgp.xiaomimimo.com/v1", "mimo_plan_sgp"),
        ("https://token-plan-ams.xiaomimimo.com/v1", "mimo_plan_ams"),
        ("https://api.xiaomimimo.com/v1", "mimo"),
        # 阿里 Token Plan 的键不能用笼统的 "token-plan"，
        # 否则会把上面三个 MiMo 域名全吃掉（实测就是这里错的）
        ("https://token-plan.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
         "qwen_token_plan"),
        ("https://token-plan.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1",
         "qwen_token_plan"),
        # 智谱：z.ai 的 coding 路径必须早于国内的 api/coding/paas
        ("https://open.bigmodel.cn/api/coding/paas/v4", "zhipu_plan"),
        ("https://api.z.ai/api/coding/paas/v4", "zhipu_plan_intl"),
        ("https://open.bigmodel.cn/api/paas/v4", "zhipu"),
    ]
    for url, want in cases:
        got = prov.match(url)
        check(f"match({str(url)[:46]}) → {want}", got == want, got)

    # ---------- C. _v1_base ----------
    print("== C. base 归一化 ==")
    v = [
        ("https://api.deepseek.com", "https://api.deepseek.com/v1"),
        ("https://api.deepseek.com/v1", "https://api.deepseek.com/v1"),
        ("https://open.bigmodel.cn/api/paas/v4", "https://open.bigmodel.cn/api/paas/v4"),
        ("https://ark.cn-beijing.volces.com/api/v3", "https://ark.cn-beijing.volces.com/api/v3"),
        ("https://x.com/v1/", "https://x.com/v1"),
        ("https://x.com/v1/chat/completions", "https://x.com/v1/chat/completions"),
        # 以 /openai 结尾的兼容层（Gemini / DeepInfra / Novita）不能被补 /v1
        ("https://generativelanguage.googleapis.com/v1beta/openai",
         "https://generativelanguage.googleapis.com/v1beta/openai"),
        ("https://api.deepinfra.com/v1/openai", "https://api.deepinfra.com/v1/openai"),
        ("https://api.novita.ai/openai", "https://api.novita.ai/openai"),
    ]
    for raw, want in v:
        got = ai_assist._v1_base(raw)
        check(f"_v1_base({raw[:44]}) 保持/补齐正确", got == want, got)
    try:
        ai_assist._v1_base("")
        check("空地址抛 ValueError", False)
    except ValueError:
        check("空地址抛 ValueError", True)

    # ---------- D. UI（0.8.47 起：已保存列表 + 添加模型弹窗）----------
    print("== D. UI 联动 ==")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(sys.argv)

    def make_page(settings):
        from app.ui.pages.settings_page import SettingsPage
        cfg = {"settings": dict(settings)}
        return SettingsPage(cfg, None)

    def make_dlg(prof):
        from app.ui.ai_model_dialog import AiModelDialog
        return AiModelDialog(None, prof)

    # D0 设置页结构：旧的扁平供应商下拉已下线，改成「列表 + 添加模型」
    pg0 = make_page({})
    check("设置页不再有旧扁平供应商下拉", not hasattr(pg0, "cb_ai_provider"))
    check("设置页不再有旧扁平模型下拉", not hasattr(pg0, "cb_ai_model"))
    check("有已保存模型列表", hasattr(pg0, "plist"))
    check("有「+ 添加模型」按钮",
          pg0.b_ai_add.text() == "+ 添加模型", pg0.b_ai_add.text())
    # 完全没配过 AI → 列表空着（不硬造一条假配置），靠「+ 添加模型」起步
    check("空配置不硬造配置", len(pg0._profs) == 0, str(len(pg0._profs)))
    check("空配置列表为空", pg0.plist._v.count() == 0,
          str(pg0.plist._v.count()))
    check("空配置也能点添加", pg0.b_ai_add.isEnabled())

    # D1 旧配置（只有扁平键）→ 自动迁成一条，且字段不丢
    pg = make_page({"ai_base_url": "https://api.deepseek.com/v1",
                    "ai_model": "deepseek-v4-pro", "ai_api_key": "sk-x"})
    p0 = pg._profs[0]
    check("旧配置迁出一条", len(pg._profs) == 1, str(len(pg._profs)))
    check("旧配置的模型名迁进来", p0.get("model") == "deepseek-v4-pro",
          str(p0.get("model")))
    check("旧配置的地址迁进来",
          "deepseek" in str(p0.get("base_url")), str(p0.get("base_url")))
    check("旧配置按域名认出供应商", p0.get("provider") == "deepseek",
          str(p0.get("provider")))

    # D2 弹窗：供应商下拉三段分组 + 标题不可选 + 可选项都有 id
    dlg0 = make_dlg({})
    combo = dlg0.cb_prov
    titles = [combo.itemText(i) for i in range(combo.count())
              if combo.itemData(i) is None and combo.itemText(i)]
    seps = [i for i in range(combo.count())
            if combo.itemData(i) is None and not combo.itemText(i)]
    check("三个分组标题（国内/国际/套餐）", len(titles) == 3, str(titles))
    check("标题带分隔样式", all(t.startswith("——") for t in titles), str(titles))
    check("三条分隔线（国际/套餐/自定义前）", len(seps) == 3, str(len(seps)))
    check("标题项不可选（否则能选中没有 base 的假项）",
          all(not combo.model().item(i).isEnabled()
              for i in range(combo.count())
              if combo.itemData(i) is None and combo.itemText(i)))
    check("所有可选项都有 id",
          all(combo.itemData(i) for i in range(combo.count())
              if combo.itemData(i) is not None))

    # D3 编辑已保存的配置 → 弹窗预填原值（不是空白表单）
    dlg = make_dlg(dict(p0))
    check("弹窗按存档预选供应商", dlg.cb_prov.currentData() == "deepseek",
          str(dlg.cb_prov.currentData()))
    check("弹窗预填地址",
          dlg.ed_base.text().rstrip("/") == "https://api.deepseek.com/v1",
          dlg.ed_base.text())
    check("弹窗预填模型名（不被预设默认覆盖）",
          dlg.cb_model.currentText() == "deepseek-v4-pro",
          dlg.cb_model.currentText())
    check("弹窗有供应商提示语", dlg.lb_hint.text().strip() != "")

    # D4 切到智谱：地址换、候选模型换成该家
    dlg.cb_prov.setCurrentIndex(dlg.cb_prov.findData("zhipu"))
    check("切智谱 → 地址自动换",
          dlg.ed_base.text().rstrip("/") == "https://open.bigmodel.cn/api/paas/v4",
          dlg.ed_base.text())
    check("切智谱 → 模型候选来自该家", dlg.cb_model.count() == 3,
          str(dlg.cb_model.count()))
    check("切智谱 → 地址仍可手改（自定义中转要用）",
          not dlg.ed_base.isReadOnly())

    # D5 切自定义：不清空用户手上的地址
    dlg.cb_prov.setCurrentIndex(dlg.cb_prov.findData("custom"))
    check("自定义 → 地址内容保留",
          "bigmodel" in dlg.ed_base.text(), dlg.ed_base.text())
    check("自定义 → 模型框可手输", dlg.cb_model.isEditable())

    # D6 未知地址 → 弹窗落到自定义
    dlg2 = make_dlg({"base_url": "https://my-relay.example.com/v1",
                     "model": "my-model"})
    check("未知地址 → 自定义", dlg2.cb_prov.currentData() == "custom",
          str(dlg2.cb_prov.currentData()))
    check("未知地址 → 原样保留",
          dlg2.ed_base.text() == "https://my-relay.example.com/v1",
          dlg2.ed_base.text())

    # D7 国内厂商海外站：切过去要换成海外端点（Key 不通用，不能串）
    dlg3 = make_dlg({"base_url": "https://api.moonshot.cn/v1",
                     "model": "kimi-k2.6"})
    dlg3.cb_prov.setCurrentIndex(dlg3.cb_prov.findData("kimi_intl"))
    check("切 Kimi 国际版 → 地址变 .ai（不是 .cn）",
          dlg3.ed_base.text().rstrip("/") == "https://api.moonshot.ai/v1",
          dlg3.ed_base.text())

    # D8 候选为空的厂商（如 OpenRouter）：模型框空着但可手输，提示到位
    dlg4 = make_dlg({})
    dlg4.cb_prov.setCurrentIndex(dlg4.cb_prov.findData("openrouter"))
    check("OpenRouter → 候选空", dlg4.cb_model.count() == 0,
          str(dlg4.cb_model.count()))
    check("OpenRouter → 模型框仍可手输", dlg4.cb_model.isEditable())
    check("OpenRouter → 提示里教了模型名格式",
          "openai/gpt-5.4" in dlg4.lb_hint.text(), dlg4.lb_hint.text())

    # ---------- E. 保存 ----------
    print("== E. 保存写入配置库 + 回填扁平键 ==")
    from app.ui import changes_dialog
    changes_dialog.confirm_changes = lambda *a, **k: True
    import app.ui.pages.settings_page as sp
    sp.save_config = lambda cfg: None       # 不落盘
    pg = make_page({"ai_base_url": "https://api.deepseek.com/v1"})
    # 模拟「添加模型」弹窗确认后的内存改动
    n = pg._ai_upsert({"provider": "kimi",
                       "base_url": "https://api.moonshot.cn/v1",
                       "api_key": "sk-k", "model": "kimi-k2.6"})
    pg._ai_active = n["id"]
    pg.ck_ai.setChecked(True)
    pg._save()
    st = pg.cfg["settings"]
    check("保存写 ai_profiles（两条）", len(st.get("ai_profiles") or []) == 2,
          str(len(st.get("ai_profiles") or [])))
    check("保存写 ai_active", st.get("ai_active") == n["id"],
          str(st.get("ai_active")))
    check("扁平键回填 ai_provider=kimi", st.get("ai_provider") == "kimi",
          str(st.get("ai_provider")))
    check("扁平键回填 ai_base_url",
          "moonshot" in str(st.get("ai_base_url")), str(st.get("ai_base_url")))
    check("扁平键回填 ai_model", st.get("ai_model") == "kimi-k2.6",
          str(st.get("ai_model")))

    # E2 老配置（缺 ai_provider 键）原样再保存 → 不该被判成「有改动」弹确认框
    #    （否则升级后第一次点保存就多一个骚扰弹窗）
    st_full = dict(pg.cfg["settings"])
    st_full.pop("ai_provider", None)
    pg5 = make_page(st_full)
    calls = {"n": 0}

    def _count(*a, **k):
        calls["n"] += 1
        return True

    changes_dialog.confirm_changes = _count
    pg5._save()
    check("缺 ai_provider 的老配置保存不弹确认框", calls["n"] == 0, str(calls["n"]))
    check("确实没写入（提示没有改动）", "没有改动" in pg5.lb_saved.text(),
          pg5.lb_saved.text())

    print(f"\n===== AI 服务商预设 =====\n通过 {PASS} / 失败 {FAIL}")
    # QThread 收尾崩溃规避（同 test_ai_stop 排查记录）：
    # SettingsPage 内有 QThread 子对象，os._exit / sys.exit 走 DllMain detach
    # 时 Qt 析构链会 0xC0000409 或 segfault。TerminateProcess 直接杀进程，
    # 不跑任何清理，先 flush 保证输出不丢。
    sys.stdout.flush()
    sys.stderr.flush()
    import ctypes
    _code = 1 if FAIL else 0
    ctypes.windll.kernel32.TerminateProcess(
        ctypes.windll.kernel32.GetCurrentProcess(), _code)


if __name__ == "__main__":
    main()
