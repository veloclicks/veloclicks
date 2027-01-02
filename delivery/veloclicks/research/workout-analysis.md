# Numerical workout analysis engine

Import `analyse` from the standalone `workout_analysis` module in this directory. Pass ordered `(elapsed_seconds, percent_of_ftp)` points beginning at zero. Adjacent points at the same time encode a jump. Supply named `bands` as a mapping to lower-inclusive, upper-exclusive bounds. Optional `markers` are elapsed-second boundary pairs. The optional `intended_domain` describes the expected intensity band and `over_under_boundary` sets the crossing reference in percent of FTP.

## Feature schema

| Field or group | Definition and unit |
|---|---|
| `start_s`, `end_s`, `duration_s` | Seconds since workout start and the difference between bounds. Regions are half-open |
| `start_power`, `end_power` in `segments` | Target power in percent of FTP. The end value is the linear segment’s left limit at the endpoint |
| `mean_pct_ftp`, `min_pct_ftp`, `max_pct_ftp`, `sd_pct_ftp` | Duration-weighted first moment, positive-duration segment extrema and population standard deviation. Units are FTP percentage points |
| `ftp_seconds` | Integral of power as a fraction of FTP over seconds. It expresses numerical workload |
| `band_seconds` | Duration within each configured band, calculated by splitting a ramp at its crossing. Overlapping bands can count the same time |
| `role`, `phases`, `sets`, `efforts`, `recoveries` | Candidate phase and effort roles and their chronological hierarchy. A standalone sustained effort can exist without a set. Breaks between sets are separate phases |
| `work_features` | Count of included efforts, individual durations and mean intensities, summed work and recovery seconds, intensity-weighted work, adjacent repetition changes, work density and work-to-recovery ratio. Effort summaries include that effort. Group summaries include all grouped efforts. Workout work summaries use main efforts and detected recoveries |
| `main_effort_count`, `set_count` | Number of efforts labelled main and number of detected set objects. The latter includes sets in secondary blocks |
| `main_work_s`, `recovery_s` | Total main effort duration and sum of detected within- and between-set recovery duration in seconds. Warm-up, cooldown and priming are excluded |
| `main_effort_durations_s`, `main_effort_intensities_pct_ftp`, `main_effort_start_fractions` | Per-main-effort duration, mean target intensity and start location as a fraction of workout duration |
| `work_density`, `work_to_recovery` | Ratios of selected work seconds to elapsed seconds of the region, or to detected recovery seconds. The latter is null when recovery is absent |
| `repetition_duration_deltas_s`, `repetition_intensity_deltas_pct_ftp` | Consecutive effort differences. At workout level these compare main efforts across any set boundary |
| `set_intensity_deltas_pct_ftp` | Differences between consecutive set-wide mean powers. A set mean includes its internal recovery |
| `attributes`, `amplitude_pct_ftp`, `direction_changes` | Independent shape flags, peak minus trough, and direction reversals after a one-percentage-point prominence threshold |
| `ramp_seconds`, `ramp_slopes_pct_ftp_per_s`, `plateau_seconds` | Total ramp time, slope of each linear ramp in percent FTP per second, and total constant-power time |
| `oscillation_hz`, `oscillation_period_cv` | Reciprocal of median time between every second prominent reversal, and population standard deviation divided by mean period. Values are null with insufficient cycles |
| `inside_domain_s`, `outside_domain_s` | Effort time inside or outside the caller’s intended band. Both are null when it is unspecified |
| `confidence`, `alternatives` | Qualitative strength of detector evidence and plausible interpretations for human review |

Intensity-weighted work, density and recovery ratios describe a prescription. They cannot measure fatigue, physiological response or difficulty without independent evidence.

Run the synthetic suite from the repository root.

```bash
PYTHONPATH=delivery/build python3 -m unittest discover -s delivery/test -p test_workout_analysis.py -v
```
