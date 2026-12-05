"""Exit-coded errors. main() prints the message and returns code."""


class AuditError(Exception):
    def __init__(self, message: str, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


class LoadError(AuditError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code=2)


class SpendRefused(AuditError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code=3)


class LiveCallError(AuditError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code=4)


class WriteError(AuditError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code=1)
