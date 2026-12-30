"""Tests for QuboClient REST operations and discovery."""

import asyncio
import json
import time
from unittest.mock import AsyncMock, patch

import aiohttp
import pytest

from qubopy.auth import QuboAuth
from qubopy.client import QuboClient
from qubopy.devices import QuboLock, QuboPlug
from qubopy.exceptions import QuboAuthError, QuboCommandError, QuboConnectionError
from qubopy.models import LiveStreamUrl
from tests.conftest import MockClientResponse


@pytest.mark.asyncio
async def test_get_all_shadows(sample_client):
    """Verify fetching bulk shadows."""
    bulk_data = [
        {
            "deviceId": "dev-001",
            "state": {"reported": {"state": "ON", "power": 1250.5}},
            "timestamp": 1690000000,
        },
        {
            "deviceId": "dev-002",
            "state": {"reported": {"state": "OFF"}},
            "timestamp": 1690000005,
        },
    ]

    mock_resp = MockClientResponse(200, json.dumps(bulk_data))
    with patch("aiohttp.ClientSession.request", return_value=mock_resp) as mock_req:
        shadows = await sample_client.get_all_shadows()
        assert len(shadows) == 2
        assert "dev-001" in shadows
        assert shadows["dev-001"].reported["state"] == "ON"
        assert shadows["dev-001"].reported["power"] == 1250.5
        assert mock_req.call_args[0][0] == "POST"
        expected_path = f"/unit-entity-management/api/v1/sp/{sample_client.sp_id}/devices/shadow"
        assert mock_req.call_args[0][1].endswith(expected_path)
        assert "/units/" not in mock_req.call_args[0][1]

    await sample_client.close()


@pytest.mark.asyncio
async def test_get_all_shadows_unit_uuid_deprecation(sample_client):
    """Verify that passing unit_uuid emits a DeprecationWarning."""
    mock_resp = MockClientResponse(200, json.dumps([]))
    with (
        patch("aiohttp.ClientSession.request", return_value=mock_resp),
        pytest.deprecated_call(match="The 'unit_uuid' parameter on get_all_shadows is unused"),
    ):
        await sample_client.get_all_shadows(unit_uuid="legacy-unit-123")
    await sample_client.close()


@pytest.mark.asyncio
async def test_get_all_devices_factory(sample_client):
    """Verify device factory correctly instantiates typed devices."""
    units_data = [{"unitUUID": "u1", "name": "Kitchen"}]
    devices_data = [
        {
            "deviceId": "plug-01",
            "name": "Kitchen Plug",
            "model": "HSP01",
            "type": "SmartPlug",
            "state": {"reported": {"state": "ON", "power": 85.0}},
        }
    ]

    def mock_request(method, url, **kwargs):
        if "/devices" in url:
            return MockClientResponse(200, json.dumps(devices_data))
        return MockClientResponse(200, json.dumps(units_data))

    with patch("aiohttp.ClientSession.request", side_effect=mock_request):
        devices = await sample_client.get_all_devices()
        assert len(devices) == 1
        device = devices[0]
        assert isinstance(device, QuboPlug)
        assert device.is_on is True
        assert device.power_watts == 85.0

    await sample_client.close()


@pytest.mark.asyncio
async def test_send_command(sample_client):
    """Verify command dispatching via PUT and plaintext SUCCESS parsing."""
    cmd_resp = {"status": "SUCCESS"}
    mock_resp = MockClientResponse(200, json.dumps(cmd_resp))

    with patch("aiohttp.ClientSession.request", return_value=mock_resp) as mock_req:
        res = await sample_client.send_command(
            unit_uuid="u1", entity_uuid="e1", device_uuid="d1", command={"state": "ON"}
        )
        assert res["status"] == "SUCCESS"
        assert mock_req.call_args[0][0] == "PUT"

    # Also verify plaintext "SUCCESS" response parsing
    mock_resp_raw = MockClientResponse(200, "SUCCESS")
    with patch("aiohttp.ClientSession.request", return_value=mock_resp_raw) as mock_req:
        res_raw = await sample_client.send_command(
            unit_uuid="u1", entity_uuid="e1", device_uuid="d1", command={"state": "OFF"}
        )
        assert res_raw["status"] == "SUCCESS"
        assert mock_req.call_args[0][0] == "PUT"

    with pytest.raises(ValueError, match="unit_uuid must be provided"):
        await sample_client.send_command("", "e1", "d1", {"state": "ON"})

    with pytest.raises(ValueError, match="entity_uuid must be provided"):
        await sample_client.send_command("u1", "", "d1", {"state": "ON"})

    with pytest.raises(ValueError, match="device_uuid must be provided"):
        await sample_client.send_command("u1", "e1", "", {"state": "ON"})

    await sample_client.close()


