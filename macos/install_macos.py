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
    # name, script, file types the Quick Action appears for
    ("Convert to JPEG-li", "tiff_to_jpegli.py", ["public.tiff"]),
    ("Apply date-time fix", "fix_image_dates.py", ["public.image"]),
]


def shell_command(script: str) -> str:
    return f'{PATH_LINE}\npython3 {shlex.quote(str(REPO / script))} "$@"\n'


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
                "NSMenuItem": {"default": name},
                "NSMessage": "runWorkflowAsService",
                "NSRequiredContext": {"NSApplicationIdentifier": "com.apple.finder"},
                "NSSendFileTypes": types,
            }],
        }, f)
    with open(bundle / "Contents" / "document.wflow", "wb") as f:
        plistlib.dump({
            "AMApplicationBuild": "528",
            "AMApplicationVersion": "2.10",
            "AMDocumentVersion": "2",
            "actions": [run_shell_script_action(shell_command(script))],
            "connectors": {},
            "workflowMetaData": {
                "serviceApplicationBundleID": "com.apple.finder",
                "serviceApplicationPath": "/System/Library/CoreServices/Finder.app",
                "serviceInputTypeIdentifier": "com.apple.Automator.fileSystemObject.image",
                "serviceOutputTypeIdentifier": "com.apple.Automator.nothing",
                "serviceProcessesInput": 0,
                "workflowTypeIdentifier": "com.apple.Automator.servicesMenu",
            },
        }, f)
    return bundle


def applescript_literal(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_app(folder: Path, name: str, script: str) -> Path:
    """A droplet: Capture One / Lightroom "Open With" sends it the exported files."""
    app = folder / f"{name}.app"
    if app.exists():
        shutil.rmtree(app)
    source = f"""
on open theItems
    set args to ""
    repeat with anItem in theItems
        set args to args & " " & quoted form of POSIX path of anItem
    end repeat
    do shell script "{PATH_LINE.replace('"', '')}; python3 " & quoted form of {applescript_literal(str(REPO / script))} & args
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
    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--uninstall", action="store_true")
    args = parser.parse_args()
    if sys.platform != "darwin":
        sys.exit("This installer is for macOS. On Windows, use scripts/windows-context-menu.ps1.")

    SERVICES.mkdir(parents=True, exist_ok=True)
    APPS.mkdir(parents=True, exist_ok=True)
    for name, script, types in ENTRIES:
        targets = [SERVICES / f"{name}.workflow", APPS / f"{name}.app"]
        if args.uninstall:
            for t in targets:
                if t.exists():
                    shutil.rmtree(t)
            print(f"Removed {name}")
            continue
        print(f"Quick Action: {write_quick_action(SERVICES, name, script, types)}")
        print(f"App:          {write_app(APPS, name, script)}")

    # Ask macOS to pick up the new Quick Actions straight away.
    subprocess.run(["/System/Library/CoreServices/pbs", "-update"], check=False)
    if not args.uninstall:
        print("\nIn Finder: select files, right-click -> Quick Actions.")
        print("In Capture One / Lightroom: choose the app in ~/Applications as the 'Open With' app.")
        print("If a Quick Action doesn't appear, enable it in System Settings -> Keyboard ->"
              " Keyboard Shortcuts -> Services -> Files and Folders, or see the README for the manual steps.")


if __name__ == "__main__":
    main()
