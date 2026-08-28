"""协调设备、事件、MQTT、Outbox 与界面线程的应用层。"""

from __future__ import annotations

import logging
import queue
import threading
import time
import uuid
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Callable

from gateway import __version__
from gateway.config import GatewayConfig, RUNTIME_DIR
from gateway.device.alarm import HikvisionAlarmSubscription
from gateway.device.capture import CaptureController
from gateway.device.door import DoorController
from gateway.device.event_parser import AccessEventParser
from gateway.device.isapi import IsapiJsonTransport
from gateway.device.personnel import PersonInput, PersonnelService
from gateway.device.preview import PreviewController
from gateway.device.sdk_loader import HikvisionSdkError, HikvisionSdkLoader
from gateway.device.session import HikvisionDeviceSession
from gateway.device.status import AccessStatusReader
from gateway.domain import (
    AccessControlStatus,
    OutboxMessage,
    RawAccessAlarm,
    utc_now_text,
)
from gateway.messaging.commands import (
    CommandRejected,
    CommandValidator,
    build_command_result,
)
from gateway.messaging.image_chunker import ImageChunker, ImageProcessingError
from gateway.messaging.json_codec import encode_json
from gateway.messaging.mqtt_gateway import MqttGateway
from gateway.messaging.outbox import OutboxPublisher, OutboxStore
from gateway.messaging.topics import (
    DeviceTopics,
    resolve_access_event_publish_topic,
)


LOGGER = logging.getLogger(__name__)
UiSink = Callable[[str, Any], None]
REMOTE_CAPTURE_MIN_INTERVAL_SECONDS = 5.0


class RuntimeState(str, Enum):
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    FAILED = "failed"


