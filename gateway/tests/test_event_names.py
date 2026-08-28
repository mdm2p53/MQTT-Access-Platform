from __future__ import annotations

import unittest

from gateway.device.event_names import resolve_access_event_name


class EventNameTests(unittest.TestCase):
    def test_common_access_events_use_chinese_names(self) -> None:
        cases = {
            (0x5, 0x01): "合法卡认证通过",
            (0x5, 0x4B): "人脸认证通过",
            (0x5, 0x4C): "人脸认证失败",
            (0x5, 0x9C): "二维码认证通过",
            (0x3, 0x400): "远程开门",
            (0x3, 0x40B): "远程抓拍",
            (0x1, 0x404): "设备防拆报警",
            (0x2, 0x409): "读卡器离线",
        }
        for codes, expected in cases.items():
            with self.subTest(codes=codes):
                self.assertEqual(expected, resolve_access_event_name(*codes))

    def test_unknown_minor_keeps_major_category_and_raw_code(self) -> None:
        self.assertEqual(
            "门禁事件：未识别事件（次码0xbeef）",
            resolve_access_event_name(0x5, 0xBEEF),
        )

    def test_unknown_major_keeps_both_raw_codes(self) -> None:
        self.assertEqual(
            "未知门禁主类型（主码0xdead，次码0xbeef）",
            resolve_access_event_name(0xDEAD, 0xBEEF),
        )


if __name__ == "__main__":
    unittest.main()
