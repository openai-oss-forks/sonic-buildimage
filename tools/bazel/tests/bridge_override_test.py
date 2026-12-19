"""An explicitly empty container setting suppresses the legacy SWSS fallback."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from tools.bazel import build_container_batch as batch
from tools.bazel.image import build_boot_bundle as boot
from tools.bazel.image.vs import build_device_data as device


class StopBeforeBuild(Exception):
    pass


class BridgeOverrideTest(unittest.TestCase):
    def test_cache_and_device_argument_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            legacy = str(Path(tmp) / "legacy cache")
            current = str(Path(tmp) / "current cache")
            old = {"BAZEL_SWSS_CACHE_DIR": legacy, "BAZEL_SWSS_ARGS": "--jobs=2"}
            empty = {"BAZEL_CONTAINER_CACHE_DIR": "", "BAZEL_CONTAINER_ARGS": ""}
            override = {"BAZEL_CONTAINER_CACHE_DIR": current, "BAZEL_CONTAINER_ARGS": "--jobs=4"}
            cases = [
                ("unset", {}, None, []),
                ("legacy", old, legacy, ["--jobs=2"]),
                ("empty", {**old, **empty}, "", []),
                ("override", {**old, **override}, current, ["--jobs=4"]),
                ("cache only", {**old, "BAZEL_CONTAINER_CACHE_DIR": ""}, "", ["--jobs=2"]),
                ("args only", {**old, "BAZEL_CONTAINER_ARGS": ""}, legacy, []),
            ]
            for name, settings, expected_cache, expected_args in cases:
                with self.subTest(case=name), patch.dict("os.environ", settings, clear=True):
                    # Compare only explicit options. System bazelrc still applies.
                    expected = []
                    if expected_cache:
                        root = Path(expected_cache).resolve()
                        expected = [f"--repository_cache={root / 'repository_cache'}",
                                    f"--disk_cache={root / 'disk_cache'}"]
                    expected += expected_args
                    def selected(options):
                        return [s for s in options if s.startswith(("--repository_cache=", "--disk_cache=", "--jobs="))]

                    self.assertEqual(selected(batch.build_options({}, "amd64")), expected)
                    with patch.object(device.subprocess, "run", side_effect=StopBeforeBuild) as run:
                        with self.assertRaises(StopBeforeBuild):
                            device.build(Path(tmp) / "device.tar")
                    with self.subTest(bridge="device"):
                        self.assertEqual(selected(run.call_args.args[0]), expected)
                    # The boot builder has a cache fallback but does not inherit SWSS arguments.
                    with patch.object(boot, "cache_options", side_effect=StopBeforeBuild) as cache:
                        with self.assertRaises(StopBeforeBuild):
                            boot.build([], "vs", None, None, None)
                    with self.subTest(bridge="boot"):
                        cache.assert_called_once_with(expected_cache)


if __name__ == "__main__":
    unittest.main()
