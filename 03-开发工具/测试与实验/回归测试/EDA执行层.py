"""Run the live CLI against a disposable 6.2sol-labelled format fixture."""
import argparse
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "嘉立创EDA-CLI"))
from eda_execution import BASELINE, EdaCli, STAGES, CliError


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", default="lceda-pro")
    args = parser.parse_args()
    cli = EdaCli(args.exe)
    require(cli.verify_build() == BASELINE, "CLI build mismatch")
    with tempfile.TemporaryDirectory(prefix="sim-6.2sol-eda-") as folder:
        sample = Path(folder) / "sim-6.2sol.esch2"
        source = (
            b'{"type":"DOCHEAD"}||{"docType":"SCH_PAGE","uuid":"516573c67df74c00ae1143ca9af7a020"}|\n'
            b'{"type":"META","id":"META"}||{"title":"SIM-6.2sol","schematic":"516573c67df74c00ae1143ca9af7a020","source":"","zIndex":0}|\n'
        )
        sample.write_bytes(source)
        # An outer success or a contradictory summary cannot overrule visible errors.
        from unittest.mock import patch
        for detail in ([None], [{"severity": "error"}], [{"severity": "unknown"}]):
            fake = {"ok": True, "summary": {"error": 0, "warning": 0, "info": 0},
                    "problems": detail}
            with patch.object(cli, "_query", return_value=(fake, 0)):
                try:
                    cli.validate(sample)
                except CliError:
                    continue
                raise AssertionError("accepted contradictory format response")
        valid = cli.validate(sample)
        require(valid["formatOk"] and valid["summary"]["error"] == 0, valid)
        require(sample.read_bytes() == source, "validator changed the source file")
        invalid = source.splitlines(keepends=True)[0]
        sample.write_bytes(invalid)
        rejected = cli.validate(sample)
        require(
            rejected["cliExitCode"] == 0 and rejected["cliOk"] and not rejected["formatOk"]
            and rejected["summary"]["error"] > 0
            and any(p.get("code") == "COMPANION_MISSING" and p.get("severity") == "error"
                    for p in rejected["problems"]),
            rejected,
        )
        require(sample.read_bytes() == invalid, "validator changed the invalid source")
        print(f"format: errors={valid['summary']['error']}, warnings={valid['summary']['warning']}; "
              f"missing META: errors={rejected['summary']['error']}; source unchanged", flush=True)

    for stage in STAGES:
        result = cli.discover(stage)
        expected = [(name, method) for name, methods in STAGES[stage].items() for method in methods]
        require([(m["class"], m["method"]) for m in result["methods"]] == expected, result)
        print(f"{result['build']} {stage}: {len(expected)} static API signatures", flush=True)


if __name__ == "__main__":
    main()
