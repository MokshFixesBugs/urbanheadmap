"""Publication-grade vector PDF report generator for Urban Heat Island assessments.

Builds a clean, Swiss-editorial multi-page A4 PDF report using ReportLab Platypus,
pure-vector ReportLab graphics charts, Pillow-composited spatial thermal maps,
and evidence-grounded humanized narrative.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import io
import logging
import math
import re
import unicodedata
from typing import Any, Optional
from xml.sax.saxutils import escape as xml_escape

import httpx
from PIL import Image, ImageDraw
from reportlab.graphics.shapes import (
    Circle,
    Drawing,
    Line,
    PolyLine,
    Rect,
    String,
    Wedge,
)
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Image as RLImage,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.services.analytics import LST_PALETTE, haversine_km
from app.services.mitigation_engine import simulate_mitigation
from app.services.report_narrative import build_report_narrative, strip_emojis
from app.services.satellite.fallback_provider import render_fallback_tile_png

logger = logging.getLogger("uhi.pdf_report")

# ── Page Geometry (A4: 210 x 297 mm) ──
PAGE_W, PAGE_H = A4
MARGIN_L = 17 * mm
MARGIN_R = 17 * mm
MARGIN_T = 20 * mm
MARGIN_B = 18 * mm
CONTENT_W = PAGE_W - MARGIN_L - MARGIN_R  # 176 mm (~498.9 pt)

# ── Print-First Editorial Palette ──
INK_NAVY = colors.HexColor("#0F172A")
INK_BODY = colors.HexColor("#334155")
INK_MUTED = colors.HexColor("#64748B")
RULE_LIGHT = colors.HexColor("#E2E8F0")
RULE_MED = colors.HexColor("#CBD5E1")
SURFACE_TINT = colors.HexColor("#F8FAFC")
SURFACE_ALT = colors.HexColor("#F1F5F9")

HEAT_CRIT = colors.HexColor("#B91C1C")
HEAT_HIGH = colors.HexColor("#C2410C")
HEAT_WARM = colors.HexColor("#D97706")
COOL_BLUE = colors.HexColor("#0369A1")
COOL_TEAL = colors.HexColor("#0284C7")
VEG_GREEN = colors.HexColor("#047857")
VEG_EMERALD = colors.HexColor("#059669")
AMBER_BG = colors.HexColor("#FFFBEB")
AMBER_BORDER = colors.HexColor("#D97706")
AMBER_INK = colors.HexColor("#92400E")
RED_BG = colors.HexColor("#FEF2F2")
BLUE_BG = colors.HexColor("#F0F9FF")
GREEN_BG = colors.HexColor("#ECFDF5")

_LIGHT_BASEMAP_URL = (
    "https://server.arcgisonline.com/ArcGIS/rest/services/"
    "Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}"
)

_UNICODE_SUBS = str.maketrans(
    {
        "\u2265": ">=",
        "\u2264": "<=",
        "\u2192": " to ",
        "\u2190": "<-",
        "\u0394": "Delta",
        "\u2082": "2",
        "\u2212": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u00a0": " ",
    }
)


def _pdf_safe(text: Any) -> str:
    """Sanitize arbitrary text for ReportLab Type-1 Helvetica (WinAnsi/cp1252)."""
    if text is None:
        return ""
    s = strip_emojis(str(text)).translate(_UNICODE_SUBS)
    out: list[str] = []
    for ch in s:
        try:
            ch.encode("cp1252")
            out.append(ch)
        except UnicodeEncodeError:
            decomposed = unicodedata.normalize("NFKD", ch)
            ascii_fallback = decomposed.encode("ascii", "ignore").decode("ascii")
            if ascii_fallback:
                out.append(ascii_fallback)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def _p_xml(text: Any, subscript_co2: bool = True) -> str:
    """Escape text for ReportLab Paragraph XML markup."""
    escaped = xml_escape(_pdf_safe(text))
    if subscript_co2:
        escaped = re.sub(r"\bCO2\b", "CO<sub>2</sub>", escaped)
    return escaped


def _severity_color(uhi: float) -> colors.Color:
    if uhi < 0.0:
        return COOL_BLUE
    if uhi > 5.0:
        return HEAT_CRIT
    if uhi >= 3.0:
        return HEAT_HIGH
    return VEG_GREEN


def _risk_colors(risk: str) -> tuple[colors.Color, colors.Color]:
    r = (risk or "MODERATE").upper()
    if r == "CRITICAL":
        return RED_BG, HEAT_CRIT
    if r == "HIGH":
        return colors.HexColor("#FFF7ED"), HEAT_HIGH
    if r == "LOW":
        return BLUE_BG, COOL_BLUE
    return AMBER_BG, AMBER_INK


def _lst_bar_color(lst: float) -> colors.Color:
    if lst > 45.0:
        return HEAT_CRIT
    if lst > 40.0:
        return HEAT_HIGH
    if lst > 36.0:
        return HEAT_WARM
    if lst > 32.0:
        return colors.HexColor("#65A30D")
    return COOL_TEAL


def _ndvi_dot_color(ndvi: float) -> colors.Color:
    if ndvi < 0.05:
        return HEAT_CRIT
    if ndvi < 0.18:
        return HEAT_HIGH
    if ndvi < 0.30:
        return HEAT_WARM
    if ndvi < 0.45:
        return colors.HexColor("#65A30D")
    return VEG_EMERALD


# ── Typography Styles ──
def _build_styles() -> dict[str, ParagraphStyle]:
    return {
        "kicker": ParagraphStyle(
            "kicker",
            fontName="Helvetica-Bold",
            fontSize=7.5,
            leading=10,
            textColor=COOL_BLUE,
            spaceAfter=3,
        ),
        "title": ParagraphStyle(
            "title",
            fontName="Helvetica-Bold",
            fontSize=19,
            leading=23,
            textColor=INK_NAVY,
            spaceAfter=3,
        ),
        "subtitle": ParagraphStyle(
            "subtitle",
            fontName="Helvetica",
            fontSize=8.5,
            leading=12,
            textColor=INK_MUTED,
        ),
        "section": ParagraphStyle(
            "section",
            fontName="Helvetica-Bold",
            fontSize=11.5,
            leading=15,
            textColor=INK_NAVY,
            spaceBefore=8,
            spaceAfter=4,
            keepWithNext=True,
        ),
        "subsection": ParagraphStyle(
            "subsection",
            fontName="Helvetica-Bold",
            fontSize=9.5,
            leading=13,
            textColor=INK_NAVY,
            spaceBefore=6,
            spaceAfter=3,
            keepWithNext=True,
        ),
        "body": ParagraphStyle(
            "body",
            fontName="Helvetica",
            fontSize=8.8,
            leading=13.2,
            textColor=INK_BODY,
            spaceAfter=5,
        ),
        "body_sm": ParagraphStyle(
            "body_sm",
            fontName="Helvetica",
            fontSize=8.0,
            leading=11.5,
            textColor=INK_BODY,
        ),
        "caption": ParagraphStyle(
            "caption",
            fontName="Helvetica-Oblique",
            fontSize=7.4,
            leading=10,
            textColor=INK_MUTED,
            spaceBefore=3,
            spaceAfter=6,
        ),
        "notice": ParagraphStyle(
            "notice",
            fontName="Helvetica",
            fontSize=7.8,
            leading=11.2,
            textColor=AMBER_INK,
        ),
        "th": ParagraphStyle(
            "th",
            fontName="Helvetica-Bold",
            fontSize=7.4,
            leading=9.5,
            textColor=colors.white,
        ),
        "th_r": ParagraphStyle(
            "th_r",
            fontName="Helvetica-Bold",
            fontSize=7.4,
            leading=9.5,
            textColor=colors.white,
            alignment=TA_RIGHT,
        ),
        "td": ParagraphStyle(
            "td",
            fontName="Helvetica",
            fontSize=7.6,
            leading=10.2,
            textColor=INK_BODY,
        ),
        "td_b": ParagraphStyle(
            "td_b",
            fontName="Helvetica-Bold",
            fontSize=7.6,
            leading=10.2,
            textColor=INK_NAVY,
        ),
        "td_r": ParagraphStyle(
            "td_r",
            fontName="Helvetica",
            fontSize=7.6,
            leading=10.2,
            textColor=INK_BODY,
            alignment=TA_RIGHT,
        ),
        "td_rb": ParagraphStyle(
            "td_rb",
            fontName="Helvetica-Bold",
            fontSize=7.6,
            leading=10.2,
            textColor=INK_NAVY,
            alignment=TA_RIGHT,
        ),
        "mono_sm": ParagraphStyle(
            "mono_sm",
            fontName="Courier",
            fontSize=7.2,
            leading=9.5,
            textColor=INK_MUTED,
        ),
        "kpi_lbl": ParagraphStyle(
            "kpi_lbl",
            fontName="Helvetica-Bold",
            fontSize=6.7,
            leading=8.5,
            textColor=INK_MUTED,
        ),
        "kpi_val": ParagraphStyle(
            "kpi_val",
            fontName="Helvetica-Bold",
            fontSize=13.5,
            leading=16.5,
            textColor=INK_NAVY,
        ),
        "kpi_sub": ParagraphStyle(
            "kpi_sub",
            fontName="Helvetica",
            fontSize=6.9,
            leading=9.2,
            textColor=INK_MUTED,
        ),
        "bullet": ParagraphStyle(
            "bullet",
            fontName="Helvetica",
            fontSize=7.8,
            leading=11.0,
            textColor=INK_BODY,
            leftIndent=8,
            firstLineIndent=-6,
            spaceAfter=2.5,
        ),
        "card_title": ParagraphStyle(
            "card_title",
            fontName="Helvetica-Bold",
            fontSize=8.8,
            leading=11.5,
            textColor=INK_NAVY,
        ),
        "card_meta": ParagraphStyle(
            "card_meta",
            fontName="Helvetica",
            fontSize=7.2,
            leading=9.5,
            textColor=INK_MUTED,
        ),
        "col_head": ParagraphStyle(
            "col_head",
            fontName="Helvetica-Bold",
            fontSize=7.2,
            leading=9.5,
            textColor=COOL_BLUE,
            spaceAfter=2,
        ),
    }


# ── Two-Pass Page Canvas (Running Header & Page X of Y Footer) ──
def _make_numbered_canvas(short_city: str, report_date: str, mode_label: str):
    safe_city = _pdf_safe(short_city)
    safe_date = _pdf_safe(report_date)
    safe_mode = _pdf_safe(mode_label)

    class _ReportCanvas(canvas.Canvas):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._saved_page_states: list[dict[str, Any]] = []

        def showPage(self):
            self._saved_page_states.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total_pages = len(self._saved_page_states)
            for idx, state in enumerate(self._saved_page_states, start=1):
                self.__dict__.update(state)
                self._draw_chrome(idx, total_pages)
                super().showPage()
            super().save()

        def _draw_chrome(self, page_num: int, total_pages: int):
            self.saveState()
            # Top running header on pages 2+
            if page_num > 1:
                y_hdr = PAGE_H - 12.5 * mm
                self.setStrokeColor(RULE_LIGHT)
                self.setLineWidth(0.6)
                self.line(MARGIN_L, y_hdr - 2.5 * mm, PAGE_W - MARGIN_R, y_hdr - 2.5 * mm)
                self.setFont("Helvetica-Bold", 7.4)
                self.setFillColor(INK_NAVY)
                self.drawString(MARGIN_L, y_hdr, f"{safe_city}  |  Urban Heat Island Assessment")
                self.setFont("Helvetica", 7.2)
                self.setFillColor(INK_MUTED)
                self.drawRightString(PAGE_W - MARGIN_R, y_hdr, f"{safe_mode}  |  {safe_date}")

            # Bottom running footer on all pages
            y_ftr = 11.5 * mm
            self.setStrokeColor(RULE_MED)
            self.setLineWidth(0.5)
            self.line(MARGIN_L, y_ftr + 3.5 * mm, PAGE_W - MARGIN_R, y_ftr + 3.5 * mm)
            self.setFont("Helvetica", 7.0)
            self.setFillColor(INK_MUTED)
            self.drawString(
                MARGIN_L,
                y_ftr,
                "Urban Heat Island Intelligence Platform v2.0  |  Landsat 8+9 C2 L2, WorldCover, MODIS, GHSL & Open-Meteo",
            )
            self.setFont("Helvetica-Bold", 7.2)
            self.setFillColor(INK_NAVY)
            self.drawRightString(PAGE_W - MARGIN_R, y_ftr, f"Page {page_num} of {total_pages}")
            self.restoreState()

    return _ReportCanvas


# ── Slippy Tile Math & High-Resolution Spatial Map Compositor ──
def _lat_lng_to_tile_xy(lat: float, lng: float, z: int) -> tuple[float, float]:
    lat_c = max(-85.0511, min(85.0511, float(lat)))
    n = 2.0 ** z
    x = (float(lng) + 180.0) / 360.0 * n
    rad = math.radians(lat_c)
    y = (1.0 - math.asinh(math.tan(rad)) / math.pi) / 2.0 * n
    return x, y


def _choose_map_zoom(bbox: list[float], target_tiles: float = 3.2) -> int:
    south, west, north, east = [float(v) for v in bbox]
    best_z = 11
    for z in range(13, 8, -1):
        x0, y0 = _lat_lng_to_tile_xy(north, west, z)
        x1, y1 = _lat_lng_to_tile_xy(south, east, z)
        span = max(abs(x1 - x0), abs(y1 - y0))
        best_z = z
        if span <= target_tiles:
            break
    return best_z


def _fetch_tile_image(client: httpx.Client, url: str) -> Optional[Image.Image]:
    try:
        resp = client.get(url)
        if resp.status_code == 200 and resp.content:
            return Image.open(io.BytesIO(resp.content)).convert("RGBA")
    except Exception:
        return None
    return None


def _build_local_tile_meta(analysis: dict[str, Any]) -> dict[str, Any]:
    tvis = analysis.get("tile_vis") or {}
    return {
        "lat": float(analysis["lat"]),
        "lng": float(analysis["lng"]),
        "bbox": [float(v) for v in analysis["bbox"]],
        "urban_lst": float(analysis["urban_lst"]),
        "rural_lst": float(analysis["rural_lst"]),
        "hotspots": analysis.get("hotspots") or [],
        "lst_min": float(tvis.get("lst_min", 24.0)),
        "lst_max": float(tvis.get("lst_max", 48.0)),
        "night_min": tvis.get("night_min"),
        "night_max": tvis.get("night_max"),
        "decade_delta_c": float(tvis.get("decade_delta_c", 0.85)),
    }


def _render_spatial_map_png(
    analysis: dict[str, Any],
    layer: str = "lst",
    *,
    width_px: int = 680,
    height_px: int = 440,
    show_hotspots: bool = True,
    fetch_remote_tiles: bool = True,
) -> bytes:
    """Composite a crisp cartographic thermal map PNG with optional numbered hotspots."""
    bbox = [float(v) for v in (analysis.get("bbox") or [18.9, 72.75, 19.25, 73.0])]
    south, west, north, east = bbox
    lat_span = max(0.02, north - south)
    lng_span = max(0.02, east - west)

    # Pad study extent slightly and align aspect ratio to target output frame
    pad_lat = lat_span * 0.14
    pad_lng = lng_span * 0.14
    view_s, view_n = south - pad_lat, north + pad_lat
    view_w, view_e = west - pad_lng, east + pad_lng

    z = _choose_map_zoom([view_s, view_w, view_n, view_e], target_tiles=3.0)
    tx0_f, ty0_f = _lat_lng_to_tile_xy(view_n, view_w, z)
    tx1_f, ty1_f = _lat_lng_to_tile_xy(view_s, view_e, z)

    # Adjust Mercator view box to match target aspect ratio without stretching
    cx_f = (tx0_f + tx1_f) / 2.0
    cy_f = (ty0_f + ty1_f) / 2.0
    span_x = max(0.25, tx1_f - tx0_f)
    span_y = max(0.25, ty1_f - ty0_f)
    target_ratio = width_px / float(height_px)
    if span_x / span_y < target_ratio:
        span_x = span_y * target_ratio
    else:
        span_y = span_x / target_ratio
    tx0_f, tx1_f = cx_f - span_x / 2.0, cx_f + span_x / 2.0
    ty0_f, ty1_f = cy_f - span_y / 2.0, cy_f + span_y / 2.0

    max_tile = (1 << z) - 1
    ix0 = max(0, int(math.floor(tx0_f)))
    ix1 = min(max_tile, int(math.floor(tx1_f)))
    iy0 = max(0, int(math.floor(ty0_f)))
    iy1 = min(max_tile, int(math.floor(ty1_f)))

    # Cap tile grid to keep generation fast
    if (ix1 - ix0 + 1) * (iy1 - iy0 + 1) > 25:
        ix1 = min(ix1, ix0 + 4)
        iy1 = min(iy1, iy0 + 4)

    tile_size = 256
    cols = max(1, ix1 - ix0 + 1)
    rows = max(1, iy1 - iy0 + 1)
    mosaic = Image.new("RGBA", (cols * tile_size, rows * tile_size), (238, 242, 247, 255))

    tile_urls = analysis.get("tile_urls") or {}
    layer_url_map = {
        "lst": tile_urls.get("lst_tile_url"),
        "before": tile_urls.get("before_tile_url"),
        "after": tile_urls.get("after_tile_url") or tile_urls.get("lst_tile_url"),
    }
    remote_thermal_tpl = layer_url_map.get(layer)
    use_remote_thermal = bool(
        fetch_remote_tiles
        and remote_thermal_tpl
        and str(remote_thermal_tpl).startswith(("http://", "https://"))
    )

    local_meta = _build_local_tile_meta(analysis)
    coords = [(tx, ty) for ty in range(iy0, iy1 + 1) for tx in range(ix0, ix1 + 1)]

    # 1) Fetch subtle light basemap (if remote allowed)
    base_tiles: dict[tuple[int, int], Optional[Image.Image]] = {}
    thermal_tiles: dict[tuple[int, int], Optional[Image.Image]] = {}

    if fetch_remote_tiles:
        try:
            with httpx.Client(
                timeout=httpx.Timeout(4.5, connect=2.5),
                follow_redirects=True,
                headers={"User-Agent": "UrbanHeatIntelligence/2.0"},
            ) as client:
                with ThreadPoolExecutor(max_workers=6) as pool:
                    base_futs = {
                        (tx, ty): pool.submit(
                            _fetch_tile_image,
                            client,
                            _LIGHT_BASEMAP_URL.format(z=z, x=tx, y=ty),
                        )
                        for tx, ty in coords
                    }
                    therm_futs = {}
                    if use_remote_thermal:
                        therm_futs = {
                            (tx, ty): pool.submit(
                                _fetch_tile_image,
                                client,
                                str(remote_thermal_tpl)
                                .replace("{z}", str(z))
                                .replace("{x}", str(tx))
                                .replace("{y}", str(ty)),
                            )
                            for tx, ty in coords
                        }
                    for key, fut in base_futs.items():
                        base_tiles[key] = fut.result()
                    for key, fut in therm_futs.items():
                        thermal_tiles[key] = fut.result()
        except Exception as exc:
            logger.debug("Remote tile fetch skipped/failed for PDF map: %s", exc)

    has_any_remote_thermal = any(img is not None for img in thermal_tiles.values())

    for tx, ty in coords:
        ox = (tx - ix0) * tile_size
        oy = (ty - iy0) * tile_size
        base_img = base_tiles.get((tx, ty))
        if base_img is not None:
            if base_img.size != (tile_size, tile_size):
                base_img = base_img.resize((tile_size, tile_size), Image.Resampling.BILINEAR)
            mosaic.paste(base_img, (ox, oy))

        therm_img = thermal_tiles.get((tx, ty)) if has_any_remote_thermal else None
        if therm_img is None:
            raw_png = render_fallback_tile_png(local_meta, layer, z, tx, ty, size=128)
            therm_img = Image.open(io.BytesIO(raw_png)).convert("RGBA")
        if therm_img.size != (tile_size, tile_size):
            therm_img = therm_img.resize((tile_size, tile_size), Image.Resampling.BILINEAR)

        # Blend thermal overlay cleanly at ~82% opacity so streets/coastlines peek through
        r, g, b, a = therm_img.split()
        a = a.point(lambda p: int(p * 0.82))
        therm_blended = Image.merge("RGBA", (r, g, b, a))
        mosaic.alpha_composite(therm_blended, (ox, oy))

    # Crop accurately to the aspect-matched Mercator view window
    px0 = (tx0_f - ix0) * tile_size
    py0 = (ty0_f - iy0) * tile_size
    px1 = (tx1_f - ix0) * tile_size
    py1 = (ty1_f - iy0) * tile_size

    crop_box = (
        max(0, int(round(px0))),
        max(0, int(round(py0))),
        min(mosaic.width, max(int(round(px0)) + 4, int(round(px1)))),
        min(mosaic.height, max(int(round(py0)) + 4, int(round(py1)))),
    )
    cropped = mosaic.crop(crop_box).resize((width_px, height_px), Image.Resampling.LANCZOS).convert("RGB")
    draw = ImageDraw.Draw(cropped)

    def _geo_to_px(lat_v: float, lng_v: float) -> tuple[float, float]:
        gx, gy = _lat_lng_to_tile_xy(lat_v, lng_v, z)
        rx = (gx - tx0_f) / max(1e-6, tx1_f - tx0_f) * width_px
        ry = (gy - ty0_f) / max(1e-6, ty1_f - ty0_f) * height_px
        return rx, ry

    # Subtle dashed/thin study bounding box outline
    bx0, by0 = _geo_to_px(north, west)
    bx1, by1 = _geo_to_px(south, east)
    draw.rectangle([bx0, by0, bx1, by1], outline=(15, 23, 42), width=2)

    # Draw numbered priority hotspot callouts
    if show_hotspots:
        hotspots = (analysis.get("hotspots") or [])[:8]
        for idx, h in enumerate(hotspots, start=1):
            hx, hy = _geo_to_px(float(h["lat"]), float(h["lng"]))
            if 10 <= hx <= width_px - 10 and 10 <= hy <= height_px - 10:
                rad = 11
                draw.ellipse(
                    [hx - rad - 2, hy - rad - 2, hx + rad + 2, hy + rad + 2],
                    fill=(255, 255, 255),
                )
                draw.ellipse(
                    [hx - rad, hy - rad, hx + rad, hy + rad],
                    fill=(185, 28, 28),
                    outline=(15, 23, 42),
                    width=1,
                )
                label = str(idx)
                tw = len(label) * 6
                draw.text((hx - tw / 2, hy - 5), label, fill=(255, 255, 255))

    # Crisp north badge (top-right)
    nx, ny = width_px - 24, 24
    draw.ellipse([nx - 14, ny - 14, nx + 14, ny + 14], fill=(255, 255, 255), outline=(100, 116, 139), width=1)
    draw.polygon([(nx, ny - 10), (nx - 4, ny - 1), (nx, ny - 3), (nx + 4, ny - 1)], fill=(15, 23, 42))
    draw.text((nx - 3, ny + 1), "N", fill=(15, 23, 42))

    # Scale bar (bottom-left)
    km_across = max(1.0, haversine_km(float(analysis["lat"]), view_w, float(analysis["lat"]), view_e))
    raw_km = km_across * 0.22
    nice_steps = [1, 2, 5, 10, 20, 25, 50]
    scale_km = min(nice_steps, key=lambda s: abs(s - raw_km))
    bar_px = max(36, min(140, int(round((scale_km / km_across) * width_px))))
    sx, sy = 14, height_px - 24
    draw.rectangle([sx - 6, sy - 10, sx + bar_px + 34, sy + 14], fill=(255, 255, 255), outline=(148, 163, 184), width=1)
    draw.rectangle([sx, sy + 2, sx + bar_px, sy + 7], fill=(15, 23, 42))
    draw.text((sx + bar_px + 5, sy - 2), f"{scale_km} km", fill=(15, 23, 42))

    # Outer clean frame border
    draw.rectangle([0, 0, width_px - 1, height_px - 1], outline=(148, 163, 184), width=2)

    out = io.BytesIO()
    cropped.save(out, format="PNG", optimize=True)
    return out.getvalue()


# ── Pure-Vector ReportLab Charts ──
def _make_color_ramp_bar(width: float, lst_min: float, lst_max: float, palette: list[str]) -> Drawing:
    """Calibrated horizontal thermal legend bar."""
    h = 18
    d = Drawing(width, h)
    pal = palette or LST_PALETTE
    bar_x = 34
    bar_w = max(60, width - 68)
    bar_y = 6
    bar_h = 7
    steps = 40

    def _hex_rgb(hx: str) -> tuple[float, float, float]:
        s = hx.lstrip("#")
        return int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0

    rgbs = [_hex_rgb(c) for c in pal]
    seg_w = bar_w / steps
    for i in range(steps):
        t = i / max(1, steps - 1) * (len(rgbs) - 1)
        idx = min(len(rgbs) - 2, int(t))
        frac = t - idx
        c0, c1 = rgbs[idx], rgbs[idx + 1]
        col = colors.Color(
            c0[0] + (c1[0] - c0[0]) * frac,
            c0[1] + (c1[1] - c0[1]) * frac,
            c0[2] + (c1[2] - c0[2]) * frac,
        )
        d.add(Rect(bar_x + i * seg_w, bar_y, seg_w + 0.4, bar_h, fillColor=col, strokeColor=None))

    d.add(Rect(bar_x, bar_y, bar_w, bar_h, fillColor=None, strokeColor=RULE_MED, strokeWidth=0.5))
    d.add(String(bar_x - 3, bar_y + 0.5, f"{lst_min:.1f}°C", fontName="Helvetica-Bold", fontSize=6.8, fillColor=COOL_BLUE, textAnchor="end"))
    d.add(String(bar_x + bar_w + 3, bar_y + 0.5, f"{lst_max:.1f}°C", fontName="Helvetica-Bold", fontSize=6.8, fillColor=HEAT_CRIT, textAnchor="start"))
    mid = (lst_min + lst_max) / 2.0
    d.add(String(bar_x + bar_w / 2.0, bar_y - 6.5, f"{mid:.1f}°C", fontName="Helvetica", fontSize=6.2, fillColor=INK_MUTED, textAnchor="middle"))
    return d


def _make_trend_chart(trend_points: list[dict[str, Any]], width: float = CONTENT_W, height: float = 152) -> Drawing:
    """Vector multi-year Urban / Peri-Urban / Green Canopy LST line chart."""
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, fillColor=SURFACE_TINT, strokeColor=RULE_LIGHT, strokeWidth=0.6, rx=4, ry=4))

    valid = [p for p in trend_points if p.get("urban") is not None]
    if len(valid) < 2:
        d.add(String(width / 2, height / 2, "Insufficient multi-year observations to plot trend.", fontName="Helvetica", fontSize=8.5, fillColor=INK_MUTED, textAnchor="middle"))
        return d

    ml, mr, mt, mb = 36, 16, 24, 24
    pw, ph = width - ml - mr, height - mt - mb

    all_vals: list[float] = []
    for p in valid:
        for k in ("urban", "suburban", "green"):
            if p.get(k) is not None:
                all_vals.append(float(p[k]))
    vmin = math.floor(min(all_vals) - 1.0)
    vmax = math.ceil(max(all_vals) + 1.0)
    if vmax - vmin < 4:
        vmax = vmin + 4

    years = [int(p["year"]) for p in valid]
    ymin_yr, ymax_yr = min(years), max(years)
    yr_span = max(1, ymax_yr - ymin_yr)

    def _x(yr: int) -> float:
        return ml + ((yr - ymin_yr) / yr_span) * pw

    def _y(val: float) -> float:
        return mb + ((val - vmin) / (vmax - vmin)) * ph

    # Legend row at top
    series_meta = [
        ("urban", "Urban Built-up", HEAT_CRIT),
        ("suburban", "Peri-Urban / Cropland", HEAT_WARM),
        ("green", "Green Canopy", VEG_EMERALD),
    ]
    lx = ml
    ly = height - 13
    for _k, lbl, col in series_meta:
        d.add(Line(lx, ly + 2.5, lx + 12, ly + 2.5, strokeColor=col, strokeWidth=2.0))
        d.add(Circle(lx + 6, ly + 2.5, 2.0, fillColor=col, strokeColor=col))
        d.add(String(lx + 16, ly, lbl, fontName="Helvetica-Bold", fontSize=7.0, fillColor=INK_BODY))
        lx += len(lbl) * 4.3 + 28

    # Horizontal gridlines & Y ticks
    ticks = 4
    for i in range(ticks + 1):
        val = vmin + (vmax - vmin) * (i / ticks)
        yy = _y(val)
        d.add(Line(ml, yy, ml + pw, yy, strokeColor=RULE_LIGHT, strokeWidth=0.6, strokeDashArray=[2, 2]))
        d.add(String(ml - 5, yy - 2.5, f"{val:.0f}°C", fontName="Helvetica", fontSize=6.8, fillColor=INK_MUTED, textAnchor="end"))

    # Axes
    d.add(Line(ml, mb, ml + pw, mb, strokeColor=RULE_MED, strokeWidth=0.8))
    d.add(Line(ml, mb, ml, mb + ph, strokeColor=RULE_MED, strokeWidth=0.8))

    # Year ticks
    step = 1 if len(valid) <= 8 else 2
    for idx, p in enumerate(valid):
        if idx % step == 0 or idx == len(valid) - 1:
            xx = _x(int(p["year"]))
            d.add(Line(xx, mb, xx, mb - 3, strokeColor=RULE_MED, strokeWidth=0.6))
            d.add(String(xx, mb - 11, str(p["year"]), fontName="Helvetica", fontSize=6.8, fillColor=INK_MUTED, textAnchor="middle"))

    # Plot series
    suburban_by_idx = {
        idx: float(p["suburban"])
        for idx, p in enumerate(valid)
        if p.get("suburban") is not None
    }
    for key, _lbl, col in series_meta:
        pts: list[float] = []
        coords_list: list[tuple[int, float, float, float]] = []
        for idx, p in enumerate(valid):
            if p.get(key) is not None:
                xx, yy = _x(int(p["year"])), _y(float(p[key]))
                pts.extend([xx, yy])
                coords_list.append((idx, xx, yy, float(p[key])))
        if len(pts) >= 4:
            d.add(PolyLine(pts, strokeColor=col, strokeWidth=1.8))
        for pos_i, (orig_idx, xx, yy, val) in enumerate(coords_list):
            d.add(Circle(xx, yy, 2.2, fillColor=colors.white, strokeColor=col, strokeWidth=1.2))
            if key == "urban" and (pos_i == 0 or pos_i == len(coords_list) - 1):
                sub_v = suburban_by_idx.get(orig_idx)
                place_below = sub_v is not None and sub_v >= val
                lbl_y = yy - 10 if place_below else yy + 5
                anchor = "start" if pos_i == 0 else "end"
                d.add(String(xx, lbl_y, f"{val:.1f}°", fontName="Helvetica-Bold", fontSize=6.6, fillColor=col, textAnchor=anchor))

    return d


def _make_seasonal_chart(seasons: list[dict[str, Any]], width: float = CONTENT_W, height: float = 132) -> Drawing:
    """Vector grouped bar chart of seasonal Urban vs. Rural LST."""
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, fillColor=SURFACE_TINT, strokeColor=RULE_LIGHT, strokeWidth=0.6, rx=4, ry=4))

    if not seasons:
        d.add(String(width / 2, height / 2, "Seasonal data unavailable.", fontName="Helvetica", fontSize=8.5, fillColor=INK_MUTED, textAnchor="middle"))
        return d

    ml, mr, mt, mb = 36, 14, 24, 24
    pw, ph = width - ml - mr, height - mt - mb

    vals = [float(s[k]) for s in seasons for k in ("lst", "rural_lst") if s.get(k) is not None]
    if not vals:
        d.add(String(width / 2, height / 2, "No clear seasonal observations available.", fontName="Helvetica", fontSize=8.5, fillColor=INK_MUTED, textAnchor="middle"))
        return d

    vmin = max(0.0, math.floor(min(vals) - 4.0))
    vmax = math.ceil(max(vals) + 3.0)
    if vmax - vmin < 6:
        vmax = vmin + 6

    def _y(val: float) -> float:
        return mb + ((val - vmin) / (vmax - vmin)) * ph

    # Legend
    ly = height - 13
    d.add(Rect(ml, ly, 8, 6, fillColor=HEAT_HIGH, strokeColor=None))
    d.add(String(ml + 12, ly + 0.5, "Urban LST (°C)", fontName="Helvetica-Bold", fontSize=7.0, fillColor=INK_BODY))
    d.add(Rect(ml + 92, ly, 8, 6, fillColor=COOL_TEAL, strokeColor=None))
    d.add(String(ml + 104, ly + 0.5, "Rural Baseline LST (°C)", fontName="Helvetica-Bold", fontSize=7.0, fillColor=INK_BODY))

    # Gridlines
    for i in range(4):
        v = vmin + (vmax - vmin) * (i / 3.0)
        yy = _y(v)
        d.add(Line(ml, yy, ml + pw, yy, strokeColor=RULE_LIGHT, strokeWidth=0.6, strokeDashArray=[2, 2]))
        d.add(String(ml - 5, yy - 2.5, f"{v:.0f}°C", fontName="Helvetica", fontSize=6.8, fillColor=INK_MUTED, textAnchor="end"))

    d.add(Line(ml, mb, ml + pw, mb, strokeColor=RULE_MED, strokeWidth=0.8))

    group_w = pw / len(seasons)
    bar_w = min(24.0, group_w * 0.28)
    gap = 4.0

    for idx, s in enumerate(seasons):
        gx = ml + idx * group_w + group_w / 2.0
        d.add(String(gx, mb - 12, _pdf_safe(s.get("season", "")), fontName="Helvetica-Bold", fontSize=7.4, fillColor=INK_NAVY, textAnchor="middle"))

        u_lst = s.get("lst")
        r_lst = s.get("rural_lst")
        if u_lst is not None:
            bh = max(2.0, _y(float(u_lst)) - mb)
            bx = gx - bar_w - gap / 2.0
            d.add(Rect(bx, mb, bar_w, bh, fillColor=HEAT_HIGH, strokeColor=None))
            d.add(String(bx + bar_w / 2.0, mb + bh + 3, f"{float(u_lst):.1f}°", fontName="Helvetica-Bold", fontSize=6.6, fillColor=HEAT_HIGH, textAnchor="middle"))
        else:
            d.add(String(gx, mb + 10, "N/A", fontName="Helvetica-Oblique", fontSize=7.0, fillColor=INK_MUTED, textAnchor="middle"))

        if r_lst is not None:
            bh = max(2.0, _y(float(r_lst)) - mb)
            bx = gx + gap / 2.0
            d.add(Rect(bx, mb, bar_w, bh, fillColor=COOL_TEAL, strokeColor=None))
            d.add(String(bx + bar_w / 2.0, mb + bh + 3, f"{float(r_lst):.1f}°", fontName="Helvetica", fontSize=6.4, fillColor=COOL_BLUE, textAnchor="middle"))

    return d


def _make_zone_chart(zone_stats: dict[str, Any], width: float = 250, height: float = 152) -> Drawing:
    """Horizontal ranked vector bar chart for structural zone LST."""
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, fillColor=SURFACE_TINT, strokeColor=RULE_LIGHT, strokeWidth=0.6, rx=4, ry=4))

    rows = [
        (name, float(v["lst"]), v.get("ndvi"))
        for name, v in (zone_stats or {}).items()
        if isinstance(v, dict) and v.get("lst") is not None
    ]
    rows.sort(key=lambda r: r[1], reverse=True)
    if not rows:
        d.add(String(width / 2, height / 2, "No zone statistics.", fontName="Helvetica", fontSize=8, fillColor=INK_MUTED, textAnchor="middle"))
        return d

    d.add(String(10, height - 14, "Structural Zone Mean LST (°C)", fontName="Helvetica-Bold", fontSize=8.0, fillColor=INK_NAVY))

    ml, mr, mt, mb = 60, 40, 24, 12
    pw, ph = width - ml - mr, height - mt - mb
    vmin = max(0.0, min(r[1] for r in rows) - 5.0)
    vmax = max(r[1] for r in rows) + 2.0
    if vmax - vmin < 5.0:
        vmax = vmin + 5.0

    row_h = ph / len(rows)
    bar_h = min(13.0, row_h * 0.58)
    for idx, (name, lst_v, _ndvi_v) in enumerate(rows):
        cy = height - mt - idx * row_h - row_h / 2.0
        bw = max(6.0, ((lst_v - vmin) / (vmax - vmin)) * pw)
        col = _lst_bar_color(lst_v)
        d.add(String(ml - 5, cy - 2.6, _pdf_safe(name), fontName="Helvetica-Bold", fontSize=7.2, fillColor=INK_NAVY, textAnchor="end"))
        d.add(Rect(ml, cy - bar_h / 2.0, pw, bar_h, fillColor=SURFACE_ALT, strokeColor=None, rx=2, ry=2))
        d.add(Rect(ml, cy - bar_h / 2.0, bw, bar_h, fillColor=col, strokeColor=None, rx=2, ry=2))
        d.add(String(width - 6, cy - 2.6, f"{lst_v:.1f}°C", fontName="Helvetica-Bold", fontSize=7.2, fillColor=col, textAnchor="end"))

    return d


def _make_landcover_chart(
    land_cover: dict[str, Any],
    city_area_km2: float,
    width: float = 232,
    height: float = 152,
) -> Drawing:
    """Vector donut chart + legend for ESA WorldCover 10m partition."""
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, fillColor=SURFACE_TINT, strokeColor=RULE_LIGHT, strokeWidth=0.6, rx=4, ry=4))
    d.add(String(10, height - 14, "ESA WorldCover 10 m Partition", fontName="Helvetica-Bold", fontSize=8.0, fillColor=INK_NAVY))

    palette = {
        "Built-up": HEAT_HIGH,
        "Vegetation": VEG_EMERALD,
        "Water": COOL_TEAL,
        "Bare Soil": HEAT_WARM,
        "Mixed": INK_MUTED,
    }
    entries = [
        (k, float(v))
        for k, v in (land_cover or {}).items()
        if v is not None and float(v) > 0
    ]
    total = sum(v for _, v in entries)
    if total <= 0:
        d.add(String(width / 2, height / 2, "No land-cover data.", fontName="Helvetica", fontSize=8, fillColor=INK_MUTED, textAnchor="middle"))
        return d

    cx, cy = 62, 68
    r_out, r_in = 44, 24
    start_ang = 90.0
    for name, val in entries:
        sweep = (val / total) * 360.0
        end_ang = start_ang - sweep
        col = palette.get(name, INK_MUTED)
        d.add(Wedge(cx, cy, r_out, end_ang, start_ang, fillColor=col, strokeColor=SURFACE_TINT, strokeWidth=1.0))
        start_ang = end_ang

    d.add(Circle(cx, cy, r_in, fillColor=SURFACE_TINT, strokeColor=SURFACE_TINT))
    built_pct = float(land_cover.get("Built-up") or 0.0)
    d.add(String(cx, cy + 2, f"{built_pct:.0f}%", fontName="Helvetica-Bold", fontSize=11, fillColor=INK_NAVY, textAnchor="middle"))
    d.add(String(cx, cy - 8, "Built-up", fontName="Helvetica", fontSize=6.4, fillColor=INK_MUTED, textAnchor="middle"))

    # Right-side clean legend
    lx = 118
    ly = height - 38
    for name, val in entries:
        col = palette.get(name, INK_MUTED)
        km2 = city_area_km2 * (val / 100.0) if city_area_km2 > 0 else 0.0
        d.add(Rect(lx, ly + 1, 7, 7, fillColor=col, strokeColor=None, rx=1, ry=1))
        d.add(String(lx + 11, ly + 2, _pdf_safe(name), fontName="Helvetica-Bold", fontSize=7.0, fillColor=INK_NAVY))
        right_txt = f"{val:.1f}% ({km2:.0f} km²)" if km2 > 0 else f"{val:.1f}%"
        d.add(String(width - 8, ly + 2, _pdf_safe(right_txt), fontName="Helvetica", fontSize=6.8, fillColor=INK_MUTED, textAnchor="end"))
        ly -= 19

    return d


def _make_scatter_chart(
    scatter: list[dict[str, Any]],
    regression: dict[str, Any],
    width: float = CONTENT_W,
    height: float = 148,
) -> Drawing:
    """Vector NDVI vs. LST scatter plot with OLS regression trend line."""
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, fillColor=SURFACE_TINT, strokeColor=RULE_LIGHT, strokeWidth=0.6, rx=4, ry=4))

    pts = [
        (float(p["ndvi"]), float(p["lst"]))
        for p in (scatter or [])
        if p.get("ndvi") is not None and p.get("lst") is not None
    ]
    if len(pts) < 3:
        d.add(String(width / 2, height / 2, "Insufficient NDVI-LST pixel samples.", fontName="Helvetica", fontSize=8.5, fillColor=INK_MUTED, textAnchor="middle"))
        return d

    ml, mr, mt, mb = 40, 18, 22, 26
    pw, ph = width - ml - mr, height - mt - mb

    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    xmin = math.floor(min(xs) * 10.0) / 10.0 - 0.05
    xmax = math.ceil(max(xs) * 10.0) / 10.0 + 0.05
    ymin = math.floor(min(ys) - 1.5)
    ymax = math.ceil(max(ys) + 1.5)
    if xmax - xmin < 0.2:
        xmax = xmin + 0.2
    if ymax - ymin < 4.0:
        ymax = ymin + 4.0

    def _x(v: float) -> float:
        return ml + ((v - xmin) / (xmax - xmin)) * pw

    def _y(v: float) -> float:
        return mb + ((v - ymin) / (ymax - ymin)) * ph

    # Stats badge in header
    r_val = regression.get("pearson_r")
    r2_val = regression.get("r_squared")
    slope_01 = regression.get("slope_per_0_1_ndvi")
    n_val = regression.get("sample_count", len(pts))
    stats_str = f"n = {n_val}  |  r = {r_val}  |  R² = {r2_val}  |  Slope = {slope_01}°C per +0.10 NDVI"
    d.add(String(ml, height - 13, _pdf_safe(stats_str), fontName="Helvetica-Bold", fontSize=7.2, fillColor=INK_NAVY))

    # Gridlines & ticks
    for i in range(4):
        yv = ymin + (ymax - ymin) * (i / 3.0)
        yy = _y(yv)
        d.add(Line(ml, yy, ml + pw, yy, strokeColor=RULE_LIGHT, strokeWidth=0.5, strokeDashArray=[2, 2]))
        d.add(String(ml - 5, yy - 2.5, f"{yv:.0f}°C", fontName="Helvetica", fontSize=6.8, fillColor=INK_MUTED, textAnchor="end"))

    for i in range(5):
        xv = xmin + (xmax - xmin) * (i / 4.0)
        xx = _x(xv)
        d.add(Line(xx, mb, xx, mb + ph, strokeColor=RULE_LIGHT, strokeWidth=0.4))
        d.add(String(xx, mb - 10, f"{xv:.2f}", fontName="Helvetica", fontSize=6.6, fillColor=INK_MUTED, textAnchor="middle"))

    d.add(Line(ml, mb, ml + pw, mb, strokeColor=RULE_MED, strokeWidth=0.8))
    d.add(Line(ml, mb, ml, mb + ph, strokeColor=RULE_MED, strokeWidth=0.8))
    d.add(String(ml + pw / 2.0, 5, "Vegetation Index (NDVI)", fontName="Helvetica-Bold", fontSize=6.8, fillColor=INK_MUTED, textAnchor="middle"))

    # Scatter dots
    for ndvi_v, lst_v in pts:
        xx, yy = _x(ndvi_v), _y(lst_v)
        if ml <= xx <= ml + pw and mb <= yy <= mb + ph:
            d.add(Circle(xx, yy, 2.2, fillColor=_ndvi_dot_color(ndvi_v), strokeColor=None))

    # OLS Regression line
    raw_slope = regression.get("slope")
    if raw_slope is None and slope_01 is not None:
        raw_slope = float(slope_01) * 10.0
    intercept = regression.get("intercept")
    if raw_slope is not None and intercept is not None:
        x1, x2 = min(xs), max(xs)
        y1 = float(raw_slope) * x1 + float(intercept)
        y2 = float(raw_slope) * x2 + float(intercept)
        # Clamp inside plot frame
        cy1 = max(ymin, min(ymax, y1))
        cy2 = max(ymin, min(ymax, y2))
        d.add(
            Line(
                _x(x1),
                _y(cy1),
                _x(x2),
                _y(cy2),
                strokeColor=INK_NAVY,
                strokeWidth=1.8,
                strokeDashArray=[5, 3],
            )
        )

    return d


def _make_scenario_chart(
    scenarios: list[dict[str, Any]],
    width: float = CONTENT_W,
    height: float = 96,
) -> Drawing:
    """Horizontal paired cooling-reduction bars (Surface LST vs. 2m Air drop) across scenarios."""
    d = Drawing(width, height)
    d.add(Rect(0, 0, width, height, fillColor=SURFACE_TINT, strokeColor=RULE_LIGHT, strokeWidth=0.6, rx=4, ry=4))
    d.add(
        String(
            10,
            height - 13,
            "Projected Cooling Reduction by Scenario (°C Drop)",
            fontName="Helvetica-Bold",
            fontSize=7.6,
            fillColor=INK_NAVY,
        )
    )
    # Compact legend on top-right
    d.add(Rect(width - 178, height - 14, 7, 6, fillColor=VEG_EMERALD, strokeColor=None))
    d.add(String(width - 168, height - 13, "Surface LST Drop", fontName="Helvetica-Bold", fontSize=6.6, fillColor=INK_BODY))
    d.add(Rect(width - 88, height - 14, 7, 6, fillColor=COOL_TEAL, strokeColor=None))
    d.add(String(width - 78, height - 13, "2 m Air Drop", fontName="Helvetica-Bold", fontSize=6.6, fillColor=INK_BODY))

    actionable = [s for s in scenarios if float(s.get("lst_drop") or 0.0) > 0]
    if not actionable:
        return d

    ml, mr, mt, mb = 104, 108, 22, 8
    pw, ph = width - ml - mr, height - mt - mb
    max_drop = max(max(float(s["lst_drop"]) for s in actionable), 3.0)
    row_h = ph / len(actionable)
    bar_h = min(6.2, row_h * 0.30)

    for idx, s in enumerate(actionable):
        cy = height - mt - idx * row_h - row_h / 2.0
        lst_drop = float(s["lst_drop"])
        air_drop = float(s["air_temp_drop"])
        short_lbl = s.get("short_label") or s["label"].split("(")[0].strip()
        is_custom = bool(s.get("is_custom"))

        w_lst = max(4.0, (lst_drop / max_drop) * pw)
        w_air = max(3.0, (air_drop / max_drop) * pw)

        d.add(
            String(
                ml - 6,
                cy - 2.4,
                _pdf_safe(short_lbl),
                fontName="Helvetica-Bold" if is_custom else "Helvetica",
                fontSize=7.2,
                fillColor=COOL_BLUE if is_custom else INK_NAVY,
                textAnchor="end",
            )
        )
        # Upper bar: Surface LST drop
        d.add(Rect(ml, cy + 0.8, pw, bar_h, fillColor=SURFACE_ALT, strokeColor=None, rx=1.5, ry=1.5))
        d.add(Rect(ml, cy + 0.8, w_lst, bar_h, fillColor=COOL_BLUE if is_custom else VEG_EMERALD, strokeColor=None, rx=1.5, ry=1.5))
        # Lower bar: 2m Air drop
        d.add(Rect(ml, cy - bar_h - 0.8, pw, bar_h, fillColor=SURFACE_ALT, strokeColor=None, rx=1.5, ry=1.5))
        d.add(Rect(ml, cy - bar_h - 0.8, w_air, bar_h, fillColor=COOL_TEAL, strokeColor=None, rx=1.5, ry=1.5))

        annot = f"-{lst_drop:.2f}°C surf  /  -{air_drop:.2f}°C air"
        d.add(
            String(
                ml + pw + 6,
                cy - 2.4,
                _pdf_safe(annot),
                fontName="Helvetica-Bold",
                fontSize=6.8,
                fillColor=COOL_BLUE if is_custom else VEG_GREEN,
            )
        )

    return d


# ── Helpers for Section Headings & Layout Tables ──
def _section_header(num: str, title: str, styles: dict[str, ParagraphStyle]) -> Table:
    """Clean editorial section rule + numbered heading."""
    tbl = Table(
        [[Paragraph(f'<font color="#0369A1">{num}</font>&nbsp;&nbsp;{_p_xml(title)}', styles["section"])]],
        colWidths=[CONTENT_W],
    )
    tbl.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LINEBELOW", (0, 0), (-1, -1), 1.0, INK_NAVY),
            ]
        )
    )
    return tbl


def _build_kpi_strip(analysis: dict[str, Any], styles: dict[str, ParagraphStyle]) -> Table:
    uhi = float(analysis.get("uhi_intensity") or 0.0)
    urban_lst = float(analysis.get("urban_lst") or 0.0)
    rural_lst = float(analysis.get("rural_lst") or 0.0)
    peak_lst = float(analysis.get("peak_lst") or 0.0)
    p90_lst = float(analysis.get("p90_lst") or 0.0)
    avg_ndvi = float(analysis.get("avg_ndvi") or 0.0)
    avg_albedo = float(analysis.get("avg_albedo") or 0.0)
    night_uhi = (analysis.get("diurnal") or {}).get("night_uhi_intensity")
    pop = analysis.get("population_exposure") or {}
    exposed_pop = int(pop.get("exposed_extreme_pop") or 0)
    exposed_pct = float(pop.get("exposed_pct") or 0.0)
    tvis = analysis.get("tile_vis") or {}
    decade_delta = tvis.get("decade_delta_c")
    before_p = tvis.get("before_period") or "2015-17"

    cards = [
        (
            "DAYTIME SUHI",
            f"{uhi:+.2f}°C",
            f"Urb {urban_lst:.1f}° / Rur {rural_lst:.1f}°",
            _severity_color(uhi),
        ),
        (
            "NIGHT SUHI (MODIS)",
            f"{float(night_uhi):+.2f}°C" if night_uhi is not None else "N/A",
            "Nocturnal retention",
            HEAT_HIGH if (night_uhi is not None and float(night_uhi) > 3.0) else COOL_BLUE,
        ),
        (
            "PEAK 30m LST",
            f"{peak_lst:.1f}°C",
            f"P90 threshold: {p90_lst:.1f}°C",
            HEAT_CRIT,
        ),
        (
            "EXPOSED POP (>P90)",
            f"{exposed_pct:.1f}%",
            f"{exposed_pop:,} residents" if exposed_pop > 0 else "No GHSL count",
            HEAT_WARM,
        ),
        (
            "NDVI / ALBEDO",
            f"{avg_ndvi:.2f}",
            f"Albedo: {avg_albedo:.2f}",
            VEG_GREEN,
        ),
        (
            f"VS. {before_p}",
            f"{float(decade_delta):+.2f}°C" if decade_delta is not None else "N/A",
            "Urban mean shift",
            HEAT_HIGH if (decade_delta is not None and float(decade_delta) > 0) else COOL_BLUE,
        ),
    ]

    col_w = CONTENT_W / len(cards)
    row_cells = []
    style_cmds: list[tuple] = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (-1, -1), SURFACE_TINT),
        ("BOX", (0, 0), (-1, -1), 0.6, RULE_MED),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, RULE_LIGHT),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]
    for idx, (lbl, val, sub, accent) in enumerate(cards):
        hex_col = accent.hexval().replace("0x", "#")
        cell = [
            Paragraph(_p_xml(lbl), styles["kpi_lbl"]),
            Spacer(1, 2),
            Paragraph(f'<font color="{hex_col}">{_p_xml(val)}</font>', styles["kpi_val"]),
            Spacer(1, 1.5),
            Paragraph(_p_xml(sub), styles["kpi_sub"]),
        ]
        row_cells.append(cell)
        style_cmds.append(("LINEABOVE", (idx, 0), (idx, 0), 2.5, accent))

    tbl = Table([row_cells], colWidths=[col_w] * len(cards))
    tbl.setStyle(TableStyle(style_cmds))
    return tbl


def _build_weather_card(analysis: dict[str, Any], styles: dict[str, ParagraphStyle], width: float) -> Table:
    wx = analysis.get("weather") or {}
    if not wx.get("available"):
        body = [
            [Paragraph("AMBIENT HEAT & WEATHER", styles["col_head"])],
            [Paragraph("Live Open-Meteo ambient observations were unavailable when this report was generated.", styles["body_sm"])],
        ]
        tbl = Table(body, colWidths=[width])
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), SURFACE_TINT),
                    ("BOX", (0, 0), (-1, -1), 0.6, RULE_MED),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 7),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ]
            )
        )
        return tbl

    stress = str(wx.get("heat_stress_level") or "Unknown")
    hi = wx.get("heat_index_c") if wx.get("heat_index_c") is not None else wx.get("apparent_temp_c")
    offset = wx.get("surface_minus_air_c")

    rows: list[list[Any]] = [
        [Paragraph("AMBIENT WEATHER & HEAT STRESS", styles["col_head"]), Paragraph(f"<b>{_p_xml(stress.upper())}</b>", styles["td_rb"])],
        [Paragraph("2 m Air Temp", styles["td"]), Paragraph(f"{float(wx['air_temp_c']):.1f}°C" if wx.get("air_temp_c") is not None else "N/A", styles["td_rb"])],
        [Paragraph("Rothfusz Heat Index", styles["td"]), Paragraph(f"{float(hi):.1f}°C" if hi is not None else "N/A", styles["td_rb"])],
        [Paragraph("Relative Humidity", styles["td"]), Paragraph(f"{float(wx['relative_humidity_pct']):.0f}%" if wx.get("relative_humidity_pct") is not None else "N/A", styles["td_rb"])],
        [Paragraph("10 m Wind Speed", styles["td"]), Paragraph(f"{float(wx['wind_speed_kmh']):.1f} km/h" if wx.get("wind_speed_kmh") is not None else "N/A", styles["td_rb"])],
        [
            Paragraph("Skin vs. Air Offset", styles["td"]),
            Paragraph(f"{float(offset):+.1f}°C" if offset is not None else "N/A", styles["td_rb"]),
        ],
    ]

    forecast = (wx.get("forecast_7d") or [])[:5]
    if forecast:
        rows.append([Paragraph("5-Day Air Temp Outlook (Max / Min)", styles["col_head"]), Paragraph("Feels", styles["td_r"])])
        for day in forecast:
            dt = str(day.get("date") or "")[5:]
            mx = day.get("temp_max_c")
            mn = day.get("temp_min_c")
            ap = day.get("apparent_max_c")
            rows.append(
                [
                    Paragraph(f"{_p_xml(dt)}  |  {mx}° / {mn}°C", styles["td"]),
                    Paragraph(f"{ap}°C" if ap is not None else "—", styles["td_r"]),
                ]
            )

    tbl = Table(rows, colWidths=[width * 0.64, width * 0.36])
    cmds: list[tuple] = [
        ("BACKGROUND", (0, 0), (-1, -1), SURFACE_TINT),
        ("BOX", (0, 0), (-1, -1), 0.6, RULE_MED),
        ("LINEBELOW", (0, 0), (-1, 0), 0.8, COOL_BLUE),
        ("LINEBELOW", (0, 1), (-1, -2), 0.35, RULE_LIGHT),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]
    if forecast:
        cmds.append(("LINEABOVE", (0, 6), (-1, 6), 0.7, RULE_MED))
        cmds.append(("BACKGROUND", (0, 6), (-1, 6), SURFACE_ALT))
    tbl.setStyle(TableStyle(cmds))
    return tbl


def _build_scenarios(
    analysis: dict[str, Any],
    custom_inputs: Optional[dict[str, float]] = None,
) -> tuple[list[dict[str, Any]], Optional[dict[str, Any]]]:
    base_uhi = float(analysis.get("uhi_intensity") or 0.0)
    built_km2 = float((analysis.get("provenance") or {}).get("built_up_area_km2") or 120.0)
    avg_ndvi = float(analysis.get("avg_ndvi") or 0.20)
    rh = float((analysis.get("weather") or {}).get("relative_humidity_pct") or 55.0)

    presets = [
        ("Current Baseline", "Current Baseline", 0.0, 0.0, 0.0, False),
        ("Near-Term (10% Canopy / 35% Roof / 5% Blue)", "Near-Term Plan", 10.0, 35.0, 5.0, False),
        ("Balanced Plan (25% Canopy / 50% Roof / 15% Blue)", "Balanced Plan", 25.0, 50.0, 15.0, False),
        ("Ambitious Target (40% Canopy / 70% Roof / 25% Blue)", "Ambitious Target", 40.0, 70.0, 25.0, False),
    ]

    scenarios: list[dict[str, Any]] = []
    for label, short_lbl, g, r, w, is_custom in presets:
        sim = simulate_mitigation(
            base_uhi, g, r, w, built_up_area_km2=built_km2, avg_ndvi=avg_ndvi, relative_humidity_pct=rh
        )
        scenarios.append({"label": label, "short_label": short_lbl, "is_custom": is_custom, **sim})

    custom_sim: Optional[dict[str, Any]] = None
    if custom_inputs:
        cg = max(0.0, min(50.0, float(custom_inputs.get("green_pct") or 0.0)))
        cr = max(0.0, min(80.0, float(custom_inputs.get("roof_pct") or 0.0)))
        cw = max(0.0, min(30.0, float(custom_inputs.get("water_pct") or 0.0)))
        if cg > 0 or cr > 0 or cw > 0:
            custom_sim = simulate_mitigation(
                base_uhi, cg, cr, cw, built_up_area_km2=built_km2, avg_ndvi=avg_ndvi, relative_humidity_pct=rh
            )
            scenarios.append(
                {
                    "label": f"Selected Custom ({cg:.0f}% / {cr:.0f}% / {cw:.0f}%)",
                    "short_label": "Selected Custom",
                    "is_custom": True,
                    **custom_sim,
                }
            )
    return scenarios, custom_sim


def build_uhi_pdf_report(
    analysis: dict[str, Any],
    trend: Optional[dict[str, Any]] = None,
    seasonal: Optional[dict[str, Any]] = None,
    advisory: Optional[dict[str, Any]] = None,
    *,
    custom_simulation_inputs: Optional[dict[str, float]] = None,
    fetch_remote_tiles: bool = True,
) -> bytes:
    """Render a complete, multi-page vector PDF Urban Heat Island Assessment report."""
    scenarios, custom_sim = _build_scenarios(analysis, custom_simulation_inputs)
    narrative = build_report_narrative(
        analysis,
        trend=trend,
        seasonal=seasonal,
        advisory=advisory,
        custom_simulation=custom_sim,
    )
    styles = _build_styles()

    prov = analysis.get("provenance") or {}
    tvis = analysis.get("tile_vis") or {}
    report_date = datetime.now(timezone.utc).strftime("%d %b %Y")
    mode_label = "Live Multi-Sensor Satellite EO" if narrative["is_live"] else "Fallback Demo Model"

    # Pre-render spatial thermal maps concurrently (Primary + Decadal Before/After)
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_main = pool.submit(
            _render_spatial_map_png,
            analysis,
            "lst",
            width_px=680,
            height_px=450,
            show_hotspots=True,
            fetch_remote_tiles=fetch_remote_tiles,
        )
        f_before = pool.submit(
            _render_spatial_map_png,
            analysis,
            "before",
            width_px=520,
            height_px=310,
            show_hotspots=False,
            fetch_remote_tiles=fetch_remote_tiles,
        )
        f_after = pool.submit(
            _render_spatial_map_png,
            analysis,
            "after",
            width_px=520,
            height_px=310,
            show_hotspots=False,
            fetch_remote_tiles=fetch_remote_tiles,
        )
        main_map_png = f_main.result()
        before_map_png = f_before.result()
        after_map_png = f_after.result()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=MARGIN_L,
        rightMargin=MARGIN_R,
        topMargin=MARGIN_T,
        bottomMargin=MARGIN_B,
        title=f"Urban Heat Island Assessment - {_pdf_safe(narrative['short_city'])}",
        author="Urban Heat Island Intelligence Platform v2.0",
        subject=f"Satellite Earth-Observation Thermal Assessment for {_pdf_safe(narrative['full_city'])}",
    )

    story: list[Any] = []

    # =========================================================================
    # PAGE 1: MASTHEAD, EXECUTIVE SUMMARY, KPI STRIP, SPATIAL MAP + WEATHER
    # =========================================================================
    # Top editorial stripe
    stripe = Table([[""]], colWidths=[CONTENT_W], rowHeights=[3.2])
    stripe.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), INK_NAVY),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    story.append(stripe)
    story.append(Spacer(1, 5))

    sev_col = _severity_color(float(analysis.get("uhi_intensity") or 0.0))
    sev_hex = sev_col.hexval().replace("0x", "#")
    badge_bg = RED_BG if sev_col == HEAT_CRIT else (BLUE_BG if sev_col == COOL_BLUE else (GREEN_BG if sev_col == VEG_GREEN else colors.HexColor("#FFF7ED")))

    badge_tbl = Table(
        [
            [Paragraph(f'<font color="{sev_hex}"><b>{_p_xml(narrative["severity_badge"])}</b></font>', ParagraphStyle("b1", fontName="Helvetica-Bold", fontSize=8.0, alignment=TA_CENTER, leading=10))],
            [Paragraph(f'<font color="{sev_hex}"><b>{float(analysis.get("uhi_intensity") or 0.0):+.2f}°C SUHI</b></font>', ParagraphStyle("b2", fontName="Helvetica-Bold", fontSize=11.5, alignment=TA_CENTER, leading=14))],
            [Paragraph(_p_xml(mode_label), ParagraphStyle("b3", fontName="Helvetica", fontSize=6.8, textColor=INK_MUTED, alignment=TA_CENTER, leading=9))],
        ],
        colWidths=[42 * mm],
    )
    badge_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), badge_bg),
                ("BOX", (0, 0), (-1, -1), 0.9, sev_col),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )

    lat_v = float(analysis.get("lat") or 0.0)
    lng_v = float(analysis.get("lng") or 0.0)
    meta_line = (
        f"Coordinates: {lat_v:.4f}, {lng_v:.4f}  |  "
        f"Study Area: {float(prov.get('city_area_km2') or 0):.1f} km² "
        f"(Built-up {float(prov.get('built_up_area_km2') or 0):.1f} km²)  |  "
        f"Window: {prov.get('date_start', '')} to {prov.get('date_end', '')}  |  "
        f"Report Date: {report_date}"
    )

    header_tbl = Table(
        [
            [
                [
                    Paragraph("URBAN HEAT ISLAND ASSESSMENT  |  SATELLITE EARTH-OBSERVATION REPORT", styles["kicker"]),
                    Paragraph(_p_xml(narrative["full_city"]), styles["title"]),
                    Paragraph(_p_xml(meta_line), styles["subtitle"]),
                ],
                badge_tbl,
            ]
        ],
        colWidths=[CONTENT_W - 44 * mm, 44 * mm],
    )
    header_tbl.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LINEBELOW", (0, 0), (-1, -1), 0.8, RULE_MED),
            ]
        )
    )
    story.append(header_tbl)
    story.append(Spacer(1, 6))

    # Prominent Data Provenance Disclosure if in fallback mode
    if narrative["data_mode_disclosure"]:
        notice_tbl = Table(
            [[Paragraph(_p_xml(narrative["data_mode_disclosure"]), styles["notice"])]],
            colWidths=[CONTENT_W],
        )
        notice_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), AMBER_BG),
                    ("LINEBEFORE", (0, 0), (0, -1), 3.0, AMBER_BORDER),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#FDE68A")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(notice_tbl)
        story.append(Spacer(1, 6))

    # Executive Summary
    story.append(_section_header("01", "Executive Findings", styles))
    story.append(Spacer(1, 4))
    for para in narrative["executive_paragraphs"]:
        story.append(Paragraph(_p_xml(para), styles["body"]))
    story.append(Spacer(1, 3))

    # 6-Metric KPI Strip
    story.append(_build_kpi_strip(analysis, styles))
    story.append(Spacer(1, 8))

    # Primary Spatial Thermal Map + Side Ambient Weather Snapshot
    map_col_w = 109 * mm
    wx_col_w = CONTENT_W - map_col_w - 4 * mm
    map_img_h = map_col_w * (450.0 / 680.0)

    map_img = RLImage(io.BytesIO(main_map_png), width=map_col_w, height=map_img_h)
    ramp = _make_color_ramp_bar(
        map_col_w,
        float(tvis.get("lst_min", 24.0)),
        float(tvis.get("lst_max", 48.0)),
        tvis.get("lst_palette") or LST_PALETTE,
    )
    map_stack = [
        map_img,
        Spacer(1, 3),
        ramp,
        Paragraph(
            _p_xml(
                f"Figure 1. Mean daytime 30 m Land Surface Temperature across {narrative['short_city']} "
                f"({prov.get('date_start', '')} to {prov.get('date_end', '')}). Red markers denote ranked "
                "Spatial-NMS extreme-heat hotspots detailed in Section 05."
            ),
            styles["caption"],
        ),
    ]
    wx_card = _build_weather_card(analysis, styles, wx_col_w)

    hero_split = Table(
        [[map_stack, "", wx_card]],
        colWidths=[map_col_w, 4 * mm, wx_col_w],
    )
    hero_split.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    story.append(KeepTogether([hero_split]))

    # =========================================================================
    # PAGE 2: MULTI-DECADE EVOLUTION, HISTORICAL TREND & SEASONAL CYCLE
    # =========================================================================
    story.append(PageBreak())
    story.append(_section_header("02", "Multi-Decade Thermal Evolution & Peak-Season Trajectory", styles))
    story.append(Spacer(1, 4))
    story.append(Paragraph(_p_xml(narrative["thermal_evolution_prose"]), styles["body"]))

    # Side-by-side Decadal Thermal Comparison Maps
    half_w = (CONTENT_W - 5 * mm) / 2.0
    half_h = half_w * (310.0 / 520.0)
    b_period = tvis.get("before_period") or "2015-2017"
    a_period = tvis.get("after_period") or "Current"
    b_lst = tvis.get("baseline_lst")
    c_lst = tvis.get("current_lst")
    d_delta = tvis.get("decade_delta_c")

    decadal_tbl = Table(
        [
            [
                Paragraph(
                    f"<b>Baseline: {_p_xml(b_period)}</b>" + (f"  (Urban Mean {float(b_lst):.2f}°C)" if b_lst is not None else ""),
                    styles["td_b"],
                ),
                "",
                Paragraph(
                    f"<b>Current: {_p_xml(a_period)}</b>"
                    + (f"  (Urban Mean {float(c_lst):.2f}°C" if c_lst is not None else "")
                    + (f", {float(d_delta):+.2f}°C)" if d_delta is not None and c_lst is not None else (")" if c_lst is not None else "")),
                    styles["td_b"],
                ),
            ],
            [
                RLImage(io.BytesIO(before_map_png), width=half_w, height=half_h),
                "",
                RLImage(io.BytesIO(after_map_png), width=half_w, height=half_h),
            ],
        ],
        colWidths=[half_w, 5 * mm, half_w],
    )
    decadal_tbl.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(
        KeepTogether(
            [
                decadal_tbl,
                _make_color_ramp_bar(
                    CONTENT_W,
                    float(tvis.get("lst_min", 24.0)),
                    float(tvis.get("lst_max", 48.0)),
                    tvis.get("lst_palette") or LST_PALETTE,
                ),
                Paragraph(
                    _p_xml(
                        f"Figure 2. Matched color-stretch comparison between {b_period} baseline and {a_period} "
                        f"Landsat LST ({float(tvis.get('lst_min', 24.0)):.1f}°C to {float(tvis.get('lst_max', 48.0)):.1f}°C)."
                    ),
                    styles["caption"],
                ),
            ]
        )
    )

    # Multi-Year Trend Vector Line Chart
    trend_pts = (trend or {}).get("trend") or []
    trend_chart = _make_trend_chart(trend_pts, width=CONTENT_W, height=136)
    rate_val = (trend or {}).get("warming_rate_per_decade_c")
    rate_caption = f" OLS slope: {float(rate_val):+.2f}°C/decade." if rate_val is not None else ""
    story.append(
        KeepTogether(
            [
                trend_chart,
                Paragraph(
                    _p_xml(
                        f"Figure 3. Multi-year peak-season LST by ESA WorldCover land class "
                        f"({(trend or {}).get('season_window', 'peak summer')}).{rate_caption}"
                    ),
                    styles["caption"],
                ),
            ]
        )
    )

    # Section 03: Seasonal Cycle
    story.append(_section_header("03", "Seasonal Surface Heat & Vegetation Cycle", styles))
    story.append(Spacer(1, 4))
    story.append(Paragraph(_p_xml(narrative["seasonal_prose"]), styles["body"]))

    seasons_list = (seasonal or {}).get("seasons") or []
    if seasons_list:
        s_chart = _make_seasonal_chart(seasons_list, width=CONTENT_W, height=116)
        s_rows = [
            [
                Paragraph("Season", styles["th"]),
                Paragraph("Date Window", styles["th"]),
                Paragraph("Urban LST", styles["th_r"]),
                Paragraph("Rural LST", styles["th_r"]),
                Paragraph("SUHI Delta", styles["th_r"]),
                Paragraph("Mean NDVI", styles["th_r"]),
                Paragraph("Scenes", styles["th_r"]),
            ]
        ]
        for s in seasons_list:
            u_s = f"{float(s['lst']):.2f}°C" if s.get("lst") is not None else "N/A"
            r_s = f"{float(s['rural_lst']):.2f}°C" if s.get("rural_lst") is not None else "N/A"
            d_s = f"{float(s['uhi_intensity']):+.2f}°C" if s.get("uhi_intensity") is not None else "N/A"
            n_s = f"{float(s['ndvi']):.3f}" if s.get("ndvi") is not None else "—"
            sc_s = str(s.get("scene_count") if s.get("scene_count") is not None else "—")
            s_rows.append(
                [
                    Paragraph(_p_xml(s.get("season", "")), styles["td_b"]),
                    Paragraph(_p_xml(f"{s.get('start', '')} to {s.get('end', '')}"), styles["td"]),
                    Paragraph(_p_xml(u_s), styles["td_rb"]),
                    Paragraph(_p_xml(r_s), styles["td_r"]),
                    Paragraph(_p_xml(d_s), styles["td_rb"]),
                    Paragraph(_p_xml(n_s), styles["td_r"]),
                    Paragraph(_p_xml(sc_s), styles["td_r"]),
                ]
            )
        s_tbl = Table(
            s_rows,
            colWidths=[24 * mm, 44 * mm, 22 * mm, 22 * mm, 24 * mm, 22 * mm, 18 * mm],
            repeatRows=1,
        )
        s_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), INK_NAVY),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SURFACE_TINT]),
                    ("GRID", (0, 0), (-1, -1), 0.4, RULE_LIGHT),
                    ("BOX", (0, 0), (-1, -1), 0.6, RULE_MED),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ]
            )
        )
        story.append(KeepTogether([s_chart, Spacer(1, 5), s_tbl]))

    # =========================================================================
    # PAGE 3: URBAN MORPHOLOGY, STRUCTURAL ZONES & OLS VEGETATION REGRESSION
    # =========================================================================
    story.append(PageBreak())
    story.append(_section_header("04", "Urban Morphology, Structural Zones & Vegetation Cooling", styles))
    story.append(Spacer(1, 4))
    story.append(Paragraph(_p_xml(narrative["morphology_prose"]), styles["body"]))

    # Two-Column Vector Charts (Structural Zones Bar + WorldCover Donut)
    left_c_w = 90 * mm
    right_c_w = CONTENT_W - left_c_w - 4 * mm
    zone_chart = _make_zone_chart(analysis.get("zone_stats") or {}, width=left_c_w, height=150)
    lc_chart = _make_landcover_chart(
        analysis.get("land_cover") or {},
        float(prov.get("city_area_km2") or 0.0),
        width=right_c_w,
        height=150,
    )
    two_charts = Table([[zone_chart, "", lc_chart]], colWidths=[left_c_w, 4 * mm, right_c_w])
    two_charts.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(
        KeepTogether(
            [
                two_charts,
                Paragraph(
                    "Figure 4. Structural zone daytime mean LST ranked from hottest to coolest (left) and "
                    "normalized 100% ESA WorldCover 10 m land-cover partition (right).",
                    styles["caption"],
                ),
            ]
        )
    )

    # Structural Zone Detailed Table
    z_rows = [
        [
            Paragraph("Structural Zone", styles["th"]),
            Paragraph("Mean LST (°C)", styles["th_r"]),
            Paragraph("vs. Rural Baseline", styles["th_r"]),
            Paragraph("Mean NDVI", styles["th_r"]),
            Paragraph("Shortwave Albedo", styles["th_r"]),
            Paragraph("Area Share", styles["th_r"]),
        ]
    ]
    rural_lst = float(analysis.get("rural_lst") or 0.0)
    sorted_zones = sorted(
        [(k, v) for k, v in (analysis.get("zone_stats") or {}).items() if isinstance(v, dict) and v.get("lst") is not None],
        key=lambda item: float(item[1]["lst"]),
        reverse=True,
    )
    for zname, zv in sorted_zones:
        z_lst = float(zv["lst"])
        z_diff = z_lst - rural_lst
        z_rows.append(
            [
                Paragraph(_p_xml(zname), styles["td_b"]),
                Paragraph(f"{z_lst:.2f}°C", styles["td_rb"]),
                Paragraph(f"{z_diff:+.2f}°C", styles["td_r"]),
                Paragraph(f"{float(zv['ndvi']):.3f}" if zv.get("ndvi") is not None else "—", styles["td_r"]),
                Paragraph(f"{float(zv['albedo']):.3f}" if zv.get("albedo") is not None else "—", styles["td_r"]),
                Paragraph(f"{float(zv['area_pct']):.1f}%" if zv.get("area_pct") is not None else "—", styles["td_r"]),
            ]
        )
    if len(z_rows) > 1:
        z_tbl = Table(
            z_rows,
            colWidths=[36 * mm, 28 * mm, 30 * mm, 26 * mm, 30 * mm, 26 * mm],
            repeatRows=1,
        )
        z_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), INK_NAVY),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SURFACE_TINT]),
                    ("GRID", (0, 0), (-1, -1), 0.4, RULE_LIGHT),
                    ("BOX", (0, 0), (-1, -1), 0.6, RULE_MED),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(z_tbl)
        story.append(Spacer(1, 8))

    # Empirical NDVI-LST Scatter + OLS Regression
    story.append(Paragraph("Empirical Vegetation-Temperature Relationship (OLS Regression)", styles["subsection"]))
    story.append(Paragraph(_p_xml(narrative["regression_prose"]), styles["body"]))
    scatter_chart = _make_scatter_chart(
        analysis.get("scatter") or [],
        analysis.get("regression") or {},
        width=CONTENT_W,
        height=144,
    )
    story.append(
        KeepTogether(
            [
                scatter_chart,
                Paragraph(
                    "Figure 5. Pixel-level 30 m NDVI versus Land Surface Temperature with ordinary least-squares "
                    "linear regression fit (dashed navy line). Point hues transition from bare impervious surfaces "
                    "(red) to dense vegetative canopy (emerald).",
                    styles["caption"],
                ),
            ]
        )
    )

    # =========================================================================
    # PAGE 4: PRIORITY HEAT HOTSPOTS & NEIGHBORHOOD ACTION PROFILES
    # =========================================================================
    story.append(PageBreak())
    story.append(_section_header("05", "Priority Thermal Hotspots & Neighborhood Advisories", styles))
    story.append(Spacer(1, 4))
    story.append(Paragraph(_p_xml(narrative["hotspot_intro_prose"]), styles["body"]))

    hotspots = analysis.get("hotspots") or []
    if hotspots:
        hs_rows = [
            [
                Paragraph("#", styles["th"]),
                Paragraph("Location & Coordinates", styles["th"]),
                Paragraph("Zone", styles["th"]),
                Paragraph("LST", styles["th_r"]),
                Paragraph("Anomaly", styles["th_r"]),
                Paragraph("Severity", styles["th"]),
                Paragraph("NDVI / Alb", styles["th_r"]),
                Paragraph("Pop/km²", styles["th_r"]),
                Paragraph("Risk", styles["th_r"]),
            ]
        ]
        for idx, h in enumerate(hotspots, start=1):
            loc = _pdf_safe(h.get("location") or h.get("zone") or f"Cluster #{idx}")
            coord = f"{float(h['lat']):.4f}, {float(h['lng']):.4f}"
            ndvi_s = f"{float(h['ndvi']):.2f}" if h.get("ndvi") is not None else "—"
            alb_s = f"{float(h['albedo']):.2f}" if h.get("albedo") is not None else "—"
            pop_s = f"{int(round(float(h['pop_density']))):,}" if h.get("pop_density") else "—"
            tier_s = f"T{h.get('severity_tier', '')} {_pdf_safe(h.get('severity_label', ''))}"
            hs_rows.append(
                [
                    Paragraph(f"<b>{idx}</b>", styles["td_b"]),
                    Paragraph(f"<b>{_p_xml(loc)}</b><br/><font size='6.6' color='#64748B'>{coord}</font>", styles["td"]),
                    Paragraph(_p_xml(h.get("zone", "")), styles["td"]),
                    Paragraph(f"<b>{float(h['lst']):.1f}°C</b>", styles["td_rb"]),
                    Paragraph(f"{float(h['lst_anomaly']):+.1f}°C", styles["td_r"]),
                    Paragraph(_p_xml(tier_s), styles["td"]),
                    Paragraph(f"{ndvi_s} / {alb_s}", styles["td_r"]),
                    Paragraph(pop_s, styles["td_r"]),
                    Paragraph(f"<b>{float(h['heat_risk_score']):.0f}</b>/100", styles["td_rb"]),
                ]
            )
        hs_tbl = Table(
            hs_rows,
            colWidths=[8 * mm, 46 * mm, 20 * mm, 15 * mm, 16 * mm, 24 * mm, 19 * mm, 15 * mm, 13 * mm],
            repeatRows=1,
        )
        hs_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), INK_NAVY),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SURFACE_TINT]),
                    ("GRID", (0, 0), (-1, -1), 0.35, RULE_LIGHT),
                    ("BOX", (0, 0), (-1, -1), 0.6, RULE_MED),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ]
            )
        )
        story.append(hs_tbl)
        story.append(Spacer(1, 8))

    # Neighborhood Diagnostic Advisory Cards
    cleaned_adv = narrative.get("cleaned_advisory")
    if cleaned_adv and cleaned_adv.get("hotspot_advisories"):
        story.append(Paragraph("Neighborhood Cooling Diagnostics & Field Action Plans", styles["subsection"]))
        for idx, adv in enumerate(cleaned_adv["hotspot_advisories"][:5], start=1):
            r_bg, r_fg = _risk_colors(adv["risk"])
            r_hex = r_fg.hexval().replace("0x", "#")
            lat_s = f"{float(adv['latitude']):.4f}" if adv.get("latitude") is not None else "—"
            lng_s = f"{float(adv['longitude']):.4f}" if adv.get("longitude") is not None else "—"

            def _bullet_stack(title: str, items: list[str]) -> list[Any]:
                els: list[Any] = [Paragraph(title, styles["col_head"])]
                for it in items[:3]:
                    els.append(Paragraph(f"• {_p_xml(it)}", styles["bullet"]))
                return els

            col3_w = (CONTENT_W - 12) / 3.0
            card_rows = [
                [
                    Paragraph(
                        f"<b>#{idx}  {_p_xml(adv['location'])}</b>  "
                        f"<font size='7.2' color='#64748B'>({ _p_xml(adv['zone']) }  |  {lat_s}, {lng_s})</font>",
                        styles["card_title"],
                    ),
                    "",
                    Paragraph(
                        f'<font color="{r_hex}"><b>{_p_xml(adv["temperature"])}  |  {_p_xml(adv["risk"])}</b></font>',
                        ParagraphStyle("rb", fontName="Helvetica-Bold", fontSize=7.8, alignment=TA_RIGHT, leading=10),
                    ),
                ],
                [
                    Paragraph(f"<b>Physical Driver:</b> {_p_xml(adv['reason'])}", styles["body_sm"]),
                    "",
                    "",
                ],
                [
                    _bullet_stack("IMMEDIATE ACTIONS", adv.get("immediate_actions") or []),
                    _bullet_stack("INFRASTRUCTURE", adv.get("infrastructure") or []),
                    _bullet_stack("POLICY & ZONING", adv.get("policy") or []),
                ],
            ]
            card_tbl = Table(card_rows, colWidths=[col3_w + 4, col3_w + 4, col3_w + 4])
            card_tbl.setStyle(
                TableStyle(
                    [
                        ("SPAN", (0, 0), (1, 0)),
                        ("SPAN", (0, 1), (2, 1)),
                        ("BACKGROUND", (0, 0), (-1, 0), r_bg),
                        ("BACKGROUND", (0, 1), (-1, -1), colors.white),
                        ("BOX", (0, 0), (-1, -1), 0.6, RULE_MED),
                        ("LINEBEFORE", (0, 0), (0, -1), 2.8, r_fg),
                        ("LINEBELOW", (0, 0), (-1, 0), 0.5, RULE_LIGHT),
                        ("LINEBELOW", (0, 1), (-1, 1), 0.4, RULE_LIGHT),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                        ("TOPPADDING", (0, 0), (-1, -1), 4),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ]
                )
            )
            story.append(KeepTogether([card_tbl, Spacer(1, 6)]))

    if cleaned_adv and cleaned_adv.get("general_recommendations"):
        rec_items = [Paragraph("CITY-WIDE PLANNING PRIORITIES", styles["col_head"])]
        for rec in cleaned_adv["general_recommendations"][:5]:
            rec_items.append(Paragraph(f"• {_p_xml(rec)}", styles["bullet"]))
        rec_tbl = Table([[rec_items]], colWidths=[CONTENT_W])
        rec_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), GREEN_BG),
                    ("LINEBEFORE", (0, 0), (0, -1), 2.8, VEG_GREEN),
                    ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#A7F3D0")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 6),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(KeepTogether([rec_tbl, Spacer(1, 6)]))

    # =========================================================================
    # PAGE 5: MITIGATION ROADMAP, CALIBRATED SCENARIOS & METHODOLOGY
    # =========================================================================
    story.append(PageBreak())
    story.append(_section_header("06", "Mitigation Roadmap & Calibrated Cooling Projections", styles))
    story.append(Spacer(1, 4))
    story.append(Paragraph(_p_xml(narrative["mitigation_prose"]), styles["body"]))

    # Scenario Projection Table
    sc_rows = [
        [
            Paragraph("Mitigation Scenario", styles["th"]),
            Paragraph("LST Drop", styles["th_r"]),
            Paragraph("2m Air Drop", styles["th_r"]),
            Paragraph("Projected UHI", styles["th_r"]),
            Paragraph("Added Canopy", styles["th_r"]),
            Paragraph("CO2 Offset", styles["th_r"]),
            Paragraph("Cooling Savings", styles["th_r"]),
        ]
    ]
    for idx, sc in enumerate(scenarios):
        is_hl = idx == 0 or sc.get("is_custom")
        cell_st = styles["td_b"] if is_hl else styles["td"]
        num_st = styles["td_rb"] if is_hl else styles["td_r"]
        sc_rows.append(
            [
                Paragraph(_p_xml(sc["label"]), cell_st),
                Paragraph(f"-{float(sc['lst_drop']):.2f}°C" if float(sc["lst_drop"]) > 0 else "0.00°C", num_st),
                Paragraph(f"-{float(sc['air_temp_drop']):.2f}°C" if float(sc["air_temp_drop"]) > 0 else "0.00°C", num_st),
                Paragraph(f"{float(sc['new_uhi']):+.2f}°C", num_st),
                Paragraph(f"{float(sc['added_green_area_ha']):,.0f} ha", num_st),
                Paragraph(f"{float(sc['carbon_offset']):,.0f} t/yr", num_st),
                Paragraph(
                    f"-{float(sc['cooling_energy_savings_pct']):.1f}%"
                    if float(sc["cooling_energy_savings_pct"]) > 0
                    else "0.0%",
                    num_st,
                ),
            ]
        )
    sc_tbl = Table(
        sc_rows,
        colWidths=[58 * mm, 18 * mm, 19 * mm, 21 * mm, 20 * mm, 21 * mm, 19 * mm],
        repeatRows=1,
    )
    sc_cmds: list[tuple] = [
        ("BACKGROUND", (0, 0), (-1, 0), INK_NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SURFACE_TINT]),
        ("GRID", (0, 0), (-1, -1), 0.35, RULE_LIGHT),
        ("BOX", (0, 0), (-1, -1), 0.6, RULE_MED),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]
    for idx, sc in enumerate(scenarios, start=1):
        if sc.get("is_custom"):
            sc_cmds.append(("BACKGROUND", (0, idx), (-1, idx), BLUE_BG))
    sc_tbl.setStyle(TableStyle(sc_cmds))

    sc_chart = _make_scenario_chart(scenarios, width=CONTENT_W, height=88 if len(scenarios) <= 4 else 100)
    story.append(
        KeepTogether(
            [
                sc_tbl,
                Spacer(1, 5),
                sc_chart,
                Paragraph(
                    "Figure 6. Projected surface LST and 2 m air temperature reductions across calibrated canopy, "
                    "cool-roof, and blue-green intervention tiers.",
                    styles["caption"],
                ),
            ]
        )
    )

    # Prioritized Intervention Matrix
    strategies = (analysis.get("mitigation") or {}).get("strategies") or []
    if strategies:
        story.append(Paragraph("Prioritized City Cooling Interventions", styles["subsection"]))
        st_rows = [
            [
                Paragraph("Rank & Intervention", styles["th"]),
                Paragraph("Expected Cooling", styles["th"]),
                Paragraph("Horizon / Effort", styles["th"]),
                Paragraph("City-Specific Rationale", styles["th"]),
            ]
        ]
        for idx, s in enumerate(strategies, start=1):
            lst_red = re.sub(r"\s*\(surface\)", "", str(s.get("lst_reduction", "—")), flags=re.IGNORECASE)
            air_red = re.sub(r"\s*\(2m air\)", "", str(s.get("air_reduction", "—")), flags=re.IGNORECASE)
            st_rows.append(
                [
                    Paragraph(f"<b>{idx}. {_p_xml(s.get('title', ''))}</b>", styles["td_b"]),
                    Paragraph(
                        f"Surf: {_p_xml(lst_red)}<br/>"
                        f"<font color='#047857'>Air: {_p_xml(air_red)}</font>",
                        styles["td"],
                    ),
                    Paragraph(
                        f"{_p_xml(s.get('timeframe', '—'))} <font color='#64748B'>({_p_xml(s.get('difficulty', ''))})</font>",
                        styles["td"],
                    ),
                    Paragraph(_p_xml(s.get("relevance_reason") or s.get("description") or ""), styles["td"]),
                ]
            )
        st_tbl = Table(
            st_rows,
            colWidths=[46 * mm, 30 * mm, 32 * mm, 68 * mm],
            repeatRows=1,
        )
        st_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), INK_NAVY),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SURFACE_TINT]),
                    ("GRID", (0, 0), (-1, -1), 0.35, RULE_LIGHT),
                    ("BOX", (0, 0), (-1, -1), 0.6, RULE_MED),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(st_tbl)
        story.append(Spacer(1, 5))

    # Section 07: Technical Methodology, Provenance & Limitations
    meth_blocks: list[Any] = [
        _section_header("07", "Methodology, Data Provenance & Limitations", styles),
        Spacer(1, 3),
    ]
    meth_rows = []
    for label, detail in narrative["methodology_notes"]:
        meth_rows.append(
            [
                Paragraph(_p_xml(label), styles["td_b"]),
                Paragraph(_p_xml(detail), styles["td"]),
            ]
        )
    sensors_list = ", ".join(_pdf_safe(s) for s in (prov.get("sensors") or []))
    if sensors_list:
        meth_rows.append(
            [
                Paragraph("Sensor Stack", styles["td_b"]),
                Paragraph(
                    f"{_p_xml(sensors_list)}  |  Scenes: {int(prov.get('scene_count') or 0)} "
                    f"(Landsat 8: {int(prov.get('landsat8_count') or 0)}, Landsat 9: {int(prov.get('landsat9_count') or 0)})",
                    styles["td"],
                ),
            ]
        )

    meth_tbl = Table(meth_rows, colWidths=[38 * mm, CONTENT_W - 38 * mm])
    meth_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SURFACE_TINT),
                ("GRID", (0, 0), (-1, -1), 0.35, RULE_LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.6, RULE_MED),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    meth_blocks.append(meth_tbl)
    story.append(KeepTogether(meth_blocks))
    story.append(Spacer(1, 8))

    # Study Geometry & Reproducibility Ledger + Phased Rollout Roadmap (balances closing page)
    bbox = [float(v) for v in (analysis.get("bbox") or [0.0, 0.0, 0.0, 0.0])]
    diurnal = analysis.get("diurnal") or {}
    pop = analysis.get("population_exposure") or {}
    ledger_rows = [
        [
            Paragraph("Study Parameter", styles["th"]),
            Paragraph("Verified Value", styles["th"]),
            Paragraph("Study Parameter", styles["th"]),
            Paragraph("Verified Value", styles["th"]),
        ],
        [
            Paragraph("Bounding Box (S, W, N, E)", styles["td_b"]),
            Paragraph(f"{bbox[0]:.4f}, {bbox[1]:.4f}, {bbox[2]:.4f}, {bbox[3]:.4f}", styles["mono_sm"]),
            Paragraph("Study / Built-up Area", styles["td_b"]),
            Paragraph(
                f"{float(prov.get('city_area_km2') or 0):.1f} km² / {float(prov.get('built_up_area_km2') or 0):.1f} km²",
                styles["td"],
            ),
        ],
        [
            Paragraph("Observation Window", styles["td_b"]),
            Paragraph(f"{_p_xml(prov.get('date_start', '—'))} to {_p_xml(prov.get('date_end', '—'))}", styles["td"]),
            Paragraph("Cloud / DEM Filter", styles["td_b"]),
            Paragraph(
                f"<= {int(prov.get('max_cloud_cover') or 35)}% cloud  |  ±{float(prov.get('elevation_band_m') or 150):.0f} m DEM",
                styles["td"],
            ),
        ],
        [
            Paragraph("Daytime / Nighttime SUHI", styles["td_b"]),
            Paragraph(
                f"{float(analysis.get('uhi_intensity') or 0):+.2f}°C / "
                + (
                    f"{float(diurnal['night_uhi_intensity']):+.2f}°C"
                    if diurnal.get("night_uhi_intensity") is not None
                    else "N/A"
                ),
                styles["td"],
            ),
            Paragraph("Mean Height / Density", styles["td_b"]),
            Paragraph(
                f"{float(pop.get('mean_building_height_m') or 0):.1f} m  |  {float(pop.get('mean_pop_density_km2') or 0):,.0f} /km²",
                styles["td"],
            ),
        ],
        [
            Paragraph("Data Pipeline Mode", styles["td_b"]),
            Paragraph(_p_xml(mode_label), styles["td"]),
            Paragraph("Generated (UTC)", styles["td_b"]),
            Paragraph(_p_xml(str(prov.get("generated_at") or datetime.now(timezone.utc).isoformat())[:19].replace("T", " ") + " UTC"), styles["mono_sm"]),
        ],
    ]
    ledger_tbl = Table(
        ledger_rows,
        colWidths=[39 * mm, 49 * mm, 39 * mm, 49 * mm],
    )
    ledger_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), INK_NAVY),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SURFACE_TINT]),
                ("GRID", (0, 0), (-1, -1), 0.35, RULE_LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.6, RULE_MED),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    story.append(
        KeepTogether(
            [
                Paragraph("Study Extent & Verification Ledger", styles["subsection"]),
                ledger_tbl,
                Spacer(1, 8),
            ]
        )
    )

    top_names = [
        _pdf_safe(h.get("location") or h.get("zone") or f"Cluster #{i}")
        for i, h in enumerate((analysis.get("hotspots") or [])[:3], start=1)
    ]
    focus_str = ", ".join(top_names) if top_names else f"high-exposure zones in {narrative['short_city']}"
    phases = [
        (
            "0–3 Months  |  Heat-Health Readiness",
            f"Deploy shaded hydration stops, early-warning alerts, and revised outdoor work hours across {focus_str} whenever ambient heat index reaches NWS Caution or higher.",
        ),
        (
            "3–18 Months  |  Targeted Cool-Surface Pilots",
            "Coat flat public, industrial, and dense residential roofs with SRI >= 82 membranes and log pre-/post-summer rooftop skin temperatures alongside utility load meters.",
        ),
        (
            "2–5 Years  |  Canopy & Zoning Integration",
            "Direct municipal tree-planting budgets to corridors scoring above 70 on Heat-Equity Risk and embed step-back ventilation and minimum canopy standards into building permits.",
        ),
    ]
    phase_rows = [[Paragraph("Implementation Horizon", styles["th"]), Paragraph("Priority Municipal Actions", styles["th"])]]
    for p_lbl, p_txt in phases:
        phase_rows.append([Paragraph(_p_xml(p_lbl), styles["td_b"]), Paragraph(_p_xml(p_txt), styles["td"])])
    phase_tbl = Table(phase_rows, colWidths=[46 * mm, CONTENT_W - 46 * mm])
    phase_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), COOL_BLUE),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, BLUE_BG]),
                ("GRID", (0, 0), (-1, -1), 0.35, RULE_LIGHT),
                ("BOX", (0, 0), (-1, -1), 0.6, RULE_MED),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(
        KeepTogether(
            [
                Paragraph("Phased Implementation Roadmap", styles["subsection"]),
                phase_tbl,
            ]
        )
    )

    canvas_cls = _make_numbered_canvas(narrative["short_city"], report_date, mode_label)
    doc.build(story, canvasmaker=canvas_cls)
    return buf.getvalue()
