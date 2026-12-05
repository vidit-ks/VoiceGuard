class VoiceGuardError(Exception):
    """Base application exception."""

    def __init__(self, message: str, status_code: int = 400, code: str = "VOICEGUARD_ERROR"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class NotFoundError(VoiceGuardError):
    def __init__(self, message: str):
        super().__init__(message, status_code=404, code="NOT_FOUND")


class ConflictError(VoiceGuardError):
    def __init__(self, message: str):
        super().__init__(message, status_code=409, code="CONFLICT")


class InvariantViolationError(VoiceGuardError):
    def __init__(self, invariant_code: str, message: str):
        super().__init__(
            f"[{invariant_code}] {message}",
            status_code=422,
            code=f"INVARIANT_FAILED_{invariant_code}",
        )
        self.invariant_code = invariant_code
