import boto3
from moto import mock_aws

from autochannel.storage.lifecycle import lifecycle_rules

BUCKET = "auto-channel-lifecycle-test"


def test_moto_applies_three_lifecycle_rules() -> None:
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=BUCKET)
        client.put_bucket_lifecycle_configuration(
            Bucket=BUCKET, LifecycleConfiguration={"Rules": lifecycle_rules()}
        )
        stored = client.get_bucket_lifecycle_configuration(Bucket=BUCKET)["Rules"]
    assert {rule["ID"] for rule in stored} == {"render-1d", "ephemeral-1d", "abort-multipart"}


def test_no_rule_touches_backup_prefix() -> None:
    for rule in lifecycle_rules():
        assert "backup/" not in str(rule)
