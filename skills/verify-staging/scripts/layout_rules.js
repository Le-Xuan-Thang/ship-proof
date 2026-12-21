// Measurable layout rules, evaluated in the page. Returns [{code, problem}].
// U-1 page wider than the viewport. U-2 a scroll container clips its content
// (desktop only: on a phone a sideways-scrolling table is fine). U-3 on a phone
// the page title starts below the first third of the screen. U-4 more primary
// buttons in the first screen than the reader can choose between. U-5 controls
// smaller than a fingertip on a phone.
(opts) => {
  const out = [];
  const vis = (el) => {
    const r = el.getBoundingClientRect(), s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none";
  };
  const name = (el) => el.tagName.toLowerCase() + (el.id ? "#" + el.id : "")
    + (el.className && typeof el.className === "string" ? "." + el.className.trim().split(/\s+/).join(".") : "");
  const doc = document.documentElement;
  if (doc.scrollWidth > innerWidth + 1)
    out.push({code: "U-1", problem: `page is ${doc.scrollWidth}px wide in a ${innerWidth}px window`});
  if (!opts.mobile) {
    for (const el of document.querySelectorAll("body *")) {
      const ox = getComputedStyle(el).overflowX;
      if ((ox === "auto" || ox === "scroll") && vis(el) && el.scrollWidth > el.clientWidth + 1)
        out.push({code: "U-2", problem: `${name(el)} clips ${el.scrollWidth}px of content into ${el.clientWidth}px`});
    }
  }
  if (opts.mobile) {
    const h1 = document.querySelector("h1");
    if (h1 && h1.getBoundingClientRect().top > innerHeight * opts.titleMax)
      out.push({code: "U-3", problem: `title starts at ${Math.round(h1.getBoundingClientRect().top)}px of ${innerHeight}px`});
    for (const el of document.querySelectorAll(opts.controls)) {
      const r = el.getBoundingClientRect();
      if (vis(el) && r.height < opts.minTap)
        out.push({code: "U-5", problem: `${name(el)} "${(el.innerText || el.value || "").trim().slice(0, 20)}" is ${Math.round(r.height)}px tall`});
    }
  }
  const primary = [...document.querySelectorAll(opts.primary)]
    .filter((el) => vis(el) && el.getBoundingClientRect().top < innerHeight);
  if (primary.length > opts.maxPrimary)
    out.push({code: "U-4", problem: `${primary.length} primary buttons in the first screen: `
      + primary.map((el) => (el.innerText || "").trim()).join(", ")});
  return out;
}
