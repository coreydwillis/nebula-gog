import tempfile
import unittest
from pathlib import Path
from unittest import mock

from nebula_app.core import metal_compat


class MetalCompatTests(unittest.TestCase):
    def test_prepare_metal_compat_prefix_injects_dxvk_and_dxmt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dxvk = root / "dxvk"
            dxmt = root / "dxmt"
            prefix = root / "prefix"
            (dxvk / "x32").mkdir(parents=True)
            (dxvk / "x64").mkdir(parents=True)
            (dxmt / "x32").mkdir(parents=True)
            (dxmt / "x64").mkdir(parents=True)
            (dxvk / "x32/d3d9.dll").write_bytes(b"dxvk9-32")
            (dxvk / "x64/d3d9.dll").write_bytes(b"dxvk9-64")
            (dxmt / "x32/d3d11.dll").write_bytes(b"dxmt11-32")
            (dxmt / "x64/d3d11.dll").write_bytes(b"dxmt11-64")
            (dxmt / "x64/dxgi.dll").write_bytes(b"dxmtgi-64")

            with (
                mock.patch.object(metal_compat, "dxvk_dir", return_value=dxvk),
                mock.patch.object(metal_compat, "dxmt_dir", return_value=dxmt),
                mock.patch.object(metal_compat, "find_moltenvk_icd", return_value="/opt/homebrew/share/vulkan/icd.d/MoltenVK_icd.json"),
            ):
                env = metal_compat.prepare_metal_compat_prefix(prefix, enabled=True, metal_hud=True)

            self.assertEqual((prefix / "drive_c/windows/syswow64/d3d9.dll").read_bytes(), b"dxvk9-32")
            self.assertEqual((prefix / "drive_c/windows/system32/d3d9.dll").read_bytes(), b"dxvk9-64")
            self.assertEqual((prefix / "drive_c/windows/system32/d3d11.dll").read_bytes(), b"dxmt11-64")
            self.assertEqual((prefix / "drive_c/windows/system32/dxgi.dll").read_bytes(), b"dxmtgi-64")
            self.assertEqual(env.get("MTL_HUD_ENABLED"), "1")
            self.assertEqual(env.get("DXVK_ASYNC"), "1")
            self.assertIn("d3d9", env.get("WINEDLLOVERRIDES", ""))
            self.assertIn("d3d11", env.get("WINEDLLOVERRIDES", ""))
            self.assertIn("MoltenVK_icd.json", env.get("VK_ICD_FILENAMES", ""))

    def test_metal_compat_status_shape(self) -> None:
        status = metal_compat.metal_compat_status()
        for key in (
            "supported",
            "wine_installed",
            "wine_runners",
            "dxvk_installed",
            "dxmt_installed",
            "moltenvk_installed",
            "metal_compat_enabled",
            "metal_hud_enabled",
        ):
            self.assertIn(key, status)


if __name__ == "__main__":
    unittest.main()
