# -*- coding: utf-8 -*-
"""
HTML and CSS report templates for single-room and multi-room calculations.
Extracted from core/report.py to improve readability and maintainability.
Preserves exact layout, styling, and DIN EN 12464-1 / ASR documentation standards.
"""

NORM_AREAS_TABLE_TEMPLATE = u"""
    <div class="section-title">Normative Bewertungsbereiche ({norm_std} 5.3.3 bis 5.3.6, {ref}: {name})</div>
    <table>
        <thead>
            <tr>
                <th>Bewertungsbereich</th>
                <th>Normbezug</th>
                <th style="text-align:center;">Ebene / Höhe</th>
                <th style="text-align:right;">Punkte</th>
                <th style="text-align:right;">Soll Em</th>
                <th style="text-align:right;">Ist Em</th>
                <th style="text-align:right;">Ist Emin</th>
                <th style="text-align:right;">Ist Emax</th>
                <th style="text-align:center;">Soll U0</th>
                <th style="text-align:center;">Ist U0</th>
                <th style="text-align:center;">Status</th>
            </tr>
        </thead>
        <tbody>
            {rows}
        </tbody>
    </table>
        """


SINGLE_ROOM_HTML_TEMPLATE = u"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<title>Lichttechnischer Berechnungsbericht - {room_name}</title>
<style>
    body {{
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
        background-color: #f4f6f9;
        color: #2c3e50;
        margin: 0;
        padding: 30px;
    }}
    .container {{
        max-width: 900px;
        margin: 0 auto;
        background: #ffffff;
        padding: 35px 40px;
        border-radius: 10px;
        box-shadow: 0 4px 20px rgba(0,0,0,0.08);
    }}
    .header {{
        border-bottom: 2px solid #eaedf1;
        padding-bottom: 18px;
        margin-bottom: 24px;
        display: flex;
        justify-content: space-between;
        align-items: flex-start;
    }}
    .title-group h1 {{
        margin: 0 0 6px 0;
        font-size: 24px;
        color: #1a252f;
    }}
    .meta-container {{
        margin-top: 6px;
        font-size: 13px;
        color: #475569;
        line-height: 1.5;
    }}
    .meta-row {{
        display: flex;
        flex-wrap: wrap;
        gap: 16px;
        align-items: center;
    }}
    .meta-address {{
        margin-top: 4px;
        font-size: 12px;
        color: #64748b;
    }}
    .meta-item {{
        display: inline-flex;
        align-items: center;
    }}
    .meta-lbl {{
        color: #64748b;
        font-weight: 500;
        margin-right: 4px;
    }}
    .meta-val {{
        color: #0f172a;
    }}
    .badge {{
        padding: 8px 16px;
        border-radius: 6px;
        font-weight: 700;
        font-size: 14px;
        text-transform: uppercase;
        letter-spacing: 0.5px;
        white-space: nowrap;
    }}
    .badge.met {{
        background-color: #e8f8f0;
        color: #27ae60;
        border: 1px solid #2ecc71;
    }}
    .badge.not-met {{
        background-color: #fdeeed;
        color: #c0392b;
        border: 1px solid #e74c3c;
    }}
    .section-title {{
        font-size: 16px;
        font-weight: 700;
        margin: 26px 0 12px 0;
        color: #34495e;
        border-left: 4px solid #3498db;
        padding-left: 10px;
    }}
    .grid-2 {{
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 16px;
    }}
    .card {{
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 8px;
        padding: 14px 16px;
    }}
    .metric-row {{
        display: flex;
        justify-content: space-between;
        padding: 5px 0;
        font-size: 13px;
        border-bottom: 1px dashed #e2e8f0;
    }}
    .metric-row:last-child {{
        border-bottom: none;
    }}
    .metric-label {{
        color: #64748b;
    }}
    .metric-value {{
        font-weight: 600;
        color: #0f172a;
    }}
    .metric-value.highlight {{
        font-size: 18px;
        color: #2563eb;
    }}
    table {{
        width: 100%;
        border-collapse: collapse;
        font-size: 12px;
        margin-top: 10px;
    }}
    th {{
        background: #f1f5f9;
        text-align: left;
        padding: 9px 10px;
        color: #475569;
        font-weight: 600;
        border-bottom: 2px solid #cbd5e1;
    }}
    td {{
        padding: 8px 10px;
        border-bottom: 1px solid #e2e8f0;
    }}
    .heatmap-box {{
        margin-top: 10px;
        text-align: center;
    }}
    .disclaimer-box {{
        margin-top: 25px;
        background: #fffbeb;
        border: 1px solid #fef3c7;
        border-radius: 8px;
        padding: 16px;
        font-size: 12px;
        color: #92400e;
        line-height: 1.5;
    }}
    .disclaimer-box h4 {{
        margin: 0 0 6px 0;
        font-size: 13px;
    }}
    .disclaimer-list {{
        margin: 0;
        padding-left: 20px;
    }}
    @page {{
        size: A4 portrait;
        margin: 12mm 15mm 15mm 15mm;
    }}
    @media print {{
        html, body {{
            background-color: #ffffff !important;
            padding: 0 !important;
            margin: 0 !important;
            color: #0f172a !important;
            -webkit-print-color-adjust: exact !important;
            print-color-adjust: exact !important;
        }}
        .container {{
            max-width: 100% !important;
            width: 100% !important;
            margin: 0 !important;
            padding: 0 !important;
            box-shadow: none !important;
            border-radius: 0 !important;
        }}
        .header {{
            margin-bottom: 16px !important;
            padding-bottom: 10px !important;
        }}
        .card, table, .disclaimer-box, .heatmap-box {{
            page-break-inside: avoid !important;
            break-inside: avoid !important;
        }}
        tr {{
            page-break-inside: avoid !important;
            break-inside: avoid !important;
        }}
        .section-title {{
            page-break-after: avoid !important;
            break-after: avoid !important;
            margin-top: 18px !important;
        }}
        .heatmap-box svg {{
            max-width: 100% !important;
            max-height: 420px !important;
            height: auto !important;
        }}
        .badge {{
            -webkit-print-color-adjust: exact !important;
            print-color-adjust: exact !important;
        }}
    }}
