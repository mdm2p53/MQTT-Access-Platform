"""高风险门控能力的最小封装。"""

from __future__ import annotations

import ctypes
import logging

from gateway.device.native_types import BOOL, DWORD, LONG
from gateway.device.sdk_loader import HikvisionSdkError, HikvisionSdkLoader
from gateway.device.session import HikvisionDeviceSession


LOGGER = logging.getLogger(__name__)


class DoorController:
    """只开放瞬时开门；不暴露常开、常闭或关门状态。"""

    def __init__(
        self,
        loader: HikvisionSdkLoader,
        session: HikvisionDeviceSession,
    ) -> None:
        self._loader = loader
        self._session = session
        self._lock = session.operation_lock
        sdk = self._loader.sdk
        sdk.NET_DVR_ControlGateway.argtypes = [LONG, LONG, DWORD]
        sdk.NET_DVR_ControlGateway.restype = BOOL

    def open_once(self, door_no: int = 1) -> None:
        if door_no != 1:
            raise ValueError("当前 DS-K1T671M 网关只允许控制 1 号门")
        with self._lock:
            sdk = self._loader.sdk
            if not sdk.NET_DVR_ControlGateway(
                self._session.user_id,
                door_no,
                1,
            ):
                raise HikvisionSdkError(
                    "NET_DVR_ControlGateway(open)",
                    int(sdk.NET_DVR_GetLastError()),
                )
        LOGGER.info("设备已接受一次瞬时开门命令，doorNo=%s", door_no)
