"""通过已登录 HCNetSDK 会话安全透传 ISAPI JSON 请求。"""

from __future__ import annotations

import ctypes
import json
import logging
import time
from typing import Any, Mapping

from gateway.device.native_types import (
    BOOL,
    DWORD,
    LONG,
    NET_DVR_JSON_DATA_CFG,
    NET_DVR_XML_CONFIG_INPUT,
    NET_DVR_XML_CONFIG_OUTPUT,
)
from gateway.device.sdk_loader import HikvisionSdkError, HikvisionSdkLoader
from gateway.device.session import HikvisionDeviceSession


LOGGER = logging.getLogger(__name__)

NET_DVR_JSON_CONFIG = 2550
NET_DVR_FACE_DATA_RECORD = 2551
NET_SDK_CONFIG_STATUS_SUCCESS = 1000
NET_SDK_CONFIG_STATUS_NEED_WAIT = 1001
NET_SDK_CONFIG_STATUS_FINISH = 1002
NET_SDK_CONFIG_STATUS_FAILED = 1003
NET_SDK_CONFIG_STATUS_EXCEPTION = 1004

DEFAULT_OUTPUT_BYTES = 512 * 1024
MAX_OUTPUT_BYTES = 2 * 1024 * 1024
REMOTE_CONFIG_TIMEOUT_SECONDS = 15.0


class IsapiResponseError(RuntimeError):
    """设备收到 ISAPI 请求，但业务状态不是成功。"""

    def __init__(
        self,
        operation: str,
        status_code: object = None,
        status_text: str = "",
    ) -> None:
        detail = status_text.strip() or "设备拒绝了请求"
        if status_code not in (None, ""):
            detail = f"{detail}（statusCode={status_code}）"
        super().__init__(f"{operation}失败：{detail}")
        self.operation = operation
        self.status_code = status_code
        self.status_text = status_text


