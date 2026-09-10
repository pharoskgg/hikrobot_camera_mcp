# 海康 GenICam 设备 MCP

这是一个基于海康 MVS SDK 的通用 GenICam 设备服务。相机、IO 板、采集卡、光源控制器和虚拟设备统一建模为 `DeviceInfo`，通过 `device_kind` 表达业务类型，通过 `handle_type` 区分 MVS 的端设备句柄和接口句柄。节点、命令、内存、XML、固件升级属于所有设备的通用能力；取流、采图和常用成像参数属于具备图像采集能力的设备扩展。

当前 Python 包名 `camera_mcp` 以及 `Camera*` API 为兼容历史调用暂时保留；新代码应从 `camera_mcp.genicam` 导入 `Device*`、`GenICam*` 类型，并使用 `list_devices` 和 `open_device`。

## 运行环境

- Windows，已安装海康 MVS SDK。默认安装目录为 `C:\Program Files (x86)\MVS`。
- Python 3.10 或更高版本，并确保 `python` 命令可以在终端中使用。
- Python 原生虚拟环境（`venv`）即可运行，不要求安装 Conda。

MVS SDK 属于相机厂商提供的系统级依赖，不能通过 `pip` 安装。安装 MVS 后，如果启动时提示找不到
`MvCameraControl.dll`，请将 MVS 的运行库目录加入系统 `PATH`，或在已配置 MVS 环境的终端中启动服务。

### 使用 Python 原生虚拟环境（推荐）

在项目根目录打开 PowerShell，执行以下命令：

```powershell
# 创建项目专用虚拟环境
python -m venv .venv

# 激活虚拟环境
.\.venv\Scripts\Activate.ps1

# 更新 pip 并以可编辑模式安装项目及依赖
python -m pip install --upgrade pip
python -m pip install -e .
```

如果 PowerShell 的执行策略阻止激活脚本，也可以不激活环境，直接使用虚拟环境中的 Python：

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
```

启动 MCP 服务：

```powershell
python -m camera_mcp.server
```

退出虚拟环境：

```powershell
deactivate
```

### 使用 Conda（可选）

如果本机已经使用 Conda，可以继续使用已有环境；以下示例使用名为 `ai` 的环境：

```powershell
conda run -n ai python -m pip install -e .
conda run -n ai python -m camera_mcp.server
```

### 真实相机冒烟测试

以下命令默认已激活 `.venv`。如果使用 Conda，请将 `python` 替换为
`conda run -n ai python`；如果未激活虚拟环境，请使用
`.\.venv\Scripts\python.exe`。

普通相机：

```powershell
python scripts\hardware_smoke.py
```

CXP 相机：

```powershell
python scripts\cxp_hardware_smoke.py
```

XoF 采集卡与相机：

```powershell
python scripts\fg_hardware_smoke.py
```

运行真实硬件测试前，请确认 MVS 已安装、相机在线，并根据实际设备修改脚本中的连接参数。

维护者真机测试设备（普通用户可忽略）：

- 测试相机：
  - IP：`10.22.114.138`
  - 型号：`MV-CL042-91GM`
  - 序列号：`DA6216078`
- CXP 测试设备：
  - 采集卡：`MV-GY1004`
  - 相机：`MV-CL08T5-500Y4M`
  - 相机序列号：`202606235`
- XoF 测试设备：
  - 采集卡：`MV-GS1104F`，序列号 `DA9603602`
  - 相机：`MV-CL16K5-110F2M`，序列号 `202607022`

## MCP 客户端配置示例

MCP 客户端应使用安装依赖的同一个 Python 解释器。下面以项目目录为
`E:\myworkstation\05ai\02camera_mcp`、虚拟环境目录为 `.venv` 为例；其他用户需要将路径替换为自己的绝对路径。

Python 原生虚拟环境配置：

```json
{
  "mcpServers": {
    "hikrobot-genicam": {
      "command": "E:\\myworkstation\\05ai\\02camera_mcp\\.venv\\Scripts\\python.exe",
      "args": ["-m", "camera_mcp.server"],
      "cwd": "e:\\myworkstation\\05ai\\02camera_mcp"
    }
  }
}
```

如果使用 Conda，则将 `command` 和 `args` 改为：

```json
{
  "command": "conda",
  "args": ["run", "-n", "ai", "python", "-m", "camera_mcp.server"],
  "cwd": "e:\\myworkstation\\05ai\\02camera_mcp"
}
```

## VSIX 发布与使用

发布包仅支持 Windows x64，内置 Python、MCP SDK 和本项目代码，不包含
`MvCameraControl.dll` 或设备驱动。客户需要自行安装海康 MVS 和对应硬件驱动。

构建发布包：

```powershell
python -m venv .build-venv
.\.build-venv\Scripts\python.exe -m pip install -e . -r packaging\requirements-build.txt
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build_release.ps1 `
  -Python .\.build-venv\Scripts\python.exe -Version 0.1.0
```

