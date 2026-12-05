<div align="center">

# ComfyHub

**轻量级 ComfyUI 多实例启动管理器**

一键安装环境 · 多实例管理 · 工作流智能安装 · 依赖管理 · 免梯国内源优化

`PySide6` · `便携免安装` · `~47MB`

> ⚠️ **实验性半成品项目（Work-in-Progress）**：功能持续迭代中，未经充分测试，
> 请勿以成品标准评估或用于生产环境。

</div>

---

## 📖 这是什么

ComfyHub 是一个面向**普通用户**的 ComfyUI 启动管理器，目标是把"部署 ComfyUI"从折腾变成点按钮：

- 🚀 **一键安装**：便携 Python + ComfyUI 源码 + pip 依赖 + PyTorch（按显卡自动匹配 CUDA/CPU 版）全自动装好，装完自动注册为实例
- 🎛️ **多实例管理**：多个 ComfyUI 环境并存，独立配置端口/显存策略/启动参数，一键启停
- 🎛️ **启动模式（插件方案）**：把"当前启用了哪些插件"存成命名方案，一键切换。不同模型/工作流用不同插件组合，启动更快、不打架；方案随实例隔离
- 🔍 **重复节点检查**：静态扫描已启用插件，找出同名节点冲突（后加载会覆盖先加载，是出图玄学的主因），并建议用启动模式只留一方
- 🔁 **批量运行（防 OOM）**：ComfyUI 页「批量运行」按钮 → 选工作流、设执行次数与"每 N 次重启实例"，避免长跑显存碎片累积爆显存；也可用 CLI `batch` 子命令脚本化
- 🔔 **任务完成通知**：ComfyUI 出图结束时弹系统托盘通知（成功显示生成张数、失败显示错误原因），长任务不用守着屏幕
- 🧬 **工作流智能安装**：导入任意工作流 JSON → 自动扫描缺失的插件和模型 → 生成安装计划一键执行（安装前自动环境快照，可回滚）
- 📦 **依赖管理**：pip 包检测/搜索/卸载，六种方式安装新依赖（包名 / requirements.txt / whl 轮子 / python 脚本 / 常用依赖勾选 / 自定义命令）
- 🛡️ **环境备份救援**：一键备份还原 pip 环境；救援快照可回滚"装坏"的插件
- 🧠 **模型库**：分类标签页浏览模型文件，支持从网盘导入（复制/剪切）、直链下载（断点续传）
- 🎨 **界面主题**：深色 / 浅色 / 跟随系统 / 自定义（面板半透明 + 自选背景图），保存后即时生效
- 🌏 **中英双语**：设置页可切 English（首批覆盖主界面与设置页，其余页面持续补齐）
- 🇨🇳 **国内裸连友好**：npmmirror / 阿里云 / 华为云 / gh-proxy 多源轮换，全程无需科学上网

## 🚀 快速开始

### 方式一：下载安装包（推荐）

1. 从 [Releases](../../releases) 下载最新安装包（`ComfyHub_Setup_*.exe`）
2. 双击运行安装包 → 按向导安装 → 从开始菜单/桌面启动

> 📦 **发布策略**：Release 只保留**最新 10 个版本**的安装包。更早版本仍保留更新说明与 tag，
> 需要旧版可按 tag 自行从源码构建。双端配额有限，这一步由 `tools/prune_release_assets.py` 每次发版自动执行。

### 方式二：已有 ComfyUI 环境

1. 打开 ComfyHub → 顶栏「＋ 添加」
2. 选择你的 ComfyUI 根目录（含 `main.py`）和 Python 解释器
3. 保存后即可纳入统一管理

### 方式三：从源码运行

```bash
git clone https://gitee.com/leimengstudio/ComfyHub.git
cd ComfyHub
pip install PySide6 psutil pillow -i https://mirrors.aliyun.com/pypi/simple/
python main.py
```

## ⚙️ 功能详解

### 一键安装向导

| 步骤 | 内容 | 来源 |
|---|---|---|
| 1/4 | 便携 Python 3.13（免安装版，自带 pip） | npmmirror（实测 7MB/s） |
| 2/4 | ComfyUI 源码 | GitHub（可配 ghproxy 代理） |
| 3/4 | pip 依赖 | 阿里云镜像 |
| 4/4 | PyTorch 按显卡匹配 | N卡驱动≥580→cu130 / ≥525→cu126 / A卡→ROCm（gfx 架构匹配，780M 走家族内核）/ 其余→CPU |

- 支持断点续传，中断重跑不重来
- 安装中按钮全锁定，防误触；失败可返回重试
- 已有环境自动检测跳过（源码存在/依赖已装则秒过）

### 高级启动设置（11 项）

启动端口 / 生成设备 GPU·CPU / 显存优化 / Cross Attention 优化 / 采样预览 / 强制 FP16 / 快速模式 / 禁用智能显存 / 局域网访问 / 自动打开浏览器 / 自定义启动参数

### 远程实例（连另一台机器 / 云镜像）

实例设置里选「远程实例」，填一个地址即可（`http://192.168.1.20:8188`、`https://xxx.platform.com`，云平台的 Token / 自定义请求头都支持）：

| 能力 | 远程实例 |
|---|---|
| 提交工作流、队列监控、中断任务、取图、批量跑 | ✅ 走 HTTP API，和本地一样 |
| AI 助手工具、任务完成通知 | ✅ |
| 显存/系统状态、节点清单、模型清单 | ✅ |
| 启停远端进程、内核升级、装插件、pip 依赖修复、模型库扫描、读日志 | ❌ 依赖本机文件系统，界面已明确禁用 |

只有 SSH 入口的平台，可先 `ssh -L 8189:127.0.0.1:8188 user@host` 建隧道，再把地址填成 `http://127.0.0.1:8189`。

