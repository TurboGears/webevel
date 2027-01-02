"""HTTP preference matching over ordered, parsed ranges."""

import re

from ._header_values import _QUOTED, _TOKEN, _split_quoted, _unquote

_WEIGHT = re.compile(r'q=(0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?)', re.IGNORECASE)
_MEDIA = re.compile(rf'({_TOKEN})/({_TOKEN})')
_MEDIA_PARAMETER = re.compile(rf'({_TOKEN})=({_TOKEN}|{_QUOTED})')
_LANGUAGE = re.compile(r'(?:[A-Za-z]{1,8}(?:-[A-Za-z0-9]{1,8})*|\*)')


class _Preferences:
    def __init__(self, value):
        self._missing = value is None
        self._entries = []
        if value is not None:
            for field in _split_quoted(value, ','):
                if field:
                    name, key, weight = self._parse(field)
                    self._entries.append((name, key, weight))

    def __iter__(self):
        return (name for name, _, _ in self._positive())

    def __contains__(self, offer):
        return self.quality(offer) is not None

    def quality(self, offer):
        weight, _ = self._effective_weight(offer)
        return weight or None

    def best_match(self, offers, default_match=None):
        matches = self._filter(offers)
        return matches[0][0] if matches else default_match

    def _positive(self):
        return sorted((entry for entry in self._entries if entry[2]), key=lambda entry: -entry[2])

    def _filter(self, offers):
        matches = []
        for offer in offers:
            weight, order = self._effective_weight(offer)
            if weight:
                matches.append((offer, weight, order))
        matches.sort(key=lambda match: (-match[1], match[2] if self._range_order else 0))
        return [(offer, weight) for offer, weight, _ in matches]

    def _effective_weight(self, offer):
        if not isinstance(offer, str):
            raise TypeError('Offers must be strings')
        if self._missing:
            return 1.0, 0
        key = self._offer_key(offer)
        best, result = None, (self._unmatched_weight(key), 0)
        for order, (_, preference, weight) in enumerate(self._entries):
            specificity = self._specificity(preference, key)
            if specificity is not None and (best is None or specificity > best):
                best, result = specificity, (weight, order)
        return result

    _range_order = False
    _offer_key = staticmethod(str.lower)

    @staticmethod
    def _unmatched_weight(key):
        return 0.0


class _MediaPreferences(_Preferences):
    acceptable_offers = _Preferences._filter

    @staticmethod
    def _parse(field):
        return _media_preference(field, weighted=True)

    @staticmethod
    def _offer_key(offer):
        return _media_preference(offer, weighted=False)[1]

    @staticmethod
    def _specificity(preference, offer):
        major, minor, params = preference
        offered_major, offered_minor, offered_params = offer
        if ((major == '*' or major == offered_major) and (minor == '*' or minor == offered_minor)
                and params.items() <= offered_params.items()):
            return (major != '*', minor != '*', len(params))
        return None


class _EncodingPreferences(_Preferences):
    acceptable_offers = _Preferences._filter
    _syntax = re.compile(_TOKEN)

    def _parse(self, field):
        return _weighted_token(field, self._syntax)

    @staticmethod
    def _specificity(preference, offer):
        if preference == '*':
            return 0
        return 1 if preference == offer else None

    @staticmethod
    def _unmatched_weight(key):
        return 1.0 if key == 'identity' else 0.0


class _LanguagePreferences(_Preferences):
    _range_order = True
    basic_filtering = _Preferences._filter

    def lookup(self, language_tags=None, default_range=None, default_tag=None, default=None):
        if default_tag is None and default is None:
            raise TypeError('Specify default_tag or default')
        if self._missing:
            if default_tag is not None:
                return default_tag
            return default() if callable(default) else default
        if default_range == '*':
            raise ValueError('default_range cannot be *')
        # Lookup skips positive wildcards and treats non-wildcard zero weights
        # as exact exclusions; basic filtering uses prefix exclusions instead.
        ranges = {}
        for _, name, weight in self._entries:
            ranges.setdefault(name, weight)
        excluded = {name for name, weight in ranges.items() if not weight}
        allowed = {}
        if language_tags is not None:
            for tag in language_tags:
                if not isinstance(tag, str):
                    raise TypeError('Offers must be strings')
                if tag.lower() not in excluded:
                    allowed.setdefault(tag.lower(), tag)

        candidates = [name for name in sorted(ranges, key=ranges.get, reverse=True)
                      if name != '*' and ranges[name]]
        if default_range is not None and '*' not in excluded:
            candidates.append(default_range.lower())
        for candidate in candidates:
            subtags = candidate.split('-')
            while subtags:
                if match := allowed.get('-'.join(subtags)):
                    return match
                subtags.pop()
                if len(subtags) > 1 and len(subtags[-1]) == 1:
                    subtags.pop()
        if default_tag is not None and not {'*', default_tag.lower()} & excluded:
            return default_tag
        return default() if callable(default) else default

    @staticmethod
    def _parse(field):
        return _weighted_token(field, _LANGUAGE)

    @staticmethod
    def _specificity(preference, offer):
        if preference == '*':
            return 0
        if offer == preference or offer.startswith(preference + '-'):
            return len(preference)
        return None


def _weighted_token(field, syntax):
    token, sep, weight = field.partition(';')
    token = token.rstrip(' \t')
    if not syntax.fullmatch(token):
        raise ValueError('Invalid preference range')
    return token, token.lower(), _parse_weight(weight.strip(' \t')) if sep else 1.0


def _media_preference(field, *, weighted):
    # Quoted media parameter values can contain either field delimiter.
    fields = iter(_split_quoted(field, ';'))
    media = next(fields)
    match = _MEDIA.fullmatch(media)
    if not match or (match[1] == '*' and match[2] != '*'):
        raise ValueError('Invalid media range')
    major, minor = (part.lower() for part in match.groups())
    params = {}
    name = [media]
    weight = None
    for part in fields:
        if not part:
            continue
        match = _MEDIA_PARAMETER.fullmatch(part)
        if not match:
            raise ValueError('Invalid media parameter')
        key = match[1].lower()
        if weighted and key == 'q':
            if weight is not None:
                raise ValueError('Repeated preference quality')
            weight = _parse_weight(part)
            continue
        if key in params:
            raise ValueError('Repeated media parameter')
        value = _unquote(match[2])
        params[key] = value.lower() if key == 'charset' else value
        name.append(part)
    return ';'.join(name), (major, minor, params), 1.0 if weight is None else weight


def _parse_weight(value):
    if not (match := _WEIGHT.fullmatch(value)):
        raise ValueError('Invalid preference quality')
    return float(match[1])
