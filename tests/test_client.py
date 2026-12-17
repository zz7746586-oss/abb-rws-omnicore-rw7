"""Exercise the installed package at the HTTP boundary without a controller."""

import json
import runpy
from math import sqrt
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import parse_qs

import pytest
import requests
from requests.auth import HTTPBasicAuth, HTTPDigestAuth

from rws_omnicore_rw7 import RWSClient


def reply(status=200, content="", **headers):
    response = requests.Response()
    response.status_code = status
    response._content = content.encode()
    response.headers.update(headers)
    return response


def state(**fields):
    return reply(content=json.dumps({"_embedded": {"_state": [fields]}}))


def xhtml(body, status=200):
    return reply(status, f'<html xmlns="http://www.w3.org/1999/xhtml"><body>{body}</body></html>')


@pytest.fixture(autouse=True)
def send(monkeypatch):
    # Stop every requests.Session immediately before network I/O.
    stub = Mock(return_value=reply(500))
    monkeypatch.setattr(requests.Session, "send", stub)
    return stub


@pytest.fixture
def client():
    return RWSClient("test.invalid", username="tester", password="dummy")


def test_https_default_and_status(client, send):
    send.return_value = state(ctrlstate="motoroff")
    assert client.getControllerState() == "motoroff"
    req = send.call_args.args[0]
    assert req.url == "https://test.invalid:443/rw/panel/ctrlstate?json=1"
    assert req.headers["Accept"] == "application/hal+json;v=2.0"
    assert req.headers["Authorization"].startswith("Basic ")
    assert isinstance(client.session.auth, HTTPBasicAuth)
    assert send.call_args.kwargs["verify"]
    assert send.call_args.kwargs["allow_redirects"] is False


def test_connection_options():
    old = RWSClient("localhost", 80, "tester", "dummy")
    assert old.base_url == "http://localhost:80"
    assert isinstance(old.session.auth, HTTPDigestAuth)
    custom = RWSClient("localhost", 8443, "tester", "dummy", ca_bundle="ca.pem")
    assert custom.base_url == "https://localhost:8443"
    assert custom.session.verify == "ca.pem"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"port": 0},
        {"ip": "https://test.invalid"},
        {"ip": "host@other.invalid"},
        {"port": 80, "auth": "basic"},
        {"password": None},
        {"username": ""},
    ],
)
def test_invalid_connection(kwargs, send):
    config = {"ip": "test.invalid", "username": "tester", "password": "dummy"}
    with pytest.raises(ValueError):
        RWSClient(**(config | kwargs))
    send.assert_not_called()


def test_context_cleanup_on_exception(client, send, monkeypatch):
    close = Mock()
    monkeypatch.setattr(client.session, "close", close)
    send.side_effect = requests.Timeout
    with pytest.raises(RuntimeError), client:
        raise RuntimeError("application error")
    assert send.call_args.args[0].url.endswith("/logout")
    close.assert_called_once()


@pytest.mark.parametrize(
    "response",
    [
        reply(401, "sensitive"),
        reply(503, "sensitive"),
        reply(302),
        reply(content="invalid"),
        reply(content='{"_embedded":null}'),
        reply(content='{"state":[]}'),
        reply(content='{"state":["invalid"]}'),
    ],
)
def test_bad_responses(client, send, response, caplog):
    send.return_value = response
    assert client.getIO("sensor") is None
    assert "sensitive" not in caplog.text


def test_xhtml_identity(client, send):
    send.return_value = xhtml(
        '<li class="ctrl-identity-info"><span class="ctrl-name"> Test </span>'
        '<span class="ctrl-type">Virtual</span></li>'
    )
    assert client.get_identity() == {"ctrl_name": "Test", "ctrl_type": "Virtual"}
    assert send.call_args.args[0].headers["Accept"] == "application/xhtml+xml;v=2.0"
    send.return_value = reply(content="<broken")
    assert client.get_identity() is None


def test_rapid_and_io_reads(client, send):
    send.side_effect = [state(value="42"), state(lvalue="0"), state(ctrlexecstate="stopped")]
    assert client.getData("T_ROB1", "Main", "counter") == "42"
    assert client.getIO("sensor") == "0"
    assert client.getExecState() == "stopped"


