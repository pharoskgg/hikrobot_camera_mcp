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
    CaptureResult,
    DeviceInfo,
    DeviceStatus,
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
    MV_CAMERALINK_INTERFACE,
    MV_CXP_INTERFACE,
    MV_GENTL_CAMERALINK_DEVICE,
    MV_GENTL_CXP_DEVICE,
    MV_GENTL_GIGE_DEVICE,
    MV_GENTL_VIR_DEVICE,
    MV_GENTL_XOF_DEVICE,
    MV_GIGE_DEVICE,
    MV_GIGE_INTERFACE,
    MV_LC_INTERFACE,
    MV_USB_DEVICE,
    MV_VIR_INTERFACE,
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
    MV_INTERFACE_INFO,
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
CAMERALINK_DEVICE_LAYER_MASK = MV_GENTL_CAMERALINK_DEVICE
MAX_MEMORY_TRANSFER_BYTES = 1024 * 1024
MAX_MEMORY_ADDRESS = (1 << 63) - 1

_SDK_LOCK = threading.RLock()
_SDK_REF_COUNT = 0
_SDK_INITIALIZED = False


class GenICamMcpError(RuntimeError):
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
        raise GenICamMcpError(f"{action}失败", ret)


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


class MvsGenICamBackend:
    """海康 MVS SDK 的通用 GenICam 设备后端。"""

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
        self._devices: list[tuple[DeviceInfo, MV_CC_DEVICE_INFO]] = []
        self._device: MvCamera | None = None
        self._current_device: DeviceInfo | None = None
        self._device_kind: str = "none"
        self._handle_type: str = "none"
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
                    self.close_device()
            finally:
                if self._sdk_initialized:
                    _release_sdk()
                    self._sdk_initialized = False

    def list_devices(
        self,
        device_kind: str = "device",
        interface_type: str | None = None,
    ) -> list[DeviceInfo]:
        with self._lock:
            self.initialize()
            normalized_kind = _normalize_device_kind(device_kind)
            if normalized_kind == "device" and interface_type is not None:
                normalized_kind = _device_kind_from_interface(interface_type)
            if interface_type is not None or _uses_interface_handle(normalized_kind):
                resolved_interface = interface_type or _default_interface_type(normalized_kind)
                return self._list_interface_devices(resolved_interface, normalized_kind)
            if self.device_layer_mask == 0:
                return []
            self._device_list = MV_CC_DEVICE_INFO_LIST()
            ret = MvCamera.MV_CC_EnumDevices(self.device_layer_mask, self._device_list)
            _check(ret, "枚举设备")

            self._devices = []
            for index in range(int(self._device_list.nDeviceNum)):
                raw_info = self._device_list.pDeviceInfo[index].contents
                device = self._parse_device(index, raw_info, normalized_kind)
                self._devices.append((device, raw_info))
            return [device for device, _ in self._devices]

    def _list_interface_devices(self, interface_type: str, device_kind: str) -> list[DeviceInfo]:
        interface_mask = _interface_mask(interface_type)
        interface_list = MV_INTERFACE_INFO_LIST()
        ret = MvCamera.MV_CC_EnumInterfaces(interface_mask, interface_list)
        _check(ret, "枚举接口设备")

        devices: list[DeviceInfo] = []
        for index in range(int(interface_list.nInterfaceNum)):
            raw_info = interface_list.pInterfaceInfos[index].contents
            devices.append(self._parse_interface_device(index, raw_info, device_kind))
        return devices

    def open_device(
        self,
        device_kind: str = "device",
        index: int = 0,
        ip: str | None = None,
        serial: str | None = None,
        interface_type: str | None = None,
        interface_id: str | None = None,
    ) -> DeviceStatus:
        with self._lock:
            normalized_kind = _normalize_device_kind(device_kind)
            if self._opened:
                self._ensure_no_open_conflict(
                    normalized_kind, index, ip, serial, interface_id
                )
                return self.status()


            if normalized_kind == "device" and interface_type is not None:
                normalized_kind = _device_kind_from_interface(interface_type)
            if interface_type is None and not _uses_interface_handle(normalized_kind):
                return self._open_endpoint_device(normalized_kind, index, ip, serial)

            resolved_interface = interface_type or _default_interface_type(normalized_kind)
            self.initialize()

            # 接口路径打开的是接口实体（采集卡/光源控制器/虚拟/接口束），device_kind 以实际实体为准，
            # 不能沿用调用方声明的类型（如想开 camera 却实际打开了 frame_grabber 会造成状态回显误导）。
            actual_kind = _device_kind_from_interface(resolved_interface)
            if not _uses_interface_handle(normalized_kind):
                raise GenICamMcpError(
                    f"device_kind={device_kind} 不是接口型设备；该路径 ({resolved_interface}) 只会打开采集卡"
                    f"（{actual_kind}）。如需打开其下的相机端设备，请去掉 interface_id，改用端设备枚举："
                    f'open_device(backend="xof", device_kind="camera", serial=<相机序列号>, '
                    f"session_id=<新会话>)。采集卡与其下相机可在不同会话同时打开。"
                )

            interface_mask = _interface_mask(resolved_interface)
            interface_list = MV_INTERFACE_INFO_LIST()
            ret = MvCamera.MV_CC_EnumInterfaces(interface_mask, interface_list)
            _check(ret, "枚举接口设备")

            selected_index = self._select_interface_device(interface_list, index, interface_id)
            raw_info = interface_list.pInterfaceInfos[selected_index].contents
            device_info = self._parse_interface_device(selected_index, raw_info, actual_kind)

            device_handle = MvCamera()
            try:
                _check(device_handle.MV_CC_CreateInterface(raw_info), "创建设备接口句柄")
                _check(device_handle.MV_CC_OpenInterface(), "打开设备接口")
            except Exception:
                device_handle.MV_CC_DestroyInterface()
                raise

            self._device = device_handle
            self._current_device = device_info
            self._device_kind = actual_kind
            self._handle_type = "interface"
            self._opened = True
            self._grabbing = False
            return self.status()

    def _ensure_no_open_conflict(
        self,
        normalized_kind: str,
        index: int,
        ip: str | None,
        serial: str | None,
        interface_id: str | None,
    ) -> None:
        """会话已打开设备时校验本次请求目标，避免静默返回旧设备误导调用方。

        幂等命中规则：
        - 传了 serial 且与当前设备串号一致；
        - 传了 ip 且与当前设备 IP 一致；
        - 未传任何定位参数且 device_kind 与当前一致。
        否则抛错并引导用新会话并行打开（不同设备可用不同会话并行，如采集卡与其下相机可同时打开），
        close_device 仅在想复用同会话时使用。
        """
        current = self._current_device
        if serial:
            if current is not None and current.serial_number == serial:
                return
            raise self._conflict_error(normalized_kind, "serial", serial)
        if ip:
            if current is not None and current.ip == ip:
                return
            raise self._conflict_error(normalized_kind, "IP", ip)
        if (
            index == 0
            and interface_id is None
            and self._device_kind == normalized_kind
        ):
            return
        raise self._conflict_error(normalized_kind, "index/interface_id", None)

    def _conflict_error(
        self,
        normalized_kind: str,
        requested_by: str,
        requested_value: str | None,
    ) -> GenICamMcpError:
        current = self._current_device
        current_desc = (
            f"{self._device_kind}"
            f"(serial={current.serial_number or '-'}, ip={current.ip or '-'})"
            if current is not None
            else f"{self._device_kind}"
        )
        target_desc = (
            f"{normalized_kind}（{requested_by}={requested_value}）"
            if requested_value is not None
            else f"{normalized_kind}（index/interface_id 非默认）"
        )
        return GenICamMcpError(
            f"会话当前已打开设备 {current_desc}，本次请求打开 {target_desc}，目标不一致。"
            f"请改用新的 session_id 在独立会话中打开（不同设备可用不同会话并行存在）；"
            f"若要在同一会话内替换设备，请先调用 close_device 再打开。"
        )

    def _open_endpoint_device(
        self,
        device_kind: str,
        index: int,
        ip: str | None,
        serial: str | None,
    ) -> DeviceStatus:
        devices = self.list_devices(device_kind=device_kind)
        if not devices:
            raise GenICamMcpError(f"未发现在线设备：device_kind={device_kind}")

        selected_index = self._select_device(devices, index, ip, serial)
        device, info = self._devices[selected_index]
        if not device.accessible and int(info.nTLayerType) != MV_GENTL_XOF_DEVICE:
            raise GenICamMcpError(f"设备不可访问：index={selected_index}, serial={device.serial_number}")

        device_handle = MvCamera()
        try:
            _check(device_handle.MV_CC_CreateHandle(info), "创建设备句柄")
            _check(device_handle.MV_CC_OpenDevice(), "打开设备")
            if device_kind == "camera":
                self._configure_after_open(device_handle, info)
        except Exception:
            device_handle.MV_CC_DestroyHandle()
            raise

        self._device = device_handle
        self._current_device = device
        self._device_kind = device_kind
        self._handle_type = "device"
        self._opened = True
        self._grabbing = False
        return self.status()

    # 以下入口仅用于兼容旧客户端，新代码应使用 list_devices/open_device。
    def list_cameras(self) -> list[DeviceInfo]:
        return self.list_devices(device_kind="camera")

    def list_frame_grabbers(self, interface_type: str = "xof") -> list[DeviceInfo]:
        return self.list_devices(
            device_kind=_device_kind_from_interface(interface_type),
            interface_type=interface_type,
        )

    def open_camera(
        self,
        index: int = 0,
        ip: str | None = None,
        serial: str | None = None,
    ) -> DeviceStatus:
        return self.open_device(device_kind="camera", index=index, ip=ip, serial=serial)

    def open_frame_grabber(
        self,
        interface_type: str,
        index: int = 0,
        interface_id: str | None = None,
    ) -> DeviceStatus:
        return self.open_device(
            device_kind=_device_kind_from_interface(interface_type),
            index=index,
            interface_type=interface_type,
            interface_id=interface_id,
        )

    def close_camera(self) -> DeviceStatus:
        return self.close_device()

    def close_device(self) -> DeviceStatus:
        with self._lock:
            if not self._opened or self._device is None:
                return self.status()

            if self._grabbing:
                self.stop_grabbing()
            if self._handle_type == "interface" or _uses_interface_handle(self._device_kind):
                close_ret = self._device.MV_CC_CloseInterface()
                destroy_ret = self._device.MV_CC_DestroyInterface()
            else:
                close_ret = self._device.MV_CC_CloseDevice()
                destroy_ret = self._device.MV_CC_DestroyHandle()
            self._device = None
            self._current_device = None
            self._device_kind = "none"
            self._handle_type = "none"
            self._opened = False
            self._grabbing = False
            _check(close_ret, "关闭设备")
            _check(destroy_ret, "销毁设备句柄")
            return self.status()

    def status(self) -> DeviceStatus:
        return DeviceStatus(
            sdk_initialized=self._sdk_initialized and _is_sdk_initialized(),
            opened=self._opened,
            grabbing=self._grabbing,
            current_device=self._current_device,
            device_kind=self._device_kind,
        )

    def start_grabbing(self) -> DeviceStatus:
        with self._lock:
            camera = self._require_camera()
            if not self._grabbing:
                _check(camera.MV_CC_StartGrabbing(), "开始采集")
                self._grabbing = True
            return self.status()

    def stop_grabbing(self) -> DeviceStatus:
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
                raise GenICamMcpError("图片格式仅支持 jpg 或 bmp")
            if timeout_ms <= 0:
                raise GenICamMcpError("timeout_ms 必须大于 0")
            if not self._grabbing:
                self.start_grabbing()

            frame = MV_FRAME_OUT()
            memset(byref(frame), 0, ctypes.sizeof(frame))
            ret = camera.MV_CC_GetImageBuffer(frame, int(timeout_ms))
            if ret != MV_OK:
                if ret == MV_E_NODATA:
                    raise GenICamMcpError("采集超时，未取到图像", ret)
                raise GenICamMcpError("取图失败", ret)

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
                except GenICamMcpError:
                    if index == len(candidates) - 1:
                        raise
            raise GenICamMcpError(f"读取参数{name}失败")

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
                except GenICamMcpError:
                    if index == len(candidates) - 1:
                        raise
            return self.get_parameter(name)

    def get_node(self, name: str) -> ParameterValue:
        with self._lock:
            device = self._require_device()
            return self._read_node(device, name, self._detect_node_type(device, name))

    def set_node(self, name: str, value: int | float | bool | str) -> ParameterValue:
        with self._lock:
            device = self._require_device()
            ptype = self._detect_node_type(device, name)
            self._write_node(device, name, value, ptype)
            return self._read_node(device, name, ptype)

    def execute_command(self, name: str) -> dict[str, str]:
        with self._lock:
            device = self._require_device()
            _check(device.MV_CC_SetCommandValue(name), f"执行命令节点{name}")
            return {"name": name, "message": "命令已发送"}

    def read_memory(self, address: int, length: int) -> MemoryReadResult:
        with self._lock:
            device = self._require_device()
            _validate_memory_range(address, length)
            buffer = (ctypes.c_ubyte * length)()
            _check(device.MV_CC_ReadMemory(buffer, address, length), f"读取内存地址0x{address:X}")
            return MemoryReadResult(
                address=address,
                length=length,
                data_hex=bytes(buffer).hex(),
            )

    def write_memory(self, address: int, data_hex: str) -> MemoryWriteResult:
        with self._lock:
            device = self._require_device()
            raw = _parse_hex_data(data_hex)
            _validate_memory_range(address, len(raw))
            buffer = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
            _check(device.MV_CC_WriteMemory(buffer, address, len(raw)), f"写入内存地址0x{address:X}")
            cache_invalidation_error = None
            try:
                _check(device.MV_CC_InvalidateNodes(), "清除GenICam节点缓存")
            except GenICamMcpError as exc:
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
            device = self._require_device()
            if max_bytes <= 0:
                raise GenICamMcpError("max_bytes 必须大于 0")
            buffer = (ctypes.c_ubyte * max_bytes)()
            data_len = ctypes.c_uint(0)
            _check(device.MV_XML_GetGenICamXML(buffer, max_bytes, data_len), "读取GenICam XML")
            raw = bytes(buffer[: data_len.value])
            return raw.decode("utf-8", errors="replace")

    def describe_feature(self, name: str) -> GenICamFeature:
        with self._lock:
            device = self._require_device()
            access_mode = ctypes.c_int(AM_Undefined)
            interface_type = ctypes.c_int(0)
            _check(device.MV_XML_GetNodeAccessMode(name, access_mode), f"读取节点{name}访问模式")
            _check(device.MV_XML_GetNodeInterfaceType(name, interface_type), f"读取节点{name}类型")
            return GenICamFeature(
                name=name,
                type=_interface_type_name(interface_type.value),
                access_mode=_access_mode_name(access_mode.value),
                readable=access_mode.value in {AM_RO, AM_RW},
                writable=access_mode.value in {AM_WO, AM_RW},
            )

    def list_attached_devices(self, device_kind: str = "device", limit: int = 64) -> list[DeviceInfo]:
        with self._lock:
            interface = self._require_interface_device()
            if limit <= 0:
                raise GenICamMcpError("limit 必须大于 0")
            device_list = MV_CC_DEVICE_INFO_LIST()
            _check(interface.MV_CC_EnumDevicesByInterface(device_list), "枚举接口下挂载设备")
            devices: list[DeviceInfo] = []
            for index in range(int(device_list.nDeviceNum)):
                raw_info = device_list.pDeviceInfo[index].contents
                devices.append(self._parse_device(index, raw_info, _normalize_device_kind(device_kind)))
                if len(devices) >= limit:
                    break
            return devices

    def list_cameras_by_interface(self, limit: int = 64) -> list[DeviceInfo]:
        return self.list_attached_devices(device_kind="camera", limit=limit)

    def upgrade_firmware(
        self,
        firmware_path: str,
        progress_callback: Callable[[int], None] | None = None,
        timeout_seconds: int = 1800,
    ) -> dict[str, Any]:
        path = Path(firmware_path).expanduser().resolve()
        if not path.is_file():
            raise GenICamMcpError(f"固件文件不存在：{path}")
        if path.stat().st_size <= 0:
            raise GenICamMcpError(f"固件文件为空：{path}")
        if timeout_seconds <= 0:
            raise GenICamMcpError("timeout_seconds 必须大于 0")
        try:
            str(path).encode("ascii")
        except UnicodeEncodeError as exc:
            raise GenICamMcpError("MVS Python 接口仅支持 ASCII 固件路径，请将固件复制到不含中文的路径") from exc

        with self._lock:
            device_handle = self._require_device()
            if self._grabbing:
                raise GenICamMcpError("升级前必须停止采集")

            device = self._current_device
            if progress_callback is not None:
                progress_callback(0)

            send_done = threading.Event()
            send_result: dict[str, Any] = {}

            def send_firmware() -> None:
                try:
                    send_result["return_code"] = device_handle.MV_CC_LocalUpgrade(str(path))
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
                    ret = device_handle.MV_CC_GetUpgradeProcess(process)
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
                _check(device_handle.MV_CC_GetUpgradeProcess(process), "查询固件升级进度")
                progress = max(0, min(100, int(process.value)))
                last_progress = self._report_upgrade_progress(
                    progress,
                    last_progress,
                    progress_callback,
                )
                if progress >= 100:
                    break
                if time.monotonic() >= deadline:
                    raise GenICamMcpError(f"等待固件升级完成超时，最后进度为 {progress}%")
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

    def _require_device(self) -> MvCamera:
        if not self._opened or self._device is None:
            raise GenICamMcpError("设备尚未打开")
        return self._device

    def _require_camera(self) -> MvCamera:
        device = self._require_device()
        if self._device_kind != "camera":
            raise GenICamMcpError(
                f"当前设备类型为 {self._device_kind}，该操作要求设备具备相机图像采集能力"
            )
        return device

    def _require_interface_device(self) -> MvCamera:
        device = self._require_device()
        if self._handle_type != "interface" and not _uses_interface_handle(self._device_kind):
            raise GenICamMcpError("当前设备不是接口型设备，无法枚举其下挂载设备")
        return device

    def _require_frame_grabber(self) -> MvCamera:
        return self._require_interface_device()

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
            raise GenICamMcpError(f"暂不支持节点{name}的接口类型：{_interface_type_name(interface_type.value)}")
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

    def _parse_device(
        self,
        index: int,
        info: MV_CC_DEVICE_INFO,
        device_kind: str = "device",
    ) -> DeviceInfo:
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
        elif int(info.nTLayerType) in {
            MV_GENTL_CAMERALINK_DEVICE,
            MV_GENTL_CXP_DEVICE,
            MV_GENTL_VIR_DEVICE,
            MV_GENTL_XOF_DEVICE,
        }:
            layer_type = int(info.nTLayerType)
            if layer_type == MV_GENTL_CAMERALINK_DEVICE:
                gentl_device = info.SpecialInfo.stCMLInfo
            elif layer_type == MV_GENTL_CXP_DEVICE:
                gentl_device = info.SpecialInfo.stCXPInfo
            elif layer_type == MV_GENTL_VIR_DEVICE:
                gentl_device = info.SpecialInfo.stVirInfo
            else:
                gentl_device = info.SpecialInfo.stXoFInfo
            model_name = _c_array_to_str(gentl_device.chModelName)
            serial = _c_array_to_str(gentl_device.chSerialNumber)
            user_name = _c_array_to_str(gentl_device.chUserDefinedName)
            manufacturer = _c_array_to_str(gentl_device.chManufacturerInfo) or _c_array_to_str(
                gentl_device.chVendorName
            )
            interface_id = _c_array_to_str(gentl_device.chInterfaceID)
            device_id = _c_array_to_str(gentl_device.chDeviceID)
            device_version = _c_array_to_str(gentl_device.chDeviceVersion)

        accessible = bool(MvCamera.MV_CC_IsDeviceAccessible(info, MV_ACCESS_Exclusive))
        return DeviceInfo(
            index=index,
            device_kind=device_kind,
            handle_type="device",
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
        devices: list[DeviceInfo],
        index: int,
        ip: str | None,
        serial: str | None,
    ) -> int:
        if ip:
            for device in devices:
                if device.ip == ip:
                    return device.index
            raise GenICamMcpError(f"未找到IP为{ip}的设备")

        if serial:
            for device in devices:
                if device.serial_number == serial:
                    return device.index
            raise GenICamMcpError(f"未找到序列号为{serial}的设备")

        if index < 0 or index >= len(devices):
            raise GenICamMcpError(f"设备索引越界：{index}，当前设备数：{len(devices)}")
        return index

    @staticmethod
    def _parse_interface_device(
        index: int,
        raw_info: MV_INTERFACE_INFO,
        device_kind: str,
    ) -> DeviceInfo:
        interface_type = _interface_type_name_from_layer(int(raw_info.nTLayerType))
        return DeviceInfo(
            index=index,
            device_kind=device_kind,
            handle_type="interface",
            transport=interface_type,
            interface_type=interface_type,
            interface_id=_c_array_to_str(raw_info.chInterfaceID),
            display_name=_c_array_to_str(raw_info.chDisplayName),
            serial_number=_c_array_to_str(raw_info.chSerialNumber),
            model_name=_c_array_to_str(raw_info.chModelName),
            manufacturer=_c_array_to_str(raw_info.chManufacturer),
            device_version=_c_array_to_str(raw_info.chDeviceVersion),
            user_defined_name=_c_array_to_str(raw_info.chUserDefinedName),
            accessible=True,
            pcie_info=int(raw_info.nPCIEInfo),
        )

    @staticmethod
    def _parse_frame_grabber(index: int, raw_info: MV_INTERFACE_INFO) -> DeviceInfo:
        return MvsGenICamBackend._parse_interface_device(
            index,
            raw_info,
            _device_kind_from_interface(_interface_type_name_from_layer(int(raw_info.nTLayerType))),
        )

    @staticmethod
    def _select_interface_device(
        interface_list: MV_INTERFACE_INFO_LIST,
        index: int,
        interface_id: str | None,
    ) -> int:
        count = int(interface_list.nInterfaceNum)
        if interface_id:
            for i in range(count):
                raw_info = interface_list.pInterfaceInfos[i].contents
                if _c_array_to_str(raw_info.chInterfaceID) == interface_id:
                    return i
            raise GenICamMcpError(f"未找到接口ID为{interface_id}的设备")
        if index < 0 or index >= count:
            raise GenICamMcpError(f"接口设备索引越界：{index}，当前设备数：{count}")
        return index

    _select_frame_grabber = _select_interface_device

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
    if layer_type == MV_GENTL_CAMERALINK_DEVICE:
        return "CameraLink"
    if layer_type == MV_GENTL_CXP_DEVICE:
        return "CXP"
    if layer_type == MV_GENTL_XOF_DEVICE:
        return "XoF"
    if layer_type == MV_GENTL_VIR_DEVICE:
        return "Virtual"
    return f"Unknown({layer_type})"


