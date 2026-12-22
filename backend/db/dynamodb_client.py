"""
DynamoDB client — auto-creates all tables on startup.

Uses aioboto3-style pattern but with synchronous boto3 wrapped in
asyncio's run_in_executor so FastAPI async routes are not blocked.
"""

import asyncio
import logging
from functools import lru_cache
from typing import Any

import boto3
from botocore.exceptions import ClientError

from config import settings
from db.schemas import TABLE_SCHEMAS

logger = logging.getLogger(__name__)


class DynamoDBClient:
    """
    Thin async wrapper around boto3 DynamoDB resource.

    All mutating calls are run in a thread executor to avoid blocking
    the FastAPI event loop.
    """

    def __init__(self) -> None:
        boto_kwargs = {"region_name": settings.aws_region}
        if settings.aws_access_key_id and settings.aws_secret_access_key:
            boto_kwargs["aws_access_key_id"] = settings.aws_access_key_id
            boto_kwargs["aws_secret_access_key"] = settings.aws_secret_access_key

        self._resource = boto3.resource("dynamodb", **boto_kwargs)
        self._client = boto3.client("dynamodb", **boto_kwargs)
        logger.info("DynamoDBClient initialised (region=%s)", settings.aws_region)

    def get_table(self, table_name: str) -> Any:
        """Return a boto3 Table resource for the given table name."""
        return self._resource.Table(table_name)

    async def ensure_tables_exist(self) -> None:
        """
        Create all Pedix tables if they do not already exist.
        Idempotent — safe to call every startup.
        """
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._ensure_tables_sync)

    def _ensure_tables_sync(self) -> None:
        """Synchronous implementation called from the thread executor."""
        existing = {t.name for t in self._resource.tables.all()}

        for schema in TABLE_SCHEMAS:
            table_name = schema["TableName"]
            ttl_attr = schema.pop("_ttl_attribute", None)

            if table_name in existing:
                logger.info("Table '%s' already exists.", table_name)
                # Re-add the private key before continuing
                schema["_ttl_attribute"] = ttl_attr
                continue

            # Build create_table kwargs (exclude private _ttl_attribute key)
            create_kwargs = {k: v for k, v in schema.items() if not k.startswith("_")}

            try:
                logger.info("Creating DynamoDB table '%s'…", table_name)
                table = self._resource.create_table(**create_kwargs)
                table.wait_until_exists()
                logger.info("Table '%s' created.", table_name)

                # Enable TTL if applicable
                if ttl_attr:
                    self._client.update_time_to_live(
                        TableName=table_name,
                        TimeToLiveSpecification={
                            "Enabled": True,
                            "AttributeName": ttl_attr,
                        },
                    )
                    logger.info(
                        "TTL enabled on '%s' (attribute: %s).", table_name, ttl_attr
                    )
            except ClientError as exc:
                error_code = exc.response["Error"]["Code"]
                if error_code == "ResourceInUseException":
                    logger.warning("Table '%s' already being created.", table_name)
                elif schema.get("_optional"):
                    logger.error("Optional table '%s' could not be created, continuing without it: %s",
                                 table_name, exc)
                else:
                    logger.exception("Failed to create table '%s': %s", table_name, exc)
                    raise
            finally:
                # Restore private key for future calls
                schema["_ttl_attribute"] = ttl_attr

    async def put_item(self, table_name: str, item: dict) -> None:
        """Put an item into DynamoDB asynchronously."""
        loop = asyncio.get_running_loop()
        table = self.get_table(table_name)
        await loop.run_in_executor(None, lambda: table.put_item(Item=item))

    async def get_item(self, table_name: str, key: dict) -> dict | None:
        """Get an item from DynamoDB by key. Returns None if not found."""
        loop = asyncio.get_running_loop()
        table = self.get_table(table_name)
        response = await loop.run_in_executor(
            None, lambda: table.get_item(Key=key)
        )
        return response.get("Item")

    async def update_item(
        self,
        table_name: str,
        key: dict,
        update_expression: str,
        expression_values: dict,
        expression_names: dict | None = None,
    ) -> None:
        """Update an item using an UpdateExpression."""
        loop = asyncio.get_running_loop()
        table = self.get_table(table_name)
        kwargs: dict = {
            "Key": key,
            "UpdateExpression": update_expression,
            "ExpressionAttributeValues": expression_values,
        }
        if expression_names:
            kwargs["ExpressionAttributeNames"] = expression_names

        await loop.run_in_executor(None, lambda: table.update_item(**kwargs))

    async def increment_below(self, table_name: str, key: dict, limit: int, ttl: int) -> int | None:
        """Atomically add 1 to `used` if it is still below `limit`.

        Returns the new value, or None when the limit is already reached. The check and the
        increment are one conditional write, so parallel requests cannot both take the last unit.
        """
        loop = asyncio.get_running_loop()
        table = self.get_table(table_name)

        def _increment() -> int | None:
            try:
                result = table.update_item(
                    Key=key,
                    UpdateExpression="ADD #used :one SET #ttl = :ttl",
                    ConditionExpression="attribute_not_exists(#used) OR #used < :limit",
                    ExpressionAttributeNames={"#used": "used", "#ttl": "ttl"},
                    ExpressionAttributeValues={":one": 1, ":ttl": ttl, ":limit": limit},
                    ReturnValues="UPDATED_NEW",
                )
            except ClientError as exc:
                if exc.response["Error"]["Code"] == "ConditionalCheckFailedException":
                    return None
                raise
            return int(result["Attributes"]["used"])

        return await loop.run_in_executor(None, _increment)

    async def delete_item(self, table_name: str, key: dict) -> None:
        """Delete an item by key."""
        loop = asyncio.get_running_loop()
        table = self.get_table(table_name)
        await loop.run_in_executor(None, lambda: table.delete_item(Key=key))

    async def query(
        self,
        table_name: str,
        key_condition_expression: Any,
        index_name: str | None = None,
        filter_expression: Any = None,
        expression_values: dict | None = None,
    ) -> list[dict]:
        """Query a table or GSI."""
        loop = asyncio.get_running_loop()
        table = self.get_table(table_name)

        def _query() -> list[dict]:
            kwargs: dict = {
                "KeyConditionExpression": key_condition_expression,
            }
            if index_name:
                kwargs["IndexName"] = index_name
            if filter_expression is not None:
                kwargs["FilterExpression"] = filter_expression
            if expression_values:
                kwargs["ExpressionAttributeValues"] = expression_values
            resp = table.query(**kwargs)
            return resp.get("Items", [])

        return await loop.run_in_executor(None, _query)

    async def scan(
        self,
        table_name: str,
        filter_expression: Any = None,
    ) -> list[dict]:
        """Scan a full table (use sparingly)."""
        loop = asyncio.get_running_loop()
        table = self.get_table(table_name)

        def _scan() -> list[dict]:
            kwargs: dict = {}
            if filter_expression is not None:
                kwargs["FilterExpression"] = filter_expression
            resp = table.scan(**kwargs)
            return resp.get("Items", [])

        return await loop.run_in_executor(None, _scan)


@lru_cache(maxsize=1)
def get_dynamodb_client() -> DynamoDBClient:
    """Singleton DynamoDB client — instantiated once per process."""
    return DynamoDBClient()
