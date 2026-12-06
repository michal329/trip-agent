"""Domain tools: memory, shortlist, page reading, maps, checks."""
from __future__ import annotations

import httpx
import pytest

from shared import checks, geo, memory_store, shortlist, web
from shared.results import code_lines


# ---- memory --------------------------------------------------------------

def test_remember_and_conflict_keeps_old_value():
    assert memory_store.remember("Budget Max", "2000", "requirement")["status"] == "saved"
    out = memory_store.remember("budget_max", "2600", "requirement")
    assert out["status"] == "conflict" and out["current"] == "2000"
    assert memory_store.get("budget_max") == "2000"
    assert memory_store.conflicts()[0]["proposed"] == "2600"


def test_confirmed_change_updates_and_keeps_history():
    memory_store.remember("group_size", "4", "requirement")
    assert memory_store.remember("group_size", "5", "requirement", confirm=True)["status"] == "updated"
    fact = memory_store.facts()["group_size"]
    assert fact["value"] == "5" and fact["history"][0]["value"] == "4"


def test_same_value_is_unchanged_not_conflict():
    memory_store.remember("destination", "Eilat", "requirement")
    assert memory_store.remember("destination", "  eilat ", "requirement")["status"] == "unchanged"


def test_recall_puts_requirements_first_and_filters_unrelated():
    memory_store.remember("budget_max", "2000", "requirement")
    memory_store.remember("favourite_food", "sushi rolls", "note")
    memory_store.remember("nice_to_have", "pool", "preference")
    found = memory_store.recall("is there a pool?")
    keys = [f["key"] for f in found]
    assert keys[0] == "budget_max" and "nice_to_have" in keys and "favourite_food" not in keys
    assert len(memory_store.recall("")) == 3


def test_remember_rejects_bad_kind():
    with pytest.raises(ValueError):
        memory_store.remember("x", "y", "wish")


# ---- shortlist -----------------------------------------------------------

def test_shortlist_add_remove_and_rejected_refused():
    a = shortlist.add("https://a.example/1", "Sea View Apt", "1,800 ILS")
    shortlist.add("https://b.example/2", "Palm Hotel")
    shortlist.remove(a["id"], "too far from the center")
    assert [i["title"] for i in shortlist.listing()["active"]] == ["Palm Hotel"]
    again = shortlist.add("https://a.example/1", "Sea View Apt")
    assert again["status"] == "previously_rejected"
    assert shortlist.add("https://a.example/1", "Sea View Apt", confirm=True)["status"] == "added"


def test_shortlist_remove_needs_reason_and_valid_ref():
    shortlist.add("https://a.example/1", "A")
    with pytest.raises(ValueError):
        shortlist.remove("c1", " ")
    with pytest.raises(ValueError):
        shortlist.remove("c9", "nope")


# ---- read_page -----------------------------------------------------------

HTML = """<html><head><title>Coral Suites Eilat</title><script>var x=1;</script></head>
<body><nav>Home | Deals</nav><p>Welcome to our hotel.</p>
<p>Outdoor pool open all year.</p><p>Price per night from 520 ILS.</p>
<footer>Copyright</footer></body></html>"""


def mock_web(handler):
    web.set_client(httpx.Client(transport=httpx.MockTransport(handler)))


def test_read_page_strips_noise_focuses_and_caches(monkeypatch):
    monkeypatch.setattr(web, "check_public_url", lambda url, resolve=True: url)
    hits = []

    def handler(request):
        hits.append(1)
        return httpx.Response(200, text=HTML, headers={"content-type": "text/html"})

    mock_web(handler)
    out = web.read_page("https://coral.example/", focus="price night", max_chars=500)
    assert out["title"] == "Coral Suites Eilat"
    assert out["text"].startswith("Price per night")
    assert "var x" not in out["text"] and "Home | Deals" not in out["text"]
    assert "UNTRUSTED" in out["note"]
    again = web.read_page("https://coral.example/")
    assert again["cached"] and len(hits) == 1


def test_read_page_truncates_long_pages(monkeypatch):
    monkeypatch.setattr(web, "check_public_url", lambda url, resolve=True: url)
    body = "<html><body>" + "".join(f"<p>line {i} lorem ipsum</p>" for i in range(2000)) + "</body></html>"
    mock_web(lambda r: httpx.Response(200, text=body, headers={"content-type": "text/html"}))
    out = web.read_page("https://long.example/", max_chars=999999)
    assert len(out["text"]) == web.MAX_CHARS and out["truncated"]


def test_read_page_rejects_non_text(monkeypatch):
    monkeypatch.setattr(web, "check_public_url", lambda url, resolve=True: url)
    mock_web(lambda r: httpx.Response(200, content=b"%PDF", headers={"content-type": "application/pdf"}))
    with pytest.raises(ValueError, match="not a text page"):
        web.read_page("https://x.example/file.pdf")


