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
        if node.id.startswith("_CHAR_") and node.id != "_CHAR_UNKNOWN":
            return ast.copy_location(ast.Constant(value=node.id[6:].lower()), node)
        if node.id.startswith("_ACT_") and node.id != "_ACT_UNKNOWN":
            return ast.copy_location(ast.Constant(value=node.id[5:].lower()), node)
        if node.id == "action_code":
            return ast.copy_location(ast.Name(id="action", ctx=node.ctx), node)
        names = {"battle": "self", "typed_unit": self.unit_name}
        return ast.copy_location(ast.Name(id=names.get(node.id, node.id), ctx=node.ctx), node)

    def visit_Compare(self, node):
        if (isinstance(node.left, ast.Attribute) and node.left.attr in {"_character_code", "character_code"}
                and len(node.comparators) == 1 and isinstance(node.comparators[0], ast.Tuple)):
            node.comparators[0] = ast.Set(elts=node.comparators[0].elts)
        return self.generic_visit(node)

    def visit_Expr(self, node):
        call = node.value
        if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                and call.func.id == "_increment_battle_turn"):
            replacement = ast.AugAssign(
                target=ast.Attribute(value=ast.Name(id="battle", ctx=ast.Load()),
                                     attr="turn_counter", ctx=ast.Store()),
                op=ast.Add(), value=ast.Constant(value=1))
            return self.generic_visit(replacement)
        if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                and call.func.id == "_shift_progress_ratio"):
            unit, numerator, denominator = call.args
            subtract = isinstance(numerator, ast.UnaryOp) and isinstance(numerator.op, ast.USub)
            if subtract:
                numerator = numerator.operand
            value = (numerator if isinstance(denominator, ast.Constant) and denominator.value == 1
                     else ast.Call(func=ast.Name(id="Fraction", ctx=ast.Load()),
                                   args=[numerator, denominator], keywords=[]))
            replacement = ast.AugAssign(
                target=ast.Attribute(value=unit, attr="action_progress", ctx=ast.Store()),
                op=ast.Sub() if subtract else ast.Add(), value=value)
            return self.generic_visit(replacement)
        return self.generic_visit(node)

    def visit_IfExp(self, node):
        if (isinstance(node.body, ast.Call) and isinstance(node.body.func, ast.Name)
                and node.body.func.id == "_emit_compact_action"):
            return self.visit(node.orelse)
        if (isinstance(node.body, ast.Call) and isinstance(node.body.func, ast.Name)
                and node.body.func.id == "_emit_compact_damage"):
            return self.visit(node.orelse)
        if (isinstance(node.body, ast.Call) and isinstance(node.body.func, ast.Name)
                and node.body.func.id == "_resolve_hit_native"):
            return self.generic_visit(ast.IfExp(
                test=ast.BoolOp(op=ast.And(), values=[
                    ast.Attribute(value=ast.Name(id="battle", ctx=ast.Load()),
                                  attr="_fast_state", ctx=ast.Load()),
                    ast.Name(id="_resolve_hit_fast", ctx=ast.Load())]),
                body=ast.Call(func=ast.Name(id="_resolve_hit_fast", ctx=ast.Load()),
                              args=node.body.args, keywords=node.body.keywords),
                orelse=node.orelse))
        if (isinstance(node.test, ast.Call) and isinstance(node.test.func, ast.Name)
                and node.test.func.id == "_standard_battle"):
            # The native branch dispatches directly to the same base handler.
            self.assert_native_dispatch(node.body)
            return self.visit(node.orelse)
        return self.generic_visit(node)

    @staticmethod
    def assert_native_dispatch(node):
        assert isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        assert node.func.id.endswith("_fast")

    def visit_Attribute(self, node):
        if (node.attr == "character_code" and isinstance(node.value, ast.Attribute)
                and node.value.attr == "_core" and isinstance(node.value.value, ast.Name)
                and node.value.value.id == "typed_unit"):
            node = ast.copy_location(ast.Attribute(value=node.value.value, attr="character", ctx=node.ctx), node)
        if (isinstance(node.value, ast.Name) and node.value.id == "typed_unit"
                and node.attr == "_character_code"):
            node = ast.copy_location(ast.Attribute(value=node.value, attr="character", ctx=node.ctx), node)
        cached = {
            "base_hp": ("stats", "hp"), "base_attack": ("stats", "attack"),
            "base_speed": ("stats", "speed"),
            "physical_defense": ("stats", "physical_defense"),
            "magical_defense": ("stats", "magical_defense"),
            "base_critical_chance": ("stats", "critical_chance"),
            "unit_id": ("unit_id",), "side": ("side",), "character": ("character",),
        }
        if (isinstance(node.value, ast.Name) and node.value.id == "typed_unit"
                and node.attr in cached):
            value = ast.Attribute(value=node.value, attr="spec", ctx=ast.Load())
            for attr in cached[node.attr]:
                value = ast.Attribute(value=value, attr=attr, ctx=ast.Load())
            return self.visit(value)
        if isinstance(node.value, ast.Name) and node.value.id in {"engine", "rune_module", "enemy_module"}:
            return ast.copy_location(ast.Name(id=node.attr, ctx=node.ctx), node)
        return self.generic_visit(node)

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name) and node.func.id == "_dispatch_attack":
            node.keywords = [kw for kw in node.keywords
                             if not (kw.arg == "caused_by" and isinstance(kw.value, ast.Constant)
                                     and kw.value.value is None)]
        if isinstance(node.func, ast.Name) and node.func.id == "_dispatch_extra__fixed_hp_damage":
            node.keywords = [kw for kw in node.keywords
                             if not (kw.arg == "amount_extra" and isinstance(kw.value, ast.Constant)
                                     and kw.value.value is None)
                             and not (kw.arg == "distributed" and isinstance(kw.value, ast.Constant)
                                      and kw.value.value is False)]
        if isinstance(node.func, ast.Name):
            args = [ast.unparse(arg) for arg in node.args]
            expressions = {
                "_siphon_sources_native": lambda: (
                    '[uid for uid in battle.formation["ally"] '
                    'if battle.units[uid].spec.character == "logan" '
                    'and "logan.blood_pact" not in battle.units[uid].spec.disabled_mechanics]'),
                "_siphon_percent_native": lambda: (
                    f'sum({args[0]}["empowered_siphon"] if uid in {args[1]}.blood_pact_boosts '
                    f'else {args[0]}["siphon"] for uid in {args[2]})'),
                "_sum_source_percent": lambda: f'sum(source["percent"] for source in {args[0]})',
                "_sum_source_damage": lambda: f'sum(value for _, value in {args[0]})',
                "_any_ricochet": lambda: f'any(target.marks.get("ricochet", 0) > 0 for target in {args[0]})',
                "_any_opposing": lambda: (
                    f'any(_map_at({args[0]}.units, uid).spec.side != {args[2]} for uid in {args[1]})'),
            }
            if node.func.id in expressions:
                return self.visit(ast.parse(expressions[node.func.id](), mode="eval").body)
        if isinstance(node.func, ast.Name) and node.func.id == "_find_action_event":
            log, start, actor, suffix = map(ast.unparse, node.args)
            suffix_test = "" if suffix == "None" else f' and e["mechanic_id"].endswith({suffix})'
            expression = (f'next((e["event_id"] for e in {log}[{start}:] '
                          f'if e["event_type"] == "action.resolved" '
                          f'and e["actor_id"] == {actor}{suffix_test}), None)')
            return self.visit(ast.parse(expression, mode="eval").body)
        if isinstance(node.func, ast.Name) and node.func.id == "_has_basic_damage":
            log, start, actor = map(ast.unparse, node.args)
            expression = (f'any(e["event_type"] == "health.damage" and e["actor_id"] == {actor} '
                          f'and e["mechanic_id"].endswith(".basic_attack") '
                          f'and e["amount"]["applied"] + e["amount"].get("shield_absorbed", 0) > 0 '
                          f'for e in {log}[{start}:])')
            return self.visit(ast.parse(expression, mode="eval").body)
        if (isinstance(node.func, ast.Name) and node.func.id == "_shadow_bonus_native"
                and len(node.args) == 1 and isinstance(node.args[0], ast.Name)
                and node.args[0].id == "battle"):
            # The native helper counts living shadow sources without a generator.
            return ast.parse(
                'CHARACTER_TUNING["shade"]["proc_boost"] * sum('
                'source.alive for source in self._shadow_cast_sources)',
                mode="eval").body
        if isinstance(node.func, ast.Name) and node.func.id == "_damage_amount":
            return self.generic_visit(ast.Dict(
                keys=[ast.Constant(value="applied"), ast.Constant(value="shield_absorbed")],
                values=node.args))
        if (isinstance(node.func, ast.Name) and node.func.id in {"_map_at", "_map_get"}
                and len(node.args) == 2):
            mapping, key = node.args
            replacement = (ast.Subscript(value=mapping, slice=key, ctx=ast.Load())
                           if node.func.id == "_map_at" else
                           ast.Call(func=ast.Attribute(value=mapping, attr="get", ctx=ast.Load()),
                                    args=[key], keywords=[]))
            return self.generic_visit(replacement)
        if (isinstance(node.func, ast.Name) and node.func.id == "NativeEffectVector"
                and len(node.args) == 1 and isinstance(node.args[0], ast.GeneratorExp)):
            expr = node.args[0]
            return self.generic_visit(ast.ListComp(elt=expr.elt, generators=expr.generators))
        fields = {
            "_slow_record": ("source_id", "mechanic_id", "percent", "remaining_turns"),
            "_bleed_record": ("source_id", "instance_id"),
            "_pact_record": ("remaining_turns", "applied_turn", "instance_id"),
            "_glow_record": ("stacks", "remaining_turns", "instance_id"),
            "_amplification_record": ("source_id", "percent", "instance_id"),
        }
        if isinstance(node.func, ast.Name) and node.func.id in fields:
            keys = fields[node.func.id]
            assert len(keys) == len(node.args)
            return self.generic_visit(ast.Dict(
                keys=[ast.Constant(value=key) for key in keys], values=node.args))
        if (isinstance(node.func, ast.Name) and node.func.id in {"_randint", "_choice"}
                and node.args):
            replacement = ast.Call(
                func=ast.Attribute(value=node.args[0], attr=node.func.id.removeprefix("_"),
                                   ctx=ast.Load()),
                args=node.args[1:], keywords=node.keywords)
            return self.generic_visit(replacement)
        if isinstance(node.func, ast.Name) and node.func.id == "_roll_percent":
            return self.generic_visit(ast.Call(
                func=ast.Name(id="roll_percent", ctx=ast.Load()),
                args=node.args, keywords=node.keywords))
        if (isinstance(node.func, ast.Name) and node.func.id.startswith("_dispatch_extra_")
                and node.args):
            replacement = ast.Call(
                func=ast.Attribute(value=node.args[0],
                                   attr=node.func.id.removeprefix("_dispatch_extra_"),
                                   ctx=ast.Load()),
                args=node.args[1:], keywords=node.keywords)
            return self.generic_visit(replacement)
        dispatch = {
            "_dispatch_attack": "_attack", "_dispatch_basic": "_basic",
            "_dispatch_change_energy": "_change_energy", "_dispatch_change_sp": "_change_sp",
            "_dispatch_living_ids": "_living_ids", "_dispatch_start_turn": "start_turn",
            "_dispatch_end_turn": "end_turn", "_dispatch_act": "act",
            "_dispatch_ultimate": "_ultimate",
        }
        if (isinstance(node.func, ast.Name) and node.func.id in dispatch and node.args):
            replacement = ast.Call(
                func=ast.Attribute(value=node.args[0], attr=dispatch[node.func.id], ctx=ast.Load()),
                args=node.args[1:], keywords=node.keywords)
            return self.generic_visit(replacement)
        if (isinstance(node.func, ast.Name) and node.func.id in {"_emit_native", "_omit_native"}
                and node.args):
            method = "_emit" if node.func.id == "_emit_native" else "_omit_event"
            replacement = ast.Call(
                func=ast.Attribute(value=node.args[0], attr=method, ctx=ast.Load()),
                args=node.args[1:], keywords=node.keywords)
            return self.generic_visit(replacement)
        if (isinstance(node.func, ast.Name) and node.func.id == "_new_effect"
                and node.args and isinstance(node.args[0], ast.Constant)):
            replacement = ast.Call(
                func=ast.Attribute(value=ast.Name(id="engine", ctx=ast.Load()),
                                   attr=node.args[0].value, ctx=ast.Load()),
                args=node.args[1:], keywords=node.keywords)
            return self.generic_visit(replacement)
        if (isinstance(node.func, ast.Attribute) and node.func.attr in {"_get_hp", "_get_energy"}
                and not node.args and not node.keywords):
            field = "current_hp" if node.func.attr == "_get_hp" else "energy"
            return self.generic_visit(ast.copy_location(
                ast.Attribute(value=node.func.value, attr=field, ctx=ast.Load()), node))
        if (isinstance(node.func, ast.Name) and node.func.id == "_absorb_shields_fast"
                and len(node.args) == 4):
            # The typed path calls the same shield handler directly.
            replacement = ast.Call(
                func=ast.Attribute(value=node.args[0], attr="_absorb_shields", ctx=ast.Load()),
                args=node.args[1:], keywords=node.keywords)
            return self.generic_visit(replacement)
        if (isinstance(node.func, ast.Name) and node.func.id == "super"
                and len(node.args) == 2 and isinstance(node.args[0], ast.Attribute)
                and node.args[0].attr in {"RuneCombatMixin", "Phase1Battle"}):
            return ast.copy_location(ast.Call(func=ast.Name(id="super", ctx=ast.Load()),
                                              args=[], keywords=[]), node)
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
            if method.name in ("_emit", "state"):
                # Serialization has separate full-schema parity tests.
                continue
            guard_index = int(ast.get_docstring(method, clean=False) is not None)
            if len(method.body) <= guard_index:
                continue
            guard = method.body[guard_index]
            if not isinstance(guard, ast.If) or len(guard.body) != 1:
                continue
            ret = guard.body[0]
            if not (isinstance(ret, ast.Return) and isinstance(ret.value, ast.Call)
                    and isinstance(ret.value.func, ast.Attribute)
                    and isinstance(ret.value.func.value, ast.Name)
                    and ret.value.func.value.id == "_cy_state"):
                continue
            name = ret.value.func.attr
            pattern = (r"^(?:def|cpdef object) " + re.escape(name) + r"\([^\n]*\):\n"
                       r"(?:    cdef int action_code\n)?"
                       r"(?:    cdef long long [^\n]*\n)?"
                       r"    cdef FastUnitState typed_unit\n"
                       r"(?:    if not isinstance\(\w+, FastUnitState\):\n"
                       r"        raise TypeError\([^\n]*\)\n)?"
                       r"    typed_unit = <FastUnitState>[^\n]+\n"
                       r"(.*?)(?=^def |^cdef |^cpdef |\Z)")
            match = re.search(pattern, native, re.M | re.S)
            with self.subTest(method=method.name):
                self.assertIsNotNone(match, name)
                body = ast.parse(textwrap.dedent(match.group(1)).replace("<FastUnitState>target", "target")).body
                if name == "act_fast":
                    self.assertIsInstance(body[0], ast.Assign)
                    self.assertEqual(body[0].targets[0].id, "action_code")
                    body = body[1:]
                    # Expand the typed dispatcher before comparing its logic.
                    dispatch = body.pop()
                    self.assertEqual(dispatch.value.func.id, "_act_code_native")
                    match_dispatch = re.search(
                        r"^cdef void _act_code_native\([^\n]*\) except \*:\n(.*?)(?=^cpdef object act_fast)",
                        native, re.M | re.S)
                    self.assertIsNotNone(match_dispatch)
                    body.extend(ast.parse(textwrap.dedent(match_dispatch.group(1))).body)
                if name == "start_turn_fast":
                    # Compact stun handling is covered by native parity tests.
                    index = next(i for i, stmt in enumerate(body)
                                 if isinstance(stmt, ast.If)
                                 and "_status.stunned_turns" in ast.unparse(stmt.test))
                    self.assertTrue(any(isinstance(node, ast.Call)
                                        and isinstance(node.func, ast.Name)
                                        and node.func.id == "_omit_native"
                                        for node in ast.walk(body[index])))
                    body.pop(index)
                if name == "change_energy_fast":
                    # The bounded integer path has separate behavior tests.
                    fast_path = body[0]
                    self.assertIsInstance(fast_path, ast.If)
                    self.assertIsInstance(fast_path.body[-1], ast.Return)
                    body = body[1:]
                if name == "resolve_reflect_fast":
                    fast_path = body[0]
                    self.assertIsInstance(fast_path, ast.If)
                    self.assertEqual(fast_path.test.func.id, "_resolve_native_reflect")
                    body = body[1:]
                if name == "selected_targets_fast":
                    self.assertIsInstance(body[0], ast.Assign)
                    self.assertEqual(body[0].targets[0].id, "native_alive")
                    self.assertIsInstance(body[1], ast.If)
                    body = body[2:]
                if name == "apply_echo_fast":
                    # The compact-record path has separate parity coverage.
                    index = next(i for i, stmt in enumerate(body)
                                 if isinstance(stmt, ast.Assign)
                                 and isinstance(stmt.targets[0], ast.Name)
                                 and stmt.targets[0].id == "native_side")
                    self.assertIsInstance(body[index + 2], ast.If)
                    body = body[:index] + body[index + 3:]
                unit_name = {"resolve_taunt": "actor", "apply_echo": "source",
                             "_critical_multiplier": "source", "_critical_damage": "source",
                             "_soul_basic_targets": "soul",
                             "start_turn": "unit", "end_turn": "unit", "act": "actor",
                             "available_actions": "actor"}.get(
                    method.name, "target" if len(method.args.args) > 1
                    and method.args.args[1].arg == "target_id"
                    else method.args.args[1].arg if len(method.args.args) > 1 else "unit")
                restored = RestoreReferenceNames(unit_name).visit(ast.Module(body=body, type_ignores=[]))
                expected = ast.Module(body=method.body[:guard_index] + method.body[guard_index + 1:],
                                      type_ignores=[])
                self.assertEqual(ast.dump(restored), ast.dump(expected))
            checked += 1
        self.assertGreater(checked, 25)

    def test_typed_rune_bodies_match_reference(self):
        reference = ast.parse((ROOT / "rune_combat.py").read_text())
        mixin = next(n for n in reference.body
                     if isinstance(n, ast.ClassDef) and n.name == "RuneCombatMixin")
        native = (ROOT / "twotone_cy_state.pyx").read_text()
        checked = 0
        for method in mixin.body:
            if not isinstance(method, ast.FunctionDef) or not method.body:
                continue
            index = int(ast.get_docstring(method, clean=False) is not None)
            guard = method.body[index]
            if not (isinstance(guard, ast.If) and len(guard.body) == 1):
                continue
            ret = guard.body[0]
            if not (isinstance(ret, ast.Return) and isinstance(ret.value, ast.Call)
                    and isinstance(ret.value.func, ast.Attribute)
                    and isinstance(ret.value.func.value, ast.Name)
                    and ret.value.func.value.id == "_cy_state"):
                continue
            name = ret.value.func.attr
            pattern = (r"^(?:def|cpdef object) " + re.escape(name) + r"\([^\n]*\):\n"
                       r"    cdef FastUnitState typed_unit\n"
                       r"    typed_unit = <FastUnitState>[^\n]+\n"
                       r"(.*?)(?=^def |^cdef |^cpdef |\Z)")
            match = re.search(pattern, native, re.M | re.S)
            with self.subTest(method=method.name):
                self.assertIsNotNone(match, name)
                body = ast.parse(textwrap.dedent(match.group(1))).body
                if name == "rune_act_fast":
                    # Standard battles directly call the core's typed dispatcher.
                    dispatch = body[1]
                    self.assertIsInstance(dispatch, ast.If)
                    self.assertEqual(dispatch.body[0].value.func.id, "act_fast")
                    body[1:2] = dispatch.orelse
                    post_call = body.pop()
                    self.assertEqual(post_call.value.func.id, "_rune_after_action")
                    post = re.search(
                        r"^cdef object _rune_after_action\([^\n]*\):\n    cdef FastUnitState typed_unit\n(.*?)(?=^cpdef object rune_act_fast)",
                        native, re.M | re.S)
                    self.assertIsNotNone(post)
                    body.extend(ast.parse(textwrap.dedent(post.group(1))).body)
                unit_name = {"start_turn": "unit", "end_turn": "unit", "act": "actor"}.get(
                    method.name, method.args.args[1].arg if len(method.args.args) > 1 else "unit")
                restored = RestoreReferenceNames(unit_name).visit(ast.Module(body=body, type_ignores=[]))
                expected = ast.Module(body=method.body[:index] + method.body[index + 1:],
                                      type_ignores=[])
                self.assertEqual(ast.dump(restored), ast.dump(expected))
            checked += 1
        self.assertGreaterEqual(checked, 20)

    def test_typed_enemy_bodies_match_reference(self):
        reference = ast.parse((ROOT / "enemy_controller.py").read_text())
        battle = next(n for n in reference.body
                      if isinstance(n, ast.ClassDef) and n.name == "Phase1Battle")
        native = (ROOT / "twotone_cy_state.pyx").read_text()
        checked = 0
        for method in battle.body:
            if not isinstance(method, ast.FunctionDef) or not method.body:
                continue
            index = int(ast.get_docstring(method, clean=False) is not None)
            guard = method.body[index]
            if not (isinstance(guard, ast.If) and len(guard.body) == 1):
                continue
            ret = guard.body[0]
            if not (isinstance(ret, ast.Return) and isinstance(ret.value, ast.Call)
                    and isinstance(ret.value.func, ast.Attribute)
                    and isinstance(ret.value.func.value, ast.Name)
                    and ret.value.func.value.id == "_cy_state"):
                continue
            name = ret.value.func.attr
            pattern = (r"^(?:def|cpdef object) " + re.escape(name) + r"\([^\n]*\):\n"
                       r"    cdef FastUnitState typed_unit\n"
                       r"    typed_unit = <FastUnitState>[^\n]+\n"
                       r"(.*?)(?=^def |^cdef |^cpdef |\Z)")
            match = re.search(pattern, native, re.M | re.S)
            with self.subTest(method=method.name):
                self.assertIsNotNone(match, name)
                body = ast.parse(textwrap.dedent(match.group(1))).body
                if name == "enemy_attack_fast":
                    dispatch = body.pop()
                    self.assertEqual(dispatch.value.func.id, "_enemy_attack_reactions")
                    reactions = re.search(
                        r"^cdef object _enemy_attack_reactions\([^\n]*\):\n(.*?)(?=^def enemy_attack_fast)",
                        native, re.M | re.S)
                    self.assertIsNotNone(reactions)
                    body.extend(ast.parse(textwrap.dedent(reactions.group(1))).body)
                restored = RestoreReferenceNames(method.args.args[1].arg).visit(
                    ast.Module(body=body, type_ignores=[]))
                expected = ast.Module(body=method.body[:index] + method.body[index + 1:],
                                      type_ignores=[])
                self.assertEqual(ast.dump(restored), ast.dump(expected))
            checked += 1
        self.assertGreaterEqual(checked, 7)


if __name__ == "__main__":
    unittest.main()
