from __future__ import annotations

from .backends.mvs_camera import (
    TEST_CAMERA_IP,
    TEST_CAMERA_MODEL,
    TEST_CAMERA_SERIAL,
    CameraMcpError,
    MvsCameraBackend,
    format_code,
)

# 兼容旧入口：已有脚本仍可从 camera_mcp.hikrobot_camera 导入 HikrobotCameraManager。
HikrobotCameraManager = MvsCameraBackend

__all__ = [
    "CameraMcpError",
    "HikrobotCameraManager",
    "MvsCameraBackend",
    "TEST_CAMERA_IP",
    "TEST_CAMERA_MODEL",
    "TEST_CAMERA_SERIAL",
    "format_code",
]
