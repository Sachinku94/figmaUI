import base64
import io
import json
import os
from pathlib import Path
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

import numpy as np
import pytest
import yaml
from PIL import Image, ImageChops
import importlib.resources as ir
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.common.exceptions import JavascriptException
from selenium.webdriver.chrome.service import Service
try:
    # webdriver-manager makes it easy to download a matching chromedriver
    from webdriver_manager.chrome import ChromeDriverManager
except Exception:
    ChromeDriverManager = None


# ------------------------
# CLI options
# ------------------------
def pytest_addoption(parser):
    parser.addoption("--threshold", action="store", default="0.02",
                     help="Max allowed diff ratio (0.0 - 1.0). Default: 0.02 (2%)")
    parser.addoption("--headed", 
        action="store_true", 
        default=False, 
        help="Run tests in headed mode")
    parser.addoption("--cfg", action="store", default="config.yaml",
                     help="Path to YAML config.")
    parser.addoption("--dpr", action="store", default="1.0",
                     help="Device pixel ratio for capture (default 1.0).")
    # parser.addoption("--cfg", action="store", help="Path to YAML configuration file")


# ------------------------
# Config dataclasses
# ------------------------
@dataclass
class ViewConfig:
    name: str
    width: int
    height: int
    ref: str


# ------------------------
# Fixtures
# ------------------------
@pytest.fixture(scope="session")
# def cfg(pytestconfig) -> Dict[str, Any]:
#     path = pytestconfig.getoption("--cfg")
#     with open(path, "r", encoding="utf-8") as f:
#         return yaml.safe_load(f)


    # assumes config.yaml is in your_package/data/config.yaml and included in package data
   

    
def cfg():
    # Load config.yaml from the repository root (project layout: repo-root/config.yaml)
    cfg_path = Path(__file__).resolve().parents[1] / "config.yaml"
    with cfg_path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)




@pytest.fixture(scope="session")
def views(cfg) -> List[ViewConfig]:
    return [ViewConfig(**v) for v in cfg["views"]]


@pytest.fixture(scope="session")
def threshold(pytestconfig) -> float:
    return float(pytestconfig.getoption("--threshold"))


@pytest.fixture(scope="session")
def out_root(tmp_path_factory):
    # Persist artifacts under ./artifacts as well
    artifacts_root = os.path.abspath("artifacts")
    os.makedirs(artifacts_root, exist_ok=True)
    return artifacts_root


@pytest.fixture(scope="session")
def driver(pytestconfig):
    headed = pytestconfig.getoption("--headed")
    dpr = float(pytestconfig.getoption("--dpr"))

    opts = Options()
    if not headed:
        # Try the newer headless flag; if Chrome/Chromedriver version is
        # incompatible this may still fail at runtime. Users can run with
        # `--headed` to debug. Also enable remote debugging port to help
        # avoid some inspector-related crashes.
        opts.add_argument("--headless=new")
        opts.add_argument("--remote-debugging-port=0")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--force-color-profile=srgb")

    # deterministic fonts/images
    prefs = {"profile.managed_default_content_settings.images": 1}
    opts.add_experimental_option("prefs", prefs)

    # Use webdriver-manager to install a compatible chromedriver if available.
    if ChromeDriverManager is not None:
        # write chromedriver logs to artifacts for post-mortem
        artifacts_root = Path(__file__).resolve().parents[1] / "artifacts"
        artifacts_root.mkdir(parents=True, exist_ok=True)
        log_path = str(artifacts_root / "chromedriver.log")
        service = Service(ChromeDriverManager().install(), log_path=log_path)
        drv = webdriver.Chrome(service=service, options=opts)
    else:
        drv = webdriver.Chrome(options=opts)
    drv.set_page_load_timeout(60)

    # Store DPR on driver for reuse
    drv._ui_dpr = dpr
    yield drv
    drv.quit()


# ------------------------
# Helper functions
# ------------------------
def set_viewport(driver: webdriver.Chrome, width: int, height: int, dpr: float = 1.0):
    # If width/height are not provided (None), skip explicit viewport changes
    # and let the browser use its default/windowed size. Passing None to
    # CDP causes invalid-argument errors, so guard here.
    if width is None or height is None:
        return

    # Try using CDP first; if it fails, fall back to set_window_size. Some
    # Chrome/Chromedriver combinations may raise InvalidArgument or crash the
    # session — callers should run with `--headed` to debug or ensure driver
    # matches browser version.
    try:
        try:
            driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
                "width": width,
                "height": height,
                "deviceScaleFactor": dpr,
                "mobile": False
            })
        except Exception:
            # If CDP fails, try a plain window resize
            driver.set_window_size(width, height)
        else:
            # Also set window size as a fallback for WebDriver APIs
            try:
                driver.set_window_size(width, height)
            except Exception:
                # ignore; some drivers manage size via CDP only
                pass
    except Exception:
        # Re-raise so pytest shows a clear failure; callers may need to
        # ensure chromedriver matches Chrome, or run headed for debugging.
        raise


