"""Numerical regressions for elapsed coverage and source-aware ride analytics."""

import pytest
import pandas as pd
from flask import Flask

from app.analytics import activity_analyser, activity_classifier, activity_power, activity_tss
from app.analytics.activity_samples import aligned_samples, elapsed_samples
from app.models import Activity, ActivityAnalytics, User, db
from app.models.training_zone import ZoneType
from app.profile.training_zones import populate_zones
from app.strava import service


@pytest.fixture
def rider():
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite://"
    db.init_app(app)
    with app.app_context():
        db.create_all()
        account = User(id=1, email="rider@example.test", username="rider", password_hash="test",
                       ftp=220, max_heart_rate=190)
        ride = Activity(id=42, user_id=1, name="Synthetic ride", type="VirtualRide",
                        elapsed_time=3637, moving_time=3637, average_watts=162,
                        weighted_average_watts=179, average_heartrate=120)
        db.session.add_all([account, ride])
        db.session.commit()
        populate_zones(1, ZoneType.POWER, 220)
        populate_zones(1, ZoneType.HEART_RATE, 190)
        yield ride


@pytest.mark.parametrize("device,average,source", [
    (True, 0, "measured"), (False, 67, "estimated"), (False, None, "unavailable"),
    (None, 67, "unavailable"),
])
def test_strava_source_requires_explicit_device_evidence(monkeypatch, device, average, source):
    monkeypatch.setattr(service.strava_utils, "get_access_token", lambda *_: "test")
    monkeypatch.setattr(service.strava_client, "fetch_power_metadata", lambda *_: {"device_watts": device})
    assert service.get_power_source(1, 42, average) == source


@pytest.mark.parametrize("source", ["estimated", "unavailable"])
def test_endurance_does_not_use_unverified_watts(rider, monkeypatch, source):
    rider.elapsed_time = 30
    rider.moving_time = 30
    rider.average_watts = 67
    rider.tss = 78
    db.session.commit()
    streams = {
        "time": {"data": [0, 3, 6, 8, 23, 26, 29]},
        "heartrate": {"data": [130, 0, 150, 160, None, 135, 130]},
        "watts": {"data": [0, 180, 200, 140, 0, 180, 200]},
    }
    monkeypatch.setattr(activity_analyser, "get_power_source", lambda *_: source)
    monkeypatch.setattr(activity_analyser, "get_activity_streams", lambda *_: streams)
    monkeypatch.setattr(activity_tss, "get_power_source", lambda *_: source)
    output = activity_analyser.analyse_activity(1, 42, mode="llm")
    assert output["success"], output
    payload = output["llm_payload"]
    metrics = payload["whole_ride_metrics"]
    assert payload["classification"]["workout_type"] == "endurance"
    assert metrics["power_data_s"] == 0
    assert metrics["avg_power_w"] is metrics["normalised_power_w"] is metrics["tss"] is None
    assert metrics["estimated_avg_power_w"] == (67 if source == "estimated" else None)
    assert metrics["hr_data_s"] == 11
    assert sum(payload["time_in_hr_zones_s"].values()) == 11
    assert payload["coverage"]["hr"] == {"covered_s": 11, "classified_s": 11,
                                            "unclassified_s": 0, "missing_s": 19}
    assert sum(block["hr_data_s"] for block in payload["time_series"]) == 11
    assert activity_tss.calculate_tss(1, 42) is None
    assert rider.tss == 78


