"""The errors a caller can expect; every message is safe to print."""


class CollectorError(Exception):
    """Base of every expected failure. Messages never contain credentials."""


class ConfigError(CollectorError):
    """A setting is missing or invalid."""


class DataError(CollectorError):
    """An input or a stored file does not have the expected structure."""


class MissingDependencyError(CollectorError):
    """An optional dependency is needed for this operation."""


class AuthenticationRequiredError(CollectorError):
    """No usable saved login; nothing was attempted in a browser."""


class ReadOnlyError(CollectorError):
    """Code tried to call a YouTube API method that is not a read."""


class RemoteError(CollectorError):
    """A YouTube request failed."""