@pytest.mark.asyncio
async def test_update_shadow_attribute(sample_client):
    """Verify update_shadow_attribute dispatches PUT and validates parameters."""
    mock_resp = MockClientResponse(200, json.dumps({"status": "SUCCESS"}))
    with patch("aiohttp.ClientSession.request", return_value=mock_resp) as mock_req:
        res = await sample_client.update_shadow_attribute(
            unit_uuid="u1", entity_uuid="e1", device_uuid="d1", attributes={"brightness": 80}
        )
        assert res["status"] == "SUCCESS"
        assert mock_req.call_args[0][0] == "PUT"

    with pytest.raises(ValueError, match="unit_uuid must be provided"):
        await sample_client.update_shadow_attribute("", "e1", "d1", {"brightness": 80})

    with pytest.raises(ValueError, match="entity_uuid must be provided"):
        await sample_client.update_shadow_attribute("u1", "", "d1", {"brightness": 80})

    with pytest.raises(ValueError, match="device_uuid must be provided"):
        await sample_client.update_shadow_attribute("u1", "e1", "", {"brightness": 80})

    await sample_client.close()


@pytest.mark.asyncio
async def test_camera_rtsp_query(sample_client):
    """Verify camera RTSP query parser."""
    rtsp_resp = {
        "supported": True,
        "rtspUrl": "rtsp://192.168.1.50:554/live/ch0",
        "authRequired": True,
    }
    mock_resp = MockClientResponse(200, json.dumps(rtsp_resp))

    with patch("aiohttp.ClientSession.request", return_value=mock_resp):
        rtsp = await sample_client.get_camera_rtsp_support("u1", "cam-01")
        assert rtsp.is_supported is True
        assert rtsp.stream_url == "rtsp://192.168.1.50:554/live/ch0"
        assert rtsp.auth_required is True

    await sample_client.close()


@pytest.mark.asyncio
async def test_get_units_and_devices_hierarchy(sample_client):
    """Verify hierarchical discovery via units and unit devices."""
    units_payload = [{"unitUUID": "unit-home-1", "name": "My Home"}]
    devices_payload = [
        {
            "deviceUUID": "cam-100",
            "deviceName": "Front Door Cam",
            "deviceModel": "HCP01",
            "deviceType": "Camera",
            "unitUUID": "unit-home-1",
            "isOnline": True,
        }
    ]

    def mock_request(method, url, **kwargs):
        if "/units/unit-home-1/devices" in url:
            return MockClientResponse(200, json.dumps(devices_payload))
        if "/units" in url:
            return MockClientResponse(200, json.dumps(units_payload))
        return MockClientResponse(404, "{}")

    with patch("aiohttp.ClientSession.request", side_effect=mock_request):
        units = await sample_client.get_units()
        assert len(units) == 1
        assert units[0]["unitUUID"] == "unit-home-1"

        unit_devs = await sample_client.get_devices_for_unit("unit-home-1")
        assert len(unit_devs) == 1
        assert unit_devs[0]["deviceUUID"] == "cam-100"

        devices = await sample_client.get_all_devices()
        assert len(devices) == 1
        cam = devices[0]
        assert cam.device_id == "cam-100"
        assert cam.name == "Front Door Cam"
        assert cam.model == "HCP01"

    await sample_client.close()


@pytest.mark.asyncio
async def test_lock_gateway_auto_association(sample_client):
    """Verify sibling gateway device is auto-associated with a smart lock."""
    units_payload = [{"unitUUID": "unit-home-1", "name": "My Home"}]
    devices_payload = [
        {
            "deviceUUID": "cam-100",
            "deviceName": "Living Room Cam",
            "deviceModel": "HCP01",
            "deviceType": "Camera",
            "unitUUID": "unit-home-1",
        },
        {
            "deviceUUID": "lock-200",
            "deviceName": "Main Door Lock",
            "deviceModel": "HLM01",
            "deviceType": "SmartDoorLock",
            "unitUUID": "unit-home-1",
        },
    ]

    def mock_request(method, url, **kwargs):
        if "/devices" in url:
            return MockClientResponse(200, json.dumps(devices_payload))
        return MockClientResponse(200, json.dumps(units_payload))

    with patch("aiohttp.ClientSession.request", side_effect=mock_request):
        devices = await sample_client.get_all_devices()
        assert len(devices) == 2
        lock = next(d for d in devices if isinstance(d, QuboLock))
        assert lock.gateway_id == "cam-100"
        assert lock.is_gateway_accessible is True

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_401_real_refresh_retry():
    """Bug 1: Real QuboAuth with token expiring in 1 hour should actually refresh on 401."""
    auth = QuboAuth(base_url="https://srvcapp.platform.quboworld.com:443")
    # Active token expiring in 1 hour (3600 seconds)
    auth.set_tokens(
        access_token="initial-valid-token-for-1-hour",
        refresh_token="valid-refresh-token",
        user_uuid="user-1",
        expires_at=time.time() + 3600,
    )
    client = QuboClient(auth)

    refresh_called = False
    requests_handled = []

    def mock_post(url, *args, **kwargs):
        nonlocal refresh_called
        if "auth/refresh" in url:
            refresh_called = True
            return MockClientResponse(
                200,
                json.dumps(
                    {
                        "accessToken": "newly-refreshed-jwt-token",
                        "refreshToken": "new-refresh-token",
                    }
                ),
            )
        return MockClientResponse(404, "Not Found")

    def mock_request(method, url, *args, **kwargs):
        headers = kwargs.get("headers", {})
        token_sent = headers.get("Authorization", "")
        requests_handled.append(token_sent)
        if len(requests_handled) == 1:
            # First call returns 401
            return MockClientResponse(401, json.dumps({"error": "Revoked"}))
        # Retry call succeeds
        return MockClientResponse(200, json.dumps({"success": True}))

    with (
        patch("aiohttp.ClientSession.post", side_effect=mock_post),
        patch("aiohttp.ClientSession.request", side_effect=mock_request),
    ):
        res = await client.request("GET", "/test/data")
        assert res == {"success": True}
        assert refresh_called is True
        assert len(requests_handled) == 2
        assert requests_handled[0] == "Bearer initial-valid-token-for-1-hour"
        assert requests_handled[1] == "Bearer newly-refreshed-jwt-token"

    await client.close()


