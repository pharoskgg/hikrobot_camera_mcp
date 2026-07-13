from __future__ import annotations

import atexit
import ctypes
import sys
import threading
import time
from ctypes import byref, c_bool, c_ubyte, memset
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from ..models import (
    CameraDevice,
    CameraStatus,
    CaptureResult,
    FrameGrabberInfo,
    GenICamFeature,
    MemoryReadResult,
    MemoryWriteResult,
    ParameterValue,
)

VENDOR_DIR = Path(__file__).resolve().parents[1] / "vendor" / "MvImport"
if str(VENDOR_DIR) not in sys.path:
    sys.path.insert(0, str(VENDOR_DIR))

from CameraParams_const import (  # type: ignore  # noqa: E402
    MV_ACCESS_Exclusive,
    MV_CXP_INTERFACE,
    MV_GENTL_CXP_DEVICE,
    MV_GENTL_GIGE_DEVICE,
    MV_GENTL_XOF_DEVICE,
    MV_GIGE_DEVICE,
    MV_USB_DEVICE,
    MV_XOF_INTERFACE,
)
from CameraParams_header import (  # type: ignore  # noqa: E402
    AM_NA,
    AM_NI,
    AM_RO,
    AM_RW,
    AM_Undefined,
    AM_WO,
    IFT_IBoolean,
    IFT_ICommand,
    IFT_IEnumeration,
    IFT_IFloat,
    IFT_IInteger,
    IFT_IString,
    MVCC_ENUMVALUE,
    MVCC_FLOATVALUE,
    MVCC_INTVALUE_EX,
    MVCC_STRINGVALUE,
    MV_CC_DEVICE_INFO,
    MV_CC_DEVICE_INFO_LIST,
    MV_INTERFACE_INFO_LIST,
    MV_FRAME_OUT,
    MV_SAVE_IMAGE_TO_FILE_PARAM_EX,
    MV_Image_Bmp,
    MV_Image_Jpeg,
    MV_TRIGGER_MODE_OFF,
)
from MvCameraControl_class import MvCamera  # type: ignore  # noqa: E402
from MvErrorDefine_const import MV_E_NODATA, MV_OK  # type: ignore  # noqa: E402


TEST_CAMERA_IP = "10.22.114.138"
TEST_CAMERA_MODEL = "MV-CL042-91GM"
TEST_CAMERA_SERIAL = "DA6216078"
DEFAULT_DEVICE_LAYER_MASK = MV_GIGE_DEVICE | MV_USB_DEVICE | MV_GENTL_GIGE_DEVICE
CXP_DEVICE_LAYER_MASK = MV_GENTL_CXP_DEVICE
XOF_DEVICE_LAYER_MASK = MV_GENTL_XOF_DEVICE
MAX_MEMORY_TRANSFER_BYTES = 1024 * 1024
MAX_MEMORY_ADDRESS = (1 << 63) - 1

_SDK_LOCK = threading.RLock()
_SDK_REF_COUNT = 0
_SDK_INITIALIZED = False


class CameraMcpError(RuntimeError):
    def __init__(self, message: str, code: int | None = None):
        self.code = code
        suffix = f" SDK返回码={format_code(code)}" if code is not None else ""
        super().__init__(f"{message}{suffix}")


def format_code(code: int | None) -> str:
    if code is None:
        return ""
    return f"0x{int(code) & 0xFFFFFFFF:08X}"


def _check(ret: int, action: str) -> None:
    if ret != MV_OK:
        raise CameraMcpError(f"{action}失败", ret)


def _c_array_to_str(value: Any) -> str:
    raw = bytes(value)
    return raw.split(b"\x00", 1)[0].decode("utf-8", errors="ignore").strip()


def _int_to_ip(value: int) -> str:
    return ".".join(str((int(value) >> shift) & 0xFF) for shift in (24, 16, 8, 0))


def _acquire_sdk() -> None:
    global _SDK_INITIALIZED, _SDK_REF_COUNT
    with _SDK_LOCK:
        if not _SDK_INITIALIZED:
            ret = MvCamera.MV_CC_Initialize()
            _check(ret, "初始化MVS SDK")
            _SDK_INITIALIZED = True
        _SDK_REF_COUNT += 1


