"""Testes da régua de acoplamento, com pacotes sintéticos montados à mão."""
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "metrics" / "coupling.py"
SVG = "{http://www.w3.org/2000/svg}"


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.out = self.tmp / "results"

    def package(self, files, root="helpdesk"):
        base = self.tmp / "checkout" / root
        base.mkdir(parents=True, exist_ok=True)
        for name, source in {"__init__.py": "", **files}.items():
            path = base / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf-8")
        return base

    def run_script(self, path, *extra, name="m"):
        return subprocess.run(
            [sys.executable, str(SCRIPT), str(path), name, "--out-dir", str(self.out), *extra],
            capture_output=True, text=True, encoding="utf-8",
        )

    def measure(self, files, root="helpdesk"):
        result = self.run_script(self.package(files, root))
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = (self.out / "m.csv").read_text(encoding="utf-8").splitlines()
        self.assertEqual(lines[0], "component,ca,ce,i,a,d")
        return {line.split(",")[0]: line.split(",")[1:] for line in lines[1:]}

    def ce_of_user(self, source, root="helpdesk"):
        """Ce e Ca dos alvos quando só `user.py` tem o código dado."""
        rows = self.measure({
            "user.py": source,
            "config.py": "",
            "schemas.py": "",
            "adapters/__init__.py": "",
            "adapters/gateway.py": "",
        }, root)
        return {name for name, row in rows.items() if name != "user" and row[0] == "1"}


class Components(Case):
    def test_every_py_is_a_component_named_by_dotted_path_except_init(self):
        rows = self.measure({"b.py": "", "a.py": "", "sub/__init__.py": "", "sub/deep/c.py": "",
                             "notes.txt": "x"})
        self.assertEqual(list(rows), ["a", "b", "sub.deep.c"])

    def test_isolated_component_has_zero_instability_and_abstractness(self):
        self.assertEqual(self.measure({"a.py": ""})["a"], ["0", "0", "0.00", "0.00", "1.00"])


class Dependencies(Case):
    def test_each_import_form_resolves_to_the_component(self):
        forms = {
            "from . import config": {"config"},
            "from . import config as c": {"config"},
            "from .schemas import X": {"schemas"},
            "from helpdesk import config": {"config"},
            "from helpdesk.schemas import X as Y": {"schemas"},
            "import helpdesk.config": {"config"},
            "import helpdesk.config as c": {"config"},
            "from helpdesk.adapters import gateway": {"adapters.gateway"},
            "from helpdesk.adapters.gateway import Z": {"adapters.gateway"},
            "from .adapters import gateway as g": {"adapters.gateway"},
            "from .adapters.gateway import Z": {"adapters.gateway"},
            "import helpdesk.adapters.gateway": {"adapters.gateway"},
            "def f():\n    from . import config": {"config"},
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    from . import config": {"config"},
            "from . import config, schemas": {"config", "schemas"},
        }
        for source, expected in forms.items():
            with self.subTest(source=source):
                self.assertEqual(self.ce_of_user(source), expected)

    def test_external_stdlib_and_package_imports_do_not_count(self):
        for source in ("import json", "from fastapi import FastAPI", "import config",
                       "from schemas import X", "import helpdesk", "from helpdesk import VERSION",
                       "from . import adapters", "from .adapters import Reexported",
                       "from ... import config"):
            with self.subTest(source=source):
                self.assertEqual(self.ce_of_user(source), set())

    def test_root_name_is_the_name_of_the_given_folder(self):
        self.assertEqual(self.ce_of_user("from loja import config", root="loja"), {"config"})
        self.assertEqual(self.ce_of_user("from helpdesk import config", root="loja"), set())

    def test_parent_relative_import_from_a_subpackage(self):
        rows = self.measure({
            "ports.py": "", "adapters/__init__.py": "", "adapters/base.py": "",
            "adapters/gateway.py": "from ..ports import Y\nfrom . import base\n",
        })
        self.assertEqual(rows["adapters.gateway"][1], "2")
        self.assertEqual(rows["ports"][0], "1")
        self.assertEqual(rows["adapters.base"][0], "1")

    def test_counts_distinct_components_and_ignores_self_import(self):
        rows = self.measure({
            "a.py": "from . import b\nfrom .b import X\nimport helpdesk.b\nfrom . import a\n",
            "b.py": "",
        })
        self.assertEqual(rows["a"][:2], ["0", "1"])
        self.assertEqual(rows["b"][:2], ["1", "0"])

    def test_imports_written_in_init_are_not_a_dependency(self):
        rows = self.measure({"__init__.py": "from . import a\n", "a.py": ""})
        self.assertEqual(rows["a"][:2], ["0", "0"])


