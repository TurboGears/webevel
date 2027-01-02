"""Request preference contracts and WebOb comparisons (see step09-negotiation.md)."""
from functools import partial

import pytest

from conftest import http_test, make_request, webob_request
from webevel import Request
from webevel.exc import HTTPBadRequest


@pytest.mark.parametrize("value,expected", [
    pytest.param(None, [], id="missing"),
    pytest.param("da, en-gb;q=0.8", ["da", "en-gb"], id="descending"),
    pytest.param("en-gb;q=0.8, da", ["da", "en-gb"], id="ascending"),
    pytest.param("fr;q=0.5, it, da;q=0.5, en;q=0", ["it", "fr", "da"], id="ties-and-zero"),
])
@http_test
async def test_shared_language_preferences(comparison_request, value, expected):
    headers = {} if value is None else {"Accept-Language": value}
    async with comparison_request(headers=headers) as (request, _):
        assert list(request.accept_language) == expected


@pytest.mark.parametrize("value,expected", [
    pytest.param("text/html", [("text/html", 1.0)], id="html"),
    pytest.param("application/xml", [("application/xml", 1.0)], id="xml"),
    pytest.param("application/xml,*/*", [("application/xml", 1.0), ("text/html", 1.0)], id="wildcard"),
])
@http_test
async def test_shared_mime_parsing(comparison_request, value, expected):
    async with comparison_request(headers={"Accept": value}) as (request, _):
        assert request.accept.acceptable_offers(["application/xml", "text/html"]) == expected


@pytest.mark.parametrize("value,offers", [
    pytest.param("*/*, text/*", ["application/x-foo", "text/plain"], id="wildcard-first"),
    pytest.param("text/plain, message/*", ["message/x-foo", "text/plain"], id="exact-first"),
    pytest.param("image/*, application/xml", ["image/png", "application/xml"], id="mimeparse-tie"),
    pytest.param("text/*, application/json", ["text/html", "application/json"], id="media-tie"),
])
@http_test
async def test_shared_media_filter_preserves_server_order(comparison_request, value, offers):
    async with comparison_request(headers={"Accept": value}) as (request, _):
        assert request.accept.acceptable_offers(offers) == [(offer, 1.0) for offer in offers]
        assert request.accept.acceptable_offers(offers[::-1]) == [(offer, 1.0) for offer in offers[::-1]]


@pytest.mark.parametrize("value,offers,expected", [
    pytest.param("application/xbel+xml", ["application/xbel+xml", "application/xml"], "application/xbel+xml", id="xbel"),
    pytest.param("application/xbel+xml; q=1", ["application/xbel+xml", "application/xml"], "application/xbel+xml", id="weighted-xbel"),
    pytest.param("application/xml; q=1", ["application/xbel+xml", "application/xml"], "application/xml", id="xml"),
    pytest.param("application/*; q=1", ["application/xbel+xml", "application/xml"], "application/xbel+xml", id="type-wildcard"),
    pytest.param("*/*", ["application/xbel+xml", "application/xml"], "application/xbel+xml", id="any-type"),
    pytest.param("text/*;q=0.5,*/*; q=0.1", ["application/xbel+xml", "text/xml"], "text/xml", id="weighted-wildcard"),
    pytest.param("text/html,application/atom+xml; q=0.9", ["application/xbel+xml", "text/xml"], None, id="no-match"),
    pytest.param("application/json, text/javascript, */*", ["application/json", "text/html"], "application/json", id="json-wildcard"),
    pytest.param("application/json, text/html;q=0.9", ["application/json", "text/html"], "application/json", id="weighted-json"),
    pytest.param("image/png", ["image/png", "application/xml"], "image/png", id="png"),
    pytest.param("image/*", ["image/png", "application/xml"], "image/png", id="image-wildcard"),
])
@http_test
async def test_shared_mimeparse_best_match(comparison_request, value, offers, expected):
    async with comparison_request(headers={"Accept": value}) as (request, _):
        assert request.accept.best_match(offers) == expected


@http_test
async def test_shared_put_negotiation(comparison_request):
    body = b"var1=value1&var2=value2&rep=1&rep=2"
    async with comparison_request(method="PUT", path="/test", query_string="check=a&check=b&name=Bob",
                                  body=body, headers={"Content-Type": "application/x-www-form-urlencoded",
                                                      "Content-Length": str(len(body))}) as (request, _):
        assert "text/html" in request.accept
        request.headers["Accept"] = "text/html;q=0.5, application/xhtml+xml;q=1"
        assert "text/html" in request.accept
        assert request.accept.best_match(["text/html", "application/xhtml+xml"]) == "application/xhtml+xml"
        request.headers["Accept-Language"] = "es, pt-BR"
        assert request.accept_language.best_match(["es"]) == "es"


