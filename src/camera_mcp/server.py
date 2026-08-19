from __future__ import annotations

from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from .service import GenICamApplicationService, dump_model

mcp = FastMCP("hikrobot-genicam-mcp")
service = GenICamApplicationService(root_dir=Path.cwd())


@mcp.tool()
def list_devices(
    device_kind: str = "device",
    backend: str | None = None,
    interface_type: str | None = None,
) -> list[dict[str, Any]]:
    """枚举 GenICam 设备；device_kind 可为 camera、io_board、frame_grabber、light_controller 等。

    返回里的 handle_type="interface" 表示采集卡/光源控制器/虚拟/GigE 接口束，handle_type="device" 表示相机等端设备。
    XoF/CameraLink/CXP 采集卡下的相机只以端设备（device）形式枚举，使用 camera + 相机自身 serial 打开。
    """
    return dump_model(
        service.list_devices(
            device_kind=device_kind,
            backend=backend,
            interface_type=interface_type,
        )
    )


@mcp.tool()
def open_device(
    device_kind: str = "device",
    index: int = 0,
    ip: str | None = None,
    serial: str | None = None,
    interface_type: str | None = None,
    interface_id: str | None = None,
    session_id: str = "default",
    backend: str | None = None,
) -> dict[str, Any]:
    """按统一设备模型打开 GenICam 设备，并绑定到指定会话。

    分开两路设备：
    - 端设备（相机等）：传 device_kind="camera" 且用 serial 或 ip 定位；例如 XoF 相机用
      open_device(backend="xof", device_kind="camera", serial=<相机序列号>, session_id="xof")。
    - 接口实体（采集卡等）：传 interface_type 且 device_kind 为 frame_grabber/light_controller 等；interface_id
      仅用于定位采集卡本身，不能用来打开其下的相机。

    会话已打开设备时，若请求目标一致则幂等返回；不一致则报错（换新 session_id 并行，或先 close_device）。
    接口路径下实际打开的是接口实体，返回状态的 current_device.device_kind 反映真实类型。
    """
    return dump_model(
        service.open_device(
            device_kind=device_kind,
            index=index,
            ip=ip,
            serial=serial,
            interface_type=interface_type,
            interface_id=interface_id,
            session_id=session_id,
            backend=backend,
        )
    )


@mcp.tool()
def list_cameras(backend: str = "mvs", session_id: str = "default") -> list[dict[str, Any]]:
    """兼容入口：枚举 device_kind=camera 的设备。"""
    return dump_model(service.list_cameras(backend=backend, session_id=session_id))


@mcp.tool()
def list_frame_grabbers(interface_type: str = "xof", backend: str | None = None) -> list[dict[str, Any]]:
    """兼容入口：枚举接口型设备；推荐改用 list_devices。"""
    return dump_model(service.list_frame_grabbers(interface_type=interface_type, backend=backend))


@mcp.tool()
def open_camera(
    index: int = 0,
    ip: str | None = None,
    serial: str | None = None,
    session_id: str = "default",
    backend: str = "mvs",
) -> dict[str, Any]:
    """兼容入口：打开 device_kind=camera 的设备。

    注意默认 backend="mvs"；采集卡（如 XoF）下的相机请改用
    open_device(backend="xof", device_kind="camera", serial=<相机序列号>, session_id=<新会话>)，
    否则会因后端绑定差异报错或打开错误设备。
    """
    return dump_model(service.open_camera(index=index, ip=ip, serial=serial, session_id=session_id, backend=backend))


@mcp.tool()
def open_frame_grabber(
    interface_type: str = "xof",
    index: int = 0,
    interface_id: str | None = None,
    session_id: str = "default",
) -> dict[str, Any]:
    """兼容入口：打开接口型设备；推荐改用 open_device。"""
    return dump_model(
        service.open_frame_grabber(
            interface_type=interface_type,
            index=index,
            interface_id=interface_id,
            session_id=session_id,
        )
    )


@mcp.tool()
def close_camera(session_id: str = "default") -> dict[str, Any]:
    """兼容入口：关闭当前会话中的设备。"""
    return dump_model(service.close_camera(session_id=session_id))


