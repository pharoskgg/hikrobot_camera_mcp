from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from camera_mcp.backends.mvs_camera import MvsCameraBackend
from camera_mcp.models import CameraDevice, CameraStatus
from camera_mcp.service import CameraApplicationService
from camera_mcp.sessions import CameraSession
from MvErrorDefine_const import MV_OK


class _FakeUpgradeCamera:
    def __init__(self) -> None:
        self.upgrade_path = ""

    def MV_CC_LocalUpgrade(self, firmware_path: str) -> int:
        self.upgrade_path = firmware_path
        return MV_OK

    def MV_CC_GetUpgradeProcess(self, process: object) -> int:
        process.value = 100
        return MV_OK


class _FakeBackend:
    def __init__(self, grabbing: bool = False, fail: bool = False) -> None:
        self.opened = True
        self.grabbing = grabbing
        self.fail = fail
        self.device = CameraDevice(
            index=0,
            transport="GigE",
            model_name="MV-TEST",
            serial_number="SN001",
            device_version="1.0.0",
            accessible=True,
        )

    def status(self) -> CameraStatus:
        return CameraStatus(
            sdk_initialized=True,
            opened=self.opened,
            grabbing=self.grabbing,
            current_device=self.device if self.opened else None,
        )

    def upgrade_firmware(self, firmware_path: str, progress_callback: object, timeout_seconds: int) -> dict:
        if self.fail:
            raise RuntimeError("模拟升级失败")
        progress_callback(30)
        progress_callback(100)
        return {
            "firmware_path": firmware_path,
            "progress": 100,
            "model_name": self.device.model_name,
            "serial_number": self.device.serial_number,
        }

    def close_camera(self) -> CameraStatus:
        self.opened = False
        self.grabbing = False
        return self.status()


def _wait_for_job(service: CameraApplicationService, job_id: str) -> object:
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        job = service.get_job(job_id)
        if job.status in {"succeeded", "failed"}:
            return job
        time.sleep(0.01)
    raise AssertionError("等待固件升级任务完成超时")


class FirmwareUpgradeTest(unittest.TestCase):
    def test_backend_calls_sdk_upgrade_and_progress(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            firmware = Path(temp_dir) / "firmware.bin"
            firmware.write_bytes(b"firmware")
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            camera = _FakeUpgradeCamera()
            backend._device = camera
            backend._device_kind = "camera"
            backend._opened = True
            backend._current_device = CameraDevice(
                index=0,
                transport="GigE",
                model_name="MV-TEST",
                serial_number="SN001",
                device_version="1.0.0",
                accessible=True,
            )
            progress: list[int] = []

            result = backend.upgrade_firmware(
                str(firmware),
                progress_callback=progress.append,
                timeout_seconds=1,
            )

        self.assertEqual(camera.upgrade_path, str(firmware.resolve()))
        self.assertEqual(progress, [0, 100])
        self.assertEqual(result["progress"], 100)
        self.assertEqual(result["previous_version"], "1.0.0")

    def test_service_requires_explicit_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service = CameraApplicationService(Path(temp_dir))
            with self.assertRaisesRegex(ValueError, "confirm=true"):
                service.start_firmware_upgrade("missing.bin", confirm=False)

    def test_service_runs_upgrade_as_background_job(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            firmware = Path(temp_dir) / "firmware.bin"
            firmware.write_bytes(b"firmware")
            service = CameraApplicationService(Path(temp_dir))
            backend = _FakeBackend()
            service.sessions._sessions["default"] = CameraSession(
                session_id="default",
                backend_name="mvs",
                backend=backend,  # type: ignore[arg-type]
            )

            created = service.start_firmware_upgrade(str(firmware), confirm=True)
            finished = _wait_for_job(service, created.job_id)

        self.assertEqual(finished.status, "succeeded")
        self.assertEqual(finished.progress, 100)
        self.assertTrue(finished.result["session_closed"])
        self.assertFalse(backend.opened)

    def test_service_rejects_upgrade_while_grabbing(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            firmware = Path(temp_dir) / "firmware.bin"
            firmware.write_bytes(b"firmware")
            service = CameraApplicationService(Path(temp_dir))
            backend = _FakeBackend(grabbing=True)
            service.sessions._sessions["default"] = CameraSession(
                session_id="default",
                backend_name="mvs",
                backend=backend,  # type: ignore[arg-type]
            )

            with self.assertRaisesRegex(ValueError, "stop_grabbing"):
                service.start_firmware_upgrade(str(firmware), confirm=True)


if __name__ == "__main__":
    unittest.main()
