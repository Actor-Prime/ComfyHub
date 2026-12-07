# ComfyHub v0.8.52

## 修复
- 关窗偶发闪退（`Qt6Core.dll / 0xc0000409`）：退出时统一收尾后台线程（列表加载 / 备份快照 / 环境检测），先请求停止、最多等 3 秒，未退的强制终止并记日志

## 内部
- 新增 `tests/test_exit_threads.py`（14 条）：三类线程收尾、耗时有上限、`closeEvent` 完整收尾
- `tools/gitee_release_mgr.py` 上传超时 60s → 600s（59MB 便携包必超时），普通查询仍 60s，可用 `GITEE_TIMEOUT` 覆盖
- 后台线程改用「UI 对象属性 + gc 扫描」双路收集（`findChildren(QThread)` 取不到无父对象的 worker）

## 已知行为
- 关窗瞬间若后台正在跑耗时 HTTP 请求，退出最多等 3 秒

---

**安装提示**：安装包未做公开代码签名，SmartScreen 可能拦截 → 选「更多信息 → 仍要运行」，或将安装目录加入杀软白名单。

**下载**
- `ComfyHub_Setup_0.8.52.exe` — 安装版，44.1 MB
- `comfyhub_portable_0.8.52.zip` — 便携版，59.5 MB

**完整性**：设置 → 关于 → 「完整性自检」；软件自行核对签名与目录结构，无需手工比对任何文件。

```
SHA256: b925febd2179ddcc0c18e2250fcbdaf61099f8383aebedf80571ad770b1187cd  ComfyHub_Setup_0.8.52.exe
SHA256: 469021b53fc72bd27d887c849b265f168f565dadd2a76170d395709cc6daab31  comfyhub_portable_0.8.52.zip
```
