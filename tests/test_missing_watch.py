# -*- coding: utf-8 -*-
"""缺模型拦截：日志解析 + 与解析器/下载器的对接（2026-12-06）

覆盖：
1. scan_line：ComfyUI 两种真实报错形态都能识别出文件名与目标子目录
2. scan_line：普通日志（含 "not in" 但不是缺模型）不误报
3. resolve_items：已知表里的名字解析成可下载项（含别名 dest_name）
4. resolve_items：查不到的名字标 downloadable=False，不抛
5. feed：去重（同一条报错只弹一次）、无 UI 时只返回原始项
6. 端到端：模拟一行 ComfyUI stdout → feed → 拿到 krea2 三件套的可下载项

用法：.venv_build/Scripts/python.exe tests/test_missing_watch.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond), detail))
    print(f"{'PASS' if cond else 'FAIL'}  {name}"
          + (f"  [{detail}]" if detail and not cond else ""))


from app import missing_watch as mw      # noqa: E402

# ---------------------------------------------------------------- 1. 识别
LINE1 = ("Value not in list: unet_name: 'krea2_turbo_fp8_scaled.safetensors' "
         "not in []")
r1 = mw.scan_line(LINE1)
check("1a 标准形态识别出 unet", len(r1) == 1
      and r1[0]["file"] == "krea2_turbo_fp8_scaled.safetensors"
      and r1[0]["subdir"] == "diffusion_models", str(r1))

LINE2 = ("Value not in list: clip_name: 'qwenvl_4b_fp8_scaled.safetensors' not in []")
r2 = mw.scan_line(LINE2)
check("1b clip 走 text_encoders", r2 and r2[0]["subdir"] == "text_encoders", str(r2))

LINE3 = "Value not in list: vae_name: 'krea2_vae.safetensors' not in []"
r3 = mw.scan_line(LINE3)
check("1c vae 走 vae 目录", r3 and r3[0]["subdir"] == "vae", str(r3))

LINE4 = ("Value not in list: lora_name: 'Qwen-Image-Edit-2511-Lightning-4steps-"
         "V1.0-bf16.safetensors' not in []")
r4 = mw.scan_line(LINE4)
check("1d lora 走 loras 且文件名完整（含短横线）",
      r4 and r4[0]["subdir"] == "loras"
      and r4[0]["file"].startswith("Qwen-Image-Edit-2511-Lightning"), str(r4))

# 没有字段名的兜底形态（部分 ComfyUI 版本措辞不同）
LINE5 = 'Prompt rejected: "wan2.2_t2v_high_noise_14B_fp8.safetensors" not in []'
r5 = mw.scan_line(LINE5)
check("1e 无字段名也能凭扩展名兜底", len(r5) == 1
      and r5[0]["file"] == "wan2.2_t2v_high_noise_14B_fp8.safetensors", str(r5))

# 一行里多个缺文件
LINE6 = ("Value not in list: unet_name: 'a.safetensors' not in [] | "
         "Value not in list: vae_name: 'b.safetensors' not in []")
r6 = mw.scan_line(LINE6)
check("1f 同一行多个缺文件都收", len(r6) == 2, str(r6))

# ---------------------------------------------------------------- 2. 不误报
for bad in ("IPython is not in the list of trusted hosts",
            "model already loaded, not in queue",
            "ComfyUI started, listening on 127.0.0.1:8188",
            "Value not in list: seed: '123' not in []"):
    check(f"2 普通日志不误报：{bad[:34]}", mw.scan_line(bad) == [],
          str(mw.scan_line(bad)))

# ---------------------------------------------------------------- 3/4. 解析
items = mw.resolve_items([
    {"file": "krea2_turbo_fp8_scaled.safetensors", "field": "unet_name",
     "subdir": "diffusion_models"},
    {"file": "krea2_vae.safetensors", "field": "vae_name", "subdir": "vae"},
    {"file": "不存在的文件_zzz.safetensors", "field": "", "subdir": ""},
], log=lambda *_: None)
check("3a 已知表命中 → 可下载", items[0]["downloadable"] is True
      and items[0]["repo"] == "Comfy-Org/Krea-2", str(items[0])[:120])
check("3b 别名落盘名保留工作流里的名字",
      items[1]["dest_name"] == "krea2_vae.safetensors"
      and items[1]["path"].endswith("qwen_image_vae.safetensors"), str(items[1])[:160])
check("3c 子目录按报错字段走", items[1]["subdir"] == "vae", items[1]["subdir"])
check("4 查不到 → downloadable=False 且不抛",
      items[2]["downloadable"] is False, str(items[2]))

# ---------------------------------------------------------------- 5. feed 去重
mw.reset_seen()
notified = []
mw.set_notifier(lambda xs: notified.append(xs))
got1 = mw.feed("inst_test", LINE1, log=lambda *_: None)
got2 = mw.feed("inst_test", LINE1, log=lambda *_: None)
check("5a 首次 feed 返回识别项", len(got1) == 1, str(got1))
check("5b 同一条报错重复出现不再触发", got2 == [], str(got2))
check("5c 不同实例互不影响", len(mw.feed("inst_other", LINE1,
                                         log=lambda *_: None)) == 1)
import time                                    # noqa: E402
# 通知链路要「700ms 合并窗口 + 仓库树取体积（首次约 5 秒）」，所以轮询等，别死等固定值
t0 = time.time()
while not notified and time.time() - t0 < 25:
    time.sleep(0.2)
check("6 端到端：攒窗口 + 解析后把可下载项推到 UI", bool(notified)
      and notified[0][0].get("downloadable") is True,
      f"等了 {time.time() - t0:.1f}s，收到 {str(notified)[:120]}")
mw.set_notifier(None)

mw.reset_seen()
check("5d reset_seen 后可再次触发", len(mw.feed("inst_test", LINE1,
                                                log=lambda *_: None)) == 1)

# ---------------------------------------------------------------- 汇总
bad = [r for r in RESULTS if not r[1]]
print(f"\n{len(RESULTS) - len(bad)}/{len(RESULTS)} 通过")
if bad:
    for name, _ok, detail in bad:
        print(f"  · {name}  [{detail}]")
sys.exit(1 if bad else 0)
