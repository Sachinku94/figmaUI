import os
import time
import json
import pytest
from PIL import Image

from conftest import (
    set_viewport, disable_animations, freeze_carousels, hide_elements,
    fullpage_screenshot, load_image, match_sizes, pixel_diff_metrics, inject_overlay, ViewConfig
)


@pytest.mark.visual
@pytest.mark.parametrize("view_key", ["desktop", "tablet", "mobile"])
def test_visual_diff(driver, cfg, views, threshold, out_root, view_key):
    # Resolve view from name
    view: ViewConfig = next(v for v in views if v.name == view_key)
    outdir = os.path.join(out_root, view.name)
    os.makedirs(outdir, exist_ok=True)

    # 1) Set viewport
    dpr = getattr(driver, "_ui_dpr", 1.0)
    set_viewport(driver, view.width, view.height, dpr=dpr)

    # 2) Navigate & stabilize
    driver.get(cfg["url"])
    time.sleep(3)  # allow initial render; tune as needed

    # disable_animations(driver)
    # freeze_carousels(driver)
    # if cfg.get("masks"):
    #     hide_elements(driver, cfg["masks"])
    #     time.sleep(0.3)

    # 3) Screenshot
    live_img = fullpage_screenshot(driver)
    live_path = os.path.join(outdir, "live.png")
    live_img.save(live_path)

    # 4) Load reference (Figma export) & align
    ref_img = load_image(view.ref)
    ref_img, live_resized = match_sizes(ref_img, live_img)
    ref_path = os.path.join(outdir, "ref.png")
    ref_img.save(ref_path)

    # 5) Diff
    diff_ratio, heatmap = pixel_diff_metrics(ref_img, live_resized, threshold=10)
    diff_path = os.path.join(outdir, "diff.png")
    heatmap.save(diff_path)

    # 6) Optional overlay-capture for human review
    try:
        inject_overlay(driver, ref_img, opacity=0.35)
        overlaid = fullpage_screenshot(driver)
        over_path = os.path.join(outdir, "overlay_on_live.png")
        overlaid.save(over_path)
    except Exception:
        pass

    # 7) Report
    report = {
        "view": view.name,
        "viewport": {"width": view.width, "height": view.height},
        "ref": view.ref,
        "diff_ratio": diff_ratio,
        "threshold_note": "diff_ratio is fraction of pixels with >10 gray-level difference"
    }
    with open(os.path.join(outdir, "report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    # 8) Assert
    assert diff_ratio <= threshold, (
        f"[{view.name}] Visual diff too high: {diff_ratio:.2%} > {threshold:.2%}. "
        f"See artifacts in {outdir}"
    )