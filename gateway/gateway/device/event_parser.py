"""把不含指针的 SDK 门禁快照转换为稳定业务事件。"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from gateway.device.event_names import resolve_access_event_name
from gateway.domain import AccessEvent, DeviceIdentity, RawAccessAlarm


class AccessEventParser:
    """只做纯数据转换，便于不用真实设备进行单元测试。"""

    def __init__(self, local_timezone: str = "Asia/Shanghai") -> None:
        self._local_timezone = ZoneInfo(local_timezone)

    def parse(
        self,
        raw: RawAccessAlarm,
        identity: DeviceIdentity,
    ) -> AccessEvent:
        occurred_at = self._format_time(raw)
        card_no = self._decode_optional(raw.card_no_bytes)
        employee_no = self._decode_optional(raw.employee_no_bytes)
        if not employee_no and raw.employee_no_numeric > 0:
            employee_no = str(raw.employee_no_numeric)

        fingerprint = "|".join(
            [
                identity.serial_number,
                occurred_at,
                str(raw.major_code),
                str(raw.minor_code),
                str(raw.serial_no),
                str(raw.door_no),
            ]
        )
        event_id = hashlib.sha256(fingerprint.encode("utf-8")).hexdigest()
        return AccessEvent(
            event_id=event_id,
            identity=identity,
            occurred_at=occurred_at,
            gateway_received_at=raw.received_at,
            major_code=raw.major_code,
            minor_code=raw.minor_code,
            serial_no=raw.serial_no,
            event_name=resolve_access_event_name(
                raw.major_code,
                raw.minor_code,
            ),
            door_no=raw.door_no or None,
            card_reader_no=raw.card_reader_no or None,
            employee_no=employee_no,
            card_no=card_no,
            card_type=raw.card_type or None,
            verify_mode=raw.verify_mode,
        )

    def _format_time(self, raw: RawAccessAlarm) -> str:
        try:
            year, month, day, hour, minute, second = raw.device_time_parts
            zone = timezone.utc if raw.time_is_utc else self._local_timezone
            value = datetime(year, month, day, hour, minute, second, tzinfo=zone)
            return value.astimezone(timezone.utc).isoformat().replace(
                "+00:00", "Z"
            )
        except ValueError:
            # 设备时间字段异常时保留网关接收时间，事件仍不能丢弃。
            return raw.received_at

    @staticmethod
    def _decode_optional(value: bytes) -> str | None:
        effective = value.split(b"\x00", 1)[0].strip()
        if not effective:
            return None
        for encoding in ("utf-8", "gb18030", "ascii"):
            try:
                return effective.decode(encoding)
            except UnicodeDecodeError:
                continue
        return effective.hex()
