# 开发日志

## 2026-08-19：统一 GenICam 设备抽象

### 目标

移除通用层对相机的默认假设。相机、IO 板、采集卡、光源控制器和虚拟设备统一视为 GenICam 设备，设备差异由 `device_kind`、句柄类型和实际能力节点表达。

### 主要变更

- 通用模型改为 `DeviceInfo`、`DeviceStatus`、`DeviceSessionInfo`，状态只暴露统一的 `current_device`。
- 通用边界改为 `GenICamBackend`、`MvsGenICamBackend`、`DeviceSessionRegistry` 和 `GenICamApplicationService`。
- 新增 `camera_mcp.genicam` 稳定导入入口，集中导出通用模型、协议、会话、服务和 MVS 后端。
- 新增统一入口 `list_devices`、`open_device`、`list_attached_devices` 和 `list_device_sessions`。
- `device_kind` 使用开放字符串，不把类型封闭在相机和采集卡两类中；当前约定包括 `device`、`camera`、`io_board`、`frame_grabber`、`light_controller` 和 `virtual`。
- MVS 的 `MV_CC_CreateHandle` 与 `MV_CC_CreateInterface` 差异收敛为内部 `handle_type`，关闭设备时按句柄类型释放。
- 图像采集、采图和常用成像参数留在 `ImageAcquisitionBackend` 扩展中；节点、命令、内存、XML 和固件升级属于通用设备能力。
- 原有 `Camera*` 类型和相机/采集卡工具保留为兼容别名或兼容入口，新代码不再依赖这些名称。
- 单元测试扩展到 35 项，覆盖 IO 板通用路由、光源控制器类型推断、统一状态模型、CameraLink 元数据解析和 XML 文件大小一致性。

### 真机验证（XoF）

- 采集卡 `MV-GS1104F`（序列号 `DA9603602`）成功枚举并以 `device_kind=frame_grabber` 打开；读取型号、厂商、序列号节点成功。
- 采集卡 XML 导出成功：1,333,314 字节、2,277 个特征节点，文件可被 XML 解析器重新加载。
- 通过采集卡接口成功枚举挂载相机 `MV-CL16K5-110F2M`（序列号 `202607022`）。
- 相机成功以 `device_kind=camera` 打开；读取型号、厂商、序列号及曝光、增益、宽度、像素格式等节点成功；`ExposureTime` 从 50.0 写为 51.0 后回读一致，并恢复为 50.0。
- 相机 XML 导出成功：1,179,531 字节、2,010 个特征节点，文件可被 XML 解析器重新加载。
- 相机成功开始采集并保存 16,384 × 2,048 JPEG，随后停止采集并关闭。
- 采集卡和相机关闭后重新枚举均为 `accessible=True`，确认句柄已经释放。
- 真机验证发现并修复 Windows 文本模式写 XML 时的 CRLF 转换问题；现在返回的 `bytes` 与实际文件大小一致。

## 2026-08-06：采集卡与其它 GenICam 设备支持

### 目标

把 MCP 会话从"只能打开相机"扩展为"可打开相机或采集卡等 GenICam 设备"，全部为加字段、加方法、加工具，保持现有工具名称与签名不变。

### 实现范围

