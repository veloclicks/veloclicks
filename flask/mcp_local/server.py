"""Serve the stored training read contract through a local-only MCP SDK adapter."""

from functools import partial
import logging
import os
from time import perf_counter
from uuid import uuid4

import anyio
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.exc import SQLAlchemyError

from shared_activities.training_reads import ReadError, TrainingReads
from .tools import register_tools, tool_result
from .auth import LocalAuth, account_id

logger = logging.getLogger(__name__)
def create_app(engine, key: str, *, calls_per_minute=60, concurrent_calls=2):
    """Construct a stateless JSON adapter with an injected fixture database engine."""
    if len(key.encode()) < 32 or not 1 <= calls_per_minute <= 600 or not 1 <= concurrent_calls <= 10:
        raise ValueError("invalid_local_mcp_configuration")
    security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=["localhost:*", "127.0.0.1:*", "localhost", "127.0.0.1"],
        allowed_origins=["http://localhost:*", "http://127.0.0.1:*"],
    )
    server = FastMCP("Veloclicks local training reads", stateless_http=True, json_response=True,
                     transport_security=security)

    def execute(tool, args, kwargs):
        """Open and close one read transaction and emit a sanitized tool event."""
        started, request_id, status = perf_counter(), uuid4().hex, "ok"
        try:
            with engine.connect() as connection:
                reads = TrainingReads(connection, account_id.get(), key)
                result = getattr(reads, tool)(*args, **kwargs)
            return tool_result(result)
        except ReadError as error:
            status = str(error)
            raise ToolError(status) from None
        except (SQLAlchemyError, ValueError, TypeError, OverflowError):
            status = "training_store_unavailable"
            raise ToolError(status) from None
        finally:
            logger.info("mcp_tool request_id=%s tool=%s status=%s latency_ms=%.1f",
                        request_id, tool, status, (perf_counter() - started) * 1000)

    async def read(tool, *args, **kwargs):
        """Run synchronous SQL off the ASGI loop with the verified account context."""
        return await anyio.to_thread.run_sync(partial(execute, tool, args, kwargs))

    register_tools(server, read)
    return LocalAuth(server.streamable_http_app(), key, calls_per_minute, concurrent_calls, security)


def from_environment():
    """Create the local Docker adapter using the Compose fixture database only."""
    # SDK diagnostics may include request fragments. Emit only adapter-owned events.
    logging.getLogger("mcp").propagate = False
    key = os.environ["LOCAL_MCP_TEST_KEY"]
    url = URL.create("postgresql+psycopg2", username=os.environ["POSTGRES_USER"],
                     password=os.environ["POSTGRES_PASSWORD"], host="db", database=os.environ["POSTGRES_DB"])
    engine = create_engine(url, pool_size=2, max_overflow=0, pool_timeout=2, pool_pre_ping=True,
                           connect_args={"connect_timeout": 3,
                                         "options": "-c default_transaction_read_only=on -c statement_timeout=2500"})
    return create_app(engine, key, calls_per_minute=int(os.getenv("LOCAL_MCP_CALLS_PER_MINUTE", "60")),
                      concurrent_calls=int(os.getenv("LOCAL_MCP_CONCURRENT_CALLS", "2")))
