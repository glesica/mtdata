import tempfile

from mtdata.dataset import Dataset, FetchResult
from mtdata.registry import Registry
from mtdata.storage import CSVBasic, JsonLines
from mtdata.transformer import Transformer

DATA = [
    {'id': '1', 'value': 'one'},
    {'id': '2', 'value': 'two'},
]


class FakeDataset(Dataset):
    @staticmethod
    def name() -> str:
        return 'fake'

    @property
    def dedup_facets(self):
        return ()

    @property
    def dedup_fields(self):
        return ()

    @property
    def transformer(self) -> Transformer:
        return Transformer([('id', None), ('value', None)])

    def fetch(self) -> FetchResult:
        return FetchResult(success=True, message='', data=iter(DATA))


def test_update_feeds_all_stores():
    with tempfile.TemporaryDirectory() as namespace:
        registry = Registry([(FakeDataset, [JsonLines, CSVBasic])])
        results = list(registry.update(namespace))

        assert len(results) == 1
        result = results[0]
        assert result.success
        assert all(store_result.success for store_result in result.store_results)

        for store in (JsonLines(namespace), CSVBasic(namespace)):
            assert list(store.load('fake')) == DATA