- `CameraStatus` 新增 `device_kind`（camera/frame_grabber/none）与 `current_interface` 字段。
- `MvsCameraBackend` 内部句柄 `_camera` 泛化为 `_device`，可承载相机（`MV_CC_CreateHandle`）或采集卡（`MV_CC_CreateInterface`/`MV_CC_OpenInterface`）两类句柄。
- 新增 `open_frame_grabber(interface_type, index, interface_id)`：按 `MV_CC_EnumInterfaces` 枚举结果创建并打开采集卡句柄，异常时 `MV_CC_DestroyInterface` 回滚。
- 新增 `close_device()`：按 `device_kind` 分支关闭相机或采集卡；`close_camera()` 内部委托，旧调用方不受影响。
- 通用 GenICam 操作改用 `_require_device`：`get_node`/`set_node`/`execute_command`/`read_memory`/`write_memory`/`get_genicam_xml`/`describe_feature`/`upgrade_firmware`，相机与采集卡一致可用。
- 相机专属操作保持 `_require_camera` 守卫：`start_grabbing`/`stop_grabbing`/`capture_image`/`get_parameter`/`set_parameter`，采集卡会话明确报错。
- 新增 `list_cameras_by_interface(limit)`：`MV_CC_EnumDevicesByInterface` 枚举已打开采集卡挂载的相机。
- 接口类型扩展：`cameralink`/`cl`（`MV_CAMERALINK_INTERFACE`）、`lc`/`lightcontroller`（`MV_LC_INTERFACE`）、`vir`/`virtual`（`MV_VIR_INTERFACE`）、`gige`。
- `sessions.create_backend` 新增 `cameralink`（`MV_GENTL_CAMERALINK_DEVICE` 枚举范围）、`lc`/`vir`（设备层 mask 为 0，纯设备会话）。
- MCP 新增 4 个工具：`open_frame_grabber`、`close_device`、`get_device_status`、`list_cameras_by_interface`；已有工具 docstring 更新为"相机或采集卡"。

### 测试

- 新增 `tests/test_frame_grabber.py`，28 项单元测试全部通过：接口 mask/类型名映射、`_parse_frame_grabber` 字段解析、`open_frame_grabber` 打开/回滚/已打开 no-op、采集卡会话下相机操作守卫、通用操作可用、`close_device` 双分支、`list_cameras_by_interface` 枚举与校验、会话后端绑定规则、service 路由。
- 修复 `test_memory_access.py`、`test_firmware_upgrade.py` 中因 `_camera` 改名 `_device` 的回归。
- `python -m compileall src scripts tests`：通过。
- `python -m unittest discover tests`：28 项全部通过。

### 真机验证（XoF）

- 新增 `scripts/fg_hardware_smoke.py`，覆盖采集卡段与相机会话两段独立流程。
- 采集卡：`MV-GS1104F`，序列号 `DA9603602`。
  - 枚举采集卡、`open_frame_grabber`（device_kind=frame_grabber）、节点读取（DeviceModelName=MV-GS1104F）、GenICam 能力节点 100 个、XML 导出 1.33MB/2277 特征、`list_cameras_by_interface` 枚举挂载相机、取流守卫拦截、`close_device` 全部通过。
- 相机：`MV-CL16K5-110F2M`，序列号 `DB1573338`。
  - 枚举（accessible=True）、打开、开始采集、保存 16384×240 JPEG、常用参数读写、停止采集、关闭全部通过；`Height` 节点不存在（线阵相机无高度节点，`MV_E_NODE_NOT_FOUND`）为预期容错。
- 发现并记录 SDK 占用语义：采集卡句柄打开期间，其下相机 `MV_CC_IsDeviceAccessible` 返回 False、`MV_CC_OpenDevice` 返回 `MV_E_ACCESS_DENIED`；关闭采集卡后相机恢复可访问。采集卡与其下相机需独立会话、分时打开。

### 后续边界

- CameraLink 采集卡、光源控制卡（lc）、虚拟设备（vir）后端已实现，未在真机验证。
- 采集卡固件升级路径与相机一致（`MV_CC_LocalUpgrade`），未在真机验证。
- 独立 `MVFGControl` 后端仍为后续方向。

## 2026-07-09：固件升级

- 新增异步固件升级工具 `start_firmware_upgrade`，接入 `MV_CC_LocalUpgrade` 和升级进度查询接口。
- 新增 `get_job`，扩展任务模型的进度与起止时间，并为任务登记表增加线程安全保护。
- 固件升级要求显式传入 `confirm=true`，升级前校验文件、会话和采集状态，任务结束后释放相机句柄。

## 2026-07-09：CXP 相机接入

### 实现范围

