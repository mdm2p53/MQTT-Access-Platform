"""当前网关使用的 HCNetSDK C 类型与结构体。

字段顺序和宽度来自项目内 HCNetSDK 6.1.11.5 的 HCNetSDK.h。
错误的结构体布局可能让原生 DLL 写坏 Python 进程内存，因此这里不做业务逻辑。
"""

from __future__ import annotations

import ctypes


BYTE = ctypes.c_ubyte
WORD = ctypes.c_uint16
DWORD = ctypes.c_uint32
LONG = ctypes.c_int32
BOOL = ctypes.c_int32
HWND = ctypes.c_void_p
CALLBACK_FACTORY = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)

SERIALNO_LEN = 48
COMM_ALARM_ACS = 0x5002
MAX_DOOR_NUM_256 = 256
MAX_CASE_SENSOR_NUM = 8
MAX_CARD_READER_NUM_512 = 512
MAX_ALARMHOST_ALARMIN_NUM = 512
MAX_ALARMHOST_ALARMOUT_NUM = 512


class NET_DVR_DEVICEINFO_V30(ctypes.Structure):
    _fields_ = [
        ("sSerialNumber", BYTE * 48),
        ("byAlarmInPortNum", BYTE),
        ("byAlarmOutPortNum", BYTE),
        ("byDiskNum", BYTE),
        ("byDVRType", BYTE),
        ("byChanNum", BYTE),
        ("byStartChan", BYTE),
        ("byAudioChanNum", BYTE),
        ("byIPChanNum", BYTE),
        ("byZeroChanNum", BYTE),
        ("byMainProto", BYTE),
        ("bySubProto", BYTE),
        ("bySupport", BYTE),
        ("bySupport1", BYTE),
        ("bySupport2", BYTE),
        ("wDevType", WORD),
        ("bySupport3", BYTE),
        ("byMultiStreamProto", BYTE),
        ("byStartDChan", BYTE),
        ("byStartDTalkChan", BYTE),
        ("byHighDChanNum", BYTE),
        ("bySupport4", BYTE),
        ("byLanguageType", BYTE),
        ("byVoiceInChanNum", BYTE),
        ("byStartVoiceInChanNo", BYTE),
        ("bySupport5", BYTE),
        ("bySupport6", BYTE),
        ("byMirrorChanNum", BYTE),
        ("wStartMirrorChanNo", WORD),
        ("bySupport7", BYTE),
        ("byRes2", BYTE),
    ]


class NET_DVR_DEVICEINFO_V40(ctypes.Structure):
    _fields_ = [
        ("struDeviceV30", NET_DVR_DEVICEINFO_V30),
        ("bySupportLock", BYTE),
        ("byRetryLoginTime", BYTE),
        ("byPasswordLevel", BYTE),
        ("byProxyType", BYTE),
        ("dwSurplusLockTime", DWORD),
        ("byCharEncodeType", BYTE),
        ("bySupportDev5", BYTE),
        ("bySupport", BYTE),
        ("byLoginMode", BYTE),
        ("dwOEMCode", DWORD),
        ("iResidualValidity", LONG),
        ("byResidualValidity", BYTE),
        ("bySingleStartDTalkChan", BYTE),
        ("bySingleDTalkChanNums", BYTE),
        ("byPassWordResetLevel", BYTE),
        ("bySupportStreamEncrypt", BYTE),
        ("byMarketType", BYTE),
        ("byTLSCap", BYTE),
        ("byChildManage", BYTE),
        ("byPlaybackNewPosCap", BYTE),
        ("byRes2", BYTE * 235),
    ]


LOGIN_RESULT_CALLBACK = CALLBACK_FACTORY(
    None,
    LONG,
    DWORD,
    ctypes.POINTER(NET_DVR_DEVICEINFO_V30),
    ctypes.c_void_p,
)


