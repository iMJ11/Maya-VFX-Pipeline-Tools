import maya.cmds as cmds
from functools import partial

workspace_name = "TransformTransferWorkspace"

# If an older instance exists, remove it so we start clean
if cmds.workspaceControl(workspace_name, exists=True):
    try:
        cmds.deleteUI(workspace_name, control=True)
    except Exception:
        pass

# Global lists
_target_list = []
_source_list = []
_bulk_source_list = []
_bulk_target_list = []

# Validate transform node
def is_valid_transform(obj):
    return cmds.objExists(obj) and cmds.nodeType(obj) == 'transform'

# Update scroll list
def update_scroll(name, items):
    # ensure the control exists before editing
    if not cmds.control(name, exists=True) and not cmds.textScrollList(name, exists=True):
        return
    try:
        cmds.textScrollList(name, edit=True, removeAll=True)
        if items:
            cmds.textScrollList(name, edit=True, append=items)
    except Exception:
        pass

    if name == "bulkSourceScroll" and cmds.text("bulkSourceLabel", exists=True):
        cmds.text("bulkSourceLabel", edit=True, label=f"Source Models ({len(items)})")
    elif name == "bulkTargetScroll" and cmds.text("bulkTargetLabel", exists=True):
        cmds.text("bulkTargetLabel", edit=True, label=f"Target Models ({len(items)})")

# Toggle custom field visibility
def update_custom_name_field_visibility(*args):
    if not cmds.optionMenu("naming_mode_menu", exists=True):
        return
    current = cmds.optionMenu("naming_mode_menu", query=True, value=True)
    is_custom = (current == "Custom")
    if cmds.textField("custom_base_name_field", exists=True):
        cmds.textField("custom_base_name_field", edit=True, visible=is_custom, enable=is_custom)

# Add selection
def add_selected(target, *_):
    selection = cmds.ls(selection=True, long=True) or []
    if not selection:
        cmds.warning("Select at least one object.")
        return
    lists = {
        "target": (_target_list, "targetScroll"),
        "source": (_source_list, "sourceScroll"),
        "bulk_source": (_bulk_source_list, "bulkSourceScroll"),
        "bulk_target": (_bulk_target_list, "bulkTargetScroll")
    }
    lst, scroll = lists[target]
    for obj in selection:
        if obj not in lst and is_valid_transform(obj):
            lst.append(obj)
    update_scroll(scroll, lst)

# Remove selection
def remove_selected(target, *_):
    lists = {
        "target": (_target_list, "targetScroll"),
        "source": (_source_list, "sourceScroll"),
        "bulk_source": (_bulk_source_list, "bulkSourceScroll"),
        "bulk_target": (_bulk_target_list, "bulkTargetScroll")
    }
    lst, scroll = lists[target]
    if not cmds.textScrollList(scroll, exists=True):
        return
    selected = cmds.textScrollList(scroll, query=True, selectItem=True) or []
    for obj in selected:
        if obj in lst:
            lst.remove(obj)
    update_scroll(scroll, lst)

# Match transform attributes
def match_transform(source, target, do_translate, do_rotate, do_scale):
    for attr, enabled in zip(["translate", "rotate", "scale"], [do_translate, do_rotate, do_scale]):
        if enabled:
            for axis in "XYZ":
                try:
                    val = cmds.getAttr(f"{source}.{attr}{axis}")
                    cmds.setAttr(f"{target}.{attr}{axis}", val)
                except Exception as e:
                    cmds.warning(f"Could not set {attr}{axis} from {source} to {target}: {e}")

