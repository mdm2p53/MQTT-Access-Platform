from __future__ import annotations

import ctypes
import json
import threading
import unittest
from types import SimpleNamespace

from gateway.device.isapi import (
    IsapiJsonTransport,
    IsapiResponseError,
    NET_DVR_FACE_DATA_RECORD,
    NET_DVR_JSON_CONFIG,
    NET_SDK_CONFIG_STATUS_SUCCESS,
)
from gateway.device.native_types import (
    DWORD,
    NET_DVR_JSON_DATA_CFG,
    NET_DVR_XML_CONFIG_INPUT,
    NET_DVR_XML_CONFIG_OUTPUT,
)


class FakeCFunction:
    def __init__(self, callback) -> None:
        self.callback = callback
        self.argtypes = None
        self.restype = None

    def __call__(self, *arguments):
        return self.callback(*arguments)


class FakeSession:
    user_id = 7
    operation_lock = threading.RLock()


class FakeSdk:
    def __init__(self) -> None:
        self.last_error = 0
        self.request_line = b""
        self.request_body = b""
        self.command = 0
        self.remote_input = b""
        self.face_metadata = b""
        self.face_picture = b""
        self.stopped_handle = None
        self.response = {"statusCode": 1, "statusString": "OK"}

        self.NET_DVR_STDXMLConfig = FakeCFunction(self._stdxml)
        self.NET_DVR_StartRemoteConfig = FakeCFunction(self._start)
        self.NET_DVR_SendWithRecvRemoteConfig = FakeCFunction(self._send)
        self.NET_DVR_StopRemoteConfig = FakeCFunction(self._stop)
        self.NET_DVR_GetLastError = lambda: self.last_error

    def _stdxml(self, _user_id, request_pointer, response_pointer):
        request = ctypes.cast(
            request_pointer,
            ctypes.POINTER(NET_DVR_XML_CONFIG_INPUT),
        ).contents
        response = ctypes.cast(
            response_pointer,
            ctypes.POINTER(NET_DVR_XML_CONFIG_OUTPUT),
        ).contents
        self.request_line = ctypes.string_at(
            request.lpRequestUrl,
            int(request.dwRequestUrlLen),
        )
        self.request_body = (
            ctypes.string_at(request.lpInBuffer, int(request.dwInBufferSize))
            if request.lpInBuffer
            else b""
        )
        encoded = json.dumps(self.response).encode("utf-8")
        ctypes.memmove(response.lpOutBuffer, encoded, len(encoded))
        response.dwReturnedXMLSize = len(encoded)
        return 1

    def _start(
        self,
        _user_id,
        command,
        request_pointer,
        request_size,
        _callback,
        _user,
    ):
        self.command = int(command)
        self.request_line = ctypes.string_at(request_pointer, int(request_size))
        return 23

    def _send(
        self,
        _handle,
        input_pointer,
        input_size,
        output_pointer,
        _output_size,
        returned_pointer,
    ):
        if self.command == NET_DVR_FACE_DATA_RECORD:
            data = ctypes.cast(
                input_pointer,
                ctypes.POINTER(NET_DVR_JSON_DATA_CFG),
            ).contents
            self.face_metadata = ctypes.string_at(
                data.lpJsonData,
                int(data.dwJsonDataSize),
            )
            self.face_picture = ctypes.string_at(
                data.lpPicData,
                int(data.dwPicDataSize),
            )
        else:
            self.remote_input = ctypes.string_at(input_pointer, int(input_size))
        encoded = json.dumps(self.response).encode("utf-8")
        ctypes.memmove(output_pointer, encoded, len(encoded))
        ctypes.cast(returned_pointer, ctypes.POINTER(DWORD)).contents.value = len(encoded)
        return NET_SDK_CONFIG_STATUS_SUCCESS

    def _stop(self, handle):
        self.stopped_handle = int(handle)
        return 1


class IsapiTransportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sdk = FakeSdk()
        self.transport = IsapiJsonTransport(
            SimpleNamespace(sdk=self.sdk),
            FakeSession(),
        )

    def test_stdxml_request_encodes_utf8_json(self) -> None:
        result = self.transport.request(
            "PUT",
            "/ISAPI/AccessControl/UserInfoDetail/Delete?format=json",
            {"name": "测试"},
        )
        self.assertEqual(1, result["statusCode"])
        self.assertEqual(
            b"PUT /ISAPI/AccessControl/UserInfoDetail/Delete?format=json",
            self.sdk.request_line,
        )
        self.assertEqual({"name": "测试"}, json.loads(self.sdk.request_body))

    def test_remote_json_closes_handle_and_preserves_body(self) -> None:
        body = {"UserInfo": {"employeeNo": "staff-1", "name": "张三"}}
        result = self.transport.remote_json(
            "POST",
            "/ISAPI/AccessControl/UserInfo/Record?format=json",
            body,
        )
        self.assertEqual(1, result["statusCode"])
        self.assertEqual(NET_DVR_JSON_CONFIG, self.sdk.command)
        self.assertEqual(body, json.loads(self.sdk.remote_input))
        self.assertEqual(23, self.sdk.stopped_handle)

    def test_face_upload_uses_flat_metadata_and_binary_picture(self) -> None:
        picture = b"\xff\xd8jpeg\xff\xd9"
        self.transport.upload_face("staff-1", picture)
        metadata = json.loads(self.sdk.face_metadata)
        self.assertEqual(
            {
                "faceLibType": "blackFD",
                "FDID": "1",
                "FPID": "staff-1",
            },
            metadata,
        )
        self.assertEqual(picture, self.sdk.face_picture)

    def test_business_failure_is_not_reported_as_success(self) -> None:
        self.sdk.response = {
            "statusCode": 4,
            "statusString": "Invalid Operation",
        }
        with self.assertRaises(IsapiResponseError):
            self.transport.remote_json(
                "POST",
                "/ISAPI/AccessControl/UserInfo/Record?format=json",
                {"UserInfo": {"employeeNo": "staff-1"}},
            )
        self.assertEqual(23, self.sdk.stopped_handle)


if __name__ == "__main__":
    unittest.main()
