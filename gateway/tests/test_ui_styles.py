from __future__ import annotations

import unittest

from gateway.ui.styles import event_tone, log_tone, status_tone


class UiStyleTests(unittest.TestCase):
    def test_event_tones_match_operator_attention_level(self) -> None:
        cases = {
            "人脸认证通过": "success",
            "人脸认证失败": "danger",
            "门打开超时": "warning",
            "远程开门": "info",
            "未知门禁主类型（主码0xff，次码0xff）": "neutral",
        }
        for event_name, expected in cases.items():
            with self.subTest(event_name=event_name):
                self.assertEqual(expected, event_tone(event_name))

    def test_status_tones_cover_runtime_lifecycle(self) -> None:
        self.assertEqual("neutral", status_tone("未连接"))
        self.assertEqual("warning", status_tone("启动中"))
        self.assertEqual("success", status_tone("设备已登录"))
        self.assertEqual("danger", status_tone("连接失败"))

    def test_log_tone_prioritizes_errors(self) -> None:
        self.assertEqual("danger", log_tone("设备操作", "主动抓拍失败"))
        self.assertEqual("warning", log_tone("队列", "事件丢弃1条"))
        self.assertEqual("success", log_tone("设备", "登录成功"))
        self.assertEqual("info", log_tone("系统", "开始启动网关"))


if __name__ == "__main__":
    unittest.main()
