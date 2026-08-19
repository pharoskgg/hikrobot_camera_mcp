from __future__ import annotations

import ctypes
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from camera_mcp.backends.mvs_camera import (
    CameraMcpError,
    MvsCameraBackend,
    _device_kind_from_interface,
    _frame_grabber_type_name,
    _interface_mask,
)
from camera_mcp.models import CameraStatus, DeviceInfo, DeviceStatus
from camera_mcp.service import CameraApplicationService, GenICamApplicationService
from camera_mcp.sessions import CameraSessionRegistry, DeviceSession
from CameraParams_const import (
    MV_CAMERALINK_INTERFACE,
    MV_CXP_INTERFACE,
    MV_GENTL_XOF_DEVICE,
    MV_GIGE_INTERFACE,
    MV_LC_INTERFACE,
    MV_VIR_INTERFACE,
    MV_XOF_INTERFACE,
)
from CameraParams_header import (
    IFT_IString,
    MV_CC_DEVICE_INFO,
    MV_CC_DEVICE_INFO_LIST,
    MV_INTERFACE_INFO,
    MV_INTERFACE_INFO_LIST,
)
from MvErrorDefine_const import MV_OK


def _set_text(target: object, field: str, value: str) -> None:
    data = value.encode("utf-8")
    array = getattr(target, field)
    array[: len(data)] = data


def _fill_interfaces(
    interface_list: MV_INTERFACE_INFO_LIST,
    count: int = 2,
    layer_type: int = MV_XOF_INTERFACE,
) -> None:
    """向 MV_INTERFACE_INFO_LIST 填充 count 个 XoF 采集卡，模拟 SDK 枚举结果。"""
    infos = (MV_INTERFACE_INFO * count)()
    for i in range(count):
        infos[i].nTLayerType = layer_type
        _set_text(infos[i], "chInterfaceID", f"XOF-FG-{i}")
        _set_text(infos[i], "chDisplayName", f"XoF Grabber {i}")
        _set_text(infos[i], "chModelName", "MV-GY1004")
        _set_text(infos[i], "chSerialNumber", f"FGSN{i}")
        _set_text(infos[i], "chManufacturer", "Hikrobot")
        _set_text(infos[i], "chDeviceVersion", "1.0.0")
        _set_text(infos[i], "chUserDefinedName", f"fg{i}")
        infos[i].nPCIEInfo = i + 1
    interface_list.nInterfaceNum = count
    for i in range(count):
        interface_list.pInterfaceInfos[i] = ctypes.pointer(infos[i])


def _fill_xof_devices(device_list: MV_CC_DEVICE_INFO_LIST) -> None:
    """向 MV_CC_DEVICE_INFO_LIST 填充 1 台 XoF 相机，模拟 EnumDevicesByInterface 结果。"""
    infos = (MV_CC_DEVICE_INFO * 1)()
    infos[0].nTLayerType = MV_GENTL_XOF_DEVICE
    xof = infos[0].SpecialInfo.stXoFInfo
    _set_text(xof, "chModelName", "XoF-Camera-0")
    _set_text(xof, "chSerialNumber", "XSN0")
    _set_text(xof, "chVendorName", "Hikrobot")
    _set_text(xof, "chInterfaceID", "XOF-FG-0")
    _set_text(xof, "chDeviceID", "XD0")
    _set_text(xof, "chDeviceVersion", "1.0")
    device_list.nDeviceNum = 1
    device_list.pDeviceInfo[0] = ctypes.pointer(infos[0])


