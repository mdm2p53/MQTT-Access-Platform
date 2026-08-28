"""海康红白控制台主题与不依赖Tk实例的状态分类规则。"""

from __future__ import annotations

from tkinter import ttk


FONT_FAMILY = "Microsoft YaHei UI"
MONO_FONT_FAMILY = "Consolas"

BACKGROUND = "#F6F3F2"
SURFACE = "#FFFCFB"
SURFACE_ALT = "#F9F6F5"
BORDER = "#E6DEDC"
TEXT = "#3C3637"
MUTED = "#7A7274"
WHITE = "#FFFFFF"

BRAND_RED = "#8F3438"
BRAND_RED_DARK = "#6F262A"
BRAND_RED_SOFT = "#F1E7E7"
SELECTION = "#E4CDCE"

SUCCESS = "#527864"
SUCCESS_BG = "#EDF4F0"
WARNING = "#9A7447"
WARNING_BG = "#FAF3E9"
DANGER = "#913E42"
DANGER_BG = "#F7E9EA"
INFO = "#607991"
INFO_BG = "#EDF2F6"
NEUTRAL = "#746E70"
NEUTRAL_BG = "#F1EEEE"


TONE_COLORS: dict[str, tuple[str, str]] = {
    "success": (SUCCESS, SUCCESS_BG),
    "warning": (WARNING, WARNING_BG),
    "danger": (DANGER, DANGER_BG),
    "info": (INFO, INFO_BG),
    "neutral": (NEUTRAL, NEUTRAL_BG),
}

METRIC_STYLE_BY_TONE: dict[str, str] = {
    "success": "MetricSuccess.TLabel",
    "warning": "MetricWarning.TLabel",
    "danger": "MetricDanger.TLabel",
    "info": "MetricInfo.TLabel",
    "neutral": "MetricNeutral.TLabel",
}


def event_tone(event_name: str) -> str:
    """把中文门禁事件归类为界面颜色，不影响业务处理。"""

    name = event_name.strip()
    if any(
        token in name
        for token in (
            "失败",
            "报警",
            "异常",
            "非法",
            "无效",
            "过期",
            "禁止",
            "胁迫",
            "冲撞",
            "闯入",
            "断开",
            "离线",
        )
    ):
        return "danger"
    if any(
        token in name
        for token in (
            "超时",
            "不匹配",
            "未关闭",
            "未打开",
            "未分配",
            "不存在",
            "次数已满",
            "质量低",
            "逗留",
            "尾随",
        )
    ):
        return "warning"
    if any(
        token in name
        for token in (
            "通过",
            "成功",
            "恢复",
            "正常",
            "上线",
        )
    ):
        return "success"
    if any(
        token in name
        for token in (
            "开门",
            "关门",
            "打开",
            "关闭",
            "抓拍",
            "采集",
            "通行",
            "心跳",
            "布防",
            "撤防",
            "门铃",
        )
    ):
        return "info"
    return "neutral"


def status_tone(status_text: str) -> str:
    """把运行状态文本归类，供顶部状态卡使用。"""

    text = status_text.strip()
    if not text or text in {"-", "未启动", "未连接", "尚未查询"}:
        return "neutral"
    if any(token in text for token in ("失败", "错误", "异常", "断开")):
        return "danger"
    if any(token in text for token in ("启动中", "停止中", "连接中", "重连")):
        return "warning"
    if any(
        token in text
        for token in ("运行中", "已登录", "已连接", "连接成功", "在线")
    ):
        return "success"
    return "info"


def log_tone(source: str, message: str) -> str:
    """根据日志来源和内容决定显示颜色。"""

    combined = f"{source} {message}"
    if any(token in combined for token in ("错误", "失败", "异常")):
        return "danger"
    if any(token in combined for token in ("警告", "超时", "丢弃", "断开")):
        return "warning"
    if any(token in combined for token in ("成功", "已连接", "已登录", "运行中")):
        return "success"
    return "info"


