from __future__ import annotations

import threading
import unittest
from types import SimpleNamespace

from gateway.messaging.mqtt_gateway import MqttGateway
from gateway.messaging.topics import DeviceTopics, validate_exact_topic


class FakeMqttClient:
    def __init__(self) -> None:
        self.subscribe_calls: list[list[tuple[str, int]]] = []
        self.unsubscribe_calls: list[str] = []

    def subscribe(self, subscriptions):
        self.subscribe_calls.append(list(subscriptions))
        return 0, len(self.subscribe_calls)

    def unsubscribe(self, topic: str):
        self.unsubscribe_calls.append(topic)
        return 0, len(self.unsubscribe_calls)


class SubscriptionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.topics = DeviceTopics.for_device("0123456789abcdef")
        self.commands: list[bytes] = []
        self.messages: list[tuple[str, bytes]] = []
        self.statuses: list[tuple[str, str]] = []
        self.client = FakeMqttClient()

        # 绕过真实 Paho 构造和 TLS，仅测试本类的订阅状态与消息分流。
        self.gateway = object.__new__(MqttGateway)
        self.gateway._mqtt = SimpleNamespace(MQTT_ERR_SUCCESS=0)
        self.gateway._topics = self.topics
        self.gateway._command_sink = self.commands.append
        self.gateway._message_sink = lambda topic, payload: self.messages.append(
            (topic, payload)
        )
        self.gateway._status_sink = lambda component, text: self.statuses.append(
            (component, text)
        )
        self.gateway._connected = threading.Event()
        self.gateway._custom_topics_lock = threading.RLock()
        self.gateway._custom_topics = set()
        self.gateway._client = self.client

    def test_exact_topic_validation(self) -> None:
        self.assertEqual("demo/topic", validate_exact_topic(" demo/topic "))
        for invalid in ("", "demo/+", "demo/#", "demo/\x00topic", "汉" * 86):
            with self.subTest(topic=invalid):
                with self.assertRaises(ValueError):
                    validate_exact_topic(invalid)

    def test_add_remove_and_reconnect_subscription(self) -> None:
        topic = "demo/access/event/v1"
        self.gateway._connected.set()
        self.assertTrue(self.gateway.add_subscription(topic))
        self.assertFalse(self.gateway.add_subscription(topic))
        self.assertEqual([[(topic, 0)]], self.client.subscribe_calls)
        self.assertEqual((topic,), self.gateway.custom_topics)

        self.assertTrue(self.gateway.remove_subscription(topic))
        self.assertFalse(self.gateway.remove_subscription(topic))
        self.assertEqual([topic], self.client.unsubscribe_calls)

        self.gateway._custom_topics.add(topic)
        self.gateway._on_connect(self.client, None, None, 0, None)
        self.assertEqual(
            [(self.topics.command, 0), (topic, 0)],
            self.client.subscribe_calls[-1],
        )

    def test_command_and_custom_messages_use_different_sinks(self) -> None:
        topic = "demo/custom/v1"
        self.gateway._custom_topics.add(topic)
        self.gateway._on_message(
            None,
            None,
            SimpleNamespace(topic=topic, payload=b"custom"),
        )
        self.gateway._on_message(
            None,
            None,
            SimpleNamespace(topic=self.topics.command, payload=b"command"),
        )
        self.assertEqual([(topic, b"custom")], self.messages)
        self.assertEqual([b"command"], self.commands)

    def test_command_topic_cannot_be_manually_managed(self) -> None:
        with self.assertRaisesRegex(ValueError, "自动订阅"):
            self.gateway.add_subscription(self.topics.command)
        with self.assertRaisesRegex(ValueError, "不能取消"):
            self.gateway.remove_subscription(self.topics.command)


if __name__ == "__main__":
    unittest.main()
