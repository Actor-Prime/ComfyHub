# ComfyHub v0.8.58

## 新增
- **开机自启**（设置 → 启动）：默认关闭，勾选保存后生效。开机只驻留系统托盘、不弹窗口，点托盘图标再打开；移动程序目录后会自动更正注册表里的路径，卸载时一并清除。

## 修复
- **AMD 780M 改用真机验证过的版本组合**：之前让 pip 取最新（torch 2.15.0+rocm10.2.0），这条路径只在无显卡的机器上验过 import，没人跑过实际出图。现在 780M（gfx1103）优先装 `torch 2.13.0+rocm10.0.0` / `torchvision 0.28.0+rocm10.0.0` / `torchaudio 2.11.0.2+rocm10.0.0` —— 这套已在客户机器上跑通完整链路（ComfyUI 启动、`Device: cuda:0 AMD Radeon 780M Graphics : native`、DynamicVRAM 生效、102 秒就绪）。
- 钉住的版本若在 AMD 源里下架，自动退回最新版重试，不会卡在一个已删除的版本上；退回前会清掉旧版本的残留 wheel，避免两个版本混装。

## 内部
- 区分「版本不存在」与「网络中断」：前者退回最新版，后者直接报错让用户重试，不白跑第二轮完整下载。
- 新增 `tests/test_autostart.py`（37 项）、`tests/test_amd_pinned_version.py`（34 项），全量回归 175/175。

---

**安装提示**：安装包未做公开代码签名，SmartScreen 可能拦截 → 选「更多信息 → 仍要运行」，或将安装目录加入杀软白名单。

**下载**
- `ComfyHub_Setup_0.8.58.exe` — 安装版，41.9 MB
- `comfyhub_portable_0.8.58.zip` — 便携版，56.6 MB

**完整性**：设置 → 关于 →「完整性自检」；软件自行核对签名与目录结构，无需手工比对任何文件。

```
SHA256: 3fa6fedd15842233cb8273d0b62a430c2646f46606ef7164f57f209e7d138c21  ComfyHub_Setup_0.8.58.exe
SHA256: 58734c11de35d9347fd4283b2f448aa829e7df18e3d8b1fe1d5938e65ac84d2c  comfyhub_portable_0.8.58.zip
```
