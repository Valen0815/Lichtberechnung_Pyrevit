# Lichtberechnung (pyRevit)

pyRevit-Pushbutton für die punktweise photometrische Beleuchtungsberechnung von
MEP-Räumen nach DIN EN 12464-1:2021 und ASR A3.4:2023 (EULUMDAT/IES, Heatmap,
Berechnungsbericht).

- `Lichtberechnung.pushbutton/script.py` – Einstiegspunkt (pyRevit)
- `Lichtberechnung.pushbutton/core/` – Revit-unabhängige Berechnungs-Engine
- `Lichtberechnung.pushbutton/revit_adapter/` – Auslesen von Räumen/Leuchten aus Revit
- `Lichtberechnung.pushbutton/ui/` + `xaml.xaml` – WPF-Oberfläche
- `Lichtberechnung.pushbutton/tests/` – Unit- und Golden-Master-Tests

Tests (ohne Revit):

```bash
cd Lichtberechnung.pushbutton && python tests/run_tests.py
```
