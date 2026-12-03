from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.settings import get_settings


@lru_cache
def get_storage_client():
    settings = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=settings.storage_endpoint,
        region_name=settings.storage_region,
        aws_access_key_id=settings.storage_access_key,
        aws_secret_access_key=settings.storage_secret_key,
        config=Config(s3={"addressing_style": "path"}),
    )


def ensure_bucket_exists() -> None:
    settings = get_settings()
    client = get_storage_client()
    try:
        client.head_bucket(Bucket=settings.storage_bucket)
    except ClientError as error:
        code = str(error.response.get("Error", {}).get("Code", ""))
        status = error.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if code not in {"404", "NoSuchBucket", "NotFound"} and status != 404:
            raise RuntimeError("Could not verify the configured object-storage bucket.") from error
        options = {"Bucket": settings.storage_bucket}
        if settings.storage_region != "us-east-1":
            options["CreateBucketConfiguration"] = {
                "LocationConstraint": settings.storage_region
            }
        try:
            client.create_bucket(**options)
        except ClientError as create_error:
            raise RuntimeError("Could not create the configured object-storage bucket.") from create_error


def put_pdf(key: str, data: bytes) -> None:
    get_storage_client().put_object(
        Bucket=get_settings().storage_bucket,
        Key=key,
        Body=data,
        ContentType="application/pdf",
    )


def get_pdf(key: str) -> bytes:
    response = get_storage_client().get_object(
        Bucket=get_settings().storage_bucket,
        Key=key,
    )
    body = response["Body"]
    try:
        return body.read()
    finally:
        body.close()


def delete_pdf(key: str) -> None:
    get_storage_client().delete_object(
        Bucket=get_settings().storage_bucket,
        Key=key,
    )
