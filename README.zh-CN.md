# MinerU 本地 OCR 工作台

[English](README.md) | 简体中文

> **项目目的：**把 MinerU 从“能力很强的 OCR 引擎”整理为一个可长期使用的本地 Windows 文档工作台，适合扫描教材、练习册、公式页和多页 PDF 的实际处理流程。

## 为什么要做这个项目

MinerU 已经提供了文档解析、OCR、公式/表格识别和 VLM 等底层能力。但在日常使用中，还需要可靠的任务生命周期、结果恢复、原文与 OCR 对比、稳定的 PDF 导出，以及不依赖临时命令的硬件安装配置。

本项目在 **MinerU 外围**补齐这些能力，不是 MinerU 的分叉版本，也不替代 MinerU。项目锁定 MinerU 4.0.12 和 DocVortex 0.5.16，通过可审查的上游补丁增强行为，并提供本地浏览器工作台。仓库只包含**源代码和补丁**，不会提交 Python 运行时、模型权重、用户文档、数据库、日志或 OCR 输出。

## 基于 MinerU 的额外开发内容

| 领域 | 上游基础 | 本项目新增或修改 |
|---|---|---|
| OCR 与文档理解 | MinerU 小模型和 MinerU VLM | NVIDIA/AMD 硬件配置、ONNX DirectML 与 CPU 回退、llama.cpp Vulkan 配置、临时环境安装和运行时机检 |
| PDF 排版渲染 | DocVortex 0.5.16 | 原版面增强补丁：统一正文、公式安全空白与均衡断行、目录层级恢复、OCR 显式换行保留、公式中文字体回退 |
| 日常使用流程 | MinerU Gradio WebUI 与本地 API | 持久化 SQLite 任务中心、队列管理、取消/删除、完成结果恢复、原文与 Markdown 对比、图片 OCR 查看器 |
| Windows 部署运行 | Python 与依赖工具链 | 项目内便携 Python 运行时、本地离线模型源、仅回环监听、补丁生成、日志和硬件状态展示 |

OCR 模型和核心文档理解能力来自 MinerU，PDF 渲染内核来自 DocVortex。本项目的主要价值是：**集成层、任务工作流、稳定性修复和原版面 PDF 导出增强**。

## 主要能力

- 仅在 `127.0.0.1` 提供本地 MinerU WebUI 和 API
- 独立于浏览器生命周期的 SQLite 持久化任务中心
- 取消、删除任务，打开源文件或结果目录
- 从任务列表恢复完整的原生 Gradio 结果页面
- API 作业列表重置后仍能恢复完整的本地运行结果
- 在 Markdown/JSON 结果旁使用 PDF.js 预览源文件
- 支持文字区域选择和文字侧栏的图片 OCR 查看器
- 根据 OCR 结构导出保留原书版面的 PDF
- 不强制转换为 A4，保持源页面宽高比
- 普通正文使用文档级统一字号，公式优先使用可用空白、压缩间距和均衡断行，最后才缩放
- 原版面模式保留 OCR 文本块中的显式换行
- 为缺少逐项坐标的目录恢复层级缩进
- 为公式中的中文提供本地字体回退
- 支持 NVIDIA CUDA 和 AMD Windows（DirectML + Vulkan）硬件配置

## 范围与预期

- **源码仓库：**首次安装会下载 Python、依赖和模型。
- **本地单用户工具：**服务只监听回环地址，不包含身份认证。
- **不是 MinerU 官方发行版：**MinerU 和 DocVortex 仍遵循各自的许可证与声明。
- **硬件预期：**NVIDIA CUDA/LMDeploy 路径速度更快。AMD Windows 的 DirectML/Vulkan 路径已经可用并在 RX 6800 上测试，但 llama.cpp VLM 吞吐低于 CUDA/LMDeploy；日常使用 AMD 时建议优先选择 `Standard`。

## 系统要求