def _release_sdk() -> None:
    global _SDK_INITIALIZED, _SDK_REF_COUNT
    with _SDK_LOCK:
        if _SDK_REF_COUNT <= 0:
            return
        _SDK_REF_COUNT -= 1
        if _SDK_REF_COUNT == 0 and _SDK_INITIALIZED:
            MvCamera.MV_CC_Finalize()
            _SDK_INITIALIZED = False


def _is_sdk_initialized() -> bool:
    with _SDK_LOCK:
        return _SDK_INITIALIZED


class MvsCameraBackend:
    def __init__(
        self,
        capture_dir: Path | None = None,
        device_layer_mask: int = DEFAULT_DEVICE_LAYER_MASK,
        register_atexit: bool = True,
    ):
        self.capture_dir = capture_dir or Path.cwd() / "captures"
        self.capture_dir.mkdir(parents=True, exist_ok=True)
        self.device_layer_mask = device_layer_mask
        self._lock = threading.RLock()
        self._sdk_initialized = False
        self._device_list = MV_CC_DEVICE_INFO_LIST()
        self._devices: list[tuple[CameraDevice, MV_CC_DEVICE_INFO]] = []
        self._camera: MvCamera | None = None
        self._current_device: CameraDevice | None = None
        self._opened = False
        self._grabbing = False
        if register_atexit:
            atexit.register(self.shutdown)

    def initialize(self) -> None:
        with self._lock:
            if self._sdk_initialized:
                return
            _acquire_sdk()
            self._sdk_initialized = True

    def shutdown(self) -> None:
        with self._lock:
            try:
                if self._opened:
                    self.close_camera()
            finally:
                if self._sdk_initialized:
                    _release_sdk()
                    self._sdk_initialized = False

    def list_cameras(self) -> list[CameraDevice]:
        with self._lock:
            self.initialize()
            self._device_list = MV_CC_DEVICE_INFO_LIST()
            ret = MvCamera.MV_CC_EnumDevices(self.device_layer_mask, self._device_list)
            _check(ret, "枚举相机")

            self._devices = []
            for index in range(int(self._device_list.nDeviceNum)):
                raw_info = self._device_list.pDeviceInfo[index].contents
                device = self._parse_device(index, raw_info)
                self._devices.append((device, raw_info))
            return [device for device, _ in self._devices]

    def list_frame_grabbers(self, interface_type: str = "xof") -> list[FrameGrabberInfo]:
        with self._lock:
            self.initialize()
            interface_mask = _interface_mask(interface_type)
            interface_list = MV_INTERFACE_INFO_LIST()
            ret = MvCamera.MV_CC_EnumInterfaces(interface_mask, interface_list)
            _check(ret, "枚举采集卡")

            frame_grabbers: list[FrameGrabberInfo] = []
            for index in range(int(interface_list.nInterfaceNum)):
                raw_info = interface_list.pInterfaceInfos[index].contents
                frame_grabbers.append(
                    FrameGrabberInfo(
                        index=index,
                        interface_type=_frame_grabber_type_name(int(raw_info.nTLayerType)),
                        interface_id=_c_array_to_str(raw_info.chInterfaceID),
                        display_name=_c_array_to_str(raw_info.chDisplayName),
                        serial_number=_c_array_to_str(raw_info.chSerialNumber),
                        model_name=_c_array_to_str(raw_info.chModelName),
                        manufacturer=_c_array_to_str(raw_info.chManufacturer),
                        device_version=_c_array_to_str(raw_info.chDeviceVersion),
                        user_defined_name=_c_array_to_str(raw_info.chUserDefinedName),
                        pcie_info=int(raw_info.nPCIEInfo),
                    )
                )
            return frame_grabbers

    def open_camera(
        self,
        index: int = 0,
        ip: str | None = None,
        serial: str | None = None,
    ) -> CameraStatus:
        with self._lock:
            if self._opened:
                return self.status()

            devices = self.list_cameras()
            if not devices:
                raise CameraMcpError("未发现在线相机")

            selected_index = self._select_device(devices, index, ip, serial)
            device, info = self._devices[selected_index]
            if not device.accessible and int(info.nTLayerType) != MV_GENTL_XOF_DEVICE:
                raise CameraMcpError(f"相机不可访问：index={selected_index}, serial={device.serial_number}")

            camera = MvCamera()
            try:
                _check(camera.MV_CC_CreateHandle(info), "创建相机句柄")
                _check(camera.MV_CC_OpenDevice(), "打开相机")
                self._configure_after_open(camera, info)
            except Exception:
                camera.MV_CC_DestroyHandle()
                raise

            self._camera = camera
            self._current_device = device
            self._opened = True
            self._grabbing = False
            return self.status()

    def close_camera(self) -> CameraStatus:
        with self._lock:
            if not self._opened or self._camera is None:
                return self.status()

            if self._grabbing:
                self.stop_grabbing()
            close_ret = self._camera.MV_CC_CloseDevice()
            destroy_ret = self._camera.MV_CC_DestroyHandle()
            self._camera = None
            self._current_device = None
            self._opened = False
            self._grabbing = False
            _check(close_ret, "关闭相机")
            _check(destroy_ret, "销毁相机句柄")
            return self.status()

    def status(self) -> CameraStatus:
        return CameraStatus(
            sdk_initialized=self._sdk_initialized and _is_sdk_initialized(),
            opened=self._opened,
            grabbing=self._grabbing,
            current_device=self._current_device,
        )

    def start_grabbing(self) -> CameraStatus:
        with self._lock:
            camera = self._require_camera()
            if not self._grabbing:
                _check(camera.MV_CC_StartGrabbing(), "开始采集")
                self._grabbing = True
            return self.status()

    def stop_grabbing(self) -> CameraStatus:
        with self._lock:
            camera = self._require_camera()
            if self._grabbing:
                _check(camera.MV_CC_StopGrabbing(), "停止采集")
                self._grabbing = False
            return self.status()

    def capture_image(self, image_format: str = "jpg", timeout_ms: int = 1000) -> CaptureResult:
        with self._lock:
            camera = self._require_camera()
            if image_format.lower() not in {"jpg", "jpeg", "bmp"}:
                raise CameraMcpError("图片格式仅支持 jpg 或 bmp")
            if timeout_ms <= 0:
                raise CameraMcpError("timeout_ms 必须大于 0")
            if not self._grabbing:
                self.start_grabbing()

            frame = MV_FRAME_OUT()
            memset(byref(frame), 0, ctypes.sizeof(frame))
            ret = camera.MV_CC_GetImageBuffer(frame, int(timeout_ms))
            if ret != MV_OK:
                if ret == MV_E_NODATA:
                    raise CameraMcpError("采集超时，未取到图像", ret)
                raise CameraMcpError("取图失败", ret)

            try:
                saved_at = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
                suffix = "jpg" if image_format.lower() in {"jpg", "jpeg"} else "bmp"
                file_name = f"{saved_at}_frame_{int(frame.stFrameInfo.nFrameNum)}.{suffix}"
                file_path = self.capture_dir / file_name
                self._save_frame(camera, frame, file_path, suffix)
                return CaptureResult(
                    path=str(file_path.resolve()),
                    format=suffix,  # type: ignore[arg-type]
                    width=self._frame_width(frame),
                    height=self._frame_height(frame),
                    pixel_type=int(frame.stFrameInfo.enPixelType),
                    frame_number=int(frame.stFrameInfo.nFrameNum),
                    frame_length=int(frame.stFrameInfo.nFrameLen),
                    host_timestamp=int(frame.stFrameInfo.nHostTimeStamp),
                    saved_at=saved_at,
                )
            finally:
                camera.MV_CC_FreeImageBuffer(frame)

    def get_parameter(self, name: str) -> ParameterValue:
        with self._lock:
            camera = self._require_camera()
            ptype = _parameter_type(name)
            candidates = _parameter_node_candidates(name)
            for index, candidate in enumerate(candidates):
                try:
                    value = self._read_node(camera, candidate, ptype)
                    if candidate != name:
                        return value.model_copy(update={"name": name})
                    return value
                except CameraMcpError:
                    if index == len(candidates) - 1:
                        raise
            raise CameraMcpError(f"读取参数{name}失败")

    def set_parameter(self, name: str, value: int | float | str) -> ParameterValue:
        with self._lock:
            camera = self._require_camera()
            ptype = _parameter_type(name)
            candidates = _parameter_node_candidates(name)
            for index, candidate in enumerate(candidates):
                try:
                    if ptype == "float":
                        if name == "ExposureTime":
                            camera.MV_CC_SetEnumValue("ExposureAuto", 0)
                        _check(camera.MV_CC_SetFloatValue(candidate, float(value)), f"设置参数{name}")
                    elif ptype == "int":
                        _check(camera.MV_CC_SetIntValueEx(candidate, int(value)), f"设置参数{name}")
                    elif ptype == "enum":
                        if isinstance(value, str) and not value.isdigit():
                            _check(camera.MV_CC_SetEnumValueByString(candidate, value), f"设置参数{name}")
                        else:
                            _check(camera.MV_CC_SetEnumValue(candidate, int(value)), f"设置参数{name}")
                    else:
                        _check(camera.MV_CC_SetStringValue(candidate, str(value)), f"设置参数{name}")
                    break
                except CameraMcpError:
                    if index == len(candidates) - 1:
                        raise
            return self.get_parameter(name)

    def get_node(self, name: str) -> ParameterValue:
        with self._lock:
            camera = self._require_camera()
            return self._read_node(camera, name, self._detect_node_type(camera, name))

    def set_node(self, name: str, value: int | float | bool | str) -> ParameterValue:
        with self._lock:
            camera = self._require_camera()
            ptype = self._detect_node_type(camera, name)
            self._write_node(camera, name, value, ptype)
            return self._read_node(camera, name, ptype)

    def execute_command(self, name: str) -> dict[str, str]:
        with self._lock:
            camera = self._require_camera()
            _check(camera.MV_CC_SetCommandValue(name), f"执行命令节点{name}")
            return {"name": name, "message": "命令已发送"}

    def read_memory(self, address: int, length: int) -> MemoryReadResult:
        with self._lock:
            camera = self._require_camera()
            _validate_memory_range(address, length)
            buffer = (ctypes.c_ubyte * length)()
            _check(camera.MV_CC_ReadMemory(buffer, address, length), f"读取内存地址0x{address:X}")
            return MemoryReadResult(
                address=address,
                length=length,
                data_hex=bytes(buffer).hex(),
            )

    def write_memory(self, address: int, data_hex: str) -> MemoryWriteResult:
        with self._lock:
            camera = self._require_camera()
            raw = _parse_hex_data(data_hex)
            _validate_memory_range(address, len(raw))
            buffer = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            _check(camera.MV_CC_WriteMemory(buffer, address, len(raw)), f"写入内存地址0x{address:X}")
            cache_invalidation_error = None
            try:
                _check(camera.MV_CC_InvalidateNodes(), "清除GenICam节点缓存")
            except CameraMcpError as exc:
                # 原始写入已经成功，不能因缓存清理失败而让调用方误判并重复写入。
                cache_invalidation_error = str(exc)
            return MemoryWriteResult(
                address=address,
                length=len(raw),
                cache_invalidated=cache_invalidation_error is None,
                cache_invalidation_error=cache_invalidation_error,
            )

    def get_genicam_xml(self, max_bytes: int = 16 * 1024 * 1024) -> str:
        with self._lock:
            camera = self._require_camera()
            if max_bytes <= 0:
                raise CameraMcpError("max_bytes 必须大于 0")
            buffer = (ctypes.c_ubyte * max_bytes)()
            data_len = ctypes.c_uint(0)
            _check(camera.MV_XML_GetGenICamXML(buffer, max_bytes, data_len), "读取GenICam XML")
            raw = bytes(buffer[: data_len.value])
            return raw.decode("utf-8", errors="replace")

    def describe_feature(self, name: str) -> GenICamFeature:
        with self._lock:
            camera = self._require_camera()
            access_mode = ctypes.c_int(AM_Undefined)
            interface_type = ctypes.c_int(0)
            _check(camera.MV_XML_GetNodeAccessMode(name, access_mode), f"读取节点{name}访问模式")
            _check(camera.MV_XML_GetNodeInterfaceType(name, interface_type), f"读取节点{name}类型")
            return GenICamFeature(
                name=name,
                type=_interface_type_name(interface_type.value),
                access_mode=_access_mode_name(access_mode.value),
                readable=access_mode.value in {AM_RO, AM_RW},
                writable=access_mode.value in {AM_WO, AM_RW},
            )

    def upgrade_firmware(
        self,
        firmware_path: str,
        progress_callback: Callable[[int], None] | None = None,
        timeout_seconds: int = 1800,
    ) -> dict[str, Any]:
        path = Path(firmware_path).expanduser().resolve()
        if not path.is_file():
            raise CameraMcpError(f"固件文件不存在：{path}")
        if path.stat().st_size <= 0:
            raise CameraMcpError(f"固件文件为空：{path}")
        if timeout_seconds <= 0:
            raise CameraMcpError("timeout_seconds 必须大于 0")
        try:
            str(path).encode("ascii")
        except UnicodeEncodeError as exc:
            raise CameraMcpError("MVS Python 接口仅支持 ASCII 固件路径，请将固件复制到不含中文的路径") from exc

        with self._lock:
            camera = self._require_camera()
            if self._grabbing:
                raise CameraMcpError("升级前必须停止采集")

            device = self._current_device
            if progress_callback is not None:
                progress_callback(0)

            send_done = threading.Event()
            send_result: dict[str, Any] = {}

            def send_firmware() -> None:
                try:
                    send_result["return_code"] = camera.MV_CC_LocalUpgrade(str(path))
                except Exception as exc:
                    send_result["exception"] = exc
                finally:
                    send_done.set()

            sender = threading.Thread(
                target=send_firmware,
                name="mvs-firmware-sender",
                daemon=True,
            )
            sender.start()

            last_progress = -1
            while not send_done.wait(0.5):
                process = ctypes.c_uint(0)
                try:
                    ret = camera.MV_CC_GetUpgradeProcess(process)
                except Exception:
                    # 固件仍在发送时不能因临时查询异常提前释放设备句柄。
                    continue
                if ret == MV_OK:
                    last_progress = self._report_upgrade_progress(
                        int(process.value),
                        last_progress,
                        progress_callback,
                    )

            sender.join()
            if "exception" in send_result:
                raise send_result["exception"]
            _check(send_result["return_code"], "发送固件升级文件")

            deadline = time.monotonic() + timeout_seconds
            while True:
                process = ctypes.c_uint(0)
                _check(camera.MV_CC_GetUpgradeProcess(process), "查询固件升级进度")
                progress = max(0, min(100, int(process.value)))
                last_progress = self._report_upgrade_progress(
                    progress,
                    last_progress,
                    progress_callback,
                )
                if progress >= 100:
                    break
                if time.monotonic() >= deadline:
                    raise CameraMcpError(f"等待固件升级完成超时，最后进度为 {progress}%")
                time.sleep(0.5)

            return {
                "firmware_path": str(path),
                "firmware_size": path.stat().st_size,
                "progress": 100,
                "model_name": device.model_name if device else "",
                "serial_number": device.serial_number if device else "",
                "previous_version": device.device_version if device else None,
                "completed_at": datetime.now().isoformat(timespec="seconds"),
            }

    @staticmethod
    def _report_upgrade_progress(
        progress: int,
        last_progress: int,
        progress_callback: Callable[[int], None] | None,
    ) -> int:
        normalized = max(0, min(100, int(progress)))
        if normalized != last_progress and progress_callback is not None:
            try:
                progress_callback(normalized)
            except Exception:
                # 进度展示失败不能中断不可安全取消的固件写入。
                pass
        return normalized

    def _require_camera(self) -> MvCamera:
        if not self._opened or self._camera is None:
            raise CameraMcpError("相机尚未打开")
        return self._camera

    def _detect_node_type(self, camera: MvCamera, name: str) -> str:
        interface_type = ctypes.c_int(0)
        _check(camera.MV_XML_GetNodeInterfaceType(name, interface_type), f"读取节点{name}类型")
        mapping = {
            IFT_IFloat: "float",
            IFT_IInteger: "int",
            IFT_IEnumeration: "enum",
            IFT_IString: "string",
            IFT_IBoolean: "bool",
            IFT_ICommand: "command",
        }
        ptype = mapping.get(interface_type.value)
        if ptype is None:
            raise CameraMcpError(f"暂不支持节点{name}的接口类型：{_interface_type_name(interface_type.value)}")
        return ptype

    def _read_node(self, camera: MvCamera, name: str, ptype: str) -> ParameterValue:
        if ptype == "float":
            value = MVCC_FLOATVALUE()
            memset(byref(value), 0, ctypes.sizeof(value))
            _check(camera.MV_CC_GetFloatValue(name, value), f"读取节点{name}")
            return ParameterValue(name=name, type="float", value=float(value.fCurValue), min=float(value.fMin), max=float(value.fMax))
        if ptype == "int":
            value = MVCC_INTVALUE_EX()
            memset(byref(value), 0, ctypes.sizeof(value))
            _check(camera.MV_CC_GetIntValueEx(name, value), f"读取节点{name}")
            return ParameterValue(
                name=name,
                type="int",
                value=int(value.nCurValue),
                min=int(value.nMin),
                max=int(value.nMax),
                increment=int(value.nInc),
            )
        if ptype == "enum":
            value = MVCC_ENUMVALUE()
            memset(byref(value), 0, ctypes.sizeof(value))
            _check(camera.MV_CC_GetEnumValue(name, value), f"读取节点{name}")
            supported = [int(value.nSupportValue[i]) for i in range(int(value.nSupportedNum))]
            return ParameterValue(name=name, type="enum", value=int(value.nCurValue), supported=supported)
        if ptype == "bool":
            value = ctypes.c_bool(False)
            _check(camera.MV_CC_GetBoolValue(name, value), f"读取节点{name}")
            return ParameterValue(name=name, type="bool", value=bool(value.value))
        if ptype == "command":
            return ParameterValue(name=name, type="command", value=None)

        value = MVCC_STRINGVALUE()
        memset(byref(value), 0, ctypes.sizeof(value))
        _check(camera.MV_CC_GetStringValue(name, value), f"读取节点{name}")
        return ParameterValue(name=name, type="string", value=value.chCurValue.decode("utf-8", errors="ignore").strip("\x00"))

    def _write_node(self, camera: MvCamera, name: str, value: int | float | bool | str, ptype: str) -> None:
        if ptype == "float":
            if name == "ExposureTime":
                camera.MV_CC_SetEnumValue("ExposureAuto", 0)
            _check(camera.MV_CC_SetFloatValue(name, float(value)), f"设置节点{name}")
            return
        if ptype == "int":
            _check(camera.MV_CC_SetIntValueEx(name, int(value)), f"设置节点{name}")
            return
        if ptype == "enum":
            if isinstance(value, str) and not value.isdigit():
                _check(camera.MV_CC_SetEnumValueByString(name, value), f"设置节点{name}")
            else:
                _check(camera.MV_CC_SetEnumValue(name, int(value)), f"设置节点{name}")
            return
        if ptype == "bool":
            _check(camera.MV_CC_SetBoolValue(name, bool(value)), f"设置节点{name}")
            return
        if ptype == "command":
            _check(camera.MV_CC_SetCommandValue(name), f"执行命令节点{name}")
            return
        _check(camera.MV_CC_SetStringValue(name, str(value)), f"设置节点{name}")

    def _parse_device(self, index: int, info: MV_CC_DEVICE_INFO) -> CameraDevice:
        transport = _transport_name(int(info.nTLayerType))
        model_name = ""
        serial = ""
        user_name = ""
        manufacturer = ""
        ip = None
        host_ip = None
        interface_id = None
        device_id = None
        device_version = None

        if int(info.nTLayerType) in {MV_GIGE_DEVICE, MV_GENTL_GIGE_DEVICE}:
            gige = info.SpecialInfo.stGigEInfo
            model_name = _c_array_to_str(gige.chModelName)
            serial = _c_array_to_str(gige.chSerialNumber)
            user_name = _c_array_to_str(gige.chUserDefinedName)
            manufacturer = _c_array_to_str(gige.chManufacturerName)
            device_version = _c_array_to_str(gige.chDeviceVersion)
            ip = _int_to_ip(gige.nCurrentIp)
            host_ip = _int_to_ip(gige.nNetExport)
        elif int(info.nTLayerType) == MV_USB_DEVICE:
            usb = info.SpecialInfo.stUsb3VInfo
            model_name = _c_array_to_str(usb.chModelName)
            serial = _c_array_to_str(usb.chSerialNumber)
            user_name = _c_array_to_str(usb.chUserDefinedName)
            manufacturer = _c_array_to_str(usb.chManufacturerName)
            device_version = _c_array_to_str(usb.chDeviceVersion)
        elif int(info.nTLayerType) in {MV_GENTL_CXP_DEVICE, MV_GENTL_XOF_DEVICE}:
            frame_grabber_device = (
                info.SpecialInfo.stCXPInfo
                if int(info.nTLayerType) == MV_GENTL_CXP_DEVICE
                else info.SpecialInfo.stXoFInfo
            )
            model_name = _c_array_to_str(frame_grabber_device.chModelName)
            serial = _c_array_to_str(frame_grabber_device.chSerialNumber)
            user_name = _c_array_to_str(frame_grabber_device.chUserDefinedName)
            manufacturer = _c_array_to_str(frame_grabber_device.chManufacturerInfo) or _c_array_to_str(
                frame_grabber_device.chVendorName
            )
            interface_id = _c_array_to_str(frame_grabber_device.chInterfaceID)
            device_id = _c_array_to_str(frame_grabber_device.chDeviceID)
            device_version = _c_array_to_str(frame_grabber_device.chDeviceVersion)

        accessible = bool(MvCamera.MV_CC_IsDeviceAccessible(info, MV_ACCESS_Exclusive))
        return CameraDevice(
            index=index,
            transport=transport,
            model_name=model_name,
            serial_number=serial,
            user_defined_name=user_name,
            manufacturer=manufacturer,
            ip=ip,
            host_ip=host_ip,
            interface_id=interface_id,
            device_id=device_id,
            device_version=device_version,
            accessible=accessible,
        )

    def _select_device(
        self,
        devices: list[CameraDevice],
        index: int,
        ip: str | None,
        serial: str | None,
    ) -> int:
        if ip:
            for device in devices:
                if device.ip == ip:
                    return device.index
            raise CameraMcpError(f"未找到IP为{ip}的相机")

        if serial:
            for device in devices:
                if device.serial_number == serial:
                    return device.index
            raise CameraMcpError(f"未找到序列号为{serial}的相机")

        for device in devices:
            if device.ip == TEST_CAMERA_IP or device.serial_number == TEST_CAMERA_SERIAL:
                return device.index

        if index < 0 or index >= len(devices):
            raise CameraMcpError(f"相机索引越界：{index}，当前设备数：{len(devices)}")
        return index

    def _configure_after_open(self, camera: MvCamera, info: MV_CC_DEVICE_INFO) -> None:
        if int(info.nTLayerType) in {MV_GIGE_DEVICE, MV_GENTL_GIGE_DEVICE}:
            packet_size = camera.MV_CC_GetOptimalPacketSize()
            if int(packet_size) > 0:
                camera.MV_CC_SetIntValue("GevSCPSPacketSize", int(packet_size))

        camera.MV_CC_SetEnumValue("TriggerMode", MV_TRIGGER_MODE_OFF)
        frame_rate_enabled = c_bool(False)
        camera.MV_CC_GetBoolValue("AcquisitionFrameRateEnable", frame_rate_enabled)

    def _save_frame(self, camera: MvCamera, frame: MV_FRAME_OUT, file_path: Path, suffix: str) -> None:
        encoded_path = str(file_path).encode("ascii", errors="ignore")
        save_param = MV_SAVE_IMAGE_TO_FILE_PARAM_EX()
        save_param.enPixelType = frame.stFrameInfo.enPixelType
        save_param.nWidth = self._frame_width(frame)
        save_param.nHeight = self._frame_height(frame)
        save_param.nDataLen = int(frame.stFrameInfo.nFrameLen)
        save_param.pData = ctypes.cast(frame.pBufAddr, ctypes.POINTER(c_ubyte))
        save_param.enImageType = MV_Image_Jpeg if suffix == "jpg" else MV_Image_Bmp
        save_param.nQuality = 90
        save_param.pcImagePath = ctypes.create_string_buffer(encoded_path)
        save_param.iMethodValue = 1
        _check(camera.MV_CC_SaveImageToFileEx(save_param), f"保存图片到{file_path}")

    @staticmethod
    def _frame_width(frame: MV_FRAME_OUT) -> int:
        return int(frame.stFrameInfo.nExtendWidth or frame.stFrameInfo.nWidth)

    @staticmethod
    def _frame_height(frame: MV_FRAME_OUT) -> int:
        return int(frame.stFrameInfo.nExtendHeight or frame.stFrameInfo.nHeight)


