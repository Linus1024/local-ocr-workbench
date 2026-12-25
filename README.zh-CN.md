# MinerU 本地 OCR 工作台

[English](README.md) | 简体中文

这是一个面向 Windows 的本地 OCR 工作区，基于 **MinerU 4.0.12** 构建。项目增加了持久化任务管理、结果恢复、原文与 OCR 结果对比、图片文字选取，以及保留原书版面的 PDF 导出能力。

本仓库只包含源代码和上游补丁，**不包含** Python 运行时、模型权重、用户文档、数据库或生成的 OCR 结果。

## 功能

- 仅在 `127.0.0.1` 提供本地 MinerU WebUI 和 API
- 独立于浏览器生命周期的 SQLite 持久化任务中心
- 取消、删除任务，打开源文件或结果目录
- 从任务列表恢复完整的原生 Gradio 结果页面
- API 作业列表重置后自动恢复完整的本地 Gradio 运行结果
- 大型结果载荷未成功送达时自动切换到恢复页面
- 在 Markdown/JSON 结果旁使用 PDF.js 预览源文件
- 支持文字层选择和文字侧栏的图片 OCR 查看器
- 根据 OCR 结构导出保留原书版面的 PDF
- 不强制转换为 A4，保持源页面宽高比
- 普通正文使用文档级统一字号，公式优先利用空白和均衡断行，最后才缩放
- 原版面模式保留 OCR 文本块中的显式换行
- 为缺少逐项坐标的目录恢复层级缩进
- 为公式内中文提供本地字体回退
- 支持 NVIDIA CUDA 和 AMD Windows（DirectML + Vulkan）硬件配置

## 系统要求

- Windows 10 或 Windows 11 x64
- 较新驱动程序的 NVIDIA 显卡，或支持 Vulkan 的 AMD Radeon 显卡
- 用于应用上游补丁的 Git
- [uv](https://docs.astral.sh/uv/) 0.13.4 或兼容版本
- 首次安装依赖和模型时需要网络访问
- 至少 15GB 可用磁盘空间

支持的硬件配置：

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

## 安装

```powershell
git clone https://github.com/Linus1024/local-ocr-workbench.git
cd local-ocr-workbench
.\scripts\install.ps1
```

`install.ps1` 默认自动检测当前显卡。需要时也可以明确指定硬件配置：

```powershell
.\scripts\install.ps1 -Hardware nvidia-cuda
.\scripts\install.ps1 -Hardware amd-windows
```

同一时间只有一套硬件配置在 `.venv` 中生效。切换配置时，安装器会先在临时环境中完成依赖、补丁、加速后端和模型校验，全部通过后才替换 `.venv`；模型缓存、任务记录和 OCR 输出都会保留。切换配置前请先停止 MinerU。

安装器会依次完成：

1. 安装项目内便携式 CPython 3.12.15 运行时。
2. 选择 NVIDIA 或 AMD 硬件配置，并创建候选 `.venv`。
3. 应用 MinerU 和 DocVortex 上游补丁。
4. 校验 ONNX DirectML、CUDA 或 Vulkan 运行环境。
5. 原子替换 `.venv`，写入当前硬件配置和 MinerU 配置文件。
6. 下载并校验对应配置的 Standard 模型。

只安装依赖、暂不下载模型：

```powershell
.\scripts\install.ps1 -SkipModels
```

## 运行

双击 `启动 MinerU.cmd`，或运行：

```powershell
.\scripts\start.ps1
```

默认访问地址：

- MinerU WebUI：`http://127.0.0.1:7860`
- 任务中心：`http://127.0.0.1:7871`

使用 `停止 MinerU.cmd` 或 `.\scripts\stop.ps1` 停止两个服务。

任务中心顶部会显示当前生效的后端，例如：

- `AMD · DirectML + Vulkan`
- `NVIDIA · CUDA + LMDeploy`

如果 DirectML 或某个 ONNX 模型初始化失败，当前会话会自动回退 CPU 并记录状态警告。

## 仓库结构

```text
task-center/       持久化 FastAPI 任务中心及前端
scripts/           安装、补丁、启动、停止和维护脚本
patches/           针对 MinerU 和 DocVortex 的可审查上游补丁
assets/fonts/      本地公式中文字体回退及字体许可说明
config/            配置模板和 NVIDIA/AMD 硬件配置
requirements.*     锁定的 NVIDIA 和 AMD 依赖集合
tests/             轻量回归测试和合成 PDF 测试文件
docs/              架构、测试和故障排查说明
CHANGELOG.md       版本更新记录
```

## 隐私与安全

- 两个 HTTP 服务只监听本机回环地址。
- 未配置云端 OCR、远程 LLM 后处理或上传服务。
- 源文件和 OCR 输出均保存在本地安装目录。
- 项目不提供身份认证，不应直接暴露到局域网或公网。

## 与上游项目的关系

OCR 引擎、解析器和渲染器来自 MinerU 与 DocVortex。本仓库只提供针对锁定版本的兼容与增强补丁。再分发前请查看 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

## 许可证

项目自身代码采用 Apache License 2.0。被打补丁的上游组件继续遵循各自的原始许可证和附加条款。详见 [LICENSE](LICENSE)、[NOTICE](NOTICE) 和 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

更详细的任务中心、图片 OCR、页码范围和故障排查说明请查看 [使用说明.md](使用说明.md)。
