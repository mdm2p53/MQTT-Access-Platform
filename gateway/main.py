"""桌面网关启动入口。"""

from __future__ import annotations

import struct
import tkinter as tk
from tkinter import messagebox

from gateway.config import RUNTIME_DIR
from gateway.logging_setup import configure_logging
from gateway.ui.app import GatewayApp


def main() -> None:
    configure_logging(RUNTIME_DIR / "logs")
    if struct.calcsize("P") != 8:
        raise RuntimeError("HCNetSDK 是 Win64 版本，请使用 64 位 Python")
    root = tk.Tk()
    GatewayApp(root)
    root.mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception as exception:
        try:
            messagebox.showerror("启动失败", str(exception))
        except tk.TclError:
            print(f"启动失败：{exception}")
