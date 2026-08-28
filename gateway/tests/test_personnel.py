from __future__ import annotations

import unittest
from datetime import datetime
from io import BytesIO

from PIL import Image

from gateway.device.personnel import (
    MAX_FACE_BYTES,
    PersonInput,
    PersonnelService,
    _normalize_face_jpeg,
)


class FakeTransport:
    def __init__(self) -> None:
        self.remote_calls: list[tuple[str, str, dict]] = []
        self.request_calls: list[tuple[str, str, dict | None]] = []
        self.pages: list[dict] = []
        self.delete_statuses = ["success"]
        self.card_pages: list[dict] = []
        self.uploaded_face = None

    def remote_json(self, method, path, body, **_kwargs):
        self.remote_calls.append((method, path, body))
        if path.endswith("UserInfo/Search?format=json") and self.pages:
            return self.pages.pop(0)
        return {"statusCode": 1, "statusString": "OK"}

    def request(self, method, path, body=None, **_kwargs):
        self.request_calls.append((method, path, body))
        if path.endswith("CardInfo/Search?format=json") and self.card_pages:
            return self.card_pages.pop(0)
        if path.endswith("DeleteProcess?format=json"):
            return {
                "UserInfoDetailDeleteProcess": {
                    "status": self.delete_statuses.pop(0)
                }
            }
        return {"statusCode": 1, "statusString": "OK"}

    def upload_face(self, employee_no, jpeg_bytes):
        self.uploaded_face = (employee_no, jpeg_bytes)
        return {"statusCode": 1}


class PersonnelTests(unittest.TestCase):
    def test_person_payload_contains_one_door_and_local_validity(self) -> None:
        person = PersonInput(
            employee_no="staff-001",
            name="测试人员",
            enabled=True,
            valid_begin="2026-01-01T00:00:00",
            valid_end="2030-12-31T23:59:59",
            door_no=1,
        )
        payload = person.to_device_payload()["UserInfo"]
        self.assertEqual("staff-001", payload["employeeNo"])
        self.assertEqual("测试人员", payload["name"])
        self.assertEqual("local", payload["Valid"]["timeType"])
        self.assertEqual("1", payload["doorRight"])
        self.assertEqual(1, payload["RightPlan"][0]["doorNo"])

    def test_person_validation_rejects_bad_identifier_and_time_range(self) -> None:
        with self.assertRaises(ValueError):
            PersonInput(
                "bad employee",
                "姓名",
                True,
                "2026-01-01T00:00:00",
                "2030-01-01T00:00:00",
            ).validate()
        with self.assertRaises(ValueError):
            PersonInput(
                "staff-1",
                "姓名",
                True,
                "2030-01-01T00:00:00",
                "2026-01-01T00:00:00",
            ).validate()

    def test_query_people_parses_device_records(self) -> None:
        transport = FakeTransport()
        transport.pages = [
            {
                "UserInfoSearch": {
                    "totalMatches": 1,
                    "UserInfo": [
                        {
                            "employeeNo": "staff-1",
                            "name": "张三",
                            "Valid": {
                                "enable": True,
                                "beginTime": "2026-01-01T00:00:00",
                                "endTime": "2030-01-01T00:00:00",
                            },
                            "doorRight": "1",
                            "numOfCard": 2,
                            "numOfFace": 1,
                        }
                    ],
                }
            }
        ]
        people = PersonnelService(transport).query_people()
        self.assertEqual(1, len(people))
        self.assertEqual("张三", people[0].name)
        self.assertEqual(2, people[0].card_count)
        self.assertEqual(1, people[0].face_count)

    def test_shutdown_cancels_before_next_device_request(self) -> None:
        transport = FakeTransport()
        service = PersonnelService(transport, cancelled=lambda: True)
        with self.assertRaisesRegex(RuntimeError, "网关正在停止"):
            service.query_people()
        self.assertEqual([], transport.remote_calls)

    def test_query_cards_uses_stable_search_id_across_pages(self) -> None:
        transport = FakeTransport()
        first_cards = [{"cardNo": f"A{index:02d}"} for index in range(30)]
        transport.card_pages = [
            {
                "CardInfoSearch": {
                    "totalMatches": 31,
                    "CardInfo": first_cards,
                }
            },
            {
                "CardInfoSearch": {
                    "totalMatches": 31,
                    "CardInfo": [{"cardNo": "A30"}],
                }
            },
        ]
        cards = PersonnelService(transport).query_cards("staff-1")
        self.assertEqual(31, len(cards))
        conditions = [
            call[2]["CardInfoSearchCond"]
            for call in transport.request_calls
        ]
        self.assertEqual(conditions[0]["searchID"], conditions[1]["searchID"])
        self.assertEqual([0, 30], [item["searchResultPosition"] for item in conditions])

    def test_delete_person_can_only_target_one_employee(self) -> None:
        transport = FakeTransport()
        PersonnelService(transport).delete_person("staff-1")
        method, path, body = transport.request_calls[0]
        self.assertEqual("PUT", method)
        self.assertIn("UserInfoDetail/Delete", path)
        detail = body["UserInfoDetail"]
        self.assertEqual("byEmployeeNo", detail["mode"])
        self.assertEqual(
            [{"employeeNo": "staff-1"}],
            detail["EmployeeNoList"],
        )
        self.assertNotIn("all", str(body).lower())

    def test_face_normalization_removes_metadata_and_limits_size(self) -> None:
        source = BytesIO()
        Image.effect_noise((900, 700), 80).convert("RGB").save(source, "PNG")
        jpeg = _normalize_face_jpeg(source.getvalue())
        self.assertTrue(jpeg.startswith(b"\xff\xd8"))
        self.assertLessEqual(len(jpeg), MAX_FACE_BYTES)
        with Image.open(BytesIO(jpeg)) as decoded:
            self.assertEqual("JPEG", decoded.format)
            self.assertLessEqual(max(decoded.size), 1920)


if __name__ == "__main__":
    unittest.main()
