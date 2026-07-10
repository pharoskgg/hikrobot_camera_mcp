# 开发日志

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
