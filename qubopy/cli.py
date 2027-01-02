"""Command Line Interface for qubopy."""

import argparse
import asyncio
import base64
import datetime
import errno
import getpass
import json
import logging
import os
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from qubopy.auth import QuboAuth
from qubopy.client import QuboClient
from qubopy.const import DEFAULT_DEVICE_ATTRIBUTE
from qubopy.devices.base import QuboDevice
from qubopy.devices.camera import QuboCamera
from qubopy.devices.dashcam import QuboDashcam
from qubopy.devices.lock import QuboLock
from qubopy.exceptions import (
    QuboAuthError,
    QuboCommandError,
    QuboConnectionError,
    QuboDeviceNotFoundError,
    QuboError,
    QuboStreamError,
)
from qubopy.models import TokenPayload

TOKEN_FILE = Path.home() / ".qubopy_session.json"
_LOGGER = logging.getLogger(__name__)


def _secure_write_text(path: Path, text: str) -> None:
    """Write text atomically to file with 0o600 permissions."""
    fd, tmp_str = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}.tmp.")
    temp_path = Path(tmp_str)
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        with open(fd, "w", encoding="utf-8", closefd=True) as f:
            f.write(text)
        temp_path.replace(path)
    except Exception:
        try:
            os.close(fd)
        except OSError:
            pass
        if temp_path.exists():
            try:
                temp_path.unlink()
            except OSError:
                pass
        raise


@contextmanager
def _session_file_lock() -> Iterator[None]:
    """Serialize session file updates on POSIX platforms."""
    try:
        import fcntl
    except ImportError:
        yield
        return
    lock_path = TOKEN_FILE.with_name(f"{TOKEN_FILE.name}.lock")
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
    except OSError:
        yield
        return
    with os.fdopen(fd, "a+") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def _save_session(tokens: dict[str, Any]) -> None:
    try:
        with _session_file_lock():
            _secure_write_text(TOKEN_FILE, json.dumps(tokens, indent=2))
        print(f"Session saved to {TOKEN_FILE}")
    except Exception as err:
        print(f"Warning: Could not save session file: {err}", file=sys.stderr)


def _load_session() -> dict[str, Any] | None:
    if not TOKEN_FILE.exists():
        return None
    try:
        return json.loads(TOKEN_FILE.read_text(encoding="utf-8"))
    except Exception:
        return None


def _mask_token(token: str | None, prefix_len: int = 15, suffix_len: int = 10) -> str | None:
    """Mask sensitive token string while preserving prefix and suffix hints."""
    if not token:
        return None
    s = str(token)
    if len(s) > (prefix_len + suffix_len):
        return f"{s[:prefix_len]}...{s[-suffix_len:]}"
    return s


