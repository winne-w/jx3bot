// A single viewport-positioned hint keeps long descriptions out of scrollable grids.
(() => {
    const desktop = matchMedia("(min-width: 701px)");
    const selector = "#match-modal .talent-chip[data-desc], #match-detail-modal [data-detail-item], .detail-kungfu-wrap[data-tooltip]";
    const hint = document.createElement("div");
    hint.className = "jjc-tooltip";
    hint.setAttribute("role", "tooltip");
    let active, anchorTop;

    function hide() {
        hint.remove();
        active = null;
    }

    function show(chip) {
        const description = chip.dataset.desc || chip.dataset.tooltip;
        if (!description || !desktop.matches) return hide();
        active = chip;
        hint.textContent = description;
        document.body.append(hint);
        const rect = chip.getBoundingClientRect();
        anchorTop = rect.top;
        const x = rect.left + (rect.width - hint.offsetWidth) / 2;
        const above = rect.top - hint.offsetHeight - 8;
        const below = rect.bottom + 8;
        hint.style.left = Math.max(8, Math.min(x, document.documentElement.clientWidth - hint.offsetWidth - 8)) + "px";
        hint.style.top = Math.max(8, above >= 8 ? above : Math.min(below, innerHeight - hint.offsetHeight - 8)) + "px";
    }

    document.addEventListener("mouseover", event => {
        const chip = event.target.closest(selector);
        if (chip && chip !== active) show(chip);
    });
    document.addEventListener("mouseout", event => {
        if (active && !active.contains(event.relatedTarget) && active.getAttribute("aria-expanded") !== "true") hide();
    });
    document.addEventListener("click", event => {
        const chip = event.target.closest("#match-detail-modal [data-detail-item]");
        if (chip?.getAttribute("aria-expanded") === "true") show(chip);
        else hide();
    });
    document.addEventListener("keydown", event => {
        if (event.key === "Escape" || event.key === "Tab") hide();
    }, true);
    document.addEventListener("scroll", () => {
        // A queued scroll event can arrive after the pointer entered the new chip.
        if (active && active.getBoundingClientRect().top !== anchorTop) hide();
    }, true);
    window.addEventListener("resize", hide);
})();
