"""Normalize piezoelectric impedance/admittance measurement files.

The parser has a standard-library fallback and an accelerated pandas/NumPy
path. Source formats are described by small Python dictionaries (see
``piezo_format_configs.py``); users can add a format without changing the
parser. Normalized output uses SI units and one fixed set of columns.

Examples
--------
    from piezo_data_translator import PiezoDataTranslator
    tr = PiezoDataTranslator.from_python_config("piezo_format_configs.py")
    df, metadata = tr.read_dataframe("input.txt")
    result = tr.convert("input.txt", "normalized.csv")

    # Or use the CLI:
    # python piezo_data_translator.py input.txt normalized.csv \
    #     --config piezo_format_configs.py --metadata normalized.json
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import math
from pathlib import Path
from typing import Any


OUTPUT_COLUMNS = [
    "frequency_hz",
    "z_real_ohm", "z_imag_ohm", "z_magnitude_ohm", "z_phase_rad",
    "y_real_s", "y_imag_s", "y_magnitude_s", "y_phase_rad",
]

# Internal canonical keys accepted in a format's ``columns`` mapping.
CANONICAL_KEYS = set(OUTPUT_COLUMNS)

DEFAULT_FORMATS: dict[str, dict[str, Any]] = {
    "disco_txt_magnitud_fase": {
        "description": "Tab separated text, decimal comma, |Z| and phase in degrees",
        "delimiter": "\t",
        "decimal": ",",
        "comment_prefix": "#",
        "header_contains": ["Freq. (Hz)", "| Z |", "Ttheta"],
        "phase_units": {"z_phase_rad": "deg"},
        "columns": {
            "frequency_hz": "Freq. (Hz)",
            "z_magnitude_ohm": "| Z |",
            "z_phase_rad": "Ttheta",
        },
    },
    "mfia_csv_impedancia_admitancia": {
        "description": "MFIA CSV with impedance and admittance components in SI units",
        "delimiter": ",",
        "decimal": ".",
        "comment_prefix": "#",
        "header_contains": ["freq_Hz", "realZ_Ohm", "imagZ_Ohm"],
        "phase_units": {},
        "columns": {
            "frequency_hz": "freq_Hz",
            "z_real_ohm": "realZ_Ohm",
            "z_imag_ohm": "imagZ_Ohm",
            "z_magnitude_ohm": "absZ_Ohm",
            "z_phase_rad": "phase_rad",
            "y_real_s": "realY_S",
            "y_imag_s": "imagY_S",
            "y_magnitude_s": "absY_S",
            "y_phase_rad": "phaseY_rad",
        },
    },
}


class TranslationError(ValueError):
    """Raised when a source file cannot be mapped to the configured schema."""


class PiezoDataTranslator:
    """Read configured source formats and normalize them to a common CSV.

    Parameters
    ----------
    formats : dict, optional
        Mapping from format name to parser configuration. If omitted, the
        built-in configurations for the two supplied sample files are used.
        A configuration specifies ``delimiter``, ``decimal``, header matching,
        optional comment prefix/encoding, phase units, and source-column map.

    Configuration example
    ----------------------
    ``{"delimiter": "\\t", "decimal": ",",
    "header_contains": ["Freq (Hz)", "Zmod"],
    "columns": {"frequency_hz": "Freq (Hz)",
    "z_magnitude_ohm": "Zmod", "z_phase_rad": "Phase"},
    "phase_units": {"z_phase_rad": "deg"}}``

    Supported input quantity keys are the normalized output keys. Magnitude
    and phase can be mapped instead of real and imaginary components; the
    missing representation is calculated. If one impedance/admittance complex
    pair is present and the other is absent, the reciprocal is calculated.
    """

    def __init__(self, formats: dict[str, dict[str, Any]] | None = None):
        self.formats = {k: dict(v) for k, v in (formats or DEFAULT_FORMATS).items()}
        if not self.formats:
            raise ValueError("At least one format configuration is required")
        for name, cfg in self.formats.items():
            if "columns" not in cfg or "header_contains" not in cfg:
                raise ValueError(f"Format {name!r} needs columns and header_contains")
            unknown = set(cfg["columns"]) - CANONICAL_KEYS
            if unknown:
                raise ValueError(f"Unknown canonical keys in {name}: {sorted(unknown)}")

    @classmethod
    def from_python_config(cls, config_path: str | Path) -> "PiezoDataTranslator":
        """Load a Python config file exposing a ``FORMATS`` dictionary."""
        path = Path(config_path).expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(path)
        spec = importlib.util.spec_from_file_location("piezo_user_format_config", path)
        if spec is None or spec.loader is None:
            raise TranslationError(f"Could not load Python config: {path}")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        if not hasattr(module, "FORMATS"):
            raise TranslationError(f"Python config {path} must define FORMATS")
        return cls(module.FORMATS)

    def list_formats(self) -> dict[str, str]:
        """Return configured format names and their short descriptions."""
        return {name: str(cfg.get("description", ""))
                for name, cfg in self.formats.items()}

    @staticmethod
    def _parse_number(value: str, decimal: str, thousands: str | None) -> float | None:
        text = value.strip()
        if not text:
            return None
        if thousands:
            text = text.replace(thousands, "")
        if decimal != ".":
            text = text.replace(decimal, ".")
        try:
            number = float(text)
        except ValueError as exc:
            raise TranslationError(f"Not a numeric value: {value!r}") from exc
        if not math.isfinite(number):
            raise TranslationError(f"Non-finite numeric value: {value!r}")
        return number

    @staticmethod
    def _read_metadata(lines: list[str], end: int, comment_prefix: str | None) -> dict[str, Any]:
        metadata: dict[str, Any] = {}
        for index, raw in enumerate(lines[:end]):
            line = raw.strip()
            if not line:
                continue
            if comment_prefix and line.startswith(comment_prefix):
                payload = line[len(comment_prefix):].strip()
                if "=" in payload:
                    key, value = payload.split("=", 1)
                    metadata[key.strip()] = value.strip()
                elif payload:
                    metadata.setdefault("source_comments", []).append(payload)
            elif "source_title" not in metadata:
                metadata["source_title"] = line
        return metadata

    def _detect(self, lines: list[str], requested: str | None) -> tuple[str, dict[str, Any], int]:
        if requested is not None:
            if requested not in self.formats:
                raise TranslationError(
                    f"Unknown format {requested!r}; available: {', '.join(self.formats)}")
            candidates = [(requested, self.formats[requested])]
        else:
            candidates = list(self.formats.items())
        for name, cfg in candidates:
            required = [str(x).casefold() for x in cfg["header_contains"]]
            for line_no, raw in enumerate(lines):
                header = raw.casefold()
                if all(token in header for token in required):
                    return name, cfg, line_no
        if requested:
            raise TranslationError(
                f"Could not find configured header for format {requested!r}")
        raise TranslationError("Could not detect input format from configured headers")

    def _detect_file(self, path: Path, requested: str | None
                     ) -> tuple[str, dict[str, Any], int, list[str], str]:
        """Find the header while reading only the file preamble into memory."""
        if requested is not None:
            if requested not in self.formats:
                raise TranslationError(
                    f"Unknown format {requested!r}; available: {', '.join(self.formats)}")
            candidates = [(requested, self.formats[requested])]
        else:
            candidates = list(self.formats.items())
        if not candidates:
            raise TranslationError("No format configurations are available")
        # Measurement exports normally share UTF-8; the selected format may
        # override it when the format name is supplied explicitly.
        encoding = candidates[0][1].get("encoding", "utf-8-sig")
        try:
            with path.open("r", encoding=encoding, newline="") as stream:
                preamble: list[str] = []
                for line_no, raw in enumerate(stream):
                    folded = raw.casefold()
                    for name, cfg in candidates:
                        required = [str(token).casefold()
                                    for token in cfg["header_contains"]]
                        if all(token in folded for token in required):
                            return name, cfg, line_no, preamble, raw
                    preamble.append(raw)
        except UnicodeDecodeError as exc:
            raise TranslationError(f"Cannot decode {path} as {encoding}") from exc
        raise TranslationError("Could not detect input format from configured headers")

    @staticmethod
    def _pandas_numpy():
        """Import optional acceleration dependencies with a clear error."""
        try:
            import numpy as np
            import pandas as pd
        except ImportError as exc:
            raise ImportError(
                "read_dataframe() needs pandas and numpy; install them or use read()") from exc
        return pd, np

    @staticmethod
    def _complete_complex_frame(df: Any, prefix: str, pd: Any, np: Any) -> None:
        """Vectorize conversion between rectangular and magnitude/phase forms."""
        unit = "ohm" if prefix == "z" else "s"
        real_key, imag_key = f"{prefix}_real_{unit}", f"{prefix}_imag_{unit}"
        mag_key = f"{prefix}_magnitude_{unit}"
        phase_key = f"{prefix}_phase_rad"
        real, imag = df[real_key], df[imag_key]
        mag, phase = df[mag_key], df[phase_key]
        has_rect = real.notna() & imag.notna()
        has_polar = mag.notna() & phase.notna()
        from_polar = ~has_rect & has_polar
        if from_polar.any():
            df.loc[from_polar, real_key] = mag[from_polar].to_numpy() * np.cos(
                phase[from_polar].to_numpy())
            df.loc[from_polar, imag_key] = mag[from_polar].to_numpy() * np.sin(
                phase[from_polar].to_numpy())
        has_rect = df[real_key].notna() & df[imag_key].notna()
        if has_rect.any():
            r = df.loc[has_rect, real_key].to_numpy(dtype=float)
            i = df.loc[has_rect, imag_key].to_numpy(dtype=float)
            df.loc[has_rect, mag_key] = np.hypot(r, i)
            df.loc[has_rect, phase_key] = np.arctan2(i, r)

    @staticmethod
    def _derive_reciprocal_frame(df: Any, pd: Any, np: Any) -> None:
        """Vectorize reciprocal-complex calculations between Z and Y."""
        zr, zi = df["z_real_ohm"], df["z_imag_ohm"]
        yr, yi = df["y_real_s"], df["y_imag_s"]
        z_complete, y_complete = zr.notna() & zi.notna(), yr.notna() & yi.notna()
        den_z = zr.pow(2) + zi.pow(2)
        use_z = z_complete & ~y_complete & den_z.gt(0)
        if use_z.any():
            df.loc[use_z, "y_real_s"] = zr[use_z] / den_z[use_z]
            df.loc[use_z, "y_imag_s"] = -zi[use_z] / den_z[use_z]
        # Re-evaluate because the Z-derived values may now make a full Y pair.
        yr, yi = df["y_real_s"], df["y_imag_s"]
        y_complete = yr.notna() & yi.notna()
        den_y = yr.pow(2) + yi.pow(2)
        use_y = y_complete & ~z_complete & den_y.gt(0)
        if use_y.any():
            df.loc[use_y, "z_real_ohm"] = yr[use_y] / den_y[use_y]
            df.loc[use_y, "z_imag_ohm"] = -yi[use_y] / den_y[use_y]

        # If only magnitudes are available, preserve the measurable magnitude
        # and derive its reciprocal without inventing a phase.
        use_z_mag = df["z_magnitude_ohm"].notna() & df["y_magnitude_s"].isna()
        use_z_mag &= df["z_magnitude_ohm"].gt(0)
        df.loc[use_z_mag, "y_magnitude_s"] = 1.0 / df.loc[use_z_mag, "z_magnitude_ohm"]
        use_y_mag = df["y_magnitude_s"].notna() & df["z_magnitude_ohm"].isna()
        use_y_mag &= df["y_magnitude_s"].gt(0)
        df.loc[use_y_mag, "z_magnitude_ohm"] = 1.0 / df.loc[use_y_mag, "y_magnitude_s"]

    def read_dataframe(self, input_path: str | Path, format_name: str | None = None
                        ) -> tuple[Any, dict[str, Any]]:
        """Read and normalize a source file to a pandas DataFrame.

        Returns ``(dataframe, metadata)``. The DataFrame always has the
        canonical columns in ``OUTPUT_COLUMNS`` order and uses NaN for missing
        quantities. Pandas parses the numeric columns in bulk, while NumPy
        vectorizes phase conversion and complex Z/Y calculations.
        """
        pd, np = self._pandas_numpy()
        path = Path(input_path).expanduser()
        chosen, cfg, header_line, preamble, raw_header = self._detect_file(
            path, format_name)
        delimiter = cfg.get("delimiter", ",")
        if delimiter == "\\t":
            delimiter = "\t"
        decimal = cfg.get("decimal", ".")
        thousands = cfg.get("thousands", None)
        encoding = cfg.get("encoding", "utf-8-sig")
        try:
            header = next(csv.reader([raw_header], delimiter=delimiter))
        except (csv.Error, StopIteration) as exc:
            raise TranslationError(f"Cannot parse header in {path.name}") from exc
        header = [str(value).strip() for value in header]
        duplicates = sorted({name for name in header if header.count(name) > 1})
        if duplicates:
            raise TranslationError(f"Duplicate column headers: {duplicates}")
        columns = cfg["columns"]
        missing = [source for source in columns.values() if source not in header]
        if missing:
            raise TranslationError(
                f"Configured source column(s) missing in {path.name}: {missing}; "
                f"available columns: {header}")
        wanted = set(columns.values())
        try:
            raw = pd.read_csv(
                path, sep=delimiter, decimal=decimal, thousands=thousands,
                skiprows=header_line, header=0, encoding=encoding,
                usecols=lambda name: str(name).strip() in wanted,
                skipinitialspace=True,
                on_bad_lines=("skip" if cfg.get("skip_invalid_rows", False) else "error"),
            )
        except Exception as exc:
            # Keep source detail while avoiding exposing pandas internals as API.
            raise TranslationError(f"Could not parse {path.name}: {exc}") from exc
        raw.columns = [str(name).strip() for name in raw.columns]
        if raw.columns.duplicated().any():
            raise TranslationError(f"Duplicate source columns in {path.name}")
        # pandas may normalize blank lines automatically; verify required cols
        # after parsing as a guard against malformed exports.
        missing = [source for source in columns.values() if source not in raw.columns]
        if missing:
            raise TranslationError(f"Source columns missing after parsing: {missing}")

        frame = pd.DataFrame(index=raw.index, columns=OUTPUT_COLUMNS, dtype="float64")
        phase_units = cfg.get("phase_units", {})
        for target, source in columns.items():
            values = pd.to_numeric(raw[source], errors="coerce")
            nonempty = raw[source].notna() & raw[source].astype(str).str.strip().ne("")
            if values[nonempty].isna().any():
                bad = raw.loc[values.isna() & nonempty, source].iloc[0]
                raise TranslationError(f"Non-numeric value in {source}: {bad!r}")
            numeric = values.to_numpy(dtype=float, na_value=np.nan)
            if not np.isfinite(numeric[~np.isnan(numeric)]).all():
                raise TranslationError(f"Non-finite values in source column {source!r}")
            if target.endswith("phase_rad"):
                unit = str(phase_units.get(target, "rad")).casefold()
                if unit in ("deg", "degree", "degrees"):
                    values = np.deg2rad(values)
                elif unit not in ("rad", "radian", "radians"):
                    raise TranslationError(f"Unsupported phase unit {unit!r}")
            frame[target] = values.to_numpy(dtype=float, na_value=np.nan)

        self._complete_complex_frame(frame, "z", pd, np)
        self._complete_complex_frame(frame, "y", pd, np)
        self._derive_reciprocal_frame(frame, pd, np)
        self._complete_complex_frame(frame, "z", pd, np)
        self._complete_complex_frame(frame, "y", pd, np)
        frame = frame.reindex(columns=OUTPUT_COLUMNS)

        comment_prefix = cfg.get("comment_prefix", "#")
        metadata = self._read_metadata(preamble, len(preamble), comment_prefix)
        skipped_rows = 0
        if cfg.get("skip_invalid_rows", False):
            with path.open("r", encoding=encoding, newline="") as stream:
                for _ in range(header_line+1):
                    next(stream, None)
                expected_rows = sum(1 for line in stream if line.strip())
            skipped_rows = max(0, expected_rows-len(frame))
        metadata.update({
            "source_format": chosen,
            "source_file": path.name,
            "row_count": int(len(frame)),
            "skipped_invalid_rows": skipped_rows,
            "zero_frequency_rows": int(frame["frequency_hz"].eq(0).sum()),
        })
        if frame.empty:
            raise TranslationError(f"No measurement rows found in {path}")
        return frame, metadata

    def read(self, input_path: str | Path, format_name: str | None = None
             ) -> tuple[list[dict[str, float | None]], dict[str, Any]]:
        """Parse a source file and return normalized rows plus source metadata.

        Parameters
        ----------
        input_path : path-like
            Source TXT/CSV path.
        format_name : str, optional
            Explicit config name. If omitted, format is detected from each
            config's ``header_contains`` tokens.

        Returns
        -------
        rows, metadata : tuple
            Rows use the fixed ``OUTPUT_COLUMNS`` schema; missing data is None.
            Metadata contains source preamble and comment key/value pairs.
        """
        path = Path(input_path).expanduser()
        cfg_encoding = "utf-8-sig"
        if format_name in self.formats:
            cfg_encoding = self.formats[format_name].get("encoding", cfg_encoding)
        try:
            lines = path.read_text(encoding=cfg_encoding).splitlines()
        except UnicodeDecodeError as exc:
            raise TranslationError(f"Cannot decode {path} as {cfg_encoding}") from exc
        if not lines:
            raise TranslationError(f"Input file is empty: {path}")

        chosen_name, cfg, header_line = self._detect(lines, format_name)
        delimiter = cfg.get("delimiter", ",")
        if delimiter == "\\t":
            delimiter = "\t"
        decimal = cfg.get("decimal", ".")
        thousands = cfg.get("thousands", None)
        comment_prefix = cfg.get("comment_prefix", "#")
        metadata = self._read_metadata(lines, header_line, comment_prefix)
        metadata["source_format"] = chosen_name
        metadata["source_file"] = path.name

        reader = csv.reader(lines[header_line:], delimiter=delimiter)
        try:
            headers = next(reader)
        except StopIteration as exc:
            raise TranslationError(f"Missing header in {path}") from exc
        headers = [h.strip() for h in headers]
        duplicate_headers = {h for h in headers if headers.count(h) > 1}
        if duplicate_headers:
            raise TranslationError(f"Duplicate column headers: {sorted(duplicate_headers)}")
        index = {header: i for i, header in enumerate(headers)}
        columns = cfg["columns"]
        missing = [source for source in columns.values() if source not in index]
        if missing:
            raise TranslationError(
                f"Configured source column(s) missing in {path.name}: {missing}; "
                f"available columns: {headers}")

        rows: list[dict[str, float | None]] = []
        invalid_rows = 0
        for row_number, values in enumerate(reader, start=header_line+2):
            if not values or all(not value.strip() for value in values):
                continue
            if len(values) != len(headers):
                if cfg.get("skip_invalid_rows", False):
                    invalid_rows += 1
                    continue
                raise TranslationError(
                    f"Row {row_number} has {len(values)} fields; expected {len(headers)}")
            normalized: dict[str, float | None] = {key: None for key in OUTPUT_COLUMNS}
            try:
                for target, source in columns.items():
                    value = self._parse_number(values[index[source]], decimal, thousands)
                    if value is not None and target.endswith("phase_rad"):
                        unit = cfg.get("phase_units", {}).get(target, "rad").casefold()
                        if unit in ("deg", "degree", "degrees"):
                            value = math.radians(value)
                        elif unit not in ("rad", "radian", "radians"):
                            raise TranslationError(f"Unsupported phase unit {unit!r}")
                    normalized[target] = value
                self._complete_complex_pair(normalized, "z")
                self._complete_complex_pair(normalized, "y")
                self._derive_reciprocal(normalized)
            except (TranslationError, IndexError) as exc:
                if cfg.get("skip_invalid_rows", False):
                    invalid_rows += 1
                    continue
                raise TranslationError(f"{path.name}, row {row_number}: {exc}") from exc
            rows.append(normalized)

        if not rows:
            raise TranslationError(f"No measurement rows found in {path}")
        metadata["row_count"] = len(rows)
        metadata["skipped_invalid_rows"] = invalid_rows
        metadata["zero_frequency_rows"] = sum(1 for r in rows if r["frequency_hz"] == 0)
        return rows, metadata

    @staticmethod
    def _complete_complex_pair(row: dict[str, float | None], prefix: str) -> None:
        """Fill missing rectangular or polar values for z or y from the other."""
        real_key, imag_key = f"{prefix}_real_{'ohm' if prefix == 'z' else 's'}", \
                             f"{prefix}_imag_{'ohm' if prefix == 'z' else 's'}"
        mag_key, phase_key = (f"{prefix}_magnitude_{'ohm' if prefix == 'z' else 's'}",
                              f"{prefix}_phase_rad")
        real, imag = row[real_key], row[imag_key]
        mag, phase = row[mag_key], row[phase_key]
        if real is not None and imag is not None:
            row[mag_key] = math.hypot(real, imag)
            row[phase_key] = math.atan2(imag, real)
        elif mag is not None and phase is not None:
            row[real_key] = mag*math.cos(phase)
            row[imag_key] = mag*math.sin(phase)

    @staticmethod
    def _derive_reciprocal(row: dict[str, float | None]) -> None:
        """Calculate missing admittance from impedance or vice versa."""
        zr, zi = row["z_real_ohm"], row["z_imag_ohm"]
        yr, yi = row["y_real_s"], row["y_imag_s"]
        if zr is not None and zi is not None and (yr is None or yi is None):
            denominator = zr*zr + zi*zi
            if denominator > 0:
                row["y_real_s"], row["y_imag_s"] = zr/denominator, -zi/denominator
                PiezoDataTranslator._complete_complex_pair(row, "y")
        elif yr is not None and yi is not None and (zr is None or zi is None):
            denominator = yr*yr + yi*yi
            if denominator > 0:
                row["z_real_ohm"], row["z_imag_ohm"] = yr/denominator, -yi/denominator
                PiezoDataTranslator._complete_complex_pair(row, "z")
        elif row["z_magnitude_ohm"] is not None and row["y_magnitude_s"] is None:
            zmag = row["z_magnitude_ohm"]
            if zmag > 0:
                row["y_magnitude_s"] = 1.0/zmag
        elif row["y_magnitude_s"] is not None and row["z_magnitude_ohm"] is None:
            ymag = row["y_magnitude_s"]
            if ymag > 0:
                row["z_magnitude_ohm"] = 1.0/ymag

    def write_csv(self, rows: list[dict[str, float | None]], output_path: str | Path) -> Path:
        """Write normalized rows with the fixed column order and SI units."""
        target = Path(output_path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=OUTPUT_COLUMNS, extrasaction="ignore")
            writer.writeheader()
            for row in rows:
                writer.writerow({key: "" if row.get(key) is None else format(row[key], ".12g")
                                 for key in OUTPUT_COLUMNS})
        return target

    def write_dataframe(self, dataframe: Any, output_path: str | Path) -> Path:
        """Write a canonical DataFrame efficiently as normalized CSV.

        The input must contain all columns in ``OUTPUT_COLUMNS``. Extra columns
        are dropped so the output has the exact translator schema.
        """
        missing = [column for column in OUTPUT_COLUMNS if column not in dataframe.columns]
        if missing:
            raise TranslationError(f"DataFrame is missing canonical columns: {missing}")
        target = Path(output_path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        dataframe.loc[:, OUTPUT_COLUMNS].to_csv(
            target, index=False, encoding="utf-8", na_rep="", float_format="%.12g")
        return target

    def convert(self, input_path: str | Path, output_csv: str | Path,
                format_name: str | None = None,
                metadata_json: str | Path | None = None) -> dict[str, Any]:
        """Convert a file using pandas/NumPy when available, then save CSV.

        Falls back to the standard-library parser if pandas or NumPy is not
        installed. Both paths produce the same canonical CSV schema.
        """
        try:
            dataframe, metadata = self.read_dataframe(input_path, format_name)
        except ImportError:
            rows, metadata = self.read(input_path, format_name=format_name)
            output_path = self.write_csv(rows, output_csv)
        else:
            output_path = self.write_dataframe(dataframe, output_csv)
        metadata["normalized_file"] = output_path.name
        if metadata_json is not None:
            meta_path = Path(metadata_json).expanduser()
            meta_path.parent.mkdir(parents=True, exist_ok=True)
            metadata["metadata_file"] = meta_path.name
            meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
        return metadata


def main() -> None:
    """Command-line entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", help="Source measurement file")
    parser.add_argument("output", nargs="?", help="Normalized output CSV")
    parser.add_argument("--config", help="Python file with a FORMATS dictionary")
    parser.add_argument("--format", dest="format_name", help="Force one configured format")
    parser.add_argument("--metadata", help="Optional JSON metadata sidecar path")
    parser.add_argument("--list-formats", action="store_true", help="List known formats")
    args = parser.parse_args()
    translator = (PiezoDataTranslator.from_python_config(args.config)
                  if args.config else PiezoDataTranslator())
    if args.list_formats:
        for name, description in translator.list_formats().items():
            print(f"{name}: {description}")
        return
    if not args.input or not args.output:
        parser.error("input and output are required unless --list-formats is used")
    metadata = translator.convert(args.input, args.output, args.format_name, args.metadata)
    print(f"Converted {metadata['source_file']} ({metadata['source_format']}): "
          f"{metadata['row_count']} rows -> {metadata['normalized_file']}")
    if metadata.get("zero_frequency_rows"):
        print(f"Notice: retained {metadata['zero_frequency_rows']} zero-frequency row(s).")


if __name__ == "__main__":
    main()
