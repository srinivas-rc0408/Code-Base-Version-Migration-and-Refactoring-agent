"""The run's writable copy of the input repo, which never reaches outside it."""

from __future__ import annotations

import os
import shutil
from pathlib import Path


class UnsafeRepoError(RuntimeError):
    """The input repo holds a symlink that leaves it; the run is refused, nothing is read."""


def run_path(runs_dir: Path | str, run_id: str, task_dir: Path | str | None = None) -> Path:
    """Validate a run's output location before creating or removing anything."""
    if run_id in (".", "..") or Path(run_id).name != run_id or not run_id:
        raise ValueError("run id must be a single directory name")
    out_dir = Path(runs_dir).resolve() / run_id
    if out_dir.is_symlink():
        raise ValueError(f"run output directory must not be a symlink: {out_dir}")
    if task_dir is not None:
        task = Path(task_dir).resolve()
        source = (task / "old").resolve()
        if any(
            (
                task.is_relative_to(out_dir),
                source.is_relative_to(out_dir),
                out_dir.is_relative_to(source),
            )
        ):
            raise ValueError("the run output directory overlaps the input repository")
    return out_dir


def prepare_run_dir(out_dir: Path) -> None:
    """Allow a new workspace or one initialized by the reporting wrapper."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if any(path.name != "run_meta.json" or not path.is_file() for path in out_dir.iterdir()):
        raise ValueError(f"Output directory already contains files: {out_dir}. Use a new run ID.")


def copy_repo(source: Path, dest: Path) -> None:
    """Copy ``source`` to ``dest`` with links kept as links and the user's ``.git`` left out.

    A link is never followed. If any link in the copy resolves outside ``dest``
    (a target elsewhere on disk, or an absolute path back into ``source``), the
    copy is deleted and :class:`UnsafeRepoError` names every offending link.
    """
    # Without .git: the run's first commit must be its own pre-migration snapshot.
    shutil.copytree(source, dest, symlinks=True, ignore=shutil.ignore_patterns(".git"))
    root = dest.resolve()
    escaping = []
    for dirpath, dirnames, filenames in os.walk(dest):
        for name in dirnames + filenames:
            link = Path(dirpath) / name
            if link.is_symlink() and not link.resolve().is_relative_to(root):
                escaping.append(f"{link.relative_to(dest)} -> {os.readlink(link)}")
    if escaping:
        shutil.rmtree(dest)  # rmtree removes links, never their targets
        raise UnsafeRepoError(
            f"{len(escaping)} symlink(s) point outside the repo and were not followed: "
            + ", ".join(sorted(escaping))
        )
