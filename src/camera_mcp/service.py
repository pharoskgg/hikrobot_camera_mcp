from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from .features import GenICamXmlAnalyzer
from .jobs import JobRegistry
from .models import (
    CaptureResult,
    DeviceInfo,
    DeviceSessionInfo,
    DeviceStatus,
    GenICamFeature,
    GenICamXmlExport,
    JobInfo,
    MemoryReadResult,
    MemoryWriteResult,
    ParameterValue,
)
from .sessions import DeviceSessionRegistry

# MVS 接口类型到枚举配置的映射。
BACKEND_BY_INTERFACE = {
    "cxp": "cxp",
    "coaxpress": "cxp",
    "xof": "xof",
    "xoflink": "xof",
    "cameralink": "cameralink",
    "cl": "cameralink",
    "lc": "lc",
    "lightcontroller": "lc",
    "vir": "vir",
    "virtual": "vir",
    "gige": "mvs",
}

DEVICE_KIND_BY_INTERFACE = {
    "cxp": "frame_grabber",
    "coaxpress": "frame_grabber",
    "xof": "frame_grabber",
    "xoflink": "frame_grabber",
    "cameralink": "frame_grabber",
    "cl": "frame_grabber",
    "lc": "light_controller",
    "lightcontroller": "light_controller",
    "vir": "virtual",
    "virtual": "virtual",
    "gige": "interface",
}


def _backend_name_for_interface(interface_type: str) -> str:
    return BACKEND_BY_INTERFACE.get(interface_type.lower(), interface_type)


def _device_kind_for_interface(interface_type: str) -> str:
    return DEVICE_KIND_BY_INTERFACE.get(interface_type.lower(), "device")


def _default_interface_for_kind(device_kind: str) -> str | None:
    normalized = device_kind.lower().replace("-", "_")
    if normalized in {"frame_grabber", "framegrabber", "fg"}:
        return "xof"
    if normalized in {"light_controller", "lightcontroller", "light"}:
        return "lc"
    if normalized in {"virtual", "vir"}:
        return "vir"
    if normalized == "interface":
        return "gige"
    return None


