"""Tests for qubopy CLI and security protections."""

import argparse
import asyncio
import base64
import json
import logging
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from qubopy.auth import QuboAuth
from qubopy.cli import _cmd_tokens, _cmd_verify_otp, _secure_write_text
from qubopy.models import BleLockCredentials, RtspStreamInfo, TokenPayload


@pytest.mark.asyncio
async def test_verify_otp_without_pending_file_no_unbound_error(tmp_path):
    """Bug 1: verify-otp should not crash with UnboundLocalError when pending file is absent."""
    non_existent = tmp_path / "does_not_exist.json"
    args = argparse.Namespace(
        phone="9876543210",
        isd="+91",
        session_uuid="sess-uuid-1234",
        otp="123456",
        device_name="TestDevice",
        profile_index=0,
        account_uuid=None,
    )

    with (
        patch("qubopy.cli.SESSION_TEMP_FILE", non_existent),
        patch("qubopy.cli.QuboAuth") as mock_auth_cls,
    ):
        mock_auth = mock_auth_cls.return_value
        mock_auth.get_phone_otp_profiles = AsyncMock(return_value=[{"name": "User", "uuid": "u-1"}])
        mock_auth.find_profile_index = QuboAuth.find_profile_index
        mock_auth.select_profile.return_value = TokenPayload(
            accessToken="tok",
            refreshToken=None,
            uuid="u-1",
        )
        mock_auth.close = AsyncMock()

        with patch("qubopy.cli._save_session"):
            code = await _cmd_verify_otp(args)
            assert code == 0


