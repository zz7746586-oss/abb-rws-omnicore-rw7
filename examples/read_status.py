"""只读取状态。凭据可从环境变量传入，也可以交互输入密码。"""

import os
from getpass import getpass

from rws_omnicore_rw7 import RWSClient


def main():
    host = os.getenv("RWS_HOST")
    username = os.getenv("RWS_USERNAME")
    if not host or not username:
        raise SystemExit("请先设置 RWS_HOST 和 RWS_USERNAME。")

    password = os.getenv("RWS_PASSWORD") or getpass("RWS 密码: ")
    with RWSClient(
        ip=host,
        port=int(os.getenv("RWS_PORT", "443")),
        username=username,
        password=password,
        ca_bundle=os.getenv("RWS_CA_BUNDLE"),
        scheme="https",
    ) as robot:
        readings = {
            "控制器状态": robot.getControllerState(),
            "操作模式": robot.getRobotOpMode(),
            "RAPID 执行状态": robot.getExecState(),
        }
        for label, value in readings.items():
            print(label, value if value is not None else "读取失败")
        if None in readings.values():
            raise SystemExit(1)


if __name__ == "__main__":
    main()