class _FakeFrameGrabber:
    """模拟采集卡句柄：通用 GenICam 接口 + 采集卡专属接口。"""

    def __init__(self) -> None:
        self.close_interface_called = False
        self.destroy_interface_called = False
        self.enum_devices_called = False
        self.node_type = IFT_IString
        self.node_value = b"MV-GY1004"
        self.memory = bytearray(range(256))

    def MV_CC_CreateInterface(self, raw_info: object) -> int:
        return MV_OK

    def MV_CC_OpenInterface(self) -> int:
        return MV_OK

    def MV_CC_CloseInterface(self) -> int:
        self.close_interface_called = True
        return MV_OK

    def MV_CC_DestroyInterface(self) -> int:
        self.destroy_interface_called = True
        return MV_OK

    def MV_XML_GetNodeInterfaceType(self, name: str, ptype: object) -> int:
        ptype.value = self.node_type
        return MV_OK

    def MV_CC_GetStringValue(self, name: str, value: object) -> int:
        # chCurValue 是结构体第一个 c_char 数组字段，ctypes 访问字段时会转成 bytes；
        # 通过 from_buffer 直接写结构体内存，等价于真实 SDK 写入。
        (ctypes.c_char * 256).from_buffer(value).value = self.node_value
        return MV_OK

    def MV_CC_ReadMemory(self, buffer: object, address: int, length: int) -> int:
        ctypes.memmove(buffer, bytes(self.memory[address : address + length]), length)
        return MV_OK

    def MV_CC_EnumDevicesByInterface(self, device_list: MV_CC_DEVICE_INFO_LIST) -> int:
        self.enum_devices_called = True
        _fill_xof_devices(device_list)
        return MV_OK


def _frame_grabber_session(backend: MvsCameraBackend) -> None:
    """把后端置为"已打开采集卡"状态，绕过 SDK 调用。"""
    backend._device = _FakeFrameGrabber()
    backend._device_kind = "frame_grabber"
    backend._handle_type = "interface"
    backend._opened = True


class InterfaceMappingTest(unittest.TestCase):
    def test_interface_mask_mapping(self) -> None:
        self.assertEqual(_interface_mask("cxp"), MV_CXP_INTERFACE)
        self.assertEqual(_interface_mask("coaxpress"), MV_CXP_INTERFACE)
        self.assertEqual(_interface_mask("xof"), MV_XOF_INTERFACE)
        self.assertEqual(_interface_mask("xoflink"), MV_XOF_INTERFACE)
        self.assertEqual(_interface_mask("cameralink"), MV_CAMERALINK_INTERFACE)
        self.assertEqual(_interface_mask("cl"), MV_CAMERALINK_INTERFACE)
        self.assertEqual(_interface_mask("lc"), MV_LC_INTERFACE)
        self.assertEqual(_interface_mask("lightcontroller"), MV_LC_INTERFACE)
        self.assertEqual(_interface_mask("vir"), MV_VIR_INTERFACE)
        self.assertEqual(_interface_mask("virtual"), MV_VIR_INTERFACE)
        self.assertEqual(_interface_mask("gige"), MV_GIGE_INTERFACE)
        with self.assertRaises(CameraMcpError):
            _interface_mask("unknown")

    def test_frame_grabber_type_name_mapping(self) -> None:
        self.assertEqual(_frame_grabber_type_name(MV_GIGE_INTERFACE), "GigE")
        self.assertEqual(_frame_grabber_type_name(MV_CAMERALINK_INTERFACE), "CameraLink")
        self.assertEqual(_frame_grabber_type_name(MV_CXP_INTERFACE), "CXP")
        self.assertEqual(_frame_grabber_type_name(MV_XOF_INTERFACE), "XoF")
        self.assertEqual(_frame_grabber_type_name(MV_VIR_INTERFACE), "Virtual")
        self.assertEqual(_frame_grabber_type_name(MV_LC_INTERFACE), "LC")

    def test_interface_device_kind_mapping(self) -> None:
        self.assertEqual(_device_kind_from_interface("xof"), "frame_grabber")
        self.assertEqual(_device_kind_from_interface("cameralink"), "frame_grabber")
        self.assertEqual(_device_kind_from_interface("lc"), "light_controller")
        self.assertEqual(_device_kind_from_interface("virtual"), "virtual")
        self.assertEqual(_device_kind_from_interface("gige"), "interface")