@pytest.mark.asyncio
async def test_cmd_login_phone_single_verify_call(monkeypatch):
    """Ensure interactive phone login verifies OTP exactly once across multiple profiles."""
    from qubopy.cli import _cmd_login_phone

    args = argparse.Namespace(
        phone="9876543210",
        isd="+91",
        device_name="TestDevice",
    )
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    inputs = iter(["123456", "1"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    with patch("qubopy.cli.QuboAuth") as mock_auth_cls:
        mock_auth = mock_auth_cls.return_value
        mock_auth.request_phone_otp = AsyncMock(return_value={"uuid": "sess-123"})
        mock_auth.get_phone_otp_profiles = AsyncMock(
            return_value=[
                {"name": "Profile0", "uuid": "u-0", "email": "p0@test.com"},
                {"name": "Profile1", "uuid": "u-1", "email": "p1@test.com"},
            ]
        )
        mock_auth.find_profile_index = QuboAuth.find_profile_index
        mock_auth.select_profile.return_value = TokenPayload(
            accessToken="tok-1",
            refreshToken=None,
            uuid="u-1",
        )
        mock_auth.close = AsyncMock()

        with patch("qubopy.cli._save_session") as mock_save:
            code = await _cmd_login_phone(args)
            assert code == 0
            mock_auth.get_phone_otp_profiles.assert_awaited_once()
            mock_auth.select_profile.assert_called_once()
            assert mock_auth.select_profile.call_args[1]["profile_index"] == 1
            mock_save.assert_called_once_with(
                {
                    "accessToken": "tok-1",
                    "refreshToken": None,
                    "uuid": "u-1",
                    "email": "p1@test.com",
                }
            )


@pytest.mark.asyncio
async def test_cmd_login_phone_finalizes_refresh_token(monkeypatch):
    """Verify phone login auto-finalizes session to obtain and save refresh token."""
    from qubopy.cli import _cmd_login_phone

    args = argparse.Namespace(
        phone="9876543210",
        isd="+91",
        device_name="TestDevice",
    )
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    inputs = iter(["123456", "0"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    with patch("qubopy.cli.QuboAuth") as mock_auth_cls:
        mock_auth = mock_auth_cls.return_value
        mock_auth.request_phone_otp = AsyncMock(return_value={"uuid": "sess-123"})
        mock_auth.get_phone_otp_profiles = AsyncMock(
            return_value=[
                {"name": "Profile0", "uuid": "u-0", "email": "p0@test.com"},
            ]
        )
        mock_auth.find_profile_index = QuboAuth.find_profile_index
        mock_auth.select_profile.return_value = TokenPayload(
            accessToken="temp-token",
            refreshToken=None,
            uuid="u-0",
        )
        mock_auth.finalize_phone_login = AsyncMock(
            return_value=TokenPayload(
                accessToken="permanent-token",
                refreshToken="long-lived-refresh-token",
                uuid="u-0",
            )
        )
        mock_auth.close = AsyncMock()

        with patch("qubopy.cli._save_session") as mock_save:
            code = await _cmd_login_phone(args)
            assert code == 0
            mock_auth.finalize_phone_login.assert_awaited_once()
            mock_save.assert_called_once_with(
                {
                    "accessToken": "permanent-token",
                    "refreshToken": "long-lived-refresh-token",
                    "uuid": "u-0",
                    "email": "p0@test.com",
                }
            )


@pytest.mark.asyncio
async def test_cmd_login_phone_finalizes_without_email(monkeypatch):
    """Verify phone login auto-finalizes even when profile has no email."""
    from qubopy.cli import _cmd_login_phone

    args = argparse.Namespace(
        phone="9876543210",
        isd="+91",
        device_name="TestDevice",
    )
    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    inputs = iter(["123456", "0"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(inputs))

    with patch("qubopy.cli.QuboAuth") as mock_auth_cls:
        mock_auth = mock_auth_cls.return_value
        mock_auth.request_phone_otp = AsyncMock(return_value={"uuid": "sess-123"})
        mock_auth.get_phone_otp_profiles = AsyncMock(
            return_value=[
                {"name": "ProfileNoEmail", "uuid": "u-1", "phone": "+919876543210"},
            ]
        )
        mock_auth.find_profile_index = QuboAuth.find_profile_index
        mock_auth.select_profile.return_value = TokenPayload(
            accessToken="temp-token",
            refreshToken=None,
            uuid="u-1",
        )
        mock_auth.finalize_phone_login = AsyncMock(
            return_value=TokenPayload(
                accessToken="permanent-token",
                refreshToken="long-lived-refresh-token",
                uuid="u-1",
            )
        )
        mock_auth.close = AsyncMock()

        with patch("qubopy.cli._save_session") as mock_save:
            code = await _cmd_login_phone(args)
            assert code == 0
            mock_auth.finalize_phone_login.assert_awaited_once()
            mock_save.assert_called_once_with(
                {
                    "accessToken": "permanent-token",
                    "refreshToken": "long-lived-refresh-token",
                    "uuid": "u-1",
                }
            )


def test_models_repr_conceals_secrets():
    """Verify that credentials and secret keys are hidden from model repr."""
    tokens = TokenPayload(
        accessToken="secret_access_jwt_token",
        refreshToken="secret_refresh_token",
        uuid="user-123",
    )
    assert "secret_access_jwt_token" not in repr(tokens)
    assert "secret_refresh_token" not in repr(tokens)
    assert "user-123" in repr(tokens)

    ble = BleLockCredentials(
        device_uuid="lock-uuid",
        device_name="Main Door Lock",
        mac_address="AA:BB:CC:DD:EE:FF",
        auth_key="super_secret_auth_key",
        offline_key="super_secret_offline_key",
        admin_pass="master_passcode_9999",
    )
    assert "super_secret_auth_key" not in repr(ble)
    assert "super_secret_offline_key" not in repr(ble)
    assert "master_passcode_9999" not in repr(ble)
    assert "Main Door Lock" in repr(ble)

    stream = RtspStreamInfo(
        device_uuid="cam-uuid",
        is_supported=True,
        stream_url="rtsp://10.0.0.1/live",
        auth_required=True,
        username="admin",
        password="camera_secret_password",
    )
    assert "camera_secret_password" not in repr(stream)
    assert "admin" in repr(stream)


def test_secure_write_text(tmp_path):
    """Verify _secure_write_text successfully writes content."""
    target_file = tmp_path / "secure_session.json"
    _secure_write_text(target_file, '{"test": true}')
    assert target_file.read_text(encoding="utf-8") == '{"test": true}'


def test_cmd_tokens_no_session(tmp_path, capsys):
    """Verify _cmd_tokens returns error code 1 when no session file exists."""
    non_existent = tmp_path / "absent_session.json"
    args = argparse.Namespace(json=False, show_secrets=False)
    with patch("qubopy.cli.TOKEN_FILE", non_existent):
        ret = _cmd_tokens(args)
        assert ret == 1
        captured = capsys.readouterr()
        assert "No active session found" in captured.err


def test_cmd_tokens_active_session(tmp_path, capsys):
    """Verify _cmd_tokens prints masked active session info and expiration."""
    session_file = tmp_path / "valid_session.json"
    future_exp = int(time.time() + 1800)
    payload_b64 = (
        base64.urlsafe_b64encode(json.dumps({"exp": future_exp, "user": "u-456"}).encode())
        .decode()
        .rstrip("=")
    )
    fake_jwt = f"header.{payload_b64}.signature"
    session_data = {
        "accessToken": fake_jwt,
        "refreshToken": "ref-tok-long-secret-key-12345",
        "uuid": "u-456",
    }
    session_file.write_text(json.dumps(session_data), encoding="utf-8")

    args = argparse.Namespace(json=False, show_secrets=False)
    with patch("qubopy.cli.TOKEN_FILE", session_file):
        ret = _cmd_tokens(args)
        assert ret == 0
        captured = capsys.readouterr()
        assert "User UUID     : u-456" in captured.out
        assert "Active" in captured.out
        assert "Email (Continuous / Refreshable)" in captured.out
        assert "header." in captured.out
        assert "ref-tok-long-secret-key-12345" not in captured.out


def test_cmd_tokens_show_secrets(tmp_path, capsys):
    """Verify _cmd_tokens with --show-secrets prints full unmasked tokens."""
    session_file = tmp_path / "valid_session.json"
    session_data = {
        "accessToken": "header.payload.unmasked_secret_signature",
        "refreshToken": "unmasked_secret_refresh_token",
        "uuid": "u-456",
    }
    session_file.write_text(json.dumps(session_data), encoding="utf-8")

    args = argparse.Namespace(json=False, show_secrets=True)
    with patch("qubopy.cli.TOKEN_FILE", session_file):
        ret = _cmd_tokens(args)
        assert ret == 0
        captured = capsys.readouterr()
        assert "unmasked_secret_signature" in captured.out
        assert "unmasked_secret_refresh_token" in captured.out


def test_cmd_tokens_json_masks_tokens_by_default(tmp_path, capsys):
    """Verify --json masks tokens unless --show-secrets is passed."""
    session_file = tmp_path / "valid_session.json"
    session_data = {
        "accessToken": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ1c2VyIjoidS0xIn0.sig1234567890",
        "refreshToken": "secret_refresh_token_abcdef123456",
        "uuid": "u-1",
        "email": "user@test.com",
    }
    session_file.write_text(json.dumps(session_data), encoding="utf-8")

    # 1. Without --show-secrets (masked)
    args_masked = argparse.Namespace(json=True, show_secrets=False)
    with patch("qubopy.cli.TOKEN_FILE", session_file):
        ret = _cmd_tokens(args_masked)
        assert ret == 0
        parsed = json.loads(capsys.readouterr().out)
        assert "..." in parsed["accessToken"]
        assert "1234567890" in parsed["accessToken"]
        assert parsed["accessToken"] != session_data["accessToken"]
        assert "..." in parsed["refreshToken"]
        assert parsed["refreshToken"] != session_data["refreshToken"]
        assert parsed["email"] == "user@test.com"

    # 2. With --show-secrets (unmasked)
    args_unmasked = argparse.Namespace(json=True, show_secrets=True)
    with patch("qubopy.cli.TOKEN_FILE", session_file):
        ret = _cmd_tokens(args_unmasked)
        assert ret == 0
        parsed = json.loads(capsys.readouterr().out)
        assert parsed["accessToken"] == session_data["accessToken"]
        assert parsed["refreshToken"] == session_data["refreshToken"]


@pytest.mark.asyncio
async def test_cmd_verify_otp_account_uuid_saves_correct_email(tmp_path):
    """Verify selecting profile by account_uuid saves the matching profile's email."""
    session_file = tmp_path / "test_session.json"
    args = argparse.Namespace(
        phone="9876543210",
        isd="+91",
        session_uuid="sess-uuid-1234",
        otp="123456",
        device_name="TestDevice",
        profile_index=None,
        account_uuid="u-1",
    )

    profiles = [
        {"name": "User0", "uuid": "u-0", "email": "zero@test.com", "accessToken": "tok-0"},
        {"name": "User1", "uuid": "u-1", "email": "one@test.com", "accessToken": "tok-1"},
    ]

    with (
        patch("qubopy.cli.TOKEN_FILE", session_file),
        patch("qubopy.cli.SESSION_TEMP_FILE", tmp_path / "no_pending.json"),
        patch("qubopy.cli.QuboAuth") as mock_auth_cls,
    ):
        mock_auth = mock_auth_cls.return_value
        mock_auth.get_phone_otp_profiles = AsyncMock(return_value=profiles)
        mock_auth.find_profile_index = QuboAuth.find_profile_index
        mock_auth.select_profile = QuboAuth().select_profile
        mock_auth.close = AsyncMock()

        code = await _cmd_verify_otp(args)
        assert code == 0
        saved = json.loads(session_file.read_text(encoding="utf-8"))
        assert saved["uuid"] == "u-1"
        assert saved["email"] == "one@test.com"


@pytest.mark.asyncio
async def test_cmd_verify_otp_profile_index_saves_correct_email(tmp_path):
    """Verify selecting profile by profile_index saves the matching profile's email."""
    session_file = tmp_path / "test_session.json"
    args = argparse.Namespace(
        phone="9876543210",
        isd="+91",
        session_uuid="sess-uuid-1234",
        otp="123456",
        device_name="TestDevice",
        profile_index=1,
        account_uuid=None,
    )

    profiles = [
        {"name": "User0", "uuid": "u-0", "email": "zero@test.com", "accessToken": "tok-0"},
        {"name": "User1", "uuid": "u-1", "email": "one@test.com", "accessToken": "tok-1"},
    ]

    with (
        patch("qubopy.cli.TOKEN_FILE", session_file),
        patch("qubopy.cli.SESSION_TEMP_FILE", tmp_path / "no_pending.json"),
        patch("qubopy.cli.QuboAuth") as mock_auth_cls,
    ):
        mock_auth = mock_auth_cls.return_value
        mock_auth.get_phone_otp_profiles = AsyncMock(return_value=profiles)
        mock_auth.find_profile_index = QuboAuth.find_profile_index
        mock_auth.select_profile = QuboAuth().select_profile
        mock_auth.close = AsyncMock()

        code = await _cmd_verify_otp(args)
        assert code == 0
        saved = json.loads(session_file.read_text(encoding="utf-8"))
        assert saved["uuid"] == "u-1"
        assert saved["email"] == "one@test.com"


def test_cli_debug_flag_configures_logging():
    """Verify that passing -v/--debug configures logging.basicConfig at DEBUG level."""
    from qubopy.cli import main

    for flag in ("--debug", "-v", "--verbose"):
        with (
            patch("sys.argv", ["qubopy", flag, "tokens"]),
            patch("qubopy.cli._cmd_tokens", return_value=0),
            patch("logging.basicConfig") as mock_basic_config,
            pytest.raises(SystemExit) as exc_info,
        ):
            main()
        assert exc_info.value.code == 0
        mock_basic_config.assert_called_once()
        assert mock_basic_config.call_args[1]["level"] == logging.DEBUG


@pytest.mark.asyncio
async def test_cmd_stream_instructions(capsys):
    """Verify stream command resolves camera, uses user_app_id, and prints playback instructions."""
    from qubopy.cli import _cmd_stream
    from qubopy.devices import QuboCamera
    from qubopy.models import DeviceModelInfo, DeviceShadow

    mock_client = AsyncMock()
    mock_client.auth.device_id = "test-auth-device-id"

    cam_info = DeviceModelInfo(
        deviceUUID="cam-01",
        unitUUID="u-01",
        entityUUID="e-01",
        deviceType="ptzeCamera",
        name="Living Room Cam",
    )
    cam = QuboCamera(cam_info, mock_client, DeviceShadow())
    cam.start_stream = AsyncMock(return_value="rtsps://wowza.qubo.com/live/cam-01")

    mock_mobile = MagicMock()
    mock_mobile.device_id = "mob-01"
    mock_mobile.name = "Mobile App - my-phone-id"

    mock_client.get_all_devices = AsyncMock(return_value=[mock_mobile, cam])

    args = argparse.Namespace(device_id="cam-01", quality="high", user_app_id=None)

    with patch("qubopy.cli._get_authenticated_client", AsyncMock(return_value=mock_client)):
        code = await _cmd_stream(args)

    assert code == 0
    cam.start_stream.assert_called_once_with(quality="high", user_app_id="my-phone-id_cam-01")
    captured = capsys.readouterr().out
    assert "Live RTSPS Stream URL:" in captured
    assert "rtsps://wowza.qubo.com/live/cam-01" in captured
    assert "vlc --rtsp-tcp" in captured
    assert "ffplay -rtsp_transport tcp" in captured
    assert "Web Browsers: Browsers do not support RTSP/RTSPS directly" in captured


@pytest.mark.asyncio
async def test_cmd_stream_prefers_same_unit_user_app_id():
    """Verify stream command prefers the Mobile App device in the target camera's unit."""
    from qubopy.cli import _cmd_stream
    from qubopy.devices import QuboCamera
    from qubopy.models import DeviceModelInfo, DeviceShadow

    mock_client = AsyncMock()
    mock_client.auth.device_id = "test-auth-device-id"

    cam_info = DeviceModelInfo(
        deviceUUID="cam-02",
        unitUUID="u-02",
        entityUUID="e-02",
        deviceType="ptzeCamera",
        name="Remote Cam",
    )
    cam = QuboCamera(cam_info, mock_client, DeviceShadow())
    cam.start_stream = AsyncMock(return_value="rtsps://wowza.qubo.com/live/cam-02")

    mob_unit1 = MagicMock()
    mob_unit1.device_id = "mob-01"
    mob_unit1.unit_id = "u-01"
    mob_unit1.name = "Mobile App - unit1-phone-id"

    mob_unit2 = MagicMock()
    mob_unit2.device_id = "mob-02"
    mob_unit2.unit_id = "u-02"
    mob_unit2.name = "MobileApp_unit2-phone-id"

    mock_client.get_all_devices = AsyncMock(return_value=[mob_unit1, mob_unit2, cam])

    args = argparse.Namespace(device_id="cam-02", quality="high", user_app_id=None)

    with patch("qubopy.cli._get_authenticated_client", AsyncMock(return_value=mock_client)):
        code = await _cmd_stream(args)

    assert code == 0
    cam.start_stream.assert_called_once_with(quality="high", user_app_id="unit2-phone-id_cam-02")


def test_find_mobile_app_id_fallback_to_other_unit():
    """Verify _find_mobile_app_id falls back to another unit when target unit has none."""
    from qubopy.cli import _find_mobile_app_id

    mob_unit1 = MagicMock()
    mob_unit1.unit_id = "u-01"
    mob_unit1.name = "Mobile App - unit1-phone-id"

    assert _find_mobile_app_id([mob_unit1], unit_id="u-02") == "unit1-phone-id"


def _make_mock_proc(
    stdout_items: list[object],
    stderr_bytes: bytes = b"",
    returncode: int = 0,
) -> MagicMock:
    """Create a mock subprocess with async stdout/stderr StreamReaders."""
    proc = MagicMock()
    proc.returncode = returncode
    proc.wait = AsyncMock(return_value=returncode)
    proc.terminate = MagicMock()
    proc.kill = MagicMock()

    async def _read_stdout(_n: int = 65536) -> bytes:
        item = stdout_items.pop(0) if stdout_items else b""
        if isinstance(item, BaseException):
            raise item
        return item  # type: ignore[return-value]

    proc.stdout = MagicMock()
    proc.stdout.read = AsyncMock(side_effect=_read_stdout)

    stderr_chunks = [stderr_bytes, b""] if stderr_bytes else [b""]
    proc.stderr = MagicMock()
    proc.stderr.read = AsyncMock(side_effect=stderr_chunks)
    return proc


@pytest.mark.asyncio
async def test_stream_pipe_loop_remints_and_stops_on_broken_pipe():
    """Verify _stream_pipe_loop re-mints on EOF and exits cleanly on broken stdout pipe."""
    from qubopy.cli import _stream_pipe_loop

    target = MagicMock()
    target.name = "Remote Cam"
    target.device_id = "cam-01"
    target.start_stream = AsyncMock(side_effect=["rtsps://url-1", "rtsps://url-2"])
    target.stop_stream = AsyncMock(return_value=True)

    proc1 = _make_mock_proc([b"ts-packet-1", b""], returncode=0)
    proc2 = _make_mock_proc([b"ts-packet-2", b""], stderr_bytes=b"Broken pipe", returncode=1)

    with (
        patch("qubopy.cli.asyncio.create_subprocess_exec", AsyncMock(side_effect=[proc1, proc2])),
        patch("qubopy.cli._write_stdout_bytes"),
        patch("qubopy.cli.asyncio.sleep", AsyncMock()),
    ):
        rc = await _stream_pipe_loop(
            target=target,
            quality="high",
            user_app_id="mob-1",
            ffmpeg_bin="ffmpeg",
            output_format="mpegts",
        )

    assert rc == 0
    assert target.start_stream.await_count == 2
    assert target.stop_stream.await_count == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("force_hevc", [False, True])
async def test_stream_pipe_loop_force_hevc_args(force_hevc):
    """Verify force_hevc relabels the input video as HEVC and copies initial non-keyframes."""
    from qubopy.cli import _stream_pipe_loop

    target = MagicMock()
    target.name = "Remote Cam"
    target.device_id = "cam-01"
    target.start_stream = AsyncMock(return_value="rtsps://url-1")
    target.stop_stream = AsyncMock(return_value=True)

    proc = _make_mock_proc([b"ts-packet-1", b""], stderr_bytes=b"Broken pipe", returncode=1)
    exec_mock = AsyncMock(return_value=proc)

    with (
        patch("qubopy.cli.asyncio.create_subprocess_exec", exec_mock),
        patch("qubopy.cli._write_stdout_bytes"),
        patch("qubopy.cli.asyncio.sleep", AsyncMock()),
    ):
        rc = await _stream_pipe_loop(
            target=target,
            quality="high",
            user_app_id="mob-1",
            ffmpeg_bin="ffmpeg",
            output_format="mpegts",
            force_hevc=force_hevc,
        )

    assert rc == 0
    argv = list(exec_mock.await_args.args)
    input_idx = argv.index("-i")
    if force_hevc:
        assert argv[input_idx - 2 : input_idx] == ["-c:v", "hevc"]
        assert "-copyinkf" in argv[input_idx:]
    else:
        assert "hevc" not in argv
        assert "-copyinkf" not in argv


@pytest.mark.asyncio
async def test_stream_pipe_loop_restarts_on_media_stall():
    """Verify _stream_pipe_loop kills stalled ffmpeg and re-mints on stall timeout."""
    from qubopy.cli import _stream_pipe_loop

    target = MagicMock()
    target.name = "Remote Cam"
    target.device_id = "cam-01"
    target.start_stream = AsyncMock(side_effect=["rtsps://url-1", "rtsps://url-2"])
    target.stop_stream = AsyncMock(return_value=True)

    proc1 = _make_mock_proc([b"ts-1", asyncio.TimeoutError()], returncode=None)
    proc2 = _make_mock_proc([b"ts-2"], returncode=0)

    with (
        patch("qubopy.cli.asyncio.create_subprocess_exec", AsyncMock(side_effect=[proc1, proc2])),
        patch(
            "qubopy.cli._write_stdout_bytes",
            side_effect=[None, BrokenPipeError("consumer closed")],
        ),
        patch("qubopy.cli.asyncio.sleep", AsyncMock()),
    ):
        rc = await _stream_pipe_loop(
            target=target,
            quality="high",
            user_app_id="mob-1",
            ffmpeg_bin="ffmpeg",
            output_format="mpegts",
            stall_timeout=15.0,
        )

    assert rc == 0
    assert target.start_stream.await_count == 2
    assert target.stop_stream.await_count == 2
    proc1.terminate.assert_called_once()


@pytest.mark.asyncio
async def test_stream_pipe_loop_reports_non_pipe_oserror(capsys):
    """Verify _stream_pipe_loop returns 1 and logs to stderr on non-disconnect OSError."""
    import errno

    from qubopy.cli import _stream_pipe_loop

    target = MagicMock()
    target.name = "Remote Cam"
    target.device_id = "cam-01"
    target.start_stream = AsyncMock(return_value="rtsps://url-1")
    target.stop_stream = AsyncMock(return_value=True)

    proc = _make_mock_proc([b"ts-1"], returncode=0)

    with (
        patch("qubopy.cli.asyncio.create_subprocess_exec", AsyncMock(return_value=proc)),
        patch(
            "qubopy.cli._write_stdout_bytes",
            side_effect=OSError(errno.ENOSPC, "No space left on device"),
        ),
    ):
        rc = await _stream_pipe_loop(
            target=target,
            quality="high",
            user_app_id="mob-1",
            ffmpeg_bin="ffmpeg",
            output_format="mpegts",
        )

    assert rc == 1
    assert "Error writing stream output" in capsys.readouterr().err
    target.stop_stream.assert_awaited_once()


@pytest.mark.asyncio
async def test_stream_pipe_loop_missing_ffmpeg(capsys):
    """Verify _stream_pipe_loop returns 1 with a clear error when ffmpeg is missing."""
    from qubopy.cli import _stream_pipe_loop

    target = MagicMock()
    target.name = "Remote Cam"
    target.device_id = "cam-01"
    target.start_stream = AsyncMock(return_value="rtsps://url-1")
    target.stop_stream = AsyncMock(return_value=True)

    with patch("qubopy.cli.asyncio.create_subprocess_exec", side_effect=FileNotFoundError):
        rc = await _stream_pipe_loop(
            target=target,
            quality="high",
            user_app_id="mob-1",
            ffmpeg_bin="nonexistent-ffmpeg",
            output_format="mpegts",
        )

    assert rc == 1
    assert "ffmpeg executable not found" in capsys.readouterr().err
    target.stop_stream.assert_awaited_once()


@pytest.mark.asyncio
async def test_stream_pipe_loop_propagates_auth_error():
    """Verify _stream_pipe_loop does not retry forever on QuboAuthError."""
    from qubopy.cli import _stream_pipe_loop
    from qubopy.exceptions import QuboAuthError

    target = MagicMock()
    target.name = "Remote Cam"
    target.device_id = "cam-01"
    target.start_stream = AsyncMock(side_effect=QuboAuthError("Token expired"))
    target.stop_stream = AsyncMock(return_value=True)

    with pytest.raises(QuboAuthError, match="Token expired"):
        await _stream_pipe_loop(
            target=target,
            quality="high",
            user_app_id="mob-1",
            ffmpeg_bin="ffmpeg",
            output_format="mpegts",
        )


@pytest.mark.asyncio
async def test_stream_pipe_loop_retries_timeout_and_sets_rtsp_timeout():
    """Verify _stream_pipe_loop retries asyncio.TimeoutError and passes -timeout to ffmpeg."""
    from qubopy.cli import _stream_pipe_loop

    target = MagicMock()
    target.name = "Remote Cam"
    target.device_id = "cam-01"
    target.start_stream = AsyncMock(side_effect=[asyncio.TimeoutError(), "rtsps://url-1"])
    target.stop_stream = AsyncMock(return_value=True)

    proc = _make_mock_proc([b""], stderr_bytes=b"Broken pipe", returncode=1)

    with (
        patch(
            "qubopy.cli.asyncio.create_subprocess_exec", AsyncMock(return_value=proc)
        ) as mock_exec,
        patch("qubopy.cli.asyncio.sleep", AsyncMock()) as mock_sleep,
    ):
        rc = await _stream_pipe_loop(
            target=target,
            quality="high",
            user_app_id="mob-1",
            ffmpeg_bin="ffmpeg",
            output_format="mpegts",
        )

    assert rc == 0
    assert target.start_stream.await_count == 2
    mock_sleep.assert_awaited_once_with(2.0)
    cmd_args = mock_exec.call_args[0]
    assert "-timeout" in cmd_args
    assert "15000000" in cmd_args


@pytest.mark.asyncio
async def test_get_authenticated_client_persists_refreshed_tokens(tmp_path, capsys):
    """Verify refreshed tokens are atomically saved back to the session file silently."""
    import json

    from qubopy.cli import _get_authenticated_client
    from qubopy.models import TokenPayload

    session_file = tmp_path / ".qubopy_session.json"
    session_file.write_text(
        json.dumps(
            {
                "accessToken": "old-access",
                "refreshToken": "old-refresh",
                "uuid": "user-1",
                "email": "user@example.com",
            }
        ),
        encoding="utf-8",
    )
    rotated = TokenPayload(
        accessToken="new-access", refreshToken="new-refresh", uuid="user-1"
    )
    args = argparse.Namespace(token=None, user_uuid=None)

    with (
        patch("qubopy.cli.TOKEN_FILE", session_file),
        patch("qubopy.auth.QuboAuth.refresh_session", AsyncMock(return_value=rotated)),
    ):
        client = await _get_authenticated_client(args)
        await client.auth.refresh_session()

    saved = json.loads(session_file.read_text(encoding="utf-8"))
    assert saved == {
        "accessToken": "new-access",
        "refreshToken": "new-refresh",
        "uuid": "user-1",
        "email": "user@example.com",
    }
    assert capsys.readouterr().out == ""


@pytest.mark.asyncio
async def test_get_authenticated_client_token_override_does_not_write_session_file(tmp_path):
    """Verify explicit --token/--user-uuid does not touch the session file."""
    from qubopy.cli import _get_authenticated_client

    session_file = tmp_path / ".qubopy_session.json"
    args = argparse.Namespace(token="override-token", user_uuid="user-1")

    with patch("qubopy.cli.TOKEN_FILE", session_file):
        client = await _get_authenticated_client(args)

    assert client.auth.tokens is not None
    assert client.auth.tokens.access_token == "override-token"
    assert not session_file.exists()


@pytest.mark.asyncio
@pytest.mark.parametrize("replacement", [{"accessToken": "acct-b", "uuid": "user-b"}, None])
async def test_get_authenticated_client_skips_write_if_session_changed(tmp_path, replacement):
    """Verify a refresh does not overwrite a newer login or recreate a removed session."""
    import json

    from qubopy.cli import _get_authenticated_client
    from qubopy.models import TokenPayload

    session_file = tmp_path / ".qubopy_session.json"
    session_file.write_text(
        json.dumps({"accessToken": "acct-a", "refreshToken": "ref-a", "uuid": "user-a"}),
        encoding="utf-8",
    )
    rotated = TokenPayload(accessToken="acct-a-new", refreshToken="ref-a-new", uuid="user-a")

    async def _refresh_with_concurrent_change(self, failed_token=None):
        if replacement is None:
            session_file.unlink()
        else:
            session_file.write_text(json.dumps(replacement), encoding="utf-8")
        return rotated

    args = argparse.Namespace(token=None, user_uuid=None)
    with (
        patch("qubopy.cli.TOKEN_FILE", session_file),
        patch("qubopy.auth.QuboAuth.refresh_session", _refresh_with_concurrent_change),
    ):
        client = await _get_authenticated_client(args)
        await client.auth.refresh_session()

    if replacement is None:
        assert not session_file.exists()
    else:
        assert json.loads(session_file.read_text(encoding="utf-8")) == replacement




