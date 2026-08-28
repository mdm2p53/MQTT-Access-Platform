"""当前 Broker 不支持通配符匹配，因此集中生成全部精确 Topic。"""

from __future__ import annotations

from dataclasses import dataclass


MAX_EXACT_TOPIC_BYTES = 255


def validate_exact_topic(topic: str) -> str:
    """校验当前 Java Broker 能处理的 QoS 0 精确 Topic。"""

    if not isinstance(topic, str):
        raise ValueError("Topic 必须是文本")
    normalized = topic.strip()
    if not normalized:
        raise ValueError("Topic 不能为空")
    if "\x00" in normalized:
        raise ValueError("Topic 不能包含空字符")
    if "+" in normalized or "#" in normalized:
        raise ValueError("当前 Broker 只支持精确 Topic，不能使用 + 或 #")
    if len(normalized) > MAX_EXACT_TOPIC_BYTES:
        raise ValueError("Topic 长度不能超过 255 个字符")
    if len(normalized.encode("utf-8")) > MAX_EXACT_TOPIC_BYTES:
        raise ValueError("Topic 的 UTF-8 编码不能超过 255 字节")
    return normalized


@dataclass(frozen=True)
class DeviceTopics:
    access_event: str
    access_image: str
    access_status: str
    camera_capture: str
    camera_capture_result: str
    gateway_status: str
    command: str
    command_result: str

    @classmethod
    def for_device(cls, device_key: str) -> "DeviceTopics":
        if len(device_key) != 16 or any(
            character not in "0123456789abcdef" for character in device_key
        ):
            raise ValueError("deviceKey 必须是 16 位小写十六进制字符")
        prefix = f"hikvision/{device_key}"
        return cls(
            access_event=f"{prefix}/access/event/v1",
            access_image=f"{prefix}/access/image/v1",
            access_status=f"{prefix}/access/status/v1",
            camera_capture=f"{prefix}/camera/capture/v1",
            camera_capture_result=f"{prefix}/camera/capture/result/v1",
            gateway_status=f"{prefix}/gateway/status/v1",
            command=f"{prefix}/command/v1",
            command_result=f"{prefix}/command/result/v1",
        )


def resolve_access_event_publish_topic(
    topics: DeviceTopics,
    configured_topic: str,
) -> str:
    """解析门禁事件发布 Topic，并阻止它占用其他系统通道。"""

    if not configured_topic.strip():
        return topics.access_event
    resolved = validate_exact_topic(configured_topic)
    reserved = {
        topics.access_image,
        topics.access_status,
        topics.camera_capture,
        topics.camera_capture_result,
        topics.gateway_status,
        topics.command,
        topics.command_result,
    }
    if resolved in reserved:
        raise ValueError("门禁事件发布 Topic 不能使用图片、状态或命令系统 Topic")
    return resolved


def build_client_id(device_key: str) -> str:
    client_id = f"hikgw-{device_key}"
    if len(client_id.encode("utf-8")) > 23:
        raise ValueError("MQTT Client ID 超过当前 Broker 的 23 字节限制")
    return client_id
