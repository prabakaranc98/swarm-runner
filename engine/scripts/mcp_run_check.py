"""Exercise the optional MCP bridge with one host-selected run and read-only metrics."""
import asyncio
import json
import sqlite3
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP

ENGINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE))


def serve(run):
    service = FastMCP("local-study")

    @service.tool()
    def study_metrics() -> dict:
        """Read public counters from one authorized local study. No file names or prompts."""
        uri = (ENGINE / "data/runs.sqlite").as_uri() + "?mode=ro"
        db = sqlite3.connect(uri, uri=True)
        try:
            row = db.execute("SELECT status,metrics_json FROM runs WHERE id=?", (run,)).fetchone()
            if not row or not row[1]:
                raise ValueError("Choose a finalized local study")
            metrics = json.loads(row[1])
            return {"status": row[0], "messages": metrics["message_volume"], "tokens": metrics["tokens"]}
        finally:
            db.close()

    service.run(transport="stdio")


async def check(run):
    from swarm_lab.harness.kit import ToolKit
    from swarm_lab.harness.mcp_tools import bind_read_only_tool

    params = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).resolve()), "--serve", run])
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            hello = await session.initialize()
            inventory = await session.list_tools()
            assert [item.name for item in inventory.tools] == ["study_metrics"]
            kit = ToolKit()
            spec = bind_read_only_tool(session, server="local", tool="study_metrics",
                                       description="Read public metrics for the host-selected run")
            kit.register(spec)
            denied = await kit.run_async(spec.name, agent_id="a001", args={}, permissions=kit.default_permissions())
            allowed = await kit.run_async(spec.name, agent_id="a000", args={}, permissions=frozenset([spec.name]))
            assert not denied["ok"] and allowed["ok"], (denied, allowed)
            print(json.dumps({"protocol": hello.protocolVersion, "tool": spec.name,
                              "default_denied": True, "result": json.loads(allowed["result"]["content"])}))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--serve":
        serve(sys.argv[2])
    elif len(sys.argv) == 2:
        asyncio.run(check(sys.argv[1]))
    else:
        raise SystemExit("Supply one finalized run ID.")