def _interface_mask(interface_type: str) -> int:
    normalized = interface_type.lower()
    if normalized in {"cxp", "coaxpress"}:
        return MV_CXP_INTERFACE
    if normalized in {"xof", "xoflink"}:
        return MV_XOF_INTERFACE
    if normalized in {"cameralink", "cl"}:
        return MV_CAMERALINK_INTERFACE
    if normalized in {"lc", "lightcontroller"}:
        return MV_LC_INTERFACE
    if normalized in {"vir", "virtual"}:
        return MV_VIR_INTERFACE
    if normalized == "gige":
        return MV_GIGE_INTERFACE
    raise GenICamMcpError(f"暂不支持接口设备类型：{interface_type}")


def _frame_grabber_type_name(interface_type: int) -> str:
    if interface_type == MV_GIGE_INTERFACE:
        return "GigE"
    if interface_type == MV_CAMERALINK_INTERFACE:
        return "CameraLink"
    if interface_type == MV_CXP_INTERFACE:
        return "CXP"
    if interface_type == MV_XOF_INTERFACE:
        return "XoF"
    if interface_type == MV_VIR_INTERFACE:
        return "Virtual"
    if interface_type == MV_LC_INTERFACE:
        return "LC"
    return f"Unknown({interface_type})"


def _interface_type_name_from_layer(interface_type: int) -> str:
    """将 MVS 接口层常量转换为稳定的协议名称。"""
    return _frame_grabber_type_name(interface_type)


