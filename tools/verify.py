import re
import subprocess
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("FAIL: Missing PyYAML. Install it with: pip install pyyaml")
    sys.exit(1)


def extract_numbers(text: str) -> list[float]:
    """Extract all integers and floating-point numbers (including scientific notation) from text."""
    pattern = r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?"
    return [float(match) for match in re.findall(pattern, text)]


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python tools/verify.py <path/to/connector.yaml>")
        sys.exit(1)

    connector_path = Path(sys.argv[1])
    if not connector_path.exists():
        print(f"FAIL: Connector file not found: {connector_path}")
        sys.exit(1)

    config = yaml.safe_load(connector_path.read_text(encoding="utf-8")) or {}
    execution = config.get("execution", {})
    verification = config.get("verification", {})

    modern_cmd = execution.get("modern_run_cmd", "").strip()
    golden_path_str = verification.get("golden_output_path", "").strip()
    tolerance = float(verification.get("tolerance", 1e-6))

    if not modern_cmd:
        print("FAIL: execution.modern_run_cmd is empty in connector.yaml")
        sys.exit(1)

    if not golden_path_str:
        print("FAIL: verification.golden_output_path is empty in connector.yaml")
        sys.exit(1)

    golden_path = Path(golden_path_str)
    if not golden_path.exists():
        print(f"FAIL: Golden output file not found: {golden_path}")
        sys.exit(1)

    # Run the converted modern code
    result = subprocess.run(modern_cmd, shell=True, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"FAIL: modern_run_cmd exited with code {result.returncode}")
        if result.stderr:
            print(result.stderr.strip())
        sys.exit(1)

    expected_text = golden_path.read_text(encoding="utf-8")
    actual_text = result.stdout

    expected_nums = extract_numbers(expected_text)
    actual_nums = extract_numbers(actual_text)

    # If numeric outputs exist, compare every number within tolerance
    if expected_nums or actual_nums:
        if len(expected_nums) != len(actual_nums):
            print(
                f"FAIL: Number count mismatch (expected {len(expected_nums)}, got {len(actual_nums)})"
            )
            sys.exit(1)

        max_diff = 0.0
        for idx, (exp, act) in enumerate(zip(expected_nums, actual_nums)):
            diff = abs(exp - act)
            if diff > max_diff:
                max_diff = diff
            if diff > tolerance:
                print(
                    f"FAIL: Value mismatch at index {idx}: expected {exp}, got {act} "
                    f"(diff={diff:.2e} > tolerance={tolerance:.2e})"
                )
                sys.exit(1)

        print(f"PASS: All {len(expected_nums)} numbers matched within tolerance (max_diff={max_diff:.2e})")
        sys.exit(0)

    # Fallback: exact text match if no numbers are present
    if expected_text.strip() == actual_text.strip():
        print("PASS: Text output matched exactly.")
        sys.exit(0)

    print("FAIL: Text output did not match golden output.")
    sys.exit(1)


if __name__ == "__main__":
    main()