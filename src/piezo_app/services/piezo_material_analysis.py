"""Conditional IEEE-style material parameters and geometry-model features.

The extractor intentionally distinguishes measured observables, computed
estimates, and unavailable properties. It requires explicit geometry and mode
assignments for standard equations; it never silently infers electrode layout
or a physical mode from a peak list.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from scipy.constants import epsilon_0
from scipy.special import j0, j1

from .advanced_resonance_analysis import AdvancedResonanceAnalyzer, AdvancedResonanceResult


@dataclass
class PiezoMaterialResult:
    """Spectrum analysis plus conditional material and classifier features."""

    spectrum: AdvancedResonanceResult
    ieee_parameters: pd.DataFrame
    dielectric_parameters: pd.DataFrame
    classification_features: pd.DataFrame
    warnings: list[str]


class PiezoMaterialAnalyzer:
    """Extract mode/material features from one standardized complex sweep.

    Parameters are reported in long form with a method, unit, assumptions, and
    status. Geometry and modal frequencies are user-supplied evidence, not
    guessed by this class. ``MODEL_FEATURE_COLUMNS`` is the explicit predictor
    list; the returned feature row also carries target and metadata columns
    for reporting, which callers must exclude when fitting a model.
    """

    MODEL_FEATURE_COLUMNS = [
        "spectral_peak_count", "first_fs_hz", "second_to_first_fs_ratio",
        "third_to_first_fs_ratio", "median_q_3db", "median_keff_effective",
        "median_normalized_bandwidth", "median_normalized_conductance_prominence",
        "median_bvd_fit_nrmse", "accepted_bvd_fit_fraction",
        "dsp_peak_count", "smoothed_dsp_peak_count", "wavelet_peak_count",
        "baseline_to_dsp_agreement", "median_fp_to_fs_ratio",
        "median_frequency_spacing_ratio",
    ]

    DISK_SP = np.array([0.00, .05, .10, .15, .20, .25, .30, .35, .40, .45, .50, .55, .60, .65])
    DISK_H1 = np.array([1.84118, 1.87898, 1.91539, 1.95051, 1.98441, 2.01717,
                        2.04885, 2.07951, 2.10920, 2.13797, 2.16587, 2.19294,
                        2.21922, 2.24434])
    DISK_OVERTONE_RATIO = np.array([2.89566, 2.84258, 2.79360, 2.74826, 2.70617,
                                    2.66699, 2.63043, 2.59625, 2.56423, 2.53416,
                                    2.50589, 2.47926, 2.45414, 2.43040])

    def __init__(self, spectrum_analyzer: AdvancedResonanceAnalyzer | None = None) -> None:
        self.spectrum_analyzer = spectrum_analyzer or AdvancedResonanceAnalyzer()

    def analyze_dataframe(
        self,
        dataframe: Any,
        *,
        sample_id: str,
        geometry_label: str,
        geometry: dict[str, Any] | None = None,
        mode_assignments: dict[str, dict[str, float]] | None = None,
        dielectric_test_hz: float = 1000.0,
        dielectric_tolerance_hz: float = 200.0,
    ) -> PiezoMaterialResult:
        """Run spectrum methods, conditional IEEE calculations and features.

        ``geometry`` may include ``density_kg_m3`` and a ``dimensions_m`` map.
        ``mode_assignments`` keys are ``disk_radial``, ``bar_length_31``, and
        ``plate_thickness``; each accepts the required named frequencies and
        geometry fields described in the method docstrings below.
        """
        if not isinstance(sample_id, str) or not sample_id.strip():
            raise ValueError("sample_id must be a nonempty string")
        if not isinstance(geometry_label, str) or not geometry_label.strip():
            raise ValueError("geometry_label must be a nonempty string")
        geometry = dict(geometry or {})
        assignments = dict(mode_assignments or {})
        spectrum = self.spectrum_analyzer.analyze_dataframe(dataframe)
        warnings: list[str] = [
            "Una etiqueta geométrica por archivo no constituye suficientes muestras independientes para validar un clasificador.",
            "Las frecuencias fs/fp y las constantes IEEE requieren asignación modal y orientación/electrodos confirmados.",
            "La magnitud de d no contiene el signo; el signo se determina con una prueba estática y convención de ejes.",
        ]
        rows: list[dict[str, Any]] = []

        density = self._positive(geometry.get("density_kg_m3"))
        dimensions = geometry.get("dimensions_m", {})
        if "disk_radial" in assignments:
            rows.extend(self.disk_radial_ieee(assignments["disk_radial"], density))
        if "bar_length_31" in assignments:
            rows.extend(self.bar_length_ieee(assignments["bar_length_31"], density))
        if "plate_thickness" in assignments:
            rows.extend(self.plate_thickness_ieee(assignments["plate_thickness"], density))

        dielectric = self._dielectric_at_test_frequency(
            dataframe, geometry, spectrum, dielectric_test_hz, dielectric_tolerance_hz
        )
        dielectric_rows = dielectric["parameters"]
        if dielectric["status"] != "measured frequency available":
            warnings.append(dielectric["status"])

        features = self._classification_row(
            spectrum, sample_id, geometry_label, geometry
        )
        return PiezoMaterialResult(
            spectrum=spectrum,
            ieee_parameters=pd.DataFrame(rows, columns=self._parameter_columns()),
            dielectric_parameters=pd.DataFrame(dielectric_rows, columns=self._parameter_columns()),
            classification_features=features,
            warnings=warnings,
        )

    @classmethod
    def disk_radial_ieee(
        cls, assignment: dict[str, float], density_kg_m3: float | None
    ) -> list[dict[str, Any]]:
        """IEEE 176 disk radial estimates (Table 12, Eqs. 152–155, 159).

        Required: ``fs_fundamental_hz``, ``fs_first_overtone_hz``,
        ``fp_fundamental_hz``, ``radius_m``. Requires measured density. The two
        resonance frequencies must be the fundamental and first radial
        overtone; other peaks give a meaningless planar Poisson estimate.
        """
        required = ["fs_fundamental_hz", "fs_first_overtone_hz", "fp_fundamental_hz", "radius_m"]
        if any(cls._positive(assignment.get(k)) is None for k in required) or density_kg_m3 is None:
            return [cls._row("disk_radial_ieee", np.nan, "", "IEEE 176 Table 12/Eqs. 153–155",
                             "Need positive fs, first-overtone fs, fp, radius and density.", "not calculated")]
        fs = float(assignment["fs_fundamental_hz"])
        fs2 = float(assignment["fs_first_overtone_hz"])
        fp = float(assignment["fp_fundamental_hz"])
        radius = float(assignment["radius_m"])
        thickness = cls._positive(assignment.get("thickness_m"))
        ratio = fs2 / fs
        tab_lo, tab_hi = cls.DISK_OVERTONE_RATIO[-1], cls.DISK_OVERTONE_RATIO[0]
        valid_ratio = tab_lo <= ratio <= tab_hi
        if not valid_ratio:
            return [cls._row("disk_radial_frequency_ratio", ratio, "dimensionless",
                             "IEEE 176 Table 12", "Frequency ratio outside tabulated sp range; verify overtone assignment.", "out of range")]
        sp = float(np.interp(ratio, cls.DISK_OVERTONE_RATIO[::-1], cls.DISK_SP[::-1]))
        h1 = float(np.interp(sp, cls.DISK_SP, cls.DISK_H1))
        omega_a = 2.0 * np.pi * fs * radius
        s11e = h1**2 / (density_kg_m3 * omega_a**2 * (1.0 - sp**2))
        up = omega_a / h1
        c11p = density_kg_m3 * up**2
        x1 = h1 * fp / fs
        den = j1(x1)
        quotient = x1 * j0(x1) / den - 1.0 if abs(den) > 1e-12 else np.nan
        kp2 = (quotient + sp - 1.0) / (quotient - 2.0) if np.isfinite(quotient) and abs(quotient - 2.0) > 1e-12 else np.nan
        kp = float(np.sqrt(kp2)) if np.isfinite(kp2) and 0.0 <= kp2 <= 1.0 else np.nan
        k31 = float(kp * np.sqrt((1.0 - sp) / 2.0)) if np.isfinite(kp) else np.nan
        aspect_ok = thickness is None or thickness < 40.0 * radius
        status = "conditional estimate; confirm disk polarization and radial mode family" if aspect_ok else "thin-disk/overtone aspect-ratio condition not met"
        out = [
            cls._row("sigma_p_planar_poisson", sp, "dimensionless", "IEEE 176 Table 12; fs(2)/fs ratio", "requires correct fundamental/first radial-overtone pair", status),
            cls._row("h1_radial_frequency_constant", h1, "dimensionless", "IEEE 176 Eq. 152/Table 12", "interpolated from the planar Poisson estimate", status),
            cls._row("s11E_radial", s11e, "m²/N", "IEEE 176 Eq. 153", "requires density, disk radius and radial fundamental", status),
            cls._row("s12E_radial", -sp * s11e, "m²/N", "sigma_p = -s12E/s11E", "derived from planar Poisson ratio and s11E", status),
            cls._row("c11p_radial", c11p, "Pa", "c11p = ρ up²; IEEE 176 Eqs. 110, 153", "requires the same radial-mode assumptions", status),
            cls._row("radial_wave_speed_up", up, "m/s", "IEEE 176 Eqs. 110, 152", "requires the radial fundamental and radius", status),
            cls._row("kp_planar", kp, "dimensionless", "IEEE 176 Eqs. 154–155", "requires fundamental fs/fp pair and valid Bessel quotient", status if np.isfinite(kp) else "invalid radicand or Bessel singularity; verify mode pair"),
            cls._row("k31_from_kp", k31, "dimensionless", "IEEE 176 Eq. 159", "derived from kp and sigma_p under radial-mode assumptions", status),
            cls._row("radial_frequency_constant_Np", fs * 2.0 * radius, "Hz·m", "Np = fs × disk diameter", "geometric frequency constant; not a constitutive constant", "estimate"),
        ]
        return out

    @classmethod
    def bar_length_ieee(
        cls, assignment: dict[str, float], density_kg_m3: float | None
    ) -> list[dict[str, Any]]:
        """IEEE 176 bar length-extensional transverse-field estimates.

        Required: fs, fp, bar length, smallest field path t, width and electrode
        area. Eq. 143 assumes a slender bar and field along the smallest side.
        Eq. 144 gives k31. Optional accepted BVD ``c_m_f`` plus geometry allows
        Eq. 145 to estimate ε33T and |d31| only when the caller explicitly
        confirms ``bvd_fit_accepted=True``; sign is unavailable electrically.
        """
        required = ["fs_hz", "fp_hz", "length_m", "width_m", "thickness_m", "electrode_area_m2"]
        if any(cls._positive(assignment.get(k)) is None for k in required) or density_kg_m3 is None:
            return [cls._row("bar_length_31", np.nan, "", "IEEE 176 Eqs. 143–145",
                             "Need fs, fp, length, width, field-path thickness, electrode area and density.", "not calculated")]
        fs, fp = float(assignment["fs_hz"]), float(assignment["fp_hz"])
        length, width, thick = (float(assignment[k]) for k in ("length_m", "width_m", "thickness_m"))
        if fp <= fs:
            return [cls._row("bar_length_31", np.nan, "", "IEEE 176 Eq. 144", "Require fp > fs; check pairing.", "invalid frequencies")]
        compliance = 1.0 / (4.0 * density_kg_m3 * length**2 * fs**2)
        a = (np.pi / 2.0) * (fp / fs) * np.tan((np.pi / 2.0) * (fp - fs) / fs)
        k2 = a / (1.0 + a) if np.isfinite(a) and a > 0 else np.nan
        k31 = float(np.sqrt(k2)) if np.isfinite(k2) and 0 <= k2 <= 1 else np.nan
        aspect_ok = (width / length <= 0.1) and (width / thick > 2.0)
        geom_status = "conditional: bar aspect ratios satisfy IEEE guidance" if aspect_ok else "geometry outside IEEE slender-bar guidance; approximate only"
        rows = [
            cls._row("s11E_length_extensional", compliance, "m²/N", "IEEE 176 Eq. 143", "requires an isolated length-extensional mode and transverse field", geom_status),
            cls._row("k31_length_extensional", k31, "dimensionless", "IEEE 176 Eq. 144", "requires resonance/antiresonance of the same length mode", geom_status if np.isfinite(k31) else "invalid radicand; check resonance/antiresonance pairing"),
            cls._row("length_frequency_constant_N1", fs * length, "Hz·m", "N1 = fs × bar length", "geometric frequency constant", "estimate"),
        ]
        cm = cls._positive(assignment.get("c_m_f"))
        bvd_accepted = assignment.get("bvd_fit_accepted") is True
        if cm is not None and bvd_accepted and np.isfinite(k31) and k31 > 0:
            gmot = cm * thick / float(assignment["electrode_area_m2"])
            eps_t = gmot * np.pi**2 / (8.0 * k31**2)
            d31_abs = k31 * np.sqrt(compliance * eps_t)
            rows.extend([
                cls._row("motional_capacitance_constant_G", gmot, "F/m", "IEEE 176 Eq. 6.4.3 definition; Eq. 145", "requires accepted isolated-mode BVD Cm and correct electrodes", "fit-based estimate"),
                cls._row("epsilon33T_from_motional_G", eps_t, "F/m", "IEEE 176 Eq. 145", "fit-based; requires accepted BVD and valid length mode", "fit-based estimate"),
                cls._row("epsilon33T_relative_from_motional_G", eps_t / epsilon_0, "dimensionless", "Eq. 145 / epsilon0", "fit-based; not 1-kHz dielectric measurement", "fit-based estimate"),
                cls._row("abs_d31_from_k_s_epsilon", d31_abs, "C/N (=m/V)", "IEEE 176 constitutive relation; Eq. 145", "magnitude only; sign needs static test", "fit-based estimate"),
            ])
        else:
            rows.append(cls._row("abs_d31_from_k_s_epsilon", np.nan, "C/N", "IEEE 176 Eqs. 143–145", "Requires c_m_f plus bvd_fit_accepted=True for an accepted isolated mode and confirmed electrode geometry.", "not calculated"))
        return rows

    @classmethod
    def plate_thickness_ieee(
        cls, assignment: dict[str, float], density_kg_m3: float | None
    ) -> list[dict[str, Any]]:
        """IEEE 176 pure thickness-mode estimates (Eqs. 160–164).

        Requires an identified thickness-extensional/shear mode, fs, fp,
        active thickness, smallest transverse dimension, and density.
        """
        required = ["fs_hz", "fp_hz", "thickness_m", "smallest_transverse_m"]
        if any(cls._positive(assignment.get(k)) is None for k in required) or density_kg_m3 is None:
            return [cls._row("thickness_mode", np.nan, "", "IEEE 176 Eqs. 160–164",
                             "Need assigned fs/fp, active thickness, smallest transverse size and density.", "not calculated")]
        fs, fp = float(assignment["fs_hz"]), float(assignment["fp_hz"])
        thick = float(assignment["thickness_m"])
        if fp <= fs:
            return [cls._row("k_t_thickness", np.nan, "", "IEEE 176 Eq. 163", "Require fp > fs; verify pair.", "invalid frequencies")]
        k2 = (np.pi / 2.0) * (fs / fp) * np.tan((np.pi / 2.0) * (fp - fs) / fp)
        kt = float(np.sqrt(k2)) if 0.0 <= k2 <= 1.0 else np.nan
        c_e = (4.0 * density_kg_m3 * thick**2 * fp**2 / (1.0 - k2)) if 0 <= k2 < 1 else np.nan
        s_e = 1.0 / c_e if np.isfinite(c_e) and c_e > 0 else np.nan
        aspect_ok = thick <= 0.1 * float(assignment["smallest_transverse_m"])
        status = "conditional pure-thickness-mode estimate" if aspect_ok else "IEEE plate aspect ratio not met; contour-mode coupling likely"
        rows = [
            cls._row("k_t_thickness", kt, "dimensionless", "IEEE 176 Eq. 163", "requires the same thickness-mode fs/fp pair", status),
            cls._row("cE_thickness", c_e, "Pa", "IEEE 176 Eq. 161", "requires density and active thickness", status),
            cls._row("sE_thickness", s_e, "m²/N", "inverse of Eq. 161", "mechanical compliance in the assigned thickness direction", status),
            cls._row("thickness_frequency_constant_Nt", fs * thick, "Hz·m", "Nt = fs × active thickness", "geometric frequency constant", "estimate"),
        ]
        eps_s = cls._positive(assignment.get("epsilonS_f_per_m"))
        if eps_s is not None and np.isfinite(kt) and np.isfinite(c_e) and kt < 1:
            e = kt * np.sqrt(eps_s * c_e / (1.0 - k2))
            rows.extend([
                cls._row("e_thickness_magnitude", e, "C/m²", "IEEE 176 Eq. 160", "requires independently measured εS; sign unavailable", "conditional estimate"),
                cls._row("d_thickness_magnitude", e * s_e, "C/N (=m/V)", "constitutive relation d=e·sE", "sign unavailable from impedance", "conditional estimate"),
            ])
        else:
            rows.append(cls._row("e_thickness_magnitude", np.nan, "C/m²", "IEEE 176 Eq. 160", "Requires independent εS and an accepted pure thickness mode.", "not calculated"))
        return rows

    @classmethod
    def _dielectric_at_test_frequency(
        cls, dataframe: pd.DataFrame, geometry: dict[str, Any], spectrum: AdvancedResonanceResult,
        target_hz: float, tolerance_hz: float,
    ) -> dict[str, Any]:
        """Use actual measured points at low frequency; never extrapolate resonance data."""
        empty = [
            cls._row("epsilon_r_T", np.nan, "dimensionless", "C = ε0 εr A/d", "requires measured capacitance near 1 kHz and electrode geometry", "not available"),
            cls._row("tan_delta_low_field", np.nan, "dimensionless", "G/|B|", "requires measurement well below first resonance, around 1 kHz, and low-field voltage", "not available"),
        ]
        if "frequency_hz" not in dataframe:
            return {"parameters": empty, "status": "Dielectric property extraction needs frequency_hz."}
        frequency = pd.to_numeric(dataframe["frequency_hz"], errors="coerce").to_numpy(float)
        if len(frequency) == 0 or frequency.min() > target_hz + tolerance_hz or frequency.max() < target_hz - tolerance_hz:
            return {"parameters": empty, "status": f"No measurements near {target_hz:g} Hz; dielectric εr/tanδ standard test is not extrapolated."}
        y = AdvancedResonanceAnalyzer._complex(dataframe, "y_real_s", "y_imag_s", "y_magnitude_s", "y_phase_rad")
        good = np.isfinite(frequency) & np.isfinite(y.real) & np.isfinite(y.imag) & (np.abs(frequency - target_hz) <= tolerance_hz)
        if not good.any():
            return {"parameters": empty, "status": "No valid complex admittance samples in dielectric test band."}
        i = int(np.flatnonzero(good)[np.argmin(np.abs(frequency[good] - target_hz))])
        g, b, f = float(y.real[i]), float(y.imag[i]), float(frequency[i])
        geom = geometry.get("electrode_geometry", {})
        area, path = cls._positive(geom.get("area_m2")), cls._positive(geom.get("field_path_m"))
        tan_delta = abs(g / b) if b != 0 else np.nan
        rows = [cls._row("tan_delta_at_test_frequency", tan_delta, "dimensionless", "tanδ = G/|B|", "single-frequency estimate; test field amplitude not recorded", "measured-point estimate")]
        if area is not None and path is not None and b > 0:
            capacitance = b / (2.0 * np.pi * f)
            eps_abs = capacitance * path / area
            rows.extend([
                cls._row("C_at_test_frequency", capacitance, "F", "C = B/ω", "derived from measured susceptance", "measured-point estimate"),
                cls._row("epsilon_r_T", eps_abs / epsilon_0, "dimensionless", "εr = C·d/(ε0·A)", "requires correct electrode area and field path", "measured-point estimate"),
            ])
        else:
            rows.append(cls._row("epsilon_r_T", np.nan, "dimensionless", "C = ε0 εr A/d", "provide electrode_geometry.area_m2 and field_path_m", "not available"))
        return {"parameters": rows, "status": "measured frequency available"}

    @classmethod
    def _classification_row(
        cls, spectrum: AdvancedResonanceResult, sample_id: str, geometry_label: str,
        geometry: dict[str, Any],
    ) -> pd.DataFrame:
        """One feature row per specimen; sweep rows are never training rows."""
        modes = spectrum.parameters.get("baseline_g_db", pd.DataFrame()).copy()
        modes = modes.sort_values("f_s_max_conductance_hz") if not modes.empty else modes
        fs = modes.get("f_s_max_conductance_hz", pd.Series(dtype=float)).to_numpy(float)
        q = modes.get("q_3db_estimate", pd.Series(dtype=float)).to_numpy(float)
        k = modes.get("keff_effective_estimate", pd.Series(dtype=float)).to_numpy(float)
        bw = modes.get("bandwidth_3db_hz", pd.Series(dtype=float)).to_numpy(float)
        baseline_candidates = spectrum.methods.get("baseline_g_db", pd.DataFrame())
        prominence = baseline_candidates.get("normalized_prominence", pd.Series(dtype=float)).to_numpy(float)
        fit_error = modes.get("bvd_fit_nrmse", pd.Series(dtype=float)).to_numpy(float)
        accepted = modes.get("bvd_fit_success", pd.Series(dtype=bool)).to_numpy(bool)
        def median_finite(values: np.ndarray) -> float:
            values = values[np.isfinite(values)]
            return float(np.median(values)) if values.size else np.nan
        result = {
            "sample_id": sample_id, "geometry_label": geometry_label,
            "spectral_peak_count": len(modes),
            "first_fs_hz": float(fs[0]) if fs.size else np.nan,
            "second_to_first_fs_ratio": float(fs[1] / fs[0]) if fs.size > 1 and fs[0] else np.nan,
            "third_to_first_fs_ratio": float(fs[2] / fs[0]) if fs.size > 2 and fs[0] else np.nan,
            "median_q_3db": median_finite(q), "median_keff_effective": median_finite(k),
            "median_normalized_bandwidth": median_finite(bw / fs) if len(bw) == len(fs) else np.nan,
            "median_normalized_conductance_prominence": median_finite(prominence),
            "median_bvd_fit_nrmse": median_finite(fit_error),
            "accepted_bvd_fit_fraction": float(np.mean(accepted)) if accepted.size else np.nan,
            "dsp_peak_count": len(spectrum.methods.get("multichannel_dsp", ())),
            "smoothed_dsp_peak_count": len(spectrum.methods.get("smoothed_dsp", ())),
            "wavelet_peak_count": len(spectrum.methods.get("wavelet_g", ())),
            "baseline_to_dsp_agreement": cls._detector_agreement(spectrum),
            "median_fp_to_fs_ratio": median_finite(
                modes["f_p_max_resistance_hz"].to_numpy(float) / fs
            ) if len(fs) and "f_p_max_resistance_hz" in modes else np.nan,
            "median_frequency_spacing_ratio": median_finite(np.diff(fs) / fs[:-1]) if len(fs) > 1 else np.nan,
        }
        dims = geometry.get("dimensions_m", {})
        result["metadata_density_kg_m3"] = cls._positive(geometry.get("density_kg_m3"))
        for key, value in dims.items():
            result[f"metadata_dimension_{key}_m"] = cls._positive(value)
        return pd.DataFrame([result])

    @staticmethod
    def _detector_agreement(spectrum: AdvancedResonanceResult) -> float:
        """Fraction of baseline candidates supported by multichannel DSP.

        This is a repeatability descriptor, not accuracy: the sample has no
        independent labels identifying which spectral peaks are true modes.
        """
        base = spectrum.methods.get("baseline_g_db", pd.DataFrame())
        dsp = spectrum.methods.get("multichannel_dsp", pd.DataFrame())
        if base.empty or dsp.empty or "frequency_hz" not in base or "frequency_hz" not in dsp:
            return np.nan
        bf = base["frequency_hz"].to_numpy(float)
        df = dsp["frequency_hz"].to_numpy(float)
        df = df[np.isfinite(df)]
        if not len(df):
            return np.nan
        used: set[int] = set()
        matches = 0
        for f0 in bf:
            if not np.isfinite(f0):
                continue
            distances = np.abs(df - f0) / max(abs(f0), np.finfo(float).tiny)
            for idx in np.argsort(distances):
                if idx not in used:
                    if distances[idx] <= 0.004:
                        used.add(int(idx))
                        matches += 1
                    break
        return matches / len(bf) if len(bf) else np.nan

    @staticmethod
    def _positive(value: Any) -> float | None:
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if np.isfinite(number) and number > 0 else None

    @staticmethod
    def _row(name: str, value: float, unit: str, method: str, assumptions: str, status: str) -> dict[str, Any]:
        return {"parameter": name, "value": value, "unit": unit, "method": method,
                "assumptions": assumptions, "status": status}

    @staticmethod
    def _parameter_columns() -> list[str]:
        return ["parameter", "value", "unit", "method", "assumptions", "status"]