def disable_animations(driver: webdriver.Chrome):
    css = """
      * {
        -webkit-transition-duration: 0s !important;
        transition-duration: 0s !important;
        -webkit-animation: none !important;
        animation: none !important;
        scroll-behavior: auto !important;
      }
      html, body { scroll-behavior: auto !important; }
    """
    script = """
    (function(css) {
      let style = document.getElementById('_uiCompareNoAnim');
      if (!style) {
        style = document.createElement('style');
        style.id = '_uiCompareNoAnim';
        style.type = 'text/css';
        style.appendChild(document.createTextNode(css));
        document.head.appendChild(style);
      }
    })(arguments[0]);
    """
    driver.execute_script(script, css)


def hide_elements(driver: webdriver.Chrome, selectors: List[str]):
    script = """
    (function(selectors){
      selectors.forEach(sel => {
        try {
          document.querySelectorAll(sel).forEach(el => {
            el.dataset._uiCompareHidden = '1';
            el.style.visibility = 'hidden';
            el.style.opacity = '0';
            el.style.pointerEvents = 'none';
          });
        } catch(e) {}
      });
    })(arguments[0]);
    """
    try:
        driver.execute_script(script, selectors)
    except JavascriptException:
        pass


def freeze_carousels(driver: webdriver.Chrome):
    script = """
    try {
      document.querySelectorAll('.slick-slider, [aria-roledescription="carousel"]').forEach(c => {
        c.style.animation = 'none';
        c.style.transition = 'none';
      });
    } catch(e) {}
    """
    try:
        driver.execute_script(script)
    except JavascriptException:
        pass


def fullpage_screenshot(driver: webdriver.Chrome) -> Image.Image:
    metrics = driver.execute_cdp_cmd("Page.getLayoutMetrics", {})
    width = int(metrics["contentSize"]["width"])
    height = int(metrics["contentSize"]["height"])

    driver.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
        "width": width,
        "height": height,
        "deviceScaleFactor": 1,
        "mobile": False
    })

    snap = driver.execute_cdp_cmd("Page.captureScreenshot", {"fromSurface": True})
    png_b64 = snap.get("data")
    img = Image.open(io.BytesIO(base64.b64decode(png_b64))).convert("RGBA")
    return img


def load_image(path: str) -> Image.Image:
    img = Image.open(path)
    if img.mode != "RGBA":
        img = img.convert("RGBA")
    return img


def match_sizes(ref: Image.Image, live: Image.Image) -> Tuple[Image.Image, Image.Image]:
    if ref.size != live.size:
        live = live.resize(ref.size, Image.LANCZOS)
    return ref, live


def pixel_diff_metrics(ref: Image.Image, live: Image.Image, threshold: int = 10):
    ref_rgb = ref.convert("RGB")
    live_rgb = live.convert("RGB")
    diff = ImageChops.difference(ref_rgb, live_rgb)
    diff_gray = diff.convert("L")
    arr = np.array(diff_gray, dtype=np.uint8)
    mask = arr > threshold
    diff_ratio = float(mask.sum()) / float(mask.size)

    # Create overlay heatmap (red)
    overlay = np.zeros((live.height, live.width, 4), dtype=np.uint8)
    overlay[mask] = [255, 0, 0, 120]
    heatmap = Image.alpha_composite(live.convert("RGBA"), Image.fromarray(overlay, mode="RGBA"))
    return diff_ratio, heatmap


def inject_overlay(driver: webdriver.Chrome, ref_img: Image.Image, opacity: float = 0.35):
    buffer = io.BytesIO()
    ref_img.save(buffer, format="PNG")
    b64 = base64.b64encode(buffer.getvalue()).decode("ascii")
    script = f"""
    (function() {{
      let img = document.getElementById('_uiCompareOverlay');
      if (!img) {{
        img = document.createElement('img');
        img.id = '_uiCompareOverlay';
        img.style.position = 'absolute';
        img.style.top = '0px';
        img.style.left = '0px';
        img.style.zIndex = '999999';
        img.style.pointerEvents = 'none';
        document.body.appendChild(img);
      }}
      img.src = 'data:image/png;base64,{b64}';
      img.style.opacity = '{opacity}';
    }})();
    """
    driver.execute_script(script)


def get_computed_style(driver: webdriver.Chrome, selector: str, props: List[str]):
    script = """
    const sel = arguments[0];
    const props = arguments[1];
    const el = document.querySelector(sel);
    if (!el) return null;
    const cs = getComputedStyle(el);
    const out = {};
    props.forEach(p => out[p] = cs.getPropertyValue(p));
    return out;
    """
    try:
        return driver.execute_script(script, selector, props)
    except JavascriptException:
        return None


def get_rect(driver: webdriver.Chrome, selector: str):
    script = """
    const el = document.querySelector(arguments[0]);
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return {x: r.x, y: r.y, width: r.width, height: r.height, top: r.top, left: r.left, right: r.right, bottom: r.bottom};
    """
    try:
        return driver.execute_script(script, selector)
    except JavascriptException:
        return None