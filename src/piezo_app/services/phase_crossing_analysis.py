"""Robust phase-crossing groups and M1/M2 pair extraction.

The detector preserves raw sign crossings of ``Im(Z)`` but reports grouped,
validated crossings to avoid interpreting small alternating samples near zero as
independent modes. Consecutive accepted groups are paired by frequency: the
lower frequency is the outward crossing (resonance) and the higher frequency
is the return crossing (antiresonance).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from scipy.ndimage import median_filter
from scipy.signal import savgol_filter


MODE_PARAMETER_COLUMNS = (
    "resonance_hz", "antiresonance_hz", "frequency_spacing_hz",
    "frequency_ratio_fp_fs", "keff_squared_effective", "keff_effective",
    "conductance_peak_hz", "bandwidth_3db_hz", "q_3db_estimate",
    "z_at_resonance_ohm", "z_at_antiresonance_ohm",
    "y_at_resonance_s", "y_at_antiresonance_s",
    "conductance_at_resonance_s", "conductance_at_antiresonance_s",
    "susceptance_at_resonance_s", "susceptance_at_antiresonance_s",
    "resistance_at_resonance_ohm", "resistance_at_antiresonance_ohm",
    "reactance_at_resonance_ohm", "reactance_at_antiresonance_ohm",
    "impedance_ratio_antiresonance_resonance", "conductance_ratio_resonance_antiresonance",
    "figure_of_merit_keff2_q",
    "bandwidth_left_hz", "bandwidth_right_hz", "conductance_peak_s",
    "impedance_min_frequency_hz", "impedance_min_ohm", "resistance_peak_frequency_hz", "resistance_peak_ohm",
    "impedance_peak_frequency_hz", "impedance_peak_ohm", "admittance_peak_frequency_hz", "admittance_peak_s",
    "conductance_peak_offset_hz", "impedance_min_offset_hz", "resistance_peak_offset_hz", "impedance_peak_offset_hz",
    "z_phase_resonance_rad", "z_phase_antiresonance_rad", "y_phase_resonance_rad", "y_phase_antiresonance_rad",
    "apparent_reference_frequency_hz", "apparent_capacitance_f", "apparent_loss_tangent",
    "bvd_fit_nrmse", "bvd_fit_accepted", "bvd_rm_ohm", "bvd_lm_h", "bvd_cm_f", "bvd_c0_f", "bvd_q",
)


def calculate_mode_parameters(
    dataframe: pd.DataFrame, mode_values: dict[str, dict[str, float]],
) -> dict[str, dict[str, float]]:
    """Calculate sweep-derived quantities for each available resonance pair.

    ``keff_effective`` is the frequency-ratio estimate
    ``sqrt(1 - (fs/fp)^2)``. It is useful for comparison but is *not* a
    geometry-specific IEEE material coupling coefficient. Q is obtained from
    the 3 dB conductance bandwidth after a local baseline correction.
    """
    required = {"frequency_hz", "z_real_ohm", "z_imag_ohm", "y_real_s", "y_imag_s"}
    if not required.issubset(dataframe.columns):
        return {name: _empty_mode_parameters(values) for name, values in mode_values.items()}
    data = dataframe.loc[:, sorted(required)].apply(pd.to_numeric, errors="coerce").dropna()
    data = data.loc[data["frequency_hz"] > 0].sort_values("frequency_hz")
    data = data.groupby("frequency_hz", as_index=False).mean(numeric_only=True)
    if len(data) < 5:
        return {name: _empty_mode_parameters(values) for name, values in mode_values.items()}
    frequency = data["frequency_hz"].to_numpy(float)
    z = data["z_real_ohm"].to_numpy(float) + 1j * data["z_imag_ohm"].to_numpy(float)
    y = data["y_real_s"].to_numpy(float) + 1j * data["y_imag_s"].to_numpy(float)
    result: dict[str, dict[str, float]] = {}
    for name, values in mode_values.items():
        fs, fp = _finite_value(values.get("resonance_hz")), _finite_value(values.get("antiresonance_hz"))
        parameters = _empty_mode_parameters(values)
        if not (np.isfinite(fs) and np.isfinite(fp) and frequency[0] <= fs < fp <= frequency[-1]):
            result[name] = parameters
            continue
        zfs, zfp = _interpolate_complex(frequency, z, fs), _interpolate_complex(frequency, z, fp)
        yfs, yfp = _interpolate_complex(frequency, y, fs), _interpolate_complex(frequency, y, fp)
        spacing, keff2 = fp - fs, 1.0 - (fs / fp) ** 2
        peak_hz, bandwidth, f_left, f_right = _local_conductance_bandwidth(frequency, y.real, fs, fp)
        q = peak_hz / bandwidth if np.isfinite(peak_hz) and np.isfinite(bandwidth) and bandwidth > 0 else np.nan
        parameters.update({
            "resonance_hz": fs, "antiresonance_hz": fp, "frequency_spacing_hz": spacing,
            "frequency_ratio_fp_fs": fp / fs, "keff_squared_effective": keff2,
            "keff_effective": np.sqrt(max(keff2, 0.0)), "conductance_peak_hz": peak_hz,
            "bandwidth_3db_hz": bandwidth, "q_3db_estimate": q,
            "z_at_resonance_ohm": abs(zfs), "z_at_antiresonance_ohm": abs(zfp),
            "y_at_resonance_s": abs(yfs), "y_at_antiresonance_s": abs(yfp),
            "conductance_at_resonance_s": yfs.real, "conductance_at_antiresonance_s": yfp.real,
            "susceptance_at_resonance_s": yfs.imag, "susceptance_at_antiresonance_s": yfp.imag,
            "resistance_at_resonance_ohm": zfs.real, "resistance_at_antiresonance_ohm": zfp.real,
            "reactance_at_resonance_ohm": zfs.imag, "reactance_at_antiresonance_ohm": zfp.imag,
            "impedance_ratio_antiresonance_resonance": abs(zfp) / abs(zfs) if abs(zfs) > 0 else np.nan,
            "conductance_ratio_resonance_antiresonance": yfs.real / yfp.real if yfp.real != 0 else np.nan,
            "figure_of_merit_keff2_q": keff2 * q if np.isfinite(q) else np.nan,
        })
        parameters.update(_additional_parameters(frequency, z, y, fs, fp, peak_hz, f_left, f_right, q))
        result[name] = parameters
    return result


def _finite_value(value: object) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return np.nan
    return number if np.isfinite(number) else np.nan


def _empty_mode_parameters(values: dict[str, float]) -> dict[str, float]:
    result = {key: np.nan for key in MODE_PARAMETER_COLUMNS}
    result["resonance_hz"] = _finite_value(values.get("resonance_hz"))
    result["antiresonance_hz"] = _finite_value(values.get("antiresonance_hz"))
    return result


def _interpolate_complex(frequency: np.ndarray, values: np.ndarray, target: float) -> complex:
    return complex(np.interp(target, frequency, values.real), np.interp(target, frequency, values.imag))


def _local_conductance_bandwidth(frequency: np.ndarray, conductance: np.ndarray, fs: float, fp: float) -> tuple[float, float, float, float]:
    """Return max-G frequency and its baseline-corrected 3 dB width."""
    step = float(np.median(np.diff(frequency)))
    radius = max(0.25 * (fp - fs), 6.0 * step)
    lo = int(np.searchsorted(frequency, max(frequency[0], fs - radius), side="left"))
    hi = int(np.searchsorted(frequency, min(frequency[-1], fs + radius), side="right"))
    if hi - lo < 5:
        return np.nan, np.nan, np.nan, np.nan
    peak = lo + int(np.argmax(conductance[lo:hi]))
    edge_count = max(2, min(8, (hi - lo) // 5))
    baseline = float(np.median(np.r_[conductance[lo:lo + edge_count], conductance[hi - edge_count:hi]]))
    level = baseline + 0.5 * (float(conductance[peak]) - baseline)
    if not np.isfinite(level) or conductance[peak] <= baseline:
        return float(frequency[peak]), np.nan, np.nan, np.nan
    left = next((i for i in range(peak - 1, lo - 1, -1) if conductance[i] <= level < conductance[i + 1]), None)
    right = next((i for i in range(peak, hi - 1) if conductance[i] >= level > conductance[i + 1]), None)
    if left is None or right is None:
        return float(frequency[peak]), np.nan, np.nan, np.nan
    f_left = np.interp(level, [conductance[left], conductance[left + 1]], [frequency[left], frequency[left + 1]])
    f_right = np.interp(level, [conductance[right + 1], conductance[right]], [frequency[right + 1], frequency[right]])
    width = float(f_right - f_left)
    return float(frequency[peak]), width if width > 0 else np.nan, float(f_left), float(f_right)


def _additional_parameters(frequency, z, y, fs, fp, peak_hz, f_left, f_right, q):
    """Local sample extrema and conditional, independently checked BVD fit."""
    from .advanced_resonance_analysis import AdvancedResonanceAnalyzer
    result = {"bandwidth_left_hz": f_left, "bandwidth_right_hz": f_right}
    step = float(np.median(np.diff(frequency)))
    radius = max(0.25 * (fp - fs), 6 * step)
    def extremum(values, center, maximum):
        lo = int(np.searchsorted(frequency, center - radius))
        hi = int(np.searchsorted(frequency, center + radius, side="right"))
        if hi - lo < 3:
            return np.nan, np.nan
        i = lo + int((np.argmax if maximum else np.argmin)(values[lo:hi]))
        # A boundary extremum is not a resolved local peak.
        return (float(frequency[i]), float(values[i])) if lo < i < hi - 1 else (np.nan, np.nan)
    fzmin, zmin = extremum(abs(z), fs, False)
    frmax, rmax = extremum(z.real, fp, True)
    fzmax, zmax = extremum(abs(z), fp, True)
    fymax, ymax = extremum(abs(y), fs, True)
    result.update({"conductance_peak_s": float(np.interp(peak_hz, frequency, y.real)) if np.isfinite(peak_hz) else np.nan,
        "impedance_min_frequency_hz": fzmin, "impedance_min_ohm": zmin,
        "resistance_peak_frequency_hz": frmax, "resistance_peak_ohm": rmax,
        "impedance_peak_frequency_hz": fzmax, "impedance_peak_ohm": zmax,
        "admittance_peak_frequency_hz": fymax, "admittance_peak_s": ymax,
        "conductance_peak_offset_hz": peak_hz - fs, "impedance_min_offset_hz": fzmin - fs,
        "resistance_peak_offset_hz": frmax - fp, "impedance_peak_offset_hz": fzmax - fp})
    for label, f in (("resonance", fs), ("antiresonance", fp)):
        result[f"z_phase_{label}_rad"] = float(np.angle(_interpolate_complex(frequency, z, f)))
        result[f"y_phase_{label}_rad"] = float(np.angle(_interpolate_complex(frequency, y, f)))
    # Lowest measured frequency is explicitly reported; no claim it is static.
    ref = 0
    result["apparent_reference_frequency_hz"] = float(frequency[ref])
    result["apparent_capacitance_f"] = float(y[ref].imag / (2 * np.pi * frequency[ref]))
    result["apparent_loss_tangent"] = float(y[ref].real / y[ref].imag) if y[ref].imag > 0 and y[ref].real >= 0 else np.nan
    i = int(np.argmin(abs(frequency - peak_hz))) if np.isfinite(peak_hz) else 0
    lo, hi = int(np.searchsorted(frequency, fs - radius)), int(np.searchsorted(frequency, fp + radius, side="right"))
    fit = AdvancedResonanceAnalyzer._fit_bvd(frequency, y, i, lo, hi, q) if np.isfinite(peak_hz) else {}
    nrmse = fit.get("bvd_fit_nrmse", np.nan)
    qfit, fpfit = fit.get("q_bvd_estimate", np.nan), fit.get("f_p_bvd_hz", np.nan)
    accepted = bool(fit.get("bvd_fit_success", False) and np.isfinite(q) and 0.7 <= qfit / q <= 1.3 and abs(fpfit - fp) / fp <= 0.05)
    result.update({"bvd_fit_nrmse": nrmse, "bvd_fit_accepted": float(accepted)})
    for out, key in (("bvd_rm_ohm", "r_m_ohm"), ("bvd_lm_h", "l_m_h"), ("bvd_cm_f", "c_m_f"), ("bvd_c0_f", "c_0_f"), ("bvd_q", "q_bvd_estimate")):
        result[out] = fit.get(key, np.nan) if accepted else np.nan
    return result


@dataclass
class PhaseCrossingAnalysisResult:
    """Raw crossings, grouped crossings, mode pairs, and analysis warnings."""

    raw_crossings: pd.DataFrame
    crossing_groups: pd.DataFrame
    mode_pairs: pd.DataFrame
    warnings: list[str]
    m2_unresolved: bool = False

    def m1_m2(self) -> dict[str, dict[str, float]]:
        """Return M1 and M2 frequencies; missing modes are NaN.

        M1 is the first complete pair. M2 is the last complete pair only when
        a second or later pair exists. This prevents one physical pair from
        being reported twice as M1 and M2; quality is reported separately.
        """
        empty = {"resonance_hz": float("nan"), "antiresonance_hz": float("nan")}
        result = {"M1": dict(empty), "M2": dict(empty)}
        if not self.mode_pairs.empty:
            first = self.mode_pairs.iloc[0]
            result["M1"] = {
                "resonance_hz": float(first["resonance_hz"]),
                "antiresonance_hz": float(first["antiresonance_hz"]),
            }
        if len(self.mode_pairs) >= 2 and not self.m2_unresolved:
            last = self.mode_pairs.iloc[-1]
            result["M2"] = {
                "resonance_hz": float(last["resonance_hz"]),
                "antiresonance_hz": float(last["antiresonance_hz"]),
            }
        return result


class PhaseCrossingAnalyzer:
    """Detect paired, physically supported phase crossings in one sweep.

    Parameters are deliberately moderate defaults. The actual noise threshold
    is estimated from the input's residual MAD, so the same analyser adapts to
    clean and noisy CSVs. A strong local maximum of conductance or a strong
    local minimum of ``|Z|`` keeps a mode whose phase has small internal sign
    reversals, as can happen in an irregular but physically meaningful pair.
    """

    REQUIRED_COLUMNS = {
        "frequency_hz", "z_real_ohm", "z_imag_ohm", "z_magnitude_ohm", "y_real_s",
    }

    def __init__(
        self,
        median_window: int = 5,
        savgol_window: int = 9,
        savgol_polyorder: int = 2,
        hysteresis_sigmas: float = 3.0,
        persistence_samples: int = 3,
        min_relative_group_gap: float = 0.002,
        local_step_multiplier: float = 5.0,
    ) -> None:
        if median_window < 3 or median_window % 2 == 0:
            raise ValueError("median_window must be an odd integer >= 3")
        if savgol_window < 5 or savgol_window % 2 == 0 or savgol_polyorder >= savgol_window:
            raise ValueError("savgol_window must be odd >= 5 and greater than savgol_polyorder")
        if hysteresis_sigmas <= 0 or persistence_samples < 1:
            raise ValueError("hysteresis and persistence must be positive")
        self.median_window = median_window
        self.savgol_window = savgol_window
        self.savgol_polyorder = savgol_polyorder
        self.hysteresis_sigmas = float(hysteresis_sigmas)
        self.persistence_samples = int(persistence_samples)
        self.min_relative_group_gap = float(min_relative_group_gap)
        self.local_step_multiplier = float(local_step_multiplier)

    def analyze_dataframe(self, dataframe: Any) -> PhaseCrossingAnalysisResult:
        """Return raw crossings, accepted groups and sequential mode pairs."""
        if not isinstance(dataframe, pd.DataFrame):
            raise TypeError("dataframe must be a pandas DataFrame")
        missing = self.REQUIRED_COLUMNS.difference(dataframe.columns)
        if missing:
            raise ValueError(f"Missing columns for phase-crossing analysis: {sorted(missing)}")

        columns = sorted(self.REQUIRED_COLUMNS)
        data = dataframe.loc[:, columns].apply(pd.to_numeric, errors="coerce")
        data = data.dropna().loc[lambda frame: frame["frequency_hz"] > 0]
        data = data.sort_values("frequency_hz", kind="mergesort")
        data = data.groupby("frequency_hz", as_index=False).mean(numeric_only=True)
        if len(data) < max(7, self.savgol_window):
            raise ValueError("Not enough valid samples for phase-crossing analysis")

        frequency = data["frequency_hz"].to_numpy(float)
        x_raw = data["z_imag_ohm"].to_numpy(float)
        raw_crossings = self._raw_crossings(frequency, x_raw)
        if raw_crossings.empty:
            return PhaseCrossingAnalysisResult(
                raw_crossings, self._empty_groups(), self._empty_pairs(),
                ["No sign changes were found in Im(Z); M1 and M2 are unavailable."],
            )

        smooth_window = min(self.savgol_window, len(data) if len(data) % 2 else len(data) - 1)
        x_median = median_filter(x_raw, size=self.median_window, mode="nearest")
        x_smooth = savgol_filter(x_median, smooth_window, self.savgol_polyorder, mode="interp")
        residual = x_raw - x_smooth
        noise_sigma = 1.4826 * np.median(np.abs(residual - np.median(residual)))
        hysteresis = max(self.hysteresis_sigmas * noise_sigma, np.finfo(float).eps)
        stable_sign = np.where(x_smooth > hysteresis, 1, np.where(x_smooth < -hysteresis, -1, 0))

        groups = self._group_frequencies(raw_crossings["frequency_hz"].to_numpy(float), frequency)
        rows = [
            self._evaluate_group(group, data, frequency, x_smooth, stable_sign, hysteresis)
            for group in groups
        ]
        group_table = pd.DataFrame(rows).sort_values("group_start_hz").reset_index(drop=True)
        pairs = self._sequential_pairs(group_table)
        # A rising high-frequency envelope reaching the sweep boundary can
        # indicate that the desired upper mode has not yet been measured.
        # This is deliberately a conservative ambiguity flag, not proof of
        # a harmonic or a physical-mode classifier.
        unresolved = False
        if len(pairs) >= 2:
            first_end = float(pairs.iloc[0]["antiresonance_hz"])
            modulus = 1.0 / data["z_magnitude_ohm"].to_numpy(float)
            start = int(np.searchsorted(frequency, first_end, side="right"))
            tail_n = max(5, len(frequency) // 50)
            if np.isfinite(first_end) and len(frequency) - start >= 3 * tail_n:
                smooth = median_filter(modulus, size=9, mode="nearest")
                tail = smooth[-tail_n:]
                previous = smooth[-2 * tail_n:-tail_n]
                unresolved = bool(np.isfinite(tail).all() and np.nanmedian(tail) > np.nanmedian(previous)
                                  and np.nanmedian(tail) >= 0.95 * np.nanmax(smooth[start:]))
        warnings = [
            f"Im(Z) noise estimate: {noise_sigma:.3g} ohm; hysteresis: ±{hysteresis:.3g} ohm.",
            f"{len(raw_crossings)} raw crossings were reduced to {len(group_table)} groups; {int(group_table['accepted'].sum())} groups were individually accepted.",
        ]
        if unresolved:
            warnings.append("M2 no resuelto: |Y| sigue creciendo hasta el límite del barrido; amplíe el rango y revise la gráfica. El último par podría ser un armónico o un modo distinto.")
        if len(pairs) == 0:
            warnings.append("No complete accepted pair was found; M1 and M2 are NaN.")
        elif len(pairs) == 1:
            warnings.append("One complete accepted pair was found: M1 is available and M2 is NaN.")
        return PhaseCrossingAnalysisResult(raw_crossings, group_table, pairs, warnings, unresolved)

    @staticmethod
    def _raw_crossings(frequency: np.ndarray, values: np.ndarray) -> pd.DataFrame:
        rows = []
        for index in range(len(values) - 1):
            v0, v1 = values[index], values[index + 1]
            if not ((v0 == 0 and v1 != 0) or v0 * v1 < 0):
                continue
            f0, f1 = frequency[index], frequency[index + 1]
            crossing = f0 if v0 == 0 else f1 if v1 == 0 else f0 - v0 * (f1 - f0) / (v1 - v0)
            rows.append({
                "frequency_hz": crossing,
                "lower_frequency_hz": f0,
                "upper_frequency_hz": f1,
                "x_lower_ohm": v0,
                "x_upper_ohm": v1,
            })
        return pd.DataFrame(rows)

    def _group_frequencies(self, candidates: np.ndarray, frequency: np.ndarray) -> list[list[float]]:
        groups: list[list[float]] = []
        for candidate in np.sort(candidates):
            index = int(np.clip(np.searchsorted(frequency, candidate), 1, len(frequency) - 1))
            lo, hi = max(0, index - 3), min(len(frequency), index + 4)
            local_step = float(np.median(np.diff(frequency[lo:hi])))
            gap = max(self.local_step_multiplier * local_step, self.min_relative_group_gap * candidate)
            if not groups or candidate - groups[-1][-1] > gap:
                groups.append([float(candidate)])
            else:
                groups[-1].append(float(candidate))
        return groups

    def _evaluate_group(
        self, group: list[float], data: pd.DataFrame, frequency: np.ndarray,
        x_smooth: np.ndarray, stable_sign: np.ndarray, hysteresis: float,
    ) -> dict[str, Any]:
        center = float(np.median(group))
        index = int(np.clip(np.searchsorted(frequency, center), 1, len(frequency) - 2))
        lo, hi = max(0, index - 3), min(len(frequency), index + 4)
        local_step = float(np.median(np.diff(frequency[lo:hi])))
        validation_radius = max(5 * local_step, 0.005 * center)
        window = data.loc[(data["frequency_hz"] >= center - validation_radius)
                          & (data["frequency_hz"] <= center + validation_radius)]
        edge_count = max(1, min(3, len(window) // 4))
        edge_g = float(np.median(np.r_[window["y_real_s"].iloc[:edge_count], window["y_real_s"].iloc[-edge_count:]]))
        edge_r = float(np.median(np.r_[window["z_real_ohm"].iloc[:edge_count], window["z_real_ohm"].iloc[-edge_count:]]))
        edge_z = float(np.median(np.r_[window["z_magnitude_ohm"].iloc[:edge_count], window["z_magnitude_ohm"].iloc[-edge_count:]]))
        g_ratio = float(window["y_real_s"].max() / edge_g) if edge_g > 0 else np.nan
        r_ratio = float(window["z_real_ohm"].max() / edge_r) if edge_r > 0 else np.nan
        z_peak_ratio = float(window["z_magnitude_ohm"].max() / edge_z) if edge_z > 0 else np.nan
        z_ratio = float(window["z_magnitude_ohm"].min() / edge_z) if edge_z > 0 else np.nan
        resonance_evidence = bool(g_ratio >= 1.15 or z_ratio <= 0.85)
        antiresonance_evidence = bool(r_ratio >= 1.15 or z_peak_ratio >= 1.15)
        evidence = resonance_evidence or antiresonance_evidence
        strong_evidence = bool(g_ratio >= 1.50 or z_ratio <= 0.70)
        feature_g = float(window.loc[window["y_real_s"].idxmax(), "frequency_hz"])
        feature_z = float(window.loc[window["z_magnitude_ohm"].idxmin(), "frequency_hz"])
        representative = min(group, key=lambda item: abs(item - feature_g) + abs(item - feature_z))

        nearby = np.flatnonzero((frequency[:-1] >= center - validation_radius)
                                & (frequency[:-1] <= center + validation_radius)
                                & (x_smooth[:-1] * x_smooth[1:] <= 0))
        filtered_frequency = np.nan
        persistent = False
        if nearby.size:
            crossing_index = int(nearby[np.argmin(np.abs(frequency[nearby] - center))])
            filtered_frequency = self._interpolate_zero(
                frequency[crossing_index], frequency[crossing_index + 1],
                x_smooth[crossing_index], x_smooth[crossing_index + 1],
            )
            before = -1 if x_smooth[crossing_index] < 0 else 1
            after = -before
            left = stable_sign[max(0, crossing_index - self.persistence_samples):crossing_index]
            right = stable_sign[crossing_index + 1:crossing_index + 1 + self.persistence_samples]
            persistent = (len(left) == self.persistence_samples and len(right) == self.persistence_samples
                          and (left == before).all() and (right == after).all())
        if not np.isfinite(filtered_frequency) and strong_evidence:
            filtered_frequency = representative
        accepted = bool(evidence and (persistent or strong_evidence))
        status = "accepted" if persistent and evidence else "accepted_irregular" if accepted else "ambiguous_noise"
        return {
            "group_start_hz": min(group), "group_end_hz": max(group),
            "raw_crossing_count": len(group), "crossing_hz": filtered_frequency,
            "persistent_sign": persistent, "g_peak_ratio": g_ratio,
            "z_dip_ratio": z_ratio, "r_peak_ratio": r_ratio,
            "z_peak_ratio": z_peak_ratio,
            "resonance_evidence": resonance_evidence,
            "antiresonance_evidence": antiresonance_evidence,
            "feature_g_hz": feature_g,
            "feature_z_min_hz": feature_z, "accepted": accepted,
            "status": status, "hysteresis_ohm": hysteresis,
        }

    @staticmethod
    def _interpolate_zero(f0: float, f1: float, v0: float, v1: float) -> float:
        if v0 == 0:
            return f0
        if v1 == 0 or v0 == v1:
            return f1
        return f0 - v0 * (f1 - f0) / (v1 - v0)

    @staticmethod
    def _sequential_pairs(groups: pd.DataFrame) -> pd.DataFrame:
        """Pair consecutive crossing groups in ascending frequency.

        M1 and M2 are defined by their position in the sweep: the first pair
        is M1 and the last complete pair is M2.  The evidence columns and
        status remain available to flag a pair for review, but never exclude
        a physically relevant high-frequency mode merely because it is noisy.
        """
        rows = []
        for index in range(0, len(groups) - 1, 2):
            outward, returning = groups.iloc[index], groups.iloc[index + 1]
            validated = bool(outward["resonance_evidence"]) and bool(returning["antiresonance_evidence"])
            rows.append({
                "pair_index": len(rows) + 1,
                "resonance_hz": float(outward["crossing_hz"]),
                "antiresonance_hz": float(returning["crossing_hz"]),
                "resonance_status": str(outward["status"]),
                "antiresonance_status": str(returning["status"]),
                "pair_quality": "validated" if validated else "review",
            })
        return pd.DataFrame(rows, columns=[
            "pair_index", "resonance_hz", "antiresonance_hz",
            "resonance_status", "antiresonance_status", "pair_quality",
        ])

    @staticmethod
    def _empty_groups() -> pd.DataFrame:
        return pd.DataFrame(columns=["group_start_hz", "group_end_hz", "crossing_hz", "accepted", "status"])

    @staticmethod
    def _empty_pairs() -> pd.DataFrame:
        return pd.DataFrame(columns=[
            "pair_index", "resonance_hz", "antiresonance_hz",
            "resonance_status", "antiresonance_status", "pair_quality",
        ])
