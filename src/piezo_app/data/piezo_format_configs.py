"""Format mappings for ``piezo_data_translator.PiezoDataTranslator``.

Add a new entry to FORMATS to support another instrument export. Keep the
canonical output names and configure source header strings, delimiter, decimal
mark, phase units and header-identification tokens.
"""

FORMATS = {
    "hp_txt_magnitud_fase": {
        "description": "Tab separated text, decimal comma, impedance magnitude and phase in degrees",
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
        "description": "MFIA CSV with impedance/admittance components in SI units",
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
    "piezo_csv_estandarizado": {
        "description": "Canonical piezo CSV with complex impedance and admittance in SI units",
        "delimiter": ",",
        "decimal": ".",
        "comment_prefix": "#",
        "header_contains": ["frequency_hz", "z_real_ohm", "y_real_s"],
        "phase_units": {},
        "columns": {
            "frequency_hz": "frequency_hz",
            "z_real_ohm": "z_real_ohm",
            "z_imag_ohm": "z_imag_ohm",
            "z_magnitude_ohm": "z_magnitude_ohm",
            "z_phase_rad": "z_phase_rad",
            "y_real_s": "y_real_s",
            "y_imag_s": "y_imag_s",
            "y_magnitude_s": "y_magnitude_s",
            "y_phase_rad": "y_phase_rad",
        },
    },
}
