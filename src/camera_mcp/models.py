from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel


class CameraDevice(BaseModel):
    index: int
    transport: str
    model_name: str = ""
    serial_number: str = ""
    user_defined_name: str = ""
    manufacturer: str = ""
    ip: str | None = None
    host_ip: str | None = None
    interface_id: str | None = None
    device_id: str | None = None
    device_version: str | None = None
    accessible: bool = False


class FrameGrabberInfo(BaseModel):
    index: int
    interface_type: str
    interface_id: str = ""
    display_name: str = ""
    serial_number: str = ""
    model_name: str = ""
    manufacturer: str = ""
    device_version: str = ""
    user_defined_name: str = ""
    pcie_info: int = 0


class CameraStatus(BaseModel):
    sdk_initialized: bool
    opened: bool
    grabbing: bool
    current_device: CameraDevice | None = None


class CaptureResult(BaseModel):
    path: str
    format: Literal["jpg", "bmp"]
    width: int
    height: int
    pixel_type: int
    frame_number: int
    frame_length: int
    host_timestamp: int
    saved_at: str


class ParameterValue(BaseModel):
    name: str
    type: Literal["float", "int", "enum", "string", "bool", "command"]
    value: Any
    min: int | float | None = None
    max: int | float | None = None
    increment: int | None = None
    supported: list[int] | None = None


class OperationResult(BaseModel):
    ok: bool = True
    message: str
    data: dict[str, Any] | None = None


class CameraSessionInfo(BaseModel):
    session_id: str
    backend: str
    status: CameraStatus


class GenICamFeature(BaseModel):
    name: str
    type: str
    access_mode: str | None = None
    readable: bool | None = None
    writable: bool | None = None
    description: str | None = None


class GenICamXmlExport(BaseModel):
    path: str
    bytes: int
    feature_count: int
    saved_at: str


class MemoryReadResult(BaseModel):
    address: int
    length: int
    data_hex: str


class MemoryWriteResult(BaseModel):
    address: int
    length: int
    cache_invalidated: bool
    cache_invalidation_error: str | None = None


class JobInfo(BaseModel):
    job_id: str
    type: str
    status: Literal["pending", "running", "succeeded", "failed"]
    progress: int = 0
    message: str = ""
    result: dict[str, Any] | None = None
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None
