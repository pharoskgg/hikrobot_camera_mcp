from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from camera_mcp.backends.mvs_camera import (
    CXP_DEVICE_LAYER_MASK,
    MvsCameraBackend,
    _frame_grabber_type_name,
    _interface_mask,
    _parameter_node_candidates,
    _transport_name,
)
from camera_mcp.sessions import CameraSessionRegistry
from CameraParams_const import (
    MV_CXP_INTERFACE,
    MV_GENTL_CAMERALINK_DEVICE,
    MV_GENTL_CXP_DEVICE,
)
from CameraParams_header import MV_CC_DEVICE_INFO


def _set_text(target: object, field: str, value: str) -> None:
    data = value.encode("utf-8")
    array = getattr(target, field)
    array[: len(data)] = data


class CxpSupportTest(unittest.TestCase):
    def test_cxp_constant_and_names(self) -> None:
        self.assertEqual(CXP_DEVICE_LAYER_MASK, MV_GENTL_CXP_DEVICE)
        self.assertEqual(_interface_mask("cxp"), MV_CXP_INTERFACE)
        self.assertEqual(_interface_mask("CoaXPress"), MV_CXP_INTERFACE)
        self.assertEqual(_transport_name(MV_GENTL_CXP_DEVICE), "CXP")
        self.assertEqual(_frame_grabber_type_name(MV_CXP_INTERFACE), "CXP")
        self.assertEqual(
            _parameter_node_candidates("ExposureTime"),
            ["ExposureTime", "ExposureTimeAbs", "ExposureTimeArea"],
        )

    @patch("camera_mcp.backends.mvs_camera.MvCamera.MV_CC_IsDeviceAccessible", return_value=True)
    def test_parse_cxp_device(self, _: object) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            info = MV_CC_DEVICE_INFO()
            info.nTLayerType = MV_GENTL_CXP_DEVICE
            cxp = info.SpecialInfo.stCXPInfo
            _set_text(cxp, "chInterfaceID", "采集卡-1")
            _set_text(cxp, "chVendorName", "Hikrobot")
            _set_text(cxp, "chModelName", "CXP-Camera")
            _set_text(cxp, "chDeviceVersion", "1.0")
            _set_text(cxp, "chSerialNumber", "SN001")
            _set_text(cxp, "chUserDefinedName", "测试相机")
            _set_text(cxp, "chDeviceID", "DEV001")

            device = backend._parse_device(0, info)

        self.assertEqual(device.transport, "CXP")
        self.assertEqual(device.model_name, "CXP-Camera")
        self.assertEqual(device.serial_number, "SN001")
        self.assertEqual(device.interface_id, "采集卡-1")
        self.assertEqual(device.device_id, "DEV001")
        self.assertEqual(device.device_version, "1.0")

    @patch("camera_mcp.backends.mvs_camera.MvCamera.MV_CC_IsDeviceAccessible", return_value=True)
    def test_parse_cameralink_device(self, _: object) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            info = MV_CC_DEVICE_INFO()
            info.nTLayerType = MV_GENTL_CAMERALINK_DEVICE
            cml = info.SpecialInfo.stCMLInfo
            _set_text(cml, "chInterfaceID", "CML-FG-1")
            _set_text(cml, "chVendorName", "Hikrobot")
            _set_text(cml, "chModelName", "CML-DEVICE")
            _set_text(cml, "chSerialNumber", "CML-SN-1")
            _set_text(cml, "chDeviceID", "CML-DEV-1")

            device = backend._parse_device(0, info)

        self.assertEqual(device.transport, "CameraLink")
        self.assertEqual(device.model_name, "CML-DEVICE")
        self.assertEqual(device.interface_id, "CML-FG-1")
        self.assertEqual(device.device_id, "CML-DEV-1")

    def test_session_registry_creates_cxp_backend(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            registry = CameraSessionRegistry(capture_dir=Path(temp_dir))
            backend = registry.create_backend("cxp", register_atexit=False)

        self.assertEqual(backend.device_layer_mask, MV_GENTL_CXP_DEVICE)


if __name__ == "__main__":
    unittest.main()
