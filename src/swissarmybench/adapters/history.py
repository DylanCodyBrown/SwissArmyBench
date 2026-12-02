"""The project's history at the edge (services/history.py): its records as the four tables SQL names (Arrow),
and the meaning half of its search (domain/history_search.py).

Meaning: a small static embedding model (model2vec, the owner's approval of 2026-12-02: "Small local model"),
minishlab/potion-base-8M pinned by its revision, downloaded ONCE from Hugging Face into the state folder's
models/ on the first search that wants it (its three files, about 31 MB; nothing of the user's is sent: three
GETs of public files), then never again. Each record's vector is kept in a cache derived from the project's
.sab/history/, in the state folder (models/vectors/<the project's key>.npz), never in the project: rebuilt
when it is missing or the model changes, a new record's vector made when it is first searched, a batch at a
time.
Similarity is numpy's (cosine over unit vectors). SWISSARMYBENCH_MEANING_MODEL: "off" never downloads (the
tests), "standin" a made-up embedder of the words' hashes (the browser tests): neither touches the network.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from swissarmybench.adapters.atomic_files import write_atomic
from swissarmybench.domain import history_search as search_rules

MODEL = "minishlab/potion-base-8M"
REVISION = "bf8b056651a2c21b8d2565580b8569da283cab23"
FILES = ("config.json", "model.safetensors", "tokenizer.json")
SOURCE = "https://huggingface.co/{model}/resolve/{revision}/{file}"
BATCH = 256
STANDIN_DIMS = 64


def table(rows: list[dict[str, Any]], columns: Sequence[tuple[str, str]]) -> Any:
    """Rows as an Arrow table of these columns (text, int, bool, time: a UTC timestamp)."""
    import pyarrow as pa

    kinds = {"text": pa.string(), "int": pa.int64(), "bool": pa.bool_(), "time": pa.timestamp("us", tz="UTC")}

    def value(kind: str, raw: Any) -> Any:
        if kind != "time" or raw in (None, ""):
            return raw if raw != "" or kind == "text" else None
        try:
            return datetime.fromisoformat(str(raw).replace("Z", "+00:00")).astimezone(UTC)
        except ValueError:
            return None

    arrays = [pa.array([value(kind, r.get(name)) for r in rows], type=kinds[kind]) for name, kind in columns]
    return pa.Table.from_arrays(arrays, names=[name for name, _ in columns])


class LineCache:
    """Each project's line maps (derived from its .sab/history/, never in the project): the state folder's
    models/lines/<the project's key>.json, written whole and atomically; missing: made again from the
    records."""

    def __init__(self, state_dir: Path | None) -> None:
        self._folder = Path(state_dir) / "models" / "lines" if state_dir is not None else None

    def read(self, key: str) -> dict[str, Any]:
        if self._folder is None:
            return {}
        try:
            found = json.loads((self._folder / f"{key}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return found if isinstance(found, dict) else {}

    def write(self, key: str, maps: Mapping[str, Any]) -> None:
        if self._folder is not None:
            write_atomic(self._folder / f"{key}.json", json.dumps(maps, separators=(",", ":")), newline="\n")


def _standin(texts: list[str]) -> Any:
    """A made-up embedder: each word's hash a direction (the same words, the same vector). No network."""
    import numpy as np

    out = np.zeros((len(texts), STANDIN_DIMS), dtype=np.float32)
    for i, text in enumerate(texts):
        for word in search_rules.tokens(text):
            digest = hashlib.sha1(word.encode(), usedforsecurity=False).digest()
            out[i, digest[0] % STANDIN_DIMS] += 1.0
    return out


