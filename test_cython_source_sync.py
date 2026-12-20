"""Keep typed action handlers aligned with their Python reference bodies."""
import ast
from pathlib import Path
import re
import textwrap
import unittest

ROOT = Path(__file__).resolve().parent


class RestoreReferenceNames(ast.NodeTransformer):
    def __init__(self, unit_name):
        self.unit_name = unit_name

    def visit_Name(self, node):
        names = {"battle": "self", "typed_unit": self.unit_name}
        return ast.copy_location(ast.Name(id=names.get(node.id, node.id), ctx=node.ctx), node)

    def visit_Attribute(self, node):
        if isinstance(node.value, ast.Name) and node.value.id == "engine":
            return ast.copy_location(ast.Name(id=node.attr, ctx=node.ctx), node)
        return self.generic_visit(node)


class TypedSourceSyncTests(unittest.TestCase):
    def test_typed_action_bodies_match_reference(self):
        reference = ast.parse((ROOT / "two_tone.py").read_text())
        battle = next(n for n in reference.body
                      if isinstance(n, ast.ClassDef) and n.name == "_BattleCore")
        native = (ROOT / "twotone_cy_state.pyx").read_text()
        checked = 0
        for method in battle.body:
            if not isinstance(method, ast.FunctionDef) or not method.body:
                continue
            guard = method.body[0]
            if not isinstance(guard, ast.If) or len(guard.body) != 1:
                continue
            ret = guard.body[0]
            if not (isinstance(ret, ast.Return) and isinstance(ret.value, ast.Call)
                    and isinstance(ret.value.func, ast.Attribute)
                    and isinstance(ret.value.func.value, ast.Name)
                    and ret.value.func.value.id == "_cy_state"):
                continue
            name = ret.value.func.attr
            pattern = (r"^def " + re.escape(name) + r"\([^\n]*\):\n"
                       r"    cdef FastUnitState typed_unit\n"
                       r"    if not isinstance\(\w+, FastUnitState\):\n"
                       r"        raise TypeError\([^\n]*\)\n"
                       r"    typed_unit = <FastUnitState>\w+\n"
                       r"(.*?)(?=^def |^cdef |\Z)")
            match = re.search(pattern, native, re.M | re.S)
            with self.subTest(method=method.name):
                self.assertIsNotNone(match, name)
                body = ast.parse(textwrap.dedent(match.group(1))).body
                unit_name = method.args.args[1].arg
                restored = RestoreReferenceNames(unit_name).visit(ast.Module(body=body, type_ignores=[]))
                expected = ast.Module(body=method.body[1:], type_ignores=[])
                self.assertEqual(ast.dump(restored), ast.dump(expected))
            checked += 1
        self.assertGreater(checked, 25)


if __name__ == "__main__":
    unittest.main()
