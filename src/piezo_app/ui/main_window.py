"""Multi-piezo window and per-piezo analysis workspaces."""

from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFileDialog, QGroupBox, QHBoxLayout, QLabel,
    QHeaderView, QMainWindow, QMessageBox, QPushButton, QSplitter, QTabWidget, QTableView,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from ..services.data_service import DataService
from ..services.phase_crossing_analysis import PhaseCrossingAnalyzer, calculate_mode_parameters
from .data_table import DataFrameTableModel
from .plot_panel import PlotPanel


class LoadWorker(QThread):
    """Load and merge the selected files without blocking the interface."""

    succeeded = Signal(object, object, object)
    failed = Signal(str)

    def __init__(self, paths: list[str], parent=None) -> None:
        super().__init__(parent)
        self.paths = paths

    def run(self) -> None:
        try:
            dataframe, metadata, report = DataService().load_many_and_merge(self.paths)
            self.succeeded.emit(dataframe, (metadata, report), self.paths)
        except Exception as exc:
            self.failed.emit(str(exc))


class PiezoWorkspace(QWidget):
    """One piezo dataset with its own graphs, selections, table, and export."""

    def __init__(self, dataframe, metadata, report, paths: list[str], parent=None) -> None:
        super().__init__(parent)
        self.dataframe = dataframe
        self.source_paths = [Path(path) for path in paths]
        self.data_service = DataService()
        self.crossing_analysis = None
        self._crossing_warnings: list[str] = []
        try:
            self.crossing_analysis = PhaseCrossingAnalyzer().analyze_dataframe(dataframe)
            self.mode_values = self.crossing_analysis.m1_m2()
            self._crossing_warnings = self.crossing_analysis.warnings
        except Exception as exc:
            self.mode_values = self._nan_mode_values()
            self._crossing_warnings = [f"No se pudo analizar los cruces de fase: {exc}"]
        self.mode_parameters = calculate_mode_parameters(dataframe, self.mode_values)
        self._syncing_x_range = False
        self._shared_selected_rows: dict[int, int] = {}
        self._shared_point_labels: dict[int, str] = {}
        self.graph_panels: list[PlotPanel] = []
        self._displayed_selection_panel = None

        self.tabs = QTabWidget()
        self.add_graph_button = QPushButton("＋ Añadir gráfica")
        graph_tools = QWidget()
        graph_actions = QHBoxLayout(graph_tools)
        graph_actions.setContentsMargins(2, 2, 2, 2)
        graph_actions.addWidget(self.add_graph_button)
        graph_actions.addStretch(1)

        self.graph_stack = QWidget()
        self.graph_stack_layout = QVBoxLayout(self.graph_stack)
        self.graph_stack_layout.setContentsMargins(2, 2, 2, 2)
        self.graph_stack_layout.setSpacing(8)
        self.graph_content_splitter = QSplitter(Qt.Orientation.Vertical)
        self.graph_content_splitter.addWidget(self.graph_stack)
        self.graph_content_splitter.setStretchFactor(0, 1)
        self.graph_content_splitter.setCollapsible(0, False)
        self.graph_content_splitter.setSizes([600, 140])
        graph_page = QWidget()
        graph_page_layout = QVBoxLayout(graph_page)
        graph_page_layout.setContentsMargins(2, 2, 2, 2)
        graph_page_layout.addWidget(graph_tools)
        graph_page_layout.addWidget(self.graph_content_splitter, 1)
        self.tabs.addTab(graph_page, "Gráficas")

        self.table_model = DataFrameTableModel()
        self.table_model.set_dataframe(dataframe)
        self.table = QTableView()
        self.table.setModel(self.table_model)
        self.table.setAlternatingRowColors(True)
        self.table.setSortingEnabled(False)
        table_page = QWidget()
        table_layout = QVBoxLayout(table_page)
        table_layout.addWidget(self.table)
        self.tabs.addTab(table_page, "Datos normalizados")

        parameters_page = QWidget()
        parameters_layout = QVBoxLayout(parameters_page)
        note = QLabel("Estimaciones por modo. Q se calcula a partir del ancho de banda de conductancia; k efectivo es una aproximación por frecuencias. NaN indica datos insuficientes.")
        note.setWordWrap(True)
        parameters_layout.addWidget(note)
        parameter_rows = [
            ("Resonancia (Hz)", "resonance_hz"), ("Antirresonancia (Hz)", "antiresonance_hz"),
            ("Separación (Hz)", "frequency_spacing_hz"), ("Relación fp/fs", "frequency_ratio_fp_fs"),
            ("Acoplamiento efectivo k²", "keff_squared_effective"), ("Acoplamiento efectivo k", "keff_effective"),
            ("Máximo de conductancia (Hz)", "conductance_peak_hz"), ("Ancho de banda 3 dB (Hz)", "bandwidth_3db_hz"),
            ("Q estimado", "q_3db_estimate"), ("Figura k²·Q", "figure_of_merit_keff2_q"),
            ("|Z| en resonancia (Ω)", "z_at_resonance_ohm"), ("|Z| en antirresonancia (Ω)", "z_at_antiresonance_ohm"),
            ("|Y| en resonancia (S)", "y_at_resonance_s"), ("|Y| en antirresonancia (S)", "y_at_antiresonance_s"),
            ("G en resonancia (S)", "conductance_at_resonance_s"), ("G en antirresonancia (S)", "conductance_at_antiresonance_s"),
            ("B en resonancia (S)", "susceptance_at_resonance_s"), ("B en antirresonancia (S)", "susceptance_at_antiresonance_s"),
            ("R en resonancia (Ω)", "resistance_at_resonance_ohm"), ("R en antirresonancia (Ω)", "resistance_at_antiresonance_ohm"),
            ("X en resonancia (Ω)", "reactance_at_resonance_ohm"), ("X en antirresonancia (Ω)", "reactance_at_antiresonance_ohm"),
            ("Relación |Z| anti/res", "impedance_ratio_antiresonance_resonance"), ("Relación G res/anti", "conductance_ratio_resonance_antiresonance"),
            ("Semialtura izquierda (Hz)", "bandwidth_left_hz"), ("Semialtura derecha (Hz)", "bandwidth_right_hz"),
            ("Máximo G (S)", "conductance_peak_s"), ("Mínimo |Z| frecuencia (Hz)", "impedance_min_frequency_hz"),
            ("Mínimo |Z| (Ω)", "impedance_min_ohm"), ("Máximo R frecuencia (Hz)", "resistance_peak_frequency_hz"),
            ("Máximo R (Ω)", "resistance_peak_ohm"), ("Máximo |Z| frecuencia (Hz)", "impedance_peak_frequency_hz"),
            ("Máximo |Z| (Ω)", "impedance_peak_ohm"), ("Máximo |Y| frecuencia (Hz)", "admittance_peak_frequency_hz"),
            ("Máximo |Y| (S)", "admittance_peak_s"), ("Desviación máximo G − fs (Hz)", "conductance_peak_offset_hz"),
            ("Desviación mínimo |Z| − fs (Hz)", "impedance_min_offset_hz"), ("Desviación máximo R − fp (Hz)", "resistance_peak_offset_hz"),
            ("Desviación máximo |Z| − fp (Hz)", "impedance_peak_offset_hz"),
            ("Fase Z en fs (rad)", "z_phase_resonance_rad"), ("Fase Z en fp (rad)", "z_phase_antiresonance_rad"),
            ("Fase Y en fs (rad)", "y_phase_resonance_rad"), ("Fase Y en fp (rad)", "y_phase_antiresonance_rad"),
            ("Frecuencia de referencia aparente (Hz)", "apparent_reference_frequency_hz"),
            ("Capacitancia paralela aparente (F)", "apparent_capacitance_f"), ("Pérdida aparente G/B", "apparent_loss_tangent"),
            ("BVD ajuste aceptado (1 sí, 0 no)", "bvd_fit_accepted"), ("BVD error normalizado", "bvd_fit_nrmse"),
            ("BVD Rm (Ω)", "bvd_rm_ohm"), ("BVD Lm (H)", "bvd_lm_h"), ("BVD Cm (F)", "bvd_cm_f"),
            ("BVD C0 (F)", "bvd_c0_f"), ("BVD Q", "bvd_q"),
        ]
        parameter_table = QTableWidget(len(parameter_rows), 3)
        parameter_table.setHorizontalHeaderLabels(["Parámetro", "M1", "M2"])
        parameter_table.verticalHeader().hide()
        parameter_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for row, (label, key) in enumerate(parameter_rows):
            parameter_table.setItem(row, 0, QTableWidgetItem(label))
            for col, mode in enumerate(("M1", "M2"), 1):
                value = self.mode_parameters[mode][key]
                parameter_table.setItem(row, col, QTableWidgetItem(f"{value:.6g}" if math.isfinite(value) else "NaN"))
        parameter_table.resizeColumnsToContents()
        header = parameter_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        parameters_layout.addWidget(parameter_table)
        self.tabs.addTab(parameters_page, "Parámetros por modo")

        self.export_button = QPushButton("Guardar este piezo como CSV…")
        self.shape_selector = QComboBox()
        self.shape_selector.addItems(["Cuadrado", "Disco", "Cilindro", "Zumbador", "Paralelepipedo"])
        self.export_dataset_button = QPushButton("Generar dataset JSON…")
        self.mode_table = self._create_mode_table()
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self._set_load_summary(metadata, report)
        left_controls = QVBoxLayout()
        left_controls.addWidget(self.export_button)
        left_controls.addSpacing(8)
        left_controls.addWidget(QLabel("Forma para dataset"))
        left_controls.addWidget(self.shape_selector)
        left_controls.addWidget(self.export_dataset_button)
        left_controls.addSpacing(10)
        left_controls.addWidget(QLabel("Estado y validación"))
        left_controls.addWidget(self.mode_table)
        left_controls.addWidget(self.status_label)
        left_controls.addStretch(1)
        left = QWidget()
        left.setLayout(left_controls)
        left.setMinimumWidth(240)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(4, 4, 4, 4)
        content_layout.addWidget(self.tabs, 1)
        splitter = QSplitter()
        splitter.addWidget(left)
        splitter.addWidget(content)
        splitter.setStretchFactor(1, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(splitter)

        self.add_graph_button.clicked.connect(self.add_graph)
        self.export_button.clicked.connect(self.export_csv)
        self.export_dataset_button.clicked.connect(self.export_dataset_json)
        self._add_graph_panel()

    @staticmethod
    def _nan_mode_values() -> dict[str, dict[str, float]]:
        return {
            "M1": {"resonance_hz": float("nan"), "antiresonance_hz": float("nan")},
            "M2": {"resonance_hz": float("nan"), "antiresonance_hz": float("nan")},
        }

    @staticmethod
    def _format_frequency(value: float) -> str:
        return f"{value:,.6f} Hz" if math.isfinite(value) else "NaN"

    def _create_mode_table(self) -> QGroupBox:
        """Create the compact M1/M2 summary shown in the status panel."""
        group = QGroupBox("Modos fundamentales por cruces")
        layout = QVBoxLayout(group)
        table = QTableWidget(2, 4, group)
        table.setHorizontalHeaderLabels([
            "Modo", "Resonancia\nida (Hz)", "Antirresonancia\nvuelta (Hz)", "Estado",
        ])
        table.setVerticalHeaderLabels(["", ""])
        table.verticalHeader().hide()
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        table.setWordWrap(True)
        table.setMinimumHeight(112)
        table.horizontalHeader().setStretchLastSection(True)
        table.setColumnWidth(0, 44)
        table.setColumnWidth(1, 118)
        table.setColumnWidth(2, 132)
        layout.setContentsMargins(5, 5, 5, 5)
        layout.addWidget(table)
        self._mode_summary_table = table
        self._refresh_mode_table()
        return group

    def _mode_pair_status(self, mode_name: str) -> str:
        if self.crossing_analysis is None:
            return "Sin análisis"
        if mode_name == "M2" and self.crossing_analysis.m2_unresolved:
            return "No resuelto: ampliar barrido"
        pairs = self.crossing_analysis.mode_pairs
        if mode_name == "M1" and not pairs.empty:
            row = pairs.iloc[0]
        elif mode_name == "M2" and len(pairs) >= 2:
            row = pairs.iloc[-1]
        else:
            return "No detectado"
        labels = {
            "accepted": "confirmada",
            "accepted_irregular": "cruce irregular",
            "ambiguous_noise": "revisar",
        }
        outward = labels.get(str(row["resonance_status"]), str(row["resonance_status"]))
        returning = labels.get(str(row["antiresonance_status"]), str(row["antiresonance_status"]))
        return f"Ida: {outward}; vuelta: {returning}"

    def _refresh_mode_table(self) -> None:
        for row, mode_name in enumerate(("M1", "M2")):
            mode = self.mode_values[mode_name]
            values = [
                mode_name,
                self._format_frequency(mode["resonance_hz"]),
                self._format_frequency(mode["antiresonance_hz"]),
                self._mode_pair_status(mode_name),
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self._mode_summary_table.setItem(row, column, item)
        self._mode_summary_table.resizeRowsToContents()

    def _set_load_summary(self, metadata, report) -> None:
        state = "Válido" if report.valid else "Revisar: hay errores"
        messages = [
            state,
            f"Ficheros unidos: {metadata['source_file_count']}",
            f"Muestras de entrada: {metadata['input_row_count']:,}",
            f"Frecuencias repetidas entre ficheros eliminadas: {metadata['duplicate_frequency_rows_removed']:,}",
            f"Muestras resultantes: {report.row_count:,}",
            f"Formatos: {', '.join(metadata['source_formats'])}",
            f"Frecuencia: {report.frequency_min_hz:g}–{report.frequency_max_hz:g} Hz"
            if report.frequency_min_hz is not None and report.frequency_max_hz is not None
            else "Frecuencia: sin rango disponible",
        ]
        if self.crossing_analysis is not None:
            messages.append(
                f"Pares de cruces aceptados: {len(self.crossing_analysis.mode_pairs)}"
            )
        messages.extend(f"Cruces: {item}" for item in self._crossing_warnings)
        messages.extend(f"Aviso: {item}" for item in report.warnings)
        messages.extend(f"Error: {item}" for item in report.errors)
        self.status_label.setText("\n".join(messages))

    def _add_graph_panel(self) -> PlotPanel:
        panel = PlotPanel(self.dataframe)
        panel._selected_rows = self._shared_selected_rows
        panel._point_labels = self._shared_point_labels
        panel._next_selection_id = max(self._shared_selected_rows.values(), default=0) + 1
        panel._refresh_selection_display()
        panel.selection_changed.connect(
            lambda source=panel: self._synchronize_selections(source)
        )
        panel.remove_requested.connect(self.remove_graph)
        panel.main_view.sigXRangeChanged.connect(
            lambda *_args, source=panel: self._synchronize_x_range(source)
        )
        self.graph_panels.append(panel)
        self.graph_stack_layout.addWidget(panel, 1)
        self._update_selection_panel_visibility()
        if len(self.graph_panels) > 1:
            current_x = self.graph_panels[0].main_view.viewRange()[0]
            panel.main_view.setXRange(*current_x, padding=0.0)
        return panel

    def add_graph(self) -> None:
        """Add a graph for this piezo only."""
        self._add_graph_panel()

    def remove_graph(self, panel: PlotPanel) -> None:
        """Remove one graph while preserving this piezo's other graphs."""
        if panel not in self.graph_panels:
            return
        self.graph_stack_layout.removeWidget(panel)
        self.graph_panels.remove(panel)
        panel.deleteLater()
        self._update_selection_panel_visibility()

    def _update_selection_panel_visibility(self) -> None:
        """Keep a single selected-sample list below this piezo's graphs."""
        desired = self.graph_panels[0].selection_panel if self.graph_panels else None
        for panel in self.graph_panels[1:]:
            panel.selection_panel.hide()
        if desired is self._displayed_selection_panel:
            return
        if self._displayed_selection_panel is not None:
            old = self._displayed_selection_panel
            owner = next((item for item in self.graph_panels if item.selection_panel is old), None)
            old.setParent(None)
            if owner is not None:
                owner.plot_splitter.addWidget(old)
                old.hide()
            else:
                old.deleteLater()
        self._displayed_selection_panel = desired
        if desired is not None:
            desired_owner = self.graph_panels[0]
            self.graph_content_splitter.addWidget(desired)
            desired.show()
            desired_owner._refresh_selection_display()
            self.graph_content_splitter.setStretchFactor(0, 1)
            self.graph_content_splitter.setStretchFactor(1, 0)
            self.graph_content_splitter.setCollapsible(1, True)
            self.graph_content_splitter.setSizes([600, 140])

    def _synchronize_selections(self, source: PlotPanel) -> None:
        """Share selected rows and custom labels among this piezo's graphs."""
        if source not in self.graph_panels:
            return
        next_id = max(self._shared_selected_rows.values(), default=0) + 1
        for panel in self.graph_panels:
            panel._selected_rows = self._shared_selected_rows
            panel._point_labels = self._shared_point_labels
            panel._next_selection_id = next_id
            if panel is not source:
                panel._refresh_selection_display()

    def _synchronize_x_range(self, source: PlotPanel) -> None:
        """Keep the frequency zoom aligned across this piezo's graphs."""
        if self._syncing_x_range or source not in self.graph_panels:
            return
        x_range = source.main_view.viewRange()[0]
        self._syncing_x_range = True
        try:
            for panel in self.graph_panels:
                if panel is not source:
                    panel.main_view.setXRange(*x_range, padding=0.0)
        finally:
            self._syncing_x_range = False

    def export_csv(self) -> None:
        """Export only this piezo and its selected sample labels."""
        default_name = self.source_paths[0].stem + "_unido.csv" if self.source_paths else "piezo_unido.csv"
        path, _ = QFileDialog.getSaveFileName(
            self, "Guardar resultado combinado", default_name, "CSV (*.csv)"
        )
        if not path:
            return
        target = Path(path)
        if target.suffix.casefold() != ".csv":
            target = target.with_suffix(".csv")
        try:
            self.data_service.export_csv(
                self.dataframe, target, selection_labels=self._shared_point_labels
            )
        except Exception as exc:
            QMessageBox.critical(self, "Error al guardar", str(exc))
            return
        self.window().statusBar().showMessage(f"CSV guardado: {target}", 6000)

    def export_dataset_json(self) -> None:
        """Export selected shape and M1/M2 pair frequencies as JSON."""
        default_name = (
            self.source_paths[0].stem + "_dataset.json"
            if self.source_paths else "piezo_dataset.json"
        )
        path, _ = QFileDialog.getSaveFileName(
            self, "Generar dataset de modos", default_name, "JSON (*.json)"
        )
        if not path:
            return
        target = Path(path)
        if target.suffix.casefold() != ".json":
            target = target.with_suffix(".json")
        try:
            self.data_service.export_mode_dataset_json(
                target,
                shape=self.shape_selector.currentText(),
                mode_values=self.mode_values,
                mode_parameters=self.mode_parameters,
                source_paths=self.source_paths,
                warnings=self._crossing_warnings,
            )
        except Exception as exc:
            QMessageBox.critical(self, "Error al generar dataset", str(exc))
            return
        self.window().statusBar().showMessage(f"Dataset JSON guardado: {target}", 6000)


class MainWindow(QMainWindow):
    """Application window that can contain several independent piezos."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Piezo Data Viewer")
        self.resize(1450, 900)
        self._workers: list[LoadWorker] = []
        self.data_service = DataService()
        self.open_button = QPushButton("＋ Añadir piezo…")
        self.open_button.setToolTip(
            "Selecciona uno o varios ficheros del mismo piezo; cada carga crea una sección independiente."
        )
        self.status_label = QLabel("Añade un piezo. Para cada uno puedes seleccionar varios ficheros de medida.")
        self.status_label.setWordWrap(True)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.tabCloseRequested.connect(self._close_piezo)

        top = QHBoxLayout()
        top.addWidget(self.open_button)
        top.addWidget(self.status_label, 1)
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.addLayout(top)
        layout.addWidget(self.tabs, 1)
        self.setCentralWidget(central)
        self.open_button.clicked.connect(self.open_piezo)

    def open_piezo(self) -> None:
        """Load another piezo section; multiple selected files are merged together."""
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Seleccionar ficheros de un piezoeléctrico",
            "",
            "Ficheros de medidas (*.csv *.txt *.tsv);;Todos (*.*)",
        )
        if not paths:
            return
        self.open_button.setEnabled(False)
        self.status_label.setText(f"Cargando sección con {len(paths)} fichero(s)…")
        worker = LoadWorker(paths, self)
        self._workers.append(worker)
        worker.succeeded.connect(self._load_succeeded)
        worker.failed.connect(self._load_failed)
        worker.finished.connect(lambda current=worker: self._worker_finished(current))
        worker.start()

    def _load_succeeded(self, dataframe, result, paths: list[str]) -> None:
        metadata, report = result
        workspace = PiezoWorkspace(dataframe, metadata, report, paths)
        base_name = Path(paths[0]).stem
        title = base_name
        existing = {self.tabs.tabText(i) for i in range(self.tabs.count())}
        suffix = 2
        while title in existing:
            title = f"{base_name} ({suffix})"
            suffix += 1
        self.tabs.addTab(workspace, title)
        self.tabs.setCurrentWidget(workspace)
        self.status_label.setText(f"Sección cargada: {title}")

    def _load_failed(self, message: str) -> None:
        self.status_label.setText("No se pudo cargar una sección de piezo.")
        QMessageBox.critical(self, "Error al cargar", message)

    def _worker_finished(self, worker: LoadWorker) -> None:
        if worker in self._workers:
            self._workers.remove(worker)
        self.open_button.setEnabled(True)

    def _close_piezo(self, index: int) -> None:
        """Close a piezo section without affecting other sections."""
        page = self.tabs.widget(index)
        self.tabs.removeTab(index)
        if page is not None:
            page.deleteLater()
