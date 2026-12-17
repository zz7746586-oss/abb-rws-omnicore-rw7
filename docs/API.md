# RWSClient 接口速查

[返回首页](../README.md) · [兼容性记录](VALIDATION.md)

下面列出客户端提供的 Python 方法。参数大小写沿用单文件版。各方法的控制器支持情况需结合实际 RobotWare 版本验证。

```python
RWSClient(ip, port=443, username=None, password=None, *, scheme=None, auth=None, ca_bundle=None)
```

必须提供非空的用户名和密码。`*` 后的选项只能按关键字传入。使用 `with` 时退出上下文会调用 `logout()`。状态读取失败通常返回 `None`，请显式判断，避免将信号值 0 当作失败。

带写入功能的方法会直接向控制器发送请求。收到成功状态码只说明对应请求已被接受或处理，不能用于判断设备动作是否完成。详细参数可通过 `help(RWSClient.方法名)` 查看。

## 通用请求与会话

| 调用 | 功能 | 返回结果 |
| --- | --- | --- |
| `getRWS(url_path, urlpara=None)` | 读取第一条 HAL JSON 状态 | 首条状态字典或 None |
| `writeRWS(url_path, data=None, urlpara=None)` | 发送表单 | 状态码或 None |
| `upload(file_path, destination_path)` | 将本地文件上传到控制器路径 | 状态码或 None |
| `logout()` | 尝试注销控制器会话并释放本地连接 | None |

## I/O

| 调用 | 功能 | 返回结果 |
| --- | --- | --- |
| `getIO(Name)` | 读取 IO 信号值 | 信号值或 None |
| `writeIO(Name, value)` | 写入 IO 信号值 | 状态码或 None |
| `set_io_signal_state(network, device, signal, state)` | 设置 IO 信号仿真状态 | True 或 False |
| `update_io_signal_value(network, device, signal, lvalue=None, mode='value', delay=None, pulses=None, active_pulse=None, passive_pulse=None, userlog=False)` | 更新 IO 信号值 | True 或 False |
| `set_io_network_state(network, state)` | 设置 IO 网络状态 | True 或 False |

## RAPID 数据

| 调用 | 功能 | 返回结果 |
| --- | --- | --- |
| `getData(Task, Module, Name)` | 读取 RAPID 数据 | 数据值或 None |
| `writeData(Task, Module, Name, value, InitValue=False)` | 写入 RAPID 数据 | 状态码或 None |
| `setModuleText(modName, text)` | 设置模块文本 | 状态码或 None |
| `get_rapid_modules(task='T_ROB1')` | 获取指定任务下的 RAPID 模块列表 | 模块列表或 None |
| `get_mod_possible_all()` | 获取当前已同步且可修改的目标列表 | 目标列表或 None |

## 控制器面板

| 调用 | 功能 | 返回结果 |
| --- | --- | --- |
| `motorOn()` | 电机上电 | 状态码或 None |
| `motorOff()` | 电机断电 | 状态码或 None |
| `getControllerState()` | 获取控制器状态 | 字段值或 None |
| `getRobotSpeedRatio()` | 获取机器人速度比 | 字段值或 None |
| `getRobotOpMode()` | 获取机器人操作模式 | 字段值或 None |
| `setRobotSpeedRatio(ratio)` | 设置机器人速度比 | 状态码或 None |
| `set_controller_language(lang)` | 设置控制器语言 | True 或 False |
| `get_collision_detection_state()` | 获取碰撞检测状态 | 状态或 None |
| `acknowledge_operation_mode(opmode)` | 确认操作模式变更 | True 或 False |

## RAPID 执行

| 调用 | 功能 | 返回结果 |
| --- | --- | --- |
| `start()` | 启动 RAPID 程序 | 状态码或 None |
| `stop()` | 停止 RAPID 程序 | 状态码或 None |
| `resetPP()` | 重置程序指针 | 状态码或 None |
| `getExecState()` | 获取执行状态 | 字段值或 None |
| `set_execution_cycle(cycle)` | 设置执行循环 | True 或 False |

## 运动系统

