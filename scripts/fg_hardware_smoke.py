"""XoF 采集卡与相机真机冒烟测试。

覆盖两段独立会话：
1. 采集卡会话（fg）：枚举设备 → open_device → 节点/XML/内存 → 枚举挂载设备 → 相机能力守卫 → close_device
2. 相机会话（xofcam）：枚举设备 → open_device → 节点/参数/取流/采图 → close_device

用法：conda run -n ai python scripts\\fg_hardware_smoke.py [--target fg|camera|all]
"""

from __future__ import annotations

import argparse
from pathlib import Path

from camera_mcp.service import GenICamApplicationService

FG_SESSION = "fg"
CAMERA_SESSION = "xofcam"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="XoF 采集卡与相机真机冒烟测试")
    parser.add_argument("--target", choices=("fg", "camera", "all"), default="all", help="测试目标")
    parser.add_argument("--index", type=int, default=0, help="采集卡/相机索引")
    parser.add_argument("--interface-id", help="采集卡接口 ID；指定后优先于索引")
    parser.add_argument("--serial", help="相机序列号；指定后优先于索引")
    parser.add_argument("--format", choices=("jpg", "bmp"), default="jpg", help="相机保存格式")
    parser.add_argument("--timeout-ms", type=int, default=5000, help="单帧采集超时")
    return parser.parse_args()


def test_frame_grabber(service: GenICamApplicationService, args: argparse.Namespace) -> None:
    print("=" * 60)
    print("采集卡段（XoF frame grabber）")
    print("=" * 60)

    frame_grabbers = service.list_devices(device_kind="frame_grabber", interface_type="xof")
    print("枚举采集卡：", [item.model_dump() for item in frame_grabbers])
    if not frame_grabbers:
        raise RuntimeError("未枚举到 XoF 采集卡")

    status = service.open_device(
        device_kind="frame_grabber",
        interface_type="xof",
        index=args.index,
        interface_id=args.interface_id,
        session_id=FG_SESSION,
    )
    print("打开采集卡：", status.model_dump())
    if status.device_kind != "frame_grabber":
        raise RuntimeError(f"设备类型异常：{status.device_kind}")

    for name in ("DeviceModelName", "DeviceVendorName", "DeviceSerialNumber"):
        try:
            print(f"采集卡节点 {name}：", service.get_node(name, session_id=FG_SESSION).model_dump())
        except Exception as exc:
            print(f"采集卡节点 {name} 不可读：{exc}")

    features = service.list_genicam_features(session_id=FG_SESSION, limit=100)
    print(f"采集卡 GenICam 能力节点数：{len(features)}")
    if features:
        print("前 5 个能力节点：", [item.model_dump() for item in features[:5]])

    export = service.export_genicam_xml(session_id=FG_SESSION)
    print("导出采集卡 GenICam XML：", export.model_dump())

    cameras = service.list_attached_devices(device_kind="camera", session_id=FG_SESSION)
    print("采集卡挂载相机：", [item.model_dump() for item in cameras])

    try:
        service.start_grabbing(session_id=FG_SESSION)
        raise RuntimeError("采集卡会话不应允许取流")
    except Exception as exc:
        print("采集卡取流被守卫拦截（预期）：", exc)

    print("关闭采集卡：", service.close_device(session_id=FG_SESSION).model_dump())


def test_camera(service: GenICamApplicationService, args: argparse.Namespace) -> None:
    print("=" * 60)
    print("相机会话（XoF camera）")
    print("=" * 60)

    cameras = service.list_devices(device_kind="camera", backend="xof")
    print("枚举相机：", [item.model_dump() for item in cameras])
    if not cameras:
        raise RuntimeError("未枚举到 XoF 相机")

    status = service.open_device(
        device_kind="camera",
        index=args.index,
        serial=args.serial,
        session_id=CAMERA_SESSION,
        backend="xof",
    )
    print("打开相机：", status.model_dump())
    if status.device_kind != "camera":
        raise RuntimeError(f"设备类型异常：{status.device_kind}")

    for name in ("DeviceModelName", "DeviceVendorName", "DeviceSerialNumber"):
        try:
            print(f"相机节点 {name}：", service.get_node(name, session_id=CAMERA_SESSION).model_dump())
        except Exception as exc:
            print(f"相机节点 {name} 不可读：{exc}")

    features = service.list_genicam_features(session_id=CAMERA_SESSION, limit=100)
    print(f"相机 GenICam 能力节点数：{len(features)}")
    if features:
        print("前 5 个能力节点：", [item.model_dump() for item in features[:5]])

    export = service.export_genicam_xml(session_id=CAMERA_SESSION)
    print("导出相机 GenICam XML：", export.model_dump())

    exposure = service.get_node("ExposureTime", session_id=CAMERA_SESSION)
    original_exposure = float(exposure.value)
    step = float(exposure.increment or 1)
    if exposure.max is not None and original_exposure + step <= float(exposure.max):
        temporary_exposure = original_exposure + step
    elif exposure.min is not None and original_exposure - step >= float(exposure.min):
        temporary_exposure = original_exposure - step
    else:
        raise RuntimeError("ExposureTime 没有可用于写入验证的临时值")

    try:
        written = service.set_node("ExposureTime", temporary_exposure, session_id=CAMERA_SESSION)
        read_back = service.get_node("ExposureTime", session_id=CAMERA_SESSION)
        print("写入并回读 ExposureTime：", {"written": written.value, "read_back": read_back.value})
    finally:
        restored = service.set_node("ExposureTime", original_exposure, session_id=CAMERA_SESSION)
        print("恢复 ExposureTime：", restored.value)

    print("开始采集：", service.start_grabbing(session_id=CAMERA_SESSION).model_dump())
    capture = service.capture_image(
        image_format=args.format,
        timeout_ms=args.timeout_ms,
        session_id=CAMERA_SESSION,
    )
    print("采集结果：", capture.model_dump())

    for name in ("ExposureTime", "Gain", "Width", "Height", "PixelFormat"):
        try:
            print("相机参数：", service.get_parameter(name, session_id=CAMERA_SESSION).model_dump())
        except Exception as exc:
            print(f"参数 {name} 不可读：{exc}")

    print("停止采集：", service.stop_grabbing(session_id=CAMERA_SESSION).model_dump())
    print("关闭相机：", service.close_device(session_id=CAMERA_SESSION).model_dump())


def main() -> None:
    args = parse_args()
    root_dir = Path(__file__).resolve().parents[1]
    service = GenICamApplicationService(root_dir=root_dir)
    try:
        if args.target in {"fg", "all"}:
            test_frame_grabber(service, args)
        if args.target in {"camera", "all"}:
            test_camera(service, args)
    finally:
        service.shutdown()


if __name__ == "__main__":
    main()
