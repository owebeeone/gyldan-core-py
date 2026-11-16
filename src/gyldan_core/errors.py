"""Backend-independent errors. Reasons are stable, machine-readable text."""


class _Reason:
    def __init__(self, reason: str, message: str | None = None):
        self.reason = reason
        super().__init__(message or reason)


class NotThere(_Reason, KeyError):
    """The requested instance, value or historical position is absent."""


class NotAcceptable(_Reason, ValueError):
    """An input or proposed model change is invalid."""


class NotAllowed(_Reason, RuntimeError):
    """An operation is invalid in the current lifecycle state."""


class WriterBusy(_Reason, RuntimeError):
    """Another transaction owns this unit's writer capability."""


class DatabaseRefused(_Reason, RuntimeError):
    """A database cannot be opened or used as requested."""


class CommitOutcomeUnknown(_Reason, OSError):
    def __init__(self, reason: str, handle_uuid: str, transaction_uuid: str):
        self.handle_uuid = handle_uuid
        self.transaction_uuid = transaction_uuid
        super().__init__(reason)
