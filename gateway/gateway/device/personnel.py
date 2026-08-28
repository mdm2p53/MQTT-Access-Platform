"""DS-K1T671M 以人为中心的人员、卡片和人脸管理。"""

from __future__ import annotations

import re
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Callable, Mapping

from gateway.device.isapi import IsapiJsonTransport, IsapiResponseError


EMPLOYEE_NO_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,32}\Z")
CARD_NO_PATTERN = re.compile(r"[A-Za-z0-9]{1,32}\Z")
PAGE_SIZE = 30
MAX_PERSON_RECORDS = 3000
MAX_FACE_BYTES = 200 * 1024
DELETE_TIMEOUT_SECONDS = 30.0


@dataclass(frozen=True)
class PersonInput:
    """界面提交给设备的人员资料；不包含人脸模板或密码。"""

    employee_no: str
    name: str
    enabled: bool
    valid_begin: str
    valid_end: str
    door_no: int = 1

    def validate(self) -> None:
        if not EMPLOYEE_NO_PATTERN.fullmatch(self.employee_no):
            raise ValueError("工号只能包含字母、数字、点、下划线或短横线，长度1到32")
        if not self.name.strip():
            raise ValueError("人员姓名不能为空")
        if len(self.name.encode("utf-8")) > 128:
            raise ValueError("人员姓名编码后不能超过128字节")
        if not 1 <= self.door_no <= 256:
            raise ValueError("门号必须在1到256之间")
        begin = _parse_local_time(self.valid_begin, "生效时间")
        end = _parse_local_time(self.valid_end, "失效时间")
        if begin >= end:
            raise ValueError("失效时间必须晚于生效时间")

    def to_device_payload(self) -> dict[str, Any]:
        self.validate()
        return {
            "UserInfo": {
                "employeeNo": self.employee_no,
                "name": self.name.strip(),
                "userType": "normal",
                "Valid": {
                    "enable": self.enabled,
                    "beginTime": self.valid_begin,
                    "endTime": self.valid_end,
                    "timeType": "local",
                },
                "belongGroup": "1",
                "doorRight": str(self.door_no),
                "RightPlan": [
                    {
                        "doorNo": self.door_no,
                        "planTemplateNo": "1",
                    }
                ],
            }
        }


@dataclass(frozen=True)
class PersonRecord:
    employee_no: str
    name: str
    enabled: bool
    valid_begin: str
    valid_end: str
    door_right: str
    card_count: int
    face_count: int

    @classmethod
    def from_device(cls, value: Mapping[str, Any]) -> "PersonRecord":
        valid = value.get("Valid")
        valid_data = valid if isinstance(valid, Mapping) else {}
        return cls(
            employee_no=str(value.get("employeeNo") or ""),
            name=str(value.get("name") or ""),
            enabled=_as_bool(valid_data.get("enable", value.get("enable", True))),
            valid_begin=str(valid_data.get("beginTime") or ""),
            valid_end=str(valid_data.get("endTime") or ""),
            door_right=str(value.get("doorRight") or ""),
            card_count=_as_non_negative_int(
                value.get("numOfCard", value.get("cardCount", 0))
            ),
            face_count=_as_non_negative_int(
                value.get("numOfFace", value.get("faceCount", 0))
            ),
        )


