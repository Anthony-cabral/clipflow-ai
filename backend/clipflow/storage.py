from functools import lru_cache

import boto3
from botocore.config import Config

from .config import settings


@lru_cache
def storage():
    cfg = settings()
    return boto3.client(
        "s3", endpoint_url=cfg.s3_endpoint_url, region_name=cfg.s3_region,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"},
                      connect_timeout=5, read_timeout=30, retries={"total_max_attempts": 2}),
    )


@lru_cache
def signing_storage():
    cfg = settings()
    if not cfg.s3_public_endpoint_url:
        return storage()
    return boto3.client(
        "s3", endpoint_url=cfg.s3_public_endpoint_url, region_name=cfg.s3_region,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )
