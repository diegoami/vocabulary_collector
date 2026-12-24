"""Collect, inventory and process vocabulary resources, for any target language."""

from .config import Config, load_config
from .errors import CollectorError
from .workspace import Workspace

__all__ = ["CollectorError", "Config", "Workspace", "load_config"]