@pytest.mark.asyncio
async def test_client_concurrent_401_single_refresh():
    """Two simultaneous requests hitting 401 trigger exactly one refresh call."""
    auth = QuboAuth(base_url="https://srvcapp.platform.quboworld.com:443")
    auth.set_tokens(
        access_token="initial-token",
        refresh_token="valid-refresh-token",
        user_uuid="user-1",
        expires_at=time.time() + 3600,
    )
    client = QuboClient(auth)

    refresh_count = 0

    def mock_post(url, *args, **kwargs):
        nonlocal refresh_count
        if "auth/refresh" in url:
            refresh_count += 1
            return MockClientResponse(
                200,
                json.dumps(
                    {
                        "accessToken": "newly-refreshed-jwt-token",
                        "refreshToken": "new-refresh-token",
                    }
                ),
                delay=0.01,
            )
        return MockClientResponse(404, "Not Found")

    def mock_request(method, url, *args, **kwargs):
        headers = kwargs.get("headers", {})
        token_sent = headers.get("Authorization", "")
        if token_sent == "Bearer initial-token":
            return MockClientResponse(401, json.dumps({"error": "Revoked"}))
        return MockClientResponse(200, json.dumps({"status": "OK"}))

    with (
        patch("aiohttp.ClientSession.post", side_effect=mock_post),
        patch("aiohttp.ClientSession.request", side_effect=mock_request),
    ):
        results = await asyncio.gather(
            client.request("GET", "/test/res1"),
            client.request("GET", "/test/res2"),
        )
        assert results == [{"status": "OK"}, {"status": "OK"}]
        assert refresh_count == 1

    await client.close()


