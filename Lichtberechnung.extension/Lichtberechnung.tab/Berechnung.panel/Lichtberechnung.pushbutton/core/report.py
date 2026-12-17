# -*- coding: utf-8 -*-
"""
Report and Heatmap generator for lighting calculation results.
Generates standalone SVG heatmaps and comprehensive HTML reports
incorporating DIN EN 12464-1 compliance evaluation and traceability.
"""

import os
import sys
import re
import math
import codecs
import datetime
import subprocess
import shutil
import base64
import tempfile

from .status import all_requirements_met, failed_checks, improvement_hints
from .templates import (
    NORM_AREAS_TABLE_TEMPLATE,
    SINGLE_ROOM_HTML_TEMPLATE,
    COVER_IMAGE_HTML_TEMPLATE,
    COVER_BLUEPRINT_SVG_TEMPLATE,
    COVER_PAGE_HTML_TEMPLATE,
    TOC_PAGE_HTML_TEMPLATE,
    OVERVIEW_PAGE_HTML_TEMPLATE,
    ROOM_DETAIL_PAGE_HTML_TEMPLATE,
    IMAGE_DATASHEET_PAGE_HTML_TEMPLATE,
    MULTI_ROOM_HTML_TEMPLATE,
)


def escape_html(val):
    """Safely escapes HTML special characters to prevent broken layout."""
    if val is None:
        return u""
    s = u"{}".format(val)
    return s.replace(u"&", u"&amp;").replace(u"<", u"&lt;").replace(u">", u"&gt;").replace(u'"', u"&quot;").replace(u"'", u"&#39;")


def clean_source_label(src):
    """Strips repeated 'Quelle:' prefixes and whitespace."""
    if not src:
        return u""
    return re.sub(r'^(Quelle:\s*)+', '', u"{}".format(src), flags=re.IGNORECASE).strip()


def format_luminaire_label(lum, idx=0):
    """
    Returns the designation label for a luminaire to display on the heatmap and reports.
    Prefers concise Revit type designations (e.g. 'L2', 'L1', 'DL1', 'SP1').
    Avoids awkward truncation of long natural words.
    Falls back to 'L{idx+1}' if no concise type name is available.
    """
    t_name = getattr(lum, "type_name", u"") or u""
    t_name = t_name.strip()
    if not t_name or t_name in (u"Standard-Typ", u"Standard", u"Typ", u"Type", u"Default"):
        return u"L{}".format(idx + 1)

    if len(t_name) <= 8:
        return t_name

    # Check for short prefix before separator: "L2 - Trilux", "L2: 4000K", "L2_600x600", "L2 / DALI"
    for sep in (u" - ", u":", u"/", u"_", u" | "):
        if sep in t_name:
            prefix = t_name.split(sep)[0].strip()
            if prefix and len(prefix) <= 8:
                return prefix

    # Check for standard lighting code at start, e.g. "L1", "L02", "DL-1", "SP01", "W1"
    m = re.match(r'^([A-Za-z]{1,3}\s*[-_.]?\s*\d+[A-Za-z0-9]*)', t_name)
    if m and len(m.group(1).strip()) <= 8:
        return m.group(1).strip()

    # If first word is short and distinct
    first_word = t_name.split()[0]
    if len(first_word) <= 6:
        return first_word

    return u"L{}".format(idx + 1)


def build_luminaire_table_rows(luminaires, room_min_x, room_min_y, floor_z, max_rows=None, escape_fn=None):
    """
    Constructs clean, sanitized HTML table rows for luminaire lists (Item 25).
    Avoids duplicate HTML row construction between single-room and multi-room reports.
    """
    esc = escape_fn or escape_html
    rows = []
    lums_slice = luminaires[:max_rows] if max_rows else luminaires
    for idx, lum in enumerate(lums_slice):
        flux_str = u"{:.0f} lm".format(lum.luminous_flux) if lum.luminous_flux else u"lt. LDT"
        file_str = os.path.basename(lum.photometric_file) if lum.photometric_file else u"Synthetisch"
        rel_x = lum.x - room_min_x
        rel_y = lum.y - room_min_y
        rel_z = lum.z - floor_z
        lum_tag = format_luminaire_label(lum, idx)
        rows.append(u"""
        <tr>
            <td><strong>{tag}</strong></td>
            <td>{fam}</td>
            <td>{typ}</td>
            <td><strong>{h:.2f} m</strong></td>
            <td>({x:.2f}, {y:.2f}) m</td>
            <td>{rot:.0f}°</td>
            <td>{flux}</td>
            <td><code>{f_str}</code></td>
        </tr>
        """.format(
            tag=esc(lum_tag),
            fam=esc(getattr(lum, "family_name", u"")),
            typ=esc(getattr(lum, "type_name", u"")),
            h=rel_z,
            x=rel_x,
            y=rel_y,
            rot=lum.rotation,
            flux=esc(flux_str),
            f_str=esc(file_str)
        ))

    if max_rows and len(luminaires) > max_rows:
        rows.append(u"""
        <tr>
            <td colspan="8" style="text-align:center; color:#64748b; font-style:italic;">... und weitere {} Leuchten dieses Typs</td>
        </tr>
        """.format(len(luminaires) - max_rows))

    return rows


def get_lux_color(lux, e_min, e_max, target_lux):
    """
    Maps an illuminance value to a smooth RGB hex color string
    using a professional photometric pseudo-color scale:
    Dark Blue -> Cyan -> Green -> Yellow -> Orange -> Red.
    """
    if e_max <= e_min:
        return "#2ecc71"

    # Normalized position in [0, 1]
    t = (lux - e_min) / float(e_max - e_min)
    t = max(0.0, min(1.0, t))

    # 5 color stops:
    # 0.00: Dark Blue   (15, 32, 90)
    # 0.25: Cyan        (0, 180, 216)
    # 0.50: Bright Green(46, 204, 113)
    # 0.75: Amber/Yellow(241, 196, 15)
    # 1.00: Coral Red   (231, 76, 60)
    stops = [
        (0.00, (15, 32, 90)),
        (0.25, (0, 180, 216)),
        (0.50, (46, 204, 113)),
        (0.75, (241, 196, 15)),
        (1.00, (231, 76, 60))
    ]

    for i in range(len(stops) - 1):
        t1, c1 = stops[i]
        t2, c2 = stops[i + 1]
        if t1 <= t <= t2:
            frac = (t - t1) / float(t2 - t1)
            r = int(c1[0] + frac * (c2[0] - c1[0]))
            g = int(c1[1] + frac * (c2[1] - c1[1]))
            b = int(c1[2] + frac * (c2[2] - c1[2]))
            return "#{:02x}{:02x}{:02x}".format(r, g, b)

    return "#e74c3c"


def _status_label(result, is_met):
    """Status line of a room: all requirements (Em, U0, Wand, Decke, Ez, UGR ...)."""
    if is_met:
        return u"Erfüllt (alle Anforderungen)"
    failed = failed_checks(result)
    if failed:
        return u"Nicht erfüllt: " + u"; ".join(failed)
    return u"Nicht erfüllt"


def luminaire_outline_svg(lum, sx, sy, scale, flip_x=False, flip_y=False, rotation_deg=0):
    """
    Umriss der leuchtenden Fläche als SVG-Polygon um den Bildpunkt (sx, sy), ausgerichtet an der
    Leuchtenlängsachse (lokale y-Achse, C90) - so ist die gerechnete Ausrichtung im Bild prüfbar.
    Leerer Text, wenn keine Abmessungen bekannt sind.
    """
    try:
        from .direct import luminous_dimensions
        length, width = luminous_dimensions(lum)
        R = lum.get_rotation_matrix()
        ux = float(R[0][1])
        uy = float(R[1][1])
    except Exception:
        return u""
    n = math.hypot(ux, uy)
    if length <= 0.0 or n < 1e-6:
        return u""
    ux /= n
    uy /= n
    if flip_x:
        ux = -ux
    if flip_y:
        uy = -uy
    if rotation_deg:
        a = math.radians(float(rotation_deg))
        ux, uy = ux * math.cos(a) - uy * math.sin(a), ux * math.sin(a) + uy * math.cos(a)
    dx, dy = ux, -uy   # SVG-y zeigt nach unten
    px, py = -dy, dx
    hl = max(4.0, length * scale * 0.5)
    hw = max(2.0, width * scale * 0.5)
    pts = [(sx + dx * hl + px * hw, sy + dy * hl + py * hw),
           (sx + dx * hl - px * hw, sy + dy * hl - py * hw),
           (sx - dx * hl - px * hw, sy - dy * hl - py * hw),
           (sx - dx * hl + px * hw, sy - dy * hl + py * hw)]
    return (u'<polygon points="' + u" ".join(u"{:.1f},{:.1f}".format(x, y) for x, y in pts)
            + u'" fill="#fdf6e3" fill-opacity="0.9" stroke="#f39c12" stroke-width="1.5"/>')


