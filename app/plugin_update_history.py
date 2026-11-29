# -*- coding: utf-8 -*-
"""插件更新历史读写（0.8.42 T03，纯 Python 无 Qt，可被脚本测试直测）

文件态 schema（设计 §3.3①）：<数据根>/update_history.json

    {"version": 1,
     "instances": {"inst_xxx": [Batch, ...]}}

    Batch     = {id, ts, action, plugins: [PluginChange, ...]}
    action    ∈ update_all | update | rollback | switch_version
    PluginChange = {name, dir, branch, old, new, result}
    result    ∈ ok | up_to_date | fail | rolled_back | switched

约定（§4.2-1 边界表）：
  · 每实例保留最近 20 批（新在前，先进先出裁剪）；
  · 写盘 = tmp + os.replace 原子替换；
  · 文件损坏/字段缺失 → 当空处理并重建，**不阻断更新主流程**；
  · 写失败（磁盘满等）→ 仅 log_exc，更新结果照常返回（历史是辅助功能）。
"""
import json
import os
import time
import uuid

# 每实例保留批次数（设计 §3.3①）
KEEP_BATCHES = 20

_ACTIONS = ("update_all", "update", "rollback", "switch_version")
_RESULTS = ("ok", "up_to_date", "fail", "rolled_back", "switched")


def path(inst_id: str = "") -> str:
    """历史文件路径：单文件按实例分组（inst_id 仅占位，schema 见 §3.3①）

    实现里所有读写都经本函数取路径 —— 测试打桩它即可隔离到临时目录。
    """
    from app.paths import data_root
    return os.path.join(data_root(), "update_history.json")


def _load_file() -> dict:
    """读全量；任何异常（不存在/损坏/非 dict）→ 当空结构，绝不抛"""
    empty = {"version": 1, "instances": {}}
    try:
        with open(path(), "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return empty
    except Exception:               # noqa: BLE001  损坏当空（§4.2 边界表）
        return empty
    if not isinstance(data, dict):
        return empty
    inst_map = data.get("instances")
    if not isinstance(inst_map, dict):
        inst_map = {}
    return {"version": 1, "instances": inst_map}


def _save_file(data: dict) -> None:
    """原子写；失败仅 log_exc —— 历史写盘绝不能反过来弄挂更新"""
    try:
        p = path()
        d = os.path.dirname(p)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
    except Exception:               # noqa: BLE001
        try:
            from app.log import log_exc
            log_exc("update_history save failed")
        except Exception:           # noqa: BLE001
            pass


def load(inst_id: str) -> list:
    """该实例的批次列表（≤20，新在前）；坏条目跳过"""
    batches = _load_file()["instances"].get(str(inst_id or ""))
    if not isinstance(batches, list):
        return []
    return [b for b in batches
            if isinstance(b, dict) and isinstance(b.get("plugins"), list)]


def begin_batch(inst_id: str, action: str) -> dict:
    """生成批次骨架（id/ts/action/plugins=[]）；inst_id 由 finish_batch 传入"""
    act = str(action or "update")
    if act not in _ACTIONS:
        act = "update"
    ts = time.strftime("%Y-%m-%dT%H:%M:%S")
    bid = "b_%s_%s" % (time.strftime("%Y%m%d_%H%M%S"), uuid.uuid4().hex[:4])
    return {"id": bid, "ts": ts, "action": act, "plugins": []}


def record_plugin(batch: dict, name: str, dir: str, old: str,
                  branch: str, new: str, result: str) -> None:
    """往批次里追加一条插件变更（字段缺失一律空串，绝不抛）"""
    if not isinstance(batch, dict):
        return
    plugins = batch.setdefault("plugins", [])
    if not isinstance(plugins, list):
        return
    res = str(result or "")
    if res not in _RESULTS:
        res = "fail"
    plugins.append({
        "name": str(name or ""),
        "dir": str(dir or ""),
        "branch": str(branch or ""),
        "old": str(old or ""),
        "new": str(new or ""),
        "result": res,
    })


def finish_batch(inst_id: str, batch: dict) -> None:
    """追加到实例列表头部 → 裁到 20 → 原子写盘（§3.4）"""
    if not inst_id or not isinstance(batch, dict):
        return
    data = _load_file()
    inst_map = data["instances"]
    lst = inst_map.get(str(inst_id))
    if not isinstance(lst, list):
        lst = []
    lst.insert(0, batch)
    inst_map[str(inst_id)] = lst[:KEEP_BATCHES]
    _save_file(data)


def prune(inst_id: str, keep: int = KEEP_BATCHES) -> None:
    """显式裁剪（finish_batch 已内裁；本函数供独立调用/测试）"""
    try:
        keep = max(1, int(keep))
    except (TypeError, ValueError):
        keep = KEEP_BATCHES
    data = _load_file()
    lst = data["instances"].get(str(inst_id))
    if isinstance(lst, list) and len(lst) > keep:
        data["instances"][str(inst_id)] = lst[:keep]
        _save_file(data)
