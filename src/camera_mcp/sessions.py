from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .backends import MvsGenICamBackend
from .backends.base import GenICamBackend
from .backends.mvs_camera import (
    CAMERALINK_DEVICE_LAYER_MASK,
    CXP_DEVICE_LAYER_MASK,
    DEFAULT_DEVICE_LAYER_MASK,
    XOF_DEVICE_LAYER_MASK,
)
from .models import DeviceSessionInfo


@dataclass
class DeviceSession:
    session_id: str
    backend_name: str
    backend: GenICamBackend

    def info(self) -> DeviceSessionInfo:
        return DeviceSessionInfo(
            session_id=self.session_id,
            backend=self.backend_name,
            status=self.backend.status(),
        )


class DeviceSessionRegistry:
    """管理 GenICam 设备会话，一个会话同一时刻绑定一个后端。"""

    def __init__(self, capture_dir: Path):
        self.capture_dir = capture_dir
        self._sessions: dict[str, DeviceSession] = {}

    def get_or_create(self, session_id: str = "default", backend: str = "mvs") -> DeviceSession:
        if session_id in self._sessions:
            session = self._sessions[session_id]
            if session.backend_name != backend:
                raise ValueError(f"会话 {session_id} 已绑定后端 {session.backend_name}，不能切换为 {backend}")
            return session

        device_backend = self.create_backend(backend)
        session = DeviceSession(session_id=session_id, backend_name=backend, backend=device_backend)
        self._sessions[session_id] = session
        return session

    def get(self, session_id: str = "default") -> DeviceSession:
        if session_id not in self._sessions:
            raise ValueError(f"会话不存在：{session_id}")
        return self._sessions[session_id]

    def has_session(self, session_id: str = "default") -> bool:
        return session_id in self._sessions

    def list_sessions(self) -> list[DeviceSessionInfo]:
        return [session.info() for session in self._sessions.values()]

    def close(self, session_id: str = "default") -> DeviceSessionInfo:
        session = self.get(session_id)
        session.backend.close_device()
        return session.info()

    def shutdown(self) -> None:
        for session in list(self._sessions.values()):
            close = getattr(session.backend, "shutdown", None)
            if callable(close):
                close()

    def create_backend(self, backend: str, register_atexit: bool = True) -> GenICamBackend:
        if backend == "mvs":
            return MvsGenICamBackend(
                capture_dir=self.capture_dir,
                device_layer_mask=DEFAULT_DEVICE_LAYER_MASK,
                register_atexit=register_atexit,
            )
        if backend == "xof":
            return MvsGenICamBackend(
                capture_dir=self.capture_dir,
                device_layer_mask=XOF_DEVICE_LAYER_MASK,
                register_atexit=register_atexit,
            )
        if backend == "cxp":
            return MvsGenICamBackend(
                capture_dir=self.capture_dir,
                device_layer_mask=CXP_DEVICE_LAYER_MASK,
                register_atexit=register_atexit,
            )
        if backend == "cameralink":
            return MvsGenICamBackend(
                capture_dir=self.capture_dir,
                device_layer_mask=CAMERALINK_DEVICE_LAYER_MASK,
                register_atexit=register_atexit,
            )
        if backend in {"lc", "vir"}:
            # 这两类设备由 MVS 接口枚举 API 提供，不使用端设备枚举掩码。
            return MvsGenICamBackend(
                capture_dir=self.capture_dir,
                device_layer_mask=0,
                register_atexit=register_atexit,
            )
        raise ValueError(f"暂不支持后端：{backend}")


# 兼容旧公开名称。
CameraSession = DeviceSession
CameraSessionRegistry = DeviceSessionRegistry
