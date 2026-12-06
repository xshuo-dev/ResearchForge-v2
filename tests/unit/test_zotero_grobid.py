"""RC22: Zotero import/export and GROBID optional integration tests."""

from __future__ import annotations

import io
import json

import pytest

from runtime.thesis.grobid import GrobidError, parse_header, _parse_tei
from runtime.thesis.zotero import ZoteroError, fetch_library_items, parse_csl_json, to_csl_json


CSL_SAMPLE = json.dumps(
    [
        {
            "type": "article-journal",
            "title": "Attention Is All You Need",
            "DOI": "10.5555/3295222",
            "issued": {"date-parts": [[2017]]},
            "container-title": "NeurIPS",
            "author": [{"given": "Ashish", "family": "Vaswani"}],
            "abstract": "We propose the transformer.",
        },
        {"title": "", "note": "skipped - no title"},
        {"type": "book", "title": "Deep Learning", "DOI": "https://doi.org/10.1234/book"},
    ]
)


def test_parse_csl_json_maps_fields_and_skips_titleless():
    items, skipped = parse_csl_json(CSL_SAMPLE)
    assert len(items) == 2
    assert len(skipped) == 1 and "no title" in skipped[0]
    first = items[0].describe()
    assert first["doi"] == "10.5555/3295222"
    assert first["year"] == 2017
    assert first["venue"] == "NeurIPS"
    assert first["creators"] == ["Ashish Vaswani"]
    assert items[1].doi == "10.1234/book"  # doi.org prefix stripped


def test_parse_csl_json_rejects_garbage():
    with pytest.raises(ZoteroError, match="not valid CSL-JSON"):
        parse_csl_json("{not json")


def test_fetch_library_items_uses_csljson_and_key():
    captured = {}

    def fake_urlopen(request, timeout=None):
        captured["url"] = request.full_url
        captured["headers"] = dict(request.header_items())
        return io.BytesIO(CSL_SAMPLE.encode("utf-8"))

    items, _ = fetch_library_items("12345", "zk", limit=10, urlopen=fake_urlopen)
    assert len(items) == 2
    assert "api.zotero.org/users/12345/items" in captured["url"]
    assert "format=csljson" in captured["url"]
    headers = {k.lower(): v for k, v in captured["headers"].items()}
    assert headers.get("zotero-api-key") == "zk"


def test_fetch_library_items_requires_credentials():
    with pytest.raises(ZoteroError, match="user id and API key"):
        fetch_library_items("", "")


def test_to_csl_json_round_trips_through_zotero_shape():
    rows = [
        {"title": "Deep Learning", "doi": "https://doi.org/10.1234/x", "year": 2016,
         "venue": "Nature", "kind": "journal", "creators": ["Yann LeCun"]},
        {"name": "No DOI row", "year": 2020},
        {"title": ""},
    ]
    exported = json.loads(to_csl_json(rows))
    assert len(exported) == 2  # titleless row dropped
    assert exported[0]["DOI"] == "10.1234/x"
    assert exported[0]["issued"]["date-parts"] == [[2016]]
    assert exported[0]["container-title"] == "Nature"
    assert exported[0]["author"][0]["family"] == "LeCun"


# ---------------------------------------------------------------- GROBID
TEI_SAMPLE = """
<TEI><teiHeader>
<titleStmt><title>Attention Is All You Need</title></titleStmt>
<publicationStmt><date type="published">2017</date></publicationStmt>
<profileDesc><abstract><p>We propose the transformer.</p></abstract>
<idno type='DOI'>https://doi.org/10.5555/3295222</idno>
</profileDesc>
</teiHeader></TEI>
"""


def test_parse_tei_extracts_fields():
    header = _parse_tei(TEI_SAMPLE)
    assert header.title == "Attention Is All You Need"
    assert header.doi == "10.5555/3295222"
    assert header.year == "2017"
    assert "transformer" in header.abstract


def test_parse_header_requires_real_pdf_and_http_url():
    with pytest.raises(GrobidError, match="empty or larger"):
        parse_header("http://localhost:8070", b"")
    with pytest.raises(GrobidError, match="http"):
        parse_header("ftp://bad", b"%PDF-1.4 fake")
