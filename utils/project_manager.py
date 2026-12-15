import os
import json
import time
import copy
import tempfile
import itertools
import threading
from pathlib import Path
from utils.app_logger import logger # Import the global logger


# ──────────────────────────────────────────────────────────────────────────────
#  Save ordering
#
#  Saves come from the GUI thread (Session.save) and from background workers
#  (discovery and analysis autosave). Each save takes a sequence number when
#  its data snapshot is made. Writes to the same file are serialised by a
#  per-file lock, and a write whose snapshot is older than the last one written
#  is skipped, so a slow, older save can never overwrite a newer one.
#
#  Deleting or renaming a file "tombstones" its old path: any save whose
#  snapshot was taken before the delete/rename is skipped, so it cannot
#  recreate the file.
# ──────────────────────────────────────────────────────────────────────────────
_seq_counter = itertools.count(1)
_seq_lock = threading.Lock()
_registry_lock = threading.Lock()
_path_locks: dict[str, threading.Lock] = {}
_last_written_seq: dict[str, int] = {}


def _path_key(path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


def _lock_for(path) -> threading.Lock:
    key = _path_key(path)
    with _registry_lock:
        lock = _path_locks.get(key)
        if lock is None:
            lock = _path_locks[key] = threading.Lock()
        return lock


class ProjectManager:
    """Handles all file system operations and JSON data integrity."""

    class Session:
        """In-memory state for the currently active experiment."""
        _current_path: Path | None = None
        _cached_data: dict = {}
        _load_failed: bool = False

        @classmethod
        def load_experiment(cls, json_path: Path) -> dict:
            """Loads a new experiment into the active session.

            If the file exists but cannot be read (locked by OneDrive, corrupt),
            the session is marked as failed and :meth:`save` refuses to write,
            so an empty dict can never overwrite the real file.
            """
            cls._current_path = json_path
            cls._cached_data = ProjectManager.read_json(json_path)
            cls._load_failed = bool(json_path and Path(json_path).exists() and not cls._cached_data)
            if cls._load_failed:
                logger.error(f"Session: could not read {json_path}; saving is disabled until it is reopened.")
            return cls._cached_data

        @classmethod
        def clear(cls):
            """Resets the active session."""
            cls._current_path = None
            cls._cached_data = {}
            cls._load_failed = False

        @classmethod
        def get_data(cls) -> dict:
            """Retrieves the current session data."""
            return cls._cached_data

        @classmethod
        def get_path(cls) -> Path | None:
            """Retrieves the current session file path."""
            return cls._current_path

        @classmethod
        def can_save(cls) -> bool:
            """True if there is an active experiment whose file was read successfully."""
            return cls._current_path is not None and not cls._load_failed

        @classmethod
        def snapshot(cls) -> tuple[Path | None, dict, int]:
            """Deep copy of the session for a background save: (path, data, seq).

            The sequence number is taken now, so the write is ordered by when
            the snapshot was made, not by when the worker thread runs.
            """
            return cls._current_path, copy.deepcopy(cls._cached_data), ProjectManager.next_save_seq()

        @classmethod
        def save(cls) -> bool:
            """Persists the current in-memory data to disk."""
            if not cls._current_path:
                return False
            if cls._load_failed:
                logger.error(f"Session: refusing to save {cls._current_path}; it could not be read when opened.")
                return False
            path, data, seq = cls.snapshot()
            return ProjectManager.write_json(path, data, seq=seq)

        @classmethod
        def on_path_moved(cls, old_path: Path, new_path: Path) -> bool:
            """Update the session after ``old_path`` (a file or a folder) was renamed.

            Returns True if the active experiment was affected.
            """
            if cls._current_path is None:
                return False
            current = Path(cls._current_path)
            old_path, new_path = Path(old_path), Path(new_path)
            if current == old_path:
                cls._current_path = new_path
                return True
            try:
                rel = current.relative_to(old_path)
            except ValueError:
                return False
            cls._current_path = new_path / rel
            return True

        @classmethod
        def is_within(cls, path: Path) -> bool:
            """True if the active experiment is ``path`` or lies inside folder ``path``."""
            if cls._current_path is None:
                return False
            current, path = Path(cls._current_path), Path(path)
            return current == path or path in current.parents

    @staticmethod
    def next_save_seq() -> int:
        """Monotonic sequence number for ordering saves (see module comment)."""
        with _seq_lock:
            return next(_seq_counter)

    @staticmethod
    def _tombstone(path: Path) -> None:
        """Make every save snapshot taken before now skip ``path``."""
        seq = ProjectManager.next_save_seq()
        with _lock_for(path):
            _last_written_seq[_path_key(path)] = seq

    @staticmethod
    def list_folders(path: Path) -> list[str]:
        """Returns sorted directory names, excluding hidden ones."""
        if not path.exists():
            return []
        try:
            return sorted([e.name for e in os.scandir(path)
                           if e.is_dir() and not e.name.startswith('.')])
        except Exception as e:
            logger.error(f"Error listing folders in {path}: {e}")
            return []

    @staticmethod
    def list_experiments(json_dir: Path) -> list[str]:
        """Returns stems of all .json files in a directory."""
        if not json_dir.exists():
            return []
        return sorted([f.stem for f in json_dir.glob("*.json")])

    @staticmethod
    def read_json(path: Path) -> dict:
        """Safely reads a JSON file; returns empty dict on failure."""
        if not path or not path.exists():
            return {}
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error reading JSON from {path}: {e}")
            return {}

    @staticmethod
    def write_json(path: Path, data: dict, seq: int | None = None) -> bool:
        """Atomically write ``data`` as JSON to ``path``.

        ``seq`` orders concurrent saves of the same file (take it with
        :meth:`next_save_seq` when the data snapshot is made). A write older
        than the last completed write of that file is skipped and reported as
        success, because newer data is already on disk.
        """
        path = Path(path)
        if seq is None:
            seq = ProjectManager.next_save_seq()
        key = _path_key(path)

        with _lock_for(path):
            last = _last_written_seq.get(key, 0)
            if seq < last:
                logger.info(f"Skipping stale save of {path} (snapshot {seq} < {last}).")
                return True

            temp_path = None
            try:
                path.parent.mkdir(parents=True, exist_ok=True)

                # 1. Write to a uniquely named temporary file in the same folder
                fd, temp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
                temp_path = Path(temp_name)
                with os.fdopen(fd, 'w', encoding='utf-8') as f:
                    json.dump(data, f, indent=4)

                # 2. Atomic replace (os.replace is atomic on Windows and POSIX).
                #    OneDrive/antivirus can lock the target briefly, so retry.
                for attempt in range(5):
                    try:
                        os.replace(temp_path, path)
                        break
                    except PermissionError:
                        if attempt == 4:
                            raise
                        logger.warning(f"File {path} locked. Retrying...")
                        time.sleep(0.2 * (attempt + 1))
                temp_path = None

                _last_written_seq[key] = seq
                logger.debug(f"Atomic JSON write successful for {path}")
                return True
            except Exception as e:
                logger.error(f"Error writing JSON to {path}: {e}")
                return False
            finally:
                if temp_path is not None:
                    try:
                        temp_path.unlink(missing_ok=True)
                    except OSError:
                        pass

    @staticmethod
    def create_experiment_template(path: Path, name: str, technique: str) -> bool:
        """Initializes a new experiment JSON file if it doesn't already exist."""
        if path.exists():
            return False
        template = {
            "core": {
                "experiment_name": name,
                "technique": technique,
                "schema_version": "1.0.0"
            },
            "data_files": {},
            "parameters": {"temperature": 295.0}
        }
        return ProjectManager.write_json(path, template)

    @staticmethod
    def rename_path(old_path: Path, new_name: str) -> Path:
        """Renames a file or folder and returns the new Path object.

        Saves snapshotted before the rename are not allowed to recreate the
        old path afterwards. Callers should flush pending saves first.
        """
        new_path = old_path.parent / new_name.strip()
        if new_path.exists():
            raise FileExistsError(f"'{new_path.name}' already exists.")
        ProjectManager._tombstone(old_path)
        old_path.rename(new_path)
        logger.info(f"Renamed '{old_path}' to '{new_path}'")
        return new_path


    @staticmethod
    def create_folder(path: Path, parents: bool = True, exist_ok: bool = True) -> bool:
        """Creates a directory and its parents if they don't exist."""
        try:
            path.mkdir(parents=parents, exist_ok=exist_ok)
            logger.debug(f"Folder created: {path}")
            return True
        except Exception as e:
            logger.error(f"Error creating folder {path}: {e}")
            return False

    @staticmethod
    def delete_file(path: Path) -> bool:
        """Deletes a file if it exists.

        Saves snapshotted before the delete are skipped, so an in-flight
        autosave cannot recreate the deleted file.
        """
        try:
            ProjectManager._tombstone(path)
            path.unlink(missing_ok=True)
            logger.info(f"File deleted: {path}")
            return True
        except Exception as e:
            logger.error(f"Error deleting file {path}: {e}")
            return False

    @staticmethod
    def delete_folder(path: Path) -> bool:
        """Deletes an empty folder."""
        # For now, only delete if empty. Recursive deletion is dangerous.
        # Consider adding a check for emptiness or a more robust shutil.rmtree wrapper.
        try:
            path.rmdir()
            logger.info(f"Folder deleted: {path}")
            return True
        except OSError as e: # Directory not empty or doesn't exist
            logger.error(f"Error deleting folder {path}: {e}")
            return False


# Export the nested Session class at module level for convenient imports
Session = ProjectManager.Session
