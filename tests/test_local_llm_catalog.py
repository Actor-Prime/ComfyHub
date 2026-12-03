# -*- coding: utf-8 -*-
"""本地模型清单动态化（git 权威源）回归测试 — 2026-12-02

现场：用户要求设置页模型清单「写成动态的，去 git 上面获取我最新配置的
链接和介绍」。方案 = configs/local_llm_models.json 随仓库走 + 
app/local_llm_catalog.py 拉取/校验/缓存/热替换，MODELS 退为离线兜底。

覆盖（全部离线，_fetch_one 打桩，绝不真联网）：
    A. JSON 权威源与内置 MODELS 一致性（readme 承诺过的断言）
    B. validate 各拒绝分支（schema/重复 id/size 单位错/vision 缺 mmproj…）
    C. load 四级回退：新鲜缓存 → 源轮换 → 过期缓存 → 内置
    D. apply / apply_cache 热替换与「无变化不重建」
    E. 卡片接线：构造吃缓存、下拉填充、shutdown 收线程
"""
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FAILS = []
_N = [0]


def check(name, ok, detail=""):
    _N[0] += 1
    print(("PASS " if ok else "FAIL ") + name
          + (("  [%s]" % (detail,)) if detail != "" else ""))
    if not ok:
        FAILS.append(name)


def _good_model(**over):
    """合法模型条目的最小构造（size 取 2MB，落在 1MB~1TB 合法区间）"""
    m = {
        "id": "demo-model",
        "name": "Demo 模型",
        "file": "demo.gguf",
        "size": 2 * 1024 * 1024,
        "urls": ["https://hf-mirror.com/x/resolve/main/demo.gguf"],
        "note": "测试用",
        "vision": False,
    }
    m.update(over)
    return m


def _good_payload(models=None):
    return {"schema": 1, "models": models or [_good_model()]}


