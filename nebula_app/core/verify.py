"""Verify and repair installed GOG games."""
from __future__ import annotations

import os
import stat
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

from .sh_installer import NOARCH_PREFIX, _safe_target


@dataclass
class VerifyReport:
    ok: bool
    checked_files: int = 0
    repaired_files: int = 0
    fixed_permissions: int = 0
    issues: list[str] = field(default_factory=list)

    @property
    def summary(self) -> str:
        if self.ok and not self.issues:
            parts = [f"Verified {self.checked_files:,} files"]
            if self.repaired_files:
                parts.append(f"repaired {self.repaired_files}")
            if self.fixed_permissions:
                parts.append(f"fixed {self.fixed_permissions} permissions")
            return " • ".join(parts) + " - all good!"
        return "; ".join(self.issues)


def verify_and_repair(
    install_dir: Path,
    runner_kind: str = "native",
    installer_sh: Path | None = None,
) -> VerifyReport:
    """Checks an installed game folder and repairs permissions or missing files."""
    install_dir = Path(install_dir)
    report = VerifyReport(ok=True)

    if not install_dir.is_dir():
        report.ok = False
        report.issues.append(f"Install folder is missing: {install_dir}")
        return report

    # Count installed files and check for leftover split parts
    leftover_splits = 0
    for p in install_dir.rglob("*"):
        if p.is_file():
            report.checked_files += 1
            if ".split" in p.name:
                leftover_splits += 1
    if leftover_splits:
        report.ok = False
        report.issues.append(f"Found {leftover_splits} leftover .split* files from an incomplete install.")

    # Native Linux checks & permission repairs
    if runner_kind == "native":
        start_sh = install_dir / "start.sh"
        if not start_sh.is_file():
            report.ok = False
            report.issues.append("start.sh is missing.")
        else:
            mode = start_sh.stat().st_mode
            if not (mode & 0o111):
                start_sh.chmod(mode | 0o755)
                report.fixed_permissions += 1

        support_dir = install_dir / "support"
        if support_dir.is_dir():
            for sh in support_dir.glob("*.sh"):
                mode = sh.stat().st_mode
                if not (mode & 0o111):
                    sh.chmod(mode | 0o755)
                    report.fixed_permissions += 1

    # Deep archive verification & repair if original .sh installer is available
    if installer_sh and Path(installer_sh).is_file() and Path(installer_sh).suffix.lower() == ".sh":
        try:
            with zipfile.ZipFile(installer_sh, "r") as zf:
                entries = zf.infolist()
                has_noarch = any(e.filename.startswith(NOARCH_PREFIX) for e in entries)
                checked = 0
                for zi in entries:
                    if zi.is_dir():
                        continue
                    fname = zi.filename
                    if has_noarch:
                        if not fname.startswith(NOARCH_PREFIX):
                            continue
                        rel = fname[len(NOARCH_PREFIX) :]
                    else:
                        rel = fname
                    if not rel or ".split" in Path(rel).name:
                        continue
                    target = _safe_target(install_dir, rel)
                    if not target:
                        continue
                    unix_mode = (zi.external_attr >> 16) & 0xFFFF
                    if stat.S_ISLNK(unix_mode):
                        continue
                    checked += 1
                    needs_repair = (not target.is_file()) or (target.stat().st_size != zi.file_size)
                    if needs_repair:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(zi, "r") as src, open(target, "wb") as dst:
                            while True:
                                chunk = src.read(1024 * 1024)
                                if not chunk:
                                    break
                                dst.write(chunk)
                        perm = stat.S_IMODE(unix_mode)
                        if perm:
                            os.chmod(target, perm)
                        report.repaired_files += 1
                if checked > 0:
                    report.checked_files = checked
        except Exception as exc:
            report.ok = False
            report.issues.append(f"Could not verify against installer archive: {exc}")

    return report
