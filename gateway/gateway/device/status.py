"""读取门禁主机工作状态，不改变任何设备配置。"""

from __future__ import annotations

import ctypes
import logging

from gateway.device.native_types import (
    BOOL,
    DWORD,
    LONG,
    NET_DVR_ACS_WORK_STATUS_V50,
)
from gateway.device.sdk_loader import HikvisionSdkError, HikvisionSdkLoader
from gateway.device.session import HikvisionDeviceSession
from gateway.domain import AccessControlStatus


LOGGER = logging.getLogger(__name__)
NET_DVR_GET_ACS_WORK_STATUS_V50 = 2180

LOCK_TEXT = {0: "正常关", 1: "正常开", 2: "短路报警", 3: "断路报警", 4: "异常报警"}
DOOR_MODE_TEXT = {0: "无效", 1: "休眠", 2: "常开", 3: "常闭", 4: "普通受控"}
MAGNETIC_TEXT = LOCK_TEXT
CASE_SENSOR_TEXT = {0: "无输入", 1: "有输入"}
SWITCH_TEXT = {0: "关闭", 1: "开启"}
POWER_TEXT = {0: "未知", 1: "交流电", 2: "蓄电池"}


def _text(mapping: dict[int, str], code: int) -> str:
    return mapping.get(code, f"未知({code})")


class AccessStatusReader:
    """通过 NET_DVR_GetDVRConfig 查询1号门状态。"""

    def __init__(
        self,
        loader: HikvisionSdkLoader,
        session: HikvisionDeviceSession,
    ) -> None:
        self._loader = loader
        self._session = session
        sdk = loader.sdk
        sdk.NET_DVR_GetDVRConfig.argtypes = [
            LONG,
            DWORD,
            LONG,
            ctypes.c_void_p,
            DWORD,
            ctypes.POINTER(DWORD),
        ]
        sdk.NET_DVR_GetDVRConfig.restype = BOOL

    def query(self, door_no: int = 1) -> AccessControlStatus:
        if door_no != 1:
            raise ValueError("当前 DS-K1T671M 网关只查询 1 号门")

        raw = NET_DVR_ACS_WORK_STATUS_V50()
        raw.dwSize = ctypes.sizeof(raw)
        returned = DWORD(0)
        sdk = self._loader.sdk
        with self._session.operation_lock:
            if not sdk.NET_DVR_GetDVRConfig(
                self._session.user_id,
                NET_DVR_GET_ACS_WORK_STATUS_V50,
                -1,
                ctypes.byref(raw),
                ctypes.sizeof(raw),
                ctypes.byref(returned),
            ):
                raise HikvisionSdkError(
                    "NET_DVR_GetDVRConfig(ACS_WORK_STATUS_V50)",
                    int(sdk.NET_DVR_GetLastError()),
                )

        index = door_no - 1
        lock_code = int(raw.byDoorLockStatus[index])
        door_mode_code = int(raw.byDoorStatus[index])
        magnetic_code = int(raw.byMagneticStatus[index])
        case_sensor_code = int(raw.byCaseStatus[0])
        anti_dismantle_code = int(raw.byHostAntiDismantleStatus)
        power_code = int(raw.byPowerSupplyStatus)
        status = AccessControlStatus(
            identity=self._session.identity,
            door_no=door_no,
            lock_code=lock_code,
            lock_text=_text(LOCK_TEXT, lock_code),
            door_mode_code=door_mode_code,
            door_mode_text=_text(DOOR_MODE_TEXT, door_mode_code),
            magnetic_code=magnetic_code,
            magnetic_text=_text(MAGNETIC_TEXT, magnetic_code),
            case_sensor_code=case_sensor_code,
            case_sensor_text=_text(CASE_SENSOR_TEXT, case_sensor_code),
            host_anti_dismantle_code=anti_dismantle_code,
            host_anti_dismantle_text=_text(SWITCH_TEXT, anti_dismantle_code),
            power_supply_code=power_code,
            power_supply_text=_text(POWER_TEXT, power_code),
            battery_low=bool(raw.byBatteryLowVoltage),
        )
        LOGGER.info(
            "门禁状态查询成功，lock=%s，doorMode=%s，magnetic=%s",
            status.lock_text,
            status.door_mode_text,
            status.magnetic_text,
        )
        return status