def test_rapid_write_form(client, send):
    send.return_value = reply(204)
    assert client.writeData("T_ROB1", "Main", "label", "A&B") == 204
    req = send.call_args.args[0]
    assert req.method == "POST"
    assert req.url.endswith("/rw/rapid/symbol/data/RAPID/T_ROB1/Main/label?action=set")
    assert req.headers["Content-Type"] == "application/x-www-form-urlencoded;v=2.0"
    assert parse_qs(req.body) == {"value": ["A&B"]}


def test_invalid_parameters_do_not_send(client, send):
    assert not client.update_io_signal_value("Local", "dev", "sig", mode="pulse")
    assert not client.restart_controller("bad")
    assert not client.restore_backup("backup", ignore="bad")
    assert client.subscribe_controller_state(priority=2) is None
    with pytest.raises(ValueError):
        client.getRWS("https://other.invalid")
    send.assert_not_called()


def test_pose(client, send):
    send.return_value = state(x="1", y="2", z="3", q1=1, q2=0, q3=0, q4=0)
    assert client.getRobPose(tool="probe") == pytest.approx([1, 2, 3, 0, 0, 0])
    assert "tool=probe" in send.call_args.args[0].url
    half = sqrt(0.5)
    assert client.quaternion_to_euler(half, 0, half, 0)[1] == pytest.approx(90)


@pytest.mark.parametrize("bad", [{"x": "NaN"}, {"q1": None}, {"q1": 0}, {"q1": "bad"}])
def test_incomplete_or_bad_pose(client, send, bad):
    good = {"x": "1", "y": "2", "z": "3", "q1": 1, "q2": 0, "q3": 0, "q4": 0}
    send.side_effect = [state(x="1"), state(**(good | bad))]
    assert client.getRobPose() is None
    assert client.getRobPose() is None


def test_async_backup_and_upload(client, send, tmp_path):
    send.side_effect = [reply(202, Location="/progress/1"), reply(201)]
    assert client.create_backup("demo", archive=True) == "/progress/1"
    source = tmp_path / "demo.txt"
    source.write_bytes(b"test")
    assert client.upload(source, "/fileservice/$home/demo.txt") == 201
    req = send.call_args.args[0]
    assert req.method == "PUT"
    assert req.body == b"test"


def test_subscription_parsing_and_read_timeout(client, send):
    send.side_effect = [
        xhtml('<a rel="group" href="/subscription/42"/>', 201),
        requests.ReadTimeout,
    ]
    assert client.subscribe_controller_state()["subscription_id"] == "42"
    assert client.poll_subscription("42") == []


def test_wait_for_value_and_timeout(client, send, monkeypatch):
    monkeypatch.setattr("rws_omnicore_rw7.client.time.sleep", Mock())
    send.side_effect = [state(lvalue="0"), state(lvalue="1"), state(value="0")]
    assert client.waitIO("sensor", "1", timeout=2) is None
    with pytest.raises(TimeoutError):
        client.waitData("T_ROB1", "Main", "counter", "1", timeout=0)
    assert send.call_count == 3


def test_read_status_example(send, monkeypatch, capsys):
    monkeypatch.setenv("RWS_HOST", "test.invalid")
    monkeypatch.setenv("RWS_USERNAME", "tester")
    monkeypatch.setenv("RWS_PASSWORD", "dummy")
    monkeypatch.setenv("RWS_PORT", "443")
    monkeypatch.delenv("RWS_CA_BUNDLE", raising=False)
    send.side_effect = [
        state(ctrlstate="motoroff"),
        state(opmode="AUTO"),
        state(ctrlexecstate="stopped"),
        reply(204),
    ]
    example = Path(__file__).resolve().parents[1] / "examples" / "read_status.py"
    runpy.run_path(str(example), run_name="__main__")
    output = capsys.readouterr().out
    assert "motoroff" in output and "AUTO" in output and "stopped" in output
    assert "dummy" not in output
    calls = [call.args[0] for call in send.call_args_list]
    assert len(calls) == 4 and all(req.method == "GET" for req in calls)
    assert calls[-1].url.endswith("/logout")
