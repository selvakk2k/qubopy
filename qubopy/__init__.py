"""Qubo Python Client Library & BLE Enabler."""

from importlib.metadata import PackageNotFoundError, version

from qubopy.app_stream import QuboAppStream
from qubopy.auth import QuboAuth
from qubopy.client import QuboClient
from qubopy.devices import (
    QuboAirPurifier,
    QuboCamera,
    QuboDevice,
    QuboLight,
    QuboLock,
    QuboPlug,
    QuboSensor,
    create_device,
)
from qubopy.exceptions import (
    QuboAuthError,
    QuboCommandError,
    QuboConnectionError,
    QuboDeviceNotFoundError,
    QuboError,
    QuboKeyExtractionError,
    QuboStreamError,
)
from qubopy.models import (
    BleLockCredentials,
    DeviceModelInfo,
    DeviceShadow,
    Entity,
    LiveStreamUrl,
    RtspStreamInfo,
    TokenPayload,
    Unit,
    extract_unit_uuid,
)
from qubopy.mqtt import QuboMqttEvent, QuboMqttListener

try:
    __version__ = version("qubopy")
except PackageNotFoundError:
    __version__ = "0.0.0.dev0"

__all__ = [
    "BleLockCredentials",
    "DeviceModelInfo",
    "DeviceShadow",
    "Entity",
    "LiveStreamUrl",
    "QuboAirPurifier",
    "QuboAppStream",
    "QuboAuth",
    "QuboAuthError",
    "QuboCamera",
    "QuboClient",
    "QuboCommandError",
    "QuboConnectionError",
    "QuboDevice",
    "QuboDeviceNotFoundError",
    "QuboError",
    "QuboKeyExtractionError",
    "QuboLight",
    "QuboLock",
    "QuboMqttEvent",
    "QuboMqttListener",
    "QuboPlug",
    "QuboSensor",
    "QuboStreamError",
    "RtspStreamInfo",
    "TokenPayload",
    "Unit",
    "__version__",
    "create_device",
    "extract_unit_uuid",
]
