from PySide2 import QtWidgets, QtCore
import maya.cmds as cmds
import shiboken2
from maya import OpenMayaUI as omui

# ---------- Utility to get Maya main window as parent ----------
def get_maya_window():
    ptr = omui.MQtUtil.mainWindow()
    if ptr is not None:
        return shiboken2.wrapInstance(int(ptr), QtWidgets.QWidget)
    return None

# --- Always-on-top modal message helper ---
def show_message(parent, title, text, icon=QtWidgets.QMessageBox.Warning):
    """Show a modal, always-on-top message box above the tool."""
    # parent may be None; create with parent so it stays above the tool
    msg = QtWidgets.QMessageBox(parent)
    msg.setIcon(icon)
    msg.setWindowTitle(title)
    msg.setText(text)
    msg.setWindowFlags(
        QtCore.Qt.Dialog |
        QtCore.Qt.WindowStaysOnTopHint
    )
    msg.setWindowModality(QtCore.Qt.ApplicationModal)
    msg.exec_()

# -------- Optimization Utilities --------
def disable_image_planes():
    planes = cmds.ls(type="imagePlane") or []
    for plane in planes:
        try:
            cmds.setAttr(f"{plane}.display", 0)
        except:
            continue
    return planes

def restore_image_planes(planes):
    for plane in planes:
        try:
            cmds.setAttr(f"{plane}.display", 1)
        except:
            continue

def disable_heavy_nodes():
    node_types_to_disable = [
        "light", "fluidShape", "nParticle", "nCloth", "hairSystem",
        "dynamicConstraint", "field", "follicle", "wire", "imagePlane"
    ]
    disabled_nodes = []
    for node_type in node_types_to_disable:
        nodes = cmds.ls(type=node_type, long=True) or []
        for node in nodes:
            try:
                if cmds.objExists(node + ".visibility"):
                    cmds.setAttr(node + ".visibility", 0)
                    disabled_nodes.append(node)
            except:
                continue
    return disabled_nodes

def restore_node_visibility(nodes):
    for node in nodes:
        try:
            cmds.setAttr(node + ".visibility", 1)
        except:
            continue

def optimize_viewport_for_heavy_task():
    # suspend refresh to speed up bake
    try:
        cmds.refresh(suspend=True)
    except:
        pass
    planes = disable_image_planes()
    disabled_nodes = disable_heavy_nodes()
    return planes, disabled_nodes

def restore_viewport_after_task(planes, disabled_nodes):
    restore_image_planes(planes)
    restore_node_visibility(disabled_nodes)
    try:
        cmds.refresh(suspend=False)
    except:
        pass

