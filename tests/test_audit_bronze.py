import mongomock

from scripts.diagnostics.audit_bronze import report


def test_reconcile_and_review():
    db = mongomock.MongoClient().dst
    day = "2026-12-21"
    data = dict(source="airfrance_klm", airport="CDG", direction="arrival", target_date_str=day)
    leg = {
        "arrivalInformation": {
            "airport": {"code": "CDG"},
            "times": {"scheduled": day + "T07:10:00+01:00", "actual": day + "T08:33:00+01:00"},
        }
    }
    for legs in ([leg], [leg, leg], [], [{"aircraft": {"typeCode": "TRN"}, **leg}]):
        db.bronze_schedules.insert_one(dict(**data, raw_data={"flightLegs": legs}))
    db.ingestion_logs.insert_one(dict(**data, status="SUCCESS", stored_records=4))
    db.bronze_weather.insert_one(
        dict(
            source="open-meteo",
            airport="CDG",
            target_date_str=day,
            collection_profile="archive_v2",
            raw_data={"utc_offset_seconds": 0, "hourly": {"time": [day + "T06:00"]}},
        )
    )
    r = report(db, True)
    assert r["documents_cdg"] == r["segments_cdg"] == 4
    assert r["segments_supplementaires"] == 1 and r["ecart_classification"] == 0
    assert r["total"]["retards_sup_15"] == r["total"]["cibles_avec_heure_meteo"] == 1
    assert r["total"]["terrestres"] == 1
    assert r["suivi_af_a_verifier"] == [[day, "departure", None, None, 0]]
    assert len(r["a_examiner"]) == 2
    assert r["a_examiner"][0]["segments"][0]["scheduled"] == day + "T06:10:00+00:00"


def test_invalid_days_and_missing_weather():
    db = mongomock.MongoClient().dst
    for day in ("bad", None, "2026-12-21"):
        db.bronze_schedules.insert_one(
            dict(source="airfrance_klm", airport="CDG", direction="departure", target_date_str=day)
        )
    r = report(db)
    assert r["hors_date_ou_direction"] == 2
    assert r["jours"][0]["heures_meteo"] == 0
    assert "a_examiner" not in r
