from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from .features import GenICamXmlAnalyzer
from .jobs import JobRegistry
from .models import (
    CameraDevice,
    CameraSessionInfo,
    CameraStatus,
    CaptureResult,
    FrameGrabberInfo,
    GenICamFeature,
    GenICamXmlExport,
    JobInfo,
    ParameterValue,
)
from .sessions import CameraSessionRegistry


class CameraApplicationService:
    """应用服务层；MCP、UI 和未来 HTTP API 都应复用这里。"""

    def __init__(self, root_dir: Path):
        self.root_dir = root_dir
        self.capture_dir = root_dir / "captures"
        self.diagnostics_dir = root_dir / "diagnostics"
        self.capture_dir.mkdir(parents=True, exist_ok=True)
        self.diagnostics_dir.mkdir(parents=True, exist_ok=True)
        self.sessions = CameraSessionRegistry(capture_dir=self.capture_dir)
        self.jobs = JobRegistry()
        self.xml_analyzer = GenICamXmlAnalyzer()

    def list_cameras(self, backend: str = "mvs", session_id: str = "default") -> list[CameraDevice]:
        camera_backend = self.sessions.create_backend(backend, register_atexit=False)
        try:
            return camera_backend.list_cameras()
        finally:
            shutdown = getattr(camera_backend, "shutdown", None)
            if callable(shutdown):
                shutdown()

    def list_frame_grabbers(self, interface_type: str = "xof", backend: str | None = None) -> list[FrameGrabberInfo]:
        normalized_interface = interface_type.lower()
        backend_name = backend or {
            "coaxpress": "cxp",
            "xoflink": "xof",
        }.get(normalized_interface, normalized_interface)
        camera_backend = self.sessions.create_backend(backend_name, register_atexit=False)
        try:
            return camera_backend.list_frame_grabbers(interface_type=interface_type)
        finally:
            shutdown = getattr(camera_backend, "shutdown", None)
            if callable(shutdown):
                shutdown()

    def open_camera(
        self,
        index: int = 0,
        ip: str | None = None,
        serial: str | None = None,
        session_id: str = "default",
        backend: str = "mvs",
    ) -> CameraStatus:
        return self.sessions.get_or_create(session_id, backend).backend.open_camera(index=index, ip=ip, serial=serial)

    def close_camera(self, session_id: str = "default") -> CameraStatus:
        if not self.sessions.has_session(session_id):
            return CameraStatus(sdk_initialized=False, opened=False, grabbing=False)
        return self.sessions.get(session_id).backend.close_camera()

    def status(self, session_id: str = "default") -> CameraStatus:
        if not self.sessions.has_session(session_id):
            return CameraStatus(sdk_initialized=False, opened=False, grabbing=False)
        return self.sessions.get(session_id).backend.status()

    def list_sessions(self) -> list[CameraSessionInfo]:
        return self.sessions.list_sessions()

    def start_grabbing(self, session_id: str = "default") -> CameraStatus:
        return self.sessions.get(session_id).backend.start_grabbing()

    def stop_grabbing(self, session_id: str = "default") -> CameraStatus:
        return self.sessions.get(session_id).backend.stop_grabbing()

    def capture_image(self, image_format: str = "jpg", timeout_ms: int = 1000, session_id: str = "default") -> CaptureResult:
        return self.sessions.get(session_id).backend.capture_image(image_format=image_format, timeout_ms=timeout_ms)

    def get_parameter(self, name: str, session_id: str = "default") -> ParameterValue:
        return self.sessions.get(session_id).backend.get_parameter(name)

    def set_parameter(self, name: str, value: int | float | str, session_id: str = "default") -> ParameterValue:
        return self.sessions.get(session_id).backend.set_parameter(name, value)

    def get_node(self, name: str, session_id: str = "default") -> ParameterValue:
        return self.sessions.get(session_id).backend.get_node(name)

    def set_node(self, name: str, value: int | float | bool | str, session_id: str = "default") -> ParameterValue:
        return self.sessions.get(session_id).backend.set_node(name, value)

    def execute_command(self, name: str, session_id: str = "default") -> dict[str, str]:
        return self.sessions.get(session_id).backend.execute_command(name)

    def describe_feature(self, name: str, session_id: str = "default") -> GenICamFeature:
        return self.sessions.get(session_id).backend.describe_feature(name)

    def export_genicam_xml(self, session_id: str = "default", max_bytes: int = 16 * 1024 * 1024) -> GenICamXmlExport:
        xml_text = self.sessions.get(session_id).backend.get_genicam_xml(max_bytes=max_bytes)
        features = self.xml_analyzer.list_features(xml_text, limit=100_000)
        saved_at = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        output_dir = self.diagnostics_dir / "genicam"
        output_dir.mkdir(parents=True, exist_ok=True)
        path = output_dir / f"{session_id}_{saved_at}.xml"
        path.write_text(xml_text, encoding="utf-8")
        return GenICamXmlExport(path=str(path.resolve()), bytes=len(xml_text.encode("utf-8")), feature_count=len(features), saved_at=saved_at)

    def list_genicam_features(self, session_id: str = "default", max_bytes: int = 16 * 1024 * 1024, limit: int = 500) -> list[GenICamFeature]:
        xml_text = self.sessions.get(session_id).backend.get_genicam_xml(max_bytes=max_bytes)
        return self.xml_analyzer.list_features(xml_text, limit=limit)

    def create_job_placeholder(self, job_type: str, message: str = "") -> JobInfo:
        return self.jobs.create(job_type=job_type, message=message)

    def list_jobs(self) -> list[JobInfo]:
        return self.jobs.list_jobs()

    def shutdown(self) -> None:
        self.sessions.shutdown()


def dump_model(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, list):
        return [dump_model(item) for item in value]
    return value