@mcp.tool()
def close_device(session_id: str = "default") -> dict[str, Any]:
    """关闭当前会话中的 GenICam 设备并释放 SDK 句柄。"""
    return dump_model(service.close_device(session_id=session_id))


@mcp.tool()
def get_camera_status(session_id: str = "default") -> dict[str, Any]:
    """兼容入口：获取当前会话的设备状态。"""
    return dump_model(service.status(session_id=session_id))


@mcp.tool()
def get_device_status(session_id: str = "default") -> dict[str, Any]:
    """获取会话中设备的打开状态、设备类型和采集状态。"""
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
    """兼容入口：列出当前 MCP 服务内维护的设备会话。"""
    return dump_model(service.list_sessions())


@mcp.tool()
def list_device_sessions() -> list[dict[str, Any]]:
    """列出当前 MCP 服务内维护的 GenICam 设备会话。"""
    return dump_model(service.list_sessions())


@mcp.tool()
def list_attached_devices(
    device_kind: str = "device",
    session_id: str = "default",
    limit: int = 64,
) -> list[dict[str, Any]]:
    """枚举当前接口型设备下挂载的设备。"""
    return dump_model(
        service.list_attached_devices(
            device_kind=device_kind,
            session_id=session_id,
            limit=limit,
        )
    )


@mcp.tool()
def list_cameras_by_interface(session_id: str = "default", limit: int = 64) -> list[dict[str, Any]]:
    """兼容入口：枚举接口型设备下挂载的相机。"""
    return dump_model(service.list_cameras_by_interface(session_id=session_id, limit=limit))


@mcp.tool()
def get_node(name: str, session_id: str = "default") -> dict[str, Any]:
    """按 GenICam 节点名读取当前设备的任意支持节点。"""
    return dump_model(service.get_node(name, session_id=session_id))


@mcp.tool()
def set_node(name: str, value: int | float | bool | str, session_id: str = "default") -> dict[str, Any]:
    """按 GenICam 节点名设置当前设备的任意支持节点。"""
    return dump_model(service.set_node(name, value, session_id=session_id))


@mcp.tool()
def execute_command_node(name: str, session_id: str = "default") -> dict[str, str]:
    """执行当前设备的 GenICam Command 类型节点。"""
    return service.execute_command(name, session_id=session_id)


@mcp.tool()
def read_memory(address: int, length: int, session_id: str = "default") -> dict[str, Any]:
    """按原始地址读取当前设备内存，返回小写十六进制数据；单次最多读取 1 MiB。"""
    return dump_model(service.read_memory(address=address, length=length, session_id=session_id))


@mcp.tool()
def write_memory(address: int, data_hex: str, session_id: str = "default") -> dict[str, Any]:
    """将十六进制字节串写入当前设备；写入后尝试清除节点缓存，单次最多写入 1 MiB。"""
    return dump_model(service.write_memory(address=address, data_hex=data_hex, session_id=session_id))


@mcp.tool()
def describe_feature(name: str, session_id: str = "default") -> dict[str, Any]:
    """查询当前设备 GenICam 节点的类型、访问权限和读写能力。"""
    return dump_model(service.describe_feature(name, session_id=session_id))


@mcp.tool()
def export_genicam_xml(session_id: str = "default", max_bytes: int = 16777216) -> dict[str, Any]:
    """导出当前设备的 GenICam XML 到 diagnostics/genicam。"""
    return dump_model(service.export_genicam_xml(session_id=session_id, max_bytes=max_bytes))


@mcp.tool()
def list_genicam_features(session_id: str = "default", max_bytes: int = 16777216, limit: int = 500) -> list[dict[str, Any]]:
    """解析当前设备的 GenICam XML 并列出能力节点。"""
    return dump_model(service.list_genicam_features(session_id=session_id, max_bytes=max_bytes, limit=limit))


@mcp.tool()
def start_firmware_upgrade(
    firmware_path: str,
    confirm: bool,
    session_id: str = "default",
    timeout_seconds: int = 1800,
) -> dict[str, Any]:
    """异步升级当前设备固件；调用前必须停止采集，并以 confirm=true 明确确认风险。"""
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
