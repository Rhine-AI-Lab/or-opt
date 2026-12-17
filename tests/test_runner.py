import os
import unittest
from unittest import mock

from gurobi_steer.runner import SolverPool, default_cores, launch_prefix

NO_SLURM = {k: v for k, v in os.environ.items() if not k.startswith("SLURM_")}


class LauncherTest(unittest.TestCase):
    def test_systemd_outside_slurm(self):
        with mock.patch.dict(os.environ, NO_SLURM, clear=True):
            self.assertEqual(
                launch_prefix(4, "16G", 1800.0),
                ["systemd-run", "--user", "--scope", "--quiet", "-p", "MemoryMax=16G", "-p", "MemorySwapMax=0",
                 "-p", "AllowedCPUs=4", "taskset", "-c", "4"])
            cores = default_cores()
        self.assertEqual(len(cores), 46)
        self.assertEqual(cores[:3], [0, 4, 8])

    def test_srun_inside_slurm(self):
        with mock.patch.dict(os.environ, {**NO_SLURM, "SLURM_JOB_ID": "1"}, clear=True):
            prefix = launch_prefix(68, "16G", 1801.0)
        self.assertEqual(prefix[0], "srun")
        self.assertIn("--overlap", prefix)
        self.assertIn("--mem=16G", prefix)
        self.assertIn("--time=31", prefix)  # rounded up to whole minutes
        self.assertEqual(prefix[-3:], ["taskset", "-c", "68"])

    def test_step_memory_fits_in_a_small_job(self):
        env = {**NO_SLURM, "SLURM_JOB_ID": "1", "SLURM_MEM_PER_CPU": "4096", "SLURM_CPUS_ON_NODE": "4"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertIn("--mem=16384M", launch_prefix(0, "32G", 600.0))
            self.assertIn("--mem=8G", launch_prefix(0, "8G", 600.0))

    def test_no_systemd_option(self):
        with mock.patch.dict(os.environ, {**NO_SLURM, "OROPT_NO_SYSTEMD": "1"}, clear=True):
            self.assertEqual(launch_prefix(3, "16G", 600.0), ["taskset", "-c", "3"])

    def test_slurm_cores_come_from_the_allocation(self):
        with mock.patch.dict(os.environ, {**NO_SLURM, "SLURM_JOB_ID": "1"}, clear=True), \
                mock.patch("os.sched_getaffinity", return_value=set(range(64, 72))):
            self.assertEqual(default_cores(), [64, 68])
            self.assertEqual(default_cores(per_group=4), [64, 66, 68, 70])

    def test_multi_node_job_is_refused(self):
        env = {**NO_SLURM, "SLURM_JOB_ID": "1", "SLURM_JOB_NUM_NODES": "2"}
        with mock.patch.dict(os.environ, env, clear=True), self.assertRaisesRegex(RuntimeError, "--nodes=1"):
            SolverPool("11.0.1", cores=[0])


if __name__ == "__main__":
    unittest.main()


def test_pool_memory_fits_the_job(monkeypatch):
    from gurobi_steer.runner import SolverPool
    monkeypatch.setenv("SLURM_JOB_ID", "1")
    monkeypatch.setenv("SLURM_MEM_PER_CPU", "7000")
    monkeypatch.setenv("SLURM_CPUS_ON_NODE", "72")
    assert SolverPool("11.0.1", cores=list(range(0, 72, 2)), memory="16G").memory == "14000M"  # 36 x 16G would not fit
    assert SolverPool("11.0.1", cores=list(range(0, 72, 8)), memory="16G").memory == "16G"  # 9 x 16G fits
    assert SolverPool("11.0.1", cores=list(range(0, 72, 2))).memory == "8G"  # the default fits 36 solves