def generate_svg_heatmap(result, width=700, height=520, margin=50, rotation_deg=None, flip_x=None, flip_y=None, room_geometry=None):
    """
    Generates a high-quality SVG graphic representing the room boundary,
    inner holes, luminaire positions and orientations, and calculation point heatmap.
    Supports arbitrary view rotation (0, 90, 180, 270 deg) and mirroring (horizontal/vertical).

    :param result: CalculationResult instance
    :param width: SVG canvas width in px
    :param height: SVG canvas height in px
    :param margin: margin in px
    :param rotation_deg: optional override for rotation angle in degrees
    :param flip_x: optional override for horizontal mirroring
    :param flip_y: optional override for vertical mirroring
    :return: SVG XML string
    """
    if rotation_deg is None:
        rotation_deg = getattr(result, "view_rotation_deg", 0) or 0
    if flip_x is None:
        flip_x = getattr(result, "view_flip_h", False) or False
    if flip_y is None:
        flip_y = getattr(result, "view_flip_v", False) or False

    rotation_deg = int(rotation_deg) % 360
    flip_x = bool(flip_x)
    flip_y = bool(flip_y)

    # Compute raw centroid from original points/luminaires
    if result.points:
        raw_xs = [p.x for p in result.points]
        raw_ys = [p.y for p in result.points]
    elif result.luminaires:
        raw_xs = [l.x for l in result.luminaires]
        raw_ys = [l.y for l in result.luminaires]
    else:
        raw_xs = [0.0, 10.0]
        raw_ys = [0.0, 10.0]

    cx = (min(raw_xs) + max(raw_xs)) * 0.5
    cy = (min(raw_ys) + max(raw_ys)) * 0.5

    rad = math.radians(float(rotation_deg))
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)

    def transform_coords(x, y):
        dx = x - cx
        dy = y - cy
        if flip_x:
            dx = -dx
        if flip_y:
            dy = -dy
        if abs(rotation_deg) > 1e-4:
            rx = dx * cos_a - dy * sin_a
            ry = dx * sin_a + dy * cos_a
        else:
            rx = dx
            ry = dy
        return cx + rx, cy + ry

    trans_pts = []
    for pt in result.points:
        tx, ty = transform_coords(pt.x, pt.y)
        trans_pts.append((tx, ty, pt))

    trans_lums = []
    for idx, lum in enumerate(result.luminaires):
        lx, ly = transform_coords(lum.x, lum.y)
        l_rot = lum.rotation
        if flip_x:
            l_rot = (180.0 - l_rot) % 360.0
        if flip_y:
            l_rot = (-l_rot) % 360.0
        l_rot = (l_rot + rotation_deg) % 360.0
        trans_lums.append((lx, ly, l_rot, lum, idx))

    all_tx = [tp[0] for tp in trans_pts] + [tl[0] for tl in trans_lums]
    all_ty = [tp[1] for tp in trans_pts] + [tl[1] for tl in trans_lums]
    if not all_tx:
        all_tx = [0.0, 10.0]
        all_ty = [0.0, 10.0]

    min_x, max_x = min(all_tx), max(all_tx)
    min_y, max_y = min(all_ty), max(all_ty)

    span_x = max(1.0, max_x - min_x)
    span_y = max(1.0, max_y - min_y)

    bbox_pad_x = span_x * 0.08
    bbox_pad_y = span_y * 0.08
    min_x -= bbox_pad_x
    max_x += bbox_pad_x
    min_y -= bbox_pad_y
    max_y += bbox_pad_y
    span_x = max_x - min_x
    span_y = max_y - min_y

    plot_w = width - 2 * margin
    plot_h = height - 2 * margin - 50

    scale_x = plot_w / span_x
    scale_y = plot_h / span_y
    scale = min(scale_x, scale_y)

    offset_x = margin + (plot_w - span_x * scale) * 0.5
    offset_y = margin + (plot_h - span_y * scale) * 0.5

    def to_svg_x(tx):
        return offset_x + (tx - min_x) * scale

    def to_svg_y(ty):
        return offset_y + (max_y - ty) * scale

    # Cell radius for grid points
    grid_spacing = result.settings.grid_spacing
    pt_radius = max(3.0, (grid_spacing * scale) * 0.46)

    svg_parts = []
    svg_parts.append(
        u'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {} {}" '
        u'style="background-color:#1e1e24; font-family:Segoe UI, sans-serif; border-radius:8px;">'.format(width, height)
    )

    # Defs: filters, gradients
    svg_parts.append(u'''<defs>
        <filter id="glow" x="-20%" y="-20%" width="140%" height="140%">
            <feGaussianBlur stdDeviation="2" result="blur" />
            <feComposite in="SourceGraphic" in2="blur" operator="over" />
        </filter>
        <linearGradient id="legendGrad" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stop-color="#0f205a" />
            <stop offset="25%" stop-color="#00b4d8" />
            <stop offset="50%" stop-color="#2ecc71" />
            <stop offset="75%" stop-color="#f1c40f" />
            <stop offset="100%" stop-color="#e74c3c" />
        </linearGradient>
    </defs>''')

    # Optional rotation indicator label in top-left
    if rotation_deg != 0 or flip_x or flip_y:
        info_tags = [u"{}°".format(rotation_deg)]
        if flip_x:
            info_tags.append(u"H-gespiegelt")
        if flip_y:
            info_tags.append(u"V-gespiegelt")
        svg_parts.append(
            u'<text x="{}" y="25" fill="#64748b" font-size="11" font-weight="600">Ansicht: {}</text>'.format(
                margin, u", ".join(info_tags)
            )
        )

    # Grid Points Heatmap
    e_min = result.emin
    e_max = max(e_min + 1.0, result.emax)
    target = result.settings.target_illuminance

    for tx, ty, pt in trans_pts:
        if not pt.is_inside:
            continue
        sx = to_svg_x(tx)
        sy = to_svg_y(ty)
        color = get_lux_color(pt.illuminance, e_min, e_max, target)
        svg_parts.append(
            u'<circle cx="{:.1f}" cy="{:.1f}" r="{:.1f}" fill="{}" opacity="0.85">'
            u'<title>Point ({:.2f}, {:.2f})m : {:.1f} lx</title>'
            u'</circle>'.format(sx, sy, pt_radius, color, pt.x, pt.y, pt.illuminance)
        )

    # Luminaires
    geom = room_geometry or getattr(result, "geometry", None) or getattr(result, "room_geometry", None)
    floor_z = getattr(geom, "level_elevation", 0.0) if geom else getattr(result, "level_elevation", 0.0)
    r_bbox = getattr(geom, "bounding_box", None) if geom else getattr(result, "bounding_box", None)
    r_min_x = r_bbox[0] if r_bbox else 0.0
    r_min_y = r_bbox[1] if r_bbox else 0.0

    for lx, ly, rot, lum, idx in trans_lums:
        rel_lx = lum.x - r_min_x
        rel_ly = lum.y - r_min_y
        rel_lz = lum.z - floor_z
        sx = to_svg_x(lx)
        sy = to_svg_y(ly)
        rot_rad = math.radians(rot)
        # Orientation tick
        dx = math.cos(rot_rad) * 12.0
        dy = -math.sin(rot_rad) * 12.0  # invert Y for SVG

        lum_label = format_luminaire_label(lum, idx)

        # Umriss der leuchtenden Fläche in gerechneter Ausrichtung; ohne Abmessungen Richtungsstrich
        outline = luminaire_outline_svg(lum, sx, sy, scale, flip_x, flip_y, rotation_deg)
        if outline:
            svg_parts.append(outline)
            tick = u''
        else:
            tick = (u'<line x1="0" y1="0" x2="{:.1f}" y2="{:.1f}" stroke="#ffffff" stroke-width="2.5" '
                    u'stroke-linecap="round"/>').format(dx, dy)

        # Luminaire marker
        svg_parts.append(
            (u'<g transform="translate({:.1f},{:.1f})">'
             u'<circle cx="0" cy="0" r="7" fill="#f39c12" stroke="#ffffff" stroke-width="1.8" filter="url(#glow)"/>'
             u'{}'
             u'<circle cx="0" cy="0" r="2.5" fill="#ffffff"/>'
             u'<text x="9" y="-9" fill="#f1c40f" font-size="11" font-weight="bold">{}</text>'
             u'<title>Leuchte #{:02d}: {} ({}) | Raum: X={:.2f}m, Y={:.2f}m, h={:.2f}m | rot={:.0f}°</title>'
             u'</g>').format(sx, sy, tick, lum_label, idx + 1, lum.type_name, getattr(lum, "family_name", u""), rel_lx, rel_ly, rel_lz, rot)
        )

    # Legend Bar at bottom
    leg_x = margin + 40
    leg_y = height - 42
    leg_w = width - 2 * margin - 80
    leg_h = 14

    svg_parts.append(u'<g class="legend">')
    svg_parts.append(
        u'<rect x="{}" y="{}" width="{}" height="{}" rx="4" fill="url(#legendGrad)" stroke="#444" stroke-width="1"/>'.format(
            leg_x, leg_y, leg_w, leg_h
        )
    )
    # Legend labels
    svg_parts.append(
        u'<text x="{}" y="{}" fill="#ccc" font-size="11" text-anchor="start">Min: {:.0f} lx</text>'.format(
            leg_x, leg_y + leg_h + 15, e_min
        )
    )
    svg_parts.append(
        u'<text x="{}" y="{}" fill="#2ecc71" font-size="11" font-weight="bold" text-anchor="middle">Mittelwert Em: {:.0f} lx</text>'.format(
            leg_x + leg_w * 0.5, leg_y + leg_h + 15, result.em
        )
    )
    svg_parts.append(
        u'<text x="{}" y="{}" fill="#ccc" font-size="11" text-anchor="end">Max: {:.0f} lx</text>'.format(
            leg_x + leg_w, leg_y + leg_h + 15, e_max
        )
    )
    svg_parts.append(u'</g>')

    # Metric Badges top-right
    badge_x = width - 160
    badge_y = 16
    status_ok = all_requirements_met(result)
    status_color = "#2ecc71" if status_ok else "#e74c3c"
    status_text = u"ERFÜLLT" if status_ok else u"NICHT ERFÜLLT"

    svg_parts.append(
        u'<g transform="translate({}, {})">'
        u'<rect x="0" y="0" width="145" height="65" rx="6" fill="#121216" opacity="0.9" stroke="{}" stroke-width="1.5"/>'
        u'<text x="10" y="18" fill="#aaa" font-size="10">SOLL: {:.0f} lx ({})</text>'
        u'<text x="10" y="36" fill="#fff" font-size="13" font-weight="bold">Em: {:.1f} lx</text>'
        u'<text x="10" y="52" fill="#aaa" font-size="10">U0: {:.2f} | </text>'
        u'<text x="65" y="52" fill="{}" font-size="10" font-weight="bold">{}</text>'
        u'</g>'.format(badge_x, badge_y, status_color, target, status_text, result.em, result.u0, status_color, status_text)
    )

    svg_parts.append(u'</svg>')
    return u"".join(svg_parts)


