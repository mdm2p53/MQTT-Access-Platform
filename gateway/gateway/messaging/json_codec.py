"""生成确定、紧凑且受 Broker 报文上限保护的 UTF-8 JSON。"""

from __future__ import annotations

import json
from typing import Any


MQTT_MAX_PACKET_BYTES = 256 * 1024
MQTT_PACKET_HEADROOM_BYTES = 1024
MAX_APPLICATION_PAYLOAD_BYTES = (
    MQTT_MAX_PACKET_BYTES - MQTT_PACKET_HEADROOM_BYTES
)


class PayloadTooLargeError(ValueError):
    pass


def encode_json(
    value: dict[str, Any],
    maximum_bytes: int = MAX_APPLICATION_PAYLOAD_BYTES,
) -> bytes:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
        allow_nan=False,
    ).encode("utf-8")
    if len(payload) >= maximum_bytes:
        raise PayloadTooLargeError(
            f"JSON Payload 为 {len(payload)} 字节，必须小于 {maximum_bytes} 字节"
        )
    return payload


def decode_object(payload: bytes) -> dict[str, Any]:
    try:
        value = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exception:
        raise ValueError("消息必须是有效 UTF-8 JSON") from exception
    if not isinstance(value, dict):
        raise ValueError("JSON 顶层必须是对象")
    return value
