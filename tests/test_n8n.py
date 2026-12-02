"""The exported n8n workflow is valid JSON, wired end to end, and runs a command the CLI accepts.

The Code node's JavaScript is run here with Node (if installed) against the real answers.json.
"""

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from insights import __main__ as cli

WORKFLOW = Path(__file__).resolve().parent.parent / "n8n" / "daily-follow-up.json"


class Workflow(unittest.TestCase):
    def setUp(self):
        self.flow = json.loads(WORKFLOW.read_text())
        self.nodes = {n["name"]: n for n in self.flow["nodes"]}

    def test_every_connection_points_to_a_real_node(self):
        for source, outputs in self.flow["connections"].items():
            self.assertIn(source, self.nodes)
            for branch in outputs["main"]:
                for link in branch:
                    self.assertIn(link["node"], self.nodes)

    def test_command_uses_flags_the_cli_knows(self):
        command = self.nodes["Run the pipeline"]["parameters"]["command"]
        self.assertIn("python3 -m insights --live --claude", command)

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_code_node_reads_the_real_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            answers, _, _ = cli.run(out=tmp)
            stdout = (Path(tmp) / "answers.json").read_text()
        code = self.nodes["Pick the leads nobody answered"]["parameters"]["jsCode"]
        script = (
            "const $input = { first: () => ({ json: { stdout: require('fs').readFileSync(0, 'utf8') } }) };\n"
            f"const out = (() => {{ {code} }})();\nconsole.log(JSON.stringify(out));"
        )
        result = subprocess.run(["node", "-e", script], input=stdout, capture_output=True, text=True, check=True)
        item = json.loads(result.stdout)[0]["json"]
        expected = next(a for a in answers if a["id"] == "leads_to_follow_up")
        self.assertEqual(item["count"], len(expected["rows"]))
        self.assertGreater(item["count"], 0)


if __name__ == "__main__":
    unittest.main()
