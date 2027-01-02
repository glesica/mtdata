import tempfile

import pytest

from mtdata.storage import CSVBasic, JsonLines, Storage, StoreResult

DATA = [
    {
        'c': 3,
        'a': 1,
        'b': 2,
    },
    {
        'c': 30,
        'a': 10,
        'b': 20,
    },
    {
        'c': 300,
        'a': 100,
        'b': 200,
    }
]


def test_json_lines_storage():
    import os

    file, path = tempfile.mkstemp(suffix='.lines.json')
    name = path.split('.')[0]
    os.close(file)

    sto = JsonLines('')

    sto.append(name, DATA, [], [])
    with open(path, 'r') as file:
        assert len(list(file)) == 3

    sto.replace(name, DATA)
    with open(path, 'r') as file:
        assert len(list(file)) == 3

    sto.append(name, DATA, [], [])
    with open(path, 'r') as file:
        assert len(list(file)) == 6

    data = list(sto.load(name))
    assert len(data) == 6
    assert data[0]['a'] == 1
    assert data[1]['b'] == 20
    assert data[2]['c'] == 300
    assert data[3]['a'] == 1
    assert data[4]['b'] == 20
    assert data[5]['c'] == 300

    sto.replace(name, DATA)
    with open(path, 'r') as file:
        assert len(list(file)) == 3

    data = list(sto.load(name))
    assert len(data) == 3

    # Only DATA[1] should be added now because of de-duplication.
    sto.append(name, [DATA[0], DATA[2], DATA[1]], [], ['c'])
    with open(path, 'r') as file:
        assert len(list(file)) == 4

    data = list(sto.load(name))
    assert len(data) == 4
    assert data[0]['c'] == 3
    assert data[1]['c'] == 30
    assert data[2]['c'] == 300
    assert data[3]['c'] == 30


def test_csv_storage():
    import os

    file, path = tempfile.mkstemp(suffix='.csv')
    name = path.split('.')[0]
    os.close(file)

    sto = CSVBasic('')

    sto.append(name, DATA, [], [])
    with open(path, 'r') as file:
        assert len(list(file)) == 4

    sto.replace(name, DATA)
    with open(path, 'r') as file:
        lines = list(file)
        assert len(lines) == 4
        assert lines[0] == '"c","a","b"\n'
        assert lines[1] == '3,1,2\n'
        assert lines[2] == '30,10,20\n'
        assert lines[3] == '300,100,200\n'
    
    sto.append(name, DATA, [], [])
    with open(path, 'r') as file:
        lines = list(file)
        assert len(lines) == 7
        assert lines[0] == '"c","a","b"\n'
        assert lines[1] == '3,1,2\n'
        assert lines[2] == '30,10,20\n'
        assert lines[3] == '300,100,200\n'
        assert lines[4] == '3,1,2\n'
        assert lines[5] == '30,10,20\n'
        assert lines[6] == '300,100,200\n'

    data = list(sto.load(name))
    assert len(data) == 6
    assert data[0]['a'] == 1
    assert data[1]['b'] == 20
    assert data[2]['c'] == 300
    assert data[3]['a'] == 1
    assert data[4]['b'] == 20
    assert data[5]['c'] == 300

    sto.replace(name, DATA)
    with open(path, 'r') as file:
        assert len(list(file)) == 4

    data = list(sto.load(name))
    assert len(data) == 3


def test_storage_load_backward_is_abstract():
    assert "load_backward" in Storage.__abstractmethods__

    class IncompleteStorage(Storage):
        @staticmethod
        def name():
            return "incomplete"

        def append(self, name, data, dedup_facets, dedup_fields):
            return StoreResult(success=True, message="")

        def load(self, name):
            return []

        def replace(self, name, data):
            return StoreResult(success=True, message="")

    with pytest.raises(TypeError):
        IncompleteStorage("ns")

    class CompleteStorage(IncompleteStorage):
        def load_backward(self, name):
            return reversed(list(self.load(name)))

    sto = CompleteStorage("ns")
    assert list(sto.load_backward("example")) == []


def test_json_lines_load_backward(tmp_path):
    sto = JsonLines(str(tmp_path))

    assert list(sto.load_backward("missing")) == []

    sto.replace("sample", DATA)
    data = list(sto.load_backward("sample"))
    assert data == list(reversed(DATA))


def test_csv_load_backward(tmp_path):
    sto = CSVBasic(str(tmp_path))

    assert list(sto.load_backward("missing")) == []

    sto.replace("sample", DATA)
    data = list(sto.load_backward("sample"))
    assert len(data) == 3
    assert [row["a"] for row in data] == [100, 10, 1]
    assert [row["b"] for row in data] == [200, 20, 2]
    assert [row["c"] for row in data] == [300, 30, 3]
