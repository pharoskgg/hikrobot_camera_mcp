from __future__ import annotations

from camera_mcp.hikrobot_camera import HikrobotCameraManager


def main() -> None:
    manager = HikrobotCameraManager()
    try:
        print("open", manager.open_camera(ip="10.22.114.138").model_dump())
        print("start", manager.start_grabbing().model_dump())
        capture = manager.capture_image("jpg", 2000)
        print("capture", capture.model_dump())

        for name in ["ExposureTime", "Gain", "Width", "Height", "PixelFormat"]:
            try:
                print("param", manager.get_parameter(name).model_dump())
            except Exception as exc:
                print("param_error", name, str(exc))

        exposure = manager.get_parameter("ExposureTime")
        print("set_exp_same", manager.set_parameter("ExposureTime", exposure.value).model_dump())
        gain = manager.get_parameter("Gain")
        print("set_gain_same", manager.set_parameter("Gain", gain.value).model_dump())
        print("stop", manager.stop_grabbing().model_dump())
    finally:
        print("close", manager.close_camera().model_dump())
        manager.shutdown()


if __name__ == "__main__":
    main()
