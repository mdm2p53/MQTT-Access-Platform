"""HCNetSDK 进程级加载、初始化和释放。"""

from __future__ import annotations

import ctypes
import logging
import os
from pathlib import Path

from gateway.device.native_types import (
    BOOL,
    DWORD,
    NET_DVR_LOCAL_SDK_PATH,
)


LOGGER = logging.getLogger(__name__)
NET_SDK_INIT_CFG_SDK_PATH = 2
NET_SDK_INIT_CFG_LIBCRYPTO_PATH = 3
NET_SDK_INIT_CFG_LIBSSL_PATH = 4


class HikvisionSdkError(RuntimeError):
    """HCNetSDK 函数返回失败时抛出的统一异常。"""

    def __init__(self, operation: str, error_code: int) -> None:
        super().__init__(f"{operation}失败，HCNetSDK 错误码：{error_code}")
        self.operation = operation
        self.error_code = error_code


class HikvisionSdkLoader:
    """管理一个 HCNetSDK.dll 实例的完整生命周期。"""

    def __init__(self, sdk_dir: Path, log_dir: Path) -> None:
        self._sdk_dir = sdk_dir.resolve()
        self._log_dir = log_dir.resolve()
        self._sdk = None
        self._initialized = False
        self._dll_directory_handles: list[object] = []
        self._sdk_path_struct: NET_DVR_LOCAL_SDK_PATH | None = None
        self._crypto_buffer = None
        self._ssl_buffer = None

    @property
    def initialized(self) -> bool:
        return self._initialized

    @property
    def sdk(self):
        if not self._initialized or self._sdk is None:
            raise RuntimeError("HCNetSDK 尚未初始化")
        return self._sdk

    def initialize(self) -> None:
        if self._initialized:
            return
        if os.name != "nt":
            raise RuntimeError("当前加载器只支持 64 位 Windows HCNetSDK")

        self._validate_files()
        self._add_dll_directories()
        try:
            self._sdk = ctypes.WinDLL(str(self._sdk_dir / "HCNetSDK.dll"))
            self._configure_base_signatures()
            self._configure_dependency_paths()
            if not self._sdk.NET_DVR_Init():
                raise HikvisionSdkError(
                    "NET_DVR_Init",
                    int(self._sdk.NET_DVR_GetLastError()),
                )
            self._initialized = True

            # 登录超时 5 秒、尝试 2 次；断线后每 10 秒让 SDK 自动重连。
            self._sdk.NET_DVR_SetConnectTime(5000, 2)
            self._sdk.NET_DVR_SetReconnect(10000, 1)

            self._log_dir.mkdir(parents=True, exist_ok=True)
            log_path = str(self._log_dir).encode("gbk")
            self._sdk.NET_DVR_SetLogToFile(2, log_path, 0)
            LOGGER.info("HCNetSDK 初始化成功")
        except Exception:
            self._sdk = None
            self._initialized = False
            self._close_dll_directories()
            raise

    def cleanup(self) -> None:
        if not self._initialized or self._sdk is None:
            self._close_dll_directories()
            return
        sdk = self._sdk
        try:
            if not sdk.NET_DVR_Cleanup():
                raise HikvisionSdkError(
                    "NET_DVR_Cleanup",
                    int(sdk.NET_DVR_GetLastError()),
                )
        finally:
            self._initialized = False
            self._sdk = None
            self._close_dll_directories()
        LOGGER.info("HCNetSDK 资源已释放")

    def last_error(self) -> int:
        if self._sdk is None:
            return -1
        return int(self._sdk.NET_DVR_GetLastError())

    def _validate_files(self) -> None:
        required = (
            self._sdk_dir / "HCNetSDK.dll",
            self._sdk_dir / "HCCore.dll",
            self._sdk_dir / "PlayCtrl.dll",
            self._sdk_dir / "HCNetSDKCom",
            self._sdk_dir / "libcrypto-3-x64.dll",
            self._sdk_dir / "libssl-3-x64.dll",
        )
        missing = [str(path) for path in required if not path.exists()]
        if missing:
            raise FileNotFoundError(
                "海康 SDK 文件不完整，缺少：\n" + "\n".join(missing)
            )

    def _add_dll_directories(self) -> None:
        self._dll_directory_handles.extend(
            [
                os.add_dll_directory(str(self._sdk_dir)),
                os.add_dll_directory(str(self._sdk_dir / "HCNetSDKCom")),
            ]
        )

    def _configure_base_signatures(self) -> None:
        sdk = self._sdk
        sdk.NET_DVR_SetSDKInitCfg.argtypes = [DWORD, ctypes.c_void_p]
        sdk.NET_DVR_SetSDKInitCfg.restype = BOOL
        sdk.NET_DVR_Init.argtypes = []
        sdk.NET_DVR_Init.restype = BOOL
        sdk.NET_DVR_Cleanup.argtypes = []
        sdk.NET_DVR_Cleanup.restype = BOOL
        sdk.NET_DVR_GetLastError.argtypes = []
        sdk.NET_DVR_GetLastError.restype = DWORD
        sdk.NET_DVR_SetConnectTime.argtypes = [DWORD, DWORD]
        sdk.NET_DVR_SetConnectTime.restype = BOOL
        sdk.NET_DVR_SetReconnect.argtypes = [DWORD, BOOL]
        sdk.NET_DVR_SetReconnect.restype = BOOL
        sdk.NET_DVR_SetLogToFile.argtypes = [DWORD, ctypes.c_char_p, BOOL]
        sdk.NET_DVR_SetLogToFile.restype = BOOL

    def _configure_dependency_paths(self) -> None:
        sdk_dir_bytes = str(self._sdk_dir).encode("gbk")
        if len(sdk_dir_bytes) >= 256:
            raise ValueError("SDK 目录编码后超过 255 字节")

        self._sdk_path_struct = NET_DVR_LOCAL_SDK_PATH()
        self._sdk_path_struct.sPath = sdk_dir_bytes
        self._set_init_config(
            NET_SDK_INIT_CFG_SDK_PATH,
            ctypes.byref(self._sdk_path_struct),
        )

        self._crypto_buffer = ctypes.create_string_buffer(
            str(self._sdk_dir / "libcrypto-3-x64.dll").encode("gbk")
        )
        self._ssl_buffer = ctypes.create_string_buffer(
            str(self._sdk_dir / "libssl-3-x64.dll").encode("gbk")
        )
        self._set_init_config(
            NET_SDK_INIT_CFG_LIBCRYPTO_PATH,
            self._crypto_buffer,
        )
        self._set_init_config(
            NET_SDK_INIT_CFG_LIBSSL_PATH,
            self._ssl_buffer,
        )

    def _set_init_config(self, config_type: int, pointer: object) -> None:
        if not self._sdk.NET_DVR_SetSDKInitCfg(config_type, pointer):
            raise HikvisionSdkError(
                f"NET_DVR_SetSDKInitCfg({config_type})",
                int(self._sdk.NET_DVR_GetLastError()),
            )

    def _close_dll_directories(self) -> None:
        for handle in reversed(self._dll_directory_handles):
            try:
                handle.close()
            except OSError:
                LOGGER.warning("关闭 DLL 搜索目录句柄失败", exc_info=True)
        self._dll_directory_handles.clear()
