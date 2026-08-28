"""使用登录句柄执行一次主动 JPEG 抓拍，不写入磁盘。"""

from __future__ import annotations

import ctypes
import logging

from gateway.device.native_types import (
    BOOL,
    DWORD,
    LONG,
    NET_DVR_JPEGPARA,
)
from gateway.device.sdk_loader import HikvisionSdkError, HikvisionSdkLoader
from gateway.device.session import HikvisionDeviceSession


LOGGER = logging.getLogger(__name__)
NET_DVR_NOENOUGH_BUF = 43
CAPTURE_BUFFER_SIZES = (512 * 1024, 2 * 1024 * 1024, 8 * 1024 * 1024)


class CaptureController:
    """封装同步抓拍；调用者必须放在后台线程中执行。"""

    def __init__(
        self,
        loader: HikvisionSdkLoader,
        session: HikvisionDeviceSession,
    ) -> None:
        self._loader = loader
        self._session = session
        sdk = loader.sdk
        sdk.NET_DVR_CaptureJPEGPicture_NEW.argtypes = [
            LONG,
            LONG,
            ctypes.POINTER(NET_DVR_JPEGPARA),
            ctypes.c_void_p,
            DWORD,
            ctypes.POINTER(DWORD),
        ]
        sdk.NET_DVR_CaptureJPEGPicture_NEW.restype = BOOL

    @property
    def default_channel(self) -> int:
        return self._session.capture_channel

    def capture(self, channel: int | None = None) -> bytes:
        requested_channel = channel or self.default_channel
        if requested_channel <= 0 or requested_channel > 256:
            raise ValueError("抓拍通道必须在 1 到 256 之间")

        parameters = NET_DVR_JPEGPARA()
        parameters.wPicSize = 0xFF
        parameters.wPicQuality = 0
        sdk = self._loader.sdk

        with self._session.operation_lock:
            for buffer_size in CAPTURE_BUFFER_SIZES:
                buffer = ctypes.create_string_buffer(buffer_size)
                returned = DWORD(0)
                succeeded = sdk.NET_DVR_CaptureJPEGPicture_NEW(
                    self._session.user_id,
                    requested_channel,
                    ctypes.byref(parameters),
                    ctypes.cast(buffer, ctypes.c_void_p),
                    buffer_size,
                    ctypes.byref(returned),
                )
                if succeeded:
                    size = int(returned.value)
                    if size <= 0 or size > buffer_size:
                        raise RuntimeError("设备抓拍成功，但返回的 JPEG 大小无效")
                    image = bytes(buffer.raw[:size])
                    if not image.startswith(b"\xff\xd8"):
                        raise RuntimeError("设备返回的数据不是有效的 JPEG 文件头")
                    LOGGER.info(
                        "设备主动抓拍成功，channel=%s，bytes=%s",
                        requested_channel,
                        size,
                    )
                    return image

                error_code = int(sdk.NET_DVR_GetLastError())
                if error_code != NET_DVR_NOENOUGH_BUF:
                    raise HikvisionSdkError(
                        "NET_DVR_CaptureJPEGPicture_NEW",
                        error_code,
                    )

        raise HikvisionSdkError(
            "NET_DVR_CaptureJPEGPicture_NEW(buffer<=8MiB)",
            NET_DVR_NOENOUGH_BUF,
        )
