import pytest
from unittest.mock import MagicMock, patch
from app.config.settings import settings
from app.db.clickhouse import (
    get_clickhouse_client,
    reset_clickhouse_client,
    check_clickhouse_health,
    init_clickhouse_schema,
    ClickHouseConnectionError,
    TRANSCRIPT_SEGMENTS_TABLE_DDL,
    SCENES_TABLE_DDL,
    CONTENT_DETECTIONS_TABLE_DDL,
    NARRATIVE_ANALYSES_TABLE_DDL,
    ADAPTATION_PLANS_TABLE_DDL,
)


def test_clickhouse_configuration():
    assert settings.clickhouse_host == "tlr5njnac8.asia-northeast1.gcp.clickhouse.cloud"
    assert settings.clickhouse_user == "default"
    assert settings.clickhouse_database in ["default", "safecut"]
    assert settings.clickhouse_secure is True


@pytest.mark.asyncio
async def test_clickhouse_health_check_success():
    mock_client = MagicMock()
    mock_query_result = MagicMock()
    mock_query_result.result_set = [[1]]
    mock_client.query.return_value = mock_query_result

    healthy = await check_clickhouse_health(mock_client)
    assert healthy is True
    mock_client.query.assert_called_once_with("SELECT 1")


@pytest.mark.asyncio
async def test_clickhouse_health_check_failure():
    mock_client = MagicMock()
    mock_client.query.side_effect = Exception("Connection refused")

    healthy = await check_clickhouse_health(mock_client)
    assert healthy is False


def test_init_clickhouse_schema():
    mock_client = MagicMock()
    init_clickhouse_schema(mock_client)

    assert mock_client.command.call_count >= 5
    executed_commands = [call.args[0] for call in mock_client.command.call_args_list]
    assert TRANSCRIPT_SEGMENTS_TABLE_DDL in executed_commands
    assert SCENES_TABLE_DDL in executed_commands
    assert CONTENT_DETECTIONS_TABLE_DDL in executed_commands
    assert NARRATIVE_ANALYSES_TABLE_DDL in executed_commands
    assert ADAPTATION_PLANS_TABLE_DDL in executed_commands


def test_clickhouse_connection_error_sanitization():
    with patch("clickhouse_connect.get_client", side_effect=Exception("Auth failed for secret_password")):
        reset_clickhouse_client()
        with pytest.raises(ClickHouseConnectionError) as exc_info:
            get_clickhouse_client()
        assert "secret_password" not in exc_info.value.message
        reset_clickhouse_client()
