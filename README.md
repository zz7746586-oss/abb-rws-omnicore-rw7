# ABB OmniCore RWS · Python

Unofficial Python client for ABB OmniCore RWS 2.0 (RobotWare 7). Read controller status and robot poses, and work with I/O signals and RAPID variables.

通过 ABB Robot Web Services 2.0，用 Python 读取 OmniCore 控制器状态、操作 I/O 信号、读写 RAPID 变量和查询机器人位姿。客户端还提供程序控制、文件管理与备份诊断接口。

作者 **Chaofan0v0** · Python 3.10+ · [MIT 许可证](LICENSE)

**适用范围与验证情况**

项目面向 **RobotWare 7 全系列**。作者在 RobotStudio 虚拟控制器上测试了原始单文件版。打包后的 0.1.0 Alpha 版本通过了离线测试，尚未在虚拟控制器上复测，也没有实机验证记录。各小版本的接口验证情况见[兼容性记录](docs/VALIDATION.md)。

[60 个公开方法](docs/API.md) · [从单文件版迁移](#从单文件版迁移)

> [!WARNING]
> 上电、启动程序、点动和写 I/O 可能引发设备动作。恢复备份、删除文件和重启可能影响现有系统。请先在隔离的虚拟环境中验证。仓库里的示例只做本地计算或读取状态，库本身包含写操作。

## 先离线试一下

需要 Python 3.10 或更高版本。在下载并解压的项目根目录中运行以下 PowerShell 命令，无需激活虚拟环境。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe examples/offline_pose.py
```

macOS 或 Linux 下，将两处 `.\.venv\Scripts\python.exe` 换成 `.venv/bin/python`，创建环境时可用 `python3`。

[示例](examples/offline_pose.py)把绕 Z 轴旋转 90° 的单位四元数转换为欧拉角。预期输出为 `Rz, Ry, Rx (°) = [90.0, 0.0, 0.0]`。运行这个示例无需账号或控制器。

## 读取控制器状态

先确认目标是获准访问的测试控制器。将下方示例主机名和用户名换成实际值，使用只读账号。主机名要与证书匹配，程序会提示输入密码。

```powershell
$env:RWS_HOST = "controller.example.invalid"
$env:RWS_USERNAME = "reader"
.\.venv\Scripts\python.exe examples/read_status.py
```

[只读脚本](examples/read_status.py)依次读取控制器状态、操作模式与 RAPID 执行状态，退出时尝试注销会话。任一项读取失败时返回非零退出码。也可以直接在自己的程序中调用。

```python
import os
from getpass import getpass

from rws_omnicore_rw7 import RWSClient

with RWSClient(
    ip=os.environ["RWS_HOST"],
    username=os.environ["RWS_USERNAME"],
    password=getpass("RWS 密码: "),
    ca_bundle=os.getenv("RWS_CA_BUNDLE"),
) as robot:
    state = robot.getControllerState()
    print("控制器状态", state if state is not None else "读取失败")
```

| 只读脚本读取的环境变量 | 用途 |
| --- | --- |
| `RWS_HOST` | 必填，主机名或 IPv4 地址，不带协议、端口和路径 |
| `RWS_USERNAME` | 必填，控制器用户名 |
| `RWS_PASSWORD` | 可选，未提供时交互输入。请勿写入源码或提交到仓库 |
| `RWS_PORT` | 可选，默认 443。此示例始终使用 HTTPS |
| `RWS_CA_BUNDLE` | 可选，受信任 CA 的 PEM 文件路径。默认使用 Requests 的证书验证配置 |

环境变量由示例读取，客户端构造函数接收显式参数。若遇到 `SSLError`，检查证书链、主机名和 CA 文件。若返回 401 或 403，检查认证方式、账号和权限。若响应成功但结果为 `None`，核对控制器版本、资源路径和实际响应字段。

## 能做什么

| 模块 | 常用接口 | 注意事项 |
| --- | --- | --- |
| 控制器和面板 | `getControllerState()`、`getRobotOpMode()`、`getRobotSpeedRatio()` | `get_identity()` 还可能返回 ID 和 MAC，分享日志前请脱敏 |
| I/O 与 RAPID | `getIO(name)`、`getData(task, module, name)`、`get_rapid_modules()` | 保留控制器原始值类型，例如字符串 `"0"` |
| 运动系统 | `getRobPose()`、`getRobJoint()` | 默认机械单元为 `ROB_1`，位姿顺序为 `[x, y, z, Rz, Ry, Rx]`，角度单位为度 |
| 等待条件 | `waitIO(..., timeout=5)`、`waitData(..., timeout=5)` | 建议设置超时。到期抛出 `TimeoutError`，进行中的 HTTP 请求可能延长等待 |
| 备份、诊断与文件 | `get_backup_state()`、`create_backup(...)`、`upload(...)` | 异步任务返回进度地址，仍需另行确认完成情况 |
| 订阅 | `create_subscription(...)`、`subscribe_io_signal(...)` | 实验性，仅保留创建请求和旧 HTTP 轮询逻辑 |

## 从单文件版迁移

- 安装后沿用 `from rws_omnicore_rw7 import RWSClient`。旧的同名 `.py` 文件若在当前脚本目录，Python 可能优先加载它。可通过 `python -c "import rws_omnicore_rw7 as r; print(r.__file__)"` 检查。
- 原构造参数顺序仍为 `ip, port, username, password`。移除了内置凭据，必须传入用户名和密码。默认从端口 80 的 HTTP Digest 改为端口 443 的 HTTPS Basic。
- 显式传入 `port=80` 且省略 `scheme` 时保留 HTTP Digest 兼容模式，仅供隔离测试。其他端口默认 HTTPS。可用 `scheme` 和 `auth` 明确指定协议与认证方式。客户端禁止在 HTTP 上使用 Basic。
- 日志改用 Python `logging`，不再打印完整响应。位姿字段不完整、数值非有限或四元数明显不符合单位长度时，`getRobPose()` 返回 `None`。等待方法默认仍不限时，拒绝以 `None` 为目标。
- 仍沿用原脚本的各业务路径和大部分响应字段映射。请按目标 RobotWare 小版本核对。没有实现自动获取与释放 Mastership，也未验证 RW6 兼容性。
- [ABB Robot Web Services 2.0 手册](https://developercenter.robotstudio.com/api/RWS/)说明了 HTTPS、Basic 认证、媒体类型和 WebSocket 订阅。当前的 `poll_subscription()` 只发 HTTP GET，未实现 WebSocket 事件接收、保活或重连。

## 开发与测试

在项目根目录执行，测试通过模拟 Requests 发送过程运行，无需配置控制器。

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
```

[GitHub Actions](.github/workflows/ci.yml) 配置了 Python 3.10、3.12、3.14 的安装、静态检查、测试和离线示例。提交问题时可使用[兼容性记录模板](docs/VALIDATION.md)，请勿上传凭据、Cookie、控制器备份或未经脱敏的响应。

## 开源许可

本项目采用 [MIT 许可证](LICENSE)。使用、修改或分发本项目时，请保留版权和许可声明。

Copyright © 2026 Chaofan0v0
