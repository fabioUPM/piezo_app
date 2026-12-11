"""Independent interactive plot panel for one set of measured signals."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QSplitter,
    QSizePolicy, QVBoxLayout, QWidget,
)

PLOT_FIELDS = {
    "Parte real de impedancia (Ω)": ("z_real_ohm", "Re(Z) (Ω)"),
    "Parte imaginaria de impedancia (Ω)": ("z_imag_ohm", "Im(Z) (Ω)"),
    "Módulo de impedancia (Ω)": ("z_magnitude_ohm", "|Z| (Ω)"),
    "Fase de impedancia (rad)": ("z_phase_rad", "Fase Z (rad)"),
    "Conductancia de admitancia (S)": ("y_real_s", "G_Y (S)"),
    "Susceptancia de admitancia (S)": ("y_imag_s", "B_Y (S)"),
    "Módulo de admitancia (S)": ("y_magnitude_s", "|Y| (S)"),
    "Fase de admitancia (rad)": ("y_phase_rad", "Fase Y (rad)"),
}
SELECTION_COLORS = ("#D55E00", "#009E73", "#CC79A7", "#E69F00", "#0072B2", "#8A5FBF", "#A34A28", "#3B7A57")


class PlotPanel(QWidget):
    """A graph with independent Y selections, zoom, and selected samples."""

    selection_changed = Signal()
    remove_requested = Signal(object)

    def __init__(self, dataframe=None, parent=None):
        super().__init__(parent)
        self.dataframe = None
        self.signal_combo = QComboBox()
        self.signal_combo.addItems(PLOT_FIELDS)
        self.second_signal_combo = QComboBox()
        self.second_signal_combo.addItem("— Sin segundo eje —")
        self.second_signal_combo.addItems(PLOT_FIELDS)
        self.reset_button = QPushButton("Restablecer zoom")
        self.region_zoom_button = QPushButton("Zoom por región")
        self.region_zoom_button.setCheckable(True)
        self.clear_selection_button = QPushButton("Limpiar puntos seleccionados")
        self.clear_selection_button.setEnabled(False)

        self.plot = pg.PlotWidget()
        self.plot.showGrid(x=True, y=True, alpha=0.25)
        self.plot.setLabel("bottom", "Frecuencia", units="Hz")
        self.plot.getPlotItem().setDownsampling(auto=True, mode="peak")
        self.plot.getPlotItem().setClipToView(True)
        self.legend = self.plot.addLegend()
        self._legend_names = []
        self.curve = self.plot.plot(pen=pg.mkPen("#1677c8", width=1.5))
        self.plot_item = self.plot.getPlotItem()
        self.main_view = self.plot_item.getViewBox()
        self.plot_item.showAxis("right")
        self.right_axis = self.plot_item.getAxis("right")
        self.right_axis.setVisible(False)
        self.second_view = pg.ViewBox(enableMenu=False)
        self.second_view.setBackgroundColor(None)
        self.second_view.setMouseEnabled(x=False, y=False)
        self.plot.scene().addItem(self.second_view)
        self.right_axis.linkToView(self.second_view)
        self.second_view.setXLink(self.main_view)
        self.main_view.sigResized.connect(self._update_second_view_geometry)
        self.main_view.sigXRangeChanged.connect(self._secondary_xrange_changed)
        self.second_curve = pg.PlotDataItem(pen=pg.mkPen("#d97706", width=1.5))
        self.second_view.addItem(self.second_curve)
        self.selection_marker = pg.ScatterPlotItem(size=12, symbol="o")
        self.plot.addItem(self.selection_marker)
        self.second_selection_marker = pg.ScatterPlotItem(size=12, symbol="o")
        self.second_view.addItem(self.second_selection_marker)
        self._plot_x = np.array([], dtype=float)
        self._plot_y = np.array([], dtype=float)
        self._second_plot_x = np.array([], dtype=float)
        self._second_plot_y = np.array([], dtype=float)
        self._plot_rows = np.array([], dtype=int)
        self._plot_is_sorted = True
        self._selected_rows = {}
        self._point_labels = {}
        self._next_selection_id = 1
        self._selection_lines = []
        self._selection_labels = []

        self.selection_list = QWidget()
        self.selection_list_layout = QVBoxLayout(self.selection_list)
        self.selection_list_layout.setContentsMargins(4, 4, 4, 4)
        self.selection_list_layout.setSpacing(3)
        self.selection_list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.selection_scroll = QScrollArea()
        self.selection_scroll.setWidgetResizable(True)
        self.selection_scroll.setAlignment(
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop
        )
        self.selection_scroll.setMinimumHeight(56)
        self.selection_scroll.setWidget(self.selection_list)
        selection_header = QHBoxLayout()
        selection_header.addWidget(QLabel("Puntos seleccionados"))
        selection_header.addStretch(1)
        selection_header.addWidget(self.clear_selection_button)
        self.selection_panel = QWidget()
        selection_layout = QVBoxLayout(self.selection_panel)
        selection_layout.setContentsMargins(2, 2, 2, 2)
        selection_layout.addLayout(selection_header)
        selection_layout.addWidget(self.selection_scroll)
        self.plot_splitter = QSplitter(Qt.Orientation.Vertical)
        self.plot_splitter.addWidget(self.plot)
        self.plot_splitter.addWidget(self.selection_panel)
        self.plot_splitter.setStretchFactor(0, 1)
        self.plot_splitter.setStretchFactor(1, 0)
        self.plot_splitter.setCollapsible(0, False)
        self.plot_splitter.setCollapsible(1, True)
        self.plot_splitter.setSizes([540, 150])
        self.setMinimumHeight(180)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        controls = QHBoxLayout()
        controls.addWidget(QLabel("Eje Y izquierdo:"))
        controls.addWidget(self.signal_combo, 1)
        controls.addWidget(QLabel("Eje Y derecho:"))
        controls.addWidget(self.second_signal_combo, 1)
        controls.addWidget(self.region_zoom_button)
        controls.addWidget(self.reset_button)
        self.remove_button = QPushButton("×")
        self.remove_button.setToolTip("Eliminar esta gráfica")
        self.remove_button.setFixedWidth(32)
        controls.addWidget(self.remove_button)
        layout.addLayout(controls)
        layout.addWidget(self.plot_splitter, 1)
        self.plot.scene().sigMouseClicked.connect(self._select_nearest_sample)
        self.signal_combo.currentTextChanged.connect(self.update_plot)
        self.second_signal_combo.currentTextChanged.connect(self.update_plot)
        self.region_zoom_button.toggled.connect(self._set_region_zoom_mode)
        self.reset_button.clicked.connect(self.reset_zoom)
        self.clear_selection_button.clicked.connect(self.clear_selection)
        self.remove_button.clicked.connect(lambda: self.remove_requested.emit(self))
        if dataframe is not None:
            self.set_dataframe(dataframe)

    def set_dataframe(self, dataframe):
        """Set the shared piezo measurements and clear old row selections."""
        self.dataframe = dataframe
        self.clear_selection()
        self.update_plot()

    def update_plot(self, *_args) -> None:
        if self.dataframe is None:
            return
        display_name = self.signal_combo.currentText()
        field, y_label = PLOT_FIELDS[display_name]
        second_name = self.second_signal_combo.currentText()
        if second_name == display_name:
            self.second_signal_combo.blockSignals(True)
            self.second_signal_combo.setCurrentIndex(0)
            self.second_signal_combo.blockSignals(False)
            second_name = self.second_signal_combo.currentText()

        x = self.dataframe["frequency_hz"].to_numpy(dtype=float)
        y = self.dataframe[field].to_numpy(dtype=float)
        valid = np.isfinite(x) & np.isfinite(y)
        self._plot_rows = np.flatnonzero(valid)
        self._plot_x = x[valid]
        self._plot_y = y[valid]
        self._plot_is_sorted = (
            self._plot_x.size < 2 or np.all(np.diff(self._plot_x) >= 0)
        )
        self.plot.setLabel("left", y_label)
        self.curve.setData(self._plot_x, self._plot_y)

        if second_name in PLOT_FIELDS:
            second_field, second_y_label = PLOT_FIELDS[second_name]
            second_y = self.dataframe[second_field].to_numpy(dtype=float)
            second_valid = np.isfinite(x) & np.isfinite(second_y)
            self._second_plot_x = x[second_valid]
            self._second_plot_y = second_y[second_valid]
            self.second_curve.setData(self._second_plot_x, self._second_plot_y)
            self.second_view.setVisible(True)
            self.right_axis.setVisible(True)
            self.right_axis.setLabel(second_y_label, color="#d97706")
        else:
            self._second_plot_x = np.array([], dtype=float)
            self._second_plot_y = np.array([], dtype=float)
            self.second_curve.setData([], [])
            self.second_view.setVisible(False)
            self.right_axis.setVisible(False)
        self._sync_legend(display_name, second_name)
        self._update_second_view_geometry()
        self._refresh_selection_display()
        self.selection_changed.emit()
        self.reset_zoom()

    def _sync_legend(self, primary_name: str, second_name: str) -> None:
        """Refresh labels and curve samples for the active left/right axes."""
        for old_name in self._legend_names:
            self.legend.removeItem(old_name)
        self.legend.addItem(self.curve, primary_name)
        self._legend_names = [primary_name]
        if second_name in PLOT_FIELDS:
            self.legend.addItem(self.second_curve, second_name)
            self._legend_names.append(second_name)
        self._legend_name = primary_name

    def _update_second_view_geometry(self, *_args) -> None:
        """Keep the right-axis ViewBox exactly over the main plot area."""
        if not hasattr(self, "second_view"):
            return
        self.second_view.setGeometry(self.main_view.sceneBoundingRect())
        self.second_view.linkedViewChanged(self.main_view, self.second_view.XAxis)

    def _secondary_xrange_changed(self, *_args) -> None:
        """Rescale the right Y axis to the secondary data currently in view."""
        if not hasattr(self, "_second_plot_y") or self._second_plot_y.size == 0:
            return
        x_min, x_max = self.main_view.viewRange()[0]
        visible = (self._second_plot_x >= x_min) & (self._second_plot_x <= x_max)
        values = self._second_plot_y[visible]
        if values.size == 0:
            values = self._second_plot_y
        y_min, y_max = float(np.min(values)), float(np.max(values))
        span = y_max - y_min
        pad = max(span * 0.05, max(abs(y_min), abs(y_max), 1e-12) * 0.02, 1e-12)
        self.second_view.setYRange(y_min - pad, y_max + pad, padding=0.0)

    def _select_nearest_sample(self, event) -> None:
        """Select the sample nearest the click's frequency and show its full row."""
        if self.region_zoom_button.isChecked():
            return
        if event.button() != Qt.MouseButton.LeftButton or self.dataframe is None:
            return
        if self._plot_x.size == 0:
            return

        view_box = self.plot.getPlotItem().getViewBox()
        scene_position = event.scenePos()
        if not view_box.sceneBoundingRect().contains(scene_position):
            return
        clicked_frequency = float(view_box.mapSceneToView(scene_position).x())

        # Frequency sweeps are normally sorted. Binary search makes selection
        # responsive even for large files; unsorted inputs use a safe fallback.
        if self._plot_is_sorted:
            insertion = int(np.searchsorted(self._plot_x, clicked_frequency))
            candidates = [index for index in (insertion - 1, insertion)
                          if 0 <= index < self._plot_x.size]
            plot_index = min(
                candidates,
                key=lambda index: abs(self._plot_x[index] - clicked_frequency),
            )
        else:
            plot_index = int(np.argmin(np.abs(self._plot_x - clicked_frequency)))

        row_index = int(self._plot_rows[plot_index])
        modifiers = event.modifiers()
        ctrl_pressed = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        if ctrl_pressed:
            self._selected_rows.pop(row_index, None)
            self._point_labels.pop(row_index, None)
            if not self._selected_rows:
                self._next_selection_id = 1
        elif row_index not in self._selected_rows:
            self._selected_rows[row_index] = self._next_selection_id
            self._point_labels[row_index] = f"P{self._next_selection_id}"
            self._next_selection_id += 1
        self._refresh_selection_display()
        self.selection_changed.emit()

    def clear_selection(self) -> None:
        """Remove every selected sample marker and frequency line."""
        self._selected_rows.clear()
        self._point_labels.clear()
        self._next_selection_id = 1
        self._refresh_selection_display()
        self.selection_changed.emit()

    def remove_selected_sample(self, row_index: int) -> None:
        """Remove one selected sample by its DataFrame row index."""
        self._selected_rows.pop(row_index, None)
        self._point_labels.pop(row_index, None)
        if not self._selected_rows:
            self._next_selection_id = 1
        self._refresh_selection_display()
        self.selection_changed.emit()

    def _clear_selection_cards(self) -> None:
        while self.selection_list_layout.count():
            item = self.selection_list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

    def _refresh_selection_display(self) -> None:
        """Redraw selected samples and list their complete normalized values."""
        if self.dataframe is None:
            self.selection_marker.setData([], [])
            self._clear_selection_cards()
            self.clear_selection_button.setEnabled(False)
            return

        for view_box, line in self._selection_lines:
            view_box.removeItem(line)
        self._selection_lines.clear()
        for view_box, label in self._selection_labels:
            view_box.removeItem(label)
        self._selection_labels.clear()

        display_name = self.signal_combo.currentText()
        field, _ = PLOT_FIELDS[display_name]
        second_name = self.second_signal_combo.currentText()
        second_field = PLOT_FIELDS[second_name][0] if second_name in PLOT_FIELDS else None
        marker_x: list[float] = []
        marker_y: list[float] = []
        marker_pens = []
        marker_brushes = []
        second_marker_x: list[float] = []
        second_marker_y: list[float] = []
        second_marker_pens = []
        second_marker_brushes = []
        self._clear_selection_cards()

        def value(row, key: str, unit: str) -> str:
            item = row[key]
            return "—" if not np.isfinite(item) else f"{item:.7g} {unit}".rstrip()

        for row_index, selection_id in self._selected_rows.items():
            row = self.dataframe.iloc[row_index]
            frequency = float(row["frequency_hz"])
            current_y = float(row[field])
            color = SELECTION_COLORS[(selection_id - 1) % len(SELECTION_COLORS)]
            line_views = [self.main_view]
            if self._second_plot_y.size:
                line_views.append(self.second_view)
            for view_box in line_views:
                line = pg.InfiniteLine(
                    pos=frequency,
                    angle=90,
                    movable=False,
                    pen=pg.mkPen(color, width=1.4, style=Qt.PenStyle.DashLine),
                )
                view_box.addItem(line, ignoreBounds=True)
                self._selection_lines.append((view_box, line))
            if np.isfinite(current_y):
                marker_x.append(frequency)
                marker_y.append(current_y)
                marker_pens.append(pg.mkPen(color, width=2))
                marker_brushes.append(pg.mkBrush(color))
            if self._second_plot_y.size:
                second_name = self.second_signal_combo.currentText()
                second_field, _ = PLOT_FIELDS[second_name]
                secondary_value = float(row[second_field])
                if np.isfinite(secondary_value):
                    second_marker_x.append(frequency)
                    second_marker_y.append(secondary_value)
                    second_marker_pens.append(pg.mkPen(color, width=2))
                    second_marker_brushes.append(pg.mkBrush(color))

            point_label = self._point_labels.setdefault(row_index, f"P{selection_id}")
            marker_label = pg.TextItem(
                text=point_label,
                color=color,
                anchor=(0.5, 1.0),
                fill=pg.mkBrush(255, 255, 255, 220),
                border=pg.mkPen(color, width=1),
            )
            marker_label.setZValue(20)
            if np.isfinite(current_y):
                marker_label.setPos(frequency, current_y)
                self.main_view.addItem(marker_label, ignoreBounds=True)
                self._selection_labels.append((self.main_view, marker_label))
            if second_field is not None:
                secondary_value = float(row[second_field])
                if np.isfinite(secondary_value):
                    secondary_label = pg.TextItem(
                        text=point_label,
                        color=color,
                        anchor=(0.5, 1.0),
                        fill=pg.mkBrush(255, 255, 255, 220),
                        border=pg.mkPen(color, width=1),
                    )
                    secondary_label.setZValue(20)
                    secondary_label.setPos(frequency, secondary_value)
                    self.second_view.addItem(secondary_label, ignoreBounds=True)
                    self._selection_labels.append((self.second_view, secondary_label))

            card = QWidget()
            card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(4, 3, 4, 3)
            card_layout.setSpacing(3)
            header_layout = QHBoxLayout()
            header_layout.setContentsMargins(0, 0, 0, 0)
            heading = QLineEdit(point_label)
            heading.setMaxLength(60)
            heading.setToolTip("Etiqueta editable; se incluirá en el CSV al guardar.")
            heading.setAccessibleName(f"Etiqueta de la muestra {row_index + 1}")
            heading.setFixedWidth(180)
            heading.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            heading.setStyleSheet(f"QLineEdit {{ color: {color}; font-weight: 700; }}")
            heading.editingFinished.connect(
                lambda row=row_index, editor=heading: self.rename_selected_sample(
                    row, editor.text()
                )
            )
            details = QLabel(
                f"f={frequency:.7g} Hz\n"
                f"Z: Re {value(row, 'z_real_ohm', 'Ω')} · "
                f"Im {value(row, 'z_imag_ohm', 'Ω')} · "
                f"|Z| {value(row, 'z_magnitude_ohm', 'Ω')} · "
                f"fase {value(row, 'z_phase_rad', 'rad')}\n"
                f"Y: Re {value(row, 'y_real_s', 'S')} · "
                f"Im {value(row, 'y_imag_s', 'S')} · "
                f"|Y| {value(row, 'y_magnitude_s', 'S')} · "
                f"fase {value(row, 'y_phase_rad', 'rad')}"
            )
            details.setWordWrap(True)
            details.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            details.setMargin(0)
            header_layout.addWidget(heading)
            header_layout.addWidget(QLabel(f"Muestra {row_index + 1} · f={frequency:.7g} Hz"))
            header_layout.addStretch(1)
            remove_button = QPushButton("×")
            remove_button.setToolTip(f"Eliminar {point_label}")
            remove_button.setAccessibleName(f"Eliminar punto {point_label}")
            remove_button.setFixedSize(30, 30)
            remove_button.setStyleSheet(
                f"QPushButton {{ color: {color}; font-size: 18px; font-weight: 700; }}"
            )
            remove_button.clicked.connect(
                lambda _checked=False, row=row_index: self.remove_selected_sample(row)
            )
            header_layout.addWidget(remove_button, alignment=Qt.AlignmentFlag.AlignRight)
            card_layout.addLayout(header_layout)
            card_layout.addWidget(details)
            card.setObjectName("selectionCard")
            card.setStyleSheet("#selectionCard { border-bottom: 1px solid #c8c8c8; }")
            self.selection_list_layout.addWidget(card)

        if not self._selected_rows:
            self.selection_list_layout.addWidget(
                QLabel("Haz clic cerca de una muestra para añadirla a la selección.")
            )
        self.selection_marker.setData(
            marker_x,
            marker_y,
            pen=marker_pens,
            brush=marker_brushes,
            size=12,
            symbol="o",
        )
        self.second_selection_marker.setData(
            second_marker_x,
            second_marker_y,
            pen=second_marker_pens,
            brush=second_marker_brushes,
            size=12,
            symbol="o",
        )
        self.clear_selection_button.setEnabled(bool(self._selected_rows))

    def rename_selected_sample(self, row_index: int, label: str) -> None:
        """Change one selected sample's label and redraw its graph annotations."""
        selection_id = self._selected_rows.get(row_index)
        if selection_id is None:
            return
        label = label.strip() or f"P{selection_id}"
        self._point_labels[row_index] = label
        self._refresh_selection_display()
        self.selection_changed.emit()

    def reset_zoom(self) -> None:
        """Fit both axes to the full current series, independent of overlays."""
        if self.region_zoom_button.isChecked():
            self.region_zoom_button.setChecked(False)
        if self._plot_x.size == 0 or self._plot_y.size == 0:
            self.plot.getPlotItem().autoRange()
            return

        x_min, x_max = float(np.min(self._plot_x)), float(np.max(self._plot_x))
        y_min, y_max = float(np.min(self._plot_y)), float(np.max(self._plot_y))
        x_span = x_max - x_min
        y_span = y_max - y_min
        x_pad = 0.02 * x_span if x_span > 0 else max(abs(x_min) * 0.01, 1.0)
        y_scale = max(abs(y_min), abs(y_max), 1e-12)
        y_pad = max(0.05 * y_span, 0.02 * y_scale, 1e-12)
        x_range = (max(0.0, x_min - x_pad), x_max + x_pad)
        if x_range[0] == x_range[1]:
            x_range = (x_range[0], x_range[1] + max(x_pad, 1.0))
        self.plot.getPlotItem().setRange(
            xRange=x_range,
            yRange=(y_min - y_pad, y_max + y_pad),
            padding=0.0,
        )
        self._secondary_xrange_changed()

    def _set_region_zoom_mode(self, enabled: bool) -> None:
        """Switch between pan and rectangular zoom interaction."""
        self.main_view.setMouseMode(
            pg.ViewBox.RectMode if enabled else pg.ViewBox.PanMode
        )
        self.region_zoom_button.setText(
            "Arrastra la región…" if enabled else "Zoom por región"
        )
