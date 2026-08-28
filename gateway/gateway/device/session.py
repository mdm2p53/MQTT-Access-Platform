"""海康设备同步登录会话。"""

from __future__ import annotations

import ctypes
import logging
import threading

from gateway.config import DeviceConfig
from gateway.device.native_types import (
    BOOL,
    LONG,
    NET_DVR_DEVICEINFO_V40,
    NET_DVR_USER_LOGIN_INFO,
)
from gateway.device.sdk_loader import HikvisionSdkError, HikvisionSdkLoader
from gateway.domain import DeviceIdentity, build_device_key


LOGGER = logging.getLogger(__name__)


class HikvisionDeviceSession:
    """保存一台设备的登录句柄；不负责布防或 MQTT。"""

    def __init__(self, loader: HikvisionSdkLoader, config: DeviceConfig) -> None:
        self._loader = loader
        self._config = config
        self._user_id = -1
        self._identity: DeviceIdentity | None = None
        self._capture_channel = 1
        self._operation_lock = threading.RLock()
        self._configure_signatures()

    @property
    def logged_in(self) -> bool:
        return self._user_id >= 0

    @property
    def user_id(self) -> int:
        if not self.logged_in:
            raise RuntimeError("设备尚未登录")
        return self._user_id

    @property
    def identity(self) -> DeviceIdentity:
        if self._identity is None:
            raise RuntimeError("设备尚未登录")
        return self._identity

    @property
    def capture_channel(self) -> int:
        if not self.logged_in:
            raise RuntimeError("设备尚未登录")
        return self._capture_channel

    @property
    def operation_lock(self) -> threading.RLock:
        """串行化控制类 SDK 调用，并让注销等待正在执行的操作结束。"""

        return self._operation_lock

    def login(self) -> DeviceIdentity:
        if self.logged_in:
            return self.identity

        info = NET_DVR_USER_LOGIN_INFO()
        info.sDeviceAddress = self._encode_ascii(self._config.ip, "设备 IP", 129)
        info.wPort = self._config.port
        info.sUserName = self._encode_ascii(
            self._config.username, "设备用户名", 64
        )
        info.sPassword = self._encode_ascii(
            self._config.password, "设备密码", 64
        )
        info.bUseAsynLogin = 0
        info.byLoginMode = 0
        info.byHttps = 0

        output = NET_DVR_DEVICEINFO_V40()
        sdk = self._loader.sdk
        with self._operation_lock:
            user_id = int(
                sdk.NET_DVR_Login_V40(ctypes.byref(info), ctypes.byref(output))
            )
        if user_id < 0:
            raise HikvisionSdkError(
                "NET_DVR_Login_V40",
                int(sdk.NET_DVR_GetLastError()),
            )

        try:
            serial = self._decode_c_string(output.struDeviceV30.sSerialNumber)
            if not serial:
                raise RuntimeError("登录成功，但设备没有返回有效序列号")
            identity = DeviceIdentity(
                serial_number=serial,
                model="DS-K1T671M",
                ip=self._config.ip,
                device_key=build_device_key(serial),
            )
        except Exception:
            sdk.NET_DVR_Logout(user_id)
            raise

        self._user_id = user_id
        self._identity = identity
        self._capture_channel = (
            int(output.struDeviceV30.byStartChan)
            or int(output.struDeviceV30.byStartDChan)
            or 1
        )
        LOGGER.info(
            "设备登录成功，deviceKey=%s，captureChannel=%s",
            identity.device_key,
            self._capture_channel,
        )
        return identity

    def logout(self) -> None:
        if not self.logged_in:
            return
        sdk = self._loader.sdk
        user_id = self._user_id
        with self._operation_lock:
            if not sdk.NET_DVR_Logout(user_id):
                raise HikvisionSdkError(
                    "NET_DVR_Logout",
                    int(sdk.NET_DVR_GetLastError()),
                )
        self._user_id = -1
        self._identity = None
        self._capture_channel = 1
        LOGGER.info("设备会话已注销")

    def _configure_signatures(self) -> None:
        sdk = self._loader.sdk
        sdk.NET_DVR_Login_V40.argtypes = [
            ctypes.POINTER(NET_DVR_USER_LOGIN_INFO),
            ctypes.POINTER(NET_DVR_DEVICEINFO_V40),
        ]
        sdk.NET_DVR_Login_V40.restype = LONG
        sdk.NET_DVR_Logout.argtypes = [LONG]
        sdk.NET_DVR_Logout.restype = BOOL

    @staticmethod
    def _encode_ascii(value: str, name: str, capacity: int) -> bytes:
        if not value:
            raise ValueError(f"{name}不能为空")
        try:
            encoded = value.encode("ascii")
        except UnicodeEncodeError as exception:
            raise ValueError(f"{name}当前只支持 ASCII 字符") from exception
        if b"\x00" in encoded or len(encoded) >= capacity:
            raise ValueError(f"{name}编码后必须少于 {capacity} 字节")
        return encoded

    @staticmethod
    def _decode_c_string(value: object) -> str:
        raw = bytes(value).split(b"\x00", 1)[0]
        return raw.decode("ascii", errors="strict")
