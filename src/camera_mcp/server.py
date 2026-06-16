from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from .hikrobot_camera import HikrobotCameraManager

mcp = FastMCP("hikrobot-camera-mcp")
manager = HikrobotCameraManager(capture_dir=Path.cwd() / "captures")


def _dump(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, list):
        return [_dump(item) for item in value]
    return value


@mcp.tool()
def list_cameras() -> list[dict[str, Any]]:
    """枚举当前在线的海康工业相机。"""
    return _dump(manager.list_cameras())


@mcp.tool()
def open_camera(index: int = 0, ip: str | None = None, serial: str | None = None) -> dict[str, Any]:
    """打开相机；可按 index、IP 或序列号选择，默认优先测试相机。"""
    return _dump(manager.open_camera(index=index, ip=ip, serial=serial))


@mcp.tool()
def close_camera() -> dict[str, Any]:
    """关闭当前相机并释放 SDK 句柄。"""
    return _dump(manager.close_camera())


@mcp.tool()
def get_camera_status() -> dict[str, Any]:
    """获取 SDK、相机打开状态和采集状态。"""
    return _dump(manager.status())


@mcp.tool()
def start_grabbing() -> dict[str, Any]:
    """开始相机采集。"""
    return _dump(manager.start_grabbing())


@mcp.tool()
def stop_grabbing() -> dict[str, Any]:
    """停止相机采集。"""
    return _dump(manager.stop_grabbing())


@mcp.tool()
def capture_image(format: str = "jpg", timeout_ms: int = 1000) -> dict[str, Any]:
    """采集一帧并保存到 captures 目录，返回文件路径和帧元数据。"""
    return _dump(manager.capture_image(image_format=format, timeout_ms=timeout_ms))


@mcp.tool()
def get_parameter(name: str) -> dict[str, Any]:
    """读取常用相机参数，如 ExposureTime、Gain、Width、Height、PixelFormat。"""
    return _dump(manager.get_parameter(name))


@mcp.tool()
def set_parameter(name: str, value: int | float | str) -> dict[str, Any]:
    """设置常用相机参数，设置后返回最新读取值。"""
    return _dump(manager.set_parameter(name, value))


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
