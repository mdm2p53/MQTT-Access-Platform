"""把设备实时码流直接渲染到 Windows 窗口句柄。"""

from __future__ import annotations

import ctypes
import logging
import threading

from gateway.device.native_types import (
    BOOL,
    LONG,
    NET_DVR_PREVIEWINFO,
)
from gateway.device.sdk_loader import HikvisionSdkError, HikvisionSdkLoader
from gateway.device.session import HikvisionDeviceSession


LOGGER = logging.getLogger(__name__)


class PreviewController:
    """管理一条本地预览句柄；不解码、不录像，也不接触 Tkinter 对象。"""

    def __init__(
        self,
        loader: HikvisionSdkLoader,
        session: HikvisionDeviceSession,
    ) -> None:
        self._loader = loader
        self._session = session
        self._preview_handle = -1
        self._channel = 0
        self._stream_type = 0
        self._lock = threading.RLock()
        self._configure_signatures()

    @property
    def running(self) -> bool:
        with self._lock:
            return self._preview_handle >= 0

    @property
    def channel(self) -> int:
        with self._lock:
            return self._channel

    @property
    def stream_type(self) -> int:
        with self._lock:
            return self._stream_type

    def start(
        self,
        window_handle: int,
        channel: int | None = None,
        stream_type: int = 1,
    ) -> int:
        requested_channel = (
            self._session.capture_channel if channel is None else channel
        )
        if window_handle <= 0:
            raise ValueError("实时预览窗口句柄无效")
        if not 1 <= requested_channel <= 256:
            raise ValueError("预览通道必须在1到256之间")
        if stream_type not in (0, 1):
            raise ValueError("码流类型只能是0（主码流）或1（子码流）")

        with self._lock:
            if self._preview_handle >= 0:
                raise RuntimeError("实时预览已经启动，请先停止当前预览")
            parameters = NET_DVR_PREVIEWINFO()
            parameters.lChannel = requested_channel
            parameters.dwStreamType = stream_type
            parameters.dwLinkMode = 0
            parameters.hPlayWnd = ctypes.c_void_p(window_handle)
            parameters.bBlocked = 0
            parameters.bPassbackRecord = 0
            parameters.byPreviewMode = 0
            parameters.byProtoType = 0
            parameters.dwDisplayBufNum = 1
            parameters.byReconnect = 1

            sdk = self._loader.sdk
            with self._session.operation_lock:
                handle = int(
                    sdk.NET_DVR_RealPlay_V40(
                        self._session.user_id,
                        ctypes.byref(parameters),
                        None,
                        None,
                    )
                )
            if handle < 0:
                raise HikvisionSdkError(
                    "NET_DVR_RealPlay_V40",
                    int(sdk.NET_DVR_GetLastError()),
                )
            self._preview_handle = handle
            self._channel = requested_channel
            self._stream_type = stream_type
            LOGGER.info(
                "实时预览已启动，channel=%s，streamType=%s",
                requested_channel,
                stream_type,
            )
            return handle

    def stop(self) -> None:
        with self._lock:
            if self._preview_handle < 0:
                return
            sdk = self._loader.sdk
            handle = self._preview_handle
            with self._session.operation_lock:
                succeeded = sdk.NET_DVR_StopRealPlay(handle)
            if not succeeded:
                raise HikvisionSdkError(
                    "NET_DVR_StopRealPlay",
                    int(sdk.NET_DVR_GetLastError()),
                )
            self._preview_handle = -1
            self._channel = 0
            self._stream_type = 0
            LOGGER.info("实时预览已停止")

    def _configure_signatures(self) -> None:
        sdk = self._loader.sdk
        sdk.NET_DVR_RealPlay_V40.argtypes = [
            LONG,
            ctypes.POINTER(NET_DVR_PREVIEWINFO),
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        sdk.NET_DVR_RealPlay_V40.restype = LONG
        sdk.NET_DVR_StopRealPlay.argtypes = [LONG]
        sdk.NET_DVR_StopRealPlay.restype = BOOL
