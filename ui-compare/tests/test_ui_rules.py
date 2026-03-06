import os
import time
import pytest

from conftest import (
    set_viewport, disable_animations, freeze_carousels, hide_elements,
    get_computed_style, get_rect, ViewConfig
)


@pytest.mark.rules
@pytest.mark.parametrize("view_key", ["desktop", "tablet", "mobile"])
def test_font_rules(driver, cfg, views, view_key):
    view: ViewConfig = next(v for v in views if v.name == view_key)

    # viewport & nav
    set_viewport(driver, view.width, view.height, dpr=getattr(driver, "_ui_dpr", 1.0))
    driver.get(cfg["url"])
    time.sleep(3)
    disable_animations(driver)
    freeze_carousels(driver)
    if cfg.get("masks"):
        hide_elements(driver, cfg["masks"])
 
    # Font rules
    for rule in cfg.get("font_checks", []):
        selector = rule["selector"]
        expected = rule["expected"]  # fontFamily, fontSize, fontWeight, lineHeight
        props = ["font-family", "font-size", "font-weight", "line-height"]
        actual = get_computed_style(driver, selector, props)
        assert actual is not None, f"[{view.name}] Element not found for selector: {selector}"

        # Normalize
        act_family = (actual.get("font-family") or "").lower()
        act_size = (actual.get("font-size") or "").strip()
        act_weight = (actual.get("font-weight") or "").strip()
        act_line = (actual.get("line-height") or "").strip()

        exp_family = str(expected.get("fontFamily", "")).lower()
        exp_size = expected.get("fontSize")
        exp_weight = expected.get("fontWeight")
        exp_line = expected.get("lineHeight")

        # Family: contains check (since stacks vary)
        assert exp_family in act_family, f"[{view.name}] font-family mismatch for {selector}: expected contains '{exp_family}', got '{act_family}'"
        if exp_size:
            assert act_size == exp_size, f"[{view.name}] font-size mismatch for {selector}: expected {exp_size}, got {act_size}"
        if exp_weight:
            assert act_weight == str(exp_weight), f"[{view.name}] font-weight mismatch for {selector}: expected {exp_weight}, got {act_weight}"
        if exp_line:
            assert act_line == exp_line, f"[{view.name}] line-height mismatch for {selector}: expected {exp_line}, got {act_line}"


@pytest.mark.rules
@pytest.mark.parametrize("view_key", ["desktop", "tablet", "mobile"])
def test_spacing_rules(driver, cfg, views, view_key):
    view: ViewConfig = next(v for v in views if v.name == view_key)

    set_viewport(driver, view.width, view.height, dpr=getattr(driver, "_ui_dpr", 1.0))
    driver.get(cfg["url"])
    time.sleep(3)
    disable_animations(driver)
    freeze_carousels(driver)
    if cfg.get("masks"):
        hide_elements(driver, cfg["masks"])

    for rule in cfg.get("spacing_checks", []):
        a_sel = rule["a"]; b_sel = rule["b"]; exp = rule["expected"]
        a_rect = get_rect(driver, a_sel); b_rect = get_rect(driver, b_sel)
        assert a_rect, f"[{view.name}] Element not found: {a_sel}"
        assert b_rect, f"[{view.name}] Element not found: {b_sel}"

        top_gap = b_rect["top"] - a_rect["bottom"]
        tolerance = exp.get("tolerance_px", 4)
        exp_gap = exp.get("top_gap_px")
        if exp_gap is not None:
            assert abs(top_gap - exp_gap) <= tolerance, (
                f"[{view.name}] Top gap between '{a_sel}' and '{b_sel}' expected {exp_gap}±{tolerance}px, got {round(top_gap,2)}px"
            )


@pytest.mark.rules
@pytest.mark.parametrize("view_key", ["desktop", "tablet", "mobile"])
def test_no_overlap_rules(driver, cfg, views, view_key):
    view: ViewConfig = next(v for v in views if v.name == view_key)

    set_viewport(driver, view.width, view.height, dpr=getattr(driver, "_ui_dpr", 1.0))
    driver.get(cfg["url"])
    time.sleep(3)
    disable_animations(driver)
    freeze_carousels(driver)
    if cfg.get("masks"):
        hide_elements(driver, cfg["masks"])

    def overlaps(r1, r2):
        return not (r1['right'] <= r2['left'] or r1['left'] >= r2['right'] or r1['bottom'] <= r2['top'] or r1['top'] >= r2['bottom'])

    for rule in cfg.get("overlap_checks", []):
        a_sel = rule["a"]; b_sel = rule["b"]
        a_rect = get_rect(driver, a_sel); b_rect = get_rect(driver, b_sel)
        assert a_rect, f"[{view.name}] Element not found: {a_sel}"
        assert b_rect, f"[{view.name}] Element not found: {b_sel}"
        assert not overlaps(a_rect, b_rect), f"[{view.name}] Overlap detected between '{a_sel}' and '{b_sel}'"