def find_pdf_export_browser():
    """
    Finds a browser executable capable of headless HTML-to-PDF printing (Edge or Chrome).
    Target environment: CPython 3.12 (pyRevit CEngines / Standard Engine).
    """
    candidates = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for path in candidates:
        if path and os.path.isfile(path):
            return path

    if hasattr(shutil, "which"):
        for name in ("msedge", "chrome", "msedge.exe", "chrome.exe"):
            p = shutil.which(name)
            if p and os.path.isfile(p):
                return p

    return None


def export_html_to_pdf(html_path, pdf_path=None, timeout=45):
    """
    Exports an HTML report to a DIN A4 PDF document using headless Edge or Chrome.
    Uses .NET System.Diagnostics.Process if available in pyRevit environment, or subprocess in standard Python.
    Stages through a clean ASCII temp path to guarantee immunity against non-ASCII/German umlauts in file paths.
    :param html_path: Path to the HTML file
    :param pdf_path: Optional path for the target PDF. If None, uses same basename with .pdf
    :param timeout: Maximum wait time in seconds (default 45)
    :return: Path to the generated PDF file if successful, otherwise raises RuntimeError
    """
    if not html_path or not os.path.exists(html_path):
        raise ValueError(u"HTML-Datei nicht gefunden: {}".format(html_path))

    if not pdf_path:
        pdf_path = os.path.splitext(html_path)[0] + ".pdf"

    browser_exe = find_pdf_export_browser()
    if not browser_exe:
        raise RuntimeError(u"Kein geeigneter Browser (Microsoft Edge oder Google Chrome) für den direkten PDF-Export gefunden.")

    tmp_dir = tempfile.gettempdir()
    pid = os.getpid() if hasattr(os, "getpid") else 1000
    tmp_in_html = os.path.join(tmp_dir, "edge_print_in_{}.html".format(pid))
    tmp_out_pdf = os.path.join(tmp_dir, "edge_print_out_{}.pdf".format(pid))

    for p in (tmp_in_html, tmp_out_pdf):
        if os.path.exists(p):
            try:
                os.remove(p)
            except Exception:
                pass

    shutil.copyfile(html_path, tmp_in_html)

    args = u'--headless --disable-gpu --run-all-compositor-stages-before-draw --no-pdf-header-footer --print-to-pdf="{}" "{}"'.format(tmp_out_pdf, tmp_in_html)

    # 1. Prefer .NET System.Diagnostics.Process if available in pyRevit environment
    use_dotnet = False
    try:
        import System
        from System.Diagnostics import Process, ProcessStartInfo, ProcessWindowStyle
        use_dotnet = True
    except Exception:
        use_dotnet = False

    if use_dotnet:
        try:
            psi = ProcessStartInfo()
            psi.FileName = browser_exe
            psi.Arguments = args
            psi.CreateNoWindow = True
            psi.UseShellExecute = False
            psi.WindowStyle = ProcessWindowStyle.Hidden
            proc = Process.Start(psi)
            if proc:
                proc.WaitForExit(int(timeout * 1000))
        except Exception as ex:
            raise RuntimeError(u"Fehler beim Ausführen des PDF-Exports via .NET: {}".format(ex))
    else:
        # 2. Fallback to subprocess for standard CPython
        cmd = [
            browser_exe,
            "--headless",
            "--disable-gpu",
            "--run-all-compositor-stages-before-draw",
            "--no-pdf-header-footer",
            "--print-to-pdf={}".format(tmp_out_pdf),
            tmp_in_html
        ]
        creationflags = 0x08000000 if os.name == "nt" else 0
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            creationflags=creationflags
        )
        try:
            proc.communicate()
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
            raise RuntimeError(u"Zeitüberschreitung beim PDF-Export.")

    if os.path.exists(tmp_out_pdf) and os.path.getsize(tmp_out_pdf) > 100:
        if os.path.exists(pdf_path):
            try:
                os.remove(pdf_path)
            except Exception:
                pass
        shutil.copyfile(tmp_out_pdf, pdf_path)
        for p in (tmp_in_html, tmp_out_pdf):
            try:
                if os.path.exists(p):
                    os.remove(p)
            except Exception:
                pass
        return pdf_path

    for p in (tmp_in_html, tmp_out_pdf):
        try:
            if os.path.exists(p):
                os.remove(p)
        except Exception:
            pass

    raise RuntimeError(u"PDF-Datei konnte nicht erzeugt werden.")


def _build_ugr_html(ugr):
    """HTML-Block fuer die Blendungsbewertung (UGR)."""
    if not ugr or not isinstance(ugr, dict):
        return u""
    notes = u"".join(u"<li>{}</li>".format(escape_html(n)) for n in ugr.get("notes", []))
    if not ugr.get("available"):
        body = u'<p style="margin:4px 0;"><strong>UGR nicht ermittelbar.</strong></p>'
    else:
        limit = ugr.get("limit")
        if limit is None:
            badge = u'<span class="badge">kein Grenzwert hinterlegt</span>'
            lim_txt = u"–"
        else:
            badge = (u'<span class="badge met">ERFÜLLT</span>' if ugr.get("met")
                     else u'<span class="badge not-met">NICHT ERFÜLLT</span>')
            lim_txt = u"{:.0f}".format(limit)
        pos = ugr.get("position") or (0, 0)
        body = (u'<table><tr><th>UGR<sub>max</sub></th><th>Grenzwert UGR<sub>L</sub></th>'
                u'<th>Ungünstigster Beobachter</th><th>Blickrichtung</th><th>Status</th></tr>'
                u'<tr><td><strong>{mx:.1f}</strong></td><td>{lim}</td><td>x = {x:.2f} m, y = {y:.2f} m (Augenhöhe {eh:.2f} m)</td>'
                u'<td>{d}</td><td>{badge}</td></tr></table>').format(
                    mx=ugr["max"], lim=lim_txt, x=pos[0], y=pos[1], eh=ugr.get("eye_height", 0.0),
                    d=escape_html(ugr.get("direction") or u""), badge=badge)
    return (u'<div class="section-title">Blendungsbewertung (UGR) – DIN EN 12464-1:2021, 4.6</div>'
            u'{}<ul style="font-size:11px; color:#475569; margin:6px 0 0 16px;">{}</ul>').format(body, notes)


