from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .backends import MvsCameraBackend
from .backends.base import CameraBackend
from .models import CameraSessionInfo


@dataclass
class CameraSession:
    session_id: str
    backend_name: str
    backend: CameraBackend

    def info(self) -> CameraSessionInfo:
        return CameraSessionInfo(
            session_id=self.session_id,
            backend=self.backend_name,
            status=self.backend.status(),
        )


class CameraSessionRegistry:
    """管理相机会话，为 MCP 和未来 UI 提供同一套会话边界。"""

    def __init__(self, capture_dir: Path):
        self.capture_dir = capture_dir
        self._sessions: dict[str, CameraSession] = {}

    def get_or_create(self, session_id: str = "default", backend: str = "mvs") -> CameraSession:
        if session_id in self._sessions:
            return self._sessions[session_id]

        camera_backend = self._create_backend(backend)
        session = CameraSession(session_id=session_id, backend_name=backend, backend=camera_backend)
        self._sessions[session_id] = session
        return session

    def get(self, session_id: str = "default") -> CameraSession:
        return self.get_or_create(session_id=session_id)

    def list_sessions(self) -> list[CameraSessionInfo]:
        return [session.info() for session in self._sessions.values()]

    def close(self, session_id: str = "default") -> CameraSessionInfo:
        session = self.get(session_id)
        session.backend.close_camera()
        return session.info()

    def shutdown(self) -> None:
        for session in list(self._sessions.values()):
            close = getattr(session.backend, "shutdown", None)
            if callable(close):
                close()

    def _create_backend(self, backend: str) -> CameraBackend:
        if backend != "mvs":
            raise ValueError(f"暂不支持后端：{backend}")
        return MvsCameraBackend(capture_dir=self.capture_dir)
