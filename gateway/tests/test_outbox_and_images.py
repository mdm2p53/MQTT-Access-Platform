from __future__ import annotations

import base64
import hashlib
import json
import unittest
from io import BytesIO
from unittest.mock import patch

from gateway.domain import OutboxMessage
from gateway.messaging.image_chunker import ImageChunker
from gateway.messaging.json_codec import (
    MAX_APPLICATION_PAYLOAD_BYTES,
    MQTT_MAX_PACKET_BYTES,
)
from gateway.messaging.outbox import OutboxStore


class OutboxTests(unittest.TestCase):
    def setUp(self) -> None:
        self.store = OutboxStore(":memory:")

    def tearDown(self) -> None:
        self.store.close()

    def test_outbox_is_ordered_and_deduplicated(self) -> None:
        inserted = self.store.enqueue_many(
            (
                OutboxMessage("topic/a", b"one", "key-1"),
                OutboxMessage("topic/a", b"two", "key-2"),
                OutboxMessage("topic/a", b"duplicate", "key-1"),
            )
        )
        self.assertEqual(2, inserted)
        first = self.store.next_pending()
        self.assertEqual(b"one", first.payload)
        self.store.mark_sent(first.record_id)
        second = self.store.next_pending()
        self.assertEqual(b"two", second.payload)


class ImageTests(unittest.TestCase):
    def test_image_is_sent_in_one_256_kib_payload(self) -> None:
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow 尚未安装")
        source = BytesIO()
        # 噪声图不容易被压成一个极小文件，可覆盖接近上限的真实图片。
        Image.effect_noise((900, 700), 100).convert("RGB").save(source, "PNG")
        chunks = ImageChunker().normalize_and_chunk("event-1", source.getvalue())
        decoded_payloads = [json.loads(item.decode("utf-8")) for item in chunks.payloads]
        reassembled = base64.b64decode(
            "".join(item["data"] for item in decoded_payloads)
        )
        self.assertEqual(chunks.normalized_jpeg, reassembled)
        self.assertEqual(
            chunks.metadata["sha256"],
            hashlib.sha256(reassembled).hexdigest(),
        )
        self.assertTrue(
            all(len(item) < MAX_APPLICATION_PAYLOAD_BYTES for item in chunks.payloads)
        )
        # Topic最多255字节，再预留8字节给长度字段和固定头，仍不能超过Broker上限。
        self.assertTrue(
            all(
                len(item) + 255 + 8 < MQTT_MAX_PACKET_BYTES
                for item in chunks.payloads
            )
        )
        self.assertLessEqual(len(reassembled), 96 * 1024)
        self.assertEqual(1, len(chunks.payloads))

    def test_smaller_configured_chunk_size_still_reassembles(self) -> None:
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow 尚未安装")
        source = BytesIO()
        Image.effect_noise((640, 480), 100).convert("RGB").save(source, "PNG")
        with patch(
            "gateway.messaging.image_chunker.BASE64_CHUNK_CHARACTERS",
            2000,
        ):
            chunks = ImageChunker().normalize_and_chunk(
                "event-fallback",
                source.getvalue(),
            )
        decoded_payloads = [
            json.loads(item.decode("utf-8")) for item in chunks.payloads
        ]
        reassembled = base64.b64decode(
            "".join(item["data"] for item in decoded_payloads)
        )
        self.assertGreater(len(chunks.payloads), 1)
        self.assertEqual(chunks.normalized_jpeg, reassembled)

    def test_active_capture_chunks_have_capture_schema(self) -> None:
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow 尚未安装")
        source = BytesIO()
        Image.new("RGB", (320, 240), "navy").save(source, "JPEG")
        chunks = ImageChunker().normalize_capture_and_chunk(
            capture_id="capture-1",
            image_bytes=source.getvalue(),
            device_key="0123456789abcdef",
            channel=1,
            requested_by="mqtt",
            captured_at="2026-08-11T08:00:00Z",
        )
        payloads = [json.loads(item.decode("utf-8")) for item in chunks.payloads]
        self.assertTrue(all(item["captureId"] == "capture-1" for item in payloads))
        self.assertTrue(all("eventId" not in item for item in payloads))
        self.assertTrue(
            all(len(item) < MAX_APPLICATION_PAYLOAD_BYTES for item in chunks.payloads)
        )
        self.assertEqual(1, len(chunks.payloads))


if __name__ == "__main__":
    unittest.main()