@pytest.mark.parametrize("elapsed,has_series", [(3637, True), (7300, False)])
def test_interval_payload_reconciles_coverage_and_reports_recovery(rider, monkeypatch, elapsed, has_series):
    rider.elapsed_time = elapsed
    db.session.commit()
    sections = [(400, 78, 128, 84), (719, 200, 138, 96), (240, 84, 112, 85),
                (719, 200, 143, 90), (240, 85, 117, 85), (719, 200, 145, 89),
                (600, 75, 115, 85)]
    watts, hr, cadence, laps = [], [], [], []
    for duration, power, bpm, rpm in sections:
        laps.append({"start_index": len(watts), "elapsed_time": duration, "average_watts": power,
                     "average_heartrate": bpm, "average_cadence": rpm})
        watts.extend([power] * duration)
        hr.extend([bpm] * duration)
        cadence.extend([rpm] * duration)
    streams = {"time": {"data": list(range(len(watts) + 1))}}
    streams.update({key: {"data": values} for key, values in
                    (("watts", watts), ("heartrate", hr), ("cadence", cadence))})
    monkeypatch.setattr(activity_analyser, "get_activity_streams", lambda *_: streams)
    monkeypatch.setattr(activity_analyser, "get_power_source", lambda *_: "measured")
    monkeypatch.setattr(activity_classifier, "get_activity_laps", lambda *_: laps)
    result = activity_analyser.analyse_activity(1, 42, mode="llm")
    assert result["success"], result
    payload = result["llm_payload"]
    whole = payload["whole_ride_metrics"]
    assert whole["power_data_s"] == whole["hr_data_s"] == 3637
    assert whole["normalised_power_w"] == 179
    assert whole["tss"] == pytest.approx(66.9)
    assert payload["coverage"]["power"]["missing_s"] == elapsed - 3637
    assert sum(payload["time_in_power_zones_s"].values()) == 3637
    assert sum(payload["time_in_power_zones_pct"].values()) == pytest.approx(100)
    assert payload["coverage"]["power"]["sweet_spot_s"] == 3 * 719
    assert ("time_series" in payload) == has_series
    session = payload["interval_session"]
    assert [rep["duration_s"] for rep in session["reps"]] == [719] * 3
    assert session["flags"] == {"completed_as_intended": None}
    observed = session["execution_summary"]
    assert observed["power_decay_w"] == 0
    assert observed["cadence_decay_rpm"] == -7
    assert [rest["duration_s"] for rest in observed["recoveries"]] == [240, 240]
    assert [rest["recovery_end_hr_bpm"] for rest in observed["recoveries"]] == [112, 117]
    assert [rest["hr_drop_bpm"] for rest in observed["recoveries"]] == [26, 26]


def test_zone_boundaries_zero_watts_and_unclassified_coverage():
    zones = [{"name": "z1", "min_value": 0, "max_value": 100},
             {"name": "sweet_spot", "min_value": 90, "max_value": 110},
             {"name": "z2", "min_value": 100, "max_value": 130}]
    ordinary, sweet_spot = activity_power.zone_seconds(pd.Series([0, 99, 100, 130, None]), zones)
    assert ordinary == {"z1": 2, "z2": 1}
    assert sweet_spot == 2


def test_curve_respects_elapsed_windows_and_independent_maxima():
    streams = {"time": {"data": [0, 3, 6, 20, 23, 26]},
               "watts": {"data": [100, 0, 200, 50, None, 200]}}
    samples = aligned_samples(streams, {"power_w": "watts"}, measured=True)
    curve = activity_power.best_power_by_duration(elapsed_samples(samples)["power_w"])
    assert curve[6] == 100
    assert curve[9] == 100
    assert 10 not in curve
    # A strong 60 seconds at each end can make the best 600s exceed the best 480s.
    independent = activity_power.best_power_by_duration(pd.Series([300] * 60 + [100] * 480 + [300] * 60))
    assert independent[480] == 125
    assert independent[600] == 140


def test_stale_zone_maps_are_recomputed_and_versioned(rider, monkeypatch):
    db.session.add(ActivityAnalytics(activity_id=42, user_id=1, time_in_zones='{"z1": 2}'))
    db.session.commit()
    assert activity_power.read_power_metric(ActivityAnalytics.query.one().time_in_zones) is None
    monkeypatch.setattr(activity_power, "get_power_source", lambda *_: "measured")
    monkeypatch.setattr(activity_power, "get_activity_streams", lambda *_: {
        "time": {"data": [0, 3, 6]}, "watts": {"data": [0, 200, 200]},
    })
    result = activity_power.calculate_power_metrics(1, 42)
    assert sum(result["time_in_zones"].values()) == 6
    assert result["time_in_zones"]["z1"] == 3
    assert result["sweet_spot_s"] == 3
    assert activity_power.read_power_metric(ActivityAnalytics.query.one().time_in_zones) == result["time_in_zones"]
