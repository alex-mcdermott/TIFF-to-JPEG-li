#!/usr/bin/env python3
"""Adds "Convert to JPEG-li" and "Apply date-time fix" to macOS.

    python3 macos/install_macos.py              # install
    python3 macos/install_macos.py --uninstall  # remove

Creates, for the current user:

* Finder Quick Actions (right-click -> Quick Actions) in ~/Library/Services:
    Convert to JPEG-li       for TIFF files
    Apply date-time fix      for images
* Two small apps in ~/Applications to pick in Capture One's or Lightroom's
  "Open With" export option, or to drop files onto:
    Convert to JPEG-li.app
    Apply date-time fix.app

They run the scripts in this folder where it is now: run this again if you
move it. Needs the Homebrew tools from the README's macOS guide.
"""

import argparse
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SERVICES = Path.home() / "Library" / "Services"
APPS = Path.home() / "Applications"
PATH_LINE = 'export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"'

ENTRIES = [
    # name, script, file types the Quick Action appears for, app bundle id suffix
    ("Convert to JPEG-li", "tiff_to_jpegli.py", ["public.tiff"], "convert"),
    ("Apply date-time fix", "fix_image_dates.py", ["public.image"], "fix-dates"),
]
BUNDLE_ID_PREFIX = "com.github.alex-mcdermott.TIFF-to-JPEG-li"


def shell_command(name: str, script: str) -> str:
    """The zsh script the Quick Action and the app both run, with the files as "$@".

    The Python scripts show their own dialogs when something goes wrong, so
    their exit code is ignored here. Otherwise Automator and AppleScript add a
    second, unhelpful error ("The action 'Run Shell Script' encountered an
    error" / "The command exited with a non-zero status").
    """
    version_check = "import sys; sys.exit(sys.version_info < (3, 11))"
    alert = (f'display alert "{name}: needs Python 3.11 or newer" '
             'message "Install it with Homebrew: brew install python"')
    return (f"{PATH_LINE}\n"
            f"if ! python3 -c {shlex.quote(version_check)} 2>/dev/null; then\n"
            f"    osascript -e {shlex.quote(alert)}\n"
            f"    exit 0\n"
            f"fi\n"
            f'python3 {shlex.quote(str(REPO / script))} "$@" || true\n')


def run_shell_script_action(command: str) -> dict:
    """Automator's "Run Shell Script" action: zsh, input passed as arguments."""
    return {
        "action": {
            "AMAccepts": {"Container": "List", "Optional": True, "Types": ["com.apple.cocoa.string"]},
            "AMActionVersion": "2.0.3",
            "AMApplication": ["Automator"],
            "AMParameterProperties": {key: {} for key in
                                      ("COMMAND_STRING", "CheckedForUserDefaultShell", "inputMethod", "shell", "source")},
            "AMProvides": {"Container": "List", "Types": ["com.apple.cocoa.string"]},
            "ActionBundlePath": "/System/Library/Automator/Run Shell Script.action",
            "ActionName": "Run Shell Script",
            "ActionParameters": {
                "COMMAND_STRING": command,
                "CheckedForUserDefaultShell": True,
                "inputMethod": 1,  # as arguments
                "shell": "/bin/zsh",
                "source": "",
            },
            "BundleIdentifier": "com.apple.RunShellScript",
            "CFBundleVersion": "2.0.3",
            "CanShowSelectedItemsWhenRun": False,
            "CanShowWhenRun": True,
            "Category": ["AMCategoryUtilities"],
            "Class Name": "RunShellScriptAction",
            "InputUUID": str(uuid.uuid4()).upper(),
            "Keywords": ["Shell", "Script", "Command", "Run", "Unix"],
            "OutputUUID": str(uuid.uuid4()).upper(),
            "UUID": str(uuid.uuid4()).upper(),
            "UnlocalizedApplications": ["Automator"],
            "arguments": {
                str(i): {"default value": default, "name": name, "required": "0", "type": "0", "uuid": str(i)}
                for i, (name, default) in enumerate([("inputMethod", 0), ("CheckedForUserDefaultShell", False),
                                                     ("source", ""), ("COMMAND_STRING", ""), ("shell", "/bin/sh")])
            },
            "isViewVisible": 1,
            "nibPath": "/System/Library/Automator/Run Shell Script.action/Contents/Resources/Base.lproj/main.nib",
        },
        "isViewVisible": 1,
    }


