import sqlite3
from abc import ABC, abstractmethod
from contextlib import closing
from typing import Iterable, List, Optional, NamedTuple

from .backward import read_backward
from .dataset import Row


class StoreResult(NamedTuple):
    """
    The result of a write operation on a store.

    TODO: We should wrap read operation results as well
    """

    success: bool
    message: str


class Storage(ABC):
    """
    A generic storage manager that can handle writing data to a file
    or other persistence mechanism.
    """

    _namespace: str

    def __init__(self, namespace: str):
        self._namespace = namespace

    @staticmethod
    @abstractmethod
    def name() -> str:
        """
        A human-readable name for the storage implementation. Intended for
        use in the UI.

        By convention, this should be the class name, converted to kabob
        case. So a storage class called ``FancyDatabase`` would be named
        "fancy-database".
        """

    @property
    def namespace(self) -> str:
        """
        The namespace is tied to the instance of the running software
        and should be used to construct storage paths.
        """
        return self._namespace

    @abstractmethod
    def append(
        self,
        name: str,
        data: Iterable[Row],
        dedup_facets: Iterable[str],
        dedup_fields: Iterable[str],
    ) -> StoreResult:
        """
        Append some number of rows to the data currently stored. The
        existing data should remain untouched and the new data should,
        where it makes sense, be stored "after" the existing data.

        The ``name`` is the identifier associated with the dataset being
        stored and should be used to construct any files or tables
        required by the storage implementation.

        If ``dedup_facets`` and ``dedup_fields`` are non-empty, then
        de-duplication must occur before the new data are stored. See the
        documentation for ``Dataset`` for an explanation of these fields.
        """

    @abstractmethod
    def load(self, name: str) -> Iterable[Row]:
        """
        Read in all data and return it as an iterable of rows. The
        implementation may choose to read all rows into memory or
        stream them through an iterator.

        The ``name`` is the identifier associated with the dataset being
        stored and should be used to construct any files or tables
        required by the storage implementation.
        """

    @abstractmethod
    def replace(self, name: str, data: Iterable[Row]) -> StoreResult:
        """
        Delete all data currently stored and replace it with the
        given rows.

        The ``name`` is the identifier associated with the dataset being
        stored and should be used to construct any files or tables
        required by the storage implementation.
        """

    @staticmethod
    def dedup(
        existing_data: Iterable[Row],
        new_data: Iterable[Row],
        dedup_facets: Iterable[str] = (),
        dedup_fields: Iterable[str] = (),
    ) -> Iterable[Row]:
        """
        A helper function to de-duplicate data based on the given facets
        and fields. This algorithm won't work for every possible case,
        but it ought to cover the most common situations nicely.

        Important: the ``existing_data`` iterable MUST be in reverse-
        chronological order. In other words, the first element of this
        iterable must be the most recent row added to the store.

        If ``dedup_facets`` are provided, then for each new row, search
        backward through the existing data to find the most recent row
        that matches on those facets, then compare based on the
        ``dedup_fields``. If they match, then the row will not be included
        in the returned iterable.

        If there are no ``dedup_facets``, but there are ``dedup_fields``,
        then grab the most recent row from the stored data and compare it
        against each row of new data. If any of the new rows match, then
        drop that row and all rows that occurred before it, and add the
        remaining rows to the returned iterable.

        If both dedup parameters are empty, then the new data are passed
        through unfiltered.

        >>> list(Storage.dedup(
        ...   reversed([{'a': 1}, {'a': 2}]),
        ...   [{'a': 3}], [], ['a']))
        [{'a': 3}]
        >>> list(Storage.dedup(
        ...   reversed([{'a': 1}, {'a': 2}]),
        ...   [{'a': 2}, {'a': 3}], [], ['a']))
        [{'a': 3}]
        """
        facets = set(dedup_facets)
        fields = set(dedup_fields)

        deduped_data: List[Row] = []

        if facets:
            for row in new_data:
                matched_row: Optional[Row] = None
                for existing_row in existing_data:
                    matches = True
                    for facet in facets:
                        if row[facet] != existing_row[facet]:
                            matches = False
                            break

                    if matches:
                        matched_row = existing_row
                        break

                if matched_row:
                    equal = True
                    for field in fields:
                        if row[field] != matched_row[field]:
                            equal = False
                            break
                    if not equal:
                        deduped_data.append(row)
                else:
                    deduped_data.append(row)
        else:
            if dedup_fields:
                # This is complicated-ish. We assume that `data` are in
                # chronological order, and therefore if some element, `i`,
                # in `data` matches the last row we've got stored, then
                # every element in the range `[0, i]` is already stored,
                # and every element in the range `(i, N)` is "new".
                last_row = next(iter(existing_data))

                for row in new_data:
                    equal = True
                    for field in fields:
                        if row[field] != last_row[field]:
                            equal = False
                    if equal:
                        deduped_data.clear()
                    else:
                        deduped_data.append(row)
            else:
                for row in new_data:
                    deduped_data.append(row)

        return deduped_data

    def get_path(self, name: str, extension: str) -> str:
        """
        A helper for implementations that use the filesystem. Returns a path
        to a file with the given name and extension, located in a directory
        determined by the ``namespace`` property.
        """
        from os import path

        return path.join(self.namespace, f"{name}.{extension}")