@pytest.mark.asyncio
async def test_client_retry_propagates_500_error(sample_client):
    """Bug 2: When retry returns 500, caller sees QuboCommandError, not QuboAuthError."""
    sample_client.auth.set_tokens(
        access_token="tok1",
        refresh_token="ref1",
        user_uuid="user-1",
    )

    call_count = 0

    def mock_handler(method, url, **kwargs):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return MockClientResponse(401, json.dumps({"error": "Unauthorized"}))
        return MockClientResponse(500, "Internal Server Error")

    with (
        patch.object(sample_client.auth, "refresh_session", new_callable=AsyncMock) as mock_refresh,
        patch("aiohttp.ClientSession.request", side_effect=mock_handler),
    ):
        mock_refresh.return_value = sample_client.auth.set_tokens(
            access_token="tok2",
            refresh_token="ref1",
            user_uuid="user-1",
        )
        with pytest.raises(QuboCommandError):
            await sample_client.request("GET", "/test/error")
        assert call_count == 2

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_url_validation_rejections(sample_client):
    """Bug 3: Reject lookalike hosts, userinfo forms, and allow valid paths."""
    # Lookalike suffix
    with pytest.raises(ValueError, match="Invalid request URL"):
        await sample_client.request(
            "GET", "https://srvcapp.platform.quboworld.com:443.evil.com/api"
        )

    # Userinfo form
    with pytest.raises(ValueError, match="Invalid request URL"):
        await sample_client.request(
            "GET", "https://srvcapp.platform.quboworld.com:443@evil.com/api"
        )

    # Relative path works normally
    mock_resp = MockClientResponse(200, json.dumps({"ok": True}))
    with patch("aiohttp.ClientSession.request", return_value=mock_resp):
        res = await sample_client.request("GET", "/valid/relative/path")
        assert res == {"ok": True}

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_get_all_shadows_reraises_auth_error(sample_client):
    """Verify that get_all_shadows does not mask 401 as an empty dict."""
    mock_resp = MockClientResponse(401, json.dumps({"error": "Unauthorized"}))
    with (
        patch("aiohttp.ClientSession.request", return_value=mock_resp),
        pytest.raises(QuboAuthError),
    ):
        await sample_client.get_all_shadows()

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_get_units_reraises_auth_error(sample_client):
    """Verify that get_units does not mask authentication failures as an empty list."""
    mock_resp = MockClientResponse(401, json.dumps({"error": "Unauthorized"}))
    with (
        patch("aiohttp.ClientSession.request", return_value=mock_resp),
        pytest.raises(QuboAuthError),
    ):
        await sample_client.get_units()

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_get_devices_for_unit_reraises_auth_error(sample_client):
    """Verify that get_devices_for_unit does not mask authentication failures as an empty list."""
    mock_resp = MockClientResponse(401, json.dumps({"error": "Unauthorized"}))
    with (
        patch("aiohttp.ClientSession.request", return_value=mock_resp),
        pytest.raises(QuboAuthError),
    ):
        await sample_client.get_devices_for_unit("unit-123")

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_get_units_reraises_api_error(sample_client):
    """Verify that get_units surfaces transient API errors instead of returning []."""
    mock_resp = MockClientResponse(
        404,
        json.dumps({"code": "ERR_UNKNOWN_001", "message": "Unable to process your request"}),
    )
    with (
        patch("aiohttp.ClientSession.request", return_value=mock_resp),
        pytest.raises(
            QuboCommandError,
            match=r"HTTP 404: ERR_UNKNOWN_001 - Unable to process your request",
        ),
    ):
        await sample_client.get_units()

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_get_units_reraises_connection_error(sample_client):
    """Verify that get_units surfaces network errors instead of returning []."""
    with (
        patch(
            "aiohttp.ClientSession.request",
            side_effect=aiohttp.ClientConnectionError("network down"),
        ),
        pytest.raises(QuboConnectionError, match="network down"),
    ):
        await sample_client.get_units()

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_get_devices_for_unit_reraises_api_error(sample_client):
    """Verify that get_devices_for_unit surfaces transient API errors instead of returning []."""
    mock_resp = MockClientResponse(
        503, json.dumps({"message": "Service temporarily unavailable"})
    )
    with (
        patch("aiohttp.ClientSession.request", return_value=mock_resp),
        pytest.raises(
            QuboCommandError,
            match=r"HTTP 503: Service temporarily unavailable",
        ),
    ):
        await sample_client.get_devices_for_unit("unit-123")

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_get_devices_for_unit_reraises_connection_error(sample_client):
    """Verify that get_devices_for_unit surfaces network errors instead of returning []."""
    with (
        patch(
            "aiohttp.ClientSession.request",
            side_effect=aiohttp.ClientConnectionError("reset by peer"),
        ),
        pytest.raises(QuboConnectionError, match="reset by peer"),
    ):
        await sample_client.get_devices_for_unit("unit-123")

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_get_units_and_devices_wrap_timeout_as_connection_error(sample_client):
    """Verify asyncio.TimeoutError (including empty message) wraps in QuboConnectionError."""
    err = asyncio.TimeoutError()
    with (
        patch("aiohttp.ClientSession.request", side_effect=err),
        pytest.raises(QuboConnectionError, match="TimeoutError") as exc_info,
    ):
        await sample_client.get_units()
    assert exc_info.value.__cause__ is err

    with (
        patch("aiohttp.ClientSession.request", side_effect=asyncio.TimeoutError("timed out")),
        pytest.raises(QuboConnectionError, match="timed out"),
    ):
        await sample_client.get_devices_for_unit("unit-123")

    await sample_client.close()


@pytest.mark.asyncio
async def test_get_all_devices_partial_unit_failure_keeps_healthy_units(sample_client, caplog):
    """Verify one failing unit does not discard devices from healthy units."""
    units_data = [{"unitUUID": "u-ok", "name": "Home"}, {"unitUUID": "u-bad", "name": "Old"}]
    devices_ok = [
        {"deviceId": "plug-01", "name": "Plug", "model": "HSP01", "type": "SmartPlug"}
    ]

    def mock_request(method, url, **kwargs):
        if "/u-ok/devices" in url:
            return MockClientResponse(200, json.dumps(devices_ok))
        if "/u-bad/devices" in url:
            return MockClientResponse(500, json.dumps({"message": "Internal error"}))
        return MockClientResponse(200, json.dumps(units_data))

    with (
        caplog.at_level("WARNING", logger="qubopy.client"),
        patch("aiohttp.ClientSession.request", side_effect=mock_request),
    ):
        devices = await sample_client.get_all_devices()

    assert [d.device_id for d in devices] == ["plug-01"]
    assert "Could not fetch devices for unit u-bad" in caplog.text
    await sample_client.close()


