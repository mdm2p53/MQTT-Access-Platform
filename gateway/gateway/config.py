"""网关配置模型与非敏感配置持久化。

密码、证书私钥内容和远程命令密钥只保存在内存，绝不写入 settings.json。
"""

from __future__ import annotations

import ipaddress
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gateway.messaging.topics import validate_exact_topic


PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = PROJECT_ROOT.parent
DEFAULT_SDK_DIR = WORKSPACE_ROOT / "vendor" / "hikvision-sdk"
DEFAULT_CERT_DIR = WORKSPACE_ROOT / "backend" / "local-certs"
SETTINGS_PATH = PROJECT_ROOT / "config" / "settings.json"
RUNTIME_DIR = PROJECT_ROOT / "runtime"


@dataclass(frozen=True)
class DeviceConfig:
    """登录一台海康门禁设备所需的配置。"""

    ip: str = "192.0.2.10"
    port: int = 8000
    username: str = "example-user"
    password: str = field(default="", repr=False)
    sdk_dir: Path = DEFAULT_SDK_DIR

    def validate(self) -> None:
        try:
            ipaddress.ip_address(self.ip)
        except ValueError as exception:
            raise ValueError("设备 IP 地址格式不正确") from exception
        if not 1 <= self.port <= 65535:
            raise ValueError("设备端口必须在 1 到 65535 之间")
        if not self.username.strip():
            raise ValueError("设备用户名不能为空")
        if not self.password:
            raise ValueError("设备密码不能为空")
        if not self.sdk_dir.is_dir():
            raise ValueError(f"SDK 目录不存在：{self.sdk_dir}")


@dataclass(frozen=True)
class BrokerConfig:
    """连接现有 Java Broker 的 MQTT 3.1.1/mTLS 配置。"""

    host: str = "127.0.0.1"
    port: int = 8883
    username: str = ""
    password: str = field(default="", repr=False)
    ca_certificate: Path = DEFAULT_CERT_DIR / "ca.crt.pem"
    client_certificate: Path = DEFAULT_CERT_DIR / "client-a.crt.pem"
    client_private_key: Path = DEFAULT_CERT_DIR / "client-a.key.pem"
    private_key_password: str = field(default="", repr=False)
    keepalive_seconds: int = 60

    def validate(self) -> None:
        if not self.host.strip():
            raise ValueError("Broker 地址不能为空")
        if self.port != 8883:
            raise ValueError("当前 Java Broker 只有 8883 允许发布消息")
        if not self.username.strip():
            raise ValueError("MQTT 用户名不能为空")
        if not self.password:
            raise ValueError("MQTT 密码不能为空")
        for label, path in (
            ("CA 证书", self.ca_certificate),
            ("客户端证书", self.client_certificate),
            ("客户端私钥", self.client_private_key),
        ):
            if not path.is_file():
                raise ValueError(f"{label}不存在：{path}")
        if not 10 <= self.keepalive_seconds <= 3600:
            raise ValueError("Keep Alive 必须在 10 到 3600 秒之间")


@dataclass(frozen=True)
class GatewayConfig:
    """一次网关运行所需的完整配置。"""

    device: DeviceConfig
    broker: BrokerConfig
    include_picture: bool = True
    command_secret: str = field(default="", repr=False)
    custom_subscriptions: tuple[str, ...] = ()
    access_event_publish_topic: str = ""

    def validate(self) -> None:
        self.device.validate()
        self.broker.validate()
        normalized = tuple(
            validate_exact_topic(topic) for topic in self.custom_subscriptions
        )
        if len(set(normalized)) != len(normalized):
            raise ValueError("自选订阅中不能包含重复 Topic")
        if self.access_event_publish_topic.strip():
            validate_exact_topic(self.access_event_publish_topic)


class SettingsStore:
    """只保存可公开配置；敏感字段每次启动都要求用户重新输入。"""

    def __init__(self, path: Path = SETTINGS_PATH) -> None:
        self._path = path

    def load(self) -> dict[str, Any]:
        if not self._path.is_file():
            return {}
        try:
            value = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return value if isinstance(value, dict) else {}

    def save(self, config: GatewayConfig) -> None:
        """写入非敏感字段，不序列化任何 password 或 command_secret。"""

        payload = {
            "device": {
                "ip": config.device.ip,
                "port": config.device.port,
                "username": config.device.username,
                "sdk_dir": str(config.device.sdk_dir),
            },
            "broker": {
                "host": config.broker.host,
                "port": config.broker.port,
                "username": config.broker.username,
                "ca_certificate": str(config.broker.ca_certificate),
                "client_certificate": str(config.broker.client_certificate),
                "client_private_key": str(config.broker.client_private_key),
                "keepalive_seconds": config.broker.keepalive_seconds,
            },
            "include_picture": config.include_picture,
            "custom_subscriptions": list(config.custom_subscriptions),
            "access_event_publish_topic": config.access_event_publish_topic,
        }
        self._write(payload)

    def save_custom_subscriptions(self, topics: tuple[str, ...]) -> None:
        """单独保存非敏感的自选 Topic，不接触界面中的密码字段。"""

        normalized = tuple(validate_exact_topic(topic) for topic in topics)
        payload = self.load()
        payload["custom_subscriptions"] = list(dict.fromkeys(normalized))
        self._write(payload)

    def save_access_event_publish_topic(self, topic: str) -> None:
        """保存可公开的门禁事件发布 Topic；空字符串表示使用系统默认值。"""

        normalized = validate_exact_topic(topic) if topic.strip() else ""
        payload = self.load()
        payload["access_event_publish_topic"] = normalized
        self._write(payload)

    def _write(self, payload: dict[str, Any]) -> None:
        """使用同目录临时文件替换，避免异常退出留下半截 JSON。"""

        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(self._path)


def get_nested(
    mapping: dict[str, Any],
    section: str,
    key: str,
    default: Any,
) -> Any:
    """让 UI 安全读取可能缺字段或类型错误的 settings.json。"""

    section_value = mapping.get(section)
    if not isinstance(section_value, dict):
        return default
    return section_value.get(key, default)