def _normalize_device_kind(device_kind: str) -> str:
    normalized = device_kind.strip().lower().replace("-", "_")
    aliases = {
        "cam": "camera",
        "fg": "frame_grabber",
        "framegrabber": "frame_grabber",
        "io": "io_board",
        "ioboard": "io_board",
        "light": "light_controller",
        "lightcontroller": "light_controller",
        "vir": "virtual",
    }
    return aliases.get(normalized, normalized or "device")


def _device_kind_from_interface(interface_type: str) -> str:
    normalized = interface_type.strip().lower()
    if normalized in {"lc", "lightcontroller"}:
        return "light_controller"
    if normalized in {"vir", "virtual"}:
        return "virtual"
    if normalized in {"cxp", "coaxpress", "xof", "xoflink", "cameralink", "cl"}:
        return "frame_grabber"
    if normalized == "gige":
        return "interface"
    return "device"


def _uses_interface_handle(device_kind: str) -> bool:
    return _normalize_device_kind(device_kind) in {
        "frame_grabber",
        "light_controller",
        "virtual",
        "interface",
    }


def _default_interface_type(device_kind: str) -> str:
    normalized = _normalize_device_kind(device_kind)
    if normalized == "light_controller":
        return "lc"
    if normalized == "virtual":
        return "vir"
    if normalized in {"frame_grabber", "interface"}:
        return "xof"
    raise GenICamMcpError(f"设备类型 {device_kind} 不是接口型设备，请显式指定 interface_type")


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
        raise GenICamMcpError(f"暂不支持参数：{name}")
    return mapping[name]


