"""Validate normalized piezoelectric CSV files and enforce output schema.

The module checks CSV structure and the common SI schema emitted by
``piezo_data_translator.py``. When pandas and NumPy are installed, numeric
checks run column-wise; a standard-library fallback remains available. It can
also convert supported raw input and validate the result before returning.

Examples
--------
    from piezo_data_validator import validate_normalized_csv, ensure_output_format

    report = validate_normalized_csv("measurements_normalized.csv")
    print(report.as_dict())

    result = ensure_output_format(
        "instrument_export.txt", "measurements_normalized.csv",
        config_path="piezo_format_configs.py",
    )
    print(result.report.as_dict())
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .piezo_data_translator import OUTPUT_COLUMNS, PiezoDataTranslator


@dataclass
class ValidationReport:
    """Summary of schema and data checks for a normalized file."""

    path: str
    valid: bool = True
    row_count: int = 0
    columns: list[str] = field(default_factory=list)
    frequency_min_hz: float | None = None
    frequency_max_hz: float | None = None
    frequencies_sorted: bool = True
    zero_frequency_rows: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    max_reciprocity_error: float | None = None
    max_z_magnitude_relative_error: float | None = None
    max_y_magnitude_relative_error: float | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report."""
        return {
            "path": self.path,
            "valid": self.valid,
            "row_count": self.row_count,
            "columns": self.columns,
            "frequency_min_hz": self.frequency_min_hz,
            "frequency_max_hz": self.frequency_max_hz,
            "frequencies_sorted": self.frequencies_sorted,
            "zero_frequency_rows": self.zero_frequency_rows,
            "errors": self.errors,
            "warnings": self.warnings,
            "max_reciprocity_error": self.max_reciprocity_error,
            "max_z_magnitude_relative_error": self.max_z_magnitude_relative_error,
            "max_y_magnitude_relative_error": self.max_y_magnitude_relative_error,
        }


@dataclass
class EnsureResult:
    """Result of validating or converting a file to normalized CSV."""

    output_path: str
    converted: bool
    report: ValidationReport
    conversion_metadata: dict[str, Any] | None = None


class OutputFormatError(RuntimeError):
    """Raised if conversion cannot produce a valid normalized output file."""


def _normalized_header(path: Path) -> list[str] | None:
    """Read the first CSV record, returning None for an empty file."""
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        for row in reader:
            if row and any(cell.strip() for cell in row):
                return [cell.strip() for cell in row]
    return None


def _pandas_numpy():
    """Load optional vectorization libraries."""
    try:
        import numpy as np
        import pandas as pd
    except ImportError as exc:
        raise ImportError("Vectorized validation needs pandas and numpy") from exc
    return pd, np


