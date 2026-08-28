"""设备层、消息层和界面层之间传递的纯 Python 数据对象。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def utc_now_text() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def build_device_key(serial_number: str) -> str:
    """生成适合 Topic 的稳定短标识，避免直接把序列号放进 Topic。"""

    return hashlib.sha256(serial_number.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class DeviceIdentity:
    serial_number: str
    model: str
    ip: str
    device_key: str


@dataclass(frozen=True)
class RawAccessAlarm:
    """SDK 回调返回前复制出的门禁事件快照，不再保存任何 C 指针。"""

    major_code: int
    minor_code: int
    device_time_parts: tuple[int, int, int, int, int, int]
    time_is_utc: bool
    serial_no: int
    door_no: int
    card_reader_no: int
    card_type: int
    card_no_bytes: bytes
    employee_no_numeric: int
    employee_no_bytes: bytes
    verify_mode: int | None
    picture_bytes: bytes
    picture_transfer_type: int
    received_at: str = field(default_factory=utc_now_text)


@dataclass(frozen=True)
class AccessEvent:
    event_id: str
    identity: DeviceIdentity
    occurred_at: str
    gateway_received_at: str
    major_code: int
    minor_code: int
    serial_no: int
    event_name: str
    door_no: int | None
    card_reader_no: int | None
    employee_no: str | None
    card_no: str | None
    card_type: int | None
    verify_mode: int | None

    def to_payload(self, picture: dict[str, Any]) -> dict[str, Any]:
        return {
            "schemaVersion": 1,
            "eventId": self.event_id,
            "source": "hikvision-hcnetsdk",
            "device": {
                "deviceKey": self.identity.device_key,
                "serialNumber": self.identity.serial_number,
                "model": self.identity.model,
                "ip": self.identity.ip,
            },
            "occurredAt": self.occurred_at,
            "gatewayReceivedAt": self.gateway_received_at,
            "eventName": self.event_name,
            "majorCode": self.major_code,
            "minorCode": self.minor_code,
            "serialNo": self.serial_no,
            "doorNo": self.door_no,
            "cardReaderNo": self.card_reader_no,
            "employeeNo": self.employee_no,
            "cardNo": self.card_no,
            "cardType": self.card_type,
            "verifyMode": self.verify_mode,
            "picture": picture,
        }


@dataclass(frozen=True)
class OutboxMessage:
    topic: str
    payload: bytes
    message_key: str


@dataclass(frozen=True)
class OutboxRecord:
    record_id: int
    topic: str
    payload: bytes
    message_key: str
    attempts: int


@dataclass(frozen=True)
class AccessControlStatus:
    """一次门禁主机状态快照，同时保留原始码和可读文本。"""

    identity: DeviceIdentity
    door_no: int
    lock_code: int
    lock_text: str
    door_mode_code: int
    door_mode_text: str
    magnetic_code: int
    magnetic_text: str
    case_sensor_code: int
    case_sensor_text: str
    host_anti_dismantle_code: int
    host_anti_dismantle_text: str
    power_supply_code: int
    power_supply_text: str
    battery_low: bool
    queried_at: str = field(default_factory=utc_now_text)

    def to_payload(self) -> dict[str, Any]:
        return {
            "schemaVersion": 1,
            "deviceKey": self.identity.device_key,
            "device": {
                "model": self.identity.model,
                "serialNumber": self.identity.serial_number,
                "ip": self.identity.ip,
            },
            "doorNo": self.door_no,
            "lock": {"code": self.lock_code, "text": self.lock_text},
            "doorMode": {
                "code": self.door_mode_code,
                "text": self.door_mode_text,
            },
            "magnetic": {
                "code": self.magnetic_code,
                "text": self.magnetic_text,
            },
            "caseSensor": {
                "code": self.case_sensor_code,
                "text": self.case_sensor_text,
            },
            "hostAntiDismantle": {
                "code": self.host_anti_dismantle_code,
                "text": self.host_anti_dismantle_text,
            },
            "powerSupply": {
                "code": self.power_supply_code,
                "text": self.power_supply_text,
            },
            "batteryLow": self.battery_low,
            "queriedAt": self.queried_at,
        }