class NET_DVR_USER_LOGIN_INFO(ctypes.Structure):
    _fields_ = [
        ("sDeviceAddress", ctypes.c_char * 129),
        ("byUseTransport", BYTE),
        ("wPort", WORD),
        ("sUserName", ctypes.c_char * 64),
        ("sPassword", ctypes.c_char * 64),
        ("cbLoginResult", LOGIN_RESULT_CALLBACK),
        ("pUser", ctypes.c_void_p),
        ("bUseAsynLogin", DWORD),
        ("byProxyType", BYTE),
        ("byUseUTCTime", BYTE),
        ("byLoginMode", BYTE),
        ("byHttps", BYTE),
        ("iProxyID", DWORD),
        ("byVerifyMode", BYTE),
        ("byRes2", BYTE * 119),
    ]


class NET_DVR_LOCAL_SDK_PATH(ctypes.Structure):
    _fields_ = [("sPath", ctypes.c_char * 256), ("byRes", BYTE * 128)]


class NET_DVR_JPEGPARA(ctypes.Structure):
    """主动 JPEG 抓拍参数；0xff 表示使用当前码流分辨率。"""

    _fields_ = [
        ("wPicSize", WORD),
        ("wPicQuality", WORD),
    ]


class NET_DVR_PREVIEWINFO(ctypes.Structure):
    """实时预览参数；字段和保留区必须与64位 HCNetSDK.h 完全一致。"""

    _fields_ = [
        ("lChannel", LONG),
        ("dwStreamType", DWORD),
        ("dwLinkMode", DWORD),
        ("hPlayWnd", HWND),
        ("bBlocked", DWORD),
        ("bPassbackRecord", DWORD),
        ("byPreviewMode", BYTE),
        ("byStreamID", BYTE * 32),
        ("byProtoType", BYTE),
        ("byRes1", BYTE),
        ("byVideoCodingType", BYTE),
        ("dwDisplayBufNum", DWORD),
        ("byNPQMode", BYTE),
        ("byRecvMetaData", BYTE),
        ("byDataType", BYTE),
        ("byReconnect", BYTE),
        ("byRes", BYTE * 212),
    ]


class NET_DVR_XML_CONFIG_INPUT(ctypes.Structure):
    """NET_DVR_STDXMLConfig 的请求参数，也可承载 UTF-8 JSON。"""

    _fields_ = [
        ("dwSize", DWORD),
        ("lpRequestUrl", ctypes.c_void_p),
        ("dwRequestUrlLen", DWORD),
        ("lpInBuffer", ctypes.c_void_p),
        ("dwInBufferSize", DWORD),
        ("dwRecvTimeOut", DWORD),
        ("byForceEncrpt", BYTE),
        ("byNumOfMultiPart", BYTE),
        ("byMIMEType", BYTE),
        ("byRes1", BYTE),
        ("dwSendTimeOut", DWORD),
        ("byRes", BYTE * 24),
    ]


class NET_DVR_XML_CONFIG_OUTPUT(ctypes.Structure):
    """NET_DVR_STDXMLConfig 的响应和设备状态缓冲区。"""

    _fields_ = [
        ("dwSize", DWORD),
        ("lpOutBuffer", ctypes.c_void_p),
        ("dwOutBufferSize", DWORD),
        ("dwReturnedXMLSize", DWORD),
        ("lpStatusBuffer", ctypes.c_void_p),
        ("dwStatusSize", DWORD),
        ("lpDataBuffer", ctypes.c_void_p),
        ("byNumOfMultiPart", BYTE),
        ("byRes", BYTE * 23),
    ]


class NET_DVR_JSON_DATA_CFG(ctypes.Structure):
    """人脸二进制图片与对应 JSON 元数据的组合参数。"""

    _fields_ = [
        ("dwSize", DWORD),
        ("lpJsonData", ctypes.c_void_p),
        ("dwJsonDataSize", DWORD),
        ("lpPicData", ctypes.c_void_p),
        ("dwPicDataSize", DWORD),
        ("dwInfraredFacePicSize", DWORD),
        ("lpInfraredFacePicBuffer", ctypes.c_void_p),
        ("byRes", BYTE * 248),
    ]


