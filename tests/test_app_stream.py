"""Tests for the app stream against a local fake cloud, relay and camera."""

import argparse
import asyncio
import io
import json
import socket
import struct
import sys
from fractions import Fraction
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import av
import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from qubopy import QuboAuthError, QuboCommandError, QuboConnectionError, QuboStreamError, app_stream
from qubopy.app_stream import (
    Decryptor,
    Depacketizer,
    QuboAppStream,
    audio_frames,
    build_message,
    parse_candidates,
    parse_message,
)
from qubopy.devices import QuboCamera
from qubopy.models import DeviceModelInfo, DeviceShadow

KEY, IV = bytes([0x11]) * 16, bytes([0x22]) * 16
START = b"\x00\x00\x00\x01"


@pytest.fixture(scope="module")
def pictures():
    """Synthetic H.265 pictures, each a list of NAL units without start codes."""
    encoder = av.CodecContext.create("libx265", "w")
    encoder.width, encoder.height, encoder.pix_fmt = 320, 192, "yuv420p"
    encoder.time_base, encoder.framerate = Fraction(1, 15), Fraction(15)
    encoder.options = {
        "preset": "ultrafast",
        "tune": "zerolatency",
        "x265-params": "keyint=5:min-keyint=5:repeat-headers=1:log-level=none",
    }
    packets = []
    for index in range(30):
        frame = av.VideoFrame(320, 192, "yuv420p")
        for plane in frame.planes:
            plane.update(bytes([index * 7 % 255]) * plane.buffer_size)
        frame.pts = index
        packets += encoder.encode(frame)
    packets += encoder.encode(None)
    result = []
    for packet in packets:
        data = bytes(packet).replace(START, START[1:])
        result.append([unit for unit in data.split(START[1:]) if unit])
    return result


@pytest.fixture(scope="module")
def sound():
    """Synthetic 16 kHz AAC in the camera's RFC 3640 + ADTS form."""
    encoder = av.CodecContext.create("aac", "w")
    encoder.sample_rate, encoder.layout, encoder.format = 16000, "mono", "fltp"
    packets = []
    for index in range(40):
        frame = av.AudioFrame(format="fltp", layout="mono", samples=1024)
        frame.planes[0].update(bytes(frame.planes[0].buffer_size))
        frame.sample_rate, frame.pts = 16000, index * 1024
        packets += [bytes(item) for item in encoder.encode(frame)]
    result = []
    for data in packets:
        size = len(data) + 7
        header = [0xFF, 0xF1, 0x60, 0x40 | size >> 11, size >> 3 & 0xFF, (size & 7) << 5 | 0x1F]
        result.append(struct.pack("!HH", 16, size << 3) + bytes([*header, 0xFC]) + data)
    return result


def rtp(kind, seq, stamp, payload, marker=True):
    """Encrypt one RTP packet as the camera does."""
    second = marker << 7 | kind
    header = struct.pack("!BBHII", 0x80, second, seq & 0xFFFF, stamp & 0xFFFFFFFF, 7)
    nonce = Decryptor(KEY, IV).nonce(header, seq >> 16)
    return header + AESGCM(KEY).encrypt(nonce, payload, header)


def fragments(unit, size=60):
    """Split a NAL unit the way RFC 7798 does."""
    if len(unit) <= size:
        yield unit, True
        return
    body, head = unit[2:], bytes([unit[0] & 0x81 | 49 << 1, unit[1]])
    parts = [body[pos : pos + size] for pos in range(0, len(body), size)]
    for index, part in enumerate(parts):
        last = index == len(parts) - 1
        yield head + bytes([(index == 0) << 7 | last << 6 | unit[0] >> 1 & 0x3F]) + part, last


def media(pictures, sound, with_sound=True):
    """Yield packets as the camera sends them: every header unit carries a marker."""
    seq = 65530  # Cross the sequence rollover early on.
    for index, units in enumerate(pictures):
        for unit in units:
            for part, last in fragments(unit):
                yield rtp(96, seq, index * 6000, part, last)
                seq += 1
        if with_sound and index < len(sound):
            # Sound is stamped unevenly around its true 1024-sample pace.
            yield rtp(97, index, index * 1024 - 864 + index % 2 * 300, sound[index])