class GatewayController:
    """应用总入口；公开方法可以由 Tkinter 主线程快速调用。"""

    def __init__(self, ui_sink: UiSink) -> None:
        self._ui_sink = ui_sink
        self._state = RuntimeState.STOPPED
        self._state_lock = threading.RLock()
        self._lifecycle_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._event_queue: queue.Queue[RawAccessAlarm | None] = queue.Queue(
            maxsize=1000
        )
        self._command_queue: queue.Queue[bytes | None] = queue.Queue(maxsize=200)
        self._dropped_events = 0

        self._config: GatewayConfig | None = None
        self._loader: HikvisionSdkLoader | None = None
        self._session: HikvisionDeviceSession | None = None
        self._alarm: HikvisionAlarmSubscription | None = None
        self._door: DoorController | None = None
        self._capture: CaptureController | None = None
        self._status_reader: AccessStatusReader | None = None
        self._personnel: PersonnelService | None = None
        self._preview: PreviewController | None = None
        self._identity = None
        self._topics: DeviceTopics | None = None
        self._access_event_publish_topic: str | None = None
        self._store: OutboxStore | None = None
        self._mqtt: MqttGateway | None = None
        self._publisher: OutboxPublisher | None = None
        self._validator: CommandValidator | None = None
        self._event_thread: threading.Thread | None = None
        self._command_thread: threading.Thread | None = None
        self._heartbeat_thread: threading.Thread | None = None
        self._remote_enabled = False
        self._remote_capture_enabled = False
        self._command_secret = ""
        self._last_remote_capture_at = 0.0
        self._capture_gate = threading.Lock()
        # 人员、卡片和人脸都修改同一份设备资料库。即使底层单次SDK调用有锁，
        # “写入后刷新”这样的多步操作仍必须整体串行，避免两次操作交叉。
        self._personnel_gate = threading.Lock()
        self._operation_threads: set[threading.Thread] = set()
        self._operation_threads_lock = threading.Lock()

    @property
    def state(self) -> RuntimeState:
        with self._state_lock:
            return self._state

    def start_async(self, config: GatewayConfig) -> None:
        config.validate()
        with self._state_lock:
            if self._state not in (RuntimeState.STOPPED, RuntimeState.FAILED):
                raise RuntimeError("网关已经启动或正在停止")
            self._state = RuntimeState.STARTING
        self._emit("state", self._state.value)
        self._lifecycle_thread = threading.Thread(
            target=self._start_impl,
            args=(config,),
            name="gateway-start",
            daemon=True,
        )
        self._lifecycle_thread.start()

    def stop_async(self) -> None:
        with self._state_lock:
            if self._state in (RuntimeState.STOPPED, RuntimeState.STOPPING):
                return
            self._state = RuntimeState.STOPPING
        self._emit("state", self._state.value)
        threading.Thread(
            target=self._shutdown_impl,
            name="gateway-stop",
            daemon=True,
        ).start()

    def configure_remote_control(self, enabled: bool, secret: str) -> None:
        if enabled and len(secret) < 16:
            raise ValueError("启用远程开门前，命令密钥至少需要 16 个字符")
        with self._state_lock:
            self._remote_enabled = enabled
            if enabled:
                self._command_secret = secret
            elif not self._remote_capture_enabled:
                self._command_secret = ""
        self._emit("remote", "已启用" if enabled else "已关闭")

    def configure_remote_capture(self, enabled: bool, secret: str) -> None:
        if enabled and len(secret) < 16:
            raise ValueError("启用远程抓拍前，命令密钥至少需要 16 个字符")
        with self._state_lock:
            self._remote_capture_enabled = enabled
            if enabled:
                self._command_secret = secret
            elif not self._remote_enabled:
                self._command_secret = ""
        self._emit("remote_capture", "已启用" if enabled else "已关闭")

    def subscribe_topic(self, topic: str) -> bool:
        """由 Tkinter 主线程提交自选订阅；Paho 只进行非阻塞网络排队。"""

        if self.state != RuntimeState.RUNNING or self._mqtt is None:
            raise RuntimeError("网关尚未运行；可以先保存 Topic，启动后会自动订阅")
        added = self._mqtt.add_subscription(topic)
        if added:
            self._emit("subscription_changed", ("subscribed", topic))
        return added

    def unsubscribe_topic(self, topic: str) -> bool:
        """取消一个自选订阅，不允许影响系统命令 Topic。"""

        if self.state != RuntimeState.RUNNING or self._mqtt is None:
            raise RuntimeError("网关尚未运行；可以直接从已保存列表移除 Topic")
        removed = self._mqtt.remove_subscription(topic)
        if removed:
            self._emit("subscription_changed", ("unsubscribed", topic))
        return removed

    def configure_access_event_publish_topic(self, topic: str) -> str:
        """运行中切换后续门禁文本事件的发布 Topic。"""

        with self._state_lock:
            if self._state != RuntimeState.RUNNING or self._topics is None:
                raise RuntimeError("网关尚未运行；Topic 已保存后会在下次启动生效")
            resolved = resolve_access_event_publish_topic(self._topics, topic)
            self._access_event_publish_topic = resolved
        self._emit("publish_topic", resolved)
        LOGGER.info("门禁事件发布 Topic 已切换为：%s", resolved)
        return resolved

    def open_door_locally_async(self) -> None:
        if self.state != RuntimeState.RUNNING or self._door is None:
            raise RuntimeError("网关尚未运行，不能控制门")
        self._start_operation_thread("local-door-open", self._open_door_locally)

    def capture_locally_async(self, publish_to_mqtt: bool) -> None:
        if self.state != RuntimeState.RUNNING or self._capture is None:
            raise RuntimeError("网关尚未运行，不能主动抓拍")
        self._start_operation_thread(
            "local-camera-capture",
            lambda: self._capture_locally(publish_to_mqtt),
        )

    def refresh_access_status_async(self) -> None:
        if self.state != RuntimeState.RUNNING or self._status_reader is None:
            raise RuntimeError("网关尚未运行，不能查询门禁状态")
        self._start_operation_thread(
            "access-status-query",
            lambda: self._query_access_status(publish=True, report_error=True),
        )

    def refresh_people_async(self) -> None:
        if self.state != RuntimeState.RUNNING or self._personnel is None:
            raise RuntimeError("网关尚未运行，不能查询设备人员")
        self._start_operation_thread("personnel-query", self._refresh_people)

    def create_person_async(self, person: PersonInput) -> None:
        person.validate()
        if self.state != RuntimeState.RUNNING or self._personnel is None:
            raise RuntimeError("网关尚未运行，不能新增人员")
        self._start_operation_thread(
            "personnel-create",
            lambda: self._create_person(person),
        )

    def update_person_async(self, person: PersonInput) -> None:
        person.validate()
        if self.state != RuntimeState.RUNNING or self._personnel is None:
            raise RuntimeError("网关尚未运行，不能修改人员")
        self._start_operation_thread(
            "personnel-update",
            lambda: self._update_person(person),
        )

    def delete_person_async(self, employee_no: str) -> None:
        if self.state != RuntimeState.RUNNING or self._personnel is None:
            raise RuntimeError("网关尚未运行，不能删除人员")
        self._start_operation_thread(
            "personnel-delete",
            lambda: self._delete_person(employee_no),
        )

    def query_cards_async(self, employee_no: str) -> None:
        if self.state != RuntimeState.RUNNING or self._personnel is None:
            raise RuntimeError("网关尚未运行，不能查询卡片")
        self._start_operation_thread(
            "card-query",
            lambda: self._query_cards(employee_no),
        )

    def add_card_async(self, employee_no: str, card_no: str) -> None:
        if self.state != RuntimeState.RUNNING or self._personnel is None:
            raise RuntimeError("网关尚未运行，不能添加卡片")
        self._start_operation_thread(
            "card-create",
            lambda: self._add_card(employee_no, card_no),
        )

    def delete_card_async(self, employee_no: str, card_no: str) -> None:
        if self.state != RuntimeState.RUNNING or self._personnel is None:
            raise RuntimeError("网关尚未运行，不能删除卡片")
        self._start_operation_thread(
            "card-delete",
            lambda: self._delete_card(employee_no, card_no),
        )

    def upload_face_async(self, employee_no: str, image_path: Path) -> None:
        if self.state != RuntimeState.RUNNING or self._personnel is None:
            raise RuntimeError("网关尚未运行，不能上传人脸")
        self._start_operation_thread(
            "face-upload",
            lambda: self._upload_face(employee_no, image_path),
        )

    def start_live_preview_async(
        self,
        window_handle: int,
        channel: int,
        stream_type: int,
    ) -> None:
        if self.state != RuntimeState.RUNNING or self._preview is None:
            raise RuntimeError("网关尚未运行，不能启动实时预览")
        self._start_operation_thread(
            "live-preview-start",
            lambda: self._start_live_preview(
                window_handle,
                channel,
                stream_type,
            ),
        )

    def stop_live_preview_async(self) -> None:
        if self.state != RuntimeState.RUNNING or self._preview is None:
            raise RuntimeError("网关尚未运行，不能停止实时预览")
        self._start_operation_thread("live-preview-stop", self._stop_live_preview)

    def _start_impl(self, config: GatewayConfig) -> None:
        self._config = config
        self._stop_event.clear()
        self._remote_enabled = False
        self._remote_capture_enabled = False
        self._command_secret = ""
        self._last_remote_capture_at = 0.0
        try:
            sdk_log_dir = RUNTIME_DIR / "logs" / "hcnetsdk"
            self._loader = HikvisionSdkLoader(config.device.sdk_dir, sdk_log_dir)
            self._loader.initialize()
            self._emit("status", ("device", "SDK 已初始化"))

            self._session = HikvisionDeviceSession(self._loader, config.device)
            self._identity = self._session.login()
            self._topics = DeviceTopics.for_device(self._identity.device_key)
            self._access_event_publish_topic = resolve_access_event_publish_topic(
                self._topics,
                config.access_event_publish_topic,
            )
            self._door = DoorController(self._loader, self._session)
            self._capture = CaptureController(self._loader, self._session)
            self._status_reader = AccessStatusReader(self._loader, self._session)
            isapi = IsapiJsonTransport(self._loader, self._session)
            self._personnel = PersonnelService(isapi, self._stop_event.is_set)
            self._preview = PreviewController(self._loader, self._session)
            self._emit("identity", self._identity)
            self._emit("publish_topic", self._access_event_publish_topic)
            self._emit("status", ("device", "设备已登录"))

            self._store = OutboxStore(RUNTIME_DIR / "gateway.db")
            self._store.purge()
            self._validator = CommandValidator(
                self._identity.device_key,
                self._store,
            )
            self._mqtt = MqttGateway(
                config=config.broker,
                device_key=self._identity.device_key,
                topics=self._topics,
                command_sink=self._accept_command,
                message_sink=self._accept_subscription_message,
                status_sink=self._mqtt_status,
                custom_topics=config.custom_subscriptions,
            )
            self._publisher = OutboxPublisher(self._store, self._mqtt)
            self._mqtt.start()
            self._publisher.start()

            self._event_thread = threading.Thread(
                target=self._event_loop,
                name="access-event-worker",
                daemon=True,
            )
            self._command_thread = threading.Thread(
                target=self._command_loop,
                name="door-command-worker",
                daemon=True,
            )
            self._event_thread.start()
            self._command_thread.start()

            self._alarm = HikvisionAlarmSubscription(
                self._loader,
                self._session,
                self._accept_raw_event,
            )
            self._alarm.arm()
            self._emit("status", ("device", "已登录并布防"))

            with self._state_lock:
                self._state = RuntimeState.RUNNING
            self._emit("state", self._state.value)
            self._enqueue_status("online")
            self._heartbeat_thread = threading.Thread(
                target=self._heartbeat_loop,
                name="gateway-heartbeat",
                daemon=True,
            )
            self._heartbeat_thread.start()
            self.refresh_access_status_async()
            LOGGER.info("网关启动完成，deviceKey=%s", self._identity.device_key)
        except Exception as exception:
            LOGGER.exception("网关启动失败")
            self._emit("error", str(exception))
            with self._state_lock:
                self._state = RuntimeState.FAILED
            self._emit("state", self._state.value)
            self._shutdown_resources(publish_offline=False)

    def _shutdown_impl(self) -> None:
        self._shutdown_resources(publish_offline=True)
        with self._state_lock:
            self._state = RuntimeState.STOPPED
        self._emit("state", self._state.value)
        LOGGER.info("网关已停止")

    def _shutdown_resources(self, publish_offline: bool) -> None:
        self._stop_event.set()
        self._remote_enabled = False
        self._remote_capture_enabled = False
        self._command_secret = ""

        if self._preview:
            self._safe_call("停止实时预览", self._preview.stop)
            self._emit(
                "live_preview",
                {"running": False, "message": "实时预览已停止"},
            )

        if self._alarm:
            self._safe_call("撤销报警布防", self._alarm.close)
            self._alarm = None
        if publish_offline:
            self._safe_call("加入离线状态", lambda: self._enqueue_status("offline"))

        self._safe_queue_put(self._event_queue, None)
        self._safe_queue_put(self._command_queue, None)
        for thread in (self._heartbeat_thread, self._event_thread, self._command_thread):
            if thread and thread is not threading.current_thread():
                timeout = 15 if thread is self._command_thread else 3
                thread.join(timeout=timeout)

        with self._operation_threads_lock:
            operation_threads = tuple(self._operation_threads)
        for thread in operation_threads:
            if thread is not threading.current_thread():
                thread.join(timeout=20)

        # 防止停止动作和刚提交的预览启动发生竞态，等待后台操作后再确认一次。
        if self._preview:
            self._safe_call("确认停止实时预览", self._preview.stop)

        if self._session:
            self._safe_call("注销设备", self._session.logout)
            self._session = None
        self._door = None
        self._capture = None
        self._status_reader = None
        self._personnel = None
        self._preview = None
        if self._loader:
            self._safe_call("释放 HCNetSDK", self._loader.cleanup)
            self._loader = None
        if self._publisher:
            self._safe_call("停止 Outbox", self._publisher.stop)
            self._publisher = None
        if self._mqtt:
            self._safe_call("断开 MQTT", self._mqtt.stop)
            self._mqtt = None
        if self._store:
            self._safe_call("清理 Outbox", self._store.purge)
            self._safe_call("关闭 SQLite", self._store.close)
            self._store = None

        self._session = None
        self._identity = None
        self._topics = None
        self._access_event_publish_topic = None
        self._validator = None
        self._config = None
        self._event_thread = None
        self._command_thread = None
        self._heartbeat_thread = None
        self._drain_queue(self._event_queue)
        self._drain_queue(self._command_queue)

    def _accept_raw_event(self, event: RawAccessAlarm) -> None:
        try:
            self._event_queue.put_nowait(event)
        except queue.Full:
            self._dropped_events += 1
            LOGGER.error("门禁事件队列已满，累计丢弃=%s", self._dropped_events)
            self._emit("queue", self._queue_snapshot())

    def _event_loop(self) -> None:
        parser = AccessEventParser()
        chunker = ImageChunker()
        # 撤防后会把 None 放在队尾；这样停止时仍会处理已经复制成功的事件。
        while True:
            try:
                raw = self._event_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if raw is None:
                break
            try:
                event = parser.parse(raw, self._identity)
                picture_metadata: dict[str, object]
                image_payloads: tuple[bytes, ...] = ()
                preview: bytes | None = None
                if not raw.picture_bytes:
                    picture_metadata = {"status": "absent"}
                elif not self._config.include_picture:
                    picture_metadata = {
                        "status": "disabled",
                        "originalBytes": len(raw.picture_bytes),
                    }
                else:
                    try:
                        chunks = chunker.normalize_and_chunk(
                            event.event_id,
                            raw.picture_bytes,
                        )
                        picture_metadata = chunks.metadata
                        image_payloads = chunks.payloads
                        preview = chunks.normalized_jpeg
                    except ImageProcessingError as exception:
                        picture_metadata = {
                            "status": "failed",
                            "originalBytes": len(raw.picture_bytes),
                            "reason": str(exception),
                        }

                event_payload = encode_json(event.to_payload(picture_metadata))
                messages = [
                    OutboxMessage(
                        self._current_access_event_publish_topic(),
                        event_payload,
                        f"event:{event.event_id}",
                    )
                ]
                messages.extend(
                    OutboxMessage(
                        self._topics.access_image,
                        payload,
                        f"image:{event.event_id}:{index}",
                    )
                    for index, payload in enumerate(image_payloads)
                )
                self._store.enqueue_many(messages)
                self._emit("access_event", event)
                if preview is not None:
                    self._emit("preview", preview)
                self._emit("queue", self._queue_snapshot())
                LOGGER.info(
                    "门禁事件已进入 Outbox，eventId=%s，major=%#x，minor=%#x，imageChunks=%s",
                    event.event_id[:12],
                    event.major_code,
                    event.minor_code,
                    len(image_payloads),
                )
            except Exception:
                LOGGER.exception("处理门禁事件失败")
                self._emit("error", "处理门禁事件失败，请查看 gateway.log")
            finally:
                self._event_queue.task_done()

    def _accept_command(self, payload: bytes) -> None:
        try:
            self._command_queue.put_nowait(payload)
        except queue.Full:
            LOGGER.error("命令队列已满，拒绝新命令")
            self._emit("error", "命令队列已满，已拒绝新命令")

    def _accept_subscription_message(self, topic: str, payload: bytes) -> None:
        """Paho 回调线程只复制数据并投递 UI Queue，不直接操作 Tkinter。"""

        self._emit("subscription_message", (topic, bytes(payload)))

    def _command_loop(self) -> None:
        while True:
            try:
                payload = self._command_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if payload is None:
                break
            command_id: str | None = None
            command_type = "unknown"
            rejection: CommandRejected | None = None
            reserved_command = False
            try:
                with self._state_lock:
                    door_enabled = self._remote_enabled
                    capture_enabled = self._remote_capture_enabled
                    secret = self._command_secret
                command = self._validator.validate(
                    payload,
                    secret,
                    door_enabled,
                    capture_enabled,
                )
                command_id = command.command_id
                command_type = command.command_type
                if command_type == "camera.capture":
                    now = time.monotonic()
                    if (
                        now - self._last_remote_capture_at
                        < REMOTE_CAPTURE_MIN_INTERVAL_SECONDS
                    ):
                        raise CommandRejected(
                            "远程抓拍过于频繁，每5秒最多一次",
                            command_id,
                            authenticated=True,
                            command_type=command_type,
                        )
                    self._last_remote_capture_at = now

                # 控制命令采用“至多执行一次”：先持久化处理中状态，再调用真实设备。
                self._store.remember_command(
                    command_id,
                    build_command_result(
                        command_id,
                        self._identity.device_key,
                        "processing",
                        "命令已通过安全校验，准备控制设备",
                        command_type=command_type,
                    ),
                )
                reserved_command = True
                if command_type == "door.open":
                    self._door.open_once(command.door_no)
                    result = build_command_result(
                        command_id,
                        self._identity.device_key,
                        "succeeded",
                        "设备已接受一次瞬时开门命令",
                        command_type=command_type,
                    )
                else:
                    details = self._perform_capture(
                        capture_id=command_id,
                        requested_by="mqtt",
                        channel=command.channel,
                        publish_to_mqtt=True,
                    )
                    result = build_command_result(
                        command_id,
                        self._identity.device_key,
                        "succeeded",
                        "设备主动抓拍成功，图片消息已进入 Outbox",
                        command_type=command_type,
                        details=details,
                    )
            except CommandRejected as exception:
                rejection = exception
                command_id = exception.command_id
                command_type = (
                    exception.command_type
                    if exception.command_type in ("door.open", "camera.capture")
                    else "unknown"
                )
                result = build_command_result(
                    command_id,
                    self._identity.device_key,
                    "rejected",
                    exception.reason,
                    command_type=command_type,
                )
            except HikvisionSdkError as exception:
                result = build_command_result(
                    command_id,
                    self._identity.device_key,
                    "failed",
                    exception.operation,
                    exception.error_code,
                    command_type=command_type,
                )
            except Exception as exception:
                LOGGER.exception("执行远程命令失败")
                result = build_command_result(
                    command_id,
                    self._identity.device_key,
                    "failed",
                    str(exception),
                    command_type=command_type,
                )

            # 错误签名不能抢占合法 commandId；重放也不能覆盖第一次结果。
            authenticated_rejection = bool(
                rejection is not None and rejection.authenticated
            )
            if reserved_command and command_id:
                self._store.remember_command(command_id, result)
            elif (
                command_id
                and authenticated_rejection
                and self._store.command_result(command_id) is None
            ):
                self._store.remember_command(command_id, result)
            self._store.enqueue(
                OutboxMessage(
                    self._topics.command_result,
                    result,
                    (
                        f"command-result:{command_id}"
                        if command_id and (rejection is None or authenticated_rejection)
                        else f"command-result:unauthenticated:{uuid.uuid4()}"
                    ),
                )
            )
            self._emit("command_result", result)
            self._command_queue.task_done()

    def _refresh_people(self) -> None:
        with self._personnel_gate:
            people = self._personnel.query_people()
        self._emit("people_loaded", people)
        self._emit(
            "person_operation",
            {"action": "query", "message": f"已读取 {len(people)} 名人员"},
        )

    def _create_person(self, person: PersonInput) -> None:
        with self._personnel_gate:
            self._personnel.create_person(person)
            people = self._personnel.query_people()
        self._emit(
            "person_operation",
            {"action": "create", "message": "人员新增成功"},
        )
        self._emit("people_loaded", people)

    def _update_person(self, person: PersonInput) -> None:
        with self._personnel_gate:
            self._personnel.update_person(person)
            people = self._personnel.query_people()
        self._emit(
            "person_operation",
            {"action": "update", "message": "人员资料修改成功"},
        )
        self._emit("people_loaded", people)

    def _delete_person(self, employee_no: str) -> None:
        with self._personnel_gate:
            self._personnel.delete_person(employee_no)
            people = self._personnel.query_people()
        self._emit(
            "person_operation",
            {"action": "delete", "message": "指定人员删除成功"},
        )
        self._emit("people_loaded", people)
        self._emit("cards_loaded", (employee_no, ()))

    def _query_cards(self, employee_no: str) -> None:
        with self._personnel_gate:
            cards = self._personnel.query_cards(employee_no)
        self._emit("cards_loaded", (employee_no, cards))
        self._emit(
            "person_operation",
            {"action": "card-query", "message": f"已读取 {len(cards)} 张卡"},
        )

    def _add_card(self, employee_no: str, card_no: str) -> None:
        with self._personnel_gate:
            self._personnel.add_card(employee_no, card_no)
            cards = self._personnel.query_cards(employee_no)
        self._emit("cards_loaded", (employee_no, cards))
        self._emit(
            "person_operation",
            {"action": "card-create", "message": "卡片添加成功"},
        )

    def _delete_card(self, employee_no: str, card_no: str) -> None:
        with self._personnel_gate:
            self._personnel.delete_card(card_no)
            cards = self._personnel.query_cards(employee_no)
        self._emit("cards_loaded", (employee_no, cards))
        self._emit(
            "person_operation",
            {"action": "card-delete", "message": "指定卡片删除成功"},
        )

    def _upload_face(self, employee_no: str, image_path: Path) -> None:
        with self._personnel_gate:
            self._personnel.upload_face(employee_no, image_path)
            people = self._personnel.query_people()
        self._emit(
            "person_operation",
            {"action": "face-upload", "message": "人脸照片上传成功"},
        )
        self._emit("people_loaded", people)

    def _start_live_preview(
        self,
        window_handle: int,
        channel: int,
        stream_type: int,
    ) -> None:
        self._preview.start(window_handle, channel, stream_type)
        self._emit(
            "live_preview",
            {
                "running": True,
                "channel": channel,
                "streamType": stream_type,
                "message": "实时预览已启动",
            },
        )

    def _stop_live_preview(self) -> None:
        self._preview.stop()
        self._emit(
            "live_preview",
            {"running": False, "message": "实时预览已停止"},
        )

    def _open_door_locally(self) -> None:
        command_id = str(uuid.uuid4())
        try:
            self._door.open_once(1)
            result = build_command_result(
                command_id,
                self._identity.device_key,
                "succeeded",
                "本地界面已执行一次瞬时开门",
            )
        except HikvisionSdkError as exception:
            result = build_command_result(
                command_id,
                self._identity.device_key,
                "failed",
                exception.operation,
                exception.error_code,
            )
        self._store.enqueue(
            OutboxMessage(
                self._topics.command_result,
                result,
                f"local-command-result:{command_id}",
            )
        )
        self._emit("command_result", result)

    def _capture_locally(self, publish_to_mqtt: bool) -> None:
        capture_id = str(uuid.uuid4())
        try:
            self._perform_capture(
                capture_id=capture_id,
                requested_by="local",
                channel=self._capture.default_channel,
                publish_to_mqtt=publish_to_mqtt,
            )
        except Exception:
            # _perform_capture 已生成脱敏后的失败结果；这里只保留堆栈供诊断。
            LOGGER.exception("本地主动抓拍失败")

    def _perform_capture(
        self,
        capture_id: str,
        requested_by: str,
        channel: int,
        publish_to_mqtt: bool,
    ) -> dict[str, Any]:
        if not self._capture_gate.acquire(blocking=False):
            exception = RuntimeError("已有抓拍正在执行，请稍后再试")
            self._record_capture_failure(
                capture_id,
                requested_by,
                channel,
                publish_to_mqtt,
                exception,
            )
            raise exception

        try:
            raw_image = self._capture.capture(channel)
            captured_at = utc_now_text()
            chunks = ImageChunker().normalize_capture_and_chunk(
                capture_id=capture_id,
                image_bytes=raw_image,
                device_key=self._identity.device_key,
                channel=channel,
                requested_by=requested_by,
                captured_at=captured_at,
            )
            details: dict[str, Any] = {
                "captureId": capture_id,
                "channel": channel,
                "requestedBy": requested_by,
                "capturedAt": captured_at,
                "imageTopic": self._topics.camera_capture if publish_to_mqtt else None,
                "chunkCount": len(chunks.payloads),
                "sha256": chunks.metadata["sha256"],
                "transmittedBytes": chunks.metadata["transmittedBytes"],
            }
            capture_result = self._capture_result_payload(
                capture_id,
                requested_by,
                channel,
                "succeeded",
                "设备主动抓拍成功",
                details=details,
            )
            if publish_to_mqtt:
                messages = [
                    OutboxMessage(
                        self._topics.camera_capture,
                        payload,
                        f"capture:{capture_id}:{index}",
                    )
                    for index, payload in enumerate(chunks.payloads)
                ]
                messages.append(
                    OutboxMessage(
                        self._topics.camera_capture_result,
                        encode_json(capture_result),
                        f"capture-result:{capture_id}",
                    )
                )
                self._store.enqueue_many(messages)
                self._emit("queue", self._queue_snapshot())
            self._emit("preview", chunks.normalized_jpeg)
            self._emit("capture_result", capture_result)
            return details
        except Exception as exception:
            self._record_capture_failure(
                capture_id,
                requested_by,
                channel,
                publish_to_mqtt,
                exception,
            )
            raise
        finally:
            self._capture_gate.release()

    def _record_capture_failure(
        self,
        capture_id: str,
        requested_by: str,
        channel: int,
        publish_to_mqtt: bool,
        exception: Exception,
    ) -> None:
        error_code = (
            exception.error_code
            if isinstance(exception, HikvisionSdkError)
            else None
        )
        message = (
            exception.operation
            if isinstance(exception, HikvisionSdkError)
            else str(exception)
        )
        result = self._capture_result_payload(
            capture_id,
            requested_by,
            channel,
            "failed",
            message,
            error_code=error_code,
        )
        if publish_to_mqtt and self._store and self._topics:
            self._store.enqueue(
                OutboxMessage(
                    self._topics.camera_capture_result,
                    encode_json(result),
                    f"capture-result:{capture_id}",
                )
            )
            self._emit("queue", self._queue_snapshot())
        self._emit("capture_result", result)

    def _capture_result_payload(
        self,
        capture_id: str,
        requested_by: str,
        channel: int,
        status: str,
        message: str,
        error_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "schemaVersion": 1,
            "captureId": capture_id,
            "deviceKey": self._identity.device_key,
            "type": "camera.capture",
            "requestedBy": requested_by,
            "channel": channel,
            "status": status,
            "message": message,
            "errorCode": error_code,
            "completedAt": utc_now_text(),
        }
        if details:
            payload["details"] = details
        return payload

    def _query_access_status(
        self,
        publish: bool,
        report_error: bool,
    ) -> AccessControlStatus | None:
        try:
            status = self._status_reader.query(1)
            if publish:
                self._store.enqueue(
                    OutboxMessage(
                        self._topics.access_status,
                        encode_json(status.to_payload()),
                        f"access-status:{time.time_ns()}",
                    )
                )
                self._emit("queue", self._queue_snapshot())
            self._emit("access_status", status)
            return status
        except Exception as exception:
            LOGGER.exception("查询门禁状态失败")
            if report_error:
                self._emit("operation_error", ("门禁状态查询", str(exception)))
            return None

    def _heartbeat_loop(self) -> None:
        while not self._stop_event.wait(300):
            self._enqueue_status("online")
            if self._store:
                self._store.purge()

    def _enqueue_status(self, status: str) -> None:
        if not self._store or not self._topics or not self._identity:
            return
        payload = encode_json(
            {
                "schemaVersion": 1,
                "deviceKey": self._identity.device_key,
                "model": self._identity.model,
                "status": status,
                "gatewayVersion": __version__,
                "mqttConnected": bool(self._mqtt and self._mqtt.connected),
                "pendingMessages": self._store.pending_count(),
                "droppedEvents": self._dropped_events,
                "accessEventTopic": self._current_access_event_publish_topic(),
                "timestamp": utc_now_text(),
            }
        )
        self._store.enqueue(
            OutboxMessage(
                self._topics.gateway_status,
                payload,
                f"status:{status}:{time.time_ns()}",
            )
        )
        self._emit("queue", self._queue_snapshot())

    def _mqtt_status(self, component: str, text: str) -> None:
        self._emit("status", (component, text))
        if text == "已连接" and self.state == RuntimeState.RUNNING:
            self._enqueue_status("online")

    def _queue_snapshot(self) -> dict[str, int]:
        return {
            "sdkQueue": self._event_queue.qsize(),
            "commandQueue": self._command_queue.qsize(),
            "outbox": self._store.pending_count() if self._store else 0,
            "droppedEvents": self._dropped_events,
        }

    def _current_access_event_publish_topic(self) -> str:
        with self._state_lock:
            if self._access_event_publish_topic is None:
                raise RuntimeError("门禁事件发布 Topic 尚未初始化")
            return self._access_event_publish_topic

    def _start_operation_thread(
        self,
        name: str,
        operation: Callable[[], Any],
    ) -> None:
        """跟踪短时设备操作，确保停止时不会边抓拍边注销 SDK。"""

        def run() -> None:
            try:
                operation()
            except Exception as exception:
                LOGGER.exception("设备操作失败：%s", name)
                self._emit("operation_error", (name, str(exception)))
            finally:
                with self._operation_threads_lock:
                    self._operation_threads.discard(threading.current_thread())

        thread = threading.Thread(target=run, name=name, daemon=True)
        with self._operation_threads_lock:
            self._operation_threads.add(thread)
        thread.start()

    def _emit(self, event_name: str, payload: Any) -> None:
        try:
            self._ui_sink(event_name, payload)
        except Exception:
            LOGGER.exception("向 UI 队列发送事件失败")

    @staticmethod
    def _safe_queue_put(target: queue.Queue, value: object) -> None:
        try:
            target.put_nowait(value)
        except queue.Full:
            try:
                target.get_nowait()
                target.put_nowait(value)
            except queue.Empty:
                pass

    @staticmethod
    def _drain_queue(target: queue.Queue) -> None:
        while True:
            try:
                target.get_nowait()
            except queue.Empty:
                return

    @staticmethod
    def _safe_call(label: str, operation: Callable[[], Any]) -> None:
        try:
            operation()
        except Exception:
            LOGGER.exception("%s失败", label)
