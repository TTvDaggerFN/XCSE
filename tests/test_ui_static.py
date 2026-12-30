"""Static checks for Tkinter usage and the frozen entry point.

Tkinter is not installed in every build environment, so these tests read the
source code instead of opening a window. They catch options that Tcl rejects at
runtime (for example ``relwidth`` passed to ``pack``) and entry-point imports
that fail in the PyInstaller build.
"""
from __future__ import annotations

import ast
import importlib
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUI = ROOT / "xbox_save_editor" / "gui.py"

PACK_OPTIONS = {"after", "anchor", "before", "expand", "fill", "in_", "ipadx", "ipady", "padx", "pady", "side"}
GRID_OPTIONS = {"column", "columnspan", "in_", "ipadx", "ipady", "padx", "pady", "row", "rowspan", "sticky"}
PLACE_OPTIONS = {"anchor", "bordermode", "height", "in_", "relheight", "relwidth", "relx", "rely", "width", "x", "y"}

# Checked option names per Tk/ttk class. Ttk widgets must not get Tk-only options
# such as ``bg`` or ``fg``; a new widget class must be added here after review.
WIDGET_OPTIONS = {
    "tk.BooleanVar": {"value"},
    "tk.StringVar": {"value"},
    "tk.Button": {"activebackground", "activeforeground", "bd", "bg", "command", "cursor",
                  "disabledforeground", "fg", "font", "highlightbackground", "highlightcolor",
                  "highlightthickness", "padx", "pady", "relief", "text"},
    "tk.Canvas": {"bg", "height", "highlightbackground", "highlightcolor", "highlightthickness",
                  "width"},
    "tk.Checkbutton": {"activebackground", "activeforeground", "anchor", "bg", "command", "fg",
                       "font", "highlightbackground", "highlightcolor", "highlightthickness",
                       "justify", "selectcolor", "text", "variable", "wraplength"},
    "tk.Entry": {"bg", "fg", "font", "highlightbackground", "highlightcolor", "highlightthickness",
                 "insertbackground", "relief", "textvariable", "width"},
    "tk.Frame": {"bg", "cursor", "height", "highlightbackground", "highlightcolor",
                 "highlightthickness", "width"},
    "tk.Label": {"anchor", "bg", "fg", "font", "highlightbackground", "highlightcolor",
                 "highlightthickness", "justify", "padx", "pady", "text", "textvariable",
                 "wraplength"},
    "tk.Listbox": {"activestyle", "bg", "fg", "font", "highlightbackground", "highlightcolor",
                   "highlightthickness", "relief", "selectbackground", "selectforeground"},
    "tk.Text": {"autoseparators", "bg", "fg", "font", "height", "highlightbackground",
                "highlightcolor", "highlightthickness", "insertbackground", "maxundo", "padx",
                "pady", "relief", "selectbackground", "selectforeground", "undo", "wrap"},
    "tk.Toplevel": {"bd", "bg", "class_", "container", "cursor", "height", "highlightbackground",
                    "highlightcolor", "highlightthickness", "menu", "padx", "pady", "relief",
                    "screen", "takefocus", "use", "width"},
    "ttk.Combobox": {"font", "state", "width"},
    "ttk.Progressbar": {"length", "mode", "style"},
    "ttk.Scrollbar": {"command", "orient"},
    "ttk.Style": set(),
    "ttk.Treeview": {"columns", "height", "selectmode", "show"},
}


class StaticGuiOptionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tree = ast.parse(GUI.read_text(encoding="utf-8"), filename=str(GUI))

    def test_geometry_managers_use_valid_options(self):
        allowed_by_manager = {"pack": PACK_OPTIONS, "grid": GRID_OPTIONS, "place": PLACE_OPTIONS}
        bad = []
        for node in ast.walk(self.tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
                continue
            allowed = allowed_by_manager.get(node.func.attr)
            if allowed is None:
                continue
            for kw in node.keywords:
                if kw.arg is not None and kw.arg not in allowed:
                    bad.append((node.lineno, node.func.attr, kw.arg))
        self.assertEqual(bad, [], "Tk geometry calls use options that Tcl rejects")

    def test_widget_constructors_use_valid_options(self):
        bad = []
        for node in ast.walk(self.tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id in ("tk", "ttk")):
                continue
            cls = f"{node.func.value.id}.{node.func.attr}"
            allowed = WIDGET_OPTIONS.get(cls)
            if allowed is None:
                bad.append((node.lineno, cls, "(no reviewed option list)"))
                continue
            for kw in node.keywords:
                if kw.arg is not None and kw.arg not in allowed:
                    bad.append((node.lineno, cls, kw.arg))
        self.assertEqual(bad, [], "Tk/ttk widgets use options that Tcl rejects")

    def test_built_in_save_editor_is_wired_in_the_editor_tab(self):
        text = GUI.read_text(encoding="utf-8")
        for needed in ("def _build_editor", "def _set_editor_mode", "def _show_graph_section",
                       "def _apply_graphical_form", "def _commit_graphical_document",
                       "def _refresh_node_tree", "def _apply_node_value", "def _rename_node",
                       "def _add_node_child", "def _delete_node", "def open_save",
                       "def _open_save_path", "def save_json_file", "def editor_open_download",
                       "def inspect_save_file_dialog", "self._set_editor_mode(\"graphical\")",
                       '"2. OPEN IN SAVE EDITOR", self.editor_open_download',
                       '"OPEN DOWNLOAD IN EDITOR", self.editor_open_download',
                       'self.pages["editor"]'):
            self.assertIn(needed, text)
        # NMSE is an optional external editor inside the Save Editor tab.
        for needed_nmse in ("def nmse_action", "def detect_nmse_action", "def locate_nmse",
                            "def launch_nmse", "def open_nmse_editor_page", "self.nmse_path",
                            "DETECT NMSE", "LOCATE NMSE EXECUTABLE", "LAUNCH NMSE",
                            "EXPORT TO NMSE", "IMPORT FROM NMSE", "IMPORT EDITED SAVES",
                            "self.nmse_panel = tk.Frame(self.editor_body",
                            '\"NMSE\", lambda: self._set_editor_mode(\"nmse\")',
                            'self._set_editor_mode(\"nmse\")'):
            self.assertIn(needed_nmse, text)
        # Schedule I saves are discovered and edited in the built-in Save Editor.
        for needed_schedule in ("def open_schedule_one_save", "def _browse_schedule_one_slot",
                                "OPEN SCHEDULE I SAVE", "self._graph_game",
                                "schedule_one.detect_document", "schedule_one.apply_fields",
                                "schedule_one.section_fields", "schedule_one.file_choices",
                                "schedule_one.find_local_saves"):
            self.assertIn(needed_schedule, text)
        self.assertIn("Schedule I", text)
        # Tazmd NMS Corvette Optimizer ship file export/import is wired to Starships.
        for needed_corvette in ("def _add_ship_file_controls", "def export_ship_file",
                                "def import_ship_file", "EXPORT SHIP FILE", "IMPORT SHIP FILE",
                                "corvette_optimizer.ship_slots", "corvette_optimizer.export_ship",
                                "corvette_optimizer.import_ship_file",
                                'section_id == "starships"'):
            self.assertIn(needed_corvette, text)
        self.assertIn("Tazmd", text)
        self.assertIn("Save Tools", text)
        self.assertIn("All values", text)
        # The editor panel must contain both views and the raw panel must be inside editor_body.
        self.assertIn("self.raw_panel = tk.Frame(self.editor_body", text)
        self.assertIn("self.graphical_panel = tk.Frame(self.editor_body", text)


class EntryPointTests(unittest.TestCase):
    def test_frozen_launcher_uses_absolute_imports(self):
        launcher = (ROOT / "run_xcse.py").read_text(encoding="utf-8")
        self.assertIn("from xbox_save_editor.__main__ import run", launcher)
        self.assertIn("sys.exit(run())", launcher)
        self.assertNotIn("from .", launcher)
        spec = (ROOT / "XCSE.spec").read_text(encoding="utf-8")
        self.assertIn('[str(ROOT / "run_xcse.py")]', spec)
        self.assertNotIn('"__main__.py")', spec)

    def test_launcher_module_exports_run(self):
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        launcher = importlib.import_module("run_xcse")
        main_module = importlib.import_module("xbox_save_editor.__main__")
        self.assertIs(launcher.run, main_module.run)

    def test_main_module_supports_direct_script_run(self):
        text = (ROOT / "xbox_save_editor" / "__main__.py").read_text(encoding="utf-8")
        self.assertIn('if __package__ in (None, ""):', text)
        self.assertIn("from xbox_save_editor import APP_NAME", text)
        self.assertIn("from xbox_save_editor.gui import main", text)


if __name__ == "__main__":
    unittest.main()
