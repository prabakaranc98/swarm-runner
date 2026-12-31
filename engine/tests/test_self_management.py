import sys
import pytest

from swarm_lab.experiments.discovery import Discovery
from swarm_lab.harness.agent_harness import AgentHarness
from swarm_lab.harness.capabilities import study_kit
from swarm_lab.harness.self_management import GUIDE
from swarm_lab.harness.workspace import SwarmSpace


def test_focus_reset_is_visible_alongside_other_tools(tmp_path):
    space = SwarmSpace(tmp_path, ["one"])
    tools = frozenset("fs_list fs_read fs_write memory_read memory_write context_focus plan_update "
                      "inbox_read handoff_ack work_list work_update claim python bash".split())
    agent = AgentHarness("one", space, kit=study_kit(Discovery(), enable_wait=False), permissions=tools)
    try:
        text = agent.with_environment([], actions=True)[0].content
        line = next(s for s in text.splitlines() if s.startswith("- Tool context_focus:"))
        assert '{"reset":true}' in line and "sources" in line and not line.endswith("…")
    finally:
        agent.close()


async def test_private_focus_is_reversible_and_durable(tmp_path):
    space = SwarmSpace(tmp_path, ["one", "two"])
    kit = study_kit(Discovery(), enable_wait=False)
    assert "context_focus" not in kit.default_permissions()
    assert 200 <= len(GUIDE.split()) <= 300
    def open_agent(name):
        return AgentHarness(name, space, kit=kit, permissions=frozenset({"bash","context_focus","memory_write"}))
    agent, peer = open_agent("one"), open_agent("two")
    async def invoke(name, **args):
        return await agent.run_tool(round_index=1,tool=name,args=args,live_search=False)
    try:
        assert GUIDE in agent.with_environment([],actions=True,runtime_guide=True)[0].content
        assert (await invoke("bash",command="pwd",scope="private"))["ok"]
        assert (await invoke("memory_write",key="decision",value="check the original"))["ok"]
        journal = agent.memory_file()
        assert (await invoke("context_focus",summary="new lead",recent=0))["ok"]
        assert agent.memory_notes(["old"]) == ["Private summary: new lead"]
        assert agent.memory_file() == journal
        assert "new lead" not in str(peer.memory_notes([]))
        agent.close()
        agent = open_agent("one")
        assert agent.memory_notes([]) == ["Private summary: new lead"]
        assert not (await invoke("context_focus",recent=-1,summary="x"))["ok"]
        assert not (await invoke("context_focus",scope="shared",reset=True))["ok"]
        assert (await invoke("context_focus",reset=True))["ok"]
        assert "check the original" in str(agent.memory_notes([]))
    finally:
        agent.close()
        peer.close()


@pytest.mark.skipif(sys.platform != "darwin", reason="macOS private execution")
async def test_live_private_environment(tmp_path):
    space = SwarmSpace(tmp_path, ["one", "two"])
    agent = AgentHarness("one", space, kit=study_kit(Discovery(), enable_wait=False),
                         permissions=frozenset({"bash","fs_write","python"}))
    async def invoke(name, **args):
        return await agent.run_tool(round_index=1, tool=name, args=args, live_search=True)
    try:
        body = "import os\nprint(6 * 7, 'OPENAI_API_KEY' in os.environ)\n"
        assert (await invoke("fs_write",scope="private",path="example.py",content=body))["ok"]
        assert not space.agent("two").resolve("example.py").exists()
        for tool, args, expected in [("bash", {"command":"cat example.py"},body),
                                     ("python", {"path":"example.py"},"42 False\n")]:
            outcome = await invoke(tool,scope="private",**args)
            assert outcome["ok"], outcome
            assert outcome["result"]["exit_code"] == 0, outcome
            assert outcome["result"]["stdout"] == expected
            assert not (await invoke(tool,scope="shared",**args))["ok"]
    finally:
        agent.close()
