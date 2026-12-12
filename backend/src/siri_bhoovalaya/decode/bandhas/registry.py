"""Bandha plugin registry: registration, discovery, version lookup, and compatibility checks."""

from siri_bhoovalaya.decode.bandhas.base import BandhaPlugin
from siri_bhoovalaya.decode.bandhas.plugins.synthetic_plugins import (
    SyntheticRevisitLoopPlugin,
    SyntheticRowMajorPlugin,
    SyntheticSerpentinePlugin,
)


class BandhaRegistry:
    def __init__(self) -> None:
        self._plugins: dict[tuple[str, str], BandhaPlugin] = {}

    def register(self, plugin: BandhaPlugin) -> None:
        key = (plugin.name, plugin.version)
        self._plugins[key] = plugin

    def get(self, name: str, version: str) -> BandhaPlugin | None:
        return self._plugins.get((name, version))

    def list_plugins(self) -> list[dict]:
        return [
            {
                "name": p.name,
                "version": p.version,
                "source_reference": p.source_reference,
                "is_synthetic_test_only": p.is_synthetic_test_only,
                "revisit_policy": p.revisit_policy,
                "coverage_policy": p.coverage_policy,
                "supported_dimensions": p.supported_dimensions,
                "parameter_schema": p.parameter_schema(),
            }
            for p in self._plugins.values()
        ]

    def check_dimensions(self, plugin: BandhaPlugin, rows: int, cols: int) -> list[str]:
        spec = plugin.supported_dimensions or {}
        errors: list[str] = []
        if "exact_rows" in spec and rows != spec["exact_rows"]:
            errors.append(f"Plugin {plugin.name} requires exactly {spec['exact_rows']} rows (got {rows}).")
        if "exact_cols" in spec and cols != spec["exact_cols"]:
            errors.append(f"Plugin {plugin.name} requires exactly {spec['exact_cols']} cols (got {cols}).")
        if "min_rows" in spec and rows < spec["min_rows"]:
            errors.append(f"Plugin {plugin.name} requires at least {spec['min_rows']} rows (got {rows}).")
        if "min_cols" in spec and cols < spec["min_cols"]:
            errors.append(f"Plugin {plugin.name} requires at least {spec['min_cols']} cols (got {cols}).")
        return errors


_registry: BandhaRegistry | None = None


def get_bandha_registry() -> BandhaRegistry:
    global _registry
    if _registry is None:
        _registry = BandhaRegistry()
        # Register clearly labelled synthetic software-test plugins only (no fabricated historical Bandhas)
        _registry.register(SyntheticRowMajorPlugin())
        _registry.register(SyntheticSerpentinePlugin())
        _registry.register(SyntheticRevisitLoopPlugin())
    return _registry