class ParseFrameGrabberTest(unittest.TestCase):
    def test_parse_frame_grabber_fields(self) -> None:
        info = MV_INTERFACE_INFO()
        info.nTLayerType = MV_XOF_INTERFACE
        _set_text(info, "chInterfaceID", "FG-ID-1")
        _set_text(info, "chDisplayName", "XoF Grabber")
        _set_text(info, "chSerialNumber", "FGSN1")
        _set_text(info, "chModelName", "MV-GY1004")
        _set_text(info, "chManufacturer", "Hikrobot")
        _set_text(info, "chDeviceVersion", "1.2.3")
        _set_text(info, "chUserDefinedName", "lab-fg")
        info.nPCIEInfo = 3

        fg = MvsCameraBackend._parse_frame_grabber(1, info)

        self.assertEqual(fg.index, 1)
        self.assertEqual(fg.interface_type, "XoF")
        self.assertEqual(fg.interface_id, "FG-ID-1")
        self.assertEqual(fg.display_name, "XoF Grabber")
        self.assertEqual(fg.serial_number, "FGSN1")
        self.assertEqual(fg.model_name, "MV-GY1004")
        self.assertEqual(fg.manufacturer, "Hikrobot")
        self.assertEqual(fg.device_version, "1.2.3")
        self.assertEqual(fg.user_defined_name, "lab-fg")
        self.assertEqual(fg.pcie_info, 3)

    def test_light_controller_uses_its_own_device_kind(self) -> None:
        info = MV_INTERFACE_INFO()
        info.nTLayerType = MV_LC_INTERFACE
        _set_text(info, "chInterfaceID", "LIGHT-1")
        _set_text(info, "chModelName", "LC-TEST")

        device = MvsCameraBackend._parse_frame_grabber(0, info)

        self.assertEqual(device.device_kind, "light_controller")
        self.assertEqual(device.handle_type, "interface")
        self.assertEqual(device.interface_type, "LC")


class OpenFrameGrabberTest(unittest.TestCase):
    @patch("camera_mcp.backends.mvs_camera.MvCamera")
    def test_open_frame_grabber_opens_interface(self, mock_camera_cls: object) -> None:
        mock_camera_cls.MV_CC_Initialize.return_value = MV_OK
        mock_camera_cls.MV_CC_EnumInterfaces.side_effect = lambda mask, lst: _fill_interfaces(lst) or MV_OK
        instance = mock_camera_cls.return_value
        instance.MV_CC_CreateInterface.return_value = MV_OK
        instance.MV_CC_OpenInterface.return_value = MV_OK

        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            status = backend.open_frame_grabber("xof", index=1)

        self.assertEqual(status.device_kind, "frame_grabber")
        self.assertTrue(status.opened)
        self.assertIs(backend._device, instance)
        self.assertIsNotNone(status.current_device)
        self.assertEqual(status.current_device.interface_id, "XOF-FG-1")  # type: ignore[union-attr]
        self.assertEqual(status.current_device.handle_type, "interface")  # type: ignore[union-attr]
        mock_camera_cls.MV_CC_EnumInterfaces.assert_called_once()
        instance.MV_CC_CreateInterface.assert_called_once()
        instance.MV_CC_OpenInterface.assert_called_once()

    @patch("camera_mcp.backends.mvs_camera.MvCamera")
    def test_open_frame_grabber_rolls_back_on_create_failure(self, mock_camera_cls: object) -> None:
        mock_camera_cls.MV_CC_Initialize.return_value = MV_OK
        mock_camera_cls.MV_CC_EnumInterfaces.side_effect = lambda mask, lst: _fill_interfaces(lst) or MV_OK
        instance = mock_camera_cls.return_value
        instance.MV_CC_CreateInterface.return_value = 0x80000000  # 非 MV_OK

        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            with self.assertRaises(CameraMcpError):
                backend.open_frame_grabber("xof")

        self.assertFalse(backend._opened)
        instance.MV_CC_DestroyInterface.assert_called_once()

    @patch("camera_mcp.backends.mvs_camera.MvCamera")
    def test_open_frame_grabber_noop_when_already_opened(self, mock_camera_cls: object) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            _frame_grabber_session(backend)

            status = backend.open_frame_grabber("xof")

        self.assertEqual(status.device_kind, "frame_grabber")
        mock_camera_cls.MV_CC_EnumInterfaces.assert_not_called()


