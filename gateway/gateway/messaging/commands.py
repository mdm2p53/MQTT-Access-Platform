"""远程开门/抓拍命令的签名、校验和重放保护。"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from gateway.messaging.json_codec import decode_object, encode_json
from gateway.messaging.outbox import OutboxStore


COMMON_FIELDS = {
    "schemaVersion",
    "commandId",
    "type",
    "deviceKey",
    "requestedAt",
    "expiresAt",
    "nonce",
    "signature",
}
DOOR_COMMAND_FIELDS = COMMON_FIELDS | {"doorNo"}
CAPTURE_COMMAND_FIELDS = COMMON_FIELDS | {"channel"}
SUPPORTED_COMMAND_TYPES = {"door.open", "camera.capture"}


class CommandRejected(ValueError):
    def __init__(
        self,
        reason: str,
        command_id: str | None = None,
        authenticated: bool = False,
        command_type: str | None = None,
    ) -> None:
        super().__init__(reason)
        self.reason = reason
        self.command_id = command_id
        self.authenticated = authenticated
        self.command_type = command_type


@dataclass(frozen=True)
class ValidatedCommand:
    command_id: str
    command_type: str
    door_no: int | None = None
    channel: int | None = None


def canonical_command_bytes(command: dict[str, Any]) -> bytes:
    unsigned = {key: value for key, value in command.items() if key != "signature"}
    return json.dumps(
        unsigned,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
        allow_nan=False,
    ).encode("utf-8")


def calculate_signature(command: dict[str, Any], secret: str) -> str:
    if len(secret) < 16:
        raise ValueError("远程命令密钥至少需要 16 个字符")
    return hmac.new(
        secret.encode("utf-8"),
        canonical_command_bytes(command),
        hashlib.sha256,
    ).hexdigest()


def sign_command(command: dict[str, Any], secret: str) -> dict[str, Any]:
    signed = dict(command)
    signed["signature"] = calculate_signature(signed, secret)
    return signed


class CommandValidator:
    def __init__(
        self,
        device_key: str,
        store: OutboxStore,
        now_provider=lambda: datetime.now(timezone.utc),
    ) -> None:
        self._device_key = device_key
        self._store = store
        self._now_provider = now_provider

    def validate(
        self,
        payload: bytes,
        secret: str,
        remote_enabled: bool,
        remote_capture_enabled: bool = False,
    ) -> ValidatedCommand:
        command = decode_object(payload)
        command_id_value = command.get("commandId")
        command_id = command_id_value if isinstance(command_id_value, str) else None
        command_type_value = command.get("type")
        command_type = (
            command_type_value if isinstance(command_type_value, str) else None
        )

        if len(secret) < 16:
            raise CommandRejected(
                "网关没有配置有效的远程命令密钥",
                command_id,
                command_type=command_type,
            )
        signature = command.get("signature")
        if not isinstance(signature, str):
            raise CommandRejected(
                "缺少 HMAC 签名", command_id, command_type=command_type
            )
        expected = calculate_signature(command, secret)
        if not hmac.compare_digest(signature.lower(), expected):
            raise CommandRejected(
                "HMAC 签名错误", command_id, command_type=command_type
            )

        # 只有通过 HMAC 后，后续拒绝结果才允许占用 commandId。
        authenticated = True
        schema_version = command.get("schemaVersion")
        if (
            not isinstance(schema_version, int)
            or isinstance(schema_version, bool)
            or schema_version != 1
        ):
            raise CommandRejected(
                "不支持的命令 schemaVersion",
                command_id,
                authenticated,
                command_type,
            )
        if command_type not in SUPPORTED_COMMAND_TYPES:
            raise CommandRejected(
                "只允许 door.open 或 camera.capture 命令",
                command_id,
                authenticated,
                command_type,
            )
        expected_fields = (
            DOOR_COMMAND_FIELDS
            if command_type == "door.open"
            else CAPTURE_COMMAND_FIELDS
        )
        if set(command) != expected_fields:
            raise CommandRejected(
                "命令字段不完整或包含未知字段",
                command_id,
                authenticated,
                command_type,
            )
        if command.get("deviceKey") != self._device_key:
            raise CommandRejected(
                "命令目标设备不匹配",
                command_id,
                authenticated,
                command_type,
            )
        if command_type == "door.open":
            if not remote_enabled:
                raise CommandRejected(
                    "网关尚未启用 MQTT 远程开门",
                    command_id,
                    authenticated,
                    command_type,
                )
            door_no = command.get("doorNo")
            if (
                not isinstance(door_no, int)
                or isinstance(door_no, bool)
                or door_no != 1
            ):
                raise CommandRejected(
                    "当前只允许控制 1 号门",
                    command_id,
                    authenticated,
                    command_type,
                )
        else:
            if not remote_capture_enabled:
                raise CommandRejected(
                    "网关尚未启用 MQTT 远程抓拍",
                    command_id,
                    authenticated,
                    command_type,
                )
            channel = command.get("channel")
            if (
                not isinstance(channel, int)
                or isinstance(channel, bool)
                or channel != 1
            ):
                raise CommandRejected(
                    "当前只允许抓拍 1 号通道",
                    command_id,
                    authenticated,
                    command_type,
                )

        try:
            uuid.UUID(command_id or "")
        except ValueError as exception:
            raise CommandRejected(
                "commandId 必须是 UUID",
                command_id,
                authenticated,
                command_type,
            ) from exception
        nonce = command.get("nonce")
        if not isinstance(nonce, str) or len(nonce) < 16:
            raise CommandRejected(
                "nonce 至少需要 16 个字符",
                command_id,
                authenticated,
                command_type,
            )

        try:
            requested = self._parse_time(command.get("requestedAt"), "requestedAt")
            expires = self._parse_time(command.get("expiresAt"), "expiresAt")
        except CommandRejected as exception:
            raise CommandRejected(
                exception.reason,
                command_id,
                authenticated,
                command_type,
            ) from exception
        now = self._now_provider()
        if requested > now + timedelta(seconds=5):
            raise CommandRejected(
                "命令时间来自未来", command_id, authenticated, command_type
            )
        if expires <= now:
            raise CommandRejected(
                "命令已经过期", command_id, authenticated, command_type
            )
        if expires <= requested or expires - requested > timedelta(seconds=30):
            raise CommandRejected(
                "命令有效期必须大于 0 且不超过 30 秒",
                command_id,
                authenticated,
                command_type,
            )
        if self._store.command_result(command_id) is not None:
            raise CommandRejected(
                "commandId 已经处理，拒绝重放",
                command_id,
                authenticated,
                command_type,
            )
        return ValidatedCommand(
            command_id=command_id,
            command_type=command_type,
            door_no=1 if command_type == "door.open" else None,
            channel=1 if command_type == "camera.capture" else None,
        )

    @staticmethod
    def _parse_time(value: object, name: str) -> datetime:
        if not isinstance(value, str):
            raise CommandRejected(f"{name} 必须是 UTC 时间文本")
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exception:
            raise CommandRejected(f"{name} 格式不正确") from exception
        if parsed.tzinfo is None:
            raise CommandRejected(f"{name} 必须包含时区")
        return parsed.astimezone(timezone.utc)


def build_command_result(
    command_id: str | None,
    device_key: str,
    status: str,
    message: str,
    error_code: int | None = None,
    command_type: str = "door.open",
    details: dict[str, Any] | None = None,
) -> bytes:
    payload: dict[str, Any] = {
        "schemaVersion": 1,
        "commandId": command_id,
        "deviceKey": device_key,
        "type": command_type,
        "status": status,
        "message": message,
        "errorCode": error_code,
        "completedAt": datetime.now(timezone.utc)
        .isoformat()
        .replace("+00:00", "Z"),
    }
    if details:
        payload["details"] = details
    return encode_json(payload)
