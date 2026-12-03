# -*- coding: utf-8 -*-
"""组件包回归测试 — 2026-11-15

覆盖：清单完整性（源/大小/目录）、状态判定（含外挂库）、大小容差、随包工作流、
取消语义、与下载器的接线。

关键约束：绝不在测试里真下载 30GB。用稀疏文件伪造「已装」，用已置位的 cancel
事件验证「不启动下载」。
"""
import os
import sys
import tempfile
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import component_packs as cp
from app import workflow_lib as wl

FAILS = []
_N = [0]


def check(name, ok, detail=""):
    _N[0] += 1
    print(("PASS " if ok else "FAIL ") + name
          + (("  [%s]" % (detail,)) if detail else ""))
    if not ok:
        FAILS.append(name)


def _fake(dest: str, size: int):
    """稀疏文件：报 size 大小，不真占磁盘"""
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "wb") as f:
        f.truncate(size)
    return dest


def _clear():
    wl._INSTALLED_CACHE.clear()


class _NoShared:
    """隔离「共享外挂模型库」：这台机器的 %APPDATA% 里配了 D:\\ComfyUI-Models，
    不去掉的话任何实例都会「已装 5/5」，测试就测不到判定了。

    只屏蔽全局共享那份配置，实例自己的 extra_model_paths.yaml 要留着——
    外挂库的用例正是靠它。
    """

    def __enter__(self):
        from app import model_paths as mp
        self._mp = mp
        self._orig = mp._config_files
        shared = os.path.normcase(mp.shared_config_path())

        def _filtered(comfyui_path):
            return [f for f in self._orig(comfyui_path)
                    if os.path.normcase(f) != shared]

        mp._config_files = _filtered
        return self

    def __exit__(self, *exc):
        self._mp._config_files = self._orig
        return False


class _SmallSizes:
    """把清单里的大文件缩小成 4MB，避免测试真写 30GB 稀疏文件（C 盘只剩 18G）"""

    def __enter__(self):
        import copy
        self.pid = "h3_w4a8_lowvram"
        self._orig = cp._BY_ID[self.pid]
        small = copy.deepcopy(self._orig)
        for i in small["items"]:
            i["size"] = 4 * 1024 * 1024
            i["sha256"] = None
        cp._BY_ID[self.pid] = small
        return self

    def __exit__(self, *exc):
        cp._BY_ID[self.pid] = self._orig
        return False


# ---------------------------------------------------------------- A. 清单
def part_a():
    print("== A. 清单完整性 ==")
    packs = cp.list_packs()
    check("至少有一个组件包", len(packs) >= 1, len(packs))
    p = cp.get_pack("h3_w4a8_lowvram")
    check("H3 组件存在", bool(p))
    check("每个文件都有明确目录", all(i.get("dir") for i in p["items"]))
    check("每个文件都有字节数", all(int(i.get("size") or 0) > 1048576
                                for i in p["items"]))
    check("每个文件至少两个源", all(len(i.get("urls") or []) >= 2
                                for i in p["items"]))
    check("源都是 https", all(u.startswith("https://")
                          for i in p["items"] for u in i["urls"]))
    check("首选源是 ModelScope（国内快）",
          all("modelscope" in i["urls"][0] for i in p["items"]))
    check("兜底源是 hf-mirror",
          all("hf-mirror" in i["urls"][1] for i in p["items"]))
    check("总量在 20~40GB 区间", 20 < cp.pack_bytes(p) / 1073741824 < 40,
          cp.fmt_size(cp.pack_bytes(p)))
    check("有随包工作流", bool(cp.workflow_path("h3_w4a8_lowvram")),
          cp.workflow_path("h3_w4a8_lowvram"))
    check("未知 id 返回空", cp.get_pack("nope") == {})


