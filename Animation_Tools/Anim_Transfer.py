import maya.cmds as cmds
import json
import os
from maya import OpenMayaUI as omui

# PySide compatibility (Maya 2025)
try:
    from PySide2 import QtWidgets  # noqa: F401
except Exception:
    try:
        from PySide6 import QtWidgets  # noqa: F401
    except Exception:
        pass


# ----------------- Helpers ------------------
def strip_namespace(name):
    return name.split(":")[-1]


def get_controls_under_group_sorted(group):
    if not group or not cmds.objExists(group):
        return []
    ctrls = []
    nodes = cmds.listRelatives(group, ad=True, type='transform', fullPath=True) or []
    nodes.append(group)
    for n in nodes:
        shapes = cmds.listRelatives(n, shapes=True, fullPath=True) or []
        if any(cmds.nodeType(s) == "nurbsCurve" for s in shapes):
            ctrls.append(n)
    return ctrls


def build_shortname_dict(ctrls):
    return {strip_namespace(c): c for c in ctrls}


def get_exportable_attributes(node):
    """
    Gathers all standard and custom attributes (like rigger finger controls)
    that an animator might interact with or key.
    """
    attrs = set()
    for a in cmds.listAttr(node, keyable=True, unlocked=True) or []: attrs.add(a)
    for a in cmds.listAttr(node, channelBox=True, unlocked=True) or []: attrs.add(a)
    for a in cmds.listAttr(node, userDefined=True, scalar=True, unlocked=True) or []: attrs.add(a)

    skip_exact = [
        "visibility", "message", "isHistoricallyInteresting", "caching", 
        "nodeState", "binMembership", "frozen", "hidden", "template"
    ]
    skip_substring = [
        "controlPoints", "uvSet", "colorSet", "drawOverride", "ghosting", 
        "ghostEnabled", "override", "boundingBox", "instObjGroups", "selectHandle", "rotateOrder"
    ]
    
    valid_attrs = []
    for a in attrs:
        if a in skip_exact:
            continue
        if any(sub in a for sub in skip_substring):
            continue
        valid_attrs.append(a)
        
    return valid_attrs


def get_frame_range():
    return int(cmds.playbackOptions(q=True, min=True)), int(cmds.playbackOptions(q=True, max=True))


def temp_json_path():
    return os.path.join(cmds.internalVar(userTmpDir=True), "_temp_anim_transfer.json")


# ----------------- Anim-layer detection ------------------
def _node_is_animlayer_blocker(node):
    try:
        nt = cmds.nodeType(node)
    except Exception:
        return False
    if not nt:
        return False
    nt_low = nt.lower()
    if nt_low == "animlayer" or nt_low.startswith("animblendnode"):
        return True
    return False


def is_under_anim_layer(ctrl):
    if not ctrl or not cmds.objExists(ctrl):
        return False
    try:
        hist = cmds.listHistory(ctrl, future=False) or []
        for node in hist:
            if _node_is_animlayer_blocker(node):
                return True
    except Exception:
        pass

    try:
        attrs = cmds.listAttr(ctrl, keyable=True, unlocked=True) or []
    except Exception:
        attrs = cmds.listAttr(ctrl, keyable=True) or []

    for a in attrs:
        plug = f"{ctrl}.{a}"
        try:
            conns = cmds.listConnections(plug, s=True, d=False) or []
        except Exception:
            conns = []
        for c in conns:
            if _node_is_animlayer_blocker(c):
                return True
    return False


def rig_has_anim_layers(rig_root):
    if not rig_root or not cmds.objExists(rig_root):
        return False
    ctrls = get_controls_under_group_sorted(rig_root)
    if not ctrls:
        return False
    for c in ctrls:
        if is_under_anim_layer(c):
            return True
    return False


