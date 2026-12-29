"""Read-only EasyEDA Pro CLI discovery and local source validation."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

BASELINE = "4.1.128.eafc08c8"
STAGES = {
    "S10": {
        "SCH_PrimitiveComponent": ("create", "getAll"),
        "SCH_PrimitiveWire": ("create", "getAll"),
    },
    "S11": {"PCB_PrimitiveComponent": ("modify", "getAll")},
    "S12": {
        "PCB_PrimitiveLine": ("create", "getAll"),
        "PCB_PrimitiveVia": ("create", "getAll"),
        "PCB_Document": ("getRatlines", "startAutoRouting"),
    },
    "S13": {"SCH_Drc": ("check",), "PCB_Drc": ("checkDetailed",)},
}


class CliError(RuntimeError):
    pass


class EdaCli:
    def __init__(self, executable="lceda-pro", timeout=30):
        self.executable = executable
        self.timeout = timeout
        self.build = None

    def _run(self, *args):
        try:
            return subprocess.run(
                [self.executable, *args], capture_output=True,
                encoding="utf-8-sig", timeout=self.timeout, check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise CliError(f"{' '.join(args[:2])} timed out; no retry was attempted") from error
        except (OSError, UnicodeError) as error:
            raise CliError(f"could not read CLI result: {error}") from error

    def verify_build(self):
        result = self._run("--help")
        match = re.search(r"(?m)^JLCEDA Pro (\S+)", result.stdout)
        if result.returncode or not match:
            raise CliError("could not determine JLCEDA Pro build from --help")
        build = match[1]
        if build != BASELINE:
            raise CliError(f"build {build} requires interface revalidation (baseline {BASELINE})")
        self.build = build
        return build

    def _query(self, *args):
        if self.build is None:
            self.verify_build()
        result = self._run(*args)
        try:
            envelope = json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise CliError(f"{' '.join(args[:2])}: invalid JSON, exit {result.returncode}") from error
        if not isinstance(envelope, dict) or type(envelope.get("ok")) is not bool:
            raise CliError(f"{' '.join(args[:2])}: invalid CLI envelope")
        if result.returncode or not envelope["ok"]:
            error = envelope.get("error")
            code = error.get("code") if isinstance(error, dict) else None
            raise CliError(f"{' '.join(args[:2])}: CLI exit {result.returncode}, error {code or 'unknown'}")
        value = envelope.get("value")
        if not isinstance(value, dict):
            raise CliError(f"{' '.join(args[:2])}: expected object in value")
        return value, result.returncode

    def discover(self, stage):
        methods = []
        for class_name, names in STAGES[stage].items():
            class_doc, _ = self._query("doc", "api", "--class-name", class_name)
            path = class_doc.get("callPath")
            if not isinstance(path, str) or not path:
                raise CliError(f"{class_name}: missing callPath")
            for name in names:
                doc, _ = self._query("doc", "api", "--class-name", class_name, "--method-name", name)
                if not isinstance(doc.get("params"), list) or not isinstance(doc.get("returns"), dict):
                    raise CliError(f"{class_name}.{name}: missing parameter or return documentation")
                methods.append({
                    "class": class_name,
                    "method": name,
                    "callPath": f"eda.{path}.{name}",
                    "signature": {
                        key: doc[key] for key in ("title", "visibility", "params", "returns",
                                                  "isAsync", "remarks") if key in doc
                    },
                })
        return {"source": "live_cli_static_api_reference", "build": self.build,
                "stage": stage, "methods": methods}

    def validate(self, source):
        try:
            path = Path(source).resolve(strict=True)
        except OSError as error:
            raise CliError(f"source unavailable: {error}") from error
        if not path.is_file() or path.suffix.lower() not in {".esch2", ".epcb2", ".epan2", ".ecfg"}:
            raise CliError("expected a local .esch2, .epcb2, .epan2 or .ecfg file")
        value, returncode = self._query("format", "validate", "--file", path.as_posix())
        summary = value.get("summary")
        problems = value.get("problems")
        if (type(value.get("ok")) is not bool or not isinstance(summary, dict)
                or not isinstance(problems, list)
                or any(type(summary.get(k)) is not int or summary[k] < 0
                       for k in ("error", "warning", "info"))
                or value["ok"] != (summary["error"] == 0)):
            raise CliError("format validate: malformed or inconsistent validation result")
        # CLI can truncate the list. Visible problems must still fit the summary.
        levels = dict.fromkeys(("error", "warning", "info"), 0)
        for item in problems:
            level = item.get("severity") if isinstance(item, dict) else None
            if not isinstance(level, str) or level not in levels:
                raise CliError("format validate: invalid problem severity")
            levels[level] += 1
            if levels[level] > summary[level]:
                raise CliError("format validate: visible problems exceed summary")
        return {"source": "live_cli_local_format_validator", "build": self.build,
                "cliExitCode": returncode, "cliOk": True,
                "formatOk": value["ok"], "summary": summary, "problems": problems}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", default="lceda-pro", help="path to the installed CLI executable")
    commands = parser.add_subparsers(dest="command", required=True)
    discover = commands.add_parser("discover")
    discover.add_argument("stage", choices=STAGES)
    validate = commands.add_parser("validate")
    validate.add_argument("source", type=Path)
    args = parser.parse_args()
    cli = EdaCli(args.exe)
    try:
        if args.command == "discover":
            result = cli.discover(args.stage)
            exit_code = 0
        else:
            result = cli.validate(args.source)
            exit_code = 0 if result["formatOk"] else 1
    except CliError as error:
        print(error, file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