@pytest.mark.asyncio
async def test_get_all_devices_empty_unit_does_not_mask_failing_unit(sample_client):
    """Verify a healthy empty unit does not mask a failing active unit as []."""
    units_data = [{"unitUUID": "u-empty"}, {"unitUUID": "u-bad"}]

    def mock_request(method, url, **kwargs):
        if "/u-empty/devices" in url:
            return MockClientResponse(200, "[]")
        if "/u-bad/devices" in url:
            return MockClientResponse(503, json.dumps({"message": "Unavailable"}))
        return MockClientResponse(200, json.dumps(units_data))

    with (
        patch("aiohttp.ClientSession.request", side_effect=mock_request),
        pytest.raises(QuboCommandError, match=r"HTTP 503: Unavailable"),
    ):
        await sample_client.get_all_devices()

    await sample_client.close()


@pytest.mark.asyncio
async def test_get_all_devices_raises_on_auth_error_immediately(sample_client):
    """Verify QuboAuthError on one unit short-circuits without querying later units."""
    units_data = [{"unitUUID": "u-1"}, {"unitUUID": "u-2"}]
    called_urls: list[str] = []

    def mock_request(method, url, **kwargs):
        called_urls.append(url)
        if "/u-1/devices" in url:
            return MockClientResponse(401, json.dumps({"error": "Unauthorized"}))
        return MockClientResponse(200, json.dumps(units_data))

    with (
        patch("aiohttp.ClientSession.request", side_effect=mock_request),
        pytest.raises(QuboAuthError),
    ):
        await sample_client.get_all_devices()

    assert not any("/u-2/devices" in u for u in called_urls)
    await sample_client.close()


