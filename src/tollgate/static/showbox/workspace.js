import { mountShowbox } from "./showbox.mjs";

const english = document.documentElement.lang === "en";
const text = english
  ? { automatic: "Automatic", unavailable: "The campaign could not be loaded." }
  : { automatic: "Automatisch", unavailable: "Die Kampagne konnte nicht geladen werden." };
const baseUrl = "https://v2202608211799501333.goodsrv.de/showbox/v1/";

function desktopStorage(side) {
  const handler = window.webkit?.messageHandlers?.showboxStore;
  if (!handler) return undefined;

  function encode(buffer) {
    const bytes = new Uint8Array(buffer);
    const parts = [];
    for (let i = 0; i < bytes.length; i += 8192) {
      parts.push(String.fromCharCode(...bytes.subarray(i, i + 8192)));
    }
    return btoa(parts.join(""));
  }

  function convert(campaign, transform) {
    if (!campaign) return campaign;
    return { ...campaign, files: Object.fromEntries(Object.entries(campaign.files)
      .map(([path, bytes]) => [path, transform(bytes)])) };
  }

  async function send(action, value) {
    const raw = await handler.postMessage(JSON.stringify({ side, action, ...value }));
    const state = JSON.parse(raw);
    const decode = bytes => Uint8Array.from(atob(bytes), char => char.charCodeAt(0)).buffer;
    state.active = convert(state.active, decode);
    state.previous = convert(state.previous, decode);
    state.imported = Object.fromEntries(Object.entries(state.imported ?? {})
      .map(([id, campaign]) => [id, convert(campaign, decode)]));
    return state;
  }

  return {
    read: () => send("read"),
    accept: campaign => send("accept", { campaign: convert(campaign, encode) }),
    select: selection => send("select", { selection }),
    saveImported: campaign => send("import", { campaign: convert(campaign, encode) }),
    close() {},
  };
}

function installSide(side) {
  const aside = document.getElementById(side);
  const settings = document.querySelector(`[data-showbox-side="${side}"]`);
  const tabs = aside.querySelector(".tollgate-showbox-tabs");
  const controls = [...tabs.querySelectorAll("button")];
  const panels = controls.map(button => document.getElementById(button.getAttribute("aria-controls")));
  const [toggle, importFile] = settings.querySelectorAll("input");
  const campaignSelect = settings.querySelector("select");
  const status = settings.querySelector("[role=status]");
  const picker = settings.querySelector("[data-showbox-import]");
  const key = `tollgate.showbox.${side}.enabled`;
  let campaignTab = false;
  let explicitSelection = null;
  let player;
  let optionsKey;

  function displayTabs() {
    tabs.hidden = !toggle.checked;
    document.getElementById("body").classList.toggle(`showbox-${side}`, campaignTab);
    controls.forEach((button, index) => {
      const selected = index === Number(campaignTab);
      button.setAttribute("aria-selected", String(selected));
      button.tabIndex = selected ? 0 : -1;
      panels[index].hidden = !selected;
      if (toggle.checked) {
        panels[index].setAttribute("role", "tabpanel");
        panels[index].setAttribute("aria-labelledby", button.id);
      } else {
        panels[index].removeAttribute("role");
        panels[index].removeAttribute("aria-labelledby");
      }
    });
  }

  function populateOptions() {
    if (!player) return;
    const campaigns = player.listCampaigns();
    const key = JSON.stringify(campaigns.map(({ kampagne, version }) => [kampagne, version]));
    if (key !== optionsKey) {
      optionsKey = key;
      campaignSelect.replaceChildren(
        new Option(text.automatic, ""),
        ...campaigns.map(({ kampagne, version }) => new Option(`${kampagne} · ${version}`, kampagne)),
      );
    }
    campaignSelect.value = explicitSelection ?? "";
  }

  function update() {
    if (toggle.checked && !player) {
      const seite = side === "left" ? "links" : "rechts";
      player = mountShowbox(panels[1], {
        app: "tollgate", seite, baseUrl, locale: document.documentElement.lang,
        storage: desktopStorage(seite),
        onStatus({ selection }) {
          explicitSelection = selection;
          queueMicrotask(populateOptions);
        },
      });
    } else if (!toggle.checked && player) {
      campaignTab = false;
      player.destroy();
      player = undefined;
      status.hidden = true;
    }
    picker.hidden = !toggle.checked;
    displayTabs();
    populateOptions();
  }

  async function change(action) {
    if (!player) return;
    try {
      await action(player);
      status.hidden = true;
    } catch {
      status.textContent = text.unavailable;
      status.hidden = false;
      populateOptions();
    }
  }

  try {
    toggle.checked = localStorage.getItem(key) !== "false";
  } catch {
    toggle.checked = true;
  }
  settings.hidden = false;
  toggle.addEventListener("change", () => {
    try { localStorage.setItem(key, String(toggle.checked)); } catch {}
    update();
  });
  controls.forEach((button, index) => {
    button.addEventListener("click", () => {
      campaignTab = index === 1;
      displayTabs();
    });
    button.addEventListener("keydown", event => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const next = event.key === "Home" ? 0 : event.key === "End" ? 1 : 1 - index;
      controls[next].click();
      controls[next].focus();
    });
  });
  campaignSelect.addEventListener("change", () => {
    const selection = campaignSelect.value || null;
    change(controller => controller.selectCampaign(selection));
  });
  importFile.addEventListener("change", async () => {
    const file = importFile.files[0];
    if (file) await change(controller => controller.importCampaign(file));
    importFile.value = "";
  });
  update();
}

["left", "right"].forEach(installSide);