# ----------------- Export ------------------
def export_anim_to_json(rig_root, filepath, controls=None, frame_range_override=None,
                        progress_bar=None, progress_offset=0, progress_scale=1.0):
    timeline_start, timeline_end = get_frame_range()
    current = cmds.currentTime(q=True)

    if frame_range_override:
        start, end = frame_range_override
        start = int(start)
        end = int(end)
    else:
        start, end = timeline_start, timeline_end

    if controls is None:
        controls = get_controls_under_group_sorted(rig_root)

    blocked = [c for c in controls if is_under_anim_layer(c)]
    if blocked:
        cmds.confirmDialog(
            title="Export Blocked",
            message="Animation Layers detected on source rig controls.\n\nBake animation first.",
            button=["OK"], icon="critical"
        )
        return 0

    data = {}
    total_ctrls = len(controls) or 1

    cmds.undoInfo(openChunk=True)
    cmds.refresh(suspend=True)
    try:
        for idx, ctrl in enumerate(controls):
            short = strip_namespace(ctrl)
            attr_data = {}

            # Gather transform and shape nodes
            nodes_to_check = [ctrl] + (cmds.listRelatives(ctrl, shapes=True, fullPath=True) or [])
            
            for n in nodes_to_check:
                if not cmds.objExists(n):
                    continue
                    
                exportable_attrs = get_exportable_attributes(n)
                
                for a in exportable_attrs:
                    if a in attr_data:
                        continue # Skip if already processed
                        
                    full = f"{n}.{a}"
                    if not cmds.objExists(full):
                        continue

                    # Check for keyframes
                    try:
                        kfs_all = cmds.keyframe(full, query=True, tc=True) or []
                    except Exception:
                        kfs_all = []
                    kfs = [k for k in kfs_all if start <= k <= end]

                    if kfs:
                        frames = sorted(set(kfs))
                        values = []
                        try:
                            values = cmds.keyframe(full, q=True, eval=True, time=(frames[0], frames[-1])) or []
                            if len(values) != len(frames):
                                values = [cmds.getAttr(full, time=f) for f in frames]
                        except Exception:
                            values = []
                            for f in frames:
                                try:
                                    values.append(cmds.getAttr(full, time=f))
                                except Exception:
                                    values.append(None)

                        # Tangent mapping
                        try:
                            all_times = cmds.keyframe(full, q=True, tc=True) or []
                            all_itan = cmds.keyTangent(full, q=True, inTangentType=True) or []
                            all_otan = cmds.keyTangent(full, q=True, outTangentType=True) or []
                            all_ia = cmds.keyTangent(full, q=True, ia=True) or []
                            all_oa = cmds.keyTangent(full, q=True, oa=True) or []
                            all_iw = cmds.keyTangent(full, q=True, iw=True) or []
                            all_ow = cmds.keyTangent(full, q=True, ow=True) or []
                            all_wt = cmds.keyTangent(full, q=True, weightedTangents=True) or []
                            is_weighted = any(all_wt) if all_wt else False
                            
                            time_map = {t: i for i, t in enumerate(all_times)}
                            
                            in_tan, out_tan, ia, oa, iw, ow = [], [], [], [], [], []
                            for f in frames:
                                i = time_map.get(f, -1)
                                if i != -1:
                                    in_tan.append(all_itan[i] if i < len(all_itan) else "auto")
                                    out_tan.append(all_otan[i] if i < len(all_otan) else "auto")
                                    ia.append(all_ia[i] if i < len(all_ia) else 0.0)
                                    oa.append(all_oa[i] if i < len(all_oa) else 0.0)
                                    iw.append(all_iw[i] if i < len(all_iw) else 1.0)
                                    ow.append(all_ow[i] if i < len(all_ow) else 1.0)
                                else:
                                    in_tan.append("auto")
                                    out_tan.append("auto")
                                    ia.append(0.0)
                                    oa.append(0.0)
                                    iw.append(1.0)
                                    ow.append(1.0)

                        except Exception:
                            in_tan, out_tan, ia, oa, iw, ow, is_weighted = [], [], [], [], [], [], False

                        attr_data[a] = {
                            "times": frames,
                            "values": values,
                            "inTangentType": in_tan,
                            "outTangentType": out_tan,
                            "inAngle": ia,
                            "outAngle": oa,
                            "inWeight": iw,
                            "outWeight": ow,
                            "isWeighted": is_weighted
                        }
                    else:
                        # Static value logic for custom/standard attributes
                        try:
                            if frame_range_override:
                                sample_time = start
                                v = cmds.getAttr(full, time=sample_time)
                                attr_data[a] = {"times": [int(sample_time)], "values": [v]}
                            else:
                                v = cmds.getAttr(full)
                                attr_data[a] = {"times": [int(current)], "values": [v]}
                        except Exception:
                            pass

            if attr_data:
                data[short] = attr_data

            if progress_bar:
                try:
                    pct_local = int((idx + 1) / float(total_ctrls) * 100)
                    scaled = int(progress_offset + pct_local * progress_scale)
                    cmds.progressBar(progress_bar, edit=True, progress=scaled)
                except Exception:
                    pass

    finally:
        cmds.refresh(suspend=False)
        cmds.undoInfo(closeChunk=True)

    try:
        with open(filepath, 'w') as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        cmds.confirmDialog(title="Export Error", message=f"Failed to write JSON: {e}", button=["OK"], icon="critical")
        return 0

    return len(controls)