@pytest.mark.asyncio
async def test_get_all_devices_propagates_get_units_error(sample_client):
    """Verify get_all_devices propagates errors raised by get_units."""
    mock_resp = MockClientResponse(
        404,
        json.dumps({"code": "ERR_UNKNOWN_001", "message": "Unable to process your request"}),
    )
    with (
        patch("aiohttp.ClientSession.request", return_value=mock_resp),
        pytest.raises(
            QuboCommandError,
            match=r"HTTP 404: ERR_UNKNOWN_001 - Unable to process your request",
        ),
    ):
        await sample_client.get_all_devices()

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_get_device_shadow_v2(sample_client):
    """Verify get_device_shadow_v2 calls the v2 deviceshadow path with params."""
    mock_resp = MockClientResponse(
        200, json.dumps({"attributeValue": "unlocked", "timestamp": 123456789})
    )
    with patch("aiohttp.ClientSession.request", return_value=mock_resp) as mock_req:
        res = await sample_client.get_device_shadow_v2(
            "lock-123", service_name="lockControl", attribute_name="lockState"
        )
        assert res["attributeValue"] == "unlocked"
        mock_req.assert_called_once()
        call_url = mock_req.call_args[0][1]
        assert "/api/v2/sp/" in call_url
        assert "/devices/lock-123/deviceshadow" in call_url
        assert mock_req.call_args[1]["params"] == {
            "serviceName": "lockControl",
            "attributeName": "lockState",
        }

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_get_device_events(sample_client):
    """Verify get_device_events calls control-monitor event route."""
    mock_resp = MockClientResponse(200, json.dumps({"events": [{"id": "ev1"}]}))
    with patch("aiohttp.ClientSession.request", return_value=mock_resp) as mock_req:
        evs = await sample_client.get_device_events("unit-1", "cam-1", version="v1", limit=20)
        assert evs == [{"id": "ev1"}]
        assert "/control-monitor/api/v1/" in mock_req.call_args[0][1]
        assert "/device/cam-1/event" in mock_req.call_args[0][1]
        assert mock_req.call_args[1]["params"]["limit"] == 20

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_generate_lock_otp(sample_client):
    """Verify generate_lock_otp sends empty array by default and handles responses."""
    # 1. Default payload without validity_minutes sends [] matching Android app
    mock_array_resp = MockClientResponse(200, json.dumps([{"otp": "123456", "validTill": 1728000}]))
    with patch("aiohttp.ClientSession.request", return_value=mock_array_resp) as mock_req:
        res = await sample_client.generate_lock_otp("lock-123")
        assert res == {"raw": [{"otp": "123456", "validTill": 1728000}]}
        assert mock_req.call_args[0][0] == "POST"
        assert "/roi-manager/api/v1/sp/" in mock_req.call_args[0][1]
        assert "/device/lock-123/lock/pin/otp" in mock_req.call_args[0][1]
        assert mock_req.call_args[1]["json"] == []

    # 2. Experimental validity_minutes sends dict payload and parses dict response
    mock_dict_resp = MockClientResponse(200, json.dumps({"otp": "987654", "validTill": 1728000}))
    with patch("aiohttp.ClientSession.request", return_value=mock_dict_resp) as mock_req:
        res2 = await sample_client.generate_lock_otp("lock-123", validity_minutes=30)
        assert res2["otp"] == "987654"
        assert mock_req.call_args[0][0] == "POST"
        assert mock_req.call_args[1]["json"] == {"validity": 30}

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_revoke_lock_otp(sample_client):
    """Verify revoke_lock_otp calls roi-manager DELETE endpoint."""
    mock_resp = MockClientResponse(200, json.dumps({"status": "SUCCESS"}))
    with patch("aiohttp.ClientSession.request", return_value=mock_resp) as mock_req:
        res = await sample_client.revoke_lock_otp("lock-123", otp="987654")
        assert res["status"] == "SUCCESS"
        assert mock_req.call_args[0][0] == "DELETE"
        assert "/device/lock-123/lock/pin/otp" in mock_req.call_args[0][1]
        assert mock_req.call_args[1]["json"] == {"otp": "987654"}

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_get_plug_energy_history(sample_client):
    """Verify get_plug_energy_history routes period parameters to matching paths."""
    mock_resp = MockClientResponse(200, json.dumps({"data": [{"kwh": 1.5}]}))
    with patch("aiohttp.ClientSession.request", return_value=mock_resp) as mock_req:
        res = await sample_client.get_plug_energy_history("plug-123", period="day")
        assert res == {"data": [{"kwh": 1.5}]}
        assert "energyMeasurementDayEvents" in mock_req.call_args[0][1]

        await sample_client.get_plug_energy_history("plug-123", period="hour")
        assert "energyMeasurementHourEvents" in mock_req.call_args[0][1]

        await sample_client.get_plug_energy_history("plug-123", period="month")
        assert "energyMeasurementMonthEvents" in mock_req.call_args[0][1]

        await sample_client.get_plug_energy_history("plug-123", period="overall")
        assert "energyMeasurementOverallData" in mock_req.call_args[0][1]

    with pytest.raises(ValueError, match="Unsupported energy history period"):
        await sample_client.get_plug_energy_history("plug-123", period="invalid_period")

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_get_device_storage_and_purifier_insights(sample_client):
    """Verify device storage and purifier PM2.5 insights endpoints."""
    mock_resp_storage = MockClientResponse(
        200, json.dumps({"status": "mounted", "available": 1000000})
    )
    with patch("aiohttp.ClientSession.request", return_value=mock_resp_storage) as mock_req:
        storage = await sample_client.get_device_storage("unit-1", "cam-1")
        assert storage["status"] == "mounted"
        assert "/control-monitor/api/v1/" in mock_req.call_args[0][1]
        assert "/storage" in mock_req.call_args[0][1]

    mock_resp_pm25 = MockClientResponse(200, json.dumps({"avgPM25": 42}))
    with patch("aiohttp.ClientSession.request", return_value=mock_resp_pm25) as mock_req:
        insights = await sample_client.get_purifier_pm25_insights("unit-1", "pur-1")
        assert insights["avgPM25"] == 42
        assert "/airpurifier/pm25/dayInsight" in mock_req.call_args[0][1]

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_initiate_p2p_call(sample_client):
    """Verify initiate_p2p_call generates AES keys and dispatches p2pCall payload."""
    mock_resp = MockClientResponse(200, json.dumps({"status": "SUCCESS"}))
    with patch("aiohttp.ClientSession.request", return_value=mock_resp) as mock_req:
        res = await sample_client.initiate_p2p_call(
            unit_uuid="unit-1",
            device_uuid="cam-1",
            local_ip="192.168.1.50",
            local_port=49700,
            quality="high",
        )
        assert res["response"] == {"status": "SUCCESS"}
        assert len(res["aes_key"]) == 16
        assert len(res["aes_iv"]) == 16
        assert len(res["aes_key_hex"]) == 32
        assert len(res["aes_iv_hex"]) == 32
        assert res["local_ip"] == "192.168.1.50"
        assert res["local_port"] == 49700
        assert res["quality"] == "high"

        # Check request url and json payload
        mock_req.assert_called_once()
        method, url = mock_req.call_args[0][:2]
        assert method == "POST"
        assert "/stream-manager/api/v2/sp/" in url
        assert "/unit/unit-1/device/cam-1/p2pCall" in url

        payload = mock_req.call_args[1]["json"]
        assert payload["aesKey"] == res["aes_key_hex"]
        assert payload["aesIV"] == res["aes_iv_hex"]
        assert "192.168.1.50:49700" in payload["offerData"]
        assert payload["protocols"] == "udp"
        assert payload["mobileUUID"] == (
            sample_client.auth.tokens.user_uuid if sample_client.auth.tokens else ""
        )
        assert payload["srcDeviceId"] == sample_client.auth.device_id

    # Test explicit mobile_uuid and src_device_id overrides
    with patch("aiohttp.ClientSession.request", return_value=mock_resp) as mock_req:
        await sample_client.initiate_p2p_call(
            unit_uuid="unit-1",
            device_uuid="cam-1",
            local_ip="192.168.1.50",
            mobile_uuid="PHONE_OVERRIDE_UUID",
            src_device_id="SRC_DEVICE_OVERRIDE",
        )
        payload = mock_req.call_args[1]["json"]
        assert payload["mobileUUID"] == "PHONE_OVERRIDE_UUID"
        assert payload["srcDeviceId"] == "SRC_DEVICE_OVERRIDE"

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_get_ooi_and_lock_events(sample_client):
    """Verify get_ooi_events and get_lock_events call control-monitor endpoints."""
    mock_resp_ooi = MockClientResponse(
        200, json.dumps({"events": [{"id": "ooi-1", "type": "person"}]})
    )
    with patch("aiohttp.ClientSession.request", return_value=mock_resp_ooi) as mock_req:
        res = await sample_client.get_ooi_events(unit_uuid="unit-1", limit=10)
        assert res == [{"id": "ooi-1", "type": "person"}]
        assert "/control-monitor/api/v1/sp/" in mock_req.call_args[0][1]
        assert "/unit/unit-1/ooi-events" in mock_req.call_args[0][1]
        assert mock_req.call_args[1]["params"]["limit"] == 10

    mock_resp_lock = MockClientResponse(
        200, json.dumps([{"id": "le-1", "action": "manual_unlock"}])
    )
    with patch("aiohttp.ClientSession.request", return_value=mock_resp_lock) as mock_req:
        res_lock = await sample_client.get_lock_events(device_uuid="lock-1")
        assert res_lock == [{"id": "le-1", "action": "manual_unlock"}]
        assert "/control-monitor/api/v1/sp/" in mock_req.call_args[0][1]
        assert "/device/lock-1/event" in mock_req.call_args[0][1]
        assert mock_req.call_args[1]["params"] is None

    await sample_client.close()


