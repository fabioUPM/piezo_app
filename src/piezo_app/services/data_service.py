"""Coordinate translation, validation, and export of measurement data."""

from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Any

import pandas as pd

from ..data.piezo_data_translator import OUTPUT_COLUMNS
from ..data.piezo_data_translator import PiezoDataTranslator
from ..data.piezo_data_validator import ValidationReport, validate_dataframe


PACKAGE_DATA = Path(__file__).resolve().parents[1] / "data"
FORMAT_CONFIG = PACKAGE_DATA / "piezo_format_configs.py"


class DataService:
    """High-level API used by the GUI; keeps parsing details out of widgets."""

    def __init__(self) -> None:
        self.translator = PiezoDataTranslator.from_python_config(FORMAT_CONFIG)

    def load_and_validate(
        self, input_path: str | Path, format_name: str | None = None
    ) -> tuple[Any, dict[str, Any], ValidationReport]:
        """Normalize a source file and validate the in-memory DataFrame."""
        path = Path(input_path).expanduser().resolve()
        dataframe, metadata = self.translator.read_dataframe(path, format_name)
        report = validate_dataframe(dataframe, path=str(path))
        return dataframe, metadata, report

    def load_many_and_merge(
        self, input_paths: list[str | Path]
    ) -> tuple[Any, dict[str, Any], ValidationReport]:
        """Normalize several sweeps, merge them by frequency, and validate.

        Exact frequency overlaps between different source files are reduced to
        one sample. The retained row is the one with the most populated
        canonical quantities; ties favor the file selected first. Close but
        unequal frequencies remain separate and no interpolation is done.
        Duplicate frequency rows found only inside one input file are kept.
        """
        paths = [Path(path).expanduser().resolve() for path in input_paths]
        if not paths:
            raise ValueError("Select at least one measurement file.")

        frames = []
        file_details = []
        for source_order, path in enumerate(paths):
            frame, file_metadata = self.translator.read_dataframe(path)
            frame = frame.copy()
            frame["_piezo_source_order"] = source_order
            file_details.append({
                "path": str(path),
                "name": path.name,
                "format": file_metadata.get("source_format", "unknown"),
                "row_count": int(len(frame)),
            })
            frames.append(frame)

        combined = pd.concat(frames, ignore_index=True)
        input_row_count = int(len(combined))
        value_columns = [column for column in OUTPUT_COLUMNS
                         if column != "frequency_hz"]
        combined["_piezo_completeness"] = combined[value_columns].notna().sum(axis=1)

        valid_frequency = combined["frequency_hz"].notna()
        valid_rows = combined.loc[valid_frequency].copy()
        invalid_rows = combined.loc[~valid_frequency].copy()
        removed_duplicates = 0

        if not valid_rows.empty:
            files_per_frequency = valid_rows.groupby(
                "frequency_hz", sort=False
            )["_piezo_source_order"].transform("nunique")
            overlap_rows = valid_rows.loc[files_per_frequency > 1].copy()
            non_overlap_rows = valid_rows.loc[files_per_frequency <= 1].copy()

            # Only overlaps between distinct files are collapsed. Completeness
            # is the first tie-breaker, and selection order is deterministic.
            overlap_rows = overlap_rows.sort_values(
                ["_piezo_completeness", "_piezo_source_order"],
                ascending=[False, True],
                kind="mergesort",
            )
            overlap_rows = overlap_rows.drop_duplicates(
                subset="frequency_hz", keep="first"
            )
            removed_duplicates = int(
                int((files_per_frequency > 1).sum()) - len(overlap_rows)
            )
            valid_rows = pd.concat(
                [non_overlap_rows, overlap_rows], ignore_index=False
            )

        result = pd.concat([valid_rows, invalid_rows], ignore_index=True)
        result = result.sort_values(
            "frequency_hz", kind="mergesort", na_position="last"
        ).reset_index(drop=True)
        result = result.loc[:, OUTPUT_COLUMNS]

        report = validate_dataframe(result, path="; ".join(str(path) for path in paths))
        metadata = {
            "source_files": file_details,
            "source_file_count": len(paths),
            "input_row_count": input_row_count,
            "duplicate_frequency_rows_removed": removed_duplicates,
            "row_count": int(len(result)),
            "source_formats": sorted({item["format"] for item in file_details}),
        }
        return result, metadata, report

    def export_csv(
        self,
        dataframe: Any,
        output_path: str | Path,
        *,
        selection_labels: dict[int, str] | None = None,
    ) -> Path:
        """Write normalized measurements and optional labels for selected rows.

        When ``selection_labels`` is supplied, append a ``selection_label``
        column. Rows that were not selected contain an empty value.
        """
        if selection_labels is None:
            return self.translator.write_dataframe(dataframe, output_path)

        missing = [column for column in OUTPUT_COLUMNS if column not in dataframe.columns]
        if missing:
            raise ValueError(f"DataFrame is missing canonical columns: {missing}")
        frame = dataframe.loc[:, OUTPUT_COLUMNS].copy()
        labels = pd.Series("", index=frame.index, dtype="object")
        for row_index, label in selection_labels.items():
            if isinstance(row_index, int) and 0 <= row_index < len(frame):
                labels.iloc[row_index] = str(label)
        frame["selection_label"] = labels
        target = Path(output_path).expanduser()
        target.parent.mkdir(parents=True, exist_ok=True)
        frame.to_csv(target, index=False, encoding="utf-8", na_rep="", float_format="%.12g")
        return target

    def export_mode_dataset_json(
        self,
        output_path: str | Path,
        *,
        shape: str,
        mode_values: dict[str, dict[str, float]],
        source_paths: list[str | Path],
        warnings: list[str] | None = None,
        mode_parameters: dict[str, dict[str, float]] | None = None,
    ) -> Path:
        """Write M1/M2 resonance data using valid JSON nulls for missing modes."""
        allowed_shapes = {"Cuadrado", "Disco", "Cilindro", "Zumbador", "Paralelepipedo"}
        if shape not in allowed_shapes:
            raise ValueError(f"Forma no válida: {shape}")

        def json_frequency(value: object) -> float | None:
            try:
                number = float(value)
            except (TypeError, ValueError):
                return None
            return number if math.isfinite(number) else None

        from .phase_crossing_analysis import MODE_PARAMETER_COLUMNS

        modes = {}
        for name, values in mode_values.items():
            parameters = (mode_parameters or {}).get(name, {})
            modes[name] = {
                key: json_frequency(values.get(key) if key in ("resonance_hz", "antiresonance_hz") else parameters.get(key))
                for key in MODE_PARAMETER_COLUMNS
            }
        for name in ("M1", "M2"):
            modes.setdefault(name, {key: None for key in MODE_PARAMETER_COLUMNS})

        target = Path(output_path).expanduser().resolve()
        export_warnings = list(warnings or [])
        relative_sources = []
        for item in source_paths:
            source = Path(item).expanduser().resolve()
            try:
                relative_sources.append(Path(os.path.relpath(source, target.parent)).as_posix())
            except ValueError:
                # Windows cannot express a relative path across drives.
                relative_sources.append(source.name)
                export_warnings.append(f"Origen en otra unidad: solo se guardó el nombre {source.name}; ruta no resoluble desde el JSON.")
        payload = {
            "schema_version": "piezo-mode-dataset/v2",
            "shape": shape,
            "modes": modes,
            "source_files": relative_sources,
            "analysis_method": "robust_phase_crossing_pairs",
            "warnings": export_warnings,
        }
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
        return target