# ----------------- Import ------------------
def import_anim_from_json(rig_root, filepath, expected_total=None, progress_bar=None,
                          progress_offset=0, progress_scale=1.0):
    if not os.path.exists(filepath):
        cmds.confirmDialog(title="Import Error", message="JSON file not found.", button=["OK"], icon="critical")
        return 0

    with open(filepath, 'r') as f:
        anim_data = json.load(f)

    controls = get_controls_under_group_sorted(rig_root)
    short2full = build_shortname_dict(controls)
    total = expected_total or len(anim_data) or 1

    cmds.undoInfo(openChunk=True)
    cmds.refresh(suspend=True)
    try:
        for idx, (short, attrs) in enumerate(anim_data.items()):
            if short not in short2full:
                if progress_bar:
                    try:
                        pct_local = int((idx + 1) / float(total) * 100)
                        scaled = int(progress_offset + pct_local * progress_scale)
                        cmds.progressBar(progress_bar, edit=True, progress=scaled)
                    except Exception:
                        pass
                continue
            
            ctrl = short2full[short]
            if is_under_anim_layer(ctrl):
                if progress_bar:
                    try:
                        pct_local = int((idx + 1) / float(total) * 100)
                        scaled = int(progress_offset + pct_local * progress_scale)
                        cmds.progressBar(progress_bar, edit=True, progress=scaled)
                    except Exception:
                        pass
                continue

            for a, data in attrs.items():
                full = f"{ctrl}.{a}"
                if not cmds.objExists(full):
                    continue

                times = data.get("times", []) or []
                values = data.get("values", []) or []
                in_tan = data.get("inTangentType", []) or []
                out_tan = data.get("outTangentType", []) or []
                ia = data.get("inAngle", []) or []
                oa = data.get("outAngle", []) or []
                iw = data.get("inWeight", []) or []
                ow = data.get("outWeight", []) or []
                is_weighted = data.get("isWeighted", False)

                try:
                    existing = cmds.keyframe(full, query=True, keyframeCount=True) or 0
                except Exception:
                    existing = 0
                if existing > 0:
                    try:
                        cmds.cutKey(full, clear=True)
                    except Exception:
                        pass

                if not times:
                    continue

                if len(times) == 1:
                    try:
                        cmds.setAttr(full, values[0])
                    except Exception:
                        pass
                    continue

                try:
                    cmds.setKeyframe(full, time=times, value=values)
                except Exception:
                    for t, v in zip(times, values):
                        try:
                            cmds.setKeyframe(full, time=t, value=v)
                        except Exception:
                            pass
                
                if is_weighted:
                    try:
                        cmds.keyTangent(full, edit=True, weightedTangents=True)
                    except Exception:
                        pass

                for i, t in enumerate(times):
                    it = in_tan[i] if i < len(in_tan) else "auto"
                    ot = out_tan[i] if i < len(out_tan) else "auto"

                    try:
                        cmds.keyTangent(full, e=True, time=(t, t), inTangentType=it, outTangentType=ot)
                    except Exception:
                        pass

                    kwargs = {}
                    if it == "fixed" and i < len(ia):
                        kwargs["ia"] = ia[i]
                        if is_weighted and i < len(iw): kwargs["iw"] = iw[i]
                    if ot == "fixed" and i < len(oa):
                        kwargs["oa"] = oa[i]
                        if is_weighted and i < len(ow): kwargs["ow"] = ow[i]

                    if kwargs:
                        try:
                            cmds.keyTangent(full, e=True, time=(t, t), **kwargs)
                        except Exception:
                            pass

            if progress_bar:
                try:
                    pct_local = int((idx + 1) / float(total) * 100)
                    scaled = int(progress_offset + pct_local * progress_scale)
                    cmds.progressBar(progress_bar, edit=True, progress=scaled)
                except Exception:
                    pass

            if idx % 5 == 0:
                try:
                    cmds.refresh()
                except Exception:
                    pass
    finally:
        cmds.refresh(suspend=False)
        cmds.undoInfo(closeChunk=True)

    try:
        cmds.currentTime(cmds.currentTime(q=True), edit=True)
    except Exception:
        pass

