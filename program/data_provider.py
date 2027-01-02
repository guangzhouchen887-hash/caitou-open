"""Pluggable market/fundamental data provider interface for Caitou.

Default mode uses the built-in free Eastmoney / Tencent / AKShare functions in
``public_research``. Advanced users can configure ``CAITOU_DATA_PROVIDER`` to
``module.path:factory_or_class`` (for example, wrapping Tushare or a local
warehouse). Any method returning ``NotImplemented`` automatically falls back to
the default free source.
"""

import importlib
import os
import threading

_LOCK = threading.Lock()
_EXPLICIT_PROVIDER = None
_LOADED_ENV_SPEC = None
_ENV_PROVIDER = None


class DataProvider:
    """Base interface for optional custom data providers."""

    name = 'custom'

    def market_quote(self, sec, today):
        return NotImplemented

    def statements(self, sec, table, dates):
        return NotImplemented

    def fetch_indicators(self, sec, *, use_akshare=True, page_size=50, pages=2):
        return NotImplemented

    def fetch_history_values(self, sec):
        return NotImplemented


class DefaultFreeProvider(DataProvider):
    """Wraps the built-in free Eastmoney / Tencent / AKShare adapters."""

    name = 'default-free'

    def market_quote(self, sec, today):
        import public_research as pr
        return pr.market_quote(sec, today)

    def statements(self, sec, table, dates):
        import public_research as pr
        return pr.statements(sec, table, dates)

    def fetch_indicators(self, sec, *, use_akshare=True, page_size=50, pages=2):
        import public_research as pr
        return pr.fetch_indicators(sec, use_akshare=use_akshare, page_size=page_size, pages=pages)

    def fetch_history_values(self, sec):
        import public_research as pr
        return pr.fetch_history_values(sec)


def _load_provider_from_spec(spec):
    if not isinstance(spec, str) or ':' not in spec:
        raise ValueError(f'Invalid CAITOU_DATA_PROVIDER spec (expected module:attr): {spec!r}')
    mod_name, attr_name = spec.split(':', 1)
    mod_name, attr_name = mod_name.strip(), attr_name.strip()
    if not mod_name or not attr_name:
        raise ValueError(f'Invalid CAITOU_DATA_PROVIDER spec (empty module or attr): {spec!r}')
    module = importlib.import_module(mod_name)
    target = getattr(module, attr_name)
    instance = target() if callable(target) else target
    if not isinstance(instance, DataProvider):
        raise TypeError(f'Provider {spec!r} must return a DataProvider instance')
    return instance


def set_provider(provider):
    """Explicitly install a DataProvider (or None to clear)."""
    global _EXPLICIT_PROVIDER
    if provider is not None and not isinstance(provider, DataProvider):
        raise TypeError('provider must be a DataProvider instance or None')
    with _LOCK:
        _EXPLICIT_PROVIDER = provider


def reset_provider():
    """Clear both explicit and env-loaded providers."""
    global _EXPLICIT_PROVIDER, _LOADED_ENV_SPEC, _ENV_PROVIDER
    with _LOCK:
        _EXPLICIT_PROVIDER = None
        _LOADED_ENV_SPEC = None
        _ENV_PROVIDER = None


def active_provider():
    """Return the active custom provider, or None when using default free sources."""
    global _LOADED_ENV_SPEC, _ENV_PROVIDER
    with _LOCK:
        if _EXPLICIT_PROVIDER is not None:
            return _EXPLICIT_PROVIDER
        spec = os.getenv('CAITOU_DATA_PROVIDER', '').strip()
        if not spec:
            _LOADED_ENV_SPEC = None
            _ENV_PROVIDER = None
            return None
        if spec != _LOADED_ENV_SPEC:
            _ENV_PROVIDER = _load_provider_from_spec(spec)
            _LOADED_ENV_SPEC = spec
        return _ENV_PROVIDER


def get_provider():
    """Return the active custom provider or a DefaultFreeProvider instance."""
    return active_provider() or DefaultFreeProvider()


def call_or_fallback(method_name, default_fn, *args, **kwargs):
    """Invoke ``method_name`` on the active custom provider, falling back cleanly.

    When no custom provider is installed, ``default_fn`` is called directly so
    existing module-level patching in unit tests continues to work unchanged.
    """
    provider = active_provider()
    if provider is None:
        return default_fn(*args, **kwargs)
    method = getattr(provider, method_name, None)
    if method is None:
        return default_fn(*args, **kwargs)
    result = method(*args, **kwargs)
    if result is NotImplemented:
        return default_fn(*args, **kwargs)
    return result
