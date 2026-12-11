"""Experimental signal-processing and unsupervised-ML resonance candidates.

This module is deliberately separate from :mod:`resonance_analysis`. It
compares feature-based peak detection on the standardized complex Z/Y sweep,
Savitzky-Golay pre-smoothing, a continuous-wavelet peak detector, and a
reproducible two-cluster k-means description of the multichannel candidates.
None of these methods assigns a confirmed physical mode or proves that a peak
is an overtone; measurements alone provide no labeled ground truth.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from scipy.cluster.vq import kmeans2
from scipy.optimize import least_squares
from scipy.signal import find_peaks, find_peaks_cwt, peak_prominences, savgol_filter
from .resonance_analysis import ResonanceAnalyzer


@dataclass
class AdvancedResonanceResult:
    """Candidate tables returned by each experimental method.

    ``methods`` contains the multichannel DSP candidates, smoothed DSP
    candidates, CWT conductance candidates, and k-means annotations. The
    latter clusters candidates already detected by multichannel DSP; it is
    exploratory and is not an independent resonance detector.
    """

    methods: dict[str, pd.DataFrame]
    comparisons: pd.DataFrame
    parameters: dict[str, pd.DataFrame]
    derived_data: pd.DataFrame
    correlations: dict[str, pd.DataFrame]
    metadata_summary: pd.DataFrame
    warnings: list[str]


class AdvancedResonanceAnalyzer:
    """Compare signal-processing approaches on a normalized Z/Y dataframe.

    Peak frequencies are measured at input sample locations (no invented
    sub-bin precision). Peak prominence is measured on per-channel signals
    scaled between their 1st and 99th percentiles. The optional Savitzky-Golay
    filter operates on sample index; for strongly nonuniform sweeps this is an
    approximation and should be interpreted alongside the raw method.

    Parameters
    ----------
    prominence:
        Minimum normalized prominence, between 0 and 1, for each channel.
    smooth_window:
        Odd Savitzky-Golay window length in samples.
    cwt_widths:
        Wavelet widths in samples for the conductance candidate detector.
    merge_relative_tolerance:
        Maximum fractional frequency separation used to consolidate
        detections from different channels into one candidate.
    random_seed:
        Seed for deterministic k-means initialization.
    """

    FREQUENCY = "frequency_hz"

    def __init__(
        self,
        prominence: float = 0.06,
        smooth_window: int = 11,
        cwt_widths: tuple[int, ...] = (2, 3, 5, 8, 13),
        merge_relative_tolerance: float = 0.004,
        random_seed: int = 7,
        max_parameter_candidates: int = 12,
    ) -> None:
        # The explicit validation keeps notebook parameter edits safe.
        if not np.isfinite(prominence) or not 0 <= prominence <= 1:
            raise ValueError("prominence must be finite and between 0 and 1")
        if not isinstance(smooth_window, int) or smooth_window < 5 or smooth_window % 2 == 0:
            raise ValueError("smooth_window must be an odd integer >= 5")
        if not cwt_widths or any(not isinstance(w, int) or w < 1 for w in cwt_widths):
            raise ValueError("cwt_widths must contain positive integers")
        if not np.isfinite(merge_relative_tolerance) or merge_relative_tolerance <= 0:
            raise ValueError("merge_relative_tolerance must be positive and finite")
        if not isinstance(max_parameter_candidates, int) or max_parameter_candidates < 1:
            raise ValueError("max_parameter_candidates must be a positive integer")
        self.prominence = float(prominence)
        self.smooth_window = smooth_window
        self.cwt_widths = tuple(cwt_widths)
        self.merge_relative_tolerance = float(merge_relative_tolerance)
        self.random_seed = int(random_seed)
        self.max_parameter_candidates = max_parameter_candidates

    def analyze_dataframe(self, dataframe: Any) -> AdvancedResonanceResult:
        """Run all methods on a translator-normalized dataframe."""
        if not isinstance(dataframe, pd.DataFrame):
            raise TypeError("dataframe must be a pandas DataFrame")
        if self.FREQUENCY not in dataframe:
            raise ValueError(f"Required column is missing: {self.FREQUENCY}")

        frame = dataframe.copy()
        frame[self.FREQUENCY] = pd.to_numeric(frame[self.FREQUENCY], errors="coerce")
        frame = frame.loc[np.isfinite(frame[self.FREQUENCY]) & (frame[self.FREQUENCY] > 0)]
        frame = frame.sort_values(self.FREQUENCY).groupby(self.FREQUENCY, as_index=False).mean(numeric_only=True)
        frequency = frame[self.FREQUENCY].to_numpy(float)
        if frequency.size < max(10, self.smooth_window):
            raise ValueError("Not enough valid samples for the selected filter window")

        y = self._complex(frame, "y_real_s", "y_imag_s", "y_magnitude_s", "y_phase_rad")
        z = self._complex(frame, "z_real_ohm", "z_imag_ohm", "z_magnitude_ohm", "z_phase_rad")
        valid = self._finite_complex(y) & self._finite_complex(z) & (np.abs(z) > 0)
        if valid.sum() < max(10, self.smooth_window):
            raise ValueError("Not enough valid complex Z/Y samples to analyze")
        frequency, y, z = frequency[valid], y[valid], z[valid]

        phase_z = np.unwrap(np.angle(z))
        # Smooth phase before differentiation so quantization noise does not
        # dominate the derivative channel.
        phase_window = min(21, len(phase_z) if len(phase_z) % 2 else len(phase_z) - 1)
        phase_smooth = savgol_filter(phase_z, phase_window, polyorder=2, mode="interp")
        phase_slope = np.abs(np.gradient(phase_smooth, frequency))
        signals = {
            "G=Re(Y)": y.real,
            "|B=Im(Y)|": np.abs(y.imag),
            "|Y|": np.abs(y),
            "-|Z|_dB": -20.0 * np.log10(np.maximum(np.abs(z), np.finfo(float).tiny)),
            "|dφZ/df|": phase_slope,
        }

        raw = self._detect_multichannel(frequency, signals, smooth=False)
        smooth = self._detect_multichannel(frequency, signals, smooth=True)
        for table in (raw, smooth):
            table["g_sample_s"] = [float(y.real[int(i)]) for i in table.get("sample_index", [])]
        cwt = self._detect_wavelet(frequency, self._scale(signals["G=Re(Y)"]), y.real)
        clusters = self._cluster_candidates(raw)
        baseline = self._baseline_candidates(frequency, y, z)
        methods = {
            "baseline_g_db": baseline,
            "multichannel_dsp": raw,
            "smoothed_dsp": smooth,
            "wavelet_g": cwt,
            "ml_kmeans_annotations": clusters,
        }
        derived = self._derive_relationships(frame.loc[valid].reset_index(drop=True), frequency, y, z)
        correlations = {
            "pearson": derived.select_dtypes(include=[np.number]).corr(method="pearson"),
            "spearman": derived.select_dtypes(include=[np.number]).corr(method="spearman"),
        }
        metadata_summary = self._metadata_summary(dataframe)
        baseline_frequencies = baseline["frequency_hz"].to_numpy(float)
        parameters = {
            name: self._extract_parameters(frequency, y, z, candidates, baseline_frequencies)
            for name, candidates in methods.items()
            if name != "ml_kmeans_annotations"
        }
        comparisons = self._compare(methods, parameters)
        warnings = [
            "No hay etiquetas de referencia: el acuerdo entre métodos mide consistencia, no exactitud física.",
            "El k-means agrupa las candidatas DSP; no es un detector independiente ni asigna tipos de modo.",
            "Savitzky-Golay y CWT trabajan en índice de muestra; el barrido no uniforme puede sesgar sus escalas.",
            "El Q por ancho de banda y los parámetros BVD son estimaciones de una ventana local; los modos acoplados pueden invalidar el ajuste de un solo modo.",
            "Las correlaciones entre columnas del barrido están condicionadas por la frecuencia y autocorrelación de muestras; no implican causalidad.",
        ]
        return AdvancedResonanceResult(methods, comparisons, parameters, derived,
                                       correlations, metadata_summary, warnings)

    def _detect_multichannel(
        self, frequency: np.ndarray, signals: dict[str, np.ndarray], smooth: bool
    ) -> pd.DataFrame:
        detections: list[dict[str, Any]] = []
        for name, signal in signals.items():
            scaled = self._scale(signal)
            if smooth:
                window = min(self.smooth_window, len(scaled) if len(scaled) % 2 else len(scaled) - 1)
                if window >= 5:
                    scaled = savgol_filter(scaled, window_length=window, polyorder=2, mode="interp")
            peaks, properties = find_peaks(scaled, prominence=self.prominence)
            prominences = properties.get("prominences", np.zeros(len(peaks)))
            for index, prominence in zip(peaks, prominences):
                detections.append({
                    "index": int(index), "frequency_hz": float(frequency[index]),
                    "signal": name, "normalized_prominence": float(prominence),
                    "sample_value": float(signal[index]),
                })
        return self._merge_detections(frequency, detections, "smoothed_dsp" if smooth else "multichannel_dsp")

    def _detect_wavelet(
        self, frequency: np.ndarray, conductance: np.ndarray, raw_conductance: np.ndarray
    ) -> pd.DataFrame:
        peak_indices = find_peaks_cwt(conductance, self.cwt_widths)
        # CWT locations need not be local maxima; refine each within its scale
        # neighborhood before measuring prominence.
        peaks = []
        radius = max(self.cwt_widths)
        local_maxima = find_peaks(conductance)[0]
        for index in peak_indices:
            nearby = local_maxima[np.abs(local_maxima - index) <= radius]
            if nearby.size:
                peaks.append(int(nearby[np.argmax(conductance[nearby])]))
        peaks = np.asarray(sorted(set(i for i in peaks if 0 < i < len(conductance) - 1)), dtype=int)
        if peaks.size == 0:
            return self._empty_candidates()
        prominence = peak_prominences(conductance, peaks)[0]
        keep = prominence >= self.prominence
        rows = [
            {"frequency_hz": float(frequency[i]), "sample_frequency_hz": float(frequency[i]),
             "sample_index": int(i), "support_count": 1, "supporting_signals": "G=Re(Y)",
             "score": float(p), "normalized_prominence": float(p), "sample_value": float(raw_conductance[i]),
             "g_sample_s": float(raw_conductance[i]),
             "method": "wavelet_g"}
            for i, p in zip(peaks[keep], prominence[keep])
        ]
        return pd.DataFrame(rows, columns=self._candidate_columns()).sort_values("frequency_hz").reset_index(drop=True)

    def _merge_detections(
        self, frequency: np.ndarray, detections: list[dict[str, Any]], method: str
    ) -> pd.DataFrame:
        if not detections:
            return self._empty_candidates()
        detections.sort(key=lambda d: d["frequency_hz"])
        groups: list[list[dict[str, Any]]] = []
        for detection in detections:
            if not groups:
                groups.append([detection]); continue
            previous = groups[-1][0]
            f0, f1 = previous["frequency_hz"], detection["frequency_hz"]
            i = int(np.clip(detection["index"], 1, len(frequency) - 1))
            spacing = max(frequency[i] - frequency[i - 1], np.finfo(float).eps)
            tolerance = max(self.merge_relative_tolerance * f1, 3.0 * spacing)
            if f1 - f0 <= tolerance:
                groups[-1].append(detection)
            else:
                groups.append([detection])
        rows = []
        for group in groups:
            weights = np.array([max(d["normalized_prominence"], 1e-9) for d in group])
            freq_values = np.array([d["frequency_hz"] for d in group])
            unique_signals = sorted(set(d["signal"] for d in group))
            representative = group[int(np.argmax(weights))]
            rows.append({
                "frequency_hz": float(np.average(freq_values, weights=weights)),
                "sample_frequency_hz": float(representative["frequency_hz"]),
                "sample_index": int(representative["index"]),
                "support_count": len(unique_signals),
                "supporting_signals": ", ".join(unique_signals),
                "score": float(weights.sum()),
                "normalized_prominence": float(max(weights)),
                "sample_value": float(representative["sample_value"]),
                "method": method,
            })
        return pd.DataFrame(rows, columns=self._candidate_columns()).sort_values("frequency_hz").reset_index(drop=True)

    def _cluster_candidates(self, candidates: pd.DataFrame) -> pd.DataFrame:
        """Add unsupervised k-means labels to DSP candidates when feasible."""
        if len(candidates) < 2:
            result = candidates.copy()
            result["ml_cluster"] = pd.Series(dtype="Int64")
            result["ml_cluster_note"] = "insufficient candidates"
            return result
        features = np.column_stack([
            np.log10(candidates["frequency_hz"].to_numpy(float)),
            candidates["score"].to_numpy(float),
            candidates["support_count"].to_numpy(float),
            candidates["normalized_prominence"].to_numpy(float),
        ])
        center = np.median(features, axis=0)
        scale = np.median(np.abs(features - center), axis=0)
        scale[scale < 1e-12] = 1.0
        standardized = (features - center) / scale
        codebook, labels = kmeans2(standardized.astype(float), 2, minit="points", seed=self.random_seed)
        result = candidates.copy()
        result["ml_cluster"] = labels.astype(int)
        result["ml_cluster_note"] = "unsupervised feature group; no physical meaning"
        # Distance to assigned centroid is a relative descriptor, not a probability.
        result["ml_distance"] = np.linalg.norm(standardized - codebook[labels], axis=1)
        return result

    def _derive_relationships(
        self, frame: pd.DataFrame, frequency: np.ndarray, y: np.ndarray, z: np.ndarray
    ) -> pd.DataFrame:
        """Preserve numeric input columns and add physically related channels."""
        result = frame.select_dtypes(include=[np.number]).copy()
        omega = 2.0 * np.pi * frequency
        zmag, ymag = np.abs(z), np.abs(y)
        result["derived_g_s"] = y.real
        result["derived_b_s"] = y.imag
        result["derived_r_ohm"] = z.real
        result["derived_x_ohm"] = z.imag
        result["derived_y_magnitude_s"] = ymag
        result["derived_z_magnitude_ohm"] = zmag
        result["derived_y_phase_rad"] = np.angle(y)
        result["derived_z_phase_rad"] = np.angle(z)
        result["derived_power_factor"] = np.divide(y.real, ymag, out=np.full_like(ymag, np.nan), where=ymag > 0)
        result["derived_electrical_loss_ratio"] = np.divide(y.real, np.abs(y.imag), out=np.full_like(ymag, np.nan), where=np.abs(y.imag) > 0)
        result["derived_apparent_capacitance_f"] = np.divide(y.imag, omega, out=np.full_like(ymag, np.nan), where=omega > 0)
        result["derived_zy_relative_error"] = np.abs(z * y - 1.0)
        result["derived_phase_reciprocity_error_rad"] = np.angle(z * y)
        for magnitude, phase, actual, complex_values, prefix in (
            ("z_magnitude_ohm", "z_phase_rad", zmag, z, "z"),
            ("y_magnitude_s", "y_phase_rad", ymag, y, "y"),
        ):
            if magnitude in frame:
                measured_mag = pd.to_numeric(frame[magnitude], errors="coerce").to_numpy(float)
                result[f"derived_{prefix}_magnitude_consistency_error"] = measured_mag - actual
            if phase in frame:
                measured_phase = pd.to_numeric(frame[phase], errors="coerce").to_numpy(float)
                result[f"derived_{prefix}_phase_consistency_error_rad"] = np.angle(np.exp(1j * (measured_phase - np.angle(complex_values))))
        result["derived_frequency_log10_hz"] = np.log10(frequency)
        return result

    def _baseline_candidates(self, frequency: np.ndarray, y: np.ndarray, z: np.ndarray) -> pd.DataFrame:
        """Return the established conductance-prominence detector in common schema."""
        frame = pd.DataFrame({
            "frequency_hz": frequency,
            "y_real_s": y.real, "y_imag_s": y.imag,
            "z_real_ohm": z.real, "z_imag_ohm": z.imag,
        })
        result = ResonanceAnalyzer(prominence_db=1.5).analyze_dataframe(frame)
        detected = result.resonance_candidates
        rows = []
        for _, peak in detected.iterrows():
            index = int(np.argmin(np.abs(frequency - float(peak["sample_frequency_hz"]))))
            rows.append({
                "frequency_hz": float(peak["frequency_hz"]),
                "sample_frequency_hz": float(peak["sample_frequency_hz"]),
                "sample_index": index,
                "support_count": int(peak.get("channel_support_count", 1)),
                "supporting_signals": "G=Re(Y)",
                "score": float(peak["prominence_db"]),
                "normalized_prominence": float(np.clip(peak["prominence_db"] / 20.0, 0, 1)),
                "sample_value": float(peak["sample_value"]),
                "g_sample_s": float(peak["sample_value"]),
                "method": "baseline_g_db",
            })
        return pd.DataFrame(rows, columns=self._candidate_columns()).sort_values("frequency_hz").reset_index(drop=True)

    @staticmethod
    def _metadata_summary(dataframe: pd.DataFrame) -> pd.DataFrame:
        """Summarize nonnumeric selection labels without treating them as physics."""
        if "selection_label" not in dataframe:
            return pd.DataFrame(columns=["selection_label", "sample_count"])
        return (dataframe["selection_label"].fillna("(sin etiqueta)")
                .astype(str).value_counts(dropna=False).rename_axis("selection_label")
                .reset_index(name="sample_count"))

    def _extract_parameters(
        self, frequency: np.ndarray, y: np.ndarray, z: np.ndarray,
        candidates: pd.DataFrame, anchor_frequencies: np.ndarray,
    ) -> pd.DataFrame:
        """Estimate IEEE characteristic frequencies, BW/Q and a local BVD fit."""
        columns = [
            "method", "candidate_frequency_hz", "support_count", "f_m_max_admittance_hz",
            "f_s_max_conductance_hz", "f_r_zero_susceptance_hz",
            "f_n_max_impedance_hz", "f_p_max_resistance_hz", "f_a_zero_reactance_hz",
            "resonance_antiresonance_spacing_hz", "keff_effective_estimate", "figure_of_merit_m_estimate",
            "bandwidth_3db_hz", "q_3db_estimate", "bvd_fit_success", "bvd_fit_nrmse",
            "f_s_bvd_hz", "f_p_bvd_hz", "q_bvd_estimate", "r_m_ohm", "l_m_h",
            "c_m_f", "c_0_f", "g_0_s", "bvd_fit_validation", "parameter_status",
        ]
        if candidates.empty:
            return pd.DataFrame(columns=columns)
        # Q and BVD are defined around a series-resonance branch. Do not fit
        # antiresonance-only peaks or phase extrema as though they were fs.
        if "supporting_signals" in candidates:
            series = candidates.loc[candidates["supporting_signals"].str.contains("G=Re\\(Y\\)", regex=True)].copy()
        else:
            series = candidates.copy()  # CWT is conductance-only by definition.
        # Restrict parameter extraction to conductance candidates that agree
        # with the existing dB-prominence baseline; unmatched DSP events remain
        # visible in ``methods`` but are not assigned a Q or BVD branch.
        if not series.empty and anchor_frequencies.size:
            accepted = []
            for _, item in series.iterrows():
                fc = float(item["frequency_hz"])
                distance = np.abs(anchor_frequencies - fc)
                nearest = int(np.argmin(distance))
                if distance[nearest] <= max(fc * self.merge_relative_tolerance, 3.0 * np.median(np.diff(frequency))):
                    item = item.copy()
                    item["frequency_hz"] = float(anchor_frequencies[nearest])
                    accepted.append(item)
            series = pd.DataFrame(accepted) if accepted else series.iloc[0:0]
        if series.empty:
            return pd.DataFrame(columns=columns)
        series = series.sort_values("score", ascending=False).reset_index(drop=True)
        unique_rows = []
        for _, item in series.iterrows():
            fi = float(item["frequency_hz"])
            if all(abs(fi - float(old["frequency_hz"])) / fi > 0.006 for old in unique_rows):
                unique_rows.append(item)
        all_centers = np.asarray(anchor_frequencies, dtype=float)
        if not all_centers.size:
            all_centers = np.sort(np.array([float(item["frequency_hz"]) for item in unique_rows]))
        selected = pd.DataFrame(unique_rows).nlargest(self.max_parameter_candidates, "score").sort_values("frequency_hz")
        g_centers = all_centers
        rows: list[dict[str, Any]] = []
        g, b, r, x = y.real, y.imag, z.real, z.imag
        ymag, zmag = np.abs(y), np.abs(z)
        median_step = float(np.median(np.diff(frequency)))
        for _, candidate in selected.iterrows():
            fc = float(candidate["frequency_hz"])
            previous = g_centers[g_centers < fc]
            following = g_centers[g_centers > fc]
            left_hz = max(float(frequency[0]), (float(previous[-1]) + fc) / 2.0) if previous.size else float(frequency[0])
            right_hz = min(float(frequency[-1]), (fc + float(following[0])) / 2.0) if following.size else float(frequency[-1])
            lo = int(np.searchsorted(frequency, left_hz, side="left"))
            hi = int(np.searchsorted(frequency, right_hz, side="right"))
            if hi - lo < 7:
                rows.append({"method": candidate["method"], "candidate_frequency_hz": fc,
                             "support_count": candidate["support_count"], "parameter_status": "ventana local insuficiente"})
                continue
            fs_search_lo = max(lo, int(np.searchsorted(frequency, fc * 0.995, side="left")))
            fs_search_hi = min(hi, int(np.searchsorted(frequency, fc * 1.005, side="right")))
            if fs_search_hi - fs_search_lo < 3:
                fs_search_lo, fs_search_hi = lo, hi
            fs_i = fs_search_lo + int(np.argmax(g[fs_search_lo:fs_search_hi]))
            fs = float(frequency[fs_i])
            shape_radius = max(0.02 * fs, 12.0 * median_step)
            shape_lo = max(lo, int(np.searchsorted(frequency, fs - shape_radius, side="left")))
            shape_hi = min(hi, int(np.searchsorted(frequency, fs + shape_radius, side="right")))
            fm_i = shape_lo + int(np.argmax(ymag[shape_lo:shape_hi]))
            # In a lossy resonator, the impedance/resistance antiresonance is
            # searched after fs and before the next conductance resonance.
            anti_lo = min(max(fs_i + 1, lo), hi - 1)
            fn_i = anti_lo + int(np.argmax(zmag[anti_lo:hi]))
            fp_i = anti_lo + int(np.argmax(r[anti_lo:hi]))
            fn = float(frequency[fn_i])
            fr = self._nearest_zero(frequency, b, fs_i, shape_lo, shape_hi)
            fa = self._nearest_zero(frequency, x, fn_i, anti_lo, hi)
            bw = self._half_power_bandwidth(frequency, g, fs_i, shape_lo, shape_hi)
            q_bw = fs / bw if bw is not None and bw > 0 else np.nan
            fit = self._fit_bvd(frequency, y, fs_i, lo, hi, q_bw)
            f_p_measured = float(frequency[fp_i])
            # A small complex residual alone can accept an underconstrained
            # one-branch fit. Require its derived Q and antiresonance to agree
            # with the independently measured local curve as a plausibility
            # check. This is conservative and does not turn either estimate
            # into ground truth.
            if fit["bvd_fit_success"]:
                q_fit = fit["q_bvd_estimate"]
                fp_fit = fit["f_p_bvd_hz"]
                q_consistent = (np.isfinite(q_bw) and np.isfinite(q_fit) and q_bw > 0
                                and 0.7 <= q_fit / q_bw <= 1.3)
                fp_consistent = (np.isfinite(fp_fit) and f_p_measured > fs
                                 and abs(fp_fit - f_p_measured) / f_p_measured <= 0.05)
                fit["bvd_fit_success"] = bool(q_consistent and fp_consistent)
                failed_checks = []
                if not q_consistent:
                    failed_checks.append("Q BVD differs from bandwidth Q by more than 30%")
                if not fp_consistent:
                    failed_checks.append("BVD fp differs from measured max-R by more than 5%")
                fit["bvd_fit_validation"] = ("accepted: Q and fp agree with measured curve"
                                             if not failed_checks else "; ".join(failed_checks))
            else:
                fit["bvd_fit_validation"] = "local fit failed convergence/residual/bounds/frequency checks"
            keff2 = max(0.0, (f_p_measured**2 - fs**2) / f_p_measured**2) if f_p_measured >= fs else np.nan
            q_for_m = fit["q_bvd_estimate"] if fit["bvd_fit_success"] else q_bw
            merit = (keff2 * q_for_m / max(1.0 - keff2, 1e-12)) if np.isfinite(keff2) and np.isfinite(q_for_m) else np.nan
            rows.append({
                "method": str(candidate["method"]), "candidate_frequency_hz": fc,
                "support_count": int(candidate["support_count"]),
                "f_m_max_admittance_hz": float(frequency[fm_i]),
                "f_s_max_conductance_hz": fs, "f_r_zero_susceptance_hz": fr,
                "f_n_max_impedance_hz": fn, "f_p_max_resistance_hz": f_p_measured,
                "f_a_zero_reactance_hz": fa, "bandwidth_3db_hz": bw,
                "resonance_antiresonance_spacing_hz": f_p_measured - fs,
                "keff_effective_estimate": float(np.sqrt(keff2)) if np.isfinite(keff2) else np.nan,
                "figure_of_merit_m_estimate": merit,
                "q_3db_estimate": q_bw, **fit,
                "parameter_status": "local estimate; inspect isolation and fit residual",
            })
        return pd.DataFrame(rows, columns=columns)

    @staticmethod
    def _nearest_zero(frequency: np.ndarray, values: np.ndarray, center: int, lo: int, hi: int) -> float:
        crossings = np.flatnonzero(values[lo:hi - 1] * values[lo + 1:hi] <= 0) + lo
        if not crossings.size:
            return np.nan
        index = int(crossings[np.argmin(np.abs(crossings - center))])
        y0, y1 = values[index], values[index + 1]
        if y1 == y0:
            return float(frequency[index])
        return float(frequency[index] - y0 * (frequency[index + 1] - frequency[index]) / (y1 - y0))

    @staticmethod
    def _half_power_bandwidth(
        frequency: np.ndarray, conductance: np.ndarray, peak: int, lo: int, hi: int
    ) -> float | None:
        edge_count = max(2, min(8, (hi - lo) // 5))
        baseline = float(np.median(np.r_[conductance[lo:lo + edge_count], conductance[hi - edge_count:hi]]))
        peak_value = float(conductance[peak])
        level = baseline + 0.5 * (peak_value - baseline)
        if not np.isfinite(level) or peak_value <= baseline:
            return None
        left = next((i for i in range(peak - 1, lo - 1, -1) if conductance[i] <= level < conductance[i + 1]), None)
        right = next((i for i in range(peak, hi - 1) if conductance[i] >= level > conductance[i + 1]), None)
        if left is None or right is None:
            return None
        f_left = np.interp(level, [conductance[left], conductance[left + 1]], [frequency[left], frequency[left + 1]])
        f_right = np.interp(level, [conductance[right + 1], conductance[right]], [frequency[right + 1], frequency[right]])
        width = float(f_right - f_left)
        return width if width > 0 else None

    @staticmethod
    def _fit_bvd(
        frequency: np.ndarray, y: np.ndarray, fs_index: int, lo: int, hi: int, q_initial: float
    ) -> dict[str, Any]:
        """Fit one lossy BVD branch plus C0 and leakage conductance locally."""
        missing = {"bvd_fit_success": False, "bvd_fit_nrmse": np.nan, "f_s_bvd_hz": np.nan,
                   "f_p_bvd_hz": np.nan, "q_bvd_estimate": np.nan, "r_m_ohm": np.nan,
                   "l_m_h": np.nan, "c_m_f": np.nan, "c_0_f": np.nan, "g_0_s": np.nan,
                   "bvd_fit_validation": "fit not available/insufficient local samples"}
        count = hi - lo
        center_f = float(frequency[fs_index])
        radius_hz = 0.015 * center_f
        fit_lo = max(lo, int(np.searchsorted(frequency, center_f - radius_hz, side="left")))
        fit_hi = min(hi, int(np.searchsorted(frequency, center_f + radius_hz, side="right")))
        if fit_hi - fit_lo < 12:
            return missing
        f = frequency[fit_lo:fit_hi]
        measured = y[fit_lo:fit_hi]
        omega = 2.0 * np.pi * f
        f0 = float(frequency[fs_index])
        edge = max(2, len(f) // 8)
        c0_guess = float(np.median(np.abs(measured.imag[np.r_[:edge, len(f)-edge:]]) / omega[np.r_[:edge, len(f)-edge:]]))
        c0_guess = max(c0_guess, 1e-12)
        g0 = float(np.median(measured.real[np.r_[:edge, len(f)-edge:]]))
        rm_guess = 1.0 / max(float(np.max(measured.real) - g0), 1e-9)
        q_guess = float(np.clip(q_initial if np.isfinite(q_initial) else 50.0, 5.0, 1e5))
        cm_guess = 1.0 / (2.0 * np.pi * f0 * rm_guess * q_guess)
        lm_guess = 1.0 / ((2.0 * np.pi * f0) ** 2 * cm_guess)
        scale = max(float(np.median(np.abs(measured))), float(np.max(np.abs(measured))) * 0.05, 1e-10)
        # Window-edge samples still contain motional conductance for a narrow
        # resonance. Fit the parallel leakage G0 instead of freezing it to
        # that contaminated edge median.
        initial = np.r_[np.log([c0_guess, rm_guess, lm_guess, cm_guess]), g0 / scale]

        def residual(parameters: np.ndarray) -> np.ndarray:
            c0, rm, lm, cm = np.exp(parameters[:4])
            fitted_g0 = parameters[4] * scale
            z_m = rm + 1j * omega * lm + 1.0 / (1j * omega * cm)
            predicted = fitted_g0 + 1j * omega * c0 + 1.0 / z_m
            error = (predicted - measured) / scale
            return np.r_[error.real, error.imag]

        lower = np.r_[np.log([1e-15, 1e-4, 1e-10, 1e-15]), -1e3]
        upper = np.r_[np.log([1e-2, 1e9, 1e5, 1e-2]), 1e3]
        try:
            fit = least_squares(residual, initial, bounds=(lower, upper), max_nfev=600, loss="soft_l1")
            c0, rm, lm, cm = np.exp(fit.x[:4])
            fitted_g0 = fit.x[4] * scale
            fs_fit = 1.0 / (2.0 * np.pi * np.sqrt(lm * cm))
            q_fit = 2.0 * np.pi * fs_fit * lm / rm
            fp_fit = fs_fit * np.sqrt(1.0 + cm / c0)
            nrmse = float(np.sqrt(np.mean(residual(fit.x) ** 2)))
            near_parameter_bound = bool(np.any(fit.x[:4] - lower[:4] < 0.03)
                                        or np.any(upper[:4] - fit.x[:4] < 0.03))
            acceptable = bool(fit.success and nrmse < 0.10 and abs(fs_fit - f0) / f0 < 0.02
                              and 1.0 <= q_fit <= 1e5 and not near_parameter_bound)
            return {"bvd_fit_success": acceptable, "bvd_fit_nrmse": nrmse,
                    "f_s_bvd_hz": float(fs_fit), "f_p_bvd_hz": float(fp_fit),
                    "q_bvd_estimate": float(q_fit), "r_m_ohm": float(rm),
                    "l_m_h": float(lm), "c_m_f": float(cm), "c_0_f": float(c0),
                    "g_0_s": float(fitted_g0),
                    "bvd_fit_validation": "local fit passed; waiting for Q/fp cross-check"}
        except (ValueError, FloatingPointError, np.linalg.LinAlgError):
            return missing

    def _compare(
        self, methods: dict[str, pd.DataFrame], parameters: dict[str, pd.DataFrame]
    ) -> pd.DataFrame:
        rows = []
        base = methods["baseline_g_db"]
        for name, candidates in methods.items():
            if name == "ml_kmeans_annotations":
                continue
            match_count = 0
            if not base.empty and not candidates.empty:
                remaining = candidates["frequency_hz"].to_numpy(float).tolist()
                for f0 in base["frequency_hz"].to_numpy(float):
                    tolerance = max(f0 * self.merge_relative_tolerance, 1.0)
                    if remaining:
                        distances = np.abs(np.asarray(remaining) - f0)
                        nearest = int(np.argmin(distances))
                        if distances[nearest] <= tolerance:
                            match_count += 1
                            remaining.pop(nearest)
            rows.append({
                "method": name,
                "candidate_count": len(candidates),
                "baseline_candidates_matched": match_count,
                "baseline_candidate_count": len(base),
                "baseline_match_fraction": match_count / len(base) if len(base) else np.nan,
                "bvd_fit_success_count": int(parameters[name]["bvd_fit_success"].sum()) if name in parameters and not parameters[name].empty else 0,
                "bvd_fit_attempt_count": int(parameters[name]["bvd_fit_success"].notna().sum()) if name in parameters and not parameters[name].empty else 0,
                "median_bvd_fit_nrmse": float(parameters[name]["bvd_fit_nrmse"].median()) if name in parameters and not parameters[name].empty else np.nan,
                "interpretation": "agreement only; not accuracy",
            })
        return pd.DataFrame(rows)

    @staticmethod
    def _candidate_columns() -> list[str]:
        return ["frequency_hz", "sample_frequency_hz", "sample_index", "support_count",
                "supporting_signals", "score", "normalized_prominence", "sample_value", "g_sample_s", "method"]

    @classmethod
    def _empty_candidates(cls) -> pd.DataFrame:
        return pd.DataFrame(columns=cls._candidate_columns())

    @staticmethod
    def _scale(values: np.ndarray) -> np.ndarray:
        values = np.asarray(values, dtype=float)
        low, high = np.nanpercentile(values, [1, 99])
        if not np.isfinite(low + high) or high <= low:
            return np.zeros_like(values)
        return np.clip((values - low) / (high - low), 0.0, 1.0)

    @classmethod
    def _complex(cls, frame: pd.DataFrame, real: str, imag: str, magnitude: str, phase: str) -> np.ndarray:
        if real in frame and imag in frame:
            re = pd.to_numeric(frame[real], errors="coerce").to_numpy(float)
            im = pd.to_numeric(frame[imag], errors="coerce").to_numpy(float)
            values = re + 1j * im
            valid = cls._finite_complex(values)
        else:
            valid = np.zeros(len(frame), dtype=bool)
            values = np.full(len(frame), np.nan + 1j * np.nan, dtype=complex)
        if magnitude in frame and phase in frame:
            mag = pd.to_numeric(frame[magnitude], errors="coerce").to_numpy(float)
            angle = pd.to_numeric(frame[phase], errors="coerce").to_numpy(float)
            polar_valid = np.isfinite(mag) & np.isfinite(angle) & (mag >= 0)
            fill = ~valid & polar_valid
            values[fill] = mag[fill] * np.exp(1j * angle[fill])
        return values

    @staticmethod
    def _finite_complex(values: np.ndarray) -> np.ndarray:
        return np.isfinite(values.real) & np.isfinite(values.imag)
