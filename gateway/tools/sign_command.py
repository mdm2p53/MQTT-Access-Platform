"""生成一条可发布到精确命令 Topic 的 HMAC 签名 JSON。

本工具只输出 JSON，不连接 Broker，也不会控制设备。
"""

from __future__ import annotations

import argparse
import getpass
import json
import secrets
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from gateway.messaging.commands import sign_command  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(
        description="生成 DS-K1T671M 开门或主动抓拍命令（不会自动发布）"
    )
    parser.add_argument("device_key", help="界面显示的16位 deviceKey")
    parser.add_argument(
        "--type",
        choices=("door.open", "camera.capture"),
        default="door.open",
        help="命令类型，默认 door.open",
    )
    parser.add_argument(
        "--ttl",
        type=int,
        default=20,
        choices=range(1, 31),
        metavar="1..30",
        help="命令有效秒数，默认20秒",
    )
    arguments = parser.parse_args()
    if len(arguments.device_key) != 16:
        parser.error("device_key 必须是16个字符")

    secret = getpass.getpass("远程命令密钥（不会显示或保存）：")
    now = datetime.now(timezone.utc)
    command = {
        "schemaVersion": 1,
        "commandId": str(uuid.uuid4()),
        "type": arguments.type,
        "deviceKey": arguments.device_key,
        "requestedAt": now.isoformat().replace("+00:00", "Z"),
        "expiresAt": (now + timedelta(seconds=arguments.ttl))
        .isoformat()
        .replace("+00:00", "Z"),
        "nonce": secrets.token_urlsafe(18),
    }
    if arguments.type == "door.open":
        command["doorNo"] = 1
    else:
        command["channel"] = 1
    print(
        json.dumps(
            sign_command(command, secret),
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
    )
    print(
        f"\n发布到：hikvision/{arguments.device_key}/command/v1",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