def validate_dataframe(
    dataframe: Any,
    *,
    path: str = "<dataframe>",
    allow_extra_columns: bool = False,
    check_sorted: bool = False,
    consistency_tolerance: float = 1e-3,
    phase_tolerance_rad: float = 1e-3,
) -> ValidationReport:
    """Validate an in-memory pandas DataFrame using vectorized column checks.

    The function is convenient after ``PiezoDataTranslator.read_dataframe``.
    It requires pandas and NumPy; file-based validation keeps its standard
    library fallback when those packages are unavailable.
    """
    pd, np = _pandas_numpy()
    report = ValidationReport(path=path)
    header = [str(column).strip() for column in dataframe.columns]
    report.columns = header
    duplicates = sorted({name for name in header if header.count(name) > 1})
    if duplicates:
        report.errors.append(f"Duplicate column name(s): {duplicates}")
    if allow_extra_columns:
        canonical_order = [column for column in header if column in OUTPUT_COLUMNS]
        if canonical_order != OUTPUT_COLUMNS:
            report.errors.append(f"Missing or out-of-order canonical columns: {OUTPUT_COLUMNS}")
    elif header != OUTPUT_COLUMNS:
        report.errors.append(f"Header does not exactly match required schema: {OUTPUT_COLUMNS}")
    if "frequency_hz" not in header:
        report.errors.append("Required column frequency_hz is missing")
        report.valid = False
        return report
    if consistency_tolerance <= 0 or phase_tolerance_rad <= 0:
        raise ValueError("Consistency tolerances must be positive")

    # Normalize canonical columns in one numeric operation per column. Keep
    # optional extra fields out of the numerical checks.
    numeric: dict[str, Any] = {}
    parse_failures = 0
    parse_examples: list[str] = []
    for key in OUTPUT_COLUMNS:
        if key not in header:
            continue
        original = dataframe.iloc[:, header.index(key)]
        text = original.astype("string").str.strip()
        blank = text.isna() | text.eq("")
        values = pd.to_numeric(original.where(~blank, np.nan), errors="coerce")
        bad = ~blank & values.isna()
        if bad.any():
            positions = np.flatnonzero(bad.to_numpy())
            parse_failures += len(positions)
            if len(parse_examples) < 5:
                for pos in positions[:5-len(parse_examples)]:
                    parse_examples.append(f"row {int(pos)+2}: {key}={original.iloc[pos]!r}")
        array = values.to_numpy(dtype=float, na_value=np.nan)
        nonfinite = ~np.isnan(array) & ~np.isfinite(array)
        if nonfinite.any():
            positions = np.flatnonzero(nonfinite)
            parse_failures += len(positions)
            if len(parse_examples) < 5:
                for pos in positions[:5-len(parse_examples)]:
                    parse_examples.append(f"row {int(pos)+2}: {key} is non-finite")
            array[nonfinite] = np.nan
        numeric[key] = pd.Series(array, index=dataframe.index)
    if parse_failures:
        report.errors.append(f"{parse_failures} nonnumeric or non-finite cell(s): "
                             + "; ".join(parse_examples))

    report.row_count = int(len(dataframe))
    freq = numeric["frequency_hz"]
    missing_frequency = freq.isna()
    if missing_frequency.any():
        report.errors.append(f"frequency_hz is blank or invalid in {int(missing_frequency.sum())} row(s)")
    valid_freq = freq.dropna().to_numpy(dtype=float)
    if valid_freq.size:
        report.frequency_min_hz = float(np.min(valid_freq))
        report.frequency_max_hz = float(np.max(valid_freq))
        report.zero_frequency_rows = int(np.count_nonzero(valid_freq == 0))
        negative_freq = valid_freq < 0
        if negative_freq.any():
            report.errors.append(f"frequency_hz is negative in {int(negative_freq.sum())} row(s)")
        report.frequencies_sorted = bool(np.all(np.diff(valid_freq) >= 0))
    else:
        report.frequencies_sorted = True

    for key in ("z_magnitude_ohm", "y_magnitude_s"):
        values = numeric.get(key)
        if values is not None:
            neg = values.lt(0).fillna(False)
            if neg.any():
                report.errors.append(f"{key} is negative in {int(neg.sum())} row(s)")
    for key in ("z_phase_rad", "y_phase_rad"):
        values = numeric.get(key)
        if values is not None:
            outside = values.abs().gt(np.pi+phase_tolerance_rad).fillna(False)
            if outside.any():
                report.errors.append(
                    f"{key} is outside [-pi, pi] in {int(outside.sum())} row(s); "
                    "check phase units")

    missing_counts: dict[str, int] = {}
    consistency_failures = 0
    for prefix, unit in (("z", "ohm"), ("y", "s")):
        real = numeric.get(f"{prefix}_real_{unit}")
        imag = numeric.get(f"{prefix}_imag_{unit}")
        magnitude = numeric.get(f"{prefix}_magnitude_{unit}")
        phase = numeric.get(f"{prefix}_phase_rad")
        if real is None or imag is None:
            rect_valid = pd.Series(False, index=dataframe.index)
        else:
            rect_valid = real.notna() & imag.notna()
        missing = pd.Series(True, index=dataframe.index)
        for component in (real, imag, magnitude):
            if component is not None:
                missing &= component.isna()
        missing_counts[prefix] = int(missing.sum())
        if not rect_valid.any():
            continue
        r = real.to_numpy(dtype=float)
        i = imag.to_numpy(dtype=float)
        calc_mag = np.hypot(r, i)
        rect_mask = rect_valid.to_numpy()
        if magnitude is not None:
            mag_arr = magnitude.to_numpy(dtype=float)
            mag_mask = rect_mask & np.isfinite(mag_arr)
            if mag_mask.any():
                scale = np.maximum(np.maximum(np.abs(calc_mag[mag_mask]),
                                              np.abs(mag_arr[mag_mask])), 1e-30)
                rel = np.abs(calc_mag[mag_mask]-mag_arr[mag_mask])/scale
                max_rel = float(np.max(rel))
                if prefix == "z":
                    report.max_z_magnitude_relative_error = max_rel
                else:
                    report.max_y_magnitude_relative_error = max_rel
                consistency_failures += int(np.count_nonzero(rel > consistency_tolerance))
        if phase is not None:
            phase_arr = phase.to_numpy(dtype=float)
            phase_mask = rect_mask & np.isfinite(phase_arr) & (calc_mag > 1e-30)
            if phase_mask.any():
                calc_phase = np.arctan2(i[phase_mask], r[phase_mask])
                delta = phase_arr[phase_mask]-calc_phase
                wrapped = np.arctan2(np.sin(delta), np.cos(delta))
                consistency_failures += int(np.count_nonzero(np.abs(wrapped) > phase_tolerance_rad))

    zr, zi = numeric.get("z_real_ohm"), numeric.get("z_imag_ohm")
    yr, yi = numeric.get("y_real_s"), numeric.get("y_imag_s")
    reciprocal_failures = 0
    if all(value is not None for value in (zr, zi, yr, yi)):
        mask = zr.notna() & zi.notna() & yr.notna() & yi.notna()
        if mask.any():
            zreal, zimag = zr[mask].to_numpy(), zi[mask].to_numpy()
            yreal, yimag = yr[mask].to_numpy(), yi[mask].to_numpy()
            error = np.hypot(zreal*yreal-zimag*yimag-1.0,
                             zreal*yimag+zimag*yreal)
            report.max_reciprocity_error = float(np.max(error))
            reciprocal_failures = int(np.count_nonzero(error > consistency_tolerance))

    if consistency_failures:
        report.errors.append(
            f"{consistency_failures} impedance/admittance magnitude or phase inconsistency(ies)")
    if reciprocal_failures:
        report.warnings.append(
            f"{reciprocal_failures} row(s) exceed the Z*Y reciprocity tolerance "
            f"({consistency_tolerance:g}); source may contain independently measured or rounded Z and Y")
    if missing_counts.get("z", 0):
        report.warnings.append(f"Impedance quantities are missing in {missing_counts['z']} row(s)")
    if missing_counts.get("y", 0):
        report.warnings.append(f"Admittance quantities are missing in {missing_counts['y']} row(s)")
    if report.row_count == 0:
        report.errors.append("No measurement rows found")
    if not report.frequencies_sorted:
        message = "Frequency values are not in ascending order"
        if check_sorted:
            report.errors.append(message)
        else:
            report.warnings.append(message)
    if report.zero_frequency_rows:
        report.warnings.append(f"Retained {report.zero_frequency_rows} zero-frequency row(s)")
    report.valid = not report.errors
    return report