def _parameter_node_candidates(name: str) -> list[str]:
    if name == "ExposureTime":
        return ["ExposureTime", "ExposureTimeAbs", "ExposureTimeArea"]
    return [name]


def _validate_memory_range(address: int, length: int) -> None:
    if isinstance(address, bool) or not isinstance(address, int):
        raise GenICamMcpError("address 必须是整数")
    if address < 0 or address > MAX_MEMORY_ADDRESS:
        raise GenICamMcpError(f"address 必须在 0 到 0x{MAX_MEMORY_ADDRESS:X} 之间")
    if isinstance(length, bool) or not isinstance(length, int):
        raise GenICamMcpError("length 必须是整数")
    if length <= 0:
        raise GenICamMcpError("length 必须大于 0")
    if length > MAX_MEMORY_TRANSFER_BYTES:
        raise GenICamMcpError(f"单次内存传输不能超过 {MAX_MEMORY_TRANSFER_BYTES} 字节")
    if address + length - 1 > MAX_MEMORY_ADDRESS:
        raise GenICamMcpError("内存地址范围超出 SDK 支持的有符号 64 位地址空间")


def _parse_hex_data(data_hex: str) -> bytes:
    if not isinstance(data_hex, str):
        raise GenICamMcpError("data_hex 必须是十六进制字符串")
    try:
        raw = bytes.fromhex(data_hex)
    except ValueError as exc:
        raise GenICamMcpError("data_hex 必须包含偶数个十六进制字符，可使用空格分隔字节") from exc
    if not raw:
        raise GenICamMcpError("data_hex 不能为空")
    return raw


# 兼容旧公开名称，新代码应使用 GenICam 命名。
CameraMcpError = GenICamMcpError
MvsCameraBackend = MvsGenICamBackend