class NET_DVR_ACS_WORK_STATUS_V50(ctypes.Structure):
    """门禁主机状态；必须保持与 HCNetSDK.h 的完整布局一致。"""

    _fields_ = [
        ("dwSize", DWORD),
        ("byDoorLockStatus", BYTE * MAX_DOOR_NUM_256),
        ("byDoorStatus", BYTE * MAX_DOOR_NUM_256),
        ("byMagneticStatus", BYTE * MAX_DOOR_NUM_256),
        ("byCaseStatus", BYTE * MAX_CASE_SENSOR_NUM),
        ("wBatteryVoltage", WORD),
        ("byBatteryLowVoltage", BYTE),
        ("byPowerSupplyStatus", BYTE),
        ("byMultiDoorInterlockStatus", BYTE),
        ("byAntiSneakStatus", BYTE),
        ("byHostAntiDismantleStatus", BYTE),
        ("byIndicatorLightStatus", BYTE),
        ("byCardReaderOnlineStatus", BYTE * MAX_CARD_READER_NUM_512),
        ("byCardReaderAntiDismantleStatus", BYTE * MAX_CARD_READER_NUM_512),
        ("byCardReaderVerifyMode", BYTE * MAX_CARD_READER_NUM_512),
        ("bySetupAlarmStatus", BYTE * MAX_ALARMHOST_ALARMIN_NUM),
        ("byAlarmInStatus", BYTE * MAX_ALARMHOST_ALARMIN_NUM),
        ("byAlarmOutStatus", BYTE * MAX_ALARMHOST_ALARMOUT_NUM),
        ("dwCardNum", DWORD),
        ("byFireAlarmStatus", BYTE),
        ("byBatteryChargeStatus", BYTE),
        ("byMasterChannelControllerStatus", BYTE),
        ("bySlaveChannelControllerStatus", BYTE),
        ("byAntiSneakServerStatus", BYTE),
        ("byRes3", BYTE * 3),
        ("dwAllowFaceNum", DWORD),
        ("dwBlockFaceNum", DWORD),
        ("byRes2", BYTE * 108),
    ]


class NET_DVR_TIME(ctypes.Structure):
    _fields_ = [
        ("dwYear", DWORD),
        ("dwMonth", DWORD),
        ("dwDay", DWORD),
        ("dwHour", DWORD),
        ("dwMinute", DWORD),
        ("dwSecond", DWORD),
    ]


class NET_DVR_IPADDR(ctypes.Structure):
    _fields_ = [("sIpV4", ctypes.c_char * 16), ("byIPv6", BYTE * 128)]


class NET_DVR_ALARMER(ctypes.Structure):
    _fields_ = [
        ("byUserIDValid", BYTE),
        ("bySerialValid", BYTE),
        ("byVersionValid", BYTE),
        ("byDeviceNameValid", BYTE),
        ("byMacAddrValid", BYTE),
        ("byLinkPortValid", BYTE),
        ("byDeviceIPValid", BYTE),
        ("bySocketIPValid", BYTE),
        ("lUserID", LONG),
        ("sSerialNumber", BYTE * 48),
        ("dwDeviceVersion", DWORD),
        ("sDeviceName", BYTE * 32),
        ("byMacAddr", BYTE * 6),
        ("wLinkPort", WORD),
        ("sDeviceIP", BYTE * 128),
        ("sSocketIP", BYTE * 128),
        ("byIpProtocol", BYTE),
        ("byRes2", BYTE * 11),
    ]