@pytest.mark.parametrize("value", [None, "", ", utf-7;q=0.2, utf-8;q =0.3",
                                   "iso-8859-5;q=0.372,unicode-1-1;q=0.977,UTF-8, *;q=0.000"],
                         ids=["missing", "empty", "malformed", "weighted"])
@http_test
async def test_shared_accept_charset_raw(comparison_request, value):
    headers = {} if value is None else {"Accept-Charset": value}
    async with comparison_request(headers=headers) as (request, _):
        assert request.headers.get("Accept-Charset") == value


@http_test
async def test_accept_charset_has_no_typed_parser(proto):
    async with make_request(proto, headers={"Accept-Charset": "UTF-8"}) as (request, _):
        assert not hasattr(request, "accept_charset")


@pytest.mark.parametrize("header,property_name,value", [
    pytest.param("Accept", "accept", "text/html;q=banana", id="media-quality"),
    pytest.param("Accept", "accept", "text/html;charset = utf-8", id="media-parameter-spacing"),
    pytest.param("Accept", "accept", 'text/html;param=val;q=1;extparam=\x19', id="media-control"),
    pytest.param("Accept-Encoding", "accept_encoding", ", gzip;q=0.2, compress;q =0.3", id="encoding"),
    pytest.param("Accept-Language", "accept_language", ", da;q=0.2, en-gb;q =0.3", id="language"),
])
@http_test
async def test_malformed_preference_is_raw_until_structured_access(proto, header, property_name, value):
    async with make_request(proto, headers={header: value}) as (request, _):
        assert request.headers[header] == value
        with pytest.raises(HTTPBadRequest) as error:
            getattr(request, property_name)
        assert error.value.status_int == 400
        assert request.headers[header] == value


@http_test
async def test_shared_unsupported_media_is_valid(comparison_request):
    async with comparison_request(headers={"Accept": "image/png"}) as (request, _):
        assert request.accept.acceptable_offers(["text/html"]) == []
        assert request.accept.quality("text/html") is None
        assert request.accept.best_match(["text/html"]) is None
        assert request.accept.best_match(["text/html"], default_match="text/plain") == "text/plain"


@pytest.mark.parametrize("header,property_name,filter_name,offers,empty", [
    pytest.param("Accept", "accept", "acceptable_offers", ["text/html", "application/json"], [], id="media"),
    pytest.param("Accept-Encoding", "accept_encoding", "acceptable_offers", ["gzip", "identity"], [("identity", 1.0)], id="encoding"),
    pytest.param("Accept-Language", "accept_language", "basic_filtering", ["it", "en"], [], id="language"),
])
@http_test
async def test_missing_and_empty_preferences(proto, header, property_name, filter_name, offers, empty):
    async with make_request(proto) as (request, _):
        assert header not in request.headers
        preferences = getattr(request, property_name)
        assert list(preferences) == []
        assert getattr(preferences, filter_name)(offers) == [(offer, 1.0) for offer in offers]
        assert [preferences.quality(offer) for offer in offers] == [1.0, 1.0]
        assert preferences.best_match(offers) == offers[0]

        for value in ("", ", ") if property_name == "accept_encoding" else ("",):
            request.headers[header] = value
            assert request.headers[header] == value
            preferences = getattr(request, property_name)
            assert list(preferences) == []
            assert getattr(preferences, filter_name)(offers) == empty
            assert preferences.quality(offers[0]) is None
            assert preferences.quality(offers[1]) == (1.0 if empty else None)
            assert preferences.best_match(offers) == ("identity" if empty else None)


@pytest.mark.parametrize("header,property_name,filter_name,first,second", [
    pytest.param("Accept", "accept", "acceptable_offers", "text/html", "application/json", id="media"),
    pytest.param("Accept-Encoding", "accept_encoding", "acceptable_offers", "gzip", "br", id="encoding"),
    pytest.param("Accept-Language", "accept_language", "basic_filtering", "it", "fr", id="language"),
])
@http_test
async def test_ordered_preference_lines_are_combined_only_for_parsing(
        proto, header, property_name, filter_name, first, second):
    lines = [f"{first};q=0.5", f"{second};q=0.5"]
    raw = [", ".join(lines)] if proto == "wsgi" else lines
    async with make_request(proto, headers=[(header, line) for line in lines]) as (request, _):
        assert request.headers.getall(header) == raw
        preferences = getattr(request, property_name)
        assert list(preferences) == [first, second]
        assert getattr(preferences, filter_name)([first, second]) == [(first, 0.5), (second, 0.5)]
        assert request.headers.getall(header) == raw


