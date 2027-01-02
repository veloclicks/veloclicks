"""Independently authored numerical and decomposition regressions."""

import math
import unittest

from workout_analysis import analyse, segments


def holds(*blocks):
    """Create a synthetic prescription with instantaneous changes between holds."""
    points = []
    t = 0
    for duration, power in blocks:
        points.extend(((t, power), (t + duration, power)))
        t += duration
    return points


def effort_attributes(result):
    return [e["shape"]["attributes"] for p in result["phases"]
            for e in [*p["efforts"], *(e for s in p["sets"] for e in s["efforts"])]
            if e["role"] == "main"]


class PrescriptionTests(unittest.TestCase):
    def test_exact_ramp_moments_and_time_at_boundaries(self):
        result = analyse([(0, 40), (20, 100), (30, 100)], bands={"low": (0,70), "mid": (70,100), "high": (100,200)})
        m = result["metrics"]
        self.assertEqual(m["band_seconds"], {"low":10, "mid":10, "high":10})
        self.assertAlmostEqual(m["ftp_seconds"],24)
        self.assertAlmostEqual(m["mean_pct_ftp"],80)
        self.assertAlmostEqual(m["sd_pct_ftp"],math.sqrt(400))

    def test_noninteger_down_ramp_measures_partial_band(self):
        m = analyse([(0,100),(2.5,50)], bands={"middle":(70,80)})["metrics"]
        self.assertAlmostEqual(m["band_seconds"]["middle"],.5)
        self.assertAlmostEqual(m["mean_pct_ftp"],75)
        self.assertAlmostEqual(m["sd_pct_ftp"],50/math.sqrt(12))

    def test_duplicate_times_and_steps(self):
        m = analyse([(0,60),(10,60),(10,200),(10,100),(30,100)],
                    bands={"work":(90,120)})["metrics"]
        self.assertEqual(m["max_pct_ftp"],100)
        self.assertAlmostEqual(m["mean_pct_ftp"],260/3)
        self.assertEqual(m["band_seconds"]["work"],20)

    def test_invalid_inputs(self):
        for p in ([],[(0,1)],[(0,1),(2,2),(1,1)],[(0,1),(1,float("nan"))],[(0,1),(1,-2)]):
            with self.subTest(points=p), self.assertRaises(ValueError):
                segments(p)

    def test_continuous_and_ambiguous(self):
        for profile in (holds((600,70)), holds((150,65),(20,80),(150,65))):
            result = analyse(profile)
            self.assertEqual(result["set_count"],0)
            self.assertEqual(result["main_effort_count"],0)
            self.assertTrue(result["alternatives"])
        self.assertEqual(analyse(holds((150,65),(20,80),(150,65)))["confidence"],"low")

    def test_priming_is_not_a_main_rep(self):
        r=analyse(holds((240,60),(45,113),(100,62),(220,99),(100,62),(220,100),(100,62),(220,101),(180,55)))
        self.assertEqual(r["main_effort_count"],3)
        self.assertEqual(r["set_count"],1)
        self.assertEqual(r["phases"][0]["efforts"][0]["role"],"priming")
        self.assertEqual(r["main_work_s"],660)
        self.assertEqual(r["recovery_s"],200)
        phases=[(p["role"],p["start_s"],p["end_s"]) for p in r["phases"]]
        self.assertEqual(phases,[("warm_up",0,385),("main_block",385,1245),("cooldown",1245,1425)])
        group=r["phases"][1]["sets"][0]
        self.assertEqual([(e["start_s"],e["end_s"]) for e in group["efforts"]],
                         [(385,605),(705,925),(1025,1245)])
        self.assertEqual([(e["start_s"],e["end_s"]) for e in group["recoveries"]],[(605,705),(925,1025)])
        self.assertAlmostEqual(r["work_features"]["intensity_weighted_work_ftp_seconds"],660)
        self.assertEqual(group["work_features"]["effort_count"],3)
        self.assertAlmostEqual(r["work_to_recovery"],3.3)
        self.assertTrue(all("constant" in attrs for attrs in effort_attributes(r)))

    def test_set_break_and_micro_intervals(self):
        blocks=[(120,58),*((25,125),(15,50))*3,(150,50),*((25,125),(15,50))*3,(110,55)]
        r=analyse(holds(*blocks))
        self.assertEqual(r["main_effort_count"],6)
        self.assertEqual(r["set_count"],2)
        self.assertEqual([p["metrics"]["duration_s"] for p in r["phases"] if p["role"]=="between_set_recovery"],[165])
        self.assertTrue(all("micro_interval" in attrs for attrs in effort_attributes(r)))

    def test_long_high_intensity_efforts_preserve_recovery(self):
        r=analyse(holds((180,62),(180,116),(120,58),(180,115),(120,58),(180,117),(100,55)))
        self.assertEqual(r["main_effort_count"],3)
        self.assertEqual(r["recovery_s"],240)
        self.assertTrue(all("micro_interval" not in a for a in effort_attributes(r)))

    def test_mixed_blocks_are_separate(self):
        r=analyse(holds((150,60),(220,95),(50,60),(220,95),(200,60),(70,124),(45,60),(70,124),(100,60)))
        self.assertEqual(r["main_effort_count"],2)
        self.assertEqual(r["set_count"],2)
        self.assertEqual([p["role"] for p in r["phases"]],["warm_up","main_block","between_set_recovery","secondary_block","cooldown"])

    def test_shape_attributes_and_undulation(self):
        scenarios={
            "progressive":[(0,91),(120,102)],
            "regressive":[(0,102),(120,91)],
            "pyramidal":[(0,91),(60,101),(120,91)],
            "undulating_sustained":[(0,92),(25,98),(55,93),(82,99),(120,94)],
            "ramp_and_plateau":[(0,92),(60,99),(120,99)],
            "over_under":[(0,94),(24,105),(48,94),(72,105),(96,94),(120,104)],
            "hard_start":[(0,110),(45,110),(45,94),(120,94)],
            "finishing_burst":[(0,94),(75,94),(75,110),(120,110)],
            "stepped":[(0,93),(60,93),(60,101),(120,101)],
        }
        for expected, points in scenarios.items():
            with self.subTest(shape=expected):
                profile=[(0,55),(80,55),*((t+80,p) for t,p in points),(200,55),(280,55)]
                r=analyse(profile,intended_domain=(90,105))
                self.assertEqual(r["main_effort_count"],1)
                self.assertIn(expected,effort_attributes(r)[0])
                if expected=="undulating_sustained":
                    shape=r["phases"][1]["efforts"][0]["shape"]
                    self.assertEqual(shape["direction_changes"],3)
                    self.assertEqual(shape["inside_domain_s"],120)
                    self.assertGreater(shape["oscillation_hz"],0)
                    self.assertEqual(shape["amplitude_pct_ftp"],7)


if __name__=="__main__":
    unittest.main()