@pytest.mark.asyncio
async def test_client_live_stream_start_and_stop(sample_client):
    """Verify get_live_stream_url mints LiveStreamUrl and stop_live_stream sends DELETE."""
    mock_start_resp = MockClientResponse(
        200,
        json.dumps(
            {
                "streamURL": "rtsps://wowza.quboworld.com:443/live/cam-1",
                "appSessionId": "sess-live-987",
                "instanceId": "inst-555",
            }
        ),
    )
    with patch("aiohttp.ClientSession.request", return_value=mock_start_resp) as mock_req:
        url = await sample_client.get_live_stream_url(
            unit_uuid="u-1",
            device_uuid="cam-1",
            device_type="ptzeCamera",
            quality="high",
            user_app_id="app-1",
        )
        assert isinstance(url, str)
        assert isinstance(url, LiveStreamUrl)
        assert url == "rtsps://wowza.quboworld.com:443/live/cam-1"
        assert url.app_session_id == "sess-live-987"
        assert url.instance_id == "inst-555"

        method, req_url = mock_req.call_args[0][:2]
        assert method == "POST"
        assert "/stream-manager/api/v1/sp/" in req_url
        assert "/stream/unit/u-1/device/cam-1" in req_url
        assert mock_req.call_args[1]["json"] == {"userAppID": "app-1"}
        assert mock_req.call_args[1]["params"]["type"] == "high"

    # Test successful stream teardown (DELETE v2)
    mock_stop_resp = MockClientResponse(200, json.dumps({"status": "SUCCESS"}))
    with patch("aiohttp.ClientSession.request", return_value=mock_stop_resp) as mock_req:
        res = await sample_client.stop_live_stream(
            unit_uuid="u-1",
            device_uuid="cam-1",
            app_session_id="sess-live-987",
            quality="low",
            user_app_id="app-1",
        )
        assert res is True
        method, req_url = mock_req.call_args[0][:2]
        assert method == "DELETE"
        assert "/stream-manager/api/v2/sp/" in req_url
        assert "/stream/unit/u-1/device/cam-1" in req_url
        assert mock_req.call_args[1]["params"] == {
            "appSessionId": "sess-live-987",
            "type": "low",
            "userAppID": "app-1",
        }

    # Test teardown failure is caught gracefully (best-effort)
    mock_fail_resp = MockClientResponse(500, "Server Error")
    with patch("aiohttp.ClientSession.request", return_value=mock_fail_resp):
        res_fail = await sample_client.stop_live_stream(
            unit_uuid="u-1",
            device_uuid="cam-1",
            app_session_id="sess-live-987",
        )
        assert res_fail is False

    await sample_client.close()