class Meaning:
    """The meaning half: ready (the model here), fetch (the one download), scores (each record's cosine)."""

    def __init__(
        self, state_dir: Path | None, embed: Callable[[list[str]], Any] | None = None, mode: str | None = None
    ) -> None:
        self._mode = (
            mode if mode is not None else os.environ.get("SWISSARMYBENCH_MEANING_MODEL", "")
        ).lower()
        self._folder = Path(state_dir) / "models" if state_dir is not None else None
        self._embed = embed or (_standin if self._mode == "standin" else None)
        self._model: Any = None
        # One project's vectors, kept in memory between searches.
        self._kept: tuple[str | None, dict[str, tuple[str, Any]]] = (None, {})
        self._lock = threading.Lock()
        self.name = "standin" if embed is None and self._mode == "standin" else f"{MODEL}@{REVISION[:12]}"
        if embed is not None:
            self.name = getattr(embed, "__name__", "embedder")

    @property
    def _place(self) -> Path | None:
        return self._folder / f"{MODEL.replace('/', '--')}@{REVISION[:12]}" if self._folder else None

    def ready(self) -> bool:
        if self._embed is not None:
            return True
        place = self._place
        if self._mode == "off" or place is None or not all((place / f).is_file() for f in FILES):
            return False
        try:
            import model2vec  # noqa: F401
        except ImportError:
            return False
        return True

    def can_fetch(self) -> bool:
        return self._embed is None and self._mode not in ("off", "standin") and self._place is not None

    def fetch(self) -> int:
        """The model's files downloaded once (each to a part file, then moved into place); their bytes."""
        place = self._place
        if not self.can_fetch() or place is None:
            return 0
        place.mkdir(parents=True, exist_ok=True)
        total = 0
        for name in FILES:
            target = place / name
            if target.is_file():
                total += target.stat().st_size
                continue
            address = SOURCE.format(model=MODEL, revision=REVISION, file=name)
            part = target.with_suffix(target.suffix + ".part")
            with urllib.request.urlopen(address, timeout=60) as answer, part.open("wb") as out:  # noqa: S310
                while chunk := answer.read(1 << 20):
                    out.write(chunk)
                    total += len(chunk)
            part.replace(target)
        return total

    def _vectors(self, texts: list[str]) -> Any:
        import numpy as np

        if self._embed is not None:
            found = np.asarray(self._embed(texts), dtype=np.float32)
        else:
            with self._lock:
                if self._model is None:
                    from model2vec import StaticModel

                    self._model = StaticModel.from_pretrained(str(self._place))
            found = np.asarray(self._model.encode(texts, batch_size=BATCH), dtype=np.float32)
        norms = np.linalg.norm(found, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return found / norms

    def _cache(self, key: str) -> Path | None:
        return self._folder / "vectors" / f"{key}.npz" if self._folder else None

    def _load(self, key: str) -> dict[str, tuple[str, Any]]:
        import numpy as np

        path = self._cache(key)
        if path is None or not path.is_file():
            return {}
        try:
            with np.load(path, allow_pickle=False) as kept:
                if str(kept["model"]) != self.name:
                    return {}  # another model: every vector made again
                return {
                    str(i): (str(h), v)
                    for i, h, v in zip(kept["ids"], kept["hashes"], kept["vectors"], strict=True)
                }
        except (OSError, ValueError, KeyError):
            return {}

    def _save(self, key: str, kept: Mapping[str, tuple[str, Any]]) -> None:
        import numpy as np

        path = self._cache(key)
        if path is None or not kept:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        ids = sorted(kept)
        part = path.with_name(path.stem + ".part.npz")
        np.savez(
            part,
            model=np.array(self.name),
            ids=np.array(ids),
            hashes=np.array([kept[i][0] for i in ids]),
            vectors=np.stack([kept[i][1] for i in ids]),
        )
        part.replace(path)

    def embedded(self, key: str, records: Mapping[str, str]) -> int:
        """Every record's vector made where it is missing or its text changed (a batch at a time); how
        many."""
        held: tuple[str | None, dict[str, tuple[str, Any]]] = getattr(self, "_kept", (None, {}))
        kept = held[1] if held[0] == key else self._load(key)
        wanted = {
            i: hashlib.sha1(t.encode(), usedforsecurity=False).hexdigest()[:16] for i, t in records.items()
        }
        new = [i for i, h in wanted.items() if kept.get(i, ("",))[0] != h]
        for start in range(0, len(new), BATCH):
            part = new[start : start + BATCH]
            for i, vector in zip(part, self._vectors([records[i] for i in part]), strict=True):
                kept[i] = (wanted[i], vector)
        stale = set(kept) - set(records)
        for i in stale:
            kept.pop(i)
        if new or stale:
            self._save(key, kept)
        self._kept = (key, kept)
        return len(new)

    def scores(self, key: str, records: Mapping[str, str], query: str) -> dict[str, float]:
        """Each record's cosine with the query (its vector made first where missing)."""
        import numpy as np

        self.embedded(key, records)
        kept: dict[str, tuple[str, Any]] = self._kept[1]
        ids = [i for i in records if i in kept]
        if not ids:
            return {}
        matrix = np.stack([kept[i][1] for i in ids])
        sims = matrix @ self._vectors([query])[0]
        return {i: float(s) for i, s in zip(ids, sims, strict=True)}
