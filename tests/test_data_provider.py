import os
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

PROGRAM = Path(__file__).resolve().parent.parent / 'program'
if str(PROGRAM) not in sys.path:
    sys.path.insert(0, str(PROGRAM))

import data_provider
import public_research as pr


class PartialProvider(data_provider.DataProvider):
    name = 'partial-mock'

    def __init__(self, history_values=None):
        self._history_values = history_values
        self.calls = []

    def fetch_history_values(self, sec):
        self.calls.append(('fetch_history_values', sec))
        if self._history_values is None:
            return NotImplemented
        return self._history_values


class DataProviderTests(unittest.TestCase):
    def tearDown(self):
        data_provider.reset_provider()

    def test_default_provider_is_none_and_get_provider_returns_default_free(self):
        with patch.dict(os.environ, {'CAITOU_DATA_PROVIDER': ''}):
            data_provider.reset_provider()
            self.assertIsNone(data_provider.active_provider())
            self.assertIsInstance(data_provider.get_provider(), data_provider.DefaultFreeProvider)

    def test_set_and_reset_provider_validation(self):
        with self.assertRaises(TypeError):
            data_provider.set_provider(object())
        p = PartialProvider()
        data_provider.set_provider(p)
        self.assertIs(data_provider.active_provider(), p)
        data_provider.reset_provider()
        self.assertIsNone(data_provider.active_provider())

    def test_partial_override_and_fallback_on_not_implemented(self):
        p = PartialProvider(history_values=[{'date': '2025-06-02', 'value': 12.0, 'source': 'custom'}])
        data_provider.set_provider(p)
        out = data_provider.call_or_fallback('fetch_history_values', lambda s: ['fallback'], '000333.SZ')
        self.assertEqual(out[0]['source'], 'custom')
        fallback = data_provider.call_or_fallback('market_quote', lambda s, d: {'source': 'default'}, '000333.SZ', None)
        self.assertEqual(fallback['source'], 'default')

    def test_env_spec_loader_and_invalid_specs(self):
        mod = types.ModuleType('_caitou_test_provider_mod')
        mod.make_provider = lambda: PartialProvider()
        with patch.dict(sys.modules, {'_caitou_test_provider_mod': mod}):
            with patch.dict(os.environ, {'CAITOU_DATA_PROVIDER': '_caitou_test_provider_mod:make_provider'}):
                data_provider.reset_provider()
                prov = data_provider.active_provider()
                self.assertIsInstance(prov, PartialProvider)
        for bad in ('no_colon', ':attr', 'mod:'):
            with patch.dict(os.environ, {'CAITOU_DATA_PROVIDER': bad}):
                data_provider.reset_provider()
                with self.assertRaises(ValueError):
                    data_provider.active_provider()

    def test_public_research_fetch_history_routes_through_provider(self):
        custom_prices = [{'date': '2025-06-02', 'value': 15.0, 'price': 50.0, 'market_cap': 1e11, 'source': 'mock-provider'}]
        p = PartialProvider(history_values=custom_prices)
        data_provider.set_provider(p)
        with patch.object(pr, 'fetch_indicators', return_value=[]):
            res = pr.fetch_history('000333.SZ')
        self.assertIn(('fetch_history_values', '000333.SZ'), p.calls)
        self.assertIn('history', res['research'])
        self.assertEqual(len(res['research']['history']['points']), 1)
        self.assertEqual(res['research']['history']['points'][0]['pe_source'], 'mock-provider')
