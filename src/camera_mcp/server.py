from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from .service import CameraApplicationService, dump_model

mcp = FastMCP("hikrobot-camera-mcp")
service = CameraApplicationService(root_dir=Path.cwd())


@mcp.tool()
def list_cameras(backend: str = "mvs", session_id: str = "default") -> list[dict[str, Any]]:
    """枚举当前在线的海康工业相机；CXP 或 XoF 相机请传对应 backend。"""
    return dump_model(service.list_cameras(backend=backend, session_id=session_id))


@mcp.tool()
def list_frame_grabbers(interface_type: str = "xof", backend: str | None = None) -> list[dict[str, Any]]:
    """枚举 CXP 或 XoFLink 采集卡；backend 留空时跟随 interface_type。"""
    return dump_model(service.list_frame_grabbers(interface_type=interface_type, backend=backend))


@mcp.tool()
def open_camera(
    index: int = 0,
    ip: str | None = None,
    serial: str | None = None,
    session_id: str = "default",
    backend: str = "mvs",
) -> dict[str, Any]:
    """打开相机；CXP/XoF 建议使用同名 backend 和独立 session_id。"""
    return dump_model(service.open_camera(index=index, ip=ip, serial=serial, session_id=session_id, backend=backend))


@mcp.tool()
def close_camera(session_id: str = "default") -> dict[str, Any]:
    """关闭当前相机并释放 SDK 句柄。"""
    return dump_model(service.close_camera(session_id=session_id))


@mcp.tool()
def get_camera_status(session_id: str = "default") -> dict[str, Any]:
    """获取 SDK、相机打开状态和采集状态。"""
    return dump_model(service.status(session_id=session_id))


@mcp.tool()
def start_grabbing(session_id: str = "default") -> dict[str, Any]:
    """开始相机采集。"""
    return dump_model(service.start_grabbing(session_id=session_id))


@mcp.tool()
def stop_grabbing(session_id: str = "default") -> dict[str, Any]:
    """停止相机采集。"""
    return dump_model(service.stop_grabbing(session_id=session_id))


@mcp.tool()
def capture_image(format: str = "jpg", timeout_ms: int = 1000, session_id: str = "default") -> dict[str, Any]:
    """采集一帧并保存到 captures 目录，返回文件路径和帧元数据。"""
    return dump_model(service.capture_image(image_format=format, timeout_ms=timeout_ms, session_id=session_id))


@mcp.tool()
def get_parameter(name: str, session_id: str = "default") -> dict[str, Any]:
    """读取常用相机参数，如 ExposureTime、Gain、Width、Height、PixelFormat。"""
    return dump_model(service.get_parameter(name, session_id=session_id))


@mcp.tool()
def set_parameter(name: str, value: int | float | str, session_id: str = "default") -> dict[str, Any]:
    """设置常用相机参数，设置后返回最新读取值。"""
    return dump_model(service.set_parameter(name, value, session_id=session_id))


@mcp.tool()
def list_camera_sessions() -> list[dict[str, Any]]:
    """列出当前 MCP 服务内维护的相机会话。"""
    return dump_model(service.list_sessions())


@mcp.tool()
def get_node(name: str, session_id: str = "default") -> dict[str, Any]:
    """按 GenICam 节点名读取任意支持节点。"""
    return dump_model(service.get_node(name, session_id=session_id))


@mcp.tool()
def set_node(name: str, value: int | float | bool | str, session_id: str = "default") -> dict[str, Any]:
    """按 GenICam 节点名设置任意支持节点。"""
    return dump_model(service.set_node(name, value, session_id=session_id))


@mcp.tool()
def execute_command_node(name: str, session_id: str = "default") -> dict[str, str]:
    """执行 GenICam Command 类型节点。"""
    return service.execute_command(name, session_id=session_id)


@mcp.tool()
def read_memory(address: int, length: int, session_id: str = "default") -> dict[str, Any]:
    """按原始地址读取设备内存，返回小写十六进制数据；单次最多读取 1 MiB。"""
    return dump_model(service.read_memory(address=address, length=length, session_id=session_id))


@mcp.tool()
def write_memory(address: int, data_hex: str, session_id: str = "default") -> dict[str, Any]:
    """将十六进制字节串写入设备原始地址；写入后尝试清除 GenICam 节点缓存，单次最多写入 1 MiB。"""
    return dump_model(service.write_memory(address=address, data_hex=data_hex, session_id=session_id))


@mcp.tool()
def describe_feature(name: str, session_id: str = "default") -> dict[str, Any]:
    """查询 GenICam 节点类型、访问权限和读写能力。"""
    return dump_model(service.describe_feature(name, session_id=session_id))


@mcp.tool()
def export_genicam_xml(session_id: str = "default", max_bytes: int = 16777216) -> dict[str, Any]:
    """导出当前相机 GenICam XML 到 diagnostics/genicam。"""
    return dump_model(service.export_genicam_xml(session_id=session_id, max_bytes=max_bytes))


@mcp.tool()
def list_genicam_features(session_id: str = "default", max_bytes: int = 16777216, limit: int = 500) -> list[dict[str, Any]]:
    """解析 GenICam XML 并列出相机能力节点。"""
    return dump_model(service.list_genicam_features(session_id=session_id, max_bytes=max_bytes, limit=limit))


@mcp.tool()
def start_firmware_upgrade(
    firmware_path: str,
    confirm: bool,
    session_id: str = "default",
    timeout_seconds: int = 1800,
) -> dict[str, Any]:
    """异步升级当前相机固件；调用前必须停止采集，并以 confirm=true 明确确认风险。"""
    return dump_model(
        service.start_firmware_upgrade(
            firmware_path=firmware_path,
            confirm=confirm,
            session_id=session_id,
            timeout_seconds=timeout_seconds,
        )
    )


@mcp.tool()
def get_job(job_id: str) -> dict[str, Any]:
    """按任务 ID 查询固件升级等长任务的状态和进度。"""
    return dump_model(service.get_job(job_id))


@mcp.tool()
def list_jobs() -> list[dict[str, Any]]:
    """列出固件升级等长任务的状态和进度。"""
    return dump_model(service.list_jobs())


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