class PersonnelService:
    """把人员业务字段转换成设备 ISAPI 报文；所有调用都应在后台线程执行。"""

    def __init__(
        self,
        transport: IsapiJsonTransport,
        cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self._transport = transport
        self._cancelled = cancelled or (lambda: False)

    def query_people(self) -> tuple[PersonRecord, ...]:
        search_id = str(uuid.uuid4())
        position = 0
        people: list[PersonRecord] = []
        while position < MAX_PERSON_RECORDS:
            self._ensure_not_cancelled()
            payload = self._transport.remote_json(
                "POST",
                "/ISAPI/AccessControl/UserInfo/Search?format=json",
                {
                    "UserInfoSearchCond": {
                        "searchID": search_id,
                        "searchResultPosition": position,
                        "maxResults": PAGE_SIZE,
                    }
                },
            )
            result = _result_mapping(
                payload,
                "UserInfoSearch",
                "UserInfoSearchResult",
            )
            batch = _object_list(result.get("UserInfo"))
            people.extend(PersonRecord.from_device(item) for item in batch)
            position += len(batch)
            total = _as_optional_int(result.get("totalMatches"))
            if not batch or len(batch) < PAGE_SIZE or (total is not None and position >= total):
                break
        return tuple(people)

    def create_person(self, person: PersonInput) -> dict[str, Any]:
        self._ensure_not_cancelled()
        return self._transport.remote_json(
            "POST",
            "/ISAPI/AccessControl/UserInfo/Record?format=json",
            person.to_device_payload(),
            output_bytes=64 * 1024,
        )

    def update_person(self, person: PersonInput) -> dict[str, Any]:
        self._ensure_not_cancelled()
        return self._transport.remote_json(
            "PUT",
            "/ISAPI/AccessControl/UserInfo/SetUp?format=json",
            person.to_device_payload(),
            output_bytes=64 * 1024,
        )

    def delete_person(self, employee_no: str) -> None:
        self._ensure_not_cancelled()
        normalized = _validate_employee_no(employee_no)
        # 只构造 byEmployeeNo 条件；本服务没有任何“all”删除入口。
        self._transport.request(
            "PUT",
            "/ISAPI/AccessControl/UserInfoDetail/Delete?format=json",
            {
                "UserInfoDetail": {
                    "mode": "byEmployeeNo",
                    "EmployeeNoList": [{"employeeNo": normalized}],
                }
            },
            timeout_ms=15_000,
        )
        deadline = time.monotonic() + DELETE_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            self._ensure_not_cancelled()
            result = self._transport.request(
                "GET",
                "/ISAPI/AccessControl/UserInfoDetail/DeleteProcess?format=json",
            )
            process = _result_mapping(result, "UserInfoDetailDeleteProcess")
            status = str(process.get("status") or "").lower()
            if status in {"success", "completed", "finish", "finished"}:
                return
            if status in {"failed", "exception", "error"}:
                raise IsapiResponseError(
                    "删除人员",
                    process.get("statusCode"),
                    str(process.get("statusString") or status),
                )
            time.sleep(0.2)
        raise TimeoutError("设备删除人员超时，请刷新列表确认最终状态")

    def query_cards(self, employee_no: str) -> tuple[str, ...]:
        self._ensure_not_cancelled()
        normalized = _validate_employee_no(employee_no)
        search_id = str(uuid.uuid4())
        position = 0
        card_numbers: list[str] = []
        while position < MAX_PERSON_RECORDS:
            self._ensure_not_cancelled()
            result = self._transport.request(
                "POST",
                "/ISAPI/AccessControl/CardInfo/Search?format=json",
                {
                    "CardInfoSearchCond": {
                        "searchID": search_id,
                        "searchResultPosition": position,
                        "maxResults": PAGE_SIZE,
                        "employeeNo": normalized,
                    }
                },
            )
            search = _result_mapping(result, "CardInfoSearch")
            cards = _object_list(search.get("CardInfo"))
            card_numbers.extend(
                str(card.get("cardNo"))
                for card in cards
                if card.get("cardNo") not in (None, "")
            )
            position += len(cards)
            total = _as_optional_int(search.get("totalMatches"))
            if not cards or len(cards) < PAGE_SIZE or (
                total is not None and position >= total
            ):
                break
        return tuple(card_numbers)

    def add_card(self, employee_no: str, card_no: str) -> dict[str, Any]:
        self._ensure_not_cancelled()
        normalized_employee = _validate_employee_no(employee_no)
        normalized_card = _validate_card_no(card_no)
        return self._transport.remote_json(
            "POST",
            "/ISAPI/AccessControl/CardInfo/Record?format=json",
            {
                "CardInfo": {
                    "employeeNo": normalized_employee,
                    "cardNo": normalized_card,
                    "cardType": "normalCard",
                }
            },
            output_bytes=64 * 1024,
        )

    def delete_card(self, card_no: str) -> dict[str, Any]:
        self._ensure_not_cancelled()
        normalized = _validate_card_no(card_no)
        return self._transport.request(
            "PUT",
            "/ISAPI/AccessControl/CardInfo/Delete?format=json",
            {"CardInfoDelCond": {"CardNoList": [{"cardNo": normalized}]}},
            timeout_ms=60_000,
        )

    def upload_face(self, employee_no: str, image_path: Path) -> dict[str, Any]:
        self._ensure_not_cancelled()
        normalized = _validate_employee_no(employee_no)
        if not image_path.is_file():
            raise ValueError(f"人脸图片不存在：{image_path}")
        image_bytes = image_path.read_bytes()
        jpeg_bytes = _normalize_face_jpeg(image_bytes)
        return self._transport.upload_face(normalized, jpeg_bytes)

    def _ensure_not_cancelled(self) -> None:
        if self._cancelled():
            raise RuntimeError("网关正在停止，已取消后续人员管理步骤")


def _normalize_face_jpeg(image_bytes: bytes) -> bytes:
    """将本地图片转为设备友好的受控尺寸 JPEG，不保留 EXIF。"""

    try:
        from PIL import Image, ImageOps, UnidentifiedImageError

        with Image.open(BytesIO(image_bytes)) as source:
            image = ImageOps.exif_transpose(source).convert("RGB")
    except (OSError, UnidentifiedImageError) as exception:
        raise ValueError("选择的文件不是可识别的人脸图片") from exception

    width, height = image.size
    if width < 60 or height < 60:
        raise ValueError("人脸图片宽和高都不能小于60像素")
    image.thumbnail((1920, 1920))
    # 先降质量、再逐级缩小边长。这样普通证件照尽量保留细节，极高噪点或
    # 超高分辨率照片也不会因为超过设备缓冲限制而直接失败。
    for longest_edge in (1920, 1600, 1280, 1024, 800, 640, 480):
        candidate = image.copy()
        candidate.thumbnail((longest_edge, longest_edge))
        for quality in (92, 88, 84, 80, 75, 70, 65, 60):
            output = BytesIO()
            candidate.save(output, "JPEG", quality=quality, optimize=True)
            jpeg = output.getvalue()
            if len(jpeg) <= MAX_FACE_BYTES:
                return jpeg
    raise ValueError("人脸图片压缩后仍超过200 KiB，请选择更清晰且背景简单的照片")


def _parse_local_time(value: str, label: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exception:
        raise ValueError(f"{label}格式应为 YYYY-MM-DDTHH:MM:SS") from exception
    if parsed.tzinfo is not None:
        raise ValueError(f"{label}使用设备本地时间，不要包含时区")
    return parsed


def _validate_employee_no(value: str) -> str:
    normalized = value.strip()
    if not EMPLOYEE_NO_PATTERN.fullmatch(normalized):
        raise ValueError("工号只能包含字母、数字、点、下划线或短横线，长度1到32")
    return normalized


def _validate_card_no(value: str) -> str:
    normalized = value.strip()
    if not CARD_NO_PATTERN.fullmatch(normalized):
        raise ValueError("卡号只能包含字母或数字，长度1到32")
    return normalized


def _result_mapping(payload: Mapping[str, Any], *names: str) -> Mapping[str, Any]:
    for name in names:
        candidate = payload.get(name)
        if isinstance(candidate, Mapping):
            return candidate
    return payload


def _object_list(value: object) -> list[Mapping[str, Any]]:
    if isinstance(value, Mapping):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, Mapping)]
    return []


def _as_bool(value: object) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "enabled"}
    return bool(value)


def _as_non_negative_int(value: object) -> int:
    converted = _as_optional_int(value)
    return max(0, converted or 0)


def _as_optional_int(value: object) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None