# ----------------- UI and Launch ------------------
def set_selected_to_field(field):
    sel = cmds.ls(sl=True, type='transform') or []
    if not sel:
        return
    txt = ','.join(sel)
    try:
        HIGHLIGHT_COLOR = (0.95, 0.95, 0.55) 
        cmds.textField(field, edit=True, text=txt, bgc=HIGHLIGHT_COLOR)
    except Exception:
        try:
            cmds.textField(field, edit=True, text=txt)
        except Exception:
            pass

FAST_SELECTED_CONTROLS = []

def pick_fast_controls():
    global FAST_SELECTED_CONTROLS
    FAST_SELECTED_CONTROLS = cmds.ls(sl=True, type='transform') or []
    label = f"{len(FAST_SELECTED_CONTROLS)} selected" if FAST_SELECTED_CONTROLS else "None"
    try:
        HIGHLIGHT_COLOR = (0.95, 0.95, 0.55) 
        DEFAULT_COLOR = (0.94, 0.94, 0.94)
        bg = HIGHLIGHT_COLOR if FAST_SELECTED_CONTROLS else DEFAULT_COLOR
        cmds.textField("fastOldRigField", edit=True, text=label, bgc=bg)
    except Exception:
        pass

def toggle_range_enable(start_field, end_field, state):
    try:
        cmds.intField(start_field, edit=True, enable=bool(state))
        cmds.intField(end_field, edit=True, enable=bool(state))
    except Exception:
        pass