UNVERIFIED_REQUIREMENTS_NOTE = u"Sollwerte: Vorschlag, noch nicht gegen den Normtext geprüft"


def room_type_html(result, room_type, esc=None):
    """Raumtyp, bei ungeprüften Vorschlagswerten mit kleinem Vermerk."""
    text = (esc or escape_html)(room_type or u"")
    if not bool(getattr(result, "requirements_verified", True)):
        text += u' <span style="font-weight:normal;color:#B45309;">({})</span>'.format(UNVERIFIED_REQUIREMENTS_NOTE)
    return text


def ceiling_note_html(result):
    """Quelle der Deckenhöhe als kleiner Zusatz hinter dem Wert (leer, wenn unbekannt)."""
    label = getattr(result, "ceiling_label", None)
    if not label:
        return u""
    return u' <span style="font-weight:normal;color:#64748B;">({})</span>'.format(escape_html(label))


def generate_html_report(result, project_name=None, revit_version=None, output_path=None, project_info=None, room_geometry=None):
    """
    Generates a comprehensive, professional calculation report formatted as an HTML document
    and optimized for DIN A4 print and PDF export.
    """
    geom = room_geometry or getattr(result, "geometry", None) or getattr(result, "room_geometry", None)
    floor_z = getattr(geom, "level_elevation", 0.0) if geom else getattr(result, "level_elevation", 0.0)
    r_h = getattr(geom, "height", None) or getattr(result, "room_height", 2.80)
    if abs(floor_z) < 1e-4 and getattr(result, "luminaires", None):
        avg_z = sum(lum.z for lum in result.luminaires) / float(len(result.luminaires))
        if avg_z > (r_h + 1.0):
            floor_z = round(avg_z - r_h, 2)

    r_bbox = getattr(geom, "bounding_box", None) if geom else getattr(result, "bounding_box", None)
    r_min_x = r_bbox[0] if r_bbox else 0.0
    r_min_y = r_bbox[1] if r_bbox else 0.0

    svg_content = generate_svg_heatmap(result, width=780, height=520, room_geometry=geom)

    target = result.settings.target_illuminance if result.settings else 500.0
    target_u0 = getattr(result.settings, "target_u0", 0.40) or 0.40
    raw_source = getattr(result.settings, "target_source", u"Norm") if result.settings else u"Norm"
    clean_target_source = re.sub(r'^(Quelle:\s*)+', '', raw_source, flags=re.IGNORECASE).strip() or u"Normvorgabe DIN EN 12464-1"
    clean_target_source = clean_source_label(raw_source) or u"Normvorgabe DIN EN 12464-1"
    is_met = all_requirements_met(result)
    u0_val = getattr(result, "u0", 0.0)
    u0_met = (u0_val >= target_u0)
    u0_status_text = u"≥ {:.2f} erfüllt".format(target_u0) if u0_met else u"< {:.2f} nicht erfüllt".format(target_u0)
    u0_status_color = "#16a34a" if u0_met else "#dc2626"
    status_class = "met" if is_met else "not-met"
    status_label = _status_label(result, is_met)

    luminaires_rows = build_luminaire_table_rows(
        result.luminaires, r_min_x, r_min_y, floor_z, max_rows=None, escape_fn=escape_html
    )

    warning_banner_html = u""
    if getattr(result, "has_synthetic_fallback", False) or getattr(result, "warnings", []):
        w_msgs = list(getattr(result, "warnings", []))
        if not w_msgs:
            w_msgs = [u"Für mindestens eine Leuchte lag keine LDT/IES-Datei vor (synthetischer Ersatzwert verwendet)."]
        msg_txt = u"<br/>".join(escape_html(m) for m in w_msgs)
        if getattr(result, "verification_valid", True):
            warning_banner_html = u'<div class="alert-box" style="background:#fffbeb; border:1.5px solid #f59e0b; color:#92400e; padding:10px 14px; border-radius:6px; margin:14px 0; font-size:13px; line-height:1.4;"><strong>⚠️ Hinweis:</strong> {}</div>'.format(msg_txt)
        else:
            warning_banner_html = u'<div class="alert-box" style="background:#fef2f2; border:2px solid #dc2626; color:#991b1b; padding:10px 14px; border-radius:6px; margin:14px 0; font-size:13px; line-height:1.4;"><strong>⛔ Kein normativer Nachweis möglich:</strong> {}</div>'.format(msg_txt)

    hints = improvement_hints(result) if not is_met else []
    if hints:
        warning_banner_html += (
            u'<div class="alert-box" style="background:#eff6ff; border:1.5px solid #3b82f6; color:#1e3a8a; '
            u'padding:10px 14px; border-radius:6px; margin:14px 0; font-size:13px; line-height:1.4;">'
            u'<strong>Verbesserungsvorschläge:</strong><br/>{}</div>').format(
                u"<br/>".join(u"• " + escape_html(h) for h in hints))

    norm_std = getattr(result, "evaluation_standard", "EN 12464-1:2021")
    grid_i = getattr(result, "grid_info", {})
    grid_d = grid_i.get("d", 0.0)
    grid_p = grid_i.get("p", 0.0)
    grid_dx = grid_i.get("delta_x", 0.0)
    grid_dy = grid_i.get("delta_y", 0.0)
    grid_w = grid_i.get("wall_zone_offset", 0.50)
    grid_rounding = grid_i.get("rounding_mode", "nearest")
    mf_assumptions_str = getattr(result, "f_m_assumptions", "")
    wall_method_str = getattr(result.settings, "wall_zone_method", "bounding_box") if result.settings else "bounding_box"

    norm_areas_rows = []
    area_order = ["task", "surrounding", "background", "ceiling", "walls", "cylindrical"]
    for k in area_order:
        ar = getattr(result, "evaluation_areas", {}).get(k)
        if not ar:
            continue

        name_html = u"<strong>{}</strong>".format(escape_html(ar.name))
        if getattr(ar, "is_proposal", False):
            name_html += u' <span style="font-size:11px; color:#d97706; font-weight:normal; background:#fef3c7; padding:1px 5px; border-radius:3px; margin-left:4px;">(Vorschlag)</span>'
        geom_desc = getattr(ar, "geometry_desc", "")
        if geom_desc:
            name_html += u'<br/><span style="font-size:11px; color:#64748b;">{}</span>'.format(escape_html(geom_desc))

        if getattr(ar, "omitted", False):
            h_str = u"-"
            pts_str = u"-"
            em_str = u"-"
            emin_str = u"-"
            emax_str = u"-"
            t_u0_str = u"-"
            u0_str = u"-"
            st_color = "#64748b"
            st_badge = u'<span style="color:#64748b; font-style:italic;">ENTFÄLLT (normativ)</span>'
            if getattr(ar, "omitted_reason", ""):
                name_html += u'<br/><span style="font-size:11px; color:#64748b; font-style:italic;">Begründung: {}</span>'.format(escape_html(ar.omitted_reason))
        else:
            h_str = u"{:.2f} m".format(ar.height) if ar.height is not None else u"vertikal"
            pts_str = str(ar.points_count)
            em_str = u"{:.1f} lx".format(ar.em)
            emin_str = u"{:.1f} lx".format(ar.emin)
            emax_str = u"{:.1f} lx".format(ar.emax)
            t_u0_str = u"&ge; {:.2f}".format(ar.target_u0) if getattr(ar, "target_u0", 0.0) > 0 else u"-"
            u0_str = u"{:.3f}".format(ar.u0) if getattr(ar, "target_u0", 0.0) > 0 else u"-"
            if ar.is_compliant:
                st_color = "#16a34a"
                st_badge = u'<strong style="color:#16a34a; background:#dcfce7; padding:2px 8px; border-radius:4px; border:1px solid #86efac;">ERFÜLLT</strong>'
            else:
                st_color = "#dc2626"
                st_badge = u'<strong style="color:#dc2626; background:#fee2e2; padding:2px 8px; border-radius:4px; border:1px solid #fca5a5;">NICHT ERFÜLLT</strong>'

        norm_areas_rows.append(u"""
        <tr>
            <td>{name}</td>
            <td><code>{norm}</code></td>
            <td style="text-align:center;">{h}</td>
            <td style="text-align:right;">{pts}</td>
            <td style="text-align:right; font-weight:600;">{t_em:.0f} lx</td>
            <td style="text-align:right; font-weight:bold; color:{st_col};">{em}</td>
            <td style="text-align:right;">{emin}</td>
            <td style="text-align:right;">{emax}</td>
            <td style="text-align:center;">{t_u0}</td>
            <td style="text-align:center; font-weight:600;">{u0}</td>
            <td style="text-align:center;">{badge}</td>
        </tr>
        """.format(
            name=name_html,
            norm=escape_html(ar.norm_ref),
            h=h_str,
            pts=pts_str,
            t_em=ar.target_em,
            st_col=st_color,
            em=em_str,
            emin=emin_str,
            emax=emax_str,
            t_u0=t_u0_str,
            u0=u0_str,
            badge=st_badge
        ))

    norm_row_key = getattr(result, "norm_table_row", "34.2")
    from .config import NORM_TABLE_ROWS, NORM_REQUIREMENTS_ASR
    if getattr(result, "normative_profile", "") == "ASR_A3.4":
        row_info = NORM_REQUIREMENTS_ASR.get(norm_row_key, {})
        row_ref = row_info.get("ref") or norm_row_key
        row_ref = u"Anhang 3 Nr. {}".format(row_ref) if row_ref != u"\u2013" else u"Anhang 3"
    else:
        row_info = NORM_TABLE_ROWS.get(norm_row_key, {})
        row_ref = u"Tabellenzeile {}".format(row_info["ref"]) if row_info.get("ref") else (row_info.get("area") or norm_row_key)
    row_name = row_info.get("name", norm_row_key)

    norm_areas_table_html = u""
    if norm_areas_rows:
        norm_areas_table_html = NORM_AREAS_TABLE_TEMPLATE.format(
            norm_std=escape_html(norm_std),
            ref=escape_html(row_ref),
            name=escape_html(row_name),
            rows=u"".join(norm_areas_rows)
        )

    norm_areas_table_html += _build_ugr_html(getattr(result, "ugr", None))

    # Profilvergleich rendern, falls berechnet (Option compare_profiles=True)
    prof_comp = getattr(result, "profile_comparison", None)
    if prof_comp and isinstance(prof_comp, dict):
        comp_rows = []
        for r_entry in prof_comp.get("table", []):
            st_en = u'<strong style="color:#16a34a; background:#dcfce7; padding:1px 6px; border-radius:3px;">JA</strong>' if r_entry.get("en_compliant") else u'<strong style="color:#dc2626; background:#fee2e2; padding:1px 6px; border-radius:3px;">NEIN</strong>'
            st_asr = u'<strong style="color:#16a34a; background:#dcfce7; padding:1px 6px; border-radius:3px;">JA</strong>' if r_entry.get("asr_compliant") else u'<strong style="color:#dc2626; background:#fee2e2; padding:1px 6px; border-radius:3px;">NEIN</strong>'
            comp_rows.append(u"""
            <tr>
                <td><strong>{area}</strong></td>
                <td>{actual}</td>
                <td>{en_req}</td>
                <td style="text-align:center;">{st_en}</td>
                <td>{asr_req}</td>
                <td style="text-align:center;">{st_asr}</td>
            </tr>
            """.format(
                area=escape_html(r_entry.get("area", "")),
                actual=escape_html(r_entry.get("actual", "")),
                en_req=escape_html(r_entry.get("en_12464", "")),
                st_en=st_en,
                asr_req=escape_html(r_entry.get("asr_a3_4", "")),
                st_asr=st_asr
            ))
        diff_items = u"".join(u"<li>{}</li>".format(escape_html(d)) for d in prof_comp.get("differences", []))
        norm_areas_table_html += u"""
        <div class="section-title">Normenvergleich: DIN EN 12464-1:2021 vs. ASR A3.4:2023</div>
        <table>
            <thead>
                <tr>
                    <th>Bereich</th>
                    <th>Ist-Werte</th>
                    <th>DIN EN 12464-1:2021</th>
                    <th style="text-align:center;">Konform</th>
                    <th>ASR A3.4:2023</th>
                    <th style="text-align:center;">Konform</th>
                </tr>
            </thead>
            <tbody>
                {rows}
            </tbody>
        </table>
        <div style="margin-top:10px; font-size:12px; color:#475569;">
            <strong>Wesentliche normative Unterschiede:</strong>
            <ul style="margin:4px 0; padding-left:20px;">
                {diffs}
            </ul>
        </div>
        """.format(rows=u"".join(comp_rows), diffs=diff_items)

    # Format date without time (DD.MM.YYYY)
    raw_time = str(getattr(result, "timestamp", "") or "")
    if " " in raw_time:
        date_part = raw_time.split(" ")[0]
    else:
        date_part = raw_time

    if "-" in date_part:
        pts = date_part.split("-")
        if len(pts) == 3:
            date_str = u"{}.{}.{}".format(pts[2], pts[1], pts[0])
        else:
            date_str = date_part
    else:
        date_str = date_part or datetime.datetime.now().strftime("%d.%m.%Y")

    # Project Information parameters
    p_info = project_info if isinstance(project_info, dict) else {}
    if not p_info and isinstance(project_name, dict):
        p_info = project_name

    p_name = p_info.get("project_name", "") if p_info else (project_name if isinstance(project_name, (str, type(u""))) and project_name not in ("Revit Modell", "Revit MEP Modell", "Revit MEP Beleuchtungsnachweis") else "")
    p_num = p_info.get("project_number", "") if p_info else ""
    c_addr1 = p_info.get("client_address_1", "") if p_info else ""
    c_addr2 = p_info.get("client_address_2", "") if p_info else ""

    top_items = []
    if p_name and p_name.strip():
        top_items.append(u'<span class="meta-item"><span class="meta-lbl">Projekt:</span> <strong class="meta-val">{}</strong></span>'.format(escape_html(p_name.strip())))
    if p_num and p_num.strip():
        top_items.append(u'<span class="meta-item"><span class="meta-lbl">Projekt-Nr.:</span> <strong class="meta-val">{}</strong></span>'.format(escape_html(p_num.strip())))
    if date_str:
        top_items.append(u'<span class="meta-item"><span class="meta-lbl">Datum:</span> <span class="meta-val">{}</span></span>'.format(escape_html(date_str)))

    top_row_html = u"".join(top_items)

    addr_parts = [p.strip() for p in (c_addr1, c_addr2) if p and p.strip()]
    bottom_row_html = u""
    if addr_parts:
        bottom_row_html = u'<div class="meta-row meta-address"><span class="meta-lbl">Anschrift:</span> <span class="meta-val">{}</span></div>'.format(escape_html(u", ".join(addr_parts)))

    meta_html = u'<div class="meta-container"><div class="meta-row">{}</div>{}</div>'.format(top_row_html, bottom_row_html)

    mf_raw = result.settings.maintenance_factor if result.settings else None
    if mf_raw is not None:
        mf_num = float(mf_raw)
        mf_display = u"{:.2f}".format(mf_num)
        mf_eq = u"f<sub>m</sub> = {:.2f}".format(mf_num)
    else:
        mf_num = 1.0
        mf_display = u"Neuwert (E_i, kein f_m)"
        mf_eq = u"Berechnung als Neuwert E<sub>i</sub> (ohne Wartungsfaktor)"

    html = SINGLE_ROOM_HTML_TEMPLATE.format(
        room_name=escape_html(result.room_name),
        room_number=escape_html(result.room_number),
        room_type=room_type_html(result, result.settings.room_type),
        room_area=result.room_area,
        room_height=getattr(result, "room_height", 2.80),
        ceiling_note=ceiling_note_html(result),
        meta_html=meta_html,
        warning_banner_html=warning_banner_html,
        norm_areas_table_html=norm_areas_table_html,
        norm_std=escape_html(norm_std),
        mf_assumptions=escape_html(mf_assumptions_str),
        grid_d=grid_d,
        grid_p=grid_p,
        grid_w=grid_w,
        wall_method=escape_html(wall_method_str),
        grid_rounding=escape_html(grid_rounding),
        status_class=status_class,
        status_label=status_label,
        status_color="#27ae60" if is_met else "#e74c3c",
        target_lux=target,
        target_source=escape_html(result.settings.target_source),
        calc_height=result.settings.calc_height,
        grid_spacing=result.settings.grid_spacing,
        mf_display=mf_display,
        mf_eq=mf_eq,
        mf=mf_num,
        rho_c=result.settings.rho_ceiling * 100.0,
        rho_w=result.settings.rho_walls * 100.0,
        rho_f=result.settings.rho_floor * 100.0,
        em=result.em,
        em_direct=getattr(result, "em_direct", result.em),
        em_indirect=getattr(result, "em_indirect", 0.0),
        emin=result.emin,
        emax=result.emax,
        u0=result.u0,
        u0_status_text=u0_status_text,
        u0_status_color=u0_status_color,
        target_u0=target_u0,
        points_count=result.points_count,
        points_below=result.points_below_target,
        percent_below=result.percent_below_target,
        lums_count=len(result.luminaires),
        svg_content=svg_content,
        luminaires_table=u"".join(luminaires_rows)
    )

    if output_path:
        with codecs.open(output_path, "w", encoding="utf-8") as f:
            f.write(html)

    return html


