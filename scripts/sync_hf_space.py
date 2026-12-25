"""
Deploy / sync production FastAPI backend bundle ke Hugging Face Spaces (Docker SDK).

Menggunakan huggingface_hub.HfApi().upload_folder() sehingga:
1. File biner besar (>10 MB seperti nba_shots.db 29.9 MB & historical_scored.parquet 19.9 MB)
   otomatis diunggah lewat Hugging Face Hub Xet/LFS tanpa error Git LFS.
2. Hanya menyertakan artefak backend minimal (~53 MB) — tanpa web/, test/, scripts/, atau dokumen internal.
3. Menggunakan deploy/huggingface/README.md sebagai root README.md Space (berisi YAML frontmatter
   sdk: docker & app_port: 7860) sementara README.md portofolio di GitHub tetap bersih.
4. Jika HF_SPACE_ID tidak disetel, otomatis memakai '<hf_username>/nba-shot-quality-api'
   dan membuat Space Docker baru secara otomatis bila belum ada.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SPACE_NAME = "nba-shot-quality-api"

REQUIRED_FILES: tuple[tuple[Path, str], ...] = (
    (Path("deploy/huggingface/README.md"), "README.md"),
    (Path("Dockerfile"), "Dockerfile"),
    (Path("requirements.txt"), "requirements.txt"),
    (Path("data/processed/nba_shots.db"), "data/processed/nba_shots.db"),
    (Path("data/processed/historical_scored.parquet"), "data/processed/historical_scored.parquet"),
)

REQUIRED_DIRS: tuple[tuple[Path, str], ...] = (
    (Path("src"), "src"),
    (Path("models/production"), "models/production"),
)

_IGNORE_PATTERNS = shutil.ignore_patterns(
    "__pycache__",
    "*.pyc",
    "*.pyo",
    ".DS_Store",
    "*.db-wal",
    "*.db-shm",
)


def format_hf_space_url(space_id: str) -> str:
    """Konversi repo_id Space ('Owner/Space_Name') menjadi direct HTTPS URL '.hf.space'."""
    parts = space_id.strip().split("/")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise ValueError(f"Format space_id tidak valid (wajib 'owner/space-name'): {space_id!r}")
    owner_slug = re.sub(r"[^a-z0-9-]+", "-", parts[0].lower()).strip("-")
    space_slug = re.sub(r"[^a-z0-9-]+", "-", parts[1].lower()).strip("-")
    return f"https://{owner_slug}-{space_slug}.hf.space"


def stage_hf_space_bundle(repo_root: Path, staging_dir: Path) -> list[str]:
    """
    Salin hanya file produksi yang diperlukan Docker Space ke staging_dir.
    Mengembalikan daftar path relatif (POSIX) yang siap diunggah.
    """
    repo_root = Path(repo_root).resolve()
    staging_dir = Path(staging_dir).resolve()
    staging_dir.mkdir(parents=True, exist_ok=True)

    for src_rel, dst_rel in REQUIRED_FILES:
        src_path = repo_root / src_rel
        if not src_path.is_file():
            raise FileNotFoundError(f"File wajib Hugging Face Space tidak ditemukan: {src_path}")
        dst_path = staging_dir / dst_rel
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, dst_path)

    for src_rel, dst_rel in REQUIRED_DIRS:
        src_path = repo_root / src_rel
        if not src_path.is_dir():
            raise FileNotFoundError(f"Direktori wajib Hugging Face Space tidak ditemukan: {src_path}")
        dst_path = staging_dir / dst_rel
        shutil.copytree(src_path, dst_path, ignore=_IGNORE_PATTERNS, dirs_exist_ok=True)

    staged = sorted(
        p.relative_to(staging_dir).as_posix()
        for p in staging_dir.rglob("*")
        if p.is_file()
    )
    return staged


def sync_to_huggingface(
    *,
    repo_root: Path = ROOT_DIR,
    space_id: str | None = None,
    token: str | None = None,
    commit_message: str = "chore(deploy): sync COURT-XP FastAPI backend & latest NBA data",
    private: bool = False,
    dry_run: bool = False,
) -> dict[str, object]:
    """Staging bundle lalu unggah ke Hugging Face Spaces via HfApi."""
    with tempfile.TemporaryDirectory(prefix="court_xp_hf_stage_") as tmp:
        staging_dir = Path(tmp)
        staged_files = stage_hf_space_bundle(repo_root, staging_dir)
        total_bytes = sum((staging_dir / rel).stat().st_size for rel in staged_files)

        if dry_run:
            resolved_id = (space_id or os.environ.get("HF_SPACE_ID") or f"<hf-user>/{DEFAULT_SPACE_NAME}").strip()
            return {
                "dry_run": True,
                "space_id": resolved_id,
                "files_count": len(staged_files),
                "total_mb": round(total_bytes / (1024 * 1024), 2),
                "files": staged_files,
            }

        resolved_token = (token or os.environ.get("HF_TOKEN") or "").strip()
        if not resolved_token:
            raise RuntimeError(
                "HF_TOKEN tidak ditemukan. Set environment variable / GitHub Secret HF_TOKEN "
                "dengan Hugging Face Access Token berizin Write."
            )

        from huggingface_hub import HfApi

        api = HfApi(token=resolved_token)
        resolved_id = (space_id or os.environ.get("HF_SPACE_ID") or "").strip()
        if not resolved_id:
            whoami = api.whoami()
            username = whoami.get("name")
            if not username:
                raise RuntimeError("Gagal mendeteksi username Hugging Face dari HF_TOKEN.")
            resolved_id = f"{username}/{DEFAULT_SPACE_NAME}"

        api.create_repo(
            repo_id=resolved_id,
            repo_type="space",
            space_sdk="docker",
            private=private,
            exist_ok=True,
        )

        commit_info = api.upload_folder(
            folder_path=str(staging_dir),
            repo_id=resolved_id,
            repo_type="space",
            commit_message=commit_message,
            delete_patterns=["src/**"],
        )

        direct_url = format_hf_space_url(resolved_id)
        hub_url = f"https://huggingface.co/spaces/{resolved_id}"
        return {
            "dry_run": False,
            "space_id": resolved_id,
            "hub_url": hub_url,
            "api_base_url": direct_url,
            "files_count": len(staged_files),
            "total_mb": round(total_bytes / (1024 * 1024), 2),
            "commit_url": getattr(commit_info, "commit_url", None),
        }


def _write_github_output(result: dict[str, object]) -> None:
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if not gh_out:
        return
    with open(gh_out, "a", encoding="utf-8") as fh:
        for key in ("space_id", "hub_url", "api_base_url", "files_count", "total_mb"):
            val = result.get(key)
            if val is not None:
                fh.write(f"{key}={val}\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync FastAPI backend bundle ke Hugging Face Spaces (Docker).")
    parser.add_argument("--space-id", default=None, help="Target HF Space ID (mis. 'DavinGhani/nba-shot-quality-api')")
    parser.add_argument(
        "--commit-message",
        default="chore(deploy): sync COURT-XP FastAPI backend & latest NBA data",
        help="Pesan commit pada Hugging Face Space",
    )
    parser.add_argument("--private", action="store_true", help="Buat Space bersifat private jika baru dibuat")
    parser.add_argument("--dry-run", action="store_true", help="Hanya verifikasi file staging tanpa upload")
    args = parser.parse_args(argv)

    result = sync_to_huggingface(
        repo_root=ROOT_DIR,
        space_id=args.space_id,
        commit_message=args.commit_message,
        private=args.private,
        dry_run=args.dry_run,
    )
    _write_github_output(result)

    if result["dry_run"]:
        print(f"[DRY-RUN] Target Space : {result['space_id']}")
        print(f"[DRY-RUN] Total Files  : {result['files_count']} ({result['total_mb']} MB)")
        for f in result["files"]:  # type: ignore[union-attr]
            print(f"  - {f}")
    else:
        print(f"[OK] Synced Hugging Face Space : {result['space_id']}")
        print(f"[OK] Space Hub Page            : {result['hub_url']}")
        print(f"[OK] Live Backend API URL      : {result['api_base_url']}")
        print(f"[OK] Health Check Endpoint     : {result['api_base_url']}/health")
        print(f"[OK] Uploaded Bundle Size      : {result['files_count']} files ({result['total_mb']} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
