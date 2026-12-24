from abc import ABC, abstractmethod


class NotificationHandle(ABC):
    def __init__(self) -> None:
        super().__init__()

    @abstractmethod
    def send(self, result):
        """A status change: result is query_status()'s dict."""

    def alert(self, text: str) -> None:
        """An operational message (checks failing / working again). Optional per channel."""
