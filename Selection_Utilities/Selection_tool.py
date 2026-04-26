from PySide2 import QtWidgets, QtCore
import maya.OpenMayaUI as omui
from shiboken2 import wrapInstance
import maya.cmds as cmds
import re, fnmatch

def get_maya_main_window():
    ptr = omui.MQtUtil.mainWindow()
    if ptr is None:
        return None
    return wrapInstance(int(ptr), QtWidgets.QWidget)

class SelectionToolDialog(QtWidgets.QDialog):
    WINDOW_TITLE = "Selection Tool"

    def __init__(self, parent=get_maya_main_window()):
        super(SelectionToolDialog, self).__init__(parent)
        self.setWindowTitle(self.WINDOW_TITLE)
        self.setMinimumWidth(460)
        self.setWindowFlags(self.windowFlags() | QtCore.Qt.Tool)
        self._log = []  # stores full paths of objects added by tool
        self._build_ui()
        self._connect_signals()

    # ---------------- UI ----------------
    def _build_ui(self):
        main = QtWidgets.QVBoxLayout(self)
        main.setContentsMargins(8, 8, 8, 8)
        main.setSpacing(6)

        # Search row: text + mode
        row = QtWidgets.QHBoxLayout()
        self.search_field = QtWidgets.QLineEdit()
        self.search_field.setPlaceholderText("Type name filter...")
        self.mode_combo = QtWidgets.QComboBox()
        self.mode_combo.addItems(["Contains", "Starts With", "Ends With", "Exact", "Wildcard", "Regex"])
        self.mode_combo.setFixedWidth(140)
        row.addWidget(self.search_field)
        row.addWidget(self.mode_combo)
        main.addLayout(row)

        # Type toggles (multi-row for better spacing)
        toggles1 = QtWidgets.QHBoxLayout()
        toggles2 = QtWidgets.QHBoxLayout()
        for row_layout, labels in zip(
            (toggles1, toggles2),
            (("Group", "Mesh", "Curves", "Locator"),
             ("Annotation", "Joint", "Light"))
        ):
            for label in labels:
                chk = QtWidgets.QCheckBox(label)
                chk.setChecked(True)
                chk.setFixedWidth(90)
                setattr(self, f"chk_{label.lower()}", chk)
                row_layout.addWidget(chk)
        main.addLayout(toggles1)
        main.addLayout(toggles2)

        # options row
        opt_row = QtWidgets.QHBoxLayout()
        self.chk_case_sensitive = QtWidgets.QCheckBox("Case Sensitive")
        self.chk_scope = QtWidgets.QCheckBox("Search under Selected")
        opt_row.addWidget(self.chk_case_sensitive)
        opt_row.addStretch(1)
        opt_row.addWidget(self.chk_scope)
        main.addLayout(opt_row)

        # action buttons
        btn_row = QtWidgets.QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_select = QtWidgets.QPushButton("Select")
        self.btn_clear = QtWidgets.QPushButton("Clear")
        self.lbl_count = QtWidgets.QLabel("")
        self.lbl_count.setFixedWidth(120)
        btn_row.addWidget(self.btn_select)
        btn_row.addWidget(self.btn_clear)
        btn_row.addStretch(1)
        btn_row.addWidget(self.lbl_count)
        main.addLayout(btn_row)

        # separator + log label
        main.addWidget(QtWidgets.QLabel("Selection Log (tool-managed):"))

        # log (list)
        self.list_log = QtWidgets.QListWidget()
        self.list_log.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.list_log.setMinimumHeight(120)
        main.addWidget(self.list_log)

        self.setLayout(main)

    # ---------------- Signals ----------------
    def _connect_signals(self):
        self.btn_select.clicked.connect(self.on_select_clicked)
        self.btn_clear.clicked.connect(self.on_clear_clicked)
        self.list_log.itemDoubleClicked.connect(self.on_log_item_double_clicked)

    # ---------------- Utils: Maya scene queries ----------------
    def _is_group(self, transform):
        shapes = cmds.listRelatives(transform, shapes=True, fullPath=True) or []
        return len(shapes) == 0

    def _shape_types(self, transform):
        shapes = cmds.listRelatives(transform, shapes=True, fullPath=True) or []
        out = []
        for s in shapes:
            try:
                out.append(cmds.nodeType(s))
            except Exception:
                pass
        return out

    def _detect_type(self, transform):
        if self._is_group(transform):
            return "group"
        st = self._shape_types(transform)
        if "mesh" in st:
            return "mesh"
        if "nurbsCurve" in st:
            return "curves"
        if "locator" in st:
            return "locator"
        if "annotationShape" in st:
            return "annotation"
        if cmds.nodeType(transform) == "joint":
            return "joint"
        # lights
        if any(cmds.objectType(s, isAType="light") for s in (cmds.listRelatives(transform, shapes=True, fullPath=True) or [])):
            return "light"
        return "other"

    def _collect_transforms(self, scope_selected):
        if scope_selected:
            sel = cmds.ls(selection=True, long=True, type="transform") or []
            all_trans = []
            for s in sel:
                all_trans.append(s)
                kids = cmds.listRelatives(s, allDescendents=True, type="transform", fullPath=True) or []
                all_trans.extend(kids)
            return list(dict.fromkeys(all_trans))
        else:
            return cmds.ls(type="transform", long=True) or []

    def _name_matches(self, name, pattern, mode, case_sensitive):
        short = name.split('|')[-1]
        short_cmp = short if case_sensitive else short.lower()

        if mode == "Contains":
            # allow multiple comma-separated words
            terms = [p.strip() for p in pattern.split(',') if p.strip()]
            for term in terms:
                term_cmp = term if case_sensitive else term.lower()
                if term_cmp not in short_cmp:
                    return False
            return True

        pattern_cmp = pattern if case_sensitive else pattern.lower()
        try:
            if mode == "Starts With":
                return short_cmp.startswith(pattern_cmp)
            elif mode == "Ends With":
                return short_cmp.endswith(pattern_cmp)
            elif mode == "Exact":
                return short_cmp == pattern_cmp
            elif mode == "Wildcard":
                if case_sensitive:
                    return fnmatch.fnmatchcase(short, pattern)
                else:
                    return fnmatch.fnmatch(short.lower(), pattern.lower())
            elif mode == "Regex":
                flags = 0 if case_sensitive else re.IGNORECASE
                return re.search(pattern, short, flags) is not None
        except Exception:
            return False

    def find_matches(self):
        query = self.search_field.text()
        mode = self.mode_combo.currentText()
        case = self.chk_case_sensitive.isChecked()
        types_filter = {
            "group": self.chk_group.isChecked(),
            "mesh": self.chk_mesh.isChecked(),
            "curves": self.chk_curves.isChecked(),
            "locator": self.chk_locator.isChecked(),
            "annotation": self.chk_annotation.isChecked(),
            "joint": self.chk_joint.isChecked(),
            "light": self.chk_light.isChecked()
        }
        scope = self.chk_scope.isChecked()

        if not query and mode != "Regex":
            return []

        transforms = self._collect_transforms(scope)
        matches = []
        for t in transforms:
            obj_type = self._detect_type(t)
            ok_type = types_filter.get(obj_type, False)
            if not any(types_filter.values()):
                ok_type = True
            if not ok_type:
                continue
            if mode == "Regex" and not query.strip():
                continue
            try:
                if self._name_matches(t, query, mode, case):
                    matches.append(t)
            except re.error as e:
                cmds.warning("Invalid regex: %s" % str(e))
                return []
        return matches

    # ---------------- Log handling ----------------
    def _update_log_widget(self):
        self.list_log.clear()
        for full in self._log:
            if cmds.objExists(full):
                short = full.split('|')[-1]
                typ = self._detect_type(full)
                item = QtWidgets.QListWidgetItem(f"{short}   [{typ}]")
                item.setData(QtCore.Qt.UserRole, full)
                self.list_log.addItem(item)

    def _replace_log(self, objects):
        self._log = [o for o in objects if cmds.objExists(o)]
        self._update_log_widget()

    def _clear_log(self):
        self._log = []
        self._update_log_widget()

    # ---------------- Actions ----------------
    def on_select_clicked(self):
        matches = self.find_matches()
        if not matches:
            cmds.warning("No matches found.")
            self.lbl_count.setText("Matches: 0")
            return
        cmds.select(matches, replace=True)
        self._replace_log(matches)
        self.lbl_count.setText("Matches: %d" % len(matches))

    def on_clear_clicked(self):
        cmds.select(clear=True)
        self._clear_log()
        self.lbl_count.setText("")

    def on_log_item_double_clicked(self, item):
        full = item.data(QtCore.Qt.UserRole)
        if full and cmds.objExists(full):
            cmds.select(full, replace=True)

# Utility to show a single instance
_DEF_DIALOG = None
def show_selection_tool():
    global _DEF_DIALOG
    try:
        if _DEF_DIALOG is None or not _DEF_DIALOG:
            _DEF_DIALOG = SelectionToolDialog()
        if _DEF_DIALOG.isHidden():
            _DEF_DIALOG.show()
        _DEF_DIALOG.raise_()
        _DEF_DIALOG.activateWindow()
    except Exception:
        _DEF_DIALOG = SelectionToolDialog()
        _DEF_DIALOG.show()

# Run
show_selection_tool()