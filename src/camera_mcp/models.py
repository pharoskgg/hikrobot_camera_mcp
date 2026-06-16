from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class CameraDevice(BaseModel):
    index: int
    transport: str
    model_name: str = ""
    serial_number: str = ""
    user_defined_name: str = ""
    manufacturer: str = ""
    ip: str | None = None
    host_ip: str | None = None
    accessible: bool = False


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
    type: Literal["float", "int", "enum", "string"]
    value: Any
    min: int | float | None = None
    max: int | float | None = None
    increment: int | None = None
    supported: list[int] | None = None


class OperationResult(BaseModel):
    ok: bool = True
    message: str
    data: dict[str, Any] | None = None
