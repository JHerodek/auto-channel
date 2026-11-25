import boto3
from moto import mock_aws

from autochannel.storage.lifecycle import lifecycle_rules


def test_rules_have_no_expiration_for_backup_prefix() -> None:
    for rule in lifecycle_rules():
        assert rule.get("Filter", {}).get("Prefix", "") != "backup/"


def test_moto_accepts_and_returns_three_rules() -> None:
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket="autochannel-lifecycle")
        client.put_bucket_lifecycle_configuration(
            Bucket="autochannel-lifecycle",
            LifecycleConfiguration={"Rules": lifecycle_rules()},
        )
        rules = client.get_bucket_lifecycle_configuration(Bucket="autochannel-lifecycle")["Rules"]
    assert len(rules) == 3
    assert {r["ID"] for r in rules} == {"render-1d", "ephemeral-1d", "abort-multipart"}