class Camera(asyncio.DatagramProtocol):
    """Answers signed checks, as the camera does through the relay, then sends."""

    def __init__(self, packets):
        self.packets, self.checks, self.task, self.silent = packets, 0, None, False

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        message = parse_message(data, KEY)
        assert message is not None, "unsigned message"
        self.checks += 1
        if self.silent or message[0] != 0x0001:
            return
        self.transport.sendto(data, addr)  # The relay also echoes our own check.
        self.transport.sendto(build_message(0x0101, message[1], KEY), addr)
        if self.task is None:
            self.task = asyncio.create_task(self.send(addr))

    async def send(self, addr):
        for packet in self.packets:
            self.transport.sendto(packet, addr)
            await asyncio.sleep(0.002)


class Listener:
    """Stands in for the MQTT connection."""

    current = None
    subscribed = True

    def __init__(self, client, unit_uuid):
        self.commands, self.stopped, self.on_message = [], False, None
        Listener.current = self

    async def start(self, connect_timeout):
        pass

    async def wait_subscribed(self):
        return Listener.subscribed

    async def publish_service_command(self, *args, timeout):
        self.commands.append(args)

    async def stop(self):
        self.stopped = True


@pytest.fixture
async def setup(monkeypatch):
    """Return a function that starts the fake camera and builds a stream."""
    monkeypatch.setattr(app_stream, "_CallListener", Listener)
    monkeypatch.setattr(app_stream, "_RETRY_DELAY", 0.01)
    monkeypatch.setattr(app_stream, "_STALL_TIMEOUT", 0.5)
    monkeypatch.setattr(Listener, "subscribed", True)
    opened = []

    async def build(packets=()):
        camera = Camera(packets)
        transport, _ = await asyncio.get_running_loop().create_datagram_endpoint(
            lambda: camera, local_addr=("127.0.0.1", 0)
        )
        opened.append((transport, camera))
        requests = []

        async def request(method, path, params=None, json_data=None):
            requests.append((method, path, params, json_data))
            if method == "POST" and path.endswith("/p2p"):
                return {
                    "appSessionId": "session-1",
                    "aesKey": KEY.hex(),
                    "iv": IV.hex(),
                    "serverIP": "127.0.0.1",
                    "serverPort": str(transport.get_extra_info("sockname")[1]),
                }
            return {}

        client = SimpleNamespace(
            auth=SimpleNamespace(device_id="login"),
            sp_id="SP",
            request=AsyncMock(side_effect=request),
        )
        stream = QuboAppStream(client, "unit", "cam", mobile_uuid="phone")
        return SimpleNamespace(stream=stream, client=client, requests=requests, camera=camera)

    yield build
    for transport, camera in opened:
        if camera.task is not None:
            camera.task.cancel()
        transport.close()


def decode(data):
    """Count decoded frames and return packet times for each track."""
    counts, times = {}, {}
    with av.open(io.BytesIO(data), format="mpegts") as container:
        codecs = [stream.codec_context.name for stream in container.streams]
        for packet in container.demux():
            if packet.dts is None:
                continue
            kind = packet.stream.type
            times.setdefault(kind, []).append(float(packet.pts * packet.time_base))
            counts[kind] = counts.get(kind, 0) + len(packet.decode())
    return codecs, counts, times


async def test_video_and_sound_arrive_as_playable_mpegts(setup, pictures, sound):
    """Verify the whole path from session request to decoded media and hang-up."""
    env = await setup(media(pictures, sound))
    async with env.stream as stream:
        data = b"".join([chunk async for chunk in stream])
        stats = stream.stats
    codecs, counts, times = decode(data)
    assert codecs == ["hevc", "aac"]
    assert counts["video"] >= 28 and counts["audio"] >= 25
    assert abs(times["video"][0] - times["audio"][0]) < 0.1
    # The uneven stamps are smoothed to each frame's real 64 ms length.
    gaps = [b - a for a, b in zip(times["audio"], times["audio"][1:], strict=False)]
    assert all(abs(gap - 0.064) < 0.001 for gap in gaps)
    assert stats["path"] == "relay" and stats["codec"] == "hevc" and stats["has_sound"]
    assert stats["undecrypted_packets"] == stats["lost_video_packets"] == 0
    assert all(secret not in repr(stats) for secret in ("127.0.0.1", "session-1", KEY.hex()))

    method, path, params, body = env.requests[0]
    assert (method, path) == (
        "POST",
        "/stream-manager/api/v3/sp/SP/unit/unit/device/cam/p2p",
    )
    # A viewer ID of its own must not replace the phone's live view.
    assert params == {"isPTT": "false"} and body == {"userAppID": "login_cam"}
    call = next(body for _, path, _, body in env.requests if path.endswith("/p2pCall"))
    assert call["mobileUUID"] == "phone" and call["srcDeviceId"] == "login"
    assert call["sessionId"] == "session-1" and call["mediaStreams"] == "both"

    await env.stream.close()
    assert Listener.current.commands == [
        ("cam", "p2pStreaming", "endP2pCall", {"sessionId": "session-1"})
    ]
    assert Listener.current.stopped
    released = [body for method, _, _, body in env.requests if method == "PUT"]
    assert released == [{"userAppID": "login_cam", "appSessionId": "session-1", "isPTT": False}]
    assert await env.stream.read() == b""


