"""Assertion and DOM helpers for the Dispatch UI smoke suite."""

from __future__ import annotations

import math

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError


class Failure(AssertionError):
    """A readable test failure with an expected/actual diff."""


def check(condition, label, detail=""):
    if not condition:
        raise Failure(f"{label}" + (f"\n    {detail}" if detail else ""))


def eq(actual, expected, label):
    if actual != expected:
        raise Failure(f"{label}\n    expected: {expected!r}\n    actual:   {actual!r}")


def neq(actual, unexpected, label):
    if actual == unexpected:
        raise Failure(f"{label}\n    did not expect: {unexpected!r}")


def contains(haystack, needle, label):
    if needle not in haystack:
        raise Failure(f"{label}\n    expected to contain: {needle!r}\n    actual:             {haystack!r}")


def text(page, selector):
    node = page.locator(selector).first
    if node.count() == 0:
        raise Failure(f"missing element {selector!r}")
    try:
        return (node.inner_text() or "").strip()
    except Exception:
        return (node.text_content() or "").strip()


def attr(page, selector, name):
    node = page.locator(selector).first
    if node.count() == 0:
        raise Failure(f"missing element {selector!r}")
    return node.get_attribute(name)


def count(page, selector):
    return page.locator(selector).count()


def visible(page, selector):
    node = page.locator(selector).first
    return node.count() > 0 and node.is_visible()


def wait_count(page, selector, expected, timeout=7000):
    try:
        page.wait_for_function(
            """([selector, expected]) =>
                 document.querySelectorAll(selector).length === expected""",
            arg=[selector, expected],
            timeout=timeout,
        )
    except PlaywrightTimeoutError as exc:
        actual = page.locator(selector).count()
        raise Failure(
            f"timed out waiting for {selector!r} count\n"
            f"    expected: {expected}\n    actual:   {actual}"
        ) from exc


def wait_text(page, selector, expected, timeout=7000):
    try:
        page.wait_for_function(
            """([selector, expected]) => {
                 const node = document.querySelector(selector);
                 return node && node.textContent.trim() === expected;
               }""",
            arg=[selector, expected],
            timeout=timeout,
        )
    except PlaywrightTimeoutError as exc:
        actual = text(page, selector) if count(page, selector) else "<missing>"
        raise Failure(
            f"timed out waiting for {selector!r} text\n"
            f"    expected: {expected!r}\n    actual:   {actual!r}"
        ) from exc


def box(page, selector):
    node = page.locator(selector).first
    if node.count() == 0:
        raise Failure(f"missing element {selector!r}")
    value = node.bounding_box()
    if value is None:
        raise Failure(f"element {selector!r} has no box (hidden?)")
    return value


def focus_info(page):
    return page.evaluate(
        """() => {
          const el = document.activeElement;
          if (!el || el === document.body) return {tag: 'BODY', id: '', cls: '', text: '', uid: 0};
          window.__focusIds = window.__focusIds || new WeakMap();
          window.__focusSeq = window.__focusSeq || 0;
          if (!window.__focusIds.has(el)) window.__focusIds.set(el, ++window.__focusSeq);
          const style = getComputedStyle(el);
          const rect = el.getBoundingClientRect();
          return {
            tag: el.tagName,
            uid: window.__focusIds.get(el),
            id: el.id || '',
            cls: typeof el.className === 'string' ? el.className : '',
            text: (el.textContent || '').trim().slice(0, 48),
            outlineStyle: style.outlineStyle,
            outlineWidth: style.outlineWidth,
            outlineColor: style.outlineColor,
            outlineOffset: style.outlineOffset,
            visible: rect.width > 0 && rect.height > 0 &&
                     rect.bottom > 0 && rect.top < innerHeight &&
                     rect.right > 0 && rect.left < innerWidth,
            hidden: Boolean(el.hidden),
            inFooter: Boolean(el.closest('footer')),
            inMain: Boolean(el.closest('main')),
          };
        }"""
    )


def focus_key(info):
    if info.get("tag") == "BODY":
        return "BODY"
    if info.get("uid"):
        return f"{info['tag']}#{info['uid']}"
    return f"{info.get('tag')}#{info.get('id')}.{info.get('cls')}"


def check_focus_ring(info, label):
    style = (info.get("outlineStyle") or "").lower()
    width = (info.get("outlineWidth") or "0px").replace("px", "")
    try:
        width_value = float(width)
    except ValueError:
        width_value = 0.0
    check(
        style not in ("none", "") and width_value >= 2,
        f"{label}: no visible focus ring",
        f"element={focus_key(info)!r} outline-style={style!r} outline-width={width!r} "
        f"outline-color={info.get('outlineColor')!r}",
    )
    check(
        info.get("outlineColor") not in ("transparent", "rgba(0, 0, 0, 0)"),
        f"{label}: focus ring is transparent",
        f"element={focus_key(info)!r}",
    )
    check(info.get("visible"), f"{label}: focused element is off-screen", f"element={focus_key(info)!r}")


OVERFLOW_JS = """() => {
  const de = document.documentElement;
  return {
    innerWidth: window.innerWidth,
    clientWidth: de.clientWidth,
    scrollWidth: de.scrollWidth,
    bodyScrollWidth: document.body.scrollWidth,
    scrollX: window.scrollX,
    innerHeight: window.innerHeight,
    scrollHeight: de.scrollHeight,
    bodyScrollHeight: document.body.scrollHeight,
    scrollY: window.scrollY,
  };
}"""


