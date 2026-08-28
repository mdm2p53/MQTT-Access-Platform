from __future__ import annotations

import ctypes
import threading
import unittest
from types import SimpleNamespace

from gateway.device.native_types import NET_DVR_PREVIEWINFO
from gateway.device.preview import PreviewController


class FakeCFunction:
    def __init__(self, callback) -> None:
        self.callback = callback
        self.argtypes = None
        self.restype = None

    def __call__(self, *arguments):
        return self.callback(*arguments)


class FakeSession:
    user_id = 7
    capture_channel = 1
    operation_lock = threading.RLock()


class PreviewTests(unittest.TestCase):
    def test_preview_passes_hwnd_channel_and_stream_then_stops(self) -> None:
        captured = {}
        sdk = SimpleNamespace()

        def start(_user_id, parameters, _callback, _user):
            info = ctypes.cast(
                parameters,
                ctypes.POINTER(NET_DVR_PREVIEWINFO),
            ).contents
            captured["channel"] = int(info.lChannel)
            captured["stream"] = int(info.dwStreamType)
            captured["hwnd"] = int(info.hPlayWnd)
            captured["blocked"] = int(info.bBlocked)
            return 19

        def stop(handle):
            captured["stopped"] = int(handle)
            return 1

        sdk.NET_DVR_RealPlay_V40 = FakeCFunction(start)
        sdk.NET_DVR_StopRealPlay = FakeCFunction(stop)
        sdk.NET_DVR_GetLastError = lambda: 0
        controller = PreviewController(SimpleNamespace(sdk=sdk), FakeSession())

        self.assertEqual(19, controller.start(12345, channel=2, stream_type=1))
        self.assertTrue(controller.running)
        self.assertEqual(
            {"channel": 2, "stream": 1, "hwnd": 12345, "blocked": 0},
            {key: captured[key] for key in ("channel", "stream", "hwnd", "blocked")},
        )
        with self.assertRaises(RuntimeError):
            controller.start(12345, channel=2, stream_type=1)
        controller.stop()
        self.assertFalse(controller.running)
        self.assertEqual(19, captured["stopped"])

    def test_preview_validates_window_channel_and_stream(self) -> None:
        sdk = SimpleNamespace(
            NET_DVR_RealPlay_V40=FakeCFunction(lambda *_args: 1),
            NET_DVR_StopRealPlay=FakeCFunction(lambda *_args: 1),
            NET_DVR_GetLastError=lambda: 0,
        )
        controller = PreviewController(SimpleNamespace(sdk=sdk), FakeSession())
        for window, channel, stream in ((0, 1, 1), (1, 0, 1), (1, 1, 3)):
            with self.subTest(window=window, channel=channel, stream=stream):
                with self.assertRaises(ValueError):
                    controller.start(window, channel, stream)


if __name__ == "__main__":
    unittest.main()
