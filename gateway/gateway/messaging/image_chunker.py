"""抓拍图压缩、Base64 编码与小报文分片。"""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass
from io import BytesIO

from gateway.messaging.json_codec import encode_json


MAX_EDGE = 640
MAX_JPEG_BYTES = 96 * 1024
# 96 KiB JPEG 的Base64最大为128 KiB，因此通常只生成一个图片消息。
# 仍保留分片机制，方便未来放宽图片尺寸后安全退化为多片发送。
BASE64_CHUNK_CHARACTERS = 128 * 1024


class ImageProcessingError(RuntimeError):
    pass


@dataclass(frozen=True)
class ImageChunks:
    metadata: dict[str, object]
    payloads: tuple[bytes, ...]
    normalized_jpeg: bytes


class ImageChunker:
    """把图片转换成不超过256 KiB Broker上限的JSON消息序列。"""

    def normalize_and_chunk(self, event_id: str, image_bytes: bytes) -> ImageChunks:
        return self._normalize_and_chunk(
            image_bytes,
            {
                "schemaVersion": 1,
                "eventId": event_id,
                "imageId": event_id,
            },
        )

    def normalize_capture_and_chunk(
        self,
        capture_id: str,
        image_bytes: bytes,
        device_key: str,
        channel: int,
        requested_by: str,
        captured_at: str,
    ) -> ImageChunks:
        """生成主动抓拍专用分片，不把它伪装成门禁事件图片。"""

        return self._normalize_and_chunk(
            image_bytes,
            {
                "schemaVersion": 1,
                "captureId": capture_id,
                "imageId": capture_id,
                "deviceKey": device_key,
                "channel": channel,
                "requestedBy": requested_by,
                "capturedAt": captured_at,
            },
        )

    def _normalize_and_chunk(
        self,
        image_bytes: bytes,
        envelope: dict[str, object],
    ) -> ImageChunks:
        if not image_bytes:
            raise ImageProcessingError("抓拍图为空")
        normalized = self._normalize_jpeg(image_bytes)
        digest = hashlib.sha256(normalized).hexdigest()
        encoded = base64.b64encode(normalized).decode("ascii")
        pieces = tuple(
            encoded[index : index + BASE64_CHUNK_CHARACTERS]
            for index in range(0, len(encoded), BASE64_CHUNK_CHARACTERS)
        )
        payloads: list[bytes] = []
        for index, piece in enumerate(pieces):
            payload = dict(envelope)
            payload.update(
                {
                    "mimeType": "image/jpeg",
                    "encoding": "base64",
                    "chunkIndex": index,
                    "chunkCount": len(pieces),
                    "originalBytes": len(image_bytes),
                    "transmittedBytes": len(normalized),
                    "sha256": digest,
                    "data": piece,
                }
            )
            payloads.append(
                encode_json(payload)
            )
        metadata: dict[str, object] = {
            "status": "included",
            "mimeType": "image/jpeg",
            "encoding": "base64-chunks",
            "originalBytes": len(image_bytes),
            "transmittedBytes": len(normalized),
            "chunkCount": len(payloads),
            "sha256": digest,
        }
        return ImageChunks(metadata, tuple(payloads), normalized)

    def _normalize_jpeg(self, image_bytes: bytes) -> bytes:
        try:
            from PIL import Image, UnidentifiedImageError
        except ImportError as exception:
            raise ImageProcessingError(
                "缺少 Pillow，无法处理抓拍图；请先安装 requirements.txt"
            ) from exception

        try:
            with Image.open(BytesIO(image_bytes)) as source:
                source.load()
                image = source.convert("RGB")
        except (OSError, UnidentifiedImageError) as exception:
            raise ImageProcessingError("抓拍数据不是受支持的图片") from exception

        image.thumbnail((MAX_EDGE, MAX_EDGE), Image.Resampling.LANCZOS)
        working = image
        for scale_round in range(5):
            for quality in (80, 70, 60, 50, 40, 30):
                output = BytesIO()
                working.save(
                    output,
                    format="JPEG",
                    quality=quality,
                    optimize=True,
                )
                value = output.getvalue()
                if len(value) <= MAX_JPEG_BYTES:
                    return value
            width = max(160, int(working.width * 0.8))
            height = max(160, int(working.height * 0.8))
            if (width, height) == working.size:
                break
            working = working.resize(
                (width, height),
                Image.Resampling.LANCZOS,
            )
        raise ImageProcessingError("抓拍图压缩后仍超过 96 KiB，已停止发送图片")
