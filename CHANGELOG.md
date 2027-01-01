# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.5.0] - 2027-01-01

### Added
- **Pinned Local UDP Bind Address (`local_addr` / `--local-addr`)**: Added an optional `local_addr: tuple[str, int]` parameter (default `("0.0.0.0", 0)`) to `QuboAppStream` and `QuboCamera.open_app_stream()`, and a matching `--local-addr HOST:PORT` flag to `qubopy stream --route app --pipe`. Allows direct LAN P2P behind explicit Docker/firewall UDP port mappings. Normalizes empty hosts to `"0.0.0.0"`, binds IPv4 (`socket.AF_INET`), and advertises the bound socket's numeric IP in `offerData`. Contributed by [@ChaitanyaPramod](https://github.com/ChaitanyaPramod) (#9).
- **`local_address_unavailable` Stream Error**: Added a dedicated `QuboStreamError` reason for pinned UDP bind failures (`OSError` on `create_datagram_endpoint`), advising users to free the port or choose another `--local-addr`. The CLI exits immediately with code `1` instead of retrying.

### Fixed
- **Discovery Error Propagation & Retry**: Propagated API and connection errors from client discovery calls instead of swallowing them, wrapped `asyncio.TimeoutError`, isolated per-unit discovery failures so one failing unit does not block others, and retried app-route discovery on transient command and connection errors in the CLI. Contributed by [@ChaitanyaPramod](https://github.com/ChaitanyaPramod) (#8).

## [0.4.0] - 2026-12-27

### Added
- **App Stream Route (`camera.open_app_stream()`)**: Added `QuboAppStream`, which plays live video and sound over the P2P/relay route used by the Qubo mobile app and yields MPEG-TS without re-encoding. It does not depend on cloud RTSPS sessions, so it works while those fail with `ERR_STM_003`. Requires the new `app-stream` extra (`av`, `cryptography`, `paho-mqtt`). Contributed by [@AryanKedare](https://github.com/AryanKedare) (#7).
- **CLI `--route app`**: Added `qubopy stream --route app --pipe` to write the app stream to stdout, reconnecting when a session ends.
- **`QuboStreamError`**: Raised when the app stream cannot be opened, with a fixed `reason` label.
- **H.265 Cameras in Pipe Mode (`--force-hevc`)**: Added `--force-hevc` to `qubopy stream --pipe` for cameras (such as the HCP01 Cam360 3MP) whose Wowza SDP labels H.265 video as H.264. It relabels the input video as HEVC (`-c:v hevc`) and copies frames before the first recognised keyframe (`-copyinkf`), so the video is no longer dropped and audio is kept. Contributed by [@tomwilkie](https://github.com/tomwilkie) (#6).

### Fixed
- **App Stream Hardening**: Reassembled fragmented H.265/H.264 parameter sets before caching and cleared incomplete header assembly on sequence gaps, checked the video-stall deadline before returning buffered audio, coordinated concurrent `open()`/`close()`, rejected duplicate `open()` calls, and logged warnings when remote cleanup times out.
- **CLI `--stall-timeout` Restoration**: Restored the `v0.3.6` `--stall-timeout` recovery logic and helpers accidentally reverted in `70f7a99`.

### Changed
- **P2P Protocol Documentation**: Corrected the README's P2P details for HCP01 (H.265 video, magic cookie `0x244A2112`, relay path), updated install instructions to `pip install 'qubopy[app-stream]'`, and documented `QuboAuthError` and `ImportError`.

## [0.3.6] - 2026-12-07

### Fixed
- **Media-Stall Recovery (`--stall-timeout`)**: Updated `qubopy stream --pipe` to monitor `ffmpeg` stdout throughput via `asyncio.wait_for(..., timeout=stall_timeout)` (default `15s`, configurable via `--stall-timeout`). Immediately terminates and re-mints when the camera stops sending frames before Wowza closes the RTSP socket, cutting ~85–90s pre-EOF freezes down to ~15s.
- **Non-Blocking Stdout & Shutdown Safety**: Moved stdout pipe writes off the event-loop thread via `asyncio.to_thread()`, separated consumer broken-pipe disconnects (`exit 0`, silencing shutdown flush errors) from other output `OSError`s (`exit 1`), and drained `ffmpeg` stderr asynchronously.

## [0.3.5] - 2026-12-07

### Fixed
- **Per-Camera Stream `userAppID`**: Scoped default `userAppID` per camera (`<base_id>_<device_uuid>`) in `QuboClient.get_live_stream_url()`, `QuboClient.stop_live_stream()`, `QuboCamera.start_stream()` / `stop_stream()`, and `qubopy stream`. Prevents multiple cameras (or the Qubo mobile app) from colliding on the same Wowza `/hero-iot-live/<userAppID>` mount path.
- **Harmless `ERR_STM_005` Debug Clarification**: Clarified in `QuboClient.stop_live_stream()` debug logs that `ERR_STM_005` (`User App Stream doesn't exist`) is expected and safe to ignore after Wowza closes a session on EOF.

## [0.3.4] - 2026-12-07

### Added
- **Continuous Stream Pipe Mode (`qubopy stream --pipe`)**: Added `--pipe` (with `--ffmpeg-bin` and `--format`, defaulting to `mpegts`) to `qubopy stream`. Automatically re-mints fresh Wowza RTSPS URLs when Qubo Cloud closes a session after a few minutes, enforces a 15s RTSP socket I/O timeout (`-timeout 15000000`), retries transient mint errors/timeouts with bounded backoff, propagates terminal auth/device errors, and tears down cleanly on `Ctrl-C` or consumer pipe closure.

## [0.3.3] - 2026-12-07

### Fixed
- **Unit-Scoped Stream App ID**: Updated `qubopy stream` to prefer the paired `Mobile App - ...` / `MobileApp_...` device belonging to the target camera's unit (`unit_id`) before falling back to other units in multi-home accounts.
- **Structured REST Error Details**: Updated `QuboClient.request()` to parse and surface backend JSON error codes and messages (such as `ERR_STM_003`) in `QuboCommandError` on HTTP 4xx/5xx responses.

## [0.3.2] - 2026-11-18

### Fixed
- **Off-Loop SSL Context Creation**: Updated `QuboMqttListener.start()` to construct default SSL contexts asynchronously off the event loop via `loop.run_in_executor(None, ssl.create_default_context)` when not provided, preventing synchronous trust-store I/O (`load_default_certs`) from blocking async event loops in Home Assistant. Added optional `ssl_context` parameter to `start()` allowing callers to inject a pre-configured SSL context directly.

## [0.3.1] - 2026-11-18

### Added
- **Air Purifier Shadow Controls & Telemetry**: Refactored `QuboAirPurifier` control methods (`turn_on`, `turn_off`, `set_fan_speed`, `set_mode`, `set_child_lock`) to dispatch `update_attribute()` to `/devices/{device_id}/shadow/attribute` with `{instanceId: 0, serviceName, attributeName, attributeValue}`, and updated state properties (`is_on`, `fan_speed`, `mode`, `pm25`, `filter_life_percent`, `is_child_lock_on`) to read verified `<serviceName>_<attributeName>` shadow keys (including `qsense` AI Sense preset).
- **Phone OTP Session Finalization**: Added `QuboAuth.finalize_phone_login()` to exchange short-lived (~1hr) OTP session tokens for permanent access tokens and long-lived (~179 day) refresh tokens via `/sms/api/v1/sp/{sp}/user/emailprofile/login`, matching the official mobile app. Supports accounts with email, username, or phone identifiers.
- **CLI Refresh Token Auto-Finalization**: Updated `qubopy login-phone` and `qubopy verify-otp` to automatically finalize phone sessions, persisting continuous tokens to `~/.qubopy_session.json` and reporting continuous session status in `qubopy tokens`.

## [0.3.0] - 2026-11-18

### Added
- **MQTT Device Commands**: Added `QuboMqttListener.publish_service_command(device_uuid, service, command, ...)` to publish control commands over the Qubo MQTT broker. Enables services that act exclusively on MQTT commands, such as `aqiRefresh` on HPH air purifiers, unfreezing live PM2.5 sampling. Defaults `handleName` to the account user UUID, matching the official mobile app.
- **Broker Delivery Acknowledgement**: Bounded executor wait for broker acknowledgement (`info.wait_for_publish`) with `asyncio.wait_for(timeout=...)` under QoS 1, confirming broker acceptance without blocking the asyncio loop.
- **Disconnection & Error Guard**: Validates MQTT client connection state prior to dispatch and translates disconnected status (`MQTT_ERR_NO_CONN`), publish timeouts, and broker rejections into explicit `QuboConnectionError` exceptions.

## [0.2.1] - 2026-11-03

### Fixed
- **Auth Error Transparency**: Added backend error payload parsing (`code` and `message`) in `QuboAuth` across email login, phone OTP, and session refresh. Clear error codes (such as `ERR_SM_002 - Invalid user`) are now surfaced in `QuboAuthError` instead of generic `HTTP 400` errors.
- **RTSPS Stream Device Authorization**: Enhanced `qubopy stream` CLI command to automatically detect and supply the account's registered paired mobile app device ID (`user_app_id`) when minting stream URLs, preventing stream manager session rejection.

### Added
- **Stream Playback Guidance**: Added explicit CLI instructions for VLC (`--rtsp-tcp`) and ffplay (`-rtsp_transport tcp`) requiring TCP transport, documented browser/WebRTC limitations, and added the `--user-app-id` CLI flag override.

## [0.2.0] - 2026-10-17

### Added
- **Device Attribute Reads (v2)**: Added `QuboDevice.read_attribute_v2(service, attribute)` for direct access to timestamped shadow readings without formatting raw client calls.
- **Device Attribute Writes & Commands**: Added `QuboDevice.write_attribute(service, attribute, value)` to format `{instanceId, serviceName, attributeName, attributeValue}` and `QuboDevice.send_service_command(service, command, parameters, instance_id, handle_name)` to build nested control envelopes, plus `QuboDevice.reboot()` convenience helper.
- **Doorbell Video Events (VMS)**: Added `PATH_VMS_DEVICE_EVENTS` route and `get_vms_doorbell_events` helper on `QuboClient` and `QuboCamera` for doorbell ring events from cloud video service, with query parameters (`toTimestamp`, `recordNumber`, and `fromTimestamp`) modeled after the decompiled Android app.
- **P2P Identifier Overrides**: Added `mobile_uuid` and `src_device_id` parameters to `QuboClient.initiate_p2p_call` and `QuboCamera.initiate_p2p_call` with documentation on retrieving the paired phone's registered UUID.

### Changed (Breaking)
- **Strict Scope Validation**: Required `entity_uuid` in `QuboClient.send_command`, `update_shadow_attribute`, and `unlock_lock_via_gateway` (raising `ValueError` if missing), eliminating silent fallback to `device_uuid`. `QuboDevice.send_command`, `update_attribute`, and `QuboLock.unlock` now raise `QuboCommandError` if either `unit_id` or `entity_id` is unbound.

### Changed
- **Static Refresh Token Preservation**: Preserved 180-day refresh token in `QuboAuth.refresh_session` when cloud refresh response omits `refreshToken`. Observed on an email account over 3 consecutive hourly refresh cycles without token rotation, with JWT expiration claims of 3,600s (access) and 15,552,000s (180 days refresh), backed by an invalidation guard on HTTP 400/401/403.
- **Command Envelope Default**: Omitted `handleName` by default from `send_service_command` envelope (retained as optional unverified parameter `handle_name`) to match captured command shapes from Android app traces.

## [0.1.6] - 2026-10-17

### Changed
- **Bulk Shadows Parameter**: Explicitly documented that `unit_uuid` is ignored on `get_all_shadows`, emitting a `DeprecationWarning` when passed.

### Documentation
- **Empirical Claims Refined**: Softened claims in README regarding subscription-less motion telemetry, doorbell chime suppression, and cloud DVR endpoints to indicate they are reported or reverse-engineered rather than physically tested. Restored observational qualifier on cloud REST shadow motion behavior.

## [0.1.5] - 2026-10-17

### Added
- **Route Pinning Tests**: Added `tests/test_routes.py` with table-driven assertions pinning core HTTP routes and methods against Android APK constants (`ObotApi.java`).
- **Lock OTP Payloads & Responses**: Updated `generate_lock_otp` to send an empty JSON array (`[]`) matching the Android app when options are omitted, and safely handle array response structures (`{"raw": [...]}`).

### Changed
- **Experimental Lock Methods**: Labeled `QuboLock.revoke_guest_otp` / `QuboClient.revoke_lock_otp` as experimental / unverified (route is not present in the Android app; behavior on physical locks unknown). Labeled `validity_minutes` in `generate_lock_otp` as experimental (not sent by Android app).

### Fixed
- **Bulk Shadows Route**: Restored `PATH_GET_ALL_SHADOWS` to `/unit-entity-management/api/v1/sp/{sp}/devices/shadow` (`GET_DEVICE_SHADOW` in APK; the `/units/{unit_uuid}` variant does not exist in the app).

### Documentation
- **Hardware Matrix**: Corrected matrix to distinguish RTSPS live stream Start (hardware verified) from Stop (route verified only), and documented lock testing scope.
- **Lock Examples**: Moved lock OTP revocation out of the main gateway example into an explicit "Experimental" subsection with warnings.

> **Note**: Reconnect and auth-failure handling verified against a local Mosquitto broker. MQTT connect/auth/subscribe and camera events tested on a real Qubo camera. Lock events (`lockControl`) and live token-expiry behavior remain untested.

## [0.1.4] - 2026-10-17

### Fixed
- **Command Write Path (`PUT`)**: Updated `QuboClient.send_command` and `update_shadow_attribute` from HTTP `POST` to `PUT`, matching the official Qubo Android app Retrofit specifications.
- **Plaintext Response Parsing**: Enhanced `QuboClient.request` to parse plaintext `"SUCCESS"` responses without raising `json.JSONDecodeError`.
- **Parameter Validation**: Removed `"default"` string coercion for missing `unit_uuid` and `entity_uuid`; explicit UUID validation is now enforced to prevent invalid backend requests, raising `ValueError` if omitted.
- **Bulk Shadows Route**: Updated `QuboClient.get_all_shadows` to use HTTP `POST` with unit scoping support on `/units/{unit_uuid}/devices/shadow`.
- **Device Events Route**: Corrected `PATH_DEVICE_EVENTS` to point to `/control-monitor/api/v1/sp/{sp}/device/{device_uuid}/event`.
- **Session Refresh Lifecycle**: Invalidate expired session tokens on HTTP 400/401/403 refresh rejections to prevent infinite retry loops on stale tokens, and support `refresh_token` alias in refresh payloads.

## [0.1.3] - 2026-10-17

### Added
- **`QuboMqttListener` / `QuboMqttEvent`** (optional extra: `pip install "qubopy[mqtt]"`): Real-time events from `/monitor/{unit}/#` using user UUID and access token as broker credentials; automatic unit discovery or explicit `unit_uuids`; `add_event_listener(...)` with optional `device_uuid` and `service` filters; `seed_state()` from REST v2 shadow; `wait_subscribed()`; `on_auth_failure` callback; automatic reconnect with token refresh and bounded backoff; and sensitive key redaction in debug logs. Subscribes to `/monitor` only.
- **v2 Device Shadow Reads**: Added `QuboClient.get_device_shadow_v2(...)`; `QuboLock.fetch_live_lock_state` and `fetch_live_battery` (parsed against known lock states, timestamps normalized to milliseconds, battery clamped 0–100); and `QuboLock.last_lock_state_timestamp`.
- **Telemetry & Event Endpoints**: Added `get_device_events`, `get_ooi_events`, `get_lock_events`, `generate_lock_otp` / `QuboLock.generate_guest_otp`, `get_plug_energy_history` / `QuboPlug.get_energy_history`, `get_device_storage` / `QuboCamera.get_storage_info`, and `get_purifier_pm25_insights` / `QuboAirPurifier.get_pm25_insights`.
- **Camera Streaming**: Added `QuboClient.stop_live_stream` / `QuboCamera.stop_stream` implementing cloud stream session teardown via `DELETE /stream-manager/api/v2/...`, and `LiveStreamUrl` (a `str` subclass retaining `app_session_id` and `instance_id` without breaking standard string usage).
- **Experimental Local P2P Streaming**: Added `QuboClient.initiate_p2p_call` (marked unverified on physical hardware).
- **CLI Logging**: Added `-v` and `--debug` verbose logging flags to the CLI.
- **Testing & Verification**: Added real Mosquitto broker live test suite in `tests/test_mqtt_live.py` and integrated `mypy` with `pydantic.mypy` into GitHub Actions CI.

### Changed
- `QuboClient.get_live_stream_url` and `QuboCamera.start_stream` now return `LiveStreamUrl` instead of a plain `str` (subclasses `str` for 100% backward compatibility).
- `TokenPayload.mqtt_password` / `QuboAuth.mqtt_password`: Preserved if present in cloud login responses, but unverified on physical hardware and not used by `QuboMqttListener` (which authenticates using the account JWT access token).
- Internal model instantiations in `qubopy.auth` and `qubopy.client` now use standard Python field names instead of JSON aliases.

### Removed
- **`PATH_MQTT_CREDENTIALS`**: Removed from `const.py`. The endpoint pointed to the app's *remove MQTT connection* (`DELETE`) route rather than credentials, as the MQTT broker authenticates directly with the user UUID and JWT access token. Callers importing this constant must remove it.

### Fixed
- **MQTT Network Loop on Reconnect**: Ensured Paho's network loop restarts (`mqttc.loop_start()`) when reconnecting after socket closure.
- **Thread-Safe Event Loop Signaling**: Dispatched `_subscribed_event.set()` and `.clear()` via `loop.call_soon_threadsafe(...)` from Paho's network thread, preventing `wait_subscribed()` from blocking for the full timeout.
- **Multi-Unit SUBACK Tracking**: Accurately track subscription completion across multiple unit topic subscriptions.
- **Documentation**: Corrected MQTT topic hierarchies (`/monitor/{unit}/#` and `/control/{unit}/{device}/{service}`), clarified token-based authentication, noted broker rejection of `/config/...`, and added a Verification Status table.

> **Note**: Reconnect and auth-failure handling verified against a local Mosquitto broker. MQTT connect/auth/subscribe and camera events tested on a real Qubo camera. Lock events (`lockControl`) and live token-expiry behavior are untested.

## [0.1.2] - 2026-10-12

### Fixed
- **Profile Email Selection**: Fixed `--account-uuid` profile email selection in CLI and auth workflows.
- **Secret Masking**: Masked tokens in `qubopy tokens --json` by default unless `--show-secrets` is supplied.
- **Package Distribution**: Added `MANIFEST.in` to bundle `tests/conftest.py` in source distributions, and added sdist build/test verification step in CI.

## [0.1.1] - 2026-10-11

### Fixed
- **Packaging**: Corrected package data definitions and CLI entry points.
- **Documentation**: Updated README with session caching instructions.

## [0.1.0] - 2026-10-11

### Added
- Initial release of `qubopy`: asynchronous client library and local BLE enabler for Qubo smart home devices.
- Cloud REST client, device abstractions (Air Purifier, Camera, Light, Lock, Plug, Sensor), BLE lock key extraction, and MQTT event listener.