def generate_multi_room_html_report(room_results, project_info=None, cover_image_path=None,
                                    luminaire_datasheets=None, cover_3d_view_name=None,
                                    output_path=None):
    """
    Generates a unified, multi-page DIN A4 calculation report for all rooms.
    Structure:
    - Page 1: Deckblatt (Cover Page) with 3D model perspective, project metadata, standards compliance badge (NO page number)
    - Page 2: Inhaltsverzeichnis (TOC) with accurate page numbers & executive summary KPI cards
    - Page 3..: Multi-Room Gesamtübersichtstabelle (Soll-Ist-Vergleich)
    - Subsequent pages: 1 page per calculated room (KPIs, Heatmap SVG, Leuchtentabelle, normative declaration)
    - Appendix: Luminaire datasheets (images embedded directly, PDF datasheets prepared for merging)
    - Accurate page numbering on all pages except cover.

    Returns: (html_string, page_info_dict)
    """
    if not room_results:
        raise ValueError(u"Keine Raum-Berechnungsergebnisse für den Bericht übergeben.")

    import xml.sax.saxutils as saxutils
    def h(val):
        if val is None:
            return u""
        s = unicode(val) if sys.version_info[0] < 3 and not isinstance(val, unicode) else str(val)
        return saxutils.escape(s)

    p_info = project_info if isinstance(project_info, dict) else {}
    proj_name = p_info.get("project_name", "") or u"Lichttechnische Gesamtberechnung"
    proj_num = p_info.get("project_number", "")
    building = p_info.get("building_name", "")
    author = p_info.get("author", "")
    client1 = p_info.get("client_address_1", "")
    client2 = p_info.get("client_address_2", "")
    client_parts = [p.strip() for p in (client1, client2) if p and p.strip()]
    client_str = u", ".join(client_parts)

    date_str = datetime.datetime.now().strftime("%d.%m.%Y")

    # Statistics across all rooms
    total_rooms = len(room_results)
    met_rooms = sum(1 for r in room_results if all_requirements_met(r))
    not_met_rooms = total_rooms - met_rooms
    pct_met = (float(met_rooms) / float(total_rooms) * 100.0) if total_rooms > 0 else 0.0
    total_area = sum(getattr(r, "room_area", 0.0) or 0.0 for r in room_results)
    total_lums = sum(len(getattr(r, "luminaires", [])) for r in room_results)
    total_flux = sum(sum(getattr(l, "luminous_flux", 0.0) or 0.0 for l in r.luminaires) for r in room_results)
    weighted_em = sum((getattr(r, "em", 0.0) or 0.0) * (getattr(r, "room_area", 0.0) or 0.0) for r in room_results)
    avg_em = (weighted_em / total_area) if total_area > 0 else 0.0

    # Collect distinct luminaire types actually used
    lum_datasheets_map = luminaire_datasheets or {}
    used_types_set = set()
    for r in room_results:
        for l in r.luminaires:
            fam = getattr(l, "family_name", u"") or u""
            typ = getattr(l, "type_name", u"") or u""
            used_types_set.add((fam, typ))
    sorted_types = sorted(list(used_types_set), key=lambda x: (x[0], x[1]))

    # Analyze datasheets
    pdf_datasheets = []
    image_datasheets = []
    from core.pypdf2 import PdfFileReader

    # Calculate pagination budget
    # Page 1: Cover
    # Page 2: Table of Contents
    # Page 3..: Overview table (chunked 16 rooms per page)
    rooms_per_overview_page = 16
    overview_pages_count = max(1, int(math.ceil(float(total_rooms) / float(rooms_per_overview_page))))

    rooms_start_page = 3 + overview_pages_count
    room_pages_count = total_rooms  # 1 page per room

    datasheet_start_page = rooms_start_page + room_pages_count
    current_ds_page = datasheet_start_page

    for fam, typ in sorted_types:
        combo_key = u"{} : {}".format(fam, typ)
        ds_path = lum_datasheets_map.get(typ) or lum_datasheets_map.get(combo_key)
        if ds_path and os.path.exists(ds_path):
            ext = os.path.splitext(ds_path)[1].lower()
            title = combo_key if fam else typ
            if ext == ".pdf":
                try:
                    with open(ds_path, "rb") as f_ds:
                        p_count = PdfFileReader(f_ds).getNumPages()
                except Exception:
                    p_count = 1
                pdf_datasheets.append({
                    "title": title,
                    "family": fam,
                    "type": typ,
                    "path": ds_path,
                    "start_page": current_ds_page,
                    "page_count": p_count
                })
                current_ds_page += p_count
            elif ext in (".png", ".jpg", ".jpeg", ".bmp", ".webp"):
                image_datasheets.append({
                    "title": title,
                    "family": fam,
                    "type": typ,
                    "path": ds_path,
                    "start_page": current_ds_page,
                    "page_count": 1
                })
                current_ds_page += 1

    total_datasheet_pages = sum(d["page_count"] for d in pdf_datasheets) + len(image_datasheets)
    TOTAL_PAGES = 1 + 1 + overview_pages_count + room_pages_count + total_datasheet_pages

    # 1. PAGE 1: DECKBLATT (COVER PAGE)
    b64_cover = ""
    if cover_image_path and os.path.exists(cover_image_path):
        try:
            with open(cover_image_path, "rb") as img_f:
                b64_cover = "data:image/png;base64," + base64.b64encode(img_f.read()).decode("ascii")
        except Exception:
            b64_cover = ""

    cover_view_label = cover_3d_view_name or u"Gesamtprojekt (3D-Perspektive)"

    if b64_cover:
        visual_html = COVER_IMAGE_HTML_TEMPLATE.format(b64=b64_cover, view_label=h(cover_view_label))
    else:
        visual_html = COVER_BLUEPRINT_SVG_TEMPLATE.format(view_label=h(cover_view_label))

    overall_status_class = "met" if not_met_rooms == 0 else "not-met"
    overall_status_label = u"ALLE ANFORDERUNGEN ERFÜLLT" if not_met_rooms == 0 else u"{} VON {} RÄUMEN ERFÜLLT".format(met_rooms, total_rooms)

    cover_page_html = COVER_PAGE_HTML_TEMPLATE.format(
        visual_html=visual_html,
        project_name=h(proj_name),
        p_num_row=(u'<div class="cover-meta-row"><span class="cover-lbl">Projekt-Nr.:</span><strong class="cover-val">{}</strong></div>'.format(h(proj_num))) if proj_num else u"",
        building_row=(u'<div class="cover-meta-row"><span class="cover-lbl">Gebäude:</span><span class="cover-val">{}</span></div>'.format(h(building))) if building else u"",
        client_row=(u'<div class="cover-meta-row"><span class="cover-lbl">Anschrift:</span><span class="cover-val">{}</span></div>'.format(h(client_str))) if client_str else u"",
        author_row=(u'<div class="cover-meta-row"><span class="cover-lbl">Verfasser:</span><span class="cover-val">{}</span></div>'.format(h(author))) if author else u"",
        date_str=h(date_str),
        total_rooms=total_rooms,
        total_area=total_area,
        status_class=overall_status_class,
        status_label=overall_status_label
    )

    # 2. PAGE 2: INHALTSVERZEICHNIS & ERGEBNISÜBERSICHT
    toc_rooms_html = []
    if len(room_results) <= 12:
        for idx, r in enumerate(room_results):
            r_page = rooms_start_page + idx
            r_name = getattr(r, "room_name", u"Raum")
            r_num = getattr(r, "room_number", u"")
            r_em = getattr(r, "em", 0.0)
            r_target = getattr(r.settings, "target_illuminance", 500.0)
            status_sym = u"✓" if all_requirements_met(r) else u"✗"
            toc_rooms_html.append(u"""
            <div class="toc-item toc-subitem">
                <span class="toc-bullet">{sym}</span>
                <span class="toc-title">Raum {num}: {name} (Em: {em:.0f} lx / Soll: {target:.0f} lx)</span>
                <span class="toc-dots"></span>
                <span class="toc-page">Seite {page}</span>
            </div>
            """.format(sym=status_sym, num=h(r_num), name=h(r_name), em=r_em, target=r_target, page=r_page))
    else:
        rooms_end_page = rooms_start_page + len(room_results) - 1
        toc_rooms_html.append(u"""
        <div class="toc-item toc-subitem" style="font-style: italic; color: #475569;">
            <span class="toc-bullet">&#9679;</span>
            <span class="toc-title">Detaillierte Einzelnachweise aller {total_rooms} Räume (Soll-Ist-Vergleich siehe Gesamtübersicht ab S. 3)</span>
            <span class="toc-dots"></span>
            <span class="toc-page">S. {r_start} – {r_end}</span>
        </div>
        """.format(total_rooms=len(room_results), r_start=rooms_start_page, r_end=rooms_end_page))

    toc_datasheets_html = []
    all_datasheets = pdf_datasheets + image_datasheets
    if all_datasheets:
        if len(all_datasheets) <= 8:
            for ds in all_datasheets:
                toc_datasheets_html.append(u"""
                <div class="toc-item toc-subitem">
                    <span class="toc-bullet">📄</span>
                    <span class="toc-title">Datenblatt: {title}</span>
                    <span class="toc-dots"></span>
                    <span class="toc-page">Seite {page}</span>
                </div>
                """.format(title=h(ds["title"]), page=ds["start_page"]))
        else:
            toc_datasheets_html.append(u"""
            <div class="toc-item toc-subitem" style="font-style: italic; color: #475569;">
                <span class="toc-bullet">&#9679;</span>
                <span class="toc-title">{count} Leuchten-Datenblätter im Anhang</span>
                <span class="toc-dots"></span>
                <span class="toc-page">ab Seite {page}</span>
            </div>
            """.format(count=len(all_datasheets), page=datasheet_start_page))
    else:
        toc_datasheets_html.append(u"""
        <div class="toc-item toc-subitem toc-empty">
            <span class="toc-title">– Keine externen Datenblätter hinterlegt –</span>
        </div>
        """)

    toc_page_html = TOC_PAGE_HTML_TEMPLATE.format(
        overall_status_class=overall_status_class,
        overall_status_label=overall_status_label,
        rooms_start_page=rooms_start_page,
        ds_page_str=(u"ab Seite {}".format(datasheet_start_page)) if all_datasheets else u"–",
        toc_rooms=u"".join(toc_rooms_html),
        toc_datasheets=u"".join(toc_datasheets_html),
        total_rooms=total_rooms,
        met_rooms=met_rooms,
        pct_met=pct_met,
        total_area=total_area,
        avg_em=avg_em,
        total_lums=total_lums,
        total_types_count=len(sorted_types),
        total_flux_k=(total_flux / 1000.0),
        flux_density=(total_flux / total_area) if total_area > 0 else 0.0,
        project_name=h(proj_name),
        TOTAL_PAGES=TOTAL_PAGES
    )

    # 3. OVERVIEW PAGES (Multi-Room Übersichtstabelle)
    overview_html_pages = []
    for ov_idx in range(overview_pages_count):
        curr_page_num = 3 + ov_idx
        start_idx = ov_idx * rooms_per_overview_page
        end_idx = min(total_rooms, start_idx + rooms_per_overview_page)
        chunk_rooms = room_results[start_idx:end_idx]

        table_rows = []
        for r in chunk_rooms:
            is_met = all_requirements_met(r)
            st_badge = u'<span class="badge met">ERFÜLLT</span>' if is_met else u'<span class="badge not-met">NICHT ERFÜLLT</span>'
            if not getattr(r, "verification_valid", True):
                st_badge = u'<span class="badge not-met">NICHT NACHWEISFÄHIG</span>'
            if getattr(r, "has_synthetic_fallback", False):
                st_badge += u'<br/><span style="font-size:9px; color:#d97706; font-weight:600;" title="Synthetischer LDT-Ersatzwert verwendet">⚠️ Ersatz-LDT</span>'
            table_rows.append(u"""
            <tr>
                <td><strong>{num}</strong></td>
                <td>{name}</td>
                <td>{type_name}</td>
                <td style="text-align:right;">{area:.2f} m²</td>
                <td style="text-align:center;">{lums}</td>
                <td style="text-align:right; font-weight:bold;">{target:.0f} lx</td>
                <td style="text-align:right; font-weight:bold; color:{em_col};">{em:.1f} lx</td>
                <td style="text-align:right;">{emin:.1f} lx</td>
                <td style="text-align:right;">{emax:.1f} lx</td>
                <td style="text-align:center; font-weight:bold;">{u0:.3f}</td>
                <td style="text-align:center;">{badge}</td>
            </tr>
            """.format(
                num=h(getattr(r, "room_number", u"")),
                name=h(getattr(r, "room_name", u"")),
                type_name=h(getattr(r.settings, "room_type", u"")),
                area=getattr(r, "room_area", 0.0),
                lums=len(getattr(r, "luminaires", [])),
                target=getattr(r.settings, "target_illuminance", 500.0),
                em=getattr(r, "em", 0.0),
                em_col="#059669" if is_met else "#dc2626",
                emin=getattr(r, "emin", 0.0),
                emax=getattr(r, "emax", 0.0),
                u0=getattr(r, "u0", 0.0),
                badge=st_badge
            ))

        sub_page_title = u"Multi-Room Gesamtübersicht (Soll-Ist-Vergleich nach DIN EN 12464-1)"
        if overview_pages_count > 1:
            sub_page_title += u" — Teil {}/{}".format(ov_idx + 1, overview_pages_count)

        overview_html_pages.append(OVERVIEW_PAGE_HTML_TEMPLATE.format(
            title=sub_page_title,
            overall_status_class=overall_status_class,
            overall_status_label=overall_status_label,
            start_i=start_idx + 1,
            end_i=end_idx,
            total_r=total_rooms,
            rows=u"".join(table_rows),
            project_name=h(proj_name),
            curr_p=curr_page_num,
            TOTAL_PAGES=TOTAL_PAGES
        ))

    # 4. ROOM DETAIL PAGES (1 Page per room)
    room_detail_pages = []
    for idx, r in enumerate(room_results):
        page_num = rooms_start_page + idx
        geom = getattr(r, "geometry", None) or getattr(r, "room_geometry", None)
        floor_z = getattr(geom, "level_elevation", 0.0) if geom else getattr(r, "level_elevation", 0.0)
        r_h = getattr(geom, "height", None) or getattr(r, "room_height", 2.80)
        if abs(floor_z) < 1e-4 and getattr(r, "luminaires", None):
            avg_z = sum(lum.z for lum in r.luminaires) / float(len(r.luminaires))
            if avg_z > (r_h + 1.0):
                floor_z = round(avg_z - r_h, 2)
        r_bbox = getattr(geom, "bounding_box", None) if geom else getattr(r, "bounding_box", None)
        r_min_x = r_bbox[0] if r_bbox else 0.0
        r_min_y = r_bbox[1] if r_bbox else 0.0

        svg_content = generate_svg_heatmap(r, width=700, height=340, room_geometry=geom)

        is_met = all_requirements_met(r)
        status_class = "met" if is_met else "not-met"
        status_label = _status_label(r, is_met)
        status_color = "#059669" if is_met else "#dc2626"

        lum_rows = build_luminaire_table_rows(
            r.luminaires, r_min_x, r_min_y, floor_z, max_rows=8, escape_fn=h
        )

        cs = r.settings
        raw_source = getattr(cs, "target_source", u"Norm") if cs else u"Norm"
        clean_target_source = clean_source_label(raw_source) or u"Normvorgabe DIN EN 12464-1"
        em_dir = getattr(r, "em_direct", r.em)
        em_ind = getattr(r, "em_indirect", 0.0)
        target_u0 = getattr(cs, "target_u0", 0.40) if cs else 0.40
        u0_val = getattr(r, "u0", 0.0)
        u0_met = (u0_val >= target_u0)
        u0_col = "#059669" if u0_met else "#dc2626"
        u0_sub = u"Soll ≥ {:.2f} ({})".format(target_u0, u"OK" if u0_met else u"Zu gering")

        room_warn_html = u""
        if getattr(r, "has_synthetic_fallback", False) or getattr(r, "warnings", []):
            w_list = list(getattr(r, "warnings", [])) or [u"Mindestens eine Leuchte ohne LDT gerechnet (synthetischer Ersatzwert)."]
            room_warn_html = u'<div style="background:#fffbeb; border:1px solid #f59e0b; color:#92400e; padding:4px 8px; border-radius:4px; margin-bottom:8px; font-size:10px; font-weight:600;">⚠️ Hinweis: {}</div>'.format(h(u"; ".join(w_list)))

        room_detail_pages.append(ROOM_DETAIL_PAGE_HTML_TEMPLATE.format(
            room_num=h(getattr(r, "room_number", u"")),
            room_name=h(getattr(r, "room_name", u"")),
            warn_banner=room_warn_html,
            status_class=status_class,
            status_label=status_label,
            status_col=status_color,
            room_type=room_type_html(r, getattr(cs, "room_type", u""), h),
            room_area=float(getattr(r, "room_area", 0.0) or 0.0),
            room_h=float(getattr(r, "room_height", 2.80) or 2.80),
            ceiling_note=ceiling_note_html(r),
            target_lux=float(getattr(cs, "target_illuminance", 500.0) or 500.0),
            target_source=h(clean_target_source),
            calc_h=float(getattr(cs, "calc_height", 0.75) or 0.75),
            wall_z=float(getattr(cs, "wall_zone_offset", None) if getattr(cs, "wall_zone_offset", None) is not None else (getattr(r, "grid_info", {}).get("wall_zone_offset", 0.50) if getattr(r, "grid_info", None) else 0.50)),
            grid_s=float(getattr(cs, "grid_spacing", 0.50) or 0.50),
            mf=float(getattr(cs, "maintenance_factor", 0.80) or 0.80),
            rho_c=float(getattr(cs, "rho_ceiling", 0.70) or 0.70) * 100.0,
            rho_w=float(getattr(cs, "rho_walls", 0.50) or 0.50) * 100.0,
            rho_f=float(getattr(cs, "rho_floor", 0.20) or 0.20) * 100.0,
            em=r.em,
            u0=r.u0,
            u0_col=u0_col,
            u0_sub=u0_sub,
            emin=r.emin,
            emax=r.emax,
            em_dir=em_dir,
            em_ind=em_ind,
            svg_content=svg_content,
            lums_count=len(r.luminaires),
            lum_rows=u"".join(lum_rows),
            project_name=h(proj_name),
            page_num=page_num,
            TOTAL_PAGES=TOTAL_PAGES
        ))

    # 5. APPENDIX: IMAGE DATASHEETS (Rendered directly in HTML)
    image_datasheet_pages = []
    for ds in image_datasheets:
        p_num = ds["start_page"]
        img_path = ds["path"]
        b64_ds = ""
        try:
            ext_lower = os.path.splitext(img_path)[1].lower()
            mime = "image/png"
            if ext_lower in (".jpg", ".jpeg"):
                mime = "image/jpeg"
            elif ext_lower == ".bmp":
                mime = "image/bmp"
            elif ext_lower == ".webp":
                mime = "image/webp"
            with open(img_path, "rb") as ds_f:
                b64_ds = "data:{};base64,".format(mime) + base64.b64encode(ds_f.read()).decode("ascii")
        except Exception:
            b64_ds = ""

        image_datasheet_pages.append(IMAGE_DATASHEET_PAGE_HTML_TEMPLATE.format(title=h(ds["title"]), b64=b64_ds, project_name=h(proj_name), p_num=p_num, TOTAL_PAGES=TOTAL_PAGES))

    # Combine all HTML sections
    full_html = MULTI_ROOM_HTML_TEMPLATE.format(
        project_name=h(proj_name),
        cover_page=cover_page_html,
        toc_page=toc_page_html,
        overview_pages=u"".join(overview_html_pages),
        room_pages=u"".join(room_detail_pages),
        datasheet_pages=u"".join(image_datasheet_pages)
    )

    page_info = {
        "total_rooms": total_rooms,
        "total_pages": TOTAL_PAGES,
        "overview_pages": overview_pages_count,
        "overview_pages_count": overview_pages_count,
        "rooms_start_page": rooms_start_page,
        "datasheet_start_page": datasheet_start_page,
        "pdf_datasheets": pdf_datasheets,
        "image_datasheets": image_datasheets
    }

    if output_path:
        with codecs.open(output_path, "w", encoding="utf-8") as f:
            f.write(full_html)

    return full_html, page_info


