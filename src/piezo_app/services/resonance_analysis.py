"""Detect electrical resonance/antiresonance candidates in normalized CSV data.

No material constants or sample dimensions are required. Results are named
M1, M2, ... in increasing resonance frequency; physical mode names cannot be
assigned from an electrical sweep alone.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.signal import find_peaks


@dataclass
class ResonanceAnalysisResult:
    """Principal modes, their overtones, and raw spectral peak candidates."""

    modes: pd.DataFrame
    overtones: pd.DataFrame
    unclassified_candidates: pd.DataFrame
    resonance_candidates: pd.DataFrame
    antiresonance_candidates: pd.DataFrame
    warnings: list[str]


class ResonanceAnalyzer:
    """Find series-resonance and antiresonance candidates in a translated CSV.

    Resonances are detected as local maxima of conductance ``Re(Y)`` and
    antiresonances as local maxima of impedance magnitude ``|Z|``. These are
    operational spectral definitions for real, lossy measurements. The class
    uses only the standardized translator schema and does not need the raw
    instrument format, geometry, or material constants.

    Parameters
    ----------
    prominence_db:
        Minimum peak prominence in decibels. Lower it to detect weaker peaks;
        raise it to reject small ripples/noise.
    min_distance_hz:
        Optional minimum separation between peaks of the same kind. This is
        applied after peak detection and retains the most prominent peak.
    """

    FREQUENCY = "frequency_hz"

    def __init__(
        self,
        prominence_db: float = 1.5,
        min_distance_hz: float | None = None,
        principal_mode_count: int = 2,
        principal_mode_frequencies_hz: list[float] | None = None,
    ) -> None:
        if not np.isfinite(prominence_db) or prominence_db < 0:
            raise ValueError("prominence_db must be a finite non-negative number")
        if min_distance_hz is not None and (
            not np.isfinite(min_distance_hz) or min_distance_hz < 0
        ):
            raise ValueError("min_distance_hz must be finite and non-negative")
        if not isinstance(principal_mode_count, int) or principal_mode_count < 1:
            raise ValueError("principal_mode_count must be a positive integer")
        if principal_mode_frequencies_hz is not None and any(
            not np.isfinite(value) or value <= 0
            for value in principal_mode_frequencies_hz
        ):
            raise ValueError("principal mode frequencies must be finite and positive")
        self.prominence_db = float(prominence_db)
        self.min_distance_hz = min_distance_hz
        self.principal_mode_count = principal_mode_count
        self.principal_mode_frequencies_hz = principal_mode_frequencies_hz

    def analyze_csv(self, csv_path: str | Path) -> ResonanceAnalysisResult:
        """Read a translator-normalized CSV and analyze its frequency sweep."""
        path = Path(csv_path).expanduser()
        frame = pd.read_csv(path)
        return self.analyze_dataframe(frame)

    def analyze_dataframe(self, dataframe: Any) -> ResonanceAnalysisResult:
        """Analyze a normalized DataFrame and return candidate mode pairs.

        The optional GUI column ``selection_label`` is ignored. Exact duplicate
        frequencies are averaged in a temporary analysis frame, leaving the
        caller's DataFrame unchanged.
        """
        if not isinstance(dataframe, pd.DataFrame):
            raise TypeError("dataframe must be a pandas DataFrame")
        if self.FREQUENCY not in dataframe.columns:
            raise ValueError(f"Required column is missing: {self.FREQUENCY}")

        warnings: list[str] = []
        frequency = pd.to_numeric(dataframe[self.FREQUENCY], errors="coerce").to_numpy(float)
        impedance = self._complex_from_columns(dataframe, "z")
        admittance = self._complex_from_columns(dataframe, "y")

        z_valid = self._complex_valid(impedance)
        y_valid = self._complex_valid(admittance)
        if not z_valid.any() and not y_valid.any():
            raise ValueError(
                "The CSV has no usable complex impedance/admittance. Include real/imaginary "
                "columns or magnitude and phase (phase in radians)."
            )

        both = z_valid & y_valid
        if both.any():
            relative_error = np.abs(impedance[both] * admittance[both] - 1.0)
            median_error = float(np.median(relative_error))
            if median_error > 0.05:
                warnings.append(
                    f"Median consistency error |Z·Y−1| is {median_error:.3g}; inspect calibration or translated values."
                )

        # Prefer translated impedance where available, and fill missing Z rows
        # from Y. Preserve available translated Y for conductance peak detection.
        if z_valid.any():
            z = impedance.copy()
            fill = ~z_valid & y_valid & (np.abs(admittance) > 0)
            z[fill] = 1.0 / admittance[fill]
        else:
            z = np.full(len(frequency), np.nan + 1j * np.nan, dtype=complex)
            fill = y_valid & (np.abs(admittance) > 0)
            z[fill] = 1.0 / admittance[fill]
        y = admittance.copy()
        y_valid = self._complex_valid(y)
        fill_y = ~y_valid & self._complex_valid(z) & (np.abs(z) > 0)
        y[fill_y] = 1.0 / z[fill_y]

        valid = (
            np.isfinite(frequency)
            & (frequency > 0)
            & self._complex_valid(z)
            & self._complex_valid(y)
            & (np.abs(z) > 0)
        )
        if int(valid.sum()) < 5:
            raise ValueError("At least five valid positive-frequency complex samples are required")
        data = pd.DataFrame({
            "frequency_hz": frequency[valid],
            "z_real": z[valid].real,
            "z_imag": z[valid].imag,
            "y_real": y[valid].real,
            "y_imag": y[valid].imag,
        }).sort_values("frequency_hz", kind="mergesort")
        duplicate_count = int(data.duplicated("frequency_hz", keep=False).sum())
        if duplicate_count:
            warnings.append(
                f"{duplicate_count} rows share exact frequencies; complex impedance was averaged per frequency."
            )
            data = data.groupby("frequency_hz", as_index=False, sort=True).mean(numeric_only=True)
        frequency = data["frequency_hz"].to_numpy(float)
        z = data["z_real"].to_numpy(float) + 1j * data["z_imag"].to_numpy(float)
        y = data["y_real"].to_numpy(float) + 1j * data["y_imag"].to_numpy(float)
        conductance = y.real
        z_magnitude = np.abs(z)
        y_magnitude = np.abs(y)
        z_phase = np.unwrap(np.angle(z))

        resonance_candidates = self._find_candidates(
            frequency, conductance, kind="resonance", metric="conductance_max"
        )
        antiresonance_candidates = self._find_candidates(
            frequency, z_magnitude, kind="antiresonance", metric="impedance_magnitude_max"
        )
        resonance_candidates = self._add_channel_evidence(
            frequency, resonance_candidates, y_magnitude, z_magnitude, z_phase,
            candidate_kind="resonance",
        )
        antiresonance_candidates = self._add_channel_evidence(
            frequency, antiresonance_candidates, y_magnitude, z_magnitude, z_phase,
            candidate_kind="antiresonance",
        )
        if resonance_candidates.empty:
            warnings.append(
                "No conductance peak met the prominence threshold; lower prominence_db or inspect the sweep range."
            )
        if antiresonance_candidates.empty:
            warnings.append(
                "No impedance-magnitude peak met the prominence threshold; lower prominence_db or inspect the sweep range."
            )

        all_pairs = self._pair_candidates(resonance_candidates, antiresonance_candidates)
        modes, overtones, unclassified = self._classify_peak_families(
            resonance_candidates, all_pairs
        )
        if not modes.empty and modes["f_antiresonance_hz"].isna().any():
            warnings.append(
                "At least one principal mode has no later antiresonance candidate before the next detected resonance; its pair is left blank."
            )
        if not unclassified.empty:
            warnings.append(
                "Some peaks close to a principal mode could not be assigned as an overtone; inspect them as possible overlap or mode coupling."
            )
        if len(frequency) >= 2:
            spacing = np.diff(frequency)
            warnings.append(
                f"Frequency sampling intervals range from {np.min(spacing):g} to {np.max(spacing):g} Hz; "
                "interpolation does not replace measurement resolution."
            )
        warnings.append(
            "Principal modes are selected by conductance peak strength unless frequencies are supplied explicitly. M1, M2 do not identify physical mode types."
        )
        return ResonanceAnalysisResult(
            modes=modes,
            overtones=overtones,
            unclassified_candidates=unclassified,
            resonance_candidates=resonance_candidates,
            antiresonance_candidates=antiresonance_candidates,
            warnings=warnings,
        )

    def _classify_peak_families(
        self, resonances: pd.DataFrame, all_pairs: pd.DataFrame
    ) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        """Separate a small set of principal modes from spectral overtones.

        By default the strongest conductance peaks are selected as principal
        modes. Peaks between successive principal frequencies are assigned as
        overtones of the lower-frequency family by spectral order, not by an
        integer-multiple assumption. Peaks just above the final principal
        frequency are left unclassified unless they are close to an integer
        multiple (order >= 2).
        """
        mode_columns = [
            "mode", "f_resonance_hz", "f_antiresonance_hz",
            "conductance_peak_s", "resonance_prominence_db",
            "antiresonance_prominence_db", "resonance_sample_frequency_hz",
            "antiresonance_sample_frequency_hz", "channel_support_count",
            "z_phase_span_rad", "pair_status",
            "selection_method",
        ]
        overtone_columns = [
            "family", "overtone_order", "f_resonance_hz", "f_antiresonance_hz",
            "ratio_to_fundamental", "conductance_peak_s", "resonance_prominence_db",
            "antiresonance_prominence_db", "channel_support_count",
            "z_phase_span_rad", "pair_status",
        ]
        if resonances.empty:
            return (
                pd.DataFrame(columns=mode_columns),
                pd.DataFrame(columns=overtone_columns),
                pd.DataFrame(columns=[*resonances.columns, "classification"]),
            )

        candidates = resonances.sort_values("frequency_hz").reset_index(drop=True)
        if self.principal_mode_frequencies_hz is None:
            chosen_indices = list(
                candidates.nlargest(
                    min(self.principal_mode_count, len(candidates)), "sample_value"
                ).index
            )
            selection_method = "strongest conductance peaks"
        else:
            chosen_indices = []
            for target in self.principal_mode_frequencies_hz:
                available = candidates.drop(index=chosen_indices, errors="ignore")
                if available.empty:
                    break
                ratio_distance = np.abs(
                    np.log(available["frequency_hz"].to_numpy(float) / target)
                )
                chosen_indices.append(int(available.index[int(np.argmin(ratio_distance))]))
            selection_method = "user-specified principal frequency targets"
        principal = candidates.loc[chosen_indices].sort_values("frequency_hz")

        pair_lookup = {
            float(row["resonance_sample_frequency_hz"]): row
            for _, row in all_pairs.iterrows()
        }

        def pair_for(candidate: pd.Series) -> pd.Series | None:
            return pair_lookup.get(float(candidate["sample_frequency_hz"]))

        mode_rows: list[dict[str, Any]] = []
        for mode_number, (_, candidate) in enumerate(principal.iterrows(), start=1):
            pair = pair_for(candidate)
            mode_rows.append({
                "mode": f"M{mode_number}",
                "f_resonance_hz": float(candidate["frequency_hz"]),
                "f_antiresonance_hz": (
                    float(pair["f_antiresonance_hz"])
                    if pair is not None and pd.notna(pair["f_antiresonance_hz"])
                    else np.nan
                ),
                "conductance_peak_s": float(candidate["sample_value"]),
                "resonance_prominence_db": float(candidate["prominence_db"]),
                "channel_support_count": int(candidate["channel_support_count"]),
                "z_phase_span_rad": float(candidate["z_phase_span_rad"]),
                "antiresonance_prominence_db": (
                    float(pair["antiresonance_prominence_db"])
                    if pair is not None and pd.notna(pair["antiresonance_prominence_db"])
                    else np.nan
                ),
                "resonance_sample_frequency_hz": float(candidate["sample_frequency_hz"]),
                "antiresonance_sample_frequency_hz": (
                    float(pair["antiresonance_sample_frequency_hz"])
                    if pair is not None and pd.notna(pair["antiresonance_sample_frequency_hz"])
                    else np.nan
                ),
                "pair_status": (
                    str(pair["pair_status"]) if pair is not None
                    else "sin candidata de antirresonancia"
                ),
                "selection_method": selection_method,
            })
        modes = pd.DataFrame(mode_rows, columns=mode_columns)

        principal_freqs = modes["f_resonance_hz"].to_numpy(float)
        selected_samples = set(float(value) for value in modes["resonance_sample_frequency_hz"])
        remaining = candidates.loc[
            ~candidates["sample_frequency_hz"].astype(float).isin(selected_samples)
        ].sort_values("frequency_hz")
        overtone_rows: list[dict[str, Any]] = []
        unclassified_rows: list[dict[str, Any]] = []
        family_orders = {f"M{i + 1}": 1 for i in range(len(principal_freqs))}

        for _, candidate in remaining.iterrows():
            frequency_hz = float(candidate["frequency_hz"])
            lower = np.flatnonzero(principal_freqs < frequency_hz)
            pair = pair_for(candidate)
            if lower.size == 0:
                unclassified_rows.append({
                    **candidate.to_dict(),
                    "candidate_antiresonance_hz": (
                        float(pair["f_antiresonance_hz"])
                        if pair is not None and pd.notna(pair["f_antiresonance_hz"])
                        else np.nan
                    ),
                    "candidate_pair_status": str(pair["pair_status"]) if pair is not None else "sin pareja candidata",
                    "classification": "below first principal mode",
                })
                continue
            family_index = int(lower[-1])
            family_name = f"M{family_index + 1}"
            fundamental = float(principal_freqs[family_index])
            ratio = frequency_hz / fundamental

            # Below the next principal mode, classify by order within the
            # family. Frequencies need not be integer multiples for a disk's
            # radial overtones.
            has_next_principal = family_index + 1 < len(principal_freqs)
            next_principal = (
                principal_freqs[family_index + 1]
                if has_next_principal
                else np.inf
            )
            if has_next_principal and frequency_hz < next_principal:
                family_orders[family_name] += 1
                order = family_orders[family_name]
                overtone_rows.append({
                    "family": family_name,
                    "overtone_order": order,
                    "f_resonance_hz": frequency_hz,
                    "f_antiresonance_hz": (
                        float(pair["f_antiresonance_hz"])
                        if pair is not None and pd.notna(pair["f_antiresonance_hz"])
                        else np.nan
                    ),
                    "ratio_to_fundamental": ratio,
                    "conductance_peak_s": float(candidate["sample_value"]),
                    "resonance_prominence_db": float(candidate["prominence_db"]),
                    "channel_support_count": int(candidate["channel_support_count"]),
                    "z_phase_span_rad": float(candidate["z_phase_span_rad"]),
                    "antiresonance_prominence_db": (
                        float(pair["antiresonance_prominence_db"])
                        if pair is not None and pd.notna(pair["antiresonance_prominence_db"])
                        else np.nan
                    ),
                    "pair_status": str(pair["pair_status"]) if pair is not None else "sin pareja candidata",
                })
                continue

            harmonic_order = int(round(ratio))
            relative_distance = abs(ratio - harmonic_order) / harmonic_order if harmonic_order else np.inf
            if harmonic_order >= 2 and relative_distance <= 0.08:
                family_orders[family_name] += 1
                overtone_rows.append({
                    "family": family_name,
                    "overtone_order": harmonic_order,
                    "f_resonance_hz": frequency_hz,
                    "f_antiresonance_hz": (
                        float(pair["f_antiresonance_hz"])
                        if pair is not None and pd.notna(pair["f_antiresonance_hz"])
                        else np.nan
                    ),
                    "ratio_to_fundamental": ratio,
                    "conductance_peak_s": float(candidate["sample_value"]),
                    "resonance_prominence_db": float(candidate["prominence_db"]),
                    "channel_support_count": int(candidate["channel_support_count"]),
                    "z_phase_span_rad": float(candidate["z_phase_span_rad"]),
                    "antiresonance_prominence_db": (
                        float(pair["antiresonance_prominence_db"])
                        if pair is not None and pd.notna(pair["antiresonance_prominence_db"])
                        else np.nan
                    ),
                    "pair_status": str(pair["pair_status"]) if pair is not None else "sin pareja candidata",
                })
            else:
                unclassified_rows.append({
                    **candidate.to_dict(),
                    "candidate_antiresonance_hz": (
                        float(pair["f_antiresonance_hz"])
                        if pair is not None and pd.notna(pair["f_antiresonance_hz"])
                        else np.nan
                    ),
                    "candidate_pair_status": str(pair["pair_status"]) if pair is not None else "sin pareja candidata",
                    "classification": f"near {family_name}; not an integer harmonic (ratio {ratio:.4g})",
                })

        return (
            modes,
            pd.DataFrame(overtone_rows, columns=overtone_columns),
            pd.DataFrame(unclassified_rows),
        )

    @staticmethod
    def _complex_valid(values: np.ndarray) -> np.ndarray:
        return np.isfinite(values.real) & np.isfinite(values.imag)

    @classmethod
    def _complex_from_columns(cls, frame: pd.DataFrame, prefix: str) -> np.ndarray:
        """Build Z or Y from components, falling back to magnitude/phase."""
        values = np.full(len(frame), np.nan + 1j * np.nan, dtype=complex)
        real_name = "z_real_ohm" if prefix == "z" else "y_real_s"
        imag_name = "z_imag_ohm" if prefix == "z" else "y_imag_s"
        magnitude_name = "z_magnitude_ohm" if prefix == "z" else "y_magnitude_s"
        phase_name = "z_phase_rad" if prefix == "z" else "y_phase_rad"
        if real_name in frame.columns and imag_name in frame.columns:
            real = pd.to_numeric(frame[real_name], errors="coerce").to_numpy(float)
            imag = pd.to_numeric(frame[imag_name], errors="coerce").to_numpy(float)
            valid = np.isfinite(real) & np.isfinite(imag)
            values[valid] = real[valid] + 1j * imag[valid]
        if magnitude_name in frame.columns and phase_name in frame.columns:
            magnitude = pd.to_numeric(frame[magnitude_name], errors="coerce").to_numpy(float)
            phase = pd.to_numeric(frame[phase_name], errors="coerce").to_numpy(float)
            valid = (
                ~cls._complex_valid(values)
                & np.isfinite(magnitude)
                & (magnitude >= 0)
                & np.isfinite(phase)
            )
            values[valid] = magnitude[valid] * np.exp(1j * phase[valid])
        return values

    def _find_candidates(
        self,
        frequency: np.ndarray,
        response: np.ndarray,
        *,
        kind: str,
        metric: str,
    ) -> pd.DataFrame:
        valid = np.isfinite(response) & (response > 0)
        if int(valid.sum()) != len(response):
            # Preserve sweep order and allow gaps by splitting into finite runs;
            # each run is searched separately so NaNs cannot create false peaks.
            indices = np.flatnonzero(valid)
        else:
            indices = np.arange(len(response))
        if indices.size < 3:
            return self._empty_candidates()

        levels_db = np.full(response.shape, np.nan, dtype=float)
        levels_db[valid] = (
            10.0 * np.log10(response[valid])
            if kind == "resonance"
            else 20.0 * np.log10(response[valid])
        )
        finite_levels = np.isfinite(levels_db)
        indices = indices[finite_levels[indices]]
        if indices.size < 3:
            return self._empty_candidates()
        # Split runs on invalid samples to avoid treating a gap as a smooth sweep.
        run_edges = np.flatnonzero(np.diff(indices) > 1) + 1
        runs = np.split(indices, run_edges)
        found: list[dict[str, float | str]] = []
        for run in runs:
            if run.size < 3:
                continue
            peaks, properties = find_peaks(
                levels_db[run], prominence=self.prominence_db
            )
            for local_i, prominence in zip(peaks, properties["prominences"]):
                sample_i = int(run[local_i])
                refined_hz = self._quadratic_peak_frequency(
                    frequency[run], levels_db[run], int(local_i)
                )
                found.append({
                    "frequency_hz": refined_hz,
                    "sample_frequency_hz": float(frequency[sample_i]),
                    "sample_value": float(response[sample_i]),
                    "prominence_db": float(prominence),
                    "sample_interval_hz": float(max(
                        frequency[sample_i] - frequency[sample_i - 1] if sample_i > 0 else 0.0,
                        frequency[sample_i + 1] - frequency[sample_i] if sample_i + 1 < len(frequency) else 0.0,
                    )),
                    "kind": kind,
                    "metric": metric,
                })
        candidates = pd.DataFrame(found, columns=self._candidate_columns())
        if candidates.empty:
            return self._empty_candidates()
        candidates = candidates.sort_values("frequency_hz", kind="mergesort").reset_index(drop=True)
        if self.min_distance_hz:
            candidates = self._enforce_minimum_distance(candidates)
        return candidates

    @staticmethod
    def _add_channel_evidence(
        frequency: np.ndarray,
        candidates: pd.DataFrame,
        y_magnitude: np.ndarray,
        z_magnitude: np.ndarray,
        z_phase: np.ndarray,
        *,
        candidate_kind: str,
    ) -> pd.DataFrame:
        """Cross-check a detected peak against the other translated channels.

        Resonance candidates are compared to a nearby |Y| maximum and |Z|
        minimum. Antiresonance candidates are compared to a nearby |Y| minimum.
        The local unwrapped Z phase span is reported as additional evidence.
        """
        result = candidates.copy()
        if candidate_kind == "resonance":
            result["support_y_peak_hz"] = np.nan
            result["support_z_minimum_hz"] = np.nan
        else:
            result["support_y_minimum_hz"] = np.nan
        result["z_phase_span_rad"] = np.nan
        result["channel_support_count"] = 0
        for row_index, row in result.iterrows():
            f0 = float(row["sample_frequency_hz"])
            step = float(row["sample_interval_hz"])
            window = max(0.005 * f0, 3.0 * step)
            in_window = np.abs(frequency - f0) <= window
            phase_values = z_phase[in_window & np.isfinite(z_phase)]
            phase_span = (
                float(np.ptp(phase_values)) if phase_values.size >= 2 else 0.0
            )
            support_count = int(phase_span >= 0.1)
            if candidate_kind == "resonance":
                y_valid = in_window & np.isfinite(y_magnitude)
                z_valid = in_window & np.isfinite(z_magnitude)
                if y_valid.any():
                    y_index = int(np.flatnonzero(y_valid)[np.argmax(y_magnitude[y_valid])])
                    y_frequency = float(frequency[y_index])
                    result.at[row_index, "support_y_peak_hz"] = y_frequency
                    support_count += int(abs(y_frequency - f0) <= window)
                if z_valid.any():
                    z_index = int(np.flatnonzero(z_valid)[np.argmin(z_magnitude[z_valid])])
                    z_frequency = float(frequency[z_index])
                    result.at[row_index, "support_z_minimum_hz"] = z_frequency
                    support_count += int(abs(z_frequency - f0) <= window)
            else:
                y_valid = in_window & np.isfinite(y_magnitude)
                if y_valid.any():
                    y_index = int(np.flatnonzero(y_valid)[np.argmin(y_magnitude[y_valid])])
                    y_frequency = float(frequency[y_index])
                    result.at[row_index, "support_y_minimum_hz"] = y_frequency
                    support_count += int(abs(y_frequency - f0) <= window)
            result.at[row_index, "z_phase_span_rad"] = phase_span
            result.at[row_index, "channel_support_count"] = support_count
        result["channel_support_count"] = result["channel_support_count"].astype(int)
        return result

    @staticmethod
    def _quadratic_peak_frequency(
        frequency: np.ndarray, levels_db: np.ndarray, local_i: int
    ) -> float:
        """Use a local parabola for sub-bin peak placement when well behaved."""
        if local_i <= 0 or local_i >= len(frequency) - 1:
            return float(frequency[local_i])
        x = frequency[local_i - 1:local_i + 2] - frequency[local_i]
        y = levels_db[local_i - 1:local_i + 2]
        try:
            a, b, _ = np.polyfit(x, y, 2)
        except (ValueError, np.linalg.LinAlgError):
            return float(frequency[local_i])
        offset = -b / (2.0 * a) if a < 0 else np.nan
        if np.isfinite(offset) and x[0] <= offset <= x[-1]:
            return float(frequency[local_i] + offset)
        return float(frequency[local_i])

    def _enforce_minimum_distance(self, candidates: pd.DataFrame) -> pd.DataFrame:
        ranked = candidates.sort_values("prominence_db", ascending=False)
        kept: list[int] = []
        for index, row in ranked.iterrows():
            if all(
                abs(float(row["frequency_hz"]) - float(candidates.loc[other, "frequency_hz"]))
                >= self.min_distance_hz
                for other in kept
            ):
                kept.append(index)
        return candidates.loc[kept].sort_values("frequency_hz").reset_index(drop=True)

    @staticmethod
    def _candidate_columns() -> list[str]:
        return [
            "frequency_hz", "sample_frequency_hz", "sample_value",
            "prominence_db", "sample_interval_hz", "kind", "metric",
        ]

    @classmethod
    def _empty_candidates(cls) -> pd.DataFrame:
        return pd.DataFrame(columns=cls._candidate_columns())

    @staticmethod
    def _pair_candidates(
        resonances: pd.DataFrame, antiresonances: pd.DataFrame
    ) -> pd.DataFrame:
        columns = [
            "mode", "f_resonance_hz", "f_antiresonance_hz",
            "resonance_prominence_db", "antiresonance_prominence_db",
            "resonance_sample_frequency_hz", "antiresonance_sample_frequency_hz",
            "pair_status",
        ]
        if resonances.empty:
            return pd.DataFrame(columns=columns)
        rows: list[dict[str, Any]] = []
        resonance_rows = resonances.sort_values("frequency_hz").reset_index(drop=True)
        anti_rows = antiresonances.sort_values("frequency_hz").reset_index(drop=True)
        for i, resonance in resonance_rows.iterrows():
            f_res = float(resonance["frequency_hz"])
            next_res = (
                float(resonance_rows.loc[i + 1, "frequency_hz"])
                if i + 1 < len(resonance_rows)
                else np.inf
            )
            possible = anti_rows.loc[
                (anti_rows["frequency_hz"] > f_res)
                & (anti_rows["frequency_hz"] < next_res)
            ]
            if possible.empty:
                rows.append({
                    "mode": f"M{i + 1}",
                    "f_resonance_hz": f_res,
                    "f_antiresonance_hz": np.nan,
                    "resonance_prominence_db": float(resonance["prominence_db"]),
                    "antiresonance_prominence_db": np.nan,
                    "resonance_sample_frequency_hz": float(resonance["sample_frequency_hz"]),
                    "antiresonance_sample_frequency_hz": np.nan,
                    "pair_status": "sin candidata posterior entre resonancias",
                })
                continue
            anti = possible.iloc[0]
            rows.append({
                "mode": f"M{i + 1}",
                "f_resonance_hz": f_res,
                "f_antiresonance_hz": float(anti["frequency_hz"]),
                "resonance_prominence_db": float(resonance["prominence_db"]),
                "antiresonance_prominence_db": float(anti["prominence_db"]),
                "resonance_sample_frequency_hz": float(resonance["sample_frequency_hz"]),
                "antiresonance_sample_frequency_hz": float(anti["sample_frequency_hz"]),
                "pair_status": "pareja candidata por orden espectral",
            })
        return pd.DataFrame(rows, columns=columns)
