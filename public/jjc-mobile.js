// Each history entry owns its DOM so Back and Forward keep scroll, pagination and disclosures.
(() => {
    const narrow = matchMedia("(max-width: 700px)");
    const root = document.documentElement;
    const matchup = !!document.getElementById("match-detail-modal");
    const layers = [];
    let depth = 0;
    let session;
    let pending = false;
    let originalScroll;

    function node(tag, cls, text) {
        const el = document.createElement(tag);
        el.className = cls;
        if (text != null) el.textContent = text;
        return el;
    }

    function button(label, action, cls = "mobile-action") {
        const el = node("button", cls, label);
        el.type = "button";
        el.onclick = action;
        return el;
    }

    function back(all = false) {
        if (!pending && depth) {
            pending = true;
            history.go(all ? -depth : -1);
        }
    }

    function display(next) {
        while (depth > next) layers[--depth].hide();
        root.classList.toggle("jjc-viewing", next > 0);
        while (depth < next) layers[depth++].show();
        if (!depth) {
            history.scrollRestoration = originalScroll;
        }
    }

    function push(layer) {
        if (!depth) {
            originalScroll = history.scrollRestoration;
            session = Date.now();
            history.replaceState({...history.state, jjcView: session, depth: 0}, "");
        }
        history.scrollRestoration = "manual";
        layers.splice(depth).forEach(old => old.dispose?.());
        layers.push(layer);
        history.pushState({...history.state, jjcView: session, depth: depth + 1}, "");
        display(depth + 1);
    }

    // The synced-matches page also listens for role URL changes. Local moves stay in this stack.
    window.addEventListener("popstate", event => {
        pending = false;
        if (!session || event.state?.jjcView !== session || (!depth && !event.state.depth)) {
            if (depth) display(0);
            return;
        }
        event.stopImmediatePropagation();
        if (event.state.depth) history.scrollRestoration = "manual";
        display(event.state.depth);
    }, true);

    document.addEventListener("keydown", event => {
        if (depth && event.key === "Escape") {
            event.preventDefault();
            event.stopImmediatePropagation();
            back();
        }
    }, true);

    function header(title, subtitle, sheet) {
        const bar = node("div", "mobile-header");
        const labels = node("div", "mobile-labels");
        labels.append(title, subtitle);
        const close = button("×", () => back(!sheet));
        close.ariaLabel = sheet ? "关闭说明" : "关闭并返回列表";
        if (!sheet) bar.append(button("‹ 返回", () => back()));
        bar.append(labels, close);
        return bar;
    }

    function panel(label, sheet = false) {
        const dialog = node("dialog", sheet ? "jjc-panel jjc-sheet" : "jjc-panel");
        const title = node("h3", "mobile-title", label);
        const subtitle = node("div", "mobile-subtitle");
        const body = node("div", "mobile-body");
        dialog.setAttribute("aria-label", label);
        dialog.append(header(title, subtitle, sheet), body);
        dialog.oncancel = e => { e.preventDefault(); back(); };
        dialog.onclick = e => { if (sheet && e.target === dialog) back(); };
        const controller = new AbortController();
        let scroll = 0;
        push({
            show() {
                document.body.append(dialog);
                dialog.showModal();
                body.scrollTop = scroll;
            },
            hide() {
                scroll = body.scrollTop;
                dialog.close();
                dialog.remove();
            },
            dispose() { controller.abort(); },
        });
        return {title, subtitle, body, signal: controller.signal};
    }

    function loading(container) {
        const status = node("div", "mobile-loading", "正在加载…");
        status.setAttribute("role", "status");
        container.replaceChildren(status);
    }

    async function read(url, signal) {
        const response = await fetch(url, {cache: "no-store", signal});
        if (!response.ok) throw new Error("HTTP " + response.status);
        return unwrapResponse(await response.json());
    }

    function recent(server, name) {
        const {body, signal} = panel(name + " · " + server);
        const more = node("div", "mobile-more");
        body.append(more);
        async function page(cursor) {
            loading(more);
            try {
                const endpoint = typeof roleRecentApiBase === "string" ? roleRecentApiBase : "/jx3bot/api/jjc/ranking-stats/role-recent";
                const url = new URL(endpoint, location.origin);
                url.searchParams.set("server", server);
                url.searchParams.set("name", name);
                if (cursor) url.searchParams.set("cursor", cursor);
                const data = await read(url, signal);
                if (!Array.isArray(data.recent_matches) || data.error) throw new Error();
                const rows = document.createDocumentFragment();
                for (const item of data.recent_matches) {
                    const row = button("", () => match(item.match_id, {server, name}), "mobile-record");
                    row.disabled = !item.match_id;
                    const time = matchup ? formatDetailTime(item.start_time) : formatTime(item.start_time);
                    row.append(node("strong", item.won ? "victory" : "defeat", item.won ? "胜利" : "失败"),
                        node("span", "", [item.kungfu, item.total_mmr ?? "—", time].filter(Boolean).join(" · ")),
                        node("span", "", "›"));
                    rows.append(row);
                }
                more.before(rows);
                more.textContent = body.children.length === 1 ? "暂无近期战绩" : "";
                const next = data.pagination?.next_cursor;
                if (data.pagination?.has_more && next != null && next !== cursor) {
                    more.append(button("加载更多", () => page(next)));
                }
            } catch {
                more.replaceChildren(button("战绩加载失败，点击重试", () => page(cursor)));
            }
        }
        page(0);
    }

    function enhance(body, detail, focus) {
        const players = [detail.team1, detail.team2].flatMap(team => team?.players_info || []);
        body.querySelectorAll(".team-player").forEach((card, index) => {
            const player = players[index];
            const server = card.dataset.playerServer || player.server;
            const name = card.dataset.playerName || player.role_name || player.person_name;
            const label = card.querySelector(".player-name");
            if (name && server && label) {
                label.replaceWith(button(label.textContent + " ›", () => recent(server, name), "mobile-name"));
            }
            card.classList.remove("is-clickable");
            const fold = node("details", "mobile-build");
            fold.open = card.classList.contains("focus") || (focus?.name === name && focus?.server === server);
            fold.append(node("summary", "", "装备与奇穴"), ...card.querySelectorAll(".player-section"));
            card.append(fold);
            for (const [selector, source, kind] of [
                [".icon-grid > .icon-chip:not(.empty)", player.armors, "装备"],
                [".talent-grid > .talent-chip:not(.empty-chip)", player.talents, "奇穴"],
            ]) {
                let items = source || [];
                if (!matchup && kind === "装备") {
                    const missing = (items || []).filter(item => item && !item.icon);
                    const grid = fold.querySelector(".icon-grid");
                    if (missing.length) {
                        grid.querySelector(".empty")?.remove();
                        missing.forEach(item => grid.append(node("button", "icon-chip", item.pos || "装备")));
                        items = [...items.filter(item => item?.icon), ...missing];
                    }
                }
                const valid = (items || []).filter(i => i && (matchup || (kind === "装备" || i.name)));
                fold.querySelectorAll(selector).forEach((chip, i) => {
                    const item = valid[i];
                    if (!item) return;
                    const open = () => {
                        const sheet = panel(item.name || kind, true);
                        for (const [key, text] of [["pos","部位"], ["quality","品质"], ["score","装分"]]) {
                            if (item[key] != null && item[key] !== "") sheet.body.append(node("p", "", text + " " + item[key]));
                        }
                        if (item.desc) sheet.body.append(node("p", "", item.desc));
                        if (!sheet.body.childElementCount) sheet.body.textContent = "暂无更多说明";
                    };
                    chip.removeAttribute("title");
                    chip.removeAttribute("aria-expanded");
                    chip.setAttribute("aria-label", item.name || kind);
                    chip.setAttribute("role", "button");
                    chip.tabIndex = 0;
                    chip.onclick = open;
                    if (chip.tagName !== "BUTTON") chip.onkeydown = e => {
                        if (["Enter", " "].includes(e.key)) { e.preventDefault(); open(); }
                    };
                });
            }
        });
    }

    function match(id, focus) {
        if (!id || (!depth && !narrow.matches)) return false;
        const view = panel("对局详情");
        const {body, title, subtitle, signal} = view;
        const key = String(id);
        async function load() {
            loading(body);
            try {
                const url = buildMatchDetailUrl(matchup ? Number(id) : id);
                if (!url) throw new Error();
                const data = matchDetailCache.get(key) || await read(url, signal);
                if (matchup && !isValidMatchDetailPayload(data)) throw new Error();
                if (data.unavailable) {
                    body.textContent = "对局 #" + key + " 暂无详情数据";
                    return;
                }
                if (!data.detail) throw new Error();
                if (matchup) renderMatchDetailModal(data, {
                    matchDetailTitle: title, matchDetailSubtitle: subtitle, matchDetailBody: body
                });
                else renderMatchDetailModal(data, focus, {title, subtitle, body});
                enhance(body, data.detail, focus);
                matchDetailCache.set(key, data);
            } catch {
                body.replaceChildren(button("对局加载失败，点击重试", load));
            }
        }
        load();
        return true;
    }

    // The ranking overlay already owns pagination, refresh and identity hints.
    function role(modal) {
        if (depth) return modal.classList.contains("mobile-role");
        if (!narrow.matches) return false;
        const bar = modal.querySelector(".modal-header");
        const body = modal.querySelector("#role-modal-body");
        const opener = document.activeElement;
        const prev = button("‹ 返回", () => back());
        const close = bar.querySelector(".modal-close");
        const exit = e => { e.stopPropagation(); back(true); };
        let scroll = 0;
        push({
            show() {
                bar.prepend(prev);
                close.addEventListener("click", exit);
                modal.classList.add("mobile-role");
                openModal(modal);
                body.scrollTop = scroll;
                prev.focus({preventScroll:true});
            },
            hide() {
                scroll = body.scrollTop;
                close.removeEventListener("click", exit);
                prev.remove();
                modal.classList.remove("mobile-role");
                modal.classList.remove("show");
                modal.setAttribute("aria-hidden", "true");
                document.body.style.overflow = "";
                opener?.focus({preventScroll:true});
            },
        });
        return true;
    }
    window.jjcMobile = {match, role};
})();