def main():
    tmp = tempfile.mkdtemp(prefix="llmcatalog_test_")
    os.environ["APPDATA"] = tmp          # 数据根重定向，别碰真实配置

    from app import local_llm as L
    from app import local_llm_catalog as C

    print("== A. JSON 权威源 vs 内置 MODELS ==")
    jpath = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "configs", "local_llm_models.json")
    check("configs/local_llm_models.json 存在", os.path.isfile(jpath), jpath)
    with open(jpath, "r", encoding="utf-8") as f:
        blob = json.load(f)
    check("顶层是对象且带 readme", isinstance(blob, dict)
          and isinstance(blob.get("readme"), str) and blob["readme"])
    check("schema=1", blob.get("schema") == 1, blob.get("schema"))
    jmodels = C.validate(blob)            # JSON 必须过同一套校验
    check("JSON 通过 validate", len(jmodels) >= 1, len(jmodels))
    check("JSON 与内置 MODELS 完全一致（readme 承诺的断言）",
          json.dumps(jmodels, sort_keys=True)
          == json.dumps(list(L.MODELS), sort_keys=True))

    print("== B. validate 拒绝分支 ==")
    cases = [
        ("顶层不是对象", ["x"]),
        ("schema=2 整份拒收", {"schema": 2, "models": [_good_model()]}),
        ("models 为空", {"schema": 1, "models": []}),
        ("id 带空格", _good_payload([_good_model(id="bad id")])),
        ("id 重复", _good_payload([_good_model(),
                                   _good_model()])),
        ("name 缺失", _good_payload([_good_model(name="  ")])),
        ("file 非 gguf", _good_payload([_good_model(file="x.bin")])),
        ("size 写成 GB 数（2 当字节）",
         _good_payload([_good_model(size=2)])),
        ("size 是字符串",
         _good_payload([_good_model(size="2097152")])),
        ("size 超 1TB",
         _good_payload([_good_model(size=1024 ** 5)])),
        ("urls 空数组", _good_payload([_good_model(urls=[])])),
        ("urls 非 http", _good_payload([_good_model(urls=["ftp://x"])])),
        ("note 缺失（UI 悬停会 KeyError）",
         _good_payload([_good_model(note=None)])),
        ("vision 非布尔", _good_payload([_good_model(vision="yes")])),
        ("vision=true 缺 mmproj",
         _good_payload([_good_model(vision=True)])),
        ("mmproj.file 非 gguf",
         _good_payload([_good_model(vision=True,
                                    mmproj={"file": "m.bin",
                                            "size": 2 * 1024 * 1024,
                                            "urls": ["https://x/m"]})])),
        ("超过 50 条",
         _good_payload([_good_model(id="m%d" % i, file="m%d.gguf" % i)
                        for i in range(51)])),
    ]
    for label, payload in cases:
        try:
            C.validate(payload)
            check("拒绝：%s" % label, False, "居然通过了")
        except (ValueError, TypeError):
            check("拒绝：%s" % label, True)
    # 合法条目必须能过（防校验写太死把正常配置也拒了）
    ok_v = _good_payload([_good_model(vision=True,
                                      mmproj={"file": "m.gguf",
                                              "size": 5 * 1024 * 1024,
                                              "urls": ["https://hf-mirror.com/m"]})])
    try:
        C.validate(ok_v)
        check("带 mmproj 的视觉模型通过", True)
    except Exception as e:
        check("带 mmproj 的视觉模型通过", False, str(e))

    print("== C. load 四级回退（_fetch_one 打桩）==")
    # 打桩：所有网络抓取一律失败，绝不真联网
    orig_fetch = C._fetch_one
    orig_sources = C._sources
    C._sources = lambda: [("s1", "https://example.invalid/a.json"),
                          ("s2", "https://example.invalid/b.json")]
    C._fetch_one = lambda url, timeout=12: (_ for _ in ()).throw(
        OSError("stub: offline"))
    try:
        # C1: 无缓存 + 全源失败 → 内置清单
        models, meta = C.load(log=lambda *_: None)
        check("全失败回退内置清单", meta["source"] == "builtin"
              and len(models) == len(L.MODELS), meta)
        check("内置回退非空", bool(models))

        # C2: 新鲜缓存 → 直接命中，不走源
        C._save_cache([_good_model(id="cached-1")], "unit")
        models, meta = C.load(log=lambda *_: None)
        check("新鲜缓存命中", meta["source"] == "cache"
              and models[0]["id"] == "cached-1", meta)

        # C3: 过期缓存 + 全源失败 → stale-cache（不回内置）
        blob = json.load(open(C.cache_path(), "r", encoding="utf-8"))
        blob["fetched_at"] = time.time() - C.CACHE_TTL - 60
        with open(C.cache_path(), "w", encoding="utf-8") as f:
            json.dump(blob, f)
        models, meta = C.load(log=lambda *_: None)
        check("过期缓存兜底 stale-cache", meta["source"] == "stale-cache"
              and models[0]["id"] == "cached-1", meta)

        # C4: 源轮换——第一源失败、第二源成功
        def fetch_ok(url, timeout=12):
            if "a.json" in url:
                raise OSError("stub: s1 down")
            return [_good_model(id="from-s2")]
        C._fetch_one = fetch_ok
        models, meta = C.load(force=True, log=lambda *_: None)
        check("轮换到第二源", meta["source"] == "s2"
              and models[0]["id"] == "from-s2", meta)
        # 成功后应已写缓存
        cached = json.load(open(C.cache_path(), "r", encoding="utf-8"))
        check("源成功后写入缓存", cached["models"][0]["id"] == "from-s2")

        # C5: 源推坏内容（过不了 validate）→ 跳过该源，最终 stale-cache
        C._fetch_one = lambda url, timeout=12: (_ for _ in ()).throw(
            ValueError("schema=99"))
        models, meta = C.load(force=True, log=lambda *_: None)
        check("坏清单整份拒收不应用",
              meta["source"] == "stale-cache"
              and models[0]["id"] == "from-s2", meta)

        # C6: force=True 跳过新鲜缓存短路
        C._fetch_one = fetch_ok
        models, meta = C.load(log=lambda *_: None)
        check("非 force 时新鲜缓存仍短路", meta["source"] == "cache", meta)
        models, meta = C.load(force=True, log=lambda *_: None)
        check("force 时重新走源", meta["source"] == "s2", meta)
    finally:
        C._fetch_one = orig_fetch
        C._sources = orig_sources

    print("== D. apply / apply_cache 热替换 ==")
    orig_models = list(L.MODELS)
    orig_fetch2, orig_sources2 = C._fetch_one, C._sources
    try:
        # D1: 内容一致 → False（调用方据此不重建下拉）
        check("内容无变化返回 False",
              C.apply(list(orig_models)) is False)
        # D2: 内容变化 → True 且 _BY_ID 同步换绑
        new = [_good_model(id="hot-new", name="热替换模型")]
        check("内容变化返回 True", C.apply(new) is True)
        check("MODELS 已换绑", L.MODELS[0]["id"] == "hot-new",
              L.MODELS[0]["id"])
        check("_BY_ID 同步换绑（get_model 可查到）",
              L.get_model("hot-new")["id"] == "hot-new")
        check("model_size_range 跟着新清单算",
              L.model_size_range()[0] > 0, L.model_size_range())
        # D3: 坏内容 → False 且不动现状
        check("坏内容返回 False 且不动现状",
              C.apply([_good_model(id="bad", size=1)]) is False
              and L.MODELS[0]["id"] == "hot-new")
        # D4: apply_cache——无缓存文件时 False
        os.remove(C.cache_path())
        check("无缓存 apply_cache 返回 False", C.apply_cache() is False)
        # D5: 有合法缓存 → True 并生效
        C._save_cache([_good_model(id="cachemodel")], "unit")
        check("有缓存 apply_cache 返回 True", C.apply_cache() is True)
        check("缓存清单已生效", L.MODELS[0]["id"] == "cachemodel")
        # D6: 缓存损坏 → False 不抛错
        with open(C.cache_path(), "w", encoding="utf-8") as f:
            f.write("{broken json")
        check("损坏缓存返回 False 不抛错", C.apply_cache() is False)
        # D7: load 永不抛错永不返回空（打桩全挂）
        C._fetch_one = lambda url, timeout=12: (_ for _ in ()).throw(
            OSError("stub"))
        C._sources = lambda: [("s1", "https://example.invalid/x.json")]
        os.remove(C.cache_path())
        try:
            models, meta = C.load(log=lambda *_: None)
            check("最坏情况仍返回内置非空", bool(models)
                  and meta["source"] == "builtin", meta)
        except Exception as e:
            check("最坏情况仍返回内置非空", False, str(e))
        C._fetch_one = orig_fetch
        C._sources = orig_sources
    finally:
        C._fetch_one = orig_fetch2    # 异常路径也必须还原网络桩
        C._sources = orig_sources2
        L.set_models(orig_models)       # 无论中途挂在哪，都恢复原清单

    print("== E. 卡片接线 ==")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app.ui.pages.local_llm_card import LocalLlmCard

    # 先埋一份「远程新配置」缓存，验证构造时同步吃缓存
    C._save_cache([_good_model(id="ui-cached", name="UI 缓存模型")], "unit")
    card = LocalLlmCard({"settings": {}})
    app.processEvents()
    check("构造时 apply_cache 生效（下拉来自缓存清单）",
          card.cb_model.count() == 1
          and card.cb_model.itemData(0) == "ui-cached",
          [card.cb_model.itemData(i) for i in range(card.cb_model.count())])
    check("缓存清单进 MODELS", L.MODELS[0]["id"] == "ui-cached")
    # 选中项回退规则：saved 指向不存在的 id → 落到已下载项/第一项
    card2 = LocalLlmCard({"settings": {"local_llm_model": "ghost-id"}})
    app.processEvents()
    check("saved 指向已移除模型时回退到第一项",
          card2.cb_model.currentIndex() == 0, card2.cb_model.currentIndex())
    # 6 秒定时器已挂上但未到点（断言后立即停掉，防慢机上到点后起真线程）
    check("清单刷新定时器已启动", card._cat_timer.isActive())
    card._cat_timer.stop()
    card2._cat_timer.stop()
    # 热替换路径：模拟拉到新清单 → _on_catalog_done(changed=True)
    L.set_models([_good_model(id="ui-hot", name="UI 热更新模型")])
    card._on_catalog_done(True)
    app.processEvents()
    check("热更新后下拉重建",
          card.cb_model.count() == 1
          and card.cb_model.itemData(0) == "ui-hot",
          [card.cb_model.itemData(i) for i in range(card.cb_model.count())])
    # changed=False 不应打断当前选中
    card.cb_model.setCurrentIndex(0)
    card._on_catalog_done(False)
    app.processEvents()
    check("无变化时不重建下拉",
          card.cb_model.itemData(0) == "ui-hot")
    card.shutdown()
    card2.shutdown()
    check("shutdown 后定时器已停", not card._cat_timer.isActive())
    card.shutdown()                      # 幂等：重复调用不抛错
    check("shutdown 幂等（可重复调用）", True)
    # shutdown 之后 _dead 拦截回投
    card._dead = True
    card._on_catalog_done(True)         # 不应抛错
    check("shutdown 后回投被拦截不抛错", True)

    # 恢复原清单（进程内后续若还有断言用得上）
    L.set_models(orig_models)
    try:
        os.remove(C.cache_path())
    except OSError:
        pass

    print("\n%d/%d 通过" % (_N[0] - len(FAILS), _N[0]))
    if FAILS:
        print("失败项：", FAILS)
    return 0 if not FAILS else 1


if __name__ == "__main__":
    # 收尾时仍有 Qt 子对象存活，sys.exit 走析构链会段错误（139）——
    # 结果已经 flush，直接 _exit 绕过清理
    sys.stdout.flush()
    os._exit(main())
