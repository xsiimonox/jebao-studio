"""Cloud mode through the shared Gizwits client (fake cloud, no network)."""
from unittest.mock import patch

import pytest

from custom_components.jebao_studio import cloud


class FakeResponse:
    def __init__(self, status, body):
        self.status, self._body = status, body

    async def json(self, content_type=None):
        if isinstance(self._body, str):
            raise ValueError("not json")
        return self._body

    async def text(self):
        import json
        return self._body if isinstance(self._body, str) else json.dumps(self._body)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class FakeSession:
    def __init__(self, answers):
        self.answers, self.requests = answers, []

    def post(self, url, **kwargs):
        return self.request("POST", url, **kwargs)

    def get(self, url, **kwargs):
        return self.request("GET", url, **kwargs)

    def request(self, method, url, headers=None, json=None, timeout=None, ssl=None):
        assert ssl is not None, "verified TLS context must be passed"
        self.requests.append((method, url, (headers or {}).get("X-Gizwits-User-token"), json))
        return FakeResponse(*self.answers.get((method, url.split("?")[0]), (404, {})))


def make(answers, region="cn"):
    session = FakeSession(answers)
    with patch.object(cloud, "async_get_clientsession", lambda hass: session):
        api = cloud.GizwitsCloudApi(None, region, email="me@example.com", password="pw")
    return api, session


@pytest.mark.asyncio
async def test_login_devices_data_and_control_cn_region():
    api, session = make({
        ("POST", "https://aep-app.gizwits.com/app/smart_home/login/pwd"): (200, {"data": {"userToken": "tok"}}),
        ("GET", "https://api.gizwits.com/app/bindings"): (200, {"devices": [{"did": "d1"}]}),
        ("GET", "https://api.gizwits.com/app/devdata/d1/latest"): (200, {"attr": {"Power": True}}),
        ("POST", "https://api.gizwits.com/app/control/d1"): (200, {}),
    })
    assert await api.async_login() == ("tok", None)
    assert (await api.async_get_devices())["devices"] == [{"did": "d1"}]
    assert (await api.async_get_device_data("d1"))["attr"] == {"Power": True}
    assert await api.async_control_device("d1", {"Power": False}) is True
    assert session.requests[-1] == ("POST", "https://api.gizwits.com/app/control/d1", "tok", {"attrs": {"Power": False}})


@pytest.mark.asyncio
async def test_failures_map_to_none_and_false():
    api, _ = make({("GET", "https://euapi.gizwits.com/app/devdata/d1/latest"): (500, {})}, region="eu")
    api.set_token("tok")
    assert await api.async_get_device_data("d1") is None
    assert await api.async_get_devices() is None
    assert await api.async_control_device("d1", {"Power": True}) is False


@pytest.mark.asyncio
async def test_login_error_code():
    api, _ = make({("POST", "https://euaepapp.gizwits.com/app/smart_home/login/pwd"): (200, {"error": True, "code": 1000033})}, region="eu")
    assert await api.async_login() == (None, "invalid_password")
