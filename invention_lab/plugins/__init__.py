"""Plugin registry for the General Invention Lab."""

from __future__ import annotations

from invention_lab.plugins.base import InventionPlugin, MapElitesAxisSpec, ParameterSpec
from invention_lab.plugins.manna_vault import MannaVaultPlugin
from invention_lab.plugins.strider_m import StriderMPlugin


class UnknownPluginError(KeyError, ValueError):
    """Raised when an unregistered invention_id is requested."""

    def __str__(self) -> str:
        return ValueError.__str__(self)


_PLUGIN_REGISTRY: dict[str, InventionPlugin] = {}


def register_plugin(plugin: InventionPlugin) -> InventionPlugin:
    """Register an `InventionPlugin` instance by its `invention_id`."""
    if not isinstance(plugin, InventionPlugin):
        raise TypeError(f"Expected InventionPlugin instance, got {type(plugin).__name__}")
    _PLUGIN_REGISTRY[plugin.invention_id] = plugin
    return plugin


def get_plugin(invention_id: str) -> InventionPlugin:
    """Look up a registered plugin by `invention_id`."""
    plugin = _PLUGIN_REGISTRY.get(invention_id)
    if plugin is None:
        available = ", ".join(sorted(_PLUGIN_REGISTRY.keys()))
        raise UnknownPluginError(
            f"Unknown invention plugin '{invention_id}'. Available plugins: [{available}]"
        )
    return plugin


def list_plugins() -> list[str]:
    """Return sorted list of registered `invention_id` values."""
    return sorted(_PLUGIN_REGISTRY.keys())


# Auto-register Manna Vault (#119) and STRIDER-M (#100) plugins.
register_plugin(MannaVaultPlugin())
register_plugin(StriderMPlugin())

__all__ = [
    "InventionPlugin",
    "MannaVaultPlugin",
    "StriderMPlugin",
    "MapElitesAxisSpec",
    "ParameterSpec",
    "UnknownPluginError",
    "get_plugin",
    "list_plugins",
    "register_plugin",
]
