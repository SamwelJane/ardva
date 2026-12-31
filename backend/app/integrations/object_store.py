"""Files in an S3-compatible object store (AWS S3, MinIO, Ceph and others), behind the same two methods as
LocalStorage. The store checks the SHA-256 of what arrives; FileService checks it again on every read.

Credentials come from the platform (a workload identity role, or AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY),
never from the application's own settings. Versioning, retention locks and lifecycle are set on the bucket.
"""

from __future__ import annotations

import base64
import hashlib
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.domain.errors import DomainError


class StorageUnavailable(DomainError):
    status = 503
    code = "storage_unavailable"


class S3Storage:
    def __init__(self, bucket: str, *, prefix: str = "", endpoint_url: str = "", region: str = "", kms_key_id: str = "",
                 client: Any = None) -> None:
        self.bucket = bucket
        self.prefix = prefix.strip("/") + "/" if prefix.strip("/") else ""
        self.encryption = {"ServerSideEncryption": "aws:kms", "SSEKMSKeyId": kms_key_id} if kms_key_id else {}
        self.client = client or boto3.client("s3", endpoint_url=endpoint_url or None, region_name=region or None, config=Config(
            connect_timeout=5, read_timeout=30, retries={"max_attempts": 3, "mode": "standard"},
            # a store at its own address (MinIO, Ceph) is reached as address/bucket, not bucket.address
            s3={"addressing_style": "path"} if endpoint_url else {},
            # stores other than AWS may not know the newer default checksums; the SHA-256 below is always sent
            request_checksum_calculation="when_required", response_checksum_validation="when_required"))

    def put(self, key: str, data: bytes) -> None:
        digest = base64.b64encode(hashlib.sha256(data).digest()).decode()
        try:
            self.client.put_object(Bucket=self.bucket, Key=self.prefix + key, Body=data, ChecksumSHA256=digest, **self.encryption)
        except (BotoCoreError, ClientError) as exc:
            raise StorageUnavailable("The file could not be stored. Try again in a few minutes.") from exc

    def get(self, key: str) -> bytes:
        try:
            return self.client.get_object(Bucket=self.bucket, Key=self.prefix + key)["Body"].read()
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                raise FileNotFoundError(key) from exc
            raise StorageUnavailable("The file cannot be read at the moment. Try again in a few minutes.") from exc
        except BotoCoreError as exc:
            raise StorageUnavailable("The file cannot be read at the moment. Try again in a few minutes.") from exc
