"""Tkinter 桌面界面；所有后台结果通过 Queue 回到主线程。"""

from __future__ import annotations

import json
import queue
import time
import tkinter as tk
from io import BytesIO
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from typing import Any

from gateway.application import GatewayController, RuntimeState
from gateway.config import (
    DEFAULT_CERT_DIR,
    DEFAULT_SDK_DIR,
    BrokerConfig,
    DeviceConfig,
    GatewayConfig,
    SettingsStore,
)
from gateway.domain import AccessControlStatus, AccessEvent, DeviceIdentity
from gateway.device.personnel import PersonInput, PersonRecord
from gateway.messaging.topics import validate_exact_topic
from gateway.ui.styles import (
    BACKGROUND,
    BORDER,
    BRAND_RED,
    BRAND_RED_SOFT,
    FONT_FAMILY,
    METRIC_STYLE_BY_TONE,
    MONO_FONT_FAMILY,
    MUTED,
    SELECTION,
    SURFACE,
    TEXT,
    TONE_COLORS,
    configure_styles,
    event_tone,
    log_tone,
    status_tone,
)


class GatewayApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("DS-K1T671M MQTT 网关")
        self.root.geometry("1220x840")
        self.root.minsize(1024, 700)
        self.root.configure(background=BACKGROUND)
        self._events: queue.Queue[tuple[str, Any]] = queue.Queue()
        self._controller = GatewayController(self._post_event)
        self._settings_store = SettingsStore()
        self._settings = self._settings_store.load()
        self._closing = False
        self._close_deadline = 0.0
        self._preview_reference = None
        self._metric_labels: dict[str, ttk.Label] = {}
        self._person_records: dict[str, PersonRecord] = {}
        self._person_action_buttons: list[ttk.Button] = []

        self._create_variables()
        self._build_ui()
        self._set_state(RuntimeState.STOPPED.value)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._drain_events)

    def _create_variables(self) -> None:
        device = self._settings.get("device", {})
        broker = self._settings.get("broker", {})
        self.device_ip = tk.StringVar(value=device.get("ip", "192.0.2.10"))
        self.device_port = tk.StringVar(value=str(device.get("port", 8000)))
        self.device_username = tk.StringVar(
            value=device.get("username", "example-user")
        )
        self.device_password = tk.StringVar(value="")
        self.sdk_dir = tk.StringVar(
            value=device.get("sdk_dir", str(DEFAULT_SDK_DIR))
        )
        self.broker_host = tk.StringVar(value=broker.get("host", "127.0.0.1"))
        self.broker_port = tk.StringVar(value="8883")
        self.broker_username = tk.StringVar(value=broker.get("username", ""))
        self.broker_password = tk.StringVar(value="")
        self.ca_cert = tk.StringVar(
            value=broker.get("ca_certificate", str(DEFAULT_CERT_DIR / "ca.crt.pem"))
        )
        self.client_cert = tk.StringVar(
            value=broker.get(
                "client_certificate", str(DEFAULT_CERT_DIR / "client-a.crt.pem")
            )
        )
        self.client_key = tk.StringVar(
            value=broker.get(
                "client_private_key", str(DEFAULT_CERT_DIR / "client-a.key.pem")
            )
        )
        self.key_password = tk.StringVar(value="")
        self.include_picture = tk.BooleanVar(
            value=bool(self._settings.get("include_picture", True))
        )
        self.command_secret = tk.StringVar(value="")
        self.remote_enabled = tk.BooleanVar(value=False)
        self.remote_capture_enabled = tk.BooleanVar(value=False)
        self.publish_local_capture = tk.BooleanVar(value=False)
        self.door_status_summary = tk.StringVar(value="门禁状态：尚未查询")
        self.preview_meta = tk.StringVar(value="尚无抓拍图片")
        self.event_summary = tk.StringVar(value="等待设备上报门禁事件")
        self.runtime_status = tk.StringVar(value="未启动")
        self.device_status = tk.StringVar(value="未连接")
        self.mqtt_status = tk.StringVar(value="未连接")
        self.device_key = tk.StringVar(value="-")
        self.queue_status = tk.StringVar(value="SDK 0 / 命令 0 / Outbox 0 / 丢弃 0")
        self.subscription_topic = tk.StringVar(value="")
        self.subscription_status = tk.StringVar(value="尚未收到自选订阅消息")
        self.access_event_publish_topic = tk.StringVar(
            value=str(self._settings.get("access_event_publish_topic", ""))
        )
        self.effective_publish_topic = tk.StringVar(
            value="系统默认（设备登录后生成）"
        )
        self.person_employee_no = tk.StringVar(value="")
        self.person_name = tk.StringVar(value="")
        self.person_enabled = tk.BooleanVar(value=True)
        self.person_valid_begin = tk.StringVar(value="2020-01-01T00:00:00")
        self.person_valid_end = tk.StringVar(value="2037-12-31T23:59:59")
        self.person_door_no = tk.StringVar(value="1")
        self.person_card_no = tk.StringVar(value="")
        self.person_face_path = tk.StringVar(value="")
        self.person_status = tk.StringVar(value="网关启动后可读取设备人员")
        self.live_preview_channel = tk.StringVar(value="1")
        self.live_preview_stream = tk.StringVar(value="子码流（推荐）")
        self.live_preview_status = tk.StringVar(value="实时预览尚未启动")
        self._custom_topics: set[str] = set()
        saved_topics = self._settings.get("custom_subscriptions", [])
        if isinstance(saved_topics, list):
            for topic in saved_topics:
                try:
                    self._custom_topics.add(validate_exact_topic(topic))
                except ValueError:
                    # settings.json 可以被手工编辑；无效值只忽略，不阻止界面启动。
                    continue

    def _build_ui(self) -> None:
        style = ttk.Style()
        configure_styles(style)

        outer = ttk.Frame(self.root, style="App.TFrame", padding=(18, 16))
        outer.pack(fill=tk.BOTH, expand=True)

        header = ttk.Frame(outer, style="Brand.TFrame", padding=(20, 14))
        header.pack(fill=tk.X)
        header.columnconfigure(0, weight=1)
        ttk.Label(
            header,
            text="HIKVISION  ACCESS GATEWAY",
            style="BrandTitle.TLabel",
        ).grid(row=0, column=0, sticky=tk.W)
        ttk.Label(
            header,
            text="DS-K1T671M · HCNetSDK门禁接入 · MQTT 3.1.1 mTLS",
            style="BrandSubtitle.TLabel",
        ).grid(row=1, column=0, sticky=tk.W, pady=(3, 0))
        ttk.Label(
            header,
            text="SECURE CONTROL CONSOLE",
            style="BrandMeta.TLabel",
        ).grid(row=0, column=1, rowspan=2, sticky=tk.E)

        status = ttk.Frame(outer, style="App.TFrame")
        status.pack(fill=tk.X, pady=(12, 12))
        for index in range(4):
            status.columnconfigure(index, weight=1, uniform="metrics")
        self._metric(status, "运行状态", self.runtime_status, 0, "runtime")
        self._metric(status, "海康设备", self.device_status, 1, "device")
        self._metric(status, "MQTT通道", self.mqtt_status, 2, "mqtt")
        self._metric(status, "DEVICE KEY", self.device_key, 3, "device_key")

        notebook = ttk.Notebook(outer)
        notebook.pack(fill=tk.BOTH, expand=True)
        connection_tab = ttk.Frame(
            notebook, padding=14, style="App.TFrame"
        )
        event_tab = ttk.Frame(notebook, padding=14, style="App.TFrame")
        personnel_tab = ttk.Frame(notebook, padding=14, style="App.TFrame")
        live_preview_tab = ttk.Frame(notebook, padding=14, style="App.TFrame")
        subscription_tab = ttk.Frame(
            notebook, padding=14, style="App.TFrame"
        )
        log_tab = ttk.Frame(notebook, padding=14, style="App.TFrame")
        notebook.add(connection_tab, text=" 连接与控制 ")
        notebook.add(live_preview_tab, text=" 实时预览 ")
        notebook.add(personnel_tab, text=" 人员管理 ")
        notebook.add(event_tab, text=" 实时事件 ")
        notebook.add(subscription_tab, text=" Topic管理 ")
        notebook.add(log_tab, text=" 运行日志 ")
        self._build_connection_tab(connection_tab)
        self._build_live_preview_tab(live_preview_tab)
        self._build_personnel_tab(personnel_tab)
        self._build_event_tab(event_tab)
        self._build_subscription_tab(subscription_tab)
        self._build_log_tab(log_tab)

    def _build_connection_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=3)
        parent.columnconfigure(1, weight=2)
        parent.rowconfigure(0, weight=1)

        config_notebook = ttk.Notebook(parent)
        config_notebook.grid(
            row=0,
            column=0,
            sticky="nsew",
            padx=(0, 7),
        )
        device_frame = ttk.Frame(
            config_notebook,
            padding=14,
            style="Surface.TFrame",
        )
        broker_frame = ttk.Frame(
            config_notebook,
            padding=14,
            style="Surface.TFrame",
        )
        config_notebook.add(device_frame, text=" 海康设备配置 ")
        config_notebook.add(broker_frame, text=" Broker与证书 ")
        device_frame.columnconfigure(1, weight=1)
        broker_frame.columnconfigure(1, weight=1)

        ttk.Label(
            device_frame,
            text="HCNetSDK登录参数 · 设备密码仅保留在当前进程内",
            style="Hint.TLabel",
        ).grid(row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 8))
        row = 1
        row = self._entry(device_frame, row, "设备 IP", self.device_ip)
        row = self._entry(device_frame, row, "SDK端口", self.device_port)
        row = self._entry(device_frame, row, "设备用户名", self.device_username)
        row = self._entry(device_frame, row, "设备密码", self.device_password, secret=True)
        row = self._path_entry(device_frame, row, "SDK库目录", self.sdk_dir, directory=True)
        ttk.Checkbutton(
            device_frame,
            text="发送抓拍图 Base64（正常单条，超限自动分片）",
            variable=self.include_picture,
        ).grid(
            row=row, column=0, columnspan=2, sticky=tk.W, pady=6
        )

        ttk.Label(
            broker_frame,
            text="固定使用MQTT 3.1.1、QoS 0和双向TLS证书",
            style="Hint.TLabel",
        ).grid(row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 8))
        row = 1
        row = self._entry(broker_frame, row, "Broker地址", self.broker_host)
        row = self._entry(broker_frame, row, "端口", self.broker_port, readonly=True)
        row = self._entry(broker_frame, row, "MQTT用户名", self.broker_username)
        row = self._entry(broker_frame, row, "MQTT密码", self.broker_password, secret=True)
        row = self._path_entry(broker_frame, row, "CA证书", self.ca_cert)
        row = self._path_entry(broker_frame, row, "客户端证书", self.client_cert)
        row = self._path_entry(broker_frame, row, "客户端私钥", self.client_key)
        row = self._entry(broker_frame, row, "私钥密码（可空）", self.key_password, secret=True)

        controls = ttk.LabelFrame(
            parent,
            text="运行与安全控制",
            style="Card.TLabelframe",
            padding=14,
        )
        controls.grid(
            row=0,
            column=1,
            sticky="nsew",
            padx=(7, 0),
        )
        controls.columnconfigure(1, weight=1)
        ttk.Label(
            controls,
            text="高风险功能默认关闭；开门会再次要求现场确认。",
            style="Hint.TLabel",
        ).grid(row=0, column=0, columnspan=3, sticky=tk.W, pady=(0, 8))
        ttk.Label(
            controls,
            text="远程命令密钥",
            style="FieldLabel.TLabel",
        ).grid(row=1, column=0, sticky=tk.W)
        ttk.Entry(controls, textvariable=self.command_secret, show="*").grid(
            row=1, column=1, columnspan=2, sticky="ew", padx=(10, 0)
        )

        risk_panel = ttk.Frame(
            controls,
            style="Risk.TFrame",
            padding=(10, 8),
        )
        risk_panel.grid(row=2, column=0, columnspan=3, sticky="ew", pady=(10, 0))
        risk_panel.columnconfigure(0, weight=1)
        self.remote_check = ttk.Checkbutton(
            risk_panel,
            text="允许 MQTT 远程瞬时开门",
            variable=self.remote_enabled,
            command=self._toggle_remote,
            style="Risk.TCheckbutton",
        )
        self.remote_check.grid(row=0, column=0, sticky=tk.W)
        self.remote_capture_check = ttk.Checkbutton(
            risk_panel,
            text="允许 MQTT 远程主动抓拍",
            variable=self.remote_capture_enabled,
            command=self._toggle_remote_capture,
            style="Risk.TCheckbutton",
        )
        self.remote_capture_check.grid(
            row=1,
            column=0,
            sticky=tk.W,
            pady=(6, 0),
        )

        action_bar = ttk.Frame(controls, style="Surface.TFrame")
        action_bar.grid(row=3, column=0, columnspan=3, sticky="ew", pady=(12, 0))
        action_bar.columnconfigure((0, 1, 2), weight=1, uniform="actions")
        self.start_button = ttk.Button(
            action_bar,
            text="启动网关",
            command=self._start,
            style="Primary.TButton",
        )
        self.start_button.grid(row=0, column=0, sticky="ew", padx=(0, 5))
        self.stop_button = ttk.Button(
            action_bar,
            text="停止网关",
            command=self._stop,
            style="Secondary.TButton",
        )
        self.stop_button.grid(row=0, column=1, sticky="ew", padx=5)
        self.open_button = ttk.Button(
            action_bar,
            text="本地瞬时开门",
            command=self._local_open,
            style="Danger.TButton",
        )
        self.open_button.grid(row=0, column=2, sticky="ew", padx=(5, 0))

        device_action_bar = ttk.Frame(controls, style="Surface.TFrame")
        device_action_bar.grid(
            row=4,
            column=0,
            columnspan=3,
            sticky="ew",
            pady=(8, 0),
        )
        device_action_bar.columnconfigure((0, 1, 2), weight=1, uniform="actions")
        self.capture_button = ttk.Button(
            device_action_bar,
            text="本地主动抓拍",
            command=self._local_capture,
            style="Secondary.TButton",
        )
        self.capture_button.grid(row=0, column=0, sticky="ew", padx=(0, 5))
        self.status_button = ttk.Button(
            device_action_bar,
            text="刷新门禁状态",
            command=self._refresh_access_status,
            style="Secondary.TButton",
        )
        self.status_button.grid(row=0, column=1, sticky="ew", padx=5)
        ttk.Checkbutton(
            device_action_bar,
            text="本地抓拍后发布 MQTT",
            variable=self.publish_local_capture,
        ).grid(row=0, column=2, sticky=tk.W, padx=(12, 0))
        ttk.Label(
            controls,
            textvariable=self.queue_status,
            style="InfoStrip.TLabel",
        ).grid(
            row=5,
            column=0,
            columnspan=3,
            sticky="ew",
            pady=(12, 0),
        )
        ttk.Label(
            controls,
            textvariable=self.door_status_summary,
            style="InfoStrip.TLabel",
        ).grid(
            row=6,
            column=0,
            columnspan=3,
            sticky="ew",
            pady=(6, 0),
        )

    def _build_live_preview_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        heading = ttk.Frame(parent, style="App.TFrame")
        heading.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        heading.columnconfigure(0, weight=1)
        ttk.Label(
            heading,
            text="设备实时预览",
            style="PageTitle.TLabel",
        ).grid(row=0, column=0, sticky=tk.W)
        ttk.Label(
            heading,
            text="HCNetSDK直接渲染到本机窗口 · 视频不经过MQTT、不保存录像",
            style="PageHint.TLabel",
        ).grid(row=1, column=0, sticky=tk.W, pady=(2, 0))

        video_card = ttk.Frame(parent, style="Card.TFrame", padding=1)
        video_card.grid(row=1, column=0, sticky="nsew")
        video_card.columnconfigure(0, weight=1)
        video_card.rowconfigure(0, weight=1)
        # HCNetSDK只接收原生HWND；这里不在SDK线程中调用任何Tkinter方法。
        self.live_video_surface = tk.Frame(
            video_card,
            background="#171717",
            highlightthickness=0,
        )
        self.live_video_surface.grid(row=0, column=0, sticky="nsew")

        controls = ttk.Frame(parent, style="Surface.TFrame", padding=(12, 10))
        controls.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        controls.columnconfigure(5, weight=1)
        ttk.Label(controls, text="通道", style="FieldLabel.TLabel").grid(
            row=0, column=0, sticky=tk.W
        )
        ttk.Entry(
            controls,
            textvariable=self.live_preview_channel,
            width=7,
        ).grid(row=0, column=1, padx=(6, 14))
        ttk.Label(controls, text="码流", style="FieldLabel.TLabel").grid(
            row=0, column=2, sticky=tk.W
        )
        ttk.Combobox(
            controls,
            textvariable=self.live_preview_stream,
            values=("子码流（推荐）", "主码流"),
            state="readonly",
            width=15,
        ).grid(row=0, column=3, padx=(6, 14))
        self.live_preview_start_button = ttk.Button(
            controls,
            text="开始预览",
            command=self._start_live_preview,
            style="Primary.TButton",
        )
        self.live_preview_start_button.grid(row=0, column=4, padx=(0, 6))
        self.live_preview_stop_button = ttk.Button(
            controls,
            text="停止预览",
            command=self._stop_live_preview,
            style="Secondary.TButton",
        )
        self.live_preview_stop_button.grid(row=0, column=5, sticky=tk.W)
        ttk.Label(
            controls,
            textvariable=self.live_preview_status,
            style="InfoStrip.TLabel",
        ).grid(row=0, column=6, sticky=tk.E, padx=(14, 0))

    def _build_personnel_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=3)
        parent.columnconfigure(1, weight=2)
        parent.rowconfigure(1, weight=1)

        heading = ttk.Frame(parent, style="App.TFrame")
        heading.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        heading.columnconfigure(0, weight=1)
        ttk.Label(
            heading,
            text="设备人员管理",
            style="PageTitle.TLabel",
        ).grid(row=0, column=0, sticky=tk.W)
        ttk.Label(
            heading,
            text="人员、卡片和人脸直接写入门禁设备；不通过MQTT保存生物特征",
            style="PageHint.TLabel",
        ).grid(row=1, column=0, sticky=tk.W, pady=(2, 0))
        refresh_button = ttk.Button(
            heading,
            text="刷新人员",
            command=self._refresh_people,
            style="Primary.TButton",
        )
        refresh_button.grid(row=0, column=1, rowspan=2, sticky=tk.E)
        self._person_action_buttons.append(refresh_button)

        people_frame = ttk.LabelFrame(
            parent,
            text="设备人员列表",
            style="Card.TLabelframe",
            padding=10,
        )
        people_frame.grid(row=1, column=0, sticky="nsew", padx=(0, 7))
        people_frame.columnconfigure(0, weight=1)
        people_frame.rowconfigure(0, weight=1)
        columns = (
            "employee",
            "name",
            "enabled",
            "valid_end",
            "door",
            "cards",
            "faces",
        )
        self.person_tree = ttk.Treeview(
            people_frame,
            columns=columns,
            show="headings",
            selectmode="browse",
        )
        headings = {
            "employee": "工号",
            "name": "姓名",
            "enabled": "状态",
            "valid_end": "有效期至",
            "door": "门权限",
            "cards": "卡数",
            "faces": "人脸",
        }
        widths = {
            "employee": 125,
            "name": 110,
            "enabled": 65,
            "valid_end": 165,
            "door": 85,
            "cards": 55,
            "faces": 55,
        }
        for column in columns:
            self.person_tree.heading(column, text=headings[column])
            self.person_tree.column(column, width=widths[column], anchor=tk.W)
        self.person_tree.grid(row=0, column=0, sticky="nsew")
        people_scroll = ttk.Scrollbar(
            people_frame,
            orient=tk.VERTICAL,
            command=self.person_tree.yview,
        )
        people_scroll.grid(row=0, column=1, sticky="ns")
        self.person_tree.configure(yscrollcommand=people_scroll.set)
        self.person_tree.bind("<<TreeviewSelect>>", self._select_person)

        editor = ttk.Notebook(parent)
        editor.grid(row=1, column=1, sticky="nsew", padx=(7, 0))
        basic = ttk.Frame(editor, padding=12, style="Surface.TFrame")
        credentials = ttk.Frame(editor, padding=12, style="Surface.TFrame")
        editor.add(basic, text=" 基本资料 ")
        editor.add(credentials, text=" 人脸与卡片 ")
        basic.columnconfigure(1, weight=1)
        credentials.columnconfigure(0, weight=1)

        row = 0
        row = self._entry(basic, row, "工号", self.person_employee_no)
        row = self._entry(basic, row, "姓名", self.person_name)
        row = self._entry(basic, row, "生效时间", self.person_valid_begin)
        row = self._entry(basic, row, "失效时间", self.person_valid_end)
        row = self._entry(basic, row, "门号", self.person_door_no)
        ttk.Checkbutton(
            basic,
            text="人员权限有效",
            variable=self.person_enabled,
        ).grid(row=row, column=0, columnspan=2, sticky=tk.W, pady=6)
        row += 1
        actions = ttk.Frame(basic, style="Surface.TFrame")
        actions.grid(row=row, column=0, columnspan=2, sticky="ew", pady=(10, 0))
        actions.columnconfigure((0, 1), weight=1, uniform="person-actions")
        for index, (text, command, style_name) in enumerate(
            (
                ("新增人员", self._create_person, "Primary.TButton"),
                ("保存修改", self._update_person, "Secondary.TButton"),
            )
        ):
            button = ttk.Button(
                actions,
                text=text,
                command=command,
                style=style_name,
            )
            button.grid(row=0, column=index, sticky="ew", padx=(0, 5) if index == 0 else (5, 0))
            self._person_action_buttons.append(button)
        delete_button = ttk.Button(
            basic,
            text="删除当前人员",
            command=self._delete_person,
            style="Danger.TButton",
        )
        delete_button.grid(row=row + 1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self._person_action_buttons.append(delete_button)
        ttk.Label(
            basic,
            text="删除不可恢复，并可能连带删除该人员的人脸和卡片。",
            style="Hint.TLabel",
            wraplength=360,
        ).grid(row=row + 2, column=0, columnspan=2, sticky=tk.W, pady=(8, 0))

        face_group = ttk.LabelFrame(
            credentials,
            text="人脸照片",
            style="Card.TLabelframe",
            padding=10,
        )
        face_group.grid(row=0, column=0, sticky="ew")
        face_group.columnconfigure(0, weight=1)
        ttk.Entry(face_group, textvariable=self.person_face_path).grid(
            row=0, column=0, sticky="ew"
        )
        choose_face_button = ttk.Button(
            face_group,
            text="选择图片",
            command=self._choose_face,
            style="Ghost.TButton",
        )
        choose_face_button.grid(row=0, column=1, padx=(6, 0))
        upload_face_button = ttk.Button(
            face_group,
            text="上传/替换人脸",
            command=self._upload_face,
            style="Primary.TButton",
        )
        upload_face_button.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self._person_action_buttons.extend((choose_face_button, upload_face_button))
        ttk.Label(
            face_group,
            text="支持常见图片格式；网关会转为不超过200 KiB的JPEG后直传设备。",
            style="Hint.TLabel",
            wraplength=360,
        ).grid(row=2, column=0, columnspan=2, sticky=tk.W, pady=(7, 0))

        card_group = ttk.LabelFrame(
            credentials,
            text="卡片",
            style="Card.TLabelframe",
            padding=10,
        )
        card_group.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        card_group.columnconfigure(0, weight=1)
        credentials.rowconfigure(1, weight=1)
        ttk.Entry(card_group, textvariable=self.person_card_no).grid(
            row=0, column=0, sticky="ew"
        )
        add_card_button = ttk.Button(
            card_group,
            text="添加卡片",
            command=self._add_card,
            style="Primary.TButton",
        )
        add_card_button.grid(row=0, column=1, padx=(6, 0))
        self.person_card_list = tk.Listbox(
            card_group,
            height=7,
            exportselection=False,
            background=SURFACE,
            foreground=TEXT,
            selectbackground=SELECTION,
            selectforeground=TEXT,
            highlightbackground=BORDER,
            relief=tk.FLAT,
            font=(MONO_FONT_FAMILY, 9),
        )
        self.person_card_list.grid(row=1, column=0, columnspan=2, sticky="nsew", pady=(8, 0))
        self.person_card_list.bind("<<ListboxSelect>>", self._select_person_card)
        card_group.rowconfigure(1, weight=1)
        card_actions = ttk.Frame(card_group, style="Surface.TFrame")
        card_actions.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        card_actions.columnconfigure((0, 1), weight=1, uniform="card-actions")
        query_card_button = ttk.Button(
            card_actions,
            text="查询此人卡片",
            command=self._query_cards,
            style="Secondary.TButton",
        )
        query_card_button.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        delete_card_button = ttk.Button(
            card_actions,
            text="删除所选卡片",
            command=self._delete_card,
            style="Danger.TButton",
        )
        delete_card_button.grid(row=0, column=1, sticky="ew", padx=(4, 0))
        self._person_action_buttons.extend(
            (add_card_button, query_card_button, delete_card_button)
        )

        ttk.Label(
            parent,
            textvariable=self.person_status,
            style="InfoStrip.TLabel",
        ).grid(row=2, column=0, columnspan=2, sticky="ew", pady=(10, 0))

    def _build_event_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=3)
        parent.columnconfigure(1, weight=1)
        parent.rowconfigure(1, weight=1)

        title_area = ttk.Frame(parent, style="App.TFrame")
        title_area.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 10))
        title_area.columnconfigure(0, weight=1)
        ttk.Label(
            title_area,
            text="实时门禁事件",
            style="PageTitle.TLabel",
        ).grid(row=0, column=0, sticky=tk.W)
        ttk.Label(
            title_area,
            text="中文事件分类着色 · 卡号与工号仅显示脱敏值",
            style="PageHint.TLabel",
        ).grid(row=1, column=0, sticky=tk.W, pady=(2, 0))

        event_frame = ttk.LabelFrame(
            parent,
            text="事件流",
            style="Card.TLabelframe",
            padding=10,
        )
        event_frame.grid(row=1, column=0, sticky="nsew", padx=(0, 7))
        event_frame.columnconfigure(0, weight=1)
        event_frame.rowconfigure(1, weight=1)
        ttk.Label(
            event_frame,
            textvariable=self.event_summary,
            style="Hint.TLabel",
        ).grid(row=0, column=0, sticky=tk.W, pady=(0, 7))

        columns = ("time", "event", "door", "employee", "card", "image")
        self.event_tree = ttk.Treeview(
            event_frame,
            columns=columns,
            show="headings",
            height=20,
        )
        headings = {
            "time": "时间",
            "event": "中文事件",
            "door": "门",
            "employee": "工号",
            "card": "卡号",
            "image": "图片",
        }
        widths = {"time": 175, "event": 210, "door": 50, "employee": 110, "card": 120, "image": 70}
        for column in columns:
            self.event_tree.heading(column, text=headings[column])
            self.event_tree.column(column, width=widths[column], anchor=tk.W)
        for tone, (foreground, background) in TONE_COLORS.items():
            self.event_tree.tag_configure(
                tone,
                foreground=foreground,
                background=background,
            )
        self.event_tree.grid(row=1, column=0, sticky="nsew")
        event_scroll = ttk.Scrollbar(
            event_frame,
            orient=tk.VERTICAL,
            command=self.event_tree.yview,
        )
        event_scroll.grid(row=1, column=1, sticky="ns")
        self.event_tree.configure(yscrollcommand=event_scroll.set)

        preview_frame = ttk.LabelFrame(
            parent,
            text="抓拍与门禁状态",
            style="Card.TLabelframe",
            padding=10,
        )
        preview_frame.grid(row=1, column=1, sticky="nsew", padx=(7, 0))
        preview_frame.columnconfigure(0, weight=1)
        preview_frame.rowconfigure(0, weight=1)
        self.preview_label = ttk.Label(
            preview_frame,
            text="暂无图片",
            anchor=tk.CENTER,
            style="Preview.TLabel",
        )
        self.preview_label.grid(row=0, column=0, sticky="nsew")
        ttk.Label(
            preview_frame,
            textvariable=self.preview_meta,
            style="Hint.TLabel",
            anchor=tk.CENTER,
        ).grid(row=1, column=0, sticky="ew", pady=(8, 10))
        ttk.Separator(preview_frame).grid(row=2, column=0, sticky="ew")
        ttk.Label(
            preview_frame,
            text="最近一次门禁状态",
            font=(FONT_FAMILY, 9, "bold"),
        ).grid(row=3, column=0, sticky=tk.W, pady=(10, 4))
        ttk.Label(
            preview_frame,
            textvariable=self.door_status_summary,
            style="Hint.TLabel",
            wraplength=300,
            justify=tk.LEFT,
        ).grid(row=4, column=0, sticky="ew")

    def _build_subscription_tab(self, parent: ttk.Frame) -> None:
        """创建精确 Topic 管理区和脱敏后的消息预览区。"""

        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(3, weight=1)

        publish_controls = ttk.LabelFrame(
            parent,
            text="门禁事件自定义发布 Topic",
            style="Card.TLabelframe",
            padding=12,
        )
        publish_controls.grid(row=0, column=0, sticky="ew")
        publish_controls.columnconfigure(1, weight=1)
        ttk.Label(publish_controls, text="发布Topic").grid(
            row=0, column=0, sticky=tk.W
        )
        ttk.Entry(
            publish_controls, textvariable=self.access_event_publish_topic
        ).grid(row=0, column=1, sticky="ew", padx=8)
        self.publish_topic_button = ttk.Button(
            publish_controls,
            text="保存并应用",
            command=self._apply_publish_topic,
            style="Primary.TButton",
        )
        self.publish_topic_button.grid(row=0, column=2)
        ttk.Label(publish_controls, text="当前生效：").grid(
            row=1, column=0, sticky=tk.W, pady=(8, 0)
        )
        ttk.Label(
            publish_controls,
            textvariable=self.effective_publish_topic,
            font=(FONT_FAMILY, 9, "bold"),
        ).grid(row=1, column=1, columnspan=2, sticky=tk.W, pady=(8, 0))
        ttk.Label(
            publish_controls,
            text="留空恢复系统默认；运行中应用只影响之后新产生的门禁文本事件。",
        ).grid(row=2, column=0, columnspan=3, sticky=tk.W, pady=(8, 0))

        controls = ttk.LabelFrame(
            parent,
            text="精确 Topic（QoS 0）",
            style="Card.TLabelframe",
            padding=12,
        )
        controls.grid(row=1, column=0, sticky="ew", pady=(10, 0))
        controls.columnconfigure(1, weight=1)
        ttk.Label(controls, text="Topic").grid(row=0, column=0, sticky=tk.W)
        ttk.Entry(controls, textvariable=self.subscription_topic).grid(
            row=0, column=1, sticky="ew", padx=8
        )
        self.subscribe_button = ttk.Button(
            controls,
            text="订阅/保存",
            command=self._subscribe_topic,
            style="Primary.TButton",
        )
        self.subscribe_button.grid(row=0, column=2, padx=(0, 6))
        self.unsubscribe_button = ttk.Button(
            controls,
            text="取消/移除",
            command=self._unsubscribe_topic,
            style="Danger.TButton",
        )
        self.unsubscribe_button.grid(row=0, column=3)
        ttk.Label(
            controls,
            text="当前 Broker 仅支持精确 Topic；禁止 +、#，重连后自动恢复。",
        ).grid(row=1, column=0, columnspan=4, sticky=tk.W, pady=(8, 0))

        saved = ttk.LabelFrame(
            parent,
            text="已保存的自选订阅",
            style="Card.TLabelframe",
            padding=10,
        )
        saved.grid(row=2, column=0, sticky="ew", pady=10)
        saved.columnconfigure(0, weight=1)
        self.subscription_list = tk.Listbox(
            saved,
            height=5,
            exportselection=False,
            background=SURFACE,
            foreground=TEXT,
            selectbackground=SELECTION,
            selectforeground=TEXT,
            highlightbackground=BORDER,
            highlightcolor=BRAND_RED,
            relief=tk.FLAT,
            font=(MONO_FONT_FAMILY, 9),
        )
        self.subscription_list.grid(row=0, column=0, sticky="ew")
        subscription_scroll = ttk.Scrollbar(
            saved, orient=tk.VERTICAL, command=self.subscription_list.yview
        )
        subscription_scroll.grid(row=0, column=1, sticky="ns")
        self.subscription_list.configure(yscrollcommand=subscription_scroll.set)
        self.subscription_list.bind("<<ListboxSelect>>", self._select_subscription)
        self._refresh_subscription_list()

        messages = ttk.LabelFrame(
            parent,
            text="收到的消息（Base64字段不显示原文）",
            style="Card.TLabelframe",
            padding=10,
        )
        messages.grid(row=3, column=0, sticky="nsew")
        messages.columnconfigure(0, weight=1)
        messages.rowconfigure(1, weight=1)
        ttk.Label(messages, textvariable=self.subscription_status).grid(
            row=0, column=0, sticky=tk.W, pady=(0, 6)
        )
        columns = ("time", "topic", "bytes", "payload")
        self.subscription_tree = ttk.Treeview(
            messages, columns=columns, show="headings", height=14
        )
        headings = {
            "time": "接收时间",
            "topic": "Topic",
            "bytes": "字节数",
            "payload": "Payload预览",
        }
        widths = {"time": 90, "topic": 330, "bytes": 70, "payload": 560}
        for column in columns:
            self.subscription_tree.heading(column, text=headings[column])
            self.subscription_tree.column(column, width=widths[column], anchor=tk.W)
        self.subscription_tree.grid(row=1, column=0, sticky="nsew")
        message_scroll = ttk.Scrollbar(
            messages, orient=tk.VERTICAL, command=self.subscription_tree.yview
        )
        message_scroll.grid(row=1, column=1, sticky="ns")
        self.subscription_tree.configure(yscrollcommand=message_scroll.set)

    def _build_log_tab(self, parent: ttk.Frame) -> None:
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)
        toolbar = ttk.Frame(parent, style="App.TFrame")
        toolbar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        toolbar.columnconfigure(0, weight=1)
        ttk.Label(
            toolbar,
            text="运行日志",
            style="PageTitle.TLabel",
        ).grid(row=0, column=0, sticky=tk.W)
        ttk.Label(
            toolbar,
            text="界面仅显示脱敏内容；清空显示不会删除 runtime/logs 中的文件。",
            style="PageHint.TLabel",
        ).grid(row=1, column=0, sticky=tk.W, pady=(2, 0))
        ttk.Button(
            toolbar,
            text="清空界面日志",
            command=self._clear_log_display,
            style="Secondary.TButton",
        ).grid(row=0, column=1, rowspan=2, sticky=tk.E)

        self.log_text = ScrolledText(
            parent,
            wrap=tk.WORD,
            state=tk.DISABLED,
            font=(MONO_FONT_FAMILY, 10),
            background=SURFACE,
            foreground=TEXT,
            insertbackground=TEXT,
            selectbackground=BRAND_RED_SOFT,
            relief=tk.FLAT,
            borderwidth=1,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self.log_text.grid(row=1, column=0, sticky="nsew")
        self.log_text.tag_configure("timestamp", foreground=MUTED)
        for tone, (foreground, _background) in TONE_COLORS.items():
            self.log_text.tag_configure(
                tone,
                foreground=foreground,
                font=(MONO_FONT_FAMILY, 10, "bold"),
            )

    def _metric(
        self,
        parent: ttk.Frame,
        title: str,
        variable: tk.StringVar,
        column: int,
        key: str,
    ) -> None:
        frame = ttk.Frame(
            parent,
            padding=(12, 9),
            style="MetricCard.TFrame",
        )
        padx = (0, 6) if column == 0 else (6, 6)
        if column == 3:
            padx = (6, 0)
        frame.grid(row=0, column=column, sticky="ew", padx=padx)
        ttk.Label(frame, text=title, style="MetricTitle.TLabel").pack(
            anchor=tk.W
        )
        value_label = ttk.Label(
            frame,
            textvariable=variable,
            style="MetricNeutral.TLabel",
        )
        value_label.pack(anchor=tk.W, pady=(3, 0))
        self._metric_labels[key] = value_label

    def _entry(self, parent, row, label, variable, secret=False, readonly=False):
        ttk.Label(
            parent,
            text=label,
            style="FieldLabel.TLabel",
        ).grid(row=row, column=0, sticky=tk.W, pady=4)
        ttk.Entry(
            parent,
            textvariable=variable,
            show="*" if secret else "",
            state="readonly" if readonly else "normal",
        ).grid(row=row, column=1, sticky="ew", padx=(10, 0), pady=4)
        return row + 1

    def _path_entry(self, parent, row, label, variable, directory=False):
        ttk.Label(
            parent,
            text=label,
            style="FieldLabel.TLabel",
        ).grid(row=row, column=0, sticky=tk.W, pady=4)
        holder = ttk.Frame(parent, style="Surface.TFrame")
        holder.grid(row=row, column=1, sticky="ew", padx=(10, 0), pady=4)
        holder.columnconfigure(0, weight=1)
        ttk.Entry(holder, textvariable=variable).grid(row=0, column=0, sticky="ew")
        ttk.Button(
            holder,
            text="选择",
            command=lambda: self._choose_path(variable, directory),
            style="Ghost.TButton",
        ).grid(row=0, column=1, padx=(6, 0))
        return row + 1

    def _choose_path(self, variable: tk.StringVar, directory: bool) -> None:
        selected = filedialog.askdirectory() if directory else filedialog.askopenfilename()
        if selected:
            variable.set(selected)

    def _apply_publish_topic(self) -> None:
        try:
            entered = self.access_event_publish_topic.get().strip()
            normalized = validate_exact_topic(entered) if entered else ""
            if self._controller.state == RuntimeState.RUNNING:
                effective = self._controller.configure_access_event_publish_topic(
                    normalized
                )
            elif self._controller.state in (RuntimeState.STARTING, RuntimeState.STOPPING):
                raise RuntimeError("网关正在启动或停止，请稍后再应用发布 Topic")
            else:
                effective = normalized or "系统默认（设备登录后生成）"
            self._settings_store.save_access_event_publish_topic(normalized)
            self.access_event_publish_topic.set(normalized)
            self.effective_publish_topic.set(effective)
            action = "已立即应用" if self._controller.state == RuntimeState.RUNNING else "已保存，下次启动生效"
            self._append_log("发布Topic", f"{action}：{effective}")
        except (ValueError, RuntimeError, OSError) as exception:
            messagebox.showerror("无法应用发布 Topic", str(exception))

    def _subscribe_topic(self) -> None:
        try:
            topic = validate_exact_topic(self.subscription_topic.get())
            if topic in self._custom_topics:
                self.subscription_status.set(f"已经保存：{topic}")
                return
            if self._controller.state == RuntimeState.RUNNING:
                self._controller.subscribe_topic(topic)
            elif self._controller.state in (RuntimeState.STARTING, RuntimeState.STOPPING):
                raise RuntimeError("网关正在启动或停止，请稍后再操作订阅")
            self._custom_topics.add(topic)
            self._save_custom_subscriptions()
            self._refresh_subscription_list()
            self.subscription_topic.set("")
            action = "订阅请求已提交" if self._controller.state == RuntimeState.RUNNING else "已保存，启动后自动订阅"
            self.subscription_status.set(f"{action}：{topic}")
            self._append_log("订阅", f"{action}：{topic}")
        except (ValueError, RuntimeError, OSError) as exception:
            messagebox.showerror("无法订阅", str(exception))

    def _unsubscribe_topic(self) -> None:
        try:
            topic = validate_exact_topic(self.subscription_topic.get())
            if topic not in self._custom_topics:
                raise ValueError("该 Topic 不在自选订阅列表中")
            if self._controller.state == RuntimeState.RUNNING:
                self._controller.unsubscribe_topic(topic)
            elif self._controller.state in (RuntimeState.STARTING, RuntimeState.STOPPING):
                raise RuntimeError("网关正在启动或停止，请稍后再操作订阅")
            self._custom_topics.remove(topic)
            self._save_custom_subscriptions()
            self._refresh_subscription_list()
            self.subscription_topic.set("")
            action = "取消订阅请求已提交" if self._controller.state == RuntimeState.RUNNING else "已从保存列表移除"
            self.subscription_status.set(f"{action}：{topic}")
            self._append_log("订阅", f"{action}：{topic}")
        except (ValueError, RuntimeError, OSError) as exception:
            messagebox.showerror("无法取消订阅", str(exception))

    def _select_subscription(self, _event=None) -> None:
        selection = self.subscription_list.curselection()
        if selection:
            self.subscription_topic.set(self.subscription_list.get(selection[0]))

    def _refresh_subscription_list(self) -> None:
        self.subscription_list.delete(0, tk.END)
        for topic in sorted(self._custom_topics):
            self.subscription_list.insert(tk.END, topic)

    def _save_custom_subscriptions(self) -> None:
        self._settings_store.save_custom_subscriptions(
            tuple(sorted(self._custom_topics))
        )

    def _build_config(self) -> GatewayConfig:
        return GatewayConfig(
            device=DeviceConfig(
                ip=self.device_ip.get().strip(),
                port=int(self.device_port.get()),
                username=self.device_username.get().strip(),
                password=self.device_password.get(),
                sdk_dir=Path(self.sdk_dir.get().strip()),
            ),
            broker=BrokerConfig(
                host=self.broker_host.get().strip(),
                port=8883,
                username=self.broker_username.get().strip(),
                password=self.broker_password.get(),
                ca_certificate=Path(self.ca_cert.get().strip()),
                client_certificate=Path(self.client_cert.get().strip()),
                client_private_key=Path(self.client_key.get().strip()),
                private_key_password=self.key_password.get(),
            ),
            include_picture=self.include_picture.get(),
            command_secret=self.command_secret.get(),
            custom_subscriptions=tuple(sorted(self._custom_topics)),
            access_event_publish_topic=self.access_event_publish_topic.get().strip(),
        )

    def _start(self) -> None:
        try:
            config = self._build_config()
            config.validate()
            self._settings_store.save(config)
            self.remote_enabled.set(False)
            self.remote_capture_enabled.set(False)
            self._controller.start_async(config)
            self._append_log("系统", "开始启动网关")
        except (ValueError, OSError) as exception:
            messagebox.showerror("配置错误", str(exception))

    def _stop(self) -> None:
        self.remote_enabled.set(False)
        self.remote_capture_enabled.set(False)
        self._controller.configure_remote_control(False, "")
        self._controller.configure_remote_capture(False, "")
        self._controller.stop_async()

    def _toggle_remote(self) -> None:
        try:
            self._controller.configure_remote_control(
                self.remote_enabled.get(),
                self.command_secret.get(),
            )
        except ValueError as exception:
            self.remote_enabled.set(False)
            messagebox.showerror("无法启用远程开门", str(exception))

    def _toggle_remote_capture(self) -> None:
        try:
            self._controller.configure_remote_capture(
                self.remote_capture_enabled.get(),
                self.command_secret.get(),
            )
        except ValueError as exception:
            self.remote_capture_enabled.set(False)
            messagebox.showerror("无法启用远程抓拍", str(exception))

    def _local_open(self) -> None:
        if not messagebox.askyesno(
            "确认瞬时开门",
            "这会立即控制真实设备打开 1 号门。\n请确认现场安全后再继续。",
            icon=messagebox.WARNING,
        ):
            return
        try:
            self._controller.open_door_locally_async()
        except RuntimeError as exception:
            messagebox.showerror("无法开门", str(exception))

    def _local_capture(self) -> None:
        try:
            self._controller.capture_locally_async(
                self.publish_local_capture.get()
            )
        except RuntimeError as exception:
            messagebox.showerror("无法抓拍", str(exception))

    def _refresh_access_status(self) -> None:
        try:
            self._controller.refresh_access_status_async()
        except RuntimeError as exception:
            messagebox.showerror("无法查询门禁状态", str(exception))

    def _start_live_preview(self) -> None:
        try:
            channel = int(self.live_preview_channel.get())
            stream_type = 1 if self.live_preview_stream.get().startswith("子") else 0
            self.root.update_idletasks()
            window_handle = int(self.live_video_surface.winfo_id())
            self._controller.start_live_preview_async(
                window_handle,
                channel,
                stream_type,
            )
            self.live_preview_status.set("正在连接设备码流…")
            self.live_preview_start_button.configure(state=tk.DISABLED)
        except (ValueError, RuntimeError) as exception:
            messagebox.showerror("无法开始实时预览", str(exception))

    def _stop_live_preview(self) -> None:
        try:
            self._controller.stop_live_preview_async()
            self.live_preview_status.set("正在停止实时预览…")
            self.live_preview_stop_button.configure(state=tk.DISABLED)
        except RuntimeError as exception:
            messagebox.showerror("无法停止实时预览", str(exception))

    def _refresh_people(self) -> None:
        try:
            self.person_status.set("正在读取设备人员…")
            self._controller.refresh_people_async()
        except RuntimeError as exception:
            messagebox.showerror("无法查询人员", str(exception))

    def _person_input(self) -> PersonInput:
        return PersonInput(
            employee_no=self.person_employee_no.get().strip(),
            name=self.person_name.get().strip(),
            enabled=self.person_enabled.get(),
            valid_begin=self.person_valid_begin.get().strip(),
            valid_end=self.person_valid_end.get().strip(),
            door_no=int(self.person_door_no.get()),
        )

    def _create_person(self) -> None:
        try:
            person = self._person_input()
            person.validate()
            self.person_status.set("正在新增人员…")
            self._controller.create_person_async(person)
        except (ValueError, RuntimeError) as exception:
            messagebox.showerror("无法新增人员", str(exception))

    def _update_person(self) -> None:
        try:
            person = self._person_input()
            person.validate()
            self.person_status.set("正在修改人员资料…")
            self._controller.update_person_async(person)
        except (ValueError, RuntimeError) as exception:
            messagebox.showerror("无法修改人员", str(exception))

    def _delete_person(self) -> None:
        employee_no = self.person_employee_no.get().strip()
        if not employee_no:
            messagebox.showerror("无法删除人员", "请先从列表选择一名人员")
            return
        if not messagebox.askyesno(
            "确认删除人员",
            f"将从真实设备删除工号 {employee_no}。\n"
            "该操作不可恢复，并可能连带删除关联人脸和卡片。\n\n"
            "确定继续吗？",
            icon=messagebox.WARNING,
        ):
            return
        try:
            self.person_status.set("正在删除指定人员…")
            self._controller.delete_person_async(employee_no)
        except RuntimeError as exception:
            messagebox.showerror("无法删除人员", str(exception))

    def _choose_face(self) -> None:
        selected = filedialog.askopenfilename(
            title="选择人脸照片",
            filetypes=(
                ("图片文件", "*.jpg *.jpeg *.png *.bmp"),
                ("所有文件", "*.*"),
            ),
        )
        if selected:
            self.person_face_path.set(selected)

    def _upload_face(self) -> None:
        employee_no = self.person_employee_no.get().strip()
        image_path = self.person_face_path.get().strip()
        if not employee_no or not image_path:
            messagebox.showerror("无法上传人脸", "请先选择人员和人脸照片")
            return
        try:
            self.person_status.set("正在压缩并上传人脸照片…")
            self._controller.upload_face_async(employee_no, Path(image_path))
        except RuntimeError as exception:
            messagebox.showerror("无法上传人脸", str(exception))

    def _query_cards(self) -> None:
        employee_no = self.person_employee_no.get().strip()
        if not employee_no:
            messagebox.showerror("无法查询卡片", "请先选择人员")
            return
        try:
            self.person_status.set("正在读取人员卡片…")
            self._controller.query_cards_async(employee_no)
        except RuntimeError as exception:
            messagebox.showerror("无法查询卡片", str(exception))

    def _add_card(self) -> None:
        employee_no = self.person_employee_no.get().strip()
        card_no = self.person_card_no.get().strip()
        if not employee_no or not card_no:
            messagebox.showerror("无法添加卡片", "人员工号和卡号不能为空")
            return
        try:
            self.person_status.set("正在添加卡片…")
            self._controller.add_card_async(employee_no, card_no)
        except RuntimeError as exception:
            messagebox.showerror("无法添加卡片", str(exception))

    def _delete_card(self) -> None:
        employee_no = self.person_employee_no.get().strip()
        card_no = self.person_card_no.get().strip()
        if not employee_no or not card_no:
            messagebox.showerror("无法删除卡片", "请先选择人员和具体卡片")
            return
        if not messagebox.askyesno(
            "确认删除卡片",
            f"确定从真实设备删除卡号 {self._mask(card_no)} 吗？",
            icon=messagebox.WARNING,
        ):
            return
        try:
            self.person_status.set("正在删除指定卡片…")
            self._controller.delete_card_async(employee_no, card_no)
        except RuntimeError as exception:
            messagebox.showerror("无法删除卡片", str(exception))

    def _select_person(self, _event=None) -> None:
        selection = self.person_tree.selection()
        if not selection:
            return
        record = self._person_records.get(selection[0])
        if record is None:
            return
        self.person_employee_no.set(record.employee_no)
        self.person_name.set(record.name)
        self.person_enabled.set(record.enabled)
        if record.valid_begin:
            self.person_valid_begin.set(record.valid_begin)
        if record.valid_end:
            self.person_valid_end.set(record.valid_end)
        if record.door_right:
            first_door = record.door_right.split(",", 1)[0].strip()
            if first_door.isdigit():
                self.person_door_no.set(first_door)
        self.person_card_no.set("")
        self.person_card_list.delete(0, tk.END)
        self.person_status.set(f"已选择人员：{record.name or record.employee_no}")

    def _select_person_card(self, _event=None) -> None:
        selection = self.person_card_list.curselection()
        if selection:
            self.person_card_no.set(self.person_card_list.get(selection[0]))

    def _post_event(self, event_name: str, payload: Any) -> None:
        self._events.put((event_name, payload))

    def _drain_events(self) -> None:
        while True:
            try:
                event_name, payload = self._events.get_nowait()
            except queue.Empty:
                break
            self._handle_event(event_name, payload)
        if self._closing:
            if self._controller.state == RuntimeState.STOPPED or time.monotonic() >= self._close_deadline:
                self.root.destroy()
                return
        self.root.after(100, self._drain_events)

    def _handle_event(self, event_name: str, payload: Any) -> None:
        if event_name == "state":
            self._set_state(str(payload))
        elif event_name == "status":
            component, text = payload
            if component == "device":
                self.device_status.set(text)
            elif component == "mqtt":
                self.mqtt_status.set(text)
            elif component == "subscription":
                self.subscription_status.set(text)
            self._refresh_metric_styles()
            self._append_log(component.upper(), text)
        elif event_name == "identity" and isinstance(payload, DeviceIdentity):
            self.device_key.set(payload.device_key)
            self._refresh_metric_styles()
            self._append_log("设备", f"登录成功，deviceKey={payload.device_key}")
            command_topic = f"hikvision/{payload.device_key}/command/v1"
            if command_topic in self._custom_topics:
                self._custom_topics.remove(command_topic)
                self._save_custom_subscriptions()
                self._refresh_subscription_list()
                self._append_log("订阅", "命令 Topic 由系统管理，已从自选列表移除")
        elif event_name == "access_event" and isinstance(payload, AccessEvent):
            tone = event_tone(payload.event_name)
            self.event_tree.insert(
                "",
                0,
                values=(
                    payload.occurred_at,
                    payload.event_name,
                    payload.door_no or "-",
                    self._mask(payload.employee_no),
                    self._mask(payload.card_no),
                    "等待/已发",
                ),
                tags=(tone,),
            )
            children = self.event_tree.get_children()
            if len(children) > 500:
                self.event_tree.delete(*children[500:])
            self.event_summary.set(
                f"最近事件：{payload.event_name} · 门{payload.door_no or '-'}"
            )
            self._append_log(
                "事件",
                f"{payload.event_name} · major={payload.major_code:#x}, "
                f"minor={payload.minor_code:#x}, door={payload.door_no}",
            )
        elif event_name == "preview":
            self._show_preview(payload)
        elif event_name == "command_result":
            try:
                decoded = json.loads(bytes(payload).decode("utf-8"))
                command_type = decoded.get("type", "unknown")
                self._append_log(
                    "命令结果",
                    f"{command_type} {decoded.get('status')}: {decoded.get('message')}",
                )
            except (ValueError, TypeError):
                self._append_log("命令结果", "收到无法解析的结果")
        elif event_name == "capture_result" and isinstance(payload, dict):
            self._append_log(
                "主动抓拍",
                f"{payload.get('status')}: {payload.get('message')}，captureId={payload.get('captureId')}",
            )
            if (
                payload.get("status") == "failed"
                and payload.get("requestedBy") == "local"
                and not self._closing
            ):
                messagebox.showerror("主动抓拍失败", str(payload.get("message")))
        elif event_name == "access_status" and isinstance(
            payload, AccessControlStatus
        ):
            self.door_status_summary.set(
                "门禁状态：锁={lock} / 门模式={mode} / 门磁={magnetic} / 防拆={anti} / 供电={power}".format(
                    lock=payload.lock_text,
                    mode=payload.door_mode_text,
                    magnetic=payload.magnetic_text,
                    anti=payload.host_anti_dismantle_text,
                    power=payload.power_supply_text,
                )
            )
            self._append_log(
                "门禁状态",
                f"锁={payload.lock_text}, 门模式={payload.door_mode_text}, 门磁={payload.magnetic_text}",
            )
        elif event_name == "people_loaded":
            records = tuple(
                item for item in payload if isinstance(item, PersonRecord)
            )
            self._person_records.clear()
            self.person_tree.delete(*self.person_tree.get_children())
            for record in records:
                if not record.employee_no:
                    continue
                self._person_records[record.employee_no] = record
                self.person_tree.insert(
                    "",
                    tk.END,
                    iid=record.employee_no,
                    values=(
                        record.employee_no,
                        record.name,
                        "有效" if record.enabled else "停用",
                        record.valid_end or "-",
                        record.door_right or "-",
                        record.card_count,
                        record.face_count,
                    ),
                )
            self.person_status.set(f"设备当前返回 {len(records)} 名人员")
        elif event_name == "cards_loaded":
            employee_no, cards = payload
            if employee_no == self.person_employee_no.get().strip():
                self.person_card_list.delete(0, tk.END)
                for card_no in cards:
                    self.person_card_list.insert(tk.END, card_no)
                self.person_status.set(f"当前人员共有 {len(cards)} 张卡")
        elif event_name == "person_operation" and isinstance(payload, dict):
            message = str(payload.get("message") or "人员操作完成")
            self.person_status.set(message)
            self._append_log("人员管理", message)
        elif event_name == "live_preview" and isinstance(payload, dict):
            running = bool(payload.get("running"))
            message = str(payload.get("message") or "实时预览状态已变化")
            gateway_running = self._controller.state == RuntimeState.RUNNING
            self.live_preview_status.set(message)
            self.live_preview_start_button.configure(
                state=tk.NORMAL if gateway_running and not running else tk.DISABLED
            )
            self.live_preview_stop_button.configure(
                state=tk.NORMAL if gateway_running and running else tk.DISABLED
            )
            self._append_log("实时预览", message)
        elif event_name == "subscription_message":
            topic, message_payload = payload
            payload_bytes = bytes(message_payload)
            preview = self._summarize_subscription_payload(payload_bytes)
            self.subscription_tree.insert(
                "",
                0,
                values=(
                    time.strftime("%H:%M:%S"),
                    topic,
                    len(payload_bytes),
                    preview,
                ),
            )
            children = self.subscription_tree.get_children()
            if len(children) > 500:
                self.subscription_tree.delete(*children[500:])
            self.subscription_status.set(
                f"最近收到：{topic}（{len(payload_bytes)} bytes）"
            )
        elif event_name == "subscription_changed":
            action, topic = payload
            label = "已提交订阅" if action == "subscribed" else "已提交取消订阅"
            self.subscription_status.set(f"{label}：{topic}")
        elif event_name == "publish_topic":
            self.effective_publish_topic.set(str(payload))
            self._append_log("发布Topic", f"当前生效：{payload}")
        elif event_name == "queue":
            self.queue_status.set(
                "SDK {sdkQueue} / 命令 {commandQueue} / Outbox {outbox} / 丢弃 {droppedEvents}".format(**payload)
            )
        elif event_name == "remote":
            self._append_log("远程门控", str(payload))
        elif event_name == "remote_capture":
            self._append_log("远程抓拍", str(payload))
        elif event_name == "operation_error":
            operation, message = payload
            if str(operation).startswith(("personnel", "card", "face")):
                self.person_status.set(f"操作失败：{message}")
            if str(operation).startswith("live-preview"):
                self.live_preview_status.set(f"预览失败：{message}")
                self.live_preview_start_button.configure(
                    state=(
                        tk.NORMAL
                        if self._controller.state == RuntimeState.RUNNING
                        else tk.DISABLED
                    )
                )
                self.live_preview_stop_button.configure(state=tk.DISABLED)
            self._append_log("设备操作", f"{operation}失败：{message}")
            if not self._closing:
                messagebox.showerror(f"{operation}失败", str(message))
        elif event_name == "error":
            self._append_log("错误", str(payload))
            if not self._closing:
                messagebox.showerror("网关错误", str(payload))

    def _set_state(self, state: str) -> None:
        labels = {
            "stopped": "未启动",
            "starting": "启动中",
            "running": "运行中",
            "stopping": "停止中",
            "failed": "启动失败",
        }
        self.runtime_status.set(labels.get(state, state))
        running = state == "running"
        busy = state in ("starting", "stopping")
        self.start_button.configure(state=tk.DISABLED if running or busy else tk.NORMAL)
        self.stop_button.configure(state=tk.NORMAL if running or state == "starting" else tk.DISABLED)
        self.open_button.configure(state=tk.NORMAL if running else tk.DISABLED)
        self.capture_button.configure(state=tk.NORMAL if running else tk.DISABLED)
        self.status_button.configure(state=tk.NORMAL if running else tk.DISABLED)
        self.remote_check.configure(state=tk.NORMAL if running else tk.DISABLED)
        self.remote_capture_check.configure(
            state=tk.NORMAL if running else tk.DISABLED
        )
        for button in self._person_action_buttons:
            button.configure(state=tk.NORMAL if running else tk.DISABLED)
        self.live_preview_start_button.configure(
            state=tk.NORMAL if running else tk.DISABLED
        )
        self.live_preview_stop_button.configure(state=tk.DISABLED)
        subscription_state = tk.DISABLED if busy else tk.NORMAL
        self.subscribe_button.configure(state=subscription_state)
        self.unsubscribe_button.configure(state=subscription_state)
        self.publish_topic_button.configure(state=subscription_state)
        if not running:
            self.remote_enabled.set(False)
            self.remote_capture_enabled.set(False)
        if state == "stopped":
            self.device_status.set("未连接")
            self.mqtt_status.set("未连接")
            self.device_key.set("-")
            self.door_status_summary.set("门禁状态：尚未查询")
            self.person_status.set("网关启动后可读取设备人员")
            self.live_preview_status.set("实时预览尚未启动")
            configured = self.access_event_publish_topic.get().strip()
            self.effective_publish_topic.set(
                configured or "系统默认（设备登录后生成）"
            )
        self._refresh_metric_styles()

    def _refresh_metric_styles(self) -> None:
        values = {
            "runtime": self.runtime_status.get(),
            "device": self.device_status.get(),
            "mqtt": self.mqtt_status.get(),
            "device_key": self.device_key.get(),
        }
        for key, value in values.items():
            label = self._metric_labels.get(key)
            if label is None:
                continue
            tone = status_tone(value)
            label.configure(
                style=METRIC_STYLE_BY_TONE.get(
                    tone,
                    "MetricNeutral.TLabel",
                )
            )

    def _show_preview(self, jpeg_bytes: bytes) -> None:
        try:
            from PIL import Image, ImageTk

            image = Image.open(BytesIO(jpeg_bytes))
            image.load()
            original_width, original_height = image.size
            image.thumbnail((300, 300))
            photo = ImageTk.PhotoImage(image)
            self.preview_label.configure(image=photo, text="")
            self._preview_reference = photo
            self.preview_meta.set(
                f"{original_width}×{original_height} · "
                f"{len(jpeg_bytes) / 1024:.1f} KiB · "
                f"{time.strftime('%H:%M:%S')}"
            )
        except Exception:
            self.preview_label.configure(text="图片预览失败", image="")
            self.preview_meta.set("图片数据无法预览")

    def _append_log(self, source: str, message: str) -> None:
        timestamp = time.strftime("%H:%M:%S")
        tone = log_tone(source, message)
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, f"[{timestamp}] ", "timestamp")
        self.log_text.insert(tk.END, f"{source}: ", tone)
        self.log_text.insert(tk.END, f"{message}\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _clear_log_display(self) -> None:
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.delete("1.0", tk.END)
        self.log_text.configure(state=tk.DISABLED)
        self._append_log("系统", "界面日志已清空，磁盘日志文件未删除")

    @staticmethod
    def _summarize_subscription_payload(payload: bytes) -> str:
        """生成有限长度预览，并避免把抓拍图 Base64 原文塞进界面。"""

        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError:
            return f"<非 UTF-8 Payload，共 {len(payload)} bytes>"
        try:
            decoded = json.loads(text)
        except json.JSONDecodeError:
            preview = text.replace("\r", " ").replace("\n", " ")
        else:
            if isinstance(decoded, dict) and isinstance(decoded.get("data"), str):
                redacted = dict(decoded)
                redacted["data"] = f"<已隐藏 {len(decoded['data'])} 个字符>"
                decoded = redacted
            preview = json.dumps(decoded, ensure_ascii=False, separators=(",", ":"))
        if len(preview) > 600:
            return preview[:600] + "…"
        return preview

    @staticmethod
    def _mask(value: str | None) -> str:
        if not value:
            return "-"
        if len(value) <= 4:
            return "*" * len(value)
        return value[:2] + "*" * (len(value) - 4) + value[-2:]

    def _on_close(self) -> None:
        if self._closing:
            return
        if self._controller.state not in (RuntimeState.STOPPED, RuntimeState.FAILED):
            if not messagebox.askyesno("退出", "网关仍在运行，是否安全停止并退出？"):
                return
            self._closing = True
            # 人员接口的单次设备等待上限为15秒；窗口最多等待25秒，让SDK有机会
            # 完成当前调用、停止预览并注销，而不是在原生调用中途退出进程。
            self._close_deadline = time.monotonic() + 25
            self._controller.stop_async()
            return
        self.root.destroy()
