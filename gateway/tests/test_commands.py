from __future__ import annotations

import json
import unittest
import uuid
from datetime import datetime, timedelta, timezone

from gateway.messaging.commands import (
    CommandRejected,
    CommandValidator,
    sign_command,
)
from gateway.messaging.outbox import OutboxStore


class CommandTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 8, 11, 8, 0, tzinfo=timezone.utc)
        self.secret = "correct-horse-battery-staple"
        self.device_key = "0123456789abcdef"
        self.store = OutboxStore(":memory:")
        self.validator = CommandValidator(
            self.device_key,
            self.store,
            now_provider=lambda: self.now,
        )

    def tearDown(self) -> None:
        self.store.close()

    def command(self) -> dict[str, object]:
        return {
            "schemaVersion": 1,
            "commandId": str(uuid.uuid4()),
            "type": "door.open",
            "deviceKey": self.device_key,
            "doorNo": 1,
            "requestedAt": self.now.isoformat().replace("+00:00", "Z"),
            "expiresAt": (self.now + timedelta(seconds=20))
            .isoformat()
            .replace("+00:00", "Z"),
            "nonce": "0123456789abcdef",
        }

    def capture_command(self) -> dict[str, object]:
        command = self.command()
        command["type"] = "camera.capture"
        command.pop("doorNo")
        command["channel"] = 1
        return command

    @staticmethod
    def encode(value: dict[str, object]) -> bytes:
        return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()

    def test_valid_signed_command(self) -> None:
        signed = sign_command(self.command(), self.secret)
        validated = self.validator.validate(
            self.encode(signed), self.secret, remote_enabled=True
        )
        self.assertEqual(1, validated.door_no)

    def test_wrong_signature_is_rejected(self) -> None:
        signed = sign_command(self.command(), self.secret)
        command_id = str(signed["commandId"])
        signed["signature"] = "0" * 64
        with self.assertRaisesRegex(CommandRejected, "签名错误") as raised:
            self.validator.validate(
                self.encode(signed), self.secret, remote_enabled=True
            )
        self.assertFalse(raised.exception.authenticated)
        self.assertIsNone(self.store.command_result(command_id))

    def test_expired_command_is_rejected(self) -> None:
        command = self.command()
        command["requestedAt"] = (self.now - timedelta(seconds=40)).isoformat()
        command["expiresAt"] = (self.now - timedelta(seconds=10)).isoformat()
        signed = sign_command(command, self.secret)
        with self.assertRaisesRegex(CommandRejected, "已经过期"):
            self.validator.validate(
                self.encode(signed), self.secret, remote_enabled=True
            )

    def test_processed_command_cannot_replay(self) -> None:
        signed = sign_command(self.command(), self.secret)
        command_id = str(signed["commandId"])
        self.store.remember_command(command_id, b"{}")
        with self.assertRaisesRegex(CommandRejected, "拒绝重放"):
            self.validator.validate(
                self.encode(signed), self.secret, remote_enabled=True
            )

    def test_remote_disabled_is_rejected(self) -> None:
        signed = sign_command(self.command(), self.secret)
        with self.assertRaisesRegex(CommandRejected, "尚未启用") as raised:
            self.validator.validate(
                self.encode(signed), self.secret, remote_enabled=False
            )
        self.assertTrue(raised.exception.authenticated)

    def test_valid_signed_capture_command(self) -> None:
        signed = sign_command(self.capture_command(), self.secret)
        validated = self.validator.validate(
            self.encode(signed),
            self.secret,
            remote_enabled=False,
            remote_capture_enabled=True,
        )
        self.assertEqual("camera.capture", validated.command_type)
        self.assertEqual(1, validated.channel)
        self.assertIsNone(validated.door_no)

    def test_capture_requires_its_own_enable_switch(self) -> None:
        signed = sign_command(self.capture_command(), self.secret)
        with self.assertRaisesRegex(CommandRejected, "远程抓拍"):
            self.validator.validate(
                self.encode(signed),
                self.secret,
                remote_enabled=True,
                remote_capture_enabled=False,
            )

    def test_capture_rejects_door_fields(self) -> None:
        command = self.capture_command()
        command["doorNo"] = 1
        signed = sign_command(command, self.secret)
        with self.assertRaisesRegex(CommandRejected, "字段"):
            self.validator.validate(
                self.encode(signed),
                self.secret,
                remote_enabled=False,
                remote_capture_enabled=True,
            )


if __name__ == "__main__":
    unittest.main()
