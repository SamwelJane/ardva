"""Object storage: the settings choose the store, a missing file is an integrity failure and an outage is not. The
round trip runs against a real S3-compatible server when ARDVA_TEST_S3_ENDPOINT is set (Versity S3 Gateway in CI)."""

from __future__ import annotations

import io
import os
import uuid

import pytest

pytest.importorskip("boto3")
import boto3  # noqa: E402
from botocore.exceptions import ClientError, EndpointConnectionError  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.integrations.object_store import S3Storage, StorageUnavailable  # noqa: E402
from app.services.audit_files import LocalStorage, make_storage  # noqa: E402

ENDPOINT = os.environ.get("ARDVA_TEST_S3_ENDPOINT", "")


class FakeClient:
    def __init__(self, error=None) -> None:
        self.error, self.puts = error, []

    def put_object(self, **kw):
        if self.error:
            raise self.error
        self.puts.append(kw)

    def get_object(self, **kw):
        if self.error:
            raise self.error
        return {"Body": io.BytesIO(self.puts[-1]["Body"])}


def client_error(code: str) -> ClientError:
    return ClientError({"Error": {"Code": code}}, "GetObject")


def test_settings_choose_the_store(tmp_path):
    assert isinstance(make_storage(Settings(file_storage="local", file_storage_dir=str(tmp_path))), LocalStorage)
    s = make_storage(Settings(file_storage="s3", s3_bucket="b", s3_region="eu-west-1"))
    assert isinstance(s, S3Storage) and s.bucket == "b"
    base = {"secret_box_key": "x", "badge_pepper": "x"}
    for bad in ({"file_storage": "s3"}, {"file_storage": "ftp"},
                {"environment": "production", "file_storage": "s3", "s3_bucket": "b", "s3_endpoint_url": "http://minio"}):
        with pytest.raises(RuntimeError):
            Settings(**{**base, **bad}).check()


def test_what_is_sent():
    c = FakeClient()
    S3Storage("b", prefix="/files/", kms_key_id="key-1", client=c).put("t/2026/12/x", b"abc")
    sent = c.puts[0]
    assert sent["Key"] == "files/t/2026/12/x" and sent["ChecksumSHA256"] == "ungWv48Bz+pBQUDeXa4iI7ADYaOWF3qctBD/YfIAFa0="
    assert sent["ServerSideEncryption"] == "aws:kms" and sent["SSEKMSKeyId"] == "key-1"


def test_missing_is_not_the_same_as_unavailable():
    with pytest.raises(FileNotFoundError):
        S3Storage("b", client=FakeClient(client_error("NoSuchKey"))).get("k")
    for err in (client_error("AccessDenied"), EndpointConnectionError(endpoint_url="https://s3.example")):
        with pytest.raises(StorageUnavailable):
            S3Storage("b", client=FakeClient(err)).get("k")
        with pytest.raises(StorageUnavailable):
            S3Storage("b", client=FakeClient(err)).put("k", b"x")


@pytest.mark.skipif(not ENDPOINT, reason="ARDVA_TEST_S3_ENDPOINT is not set")
def test_round_trip_on_a_real_server(tmp_path, monkeypatch, capsys):
    bucket = f"ardva-{uuid.uuid4().hex[:12]}"
    boto3.client("s3", endpoint_url=ENDPOINT, region_name="us-east-1").create_bucket(Bucket=bucket)
    s = S3Storage(bucket, prefix="files", endpoint_url=ENDPOINT, region="us-east-1")
    data = os.urandom(6 * 1024 * 1024)
    s.put("t/a", data)
    assert s.get("t/a") == data
    with pytest.raises(FileNotFoundError):
        s.get("t/none")
    # moving an installation from a volume to the store
    from app import cli
    local = LocalStorage(str(tmp_path))
    local.put("c1/2026/12/one", b"first")
    local.put("c1/2026/12/two", b"second")
    for k, v in {"ARDVA_FILE_STORAGE": "s3", "ARDVA_S3_BUCKET": bucket, "ARDVA_S3_PREFIX": "files", "ARDVA_S3_ENDPOINT_URL": ENDPOINT,
                 "ARDVA_S3_REGION": "us-east-1", "ARDVA_SECRET_BOX_KEY": "x", "ARDVA_BADGE_PEPPER": "x"}.items():
        monkeypatch.setenv(k, v)
    assert cli.main(["copy-files", "--from-dir", str(tmp_path)]) == 0
    assert "2 files copied and read back, 0 failed" in capsys.readouterr().out
    assert s.get("c1/2026/12/two") == b"second"