# Process single to multiple
def process_single(*_):
    if not _source_list or not _target_list:
        cmds.warning("Both source and target lists must be populated.")
        return

    do_translate = cmds.checkBox("chk_translate_tab1", query=True, value=True)
    do_rotate = cmds.checkBox("chk_rotate_tab1", query=True, value=True)
    do_scale = cmds.checkBox("chk_scale_tab1", query=True, value=True)
    mode = cmds.optionMenu("naming_mode_menu", query=True, value=True)
    base = cmds.textField("custom_base_name_field", query=True, text=True) if cmds.textField("custom_base_name_field", exists=True) else ""

    source = _source_list[0]
    total = len(_target_list)
    count = 0

    cmds.progressWindow(title="Processing", progress=0, max=total or 1, status='Duplicating...', isInterruptable=False)

    for i, target in enumerate(_target_list):
        if not (is_valid_transform(source) and is_valid_transform(target)):
            cmds.progressWindow(edit=True, step=1)
            continue

        # Determine new name based on dropdown
        if mode == "Target Name":
            new_name = target.split('|')[-1]
        elif mode == "Source Name":
            new_name = f"{source.split('|')[-1]}_{i+1}"
        else:
            if not base.strip():
                cmds.warning("Custom base name is empty.")
                cmds.progressWindow(endProgress=True)
                return
            new_name = f"{base.strip()}_{i+1}"

        try:
            dup = cmds.duplicate(source, returnRootsOnly=True)[0]
            dup = cmds.rename(dup, new_name)
            match_transform(target, dup, do_translate, do_rotate, do_scale)
            count += 1
        except Exception as e:
            cmds.warning(f"{target} failed: {e}")

        cmds.progressWindow(edit=True, step=1)

    cmds.progressWindow(endProgress=True)
    cmds.inViewMessage(amg=f'<hl>{count} matched</hl>', pos='topCenter', fade=True)
    cmds.confirmDialog(title="Done", message=f"{count} objects processed.", button=["OK"])

# Process bulk match
def process_bulk(*_):
    if not _bulk_source_list or not _bulk_target_list:
        cmds.warning("Both source and target lists must be filled.")
        return

    t = cmds.checkBox("chk_translate", query=True, value=True)
    r = cmds.checkBox("chk_rotate", query=True, value=True)
    s = cmds.checkBox("chk_scale", query=True, value=True)
    by_name = cmds.checkBox("chk_byname", query=True, value=True)

    matched = 0
    if by_name:
        src_map = {obj.split('|')[-1]: obj for obj in _bulk_source_list}
        tgt_map = {obj.split('|')[-1]: obj for obj in _bulk_target_list}
        common_names = set(src_map.keys()) & set(tgt_map.keys())
        for name in common_names:
            match_transform(src_map[name], tgt_map[name], t, r, s)
            matched += 1
    else:
        for src, tgt in zip(_bulk_source_list, _bulk_target_list):
            match_transform(src, tgt, t, r, s)
            matched += 1

    cmds.inViewMessage(amg=f'<hl>{matched} matched</hl>', pos='topCenter', fade=True)
    cmds.confirmDialog(title="Done", message=f"{matched} pairs matched.", button=["OK"])

