"""门禁报警回调注册、布防、撤防和原始字段复制。"""

from __future__ import annotations

import ctypes
import logging
from collections.abc import Callable

from gateway.device.native_types import (
    BOOL,
    COMM_ALARM_ACS,
    LONG,
    MESSAGE_CALLBACK,
    NET_DVR_ACS_ALARM_INFO,
    NET_DVR_ACS_EVENT_INFO_EXTEND,
    NET_DVR_ALARMER,
    NET_DVR_SETUPALARM_PARAM,
)
from gateway.device.sdk_loader import HikvisionSdkError, HikvisionSdkLoader
from gateway.device.session import HikvisionDeviceSession
from gateway.domain import RawAccessAlarm


LOGGER = logging.getLogger(__name__)


class HikvisionAlarmSubscription:
    """一条设备报警布防关系，持有回调引用防止被 Python 回收。"""

    def __init__(
        self,
        loader: HikvisionSdkLoader,
        session: HikvisionDeviceSession,
        event_sink: Callable[[RawAccessAlarm], None],
    ) -> None:
        self._loader = loader
        self._session = session
        self._event_sink = event_sink
        self._alarm_handle = -1
        self._callback = MESSAGE_CALLBACK(self._on_alarm)
        self._configure_signatures()

    @property
    def armed(self) -> bool:
        return self._alarm_handle >= 0

    def arm(self) -> None:
        if self.armed:
            return
        sdk = self._loader.sdk
        if not sdk.NET_DVR_SetDVRMessageCallBack_V31(self._callback, None):
            raise HikvisionSdkError(
                "NET_DVR_SetDVRMessageCallBack_V31",
                int(sdk.NET_DVR_GetLastError()),
            )

        parameters = NET_DVR_SETUPALARM_PARAM()
        parameters.dwSize = ctypes.sizeof(parameters)
        parameters.byLevel = 1
        parameters.byAlarmInfoType = 1
        parameters.byRetAlarmTypeV40 = 1
        parameters.byDeployType = 1
        # 当前头文件要求显式保留订阅占位字节；门禁布防使用默认0。
        parameters.bySubScription = 0
        handle = int(
            sdk.NET_DVR_SetupAlarmChan_V41(
                self._session.user_id,
                ctypes.byref(parameters),
            )
        )
        if handle < 0:
            raise HikvisionSdkError(
                "NET_DVR_SetupAlarmChan_V41",
                int(sdk.NET_DVR_GetLastError()),
            )
        self._alarm_handle = handle
        LOGGER.info("门禁报警布防成功")

    def close(self) -> None:
        if not self.armed:
            return
        sdk = self._loader.sdk
        handle = self._alarm_handle
        if not sdk.NET_DVR_CloseAlarmChan_V30(handle):
            raise HikvisionSdkError(
                "NET_DVR_CloseAlarmChan_V30",
                int(sdk.NET_DVR_GetLastError()),
            )
        self._alarm_handle = -1
        LOGGER.info("门禁报警已撤防")

    def _on_alarm(
        self,
        command: int,
        alarmer: ctypes.POINTER(NET_DVR_ALARMER),
        alarm_info_pointer: int,
        buffer_length: int,
        user_pointer: int,
    ) -> int:
        """由 HCNetSDK 原生线程调用；这里只复制数据并快速返回。"""

        del alarmer, user_pointer
        try:
            if command != COMM_ALARM_ACS:
                return 1
            if not alarm_info_pointer:
                LOGGER.warning("收到空的 COMM_ALARM_ACS 报警指针")
                return 1
            if buffer_length < ctypes.sizeof(NET_DVR_ACS_ALARM_INFO):
                LOGGER.warning("门禁报警结构体长度不足：%s", buffer_length)
                return 1

            alarm = ctypes.cast(
                alarm_info_pointer,
                ctypes.POINTER(NET_DVR_ACS_ALARM_INFO),
            ).contents
            event = alarm.struAcsEventInfo

            employee_bytes = b""
            verify_mode: int | None = None
            if alarm.byAcsEventInfoExtend and alarm.pAcsEventInfoExtend:
                extension = ctypes.cast(
                    alarm.pAcsEventInfoExtend,
                    ctypes.POINTER(NET_DVR_ACS_EVENT_INFO_EXTEND),
                ).contents
                employee_bytes = bytes(extension.byEmployeeNo)
                verify_mode = int(extension.byCurrentVerifyMode)

            picture = b""
            if (
                alarm.byPicTransType == 0
                and alarm.dwPicDataLen > 0
                and bool(alarm.pPicData)
            ):
                # 指针只在回调期间有效，必须在此处立即复制。
                picture = ctypes.string_at(
                    alarm.pPicData,
                    int(alarm.dwPicDataLen),
                )

            snapshot = RawAccessAlarm(
                major_code=int(alarm.dwMajor),
                minor_code=int(alarm.dwMinor),
                device_time_parts=(
                    int(alarm.struTime.dwYear),
                    int(alarm.struTime.dwMonth),
                    int(alarm.struTime.dwDay),
                    int(alarm.struTime.dwHour),
                    int(alarm.struTime.dwMinute),
                    int(alarm.struTime.dwSecond),
                ),
                time_is_utc=bool(alarm.byTimeType),
                serial_no=int(event.dwSerialNo),
                door_no=int(event.dwDoorNo),
                card_reader_no=int(event.dwCardReaderNo),
                card_type=int(event.byCardType),
                card_no_bytes=bytes(event.byCardNo),
                employee_no_numeric=int(event.dwEmployeeNo),
                employee_no_bytes=employee_bytes,
                verify_mode=verify_mode,
                picture_bytes=picture,
                picture_transfer_type=int(alarm.byPicTransType),
            )
            self._event_sink(snapshot)
        except Exception:
            # ctypes 回调异常不能穿过 C 边界，否则错误会被吞掉且行为不可预测。
            LOGGER.exception("复制门禁报警数据失败")
        return 1

    def _configure_signatures(self) -> None:
        sdk = self._loader.sdk
        sdk.NET_DVR_SetDVRMessageCallBack_V31.argtypes = [
            MESSAGE_CALLBACK,
            ctypes.c_void_p,
        ]
        sdk.NET_DVR_SetDVRMessageCallBack_V31.restype = BOOL
        sdk.NET_DVR_SetupAlarmChan_V41.argtypes = [
            LONG,
            ctypes.POINTER(NET_DVR_SETUPALARM_PARAM),
        ]
        sdk.NET_DVR_SetupAlarmChan_V41.restype = LONG
        sdk.NET_DVR_CloseAlarmChan_V30.argtypes = [LONG]
        sdk.NET_DVR_CloseAlarmChan_V30.restype = BOOL
