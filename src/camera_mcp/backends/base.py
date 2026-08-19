from __future__ import annotations

from typing import Any, Callable, Protocol

from ..models import (
    CaptureResult,
    DeviceInfo,
    DeviceStatus,
    GenICamFeature,
    MemoryReadResult,
    MemoryWriteResult,
    ParameterValue,
)


class GenICamBackend(Protocol):
    """所有 GenICam 设备后端共同实现的通用能力。"""

    def list_devices(
        self,
        device_kind: str = "device",
        interface_type: str | None = None,
    ) -> list[DeviceInfo]: ...

    def open_device(
        self,
        device_kind: str = "device",
        index: int = 0,
        ip: str | None = None,
        serial: str | None = None,
        interface_type: str | None = None,
        interface_id: str | None = None,
    ) -> DeviceStatus: ...

    def close_device(self) -> DeviceStatus: ...

    def status(self) -> DeviceStatus: ...

    def list_attached_devices(self, device_kind: str = "device", limit: int = 64) -> list[DeviceInfo]: ...

    def get_node(self, name: str) -> ParameterValue: ...

    def set_node(self, name: str, value: int | float | bool | str) -> ParameterValue: ...

    def execute_command(self, name: str) -> dict[str, str]: ...

    def read_memory(self, address: int, length: int) -> MemoryReadResult: ...

    def write_memory(self, address: int, data_hex: str) -> MemoryWriteResult: ...

    def get_genicam_xml(self, max_bytes: int = 16 * 1024 * 1024) -> str: ...

    def describe_feature(self, name: str) -> GenICamFeature: ...

    def upgrade_firmware(
        self,
        firmware_path: str,
        progress_callback: Callable[[int], None] | None = None,
        timeout_seconds: int = 1800,
    ) -> dict[str, Any]: ...


class ImageAcquisitionBackend(GenICamBackend, Protocol):
    """相机等具备图像采集能力的设备后端扩展。"""

    def start_grabbing(self) -> DeviceStatus: ...

    def stop_grabbing(self) -> DeviceStatus: ...

    def capture_image(self, image_format: str = "jpg", timeout_ms: int = 1000) -> CaptureResult: ...

    def get_parameter(self, name: str) -> ParameterValue: ...

    def set_parameter(self, name: str, value: int | float | str) -> ParameterValue: ...


# 兼容旧类型名；协议的主名称不再绑定相机。
CameraBackend = GenICamBackend
