from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from camera_mcp.backends.mvs_camera import (
    CameraMcpError,
    MvsCameraBackend,
)
from camera_mcp.models import DeviceInfo


def _opened_camera_backend() -> MvsCameraBackend:
    """构造一个已打开相机（端设备）的未初始化后端实例，绕过 __init__ 以离线测试。"""
    backend = MvsCameraBackend.__new__(MvsCameraBackend)
    backend._current_device = DeviceInfo(
        index=0,
        device_kind="camera",
        handle_type="device",
        model_name="MV-CL16K5-110F2M",
        serial_number="202607022",
    )
    backend._device_kind = "camera"
    return backend


class OpenConflictCheckTest(unittest.TestCase):
    """改动 1：会话已打开时，_ensure_no_open_conflict 的幂等命中与冲突报错。"""

    def test_serial_match_is_idempotent(self) -> None:
        backend = _opened_camera_backend()
        # 命中返回，不抛异常
        backend._ensure_no_open_conflict("camera", 0, ip=None, serial="202607022", interface_id=None)

    def test_serial_mismatch_raises(self) -> None:
        backend = _opened_camera_backend()
        with self.assertRaisesRegex(
            CameraMcpError,
            r"当前已打开设备 camera.*本次请求打开 camera（serial=OTHER）.*目标不一致",
        ):
            backend._ensure_no_open_conflict("camera", 0, ip=None, serial="OTHER", interface_id=None)

    def test_ip_match_is_idempotent(self) -> None:
        backend = _opened_camera_backend()
        backend._current_device = DeviceInfo(  # type: ignore[union-attr]
            index=0,
            device_kind="camera",
            serial_number="202607022",
            ip="10.22.114.138",
        )
        backend._ensure_no_open_conflict("camera", 0, ip="10.22.114.138", serial=None, interface_id=None)

    def test_ip_mismatch_raises(self) -> None:
        backend = _opened_camera_backend()
        backend._current_device = DeviceInfo(  # type: ignore[union-attr]
            index=0,
            device_kind="camera",
            serial_number="202607022",
            ip="10.22.114.138",
        )
        with self.assertRaisesRegex(CameraMcpError, "IP"):
            backend._ensure_no_open_conflict("camera", 0, ip="10.22.114.139", serial=None, interface_id=None)

    def test_no_locator_and_same_kind_is_idempotent(self) -> None:
        backend = _opened_camera_backend()
        # 无定位参数、device_kind 一致 -> 幂等
        backend._ensure_no_open_conflict("camera", 0, ip=None, serial=None, interface_id=None)

    def test_no_locator_and_different_kind_raises(self) -> None:
        backend = _opened_camera_backend()
        # 无定位参数但换成了不同 device_kind -> 冲突
        with self.assertRaisesRegex(CameraMcpError, "目标不一致"):
            backend._ensure_no_open_conflict("frame_grabber", 0, ip=None, serial=None, interface_id=None)

    def test_custom_index_raises(self) -> None:
        backend = _opened_camera_backend()
        with self.assertRaisesRegex(CameraMcpError, "index/interface_id"):
            backend._ensure_no_open_conflict("camera", 1, ip=None, serial=None, interface_id=None)

    def test_interface_id_raises(self) -> None:
        backend = _opened_camera_backend()
        with self.assertRaisesRegex(CameraMcpError, "index/interface_id"):
            backend._ensure_no_open_conflict("camera", 0, ip=None, serial=None, interface_id="FG-1")


class OpenDeviceAlreadyOpenedTest(unittest.TestCase):
    """改动 1 集成：open_device 在会话已打开时的幂等/冲突行为。"""

    @patch("camera_mcp.backends.mvs_camera.MvCamera")
    def test_open_device_idempotent_when_same_serial_opened(self, mock_camera_cls: object) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            backend._opened = True
            backend._current_device = DeviceInfo(
                index=0,
                device_kind="camera",
                serial_number="202607022",
            )
            backend._device_kind = "camera"

            status = backend.open_device(device_kind="camera", serial="202607022")

            self.assertTrue(status.opened)
            # 已打开且命中幂等，不应再拉起 SDK 枚举/打开
            mock_camera_cls.MV_CC_OpenDevice.assert_not_called()

    @patch("camera_mcp.backends.mvs_camera.MvCamera")
    def test_open_device_raises_on_conflict(self, mock_camera_cls: object) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            backend._opened = True
            backend._current_device = DeviceInfo(
                index=0,
                device_kind="camera",
                serial_number="202607022",
            )
            backend._device_kind = "camera"

            with self.assertRaisesRegex(CameraMcpError, "目标不一致"):
                backend.open_device(device_kind="camera", serial="OTHER")

            mock_camera_cls.MV_CC_OpenDevice.assert_not_called()


if __name__ == "__main__":
    unittest.main()
