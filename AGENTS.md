# Repository Guidelines

## 项目结构与模块组织

本仓库是基于海康 MVS SDK 的 Python MCP 服务。主要源码位于 `src/camera_mcp/`：`server.py` 负责 MCP 工具注册，`service.py` 负责编排业务流程，`sessions.py` 管理相机会话，`features.py` 解析 GenICam XML，`jobs.py` 维护长任务登记，`backends/` 放置 SDK 后端适配，`vendor/` 放置厂商 SDK 绑定或兼容代码。`scripts/` 存放本地辅助脚本，例如硬件冒烟测试。`doc/` 存放设计文档。`captures/` 和 `diagnostics/` 是运行产物目录，不应提交临时图片或诊断输出。

## 构建、测试与本地开发命令

- `conda run -n ai python -m pip install -e .`：以可编辑模式安装项目。
- `conda run -n ai python -m camera_mcp.server`：启动 MCP 服务。
- `conda run -n ai python scripts\hardware_smoke.py`：连接真实相机做冒烟测试。
- `python -m pip install -e .`：在非 conda 环境中安装，需确保 Python 版本不低于 3.10。

当前项目未配置独立构建脚本，依赖声明在 `pyproject.toml` 中维护。

## 代码风格与命名约定

使用 Python 3.10+，遵循 PEP 8，缩进为 4 个空格。模块、函数和变量使用 `snake_case`，类名使用 `PascalCase`，常量使用 `UPPER_SNAKE_CASE`。新增 MCP 工具时，将协议层转换保留在 `server.py`，把相机操作、文件落盘和长任务逻辑放在服务层或后端层，避免在工具注册函数中堆叠 SDK 细节。注释和文档统一使用中文，注释只解释不明显的设计原因或边界条件。

## 测试指南

仓库目前没有单元测试目录。新增测试时建议放在 `tests/`，文件命名为 `test_*.py`，优先覆盖服务层、会话管理和 GenICam 解析逻辑；依赖真实相机的测试应放在 `scripts/` 或以明确名称标记为硬件测试。运行硬件测试前确认 MVS 已安装、相机在线，并避免把 `captures/`、`diagnostics/` 中生成的文件提交。

## 提交与拉取请求规范

历史提交使用 Conventional Commits，例如 `feat: add hikrobot camera mcp`、`refactor: add extensible camera service layers`。继续使用 `feat:`、`fix:`、`refactor:`、`docs:`、`test:` 等前缀，提交信息使用英文简短描述。PR 应说明变更目的、影响范围、验证命令和硬件依赖；涉及文档或界面时附截图或生成文件路径；关联 issue 时在描述中标明。

## 安全与配置提示

不要提交本机 SDK 路径、相机 IP、序列号之外的敏感配置。若启动时提示找不到 `MvCameraControl.dll`，先检查 MVS 安装目录和系统 `PATH`。MCP 响应应返回图片路径和元数据，不要直接返回 base64 大图。

## Agent 专用要求

每次回答用户前必须称呼用户为 `kgg`。回答问题、编写文档和代码注释均必须使用中文。
