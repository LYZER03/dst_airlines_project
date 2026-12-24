import json
from datetime import date, datetime, UTC
from unittest.mock import Mock

import pytest
import requests

from pipelines.batch.extractors.opensky import FlightError, fetch_day
from scripts.diagnostics import check_opensky_flights as cli

DAY = date(2025, 12, 21)


@pytest.fixture
def api(monkeypatch):
    auth = Mock()
    auth.headers.return_value = {"Authorization": "Bearer private-test-token"}
    get = Mock()
    get.return_value.status_code = 200
    get.return_value.json.return_value = [
        {"icao24": "123abc", "callsign": "AFR123  ", "estArrivalAirport": "LFPG"},
        {"icao24": "abc123", "callsign": None, "estDepartureAirport": "LFPG"},
    ]
    monkeypatch.setattr(cli, "OpenSkyAuth", lambda: auth)
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr("sys.argv", ["check", "--date", str(DAY)])
    return auth, get


def test_export(api, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(cli.Path, "home", lambda: tmp_path)
    assert cli.main() == 0
    assert not list(tmp_path.iterdir())
    monkeypatch.setattr("sys.argv", ["check", "--date", str(DAY), "--save"])
    assert cli.main() == 0
    paths = list(tmp_path.rglob("*.json"))
    assert len(paths) == 2
    for p in paths:
        raw = p.read_text()
        assert "private-test-token" not in raw
        doc = json.loads(raw)
        assert doc["raw_data"] == api[1].return_value.json.return_value
        assert doc["direction"] in p.name
    out = capsys.readouterr().out
    assert "AFR=1" in out and "sans_indicatif=1" in out and "private-test-token" not in out
    for call, direction in zip(api[1].call_args_list, ["arrival", "departure"]):
        assert call.args[0].endswith("/" + direction)
        begin = int(datetime(2025, 12, 21, tzinfo=UTC).timestamp())
        assert call.kwargs["params"] == {"airport": "LFPG", "begin": begin, "end": begin + 86399}
        assert call.kwargs["allow_redirects"] is False


@pytest.mark.parametrize("status,expected", [(401, 1), (403, 1), (429, 1), (404, 2)])
def test_stop(api, status, expected):
    api[1].return_value.status_code = status
    assert cli.main() == 1
    assert api[1].call_count == expected


@pytest.mark.parametrize("body", [[], {}, [{"bad": "row"}]])
def test_invalid(api, body):
    api[1].return_value.json.return_value = body
    with pytest.raises(FlightError):
        fetch_day(DAY, "arrival", api[0])


def test_reject_future(api):
    with pytest.raises(ValueError):
        fetch_day(date.max, "departure", api[0])
    api[1].assert_not_called()
