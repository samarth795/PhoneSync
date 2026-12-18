from __future__ import annotations


class DeviceError(Exception):
    """An error that is safe and useful to show in the local UI."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        action: str | None = None,
        status_code: int = 409,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.action = action
        self.status_code = status_code

    def payload(self) -> dict[str, str | None]:
        return {"code": self.code, "message": self.message, "action": self.action}