# Create the UI inside a workspaceControl so it can float and be docked later
def show_workspace(floating=True, width=540, height=520):
    # delete existing control if present
    if cmds.workspaceControl(workspace_name, exists=True):
        try:
            cmds.deleteUI(workspace_name, control=True)
        except Exception:
            pass

    # Create the workspaceControl. floating=True will make it open as a floating window.
    try:
        cmds.workspaceControl(workspace_name,
                              label="Transform Transfer Tool",
                              retain=False,
                              floating=floating,
                              width=width,
                              height=height,
                              uiScript="")  # uiScript empty - we'll build UI now with parent

        # Build UI directly parented to workspace control so docking works correctly
        cmds.columnLayout(adjustableColumn=True, parent=workspace_name)
        tabs = cmds.tabLayout(innerMarginWidth=8, innerMarginHeight=8, parent=workspace_name)

        # --- Tab 1: Single → Multiple ---
        cmds.setParent(tabs)
        tab1 = cmds.columnLayout(adjustableColumn=True, rowSpacing=10)
        cmds.text("Single Source to Many Targets", font="boldLabelFont")
        cmds.rowLayout(nc=2, adjustableColumn=2)

        # Target List
        cmds.columnLayout(adjustableColumn=True)
        cmds.text("Target Models")
        cmds.textScrollList("targetScroll", height=140)
        cmds.rowLayout(nc=2)
        cmds.button(label="Add Selected", w=120, command=partial(add_selected, "target"))
        cmds.button(label="Remove", w=120, command=partial(remove_selected, "target"))
        cmds.setParent('..'); cmds.setParent('..')

        # Source List
        cmds.columnLayout(adjustableColumn=True)
        cmds.text("Source Model")
        cmds.textScrollList("sourceScroll", height=140)
        cmds.rowLayout(nc=2)
        cmds.button(label="Add Selected", w=120, command=partial(add_selected, "source"))
        cmds.button(label="Remove", w=120, command=partial(remove_selected, "source"))
        cmds.setParent('..'); cmds.setParent('..')

        cmds.setParent('..')
        cmds.separator(h=8, style='in')

        # Toggles + Naming Mode
        cmds.rowLayout(nc=6, columnAlign=(1, 'left'), columnAttach=[(1, 'both', 5)], adjustableColumn=5)
        cmds.checkBox("chk_translate_tab1", label="Translate", value=True)
        cmds.checkBox("chk_rotate_tab1", label="Rotate", value=True)
        cmds.checkBox("chk_scale_tab1", label="Scale", value=True)

        cmds.optionMenu("naming_mode_menu", width=180, changeCommand=update_custom_name_field_visibility)
        cmds.menuItem(label="Source Name")
        cmds.menuItem(label="Target Name")
        cmds.menuItem(label="Custom")

        cmds.textField("custom_base_name_field", width=140, visible=False, enable=False)
        cmds.setParent('..')
        cmds.separator(h=8, style='in')

        # Clear + Process (wider buttons and enough height so not clipped)
        cmds.rowLayout(nc=2, columnWidth2=(260, 260), columnAttach=[(1,'both',5),(2,'both',5)])
        cmds.button(label="Clear Lists", h=42, w=260, command=lambda *_: [
            _target_list.clear(), update_scroll("targetScroll", []),
            _source_list.clear(), update_scroll("sourceScroll", [])
        ])
        cmds.button(label="Process", h=42, w=260, bgc=(0.3, 0.6, 0.3), command=process_single)
        cmds.setParent('..')

        # --- Tab 2: Bulk Match ---
        cmds.setParent(tabs)
        tab2 = cmds.columnLayout(adjustableColumn=True, rowSpacing=10)
        cmds.text("Bulk Match by Name or Order", font="boldLabelFont")
        cmds.rowLayout(nc=2, adjustableColumn=2)

        # Bulk Source
        cmds.columnLayout(adjustableColumn=True)
        cmds.text("bulkSourceLabel", label="Source Models (0)")
        cmds.textScrollList("bulkSourceScroll", height=140)
        cmds.rowLayout(nc=2)
        cmds.button(label="Add Selected", w=120, command=partial(add_selected, "bulk_source"))
        cmds.button(label="Remove", w=120, command=partial(remove_selected, "bulk_source"))
        cmds.setParent('..'); cmds.setParent('..')

        # Bulk Target
        cmds.columnLayout(adjustableColumn=True)
        cmds.text("bulkTargetLabel", label="Target Models (0)")
        cmds.textScrollList("bulkTargetScroll", height=140)
        cmds.rowLayout(nc=2)
        cmds.button(label="Add Selected", w=120, command=partial(add_selected, "bulk_target"))
        cmds.button(label="Remove", w=120, command=partial(remove_selected, "bulk_target"))
        cmds.setParent('..'); cmds.setParent('..')

        cmds.setParent('..')
        cmds.separator(h=10, style='in')

        # Toggles aligned with Tab 1
        cmds.rowLayout(nc=6, columnAlign=(1, 'left'), columnAttach=[(1, 'both', 5)], adjustableColumn=5)
        cmds.checkBox("chk_translate", label="Translate", value=True)
        cmds.checkBox("chk_rotate", label="Rotate", value=True)
        cmds.checkBox("chk_scale", label="Scale", value=True)
        cmds.separator(style='none', width=32)
        cmds.checkBox("chk_byname", label="Match By Name", value=True)
        cmds.setParent('..')

        cmds.separator(h=9, style='in')

        # Clear + Process (bulk)
        cmds.rowLayout(nc=2, columnWidth2=(260, 260), columnAttach=[(1,'both',5),(2,'both',5)])
        cmds.button(label="Clear Lists", h=42, w=260, command=lambda *_: [
            _bulk_source_list.clear(), update_scroll("bulkSourceScroll", []),
            _bulk_target_list.clear(), update_scroll("bulkTargetScroll", [])
        ])
        cmds.button(label="Process", h=42, w=260, bgc=(0.3, 0.6, 0.3), command=process_bulk)
        cmds.setParent('..')

        # Finalize tabs
        cmds.tabLayout(tabs, edit=True, tabLabel=[(tab1, "Single → Multiple"), (tab2, "Bulk Match")])

        # Initialize naming menu and custom field
        if cmds.optionMenu("naming_mode_menu", exists=True):
            cmds.optionMenu("naming_mode_menu", edit=True, value="Target Name")
        update_custom_name_field_visibility()

    except Exception as e:
        cmds.warning("Failed to create workspaceControl UI: {}".format(e))

# Launch as floating (dockable) window
show_workspace(floating=True, width=540, height=520)