class DeviceKindGuardTest(unittest.TestCase):
    def test_camera_only_operations_rejected_for_frame_grabber(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            _frame_grabber_session(backend)

            with self.assertRaisesRegex(CameraMcpError, "图像采集能力"):
                backend.start_grabbing()
            with self.assertRaisesRegex(CameraMcpError, "图像采集能力"):
                backend.capture_image()
            with self.assertRaisesRegex(CameraMcpError, "图像采集能力"):
                backend.get_parameter("Gain")
            with self.assertRaisesRegex(CameraMcpError, "图像采集能力"):
                backend.set_parameter("Gain", 1)

    def test_generic_operations_work_for_frame_grabber(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            _frame_grabber_session(backend)

            value = backend.get_node("DeviceModelName")
            self.assertEqual(value.value, "MV-GY1004")

            memory = backend.read_memory(16, 4)
            self.assertEqual(memory.data_hex, "10111213")

    def test_list_cameras_by_interface_requires_frame_grabber(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            backend._device = object()
            backend._device_kind = "camera"
            backend._opened = True

            with self.assertRaisesRegex(CameraMcpError, "接口型设备"):
                backend.list_cameras_by_interface()

    def test_list_cameras_by_interface_validates_limit(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            _frame_grabber_session(backend)

            with self.assertRaisesRegex(CameraMcpError, "limit"):
                backend.list_cameras_by_interface(limit=0)

    @patch("camera_mcp.backends.mvs_camera.MvCamera.MV_CC_IsDeviceAccessible", return_value=True)
    def test_list_cameras_by_interface_enumerates_devices(self, _: object) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            fg = backend._device = _FakeFrameGrabber()
            backend._device_kind = "frame_grabber"
            backend._handle_type = "interface"
            backend._opened = True

            devices = backend.list_cameras_by_interface()

        self.assertTrue(fg.enum_devices_called)
        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0].model_name, "XoF-Camera-0")
        self.assertEqual(devices[0].serial_number, "XSN0")


class CloseDeviceTest(unittest.TestCase):
    def test_close_device_releases_interface_for_frame_grabber(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            fg = backend._device = _FakeFrameGrabber()
            backend._device_kind = "frame_grabber"
            backend._handle_type = "interface"
            backend._opened = True

            status = backend.close_device()

        self.assertTrue(fg.close_interface_called)
        self.assertTrue(fg.destroy_interface_called)
        self.assertFalse(status.opened)
        self.assertEqual(status.device_kind, "none")
        self.assertIsNone(backend._device)

    def test_close_device_releases_camera_handle(self) -> None:
        class _FakeCamera:
            def __init__(self) -> None:
                self.closed = False
                self.destroyed = False

            def MV_CC_CloseDevice(self) -> int:
                self.closed = True
                return MV_OK

            def MV_CC_DestroyHandle(self) -> int:
                self.destroyed = True
                return MV_OK

        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            camera = backend._device = _FakeCamera()
            backend._device_kind = "camera"
            backend._opened = True

            backend.close_device()

        self.assertTrue(camera.closed)
        self.assertTrue(camera.destroyed)


class SessionAndServiceTest(unittest.TestCase):
    def test_session_binds_to_first_backend(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            registry = CameraSessionRegistry(capture_dir=Path(temp_dir))
            registry.get_or_create("s1", "xof")

            with self.assertRaisesRegex(ValueError, "已绑定后端"):
                registry.get_or_create("s1", "mvs")
            with self.assertRaisesRegex(ValueError, "暂不支持后端"):
                registry.create_backend("unknown")

    def test_service_open_frame_grabber_routes_to_backend(self) -> None:
        expected = CameraStatus(
            sdk_initialized=True,
            opened=True,
            grabbing=False,
            device_kind="frame_grabber",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            service = CameraApplicationService(Path(temp_dir))
            backend = service.sessions.get_or_create("fg-session", "xof").backend
            with patch.object(backend, "open_device", return_value=expected) as mock_open:
                status = service.open_frame_grabber(
                    interface_type="xof",
                    index=2,
                    interface_id="FG-9",
                    session_id="fg-session",
                )

        mock_open.assert_called_once_with(
            device_kind="frame_grabber",
            index=2,
            ip=None,
            serial=None,
            interface_type="xof",
            interface_id="FG-9",
        )
        self.assertEqual(status.device_kind, "frame_grabber")

    def test_service_maps_cameralink_to_backend(self) -> None:
        expected = CameraStatus(
            sdk_initialized=True,
            opened=True,
            grabbing=False,
            device_kind="frame_grabber",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            service = CameraApplicationService(Path(temp_dir))
            backend = service.sessions.get_or_create("cl-session", "cameralink").backend
            with patch.object(backend, "open_device", return_value=expected):
                service.open_frame_grabber(
                    interface_type="cameralink",
                    session_id="cl-session",
                )

            self.assertEqual(service.sessions.get("cl-session").backend_name, "cameralink")

    def test_service_close_device_without_session_returns_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            service = CameraApplicationService(Path(temp_dir))
            status = service.close_device(session_id="missing")

        self.assertFalse(status.opened)
        self.assertEqual(status.device_kind, "none")


class GenericDeviceAbstractionTest(unittest.TestCase):
    def test_export_xml_reports_actual_file_size(self) -> None:
        class _XmlBackend:
            def get_genicam_xml(self, max_bytes: int) -> str:
                return "<Root>\n<Node />\n</Root>\n"

        with tempfile.TemporaryDirectory() as temp_dir:
            service = GenICamApplicationService(Path(temp_dir))
            service.sessions._sessions["xml"] = DeviceSession(
                session_id="xml",
                backend_name="test",
                backend=_XmlBackend(),  # type: ignore[arg-type]
            )

            result = service.export_genicam_xml(session_id="xml")
            path = Path(result.path)
            self.assertEqual(result.bytes, path.stat().st_size)
            self.assertEqual(path.read_bytes(), b"<Root>\n<Node />\n</Root>\n")

    @patch("camera_mcp.backends.mvs_camera.MvCamera")
    def test_list_devices_infers_light_controller_kind(self, mock_camera_cls: object) -> None:
        mock_camera_cls.MV_CC_EnumInterfaces.side_effect = (
            lambda mask, lst: _fill_interfaces(lst, count=1, layer_type=MV_LC_INTERFACE) or MV_OK
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
            with patch.object(backend, "initialize"):
                devices = backend.list_devices(interface_type="lc")

        self.assertEqual(len(devices), 1)
        self.assertEqual(devices[0].device_kind, "light_controller")
        self.assertEqual(devices[0].handle_type, "interface")

    def test_status_only_exposes_unified_current_device(self) -> None:
        device = DeviceInfo(
            index=0,
            device_kind="io_board",
            transport="GigE",
            model_name="IO-TEST",
        )
        status = DeviceStatus(
            sdk_initialized=True,
            opened=True,
            grabbing=False,
            current_device=device,
            device_kind=device.device_kind,
        )

        dumped = status.model_dump()
        self.assertEqual(dumped["current_device"]["device_kind"], "io_board")
        self.assertNotIn("current_interface", dumped)

    def test_service_opens_io_board_through_generic_api(self) -> None:
        expected = DeviceStatus(
            sdk_initialized=True,
            opened=True,
            grabbing=False,
            device_kind="io_board",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            service = GenICamApplicationService(Path(temp_dir))
            backend = service.sessions.get_or_create("io-session", "mvs").backend
            with patch.object(backend, "open_device", return_value=expected) as mock_open:
                status = service.open_device(
                    device_kind="io_board",
                    index=1,
                    serial="IO-SN-1",
                    session_id="io-session",
                )

        mock_open.assert_called_once_with(
            device_kind="io_board",
            index=1,
            ip=None,
            serial="IO-SN-1",
            interface_type=None,
            interface_id=None,
        )
        self.assertEqual(status.device_kind, "io_board")


if __name__ == "__main__":
    unittest.main()
