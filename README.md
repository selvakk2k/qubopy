# Qubo Python Client Library & BLE Enabler (`qubopy`)

<p align="center">
  <a href="https://pypi.org/project/qubopy/"><img src="https://img.shields.io/pypi/v/qubopy?style=flat-square" alt="PyPI version"></a>
  <a href="https://pypi.org/project/qubopy/"><img src="https://img.shields.io/pypi/pyversions/qubopy?style=flat-square" alt="Python Version"></a>
  <a href="https://github.com/selvakk2k/qubopy/releases"><img src="https://img.shields.io/github/v/release/selvakk2k/qubopy?style=flat-square" alt="Release"></a>
  <a href="https://github.com/selvakk2k"><img src="https://img.shields.io/badge/AI%20Assisted-Antigravity%20%7C%20Claude%20%7C%20CodeRabbit-blueviolet?style=flat-square" alt="AI-Assisted"></a>
  <a href="https://aiattribution.github.io/interpret-attribution"><img src="https://img.shields.io/badge/AI%20Attribution-AIA%20PAI%20Nc%20Hin-orange?style=flat-square" alt="AI Attribution"></a>
</p>

An asynchronous Python client library and local Bluetooth Low Energy (BLE) credential extraction utility for Qubo smart home devices.

---

## Table of Contents

