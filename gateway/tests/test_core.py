from __future__ import annotations

import ctypes
import unittest
from datetime import datetime, timezone

from gateway.device.event_parser import AccessEventParser
from gateway.device.native_types import (
    NET_DVR_ACS_ALARM_INFO,
    NET_DVR_ACS_EVENT_INFO,
    NET_DVR_ACS_WORK_STATUS_V50,
    NET_DVR_JPEGPARA,
    NET_DVR_JSON_DATA_CFG,
    NET_DVR_PREVIEWINFO,
    NET_DVR_SETUPALARM_PARAM,
    NET_DVR_USER_LOGIN_INFO,
    NET_DVR_XML_CONFIG_INPUT,
    NET_DVR_XML_CONFIG_OUTPUT,
)
from gateway.domain import DeviceIdentity, RawAccessAlarm, build_device_key
from gateway.messaging.json_codec import (
    MAX_APPLICATION_PAYLOAD_BYTES,
    PayloadTooLargeError,
    encode_json,
)
from gateway.messaging.topics import (
    DeviceTopics,
    build_client_id,
    resolve_access_event_publish_topic,
)


class CoreTests(unittest.TestCase):
    def setUp(self) -> None:
        serial = "DS-K1T671M-TEST-0001"
        self.identity = DeviceIdentity(
            serial_number=serial,
            model="DS-K1T671M",
            ip="192.0.2.10",
            device_key=build_device_key(serial),
        )

    def test_device_key_and_client_id_fit_broker_limit(self) -> None:
        self.assertEqual(16, len(self.identity.device_key))
        client_id = build_client_id(self.identity.device_key)
        self.assertLessEqual(len(client_id.encode("utf-8")), 23)

    def test_topics_are_exact_and_contain_no_wildcard(self) -> None:
        topics = DeviceTopics.for_device(self.identity.device_key)
        for topic in topics.__dict__.values():
            self.assertNotIn("+", topic)
            self.assertNotIn("#", topic)

    def test_access_event_publish_topic_can_be_customized_safely(self) -> None:
        topics = DeviceTopics.for_device(self.identity.device_key)
        self.assertEqual(
            topics.access_event,
            resolve_access_event_publish_topic(topics, ""),
        )
        self.assertEqual(
            "company/entrance/events/v1",
            resolve_access_event_publish_topic(
                topics,
                "company/entrance/events/v1",
            ),
        )
        for reserved in (
            topics.access_image,
            topics.access_status,
            topics.camera_capture,
            topics.camera_capture_result,
            topics.gateway_status,
            topics.command,
            topics.command_result,
        ):
            with self.subTest(topic=reserved):
                with self.assertRaises(ValueError):
                    resolve_access_event_publish_topic(topics, reserved)

    def test_event_parser_preserves_unknown_codes(self) -> None:
        raw = RawAccessAlarm(
            major_code=0xDEAD,
            minor_code=0xBEEF,
            device_time_parts=(2026, 8, 11, 12, 30, 0),
            time_is_utc=False,
            serial_no=42,
            door_no=1,
            card_reader_no=1,
            card_type=1,
            card_no_bytes=b"123456\x00",
            employee_no_numeric=7,
            employee_no_bytes=b"",
            verify_mode=15,
            picture_bytes=b"",
            picture_transfer_type=0,
            received_at="2026-08-11T04:30:01Z",
        )
        event = AccessEventParser().parse(raw, self.identity)
        self.assertEqual(0xDEAD, event.major_code)
        self.assertEqual(0xBEEF, event.minor_code)
        self.assertEqual(
            "未知门禁主类型（主码0xdead，次码0xbeef）",
            event.event_name,
        )
        self.assertEqual("123456", event.card_no)
        self.assertEqual("7", event.employee_no)
        self.assertEqual("2026-08-11T04:30:00Z", event.occurred_at)

    def test_face_event_payload_contains_chinese_name_and_raw_codes(self) -> None:
        raw = RawAccessAlarm(
            major_code=0x5,
            minor_code=0x4B,
            device_time_parts=(2026, 8, 11, 12, 30, 0),
            time_is_utc=False,
            serial_no=43,
            door_no=1,
            card_reader_no=1,
            card_type=0,
            card_no_bytes=b"",
            employee_no_numeric=8,
            employee_no_bytes=b"",
            verify_mode=15,
            picture_bytes=b"",
            picture_transfer_type=0,
            received_at="2026-08-11T04:30:01Z",
        )
        event = AccessEventParser().parse(raw, self.identity)
        payload = event.to_payload({"status": "not-included"})
        self.assertEqual("人脸认证通过", payload["eventName"])
        self.assertEqual(0x5, payload["majorCode"])
        self.assertEqual(0x4B, payload["minorCode"])

    def test_invalid_device_time_falls_back_to_receive_time(self) -> None:
        raw = RawAccessAlarm(
            major_code=1,
            minor_code=2,
            device_time_parts=(0, 0, 0, 0, 0, 0),
            time_is_utc=False,
            serial_no=1,
            door_no=1,
            card_reader_no=1,
            card_type=0,
            card_no_bytes=b"",
            employee_no_numeric=0,
            employee_no_bytes=b"",
            verify_mode=None,
            picture_bytes=b"",
            picture_transfer_type=0,
            received_at="2026-08-11T00:00:00Z",
        )
        event = AccessEventParser().parse(raw, self.identity)
        self.assertEqual(raw.received_at, event.occurred_at)

    def test_json_size_guard(self) -> None:
        with self.assertRaises(PayloadTooLargeError):
            encode_json({"data": "x" * MAX_APPLICATION_PAYLOAD_BYTES})

        payload = encode_json({"data": "x" * (128 * 1024)})
        self.assertLess(len(payload), MAX_APPLICATION_PAYLOAD_BYTES)

    def test_native_structures_are_non_truncated(self) -> None:
        # 这些关系能发现最危险的“只声明了部分字段”错误。
        self.assertGreater(ctypes.sizeof(NET_DVR_USER_LOGIN_INFO), 300)
        self.assertGreater(ctypes.sizeof(NET_DVR_ACS_EVENT_INFO), 80)
        self.assertGreater(
            ctypes.sizeof(NET_DVR_ACS_ALARM_INFO),
            ctypes.sizeof(NET_DVR_ACS_EVENT_INFO),
        )
        self.assertEqual(20, ctypes.sizeof(NET_DVR_SETUPALARM_PARAM))
        self.assertEqual(4, ctypes.sizeof(NET_DVR_JPEGPARA))
        self.assertEqual(288, ctypes.sizeof(NET_DVR_PREVIEWINFO))
        self.assertEqual(72, ctypes.sizeof(NET_DVR_XML_CONFIG_INPUT))
        self.assertEqual(72, ctypes.sizeof(NET_DVR_XML_CONFIG_OUTPUT))
        self.assertEqual(296, ctypes.sizeof(NET_DVR_JSON_DATA_CFG))
        self.assertEqual(3988, ctypes.sizeof(NET_DVR_ACS_WORK_STATUS_V50))


if __name__ == "__main__":
    unittest.main()
