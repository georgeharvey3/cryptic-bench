import ast
import unittest
from pathlib import Path

import cryptic_bench


class CopyTest(unittest.TestCase):
    def test_cli_prose_stays_in_copy_file(self) -> None:
        package = Path(cryptic_bench.__file__).parent
        outputs = {"print", "input", "error", "add_argument", "ArgumentParser", "exit"}
        for path in package.rglob("*.py"):
            if path == package / "copy.py":
                continue
            for call in ast.walk(ast.parse(path.read_text())):
                if not isinstance(call, ast.Call):
                    continue
                if ast.unparse(call.func).split(".")[-1] not in outputs:
                    continue
                for node in ast.walk(call):
                    if isinstance(node, ast.Constant) and isinstance(node.value, str):
                        self.assertNotRegex(
                            node.value,
                            r"[A-Za-z]+\s+[A-Za-z]+",
                            f"{path}:{node.lineno}",
                        )