def _transport_name(layer_type: int) -> str:
    if layer_type == MV_GIGE_DEVICE:
        return "GigE"
    if layer_type == MV_GENTL_GIGE_DEVICE:
        return "GenTL-GigE"
    if layer_type == MV_USB_DEVICE:
        return "USB3"
    if layer_type == MV_GENTL_CXP_DEVICE:
        return "CXP"
    if layer_type == MV_GENTL_XOF_DEVICE:
        return "XoF"
    return f"Unknown({layer_type})"


def _interface_mask(interface_type: str) -> int:
    normalized = interface_type.lower()
    if normalized in {"cxp", "coaxpress"}:
        return MV_CXP_INTERFACE
    if normalized in {"xof", "xoflink"}:
        return MV_XOF_INTERFACE
    raise CameraMcpError(f"暂不支持采集卡类型：{interface_type}")


def _frame_grabber_type_name(interface_type: int) -> str:
    if interface_type == MV_CXP_INTERFACE:
        return "CXP"
    if interface_type == MV_XOF_INTERFACE:
        return "XoF"
    return f"Unknown({interface_type})"


def _interface_type_name(interface_type: int) -> str:
    mapping = {
        IFT_IInteger: "int",
        IFT_IBoolean: "bool",
        IFT_ICommand: "command",
        IFT_IFloat: "float",
        IFT_IString: "string",
        IFT_IEnumeration: "enum",
    }
    return mapping.get(interface_type, f"unknown({interface_type})")


