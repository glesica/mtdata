import tempfile

from mtdata.manifest import get_store
from mtdata.storage import JsonLines, CSVBasic, SQLite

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


def test_sqlite_storage(tmp_path):
    import sqlite3
    from contextlib import closing

    assert get_store('sqlite') is SQLite
    sto = SQLite(str(tmp_path))
    path = tmp_path / 'sample.db'
    assert list(sto.load('sample')) == []
    assert not path.exists()

    assert sto.append('sample', iter(DATA), [], ['c']).success
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('SELECT c FROM data ORDER BY rowid').fetchall() == [
            (3,), (30,), (300,)
        ]

    sto = SQLite(str(tmp_path))
    assert list(sto.load('sample')) == DATA
    assert list(sto.load_backward('sample')) == DATA[::-1]
    assert sto.append('sample', DATA, [], []).success
    assert list(sto.load('sample')) == DATA * 2

    assert sto.replace('sample', DATA).success
    sto.append('sample', [DATA[0], DATA[2], DATA[1]], [], ['c'])
    assert list(sto.load('sample')) == DATA + [DATA[1]]

    assert sto.replace('sample', []).success
    assert list(sto.load('sample')) == []
    sto.append('sample', DATA, [], ['c'])
    assert list(sto.load('sample')) == DATA


def test_sqlite_facets(tmp_path):
    sto = SQLite(str(tmp_path))
    rows = [
        {'site': 'A', 'time': 1},
        {'site': 'B', 'time': 1},
        {'site': 'A', 'time': 2},
    ]
    sto.replace('readings', rows)
    new = [{'site': 'B', 'time': 2}, {'site': 'C', 'time': 1}]
    sto.append('readings', rows[1:] + new, ['site'], ['time'])
    assert list(sto.load('readings')) == rows + new


def test_sqlite_columns(tmp_path):
    sto = SQLite(str(tmp_path))
    rows = [
        {'select': '001', 'a"b': None, '_rowid_': 2},
        {'a"b': 1.5, 'select': "O'Brien", '_rowid_': 1},
    ]
    sto.replace('sample', DATA)
    sto.replace('sample', iter(rows))
    sto.append('sample', rows, [], ['select'])
    assert list(sto.load('sample')) == rows


def test_sqlite_failed_replace(tmp_path):
    import pytest

    sto = SQLite(str(tmp_path))
    sto.replace('sample', DATA)
    with pytest.raises(ValueError):
        sto.replace('sample', [{'a': 1}, {'a': 2, 'b': 3}])
    assert list(sto.load('sample')) == DATA