def overflow_metrics(page):
    return page.evaluate(OVERFLOW_JS)


def check_no_horizontal_overflow(page, label):
    m = overflow_metrics(page)
    check(
        m["scrollWidth"] <= m["innerWidth"] + 1,
        f"{label}: page has horizontal overflow",
        f"innerWidth={m['innerWidth']} document.scrollWidth={m['scrollWidth']} "
        f"body.scrollWidth={m['bodyScrollWidth']}",
    )
    check(
        m["scrollX"] == 0,
        f"{label}: page is scrolled sideways",
        f"scrollX={m['scrollX']}",
    )
    return m


CONTRAST_JS = r"""() => {
  const parse = (value) => {
    if (!value) return null;
    value = value.trim();
    if (value === 'transparent') return {r: 0, g: 0, b: 0, a: 0};
    let match = value.match(/^rgba?\(([^)]+)\)$/);
    if (match) {
      const parts = match[1].split(/[ ,/]+/).filter(Boolean).map(Number);
      if (parts.length < 3 || parts.some((n) => Number.isNaN(n))) return null;
      return {r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1};
    }
    match = value.match(/^color\(srgb\s+([^)]+)\)$/);
    if (match) {
      const parts = match[1].split(/[ ,/]+/).filter(Boolean).map(Number);
      if (parts.length < 3 || parts.some((n) => Number.isNaN(n))) return null;
      return {
        r: parts[0] * 255,
        g: parts[1] * 255,
        b: parts[2] * 255,
        a: parts.length > 3 ? parts[3] : 1,
      };
    }
    return null;
  };
  const blend = (top, bottom) => {
    const a = top.a + bottom.a * (1 - top.a);
    if (a === 0) return {r: 0, g: 0, b: 0, a: 0};
    return {
      r: (top.r * top.a + bottom.r * bottom.a * (1 - top.a)) / a,
      g: (top.g * top.a + bottom.g * bottom.a * (1 - top.a)) / a,
      b: (top.b * top.a + bottom.b * bottom.a * (1 - top.a)) / a,
      a,
    };
  };
  const resolveBg = (el) => {
    const stack = [];
    let node = el;
    while (node) {
      const color = parse(getComputedStyle(node).backgroundColor);
      if (color && color.a > 0.001) {
        stack.push(color);
        if (color.a >= 0.999) break;
      }
      node = node.parentElement;
    }
    let base = {r: 15, g: 16, b: 19, a: 1};
    for (let i = stack.length - 1; i >= 0; i -= 1) base = blend(stack[i], base);
    return base;
  };
  const channel = (value) => {
    const v = value / 255;
    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
  };
  const luminance = (color) =>
    0.2126 * channel(color.r) + 0.7152 * channel(color.g) + 0.0722 * channel(color.b);
  const ratio = (a, b) => {
    const l1 = luminance(a);
    const l2 = luminance(b);
    const light = Math.max(l1, l2);
    const dark = Math.min(l1, l2);
    return (light + 0.05) / (dark + 0.05);
  };
  const round = (n) => Math.round(n * 100) / 100;
  const results = [];
  for (const spec of window.__contrastSpecs || []) {
    const [label, selector] = spec;
    const candidates = [...document.querySelectorAll(selector)];
    const el = candidates.find((node) => {
      const style = getComputedStyle(node);
      const rect = node.getBoundingClientRect();
      return rect.width > 0 && rect.height > 0 &&
             style.display !== 'none' && style.visibility !== 'hidden' &&
             Number(style.opacity) > 0.1;
    });
    if (!el) {
      results.push({label, selector, missing: true});
      continue;
    }
    const fg = parse(getComputedStyle(el).color);
    const bg = resolveBg(el);
    if (!fg) {
      results.push({label, selector, unparsed: getComputedStyle(el).color});
      continue;
    }
    const composited = fg.a >= 0.999 ? fg : blend(fg, bg);
    results.push({
      label,
      selector,
      text: (el.textContent || '').trim().slice(0, 36),
      color: getComputedStyle(el).color,
      background: `rgb(${Math.round(bg.r)}, ${Math.round(bg.g)}, ${Math.round(bg.b)})`,
      ratio: round(ratio(composited, bg)),
    });
  }
  return results;
}"""


def contrast(page, specs):
    page.evaluate("(specs) => { window.__contrastSpecs = specs; }", specs)
    return page.evaluate(CONTRAST_JS)


def check_contrast(page, specs, threshold, label):
    results = contrast(page, specs)
    missing = [item["label"] for item in results if item.get("missing")]
    unparsed = [item for item in results if item.get("unparsed")]
    low = [item for item in results if "ratio" in item and item["ratio"] < threshold]
    details = []
    if missing:
        details.append("missing/visible target: " + ", ".join(missing))
    for item in unparsed:
        details.append(f"{item['label']}: could not parse color {item['unparsed']!r}")
    for item in low:
        details.append(
            f"{item['label']}: {item['ratio']}:1 ({item['color']} on {item['background']}, "
            f"text={item['text']!r})"
        )
    check(
        not details,
        f"{label}: text below {threshold}:1 or unreadable",
        "\n    ".join(details) if details else "",
    )
    ratios = [item["ratio"] for item in results if "ratio" in item]
    return min(ratios) if ratios else math.inf