async def test_camera_without_sound_still_plays(setup, pictures, sound, monkeypatch):
    """Verify a missing sound track does not hold back the video."""
    monkeypatch.setattr(app_stream, "_SOUND_GRACE", 0.05)
    env = await setup(media(pictures, sound, with_sound=False))
    async with env.stream as stream:
        codecs, counts, _ = decode(b"".join([chunk async for chunk in stream]))
        assert not stream.stats["has_sound"]
    assert codecs == ["hevc"] and counts["video"] >= 25


async def test_lost_packet_drops_one_picture_only(setup, pictures, sound):
    """Verify the stream continues after packet loss."""
    packets = list(media(pictures, sound))
    video = [index for index, item in enumerate(packets) if item[1] & 0x7F == 96]
    del packets[video[len(video) // 2]]
    env = await setup(packets)
    async with env.stream as stream:
        _, _, times = decode(b"".join([chunk async for chunk in stream]))
        assert stream.stats["lost_video_packets"] == 1
    assert len(times["video"]) >= len(pictures) - 2


async def test_session_limit_is_reported_without_calling(setup):
    """Verify ERR_STM_019 ends the attempt after a few tries."""
    env = await setup()
    env.client.request.side_effect = QuboCommandError(
        "Qubo API error (HTTP 400: ERR_STM_019 - session limit reached) on POST https://x/secret"
    )
    with pytest.raises(QuboStreamError, match="session limit") as error:
        await env.stream.open()
    assert error.value.reason == "viewer_limit" and "secret" not in str(error.value)
    assert env.client.request.await_count == 3
    assert Listener.current.commands == [] and Listener.current.stopped


async def test_random_server_errors_are_retried(setup, pictures, sound):
    """Verify a failed request is repeated while opening."""
    env = await setup(media(pictures, sound))
    answer, failures = env.client.request.side_effect, iter([True, True, False, True])

    async def flaky(*args, **kwargs):
        if next(failures, False):
            raise QuboCommandError("Qubo API error (HTTP 404: ERR_UNKNOWN_001) on POST https://x")
        return await answer(*args, **kwargs)

    env.client.request.side_effect = flaky
    async with env.stream as stream:
        assert await stream.read()


async def test_expired_login_is_raised_at_once(setup):
    """Verify authentication errors are not retried."""
    env = await setup()
    env.client.request.side_effect = QuboAuthError("expired")
    with pytest.raises(QuboAuthError):
        await env.stream.open()
    assert env.client.request.await_count == 1


@pytest.mark.parametrize("silent, reason", [(True, "no_connection"), (False, "no_video")])
async def test_camera_that_never_plays_is_hung_up(setup, monkeypatch, silent, reason):
    """Verify a failed call is ended and its session released."""
    monkeypatch.setattr(app_stream, "OPEN_TIMEOUT", 0.5)
    env = await setup()
    env.camera.silent = silent
    with pytest.raises(QuboStreamError) as error:
        await env.stream.open()
    assert error.value.reason == reason and env.camera.checks
    assert Listener.current.commands and env.requests[-1][0] == "PUT"


async def test_session_is_released_without_a_broker(setup, monkeypatch):
    """Verify the session is closed when the message broker is unavailable."""
    monkeypatch.setattr(Listener, "subscribed", False)
    env = await setup()
    with pytest.raises(QuboStreamError) as error:
        await env.stream.open()
    assert error.value.reason == "messages_unavailable"
    assert [method for method, *_ in env.requests] == ["POST", "PUT"]


async def test_only_replies_to_this_session_count(setup):
    """Verify calls made by phones on the account are ignored."""
    env = await setup()
    env.camera.silent = True
    task = asyncio.create_task(env.stream.open())
    while not env.camera.checks:
        await asyncio.sleep(0.01)

    def event(name, session):
        offer = json.dumps([{"host": "192.0.2.5:4000", "protocol": "UDP"}])
        return {"events": {name: {"sessionId": session, "offerResponse": offer}}}

    remotes = env.stream._link._remotes
    Listener.current.on_message(event("p2pCallCancelled", "a-phone"))
    assert ("192.0.2.5", 4000) not in remotes and env.stream._refusal is None
    Listener.current.on_message(event("p2pCallStarted", "session-1"))
    assert ("192.0.2.5", 4000) in remotes
    Listener.current.on_message(event("p2pMaxLimitError", "session-1"))
    with pytest.raises(QuboStreamError) as error:
        await task
    assert error.value.reason == "viewer_limit"


def test_messages_need_a_valid_signature():
    """Verify unsigned or altered connection messages are rejected."""
    message = build_message(0x0001, b"abcdefghijkl", KEY, (0x7002,))
    assert parse_message(message, KEY) == (0x0001, b"abcdefghijkl", {0x7002})
    assert parse_message(message, IV) is None
    assert parse_message(message[:-1] + bytes([message[-1] ^ 1]), KEY) is None
    assert parse_message(bytes(8), KEY) is None


@pytest.mark.parametrize(
    "value",
    [
        None,
        "not json",
        "{}",
        [1],
        [{"host": "camera.local:80"}],
        [{"host": "1.2.3.4:0"}],
        [{"host": "1.2.3.4:5", "protocol": "TCP"}],
    ],
)
def test_unusable_camera_addresses_are_ignored(value):
    """Verify malformed address lists are harmless."""
    assert parse_candidates(value) == []


def test_decryption_rejects_altered_packets_and_survives_rollover():
    """Verify the rollover count is part of the nonce."""
    decryptor = Decryptor(KEY, IV)
    assert decryptor.open(rtp(96, 65535, 0, b"first"))[0] == 65535
    assert decryptor.open(rtp(96, 65536, 0, b"next"))[::3] == (65536, b"next")
    assert decryptor.open(rtp(96, 65534, 0, b"late"))[0] == 65534
    altered = bytearray(rtp(96, 65537, 0, b"altered"))
    altered[-1] ^= 1
    assert decryptor.open(bytes(altered)) is None


def test_stream_headers_are_put_before_every_keyframe():
    """Verify separately marked headers are kept for each keyframe."""
    frames, headers = Depacketizer(), [bytes([kind << 1, 1, kind]) for kind in (32, 33, 34)]
    frames.hevc = True
    keyframe, picture = bytes([19 << 1, 1, 9]), bytes([1 << 1, 1, 8])
    out = []
    for seq, unit in enumerate([keyframe, *headers, keyframe, picture, keyframe]):
        out += frames.push(seq, True, seq, unit)
    joined = b"".join(START + unit for unit in headers)
    # Nothing can start at a keyframe whose headers have not arrived.
    assert [item[1] for item in out] == [False, True, False, True]
    assert out[1][2] == out[3][2] == joined + START + keyframe
    assert out[2][2] == START + picture


def test_fragmented_parameter_sets_are_reassembled():
    """Verify fragmented H.265 VPS/SPS/PPS NALs are completed before caching."""
    frames = Depacketizer()
    frames.hevc = True
    full_headers = [bytes([kind << 1, 1]) + bytes([kind]) * 120 for kind in (32, 33, 34)]
    keyframe = bytes([19 << 1, 1, 9, 8, 7])
    seq = 0
    for unit in full_headers:
        for part, last in fragments(unit, size=40):
            frames.push(seq, last, seq, part)
            seq += 1
    out = frames.push(seq, True, seq, keyframe)
    expected = b"".join(START + unit for unit in full_headers) + START + keyframe
    assert len(out) == 1 and out[0][1] is True
    assert out[0][2] == expected


async def test_video_stall_deadline_not_bypassed_by_buffered_audio(monkeypatch):
    """Verify CameraLink.read() ends when video stalls even if audio keeps arriving."""
    monkeypatch.setattr(app_stream, "_STALL_TIMEOUT", 0.05)
    monkeypatch.setattr(app_stream, "_COALESCE", 0.01)
    link = app_stream.CameraLink(KEY, IV)
    link._buffer += b"audio-data"
    link._last_video -= 1.0
    assert await link.read() == b""


async def test_close_while_opening_releases_late_session(setup):
    """Verify concurrent close() while session creation is paused leaks nothing."""
    env = await setup()
    started = asyncio.Event()
    release_post = asyncio.Event()
    orig_request = env.client.request.side_effect

    async def gated_request(method, path, params=None, json_data=None):
        if method == "POST" and path.endswith("/p2p"):
            started.set()
            await release_post.wait()
        return await orig_request(method, path, params=params, json_data=json_data)

    env.client.request.side_effect = gated_request
    open_task = asyncio.create_task(env.stream.open())
    await started.wait()
    close_task = asyncio.create_task(env.stream.close())
    await close_task
    release_post.set()
    with pytest.raises(asyncio.CancelledError):
        await open_task
    assert env.stream._link is None
    assert env.stream._keeper is None
    assert env.stream._session_id is None
    assert any(method == "PUT" for method, *_ in env.requests)


@pytest.mark.parametrize("payload", [b"", b"\x00\x10\x00", b"\x00\x10\xff\xff\xff\xf1"])
def test_unusable_sound_packets_are_ignored(payload):
    """Verify truncated sound packets are dropped."""
    assert audio_frames(payload) == []


async def test_missing_packages_are_named(monkeypatch):
    """Verify the install command is shown when the extra is missing."""
    monkeypatch.setitem(sys.modules, "av", None)
    stream = QuboAppStream(MagicMock(), "unit", "cam")
    with pytest.raises(ImportError, match=r"qubopy\[app-stream\]"):
        await stream.open()


def test_camera_opens_its_own_stream():
    """Verify the camera method passes its IDs and options."""
    info = DeviceModelInfo(deviceUUID="cam-01", unitUUID="u-01", deviceType="ptzeCamera")
    stream = QuboCamera(info, MagicMock(), DeviceShadow()).open_app_stream(
        quality="low", local_addr=("127.0.0.1", 49700)
    )
    assert (stream._unit_uuid, stream._device_uuid, stream._quality, stream._local_addr) == (
        "u-01",
        "cam-01",
        "low",
        ("127.0.0.1", 49700),
    )
    assert QuboCamera(info, MagicMock(), DeviceShadow()).open_app_stream()._local_addr == (
        "0.0.0.0",
        0,
    )
    with pytest.raises(QuboCommandError):
        QuboCamera(info, None, DeviceShadow()).open_app_stream()


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", ""])
async def test_stream_binds_and_advertises_custom_local_addr(setup, host):
    """Verify pinned local_addr binds cleanly and advertises a numeric IP in offerData."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind((host or "0.0.0.0", 0))
        free_port = probe.getsockname()[1]

    env = await setup()
    env.camera.silent = True
    stream = QuboAppStream(
        env.client,
        "unit",
        "cam",
        mobile_uuid="phone",
        local_addr=(host, free_port),
    )
    task = asyncio.create_task(stream.open())
    try:
        deadline = asyncio.get_running_loop().time() + 5.0
        while not env.camera.checks:
            if task.done():
                await task
                raise AssertionError("stream.open() finished before sending a check")
            if asyncio.get_running_loop().time() >= deadline:
                raise TimeoutError("Timed out waiting for camera check")
            await asyncio.sleep(0.01)
        expected_ip = "127.0.0.1"
        assert stream._own == (expected_ip, free_port)
        call_payload = next(
            body for method, path, _, body in env.requests if method == "POST" and "p2pCall" in path
        )
        offer = json.loads(call_payload["offerData"])[0]
        assert offer["host"] == f"{expected_ip}:{free_port}"
        assert offer["srflx_0"] == f"{expected_ip}:{free_port}"
    finally:
        await stream.close()
        if not task.done():
            with pytest.raises(asyncio.CancelledError):
                await task


# Command line


class FakeStream:
    """A stream with fixed chunks, or one that cannot be opened."""

    stats = {"path": "relay"}

    def __init__(self, *chunks, error=None):
        self.chunks, self.error, self.closed = chunks, error, False

    async def __aenter__(self):
        if self.error:
            raise self.error
        return self

    async def __aexit__(self, *exc_info):
        self.closed = True

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk


def cli_camera(streams):
    """Return a camera whose app streams are given in order."""
    info = DeviceModelInfo(
        deviceUUID="cam-01", unitUUID="u-01", deviceType="ptzeCamera", name="Living Room"
    )
    camera = QuboCamera(info, AsyncMock(), DeviceShadow())
    camera.open_app_stream = MagicMock(side_effect=streams)
    camera.start_stream = AsyncMock()
    return camera


async def run_cli(camera, writes, listings=None, **options):
    """Run the stream command with a fake account and output."""
    from qubopy.cli import _cmd_stream

    phone = MagicMock(device_id="mob", unit_id="u-01")
    phone.name = "Mobile App - phone-id"
    client = AsyncMock()
    client.get_all_devices = AsyncMock(side_effect=listings or [[phone, camera]])
    defaults = {"device_id": None, "quality": "low", "user_app_id": None, "route": "app"}
    with (
        patch("qubopy.cli._get_authenticated_client", AsyncMock(return_value=client)),
        patch("qubopy.cli._write_stdout_bytes", side_effect=writes) as write,
        patch("qubopy.cli.asyncio.sleep", AsyncMock()),
    ):
        code = await _cmd_stream(argparse.Namespace(**{**defaults, **options}))
    return code, [call.args[0] for call in write.call_args_list]


async def test_cli_app_route_reconnects_and_stops_with_the_player(capsys):
    """Verify the pipe continues over new sessions until the player closes."""
    refused = FakeStream(error=QuboStreamError("viewer_limit"))
    first, second = FakeStream(b"a"), FakeStream(b"b", b"c")
    camera = cli_camera([first, refused, second])
    code, written = await run_cli(camera, [None, None, BrokenPipeError()], pipe=True)
    assert code == 0 and written == [b"a", b"b", b"c"]
    assert first.closed and second.closed
    camera.open_app_stream.assert_called_with(quality="low", mobile_uuid="phone-id")
    camera.start_stream.assert_not_awaited()
    output = capsys.readouterr()
    assert output.out == "" and "ERR_STM_019" in output.err


async def test_cli_app_route_looks_again_for_a_missing_camera():
    """Verify an empty device list is not taken as final."""
    camera = cli_camera([FakeStream(b"a")])
    listings = [[], [], [camera]]
    code, written = await run_cli(camera, [BrokenPipeError()], listings, pipe=True)
    assert code == 0 and written == [b"a"]


@pytest.mark.parametrize(
    "error",
    [QuboCommandError("HTTP 503: Unavailable"), QuboConnectionError("timed out")],
)
async def test_cli_app_route_retries_transient_discovery_errors(error):
    """Verify transient discovery failures are retried before giving up."""
    camera = cli_camera([FakeStream(b"a")])
    listings = [error, [], [camera]]
    code, written = await run_cli(camera, [BrokenPipeError()], listings, pipe=True)
    assert code == 0 and written == [b"a"]


async def test_cli_app_route_returns_error_when_discovery_retries_exhausted(capsys):
    """Verify the last discovery error is surfaced once retries run out."""
    camera = cli_camera([])
    listings = [QuboCommandError("HTTP 503: Unavailable")] * 5 + [
        QuboConnectionError("final timeout")
    ]
    code, _ = await run_cli(camera, [], listings, pipe=True)
    assert code == 1 and "final timeout" in capsys.readouterr().err


async def test_cli_app_route_does_not_retry_auth_error(capsys):
    """Verify authentication errors fail immediately without retrying discovery."""
    from qubopy.cli import _cmd_stream

    client = AsyncMock()
    client.get_all_devices = AsyncMock(side_effect=QuboAuthError("token rejected"))
    with (
        patch("qubopy.cli._get_authenticated_client", AsyncMock(return_value=client)),
        patch("qubopy.cli.asyncio.sleep", AsyncMock()) as sleep,
    ):
        args = argparse.Namespace(
            device_id=None, quality="low", user_app_id=None, route="app", pipe=True
        )
        code = await _cmd_stream(args)
    assert code == 1 and "token rejected" in capsys.readouterr().err
    assert client.get_all_devices.await_count == 1
    sleep.assert_not_awaited()


@pytest.mark.parametrize(
    "options, hint",
    [
        ({"pipe": False}, "--pipe"),
        ({"pipe": True, "format": "h264"}, "mpegts"),
        ({"pipe": True, "local_addr": "49700"}, "HOST:PORT"),
        ({"pipe": True, "local_addr": "0.0.0.0:70000"}, "0-65535"),
        ({"route": "cloud", "pipe": True, "local_addr": "0.0.0.0:49700"}, "--route app"),
        ({"pipe": True, "unit_id": "u-01"}, "--device-id"),
        ({"pipe": True, "unit_id": "   ", "device_id": "cam-01"}, "--unit-id"),
        ({"route": "cloud", "pipe": True, "unit_id": "u-01", "device_id": "cam-01"}, "--route app"),
    ],
)
async def test_cli_app_route_explains_unsupported_options(options, hint, capsys):
    """Verify unsupported option combinations fail before connecting."""
    camera = cli_camera([])
    code, _ = await run_cli(camera, [], **options)
    assert code == 1 and hint in capsys.readouterr().err
    camera.open_app_stream.assert_not_called()


async def test_stream_reports_local_address_unavailable_when_port_in_use(setup):
    """Verify pinned local_addr bind failures raise local_address_unavailable."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as occupied:
        occupied.bind(("127.0.0.1", 0))
        used_port = occupied.getsockname()[1]
        env = await setup()
        stream = QuboAppStream(
            env.client,
            "unit",
            "cam",
            mobile_uuid="phone",
            local_addr=("127.0.0.1", used_port),
        )
        with pytest.raises(QuboStreamError) as exc_info:
            await stream.open()
        assert exc_info.value.reason == "local_address_unavailable"


async def test_cli_app_route_forwards_local_addr():
    """Verify --local-addr is parsed and passed to open_app_stream."""
    camera = cli_camera([FakeStream(b"a")])
    code, written = await run_cli(
        camera, [BrokenPipeError()], pipe=True, local_addr="10.10.40.16:49700"
    )
    assert code == 0 and written == [b"a"]
    camera.open_app_stream.assert_called_with(
        quality="low", mobile_uuid="phone-id", local_addr=("10.10.40.16", 49700)
    )


async def test_cli_app_route_does_not_retry_local_address_unavailable(capsys):
    """Verify local bind failures exit immediately without retrying."""
    camera = cli_camera([FakeStream(error=QuboStreamError("local_address_unavailable"))])
    code, _ = await run_cli(camera, [], pipe=True, local_addr="127.0.0.1:49700")
    assert code == 1 and "--local-addr" in capsys.readouterr().err
    assert camera.open_app_stream.call_count == 1


async def test_cli_app_route_skips_discovery_with_unit_id():
    """Verify --unit-id with --device-id opens QuboAppStream without calling get_all_devices."""
    from qubopy.cli import _cmd_stream

    client = AsyncMock()
    client.get_all_devices = AsyncMock()
    fake = FakeStream(b"ts")
    with (
        patch("qubopy.cli._get_authenticated_client", AsyncMock(return_value=client)),
        patch("qubopy.devices.camera.QuboAppStream", return_value=fake) as stream_cls,
        patch("qubopy.cli._write_stdout_bytes", side_effect=[BrokenPipeError()]) as write,
    ):
        args = argparse.Namespace(
            device_id=" cam-01 ",
            unit_id=" u-01 ",
            quality="high",
            user_app_id="phone-id",
            route="app",
            pipe=True,
            local_addr="10.10.40.16:49700",
        )
        code = await _cmd_stream(args)

    assert code == 0
    assert fake.closed
    assert write.call_args_list[0].args[0] == b"ts"
    client.get_all_devices.assert_not_awaited()
    stream_cls.assert_called_once_with(
        client,
        unit_uuid="u-01",
        device_uuid="cam-01",
        quality="high",
        mobile_uuid="phone-id",
        local_addr=("10.10.40.16", 49700),
    )
