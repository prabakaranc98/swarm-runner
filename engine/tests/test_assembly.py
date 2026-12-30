"""Use the actual grant, private workspace, assembly and publication handlers."""
import pytest

from swarm_lab.experiments.newsletter import Newsletter
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.assembly import MAX_BYTES
from swarm_lab.harness.capabilities import study_kit
from swarm_lab.harness.workspace import SwarmSpace


@pytest.mark.asyncio
async def test_private_composition_is_atomic_and_separate_from_publication(tmp_path):
    space = SwarmSpace(tmp_path, ["maker", "peer"])
    kit = study_kit(Newsletter(), enable_wait=False)
    assert "assemble_private" not in kit.default_permissions()
    user = AgentHarness("maker", space, kit=kit,
                        permissions=frozenset({"fs_read","fs_write","assemble_private","publish"}))
    async def call(tool, **args):
        return await user.run_tool(round_index=2, tool=tool, args=args, live_search=True)

    try:
        parts = ["parts/section", "parts/data"]
        versions = []
        for path, value in zip(parts, ["Σ", "測定"*7000]):
            row = await call("fs_write", scope="private", path=path, content=value)
            versions.append(row["result"]["wrote"]["write_id"])
        dest = "forecast.tsv"
        assert not (await call("assemble_private", scope="shared", path=dest, parts=parts))["ok"]
        result = await call("assemble_private", path=dest, parts=parts, separator="\n")
        assert result["ok"] and [p["write_id"] for p in result["result"]["parts"]] == versions
        assert not space.shared.last_write(dest)
        draft = space.agent("maker").read_version(dest)
        assert draft[0] == "Σ\n"+"測定"*7000
        space.agent("maker").resolve(parts[1]).write_text("uncredited")
        for bad in (parts, [parts[0], dest], ["agent.sqlite", parts[0]], ["../peer/x", parts[0]]):
            assert not (await call("assemble_private", path=dest, parts=bad))["ok"]
        await call("fs_write", scope="private", path=parts[1], content="x"*MAX_BYTES)
        assert not (await call("assemble_private", path=dest, parts=parts))["ok"]
        assert draft == space.agent("maker").read_version(dest)
        space.write_shared("peer", dest, "other", round_index=2)
        assert not (await call("publish", path=dest))["ok"]
        await call("fs_read", scope="shared", path=dest)
        receipt = await call("publish", path=dest)
        assert receipt["result"]["wrote"]["source_write_id"] == draft[1]["write_id"]
        assert space.shared.read_version(dest)[0] == draft[0]
        result = await call("fs_read", scope="shared", path=dest, limit=37)
        assert result["result"]["next_offset"] == 37
        assert not (await call("fs_read", scope="shared", path=dest, limit=0))["ok"]
        space.agent("maker").resolve(dest).write_text("external change")
        assert not (await call("assemble_private", path=dest, parts=[parts[0], parts[0]]))["ok"]
        assert space.agent("maker").resolve(dest).read_text() == "external change"
    finally:
        user.close()
