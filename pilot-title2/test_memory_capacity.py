import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from types import SimpleNamespace

import runner
from memory_capacity import available_memory

G = 1024**3


class MemoryTest(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.proc = Path(self.temp.name) / "proc"
        self.mount = Path(self.temp.name) / "hierarchy"
        self.mount.mkdir()
        self.put(self.proc / "meminfo", "MemAvailable: 12582912 kB")
        self.configure()

    def put(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(str(value) + "\n")

    def configure(self, group="/job/task", version=2):
        self.put(self.proc / "self/cgroup", ("0::" if version == 2 else "7:memory:") + group)
        kind = "cgroup2 cgroup rw" if version == 2 else "cgroup memory rw,memory"
        self.line = f"30 1 0:9 / {self.mount} rw - {kind}"
        self.put(self.proc / "self/mountinfo", self.line)
        self.put(self.mount / "cgroup.controllers", "cpu memory")
        for name in ("", "job", "job/task"):
            if version == 2 and not name:
                continue
            base = self.mount / name
            self.put(base / ("memory.max" if version == 2 else "memory.limit_in_bytes"),
                     "max" if version == 2 else 20*G)
            self.put(base / ("memory.current" if version == 2 else "memory.usage_in_bytes"), G)

    def read(self):
        return available_memory(self.proc, initial_namespace=True)[0]

    def test_nested_without_root_max(self):
        self.put(self.mount / "job/task/memory.max", 9*G)
        self.assertEqual(self.read(), 8*G)

    def test_tighter_ancestor(self):
        self.put(self.mount / "job/memory.max", 4*G)
        self.assertEqual(self.read(), 3*G)

    def test_remapped_mount_plus_visible_ancestors(self):
        # Replace the leaf view with a distinct mount rooted at /job/task.
        leaf = self.mount / "job/task"
        alt = self.mount.parent / "remapped"
        leaf.rename(alt)
        self.put(self.proc / "self/mountinfo", self.line + f"\n31 1 0:9 /job/task {alt} rw - cgroup2 cgroup rw")
        self.put(alt / "memory.max", 6*G)
        self.assertEqual(self.read(), 5*G)

    def test_hidden_ancestors(self):
        self.put(self.proc / "self/mountinfo", self.line.replace(" / ", " /job "))
        with self.assertRaises(ValueError): self.read()

    def test_v1(self):
        self.configure(version=1)
        self.put(self.mount / "job/memory.limit_in_bytes", 7*G)
        self.assertEqual(self.read(), 6*G)

    def test_host_unbounded(self):
        self.configure(group="/")
        self.assertEqual(self.read(), 12*G)

    def test_host_bound(self):
        self.assertEqual(self.read(), 12*G)

    def test_absent_controller(self):
        self.put(self.mount / "cgroup.controllers", "cpu")
        with self.assertRaises(ValueError): self.read()

    def test_no_membership(self):
        self.put(self.proc / "self/cgroup", "4:cpu:/job")
        with self.assertRaises(ValueError): self.read()

    def test_malformed(self):
        self.put(self.mount / "job/memory.current", "-1")
        with self.assertRaises(ValueError): self.read()

    def test_missing_limit(self):
        (self.mount / "job/memory.max").unlink()
        with self.assertRaises(OSError): self.read()

    def test_duplicate_mount(self):
        self.put(self.proc / "self/mountinfo", self.line + "\n" + self.line)
        with self.assertRaises(ValueError): self.read()

    def test_hidden_namespace(self):
        with self.assertRaises(ValueError): available_memory(self.proc, initial_namespace=False)

    def test_threshold(self):
        space = SimpleNamespace(f_bavail=16*G, f_frsize=1, f_favail=500000)
        with patch.object(runner.os, "statvfs", return_value=space):
            with patch.object(runner, "available_memory", return_value=(6*G-1, "v2", 2)):
                with self.assertRaisesRegex(ValueError, "memory capacity"): runner.gate(".", ".")
            with patch.object(runner, "available_memory", return_value=(6*G, "v2", 2)):
                runner.gate(".", ".")
