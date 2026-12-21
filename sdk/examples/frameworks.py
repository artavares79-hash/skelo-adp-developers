"""Run real tool wrappers locally without model credentials or network calls."""
import argparse
import asyncio
import json
from skelo_adp.quickstart import self_test


def check_adp() -> str:
    """Check synthetic ADP receipts offline without creating or authorizing a deal."""
    return json.dumps(self_test())


def langchain():
    from langchain_core.tools import tool
    return tool(check_adp).invoke({})


async def openai_agents():
    from agents import function_tool
    from agents.tool_context import ToolContext
    wrapped = function_tool(check_adp)
    ctx = ToolContext(context=None, tool_name=wrapped.name, tool_call_id="offline", tool_arguments="{}")
    return await wrapped.on_invoke_tool(ctx, "{}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("framework", choices=["langchain","openai"])
    name = parser.parse_args().framework
    result = json.loads(langchain() if name == "langchain" else asyncio.run(openai_agents()))
    if result["decisions"] != ["ALLOWED","DENIED"] or result["hostedDeal"] is not False:
        raise RuntimeError("Unexpected result")
    print(result)