def export_multi_room_pdf(room_results, project_info=None, cover_image_path=None,
                          luminaire_datasheets=None, cover_3d_view_name=None,
                          pdf_path=None, timeout=60):
    """
    Exports a complete multi-room calculation documentation as a unified DIN A4 PDF.
    Includes:
    - Cover page (Deckblatt) with project information and 3D model view
    - Table of contents (Inhaltsverzeichnis) with accurate page numbers & executive summary
    - Multi-Room overview table (Soll-Ist-Vergleich aller Räume)
    - Detailed single-page evaluation for every room (KPIs, Heatmap SVG, Leuchtentabelle)
    - Integrated luminaire datasheets in appendix (PDF or image) with stamped page numbers
    - Accurate page numbering ('Seite X von Y') on all pages except cover page.
    """
    if not room_results:
        raise ValueError(u"Keine Berechnungsergebnisse für den Multi-Room-Export vorhanden.")

    from core.pypdf2 import PdfFileReader, PdfFileWriter

    tmp_dir = tempfile.gettempdir()
    pid = os.getpid() if hasattr(os, "getpid") else 1000
    tmp_html_path = os.path.join(tmp_dir, "multi_room_report_{}.html".format(pid))
    tmp_main_pdf = os.path.join(tmp_dir, "multi_room_main_{}.pdf".format(pid))

    # 1. Generate multi-room HTML report
    html_content, page_info = generate_multi_room_html_report(
        room_results=room_results,
        project_info=project_info,
        cover_image_path=cover_image_path,
        luminaire_datasheets=luminaire_datasheets,
        cover_3d_view_name=cover_3d_view_name,
        output_path=tmp_html_path
    )

    # 2. Convert main HTML report to PDF
    export_html_to_pdf(tmp_html_path, tmp_main_pdf, timeout=timeout)

    pdf_datasheets = page_info.get("pdf_datasheets", [])
    total_pages = page_info.get("total_pages", 0)

    if not pdf_datasheets:
        if pdf_path:
            if os.path.exists(pdf_path):
                try:
                    os.remove(pdf_path)
                except Exception:
                    pass
            shutil.copyfile(tmp_main_pdf, pdf_path)
            for p in (tmp_html_path, tmp_main_pdf):
                try:
                    if os.path.exists(p):
                        os.remove(p)
                except Exception:
                    pass
            return pdf_path
        return tmp_main_pdf

    # 3. Merge main PDF with stamped PDF datasheets
    final_writer = PdfFileWriter()
    open_file_handles = []
    try:
        f_main = open(tmp_main_pdf, "rb")
        open_file_handles.append(f_main)
        main_reader = PdfFileReader(f_main)
        for i in range(main_reader.getNumPages()):
            final_writer.addPage(main_reader.getPage(i))

        for ds_info in pdf_datasheets:
            ds_path = ds_info["path"]
            type_title = ds_info["title"]
            start_p = ds_info["start_page"]
            p_count = ds_info["page_count"]
            try:
                f_ds_file = open(ds_path, "rb")
                open_file_handles.append(f_ds_file)
                ds_reader = PdfFileReader(f_ds_file)
                for p_idx in range(ds_reader.getNumPages()):
                    try:
                        ds_page = ds_reader.getPage(p_idx)
                        final_writer.addPage(ds_page)
                    except Exception:
                        pass
            except Exception as ds_err:
                try:
                    from core.logger import log_warning
                    log_warning(u"Fehler beim Einbinden des Datenblattes {}: {}".format(ds_path, ds_err))
                except Exception:
                    pass

        if not pdf_path:
            pdf_path = os.path.join(tmp_dir, "multi_room_final_{}.pdf".format(pid))

        tmp_out_pdf = os.path.join(tmp_dir, "final_merged_{}.pdf".format(pid))
        with open(tmp_out_pdf, "wb") as f_out:
            final_writer.write(f_out)
    finally:
        for fh in open_file_handles:
            try:
                fh.close()
            except Exception:
                pass

    try:
        shutil.copyfile(tmp_out_pdf, pdf_path)
    except Exception:
        base, ext = os.path.splitext(pdf_path)
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        alt_path = u"{}_{}{}".format(base, ts, ext)
        try:
            shutil.copyfile(tmp_out_pdf, alt_path)
            pdf_path = alt_path
        except Exception:
            pdf_path = tmp_out_pdf

    for p in (tmp_html_path, tmp_main_pdf):
        try:
            if os.path.exists(p):
                os.remove(p)
        except Exception:
            pass

    return pdf_path