class GenICamApplicationService:
    """通用 GenICam 应用服务，设备差异由类型和能力节点表达。"""

    def __init__(self, root_dir: Path):
        self.root_dir = root_dir
        self.capture_dir = root_dir / "captures"
        self.diagnostics_dir = root_dir / "diagnostics"
        self.capture_dir.mkdir(parents=True, exist_ok=True)
        self.diagnostics_dir.mkdir(parents=True, exist_ok=True)
        self.sessions = DeviceSessionRegistry(capture_dir=self.capture_dir)
        self.jobs = JobRegistry()
        self.xml_analyzer = GenICamXmlAnalyzer()
        self._upgrade_lock = threading.RLock()
        self._upgrade_jobs_by_session: dict[str, str] = {}

    def list_devices(
        self,
        device_kind: str = "device",
        backend: str | None = None,
        interface_type: str | None = None,
    ) -> list[DeviceInfo]:
        resolved_interface = interface_type or _default_interface_for_kind(device_kind)
        backend_name = backend or (
            _backend_name_for_interface(resolved_interface) if resolved_interface else "mvs"
        )
        device_backend = self.sessions.create_backend(backend_name, register_atexit=False)
        try:
            return device_backend.list_devices(
                device_kind=device_kind,
                interface_type=resolved_interface,
            )
        finally:
            shutdown = getattr(device_backend, "shutdown", None)
            if callable(shutdown):
                shutdown()

    def open_device(
        self,
        device_kind: str = "device",
        index: int = 0,
        ip: str | None = None,
        serial: str | None = None,
        interface_type: str | None = None,
        interface_id: str | None = None,
        session_id: str = "default",
        backend: str | None = None,
    ) -> DeviceStatus:
        self._ensure_no_active_upgrade(session_id)
        resolved_interface = interface_type or _default_interface_for_kind(device_kind)
        backend_name = backend or (
            _backend_name_for_interface(resolved_interface) if resolved_interface else "mvs"
        )
        return self.sessions.get_or_create(session_id, backend_name).backend.open_device(
            device_kind=device_kind,
            index=index,
            ip=ip,
            serial=serial,
            interface_type=resolved_interface,
            interface_id=interface_id,
        )

    # 以下入口兼容旧客户端，通用调用请使用 list_devices/open_device。
    def list_cameras(self, backend: str = "mvs", session_id: str = "default") -> list[DeviceInfo]:
        return self.list_devices(device_kind="camera", backend=backend)

    def list_frame_grabbers(self, interface_type: str = "xof", backend: str | None = None) -> list[DeviceInfo]:
        return self.list_devices(
            device_kind=_device_kind_for_interface(interface_type),
            backend=backend,
            interface_type=interface_type,
        )

    def open_camera(
        self,
        index: int = 0,
        ip: str | None = None,
        serial: str | None = None,
        session_id: str = "default",
        backend: str = "mvs",
    ) -> DeviceStatus:
        return self.open_device(
            device_kind="camera",
            index=index,
            ip=ip,
            serial=serial,
            session_id=session_id,
            backend=backend,
        )

    def open_frame_grabber(
        self,
        interface_type: str = "xof",
        index: int = 0,
        interface_id: str | None = None,
        session_id: str = "default",
    ) -> DeviceStatus:
        return self.open_device(
            device_kind=_device_kind_for_interface(interface_type),
            index=index,
            interface_type=interface_type,
            interface_id=interface_id,
            session_id=session_id,
        )

    def close_device(self, session_id: str = "default") -> DeviceStatus:
        self._ensure_no_active_upgrade(session_id)
        if not self.sessions.has_session(session_id):
            return DeviceStatus(sdk_initialized=False, opened=False, grabbing=False)
        return self.sessions.get(session_id).backend.close_device()

    def close_camera(self, session_id: str = "default") -> DeviceStatus:
        # 保持旧入口；实际关闭会话中的任意设备。
        return self.close_device(session_id)

    def status(self, session_id: str = "default") -> DeviceStatus:
        if not self.sessions.has_session(session_id):
            return DeviceStatus(sdk_initialized=False, opened=False, grabbing=False)
        return self.sessions.get(session_id).backend.status()

    def list_sessions(self) -> list[DeviceSessionInfo]:
        return self.sessions.list_sessions()

    def list_attached_devices(
        self,
        device_kind: str = "device",
        session_id: str = "default",
        limit: int = 64,
    ) -> list[DeviceInfo]:
        return self.sessions.get(session_id).backend.list_attached_devices(
            device_kind=device_kind,
            limit=limit,
        )

    def list_cameras_by_interface(self, session_id: str = "default", limit: int = 64) -> list[DeviceInfo]:
        return self.list_attached_devices(device_kind="camera", session_id=session_id, limit=limit)

    def start_grabbing(self, session_id: str = "default") -> DeviceStatus:
        self._ensure_no_active_upgrade(session_id)
        return self.sessions.get(session_id).backend.start_grabbing()

    def stop_grabbing(self, session_id: str = "default") -> DeviceStatus:
        self._ensure_no_active_upgrade(session_id)
        return self.sessions.get(session_id).backend.stop_grabbing()

    def capture_image(self, image_format: str = "jpg", timeout_ms: int = 1000, session_id: str = "default") -> CaptureResult:
        self._ensure_no_active_upgrade(session_id)
        return self.sessions.get(session_id).backend.capture_image(image_format=image_format, timeout_ms=timeout_ms)

    def get_parameter(self, name: str, session_id: str = "default") -> ParameterValue:
        self._ensure_no_active_upgrade(session_id)
        return self.sessions.get(session_id).backend.get_parameter(name)

    def set_parameter(self, name: str, value: int | float | str, session_id: str = "default") -> ParameterValue:
        self._ensure_no_active_upgrade(session_id)
        return self.sessions.get(session_id).backend.set_parameter(name, value)

    def get_node(self, name: str, session_id: str = "default") -> ParameterValue:
        self._ensure_no_active_upgrade(session_id)
        return self.sessions.get(session_id).backend.get_node(name)

    def set_node(self, name: str, value: int | float | bool | str, session_id: str = "default") -> ParameterValue:
        self._ensure_no_active_upgrade(session_id)
        return self.sessions.get(session_id).backend.set_node(name, value)

    def execute_command(self, name: str, session_id: str = "default") -> dict[str, str]:
        self._ensure_no_active_upgrade(session_id)
        return self.sessions.get(session_id).backend.execute_command(name)

    def read_memory(self, address: int, length: int, session_id: str = "default") -> MemoryReadResult:
        self._ensure_no_active_upgrade(session_id)
        return self.sessions.get(session_id).backend.read_memory(address, length)

    def write_memory(self, address: int, data_hex: str, session_id: str = "default") -> MemoryWriteResult:
        self._ensure_no_active_upgrade(session_id)
        return self.sessions.get(session_id).backend.write_memory(address, data_hex)

    def describe_feature(self, name: str, session_id: str = "default") -> GenICamFeature:
        self._ensure_no_active_upgrade(session_id)
        return self.sessions.get(session_id).backend.describe_feature(name)

    def export_genicam_xml(self, session_id: str = "default", max_bytes: int = 16 * 1024 * 1024) -> GenICamXmlExport:
        self._ensure_no_active_upgrade(session_id)
        xml_text = self.sessions.get(session_id).backend.get_genicam_xml(max_bytes=max_bytes)
        features = self.xml_analyzer.list_features(xml_text, limit=100_000)
        saved_at = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        output_dir = self.diagnostics_dir / "genicam"
        output_dir.mkdir(parents=True, exist_ok=True)
        path = output_dir / f"{session_id}_{saved_at}.xml"
        raw_xml = xml_text.encode("utf-8")
        # 直接写字节，避免 Windows 文本模式把 LF 转为 CRLF 后导致返回大小与文件不一致。
        path.write_bytes(raw_xml)
        return GenICamXmlExport(
            path=str(path.resolve()),
            bytes=len(raw_xml),
            feature_count=len(features),
            saved_at=saved_at,
        )

    def list_genicam_features(self, session_id: str = "default", max_bytes: int = 16 * 1024 * 1024, limit: int = 500) -> list[GenICamFeature]:
        self._ensure_no_active_upgrade(session_id)
        xml_text = self.sessions.get(session_id).backend.get_genicam_xml(max_bytes=max_bytes)
        return self.xml_analyzer.list_features(xml_text, limit=limit)

    def create_job_placeholder(self, job_type: str, message: str = "") -> JobInfo:
        return self.jobs.create(job_type=job_type, message=message)

    def start_firmware_upgrade(
        self,
        firmware_path: str,
        confirm: bool,
        session_id: str = "default",
        timeout_seconds: int = 1800,
    ) -> JobInfo:
        if confirm is not True:
            raise ValueError("固件升级有导致设备不可用的风险；确认型号匹配和供电稳定后，请传入 confirm=true")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds 必须大于 0")

        path = Path(firmware_path).expanduser().resolve()
        if not path.is_file():
            raise ValueError(f"固件文件不存在：{path}")
        if path.stat().st_size <= 0:
            raise ValueError(f"固件文件为空：{path}")
        try:
            str(path).encode("ascii")
        except UnicodeEncodeError as exc:
            raise ValueError("MVS Python 接口仅支持 ASCII 固件路径，请将固件复制到不含中文的路径") from exc

        session = self.sessions.get(session_id)
        status = session.backend.status()
        if not status.opened:
            raise ValueError(f"会话 {session_id} 的设备尚未打开")
        if status.grabbing:
            raise ValueError("升级前必须先调用 stop_grabbing 停止采集")

        with self._upgrade_lock:
            active_job_id = self._upgrade_jobs_by_session.get(session_id)
            if active_job_id is not None:
                active_job = self.jobs.get(active_job_id)
                if active_job.status in {"pending", "running"}:
                    raise ValueError(f"会话 {session_id} 已有固件升级任务：{active_job_id}")

            device = status.current_device
            device_name = device.model_name if device else session_id
            job = self.jobs.create(
                job_type="firmware_upgrade",
                message=f"等待升级：{device_name}",
            )
            self._upgrade_jobs_by_session[session_id] = job.job_id

        worker = threading.Thread(
            target=self._run_firmware_upgrade,
            args=(job.job_id, session_id, str(path), timeout_seconds),
            name=f"firmware-upgrade-{job.job_id[:8]}",
            daemon=True,
        )
        try:
            worker.start()
        except Exception as exc:
            with self._upgrade_lock:
                self._upgrade_jobs_by_session.pop(session_id, None)
            self.jobs.fail(job.job_id, message=f"启动固件升级后台任务失败：{exc}")
            raise
        return self.jobs.get(job.job_id)

    def get_job(self, job_id: str) -> JobInfo:
        return self.jobs.get(job_id)

    def list_jobs(self) -> list[JobInfo]:
        return self.jobs.list_jobs()

    def _run_firmware_upgrade(
        self,
        job_id: str,
        session_id: str,
        firmware_path: str,
        timeout_seconds: int,
    ) -> None:
        session = self.sessions.get(session_id)
        self.jobs.start(job_id, message="正在向设备发送固件")
        result: dict[str, Any] = {
            "session_id": session_id,
            "firmware_path": firmware_path,
        }
        try:
            upgrade_result = session.backend.upgrade_firmware(
                firmware_path=firmware_path,
                progress_callback=lambda progress: self.jobs.update_progress(
                    job_id,
                    progress,
                    message=f"固件升级中：{progress}%",
                ),
                timeout_seconds=timeout_seconds,
            )
            result.update(upgrade_result)
            close_warning = self._release_device_after_upgrade(session.backend)
            result["session_closed"] = not session.backend.status().opened
            if close_warning:
                result["close_warning"] = close_warning
            self.jobs.succeed(
                job_id,
                result=result,
                message="固件升级完成；请等待设备重启后重新枚举并打开设备",
            )
        except Exception as exc:
            close_warning = self._release_device_after_upgrade(session.backend)
            result["session_closed"] = not session.backend.status().opened
            if close_warning:
                result["close_warning"] = close_warning
            self.jobs.fail(job_id, message=f"固件升级失败：{exc}", result=result)
        finally:
            with self._upgrade_lock:
                if self._upgrade_jobs_by_session.get(session_id) == job_id:
                    self._upgrade_jobs_by_session.pop(session_id, None)

    @staticmethod
    def _release_device_after_upgrade(backend: Any) -> str | None:
        try:
            close = getattr(backend, "close_device", None) or getattr(backend, "close_camera")
            close()
        except Exception as exc:
            return str(exc)
        return None

    def _ensure_no_active_upgrade(self, session_id: str) -> None:
        with self._upgrade_lock:
            job_id = self._upgrade_jobs_by_session.get(session_id)
            if job_id is None:
                return
            job = self.jobs.get(job_id)
            if job.status in {"pending", "running"}:
                raise ValueError(f"会话 {session_id} 正在执行固件升级任务：{job_id}")

    def shutdown(self) -> None:
        self.sessions.shutdown()


def dump_model(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump()
    if isinstance(value, list):
        return [dump_model(item) for item in value]
    return value


# 兼容旧公开名称。
CameraApplicationService = GenICamApplicationService