- 新增 `cxp` 后端，使用 `MV_GENTL_CXP_DEVICE` 单独枚举 CXP 相机。
- 支持通过 `MV_CXP_INTERFACE` 枚举 CXP 采集卡。
- 解析 `stCXPInfo`，返回型号、序列号、厂商、采集卡 ID、设备 ID 和设备版本。
- `ExposureTime` 对不实现标准微秒节点的线阵相机自动回退到 `ExposureTimeAbs` 或 `ExposureTimeArea`。
- MCP 工具支持 `list_cameras(backend="cxp")`、`list_frame_grabbers(interface_type="cxp")` 和 `open_camera(backend="cxp", session_id="cxp")`。
- 新增 `scripts/cxp_hardware_smoke.py`，覆盖采集卡枚举、相机枚举、打开、开始采集、单帧保存、参数读取、停止采集和关闭。

### 真机验证

- 采集卡：`MV-GY1004`，序列号 `DB0135246`。
- 相机：`MV-CL08T5-500Y4M`，序列号 `202606235`。
- 已验证独占打开、开始采集、保存 8192×2048 Mono8 JPEG、读写常用参数、停止采集和关闭。

## 2026-06-18：XoF 采集卡相机接入 v1

### 目标

在不新增独立 `MvFgBackend` 的前提下，复用海康 `MvCameraControl` 的 GenTL/XoF 能力，让 MCP 服务具备 XoFLink 采集卡和 XoF 相机的第一版接入能力，同时保持原有 GigE/USB/GenTL-GigE 默认链路不变。

### 主要变更

- 新增 `FrameGrabberInfo` 数据模型，用于返回采集卡 ID、显示名、序列号、型号、厂商、版本和 PCIe 信息。
- 扩展 `CameraDevice`，补充 `interface_id`、`device_id`、`device_version`，用于承载 XoF 相机元数据。
- `MvsCameraBackend` 支持可配置设备枚举范围：
  - `mvs` 后端保持原有 `GigE + USB3 + GenTL-GigE`。
  - `xof` 后端只枚举 `MV_GENTL_XOF_DEVICE`。
- 新增 `list_frame_grabbers(interface_type="xof")`，通过 `MV_CC_EnumInterfaces` 和 `MV_INTERFACE_INFO_LIST` 枚举 XoFLink 采集卡。
- XoF 相机解析使用 `stXoFInfo`，不依赖 GigE 的 IP 字段。
- XoF 的 `MV_CC_IsDeviceAccessible` 结果仅作为状态展示，不作为打开前硬阻断。
- SDK 初始化和反初始化改为进程级共享引用计数，避免多个 backend/session 互相影响。
- `list_cameras()` 改用临时后端枚举，避免默认 `default/mvs` 会话阻塞 `backend="xof"` 的枚举。
- 同一 `session_id` 不允许切换后端，避免一个会话在 `mvs` 和 `xof` 之间静默复用。
- README 和架构设计文档已更新 XoF v1 能力边界，并保留独立 `MVFGControl` 后端作为后续方向。

### 验证结果

- `python -m compileall src scripts`：通过。
- `list_frame_grabbers(interface_type="xof")`：当前环境返回空列表。
- `list_cameras(backend="xof")`：当前环境返回空列表。
- `camera_mcp.server` 导入验证：通过。
- 默认 MVS 枚举：成功枚举到多台 GigE 设备。
- `conda run -n ai python scripts\hardware_smoke.py`：通过。
  - 测试相机：`10.22.114.138`
  - 型号：`MV-CL042-91GM`
  - 序列号：`DA6216078`
  - 输出图片：`captures\20260618_101604_575133_frame_1.jpg`
  - 图像尺寸：`4096 x 480`

### 使用提示

- 默认相机链路继续使用 `backend="mvs"` 和 `session_id="default"`。
- XoF 相机建议使用 `backend="xof"` 和 `session_id="xof"`。
- XoF v1 只覆盖采集卡枚举、XoF 相机枚举、打开、采图、参数/节点读写和 GenICam XML 导出。

### 后续边界

- 暂未接入独立采集卡 SDK `MVFGControl`。
- 暂未实现采集卡高级缓存管理、驱动日志、采集卡诊断和复杂多相机压力验证。
- 当前 XoF 硬件验证环境未枚举到 XoF 采集卡或 XoF 相机，后续接入真实 XoF 硬件后需要补充硬件冒烟记录。