生成文件位于 `release\hikrobot-genicam-mcp-0.1.0.vsix`。用户安装 VSIX 并重载 VS Code 后，
扩展会直接向 VS Code 注册 MCP。命令面板还提供以下命令：

- `海康相机 MCP：接入 Codex`：写入 Codex 的 MCP 配置。
- `海康相机 MCP：接入 Claude Code`：写入 Claude Code 用户级 MCP 配置。
- `海康相机 MCP：检查运行环境`：检查运行程序、MVS DLL 和客户端命令。
- `海康相机 MCP：打开数据目录`：打开图片和诊断输出目录。

扩展默认从系统 `PATH` 和 MVS 默认安装目录查找 `MvCameraControl.dll`。自定义安装位置可在
VS Code 设置中填写 `cameraMcp.mvsDllPath`，该值会同步传递给 VS Code、Codex 和 Claude Code
启动的 MCP 进程。

## 工具列表

- `list_devices(device_kind="device", backend=None, interface_type=None)`：统一枚举设备。可传 `camera`、`io_board`、`frame_grabber`、`light_controller`、`virtual` 或自定义类型。
- `open_device(...)`：统一打开设备；支持按索引、IP、序列号或接口 ID 选择目标。
- `close_device(session_id="default")`：关闭当前会话中的设备并释放 SDK 句柄。
- `get_device_status(session_id="default")`：查看 SDK 状态、设备类型、当前设备和采集状态。
- `list_device_sessions()`：查看服务内维护的所有设备会话。
- `list_attached_devices(device_kind="device", session_id="default")`：枚举接口型设备下挂载的端设备。
- `get_node(name)` / `set_node(name, value)`：基于节点类型动态读写当前设备的 GenICam 节点。
- `execute_command_node(name)`：执行当前设备的 Command 类型节点。
- `read_memory(address, length)` / `write_memory(address, data_hex)`：读写当前设备原始内存，单次最多 1 MiB。
- `describe_feature(name)`、`export_genicam_xml()`、`list_genicam_features()`：查询和导出当前设备的 GenICam 能力。
- `start_firmware_upgrade(firmware_path, confirm=true)`：异步升级当前设备固件。
- `get_job(job_id)` / `list_jobs()`：查询固件升级等长任务。

图像采集扩展工具包括 `start_grabbing`、`stop_grabbing`、`capture_image`、`get_parameter` 和 `set_parameter`，仅适用于 `device_kind=camera`。`list_cameras`、`open_camera`、`list_frame_grabbers`、`open_frame_grabber`、`close_camera` 等旧工具仍可使用，但只作为兼容入口。

## 固件升级

固件升级通过 MVS SDK 的 `MV_CC_LocalUpgrade` 执行，并在后台线程中持续查询升级进度，不会阻塞 MCP 主调用。建议按以下顺序调用：

1. 使用 `open_device(...)` 打开目标设备，并核对返回的设备类型、型号和序列号。
2. 如果设备正在采集，调用 `stop_grabbing(...)`。
3. 调用 `start_firmware_upgrade(firmware_path="C:\\firmware\\camera.bin", confirm=true)`，保存返回的 `job_id`。
4. 使用 `get_job(job_id)` 查询进度，直到状态变为 `succeeded` 或 `failed`。
5. 升级成功后等待设备重启，再调用 `list_devices()` 核对版本并重新打开设备。

固件必须与设备型号和硬件版本完全匹配。升级期间不得断电、拔线或退出 MVS 驱动环境。厂商 Python 接口仅接受 ASCII 文件路径，因此固件路径不能包含中文。`timeout_seconds` 只限制固件发送完成后的进度等待阶段，无法安全中断正在执行的 SDK 固件传输。采集卡固件升级尚未在真机上验证，执行前务必确认固件与硬件匹配。

## Agent 使用约定

本 MCP 面向 AI Agent 调用，遵循以下约定可避免被错误结果误导：