- Windows 10 或 Windows 11 x64
- 较新驱动的 NVIDIA 显卡，或支持 Vulkan 的 AMD Radeon 显卡
- 用于应用上游补丁的 Git
- [uv](https://docs.astral.sh/uv/) 0.13.4 或兼容版本
- 首次下载依赖和模型时需要网络
- 至少 15GB 可用磁盘空间

## 硬件配置

| 配置 | 小模型 | VLM | 要求 |
|---|---|---|---|
| `nvidia-cuda` | PyTorch CUDA | LMDeploy | NVIDIA 驱动、CUDA 12.8 构建 |
| `amd-windows` | ONNX Runtime DirectML | llama.cpp Vulkan | 支持 Vulkan 的 AMD 驱动；已在 RX 6800 上测试 |

锁定的运行环境目标：

- Python 3.12.15
- MinerU 4.0.12
- DocVortex 0.5.16
- NVIDIA：PyTorch 2.11.0+cu128 和 LMDeploy 0.17.0
- AMD：ONNX Runtime DirectML 1.24.4 和 Vulkan 版 `mineru-llama-cpp`

同一时间只有一套硬件配置在 `.venv` 中生效。切换配置时，安装器会先在候选环境中完成安装和验证，全部通过后才替换 `.venv`；模型缓存、任务记录和 OCR 输出均保留。

## 快速开始

```powershell
git clone https://github.com/Linus1024/local-ocr-workbench.git
cd local-ocr-workbench
.\scripts\install.ps1
```

如果 PowerShell 阻止运行本地脚本，可以只对当前命令绕过策略，不必修改系统全局设置：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1
```

`install.ps1` 默认自动检测当前显卡。需要时可以明确指定：

```powershell
.\scripts\install.ps1 -Hardware nvidia-cuda
.\scripts\install.ps1 -Hardware amd-windows
```

只安装依赖、暂不下载模型：

```powershell
.\scripts\install.ps1 -SkipModels
```

安装器会依次完成：

1. 安装项目内便携式 CPython 3.12.15 运行时。
2. 选择 NVIDIA 或 AMD 配置，并创建候选 `.venv`。
3. 应用 MinerU 和 DocVortex 补丁。
4. 校验 ONNX DirectML、CUDA 和 Vulkan 运行环境。
5. 原子替换 `.venv`，写入当前配置并生成 MinerU 配置。
6. 下载并校验对应配置的 Standard 模型。

## 运行与停止

双击 `启动 MinerU.cmd`，或运行：

```powershell
.\scripts\start.ps1
```

默认访问地址：

- MinerU WebUI：`http://127.0.0.1:7860`
- 任务中心：`http://127.0.0.1:7871`

使用 `停止 MinerU.cmd` 或下面的命令停止两个服务：

```powershell
.\scripts\stop.ps1
```

任务中心顶部会显示当前生效的后端，例如 `AMD · DirectML + Vulkan` 或 `NVIDIA · CUDA + LMDeploy`。如果 DirectML 或某个 ONNX 模型初始化失败，当前会话会回退 CPU 并记录警告。

## 仓库结构

```text
task-center/       持久化 FastAPI 任务中心及浏览器前端
scripts/           安装、补丁、硬件探测、启动、停止和验证脚本
patches/           针对 MinerU 和 DocVortex 锁定版本的上游补丁
assets/fonts/      本地公式中文字体回退和字体许可说明
config/            配置模板及 NVIDIA/AMD 硬件配置
requirements.*     锁定的 NVIDIA 和 AMD 依赖集合
tests/             轻量回归测试和合成 PDF 测试文件
docs/              架构、测试和故障排查说明
CHANGELOG.md       版本更新记录
```

## 隐私与安全

- 两个 HTTP 服务只监听本机回环地址。
- 未配置云端 OCR、远程 LLM 后处理或上传服务。
- 源文件和 OCR 输出保存在本地安装目录。
- 项目不提供身份认证，不应直接暴露到局域网或公网。

## 上游关系与许可证

OCR 引擎、解析器和渲染器来自 [MinerU](https://github.com/opendatalab/MinerU) 与 DocVortex。本仓库只提供针对锁定版本的兼容和增强补丁。再分发前请查看 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

项目自身代码采用 Apache License 2.0。被打补丁的上游组件继续遵循各自的原始许可证和附加条款。详见 [LICENSE](LICENSE)、[NOTICE](NOTICE) 和 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 文档入口

- [使用说明.md](使用说明.md) — 详细中文使用手册
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — 架构和数据流
- [docs/TESTING.md](docs/TESTING.md) — 回归测试和硬件验收
- [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) — 常见故障处理
- [CHANGELOG.md](CHANGELOG.md) — 版本历史
- [CONTRIBUTING.md](CONTRIBUTING.md) — 贡献和补丁规范
- [SECURITY.md](SECURITY.md) — 本地安全边界