@pytest.mark.parametrize("header,property_name,first,second", [
    pytest.param("Accept", "accept", "text/html", "application/json", id="media"),
    pytest.param("Accept-Encoding", "accept_encoding", "gzip", "br", id="encoding"),
    pytest.param("Accept-Language", "accept_language", "it", "fr", id="language"),
])
@http_test
async def test_mutated_preference_is_reparsed_without_reading_body(proto, header, property_name, first, second):
    async with make_request(proto, method="POST", body=b"hello",
                            headers={header: first, "Content-Length": "5"}) as (request, wire):
        offers = [first, second]
        assert getattr(request, property_name).best_match(offers) == first
        request.headers[header] = f"{first};q=0.1, {second};q=0.8"
        preferences = getattr(request, property_name)
        assert list(preferences) == [second, first]
        assert preferences.best_match(offers) == second
        request.headers[header] = f"{first};q=banana"
        with pytest.raises(HTTPBadRequest):
            getattr(request, property_name)
        del request.headers[header]
        assert getattr(request, property_name).quality(first) == 1.0
        if proto == "wsgi":
            assert wire["wsgi.input"].reads == 0
        else:
            assert wire[1].calls == 0


@pytest.mark.parametrize("header,property_name,value,excluded,other,weight", [
    pytest.param("Accept", "accept", "text/html;q=0, */*;q=0.5", "text/html", "text/plain", 0.5, id="media"),
    pytest.param("Accept-Encoding", "accept_encoding", "gzip;q=0, *;q=0.5", "gzip", "br", 0.5, id="encoding"),
    pytest.param("Accept-Language", "accept_language", "en;q=0, *;q=0.3", "en", "it", 0.3, id="language"),
])
@http_test
async def test_shared_explicit_exclusions(
        comparison_request, pytestconfig, header, property_name, value, excluded, other, weight):
    async with comparison_request(headers={header: value}) as (request, _):
        preferences = getattr(request, property_name)
        assert list(preferences) == (["*/*"] if property_name == "accept" else ["*"])
        filtering = preferences.basic_filtering if property_name == "accept_language" else preferences.acceptable_offers
        assert filtering([excluded]) == []
        assert filtering([excluded, other]) == [(other, weight)]

        if pytestconfig.getoption("--upstream"):
            return
        assert preferences.quality(excluded) is None
        assert preferences.best_match([excluded]) is None
        assert preferences.best_match([excluded], default_match="fallback") == "fallback"
        assert preferences.quality(other) == weight
        assert preferences.best_match([excluded, other]) == other


@pytest.mark.parametrize("header,property_name,value,offers", [
    pytest.param("Accept", "accept", "image/*, application/xml", ["image/png", "application/xml"], id="mimeparse-tie"),
    pytest.param("Accept", "accept", "text/*, application/json", ["text/html", "application/json"], id="media"),
    pytest.param("Accept-Encoding", "accept_encoding", "br, *", ["gzip", "br"], id="encoding"),
])
@http_test
async def test_best_match_uses_server_order_not_specificity(proto, header, property_name, value, offers):
    async with make_request(proto, headers={header: value}) as (request, _):
        preferences = getattr(request, property_name)
        assert preferences.acceptable_offers(offers) == [(offer, 1.0) for offer in offers]
        assert preferences.best_match(iter(offers)) == offers[0]
        assert preferences.best_match(reversed(offers)) == offers[1]
        with pytest.raises(TypeError):
            preferences.best_match([(offers[0], 0.8), (offers[1], 1.0)])


@pytest.mark.parametrize('specific', ['text/html;level=1;q=0.2', 'text/html;q=0.2;level=1'],
                         ids=['weight-last', 'weight-first'])
@http_test
async def test_media_parameter_and_type_specificity_set_each_offer_weight(proto, specific):
    value = f'{specific}, text/html;q=0.6, text/*;q=0.4, */*;q=0.8'
    offers = ["TEXT/HTML;Level=1", "text/html;level=2", "text/plain", "application/json"]
    async with make_request(proto, headers={"Accept": value}) as (request, _):
        assert request.accept.acceptable_offers(offers) == [
            ("application/json", 0.8), ("text/html;level=2", 0.6), ("text/plain", 0.4), ("TEXT/HTML;Level=1", 0.2)]
        assert [request.accept.quality(offer) for offer in offers] == [0.2, 0.6, 0.4, 0.8]
        assert request.accept.best_match(offers) == "application/json"
        request.headers["Accept"] = "text/html;q=0.1, */*;q=0.8"
        assert request.accept.best_match(["text/html", "application/json"]) == "application/json"


@pytest.mark.parametrize("header,property_name,filter_name,offer", [
    pytest.param("Accept", "accept", "acceptable_offers", "text/html", id="media"),
    pytest.param("Accept-Encoding", "accept_encoding", "acceptable_offers", "gzip", id="encoding"),
    pytest.param("Accept-Language", "accept_language", "basic_filtering", "en", id="language"),
])
@http_test
async def test_first_duplicate_preference_sets_weight(proto, header, property_name, filter_name, offer):
    async with make_request(proto, headers={header: f"{offer};q=0.2, {offer};q=0.9"}) as (request, _):
        preferences = getattr(request, property_name)
        assert getattr(preferences, filter_name)([offer]) == [(offer, 0.2)]
        assert preferences.quality(offer) == 0.2