class NET_DVR_SETUPALARM_PARAM(ctypes.Structure):
    _fields_ = [
        ("dwSize", DWORD),
        ("byLevel", BYTE),
        ("byAlarmInfoType", BYTE),
        ("byRetAlarmTypeV40", BYTE),
        ("byRetDevInfoVersion", BYTE),
        ("byRetVQDAlarmType", BYTE),
        ("byFaceAlarmDetection", BYTE),
        ("bySupport", BYTE),
        ("byBrokenNetHttp", BYTE),
        ("wTaskNo", WORD),
        ("byDeployType", BYTE),
        ("bySubScription", BYTE),
        ("byRes1", BYTE * 2),
        ("byAlarmTypeURL", BYTE),
        ("byCustomCtrl", BYTE),
    ]


class NET_DVR_ACS_EVENT_INFO(ctypes.Structure):
    _fields_ = [
        ("dwSize", DWORD),
        ("byCardNo", BYTE * 32),
        ("byCardType", BYTE),
        ("byAllowListNo", BYTE),
        ("byReportChannel", BYTE),
        ("byCardReaderKind", BYTE),
        ("dwCardReaderNo", DWORD),
        ("dwDoorNo", DWORD),
        ("dwVerifyNo", DWORD),
        ("dwAlarmInNo", DWORD),
        ("dwAlarmOutNo", DWORD),
        ("dwCaseSensorNo", DWORD),
        ("dwRs485No", DWORD),
        ("dwMultiCardGroupNo", DWORD),
        ("wAccessChannel", WORD),
        ("byDeviceNo", BYTE),
        ("byDistractControlNo", BYTE),
        ("dwEmployeeNo", DWORD),
        ("wLocalControllerID", WORD),
        ("byInternetAccess", BYTE),
        ("byType", BYTE),
        ("byMACAddr", BYTE * 6),
        ("bySwipeCardType", BYTE),
        ("byMask", BYTE),
        ("dwSerialNo", DWORD),
        ("byChannelControllerID", BYTE),
        ("byChannelControllerLampID", BYTE),
        ("byChannelControllerIRAdaptorID", BYTE),
        ("byChannelControllerIREmitterID", BYTE),
        ("byHelmet", BYTE),
        ("byRes", BYTE * 3),
    ]


class NET_DVR_ACS_EVENT_INFO_EXTEND(ctypes.Structure):
    _fields_ = [
        ("dwFrontSerialNo", DWORD),
        ("byUserType", BYTE),
        ("byCurrentVerifyMode", BYTE),
        ("byCurrentEvent", BYTE),
        ("byPurePwdVerifyEnable", BYTE),
        ("byEmployeeNo", BYTE * 32),
        ("byAttendanceStatus", BYTE),
        ("byStatusValue", BYTE),
        ("byRes2", BYTE * 2),
        ("byUUID", BYTE * 36),
        ("byDeviceName", BYTE * 64),
        ("byRes", BYTE * 24),
    ]


class NET_DVR_ACS_ALARM_INFO(ctypes.Structure):
    _fields_ = [
        ("dwSize", DWORD),
        ("dwMajor", DWORD),
        ("dwMinor", DWORD),
        ("struTime", NET_DVR_TIME),
        ("sNetUser", BYTE * 16),
        ("struRemoteHostAddr", NET_DVR_IPADDR),
        ("struAcsEventInfo", NET_DVR_ACS_EVENT_INFO),
        ("dwPicDataLen", DWORD),
        ("pPicData", ctypes.POINTER(BYTE)),
        ("wInductiveEventType", WORD),
        ("byPicTransType", BYTE),
        ("byRes1", BYTE),
        ("dwIOTChannelNo", DWORD),
        ("pAcsEventInfoExtend", ctypes.c_void_p),
        ("byAcsEventInfoExtend", BYTE),
        ("byTimeType", BYTE),
        ("byRes2", BYTE),
        ("byAcsEventInfoExtendV20", BYTE),
        ("pAcsEventInfoExtendV20", ctypes.c_void_p),
        ("byRes", BYTE * 4),
    ]


MESSAGE_CALLBACK = CALLBACK_FACTORY(
    BOOL,
    LONG,
    ctypes.POINTER(NET_DVR_ALARMER),
    ctypes.c_void_p,
    DWORD,
    ctypes.c_void_p,
)
