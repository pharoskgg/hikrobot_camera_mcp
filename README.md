# 海康工业相机 MCP

这是一个基于海康 MVS SDK 的 Python MCP 服务，面向本机工业相机控制。第一版使用 `MvCameraControl`，覆盖枚举、打开、关闭、采集、保存图片和常用参数读写。

## 运行环境

- MVS 安装目录：`C:\Program Files (x86)\MVS`
- Python 环境：conda `ai`
- 测试相机：
  - IP：`10.22.114.138`
  - 型号：`MV-CL042-91GM`
  - 序列号：`DA6216078`

首次安装：

```powershell
conda run -n ai python -m pip install -e .
```

启动 MCP：

```powershell
conda run -n ai python -m camera_mcp.server
```

真实相机冒烟测试：

```powershell
conda run -n ai python scripts\hardware_smoke.py
```

## MCP 客户端配置示例

```json
{
  "mcpServers": {
    "hikrobot-camera": {
      "command": "conda",
      "args": ["run", "-n", "ai", "python", "-m", "camera_mcp.server"],
      "cwd": "e:\\myworkstation\\05ai\\02camera_mcp"
    }
  }
}
```

## 工具列表

- `list_cameras()`：枚举在线相机。
- `open_camera(index=0, ip=None, serial=None)`：打开相机，未指定时优先匹配测试相机。
- `close_camera()`：关闭相机并释放句柄。
- `get_camera_status()`：查看 SDK、打开和采集状态。
- `start_grabbing()` / `stop_grabbing()`：开始或停止采集。
- `capture_image(format="jpg", timeout_ms=1000)`：采集一帧，保存到 `captures/`，返回图片路径和元数据。
- `get_parameter(name)` / `set_parameter(name, value)`：读写 `ExposureTime`、`Gain`、`AcquisitionFrameRate`、`Width`、`Height`、`PixelFormat`。

## 注意事项

- MCP 响应只返回图片路径和元数据，不返回 base64 大图。
- 当前版本只维护一个活动相机，不做多相机并发。
- 当前版本不接入采集卡 SDK `MVFGControl`。
- 如果启动时提示找不到 `MvCameraControl.dll`，请确认 MVS 运行环境已安装，且相关目录已加入系统 `PATH`。
