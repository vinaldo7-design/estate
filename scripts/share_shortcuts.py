"""Write the two Apple Shortcuts for Send to Alfred (decision 0063), unsigned.

  python scripts/share_shortcuts.py --base https://<mac>.<tailnet>.ts.net:9443 --out ~/Desktop

writes two files to --out:

  "Send to Alfred.unsigned.shortcut"  in the share sheet: links, text and pictures.
      Base64-encodes what was shared and POSTs {data} to /phone/api/share, then
      shows Alfred's one-line answer as a notification.
  "Alfred.unsigned.shortcut"          for Siri ("Hey Siri, Alfred"): dictate, POST
      {message} to /phone/api/ask, and speak the reply.

No key is written to either file. Each Shortcut starts with a Text action that
reads PASTE PHONE KEY; paste the key from `estate phone add <name>` there once,
on the phone. iOS opens only signed Shortcut files, so sign each on the Mac:

  shortcuts sign --mode anyone --input "Alfred.unsigned.shortcut" --output "Alfred.shortcut"

Standard library only (plistlib). Nothing here reaches the network.
"""

from __future__ import annotations

import argparse
import plistlib
import sys
import uuid
from pathlib import Path

KEY_PLACEHOLDER = "PASTE PHONE KEY"
HEADER = "X-Alfred-Phone-Key"   # estate.ops.phone.HEADER, repeated so this script imports nothing
OBJ = "￼"                  # where a variable sits inside a Shortcuts text field


def _text(string: str) -> dict:
    return {"Value": {"string": string, "attachmentsByRange": {}},
            "WFSerializationType": "WFTextTokenString"}


def _var(output_uuid: str, name: str) -> dict:
    """A text field that is one action's output."""
    return {"Value": {"string": OBJ, "attachmentsByRange": {
                "{0, 1}": {"Type": "ActionOutput", "OutputUUID": output_uuid, "OutputName": name}}},
            "WFSerializationType": "WFTextTokenString"}


def _input_of(output_uuid: str, name: str) -> dict:
    """An action's input, wired to an earlier action's output."""
    return {"Value": {"Type": "ActionOutput", "OutputUUID": output_uuid, "OutputName": name},
            "WFSerializationType": "WFTextTokenAttachment"}


def _fields(pairs: list[tuple[str, dict]]) -> dict:
    return {"Value": {"WFDictionaryFieldValueItems": [
                {"WFItemType": 0, "WFKey": _text(k), "WFValue": v} for k, v in pairs]},
            "WFSerializationType": "WFDictionaryFieldValue"}


def _action(identifier: str, **params) -> dict:
    return {"WFWorkflowActionIdentifier": f"is.workflow.actions.{identifier}",
            "WFWorkflowActionParameters": params}


def _post(base: str, path: str, key_uuid: str, body: list[tuple[str, dict]], out_uuid: str) -> dict:
    return _action("downloadurl", UUID=out_uuid, WFURL=base.rstrip("/") + path,
                   WFHTTPMethod="POST", WFHTTPBodyType="JSON", ShowHeaders=True,
                   WFHTTPHeaders=_fields([(HEADER, _var(key_uuid, "Text"))]),
                   WFJSONValues=_fields(body))


def _workflow(actions: list[dict], types: list[str], inputs: list[str], glyph: int) -> dict:
    return {"WFWorkflowClientVersion": "2302.0.4", "WFWorkflowMinimumClientVersion": 900,
            "WFWorkflowMinimumClientVersionString": "900",
            "WFWorkflowIcon": {"WFWorkflowIconStartColor": 255, "WFWorkflowIconGlyphNumber": glyph},
            "WFWorkflowTypes": types, "WFWorkflowInputContentItemClasses": inputs,
            "WFWorkflowImportQuestions": [], "WFWorkflowActions": actions}


def share_shortcut(base: str) -> dict:
    """Send to Alfred: in the share sheet, for links, text and pictures."""
    key, enc, post, said = (str(uuid.uuid4()).upper() for _ in range(4))
    actions = [
        _action("gettext", UUID=key, WFTextActionText=_text(KEY_PLACEHOLDER)),
        _action("base64encode", UUID=enc, WFEncodeMode="Encode", WFBase64LineBreakMode="None",
                WFInput={"Value": {"Type": "ExtensionInput"},
                         "WFSerializationType": "WFTextTokenAttachment"}),
        _post(base, "/phone/api/share", key, [("data", _var(enc, "Base64 Encoded"))], post),
        _action("getvalueforkey", UUID=said, WFDictionaryKey="said",
                WFInput=_input_of(post, "Contents of URL")),
        _action("notification", WFNotificationActionTitle="Alfred",
                WFNotificationActionBody=_var(said, "Dictionary Value")),
    ]
    return _workflow(actions, ["ActionExtension"],
                     ["WFURLContentItem", "WFStringContentItem", "WFImageContentItem"], 59511)


def siri_shortcut(base: str) -> dict:
    """Alfred: say "Hey Siri, Alfred", then the message; the reply is spoken."""
    key, heard, post, reply = (str(uuid.uuid4()).upper() for _ in range(4))
    actions = [
        _action("gettext", UUID=key, WFTextActionText=_text(KEY_PLACEHOLDER)),
        _action("dictatetext", UUID=heard, WFDictateTextStopListening="After Pause"),
        _post(base, "/phone/api/ask", key, [("message", _var(heard, "Dictated Text"))], post),
        _action("getvalueforkey", UUID=reply, WFDictionaryKey="reply",
                WFInput=_input_of(post, "Contents of URL")),
        _action("speaktext", WFText=_var(reply, "Dictionary Value")),
    ]
    return _workflow(actions, ["Watch"], [], 59446)


SHORTCUTS = {"Send to Alfred": share_shortcut, "Alfred": siri_shortcut}


def write(base: str, out: Path) -> list[Path]:
    """Both unsigned Shortcut files, as binary plists, in `out`."""
    if not base.startswith("https://"):
        raise ValueError("--base must be the https:// address the phone reaches /phone/ at.")
    out.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, build in SHORTCUTS.items():
        path = out / f"{name}.unsigned.shortcut"
        path.write_bytes(plistlib.dumps(build(base), fmt=plistlib.FMT_BINARY))
        paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base", required=True, help="https address of the phone door, without /phone/")
    parser.add_argument("--out", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        paths = write(args.base, args.out.expanduser())
    except ValueError as exc:
        print(exc)
        return 1
    for path in paths:
        signed = path.with_name(path.name.replace(".unsigned", ""))
        print(f"wrote {path}\n  sign: shortcuts sign --mode anyone --input \"{path}\" --output \"{signed}\"")
    return 0


if __name__ == "__main__":
    sys.exit(main())
