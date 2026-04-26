```
import maya.cmds as cmds
import json
import os
import maya.mel as mel
from functools import partial

WINDOW_NAME = "QuickSelectUI"
EDIT_WIN_NAME = "QuickSelect_EditWin"
DATA_FILE = os.path.join(cmds.internalVar(userAppDir=True), "quick_select_settings_v4.json")

# 1. UPDATED: Expanded to 30 Colors
COLOR_PRESETS = [
    (0.25, 0.25, 0.25), (0.8, 0.8, 0.8), (0.8, 0.2, 0.2), (0.9, 0.5, 0.1), (0.9, 0.9, 0.2),
    (0.2, 0.7, 0.3), (0.2, 0.4, 0.9), (0.6, 0.3, 0.8), (0.5, 0.3, 0.2), (0.1, 0.1, 0.1),
    (0.1, 0.8, 0.8), (0.9, 0.1, 0.6), (0.5, 0.8, 0.1), (0.1, 0.2, 0.6), (0.6, 0.1, 0.1),
    (0.2, 0.6, 0.6), (0.8, 0.6, 0.8), (0.4, 0.2, 0.0), (1.0, 0.6, 0.0), (0.3, 0.0, 0.4),
    (0.4, 0.7, 0.9), (0.8, 0.9, 0.4), (0.9, 0.3, 0.4), (0.3, 0.8, 0.5), (0.7, 0.4, 0.9),
    (0.9, 0.4, 0.2), (0.2, 0.9, 0.5), (0.6, 0.6, 0.9), (0.9, 0.6, 0.6), (0.7, 0.8, 0.5)
]

DEFAULT_DATA = {
    f"Slot_{i}": {"label": "EMPTY SLOT", "objects": [], "color": (0.2, 0.2, 0.2)} for i in range(1, 16)
}

class QuickSelectTool:
    def __init__(self):
        self.assign_mode = False
        self.buttons = {}
        self.edit_name_field = None
        self.assign_btn_ui = None 
        self.copied_values = {} 
        self.data = self.load_data()
        self.create_ui()

    def load_data(self):
        data = json.loads(json.dumps(DEFAULT_DATA))
        if os.path.exists(DATA_FILE):
            try:
                with open(DATA_FILE, "r") as f:
                    raw = json.load(f)
                    for k, v in raw.items():
                        if k in data: 
                            data[k].update(v)
                            if "color" in data[k]:
                                data[k]["color"] = tuple(data[k]["color"])
            except: pass
        return data

    def save_data(self):
        data_to_save = {}
        for k, v in self.data.items():
            data_to_save[k] = {
                "label": v.get("label", "EMPTY SLOT"),
                "objects": v.get("objects", []),
                "color": list(v.get("color", (0.2, 0.2, 0.2)))
            }
        try:
            with open(DATA_FILE, "w") as f:
                json.dump(data_to_save, f, indent=4)
        except Exception as e:
            cmds.warning(f"Failed saving settings: {e}")

    def refresh_button(self, key):
        if key in self.buttons and cmds.iconTextButton(self.buttons[key], q=True, exists=True):
            lbl = self.data[key].get("label", "EMPTY SLOT").upper()
            col = self.data[key].get("color", (0.2, 0.2, 0.2))
            cmds.iconTextButton(self.buttons[key], e=True, label=lbl, bgc=col)

    def on_drag(self, key, dragControl, x, y, modifiers):
        return [key]

    def on_drop(self, target_key, dragControl, dropControl, messages, x, y, modifiers):
        if not messages: return
        source_key = messages[0]
        if source_key == target_key: return 
        temp_data = self.data[source_key].copy()
        self.data[source_key] = self.data[target_key].copy()
        self.data[target_key] = temp_data
        self.save_data()
        self.refresh_button(source_key)
        self.refresh_button(target_key)

    def copy_keys(self, *args):
        sel = cmds.ls(sl=True)
        if not sel: return
        self.copied_values = {}
        for obj in sel:
            attrs = cmds.listAttr(obj, keyable=True)
            if attrs:
                obj_data = {}
                for attr in attrs:
                    try:
                        val = cmds.getAttr(f"{obj}.{attr}")
                        obj_data[attr] = val
                    except: continue
                self.copied_values[obj] = obj_data
        cmds.inViewMessage(amg="Values Stored in Memory", pos="midCenterTop", fade=True)

    def paste_keys(self, *args):
        if not self.copied_values:
            cmds.warning("No values copied! Copy something first.")
            return
        sel = cmds.ls(sl=True)
        if not sel: return
        curr_t = cmds.currentTime(q=True)
        for obj in sel:
            data_source = self.copied_values.get(obj)
            if not data_source:
                data_source = list(self.copied_values.values())[0]
            for attr, val in data_source.items():
                try:
                    cmds.setAttr(f"{obj}.{attr}", val)
                    cmds.setKeyframe(obj, attribute=attr, time=curr_t)
                except: continue
        cmds.inViewMessage(amg=f"Values Pasted at Frame {int(curr_t)}", pos="midCenterTop", fade=True)

    def delete_keys(self, *args):
        sel = cmds.ls(sl=True)
        if not sel:
            return

        gPlayBackSlider = mel.eval('$tmpVar=$gPlayBackSlider')
        if cmds.timeControl(gPlayBackSlider, q=True, rangeVisible=True):
            time_range = cmds.timeControl(gPlayBackSlider, q=True, rangeArray=True)
            cmds.cutKey(sel, time=(time_range[0], time_range[1] - 0.01), clear=True)
            cmds.inViewMessage(amg=f"Deleted Keys in Range: {time_range[0]} to {time_range[1]}", pos="midCenterTop", fade=True)
        elif cmds.keyframe(sel, q=True, sl=True):
            cmds.cutKey(sel, animation="keys", clear=True)
            cmds.inViewMessage(amg="Deleted Selected Keys", pos="midCenterTop", fade=True)
        else:
            curr_t = cmds.currentTime(q=True)
            cmds.cutKey(sel, time=(curr_t, curr_t), clear=True)
            cmds.inViewMessage(amg=f"Deleted Key: Frame {int(curr_t)}", pos="midCenterTop", fade=True)

    def on_button_click(self, key, *args):
        if self.assign_mode:
            sel = cmds.ls(sl=True, long=True)
            if sel:
                self.data[key]["objects"] = sel
                if self.data[key]["label"] == "EMPTY SLOT":
                    raw_name = sel[0].split('|')[-1].split(':')[-1]
                    clean_name = raw_name
                    suffixes = ['_ctrl', '_anim', '_crv', '_curve', 'ctrl', 'anim']
                    for s in suffixes:
                        if clean_name.lower().endswith(s):
                            clean_name = clean_name[:-len(s)].rstrip('_')
                            break
                    self.data[key]["label"] = clean_name
                    self.data[key]["color"] = (0.2, 0.4, 0.9)
                self.save_data()
                self.refresh_button(key)
                cmds.inViewMessage(amg=f"Saved: <hl>{self.data[key]['label']}</hl>", pos="midCenterTop", fade=True)
            return
        if key in self.data:
            targets = [n for n in self.data[key].get("objects", []) if cmds.objExists(n)]
            if not targets:
                for n in self.data[key].get("objects", []):
                    leaf = n.split("|")[-1].split(":")[-1]
                    found = cmds.ls(f"*:{leaf}") or cmds.ls(leaf)
                    if found: targets.extend(found)
            
            if targets: 
                # 2. UPDATED: Ctrl+Click modifier detection for multiple selections
                mods = cmds.getModifiers()
                if (mods & 4) or (mods & 1):  # 4 is Ctrl, 1 is Shift
                    cmds.select(targets, add=True)
                else:
                    cmds.select(targets, replace=True)

    def add_to_slot(self, key, *args):
        sel = cmds.ls(sl=True, long=True)
        if not sel: return
        current = self.data[key].get("objects", [])
        for obj in sel:
            if obj not in current: current.append(obj)
        self.data[key]["objects"] = current
        self.save_data()
        cmds.inViewMessage(amg=f"Added objects", pos="midCenterTop", fade=True)

    def remove_from_slot(self, key, *args):
        sel = cmds.ls(sl=True, long=True)
        if not sel: return
        current = self.data[key].get("objects", [])
        self.data[key]["objects"] = [o for o in current if o not in sel]
        self.save_data()
        cmds.inViewMessage(amg=f"Removed objects", pos="midCenterTop", fade=True)

    def clear_single_slot(self, key, *args):
        self.data[key] = {"label": "EMPTY SLOT", "objects": [], "color": (0.2, 0.2, 0.2)}
        self.save_data()
        self.refresh_button(key)

    def toggle_assign_mode(self, *args):
        self.assign_mode = not self.assign_mode
        if self.assign_btn_ui and cmds.button(self.assign_btn_ui, q=True, exists=True):
            bg = (0.8, 0.1, 0.1) if self.assign_mode else (0.25, 0.25, 0.25)
            lbl = "ASSIGN: ON" if self.assign_mode else "ASSIGN"
            cmds.button(self.assign_btn_ui, e=True, bgc=bg, label=lbl)

    def on_double_click(self, key, *args):
        if cmds.window(EDIT_WIN_NAME, exists=True): cmds.deleteUI(EDIT_WIN_NAME)
        # Increased height from 220 to 280 to accommodate 30 colors comfortably
        cmds.window(EDIT_WIN_NAME, title="Edit Slot", w=220, h=280, toolbox=True, sizeable=False)
        cmds.columnLayout(adj=True, rs=6, m=8)
        current_label = self.data[key].get("label", "")
        if current_label == "EMPTY SLOT": current_label = ""
        self.edit_name_field = cmds.textField(text=current_label)
        cmds.gridLayout(nc=5, cw=40, ch=30)
        for col in COLOR_PRESETS:
            cmds.button(label="", bgc=col, c=partial(self.apply_edit, key, col))
        cmds.setParent("..")
        cmds.button(label="Save & Close", h=30, c=partial(self.apply_edit, key, None))
        cmds.showWindow(EDIT_WIN_NAME)

    def apply_edit(self, key, color, *args):
        if self.edit_name_field:
            new_label = cmds.textField(self.edit_name_field, q=True, text=True).strip()
            self.data[key]["label"] = new_label if new_label else "EMPTY SLOT"
        if color: self.data[key]["color"] = color
        self.save_data()
        self.refresh_button(key)
        if cmds.window(EDIT_WIN_NAME, exists=True): cmds.deleteUI(EDIT_WIN_NAME)

    def quick_btn(self, key):
        stored = self.data.get(key, {})
        lbl = stored.get("label", "EMPTY SLOT").upper()
        cl = stored.get("color", (0.2, 0.2, 0.2))
        btn = cmds.iconTextButton(style='textOnly', label=lbl, w=80, h=35, bgc=cl,
                                 c=partial(self.on_button_click, key),
                                 dcc=partial(self.on_double_click, key),
                                 dgc=partial(self.on_drag, key),
                                 dpc=partial(self.on_drop, key))
        menu = cmds.popupMenu(parent=btn)
        cmds.menuItem(label="Add Selected", command=partial(self.add_to_slot, key))
        cmds.menuItem(label="Remove Selected", command=partial(self.remove_from_slot, key))
        cmds.menuItem(divider=True)
        cmds.menuItem(label="Clear Slot", command=partial(self.clear_single_slot, key))
        self.buttons[key] = btn
        return btn

    def clear_all(self, *args):
        if cmds.confirmDialog(title='Reset All', message='Wipe ALL?', button=['Yes','Cancel']) == 'Yes':
            if os.path.exists(DATA_FILE): os.remove(DATA_FILE)
            self.data = json.loads(json.dumps(DEFAULT_DATA))
            self.create_ui()

    # 3. UPDATED: Clear empty slots function
    def clear_empty_slots(self, *args):
        changed = False
        for key in self.data.keys():
            if self.data[key]["label"] == "EMPTY SLOT":
                continue
                
            targets = [n for n in self.data[key].get("objects", []) if cmds.objExists(n)]
            if not targets:
                for n in self.data[key].get("objects", []):
                    leaf = n.split("|")[-1].split(":")[-1]
                    found = cmds.ls(f"*:{leaf}") or cmds.ls(leaf)
                    if found: targets.extend(found)
                    
            if not targets: 
                self.data[key] = {"label": "EMPTY SLOT", "objects": [], "color": (0.2, 0.2, 0.2)}
                self.refresh_button(key)
                changed = True
                
        if changed:
            self.save_data()
            cmds.inViewMessage(amg="Cleared Empty Slots", pos="midCenterTop", fade=True)
        else:
            cmds.inViewMessage(amg="No Empty Slots Found", pos="midCenterTop", fade=True)

    def create_ui(self):
        if cmds.workspaceControl(WINDOW_NAME, exists=True):
            cmds.deleteUI(WINDOW_NAME)
        
        cmds.workspaceControl(WINDOW_NAME, label="Quick Select", floating=True)
        main = cmds.columnLayout(adj=True, bgc=(0.12, 0.12, 0.12), m=6)
        
        cmds.rowColumnLayout(nc=4, cw=[(1, 98), (2, 48), (3, 48), (4, 48)], cs=[(2, 1), (3, 1), (4, 1)])
        self.assign_btn_ui = cmds.button(label="ASSIGN", h=45, bgc=(0.25, 0.25, 0.25), c=self.toggle_assign_mode)
        cmds.button(label="COPY", h=45, bgc=(0.3, 0.4, 0.5), c=self.copy_keys)
        cmds.button(label="PASTE", h=45, bgc=(0.4, 0.4, 0.3), c=self.paste_keys)
        cmds.button(label="DEL", h=45, bgc=(0.5, 0.3, 0.3), c=self.delete_keys)
        cmds.setParent("..")
        
        cmds.separator(h=8, style="none")
        
        cmds.rowColumnLayout(nc=3, cw=[(1, 81), (2, 81), (3, 81)], cs=[(2, 1), (3, 1)], rs=[(1, 4)])
        for i in range(1, 16):
            self.quick_btn(f"Slot_{i}")
        
        cmds.setParent(main)
        cmds.separator(h=8, style="none")
        
        # 3. UPDATED: Side-by-side layout for Clear Empty and Reset All
        cmds.rowColumnLayout(nc=2, cw=[(1, 122), (2, 122)], cs=[(2, 1)])
        cmds.button(label="CLEAR EMPTY", bgc=(0.4, 0.3, 0.1), h=22, c=self.clear_empty_slots)
        cmds.button(label="RESET ALL", bgc=(0.3, 0.1, 0.1), h=22, c=self.clear_all)
        cmds.setParent("..")

QuickSelectTool()
```