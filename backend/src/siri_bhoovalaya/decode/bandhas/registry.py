"""Bandha plugin registry: registration, discovery, version lookup, category enforcement and compatibility checks."""

from siri_bhoovalaya.decode.bandhas.base import (
    CATEGORY_DOCUMENTED_HISTORICAL,
    CATEGORY_SYNTHETIC_TEST,
    BandhaPlugin,
)
from siri_bhoovalaya.decode.bandhas.plugins.documented_bandhas import (
    CakraBandhaPlugin,
    NavamankaBandhaPlugin,
    ShreniBandhaPlugin,
)
from siri_bhoovalaya.decode.bandhas.plugins.synthetic_plugins import (
    SyntheticRevisitLoopPlugin,
    SyntheticRowMajorPlugin,
    SyntheticSerpentinePlugin,
)
from siri_bhoovalaya.decode.specification import is_method_established


class PluginRegistrationError(ValueError):
    pass


class BandhaRegistry:
    def __init__(self) -> None:
        self._plugins: dict[tuple[str, str], BandhaPlugin] = {}

    def register(self, plugin: BandhaPlugin) -> None:
        if plugin.category == CATEGORY_DOCUMENTED_HISTORICAL and not is_method_established(plugin.method_id):
            raise PluginRegistrationError(
                f"Plugin {plugin.name}@{plugin.version} claims DOCUMENTED_HISTORICAL but method "
                f"{plugin.method_id!r} is not an ESTABLISHED, example-backed specification."
            )
        self._plugins[(plugin.name, plugin.version)] = plugin

    def get(self, name: str, version: str) -> BandhaPlugin | None:
        return self._plugins.get((name, version))

    def list_plugins(self, categories: set[str] | None = None, include_test: bool = True) -> list[dict]:
        out = []
        for p in self._plugins.values():
            if categories is not None and p.category not in categories:
                continue
            if categories is None and not include_test and p.category == CATEGORY_SYNTHETIC_TEST:
                continue
            out.append(p.descriptor())
        return out

    def list_historical(self) -> list[dict]:
        return self.list_plugins(categories={CATEGORY_DOCUMENTED_HISTORICAL})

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
        if "rows_divisible_by" in spec and rows % spec["rows_divisible_by"] != 0:
            errors.append(f"Plugin {plugin.name} requires rows divisible by {spec['rows_divisible_by']} (got {rows}).")
        if "cols_divisible_by" in spec and cols % spec["cols_divisible_by"] != 0:
            errors.append(f"Plugin {plugin.name} requires cols divisible by {spec['cols_divisible_by']} (got {cols}).")
        return errors


_registry: BandhaRegistry | None = None


def get_bandha_registry() -> BandhaRegistry:
    global _registry
    if _registry is None:
        _registry = BandhaRegistry()
        # Source-verified documented Siri Bhoovalaya Bandha plugins (verified against PDF p.6, p.13, p.14)
        _registry.register(CakraBandhaPlugin())
        _registry.register(ShreniBandhaPlugin())
        _registry.register(NavamankaBandhaPlugin())
        # Synthetic plugins are registered ONLY as SYNTHETIC_TEST fixtures for unit/integration tests.
        _registry.register(SyntheticRowMajorPlugin())
        _registry.register(SyntheticSerpentinePlugin())
        _registry.register(SyntheticRevisitLoopPlugin())
    return _registry