class JsonLines(Storage):
    """
    A storage implementation that writes each row as a single, JSON-formatted
    line in a file. This allows the data to be "streamed" back without
    reading in the entire file. It also allows efficient append operations
    since the old data needn't be loaded in order to add more.

    Data are stored and retrieved in the order they are appended or replaced.
    Therefore, as long as data are always added in chronological order, they
    will remain in that order.
    """

    @staticmethod
    def name() -> str:
        return "json-lines"

    def append(
        self,
        name: str,
        data: Iterable[Row],
        dedup_facets: Iterable[str],
        dedup_fields: Iterable[str],
    ) -> StoreResult:

        for _ in self.load(name):
            break
        else:
            # There are no data (yet) so we can just
            # append all rows in data and return
            return self.replace(name, data)

        existing_data = self.load_backward(name)
        deduped_data = self.dedup(
            existing_data,
            data,
            dedup_facets,
            dedup_fields,
        )

        with open(self.name_to_path(name), "a") as file:
            import json

            for row in deduped_data:
                json.dump(row, file, sort_keys=True)
                file.write("\n")

        return StoreResult(
            success=True,
            message="",
        )

    def load(self, name: str) -> Iterable[Row]:
        try:
            with open(self.name_to_path(name), "r") as file:
                import json

                for line in file:
                    yield json.loads(line)
        except FileNotFoundError:
            # TODO: Handle file not found better
            pass

    def load_backward(self, name: str) -> Iterable[Row]:
        """
        Load data from the store in reverse order. In other words, the
        first row returned is the row that was most recently added to
        the store, and so on.

        TODO: Consider making this abstract on the base class
        """
        try:
            with open(self.name_to_path(name), "rb") as file:
                import json

                for line in read_backward(file):
                    yield json.loads(line)
        except FileNotFoundError:
            # TODO: Handle file not found better
            pass

    def name_to_path(self, name: str) -> str:
        """
        Convert a name to a file path with the correct extension.
        """
        return self.get_path(name, "lines.json")

    def replace(self, name: str, data: Iterable[Row]) -> StoreResult:
        with open(self.name_to_path(name), "w") as file:
            import json

            for row in data:
                json.dump(row, file, sort_keys=True)
                file.write("\n")

        return StoreResult(
            success=True,
            message="",
        )


class CSVBasic(Storage):
    """
    A minimal CSV implementation that uses a `DictWriter` to write rows
    to the indicated file.
    """

    @staticmethod
    def name() -> str:
        return "csv"

    def append(
        self,
        name: str,
        data: Iterable[Row],
        dedup_facets: Iterable[str],
        dedup_fields: Iterable[str],
    ) -> StoreResult:

        for _ in self.load(name):
            break
        else:
            # There are no data (yet) so we can just
            # append all rows in data and return
            return self.replace(name, data)

        existing_data = self.load_backward(name)
        deduped_data = self.dedup(
            existing_data,
            data,
            dedup_facets,
            dedup_fields,
        )

        with open(self.name_to_path(name), "a") as file:
            from csv import DictWriter, QUOTE_NONNUMERIC

            writer = None
            for row in deduped_data:
                if writer is None:
                    writer = DictWriter(
                        file,
                        fieldnames=list(row.keys()),
                        quoting=QUOTE_NONNUMERIC,
                    )
                writer.writerow(row)

        return StoreResult(success=True, message="")

    def load(self, name: str) -> Iterable[Row]:
        from csv import DictReader, QUOTE_NONNUMERIC

        try:
            with open(self.name_to_path(name), "r") as file:
                reader = DictReader(file, quoting=QUOTE_NONNUMERIC)
                for row in reader:
                    yield row
        except FileNotFoundError:
            pass

    def load_backward(self, name: str) -> Iterable[Row]:
        """
        Load the data in reverse order. Used for de-duplication.
        """
        from csv import DictReader, QUOTE_NONNUMERIC
        from itertools import chain

        # We have to kind of hack this because the reader doesn't have
        # support for loading a CSV backward.

        # First grab the header line
        with open(self.name_to_path(name), "r") as header_file:
            header_line = header_file.readline()

        # Then read the file backward and parse each line, but adding
        # the header line at the beginning of the iterator. Skip the
        # last line of the iterator since that's the header row again.
        with open(self.name_to_path(name), "rb") as data_file:
            reader = DictReader(
                chain([header_line], read_backward(data_file)),
                quoting=QUOTE_NONNUMERIC,
            )

            curr = next(reader, None)
            if curr is None:
                return

            while True:
                prev = curr
                curr = next(reader, None)
                if prev is not None:
                    if curr is None:
                        break
                    else:
                        yield prev

    def replace(self, name: str, data: Iterable[Row]) -> StoreResult:
        with open(self.name_to_path(name), "w") as file:
            from csv import DictWriter, QUOTE_NONNUMERIC

            writer = None
            for row in data:
                if writer is None:
                    writer = DictWriter(
                        file,
                        fieldnames=list(row.keys()),
                        quoting=QUOTE_NONNUMERIC,
                    )
                    writer.writeheader()
                writer.writerow(row)

        return StoreResult(
            success=True,
            message="",
        )

    def name_to_path(self, name: str) -> str:
        """
        Name to path conversion that assumes the file extension.
        """
        return self.get_path(name, "csv")