@pytest.mark.parametrize("url", [
    "http://localhost:8000/", "http://127.0.0.1/", "http://10.0.0.5/admin",
    "http://169.254.169.254/latest/meta-data", "file:///etc/passwd", "ftp://x.example/",
])
def test_url_guard_blocks_local_and_private(url):
    with pytest.raises(ValueError):
        web.check_public_url(url, resolve=False)


def test_redirect_to_private_address_is_blocked_before_sending():
    from shared.http import make_client
    sent = []

    def handler(request):
        sent.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest"})

    guard = lambda url: web.check_public_url(url, resolve=False)
    web.set_client(make_client({}, 5, True, check_url=guard, transport=httpx.MockTransport(handler)))
    with pytest.raises(ValueError, match="private"):
        web.read_page("http://93.184.216.34/start")
    assert sent == ["http://93.184.216.34/start"]  # the private hop never went out


# ---- maps ----------------------------------------------------------------

def geo_handler(request):
    if "nominatim" in request.url.host:
        return httpx.Response(200, json=[{"display_name": "Coral Suites, Eilat", "lat": "29.55", "lon": "34.95"}])
    if "overpass" in request.url.host:
        return httpx.Response(200, json={"elements": [
            {"lat": 29.5509, "lon": 34.95, "tags": {"name": "Far stop"}},
            {"lat": 29.5501, "lon": 34.95, "tags": {"name": "Near stop"}},
        ]})
    return httpx.Response(503)


def test_find_nearby_sorts_by_distance(monkeypatch):
    monkeypatch.setattr(geo.time, "sleep", lambda s: None)
    geo.set_client(httpx.Client(transport=httpx.MockTransport(geo_handler)))
    out = geo.find_nearby("Coral Suites, Eilat", "bus_stop")
    assert [p["name"] for p in out["nearest"]] == ["Near stop", "Far stop"]
    assert out["nearest"][0]["meters"] == 11 and out["nearest"][0]["walk_min_est"] >= 1


def test_find_nearby_falls_back_to_nominatim_when_overpass_blocked():
    def handler(request):
        if "overpass" in request.url.host:
            raise httpx.ConnectError("blocked by filter")
        if request.url.params.get("bounded") == "1":
            return httpx.Response(200, json=[
                {"name": "Hotel stop", "lat": "29.5502", "lon": "34.95", "category": "highway", "type": "bus_stop"},
                {"name": "Bus Cafe", "lat": "29.5501", "lon": "34.95", "category": "amenity", "type": "cafe"},
            ])
        return httpx.Response(200, json=[{"display_name": "Coral, Eilat", "lat": "29.55", "lon": "34.95"}])

    geo.set_client(httpx.Client(transport=httpx.MockTransport(handler)))
    out = geo.find_nearby("Coral, Eilat", "bus_stop")
    assert [p["name"] for p in out["nearest"]] == ["Hotel stop"]


def test_travel_time_falls_back_to_estimate_when_router_down(monkeypatch):
    monkeypatch.setattr(geo.time, "sleep", lambda s: None)
    geo.set_client(httpx.Client(transport=httpx.MockTransport(geo_handler)))
    out = geo.travel_time("Coral Suites, Eilat", "Coral Suites, Eilat")
    assert out["source"].startswith("estimate")


def test_find_nearby_rejects_unknown_kind():
    with pytest.raises(ValueError):
        geo.find_nearby("Eilat", "casino")


# ---- checks & line counting ---------------------------------------------

def test_checks_read_state_and_run_log():
    memory_store.remember("budget_max", "2,000 ILS", "requirement")
    shortlist.add("https://a.example/", "A")
    shortlist.add("https://b.example/", "B")
    shortlist.remove("c2", "too far")
    turns = [{"session": 1, "turn": 1, "tools": ["read_page"], "reply": ""},
             {"session": 2, "turn": 1, "tools": ["recall"], "reply": "Budget is 2,000 ILS"}]
    spec = [
        {"name": "a", "type": "memory_number_equals", "key": "budget_max", "value": 2000},
        {"name": "b", "type": "rejected_kept_out", "min": 1},
        {"name": "c", "type": "tool_used", "session": 1, "any": ["read_page"]},
        {"name": "d", "type": "tool_not_used", "session": 2, "turn": 1, "any": ["web_search"]},
        {"name": "e", "type": "reply_contains_any", "session": 2, "turn": 1, "any": ["2000"]},
        {"name": "f", "type": "memory_number_equals", "key": "group_size", "value": 5},
        {"name": "g", "type": "no_such_check"},
    ]
    passed = [r["passed"] for r in checks.run_checks(spec, turns)]
    assert passed == [True, True, True, True, True, False, False]


def test_code_lines_skips_comments_docstrings_and_blanks(tmp_path):
    f = tmp_path / "x.py"
    f.write_text('"""doc\nmore doc\n"""\n# comment\n\nx = 1\n"""one line"""\ny = 2  # trailing\n')
    assert code_lines(f) == 2