def run_full_transfer(*_):
    old = cmds.textField("fullOldRigField", query=True, text=True)
    new = cmds.textField("fullNewRigField", query=True, text=True)

    if not old or not new:
        cmds.warning("Please pick both OLD and NEW rig roots.")
        return

    if rig_has_anim_layers(old):
        cmds.confirmDialog(
            title="Animation Layer Found",
            message=f"Animation Layers found on OLD rig: {old}\n\nPlease bake or remove them first.",
            button=["OK"], icon="critical"
        )
        return

    if rig_has_anim_layers(new):
        cmds.confirmDialog(
            title="Animation Layer Found",
            message=f"Animation Layers found on NEW rig: {new}\n\nPlease bake or remove them first.",
            button=["OK"], icon="critical"
        )
        return

    frame_range = None
    try:
        if cmds.checkBox("fullUseRangeCB", q=True, value=True):
            frame_range = (
                int(cmds.intField("fullStartFrame", q=True, value=True)),
                int(cmds.intField("fullEndFrame", q=True, value=True))
            )
    except Exception:
        frame_range = None

    path = temp_json_path()
    try:
        cmds.progressBar("fullProgressBar", edit=True, progress=0, backgroundColor=(0.6, 0.6, 0.6))
    except Exception:
        pass

    count = export_anim_to_json(old, path, controls=None, frame_range_override=frame_range,
                                progress_bar="fullProgressBar", progress_offset=0, progress_scale=0.5)
    if count:
        import_anim_from_json(new, path, expected_total=count, progress_bar="fullProgressBar",
                                progress_offset=50, progress_scale=0.5)
        try:
            cmds.progressBar("fullProgressBar", edit=True, progress=100)
        except Exception:
            pass
        cmds.confirmDialog(title="Transfer Done", message="Full Animation Transfer Completed.", button=["OK"], icon="information")

def run_fast_transfer(*_):
    new = cmds.textField("fastNewRigField", query=True, text=True)

    if not FAST_SELECTED_CONTROLS or not new:
        cmds.warning("Pick source controls (select + Pick) and target rig.")
        return

    blocked_sel = [c for c in FAST_SELECTED_CONTROLS if is_under_anim_layer(c)]
    if blocked_sel:
        cmds.confirmDialog(
            title="Animation Layer Found",
            message="Animation Layers found on selected source controls:\n\n" + "\n".join(blocked_sel) + "\n\nPlease bake them first.",
            button=["OK"], icon="critical"
        )
        return

    if rig_has_anim_layers(new):
        cmds.confirmDialog(
            title="Animation Layer Found",
            message=f"Animation Layers found on NEW rig: {new}\n\nPlease bake or remove them first.",
            button=["OK"], icon="critical"
        )
        return

    frame_range = None
    try:
        if cmds.checkBox("fastUseRangeCB", q=True, value=True):
            frame_range = (
                int(cmds.intField("fastStartFrame", q=True, value=True)),
                int(cmds.intField("fastEndFrame", q=True, value=True))
            )
    except Exception:
        frame_range = None

    path = temp_json_path()
    try:
        cmds.progressBar("fastProgressBar", edit=True, progress=0, backgroundColor=(0.6, 0.6, 0.6))
    except Exception:
        pass

    count = export_anim_to_json(None, path, controls=FAST_SELECTED_CONTROLS, frame_range_override=frame_range,
                                progress_bar="fastProgressBar", progress_offset=0, progress_scale=0.5)
    if count:
        import_anim_from_json(new, path, expected_total=count, progress_bar="fastProgressBar",
                              progress_offset=50, progress_scale=0.5)
        try:
            cmds.progressBar("fastProgressBar", edit=True, progress=100)
        except Exception:
            pass
        cmds.confirmDialog(title="Transfer Done", message="Selected Controls Transfer Completed.", button=["OK"], icon="information")

