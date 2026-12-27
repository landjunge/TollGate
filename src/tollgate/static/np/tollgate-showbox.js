/* Showbox tabs for the two TollGate side columns (family design, work plan 7bb627e45ec3, #811).
 * Each side offers an optional second tab next to its regular content. The player is the pinned
 * Showbox module (showbox.mjs, copied byte-for-byte from ThreadDesk); it exists only while its tab is
 * selected and its column is visible, so nothing is fetched otherwise. Texts come from data attributes. */
import { mountShowbox } from "./showbox.mjs";
import { mountFamilyShowbox } from "./showbox-family.mjs";

export function mountSideShowboxes(root) {
  const base = root.dataset.showboxBase || "";
  const locale = root.ownerDocument.documentElement.lang || "de";
  const doc = root.ownerDocument;
  for (const [seite, side] of [["links", "left"], ["rechts", "right"]]) {
    const el = id => doc.getElementById(id + side);
    const tabs = el("sbTabs"), main = el("sbMain"), show = el("sbShow");
    const paneMain = el("sbPaneMain"), paneShow = el("sbPaneShow"), host = el("sbHost");
    const toggle = el("sbToggle"), aside = doc.getElementById(side);
    if (!tabs || !host || !toggle || !aside) continue;
    const keyOn = `tollgate.showbox.${seite}.enabled`, keyTab = `tollgate.showbox.${seite}.tab`;
    const read = (key, fallback) => { try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; } };
    const write = (key, value) => { try { localStorage.setItem(key, value); } catch { /* storage blocked */ } };
    let enabled = Boolean(base) && read(keyOn, "true") !== "false";
    let selected = read(keyTab, "showbox") === "showbox" ? "showbox" : "main";
    let player = null;
    toggle.checked = enabled;
    toggle.disabled = !base;
    const visible = () => aside.getClientRects().length > 0;
    function update() {
      if (!enabled) selected = "main";
      tabs.hidden = !enabled;
      for (const [tab, pane, name] of [[main, paneMain, "main"], [show, paneShow, "showbox"]]) {
        const active = selected === name;
        tab.setAttribute("aria-selected", String(active));
        tab.tabIndex = active ? 0 : -1;
        pane.hidden = !active;
      }
      const wanted = enabled && selected === "showbox" && visible();
      if (wanted && !player) {
        player = mountFamilyShowbox(host, { app: "tollgate", side: seite, locale, baseUrl: base,
          helpUrl: "/static/np/hilfe-tollgate.json",
          mountProgram: (container, programOpen) => mountShowbox(container, { app: "tollgate", seite, baseUrl: base, locale,
            canSync: () => programOpen() && selected === "showbox" && visible() }) });
      } else if (!wanted && player) {
        player.destroy(); player = null; host.replaceChildren();
      }
    }
    function select(name) { selected = name; write(keyTab, name); update(); }
    main.addEventListener("click", () => select("main"));
    show.addEventListener("click", () => select("showbox"));
    tabs.addEventListener("keydown", event => {
      const order = [main, show], at = order.indexOf(doc.activeElement);
      if (at < 0) return;
      const target = { ArrowRight: order[(at + 1) % 2], ArrowLeft: order[(at + 1) % 2], Home: main, End: show }[event.key];
      if (!target) return;
      event.preventDefault(); target.focus(); target.click();
    });
    // Choosing a provider, model or account shows its details, even while the Showbox covers them.
    if (side === "right") doc.addEventListener("tollgate:select", () => { if (selected === "showbox") select("main"); });
    toggle.addEventListener("change", () => { enabled = toggle.checked; write(keyOn, String(enabled)); update(); });
    // The column is shown or hidden by the title-bar switches and the window width: follow it.
    new MutationObserver(update).observe(doc.getElementById("body"), { attributes: true, attributeFilter: ["class"] });
    addEventListener("resize", update);
    update();
  }
}
