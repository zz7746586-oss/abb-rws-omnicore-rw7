"""ABB OmniCore Robot Web Services client."""

import logging
import math
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote

import requests
from requests.auth import HTTPBasicAuth, HTTPDigestAuth

logger = logging.getLogger(__name__)
_XHTML = "application/xhtml+xml;v=2.0"
_JSON = "application/hal+json;v=2.0"
_FORM = "application/x-www-form-urlencoded;v=2.0"
_NS = {"xhtml": "http://www.w3.org/1999/xhtml"}


class RWSClient:
    """同步客户端。一个实例对应一个控制器会话，建议用 with 管理生命周期。"""

    def __init__(
        self,
        ip: str,
        port: int = 443,
        username: str | None = None,
        password: str | None = None,
        *,
        scheme: str | None = None,
        auth: str | None = None,
        ca_bundle: str | None = None,
    ):
        """默认使用 HTTPS + Basic。显式端口 80 兼容原脚本的 HTTP + Digest。

        ip 仅填写主机名或 IPv4 地址。ca_bundle 可指定信任的 PEM 证书包路径。
        """
        if not ip or any(c.isspace() or c in r"/\@:#?%" for c in ip):
            raise ValueError("ip 应为主机名或 IPv4 地址，不含协议、端口或路径")
        if not isinstance(port, int) or not 1 <= port <= 65535:
            raise ValueError("port 应为 1 到 65535 的整数")
        if not username or not password:
            raise ValueError("请显式提供 username 和 password")
        if scheme is None:
            scheme = "http" if port == 80 else "https"
        if scheme not in ("http", "https"):
            raise ValueError("scheme 仅支持 http 或 https")
        if auth is None:
            auth = "basic" if scheme == "https" else "digest"
        if auth not in ("basic", "digest") or (scheme == "http" and auth == "basic"):
            raise ValueError("仅支持 basic 或 digest，Basic 认证需要 HTTPS")
        self.ip = ip
        self.port = port
        self.username = username
        self.base_url = f"{scheme}://{ip}:{port}"
        self.session = requests.Session()
        self.session.auth = (HTTPBasicAuth if auth == "basic" else HTTPDigestAuth)(
            username, password
        )
        if ca_bundle:
            self.session.verify = ca_bundle

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.logout()

    def _request(
        self,
        method,
        path,
        *,
        expected=(200,),
        params=None,
        data=None,
        accept=_XHTML,
        timeout=10,
        propagate_read_timeout=False,
    ):
        """统一版本头、超时和错误处理。避免在错误日志中输出请求或响应内容。"""
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("请提供以单个 / 开头的控制器路径")
        headers = {"Accept": accept}
        if method == "POST":
            headers["Content-Type"] = _FORM
        elif method == "PUT":
            headers["Content-Type"] = "application/octet-stream"
        try:
            response = self.session.request(
                method,
                self.base_url + path,
                params=params,
                data=data,
                headers=headers,
                timeout=timeout,
                allow_redirects=False,
            )
        except requests.RequestException as exc:
            if propagate_read_timeout and isinstance(exc, requests.ReadTimeout):
                raise
            logger.warning("RWS %s 请求失败 (%s)", method, type(exc).__name__)
            return None
        if response.status_code not in expected:
            logger.warning("RWS %s 返回 HTTP %s", method, response.status_code)
            return None
        return response

    def _xml(self, path, *, method="GET", **kwargs):
        response = self._request(method, path, **kwargs)
        if response is None:
            return None
        try:
            return ET.fromstring(response.content)
        except (ET.ParseError, LookupError, ValueError):
            logger.warning("无法解析 RWS XHTML 响应")
            return None

    def getRWS(self, url_path, urlpara=None):
        """读取 HAL JSON 中的第一条状态记录，失败或无数据时返回 None。"""
        response = self._request("GET", url_path, params=urlpara, accept=_JSON)
        if response is None:
            return None
        try:
            data = response.json()
        except ValueError:
            logger.warning("无法解析 RWS JSON 响应")
            return None
        if not isinstance(data, dict):
            return None
        embedded = data.get("_embedded", data)
        if not isinstance(embedded, dict):
            return None
        states = embedded.get("_state", embedded.get("state"))
        if isinstance(states, list) and states and isinstance(states[0], dict):
            return states[0]
        return None

    def writeRWS(self, url_path, data=None, urlpara=None):
        """发送表单，成功返回 HTTP 200 或 204，失败返回 None。"""
        response = self._request("POST", url_path, params=urlpara, data=data, expected=(200, 204))
        return response.status_code if response is not None else None

    def upload(self, file_path, destination_path):
        """将本地文件上传到控制器路径，返回 HTTP 状态码或 None。"""
        try:
            content = Path(file_path).read_bytes()
        except OSError as exc:
            logger.warning("无法读取上传文件 (%s)", type(exc).__name__)
            return None
        response = self._request(
            "PUT", destination_path, data=content, expected=(200, 201, 204), timeout=30
        )
        return response.status_code if response is not None else None

    def logout(self):
        """尝试注销控制器会话并释放本地连接。"""
        try:
            self._request("GET", "/logout", expected=(200, 204))
        finally:
            self.session.cookies.clear()
            self.session.close()

    # IO 系统

    def getIO(self, Name):
        """
        读取 IO 信号值

        :param Name: IO 信号名称，如 do1
        :return: 信号值，失败返回 None
        """
        url_path = f"/rw/iosystem/signals/{Name}?json=1"
        result = self.getRWS(url_path)
        if result:
            return result.get("lvalue")
        return None

    def writeIO(self, Name, value):
        """
        写入 IO 信号值

        :param Name: IO 信号名称，如 do1
        :param value: 信号值，如 1 或 0
        :return: HTTP 状态码，失败返回 None
        """
        url_path = f"/rw/iosystem/signals/{Name}"
        write_data = {"lvalue": value}
        write_urlpara = {"action": "set"}
        return self.writeRWS(url_path, data=write_data, urlpara=write_urlpara)

    def set_io_signal_state(self, network, device, signal, state):
        """
        设置 IO 信号仿真状态

        :param network: IO 网络名称，如 Local
        :param device: IO 设备名称，如 d651
        :param signal: IO 信号名称，如 do1
        :param state: 状态，simulated / not simulated
        :return: 成功返回 True，失败返回 False
        """
        valid_state = {"simulated", "not simulated"}
        state = state.strip().lower()
        if state not in valid_state:
            logger.warning(f"错误：非法状态 '{state}'，可选：simulated, not simulated")
            return False
        url_path = f"/rw/iosystem/signals/{network}/{device}/{signal}"
        data = {"lstate": state}
        result = self.writeRWS(url_path, data=data, urlpara={"action": "set"})
        return result is not None

    def update_io_signal_value(
        self,
        network,
        device,
        signal,
        lvalue=None,
        mode="value",
        delay=None,
        pulses=None,
        active_pulse=None,
        passive_pulse=None,
        userlog=False,
    ):
        """
        更新 IO 信号值，支持 value/invert/pulse/toggle/delay 五种模式

        :param network: IO 网络名称
        :param device: IO 设备名称
        :param signal: IO 信号名称
        :param lvalue: 信号值（value/delay 模式必填）
        :param mode: 模式，value/invert/pulse/toggle/delay
        :param delay: 延迟时间（delay 模式）
        :param pulses: 脉冲数（pulse/toggle 模式必填）
        :param active_pulse: 激活脉冲时间
        :param passive_pulse: 非激活脉冲时间
        :param userlog: 是否记录用户日志
        :return: 成功返回 True，失败返回 False
        """
        valid_modes = {"value", "invert", "pulse", "toggle", "delay"}
        mode = mode.strip().lower()
        if mode not in valid_modes:
            logger.warning(f"错误：非法 mode '{mode}'，可选：{', '.join(sorted(valid_modes))}")
            return False
        data = {"mode": mode}
        if mode in ("value", "delay"):
            if lvalue is None:
                logger.warning(f"错误：mode={mode} 时 lvalue 必填")
                return False
            data["lvalue"] = lvalue
        if mode == "delay" and delay is not None:
            data["Delay"] = delay
        if mode in ("pulse", "toggle"):
            if pulses is None:
                logger.warning(f"错误：mode={mode} 时 pulses 必填")
                return False
            data["Pulses"] = pulses
            if active_pulse is not None:
                data["ActivePulse"] = active_pulse
            if passive_pulse is not None:
                data["PassivePulse"] = passive_pulse
        if userlog:
            data["userlog"] = "true"
        url_path = f"/rw/iosystem/signals/{network}/{device}/{signal}"
        result = self.writeRWS(url_path, data=data, urlpara={"action": "set"})
        return result is not None

    def set_io_network_state(self, network, state):
        """
        设置 IO 网络状态，如 start / stop

        :param network: IO 网络名称，如 Local
        :param state: 状态，start / stop
        :return: 成功返回 True，失败返回 False
        """
        path = f"/rw/iosystem/networks/{network}/set-lstate"
        return self.writeRWS(path, data={"lstate": state}) is not None

    # RAPID 数据

    def getData(self, Task, Module, Name):
        """
        读取 RAPID 数据

        :param Task: RAPID 任务名称，如 T_ROB1
        :param Module: RAPID 模块名称，如 Module1
        :param Name: RAPID 数据名称，如 reg1
        :return: 数据值，失败返回 None
        """
        url_path = f"/rw/rapid/symbol/data/RAPID/{Task}/{Module}/{Name}?json=1"
        result = self.getRWS(url_path)
        if result:
            return result.get("value")
        return None

    def writeData(self, Task, Module, Name, value, InitValue=False):
        """
        写入 RAPID 数据

        :param Task: RAPID 任务名称
        :param Module: RAPID 模块名称
        :param Name: RAPID 数据名称
        :param value: 数据值
        :param InitValue: 是否写入初始值
        :return: HTTP 状态码，失败返回 None
        """
        url_path = f"/rw/rapid/symbol/data/RAPID/{Task}/{Module}/{Name}"
        write_data = {"value": value}
        if InitValue:
            write_urlpara = {"action": "setInitValue"}
        else:
            write_urlpara = {"action": "set"}
        return self.writeRWS(url_path, data=write_data, urlpara=write_urlpara)

    def setModuleText(self, modName, text):
        """
        设置模块文本

        :param modName: 模块名称
        :param text: 模块文本内容
        :return: HTTP 状态码，失败返回 None
        """
        url_path = f"/rw/rapid/modules/{modName}"
        write_urlpara = {"action": "set-module-text", "task": "T_ROB1"}
        write_data = f"text={quote(text)}"
        return self.writeRWS(url_path, data=write_data, urlpara=write_urlpara)

    def get_rapid_modules(self, task="T_ROB1"):
        """
        获取指定任务下的 RAPID 模块列表

        :param task: RAPID 任务名称，默认 T_ROB1
        :return: 模块列表，失败返回 None
        """
        root = self._xml("/rw/rapid/modules", params={"task": task})
        if root is None:
            return None
        modules = []
        for li in root.findall(".//xhtml:li[@class='rap-module-info-li']", _NS):
            name_span = li.find("xhtml:span[@class='name']", _NS)
            type_span = li.find("xhtml:span[@class='type']", _NS)
            modules.append(
                {
                    "name": name_span.text.strip()
                    if name_span is not None and name_span.text
                    else "",
                    "type": type_span.text.strip()
                    if type_span is not None and type_span.text
                    else "",
                }
            )
        return modules

    def get_mod_possible_all(self):
        """
        获取当前已同步且可修改的目标列表

        :return: 可修改目标列表，失败返回 None
        """
        root = self._xml("/rw/rapid/modules", params={"resource": "mod-possible-all"})
        if root is None:
            return None
        result = []
        for li in root.findall(".//xhtml:li[@class='rap-mod-possible-all']", _NS):
            item = {}
            for span in li.findall("xhtml:span", _NS):
                cls = span.get("class")
                text = span.text.strip() if span.text else ""
                if cls == "module-name":
                    item["module_name"] = text
                elif cls == "task-name":
                    item["task_name"] = text
                elif cls == "start-row":
                    item["start_row"] = text
                elif cls == "start-col":
                    item["start_col"] = text
                elif cls == "end-row":
                    item["end_row"] = text
                elif cls == "end-col":
                    item["end_col"] = text
            result.append(item)
        return result

    # 控制器面板

    def motorOn(self):
        """电机上电"""
        url_path = "/rw/panel/ctrlstate"
        write_data = {"ctrl-state": "motoron"}
        write_urlpara = {"action": "setctrlstate"}
        return self.writeRWS(url_path, data=write_data, urlpara=write_urlpara)

    def motorOff(self):
        """电机断电"""
        url_path = "/rw/panel/ctrlstate"
        write_data = {"ctrl-state": "motoroff"}
        write_urlpara = {"action": "setctrlstate"}
        return self.writeRWS(url_path, data=write_data, urlpara=write_urlpara)

    def getControllerState(self):
        """
        获取控制器状态

        :return: 控制器状态，motoron / motoroff
        """
        url_path = "/rw/panel/ctrlstate?json=1"
        data = self.getRWS(url_path)
        if data:
            return data.get("ctrlstate")
        return None

    def getRobotSpeedRatio(self):
        """
        获取机器人速度比

        :return: 速度比，如 100
        """
        url_path = "/rw/panel/speedratio?json=1"
        data = self.getRWS(url_path)
        if data:
            return data.get("speedratio")
        return None

    def getRobotOpMode(self):
        """
        获取机器人操作模式

        :return: 操作模式，AUTO / MANR / MANF
        """
        url_path = "/rw/panel/opmode?json=1"
        data = self.getRWS(url_path)
        if data:
            return data.get("opmode")
        return None

    def setRobotSpeedRatio(self, ratio):
        """
        设置机器人速度比

        :param ratio: 速度比，0-100
        :return: HTTP 状态码，失败返回 None
        """
        url_path = "/rw/panel/speedratio"
        write_data = {"speed-ratio": ratio}
        write_urlpara = {"action": "setspeedratio"}
        return self.writeRWS(url_path, data=write_data, urlpara=write_urlpara)

    def set_controller_language(self, lang):
        """
        设置控制器语言

        :param lang: 语言，en / de
        :return: 成功返回 True，失败返回 False
        """
        valid_lang = {"en", "de"}
        lang = lang.strip().lower()
        if lang not in valid_lang:
            logger.warning(f"错误：不支持的语言 '{lang}'，可选：en, de")
            return False
        result = self.writeRWS(
            url_path="/ctrl", data={"lang": lang}, urlpara={"action": "set-lang"}
        )
        return result is not None

    def get_collision_detection_state(self):
        """
        获取碰撞检测状态

        :return: 碰撞检测状态，INIT / TRIGGERED / CONFIRMED / TRIGGERED_ACK
        """
        root = self._xml("/rw/panel/coldetstate")
        if root is None:
            return None
        for span in root.findall(".//xhtml:span", _NS):
            cls = span.get("class", "")
            if "coldetstate" in cls:
                return span.text.strip() if span.text else None
        return None

    def acknowledge_operation_mode(self, opmode):
        """
        确认操作模式变更

        :param opmode: 操作模式，auto / manf / coldet
        :return: 成功返回 True，失败返回 False
        """
        valid_modes = {"auto", "manf", "coldet"}
        opmode = opmode.strip().lower()
        if opmode not in valid_modes:
            logger.warning(f"错误：非法 opmode '{opmode}'，可选：auto, manf, coldet")
            return False
        data = {"opmode": opmode}
        result = self.writeRWS("/rw/panel/opmode", data=data, urlpara={"action": "acknowledge"})
        return result is not None

    # RAPID 执行

    def start(self):
        """启动 RAPID 程序"""
        url_path = "/rw/rapid/execution"
        write_data = {
            "regain": "continue",
            "execmode": "continue",
            "cycle": "forever",
            "condition": "none",
            "stopatbp": "disabled",
            "alltaskbytsp": "false",
        }
        write_urlpara = {"action": "start"}
        return self.writeRWS(url_path, data=write_data, urlpara=write_urlpara)

    def stop(self):
        """停止 RAPID 程序"""
        url_path = "/rw/rapid/execution"
        write_urlpara = {"action": "stop"}
        return self.writeRWS(url_path, urlpara=write_urlpara)

    def resetPP(self):
        """重置程序指针"""
        url_path = "/rw/rapid/execution"
        write_urlpara = {"action": "resetpp"}
        return self.writeRWS(url_path, urlpara=write_urlpara)

    def getExecState(self):
        """
        获取执行状态

        :return: 执行状态，stopped / running / paused
        """
        url_path = "/rw/rapid/execution?json=1"
        data = self.getRWS(url_path)
        if data:
            return data.get("ctrlexecstate")
        return None

    def set_execution_cycle(self, cycle):
        """
        设置执行循环

        :param cycle: 循环模式，once / forever
        :return: 成功返回 True，失败返回 False
        """
        valid_cycles = {"once", "forever"}
        cycle = cycle.strip().lower()
        if cycle not in valid_cycles:
            logger.warning(f"错误：非法 cycle '{cycle}'，可选：once, forever")
            return False
        data = {"cycle": cycle}
        result = self.writeRWS("/rw/rapid/execution", data=data, urlpara={"action": "setcycle"})
        return result is not None

    # 运动系统

    def getRobPose(self, tool=None, wobj=None):
        """
        获取机器人位姿

        :param tool: 工具名称
        :param wobj: 工件坐标名称
        :return: [x, y, z, Rz, Ry, Rx]，失败返回 None
        """
        url_path = "/rw/motionsystem/mechunits/ROB_1/robtarget?json=1"
        urlpara = {}
        if tool:
            urlpara["tool"] = tool
        if wobj:
            urlpara["wobj"] = wobj
        state_data = self.getRWS(url_path, urlpara=urlpara)
        if not state_data:
            return None
        try:
            values = [float(state_data[key]) for key in ("x", "y", "z", "q1", "q2", "q3", "q4")]
        except (KeyError, ValueError, TypeError, OverflowError):
            return None
        q = values[3:]
        if not all(map(math.isfinite, values)) or not math.isclose(math.hypot(*q), 1, abs_tol=1e-3):
            return None
        return values[:3] + self.quaternion_to_euler(*q)

    @staticmethod
    def quaternion_to_euler(qw, qx, qy, qz):
        """
        四元数转欧拉角

        :param qw: 四元数 w
        :param qx: 四元数 x
        :param qy: 四元数 y
        :param qz: 四元数 z
        :return: [Rz, Ry, Rx]（角度）
        """
        Rx = math.atan2(2 * (qw * qx + qy * qz), 1 - 2 * (qx * qx + qy * qy))
        sin_y = 2 * (qw * qy - qx * qz)
        Ry = math.asin(max(-1.0, min(1.0, sin_y)))
        Rz = math.atan2(2 * (qw * qz + qx * qy), 1 - 2 * (qy * qy + qz * qz))
        Rx = math.degrees(Rx)
        Ry = math.degrees(Ry)
        Rz = math.degrees(Rz)
        return [Rz, Ry, Rx]

    def getRobJoint(self):
        """
        获取机器人关节角

        :return: 关节角数据，失败返回 None
        """
        url_path = "/rw/motionsystem/mechunits/ROB_1/jointtarget?json=1"
        return self.getRWS(url_path)

    def set_mechunit_for_jogging(self, mechunit_name):
        """
        设置用于点动的机械单元

        :param mechunit_name: 机械单元名称，如 ROB_1
        :return: 成功返回 True，失败返回 False
        """
        data = {"mechunit-name": mechunit_name}
        result = self.writeRWS("/rw/motionsystem", data=data, urlpara={"action": "set-mechunit"})
        return result is not None

    def jog(self, axis1=0, axis2=0, axis3=0, axis4=0, axis5=0, axis6=0, ccount=0, inc_mode=None):
        """
        执行点动，持续运动需循环调用并递增 ccount

        :param axis1-axis6: 各轴运动值
        :param ccount: 调用计数，持续点动时需递增
        :param inc_mode: 增量模式
        :return: 成功返回 True，失败返回 False
        """
        data = {
            "axis1": str(axis1),
            "axis2": str(axis2),
            "axis3": str(axis3),
            "axis4": str(axis4),
            "axis5": str(axis5),
            "axis6": str(axis6),
            "ccount": str(ccount),
        }
        if inc_mode:
            data["inc-mode"] = inc_mode
        result = self.writeRWS("/rw/motionsystem", data=data, urlpara={"action": "jog"})
        return result is not None

    def get_error_state(self):
        """
        获取运动系统错误状态

        :return: 错误状态字典，失败返回 None
        """
        root = self._xml("/rw/motionsystem/errorstate")
        if root is None:
            return None
        li = root.find(".//xhtml:li[@class='ms-errorstate']", _NS)
        if li is None:
            return None
        result = {}
        err_state = li.find("xhtml:span[@class='err-state']", _NS)
        err_count = li.find("xhtml:span[@class='err-count']", _NS)
        result["err_state"] = (
            err_state.text.strip() if err_state is not None and err_state.text else ""
        )
        result["err_count"] = (
            err_count.text.strip() if err_count is not None and err_count.text else ""
        )
        return result

    def get_system_energy(self):
        """
        获取系统能量信息

        :return: 系统能量字典，失败返回 None
        """
        root = self._xml("/rw/system/energy")
        if root is None:
            return None
        result = {"state": {}, "mechanical_units": {}}
        state_li = root.find(".//xhtml:li[@class='sys-energy-state-li']", _NS)
        if state_li is not None:
            for span in state_li.findall("xhtml:span", _NS):
                cls = span.get("class")
                text = span.text.strip() if span.text else ""
                if cls == "state":
                    result["state"]["state"] = text
                elif cls == "energy-state":
                    result["state"]["energy_state"] = text
                elif cls == "change-count":
                    result["state"]["change_count"] = text
                elif cls == "time-stamp":
                    result["state"]["time_stamp"] = text
                elif cls == "reset-time":
                    result["state"]["reset_time"] = text
                elif cls == "interval-length":
                    result["state"]["interval_length"] = text
                elif cls == "interval-energy":
                    result["state"]["interval_energy"] = text
                elif cls == "accumulated-energy":
                    result["state"]["accumulated_energy"] = text
        for mec_li in root.findall(".//xhtml:li[@class='sys-energy-mec-li']", _NS):
            mec_name = mec_li.get("title", "")
            axes = {}
            for axis_li in mec_li.findall(".//xhtml:li[@class='sys-energy-axis-li']", _NS):
                axis_num = axis_li.get("title", "")
                span = axis_li.find("xhtml:span[@class='interval-energy']", _NS)
                axes[axis_num] = span.text.strip() if span is not None and span.text else ""
            result["mechanical_units"][mec_name] = axes
        return result

    # 控制器身份与重启

    def get_identity(self):
        """
        获取控制器身份信息

        :return: 控制器身份字典，失败返回 None
        """
        root = self._xml("/ctrl/identity")
        if root is None:
            return None
        info = root.find(".//xhtml:li[@class='ctrl-identity-info']", _NS)
        if info is None:
            return None
        result = {}
        for span in info.findall("xhtml:span", _NS):
            cls = span.get("class")
            text = (span.text or "").strip()
            if cls == "ctrl-name":
                result["ctrl_name"] = text
            elif cls == "ctrl-id":
                result["ctrl_id"] = text
            elif cls == "ctrl-type":
                result["ctrl_type"] = text
            elif cls == "ctrl-mac":
                result["ctrl_mac"] = text
            elif cls == "ctrl-level":
                result["ctrl_level"] = text
        return result

    def restart_controller(self, restart_mode):
        """
        重启或关闭控制器

        :param restart_mode: 重启模式，restart/xstart/shutdown/istart/pstart/bstart
        :return: 成功返回 True，失败返回 False
        """
        valid_modes = {"restart", "xstart", "shutdown", "istart", "pstart", "bstart"}
        restart_mode = restart_mode.strip().lower()
        if restart_mode not in valid_modes:
            logger.warning(
                f"错误：非法重启模式 '{restart_mode}'，可选：{', '.join(sorted(valid_modes))}"
            )
            return False
        result = self.writeRWS("/ctrl", data={"restart-mode": restart_mode})
        return result is not None

    def panel_restart(self, restart_mode="restart"):
        """
        Panel 接口重启

        :param restart_mode: 重启模式，restart/istart/pstart/bstart
        :return: 成功返回 True，失败返回 False
        """
        valid_modes = {"restart", "istart", "pstart", "bstart"}
        restart_mode = restart_mode.strip().lower()
        if restart_mode not in valid_modes:
            logger.warning(
                f"错误：非法重启模式 '{restart_mode}'，可选：{', '.join(sorted(valid_modes))}"
            )
            return False
        data = {"restart-mode": restart_mode}
        result = self.writeRWS("/rw/panel", data=data, urlpara={"action": "restart"})
        return result is not None

    # 备份与诊断

    def create_backup(self, backup_path, archive=False):
        """
        创建备份（异步）

        :param backup_path: 备份路径
        :param archive: 是否归档
        :return: 进度地址，失败返回 None
        """
        path = "/ctrl/backup"
        params = {"action": "backup"}
        data = {"backup": backup_path, "archive": "TRUE" if archive else "FALSE"}
        response = self._request("POST", path, data=data, params=params, expected=(202,))
        return response.headers.get("Location") if response is not None else None

    def restore_backup(
        self,
        backup_path,
        ignore="none",
        delete_dir=True,
        include_cs=True,
        include_ss=True,
        include="all",
    ):
        """
        恢复备份（成功后控制器会重启）

        :param backup_path: 备份路径
        :param ignore: 忽略项，all/system-id/template-id/none
        :param delete_dir: 是否删除目录
        :param include_cs: 是否包含控制器系统
        :param include_ss: 是否包含系统软件
        :param include: 包含项，cfg/modules/all
        :return: 成功返回 True，失败返回 False
        """
        valid_ignore = {"all", "system-id", "template-id", "none"}
        valid_include = {"cfg", "modules", "all"}
        ignore = ignore.strip().lower()
        include = include.strip().lower()
        if ignore not in valid_ignore:
            logger.warning(f"错误：非法 ignore '{ignore}'，可选：{', '.join(sorted(valid_ignore))}")
            return False
        if include not in valid_include:
            logger.warning(
                f"错误：非法 include '{include}'，可选：{', '.join(sorted(valid_include))}"
            )
            return False
        data = {
            "backup": backup_path,
            "ignore": ignore,
            "delete-dir": "true" if delete_dir else "false",
            "include-cs": "true" if include_cs else "false",
            "include-ss": "true" if include_ss else "false",
            "include": include,
        }
        result = self.writeRWS("/ctrl/backup", data=data, urlpara={"action": "restore"})
        return result is not None

    def get_backup_state(self):
        """
        获取备份状态

        :return: 备份状态，Init State / Backup in Progress / Backup Ready / Error during backup / Invalid
        """
        root = self._xml("/ctrl/backup", params={"action": "backupstate"})
        if root is None:
            return None
        span = root.find(".//xhtml:span[@class='backup state']", _NS)
        if span is not None and span.text:
            return span.text.strip()
        return None

    def save_diagnostics(self, dst_path):
        """
        保存系统诊断日志（异步，虚拟控制器可能不支持）

        :param dst_path: 目标路径
        :return: 进度地址，失败返回 None
        """
        path = "/ctrl/diagnostics"
        params = {"action": "save"}
        data = {"dstpath": dst_path}
        response = self._request("POST", path, data=data, params=params, expected=(202,))
        return response.headers.get("Location") if response is not None else None

    # 文件服务

    def create_directory(self, parent_path, new_dir_name):
        """
        创建目录

        :param parent_path: 父目录路径，如 /fileservice/$home
        :param new_dir_name: 新目录名称
        :return: 成功返回 True，失败返回 False
        """
        data = {"fs-newname": new_dir_name, "fs-action": "create"}
        return self._request("POST", parent_path, data=data, expected=(201,)) is not None

    def rename_directory(self, dir_path, new_name):
        """
        重命名目录

        :param dir_path: 目录路径
        :param new_name: 新名称
        :return: 成功返回 True，失败返回 False
        """
        data = {"fs-newname": new_name, "fs-action": "rename"}
        result = self.writeRWS(dir_path, data=data)
        return result is not None

    def copy_directory(self, src_path, new_name, overwrite=False):
        """
        复制目录

        :param src_path: 源目录路径
        :param new_name: 新名称
        :param overwrite: 是否覆盖
        :return: 成功返回 True，失败返回 False
        """
        data = {
            "fs-newname": new_name,
            "fs-action": "copy",
            "fs-overwrite": "true" if overwrite else "false",
        }
        result = self.writeRWS(src_path, data=data)
        return result is not None

    def delete_directory(self, dir_path):
        """
        删除目录（递归）

        :param dir_path: 目录路径
        :return: 成功返回 True，失败返回 False
        """
        return self._request("DELETE", dir_path, expected=(204,)) is not None

    def rename_file(self, file_path, new_name):
        """
        重命名文件

        :param file_path: 文件路径
        :param new_name: 新名称
        :return: 成功返回 True，失败返回 False
        """
        data = {"fs-newname": new_name, "fs-action": "rename"}
        result = self.writeRWS(file_path, data=data)
        return result is not None

    def delete_file(self, file_path):
        """
        删除文件

        :param file_path: 文件路径
        :return: 成功返回 True，失败返回 False
        """
        return self._request("DELETE", file_path, expected=(204,)) is not None

    # 订阅（实验性）

    def create_subscription(self, resources):
        """
        通用创建订阅

        :param resources: 资源列表，如 [{"uri": "/rw/panel/ctrlstate", "priority": 0}, ...]
        :return: 订阅信息字典，失败返回 None
        """
        if not resources:
            logger.warning("错误：资源列表不能为空")
            return None
        data = {"resources": str(len(resources))}
        for i, res in enumerate(resources, start=1):
            data[str(i)] = res["uri"]
            data[f"{i}-p"] = str(res.get("priority", 2))
        root = self._xml("/subscription", method="POST", data=data, expected=(201,))
        if root is None:
            return None
        result = {}
        group_a = root.find(".//xhtml:a[@rel='group']", _NS)
        if group_a is not None:
            group_url = group_a.get("href", "")
            result["group_url"] = group_url
            if "subscription/" in group_url:
                result["subscription_id"] = group_url.split("subscription/")[-1]
        self_a = root.find(".//xhtml:a[@rel='self']", _NS)
        if self_a is not None:
            result["poll_url"] = self_a.get("href", "")
        return result

    def subscribe_io_signal(self, network, device, signal, priority=2):
        """订阅 IO 信号变化"""
        uri = f"/rw/iosystem/signals/{network}/{device}/{signal};state"
        return self.create_subscription([{"uri": uri, "priority": priority}])

    def subscribe_io_network_state(self, network, priority=0):
        """订阅 IO 网络状态变化"""
        uri = f"/rw/iosystem/networks/{network};state"
        return self.create_subscription([{"uri": uri, "priority": priority}])

    def subscribe_controller_state(self, priority=0):
        """订阅控制器状态变化"""
        if priority not in (0, 1):
            logger.warning("错误：控制器状态订阅只支持 priority=0(Low) 或 1(Medium)")
            return None
        return self.create_subscription([{"uri": "/rw/panel/ctrlstate", "priority": priority}])

    def subscribe_operation_mode(self, priority=0):
        """订阅操作模式变化"""
        if priority not in (0, 1):
            logger.warning("错误：操作模式订阅只支持 priority=0(Low) 或 1(Medium)")
            return None
        return self.create_subscription([{"uri": "/rw/panel/opmode", "priority": priority}])

    def subscribe_speed_ratio(self, priority=0):
        """订阅速度比变化"""
        if priority not in (0, 1):
            logger.warning("错误：速度比订阅只支持 priority=0(Low) 或 1(Medium)")
            return None
        return self.create_subscription([{"uri": "/rw/panel/speedratio", "priority": priority}])

    def subscribe_collision_detection_state(self, priority=0):
        """订阅碰撞检测状态变化"""
        if priority not in (0, 1):
            logger.warning("错误：碰撞检测状态订阅只支持 priority=0(Low) 或 1(Medium)")
            return None
        return self.create_subscription([{"uri": "/rw/panel/coldetstate", "priority": priority}])

    def subscribe_execution_cycle(self, priority=0):
        """订阅执行循环模式变化"""
        if priority not in (0, 1):
            logger.warning("错误：执行循环订阅只支持 priority=0(Low) 或 1(Medium)")
            return None
        return self.create_subscription(
            [{"uri": "/rw/rapid/execution;rapidexeccycle", "priority": priority}]
        )

    def subscribe_error_event_change(self, priority=0):
        """订阅运动系统错误事件变化"""
        if priority not in (0, 1):
            logger.warning("错误：错误事件订阅只支持 priority=0(Low) 或 1(Medium)")
            return None
        return self.create_subscription(
            [{"uri": "/rw/motionsystem/errorstate;erroreventchange", "priority": priority}]
        )

    def poll_subscription(self, subscription_id, timeout=30):
        """
        旧版 HTTP 轮询，仅兼容实验场景。未实现 RWS 2.0 WebSocket 事件接收。

        :param subscription_id: 订阅 ID
        :param timeout: 超时时间（秒）
        :return: 事件列表，超时返回空列表
        """
        try:
            root = self._xml(
                f"/poll/{subscription_id}", timeout=timeout, propagate_read_timeout=True
            )
        except requests.ReadTimeout:
            return []
        if root is None:
            return None
        events = []
        for li in root.findall(".//xhtml:li", _NS):
            event = {"class": li.get("class", ""), "title": li.get("title", "")}
            for span in li.findall("xhtml:span", _NS):
                event[span.get("class", "")] = span.text.strip() if span.text else ""
            events.append(event)
        return events

    # 等待工具

    def waitData(self, task, module, name, value, retry_delay=0.2, *, timeout=None):
        """
        等待 RAPID 数据达到指定值

        :param task: RAPID 任务名称
        :param module: RAPID 模块名称
        :param name: RAPID 数据名称
        :param value: 目标值
        :param retry_delay: 重试间隔（秒）
        :param timeout: 轮询等待秒数，默认不限。超时抛出 TimeoutError。
        """
        self._wait(lambda: self.getData(task, module, name), value, retry_delay, timeout)

    def waitIO(self, name, value, retry_delay=0.2, *, timeout=None):
        """
        等待 IO 信号达到指定值

        :param name: IO 信号名称
        :param value: 目标值
        :param retry_delay: 重试间隔（秒）
        :param timeout: 轮询等待秒数，默认不限。超时抛出 TimeoutError。
        """
        self._wait(lambda: self.getIO(name), value, retry_delay, timeout)

    @staticmethod
    def _wait(read, target, retry_delay, timeout):
        if target is None:
            raise ValueError("None 表示读取失败，不能作为目标值")
        if not math.isfinite(retry_delay) or retry_delay <= 0:
            raise ValueError("retry_delay 必须大于 0")
        if timeout is not None and (not math.isfinite(timeout) or timeout < 0):
            raise ValueError("timeout 应为非负秒数或 None")
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            if read() == target:
                return
            delay = retry_delay
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("未在指定时间内读取到目标值")
                delay = min(delay, remaining)
            time.sleep(delay)
            if deadline is not None and time.monotonic() >= deadline:
                raise TimeoutError("未在指定时间内读取到目标值")
