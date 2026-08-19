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

## MCP 操作指南（Agent 必读）

操作本 MCP 前先遵循以下约定，避免被错误结果误导。

### 标准操作流程

1. `list_devices` 枚举设备，重点观察返回里的 `device_kind`、`handle_type`、`serial_number`、`interface_id`：
   - `handle_type="interface"` 表示采集卡 / 光源控制器 / 虚拟 / GigE 接口束（由 `open_device` 接口路径打开）；
   - `handle_type="device"` 表示相机等端设备（串号 `serial_number` 唯一标识）。
2. `open_device` 用 `serial` 或 `ip` 定位设备，并放在互相独立的 `session_id` 中。
3. 需要切换目标设备时，优先**换新的 `session_id`**（多个会话可并行、互不影响），而不是关掉现有设备。

### XoF / CameraLink / CXP 采集卡下的相机

采集卡是接口实体、相机是它下面的端设备，**务必区分**：

- 打开采集卡：`open_device(backend="xof", device_kind="frame_grabber", interface_type="xof", session_id="fg")`。
- 打开采集卡下的相机：`open_device(backend="xof", device_kind="camera", serial=<相机序列号>, session_id="cam")`
  ——用相机自身串号走端设备枚举，**不要**传采集卡的 `interface_id`（`interface_id` 只会定位采集卡）。
- 相机是端设备、有独立串号；不要用 `open_camera` 打开 xof 相机——
  `open_camera` 默认 `backend="mvs"`，与 xof 后端绑定冲突，会报错。

### 会话语义

- 多个 `session_id` 真并行：各自独享一个后端实例与 SDK 句柄，可同时打开、同时采集。真机验证确认
  采集卡（`session_id="fg"`）与其下相机（`session_id="cam"`）可在不同会话里**同时打开、各自采集**。
- 同一会话内同时只绑一个后端、只开一个设备；已有设备打开时，请求不一致的目标会收到明确报错
  （提示换新会话或先 close_device），**不会静默**。无定位参数且 device_kind 一致的重复打开是幂等操作。

### 以状态真实值为准

- 判断当前设备，先看 `get_device_status()` 返回里的 `current_device.device_kind` 与 `handle_type`，
  不要依赖自己刚传给 `open_device` 的 `device_kind`（接口路径下实际打开的是接口实体，如 frame_grabber）。

## Agent 专用要求

每次回答用户前必须称呼用户为 `kgg`。回答问题、编写文档和代码注释均必须使用中文。