def configure_styles(style: ttk.Style) -> None:
    """集中配置ttk样式；只改变外观，不绑定任何业务回调。"""

    if "clam" in style.theme_names():
        style.theme_use("clam")

    style.configure(
        ".",
        font=(FONT_FAMILY, 9),
        background=BACKGROUND,
        foreground=TEXT,
    )
    style.configure("App.TFrame", background=BACKGROUND)
    style.configure("Surface.TFrame", background=SURFACE)
    style.configure(
        "Card.TFrame",
        background=SURFACE,
        borderwidth=1,
        relief="solid",
    )
    style.configure("Brand.TFrame", background=BRAND_RED)
    style.configure(
        "BrandTitle.TLabel",
        background=BRAND_RED,
        foreground=WHITE,
        font=(FONT_FAMILY, 19, "bold"),
    )
    style.configure(
        "BrandSubtitle.TLabel",
        background=BRAND_RED,
        foreground="#F2DEDF",
        font=(FONT_FAMILY, 9),
    )
    style.configure(
        "BrandMeta.TLabel",
        background=BRAND_RED,
        foreground=WHITE,
        font=(FONT_FAMILY, 9, "bold"),
    )
    style.configure(
        "PageTitle.TLabel",
        background=BACKGROUND,
        foreground=TEXT,
        font=(FONT_FAMILY, 14, "bold"),
    )
    style.configure(
        "PageHint.TLabel",
        background=BACKGROUND,
        foreground=MUTED,
        font=(FONT_FAMILY, 9),
    )
    style.configure(
        "MetricCard.TFrame",
        background=SURFACE,
        borderwidth=1,
        relief="solid",
    )
    style.configure(
        "MetricTitle.TLabel",
        background=SURFACE,
        foreground=MUTED,
        font=(FONT_FAMILY, 8),
    )
    for tone, foreground in (
        ("Success", SUCCESS),
        ("Warning", WARNING),
        ("Danger", DANGER),
        ("Info", INFO),
        ("Neutral", NEUTRAL),
    ):
        style.configure(
            f"Metric{tone}.TLabel",
            background=SURFACE,
            foreground=foreground,
            font=(FONT_FAMILY, 10, "bold"),
        )

    style.configure(
        "Card.TLabelframe",
        background=SURFACE,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        borderwidth=1,
        relief="solid",
    )
    style.configure(
        "Card.TLabelframe.Label",
        background=SURFACE,
        foreground=TEXT,
        font=(FONT_FAMILY, 10, "bold"),
    )
    style.configure("TLabel", background=SURFACE, foreground=TEXT)
    style.configure(
        "Hint.TLabel",
        background=SURFACE,
        foreground=MUTED,
        font=(FONT_FAMILY, 8),
    )
    style.configure(
        "FieldLabel.TLabel",
        background=SURFACE,
        foreground="#444B55",
        font=(FONT_FAMILY, 9),
    )
    style.configure(
        "InfoStrip.TLabel",
        background=SURFACE_ALT,
        foreground="#3D4651",
        padding=(10, 8),
    )
    style.configure(
        "Preview.TLabel",
        background=SURFACE_ALT,
        foreground=MUTED,
        anchor="center",
    )
    style.configure("Risk.TFrame", background=BRAND_RED_SOFT)
    style.configure(
        "Risk.TCheckbutton",
        background=BRAND_RED_SOFT,
        foreground=DANGER,
        font=(FONT_FAMILY, 9, "bold"),
    )
    style.map("Risk.TCheckbutton", background=[("active", BRAND_RED_SOFT)])
    style.configure("TCheckbutton", background=SURFACE, foreground=TEXT)
    style.map("TCheckbutton", background=[("active", SURFACE)])

    style.configure(
        "TEntry",
        fieldbackground=WHITE,
        foreground=TEXT,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        padding=(8, 6),
    )
    style.map(
        "TEntry",
        bordercolor=[("focus", BRAND_RED)],
        lightcolor=[("focus", BRAND_RED)],
        darkcolor=[("focus", BRAND_RED)],
    )
    style.configure("TButton", padding=(11, 7), font=(FONT_FAMILY, 9, "bold"))
    style.configure(
        "Primary.TButton",
        background=BRAND_RED,
        foreground=WHITE,
        bordercolor=BRAND_RED,
    )
    style.map(
        "Primary.TButton",
        background=[("active", BRAND_RED_DARK), ("disabled", "#B69A9C")],
        foreground=[("disabled", "#F5EEEE")],
    )
    style.configure(
        "Secondary.TButton",
        background=WHITE,
        foreground=TEXT,
        bordercolor=BORDER,
    )
    style.map("Secondary.TButton", background=[("active", SURFACE_ALT)])
    style.configure(
        "Danger.TButton",
        background=BRAND_RED_SOFT,
        foreground=DANGER,
        bordercolor="#DFC2C4",
    )
    style.map("Danger.TButton", background=[("active", "#F0DDDF")])
    style.configure(
        "Ghost.TButton",
        background=SURFACE_ALT,
        foreground=TEXT,
        bordercolor=BORDER,
        padding=(8, 5),
    )

    style.configure("TNotebook", background=BACKGROUND, borderwidth=0)
    style.configure(
        "TNotebook.Tab",
        background="#E7EAEE",
        foreground="#4C5560",
        padding=(18, 9),
        font=(FONT_FAMILY, 9, "bold"),
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", SURFACE), ("active", "#F0F2F4")],
        foreground=[("selected", BRAND_RED)],
    )
    style.configure(
        "Treeview",
        background=WHITE,
        fieldbackground=WHITE,
        foreground=TEXT,
        rowheight=29,
        bordercolor=BORDER,
        borderwidth=1,
    )
    style.configure(
        "Treeview.Heading",
        background="#F0F2F4",
        foreground="#3B424B",
        font=(FONT_FAMILY, 9, "bold"),
        padding=(8, 7),
    )
    style.map("Treeview", background=[("selected", SELECTION)])