# -------- Main Tool --------
class SceneScalerTool(QtWidgets.QWidget):
    def __init__(self, parent=None):
        parent = parent or get_maya_window()
        super(SceneScalerTool, self).__init__(parent=parent)
        self.setObjectName("SceneScalerToolUI")
        self.setWindowTitle("Scene Scaler Tool")

        # Always-on-top and fixed dialog style (keeps tool above Maya)
        self.setWindowFlags(
            QtCore.Qt.Window |
            QtCore.Qt.WindowStaysOnTopHint |
            QtCore.Qt.MSWindowsFixedSizeDialogHint
        )
        self.setFixedSize(420, 360)

        # internal lists
        self.animated_objects = []
        self.static_objects = []
        self.original_parents = {}

        self.build_ui()

    def build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)
        layout.setSpacing(8)
        layout.setContentsMargins(6, 6, 6, 6)

        # Add / Clear row
        row = QtWidgets.QHBoxLayout()
        self.add_btn = QtWidgets.QPushButton("ADD OBJECTS")
        self.clear_btn = QtWidgets.QPushButton("CLEAR")
        row.addWidget(self.add_btn, 4)
        row.addWidget(self.clear_btn, 1)
        layout.addLayout(row)

        # Animated / Static lists
        row = QtWidgets.QHBoxLayout()
        col_animated = QtWidgets.QVBoxLayout()
        animated_label = QtWidgets.QLabel("Animated")
        animated_label.setAlignment(QtCore.Qt.AlignCenter)
        animated_label.setStyleSheet("color: white; font-weight: bold;")
        col_animated.addWidget(animated_label)

        self.animated_list = QtWidgets.QListWidget()
        self.animated_list.setMinimumHeight(100)
        self.animated_list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOn)
        self.animated_list.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOn)
        self.animated_list.setFrameShape(QtWidgets.QFrame.Box)
        self.animated_list.setStyleSheet("color: white;")
        self.animated_list.setToolTip("Animated Objects")
        col_animated.addWidget(self.animated_list)
        row.addLayout(col_animated, 1)

        col_static = QtWidgets.QVBoxLayout()
        static_label = QtWidgets.QLabel("Static")
        static_label.setAlignment(QtCore.Qt.AlignCenter)
        static_label.setStyleSheet("color: white; font-weight: bold;")
        col_static.addWidget(static_label)

        self.static_list = QtWidgets.QListWidget()
        self.static_list.setMinimumHeight(100)
        self.static_list.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOn)
        self.static_list.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOn)
        self.static_list.setFrameShape(QtWidgets.QFrame.Box)
        self.static_list.setStyleSheet("color: white;")
        self.static_list.setToolTip("Static Objects")
        col_static.addWidget(self.static_list)
        row.addLayout(col_static, 1)

        layout.addLayout(row)

        # Zero / Constraint row
        row = QtWidgets.QHBoxLayout()
        self.zero_btn = QtWidgets.QPushButton("ZERO SCALE")
        self.zero_btn.setStyleSheet("background-color: rgb(50,100,150);")
        self.constraint_btn = QtWidgets.QPushButton("APPLY CONSTRAINT")
        self.constraint_btn.setStyleSheet("background-color: rgb(90,90,90);")
        row.addWidget(self.zero_btn, 13)
        row.addWidget(self.constraint_btn, 7)
        layout.addLayout(row)

        # Status label
        self.scale_status = QtWidgets.QLabel("Scale Constraint: OFF ?")
        self.scale_status.setAlignment(QtCore.Qt.AlignCenter)
        self.scale_status.setStyleSheet("color: white; font-weight: bold;")
        layout.addWidget(self.scale_status)

        # Scale / Restore row
        row = QtWidgets.QHBoxLayout()
        self.scale_btn = QtWidgets.QPushButton("SCALE SCENE")
        self.scale_btn.setStyleSheet("background-color: rgb(30,90,30);")
        self.restore_btn = QtWidgets.QPushButton("RESTORE")
        self.restore_btn.setStyleSheet("background-color: rgb(120,40,40);")
        row.addWidget(self.scale_btn, 13)
        row.addWidget(self.restore_btn, 7)
        layout.addLayout(row)

        # Footer
        footer = QtWidgets.QLabel("Manoj Kannan")
        footer.setAlignment(QtCore.Qt.AlignCenter)
        footer.setStyleSheet("color: teal; font-weight: bold; padding-top: 4px;")
        layout.addWidget(footer)

        # Connections
        self.add_btn.clicked.connect(self.add_objects)
        self.clear_btn.clicked.connect(self.clear_lists)
        self.zero_btn.clicked.connect(self.zero_scale)
        self.constraint_btn.clicked.connect(self.apply_scale_constraint)
        self.scale_btn.clicked.connect(self.scale_scene)
        self.restore_btn.clicked.connect(self.restore_all)

    # ---------- helpers ----------
    def is_animated(self, obj):
        anim_curves = cmds.listConnections(obj, type='animCurve')
        return bool(anim_curves)

    # ---------- UI actions ----------
    def add_objects(self):
        selection = cmds.ls(selection=True, type="transform") or []
        if not selection:
            cmds.warning("Please select one or more objects.")
            return

        for obj in selection:
            parent = cmds.listRelatives(obj, parent=True)
            self.original_parents[obj] = parent[0] if parent else None

            if cmds.listRelatives(obj, shapes=True, type="nurbsCurve") or self.is_animated(obj):
                if obj not in self.animated_objects:
                    self.animated_objects.append(obj)
                    self.animated_list.addItem(obj)
            else:
                if obj not in self.static_objects:
                    self.static_objects.append(obj)
                    self.static_list.addItem(obj)

    def clear_lists(self):
        self.animated_objects = []
        self.static_objects = []
        self.original_parents = {}
        self.animated_list.clear()
        self.static_list.clear()

    def clean_camera_shape_connections(self, obj):
        shapes = cmds.listRelatives(obj, shapes=True, fullPath=True) or []
        for shape in shapes:
            if cmds.nodeType(shape) == "camera":
                connections = cmds.listConnections(shape, s=True, d=False, p=True) or []
                for conn in connections:
                    try:
                        # conn is like "node.attr"; we want to disconnect conn -> shape.attr
                        target_attr = shape + "." + conn.split(".")[-1]
                        cmds.disconnectAttr(conn, target_attr)
                    except Exception as e:
                        # keep going even if one disconnect fails
                        print(f"Could not disconnect {conn} from {shape}: {e}")

    def zero_scale(self):
        if not self.animated_objects and not self.static_objects:
            show_message(self, "No Objects", "Please add objects before running Zero Scale.")
            return

        if not cmds.objExists("Scene_Scaling_Locator"):
            scaling_locator = cmds.spaceLocator(name="Scene_Scaling_Locator")[0]
        else:
            scaling_locator = "Scene_Scaling_Locator"

        start_time = cmds.playbackOptions(query=True, minTime=True)
        end_time = cmds.playbackOptions(query=True, maxTime=True)

        locators_to_bake = []
        parent_constraints = {}

        for obj in list(self.animated_objects):
            if not cmds.objExists(obj):
                continue

            # ensure translate/rotate attrs unlocked for baking
            for attr in ["translateX", "translateY", "translateZ", "rotateX", "rotateY", "rotateZ"]:
                try:
                    if cmds.getAttr(f"{obj}.{attr}", lock=True):
                        cmds.setAttr(f"{obj}.{attr}", lock=False)
                except:
                    # ignore if attribute can't be queried
                    pass

            locator_name = f"{obj}_Buffer_Locator"
            if not cmds.objExists(locator_name):
                locator = cmds.spaceLocator(name=locator_name)[0]
                try:
                    cmds.parent(locator, scaling_locator)
                except:
                    pass
                try:
                    constraint = cmds.parentConstraint(obj, locator, maintainOffset=False)[0]
                    parent_constraints[locator] = constraint
                except:
                    # if parentConstraint fails, still add locator to bake list
                    pass
                locators_to_bake.append(locator)

        planes, disabled_nodes = optimize_viewport_for_heavy_task()
        try:
            if locators_to_bake:
                try:
                    cmds.bakeResults(locators_to_bake, time=(start_time, end_time), simulation=True, at=["translate", "rotate"])
                except Exception as e:
                    print(f"[Bake Failed] {e}")
        finally:
            restore_viewport_after_task(planes, disabled_nodes)

        # replace animation on objects with parentConstraint from baked locators
        for obj in list(self.animated_objects):
            locator_name = f"{obj}_Buffer_Locator"
            if not cmds.objExists(locator_name):
                continue

            if locator_name in parent_constraints:
                try:
                    cmds.delete(parent_constraints[locator_name])
                except:
                    pass

            if cmds.listRelatives(obj, shapes=True, type="camera"):
                self.clean_camera_shape_connections(obj)

            try:
                cmds.parentConstraint(locator_name, obj, maintainOffset=True)
            except Exception as e:
                print(f"[ParentConstraint Failed] {obj}: {e}")

        # parent static objects under scaling locator
        for obj in list(self.static_objects):
            try:
                current_parent = cmds.listRelatives(obj, parent=True) or []
                if current_parent != [scaling_locator]:
                    cmds.parent(obj, scaling_locator)
            except:
                pass

        show_message(self, "Zero Scale", "Scene prepared. All locator baking completed.", QtWidgets.QMessageBox.Information)

    def apply_scale_constraint(self):
        if not cmds.objExists("Scene_Scaling_Locator"):
            show_message(self, "Missing Locator", "Scene_Scaling_Locator not found. Run ZERO SCALE first.")
            return

        scaling_locator = "Scene_Scaling_Locator"

        for obj in list(self.animated_objects):
            if not cmds.objExists(obj):
                continue
            # skip cameras
            if cmds.listRelatives(obj, shapes=True, type="camera"):
                continue

            for attr in ["scaleX", "scaleY", "scaleZ"]:
                try:
                    if cmds.objExists(f"{obj}.{attr}"):
                        if cmds.getAttr(f"{obj}.{attr}", lock=True):
                            cmds.setAttr(f"{obj}.{attr}", lock=False)
                        conns = cmds.listConnections(f"{obj}.{attr}", s=True, d=False, p=True) or []
                        for conn in conns:
                            try:
                                cmds.disconnectAttr(conn, f"{obj}.{attr}")
                            except:
                                pass
                except:
                    pass
            try:
                cmds.scaleConstraint(scaling_locator, obj, maintainOffset=True)
            except Exception as e:
                print(f"[Scale Constraint Failed] {obj}: {e}")

        self.scale_status.setText("Scale Constraint: ON ?")
        show_message(self, "Scale Constraint", "Scale constraint applied to animated objects.", QtWidgets.QMessageBox.Information)

    def scale_scene(self):
        if not cmds.objExists("Scene_Scaling_Locator"):
            show_message(self, "Scale Scene", "Please run ZERO SCALE first.")
            return

        # Use modal, always-on-top QInputDialog to avoid z-order issues
        dlg = QtWidgets.QInputDialog(self)
        dlg.setWindowTitle("Scale Factor")
        dlg.setLabelText("Enter Scale Factor (e.g., 1.0, 0.1):")
        dlg.setInputMode(QtWidgets.QInputDialog.DoubleInput)
        dlg.setDoubleDecimals(3)
        dlg.setDoubleMinimum(-1e6)
        dlg.setDoubleMaximum(1e6)
        dlg.setDoubleValue(1.0)
        dlg.setWindowModality(QtCore.Qt.ApplicationModal)
        dlg.setWindowFlags(dlg.windowFlags() | QtCore.Qt.WindowStaysOnTopHint)
        if dlg.exec_():
            factor = dlg.doubleValue()
            try:
                cmds.setAttr("Scene_Scaling_Locator.scale", factor, factor, factor)
                show_message(self, "Scale Scene", "Scene scaled successfully!", QtWidgets.QMessageBox.Information)
            except Exception as e:
                show_message(self, "Error", f"Failed to set scale:\n{e}", QtWidgets.QMessageBox.Critical)
                

    def restore_all(self):
        # This function restores scene and uses modal dialogs that appear above the tool
        start_time = cmds.playbackOptions(query=True, minTime=True)
        end_time = cmds.playbackOptions(query=True, maxTime=True)

        valid_to_bake = []

        for obj in list(self.animated_objects):
            if not cmds.objExists(obj):
                continue

            for attr in ["scaleX", "scaleY", "scaleZ"]:
                try:
                    if cmds.objExists(f"{obj}.{attr}"):
                        if cmds.getAttr(f"{obj}.{attr}", lock=True):
                            cmds.setAttr(f"{obj}.{attr}", lock=False)
                        conns = cmds.listConnections(f"{obj}.{attr}", s=True, d=False, p=True) or []
                        for conn in conns:
                            try:
                                cmds.disconnectAttr(conn, f"{obj}.{attr}")
                            except:
                                pass
                except:
                    pass

            valid_to_bake.append(obj)

        planes, disabled_nodes = optimize_viewport_for_heavy_task()
        try:
            if valid_to_bake:
                try:
                    cmds.bakeResults(valid_to_bake, time=(start_time, end_time), simulation=True, at=["translate", "rotate"])
                except Exception as e:
                    print(f"[Bake Failed] {e}")
        finally:
            restore_viewport_after_task(planes, disabled_nodes)

        # remove constraints from animated objects
        for obj in valid_to_bake:
            try:
                constraints = cmds.listRelatives(obj, type="constraint", fullPath=True) or []
                for con in constraints:
                    try:
                        cmds.delete(con)
                    except:
                        pass
            except:
                pass

        # restore static objects parents and unlock attrs
        for obj in list(self.static_objects):
            if not cmds.objExists(obj):
                continue
            for attr in ["translateX", "translateY", "translateZ", "rotateX", "rotateY", "rotateZ", "scaleX", "scaleY", "scaleZ"]:
                try:
                    if cmds.objExists(f"{obj}.{attr}"):
                        cmds.setAttr(f"{obj}.{attr}", lock=False)
                except:
                    pass

            parent = self.original_parents.get(obj)
            try:
                if parent and cmds.objExists(parent):
                    cmds.parent(obj, parent)
                else:
                    cmds.parent(obj, world=True)
            except:
                pass

        # delete scaling locator if exists
        if cmds.objExists("Scene_Scaling_Locator"):
            try:
                cmds.delete("Scene_Scaling_Locator")
            except:
                pass

        self.scale_status.setText("Scale Constraint: OFF ?")
        show_message(self, "Restore All", "Scene restored successfully!", QtWidgets.QMessageBox.Information)

# ---------- show / single-instance handling ----------
_scene_scaler_window = None

def show_scene_scaler():
    global _scene_scaler_window
    try:
        if _scene_scaler_window is not None:
            _scene_scaler_window.close()
            _scene_scaler_window.deleteLater()
    except:
        pass

    parent = get_maya_window()
    _scene_scaler_window = SceneScalerTool(parent=parent)
    # ensure the widget has a unique objectName used by Maya if needed
    _scene_scaler_window.setObjectName("SceneScalerToolWindow")
    _scene_scaler_window.show()

# Launch
show_scene_scaler()