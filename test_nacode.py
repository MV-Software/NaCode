#!/usr/bin/env python3
"""
Automatisierte Cross-Compiler Test-Suite für NACODE v1.4.0.
Prüft 46 Testfälle (AST, HTML, Linter, Edge-Cases) sowohl in nacode.py
als auch 1:1 in nacode-core.js (über Node.js).
"""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
import nacode as nacode_py

CORE_JS_PATH = ROOT / "nacode-core.js"


import shutil
NODE_BIN = shutil.which("node") or shutil.which("nodejs")


def parse_both(source: str):
    py_doc, py_err = nacode_py.parse_nacode(source)
    py_err_msgs = [e.message for e in py_err]

    if not NODE_BIN:
        return (py_doc, py_err_msgs), None

    node_script = (
        f"const core = require({json.dumps(str(CORE_JS_PATH))});"
        f"const res = core.parseNacode({json.dumps(source)});"
        "console.log(JSON.stringify({doc: res.document, errors: res.errors.map(e => e.message)}));"
    )
    proc = subprocess.run([NODE_BIN, "-e", node_script], capture_output=True, text=True, check=True)
    js_res = json.loads(proc.stdout)
    return (py_doc, py_err_msgs), (js_res["doc"], js_res["errors"])


class NacodeParityTests(unittest.TestCase):
    def assertParity(self, source: str):
        (py_doc, py_err), js_pair = parse_both(source)
        if js_pair is not None:
            js_doc, js_err = js_pair
            self.assertEqual(py_err, js_err, f"Linter-Abweichung bei:\n{source}")
            self.assertEqual(py_doc, js_doc, f"AST-Abweichung bei:\n{source}")
        return py_doc, py_err

    # 1-10: Grundstruktur & Meta
    def test_01_empty_document(self):
        doc, err = self.assertParity("")
        self.assertEqual(err, [])
        self.assertEqual(doc["content"], [])

    def test_02_metadata_block(self):
        src = "meta\n  Title: Testseite\n  Author: Marco\n  Version: v1.4.0\n  Lang: de\nend\n"
        doc, _ = self.assertParity(src)
        self.assertEqual(doc["metadata"]["title"], "Testseite")
        self.assertEqual(doc["variables"]["version"], "v1.4.0")

    def test_03_comments_ignored(self):
        src = "rem Kommentar 1\nhead Titel\nrem Kommentar 2\nAbsatz\n"
        doc, _ = self.assertParity(src)
        self.assertEqual(len(doc["content"]), 2)

    def test_04_multiline_paragraph_joining(self):
        src = "Erste Zeile.\nZweite Zeile.\n\nNeuer Absatz.\n"
        doc, _ = self.assertParity(src)
        self.assertEqual(doc["content"][0]["text"], "Erste Zeile. Zweite Zeile.")
        self.assertEqual(doc["content"][1]["text"], "Neuer Absatz.")

    def test_05_lead_block(self):
        doc, _ = self.assertParity("head Titel\nlead Einleitender b(Satz).\n")
        self.assertEqual(doc["content"][1], {"type": "lead", "text": "Einleitender <strong>Satz</strong>."})

    def test_06_note_and_warn(self):
        doc, _ = self.assertParity("note Info\nwarn Warnung\n")
        self.assertEqual(doc["content"][0]["type"], "note")
        self.assertEqual(doc["content"][1]["type"], "warn")

    def test_07_divider_and_slide(self):
        doc, _ = self.assertParity("line\nslide\n")
        self.assertEqual(doc["content"][0]["type"], "divider")
        self.assertEqual(doc["content"][1]["type"], "slide_break")

    def test_08_unordered_list_grouping(self):
        doc, _ = self.assertParity("item Eins\nitem Zwei\n\nitem Drei\n")
        self.assertEqual(len(doc["content"]), 2)
        self.assertEqual(doc["content"][0]["items"], ["Eins", "Zwei"])

    def test_09_ordered_list_grouping(self):
        doc, _ = self.assertParity("step A\nstep B\n")
        self.assertEqual(doc["content"][0]["ordered"], True)
        self.assertEqual(doc["content"][0]["items"], ["A", "B"])

    def test_10_list_switch_flushes_previous(self):
        doc, _ = self.assertParity("item Bullet\nstep Nummer\ncheck Aufgabe\n")
        self.assertEqual([c["type"] for c in doc["content"]], ["list", "list", "checklist"])

    # 11-20: Anker-IDs & Navigation & Actions
    def test_11_auto_slug_umlauts(self):
        doc, _ = self.assertParity("head Einführung & Übersicht\nsub Straße & Größe\n")
        self.assertEqual(doc["content"][0]["id"], "einfuehrung-uebersicht")
        self.assertEqual(doc["content"][1]["id"], "strasse-groesse")

    def test_12_duplicate_heading_deduplication(self):
        doc, _ = self.assertParity("sub Abschnitt\nsub Abschnitt\nsub Abschnitt\n")
        self.assertEqual([c["id"] for c in doc["content"]], ["abschnitt", "abschnitt-2", "abschnitt-3"])

    def test_13_explicit_heading_id(self):
        doc, _ = self.assertParity("sub Langer Titel -> kurz\n")
        self.assertEqual(doc["content"][0]["id"], "kurz")
        self.assertEqual(doc["content"][0]["text"], "Langer Titel")

    def test_14_heading_arrow_inside_inline_command(self):
        doc, _ = self.assertParity("sub Schritt code(A -> B) -> ziel-id\n")
        self.assertEqual(doc["content"][0]["id"], "ziel-id")
        self.assertEqual(doc["content"][0]["text"], "Schritt <code>A -&gt; B</code>")

    def test_15_nav_items(self):
        doc, _ = self.assertParity("nav #ziel -> b(Kapitel)\n")
        self.assertEqual(doc["navigation"][0], {"url": "#ziel", "label": "<strong>Kapitel</strong>"})

    def test_16_action_grouping(self):
        doc, _ = self.assertParity("action /a -> Eins\naction /b -> Zwei\n")
        self.assertEqual(len(doc["content"]), 1)
        self.assertEqual(doc["content"][0]["type"], "action_group")
        self.assertEqual(len(doc["content"][0]["items"]), 2)

    def test_17_image_with_caption_and_escapes(self):
        doc, _ = self.assertParity(r"img /bild.png Abb. 1: \(Test\)" + "\n")
        self.assertEqual(doc["content"][0]["url"], "/bild.png")
        self.assertEqual(doc["content"][0]["alt"], "Abb. 1: (Test)")

    # 21-32: Inline-Parser, Verschachtelung & Escapes
    def test_18_bold_and_italic(self):
        doc, _ = self.assertParity("Text b(fett) und i(kursiv).\n")
        self.assertEqual(doc["content"][0]["text"], "Text <strong>fett</strong> und <em>kursiv</em>.")

    def test_19_nested_inline_commands(self):
        doc, _ = self.assertParity("b(i(doppelt)) und link(#x, b(Link))\n")
        self.assertEqual(
            doc["content"][0]["text"],
            '<strong><em>doppelt</em></strong> und <a href="#x"><strong>Link</strong></a>',
        )

    def test_20_balanced_parentheses_inside_inline(self):
        doc, _ = self.assertParity("b(Version 1.4 (Final))\n")
        self.assertEqual(doc["content"][0]["text"], "<strong>Version 1.4 (Final)</strong>")

    def test_21_escaped_unbalanced_parentheses(self):
        doc, _ = self.assertParity(r"b(Klammer \) zu)" + "\n")
        self.assertEqual(doc["content"][0]["text"], "<strong>Klammer ) zu</strong>")

    def test_22_inline_code_does_not_parse_inner_commands(self):
        doc, _ = self.assertParity("code(b(nicht fett) & <tag>)\n")
        self.assertEqual(doc["content"][0]["text"], "<code>b(nicht fett) &amp; &lt;tag&gt;</code>")

    def test_23_link_without_label_uses_url(self):
        doc, _ = self.assertParity("link(https://mv-software.de)\n")
        self.assertEqual(
            doc["content"][0]["text"],
            '<a href="https://mv-software.de">https://mv-software.de</a>',
        )

    def test_24_link_with_comma_in_label(self):
        doc, _ = self.assertParity("link(/info, Teil 1, Teil 2)\n")
        self.assertEqual(doc["content"][0]["text"], '<a href="/info">Teil 1, Teil 2</a>')

    def test_25_link_with_escaped_comma_in_url(self):
        doc, _ = self.assertParity(r"link(/suche?q=a\,b, Suche)" + "\n")
        self.assertEqual(doc["content"][0]["text"], '<a href="/suche?q=a,b">Suche</a>')

    def test_26_color_command_valid_and_invalid(self):
        doc, _ = self.assertParity("c(#2A7B76, OK) und c(javascript:alert(1), Nein)\n")
        self.assertEqual(
            doc["content"][0]["text"],
            '<span style="color: #2A7B76">OK</span> und <span style="color: inherit">Nein</span>',
        )

    def test_27_url_sanitization_blocks_javascript(self):
        doc, _ = self.assertParity("link(javascript:alert(1), Klick)\n")
        self.assertEqual(doc["content"][0]["text"], '<a href="#">Klick</a>')

    def test_28_word_prefix_before_command_not_parsed(self):
        doc, _ = self.assertParity("func(x) und unicode(y)\n")
        self.assertEqual(doc["content"][0]["text"], "func(x) und unicode(y)")

    # 33-40: Tabellen, Code-Blöcke, Checklisten & Variablen
    def test_29_table_basic(self):
        src = "table\nA | B\n1 | b(2)\nend\n"
        doc, _ = self.assertParity(src)
        self.assertEqual(doc["content"][0]["headers"], ["A", "B"])
        self.assertEqual(doc["content"][0]["rows"], [["1", "<strong>2</strong>"]])

    def test_30_table_escaped_pipe_and_rem(self):
        src = "table\nBefehl | Syntax\nrem Kommentar\nPipe | code(\\|)\nend\n"
        doc, _ = self.assertParity(src)
        self.assertEqual(doc["content"][0]["rows"], [["Pipe", "<code>|</code>"]])

    def test_31_code_block_preserves_indentation_and_raw_text(self):
        src = "code python\n  def f():\n      return 'b(raw)'\nend\n"
        doc, _ = self.assertParity(src)
        self.assertEqual(doc["content"][0]["language"], "python")
        self.assertIn("return 'b(raw)'", doc["content"][0]["code"])

    def test_32_checklist_open_and_checked(self):
        src = "checked Punkt 1\ncheck Punkt 2\n"
        doc, _ = self.assertParity(src)
        self.assertEqual(
            doc["content"][0]["items"],
            [{"checked": True, "text": "Punkt 1"}, {"checked": False, "text": "Punkt 2"}],
        )

    def test_33_variables_and_meta_interpolation(self):
        src = "meta\n  Version: 1.4\nend\nvar app = NAGON\nhead {{app}} {{version}}\n"
        doc, _ = self.assertParity(src)
        self.assertEqual(doc["content"][0]["text"], "NAGON 1.4")

    def test_34_variable_chaining(self):
        src = "var base = https://example.com\nvar full = {{base}}/docs\nlink({{full}}, Docs)\n"
        doc, _ = self.assertParity(src)
        self.assertEqual(doc["content"][0]["text"], '<a href="https://example.com/docs">Docs</a>')

    def test_35_unknown_variable_stays_literal(self):
        doc, _ = self.assertParity("Wert: {{unbekannt}}\n")
        self.assertEqual(doc["content"][0]["text"], "Wert: {{unbekannt}}")

    # 41-46: Linter-Fehler & CLI / HTML-Render-Prüfungen
    def test_36_lint_unclosed_code_block(self):
        _, err = self.assertParity("code bash\necho hi\n")
        self.assertEqual(len(err), 1)
        self.assertIn("code", err[0])

    def test_37_lint_unclosed_table_block(self):
        _, err = self.assertParity("table\nA | B\n")
        self.assertEqual(len(err), 1)

    def test_38_lint_unclosed_meta_block(self):
        _, err = self.assertParity("meta\nTitle: X\n")
        self.assertEqual(len(err), 1)

    def test_39_lint_unclosed_inline_command(self):
        _, err = self.assertParity("Text b(offen\n")
        self.assertEqual(len(err), 1)

    def test_40_lint_invalid_nav_and_action(self):
        _, err = self.assertParity("nav /ohne-pfeil\naction /ohne-pfeil\n")
        self.assertEqual(len(err), 2)

    def test_41_lint_invalid_meta_line(self):
        _, err = self.assertParity("meta\nOhneDoppelpunkt\nend\n")
        self.assertEqual(len(err), 1)

    def test_42_lint_invalid_var_syntax(self):
        _, err = self.assertParity("var ohne_gleich\n")
        self.assertEqual(len(err), 1)

    def test_43_include_and_cycle_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "_part.nacode").write_text("sub Eingebunden\n", encoding="utf-8")
            (p / "main.nacode").write_text("include _part.nacode\n", encoding="utf-8")
            doc, err = nacode_py.parse_nacode((p / "main.nacode").read_text(encoding="utf-8"), base_dir=p)
            self.assertEqual(err, [])
            self.assertEqual(doc["content"][0]["text"], "Eingebunden")

            # Zyklus testen
            (p / "a.nacode").write_text("include b.nacode\n", encoding="utf-8")
            (p / "b.nacode").write_text("include a.nacode\n", encoding="utf-8")
            _, cyc_err = nacode_py.parse_nacode(
                (p / "a.nacode").read_text(encoding="utf-8"),
                base_dir=p,
                include_stack=((p / "a.nacode").resolve(),),
            )
            self.assertTrue(any("Zirkuläres Include" in e.message for e in cyc_err))

    def test_44_include_path_traversal_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            _, err = nacode_py.parse_nacode("include ../geheim.nacode\n", base_dir=p)
            self.assertEqual(len(err), 1)

    def test_45_html_output_contains_anchors_and_checklist(self):
        doc, _ = nacode_py.parse_nacode("head Titel -> start\ncheck Aufgabe 1\n")
        html_out = nacode_py.generate_html(doc, favicon="/icon.svg")
        self.assertIn('<h1 id="start">Titel</h1>', html_out)
        self.assertIn('class="nacode-checklist"', html_out)
        self.assertIn('<link rel="icon" href="/icon.svg">', html_out)

    def test_46_directory_build_with_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "src"
            dist = Path(tmp) / "dist"
            src.mkdir()
            (src / "_partial.nacode").write_text("note Partial\n", encoding="utf-8")
            (src / "seite.nacode").write_text("head Seite 1\ninclude _partial.nacode\n", encoding="utf-8")
            ok = nacode_py.run_build(src, out=dist, write_index=True)
            self.assertTrue(ok)
            self.assertTrue((dist / "seite.html").is_file())
            self.assertFalse((dist / "_partial.html").exists())
            self.assertTrue((dist / "index.html").is_file())
            self.assertTrue((dist / "nacode-manifest.json").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