class Abstractness(Case):
    def test_recognizes_protocol_and_abc_with_their_aliases(self):
        bases = [
            ("from typing import Protocol", "Protocol"),
            ("import typing", "typing.Protocol"),
            ("from typing import Protocol, TypeVar\nT = TypeVar('T')", "Protocol[T]"),
            ("from typing import Protocol as P", "P"),
            ("import typing as t", "t.Protocol"),
            ("from abc import ABC", "ABC"),
            ("import abc", "abc.ABC"),
            ("from abc import ABC as Base", "Base"),
            ("import abc as x", "x.ABC"),
        ]
        for imports, base in bases:
            with self.subTest(base=base):
                rows = self.measure({"a.py": f"{imports}\nclass C({base}):\n    pass\n"})
                self.assertEqual(rows["a"][3], "1.00")

    def test_only_direct_inheritance_counts(self):
        source = ("from abc import ABC\nfrom typing import Protocol\nfrom pydantic import BaseModel\n"
                  "class Port(Protocol): pass\nclass Impl(Port): pass\n"
                  "class Model(BaseModel): pass\nclass Plain: pass\n")
        self.assertEqual(self.measure({"a.py": source})["a"][3], "0.25")

    def test_local_name_that_is_not_from_typing_or_abc_does_not_count(self):
        source = "from .b import Protocol\nclass C(Protocol): pass\nclass ABC: pass\nclass D(ABC): pass\n"
        self.assertEqual(self.measure({"a.py": source, "b.py": ""})["a"][3], "0.00")


class Numbers(Case):
    def test_rounds_like_python_and_computes_d_from_exact_values(self):
        # a: Ca=7 e Ce=1, I = 0,125. A = 1/8 = 0,125.
        # O empate segue o round() do Python (0,12), a leitura natural de quem recalcular a régua.
        # D = |0,125 + 0,125 - 1| = 0,75, e não 0,76 (com os valores já arredondados).
        classes = "from abc import ABC\nfrom . import z\nclass P(ABC): pass\n"
        classes += "".join(f"class C{n}: pass\n" for n in range(7))
        files = {"a.py": classes, "z.py": ""}
        files.update({f"u{n}.py": "from . import a\n" for n in range(7)})
        self.assertEqual(self.measure(files)["a"], ["7", "1", "0.12", "0.12", "0.75"])

    def test_csv_is_sorted_uses_lf_and_is_reproducible(self):
        base = self.package({"b.py": "from . import a\n", "a.py": ""})
        self.assertEqual(self.run_script(base).returncode, 0)
        first = (self.out / "m.csv").read_bytes(), (self.out / "m.svg").read_bytes()
        self.assertEqual(first[0], b"component,ca,ce,i,a,d\n"
                                   b"a,1,0,0.00,0.00,1.00\n"
                                   b"b,0,1,1.00,0.00,0.00\n")
        self.assertEqual(self.run_script(base).returncode, 0)
        self.assertEqual(((self.out / "m.csv").read_bytes(), (self.out / "m.svg").read_bytes()), first)
        self.assertNotIn(b"\r", first[1])


class Chart(Case):
    def chart(self):
        files = {name + ".py": "" for name in ("alpha", "beta", "gamma", "delta", "epsilon")}
        self.assertEqual(self.run_script(self.package(files), name="minha-medicao").returncode, 0)
        return ET.parse(self.out / "minha-medicao.svg").getroot()

    def test_has_title_axes_main_sequence_and_both_zones(self):
        texts = [t.text for t in self.chart().iter(SVG + "text")]
        for expected in ("minha-medicao", "Main Sequence", "Zona de dor", "Zona de inutilidade"):
            self.assertTrue(any(expected in text for text in texts), expected)
        self.assertTrue(any(text.startswith("I ") for text in texts))
        self.assertTrue(any(text.startswith("A ") for text in texts))

    def test_points_and_main_sequence_are_in_the_right_place(self):
        files = {"hub.py": "from abc import ABC\nclass P(ABC): pass\n", "user.py": "from . import hub\n"}
        self.assertEqual(self.run_script(self.package(files)).returncode, 0)
        root = ET.parse(self.out / "m.svg").getroot()
        frame = next(r for r in root.iter(SVG + "rect") if r.get("fill") == "none")
        x, y, w, h = (float(frame.get(k)) for k in ("x", "y", "width", "height"))
        points = {c.find(SVG + "title").text: (float(c.get("cx")), float(c.get("cy")))
                  for c in root.iter(SVG + "circle")}
        self.assertEqual(points, {"hub": (x, y), "user": (x + w, y + h)})  # (I=0, A=1) e (I=1, A=0)
        dashed = next(n for n in root.iter(SVG + "line") if n.get("stroke-dasharray"))
        ends = {(float(dashed.get("x1")), float(dashed.get("y1"))), (float(dashed.get("x2")), float(dashed.get("y2")))}
        self.assertEqual(ends, {(x, y), (x + w, y + h)})

    def test_coincident_points_keep_one_marker_and_a_separate_label_each(self):
        root = self.chart()
        points = [c for c in root.iter(SVG + "circle") if c.get("class") == "point"]
        self.assertEqual(len(points), 5)
        labels = {t.text: (float(t.get("x")), float(t.get("y")))
                  for t in root.iter(SVG + "text") if t.get("class") == "label"}
        self.assertEqual(sorted(labels), ["alpha", "beta", "delta", "epsilon", "gamma"])
        heights = sorted(y for _, y in labels.values())
        self.assertTrue(all(b - a >= 12 for a, b in zip(heights, heights[1:])), heights)