</style>
</head>
<body>
<div class="container">
    <div class="header">
        <div class="title-group">
            <h1>Photometrischer Beleuchtungsnachweis</h1>
            {meta_html}
        </div>
        <div class="badge {status_class}">
            {status_label}
        </div>
    </div>

    {warning_banner_html}

    <div class="grid-2">
        <div class="card">
            <div class="metric-row"><span class="metric-label">Raumname:</span><span class="metric-value">{room_name}</span></div>
            <div class="metric-row"><span class="metric-label">Raumnummer:</span><span class="metric-value">{room_number}</span></div>
            <div class="metric-row"><span class="metric-label">Raumtyp:</span><span class="metric-value">{room_type}</span></div>
            <div class="metric-row"><span class="metric-label">Grundfläche:</span><span class="metric-value">{room_area:.2f} m²</span></div>
            <div class="metric-row"><span class="metric-label">Deckenhöhe:</span><span class="metric-value">{room_height:.2f} m{ceiling_note}</span></div>
        </div>

        <div class="card">
            <div class="metric-row"><span class="metric-label">Ziel-Beleuchtungsstärke:</span><span class="metric-value highlight">{target_lux:.0f} lx</span></div>
            <div class="metric-row"><span class="metric-label">Quelle des Sollwerts:</span><span class="metric-value">{target_source}</span></div>
            <div class="metric-row"><span class="metric-label">Berechnungsebene (h):</span><span class="metric-value">{calc_height:.2f} m</span></div>
            <div class="metric-row"><span class="metric-label">Rasterweite:</span><span class="metric-value">{grid_spacing:.2f} m</span></div>
            <div class="metric-row"><span class="metric-label">Wartungsfaktor (MF):</span><span class="metric-value">{mf_display}</span></div>
        </div>
    </div>

    <div class="section-title">Berechnungsergebnisse (Nutzebene {calc_height:.2f} m)</div>
    <div class="grid-2">
        <div class="card">
            <div class="metric-row"><span class="metric-label">Mittlere Beleuchtungsstärke (Em):</span><span class="metric-value highlight" style="color:{status_color};">{em:.1f} lx</span></div>
            <div class="metric-row"><span class="metric-label">Direktanteil (Em,dir):</span><span class="metric-value">{em_direct:.1f} lx</span></div>
            <div class="metric-row"><span class="metric-label">Indirektanteil (Em,ind / Reflexion):</span><span class="metric-value">{em_indirect:.1f} lx</span></div>
            <div class="metric-row"><span class="metric-label">Minimale Beleuchtungsstärke (Emin):</span><span class="metric-value">{emin:.1f} lx</span></div>
            <div class="metric-row"><span class="metric-label">Maximale Beleuchtungsstärke (Emax):</span><span class="metric-value">{emax:.1f} lx</span></div>
            <div class="metric-row"><span class="metric-label">Gleichmäßigkeit (U0 = Emin / Em):</span><span class="metric-value"><strong>{u0:.3f}</strong> <span style="font-size:12px; color:{u0_status_color}; font-weight:normal;">({u0_status_text})</span></span></div>
        </div>

        <div class="card">
            <div class="metric-row"><span class="metric-label">Anzahl Berechnungspunkte:</span><span class="metric-value">{points_count}</span></div>
            <div class="metric-row"><span class="metric-label">Punkte unter Sollwert:</span><span class="metric-value">{points_below}</span></div>
            <div class="metric-row"><span class="metric-label">Anteil unter Sollwert:</span><span class="metric-value">{percent_below:.1f}%</span></div>
            <div class="metric-row"><span class="metric-label">Reflexionsgrade (Decke/Wand/Boden):</span><span class="metric-value">{rho_c:.0f}% / {rho_w:.0f}% / {rho_f:.0f}%</span></div>
            <div class="metric-row"><span class="metric-label">Anzahl Leuchten im Raum:</span><span class="metric-value">{lums_count}</span></div>
        </div>
    </div>

    {norm_areas_table_html}

    <div class="section-title">Grafische Auswertung: Falschfarben mit Isolinien</div>
    <div class="heatmap-box">
        {svg_content}
    </div>

    <div class="section-title">Wertegrafik: Beleuchtungsstärke an den Rechenpunkten</div>
    <div class="heatmap-box">
        {svg_values_content}
    </div>

    <div class="section-title">Erkannte Leuchten ({lums_count} Stück)</div>
    <table>
        <thead>
            <tr>
                <th>ID</th>
                <th>Familie</th>
                <th>Typ</th>
                <th>Montagehöhe h</th>
                <th>Raumkoordinaten (X, Y, Z)</th>
                <th>Drehung</th>
                <th>Lichtstrom</th>
                <th>Photometrie-Datei</th>
            </tr>
        </thead>
        <tbody>
            {luminaires_table}
        </tbody>
    </table>

    <div class="disclaimer-box">
        <h4>Deklaration der Berechnungsgrundlagen &amp; Modellannahmen ({norm_std})</h4>
        <ul class="disclaimer-list">
            <li><strong>Angewandte Regelung:</strong> {norm_std} (Tabellen 9–61 als Planungseingabe).</li>
            <li><strong>Berechnet:</strong> Punktweiser Direktbeleuchtungsanteil nach dem photometrischen Entfernungs- und Cosinus-Gesetz (Inverse-Square-Law <em>E = [I(C, &gamma;) &middot; cos &theta; / r&sup2;] &middot; MF</em>) auf horizontalem Berechnungsraster (Nutzebene {calc_height:.2f} m).</li>
            <li><strong>Raumreflexionen (Interreflexion):</strong> Diffuser Indirektanteil ({em_indirect:.1f} lx) berechnet nach dem Radiosity-Verfahren / Flux-Transfer für Decke ({rho_c:.0f}%), Wände ({rho_w:.0f}%) und Boden ({rho_f:.0f}%).</li>
            <li><strong>Wartungsfaktor ({norm_std} 6.3 Gl. 3):</strong> <em>E<sub>m</sub> = f<sub>m</sub> &middot; E<sub>i</sub></em> mit {mf_eq} ({mf_assumptions}). Der Wartungsfaktor wirkt physikalisch genau einmal als linearer Faktor an der Lichtquelle.</li>
            <li><strong>Berechnungsraster (Abschnitt 5.4):</strong> d = {grid_d:.2f} m, maximale Schrittweite p = 0.2 &middot; 5<sup>log10(d)</sup> (max. {grid_p:.2f} m), Randband w = {grid_w:.2f} m ({wall_method}), Rundung: {grid_rounding}.</li>
            <li><strong>Gleichmäßigkeit U0:</strong> Richtwert U0 &ge; {target_u0:.2f} nach {norm_std} ({u0_status_text}).</li>
            <li><strong>Nicht im 2D/3D-Punktmodell bewertete Normkriterien:</strong> Psychologische Blendung (UGR-Blendungsindex), Farbwiedergabe (Ra / CRI), Farbtemperatur (CCT) sowie zylindrische Beleuchtungsstärke sind gesondert aus den Leuchtendatenblättern bzw. der Detailplanung nachzuweisen.</li>
            <li><strong>Modellannahmen:</strong> Leuchten werden als punktförmige Lichtquellen bezogen auf ihren photometrischen Schwerpunkt modelliert, im Nahfeld (Abstand kleiner als die leuchtende Länge) als Teilquellen über die leuchtende Fläche verteilt. Lichtpunkt von Anbauleuchten: Montagepunkt abzüglich Leuchtenhöhe laut LDT. Wand- und Deckenflächen nahe am Rechenpunkt werden beim Indirektanteil fein integriert. Die UGR-Bewertung erfolgt im Neuzustand (ohne Wartungsfaktor) und berücksichtigt die leuchtenden Seitenflächen nach LDT. Verschattungen durch Mobiliar, Einbauten oder Personen sind unberücksichtigt.</li>
        </ul>
    </div>
