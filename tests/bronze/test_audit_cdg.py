from datetime import datetime

import mongomock
import pytest

from scripts.diagnostics.audit_cdg import audit, weather_hours

DAY = "2026-12-21"


@pytest.mark.parametrize(
    "direction,number,scheduled,actual,runway,expected",
    [
        ("arrival", 756, "07:10", "08:33", "08:26", 83),
        ("departure", 1000, "06:55", "06:54", "07:05", -1),
        ("arrival", 1, "07:10", "07:25", "07:20", 15),
    ],
)
def test_cdg(direction, number, scheduled, actual, runway, expected):
    db = mongomock.MongoClient().dst

    def iso(t):
        return f"{DAY}T{t}:00+01:00"

    arrival = direction == "arrival"
    event = "actualTouchDownTime" if arrival else "actualTakeOffTime"
    leg = {
        direction + "Information": {
            "airport": {"code": "CDG"},
            "times": {"scheduled": iso(scheduled), "actual": iso(actual), event: iso(runway)},
        }
    }
    base = dict(target_date_str=DAY, direction=direction)

    def add():
        db.bronze_schedules.insert_one(
            dict(
                **base,
                source="airfrance_klm",
                airport="CDG",
                raw_data=dict(
                    airline={"code": "AF"}, flightNumber=number, flightLegs=[{}, {}, leg]
                ),
            )
        )

    add()
    for call in [f"AFR{number} ", f"AFR{number}S", "HOP100"]:
        db.bronze_opensky.insert_one(
            dict(
                **base,
                airport="LFPG",
                source="opensky",
                raw_data={
                    "callsign": call,
                    "lastSeen" if arrival else "firstSeen": int(
                        datetime.fromisoformat(iso(runway)).timestamp()
                    ),
                },
            )
        )
    db.bronze_weather.insert_one(
        dict(
            source="open-meteo",
            airport="CDG",
            target_date_str=DAY,
            collection_profile="archive_v2",
            raw_data={
                "utc_offset_seconds": 0,
                "hourly": {"time": [f"{DAY}T{h:02d}:00" for h in range(24)]},
            },
        )
    )
    hours = weather_hours(db, DAY)
    result = audit(db, DAY, direction, hours, 15)
    c = result["compteurs"]
    assert c["candidats_uniques"] == c["multi_segments"] == c["meteo_heure_prevue"] == 1
    assert c["retards_sup_15"] == int(expected > 15)
    assert c["AFR_autre"] == c["HOP"] == 1
    without_weather = audit(db, DAY, direction, set(), 15)["compteurs"]
    assert without_weather["retards_calculables"] == 1
    assert without_weather["cibles_avec_heure_meteo"] == 0
    assert without_weather["meteo_heure_prevue"] == 0
    if number != 1:
        assert result["exemples"][0]["ecart_min"] == expected
    add()
    assert audit(db, DAY, direction, hours, 15)["compteurs"]["ambigus"] == 2


def test_rejections():
    db = mongomock.MongoClient().dst
    leg = {"arrivalInformation": {"airport": {"code": "CDG"}}}
    for legs in [
        [],
        [leg, leg],
        [leg],
        [{**leg, "irregularity": {"cancelled": "Y"}}],
        [{**leg, "publishedStatus": "DIVERTED"}],
    ]:
        db.bronze_schedules.insert_one(
            dict(
                source="airfrance_klm",
                airport="CDG",
                target_date_str=DAY,
                direction="arrival",
                raw_data={"flightLegs": legs},
            )
        )
    c = audit(db, DAY, "arrival", set(), 15)["compteurs"]
    assert c["segment_ambigu"] == c["segment_absent"] == c["horaires_incomplets"] == 1
    assert c["annules"] == c["detournements_signales"] == 1
    assert c["retards_calculables"] == 0


def test_surface_and_multiple_cdg_segments():
    from scripts.diagnostics.audit_cdg import reconcile

    db = mongomock.MongoClient().dst
    air = {
        "arrivalInformation": {
            "airport": {"code": "CDG"},
            "times": {"scheduled": "2026-12-21T11:00:00Z", "actual": "2026-12-21T11:20:00Z"},
        },
        "aircraft": {"ownerAirlineCode": "A5", "registration": "XXXXX"},
    }
    train = {**air, "aircraft": {"ownerAirlineCode": "2C", "typeCode": "TRN"}}
    bus = {**air, "serviceTypeName": "Service operated by Surface Vehicle"}
    unknown = {**air, "aircraft": {"ownerAirlineCode": "2C"}}
    for legs in [[air], [train], [bus], [unknown], [air, air, air], []]:
        db.bronze_schedules.insert_one(
            dict(
                source="airfrance_klm",
                airport="CDG",
                target_date_str=DAY,
                direction="arrival",
                raw_data={"flightLegs": legs},
            )
        )
    stats = reconcile(db)
    assert stats["documents"] == 6 and stats["segments_cdg"] == 7
    assert stats["segments_supplementaires"] == 2
    assert stats["sans_segment"] == stats["plusieurs_segments"] == stats["ecart_net"] == 1
    assert stats["terrestres"] == 2 and stats["2C_sans_marqueur_terrestre"] == 1
    assert stats["par_proprietaire"] == {"A5": 5, "2C": 2}
    counts = audit(db, DAY, "arrival", set(), 15)["compteurs"]
    assert counts["retards_calculables"] == counts["retards_sup_15"] == 1
    assert counts["immatriculation_absente_ou_fictive"] == 1
    assert counts["terrestres"] == 2 and counts["2C_a_verifier"] == 1


def test_empty_day_keeps_all_counters():
    db = mongomock.MongoClient().dst
    report = audit(db, DAY, "arrival", set(), 15)
    assert report["exemples"] == []
    assert {"documents", "opensky", "retards_sup_15", "ambigus"} <= report["compteurs"].keys()
    assert set(report["compteurs"].values()) == {0}