def dual_anim_transfer_ui():
    if cmds.window("dualAnimTransferWin", exists=True):
        try:
            cmds.deleteUI("dualAnimTransferWin")
        except Exception:
            pass

    win = cmds.window("dualAnimTransferWin", title="Dual Animation Transfer Tool", widthHeight=(460, 480))
    tabs = cmds.tabLayout(innerMarginWidth=8, innerMarginHeight=8, parent=win)

    # --- Full Transfer Tab ---
    full_tab = cmds.columnLayout(adj=True, rs=6, parent=tabs)
    cmds.frameLayout(label="Full Transfer (All Controls)", collapsable=False, marginHeight=6, parent=full_tab)
    cmds.rowLayout(nc=2, adj=1)
    cmds.textField("fullOldRigField", width=320, text="select the old rig group in outliner", editable=False, bgc=(0.94, 0.94, 0.94), ann="Pick the OLD rig root from Outliner")
    cmds.button(label="Pick", width=90, command=lambda *_: set_selected_to_field("fullOldRigField"))
    cmds.setParent("..")

    cmds.rowLayout(nc=2, adj=1)
    cmds.textField("fullNewRigField", width=320, text="select the new rig group in outliner", editable=False, bgc=(0.94, 0.94, 0.94), ann="Pick the NEW rig root from Outliner")
    cmds.button(label="Pick", width=90, command=lambda *_: set_selected_to_field("fullNewRigField"))
    cmds.setParent("..")

    default_start, default_end = get_frame_range()
    cmds.checkBox("fullUseRangeCB", label="Use Frame Range", value=False, changeCommand=lambda v: toggle_range_enable("fullStartFrame", "fullEndFrame", v))
    cmds.rowLayout("fullRangeRow", nc=2, adj=1, columnWidth2=(205, 205), columnAttach2=("both", "both"), visible=True, parent=full_tab)
    cmds.intField("fullStartFrame", value=int(default_start), enable=False, ann="Start Frame")
    cmds.intField("fullEndFrame", value=int(default_end), enable=False, ann="End Frame")
    cmds.setParent("..")

    cmds.separator(height=6, style='in')
    cmds.progressBar("fullProgressBar", maxValue=100, width=420, height=14)
    cmds.button(label="Transfer Full Animation", height=36, bgc=(0.34, 0.72, 0.30), command=run_full_transfer)
    cmds.setParent("..")
    cmds.setParent("..")

    # --- Fast Transfer Tab ---
    fast_tab = cmds.columnLayout(adj=True, rs=6, parent=tabs)
    cmds.frameLayout(label="Fast Transfer (Selected Controls)", collapsable=False, marginHeight=6, parent=fast_tab)
    cmds.rowLayout(nc=2, adj=1)
    cmds.textField("fastOldRigField", width=320, text="select the old rig controls and add", editable=False, bgc=(0.94, 0.94, 0.94), ann="Select controls then press Pick")
    cmds.button(label="Pick", width=90, command=lambda *_: pick_fast_controls())
    cmds.setParent("..")

    cmds.rowLayout(nc=2, adj=1)
    cmds.textField("fastNewRigField", width=320, text="select the new rig group in outliner", editable=False, bgc=(0.94, 0.94, 0.94), ann="Pick the NEW rig root from Outliner")
    cmds.button(label="Pick", width=90, command=lambda *_: set_selected_to_field("fastNewRigField"))
    cmds.setParent("..")

    cmds.checkBox("fastUseRangeCB", label="Use Frame Range", value=False, changeCommand=lambda v: toggle_range_enable("fastStartFrame", "fastEndFrame", v))
    cmds.rowLayout("fastRangeRow", nc=2, adj=1, columnWidth2=(205, 205), columnAttach2=("both", "both"), visible=True, parent=fast_tab)
    cmds.intField("fastStartFrame", value=int(default_start), enable=False, ann="Start Frame")
    cmds.intField("fastEndFrame", value=int(default_end), enable=False, ann="End Frame")
    cmds.setParent("..")

    cmds.separator(height=6, style='in')
    cmds.progressBar("fastProgressBar", maxValue=100, width=420, height=14)
    cmds.button(label="Transfer Selected Controls", height=36, bgc=(0.22, 0.60, 0.95), command=run_fast_transfer)
    cmds.setParent("..")
    cmds.setParent("..")

    cmds.tabLayout(tabs, edit=True, tabLabel=[(full_tab, "All Controls"), (fast_tab, "Selected Controls")])
    cmds.showWindow(win)

try:
    dual_anim_transfer_ui()
except Exception:
    pass