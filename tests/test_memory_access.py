from __future__ import annotations

import ctypes
import tempfile
import unittest
from pathlib import Path

from camera_mcp.backends.mvs_camera import CameraMcpError, MvsCameraBackend
from MvErrorDefine_const import MV_OK


class _FakeMemoryCamera:
    def __init__(self) -> None:
        self.memory = bytearray(range(256))
        self.invalidated = False
        self.invalidate_return = MV_OK

    def MV_CC_ReadMemory(self, buffer: object, address: int, length: int) -> int:
        ctypes.memmove(buffer, bytes(self.memory[address : address + length]), length)
        return MV_OK

    def MV_CC_WriteMemory(self, buffer: object, address: int, length: int) -> int:
        self.memory[address : address + length] = ctypes.string_at(buffer, length)
        return MV_OK

    def MV_CC_InvalidateNodes(self) -> int:
        self.invalidated = True
        return self.invalidate_return


class MemoryAccessTest(unittest.TestCase):
    def _backend(self, temp_dir: str) -> tuple[MvsCameraBackend, _FakeMemoryCamera]:
        backend = MvsCameraBackend(capture_dir=Path(temp_dir), register_atexit=False)
        camera = _FakeMemoryCamera()
        backend._device = camera  # type: ignore[assignment]
        backend._device_kind = "camera"
        backend._opened = True
        return backend, camera

    def test_read_memory_returns_hex_data(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend, _ = self._backend(temp_dir)
            result = backend.read_memory(16, 4)

        self.assertEqual(result.address, 16)
        self.assertEqual(result.length, 4)
        self.assertEqual(result.data_hex, "10111213")

    def test_write_memory_accepts_spaced_hex_and_invalidates_cache(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend, camera = self._backend(temp_dir)
            result = backend.write_memory(32, "AA bb 0c")

        self.assertEqual(camera.memory[32:35], b"\xaa\xbb\x0c")
        self.assertEqual(result.length, 3)
        self.assertTrue(result.cache_invalidated)
        self.assertTrue(camera.invalidated)

    def test_cache_invalidation_failure_does_not_hide_successful_write(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend, camera = self._backend(temp_dir)
            camera.invalidate_return = 1
            result = backend.write_memory(48, "fe")

        self.assertEqual(camera.memory[48], 0xFE)
        self.assertFalse(result.cache_invalidated)
        self.assertIn("清除GenICam节点缓存失败", result.cache_invalidation_error or "")

    def test_memory_arguments_are_validated(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            backend, _ = self._backend(temp_dir)
            with self.assertRaisesRegex(CameraMcpError, "length 必须大于 0"):
                backend.read_memory(0, 0)
            with self.assertRaisesRegex(CameraMcpError, "data_hex"):
                backend.write_memory(0, "xyz")
            with self.assertRaisesRegex(CameraMcpError, "address"):
                backend.read_memory(-1, 1)


if __name__ == "__main__":
    unittest.main()
