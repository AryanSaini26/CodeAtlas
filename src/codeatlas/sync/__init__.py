"""File watcher and optional GitHub webhook sync."""

from typing import TYPE_CHECKING, Any

from codeatlas.sync.watcher import FileWatcher

if TYPE_CHECKING:
    from codeatlas.sync.webhook import WebhookHandler

__all__ = ["FileWatcher", "WebhookHandler"]


def __getattr__(name: str) -> Any:
    """Keep the CLI usable without installing the webhook extra."""
    if name == "WebhookHandler":
        from codeatlas.sync.webhook import WebhookHandler

        return WebhookHandler
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
