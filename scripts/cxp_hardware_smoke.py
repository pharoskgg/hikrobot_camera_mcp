from __future__ import annotations

import argparse
from pathlib import Path

from camera_mcp.service import CameraApplicationService


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="CXP 相机真机冒烟测试")
    parser.add_argument("--index", type=int, default=0, help="相机索引")
    parser.add_argument("--serial", help="相机序列号；指定后优先于索引")
    parser.add_argument("--format", choices=("jpg", "bmp"), default="jpg", help="保存格式")
    parser.add_argument("--timeout-ms", type=int, default=5000, help="单帧采集超时")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    root_dir = Path(__file__).resolve().parents[1]
    service = CameraApplicationService(root_dir=root_dir)
    session_id = "cxp"

    try:
        frame_grabbers = service.list_frame_grabbers(interface_type="cxp")
        print("CXP 采集卡：", [item.model_dump() for item in frame_grabbers])
        if not frame_grabbers:
            raise RuntimeError("未枚举到 CXP 采集卡")

        cameras = service.list_cameras(backend="cxp", session_id=session_id)
        print("CXP 相机：", [item.model_dump() for item in cameras])
        if not cameras:
            raise RuntimeError("未枚举到 CXP 相机")

        status = service.open_camera(
            index=args.index,
            serial=args.serial,
            session_id=session_id,
            backend="cxp",
        )
        print("打开相机：", status.model_dump())
        print("开始采集：", service.start_grabbing(session_id=session_id).model_dump())

        capture = service.capture_image(
            image_format=args.format,
            timeout_ms=args.timeout_ms,
            session_id=session_id,
        )
        print("采集结果：", capture.model_dump())

        for name in ("ExposureTime", "Gain", "Width", "Height", "PixelFormat"):
            try:
                print("相机参数：", service.get_parameter(name, session_id=session_id).model_dump())
            except Exception as exc:
                print(f"参数 {name} 不可读：{exc}")

        print("停止采集：", service.stop_grabbing(session_id=session_id).model_dump())
        for name in ("ExposureTime", "Gain"):
            try:
                current = service.get_parameter(name, session_id=session_id)
                updated = service.set_parameter(name, current.value, session_id=session_id)
                print("同值写回参数：", updated.model_dump())
            except Exception as exc:
                print(f"参数 {name} 不可写：{exc}")
    finally:
        print("关闭相机：", service.close_camera(session_id=session_id).model_dump())
        service.shutdown()


if __name__ == "__main__":
    main()
