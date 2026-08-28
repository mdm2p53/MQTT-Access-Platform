"""Paho MQTT 3.1.1/mTLS 客户端封装。"""

from __future__ import annotations

import logging
import ssl
import threading
from collections.abc import Callable

from gateway.config import BrokerConfig
from gateway.messaging.topics import (
    DeviceTopics,
    build_client_id,
    validate_exact_topic,
)


LOGGER = logging.getLogger(__name__)


class MqttDependencyError(RuntimeError):
    pass


class MqttGateway:
    """负责连接、精确 Topic 订阅和发送已编码 Payload。"""

    def __init__(
        self,
        config: BrokerConfig,
        device_key: str,
        topics: DeviceTopics,
        command_sink: Callable[[bytes], None],
        message_sink: Callable[[str, bytes], None],
        status_sink: Callable[[str, str], None],
        custom_topics: tuple[str, ...] = (),
    ) -> None:
        try:
            import paho.mqtt.client as mqtt
        except ImportError as exception:
            raise MqttDependencyError(
                "缺少 paho-mqtt；尚未安装 requirements.txt"
            ) from exception

        self._mqtt = mqtt
        self._config = config
        self._topics = topics
        self._command_sink = command_sink
        self._message_sink = message_sink
        self._status_sink = status_sink
        self._connected = threading.Event()
        self._custom_topics_lock = threading.RLock()
        normalized_custom_topics = (
            validate_exact_topic(topic) for topic in custom_topics
        )
        self._custom_topics = {
            topic for topic in normalized_custom_topics if topic != topics.command
        }
        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=build_client_id(device_key),
            clean_session=True,
            protocol=mqtt.MQTTv311,
        )
        self._client.username_pw_set(config.username, config.password)
        self._client.tls_set(
            ca_certs=str(config.ca_certificate),
            certfile=str(config.client_certificate),
            keyfile=str(config.client_private_key),
            cert_reqs=ssl.CERT_REQUIRED,
            tls_version=ssl.PROTOCOL_TLS_CLIENT,
            keyfile_password=config.private_key_password or None,
        )
        self._client.tls_insecure_set(False)
        self._client.reconnect_delay_set(min_delay=1, max_delay=60)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    def start(self) -> None:
        self._client.connect_async(
            self._config.host,
            self._config.port,
            self._config.keepalive_seconds,
        )
        self._client.loop_start()
        self._status_sink("mqtt", "正在连接")

    def stop(self) -> None:
        try:
            if self.connected:
                self._client.disconnect()
        finally:
            self._client.loop_stop()
            self._connected.clear()

    def publish(self, topic: str, payload: bytes) -> None:
        if not self.connected:
            raise ConnectionError("MQTT 尚未连接")
        result = self._client.publish(
            topic=topic,
            payload=payload,
            qos=0,
            retain=False,
        )
        if result.rc != self._mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError(f"Paho publish 返回错误码 {result.rc}")
        result.wait_for_publish(timeout=5)
        if not result.is_published():
            raise TimeoutError("等待 Paho 完成网络发送超时")

    @property
    def custom_topics(self) -> tuple[str, ...]:
        """返回稳定快照，避免调用者直接接触回调线程正在使用的集合。"""

        with self._custom_topics_lock:
            return tuple(sorted(self._custom_topics))

    def add_subscription(self, topic: str) -> bool:
        """记录一个自选精确 Topic；已连接时立即提交 SUBSCRIBE。"""

        normalized = validate_exact_topic(topic)
        if normalized == self._topics.command:
            raise ValueError("命令 Topic 由系统自动订阅，无需重复添加")
        with self._custom_topics_lock:
            if normalized in self._custom_topics:
                return False
            self._custom_topics.add(normalized)

        if self.connected:
            try:
                self._submit_subscribe((normalized,))
            except Exception:
                with self._custom_topics_lock:
                    self._custom_topics.discard(normalized)
                raise
        LOGGER.info("已添加自选订阅：%s", normalized)
        return True

    def remove_subscription(self, topic: str) -> bool:
        """移除一个自选 Topic；命令 Topic 永远不会由此方法取消。"""

        normalized = validate_exact_topic(topic)
        if normalized == self._topics.command:
            raise ValueError("命令 Topic 是网关安全控制通道，不能取消")
        with self._custom_topics_lock:
            if normalized not in self._custom_topics:
                return False
            self._custom_topics.remove(normalized)

        if self.connected:
            result, message_id = self._client.unsubscribe(normalized)
            if result != self._mqtt.MQTT_ERR_SUCCESS:
                with self._custom_topics_lock:
                    self._custom_topics.add(normalized)
                raise ConnectionError(f"Paho unsubscribe 返回错误码 {result}")
            LOGGER.info("已提交取消订阅：%s，mid=%s", normalized, message_id)
        return True

    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        del userdata, flags, properties
        failed = bool(getattr(reason_code, "is_failure", reason_code != 0))
        if failed:
            self._connected.clear()
            self._status_sink("mqtt", f"连接被拒绝：{reason_code}")
            return
        self._connected.set()
        with self._custom_topics_lock:
            custom_topics = tuple(sorted(self._custom_topics))
        try:
            message_id = self._submit_subscribe(
                (self._topics.command, *custom_topics),
                client=client,
            )
        except ConnectionError as exception:
            self._status_sink("mqtt", f"Topic 订阅失败：{exception}")
            return
        LOGGER.info(
            "MQTT 已连接并订阅命令 Topic及%s个自选Topic，mid=%s",
            len(custom_topics),
            message_id,
        )
        self._status_sink("mqtt", "已连接")
        self._status_sink("subscription", f"已恢复 {len(custom_topics)} 个自选订阅")

    def _on_disconnect(
        self,
        client,
        userdata,
        disconnect_flags,
        reason_code,
        properties,
    ) -> None:
        del client, userdata, disconnect_flags, properties
        self._connected.clear()
        self._status_sink("mqtt", f"已断开：{reason_code}")

    def _on_message(self, client, userdata, message) -> None:
        del client, userdata
        payload = bytes(message.payload)
        if message.topic == self._topics.command:
            try:
                self._command_sink(payload)
            except Exception:
                LOGGER.exception("命令进入应用队列失败")
            return

        with self._custom_topics_lock:
            expected = message.topic in self._custom_topics
        if not expected:
            LOGGER.warning("忽略未登记的 Topic：%s", message.topic)
            return
        try:
            self._message_sink(message.topic, payload)
        except Exception:
            LOGGER.exception("自选订阅消息进入应用层失败，topic=%s", message.topic)

    def _submit_subscribe(
        self,
        topics: tuple[str, ...],
        client=None,
    ) -> int:
        """把多个精确 Topic 合并进一次 QoS 0 SUBSCRIBE。"""

        target = client or self._client
        subscriptions = [(topic, 0) for topic in dict.fromkeys(topics)]
        result, message_id = target.subscribe(subscriptions)
        if result != self._mqtt.MQTT_ERR_SUCCESS:
            raise ConnectionError(f"Paho subscribe 返回错误码 {result}")
        return int(message_id)
