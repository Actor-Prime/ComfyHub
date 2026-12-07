# ComfyHub v0.8.57

## 修复
- **AMD 显卡（Radeon 780M 等）的 ROCm 加速一直装不上**：AMD 已改发行方式，旧的 nightly 源里 torch 依赖 `rocm==7.14.0a<构建日期>`，而这个包在源里根本不存在 → pip 必然报 `No matching distribution` → 回退 CPU。改用 AMD 官方多架构包后这条链路才通：
  - 安装 `torch[device-gfxXXXX]` / `torchvision[device-gfxXXXX]` / `torchaudio`，源为 `stable.repo.amd.com/rocm/whl-next/`
  - 按显卡架构拉原生内核（780M 用 `device-gfx1103`），**不需要 HIP SDK，也不再需要 `HSA_OVERRIDE_GFX_VERSION` 伪装**
  - 下载量从 3~5 GB 降到约 0.6~1.2 GB
  - 实测（干净环境）：装出 `torch 2.15.0+rocm10.2.0`、`HIP 7.17.26434`，导入正常
- 下载失败不再先把旧 torch 卸掉：改为「先下载到本地 → 下完才卸载安装」，网络中断时机器上原来的 torch 保持可用，重试还能复用已下载的包

## 内部
- ROCm 安装路径改为多架构优先，nightly 降为兜底；`pip_install` 支持 `pip download` 子命令
- 更新 5 个回归用例的断言（旧 nightly 行为 → 多架构），全量回归 173/173

---

**安装提示**：安装包未做公开代码签名，SmartScreen 可能拦截 → 选「更多信息 → 仍要运行」，或将安装目录加入杀软白名单。

**下载**
- `ComfyHub_Setup_0.8.57.exe` — 安装版，41.9 MB
- `comfyhub_portable_0.8.57.zip` — 便携版，56.6 MB

**完整性**：设置 → 关于 →「完整性自检」；软件自行核对签名与目录结构，无需手工比对任何文件。

```
SHA256: 4f08f2f029fad4d620ab5c944f1a1af7238eea884c882a8c073fb56ebeba258e  ComfyHub_Setup_0.8.57.exe
SHA256: 71b8974a300ddc59679048a30a475ee0c5273b7f2b398236e3a23226a8c56d65  comfyhub_portable_0.8.57.zip
```