# ---------------------------------------------------------------- B. 状态
def part_b(tmp):
    print("== B. 状态判定 ==")
    comfy = os.path.join(tmp, "b", "ComfyUI")
    os.makedirs(os.path.join(comfy, "models"), exist_ok=True)
    with _NoShared(), _SmallSizes():
        _clear()
        st = cp.state("h3_w4a8_lowvram", comfy)
        check("空目录时全部算缺", st["done"] == 0 and st["total"] == 5, st["done"])
        check("need_bytes 等于全量",
              st["need_bytes"] == cp.pack_bytes(cp.get_pack("h3_w4a8_lowvram")))
        check("未就绪", st["ready"] is False)

        p = cp.get_pack("h3_w4a8_lowvram")
        it = p["items"][0]
        _fake(cp.item_path(comfy, "", it), it["size"])
        _clear()
        st = cp.state("h3_w4a8_lowvram", comfy)
        check("按字节数认出已装", st["done"] == 1, st["done"])
        check("已装项带出实际路径",
              st["items"][0]["done"] and st["items"][0]["found_at"].endswith(it["file"]))

        # 半成品（只下了一半）不能算已装
        it2 = p["items"][1]
        _fake(cp.item_path(comfy, "", it2), it2["size"] // 2)
        _clear()
        st = cp.state("h3_w4a8_lowvram", comfy)
        check("半成品不算已装", st["done"] == 1, st["done"])

        # 补齐剩下的，应就绪
        for it3 in p["items"][1:]:
            _fake(cp.item_path(comfy, "", it3), it3["size"])
        _clear()
        st = cp.state("h3_w4a8_lowvram", comfy)
        check("全齐后 ready", st["ready"] and st["done"] == 5, st["done"])
        check("need_bytes 归零", st["need_bytes"] == 0)


# ---------------------------------------------------------------- C. 外挂库
def part_c(tmp):
    print("== C. 外挂模型库 ==")
    comfy = os.path.join(tmp, "c", "ComfyUI")
    models = os.path.join(comfy, "models")
    ext = os.path.join(tmp, "c", "ExtModels")
    os.makedirs(models, exist_ok=True)
    os.makedirs(os.path.join(ext, "diffusion_models"), exist_ok=True)
    with open(os.path.join(comfy, "extra_model_paths.yaml"), "w",
              encoding="utf-8") as f:
        f.write("ext:\n    base_path: %s\n    diffusion_models: diffusion_models\n"
                % ext.replace("\\", "/"))
    with _NoShared(), _SmallSizes():
        p = cp.get_pack("h3_w4a8_lowvram")
        it = p["items"][0]
        _fake(os.path.join(ext, "diffusion_models", it["file"]), it["size"])
        _clear()
        st = cp.state("h3_w4a8_lowvram", comfy)
        check("外挂库里的文件也算已装", st["done"] == 1, st["done"])
        check("不会重复下到本地目录",
              st["items"][0]["found_at"].startswith(ext), st["items"][0]["found_at"])


# ---------------------------------------------------------------- D. 工作流
def part_d(tmp):
    print("== D. 随包工作流 ==")
    comfy = os.path.join(tmp, "d", "ComfyUI")
    wfd = os.path.join(comfy, "user", "default", "workflows")
    os.makedirs(wfd, exist_ok=True)
    dst = cp.install_workflow("h3_w4a8_lowvram", wfd)
    check("工作流被复制进实例", bool(dst) and os.path.isfile(dst), dst)
    import json
    with open(dst, encoding="utf-8") as f:
        data = json.load(f)
    check("复制的是合法工作流 JSON", isinstance(data, dict) and "nodes" in data)
    mt = os.path.getmtime(dst)
    cp.install_workflow("h3_w4a8_lowvram", wfd)
    check("已存在时不重写", os.path.getmtime(dst) == mt)


# ---------------------------------------------------------------- E. 取消
def part_e(tmp):
    print("== E. 取消语义 ==")
    comfy = os.path.join(tmp, "e", "ComfyUI")
    os.makedirs(os.path.join(comfy, "models"), exist_ok=True)
    _clear()
    ev = threading.Event()
    ev.set()                         # 一开始就取消
    logs = []
    res = cp.install("h3_w4a8_lowvram", comfy, "", log=logs.append, cancel=ev)
    check("取消后立刻返回", res.get("downloaded") == [], res.get("downloaded"))
    check("不会因为取消就报「失败」", res.get("failed") == [], res.get("failed"))
    check("没有产生任何 .part（说明没开始下）",
          not any(fn.endswith(".part")
                  for _r, _d, fs in os.walk(os.path.join(comfy, "models"))
                  for fn in fs))
    check("有可读日志", any("[组件" in s for s in logs), logs[:2])
    check("未知包明确失败", cp.install("nope", comfy).get("ok") is False)


def main():
    part_a()
    with tempfile.TemporaryDirectory() as tmp:
        for fn in (part_b, part_c, part_d, part_e):
            fn(tmp)
            _clear()
    print("\n%d/%d 通过" % (_N[0] - len(FAILS), _N[0]))
    if FAILS:
        print("失败：", FAILS)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