</div>
</body>
</html>
"""


COVER_IMAGE_HTML_TEMPLATE = u"""
        <div class="cover-image-container">
            <img class="cover-image" src="{b64}" alt="3D Modellansicht" />
            <div class="cover-image-caption">Revit-Modellperspektive: {view_label}</div>
        </div>
        """


COVER_BLUEPRINT_SVG_TEMPLATE = u"""
        <div class="cover-blueprint-container">
            <svg viewBox="0 0 700 240" class="cover-blueprint-svg">
                <defs>
                    <linearGradient id="gridGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                        <stop offset="0%" stop-color="#0F172A"/>
                        <stop offset="100%" stop-color="#1E293B"/>
                    </linearGradient>
                </defs>
                <rect width="700" height="240" rx="8" fill="url(#gridGrad)"/>
                <path d="M50 200 L250 80 L650 80 L450 200 Z" fill="none" stroke="#00B4D8" stroke-width="2" stroke-dasharray="6,4"/>
                <path d="M150 160 L280 90 L550 90 L420 160 Z" fill="#00B4D8" fill-opacity="0.15" stroke="#38BDF8" stroke-width="2"/>
                <circle cx="280" cy="125" r="5" fill="#F1C40F"/>
                <circle cx="420" cy="125" r="5" fill="#F1C40F"/>
                <text x="350" y="50" fill="#94A3B8" font-size="14" font-weight="bold" text-anchor="middle" font-family="sans-serif">DIN EN 12464-1 BELEUCHTUNGSPLANUNG &amp; MODELLBERECHNUNG</text>
                <text x="350" y="225" fill="#64748B" font-size="11" text-anchor="middle" font-family="sans-serif">Digitales Gebäudemodell — Photometrische Raum- und Rasterberechnung</text>
            </svg>
            <div class="cover-image-caption">Modellansicht: {view_label}</div>
        </div>
        """


COVER_PAGE_HTML_TEMPLATE = u"""
    <div class="report-page cover-page">
        <div class="cover-header">
            <div class="cover-org-title">IPROPLAN® Planungsgesellschaft mbH</div>
            <div class="cover-norm-badge">DIN EN 12464-1 KONFORMITÄTSNACHWEIS</div>
        </div>

        <div class="cover-title-group">
            <h1 class="cover-main-title">Lichttechnische Gesamtberechnung</h1>
            <div class="cover-subtitle">Photometrischer Nachweis der Beleuchtungsstärken und Gleichmäßigkeiten für Arbeitsstätten in Innenräumen</div>
        </div>

        {visual_html}

        <div class="cover-meta-grid">
            <div class="cover-meta-card">
                <div class="cover-meta-row"><span class="cover-lbl">Projekt:</span><strong class="cover-val">{project_name}</strong></div>
                {p_num_row}
                {building_row}
                {client_row}
            </div>
            <div class="cover-meta-card">
                {author_row}
                <div class="cover-meta-row"><span class="cover-lbl">Berechnungsdatum:</span><span class="cover-val">{date_str}</span></div>
                <div class="cover-meta-row"><span class="cover-lbl">Berechnungsnorm:</span><span class="cover-val">DIN EN 12464-1:2021-11</span></div>
                <div class="cover-meta-row"><span class="cover-lbl">Prüfumfang:</span><span class="cover-val">{total_rooms} Räume ({total_area:.1f} m² Netto-Grundfläche)</span></div>
            </div>
        </div>

        <div class="cover-status-banner {status_class}">
            <div class="cover-status-title">Gesamtergebnis: {status_label}</div>
            <div class="cover-status-sub">Geprüft nach den normativen Wartungswerten der Beleuchtungsstärke (Em) und Gleichmäßigkeit (U0).</div>
        </div>
        <!-- No footer on cover page (Seite 1 hat keine Seitenzahl) -->
    </div>
    """


TOC_PAGE_HTML_TEMPLATE = u"""
    <div class="report-page">
        <div class="page-header">
            <div class="page-header-left">
                <span class="page-doc-badge">DIN EN 12464-1 Dokumentation</span>
                <div class="page-doc-title">Inhaltsverzeichnis &amp; Ergebnisübersicht</div>
            </div>
            <div class="badge {overall_status_class}">{overall_status_label}</div>
        </div>

        <div class="toc-container">
            <div class="toc-section-title">Dokumentenverzeichnis</div>
            
            <div class="toc-item">
                <span class="toc-num">1.</span>
                <span class="toc-title">Deckblatt &amp; Projektinformationen</span>
                <span class="toc-dots"></span>
                <span class="toc-page">Seite 1</span>
            </div>
            
            <div class="toc-item">
                <span class="toc-num">2.</span>
                <span class="toc-title">Inhaltsverzeichnis &amp; Gesamt-Ergebnisübersicht</span>
                <span class="toc-dots"></span>
                <span class="toc-page">Seite 2</span>
            </div>

            <div class="toc-item">
                <span class="toc-num">3.</span>
                <span class="toc-title">Multi-Room Gesamtübersicht (Soll-Ist-Vergleich aller Räume)</span>
                <span class="toc-dots"></span>
                <span class="toc-page">Seite 3</span>
            </div>

            <div class="toc-item">
                <span class="toc-num">4.</span>
                <span class="toc-title">Raumweise Beleuchtungsnachweise (DIN EN 12464-1)</span>
                <span class="toc-dots"></span>
                <span class="toc-page">ab Seite {rooms_start_page}</span>
            </div>
            <div class="toc-room-list">
                {toc_rooms}
            </div>

            <div class="toc-item" style="margin-top: 10px;">
                <span class="toc-num">5.</span>
                <span class="toc-title">Anhang: Leuchten-Datenblätter</span>
                <span class="toc-dots"></span>
                <span class="toc-page">{ds_page_str}</span>
            </div>
            <div class="toc-datasheet-list">
                {toc_datasheets}
            </div>
        </div>

        <!-- Executive Summary Cards -->
        <div class="section-title" style="margin-top: 16px;">Zusammenfassung der Gesamtergebnisse</div>
        <div class="grid-4">
            <div class="kpi-card">
                <div class="kpi-label">Geprüfte MEP-Räume</div>
                <div class="kpi-value">{total_rooms}</div>
                <div class="kpi-sub">{met_rooms} erfüllt ({pct_met:.0f}%)</div>
            </div>
            <div class="kpi-card">
                <div class="kpi-label">Gesamtfläche</div>
                <div class="kpi-value">{total_area:.1f} m²</div>
                <div class="kpi-sub">Mittlere Em: {avg_em:.1f} lx</div>
            </div>
            <div class="kpi-card">
                <div class="kpi-label">Installierte Leuchten</div>
                <div class="kpi-value">{total_lums} Stk.</div>
                <div class="kpi-sub">{total_types_count} Leuchtentypen</div>
            </div>
            <div class="kpi-card">
                <div class="kpi-label">Gesamtlichtstrom</div>
                <div class="kpi-value">{total_flux_k:.1f} klm</div>
                <div class="kpi-sub">{flux_density:.1f} lm/m² Grundfläche</div>
            </div>
        </div>

        <div class="disclaimer-box" style="margin-top: 14px;">
            <h4>Normative Beurteilungsgrundlage &amp; Konformitätserklärung</h4>
            <p style="margin: 0; font-size: 11px; line-height: 1.5; color: #475569;">
                Diese Dokumentation wurde auf Grundlage des digitalen BIM-Modells erstellt. 
                Die Berechnung der direkten und diffus reflektierten Beleuchtungsstärken erfolgte nach DIN EN 12464-1:2021-11 und CIE 52 (Split-Flux)
                unter Berücksichtigung des photometrischen Entfernungsgesetzes und der EULUMDAT-Lichtstärkeverteilungen (LDT).
            </p>
        </div>

        <div class="page-footer">
            <span>Photometrische Gesamt-Dokumentation | {project_name}</span>
            <span>Seite 2 von {TOTAL_PAGES}</span>
        </div>
    </div>
    """


OVERVIEW_PAGE_HTML_TEMPLATE = u"""
        <div class="report-page">
            <div class="page-header">
                <div class="page-header-left">
                    <span class="page-doc-badge">DIN EN 12464-1 Raumübersicht</span>
                    <div class="page-doc-title">{title}</div>
                </div>
                <div class="badge {overall_status_class}">{overall_status_label}</div>
            </div>

            <div class="section-title">Ergebnisse aller berechneten Räume ({start_i} bis {end_i} von {total_r})</div>
            <table class="overview-table">
                <thead>
                    <tr>
                        <th style="width:55px;">Nr.</th>
                        <th>Raumname</th>
                        <th>Raumart (DIN EN 12464)</th>
                        <th style="width:75px; text-align:right;">Fläche</th>
                        <th style="width:55px; text-align:center;">Leucht.</th>
                        <th style="width:65px; text-align:right;">Soll</th>
                        <th style="width:70px; text-align:right;">Em (Ist)</th>
                        <th style="width:65px; text-align:right;">Emin</th>
                        <th style="width:65px; text-align:right;">Emax</th>
                        <th style="width:55px; text-align:center;">U0</th>
                        <th style="width:105px; text-align:center;">Status</th>
                    </tr>
                </thead>
                <tbody>
                    {rows}
                </tbody>
            </table>

            <div class="page-footer">
                <span>Photometrische Gesamt-Dokumentation — Raumübersicht | {project_name}</span>
                <span>Seite {curr_p} von {TOTAL_PAGES}</span>
            </div>
        </div>
        """


ROOM_DETAIL_PAGE_HTML_TEMPLATE = u"""
        <div class="report-page">
            <div class="page-header">
                <div class="page-header-left">
                    <span class="page-doc-badge">DIN EN 12464-1 Raum-Nachweis</span>
                    <div class="page-doc-title">Raum {room_num}: {room_name}</div>
                </div>
                <div class="badge {status_class}">{status_label}</div>
            </div>
            {warn_banner}

            <div class="grid-2" style="margin-bottom: 8px;">
                <div class="card compact-card">
                    <div class="metric-row"><span class="metric-label">Raumname:</span><span class="metric-value">{room_name}</span></div>
                    <div class="metric-row"><span class="metric-label">Raumnummer:</span><span class="metric-value">{room_num}</span></div>
                    <div class="metric-row"><span class="metric-label">Raumart / Norm:</span><span class="metric-value">{room_type}</span></div>
                    <div class="metric-row"><span class="metric-label">Netto-Grundfläche:</span><span class="metric-value">{room_area:.2f} m²</span></div>
                    <div class="metric-row"><span class="metric-label">Deckenhöhe:</span><span class="metric-value">{room_h:.2f} m{ceiling_note}</span></div>
                </div>
                <div class="card compact-card">
                    <div class="metric-row"><span class="metric-label">Soll-Beleuchtungsstärke:</span><span class="metric-value highlight">{target_lux:.0f} lx</span></div>
                    <div class="metric-row"><span class="metric-label">Sollwert-Quelle:</span><span class="metric-value">{target_source}</span></div>
                    <div class="metric-row"><span class="metric-label">Berechnungsebene:</span><span class="metric-value">{calc_h:.2f} m (Rand: {wall_z:.2f} m)</span></div>
                    <div class="metric-row"><span class="metric-label">Rasterweite / MF:</span><span class="metric-value">{grid_s:.2f} m | MF {mf:.2f}</span></div>
                    <div class="metric-row"><span class="metric-label">Reflexionsgrade (D/W/B):</span><span class="metric-value">{rho_c:.0f}% / {rho_w:.0f}% / {rho_f:.0f}%</span></div>
                </div>
            </div>

            <div class="section-title">Berechnungsergebnisse (Nutzebene {calc_h:.2f} m)</div>
            <div class="grid-4" style="margin-bottom: 8px;">
                <div class="kpi-card">
                    <div class="kpi-label">Mittlere Beleuchtungsstärke</div>
                    <div class="kpi-value" style="color:{status_col};">{em:.1f} lx</div>
                    <div class="kpi-sub">Soll: {target_lux:.0f} lx</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-label">Gleichmäßigkeit (U0)</div>
                    <div class="kpi-value" style="color:{u0_col};">{u0:.3f}</div>
                    <div class="kpi-sub">{u0_sub}</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-label">Emin / Emax</div>
                    <div class="kpi-value" style="font-size:16px;">{emin:.1f} / {emax:.1f}</div>
                    <div class="kpi-sub">Min- / Max-Lux</div>
                </div>
                <div class="kpi-card">
                    <div class="kpi-label">Direkt / Indirekt</div>
                    <div class="kpi-value" style="font-size:16px;">{em_dir:.0f} / {em_ind:.0f}</div>
                    <div class="kpi-sub">Direkt / Reflexion [lx]</div>
                </div>
            </div>

            <div class="section-title">Falschfarben mit Isolinien (Nutzebene)</div>
            <div class="heatmap-box" style="margin-bottom: 8px;">
                {svg_content}
            </div>

            <div class="section-title">Erfasste Leuchten ({lums_count} Stück)</div>
            <table class="compact-table" style="margin-bottom: 8px;">
                <thead>
                    <tr>
                        <th style="width:30px;">ID</th>
                        <th>Familie</th>
                        <th>Typ</th>
                        <th style="width:65px;">Höhe h</th>
                        <th style="width:95px;">Pos (X, Y)</th>
                        <th style="width:45px;">Dreh.</th>
                        <th style="width:65px;">Lichtstrom</th>
                        <th>Photometrie</th>
                    </tr>
                </thead>
                <tbody>
                    {lum_rows}
                </tbody>
            </table>

            <div class="disclaimer-box" style="font-size:9.5px; padding:6px 10px; margin-top:2px;">
                <strong>Berechnungsgrundlage (DIN EN 12464-1):</strong> Direktanteil nach Abstandsgesetz; Raumreflexionen nach LiTG / CIE 52 Split-Flux-Verfahren; Wartungsfaktor MF = {mf:.2f}. Blendung (UGR), Farbwiedergabe (Ra/CRI) und CCT sind gesondert aus Datenblättern nachzuweisen.
            </div>

            <div class="page-footer">
                <span>Photometrischer Beleuchtungsnachweis — {room_name} (Nr. {room_num}) | {project_name}</span>
                <span>Seite {page_num} von {TOTAL_PAGES}</span>
            </div>
        </div>
        """


ROOM_VALUES_PAGE_HTML_TEMPLATE = u"""
        <div class="report-page">
            <div class="page-header">
                <div class="page-header-left">
                    <span class="page-doc-badge">Wertegrafik</span>
                    <div class="page-doc-title">Raum {room_num}: {room_name}</div>
                </div>
                <div class="badge {status_class}">{status_label}</div>
            </div>

            <div class="section-title">Beleuchtungsstärke an den Rechenpunkten (Nutzebene {calc_h:.2f} m)</div>
            <div class="heatmap-box plan-large" style="margin-bottom: 8px;">
                {svg_values}
            </div>

            <div class="disclaimer-box" style="font-size:9.5px; padding:6px 10px; margin-top:2px;">
                Werte in lx, Wartungswert (MF = {mf:.2f}). Blau umrandet: Emin, rot umrandet: Emax. Die Farbtönung entspricht den Stufen der Falschfarbendarstellung; gestrichelt: Leuchten.
            </div>

            <div class="page-footer">
                <span>Photometrischer Beleuchtungsnachweis — {room_name} (Nr. {room_num}) | {project_name}</span>
                <span>Seite {page_num} von {TOTAL_PAGES}</span>
            </div>
        </div>
        """


IMAGE_DATASHEET_PAGE_HTML_TEMPLATE = u"""
        <div class="report-page">
            <div class="page-header">
                <div class="page-header-left">
                    <span class="page-doc-badge">Anhang: Leuchten-Datenblatt</span>
                    <div class="page-doc-title">{title}</div>
                </div>
            </div>
            <div class="datasheet-img-box">
                <img src="{b64}" alt="Datenblatt" class="datasheet-full-img" />
            </div>
            <div class="page-footer">
                <span>Anhang: Leuchten-Datenblatt — {title} | {project_name}</span>
                <span>Seite {p_num} von {TOTAL_PAGES}</span>
            </div>
        </div>
        """


MULTI_ROOM_HTML_TEMPLATE = u"""<!DOCTYPE html>
<html lang="de">
<head>
<meta charset="utf-8">
<title>Gesamtdokumentation Beleuchtungsberechnung - {project_name}</title>
<style>
    @page {{
        size: A4 portrait;
        margin: 0;
    }}
    * {{
        box-sizing: border-box;
    }}
    html, body {{
        margin: 0;
        padding: 0;
        background-color: #f1f5f9;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
        color: #0f172a;
        -webkit-print-color-adjust: exact !important;
        print-color-adjust: exact !important;
    }}
    .report-page {{
        width: 210mm;
        height: 296.5mm;
        box-sizing: border-box;
        page-break-after: always;
        break-after: page;
        position: relative;
        padding: 13mm 14mm 16mm 14mm;
        overflow: hidden;
        background: #ffffff;
        margin: 0 auto 10mm auto;
        box-shadow: 0 4px 12px rgba(0,0,0,0.08);
    }}
    @media print {{
        body {{
            background: none !important;
        }}
        .report-page {{
            margin: 0 !important;
            box-shadow: none !important;
        }}
    }}
    /* Header & Footer */
    .page-header {{
        display: flex;
        justify-content: space-between;
        align-items: center;
        border-bottom: 2px solid #0f172a;
        padding-bottom: 8px;
        margin-bottom: 10px;
    }}
    .page-doc-badge {{
        font-size: 10px;
        font-weight: 700;
        text-transform: uppercase;
        color: #64748b;
        letter-spacing: 0.5px;
    }}
    .page-doc-title {{
        font-size: 16px;
        font-weight: 800;
        color: #0f172a;
    }}
    .page-footer {{
        position: absolute;
        bottom: 6mm;
        left: 14mm;
        right: 14mm;
        display: flex;
        justify-content: space-between;
        font-size: 9px;
        color: #64748b;
        border-top: 1px solid #cbd5e1;
        padding-top: 4px;
    }}
    /* Cover Page */
    .cover-page {{
        display: flex;
        flex-direction: column;
        justify-content: space-between;
    }}
    .cover-header {{
        display: flex;
        justify-content: space-between;
        align-items: center;
        border-bottom: 3px solid #0f172a;
        padding-bottom: 10px;
    }}
    .cover-org-title {{
        font-size: 18px;
        font-weight: 900;
        color: #0f172a;
        letter-spacing: 0.5px;
    }}
    .cover-norm-badge {{
        background: #f1f5f9;
        border: 1px solid #cbd5e1;
        padding: 4px 10px;
        border-radius: 4px;
        font-size: 11px;
        font-weight: 700;
        color: #334155;
    }}
    .cover-title-group {{
        margin-top: 16px;
        margin-bottom: 12px;
    }}
    .cover-main-title {{
        font-size: 26px;
        font-weight: 900;
        color: #0f172a;
        margin: 0 0 6px 0;
        line-height: 1.2;
    }}
    .cover-subtitle {{
        font-size: 13px;
        color: #475569;
        line-height: 1.4;
    }}
    .cover-image-container, .cover-blueprint-container {{
        width: 100%;
        height: 125mm;
        background: #0f172a;
        border-radius: 8px;
        overflow: hidden;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        box-shadow: 0 4px 10px rgba(0,0,0,0.15);
        position: relative;
    }}
    .cover-image {{
        max-width: 100%;
        max-height: 115mm;
        object-fit: contain;
    }}
    .cover-blueprint-svg {{
        width: 100%;
        height: 100%;
    }}
    .cover-image-caption {{
        position: absolute;
        bottom: 0;
        left: 0;
        right: 0;
        background: rgba(15, 23, 42, 0.85);
        color: #cbd5e1;
        font-size: 10px;
        padding: 4px 10px;
        text-align: right;
    }}
    .cover-meta-grid {{
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 12px;
        margin-top: 12px;
    }}
    .cover-meta-card {{
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 6px;
        padding: 10px 14px;
        font-size: 11px;
    }}
    .cover-meta-row {{
        display: flex;
        justify-content: space-between;
        margin-bottom: 5px;
        line-height: 1.4;
    }}
    .cover-meta-row:last-child {{
        margin-bottom: 0;
    }}
    .cover-lbl {{
        color: #64748b;
        font-weight: 500;
    }}
    .cover-val {{
        color: #0f172a;
        font-weight: 600;
        text-align: right;
    }}
    .cover-status-banner {{
        border-radius: 6px;
        padding: 10px 14px;
        margin-top: 10px;
    }}
    .cover-status-banner.met {{
        background: #ecfdf5;
        border: 1px solid #a7f3d0;
        color: #065f46;
    }}
    .cover-status-banner.not-met {{
        background: #fef2f2;
        border: 1px solid #fecaca;
        color: #991b1b;
    }}
    .cover-status-title {{
        font-size: 13px;
        font-weight: 800;
        text-transform: uppercase;
        margin-bottom: 2px;
    }}
    .cover-status-sub {{
        font-size: 10px;
        opacity: 0.9;
    }}
    /* TOC Styles */
    .toc-container {{
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 6px;
        padding: 12px 16px;
        font-size: 12px;
    }}
    .toc-section-title {{
        font-size: 13px;
        font-weight: 700;
        color: #0f172a;
        border-bottom: 1px solid #cbd5e1;
        padding-bottom: 6px;
        margin-bottom: 8px;
    }}
    .toc-item {{
        display: flex;
        align-items: baseline;
        margin-bottom: 6px;
        font-size: 12px;
    }}
    .toc-num {{
        font-weight: 700;
        width: 22px;
        color: #0f172a;
    }}
    .toc-title {{
        font-weight: 600;
        color: #1e293b;
    }}
    .toc-subitem {{
        padding-left: 20px;
        margin-bottom: 4px;
        font-size: 11px;
    }}
    .toc-subitem .toc-title {{
        font-weight: normal;
        color: #334155;
    }}
    .toc-bullet {{
        margin-right: 6px;
        color: #64748b;
    }}
    .toc-dots {{
        flex: 1;
        border-bottom: 1px dotted #94a3b8;
        margin: 0 8px;
        height: 1px;
    }}
    .toc-page {{
        font-weight: 700;
        color: #0f172a;
    }}
    .toc-empty {{
        font-style: italic;
        color: #94a3b8;
    }}
    /* Tables & Grids */
    .grid-2 {{
        display: grid;
        grid-template-columns: 1fr 1fr;
        gap: 10px;
    }}
    .grid-4 {{
        display: grid;
        grid-template-columns: repeat(4, 1fr);
        gap: 8px;
    }}
    .card {{
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 6px;
        padding: 8px 12px;
    }}
    .compact-card {{
        padding: 6px 10px;
    }}
    .metric-row {{
        display: flex;
        justify-content: space-between;
        font-size: 11px;
        margin-bottom: 3px;
    }}
    .metric-row:last-child {{
        margin-bottom: 0;
    }}
    .metric-label {{
        color: #64748b;
    }}
    .metric-value {{
        font-weight: 600;
        color: #0f172a;
    }}
    .metric-value.highlight {{
        font-weight: 700;
        color: #0f172a;
    }}
    .kpi-card {{
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 6px;
        padding: 8px 10px;
        text-align: center;
    }}
    .kpi-label {{
        font-size: 9.5px;
        color: #64748b;
        font-weight: 600;
        margin-bottom: 2px;
    }}
    .kpi-value {{
        font-size: 18px;
        font-weight: 800;
        color: #0f172a;
        line-height: 1.2;
    }}
    .kpi-sub {{
        font-size: 9px;
        color: #64748b;
        margin-top: 2px;
    }}
    .section-title {{
        font-size: 11px;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.5px;
        color: #475569;
        margin: 6px 0 4px 0;
    }}
    .badge {{
        display: inline-block;
        padding: 3px 8px;
        border-radius: 4px;
        font-size: 10px;
        font-weight: 700;
    }}
    .badge.met {{
        background: #ecfdf5;
        color: #065f46;
        border: 1px solid #a7f3d0;
    }}
    .badge.not-met {{
        background: #fef2f2;
        color: #991b1b;
        border: 1px solid #fecaca;
    }}
    table {{
        width: 100%;
        border-collapse: collapse;
        font-size: 10.5px;
    }}
    th, td {{
        padding: 5px 8px;
        border-bottom: 1px solid #e2e8f0;
    }}
    th {{
        background: #f8fafc;
        color: #475569;
        font-weight: 600;
        text-align: left;
    }}
    .overview-table th {{
        padding: 6px 6px;
        font-size: 10px;
    }}
    .overview-table td {{
        padding: 5px 6px;
        font-size: 10.5px;
    }}
    .compact-table th, .compact-table td {{
        padding: 3px 6px;
        font-size: 9.5px;
    }}
    .heatmap-box {{
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 6px;
        padding: 4px;
        display: flex;
        justify-content: center;
        align-items: center;
    }}
    .heatmap-box svg {{
        max-width: 100%;
        max-height: 245px;
        height: auto;
    }}
    .heatmap-box.plan-large svg {{
        max-height: 780px;
    }}
    .disclaimer-box {{
        background: #f8fafc;
        border-left: 3px solid #3b82f6;
        padding: 6px 10px;
        font-size: 9px;
        color: #475569;
        border-radius: 0 4px 4px 0;
    }}
    .datasheet-img-box {{
        width: 100%;
        height: 250mm;
        display: flex;
        justify-content: center;
        align-items: center;
    }}
    .datasheet-full-img {{
        max-width: 100%;
        max-height: 100%;
        object-fit: contain;
    }}
</style>
</head>
<body>
{cover_page}
{toc_page}
{overview_pages}
{room_pages}
{datasheet_pages}
</body>
</html>
"""


