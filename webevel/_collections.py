"""Ordered, duplicate-preserving HTTP fields and parameters."""

from collections.abc import Mapping, MutableMapping

_MISSING = object()


class MultiDict(MutableMapping):
    """Mutable case-sensitive parameters in insertion order."""

    def __init__(self, values=()):
        self._pairs = list(_iter_pairs(values))

    def __getitem__(self, key):
        for name, value in reversed(self._pairs):
            if name == key:
                return value
        raise KeyError(key)

    def __setitem__(self, key, value):
        _remove_pairs(self._pairs, lambda pair: pair[0] == key)
        self.add(key, value)

    def __delitem__(self, key):
        if not _remove_pairs(self._pairs, lambda pair: pair[0] == key):
            raise KeyError(key)

    def __iter__(self):
        return (key for key, _ in self._pairs)

    def __len__(self):
        return len(self._pairs)

    def items(self):
        return iter(self._pairs)

    def values(self):
        return (value for _, value in self._pairs)

    def add(self, key, value):
        self._pairs.append((key, value))

    def getall(self, key):
        return [value for name, value in self._pairs if name == key]

    def pop(self, key, default=_MISSING):
        return _pop_first(self._pairs, key, lambda pair: pair[0] == key, default)

    def popitem(self):
        return _pop_pair(self._pairs)

    def clear(self):
        self._pairs.clear()

    def mixed(self):
        return _mixed(self.items())


class _Headers(MutableMapping):
    """Header view separate from parameter-only aggregation."""

    def __init__(self, values=()):
        self._pairs = list(_iter_pairs(values))

    def __getitem__(self, key):
        i = self._last_index(key)
        if i is None:
            raise KeyError(key)
        return self._pairs[i][1]

    def __setitem__(self, key, value):
        _remove_pairs(self._pairs, self._matches(key))
        self.add(key, value)

    def __delitem__(self, key):
        if not _remove_pairs(self._pairs, self._matches(key)):
            raise KeyError(key)

    def __iter__(self):
        return (key for key, _ in self._pairs)

    def __len__(self):
        return len(self._pairs)

    def items(self):
        return iter(self._pairs)

    def values(self):
        return (value for _, value in self._pairs)

    def add(self, key, value):
        self._pairs.append((key, value))

    def getall(self, key):
        return [value for _, value in filter(self._matches(key), self._pairs)]

    def pop(self, key, default=_MISSING):
        return _pop_first(self._pairs, key, self._matches(key), default)

    def popitem(self):
        return _pop_pair(self._pairs)

    def clear(self):
        self._pairs.clear()

    @property
    def _headerlist(self):
        return self._pairs

    @_headerlist.setter
    def _headerlist(self, values):
        self._pairs[:] = _iter_pairs(values)

    def _transform_last(self, key, transform):
        i = self._last_index(key)
        if i is None:
            return False
        name, value = self._pairs[i]
        self._pairs[i] = name, transform(value)
        return True

    def _last_index(self, key):
        matches = self._matches(key)
        for i in reversed(range(len(self._pairs))):
            if matches(self._pairs[i]):
                return i
        return None

    @staticmethod
    def _matches(key):
        # Scan the live list so direct header edits cannot leave an index stale.
        name = key.lower()
        return lambda pair: pair[0].lower() == name


class _Params(Mapping):
    """Read-only form fields, optionally composed with live query parameters."""

    def __init__(self, form, *, query=None):
        self._sources = (form,) if query is None else (query, form)

    def __getitem__(self, key):
        # Scalar lookup honors source priority, even for empty query values.
        for source in self._sources:
            try:
                return source[key]
            except KeyError:
                pass
        raise KeyError(key)

    def __iter__(self):
        return (key for key, _ in self.items())

    def __len__(self):
        return sum(len(source) for source in self._sources)

    def items(self):
        for source in self._sources:
            yield from source.items()

    def values(self):
        return (value for _, value in self.items())

    def getall(self, key):
        return [value for k, value in self.items() if k == key]

    def mixed(self):
        return _mixed(self.items())


def _iter_pairs(values):
    items = getattr(values, 'items', None)
    return values if items is None else items()


def _remove_pairs(pairs, matches):
    remaining = [pair for pair in pairs if not matches(pair)]
    if len(remaining) == len(pairs):
        return False
    pairs[:] = remaining
    return True


def _pop_first(pairs, key, matches, default):
    for i, pair in enumerate(pairs):
        if matches(pair):
            return pairs.pop(i)[1]
    if default is _MISSING:
        raise KeyError(key)
    return default


def _pop_pair(pairs):
    if not pairs:
        raise KeyError
    # Keyed deletion would also remove earlier occurrences.
    return pairs.pop()


def _mixed(pairs):
    grouped = {}
    for key, value in pairs:
        grouped.setdefault(key, []).append(value)
    return {key: values[0] if len(values) == 1 else values for key, values in grouped.items()}
