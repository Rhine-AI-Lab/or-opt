from gurobi_steer.metrics import INF, primal_gap, time_to_optimality, time_to_target


def test_time_to_target_min():
    traj = [[1.0, INF, 5.0], [2.0, 10.0, 5.0], [7.5, 8.0, 6.0], [9.0, 7.0, 6.0]]
    assert time_to_target(traj, 8.0, 1, 300.0) == 7.5
    assert time_to_target(traj, 6.5, 1, 300.0) == 600.0  # PAR2 when not reached


def test_time_to_target_max():
    traj = [[3.0, 4.0, 10.0], [5.0, 9.0, 10.0]]
    assert time_to_target(traj, 9.0, -1, 300.0) == 5.0


def test_primal_gap():
    assert primal_gap(712.0, 712.0, 1) == 0.0
    assert abs(primal_gap(713.0, 712.0, 1) - 1 / 713) < 1e-12
    assert primal_gap(711.0, 712.0, 1) == 0.0  # better than the reference
    assert primal_gap(None, 712.0, 1) == 1.0
    assert abs(primal_gap(90.0, 100.0, -1) - 0.1) < 1e-12
    assert primal_gap(5.0, 0.0, 1) == 1.0  # optimum 0
    assert primal_gap(2.0, -3.0, 1) == 1.0  # opposite signs


def test_time_to_target_rel_tol():
    traj = [[4.0, 1000.05, 990.0]]
    assert time_to_target(traj, 1000.0, 1, 300.0) == 600.0
    assert time_to_target(traj, 1000.0, 1, 300.0, rel_tol=1e-4) == 4.0


def test_time_to_optimality():
    assert time_to_optimality({"status": 2, "runtime": 42.0, "spec": {"time_limit": 600.0}}) == 42.0
    assert time_to_optimality({"status": 9, "runtime": 600.0, "spec": {"time_limit": 600.0}}) == 1200.0
