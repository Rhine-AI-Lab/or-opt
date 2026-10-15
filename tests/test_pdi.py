import unittest

from gurobi_steer.pdi import INF, gap, primal_dual_integral, recorded_points_integral


class GapTest(unittest.TestCase):
    def test_relative_and_clipped(self):
        self.assertAlmostEqual(gap(100.0, 90.0), 0.1)
        self.assertEqual(gap(100.0, -500.0), 1.0)

    def test_absolute_near_zero(self):
        self.assertAlmostEqual(gap(0.0, -0.25), 0.25)
        self.assertEqual(gap(0.0, -3.0), 1.0)


class IntegralTest(unittest.TestCase):
    def test_no_solution_scores_horizon(self):
        self.assertEqual(primal_dual_integral([], 300.0), 300.0)
        self.assertEqual(primal_dual_integral([(5.0, INF, 1.0)], 300.0, INF, 1.0), 300.0)

    def test_gap_is_one_until_first_valid_observation(self):
        # Gap 1 on [0, 10), then 0.5 on [10, 100).
        self.assertAlmostEqual(primal_dual_integral([(10.0, 2.0, 1.0)], 100.0), 10.0 + 45.0)

    def test_left_rectangles(self):
        traj = [(0.0, 10.0, 5.0), (20.0, 10.0, 9.0), (50.0, 10.0, 10.0)]
        # 0.5*20 + 0.1*30 + 0*50
        self.assertAlmostEqual(primal_dual_integral(traj, 100.0), 13.0)

    def test_times_clipped_to_horizon(self):
        self.assertAlmostEqual(primal_dual_integral([(150.0, 2.0, 1.0)], 100.0), 100.0)

    def test_degenerate_final_gap(self):
        self.assertAlmostEqual(primal_dual_integral([], 300.0, 10.0, 8.0), 60.0)


class RecordedPointsTest(unittest.TestCase):
    def test_ignores_time_before_first_point(self):
        # Gap 0.5 from t=10 to 100; the first 10 s are not counted.
        self.assertAlmostEqual(recorded_points_integral([(10.0, 2.0, 1.0)], 100.0), 45.0)

    def test_no_solution(self):
        self.assertEqual(recorded_points_integral([(1.0, INF, 0.0)], 300.0), 300.0)


if __name__ == "__main__":
    unittest.main()