| 调用 | 功能 | 返回结果 |
| --- | --- | --- |
| `getRobPose(tool=None, wobj=None)` | 获取机器人位姿 | [x, y, z, Rz, Ry, Rx] 或 None |
| `quaternion_to_euler(qw, qx, qy, qz)` | 四元数转欧拉角 | [Rz, Ry, Rx]，单位为度 |
| `getRobJoint()` | 获取机器人关节角 | 状态字典或 None |
| `set_mechunit_for_jogging(mechunit_name)` | 设置用于点动的机械单元 | True 或 False |
| `jog(axis1=0, axis2=0, axis3=0, axis4=0, axis5=0, axis6=0, ccount=0, inc_mode=None)` | 执行点动 | True 或 False |
| `get_error_state()` | 获取运动系统错误状态 | 字典或 None |
| `get_system_energy()` | 获取系统能量信息 | 字典或 None |

## 身份与重启

| 调用 | 功能 | 返回结果 |
| --- | --- | --- |
| `get_identity()` | 获取控制器身份信息 | 字典或 None |
| `restart_controller(restart_mode)` | 重启或关闭控制器 | True 或 False |
| `panel_restart(restart_mode='restart')` | Panel 接口重启 | True 或 False |

## 备份与诊断

| 调用 | 功能 | 返回结果 |
| --- | --- | --- |
| `create_backup(backup_path, archive=False)` | 请求创建备份（异步） | 进度地址或 None |
| `restore_backup(backup_path, ignore='none', delete_dir=True, include_cs=True, include_ss=True, include='all')` | 恢复备份（成功后控制器会重启） | True 或 False |
| `get_backup_state()` | 获取备份状态 | 状态文本或 None |
| `save_diagnostics(dst_path)` | 请求保存诊断日志（异步） | 进度地址或 None |

## 文件服务

| 调用 | 功能 | 返回结果 |
| --- | --- | --- |
| `create_directory(parent_path, new_dir_name)` | 创建目录 | True 或 False |
| `rename_directory(dir_path, new_name)` | 重命名目录 | True 或 False |
| `copy_directory(src_path, new_name, overwrite=False)` | 复制目录 | True 或 False |
| `delete_directory(dir_path)` | 删除目录（递归） | True 或 False |
| `rename_file(file_path, new_name)` | 重命名文件 | True 或 False |
| `delete_file(file_path)` | 删除文件 | True 或 False |

## 订阅（实验性）

没有实现 RWS 2.0 的 WebSocket 接收端。以下方法保留创建订阅与解析旧轮询响应的逻辑。

| 调用 | 功能 | 返回结果 |
| --- | --- | --- |
| `create_subscription(resources)` | 通用创建订阅 | 订阅信息字典或 None |
| `subscribe_io_signal(network, device, signal, priority=2)` | 订阅 IO 信号变化 | 订阅信息字典或 None |
| `subscribe_io_network_state(network, priority=0)` | 订阅 IO 网络状态变化 | 订阅信息字典或 None |
| `subscribe_controller_state(priority=0)` | 订阅控制器状态变化 | 订阅信息字典或 None |
| `subscribe_operation_mode(priority=0)` | 订阅操作模式变化 | 订阅信息字典或 None |
| `subscribe_speed_ratio(priority=0)` | 订阅速度比变化 | 订阅信息字典或 None |
| `subscribe_collision_detection_state(priority=0)` | 订阅碰撞检测状态变化 | 订阅信息字典或 None |
| `subscribe_execution_cycle(priority=0)` | 订阅执行循环模式变化 | 订阅信息字典或 None |
| `subscribe_error_event_change(priority=0)` | 订阅运动系统错误事件变化 | 订阅信息字典或 None |
| `poll_subscription(subscription_id, timeout=30)` | 旧版 HTTP 轮询 | 事件列表，读超时为 []，失败为 None |

## 等待条件

按原始类型比较目标值。默认无限等待，建议显式设置秒数。超时检查发生在两次请求之间。

| 调用 | 功能 | 返回结果 |
| --- | --- | --- |
| `waitData(task, module, name, value, retry_delay=0.2, *, timeout=None)` | 等待 RAPID 数据达到指定值 | 匹配时返回 None，到期抛出 TimeoutError |
| `waitIO(name, value, retry_delay=0.2, *, timeout=None)` | 等待 IO 信号达到指定值 | 匹配时返回 None，到期抛出 TimeoutError |
