"""Keep a layout's crop box inside the captured frame.

The capture window is a real macOS window, so when the display is short the OS clamps it (1024x1022
on 2026-12-11 to 12-13 instead of 1024x1730). ffmpeg's crop then either silently slides the box
(strip layouts, wrong framing) or fails (tall layout: "Invalid too big or non positive size").
"""


def fit_crop(crop, iw, ih):
    """crop is (x, y, w, h) for the nominal capture; returns a box inside iw x ih with the same aspect."""
    x, y, w, h = crop
    if w > iw or h > ih:
        k = min(iw / w, ih / h)
        nx = x + w / 2 - (w * k) / 2   # shrink around the same centre
        w, h = int(w * k) // 2 * 2, int(h * k) // 2 * 2
        x = int(nx + 0.5)
    x = max(0, min(x, iw - w))
    y = max(0, min(y, ih - h))
    return x, y, w, h