def _access_mode_name(access_mode: int) -> str:
    mapping = {
        AM_NI: "not_implemented",
        AM_NA: "not_available",
        AM_WO: "write_only",
        AM_RO: "read_only",
        AM_RW: "read_write",
        AM_Undefined: "undefined",
    }
    return mapping.get(access_mode, f"unknown({access_mode})")


def _parameter_type(name: str) -> str:
    mapping = {
        "ExposureTime": "float",
        "Gain": "float",
        "AcquisitionFrameRate": "float",
        "Width": "int",
        "Height": "int",
        "PixelFormat": "enum",
        "DeviceUserID": "string",
    }
    if name not in mapping:
        raise CameraMcpError(f"暂不支持参数：{name}")
    return mapping[name]


def _parameter_node_candidates(name: str) -> list[str]:
    if name == "ExposureTime":
        return ["ExposureTime", "ExposureTimeAbs", "ExposureTimeArea"]
    return [name]


def _validate_memory_range(address: int, length: int) -> None:
    if isinstance(address, bool) or not isinstance(address, int):
        raise CameraMcpError("address 必须是整数")
    if address < 0 or address > MAX_MEMORY_ADDRESS:
        raise CameraMcpError(f"address 必须在 0 到 0x{MAX_MEMORY_ADDRESS:X} 之间")
    if isinstance(length, bool) or not isinstance(length, int):
        raise CameraMcpError("length 必须是整数")
    if length <= 0:
        raise CameraMcpError("length 必须大于 0")
    if length > MAX_MEMORY_TRANSFER_BYTES:
        raise CameraMcpError(f"单次内存传输不能超过 {MAX_MEMORY_TRANSFER_BYTES} 字节")
    if address + length - 1 > MAX_MEMORY_ADDRESS:
        raise CameraMcpError("内存地址范围超出 SDK 支持的有符号 64 位地址空间")


def _parse_hex_data(data_hex: str) -> bytes:
    if not isinstance(data_hex, str):
        raise CameraMcpError("data_hex 必须是十六进制字符串")
    try:
        raw = bytes.fromhex(data_hex)
    except ValueError as exc:
        raise CameraMcpError("data_hex 必须包含偶数个十六进制字符，可使用空格分隔字节") from exc
    if not raw:
        raise CameraMcpError("data_hex 不能为空")
    return raw