class SQLite(Storage):
    """
    Store each dataset in a separate SQLite database. The ``data`` table
    has one column per field, with rows ordered by insertion. Rows in a
    batch must have the same fields and use SQLite-compatible values.
    """

    @staticmethod
    def name() -> str:
        return "sqlite"

    def name_to_path(self, name: str) -> str:
        """
        Convert a dataset name to its database path.
        """
        return self.get_path(name, "db")

    @staticmethod
    def _columns(fields: Iterable[str]) -> str:
        return ", ".join('"' + field.replace('"', '""') + '"' for field in fields)

    @staticmethod
    def _rowid(fields: Iterable[str]) -> str:
        # A dataset column can hide any of SQLite's aliases for the row ID.
        names = {field.lower() for field in fields}
        for alias in ("_rowid_", "rowid", "oid"):
            if alias not in names:
                return alias
        raise ValueError("The fields hide all SQLite row ID aliases")

    def _rows(
        self,
        conn: sqlite3.Connection,
        reverse: bool,
        latest_by: Optional[Iterable[str]] = None,
    ) -> Iterable[Row]:
        columns = [col[1] for col in conn.execute("PRAGMA table_info(data)")]
        if not columns:
            return

        rowid = self._rowid(columns)
        query = "SELECT * FROM data"
        if latest_by is not None:
            # Only the latest row for each facet can affect de-duplication.
            latest = f"SELECT MAX({rowid}) FROM data"
            if latest_by:
                latest += f" GROUP BY {self._columns(latest_by)}"
            query += f" WHERE {rowid} IN ({latest})"
        order = "DESC" if reverse else "ASC"
        conn.row_factory = sqlite3.Row
        for row in conn.execute(f"{query} ORDER BY {rowid} {order}"):
            yield dict(row)

    def _insert(self, conn: sqlite3.Connection, data: Iterable[Row]) -> None:
        from itertools import chain

        rows = iter(data)
        first = next(rows, None)
        if first is None:
            return

        fields = tuple(first)
        field_names = set(fields)
        self._rowid(fields)  # Ensure we can retrieve the rows in order.
        columns = self._columns(fields)
        placeholders = ", ".join("?" for _ in fields)

        def values(row: Row) -> tuple:
            if row.keys() != field_names:
                raise ValueError("Rows in a batch must have the same fields")
            return tuple(row[field] for field in fields)

        conn.execute(f"CREATE TABLE IF NOT EXISTS data ({columns})")
        conn.executemany(
            f"INSERT INTO data ({columns}) VALUES ({placeholders})",
            (values(row) for row in chain([first], rows)),
        )

    def append(
        self,
        name: str,
        data: Iterable[Row],
        dedup_facets: Iterable[str],
        dedup_fields: Iterable[str],
    ) -> StoreResult:
        facets = tuple(dedup_facets)
        fields = tuple(dedup_fields)
        with closing(sqlite3.connect(self.name_to_path(name))) as conn:
            conn.execute("BEGIN")
            if facets or fields:
                existing = list(self._rows(conn, reverse=True, latest_by=facets))
                if existing:
                    data = self.dedup(existing, data, facets, fields)
            self._insert(conn, data)
            conn.commit()
        return StoreResult(success=True, message="")

    def _load(self, name: str, reverse: bool) -> Iterable[Row]:
        from os import path

        filename = self.name_to_path(name)
        if path.exists(filename):
            with closing(sqlite3.connect(filename)) as conn:
                yield from self._rows(conn, reverse)

    def load(self, name: str) -> Iterable[Row]:
        return self._load(name, reverse=False)

    def load_backward(self, name: str) -> Iterable[Row]:
        """
        Load the data in reverse order.
        """
        return self._load(name, reverse=True)

    def replace(self, name: str, data: Iterable[Row]) -> StoreResult:
        with closing(sqlite3.connect(self.name_to_path(name))) as conn:
            conn.execute("BEGIN")
            conn.execute("DROP TABLE IF EXISTS data")
            self._insert(conn, data)
            conn.commit()
        return StoreResult(success=True, message="")
