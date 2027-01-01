"""Exceptions for qubopy."""


class QuboError(Exception):
    """Base exception for all qubopy errors."""


class QuboAuthError(QuboError):
    """Raised when authentication fails or credentials are invalid."""


class QuboConnectionError(QuboError):
    """Raised when communication with Qubo cloud fails or times out."""


class QuboDeviceNotFoundError(QuboError):
    """Raised when a requested device is not found in the account."""


class QuboCommandError(QuboError):
    """Raised when a command or shadow attribute update is rejected."""


class QuboStreamError(QuboError):
    """Raised when the app stream cannot be opened; ``reason`` is a fixed label."""

    _MESSAGES = {
        "call_cancelled": "The camera ended the call.",
        "invalid_session": "Qubo returned an unusable streaming session.",
        "local_address_unavailable": (
            "Could not bind the configured local UDP address/port. "
            "Free the port or choose another --local-addr."
        ),
        "messages_unavailable": "Could not connect to Qubo's message broker.",
        "network_unavailable": "This computer has no usable network connection.",
        "no_connection": "The camera did not answer.",
        "no_video": "The camera answered but sent no playable video.",
        "request_timeout": "Qubo's servers did not answer in time.",
        "viewer_limit": (
            "Qubo's session limit was reached (ERR_STM_019). "
            "Closed sessions still count for about 30 seconds."
        ),
    }

    def __init__(self, reason: str) -> None:
        super().__init__(self._MESSAGES.get(reason, reason))
        self.reason = reason


class QuboKeyExtractionError(QuboError):
    """Raised when BLE cryptographic keys cannot be extracted or are missing."""