def validate_normalized_csv(
    path: str | Path,
    *,
    allow_extra_columns: bool = False,
    check_sorted: bool = False,
    consistency_tolerance: float = 1e-3,
    phase_tolerance_rad: float = 1e-3,
) -> ValidationReport:
    """Validate a CSV against the translator's common output format.

    Parameters
    ----------
    path : path-like
        CSV expected to contain the translator's common SI schema.
    allow_extra_columns : bool, default False
        If true, permit extra fields such as ``source_file`` while still
        requiring all canonical columns in the correct relative order.
    check_sorted : bool, default False
        If true, a decreasing frequency sequence is an error. Otherwise it is
        reported as a warning; sorting is a data-order choice, not a schema
        requirement. Zero-frequency rows are allowed and reported.
    consistency_tolerance : float
        Relative tolerance used for magnitude and complex reciprocal checks.
    phase_tolerance_rad : float
        Absolute wrapped-phase tolerance used when comparing phase to
        rectangular components.

    Returns
    -------
    ValidationReport
        ``valid`` is false for invalid headers, malformed rows, nonnumeric or
        non-finite cells, negative frequency/magnitude, out-of-range phases,
        and failed component-consistency checks. Missing optional values are
        warnings, as some source instruments may not report every quantity.
    """
    source = Path(path).expanduser()
    report = ValidationReport(path=str(source.resolve()))
    if not source.is_file():
        report.valid = False
        report.errors.append(f"File does not exist: {source}")
        return report
    if consistency_tolerance <= 0 or phase_tolerance_rad <= 0:
        raise ValueError("Consistency tolerances must be positive")

    try:
        header = _normalized_header(source)
    except (OSError, UnicodeError, csv.Error) as exc:
        report.valid = False
        report.errors.append(f"Cannot read CSV header: {exc}")
        return report
    if header is None:
        report.valid = False
        report.errors.append("File is empty")
        return report
    report.columns = header
    duplicates = sorted({name for name in header if header.count(name) > 1})
    if duplicates:
        report.errors.append(f"Duplicate column name(s): {duplicates}")
    if allow_extra_columns:
        canonical_in_order = [name for name in header if name in OUTPUT_COLUMNS]
        if canonical_in_order != OUTPUT_COLUMNS:
            report.errors.append(
                "Canonical columns are missing or out of order; expected "
                f"{OUTPUT_COLUMNS}")
    elif header != OUTPUT_COLUMNS:
        report.errors.append(f"Header does not exactly match required schema: {OUTPUT_COLUMNS}")
    if "frequency_hz" not in header:
        report.valid = False
        report.errors.append("Required column frequency_hz is missing")
        report.errors = list(dict.fromkeys(report.errors))
        return report

    # Use pandas for bulk CSV parsing and vectorized numeric checks whenever it
    # is available. The loop below remains the dependency-free fallback.
    try:
        pd, _np = _pandas_numpy()
    except ImportError:
        pd = None
    if pd is not None:
        try:
            dataframe = pd.read_csv(
                source, dtype=str, encoding="utf-8-sig", keep_default_na=False,
                on_bad_lines="error")
        except Exception as exc:
            report.valid = False
            report.errors.append(f"Cannot parse CSV data: {exc}")
            return report
        vector_report = validate_dataframe(
            dataframe, path=report.path, allow_extra_columns=allow_extra_columns,
            check_sorted=check_sorted,
            consistency_tolerance=consistency_tolerance,
            phase_tolerance_rad=phase_tolerance_rad)
        vector_report.columns = header
        vector_report.errors = list(dict.fromkeys(report.errors+vector_report.errors))
        vector_report.valid = not vector_report.errors
        return vector_report

    previous_frequency: float | None = None
    min_frequency: float | None = None
    max_frequency: float | None = None
    zero_rows = 0
    consistency_failures = 0
    reciprocal_failures = 0
    missing_z = 0
    missing_y = 0
    try:
        with source.open("r", encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            for row_number, row in enumerate(reader, start=2):
                if row is None or all(value in (None, "") for value in row.values()):
                    continue
                report.row_count += 1
                if None in row:
                    report.errors.append(f"Row {row_number} has extra field(s)")
                    continue
                if any(value is None for value in row.values()):
                    report.errors.append(f"Row {row_number} has fewer fields than the header")
                    continue

                values: dict[str, float | None] = {}
                bad_numeric = False
                for key in OUTPUT_COLUMNS:
                    if key not in header:
                        continue
                    raw = row.get(key, "").strip()
                    if not raw:
                        values[key] = None
                        continue
                    try:
                        number = float(raw)
                    except (TypeError, ValueError):
                        report.errors.append(f"Row {row_number}: {key} is not numeric: {raw!r}")
                        bad_numeric = True
                        continue
                    if not math.isfinite(number):
                        report.errors.append(f"Row {row_number}: {key} is not finite")
                        bad_numeric = True
                        continue
                    values[key] = number
                if bad_numeric:
                    continue

                frequency = values.get("frequency_hz")
                if frequency is None:
                    report.errors.append(f"Row {row_number}: frequency_hz is blank")
                    continue
                if frequency < 0:
                    report.errors.append(f"Row {row_number}: frequency_hz is negative")
                if frequency == 0:
                    zero_rows += 1
                min_frequency = frequency if min_frequency is None else min(min_frequency, frequency)
                max_frequency = frequency if max_frequency is None else max(max_frequency, frequency)
                if previous_frequency is not None and frequency < previous_frequency:
                    report.frequencies_sorted = False
                previous_frequency = frequency

                for magnitude_key in ("z_magnitude_ohm", "y_magnitude_s"):
                    magnitude = values.get(magnitude_key)
                    if magnitude is not None and magnitude < 0:
                        report.errors.append(f"Row {row_number}: {magnitude_key} is negative")
                for phase_key in ("z_phase_rad", "y_phase_rad"):
                    phase = values.get(phase_key)
                    if phase is not None and abs(phase) > math.pi + phase_tolerance_rad:
                        report.errors.append(
                            f"Row {row_number}: {phase_key}={phase:g} is outside [-pi, pi]; "
                            "check that phase is in radians")

                zr, zi = values.get("z_real_ohm"), values.get("z_imag_ohm")
                zm, zp = values.get("z_magnitude_ohm"), values.get("z_phase_rad")
                yr, yi = values.get("y_real_s"), values.get("y_imag_s")
                ym, yp = values.get("y_magnitude_s"), values.get("y_phase_rad")
                if zr is None and zi is None and zm is None:
                    missing_z += 1
                if yr is None and yi is None and ym is None:
                    missing_y += 1

                for real, imag, magnitude, phase, prefix in (
                    (zr, zi, zm, zp, "z"), (yr, yi, ym, yp, "y")):
                    if real is None or imag is None:
                        continue
                    calculated_magnitude = math.hypot(real, imag)
                    if magnitude is not None:
                        scale = max(abs(calculated_magnitude), abs(magnitude), 1e-30)
                        if abs(calculated_magnitude-magnitude)/scale > consistency_tolerance:
                            consistency_failures += 1
                    if phase is not None and calculated_magnitude > 1e-30:
                        calculated_phase = math.atan2(imag, real)
                        phase_error = math.atan2(math.sin(phase-calculated_phase),
                                                 math.cos(phase-calculated_phase))
                        if abs(phase_error) > phase_tolerance_rad:
                            consistency_failures += 1

                if all(x is not None for x in (zr, zi, yr, yi)):
                    product = complex(zr, zi)*complex(yr, yi)
                    if abs(product-1.0) > consistency_tolerance:
                        reciprocal_failures += 1
    except (OSError, UnicodeError, csv.Error) as exc:
        report.errors.append(f"Cannot parse CSV data: {exc}")

    report.frequency_min_hz = min_frequency
    report.frequency_max_hz = max_frequency
    report.zero_frequency_rows = zero_rows
    if report.row_count == 0:
        report.errors.append("No measurement rows found")
    if consistency_failures:
        report.errors.append(
            f"{consistency_failures} impedance/admittance magnitude or phase inconsistency(ies)")
    if reciprocal_failures:
        report.warnings.append(
            f"{reciprocal_failures} row(s) exceed the Z*Y reciprocity tolerance "
            f"({consistency_tolerance:g}); source may contain independently measured or rounded Z and Y")
    if missing_z:
        report.warnings.append(f"Impedance quantities are missing in {missing_z} row(s)")
    if missing_y:
        report.warnings.append(f"Admittance quantities are missing in {missing_y} row(s)")
    if not report.frequencies_sorted:
        message = "Frequency values are not in ascending order"
        if check_sorted:
            report.errors.append(message)
        else:
            report.warnings.append(message)
    if zero_rows:
        report.warnings.append(f"Retained {zero_rows} zero-frequency row(s)")
    report.valid = not report.errors
    return report


def ensure_output_format(
    input_path: str | Path,
    output_path: str | Path,
    *,
    config_path: str | Path | None = None,
    format_name: str | None = None,
    metadata_json: str | Path | None = None,
    allow_extra_columns: bool = False,
) -> EnsureResult:
    """Ensure a file exists in the translator's canonical CSV output schema.

    If input is already a valid normalized CSV, it is copied to output_path
    (unless both paths are the same). Otherwise it is parsed and normalized by
    ``PiezoDataTranslator`` using the configured source formats. The produced
    output is then validated; a failure raises ``OutputFormatError``.

    Input is never overwritten when conversion is required. Use a different
    output path for raw instrument exports.
    """
    source = Path(input_path).expanduser().resolve()
    target = Path(output_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    header = _normalized_header(source)
    if header == OUTPUT_COLUMNS:
        report = validate_normalized_csv(source)
        if not report.valid:
            raise OutputFormatError("Input has canonical columns but invalid data: "
                                    + "; ".join(report.errors))
        if source != target:
            shutil.copyfile(source, target)
        final_report = validate_normalized_csv(target)
        return EnsureResult(str(target), False, final_report)

    if source == target:
        raise OutputFormatError("Conversion output must be a different path from the source file")
    translator = (PiezoDataTranslator.from_python_config(config_path)
                  if config_path is not None else PiezoDataTranslator())
    conversion_metadata = translator.convert(
        source, target, format_name=format_name, metadata_json=metadata_json)
    report = validate_normalized_csv(target, allow_extra_columns=allow_extra_columns)
    if not report.valid:
        raise OutputFormatError("Converted file failed output validation: "
                                + "; ".join(report.errors))
    return EnsureResult(str(target), True, report, conversion_metadata)


def main() -> None:
    """CLI: validate normalized CSV or convert then validate an input file."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="Normalized CSV, or supported raw input")
    parser.add_argument("output", nargs="?", help="Output CSV; converts raw input when given")
    parser.add_argument("--config", help="Python format-config file with FORMATS")
    parser.add_argument("--format", dest="format_name", help="Force an input format name")
    parser.add_argument("--metadata", help="Optional conversion metadata JSON path")
    parser.add_argument("--allow-extra-columns", action="store_true",
                        help="Allow extra fields while validating canonical columns")
    parser.add_argument("--check-sorted", action="store_true",
                        help="Require frequencies in ascending order")
    args = parser.parse_args()
    if args.output:
        result = ensure_output_format(args.input, args.output, config_path=args.config,
                                      format_name=args.format_name,
                                      metadata_json=args.metadata)
        payload = {"converted": result.converted,
                   "output_path": result.output_path,
                   "validation": result.report.as_dict(),
                   "conversion_metadata": result.conversion_metadata}
        report = result.report
    else:
        report = validate_normalized_csv(args.input,
                                         allow_extra_columns=args.allow_extra_columns,
                                         check_sorted=args.check_sorted)
        payload = report.as_dict()
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if not report.valid:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