### 环境检测（7 项清单）

GIT / Python / PyTorch / PyTorch CUDA 或 ROCm（按显卡命名）/ 显卡 / 显卡驱动 / CPU——后台逐项检测，绿徽章通过红徽章异常。

### 工作流智能安装

```
选择工作流 JSON → 扫描节点 → 匹配本地插件/模型 → 生成安装计划
→ [可选] 环境快照 → git clone 插件 + pip 装依赖 + 下载模型 → 完成
```

支持 UI 导出和 API 两种格式；模型下载自动走 HF 镜像。

## 🔧 从源码构建便携版

```bash
pip install pyinstaller
pyinstaller --noconfirm --windowed --name ComfyHub --icon assets/icon.ico --add-data "assets;assets" --hidden-import PySide6.QtSvg main.py
```

产物在 `dist/ComfyHub/`，整个目录拷走即可分发。

## ❓ FAQ

**Q: 下载需要挂 VPN 吗？**
A: 不需要。Python/Git/依赖走国内镜像；GitHub 源码可在设置配 ghproxy 代理；HuggingFace 自动切 hf-mirror.com；torch CUDA 直连较慢但支持断点续传。

**Q: 便携 Python 装在哪？会不会污染系统？**
A: `%APPDATA%\ComfyHub\tools\`，所有实例共享；删除该目录即卸载，不写注册表、不动系统 PATH。

**Q: 杀毒软件报毒？**
A: PyInstaller 打包的程序可能被误报，加入白名单即可；有条件可做代码签名彻底消除。

**Q: 崩溃了怎么排查？**
A: 看 `%APPDATA%\ComfyHub\crash.log`——内置黑匣子记录完整异常堆栈。

## 🗺️ 路线图

- [x] 多实例管理 / 一键安装 / 环境检测 / 依赖管理 / 备份救援
- [ ] 工作流依赖一键安装端到端实测（框架已就绪）
- [x] CivitAI / HF 站内搜索下载（多源：CivitAI、HF 镜像、ModelScope、Comfy-Org，含分页与断点续传）
- [x] ComfyUI 内核版本管理（内核页逐版本切换 + 自动安装该版本配套依赖，可回滚）
- [ ] 插件市场（Gitee 镜像索引）
- [ ] FluxGym LoRA 训练集成
- [ ] AMD 显卡支持

## ⚠️ 免责声明

本软件按"现状"提供，不附带任何明示或默示保证：

- 未签名程序可能触发 Windows SmartScreen 提示，点「仍运行」即可；介意可自行上传 virustotal.com 复核
- 「彻底删除」「备份还原」「快照回滚」等操作具有破坏性，请自行做好重要文件备份，开发者不对数据丢失承担责任
- 下载的 ComfyUI / 插件 / 模型版权归各自作者；使用模型生成内容请遵守当地法律法规
- **实验性半成品项目**：未经充分测试，请勿以成品标准评估或用于生产环境
- **本软件由 AI 辅助生成**，开发者不对代码版权归属作解释与承诺
- **商业用途责任自负**：允许任何使用，由此产生的一切后果与责任均与开发者无关

完整声明见 [DISCLAIMER.txt](DISCLAIMER.txt)。继续使用即表示已阅读并同意全部内容。

## 📄 开源协议

[MIT License](LICENSE)（LICENSE 只放标准 MIT 全文，便于平台自动识别协议）

附加声明见 [DISCLAIMER.txt](DISCLAIMER.txt)：实验性半成品、AI 辅助生成的版权说明、
商业用途责任自负。它**不改变 MIT 授予的任何权利**。

---

<div align="center">

**ComfyHub** · 让每个人都能用上 ComfyUI

</div>


---

## 📁 项目结构

```
ComfyHub/
├── main.py                # 入口
├── app/                   # 源码（业务层 + ui/ 界面层）
├── assets/                # 图标资源（随包携带）
├── docs/                  # 文档
├── packaging/             # 打包配置（ComfyHub.spec / build_exe.bat / installer.iss）
└── tests/                 # 自动化验证脚本（冒烟 / 安装链路 / 实例运行探活）
```

详细的目录说明、分层约束和开发命令见 **[docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md)**。

### 常用命令

```bash
python main.py                    # 源码运行
python tests/smoke.py             # 冒烟测试
packaging\build_exe.bat           # 打包便携版（输出 dist/ComfyHub-portable.zip）
python tests/sim_core_flow.py     # 验证安装链路
python tests/sim_run_instance.py "F://path//to//ComfyUI" 8199   # 启动实例并探活
```

## 版权合规

本项目遵循严格的版权合规原则（详见 [docs/COMPLIANCE.md](docs/COMPLIANCE.md)）：

- **零版权风险**：不使用 GPL/AGPL 等传染性许可代码；PySide6 以 LGPL 合规方式使用（onedir 打包，用户可替换 Qt 库）
- **可借鉴不可抄**：功能设计可参考竞品，代码/文案/资源一律独立实现（记录见 [docs/COMPETITORS.md](docs/COMPETITORS.md)）
- **来源可追溯**：第三方组件许可见 [THIRD_PARTY_LICENSES.txt](THIRD_PARTY_LICENSES.txt)，素材来源见 [assets/SOURCES.md](assets/SOURCES.md)
- **数据源**：插件目录来自 ComfyUI-Manager 公开清单，下载量来自 ComfyUI 官方 Registry，模型检索来自 CivitAI / HuggingFace（hf-mirror）/ ModelScope / Comfy-Org 公开接口（均为运行时拉取，不随程序分发）

本项目以 **MIT** 许可发布，见 [LICENSE](LICENSE)。
