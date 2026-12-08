from app.analytics import activity_report


def test_three_second_samples_cover_elapsed_ride(monkeypatch):
    monkeypatch.setattr(activity_report, "get_power_source", lambda *_: "measured")
    monkeypatch.setattr(activity_report, "get_activity_streams", lambda *args, **kwargs: {
        "time": {"data": [0, 3, 6, 9, 12]},
        "heartrate": {"data": [130, 131, 132, 133, 134]},
        "watts": {"data": [0, 150, 160, 0, 170]},
        "moving": {"data": [True, True, True, True, True]},
    })
    report = activity_report.generate_activity_report(1, 2, interval_seconds=5)
    assert report["hr_data_s"].tolist() == [5, 5, 2]
    assert report["power_data_s"].tolist() == [5, 5, 2]
    assert report["moving_time_s"].tolist() == [5, 5, 2]


def test_missing_samples_and_long_gaps_do_not_count_as_covered(monkeypatch):
    monkeypatch.setattr(activity_report, "get_activity_streams", lambda *args, **kwargs: {
        "time": {"data": [0, 3, 6, 24, 27, 30]},
        "heartrate": {"data": [130, 0, 132, 133, 134, 135]},
    })
    report = activity_report.generate_activity_report(1, 2, interval_seconds=10)
    assert report["hr_data_s"].sum() == 12
    assert report["power_data_s"].sum() == 0
    assert report["moving_time_s"].isna().all()