@pytest.mark.parametrize("value,expected", [
    pytest.param("gzip;q=0.4", [("identity", 1.0), ("GZIP", 0.4)], id="implicit-identity"),
    pytest.param("gzip;q=0.4, *;q=0.6, identity;q=0.2", [("br", 0.6), ("GZIP", 0.4), ("identity", 0.2)], id="explicit-weights"),
    pytest.param("gzip;q=0.4, *;q=0", [("GZIP", 0.4)], id="wildcard-excludes-identity"),
])
@http_test
async def test_encoding_exact_coding_and_identity(proto, value, expected):
    offers = ["GZIP", "br", "identity"]
    async with make_request(proto, headers={"Accept-Encoding": value}) as (request, _):
        assert request.accept_encoding.acceptable_offers(offers) == expected
        weights = dict(expected)
        assert [request.accept_encoding.quality(offer) for offer in offers] == [weights.get(offer) for offer in offers]
        assert request.accept_encoding.best_match(offers) == expected[0][0]


@http_test
async def test_shared_language_filter_boundaries_and_ties(comparison_request):
    async with comparison_request(headers={"Accept-Language": "fr;q=0.7, en;q=0.7"}) as (request, _):
        assert request.accept_language.basic_filtering(["en-GB", "en-US", "FR-CA", "fr-FR", "eng"]) == [
            ("FR-CA", 0.7), ("fr-FR", 0.7), ("en-GB", 0.7), ("en-US", 0.7)]


@http_test
async def test_language_longest_range_and_range_order_set_best_match(proto):
    offers = ["en-GB", "en-US", "FR-CA", "fr-FR", "eng"]
    async with make_request(proto, headers={"Accept-Language": "fr;q=0.8, en;q=0.8, en-GB;q=0.2"}) as (request, _):
        assert request.accept_language.basic_filtering(offers) == [
            ("FR-CA", 0.8), ("fr-FR", 0.8), ("en-US", 0.8), ("en-GB", 0.2)]
        assert request.accept_language.quality("en-GB") == 0.2
        assert request.accept_language.best_match(offers) == "FR-CA"
        with pytest.raises(TypeError):
            request.accept_language.best_match([("en-GB", 1.0)])


@http_test
async def test_shared_language_lookup_and_defaults(comparison_request):
    value = "*, zh-Hant-CN-x-private1-private2;q=0.8, fr;q=0.5, en;q=0"
    async with comparison_request(headers={"Accept-Language": value}) as (request, _):
        language = request.accept_language
        assert language.lookup(["fr", "zh-Hant", "ZH-Hant-CN"], default="fallback") == "ZH-Hant-CN"
        assert language.lookup(["fr-CA", "en", "de"], default_range="de-CH", default_tag="it", default="fallback") == "de"
        assert language.lookup(["fr-CA"], default_tag="it") == "it"
        assert language.lookup(["en"], default_range="en-US", default_tag="en", default=lambda: "computed") == "computed"
        with pytest.raises(TypeError):
            language.lookup(["fr"])
        with pytest.raises(ValueError):
            language.lookup(["fr"], default_range="*", default="fallback")

        request.headers["Accept-Language"] = "fr, *;q=0"
        assert request.accept_language.lookup(["de"], default_range="de", default_tag="it", default="fallback") == "fallback"
        del request.headers["Accept-Language"]
        assert request.accept_language.lookup(default_tag="it") == "it"


@pytest.fixture
def comparison_request(proto, pytestconfig):
    return webob_request if pytestconfig.getoption("--upstream") else partial(make_request, proto)


def test_charset_specific_exclusion_survives_case_difference():
    request = Request.blank(headers={'Accept': 'text/html;charset=UTF-8;q=0, */*;q=0.5'})
    offer = 'text/html;charset=utf-8'
    assert request.accept.quality(offer) is None
    assert request.accept.acceptable_offers([offer]) == []
    assert request.accept.best_match([offer]) is None

    request.headers['Accept'] = 'text/html;profile=Example;q=0, */*;q=0.5'
    assert request.accept.quality('text/html;profile=example') == 0.5


@http_test
async def test_shared_missing_language_lookup_does_not_use_offers_or_default_range(comparison_request):
    async with comparison_request() as (request, _):
        offers = iter(['en'])
        language = request.accept_language
        assert language.lookup(offers, default_tag='fr') == 'fr'
        assert list(offers) == ['en']
        assert language.lookup(default_range='*', default=lambda: 'fallback') == 'fallback'