- [Overview](#overview)
- [Hardware Compatibility Matrix](#hardware-compatibility-matrix)
- [Installation & CLI Access](#installation--cli-access)
  - [1. From PyPI (Recommended)](#1-from-pypi-recommended)
  - [2. From Source or GitHub Release](#2-from-source-or-github-release)
- [Authentication & Account Guidelines](#authentication--account-guidelines)
- [Quick Start](#quick-start)
  - [1. Authentication & Client Setup (Hardware Verified)](#1-authentication--client-setup--hardware-verified)
  - [2. Smart Plugs - HSP Series (API Modeled)](#2-smart-plugs-hsp-series--api-modeled--untested)
  - [3. Air Purifiers - HPH Series (API Modeled)](#3-air-purifiers-hph-series--api-modeled--untested)
  - [4. Smart Lighting - HLB Series (API Modeled)](#4-smart-lighting-hlb-series--api-modeled--untested)
  - [5. Cameras & Doorbells - HCP / HCD Series (Hardware Verified)](#5-cameras--doorbells-hcp--hcd-series--hardware-verified)
    - [Controls & Diagnostics](#a-controls--diagnostics)
    - [Video Streaming Pathways (RTSPS & P2P UDP)](#b-video-streaming-pathways)
    - [Downstream go2rtc Configuration](#c-downstream-go2rtc-configuration)
  - [6. Dashcams - HCA Series (Hardware Verified)](#6-dashcams-hca-series--hardware-verified)
  - [7. Smart Door Locks - HLM / HLW Series](#7-smart-door-locks-hlm--hlw-series)
    - [Method A: Cloud Gateway Unlock (Hardware Verified)](#method-a-cloud-gateway-unlock-hardware-verified)
    - [Method B: Local BLE Key Export & ESPHome Configuration (Experimental)](#method-b-local-ble-key-export--esphome-configuration-experimental)
  - [8. Security & Climate Sensors - HDS / HGS / HDT Series (API Modeled)](#8-security--climate-sensors-hds--hgs--hdt-series--api-modeled--untested)
- [Command Line Interface (CLI)](#command-line-interface-cli)
  - [Session & Token Management](#session--token-management)
- [Cloud MQTT Broker & Real-Time Telemetry](#cloud-mqtt-broker--real-time-telemetry)
  - [Verification Status](#4-verification-status)
- [Contributing & Testing](#contributing--testing)
- [Credits & License](#credits--license)

---

## Overview

The Qubo smart home ecosystem consists of two distinct communication models:

1. **Wi-Fi Appliances (Cloud Managed)**: Smart Plugs, Air Purifiers, Smart Bulbs, and Security Cameras connect outbound to Qubo cloud services over TLS REST and MQTT. `qubopy` interacts with Qubo's cloud REST gateway (`srvcapp.platform.quboworld.com`) to discover units, retrieve shadow states, and dispatch control commands.
2. **Bluetooth Smart Locks (Dual-Path Control)**: Qubo smart door locks (`HLM`/`HLW` series) operate via Bluetooth Low Energy without an integrated Wi-Fi radio. They can be actuated remotely through an in-home Qubo gateway bridge (Video Doorbell Pro or Smart Camera) or integrated locally by extracting offline cryptographic credentials (`dbtauthkey`) for ESP32 Bluetooth Proxies.

---

## Hardware Compatibility Matrix

| Series | Category | Example Models | Functions & Sensors | Integration Mode | Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Auth** | Cloud Session | N/A | Email + Password, Phone SMS OTP | Cloud REST (`/user/login?system=CS`, `/phone/verify`, `/user/emailprofile/login`) | `✅ Hardware Verified` |
| `HCP` / `HCO` | Cameras | `HCP01`–`HCP19`, `HCO04`–`HCO07` | Cloud RTSPS Live Stream (Start: `✅ Hardware Verified` / Stop: `⚠️ Route Verified`), Privacy Mask, Siren, Motion Status, Storage Diagnostics | Cloud REST + Local RTSP / P2P | `✅ Hardware Verified` |
| `HCD` | Doorbells | `HCD01`, `HCD04` | Ring Event, Chime, RTSP Stream / LAN P2P | Cloud REST + Local RTSP / P2P | `✅ Hardware Verified` |
| `HCA` | Dashcams | `HCA08B`, Smart Dashcam Pro | In-Car Wi-Fi AP Credentials, Parking Mode, Speed Warning | Cloud REST | `✅ Hardware Verified` |
| `HLM` / `HLW` | Door Locks | `HLM01`–`HLM10`, `HLR01`, `HLW01` | Remote Unlock, Live State/Battery Query (v2 route: verified via downstream integration), Guest OTP PIN (`⚠️ Route Verified`), Revoke OTP (`⚠️ Experimental`), Offline BLE Key Export | Cloud Gateway / Local BLE | Gateway: `✅ Hardware Verified`<br>BLE / OTP: `⚠️ Experimental` |
| `HSP` | Smart Plugs | `HSP01` (16A), `HSP02` (10A), `HSP10` | Switch, Voltage, Current, Active Power (W), Energy (kWh) | Cloud REST | `⚠️ API Modeled` |
| `HPH` | Air Purifiers | `HPH01`–`HPH08` (Q200 to Q1000) | Fan Speed, Presets (Auto/Sleep/AI Sense), PM2.5, Filter Life, Child Lock | Cloud REST + MQTT | `✅ Hardware Verified` |
| `HLB` | Smart Lighting | `HLB01`, `HLB10` | State, Brightness, RGB Color, White Temperature | Cloud REST | `⚠️ API Modeled` |
| `HDS` / `HGS` | Security | `HDS01` (Contact), `HGS01` (Gas), `HSA01` (Smoke) | Binary Alarms, Battery Telemetry | Cloud REST | `⚠️ API Modeled` |
| `HDT` | Climate | `HDT01` | Temperature (°C), Humidity (%) | Cloud REST | `⚠️ API Modeled` |

---

## Installation & CLI Access

### 1. From PyPI (Recommended)

Install the library directly using `pip`:

```bash
pip install qubopy
```

Once installed, the CLI is available as both a direct executable and a Python module:

```bash
# Using the console entry point
qubopy --help

# Using the Python module runner
python -m qubopy --help
```

### 2. From Source or GitHub Release

If building from source or testing a GitHub release archive:

```bash
# Clone the repository
git clone https://github.com/selvakk2k/qubopy.git
cd qubopy

# Install in editable mode
pip install -e .

# Run the CLI
python -m qubopy --help
```

---

## Authentication & Account Guidelines

`qubopy` supports two authentication pathways provided by Qubo cloud services, both yielding continuous sessions with automatic token refresh:

### 1. Email and Password (Continuous Session)
* **Session Lifecycle**: Continuous. Qubo returns an `accessToken` (1 hour validity; `exp: 3600s`) along with a server-issued `refreshToken` (180 days / 6 months validity; `exp: 15552000s`).
* **Automatic Renewal**: `qubopy` proactively refreshes the access token before expiration using `POST /auth/refresh`, preserving the static 180-day refresh token across renews. Observed on an email account over 3 consecutive hourly refresh cycles without token rotation, backed by an invalidation guard on HTTP 400/401/403.
* **Target Use Case**: Recommended for unattended background polling in Home Assistant and automated scripts for email-registered accounts.

### 2. Phone Number and SMS OTP (Continuous Session)
* **Session Lifecycle**: Continuous. Upon verifying the SMS OTP (`/phone/verify`), `qubopy` automatically exchanges the temporary verification token via profile login (`/sms/api/v1/sp/{sp}/user/emailprofile/login`) to mint an `accessToken` (1 hour validity) and a long-lived `refreshToken` (~180 days validity), matching the official Qubo mobile app workflow.
* **Account Linkage & Multi-Account Selection**: If a phone number is linked to multiple account profiles, `qubopy` prompts for interactive profile selection (or accepts `--profile-index` / `--account-uuid`). If only one profile is associated, it is selected automatically.
* **Continuous Automation**: Because phone OTP logins establish full continuous sessions with refresh tokens, phone-registered accounts can be used seamlessly in Home Assistant and background daemons without recurring SMS prompts.
* **Provisioning & Local Extractor**:
  * Extracting offline BLE smart lock keys via `qubopy export-ble-keys` for 100% local ESPHome/BLE control without cloud dependence.
  * Exporting in-car Wi-Fi AP SSID and passwords via `qubopy dashcam-wifi` for direct dashcam connectivity.
  * Device discovery and live stream testing.

> [!IMPORTANT]
> **Account Credential Routing Guidelines**:
> - **Account Type Separation**: Qubo strictly routes authentication based on the registration method:
>   - Accounts created via **email** authenticate using `qubopy login --email <email>` (continuous session with automatic refresh tokens).
>   - Accounts created via **phone number** authenticate using `qubopy login-phone --phone <number>` and `qubopy verify-otp`.
>   - Attempting to use email and password credentials on an account registered strictly with a phone number will be rejected by Qubo with `HTTP 400: ERR_SM_002 - Invalid user`.
> - **Phone Number Re-use is Permitted**: When registering a new email account, the Qubo app will prompt for a phone number for SMS verification during onboarding. You **can** safely provide the exact same mobile phone number that was used for your mobile account. Login will continue to work seamlessly with your email ID and password.

> [!WARNING]
> **Mobile App Session Revocation**: When you sign in via `qubopy`, the active session is visible in the official Qubo mobile app under **Account -> Logged In Devices** with the label `Qubopy` (or your custom `--device-name`).
> Tapping **[Logout]** next to this entry in the mobile app immediately revokes the session on Qubo servers, requiring you to re-authenticate.

> [!NOTE]
> **Operating System File Permissions**: On Linux and macOS, session cache files (`~/.qubopy_session.json`, `~/.qubopy_otp_pending.json`) and device identifiers are created with POSIX `0o600` mode (read/write by owner only). The session cache stores active authentication tokens and the associated account email address. Because Windows NTFS does not enforce POSIX permission bits, Windows users should ensure these files remain within their private user profile directory (`%USERPROFILE%`).

---

## Quick Start

### 1. Authentication & Client Setup (`✅ Hardware Verified`)

Authenticate using either your email and password or phone SMS OTP. Developers can pass an optional `device_attribute` parameter to set the friendly device label shown in the official Qubo mobile app:

#### Method A: Email and Password Login

```python
import asyncio
from qubopy import QuboAuth, QuboClient


async def main():
    auth = QuboAuth()
    await auth.login_with_email(
        "<email>",
        "<password>",
        device_attribute="Home Assistant",  # Optional: custom label in Qubo app (default: "Qubopy")
    )

    async with QuboClient(auth) as client:
        devices = await client.get_all_devices()
        for dev in devices:
            print(f"- {dev.name} ({dev.model}) [{dev.device_id}]")


asyncio.run(main())
```

#### Method B: Phone SMS OTP Login

```python
import asyncio
from qubopy import QuboAuth, QuboClient


async def main():
    auth = QuboAuth()
    res = await auth.request_phone_otp(
        "<phone_number>",
        isd_code="+91",
        device_attribute="Home Assistant",
    )
    await auth.verify_phone_otp(
        "<phone_number>",
        "<otp_code>",
        session_uuid=res["uuid"],
    )

    async with QuboClient(auth) as client:
        devices = await client.get_all_devices()
        for dev in devices:
            print(f"- {dev.name} ({dev.model}) [{dev.device_id}]")


asyncio.run(main())
```

---

### 2. Smart Plugs (HSP Series) (`⚠️ API Modeled / Untested`)

*Note: Telemetry fields and power controls are modeled from APK application metadata. Community testing with physical smart plugs is welcome.*

```python
from qubopy.devices import QuboPlug


# Assuming 'plug' is an instance of QuboPlug from get_all_devices()
async def operate_plug(plug: QuboPlug):
    # Switch the plug relay on or off
    await plug.turn_on()
    # await plug.turn_off()

    # Fetch latest telemetry from cloud shadow
    await plug.refresh()
    print(f"Status      : {'ON' if plug.is_on else 'OFF'}")
    print(f"Power       : {plug.power_watts} W")
    print(f"Voltage     : {plug.voltage} V")
    print(f"Current     : {plug.current} A")
    print(f"Energy Meter: {plug.energy_kwh} kWh")

    # Query historical energy consumption ('hour', 'day', 'month', 'overall')
    history = await plug.get_energy_history(period="day")
    print(f"Energy History: {history}")
```

---

### 3. Air Purifiers (HPH Series) (`⚠️ API Modeled / Untested`)

*Note: Speed controls, presets, and sensor readings are modeled from APK application metadata. Community testing with physical air purifiers is welcome.*

> [!TIP]
> **Live PM2.5 Sampling (`aqiRefresh`)**:
> On HPH series purifiers (such as the Q200), the appliance samples air quality continuously, but only reports updated PM2.5 telemetry while prompted by the mobile app or MQTT. Publishing an `aqiRefresh` command over MQTT via `await listener.publish_service_command(device_uuid=purifier.device_id, service="aqiRefresh", command="refresh", unit_uuid=purifier.unit_id)` unfreezes reported values and triggers real-time telemetry updates on `/monitor/{unit_uuid}/{device_uuid}/aqiStatus`.

```python
from qubopy.devices import QuboAirPurifier


async def operate_purifier(purifier: QuboAirPurifier):
    # Power controls
    await purifier.turn_on()
    # await purifier.turn_off()

    # Set fan speed (1 to 3) and preset mode ('auto', 'sleep', 'manual')
    await purifier.set_fan_speed(2)
    await purifier.set_mode("auto")

    # Lock physical buttons on the appliance
    await purifier.set_child_lock(True)

    # Read live status and sensor values
    await purifier.refresh()
    print(f"Running     : {purifier.is_on}")
    print(f"Fan Speed   : {purifier.fan_speed}")
    print(f"Mode        : {purifier.mode}")
    print(f"Child Lock  : {purifier.is_child_lock_on}")
    print(f"PM2.5       : {purifier.pm25} ug/m3")
    print(f"Filter Life : {purifier.filter_life_percent}%")

    # Daily PM2.5 particulate history
    insights = await purifier.get_pm25_insights()
    print(f"Daily PM2.5 Insights: {insights}")
```

---

### 4. Smart Lighting (HLB Series) (`⚠️ API Modeled / Untested`)

*Note: Lighting state, dimmer, and RGB/CCT attributes are modeled from APK application metadata. Community testing with physical smart bulbs is welcome.*

```python
from qubopy.devices import QuboLight


async def operate_light(light: QuboLight):
    # Turn on with custom brightness (0-100) and RGB color tuple
    await light.turn_on(brightness=80, rgb=(255, 140, 0))

    # Tune white color temperature (accepts set_color_temp or set_color_temp_kelvin)
    await light.set_color_temp_kelvin(3000)

    # Individual property setters
    await light.set_brightness(50)
    await light.set_rgb(0, 255, 128)
    # await light.turn_off()

    # Read current state
    await light.refresh()
    print(f"Status      : {'ON' if light.is_on else 'OFF'}")
    print(f"Brightness  : {light.brightness}%")
    print(f"Color Temp  : {light.color_temp_kelvin} K")
    print(f"RGB Color   : {light.rgb_color}")
```

---

### 5. Cameras & Doorbells (HCP / HCD Series) (`✅ Hardware Verified`)

Qubo security cameras (`HCP` / `HCO` series) and video doorbells (`HCD` series) provide motorized PTZ controls, privacy shutters, deterrent sirens, AI detection telemetry, and these streaming mechanisms:
1. **Cloud Wowza RTSPS**: Remote, single-consumer streaming via Qubo cloud (`camera.start_stream()`).
2. **App Stream (P2P / Relay)**: The Qubo app's own encrypted route, with sound, on the local network or through Qubo's relay (`camera.open_app_stream()`).
3. **Firmware RTSP Capability Query**: Diagnostic check for camera RTSP support (`camera.get_rtsp_info()`).

#### A. Controls & Diagnostics

```python
from qubopy.devices import QuboCamera


async def operate_camera(camera: QuboCamera):
    # Privacy shutter and deterrent siren controls
    await camera.set_privacy_mode(True)
    await camera.set_siren(False)

    # PTZ motor control (pan, tilt) and motion tracking for 360 models
    await camera.pan_tilt(x=0, y=-50)
    await camera.set_motion_tracking(True)

    # Night vision mode ('true', 'false', 'auto')
    await camera.set_night_mode("auto")

    # Read live status, AI detections, and network diagnostics
    await camera.refresh()
    print(f"Privacy Mode    : {camera.is_privacy_mode_on}")
    print(f"Motion Detected : {camera.is_motion_detected}")
    print(f"Person Detected : {camera.is_person_detected}")
    print(f"PTZ Position    : {camera.pan_tilt_position}")
    print(f"LAN IP Address  : {camera.lan_ip_address}")
    print(f"Wi-Fi Signal    : {camera.wifi_rssi} dBm ({camera.wifi_ssid})")

    # Fetch event timeline ('v2' for metadata, 'v3' for direct clip download links)
    events = await camera.get_events(version="v2", limit=10)
    print(f"Recent events count: {len(events)}")

    # Fetch Object of Interest (OOI) motion detection events
    ooi_events = await camera.get_ooi_events(limit=10)
    print(f"Recent OOI detections: {len(ooi_events)}")

    # Inspect SD card storage status and capacity
    storage = await camera.get_storage_info()
    print(f"Storage Status: {storage.get('status')}")
    print(f"Free Storage  : {camera.sd_storage_free_mb} MB / {camera.sd_storage_total_mb} MB")
```

#### B. Storage Architecture & Motion Event Prerequisites

Understanding the separation between real-time telemetry, local MicroSD card recording, and cloud storage:

* **Real-Time Motion & Telemetry Delivery**:
  * Real-time motion and person detection events are pushed live to `/monitor/{unit_uuid}/{device_uuid}/#` on `ooiService` or `motionDetection`.
  * Connecting and authenticating to the MQTT broker was verified on real hardware without an active cloud subscription; whether real-time motion telemetry packets are pushed without a subscription is reported but not independently verified.
  * Examined device shadows do not expose persistent motion trigger state; clients subscribe via `QuboMqttListener` to receive real-time motion events.

* **Video Doorbell Motion Configuration (`vdbTriggerEventType`)**:
  * Qubo Video Doorbells (`HCD` series) include a `vdbTriggerEventType` setting. Based on application disassembly, setting this to `"doorbellPressed"` is reported to fire events only on physical chime button presses while suppressing PIR motion packets, but this behavior has not been independently verified on physical hardware.
  * To receive motion/person detection events from a Video Doorbell over MQTT, users can open the official Qubo mobile app (**Doorbell Settings -> Detection Settings**) and enable **Person Detection** or **Motion Detection**.

* **MicroSD Card Storage vs Cloud DVR Endpoints**:
  * `camera.get_events()`, `get_device_events()`, and `get_ooi_events()` query the **Cloud DVR (AWS S3)** storage service. These REST endpoints are reported to return 0 events on accounts without an active paid cloud recording subscription.
  * Cameras and doorbells with a MicroSD card installed record high-definition event clips locally. SD card capacity and status can be inspected using `camera.get_storage_info()`. Playback of SD card video in the mobile application is streamed directly from the camera via local P2P/RTSP rather than through the cloud REST API.

#### C. Video Streaming Pathways

##### 1. Cloud Wowza RTSPS Streaming (`camera.start_stream()`)

Cloud Wowza RTSPS provides remote video access without requiring direct LAN reachability or open inbound ports. Each stream session is authenticated with an ephemeral token:

```python
# Mint an authenticated cloud RTSPS streaming URL ('high' or 'low')
# Returns a LiveStreamUrl (str subclass) carrying app_session_id and instance_id
stream_url = await camera.start_stream(quality="high")
print(f"RTSPS Stream URL: {stream_url}")
# Format: rtsps://wowza.platform.quboworld.com:443/live/<device_id>?token=<ephemeral_token>

# Tear down the cloud stream session when playback completes
await camera.stop_stream()
```

> [!NOTE]
> **Stream Playback & Transport Requirements**:
> - **VLC / ffplay (TCP Transport Required)**: Qubo's cloud Wowza relay on port 443 requires TCP interleaved transport. VLC defaults to UDP for RTSP, which fails to connect. Pass `--rtsp-tcp` when opening the stream:
>   ```bash
>   vlc --rtsp-tcp "<stream_url>"
>   ffplay -rtsp_transport tcp "<stream_url>"
>   ```
> - **Web Browsers**: Browsers and HTML5 video players do not natively support `rtsps://` streams. To view the stream in a browser or dashboard, use a translation proxy like [go2rtc](https://github.com/AlexxIT/go2rtc) or WebRTC.
> - **Paired Mobile Device Authorization**: The cloud stream manager requires a registered mobile app device ID (`userAppID`) attached to the account. `camera.start_stream()` and `qubopy stream` automatically detect and supply the account's registered mobile device ID, which can also be overridden via `user_app_id`.
> - **Single-Consumer Sessions & Session Duration**: Cloud Wowza URLs are single-consumer sessions and Qubo's cloud relay closes each individual RTSPS session after a few minutes (~2–5 minutes). Opening the stream in another player also terminates any active session using the same token. For continuous playback, use `qubopy stream --pipe` (which automatically re-mints fresh URLs on EOF and pipes MPEG-TS via `ffmpeg`), or invoke `await camera.stop_stream()` when playback ends to release server-side resources.
> - **Video Doorbells (`HCD` series)**: Doorbells support cloud Wowza RTSPS identical to cameras, but operate on a duty cycle—the doorbell stops transmitting video when idle, which causes players to disconnect when there is no active event. For direct local media transport over P2P UDP, an alternative pathway is also available (see Method 2 below and `ha-qubo`'s go2rtc client), which negotiates initial session signaling via the cloud before streaming media directly over local UDP.

##### 2. App Stream over P2P or Relay (`camera.open_app_stream()`)

The Qubo mobile app does not use the cloud RTSPS stream. It opens a P2P session, and the camera sends encrypted media straight to the viewer or, from another network, through Qubo's relay. `open_app_stream()` connects the same way, so it keeps working while RTSPS sessions are refused with `ERR_STM_003`.

```bash
pip install 'qubopy[app-stream]'  # adds PyAV, cryptography and paho-mqtt
qubopy stream --route app --pipe | ffplay -f mpegts -
```

```python
async with camera.open_app_stream(quality="high") as stream:
    async for chunk in stream:  # MPEG-TS bytes: original video plus AAC sound
        output.write(chunk)
    print(stream.stats)  # path, codec and packet counts
```

Iteration ends when the camera stops sending; open a new stream to continue. `qubopy stream --route app --pipe` reconnects by itself. Connection and session failures raise `QuboStreamError` (whose `reason` is a fixed label such as `no_connection` or `viewer_limit`), expired logins raise `QuboAuthError`, and missing optional dependencies raise `ImportError`.

* **Session**: `POST /stream-manager/api/v3/sp/{sp}/unit/{unit_uuid}/device/{device_uuid}/p2p` returns a session ID, AES-128 key, IV and relay address. `PUT` on the same path releases it.
* **Call**: `p2pCall` passes the viewer's local and relay addresses to the camera, which answers over MQTT with `p2pCallStarted`. `endP2pCall` hangs up.
* **Connection checks**: STUN-like messages with Qubo's own magic cookie `0x244A2112`, signed with HMAC-SHA1 under the session key.
* **Media**: RTP encrypted with AES-128-GCM. Payload type `96` is video (H.265 on HCP01) and `97` is 16 kHz mono AAC.

> [!NOTE]
> - **Verification**: The route is verified on an HCP01 through the relay, in the [HA-Qubo-HCP01](https://github.com/AryanKedare/HA-Qubo-HCP01) Home Assistant integration, which uses the same implementation. Direct connections on the camera's own network, and other models, are untested.
> - **Session limit**: Opening about three sessions within 30 seconds returns `ERR_STM_019`. Closed sessions still count for about half a minute.
> - **Talkback** is not supported.

`camera.initiate_p2p_call()` (`⚠️ Experimental`) remains available for custom receivers. It only sends the call offer; receiving, decrypting and closing the session are up to the caller:

```python
# Negotiate local P2P session directly to your media receiver (e.g. Home Assistant or go2rtc server)
session = await camera.initiate_p2p_call(
    local_ip="192.168.1.50",  # IP address of receiver
    local_port=49700,  # Listening UDP port on receiver
    quality="high",  # "high" (1080p/2K) or "low" (360p)
)

print("P2P Session Initiated:")
print(f"  Session ID  : {session['session_id']}")
print(f"  AES Key Hex : {session['aes_key_hex']}")
print(f"  AES IV Hex  : {session['aes_iv_hex']}")
print(f"  Target UDP  : {session['local_ip']}:{session['local_port']}")
print(f"  Quality     : {session['quality']}")
```

##### 3. Diagnostic RTSP Capability Query (`camera.get_rtsp_info()`)

Queries the camera's static firmware RTSP configuration endpoint:

```python
stream_info = await camera.get_rtsp_info()
if stream_info.is_supported:
    print(f"Firmware RTSP URL : {stream_info.stream_url}")
    print(f"Username          : {stream_info.username}")
```

#### D. Downstream go2rtc Configuration

`go2rtc` can consume Qubo camera feeds for rebroadcasting into Home Assistant, WebRTC, and RTSP restreaming:

```yaml
# go2rtc.yaml
streams:
  # Option A: Continuous Cloud RTSPS Stream via qubopy --pipe (auto-remints on Wowza EOF)
  qubo_camera_cloud:
    - exec:python3 -m qubopy stream --pipe --device-id <device_uuid> --quality high

  # Option B: App stream (needs qubopy[app-stream]; reconnects by itself)
  qubo_camera_app:
    - exec:python3 -m qubopy stream --route app --pipe --device-id <device_uuid> --quality high

  # Option C: Local P2P via FFmpeg Pipe (UDP receiver daemon)
  qubo_camera_local:
    - "exec:ffmpeg -protocol_whitelist file,crypto,udp,rtp -i pipe:0 -c copy -f rtsp {output}"
```

---

### 6. Dashcams (HCA Series) (`✅ Hardware Verified`)

Query in-car Wi-Fi AP credentials, parking monitoring status, and overspeed alerts directly from the cloud shadow (even while the vehicle is parked and unpowered):

```python
from qubopy.devices import QuboDashcam


# Assuming 'dashcam' is an instance of QuboDashcam from get_all_devices()
async def inspect_dashcam(dashcam: QuboDashcam):
    # Configure dashcam settings remotely via cloud shadow
    await dashcam.set_parking_monitoring(True)
    await dashcam.set_overspeed_limit(100)  # km/h
    await dashcam.set_audio_recording(True)

    # Read status, Wi-Fi credentials, and telemetry
    await dashcam.refresh()
    print(f"Dashcam Name    : {dashcam.name} ({dashcam.model})")
    print(f"Serial Number   : {dashcam.serial_number}")
    print(f"In-Car Wi-Fi AP : {dashcam.wifi_ap_ssid}")
    print(f"WPA2 Password   : {dashcam.wifi_ap_password}")
    print(f"Loop Recording  : {dashcam.is_recording}")
    print(f"SD Card Status  : {dashcam.sd_card_status}")
    print(f"Parking Mode    : {'Enabled' if dashcam.is_parking_monitoring_on else 'Disabled'}")
    print(f"Audio Recording : {'Enabled' if dashcam.is_audio_recording_on else 'Disabled'}")
    print(f"Speed Warning   : {dashcam.overspeed_limit} {dashcam.speed_unit}")
```

---

### 7. Smart Door Locks (HLM / HLW Series)

Qubo smart door locks support two distinct integration strategies:

#### Method A: Cloud Gateway Unlock (`✅ Hardware Verified`)
Actuates the lock via an in-home Qubo gateway bridge (such as a Video Doorbell Pro or Smart Camera). Verified on physical hardware with live bolt movement:

```python
from qubopy.devices import QuboLock


async def unlock_door(lock: QuboLock):
    # Check if an in-home RF/BLE gateway bridge is active
    if lock.is_gateway_accessible:
        print(f"Paired gateway ID: {lock.gateway_id}")
        result = await lock.unlock()
        print(f"Unlock result: {result}")
    else:
        print("Lock is in standalone Bluetooth mode; use local BLE key export.")

    # Read live real-time lock state & battery level from v2 deviceshadow
    live_state = await lock.fetch_live_lock_state()
    live_battery = await lock.fetch_live_battery()
    print(f"Live Lock State : {live_state} (is_locked: {lock.is_locked})")
    print(f"State Timestamp : {lock.last_lock_state_timestamp} ms")
    print(f"Live Battery    : {live_battery}% (cached: {lock.battery_percent}%)")

    # Generate temporary guest OTP PIN (app sends [] body by default)
    otp_resp = await lock.generate_guest_otp()
    print(f"Guest OTP Response: {otp_resp}")
```

#### Method B: Local BLE Key Export & ESPHome Configuration (`⚠️ Experimental`)

> [!CAUTION]
> **Untested / Experimental**: The BLE lock credential extraction, GATT definitions, and ESPHome templates below were derived from reverse-engineering the official mobile application. They have **not been tested or verified on physical smart lock hardware**. Testing and contributions from community members with physical locks are welcome.

> [!WARNING]
> **Cryptographic Key Security**: The extracted Bluetooth authentication key (`dbtauthkey`), offline key seed (`dbtoffkey`), and master admin passcode grant physical authorization to actuate the lock bolt. Treat these exported credentials with the same confidentiality as physical keys. Never commit exported credentials to public source control or paste them into unredacted issue reports.

##### 1. Exporting Offline BLE Credentials

Extract offline cryptographic parameters from the account shadow using Python or the CLI (`python -m qubopy export-ble-keys`):

```python
from qubopy.devices import QuboLock


async def export_lock_ble(lock: QuboLock):
    keys = await lock.get_ble_lock_keys()
    print("=== Qubo BLE Lock Credentials (Experimental) ===")
    print(f"Device Name   : {keys.device_name}")
    print(f"Bluetooth MAC : {keys.mac_address}")
    print(f"Auth Key      : {keys.auth_key}")
    print(f"Offline Key   : {keys.offline_key}")
    print(f"Admin PIN     : {keys.admin_pass}")
```

Key parameters extracted from account metadata:
* `dmac`: Physical Bluetooth MAC address.
* `dbtauthkey`: Cryptographic session key used during GATT handshake.
* `dbtoffkey`: Cryptographic seed for computing time-based offline passcodes.
* `dadminpass`: Master PIN code.

##### 2. GATT Services and Characteristics

* **Main GATT Service**: `0000fee0-0000-1000-8000-00805f9b34fb`
* **Auth / Write Characteristic**: `0000fee1-0000-1000-8000-00805f9b34fb`
* **Notify / State Characteristic**: `0000fee2-0000-1000-8000-00805f9b34fb`

##### 3. Experimental ESPHome Configuration

The following configuration demonstrates how an ESP32 board running ESPHome can listen to the lock's state characteristic and dispatch write commands:

```yaml
# Experimental ESPHome Configuration (Untested on Physical Lock Hardware)
# Requires an ESP32 board with Bluetooth Low Energy enabled

esp32_ble_tracker:

ble_client:
  - mac_address: "XX:XX:XX:XX:XX:XX"  # Replace with exported Bluetooth MAC (dmac)
    id: qubo_lock_ble

sensor:
  # Notify/State Characteristic for Lock Status & Battery Telemetry
  - platform: ble_client
    type: characteristic
    ble_client_id: qubo_lock_ble
    id: lock_state
    name: "Qubo Lock State"
    service_uuid: "0000fee0-0000-1000-8000-00805f9b34fb"
    characteristic_uuid: "0000fee2-0000-1000-8000-00805f9b34fb"
    notify: true

button:
  # Auth/Write Characteristic for Dispatching Local Handshake Packets
  - platform: template
    name: "Qubo Unlock (Experimental)"
    on_press:
      - ble_client.ble_write:
          id: qubo_lock_ble
          service_uuid: "0000fee0-0000-1000-8000-00805f9b34fb"
          characteristic_uuid: "0000fee1-0000-1000-8000-00805f9b34fb"
          # Payload requires AES handshake using exported dbtauthkey
          value: [0x00]
```

#### Method C: Guest Keypad OTP PINs (`⚠️ Experimental`)

> [!WARNING]
> **Experimental / Hardware Unverified**: Generating guest OTP PINs uses `POST .../lock/pin/otp` matching the official app's `GENERATE_OTP` route. The optional `validity_minutes` parameter is not present in the Android app. Revocation via `DELETE .../lock/pin/otp` is unverified (the official app exposes `DELETE_PINCODE` on individual pin IDs). Behavior on physical locks is unknown.

```python
async def manage_lock_otp(lock: QuboLock):
    # Generate temporary guest OTP PIN (server may return dict or array wrapped in {'raw': [...]})
    otp_resp = await lock.generate_guest_otp()
    print(f"Guest OTP Response: {otp_resp}")

    # Experimental: generate with custom expiration window in minutes
    custom_otp = await lock.generate_guest_otp(validity_minutes=30)
    print(f"Custom Expiry OTP Response: {custom_otp}")

    # Experimental: revoke an active guest OTP PIN
    revoke_resp = await lock.revoke_guest_otp(otp="123456")
    print(f"Revoke Response: {revoke_resp}")
```

---

### 8. Security & Environmental Sensors (HDS / HGS / HDT Series) (`⚠️ API Modeled / Untested`)

*Note: Security sensor alarms and environmental readings are modeled from APK application metadata. Community testing with physical sensors is welcome.*

```python
from qubopy.devices import QuboSensor


async def inspect_sensor(sensor: QuboSensor):
    await sensor.refresh()
    print(f"Sensor Name: {sensor.name} ({sensor.model})")

    # Security & Alarm Sensors (HDS Contact, HGS Gas, HSA Smoke)
    if sensor.is_contact_open is not None:
        print(f"Door / Window Open : {sensor.is_contact_open}")
    if sensor.is_gas_alarm:
        print("Gas Leak Alarm     : ACTIVE")
    if sensor.is_smoke_alarm:
        print("Smoke Alarm        : ACTIVE")

    # Climate Sensors (HDT Temperature & Humidity)
    if sensor.temperature_celsius is not None:
        print(f"Temperature        : {sensor.temperature_celsius} °C")
    if sensor.humidity_percent is not None:
        print(f"Relative Humidity  : {sensor.humidity_percent} %")

    # Sensor battery telemetry
    print(f"Battery Level      : {sensor.battery_percent}%")
```

---

## Command Line Interface (CLI)

`qubopy` provides a command-line interface for authenticating, testing, and inspecting device parameters:

```bash
# Authenticate using email and password (recommended: prompted interactively or set QUBO_PASSWORD)
python -m qubopy login --email <email>

# Authenticate with inline password (caution: leaks to shell history; not recommended on shared machines)
python -m qubopy login --email <email> --password <password>

# Authenticate with a custom device label shown in the Qubo mobile app
python -m qubopy login --email <email> --device-name <device_label>

# Authenticate using phone number and SMS OTP (interactive prompt with profile selector)
python -m qubopy login-phone --phone <phone_number> --isd +91

# Verify SMS OTP in a separate step (select profile by index or account UUID)
python -m qubopy verify-otp --otp <otp_code>
python -m qubopy verify-otp --otp <otp_code> --profile-index 1
python -m qubopy verify-otp --otp <otp_code> --account-uuid <user_uuid>

# Verify active session tokens, status, and expiration (aliases: 'session', 'dump-tokens')
python -m qubopy tokens
python -m qubopy tokens --show-secrets
python -m qubopy tokens --json

# List all units and paired devices (alias: 'devices')
python -m qubopy devices
python -m qubopy list-devices

# Mint live Wowza RTSPS stream URL for cameras & doorbells (auto-resolves unit-scoped userAppID)
python -m qubopy stream
python -m qubopy stream --device-id <camera_uuid> --quality high --user-app-id <mobile_id>

# Continuously stream MPEG-TS to stdout (auto-remints on Wowza EOF or media stall)
python -m qubopy stream --pipe | ffplay -f mpegts -
python -m qubopy stream --pipe --stall-timeout 15 --ffmpeg-bin /usr/bin/ffmpeg --format mpegts

# Stream over the Qubo app's own route, with sound (needs qubopy[app-stream])
python -m qubopy stream --route app --pipe | ffplay -f mpegts -
python -m qubopy stream --route app --pipe | vlc -

# Play the stream in VLC (TCP transport required) or ffplay
vlc --rtsp-tcp "<rtsps_url>"
ffplay -rtsp_transport tcp "<rtsps_url>"

# Fetch in-car Wi-Fi AP credentials (SSID and WPA2 password) for dashcam
python -m qubopy dashcam-wifi

# Export offline BLE credentials (MAC, auth key, offline key) for smart locks
python -m qubopy export-ble-keys
python -m qubopy export-ble-keys --device-id <lock_uuid>

# Cloud unlock smart lock via paired in-home gateway
python -m qubopy unlock --device-id <lock_uuid>

# Enable verbose debug logging for troubleshooting (prints server error codes and bodies)
python -m qubopy --debug login --email <email>
python -m qubopy --debug stream
python -m qubopy --debug devices
```

### Session & Token Management

After authenticating via `login` or `login-phone`, `qubopy` securely saves active session credentials to:
* **Windows**: `%USERPROFILE%\.qubopy_session.json`
* **Linux / macOS**: `~/.qubopy_session.json`

#### 1. Inspect Active Session State
Run `qubopy tokens` (or alias `qubopy session`) to view session type, account UUID, validity duration, and remaining minutes:
```bash
qubopy tokens
```
Output:
```text
=== Qubo Active Session Tokens ===
User UUID     : 00000000-0000-0000-0000-000000000000
Session Type  : Email (Continuous / Refreshable)
Token Status  : Active (59m 44s remaining)
Expires At    : 2026-10-12 08:25:50 UTC
Refresh Token : Present
Session File  : /home/user/.qubopy_session.json
-----------------------------------
Access Token  : eyJhbGciOiJIUzI...REDACTED
Refresh Token : eyJhbGciOi...REDACTED

Tip: Pass '--show-secrets' for unmasked tokens, or '--json' for full JSON export (masked by default).
```

#### 2. Export Raw Tokens for External Tools
To display complete unmasked tokens:
```bash
qubopy tokens --show-secrets
```

To export the raw session dictionary as clean JSON (tokens are masked by default unless `--show-secrets` is also passed):
```bash
qubopy tokens --json
qubopy tokens --json --show-secrets
```

#### 3. Direct Filesystem Access
You can also inspect or copy the raw JSON session file directly from the terminal:
```bash
# On Linux and macOS
cat ~/.qubopy_session.json

# On Windows (PowerShell)
Get-Content ~\.qubopy_session.json
```

#### 4. Reusing Stored Sessions in Python
Automation scripts do not need to re-authenticate on every execution. You can initialize `QuboAuth` and `QuboClient` directly using the stored session file:
```python
import asyncio
import json
from pathlib import Path
from qubopy import QuboAuth, QuboClient


async def main() -> None:
    # Read saved credentials
    session_path = Path.home() / ".qubopy_session.json"
    session_data = json.loads(session_path.read_text(encoding="utf-8"))

    # Initialize auth with saved tokens
    auth = QuboAuth()
    auth.set_tokens(
        access_token=session_data["accessToken"],
        refresh_token=session_data.get("refreshToken"),
        user_uuid=session_data.get("uuid", ""),
    )

    # Initialize client without re-authenticating
    async with QuboClient(auth) as client:
        devices = await client.get_all_devices()
        print(f"Discovered {len(devices)} device(s)")


if __name__ == "__main__":
    asyncio.run(main())
```

---

## Cloud MQTT Broker & Real-Time Telemetry

In addition to REST-based control, the Qubo platform operates an MQTT broker for real-time telemetry streaming and sub-second push notifications.

### 1. Broker Connection Parameters

* **Host**: `mqtt.platform.quboworld.com`
* **Port**: `8883`
* **Protocol**: TLS / SSL (`ssl://`)
* **Transport**: TCP over TLS with standard server certificate verification

### 2. User & Device Authentication (Hardware Verified)

> [!WARNING]
> **Client ID Collision Hazard**: MQTT brokers disconnect existing sessions when a duplicate Client ID connects. If you connect to the broker using `auth.device_id` (the identifier of your mobile phone), your mobile phone will be kicked off push notifications. Always use an independent, randomized Client ID for library or daemon sessions.

The Qubo MQTT broker authenticates using your account's JWT bearer access token:

* **Username**: The account user UUID (`auth.user_uuid`).
* **Password**: The active JWT access token (`auth.tokens.access_token`).
* **Client ID**: A unique client string (e.g. `f"qubopy_{uuid.uuid4().hex[:8]}"`).

#### Real-Time Telemetry Listener (`QuboMqttListener`)

The library includes a dedicated `QuboMqttListener` that manages background TLS connectivity, safe Client ID isolation, initial REST state seeding, and asynchronous event callbacks.

To install with MQTT support:

```bash
pip install "qubopy[mqtt]"
```

##### Python Example: Real-Time Event Streaming

```python
import asyncio
from qubopy import QuboAuth, QuboClient, QuboMqttEvent, QuboMqttListener


async def main():
    auth = QuboAuth()
    await auth.login_with_email("<email>", "<password>")

    async with QuboClient(auth) as client:
        # Initialize the listener (auto-discovers unit_uuid and generates an isolated client_id)
        listener = QuboMqttListener(client)

        # Optional: Seed initial baseline states from REST shadow v2 before streaming deltas
        devices = await listener.seed_state()
        for dev in devices:
            print(f"Initial State: {dev.name} -> {dev.reported_state}")

        # Register callback for real-time telemetry events
        def handle_event(event: QuboMqttEvent):
            print(
                f"[{event.service}] {event.device_uuid} -> {event.event_name}: {event.parameters}"
            )

        # Optional service and device filtering
        listener.add_event_listener(handle_event, service="panTiltControl")
        listener.add_event_listener(handle_event, service="lockControl")
        listener.add_event_listener(handle_event, service="aqiStatus")

        # Run listener as an async context manager
        async with listener:
            # Wait for broker SUBACK confirmation before proceeding
            await listener.wait_subscribed()
            print("Listening for real-time Qubo events... Press Ctrl+C to stop.")

            # Optional: Publish an outbound device control command over MQTT
            # (required for services like air purifier aqiRefresh)
            # await listener.publish_service_command(
            #     device_uuid="dev-123",
            #     service="aqiRefresh",
            #     command="refresh",
            #     unit_uuid=devices[0].unit_id if devices else None,
            # )

            while True:
                await asyncio.sleep(1)


asyncio.run(main())
```

##### Token Expiry, Reconnect Lifecycle & State Seeding

* **Account Authentication Differences**:
  * **Phone SMS OTP Accounts**: Cloud policy issues a 1-hour JWT `accessToken` without a `refreshToken`. When the token expires, automatic background renewal is not possible. If the MQTT connection drops after the hour, `QuboMqttListener` halts retry attempts to prevent broker flooding and invokes the `on_auth_failure` callback (useful for triggering Home Assistant repair/re-auth flows).
  * **Email & Password Accounts**: Cloud sessions can supply a `refreshToken`, allowing `QuboMqttListener` to automatically renew credentials in the background before reconnecting with exponential backoff (1s to 60s).
* **QoS 0 Delivery & Initial Seeding**:
  * Qubo MQTT broker telemetry is published with QoS 0 without retained flags (`retain = false`).
  * Connecting or reconnecting will not emit current states until a physical event or command transition occurs.
  * Always invoke `await listener.seed_state()` upon startup to fetch baseline entity attributes from the REST shadow before applying real-time deltas.

### 3. Topic Hierarchy & Subscriptions

Once authenticated over TLS, clients subscribe to specific event streams:

| Stream Type | Topic Pattern | Status | Description |
| :--- | :--- | :--- | :--- |
| **Unit Monitor / Inbound Telemetry** | `/monitor/{unit_uuid}/#` | `✅ Hardware Verified` | Real-time device event telemetry, motion events, camera position changes, and client heartbeats. |
| **Device Control Channel** | `/control/{unit_uuid}/{device_uuid}/{service_name}` | `✅ Hardware Verified` | Command publication channel for cloud-relayed actuation and attribute updates. |

> [!WARNING]
> **Security Advisory: Avoid Subscribing to `/control` in Production**: The `/control` topic echoes command dispatches, which include sensitive session data (such as ephemeral WebRTC `aesKey`, `aesIV`, and IP address SDP payloads for live video streams). Real-time telemetry listeners and Home Assistant integrations should subscribe exclusively to `/monitor/{unit_uuid}/#`.

> [!NOTE]
> **Broker Subscription Rules**: Subscribing with multi-level wildcard `#` on `/monitor/{unit_uuid}/#` and `/control/{unit_uuid}/#` is granted with QoS 0 by the Qubo MQTT broker. Subscriptions to root `/config/...` topics are rejected by broker ACLs (`Unspecified error`).

#### Inbound Event Telemetry (`/monitor/...`) (`✅ Hardware Verified`)

When a device changes state or raises an event (such as camera pan/tilt rotation, motion alert, or doorbell ring), it publishes an event envelope to `/monitor/{unit_uuid}/{device_uuid}/{service_name}`:

```json
{
  "devices": {
    "deviceUUID": "<device_uuid>",
    "entityUUID": "<entity_uuid>",
    "services": {
      "panTiltControl": {
        "events": {
          "stateChanged": {
            "horizontalVerticalPostion": "0,-181",
            "stateChangeEventDefaultPriority": "medium"
          }
        },
        "instanceId": "0"
      }
    },
    "srcDeviceId": "MPC_24:14:07:XX:XX:XX",
    "timestamp": 1792155665762,
    "unitUUID": "<unit_uuid>",
    "userUUID": "<user_uuid>"
  }
}
```

#### Outbound Command Publication (`/control/...`) (`✅ Hardware Verified`)

When actuating a device or invoking device services (such as initiating a live video stream session, triggering pan/tilt moves, or updating settings), commands are published to `/control/{unit_uuid}/{device_uuid}/{service_name}`:

```json
{
  "command": {
    "devices": {
      "deviceUUID": "<device_uuid>",
      "services": {
        "p2pStreaming": {
          "commands": {
            "startP2pCall": {
              "parameters": {
                "sessionId": "<session_uuid>",
                "mediaStreams": "both",
                "useTls": "true"
              },
              "instanceId": 0
            }
          }
        }
      }
    }
  },
  "timestamp": 1792155645362,
  "deviceUUID": "<device_uuid>",
  "srcDeviceId": "<mobile_device_id>",
  "msgSequenceId": 1792155645362,
  "clientId": "<client_uuid>"
}
```

#### Smart Locks & Sensor Telemetry
> [!NOTE]
> Smart locks use the identical payload envelope under the `lockControl` service (for example, `services.lockControl.commands.unlock` or `services.lockControl.events.stateChanged`). The lock status values `"locked"` and `"unlocked"` are confirmed from official Android client decompilation; other transit or error states remain unverified on live hardware.

### 4. Verification Status

The table below outlines real hardware and automated test verification across components:

| Area | Status |
| :--- | :--- |
| MQTT connect, JWT auth, `/monitor/{unit}/#` subscribe, camera events | Tested on a real Qubo camera |
| Air purifier MQTT commands (`aqiRefresh` on Q200) | Tested on a real Q200 air purifier by @darkknight001 |
| Air purifier REST shadow controls & state telemetry (Q400) | Tested on a real Q400 air purifier by @piyushparkash |
| Reconnect after a dropped connection, token refresh on reconnect, stop on rejected credentials | Tested against a local Mosquitto broker (automated, `tests/test_mqtt_live.py`) |
| Lock events (`lockControl` / `stateChanged`) | **Not tested**: envelope inferred from the app and from camera events; no lock available |
| Whether the real Qubo broker drops an existing connection when the 1-hour phone-OTP token expires | **Not tested** |
| Long-running email-account listener across a real access-token expiry | **Not tested** |

---

## Contributing & Testing

Run unit tests locally with `pytest`:

```bash
pytest tests/ -v
```

Lint with `ruff`:

```bash
ruff check .
```

Type check with `mypy`:

```bash
mypy qubopy
```

---

## Credits & License

### Disclaimer
`qubopy` is an independent, open-source project and is not affiliated with, endorsed by, or sponsored by Hero Electronix Pvt. Ltd. or Qubo. All trademarks, service marks, and brand names are property of their respective owners. Use of cloud APIs is subject to Qubo's Terms of Service.

### Author & Contributors
* **Architecture & Lead Engineering**: [@selvakk2k](https://github.com/selvakk2k)
* **Code Implementation & Engineering**: **Antigravity** (Google DeepMind)
* **Automated Code Review & Auditing**: **CodeRabbit** ([@coderabbitai](https://github.com/coderabbitai))
* **Code Review & Pre-Release Auditing**: **Claude** (Anthropic)
* **Community Contributions**:
  * [@piyushparkash](https://github.com/piyushparkash) ([ha-qubo](https://github.com/piyushparkash/ha-qubo)) — Q400 air purifier reverse engineering (shadow attribute command shapes, state key mappings) and phone OTP refresh token exchange (`finalize_phone_login`).
  * [@darkknight001](https://github.com/darkknight001) — MQTT service command dispatch and Q200 air purifier hardware testing.

Licensed under the **MIT License**. See the [LICENSE](LICENSE) file for details.
