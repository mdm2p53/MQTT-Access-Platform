from __future__ import annotations

import ctypes
import threading
import unittest
from types import SimpleNamespace

from gateway.device.capture import CaptureController
from gateway.device.native_types import DWORD, NET_DVR_ACS_WORK_STATUS_V50
from gateway.device.status import AccessStatusReader
from gateway.domain import DeviceIdentity


class FakeCFunction:
    def __init__(self, callback) -> None:
        self.callback = callback
        self.argtypes = None
        self.restype = None

    def __call__(self, *arguments):
        return self.callback(*arguments)


class FakeSession:
    def __init__(self) -> None:
        self.user_id = 7
        self.capture_channel = 1
        self.operation_lock = threading.RLock()
        self.identity = DeviceIdentity(
            serial_number="TEST-SERIAL",
            model="DS-K1T671M",
            ip="192.0.2.10",
            device_key="0123456789abcdef",
        )


class DeviceOperationTests(unittest.TestCase):
    def test_capture_retries_when_sdk_buffer_is_too_small(self) -> None:
        jpeg = b"\xff\xd8test-jpeg\xff\xd9"
        calls: list[int] = []
        sdk = SimpleNamespace()
        sdk.last_error = 0

        def capture(_user_id, _channel, _parameters, buffer, size, returned):
            calls.append(int(size))
            if len(calls) == 1:
                sdk.last_error = 43
                return 0
            ctypes.memmove(buffer, jpeg, len(jpeg))
            ctypes.cast(returned, ctypes.POINTER(DWORD)).contents.value = len(jpeg)
            return 1

        sdk.NET_DVR_CaptureJPEGPicture_NEW = FakeCFunction(capture)
        sdk.NET_DVR_GetLastError = lambda: sdk.last_error
        controller = CaptureController(SimpleNamespace(sdk=sdk), FakeSession())
        self.assertEqual(jpeg, controller.capture())
        self.assertEqual([512 * 1024, 2 * 1024 * 1024], calls)

    def test_access_status_reader_maps_raw_codes(self) -> None:
        sdk = SimpleNamespace()

        def get_config(_user_id, command, channel, output, size, returned):
            self.assertEqual(2180, int(command))
            self.assertEqual(-1, int(channel))
            self.assertEqual(ctypes.sizeof(NET_DVR_ACS_WORK_STATUS_V50), int(size))
            raw = ctypes.cast(
                output,
                ctypes.POINTER(NET_DVR_ACS_WORK_STATUS_V50),
            ).contents
            raw.byDoorLockStatus[0] = 1
            raw.byDoorStatus[0] = 4
            raw.byMagneticStatus[0] = 0
            raw.byCaseStatus[0] = 1
            raw.byHostAntiDismantleStatus = 0
            raw.byPowerSupplyStatus = 1
            raw.byBatteryLowVoltage = 0
            ctypes.cast(returned, ctypes.POINTER(DWORD)).contents.value = int(size)
            return 1

        sdk.NET_DVR_GetDVRConfig = FakeCFunction(get_config)
        sdk.NET_DVR_GetLastError = lambda: 0
        reader = AccessStatusReader(SimpleNamespace(sdk=sdk), FakeSession())
        status = reader.query()
        self.assertEqual("正常开", status.lock_text)
        self.assertEqual("普通受控", status.door_mode_text)
        self.assertEqual("正常关", status.magnetic_text)
        self.assertEqual("交流电", status.power_supply_text)


if __name__ == "__main__":
    unittest.main()