class IsapiJsonTransport:
    """封装同步和长连接两种透传方式；不解释人员业务字段。"""

    def __init__(
        self,
        loader: HikvisionSdkLoader,
        session: HikvisionDeviceSession,
    ) -> None:
        self._loader = loader
        self._session = session
        self._configure_signatures()

    def request(
        self,
        method: str,
        path: str,
        body: Mapping[str, Any] | None = None,
        *,
        timeout_ms: int = 10_000,
        output_bytes: int = DEFAULT_OUTPUT_BYTES,
    ) -> dict[str, Any]:
        """使用 NET_DVR_STDXMLConfig 执行一次普通 JSON ISAPI 请求。"""

        request_line = self._request_line(method, path)
        body_bytes = self._json_bytes(body) if body is not None else b""
        if not 1024 <= output_bytes <= MAX_OUTPUT_BYTES:
            raise ValueError("ISAPI 输出缓冲区必须在 1 KiB 到 2 MiB 之间")
        if not 1000 <= timeout_ms <= 60_000:
            raise ValueError("ISAPI 超时必须在 1 到 60 秒之间")

        request_buffer = ctypes.create_string_buffer(request_line)
        body_buffer = ctypes.create_string_buffer(body_bytes) if body_bytes else None
        output_buffer = ctypes.create_string_buffer(output_bytes)
        status_buffer = ctypes.create_string_buffer(4096)

        request = NET_DVR_XML_CONFIG_INPUT()
        request.dwSize = ctypes.sizeof(request)
        request.lpRequestUrl = ctypes.cast(request_buffer, ctypes.c_void_p)
        request.dwRequestUrlLen = len(request_line)
        request.lpInBuffer = (
            ctypes.cast(body_buffer, ctypes.c_void_p) if body_buffer else None
        )
        request.dwInBufferSize = len(body_bytes)
        request.dwRecvTimeOut = timeout_ms
        request.dwSendTimeOut = timeout_ms

        response = NET_DVR_XML_CONFIG_OUTPUT()
        response.dwSize = ctypes.sizeof(response)
        response.lpOutBuffer = ctypes.cast(output_buffer, ctypes.c_void_p)
        response.dwOutBufferSize = output_bytes
        response.lpStatusBuffer = ctypes.cast(status_buffer, ctypes.c_void_p)
        response.dwStatusSize = ctypes.sizeof(status_buffer)

        sdk = self._loader.sdk
        with self._session.operation_lock:
            succeeded = sdk.NET_DVR_STDXMLConfig(
                self._session.user_id,
                ctypes.byref(request),
                ctypes.byref(response),
            )
            if not succeeded:
                raise HikvisionSdkError(
                    f"NET_DVR_STDXMLConfig({method.upper()} {path})",
                    int(sdk.NET_DVR_GetLastError()),
                )

        output_text = self._buffer_text(
            output_buffer,
            int(response.dwReturnedXMLSize),
        )
        status_text = self._buffer_text(status_buffer, 0)
        payload = self._decode_json(output_text or status_text, request_line.decode("ascii"))
        self._ensure_success(payload, request_line.decode("ascii"))
        return payload

    def remote_json(
        self,
        method: str,
        path: str,
        body: Mapping[str, Any],
        *,
        output_bytes: int = DEFAULT_OUTPUT_BYTES,
    ) -> dict[str, Any]:
        """通过 NET_DVR_JSON_CONFIG 发送一个人员或卡片 JSON 报文。"""

        body_bytes = self._json_bytes(body)
        body_buffer = ctypes.create_string_buffer(body_bytes)
        return self._remote_exchange(
            method,
            path,
            NET_DVR_JSON_CONFIG,
            ctypes.cast(body_buffer, ctypes.c_void_p),
            len(body_bytes),
            output_bytes,
        )

    def upload_face(
        self,
        employee_no: str,
        jpeg_bytes: bytes,
    ) -> dict[str, Any]:
        """用二进制缓冲区下发人脸，图片不会转成 Base64 或经过 MQTT。"""

        metadata_bytes = self._json_bytes(
            {
                # 该接口要求根对象直接携带三个字段，不能再套一层
                # FaceDataRecord，否则设备会返回参数错误。
                "faceLibType": "blackFD",
                "FDID": "1",
                "FPID": employee_no,
            }
        )
        metadata_buffer = ctypes.create_string_buffer(metadata_bytes)
        picture_buffer = ctypes.create_string_buffer(jpeg_bytes)
        data = NET_DVR_JSON_DATA_CFG()
        data.dwSize = ctypes.sizeof(data)
        data.lpJsonData = ctypes.cast(metadata_buffer, ctypes.c_void_p)
        data.dwJsonDataSize = len(metadata_bytes)
        data.lpPicData = ctypes.cast(picture_buffer, ctypes.c_void_p)
        data.dwPicDataSize = len(jpeg_bytes)
        return self._remote_exchange(
            "PUT",
            "/ISAPI/Intelligent/FDLib/FDSetUp?format=json",
            NET_DVR_FACE_DATA_RECORD,
            ctypes.cast(ctypes.byref(data), ctypes.c_void_p),
            ctypes.sizeof(data),
            64 * 1024,
        )

    def _remote_exchange(
        self,
        method: str,
        path: str,
        command: int,
        input_pointer: ctypes.c_void_p,
        input_size: int,
        output_bytes: int,
    ) -> dict[str, Any]:
        if not 1024 <= output_bytes <= MAX_OUTPUT_BYTES:
            raise ValueError("远程配置输出缓冲区必须在 1 KiB 到 2 MiB 之间")
        request_line = self._request_line(method, path)
        request_buffer = ctypes.create_string_buffer(request_line)
        output_buffer = ctypes.create_string_buffer(output_bytes)
        returned = DWORD(0)
        operation = request_line.decode("ascii")
        sdk = self._loader.sdk

        with self._session.operation_lock:
            handle = int(
                sdk.NET_DVR_StartRemoteConfig(
                    self._session.user_id,
                    command,
                    ctypes.cast(request_buffer, ctypes.c_void_p),
                    len(request_line),
                    None,
                    None,
                )
            )
            if handle < 0:
                raise HikvisionSdkError(
                    f"NET_DVR_StartRemoteConfig({operation})",
                    int(sdk.NET_DVR_GetLastError()),
                )

            try:
                deadline = time.monotonic() + REMOTE_CONFIG_TIMEOUT_SECONDS
                while time.monotonic() < deadline:
                    ctypes.memset(output_buffer, 0, output_bytes)
                    returned.value = 0
                    state = int(
                        sdk.NET_DVR_SendWithRecvRemoteConfig(
                            handle,
                            input_pointer,
                            input_size,
                            ctypes.cast(output_buffer, ctypes.c_void_p),
                            output_bytes,
                            ctypes.byref(returned),
                        )
                    )
                    if state < 0:
                        raise HikvisionSdkError(
                            f"NET_DVR_SendWithRecvRemoteConfig({operation})",
                            int(sdk.NET_DVR_GetLastError()),
                        )
                    if state == NET_SDK_CONFIG_STATUS_NEED_WAIT:
                        time.sleep(0.01)
                        continue

                    text = self._buffer_text(output_buffer, int(returned.value))
                    payload = self._decode_json(text, operation)
                    if state == NET_SDK_CONFIG_STATUS_SUCCESS:
                        self._ensure_success(payload, operation)
                        return payload
                    if state == NET_SDK_CONFIG_STATUS_FINISH:
                        return payload
                    if state in (
                        NET_SDK_CONFIG_STATUS_FAILED,
                        NET_SDK_CONFIG_STATUS_EXCEPTION,
                    ):
                        status_code, status_text = self._status_fields(payload)
                        raise IsapiResponseError(
                            operation,
                            status_code or state,
                            status_text or "设备远程配置失败",
                        )
                    raise IsapiResponseError(
                        operation,
                        state,
                        "设备返回未知远程配置状态",
                    )
                raise TimeoutError(f"{operation}等待设备响应超时")
            finally:
                if not sdk.NET_DVR_StopRemoteConfig(handle):
                    LOGGER.warning(
                        "关闭ISAPI远程配置句柄失败，operation=%s，error=%s",
                        operation,
                        int(sdk.NET_DVR_GetLastError()),
                    )

    def _configure_signatures(self) -> None:
        sdk = self._loader.sdk
        sdk.NET_DVR_STDXMLConfig.argtypes = [
            LONG,
            ctypes.POINTER(NET_DVR_XML_CONFIG_INPUT),
            ctypes.POINTER(NET_DVR_XML_CONFIG_OUTPUT),
        ]
        sdk.NET_DVR_STDXMLConfig.restype = BOOL
        sdk.NET_DVR_StartRemoteConfig.argtypes = [
            LONG,
            DWORD,
            ctypes.c_void_p,
            DWORD,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        sdk.NET_DVR_StartRemoteConfig.restype = LONG
        sdk.NET_DVR_SendWithRecvRemoteConfig.argtypes = [
            LONG,
            ctypes.c_void_p,
            DWORD,
            ctypes.c_void_p,
            DWORD,
            ctypes.POINTER(DWORD),
        ]
        sdk.NET_DVR_SendWithRecvRemoteConfig.restype = LONG
        sdk.NET_DVR_StopRemoteConfig.argtypes = [LONG]
        sdk.NET_DVR_StopRemoteConfig.restype = BOOL

    @staticmethod
    def _request_line(method: str, path: str) -> bytes:
        normalized_method = method.strip().upper()
        if normalized_method not in {"GET", "POST", "PUT", "DELETE"}:
            raise ValueError("ISAPI 方法只允许 GET、POST、PUT 或 DELETE")
        if not path.startswith("/ISAPI/") or "\r" in path or "\n" in path:
            raise ValueError("ISAPI 路径格式不正确")
        try:
            return f"{normalized_method} {path}".encode("ascii")
        except UnicodeEncodeError as exception:
            raise ValueError("ISAPI 路径必须是 ASCII") from exception

    @staticmethod
    def _json_bytes(body: Mapping[str, Any]) -> bytes:
        return json.dumps(
            body,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")

    @staticmethod
    def _buffer_text(buffer: ctypes.Array, returned_size: int) -> str:
        maximum = ctypes.sizeof(buffer)
        if 0 < returned_size <= maximum:
            raw = bytes(buffer.raw[:returned_size])
        else:
            raw = bytes(buffer.raw).split(b"\x00", 1)[0]
        return raw.rstrip(b"\x00\r\n ").decode("utf-8", errors="replace")

    @staticmethod
    def _decode_json(text: str, operation: str) -> dict[str, Any]:
        if not text.strip():
            return {}
        try:
            decoded = json.loads(text)
        except json.JSONDecodeError as exception:
            raise IsapiResponseError(operation, None, "设备返回的不是有效 JSON") from exception
        if not isinstance(decoded, dict):
            raise IsapiResponseError(operation, None, "设备返回的 JSON 不是对象")
        return decoded

    @classmethod
    def _ensure_success(cls, payload: Mapping[str, Any], operation: str) -> None:
        status_code, status_text = cls._status_fields(payload)
        if status_code in (None, "", 1, "1", 200, "200"):
            return
        raise IsapiResponseError(operation, status_code, status_text)

    @staticmethod
    def _status_fields(payload: Mapping[str, Any]) -> tuple[object, str]:
        candidate: Mapping[str, Any] = payload
        nested = payload.get("ResponseStatus")
        if isinstance(nested, Mapping):
            candidate = nested
        code = candidate.get("statusCode")
        text = str(
            candidate.get("subStatusCode")
            or candidate.get("statusString")
            or candidate.get("responseStatusStrg")
            or ""
        )
        return code, text