- **区分接口实体与端设备**：`list_devices` 返回的 `handle_type="interface"` 是采集卡/光源控制器/虚拟/GigE
  束，`handle_type="device"` 是相机等端设备。判断当前设备先看 `get_device_status()` 的 `current_device.device_kind`，
  不要依赖调用时传入的 `device_kind`。
- **XoF / CameraLink / CXP 采集卡下相机的正确打开方式**：

  ```python
  # 打开采集卡（接口实体）
  open_device(backend="xof", device_kind="frame_grabber", interface_type="xof", session_id="fg")
  # 打开采集卡下的相机（端设备，用相机自身 serial 定位，不要传采集卡的 interface_id）
  open_device(backend="xof", device_kind="camera", serial="202607022", session_id="xof")
  ```

  不要传采集卡的 `interface_id` 去开相机（那只定位采集卡）；不要用 `open_camera(backend="mvs")` 开 xof 相机
  （默认后端是 mvs，与 xof 后端绑定冲突）。见下文「错误用法对照」。
- **会话语义**：一个会话同一时刻只打开一个设备，绑定首个后端后不允许切换；请求不一致的目标会报错而非静默。
  不同设备可用不同 `session_id` 并行打开（真机验证：采集卡与其下相机可同时打开、各自采集）。
- **以状态真实值为准**：接口路径下实际打开的是接口实体（frame_grabber），若误以 `device_kind="camera"`
  请求会收到明确报错，并提示正确的端设备打开方式。

### 错误用法对照

| 错误做法（会报错或误导） | 正确做法 |
| --- | --- |
| `open_camera(backend="mvs", serial=<xof相机>)`（默认 backend 与 xof 会话冲突） | `open_device(backend="xof", device_kind="camera", serial=<xof相机>, session_id="xof")` |
| `open_device(device_kind="camera", interface_type="xof", interface_id=<采集卡ID>)`（实际打开的是采集卡） | 去掉 `interface_id`，用相机 `serial` 走端设备枚举 |
| 会话已开 A 设备又请求开 B（会收到冲突报错） | 换新 `session_id` 打开 B，或先 `close_device` 再打开 |
| 依赖调用时传入的 `device_kind` 判断结果 | 读取 `get_device_status()` 的 `current_device.device_kind`/`handle_type` |

## 架构分层

- `backends/`：SDK 后端适配层。当前主实现为 `MvsGenICamBackend`，通用协议为 `GenICamBackend`；图像采集能力单独定义为 `ImageAcquisitionBackend`。
- `sessions.py`：会话管理。MCP 和未来 UI 都通过 `session_id` 访问设备；一个会话同一时刻只打开一个设备，会话绑定首个后端后不允许切换。
- `service.py`：通用应用服务 `GenICamApplicationService`，集中编排设备生命周期、节点读写、XML 导出和长任务登记。
- `features.py`：GenICam XML 解析层，用于分析设备能力节点。
- `jobs.py`：线程安全的长任务登记层，用于升级、抓包、诊断分析等耗时任务。
- `server.py`：MCP 适配层，只负责注册工具和转换响应。

## 注意事项

- MCP 响应只返回图片路径和元数据，不返回 base64 大图。
- 原始内存读写会绕过 GenICam 节点的类型、范围和访问模式检查；地址应从设备 XML 的寄存器地址定义获取，并按设备传输协议要求处理字节序。
- 当前默认使用 `default` 会话；多会话边界已建立，但还没有做多设备并发压力测试。
- 一个会话同一时刻只打开一个设备；不同会话可并行打开不同设备。真机验证（MV-GS1104F XoF 采集卡 + MV-CL16K5 相机）：采集卡会话与相机会话可同时打开、各自采集，互不干扰。
- 当前 CXP 和 XoF 通过 `MvCameraControl` 的 GenTL 设备类型接入，不包含采集卡高级缓存、驱动日志或独立 `MVFGControl` 绑定。
- 若同时使用普通 MVS、CXP 和 XoF 相机，建议分别使用 `session_id="default"`、`session_id="cxp"` 和 `session_id="xof"`。
- CameraLink 采集卡、光源控制卡（lc）和虚拟设备（vir）后端已实现但尚未在真机上验证，接入真实硬件后需补充冒烟记录。
- 如果启动时提示找不到 `MvCameraControl.dll`，请确认 MVS 运行环境已安装，且相关目录已加入系统 `PATH`。