def write_quick_action(folder: Path, name: str, script: str, types: list[str]) -> Path:
    bundle = folder / f"{name}.workflow"
    if bundle.exists():
        shutil.rmtree(bundle)
    (bundle / "Contents").mkdir(parents=True)
    with open(bundle / "Contents" / "Info.plist", "wb") as f:
        plistlib.dump({
            "CFBundleName": name,
            "NSServices": [{
                "NSBackgroundColorName": "background",
                "NSIconName": "NSActionTemplate",
                "NSMenuItem": {"default": name},
                "NSMessage": "runWorkflowAsService",
                "NSRequiredContext": {"NSApplicationIdentifier": "com.apple.finder"},
                "NSSendFileTypes": types,
            }],
        }, f)
    finder_id, finder_path = "com.apple.finder", "/System/Library/CoreServices/Finder.app"
    input_type = "com.apple.Automator.fileSystemObject.image"
    with open(bundle / "Contents" / "document.wflow", "wb") as f:
        plistlib.dump({
            "AMApplicationBuild": "534",
            "AMApplicationVersion": "2.10",
            "AMDocumentVersion": "2",
            "actions": [run_shell_script_action(shell_command(name, script))],
            "connectors": {},
            # The keys Automator itself saves for a Quick Action. Without
            # presentationMode, Finder lists the workflow only under
            # right-click -> Services, not -> Quick Actions.
            "workflowMetaData": {
                "applicationBundleID": finder_id,
                "applicationBundleIDsByPath": {finder_path: finder_id},
                "applicationPath": finder_path,
                "applicationPaths": [finder_path],
                "inputTypeIdentifier": input_type,
                "outputTypeIdentifier": "com.apple.Automator.nothing",
                "presentationMode": 15,  # Quick Actions menu, Finder preview pane and Touch Bar
                "processesInput": False,
                "serviceApplicationBundleID": finder_id,
                "serviceApplicationPath": finder_path,
                "serviceInputTypeIdentifier": input_type,
                "serviceOutputTypeIdentifier": "com.apple.Automator.nothing",
                "serviceProcessesInput": False,
                "systemImageName": "NSActionTemplate",
                "useAutomaticInputType": False,
                "workflowTypeIdentifier": "com.apple.Automator.servicesMenu",
            },
        }, f)
    return bundle


def applescript_literal(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n") + '"'


def write_app(folder: Path, name: str, script: str, bundle_id: str) -> Path:
    """A droplet: Capture One / Lightroom "Open With" sends it the exported files."""
    app = folder / f"{name}.app"
    if app.exists():
        shutil.rmtree(app)
    # Runs the same zsh script as the Quick Action, with the files as "$@".
    source = f"""
on open theItems
    set args to ""
    repeat with anItem in theItems
        set args to args & " " & quoted form of POSIX path of anItem
    end repeat
    do shell script "/bin/zsh -c " & quoted form of {applescript_literal(shell_command(name, script))} & " zsh" & args
end open

on run
    display dialog "Drop images onto {name}, or choose it as the Open With app in Capture One or Lightroom." buttons {{"OK"}} default button 1
end run
"""
    with tempfile.NamedTemporaryFile("w", suffix=".applescript", delete=False) as f:
        f.write(source)
    try:
        subprocess.run(["osacompile", "-o", str(app), f.name], check=True)
    finally:
        Path(f.name).unlink()
    # osacompile leaves out a bundle identifier. Give the app one, so macOS
    # remembers the folder access you grant it, then re-sign it (ad hoc, as
    # osacompile does) because editing Info.plist breaks the signature.
    info = app / "Contents" / "Info.plist"
    with open(info, "rb") as f:
        plist = plistlib.load(f)
    plist["CFBundleIdentifier"] = bundle_id
    with open(info, "wb") as f:
        plistlib.dump(plist, f)
    subprocess.run(["codesign", "--force", "--sign", "-", str(app)], check=True, capture_output=True)
    return app


def set_quick_action_enabled(names: list[str], enabled: bool) -> None:
    """Switch Quick Actions on in Finder's right-click menu (or forget them).

    A newly added Quick Action starts switched off, so it would only appear
    after the user turns it on under Quick Actions -> Customise... This writes
    the same setting that switch does, in the pbs preferences.
    """
    export = subprocess.run(["defaults", "export", "pbs", "-"], capture_output=True)
    prefs = plistlib.loads(export.stdout) if export.returncode == 0 and export.stdout else {}
    status = prefs.setdefault("NSServicesStatus", {})
    for name in names:
        key = f"(null) - {name} - runWorkflowAsService"  # (null): the workflow has no bundle id
        if enabled:
            status[key] = {"presentation_modes": {"ContextMenu": True, "FinderPreview": True,
                                                  "ServicesMenu": True, "TouchBar": False}}
        else:
            status.pop(key, None)
    subprocess.run(["defaults", "import", "pbs", "-"], input=plistlib.dumps(prefs), check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()
    if sys.platform != "darwin":
        sys.exit("This installer is for macOS. On Windows, use scripts/windows-context-menu.ps1.")

    SERVICES.mkdir(parents=True, exist_ok=True)
    APPS.mkdir(parents=True, exist_ok=True)
    for name, script, types, bundle_suffix in ENTRIES:
        targets = [SERVICES / f"{name}.workflow", APPS / f"{name}.app"]
        if args.uninstall:
            for t in targets:
                if t.exists():
                    shutil.rmtree(t)
            print(f"Removed {name}")
            continue
        print(f"Quick Action: {write_quick_action(SERVICES, name, script, types)}")
        print(f"App:          {write_app(APPS, name, script, f'{BUNDLE_ID_PREFIX}.{bundle_suffix}')}")
    set_quick_action_enabled([entry[0] for entry in ENTRIES], not args.uninstall)

    # Ask macOS to pick up the changed Quick Actions straight away. -update
    # alone isn't enough: Finder keeps showing the cached menu until -flush.
    pbs = "/System/Library/CoreServices/pbs"
    subprocess.run([pbs, "-flush"], check=False, capture_output=True)
    subprocess.run([pbs, "-update"], check=False, capture_output=True)
    if not args.uninstall:
        print("\nIn Finder: select files, right-click -> Quick Actions.")
        print("In Capture One / Lightroom: choose the app in ~/Applications as the 'Open With' app.")
        print("If a Quick Action doesn't appear, right-click a file -> Quick Actions -> Customise... and"
              " switch it on (System Settings -> General -> Login Items & Extensions -> Finder).")


if __name__ == "__main__":
    main()
