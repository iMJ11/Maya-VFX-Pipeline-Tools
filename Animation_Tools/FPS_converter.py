import maya.cmds as cmds

# --- Cross-Version UI Support (Maya 2022 - 2025) ---
try:
    from PySide6 import QtWidgets, QtCore
except ImportError:
    from PySide2 import QtWidgets, QtCore

class FPSConverterUI(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super(FPSConverterUI, self).__init__(parent)
        self.setWindowTitle("FPS Converter Utility")
        self.setMinimumWidth(320)
        self.setWindowFlags(self.windowFlags() ^ QtCore.Qt.WindowContextHelpButtonHint)

        self.fps_map = {
            "23.976": "23.976fps",
            "24": "film",
            "25": "pal",
            "29.97": "ntsc",
            "30": "30fps"
        }

        self.build_ui()

    def build_ui(self):
        layout = QtWidgets.QVBoxLayout(self)

        # --- Pre-Requisites Warning ---
        notes_group = QtWidgets.QGroupBox("Important Pre-Requisites")
        notes_layout = QtWidgets.QVBoxLayout(notes_group)
        
        info_text = (
            "1. Bake all constraints and Anim Layers.\n"
            "2. Ensure animated objects have keys on all frames."
        )
        info_label = QtWidgets.QLabel(info_text)
        info_label.setWordWrap(True)
        info_label.setStyleSheet("color: #ffaa00;") # Clean warning color
        
        notes_layout.addWidget(info_label)
        layout.addWidget(notes_group)

        # 1. FPS Configuration
        fps_group = QtWidgets.QGroupBox("1. Select Target FPS")
        fps_layout = QtWidgets.QVBoxLayout(fps_group)
        
        self.fps_combo = QtWidgets.QComboBox()
        self.fps_combo.addItems(list(self.fps_map.keys()))
        fps_layout.addWidget(self.fps_combo)
        layout.addWidget(fps_group)

        # 2. Keyframes / Animation
        anim_group = QtWidgets.QGroupBox("2. Animation Keys")
        anim_layout = QtWidgets.QVBoxLayout(anim_group)
        
        self.btn_all_keys = QtWidgets.QPushButton("CONVERT & SNAP ALL KEYS")
        self.btn_all_keys.setStyleSheet("height: 35px; background-color: #444; color: #52ffcf; font-weight: bold;")
        
        self.btn_sel_keys = QtWidgets.QPushButton("Convert & Snap Selected Only")
        
        anim_layout.addWidget(self.btn_all_keys)
        anim_layout.addWidget(self.btn_sel_keys)
        layout.addWidget(anim_group)

        # 3. Image Plane Logic
        ip_group = QtWidgets.QGroupBox("3. Technical Alignment")
        ip_layout = QtWidgets.QVBoxLayout(ip_group)
        
        self.btn_fix_ip = QtWidgets.QPushButton("FIX / LOCK IMAGE PLANES")
        self.btn_fix_ip.setStyleSheet("height: 40px; background-color: #3d5a45; color: white;")
        
        ip_layout.addWidget(self.btn_fix_ip)
        layout.addWidget(ip_group)

        # Connections
        self.btn_all_keys.clicked.connect(lambda: self.convert_logic(mode="all"))
        self.btn_sel_keys.clicked.connect(lambda: self.convert_logic(mode="selected"))
        self.btn_fix_ip.clicked.connect(self.sync_image_planes)

    def convert_logic(self, mode="all"):
        target_fps = self.fps_combo.currentText()
        maya_unit = self.fps_map[target_fps]
        
        # Capture current range to prevent shrinking
        start = cmds.playbackOptions(q=True, minTime=True)
        end = cmds.playbackOptions(q=True, maxTime=True)

        # Change Unit - Force 'updateAnimation=False' to keep keys on current frame numbers
        cmds.currentUnit(time=maya_unit, updateAnimation=False)

        # Snap to Integers
        if mode == "selected":
            sel = cmds.ls(selection=True)
            if sel: cmds.snapKey(sel, timeMultiple=1.0)
        else:
            curves = cmds.ls(type="animCurve")
            if curves: cmds.snapKey(curves, timeMultiple=1.0)

        # Restore Range
        cmds.playbackOptions(minTime=start, maxTime=end, animationStartTime=start, animationEndTime=end)
        cmds.warning(f"FPS set to {target_fps}. Keys snapped to integer frames.")

    def sync_image_planes(self):
        planes = cmds.ls(type="imagePlane") or []
        if not planes:
            cmds.warning("No image planes found.")
            return

        for p in planes:
            try:
                # Enable sequence usage
                cmds.setAttr(f"{p}.useFrameExtension", 1)

                # Clear existing drift-prone connections
                conns = cmds.listConnections(f"{p}.frameExtension", s=True, d=False, p=True) or []
                for c in conns:
                    try: cmds.disconnectAttr(c, f"{p}.frameExtension")
                    except: pass

                # Force direct connection to timeline time
                if not cmds.isConnected("time1.outTime", f"{p}.frameExtension"):
                    cmds.connectAttr("time1.outTime", f"{p}.frameExtension", f=True)

                # Reset Offset to 0 (Timeline 1001 = Image 1001)
                cmds.setAttr(f"{p}.frameOffset", 0)
                print(f"Locked Image Plane: {p}")
            except Exception as e:
                print(f"Could not fix {p}: {e}")
        
        cmds.warning("Image Planes locked to Timeline (Offset 0).")

# Launch
if cmds.window("FPSConverterWin", exists=True): cmds.deleteUI("FPSConverterWin")
ui = FPSConverterUI()
ui.setObjectName("FPSConverterWin")
ui.show()