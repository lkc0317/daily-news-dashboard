"""Storage abstraction supporting local filesystem (dry-run) and AWS S3."""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from src.shared.config import AppConfig


class StorageBackend(ABC):
    @abstractmethod
    def exists(self, key: str) -> bool:
        """Return True if an object exists at the given relative key."""

    @abstractmethod
    def read_json(self, key: str) -> dict[str, Any]:
        """Read and parse JSON from the given key."""

    @abstractmethod
    def write_json(self, key: str, payload: dict[str, Any]) -> None:
        """Serialize and write JSON to the given key."""

    @abstractmethod
    def list_keys(self, prefix: str) -> list[str]:
        """List relative keys starting with prefix (sorted)."""


class LocalStorage(StorageBackend):
    """Local filesystem mirror of the S3 knowledge base layout."""

    def __init__(self, base_dir: str | Path = "./local_data") -> None:
        self.base_dir = Path(base_dir)

    def _resolve(self, key: str) -> Path:
        normalized = key.lstrip("/").replace("\\", "/")
        return self.base_dir / normalized

    def exists(self, key: str) -> bool:
        return self._resolve(key).is_file()

    def read_json(self, key: str) -> dict[str, Any]:
        path = self._resolve(key)
        return json.loads(path.read_text(encoding="utf-8"))

    def write_json(self, key: str, payload: dict[str, Any]) -> None:
        path = self._resolve(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    def list_keys(self, prefix: str) -> list[str]:
        norm_prefix = prefix.lstrip("/").replace("\\", "/")
        target = self.base_dir / norm_prefix
        search_root = target if target.is_dir() else target.parent
        if not search_root.is_dir():
            return []

        results: list[str] = []
        for path in search_root.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(self.base_dir).as_posix()
            if rel.startswith(norm_prefix):
                results.append(rel)
        return sorted(results)


class S3Storage(StorageBackend):
    """AWS S3 storage backend (lazy-imports boto3 so local mode needs zero AWS deps)."""

    def __init__(self, bucket_name: str, region: str = "ap-east-1") -> None:
        if not bucket_name:
            raise ValueError("S3_BUCKET_NAME must be set when STORAGE_MODE=s3.")
        import boto3  # type: ignore[import-not-found]

        self.bucket_name = bucket_name
        self._client = boto3.client("s3", region_name=region)

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError  # type: ignore[import-not-found]

        try:
            self._client.head_object(Bucket=self.bucket_name, Key=key)
            return True
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            if code in {"404", "NoSuchKey", "NotFound"}:
                return False
            raise

    def read_json(self, key: str) -> dict[str, Any]:
        resp = self._client.get_object(Bucket=self.bucket_name, Key=key)
        raw = resp["Body"].read().decode("utf-8")
        return json.loads(raw)

    def write_json(self, key: str, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self._client.put_object(
            Bucket=self.bucket_name,
            Key=key,
            Body=body,
            ContentType="application/json; charset=utf-8",
        )

    def list_keys(self, prefix: str) -> list[str]:
        keys: list[str] = []
        paginator = self._client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=self.bucket_name, Prefix=prefix):
            for obj in page.get("Contents", []):
                keys.append(obj["Key"])
        return sorted(keys)


def create_storage(config: AppConfig) -> StorageBackend:
    if config.storage_mode == "s3":
        return S3Storage(bucket_name=config.s3_bucket_name, region=config.aws_region)
    return LocalStorage(base_dir=config.local_data_dir)
