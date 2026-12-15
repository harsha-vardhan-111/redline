"""Optional live client checks in CI. The installed Redline tools need neither dependency."""
import asyncio
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


async def check_mcp():
    script = ROOT / "skills/redline/scripts/mcp_server.py"
    server = StdioServerParameters(command=sys.executable, args=["-I", str(script)])
    async with stdio_client(server) as streams:
        async with ClientSession(*streams) as session:
            await session.initialize()
            listing = await session.list_tools()
            assert "redline_compare" in {t.name for t in listing.tools}
            result = await session.call_tool("redline_compare", arguments={
                "approved": "Price $29.", "draft": "Price $39."})
            assert not result.isError
            assert json.loads(result.content[0].text)["code"] == 1


def check_precommit():
    with tempfile.TemporaryDirectory() as folder:
        cwd = Path(folder)
        subprocess.run(["git", "init", "-q"], cwd=cwd, check=True)
        page = cwd / "pricing.md"
        page.write_text("Price $29.")
        (cwd / "pricing.md.redline.json").write_text(
            '{"terms":[{"name":"Price","kind":"money","value":"$29"}]}')
        subprocess.run(["git", "add", "."], cwd=cwd, check=True)
        args = ["pre-commit", "try-repo", str(ROOT), "redline", "--all-files"]
        subprocess.run(args, cwd=cwd, check=True)
        page.write_text("Price $39.")
        subprocess.run(["git", "add", "."], cwd=cwd, check=True)
        result = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
        assert result.returncode == 1 and "changed" in result.stdout, result


if __name__ == "__main__":
    asyncio.run(check_mcp())
    check_precommit()
