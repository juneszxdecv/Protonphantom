from __future__ import annotations

import json
import shutil
import uuid
from datetime import datetime
from pathlib import Path

from .models import BackupRecord, Game, Profile
from .storage import data_dir


def directory_size(path: Path) -> int:
    total = 0
    if not path.exists():
        return total
    for item in path.rglob("*"):
        try:
            if item.is_file() and not item.is_symlink():
                total += item.stat().st_size
        except OSError:
            continue
    return total


def format_bytes(size: int) -> str:
    amount = float(size)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if amount < 1024 or unit == "TB":
            return f"{amount:.1f} {unit}" if unit != "B" else f"{int(amount)} B"
        amount /= 1024
    return f"{size} B"


class BackupManager:
    def __init__(self, root: Path | None = None, steam_root: Path | None = None) -> None:
        self.root = root or data_dir() / "backups"
        self.index_path = self.root / "index.json"
        self.steam_root = steam_root

    def list(self, app_id: str | None = None) -> list[BackupRecord]:
        try:
            raw = json.loads(self.index_path.read_text(encoding="utf-8"))
            records = [BackupRecord.from_dict(item) for item in raw if isinstance(item, dict)]
            records = [record for record in records if Path(record.path).is_dir()]
            if app_id:
                records = [record for record in records if record.app_id == app_id]
            return sorted(records, key=lambda record: record.created_at, reverse=True)
        except (OSError, ValueError, TypeError):
            return []

    def external_paths(self, game: Game) -> dict[str, Path]:
        if not self.steam_root:
            return {}
        paths: dict[str, Path] = {}
        userdata = self.steam_root / "userdata"
        if not userdata.is_dir():
            return paths
        for account in userdata.iterdir():
            candidate = account / game.app_id
            if account.name.isdigit() and candidate.is_dir():
                paths[f"userdata/{account.name}/{game.app_id}"] = candidate
        return paths

    def create(
        self,
        game: Game,
        profile: Profile,
        include_prefix: bool = True,
        include_shaders: bool = False,
        include_external: bool = True,
    ) -> BackupRecord:
        timestamp = datetime.now().astimezone()
        backup_id = f"{game.app_id}-{timestamp.strftime('%Y%m%d-%H%M%S-%f')}"
        partial = self.root / f".{backup_id}.partial"
        final = self.root / backup_id
        partial.mkdir(parents=True, exist_ok=False)
        try:
            if include_prefix and game.prefix_path.is_dir():
                shutil.copytree(game.prefix_path, partial / "prefix", symlinks=True, ignore_dangling_symlinks=True)
            if include_shaders and game.shader_path.is_dir():
                shutil.copytree(game.shader_path, partial / "shaders", symlinks=True, ignore_dangling_symlinks=True)
            external = self.external_paths(game) if include_external else {}
            for relative, source in external.items():
                destination = partial / "external" / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(source, destination, symlinks=True, ignore_dangling_symlinks=True)
            if external:
                (partial / "external.json").write_text(
                    json.dumps({"version": 1, "paths": sorted(external)}, indent=2), encoding="utf-8"
                )
            (partial / "profile.json").write_text(
                json.dumps(profile.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
            )
            record = BackupRecord(
                backup_id=backup_id,
                app_id=game.app_id,
                game_name=game.name,
                created_at=timestamp.isoformat(timespec="seconds"),
                path=str(final),
                size_bytes=directory_size(partial),
                includes_prefix=include_prefix and game.prefix_path.is_dir(),
                includes_shaders=include_shaders and game.shader_path.is_dir(),
                includes_external=bool(external),
            )
            (partial / "manifest.json").write_text(
                json.dumps(record.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
            )
            partial.rename(final)
            self._save_index([record.to_dict(), *(item.to_dict() for item in self.list())])
            return record
        except Exception:
            shutil.rmtree(partial, ignore_errors=True)
            raise

    def restore(self, record: BackupRecord, game: Game, profile: Profile | None = None) -> BackupRecord | None:
        source = Path(record.path).resolve()
        source.relative_to(self.root.resolve())
        if record.app_id != game.app_id or not source.is_dir():
            raise RuntimeError("Este backup não pertence ao jogo selecionado.")
        external = self.external_paths(game)
        safety: BackupRecord | None = None
        if game.prefix_path.is_dir() or game.shader_path.is_dir() or external:
            safety = self.create(
                game,
                profile or Profile(app_id=game.app_id),
                record.includes_prefix,
                record.includes_shaders,
                record.includes_external,
            )
        if record.includes_prefix and (source / "prefix").is_dir():
            self._restore_tree(source / "prefix", game.prefix_path)
        if record.includes_shaders and (source / "shaders").is_dir():
            self._restore_tree(source / "shaders", game.shader_path)
        if record.includes_external and (source / "external").is_dir():
            if not self.steam_root:
                raise RuntimeError("A Steam precisa estar localizada para restaurar dados externos.")
            manifest = source / "external.json"
            try:
                paths = json.loads(manifest.read_text(encoding="utf-8"))["paths"]
            except (OSError, ValueError, KeyError, TypeError) as error:
                raise RuntimeError("O índice de dados externos do backup é inválido.") from error
            for relative in paths:
                relative_path = Path(relative)
                if relative_path.is_absolute() or ".." in relative_path.parts:
                    raise RuntimeError("O backup contém um caminho externo inseguro.")
                archived = source / "external" / relative_path
                if archived.is_dir():
                    self._restore_tree(archived, self.steam_root / relative_path)
        return safety

    @staticmethod
    def _restore_tree(source: Path, destination: Path) -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        token = uuid.uuid4().hex
        staging = destination.parent / f".{destination.name}.phantom-staging-{token}"
        previous = destination.parent / f".{destination.name}.phantom-previous-{token}"
        try:
            shutil.copytree(source, staging, symlinks=True, ignore_dangling_symlinks=True)
            if destination.exists() or destination.is_symlink():
                destination.rename(previous)
            staging.rename(destination)
            if previous.is_dir() and not previous.is_symlink():
                shutil.rmtree(previous)
            elif previous.exists() or previous.is_symlink():
                previous.unlink()
        except Exception:
            if previous.exists() and not destination.exists():
                previous.rename(destination)
            raise
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def delete(self, record: BackupRecord) -> None:
        path = Path(record.path).resolve()
        path.relative_to(self.root.resolve())
        shutil.rmtree(path)
        self._save_index([item.to_dict() for item in self.list() if item.backup_id != record.backup_id])

    def _save_index(self, items: list[dict]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        temporary = self.index_path.with_suffix(".tmp")
        temporary.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(self.index_path)