class PainZone(Case):
    # hub: importado por user, sem classes (A=0, I=0, D=1): zona de dor. user: fora.
    FILES = {"hub.py": "", "user.py": "from . import hub\n"}

    def test_without_the_option_the_zone_does_not_fail(self):
        self.assertEqual(self.run_script(self.package(self.FILES)).returncode, 0)

    def test_lists_and_fails_when_not_excepted(self):
        result = self.run_script(self.package(self.FILES), "--fail-on-pain")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("hub", result.stdout)
        self.assertNotIn("user", result.stdout)

    def test_passes_when_every_component_in_the_zone_is_excepted(self):
        result = self.run_script(self.package(self.FILES), "--fail-on-pain", "--except", "hub")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("hub", result.stdout)

    def test_partial_exception_still_fails(self):
        files = {**self.FILES, "hub2.py": "", "user.py": "from . import hub, hub2\n"}
        result = self.run_script(self.package(files), "--fail-on-pain", "--except", "hub")
        self.assertEqual(result.returncode, 1, result.stderr)

    def test_boundaries_of_the_zone(self):
        abc = "from abc import ABC\nclass P(ABC): pass\n"
        cases = {
            "I = 0,5 fica fora": ({"x.py": "from . import z\n", "z.py": abc, "u.py": "from . import x\n"}, 0),
            "A = 0,5 fica fora": ({"x.py": abc + "class C: pass\n", "u.py": "from . import x\n"}, 0),
            "D = 0,5 fica dentro": ({"x.py": abc + "from . import z\n" + "".join(f"class C{n}: pass\n" for n in range(3)),
                                     "z.py": abc, **{f"u{n}.py": "from . import x\n" for n in range(3)}}, 1),
        }
        for number, (label, (files, code)) in enumerate(cases.items()):
            with self.subTest(label):
                result = self.run_script(self.package(files, f"p{number}"), "--fail-on-pain")
                self.assertEqual(result.returncode, code, result.stdout + result.stderr)

    def test_unknown_exception_name_is_an_error(self):
        result = self.run_script(self.package(self.FILES), "--fail-on-pain", "--except", "hubb")
        self.assertEqual(result.returncode, 2)
        self.assertIn("hubb", result.stderr)

    def test_limits_use_exact_values(self):
        # I = 99/199 = 0,4975 (escrito 0,50) e D = 0,5025: continua na zona de dor.
        files = {"hub.py": "".join(f"from . import d{n}\n" for n in range(99))}
        files.update({f"d{n}.py": "" for n in range(99)})
        files.update({f"u{n}.py": "from . import hub\n" for n in range(100)})
        result = self.run_script(self.package(files), "--fail-on-pain")
        self.assertIn("hub", result.stdout.split())


class Errors(Case):
    def assert_fails(self, path, expected, name="m"):
        result = self.run_script(path, name=name)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn(expected, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(self.out.exists() and any(self.out.iterdir()))

    def test_missing_path(self):
        self.assert_fails(self.tmp / "nao-existe", "nao-existe")

    def test_invalid_syntax(self):
        self.assert_fails(self.package({"a.py": "", "quebrado.py": "def (:\n"}), "quebrado.py")

    def test_folder_without_components(self):
        self.assert_fails(self.package({}), "nenhum componente")

    def test_name_with_path_separator(self):
        self.assert_fails(self.package({"a.py": ""}), "nome", name="../fora")


if __name__ == "__main__":
    unittest.main()