def _cmd_tokens(args: argparse.Namespace) -> int:
    session = _load_session()
    if not session or not session.get("accessToken"):
        print(
            "Error: No active session found.\n"
            "Please run 'qubopy login' or 'qubopy login-phone' first.",
            file=sys.stderr,
        )
        return 1

    show_secrets = getattr(args, "show_secrets", False)

    if getattr(args, "json", False):
        output_payload = dict(session)
        if not show_secrets:
            if output_payload.get("accessToken"):
                output_payload["accessToken"] = _mask_token(output_payload["accessToken"])
            if output_payload.get("refreshToken"):
                output_payload["refreshToken"] = _mask_token(
                    output_payload["refreshToken"], prefix_len=10, suffix_len=5
                )
        print(json.dumps(output_payload, indent=2))
        return 0

    access_token = str(session.get("accessToken", ""))
    refresh_token = session.get("refreshToken")
    user_uuid = session.get("uuid", "N/A")

    exp_time: float | None = None
    remaining_str = "Unknown"
    status_str = "Unknown"
    try:
        parts = access_token.split(".")
        if len(parts) >= 2:
            padded = parts[1] + "=" * (-len(parts[1]) % 4)
            payload = json.loads(base64.urlsafe_b64decode(padded))
            exp_val = payload.get("exp")
            if exp_val is not None:
                exp_time = float(exp_val)
                diff = exp_time - time.time()
                if diff > 0:
                    status_str = "Active"
                    mins = int(diff // 60)
                    secs = int(diff % 60)
                    remaining_str = f"{mins}m {secs}s remaining"
                else:
                    status_str = "Expired"
                    remaining_str = "0m (Expired)"
    except Exception:
        pass

    session_type = (
        "Email (Continuous / Refreshable)" if refresh_token else "Phone OTP (1-hour session)"
    )

    print("=== Qubo Active Session Tokens ===")
    print(f"User UUID     : {user_uuid}")
    print(f"Session Type  : {session_type}")
    print(f"Token Status  : {status_str} ({remaining_str})")
    if exp_time:
        dt = datetime.datetime.fromtimestamp(exp_time, tz=datetime.timezone.utc)
        print(f"Expires At    : {dt.strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print(f"Refresh Token : {'Present' if refresh_token else 'None (Phone OTP)'}")
    print(f"Session File  : {TOKEN_FILE}")
    print("-" * 35)

    if show_secrets:
        print(f"Access Token  :\n{access_token}\n")
        if refresh_token:
            print(f"Refresh Token :\n{refresh_token}\n")
    else:
        masked_access = _mask_token(access_token) or access_token
        print(f"Access Token  : {masked_access}")
        if refresh_token:
            masked_refresh = _mask_token(str(refresh_token), prefix_len=10, suffix_len=5) or str(
                refresh_token
            )
            print(f"Refresh Token : {masked_refresh}")
        print(
            "\nTip: Pass '--show-secrets' for unmasked tokens, "
            "or '--json' for full JSON export (masked by default)."
        )

    return 0


def _handle_cli_error(err: Exception) -> None:
    """Print user-friendly CLI error messages, including token expiration guidance."""
    msg = str(err)
    if (
        "ERR_AUTH_002" in msg
        or "Invalid/Expired Token" in msg
        or "Authentication rejected" in msg
        or "No active session found" in msg
    ):
        print(
            "Authentication Error: Session has expired or is invalid.\n"
            "Note: Phone OTP tokens are valid for 1 hour. Please re-run:\n"
            "  qubopy login-phone --phone <number>\n"
            "or login with email/password if your account supports it.",
            file=sys.stderr,
        )
    else:
        print(f"Error: {err}", file=sys.stderr)


async def _cmd_login(args: argparse.Namespace) -> int:
    auth = QuboAuth()
    device_name = getattr(args, "device_name", DEFAULT_DEVICE_ATTRIBUTE)
    password = getattr(args, "password", None) or os.getenv("QUBO_PASSWORD")
    if not password:
        if sys.stdin.isatty():
            try:
                password = getpass.getpass("Qubo Password: ").strip()
            except Exception:
                pass
        if not password:
            print(
                "Error: Password is required. Provide --password, set QUBO_PASSWORD, "
                "or enter interactively.",
                file=sys.stderr,
            )
            return 1

    print(f"Logging in with email: {args.email} ...")
    try:
        tokens = await auth.login_with_email(args.email, password, device_attribute=device_name)
        print("Login successful.")
        print(f"User UUID: {tokens.user_uuid}")
        _save_session(
            {
                "accessToken": tokens.access_token,
                "refreshToken": tokens.refresh_token,
                "uuid": tokens.user_uuid,
            }
        )
        return 0
    except QuboError as err:
        _handle_cli_error(err)
        return 1
    finally:
        await auth.close()


SESSION_TEMP_FILE = Path.home() / ".qubopy_otp_pending.json"


async def _cmd_login_phone(args: argparse.Namespace) -> int:
    auth = QuboAuth()
    phone = args.phone
    isd = getattr(args, "isd", "+91")
    clean_isd = isd if isd.startswith("+") else f"+{isd}"
    device_name = getattr(args, "device_name", DEFAULT_DEVICE_ATTRIBUTE)
    print(f"Requesting SMS OTP for phone: {clean_isd}{phone} ...")
    try:
        resp = await auth.request_phone_otp(phone, clean_isd, device_attribute=device_name)
        session_uuid = resp.get("uuid")
        if not session_uuid:
            print(f"Error: Server response missing session uuid: {resp}", file=sys.stderr)
            return 1

        print("OTP requested successfully.")
        # Cache pending session for verify-otp fallback
        try:
            _secure_write_text(
                SESSION_TEMP_FILE,
                json.dumps(
                    {
                        "phone": phone,
                        "isd": clean_isd,
                        "sessionUuid": session_uuid,
                        "deviceId": auth.device_id,
                        "deviceName": device_name,
                    }
                ),
            )
        except Exception:
            pass

        # If interactive terminal, prompt immediately
        if sys.stdin.isatty():
            otp = input("Enter the 6-digit OTP received on your phone: ").strip()
            if otp:
                print("Verifying OTP ...")
                profiles = await auth.get_phone_otp_profiles(
                    phone,
                    otp,
                    isd_code=clean_isd,
                    session_uuid=session_uuid,
                    device_attribute=device_name,
                )
                if not profiles:
                    print(
                        "Error: No account profiles returned from OTP verification.",
                        file=sys.stderr,
                    )
                    return 1

                selected_idx = 0
                if len(profiles) > 1:
                    print(f"\nMultiple account profiles found ({len(profiles)}):")
                    for idx, p in enumerate(profiles):
                        name = p.get("name", "Unknown")
                        email = p.get("email", "No Email")
                        p_uuid = p.get("uuid") or p.get("userUUID") or p.get("userId", "")
                        print(f"  [{idx}] {name} ({email}) - {p_uuid}")

                    choice = input(f"Select profile [0-{len(profiles) - 1}] (default 0): ").strip()
                    if choice.isdigit() and 0 <= int(choice) < len(profiles):
                        selected_idx = int(choice)

                chosen_idx = auth.find_profile_index(profiles, profile_index=selected_idx)
                selected_profile = profiles[chosen_idx]
                tokens = auth.select_profile(
                    profiles,
                    profile_index=chosen_idx,
                )
                if hasattr(auth, "finalize_phone_login"):
                    try:
                        res = auth.finalize_phone_login(
                            selected_profile, device_attribute=device_name
                        )
                        if asyncio.iscoroutine(res) or hasattr(res, "__await__"):
                            tokens = await res
                        elif isinstance(res, TokenPayload):
                            tokens = res
                    except Exception as finalize_err:
                        _LOGGER.debug("Could not finalize phone login session: %s", finalize_err)

                print("Phone authentication successful.")
                print(f"User UUID: {tokens.user_uuid}")
                session_dict = {
                    "accessToken": tokens.access_token,
                    "refreshToken": tokens.refresh_token,
                    "uuid": tokens.user_uuid,
                }
                if selected_profile.get("email"):
                    session_dict["email"] = selected_profile["email"]
                _save_session(session_dict)
                try:
                    SESSION_TEMP_FILE.unlink(missing_ok=True)
                except Exception:
                    pass
                return 0

        print(f"Session UUID: {session_uuid}")
        print("Run 'python -m qubopy verify-otp --otp <code>' to complete login.")
        return 0
    except QuboError as err:
        _handle_cli_error(err)
        return 1
    finally:
        await auth.close()


async def _cmd_verify_otp(args: argparse.Namespace) -> int:
    phone = args.phone
    isd = getattr(args, "isd", "+91")
    session_uuid = getattr(args, "session_uuid", None)
    device_name = getattr(args, "device_name", None)
    profile_idx = getattr(args, "profile_index", None)
    account_uuid = getattr(args, "account_uuid", None)
    device_id: str | None = None

    # Fall back to pending session cache if phone or session_uuid not provided
    if SESSION_TEMP_FILE.exists():
        try:
            pending = json.loads(SESSION_TEMP_FILE.read_text(encoding="utf-8"))
            phone = phone or pending.get("phone")
            isd = isd or pending.get("isd", "+91")
            session_uuid = session_uuid or pending.get("sessionUuid")
            device_id = pending.get("deviceId")
            device_name = device_name or pending.get("deviceName")
        except Exception:
            pass

    device_name = device_name or DEFAULT_DEVICE_ATTRIBUTE
    auth = QuboAuth(device_id=device_id)

    if not phone:
        print("Error: Phone number is required. Provide --phone <number>", file=sys.stderr)
        return 1
    if not session_uuid:
        print(
            "Error: Session UUID is required. Provide --session-uuid <uuid> or run "
            "login-phone first.",
            file=sys.stderr,
        )
        return 1

    clean_isd = isd if isd.startswith("+") else f"+{isd}"
    print(f"Verifying OTP for phone: {clean_isd}{phone} ...")
    try:
        profiles = await auth.get_phone_otp_profiles(
            phone,
            args.otp,
            isd_code=clean_isd,
            session_uuid=session_uuid,
            device_attribute=device_name,
        )
        if not profiles:
            print("Error: No account profiles returned from OTP verification.", file=sys.stderr)
            return 1

        selected_idx = profile_idx if profile_idx is not None else 0
        if not account_uuid and len(profiles) > 1 and profile_idx is None and sys.stdin.isatty():
            print(f"\nMultiple account profiles found ({len(profiles)}):")
            for idx, p in enumerate(profiles):
                name = p.get("name", "Unknown")
                email = p.get("email", "No Email")
                p_uuid = p.get("uuid") or p.get("userUUID") or p.get("userId", "")
                print(f"  [{idx}] {name} ({email}) - {p_uuid}")

            choice = input(f"Select profile [0-{len(profiles) - 1}] (default 0): ").strip()
            if choice.isdigit() and 0 <= int(choice) < len(profiles):
                selected_idx = int(choice)

        chosen_idx = auth.find_profile_index(
            profiles, profile_index=selected_idx, account_uuid=account_uuid
        )
        selected_profile = profiles[chosen_idx]
        tokens = auth.select_profile(
            profiles,
            profile_index=chosen_idx,
        )
        if hasattr(auth, "finalize_phone_login"):
            try:
                res = auth.finalize_phone_login(
                    selected_profile, device_attribute=device_name
                )
                if asyncio.iscoroutine(res) or hasattr(res, "__await__"):
                    tokens = await res
                elif isinstance(res, TokenPayload):
                    tokens = res
            except Exception as finalize_err:
                _LOGGER.debug("Could not finalize phone login session: %s", finalize_err)

        print("Phone authentication successful.")
        print(f"User UUID: {tokens.user_uuid}")
        session_dict = {
            "accessToken": tokens.access_token,
            "refreshToken": tokens.refresh_token,
            "uuid": tokens.user_uuid,
        }
        if selected_profile.get("email"):
            session_dict["email"] = selected_profile["email"]
        _save_session(session_dict)
        try:
            SESSION_TEMP_FILE.unlink(missing_ok=True)
        except Exception:
            pass
        return 0
    except QuboError as err:
        _handle_cli_error(err)
        return 1
    finally:
        await auth.close()


def _persist_refreshed_session(cached: dict[str, Any], tokens: TokenPayload) -> None:
    """Atomically persist refreshed session tokens without writing to stdout."""
    updated = dict(cached)
    updated["accessToken"] = tokens.access_token
    if tokens.refresh_token:
        updated["refreshToken"] = tokens.refresh_token
    if tokens.user_uuid:
        updated["uuid"] = tokens.user_uuid
    if updated == cached:
        return
    try:
        with _session_file_lock():
            if _load_session() != cached:
                _LOGGER.debug(
                    "Session file %s changed during refresh; leaving it untouched", TOKEN_FILE
                )
                return
            _secure_write_text(TOKEN_FILE, json.dumps(updated, indent=2))
            cached.clear()
            cached.update(updated)
    except OSError as err:
        _LOGGER.warning("Could not persist refreshed session to %s: %s", TOKEN_FILE, err)


async def _get_authenticated_client(args: argparse.Namespace) -> QuboClient:
    auth = QuboAuth()
    token = getattr(args, "token", None)
    uuid = getattr(args, "user_uuid", None)

    if token and uuid:
        auth.set_tokens(access_token=token, user_uuid=uuid)
    else:
        cached = _load_session()
        if not cached or not cached.get("accessToken"):
            raise QuboError("No active session found. Please run 'qubopy login' first.")
        auth.set_tokens(
            access_token=cached["accessToken"],
            refresh_token=cached.get("refreshToken"),
            user_uuid=cached.get("uuid", ""),
        )
        original_refresh = auth.refresh_session

        async def _refresh_and_persist(failed_token: str | None = None) -> TokenPayload:
            tokens = await original_refresh(failed_token=failed_token)
            _persist_refreshed_session(cached, tokens)
            return tokens

        auth.refresh_session = _refresh_and_persist  # type: ignore[method-assign]

    return QuboClient(auth)


async def _cmd_list_devices(args: argparse.Namespace) -> int:
    try:
        client = await _get_authenticated_client(args)
    except QuboError as err:
        _handle_cli_error(err)
        return 1

    try:
        async with client:
            print("Discovering devices...")
            devices = await client.get_all_devices()
            if not devices:
                print("No devices found in this account.")
                return 0

            print(f"\nFound {len(devices)} device(s):")
            header = f"{'Name':<25} {'Model':<12} {'Type':<18} {'Online':<8} {'Device UUID':<36}"
            print(header)
            print("-" * len(header))
            for d in devices:
                online_str = "Yes" if d.is_online else "No"
                type_str = d.__class__.__name__
                if isinstance(d, QuboLock):
                    type_str = "Lock (Gateway)" if d.is_gateway_accessible else "Lock (BLE Only)"
                line = (
                    f"{d.name:<25} {d.model:<12} {type_str:<18} {online_str:<8} {d.device_id:<36}"
                )
                print(line)
            print()
            return 0
    except QuboError as err:
        _handle_cli_error(err)
        return 1


async def _cmd_export_ble_keys(args: argparse.Namespace) -> int:
    try:
        client = await _get_authenticated_client(args)
    except QuboError as err:
        _handle_cli_error(err)
        return 1

    try:
        async with client:
            print("Fetching devices for BLE key extraction...")
            devices = await client.get_all_devices()
            locks = [d for d in devices if isinstance(d, QuboLock)]

            if args.device_id:
                locks = [lock_dev for lock_dev in locks if lock_dev.device_id == args.device_id]
                if not locks:
                    print(f"No smart lock found with ID: {args.device_id}", file=sys.stderr)
                    return 1

            if not locks:
                print("No Bluetooth smart locks (HLM/HLW series) found in account.")
                return 0

            print(f"\nExporting BLE keys for {len(locks)} lock(s):\n")
            for lock in locks:
                try:
                    keys = await lock.get_ble_lock_keys()
                    print(f"--- Lock: {keys.device_name} ({keys.device_uuid}) ---")
                    print(f"  MAC Address    : {keys.mac_address}")
                    print(f"  Auth Key (GATT): {keys.auth_key}")
                    print(f"  Offline Key    : {keys.offline_key}")
                    if keys.admin_pass:
                        print(f"  Admin Passcode : {keys.admin_pass}")
                    if keys.bluetooth_name:
                        print(f"  Bluetooth Name : {keys.bluetooth_name}")
                    if keys.battery_level is not None:
                        print(f"  Battery Level  : {keys.battery_level}%")
                    print()
                except QuboError as err:
                    print(f"  Failed to export keys for {lock.name}: {err}\n", file=sys.stderr)

            return 0
    except QuboError as err:
        _handle_cli_error(err)
        return 1


async def _cmd_unlock(args: argparse.Namespace) -> int:
    try:
        client = await _get_authenticated_client(args)
    except QuboError as err:
        _handle_cli_error(err)
        return 1

    device_id = args.device_id
    gateway_id = getattr(args, "gateway_id", None)
    print(f"Unlocking device {device_id} ...")
    try:
        async with client:
            devices = await client.get_all_devices()
            target = next((d for d in devices if d.device_id == device_id), None)
            if not target:
                print(f"Error: Device {device_id} not found in account.", file=sys.stderr)
                return 1
            if not isinstance(target, QuboLock):
                print(
                    f"Error: Device {device_id} ({target.name}) is not a smart lock.",
                    file=sys.stderr,
                )
                return 1

            res = await target.unlock(gateway_uuid=gateway_id)
            print("Unlock command sent successfully.")
            print(f"Response: {res}")
            return 0
    except QuboError as err:
        _handle_cli_error(err)
        return 1


def _find_mobile_app_id(devices: list[QuboDevice], unit_id: str | None = None) -> str | None:
    """Return the paired mobile app device ID, preferring the target device's unit."""
    fallback: str | None = None
    for d in devices:
        d_name = d.name or ""
        app_id: str | None = None
        if d_name.startswith("Mobile App - "):
            app_id = d_name[len("Mobile App - "):]
        elif d_name.startswith("MobileApp_"):
            app_id = d_name[len("MobileApp_"):]
        if not app_id:
            continue
        if unit_id and d.unit_id == unit_id:
            return app_id
        if fallback is None:
            fallback = app_id
    return fallback


async def _terminate_process(proc: asyncio.subprocess.Process | None) -> None:
    """Terminate an ffmpeg subprocess cleanly if it is still running."""
    if proc is None or proc.returncode is not None:
        return
    proc.terminate()
    try:
        await asyncio.wait_for(proc.wait(), timeout=3.0)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()


def _write_stdout_bytes(chunk: bytes) -> None:
    """Write raw media bytes to binary stdout and flush."""
    stdout_buf = getattr(sys.stdout, "buffer", None)
    if stdout_buf is None:
        raise BrokenPipeError("stdout buffer unavailable")
    stdout_buf.write(chunk)
    stdout_buf.flush()


def _is_broken_pipe_error(err: OSError) -> bool:
    """Return True if an OSError represents a closed downstream pipe."""
    return (
        isinstance(err, BrokenPipeError)
        or err.errno in (errno.EPIPE, errno.EINVAL)
        or getattr(err, "winerror", None) == 232
    )


def _silence_stdout() -> None:
    """Redirect stdout to devnull after a broken pipe to avoid shutdown flush errors."""
    stdout_obj = sys.stdout
    if stdout_obj is None or sys.__stdout__ is None or stdout_obj is not sys.__stdout__:
        return
    try:
        devnull_fd = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(devnull_fd, stdout_obj.fileno())
        finally:
            os.close(devnull_fd)
    except (OSError, AttributeError, ValueError):
        pass


async def _drain_stderr(stream: asyncio.StreamReader | None) -> str:
    """Read stderr from a subprocess without deadlocking, retaining the tail."""
    if stream is None:
        return ""
    chunks: list[bytes] = []
    total = 0
    while True:
        data = await stream.read(4096)
        if not data:
            break
        chunks.append(data)
        total += len(data)
        while total > 8192 and len(chunks) > 1:
            removed = chunks.pop(0)
            total -= len(removed)
    return b"".join(chunks).decode("utf-8", errors="replace").strip()


async def _stream_pipe_loop(
    target: QuboCamera,
    quality: str,
    user_app_id: str | None,
    ffmpeg_bin: str,
    output_format: str,
    stall_timeout: float = 15.0,
    force_hevc: bool = False,
) -> int:
    """Continuously mint RTSPS URLs and pipe media to stdout via ffmpeg.

    Some cameras send H.265 video while the cloud relay's SDP labels it H.264.
    ``force_hevc`` relabels the video stream as HEVC before the stream copy and
    copies frames that the H.264 parser fails to flag as keyframes, which it
    would otherwise drop.
    """
    input_args = ["-c:v", "hevc"] if force_hevc else []
    copy_args = ["-copyinkf"] if force_hevc else []
    backoff = 2.0
    read_timeout = stall_timeout if stall_timeout > 0 else None
    while True:
        started_at = time.monotonic()
        last_data_at = started_at
        total_bytes = 0
        proc: asyncio.subprocess.Process | None = None
        stderr_task: asyncio.Task[str] | None = None
        try:
            stream_url = await target.start_stream(quality=quality, user_app_id=user_app_id)
            if not stream_url:
                raise QuboError("Cloud returned an empty stream URL")
            _LOGGER.info(
                "Starting %s pipe for %s (%s)", output_format, target.name, target.device_id
            )
            proc = await asyncio.create_subprocess_exec(
                ffmpeg_bin,
                "-hide_banner",
                "-loglevel",
                "error",
                "-rtsp_transport",
                "tcp",
                "-timeout",
                "15000000",
                *input_args,
                "-i",
                str(stream_url),
                "-c",
                "copy",
                *copy_args,
                "-f",
                output_format,
                "pipe:1",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stderr_task = asyncio.create_task(_drain_stderr(proc.stderr))
            stdout_reader = proc.stdout
            stalled = False
            while stdout_reader is not None:
                try:
                    chunk = await asyncio.wait_for(stdout_reader.read(65536), timeout=read_timeout)
                except asyncio.TimeoutError:
                    stalled = True
                    now = time.monotonic()
                    _LOGGER.warning(
                        "Media stall detected after %.1fs (no data for %.1fs; %d bytes received); "
                        "restarting stream...",
                        now - started_at,
                        read_timeout,
                        total_bytes,
                    )
                    break
                if not chunk:
                    break
                last_data_at = time.monotonic()
                total_bytes += len(chunk)
                try:
                    await asyncio.to_thread(_write_stdout_bytes, chunk)
                except OSError as err:
                    if _is_broken_pipe_error(err):
                        _silence_stdout()
                        return 0
                    print(f"Error writing stream output: {err}", file=sys.stderr)
                    return 1

            elapsed = time.monotonic() - started_at
            if elapsed >= 10.0:
                backoff = 2.0
            if stalled:
                continue

            await proc.wait()
            stderr_msg = await stderr_task if stderr_task is not None else ""
            if proc.returncode != 0 and stderr_msg:
                _LOGGER.warning(
                    "ffmpeg exited (%s) after %.1fs: %s", proc.returncode, elapsed, stderr_msg
                )
                if (
                    "Broken pipe" in stderr_msg
                    or "av_interleaved_write_frame(): Invalid argument" in stderr_msg
                ):
                    return 0
            else:
                _LOGGER.info(
                    "Stream ended after %.1fs (%d bytes; last data %.1fs after start); "
                    "re-minting fresh URL...",
                    elapsed,
                    total_bytes,
                    last_data_at - started_at,
                )
        except FileNotFoundError:
            print(
                f"Error: ffmpeg executable not found ({ffmpeg_bin!r}). "
                "Install ffmpeg or pass --ffmpeg-bin.",
                file=sys.stderr,
            )
            return 1
        except (QuboAuthError, QuboDeviceNotFoundError):
            raise
        except (QuboError, asyncio.TimeoutError) as err:
            _LOGGER.warning("Stream mint failed (%s); retrying in %.0fs...", err, backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30.0)
            continue
        finally:
            await _terminate_process(proc)
            if stderr_task is not None and not stderr_task.done():
                stderr_task.cancel()
                try:
                    await stderr_task
                except asyncio.CancelledError:
                    pass
            try:
                await target.stop_stream(quality=quality, user_app_id=user_app_id)
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Best-effort stop_stream failed: %s", err)

        if (time.monotonic() - started_at) < 2.0:
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30.0)


def _parse_local_addr(value: str) -> tuple[str, int]:
    """Parse a HOST:PORT UDP bind address for --route app."""
    host, sep, port_str = value.rpartition(":")
    if not sep or not host:
        raise ValueError(f"Invalid --local-addr {value!r}; expected HOST:PORT")
    try:
        port = int(port_str)
    except ValueError as err:
        raise ValueError(f"Invalid port in --local-addr {value!r}") from err
    if not 0 <= port < 65536:
        raise ValueError(f"Port out of range in --local-addr {value!r}; expected 0-65535")
    return host, port


async def _app_stream_loop(
    target: QuboCamera,
    quality: str,
    mobile_uuid: str | None,
    local_addr: tuple[str, int] | None = None,
) -> int:
    """Pipe the app stream to stdout as MPEG-TS, reconnecting when it ends."""
    stream_kwargs: dict[str, Any] = {"quality": quality, "mobile_uuid": mobile_uuid}
    if local_addr is not None:
        stream_kwargs["local_addr"] = local_addr
    backoff = 2.0
    while True:
        started_at = time.monotonic()
        try:
            async with target.open_app_stream(**stream_kwargs) as stream:
                _LOGGER.info("App stream connected: %s", stream.stats)
                async for chunk in stream:
                    try:
                        await asyncio.to_thread(_write_stdout_bytes, chunk)
                    except OSError as err:
                        if _is_broken_pipe_error(err):
                            _silence_stdout()
                            return 0
                        print(f"Error writing stream output: {err}", file=sys.stderr)
                        return 1
                _LOGGER.info("App stream ended: %s", stream.stats)
        except ImportError as err:
            print(f"Error: {err}", file=sys.stderr)
            return 1
        except QuboStreamError as err:
            if err.reason == "local_address_unavailable":
                print(f"Error: {err}", file=sys.stderr)
                return 1
            print(f"{err} Retrying in {backoff:.0f}s...", file=sys.stderr)
        if time.monotonic() - started_at >= 60.0:
            backoff = 2.0
        await asyncio.sleep(backoff)
        backoff = min(backoff * 2, 30.0)


async def _cmd_stream(args: argparse.Namespace) -> int:
    raw_local_addr = getattr(args, "local_addr", None)
    local_addr: tuple[str, int] | None = None
    if getattr(args, "route", "cloud") == "app":
        if not getattr(args, "pipe", False):
            print("Error: The app route has no URL to show. Add --pipe.", file=sys.stderr)
            return 1
        if getattr(args, "format", "mpegts") not in (None, "mpegts"):
            print("Error: The app route supports only --format mpegts.", file=sys.stderr)
            return 1
        if raw_local_addr is not None:
            try:
                local_addr = _parse_local_addr(raw_local_addr)
            except ValueError as err:
                print(f"Error: {err}", file=sys.stderr)
                return 1
    elif raw_local_addr is not None:
        print("Error: --local-addr is supported only with --route app.", file=sys.stderr)
        return 1
    try:
        client = await _get_authenticated_client(args)
    except QuboError as err:
        _handle_cli_error(err)
        return 1

    device_id = getattr(args, "device_id", None)
    quality = getattr(args, "quality", "high") or "high"
    user_app_id = getattr(args, "user_app_id", None)
    app_route = getattr(args, "route", "cloud") == "app"
    try:
        async with client:
            devices: list[QuboDevice] = []
            for _ in range(5 if app_route else 0):
                try:
                    devices = await client.get_all_devices()
                except (QuboCommandError, QuboConnectionError):
                    await asyncio.sleep(1)
                    continue
                if devices:
                    break
                # Retry when Qubo's servers fail or return nothing at random.
                await asyncio.sleep(1)
            else:
                devices = await client.get_all_devices()
            target = next((d for d in devices if d.device_id == device_id), None)
            if not target:
                cameras = [d for d in devices if isinstance(d, QuboCamera)]
                if len(cameras) == 1 and not device_id:
                    target = cameras[0]
                else:
                    print(f"Error: Camera {device_id} not found in account.", file=sys.stderr)
                    return 1

            if not isinstance(target, QuboCamera):
                print(f"Error: Device {target.name} is not a camera.", file=sys.stderr)
                return 1

            if app_route:
                print(
                    f"Connecting to {target.name} ({target.device_id}) over the app route...",
                    file=sys.stderr,
                )
                return await _app_stream_loop(
                    target,
                    quality,
                    user_app_id or _find_mobile_app_id(devices, unit_id=target.unit_id),
                    local_addr=local_addr,
                )

            if not user_app_id:
                base_app_id = (
                    _find_mobile_app_id(devices, unit_id=target.unit_id) or client.auth.device_id
                )
                user_app_id = f"{base_app_id}_{target.device_id}"

            if getattr(args, "pipe", False):
                ffmpeg_bin = getattr(args, "ffmpeg_bin", "ffmpeg") or "ffmpeg"
                output_format = getattr(args, "format", "mpegts") or "mpegts"
                stall_timeout = float(getattr(args, "stall_timeout", 15.0))
                print(
                    f"Streaming {target.name} ({target.device_id}) as {output_format} "
                    "to stdout (auto-reminting on Wowza EOF/stall)...",
                    file=sys.stderr,
                )
                return await _stream_pipe_loop(
                    target=target,
                    quality=quality,
                    user_app_id=user_app_id,
                    ffmpeg_bin=ffmpeg_bin,
                    output_format=output_format,
                    stall_timeout=stall_timeout,
                    force_hevc=bool(getattr(args, "force_hevc", False)),
                )

            print(f"Requesting live stream for {target.name} ({target.device_id}) ...")
            stream_url = await target.start_stream(quality=quality, user_app_id=user_app_id)
            print("\nLive RTSPS Stream URL:")
            print(stream_url)
            print("\nPlayback Instructions:")
            print("  - VLC / ffplay: Must use TCP interleaved transport:")
            print(f'      vlc --rtsp-tcp "{stream_url}"')
            print(f'      ffplay -rtsp_transport tcp "{stream_url}"')
            print("  - Web Browsers: Browsers do not support RTSP/RTSPS directly.")
            print(
                "      Use go2rtc, WebRTC proxy, or Home Assistant Generic Camera / WebRTC card."
            )
            print(
                "  - Note: Video Doorbells (HCD) also support local P2P UDP streaming (see README)."
            )
            return 0
    except QuboError as err:
        _handle_cli_error(err)
        return 1


async def _cmd_dashcam_wifi(args: argparse.Namespace) -> int:
    try:
        client = await _get_authenticated_client(args)
    except QuboError as err:
        _handle_cli_error(err)
        return 1

    device_id = getattr(args, "device_id", None)
    try:
        async with client:
            devices = await client.get_all_devices()
            dashcams = [d for d in devices if isinstance(d, QuboDashcam)]
            if not dashcams:
                print("No dashcams found in this account.", file=sys.stderr)
                return 1

            target = (
                next((d for d in dashcams if d.device_id == device_id), None)
                if device_id
                else dashcams[0]
            )
            if not target:
                print(f"Error: Dashcam {device_id} not found.", file=sys.stderr)
                return 1

            print(f"Fetching in-car Wi-Fi credentials for {target.name} ...")
            await target.refresh()
            print(f"  Dashcam Name   : {target.name}")
            print(f"  Model          : {target.model}")
            print(f"  Serial Number  : {target.serial_number}")
            print(f"  In-Car Wi-Fi AP: {target.wifi_ap_ssid or 'Not set'}")
            print(f"  WPA2 Password  : {target.wifi_ap_password or 'Not set'}")
            print(
                f"  Parking Mode   : {'Enabled' if target.is_parking_monitoring_on else 'Disabled'}"
            )
            print(f"  Speed Warning  : {target.overspeed_limit or 'Off'} {target.speed_unit}")
            return 0
    except QuboError as err:
        _handle_cli_error(err)
        return 1


def main() -> None:
    """CLI entry point for qubopy."""
    parser = argparse.ArgumentParser(
        prog="qubopy",
        description="Qubo Python Client Library & Local BLE Enabler CLI",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        "--debug",
        action="store_true",
        dest="debug",
        help="Enable verbose debug logging to stderr",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # login
    p_login = subparsers.add_parser("login", help="Login with email and password")
    p_login.add_argument("--email", required=True, help="Qubo account email")
    p_login.add_argument(
        "--password",
        default=None,
        help="Qubo account password (or set QUBO_PASSWORD / enter interactively)",
    )
    p_login.add_argument(
        "--device-name",
        default=DEFAULT_DEVICE_ATTRIBUTE,
        help=f"Device label shown in Qubo app (default: {DEFAULT_DEVICE_ATTRIBUTE})",
    )

    # login-phone
    p_phone = subparsers.add_parser("login-phone", help="Request SMS OTP for phone login")
    p_phone.add_argument("--phone", required=True, help="Phone number (without +91)")
    p_phone.add_argument("--isd", default="+91", help="ISD country code (default: +91)")
    p_phone.add_argument(
        "--device-name",
        default=DEFAULT_DEVICE_ATTRIBUTE,
        help=f"Device label shown in Qubo app (default: {DEFAULT_DEVICE_ATTRIBUTE})",
    )

    # verify-otp
    p_otp = subparsers.add_parser("verify-otp", help="Verify SMS OTP and complete login")
    p_otp.add_argument("--otp", required=True, help="OTP code received via SMS")
    p_otp.add_argument("--phone", help="Phone number (optional if login-phone was just run)")
    p_otp.add_argument("--isd", default="+91", help="ISD country code (default: +91)")
    p_otp.add_argument(
        "--session-uuid",
        help="Session UUID from login-phone (optional if login-phone was just run)",
    )
    p_otp.add_argument(
        "--profile-index",
        type=int,
        default=None,
        help="Profile index to select if multiple accounts exist (default: 0)",
    )
    p_otp.add_argument(
        "--account-uuid",
        help="Specific User UUID to select from profile list",
    )
    p_otp.add_argument(
        "--device-name",
        default=DEFAULT_DEVICE_ATTRIBUTE,
        help=f"Device label shown in Qubo app (default: {DEFAULT_DEVICE_ATTRIBUTE})",
    )

    # list-devices (with 'devices' alias)
    p_list = subparsers.add_parser(
        "list-devices", aliases=["devices"], help="List all registered devices"
    )
    p_list.add_argument("--token", help="Override JWT access token")
    p_list.add_argument("--user-uuid", help="Override User UUID")

    # export-ble-keys
    p_ble = subparsers.add_parser(
        "export-ble-keys", help="Export offline BLE credentials for smart locks"
    )
    p_ble.add_argument("--device-id", help="Optional specific device UUID")
    p_ble.add_argument("--token", help="Override JWT access token")
    p_ble.add_argument("--user-uuid", help="Override User UUID")

    # unlock
    p_unlock = subparsers.add_parser(
        "unlock", help="Send cloud unlock command to a smart lock via gateway"
    )
    p_unlock.add_argument("--device-id", required=True, help="Lock device UUID to unlock")
    p_unlock.add_argument("--gateway-id", help="Optional gateway device UUID override")
    p_unlock.add_argument("--token", help="Override JWT access token")
    p_unlock.add_argument("--user-uuid", help="Override User UUID")

    # stream
    p_stream = subparsers.add_parser(
        "stream", help="Mint and display live RTSPS stream URL for a camera"
    )
    p_stream.add_argument(
        "--device-id", help="Camera device UUID (optional if only 1 camera in account)"
    )
    p_stream.add_argument(
        "--quality", default="high", choices=["high", "low"], help="Stream resolution/quality"
    )
    p_stream.add_argument("--user-app-id", help="Paired mobile app device ID override")
    p_stream.add_argument(
        "--route",
        default="cloud",
        choices=["cloud", "app"],
        help=(
            "Video route: 'cloud' for RTSPS, or 'app' to connect as the Qubo app does "
            "(needs --pipe and qubopy[app-stream]; default: cloud)"
        ),
    )
    p_stream.add_argument(
        "--local-addr",
        help="Pin local UDP bind HOST:PORT for --route app (e.g. 0.0.0.0:49700)",
    )
    p_stream.add_argument(
        "--pipe",
        action="store_true",
        help="Continuously stream media to stdout, reconnecting when a session ends",
    )
    p_stream.add_argument(
        "--ffmpeg-bin",
        default="ffmpeg",
        help="Path to ffmpeg executable for --pipe mode (default: ffmpeg)",
    )
    p_stream.add_argument(
        "--format",
        default="mpegts",
        choices=["mpegts", "matroska", "h264", "hevc"],
        help="Output container format for --pipe mode (default: mpegts)",
    )
    p_stream.add_argument(
        "--stall-timeout",
        type=float,
        default=15.0,
        help="Seconds without media bytes before restarting a stalled --pipe stream (default: 15)",
    )
    p_stream.add_argument(
        "--force-hevc",
        action="store_true",
        help=(
            "Treat the video as H.265 in --pipe mode, for cameras whose relay labels "
            "H.265 video as H.264 (symptom: no picture, h264 'no frame!' errors)"
        ),
    )
    p_stream.add_argument("--token", help="Override JWT access token")
    p_stream.add_argument("--user-uuid", help="Override User UUID")

    # dashcam-wifi
    p_dwifi = subparsers.add_parser(
        "dashcam-wifi", help="Show in-car Wi-Fi AP credentials for dashcam"
    )
    p_dwifi.add_argument(
        "--device-id", help="Dashcam device UUID (optional if only 1 dashcam in account)"
    )
    p_dwifi.add_argument("--token", help="Override JWT access token")
    p_dwifi.add_argument("--user-uuid", help="Override User UUID")

    # tokens (with 'session', 'dump-tokens' aliases)
    p_tokens = subparsers.add_parser(
        "tokens",
        aliases=["session", "dump-tokens"],
        help="Display active session tokens, expiration, and status",
    )
    p_tokens.add_argument(
        "--json",
        action="store_true",
        help="Output session JSON payload (tokens masked unless --show-secrets is passed)",
    )
    p_tokens.add_argument(
        "--show-secrets",
        action="store_true",
        help="Print complete unmasked tokens to stdout (applies to plain and JSON output)",
    )

    args = parser.parse_args()

    if getattr(args, "debug", False):
        logging.basicConfig(
            level=logging.DEBUG,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )

    if args.command in ("tokens", "session", "dump-tokens"):
        sys.exit(_cmd_tokens(args))

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        if args.command == "login":
            sys.exit(loop.run_until_complete(_cmd_login(args)))
        elif args.command == "login-phone":
            sys.exit(loop.run_until_complete(_cmd_login_phone(args)))
        elif args.command == "verify-otp":
            sys.exit(loop.run_until_complete(_cmd_verify_otp(args)))
        elif args.command in ("list-devices", "devices"):
            sys.exit(loop.run_until_complete(_cmd_list_devices(args)))
        elif args.command == "export-ble-keys":
            sys.exit(loop.run_until_complete(_cmd_export_ble_keys(args)))
        elif args.command == "unlock":
            sys.exit(loop.run_until_complete(_cmd_unlock(args)))
        elif args.command == "stream":
            sys.exit(loop.run_until_complete(_cmd_stream(args)))
        elif args.command == "dashcam-wifi":
            sys.exit(loop.run_until_complete(_cmd_dashcam_wifi(args)))
    except KeyboardInterrupt:
        pending = asyncio.all_tasks(loop)
        for task in pending:
            task.cancel()
        if pending:
            loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        sys.exit(130)
    finally:
        loop.close()


if __name__ == "__main__":
    main()