@pytest.mark.asyncio
async def test_get_vms_doorbell_events(sample_client):
    """Verify get_vms_doorbell_events constructs query params with defaults and custom options."""
    events_payload = [
        {
            "transactionUUID": "tx-123",
            "createdTimestamp": 1700000000000,
            "closedTimestamp": 1700000010000,
            "callStatus": "answered",
            "isRecorded": True,
            "snapshot": "https://vms.quboworld.com/snap1.jpg",
        }
    ]
    mock_resp = MockClientResponse(200, json.dumps(events_payload))

    # Test default query parameters
    with patch("aiohttp.ClientSession.request", return_value=mock_resp) as mock_req:
        now_ms = int(time.time() * 1000)
        events = await sample_client.get_vms_doorbell_events(unit_uuid="u-1", device_uuid="cam-1")
        assert len(events) == 1
        assert events[0]["transactionUUID"] == "tx-123"

        method, req_url = mock_req.call_args[0][:2]
        assert method == "GET"
        assert req_url.endswith(f"/vms/api/v1/sp/{sample_client.sp_id}/units/u-1/devices/cam-1")
        params = mock_req.call_args[1]["params"]
        assert params["recordNumber"] == "10"
        assert "fromTimestamp" not in params
        assert abs(int(params["toTimestamp"]) - now_ms) < 5000

    # Test custom query parameters
    with patch("aiohttp.ClientSession.request", return_value=mock_resp) as mock_req:
        await sample_client.get_vms_doorbell_events(
            unit_uuid="u-1",
            device_uuid="cam-1",
            from_timestamp=1700000000000,
            to_timestamp=1700050000000,
            record_number=25,
        )
        params = mock_req.call_args[1]["params"]
        assert params == {
            "toTimestamp": "1700050000000",
            "recordNumber": "25",
            "fromTimestamp": "1700000000000",
        }

    # Test validation
    with pytest.raises(ValueError, match="unit_uuid must be provided"):
        await sample_client.get_vms_doorbell_events("", "cam-1")
    with pytest.raises(ValueError, match="device_uuid must be provided"):
        await sample_client.get_vms_doorbell_events("u-1", "")

    await sample_client.close()


@pytest.mark.asyncio
async def test_request_surfaces_structured_api_error_detail(sample_client):
    """Verify HTTP 400+ responses surface backend error code and message in QuboCommandError."""
    err_payload = json.dumps({"code": "ERR_STM_003", "message": "Stream session rejected"})
    mock_resp = MockClientResponse(400, err_payload)

    with (
        patch("aiohttp.ClientSession.request", return_value=mock_resp),
        pytest.raises(
            QuboCommandError,
            match=r"HTTP 400: ERR_STM_003 - Stream session rejected",
        ),
    ):
        await sample_client.get_live_stream_url("u-1", "cam-1")

    await sample_client.close()


@pytest.mark.asyncio
async def test_stop_live_stream_err_stm_005_debug_note(sample_client, caplog):
    """Verify stop_live_stream logs an expected-after-EOF note on ERR_STM_005."""
    err_payload = json.dumps({"code": "ERR_STM_005", "message": ["User App Stream doesn't exist"]})
    mock_resp = MockClientResponse(400, err_payload)

    with (
        caplog.at_level("DEBUG", logger="qubopy.client"),
        patch("aiohttp.ClientSession.request", return_value=mock_resp),
    ):
        res = await sample_client.stop_live_stream("u-1", "cam-1", app_session_id="sess-1")

    assert res is False
    assert "expected after EOF; safe to ignore" in caplog.text
    await sample_client.close()


@pytest.mark.asyncio
async def test_live_stream_default_per_camera_user_app_id(sample_client):
    """Verify get_live_stream_url and stop_live_stream scope default userAppID per camera."""
    mock_start = MockClientResponse(
        200,
        json.dumps({"streamURL": "rtsps://wowza.quboworld.com/live/cam-1", "appSessionId": "s-1"}),
    )
    mock_stop = MockClientResponse(200, json.dumps({"status": "SUCCESS"}))
    expected_app_id = f"{sample_client.auth.device_id}_cam-1"

    with patch("aiohttp.ClientSession.request", return_value=mock_start) as mock_req:
        await sample_client.get_live_stream_url(unit_uuid="u-1", device_uuid="cam-1")
        assert mock_req.call_args[1]["json"] == {"userAppID": expected_app_id}

    with patch("aiohttp.ClientSession.request", return_value=mock_stop) as mock_req:
        await sample_client.stop_live_stream(
            unit_uuid="u-1", device_uuid="cam-1", app_session_id="s-1"
        )
        assert mock_req.call_args[1]["params"]["userAppID"] == expected_app_id

    await sample_client.close()
