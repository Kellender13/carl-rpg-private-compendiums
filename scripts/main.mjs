const MODULE_ID = "carl-rpg-private-compendiums";
const DELETE_CLASS = "carl-rpg-private-achievement-delete";

Hooks.once("ready", () => {
  // The compendium macro emits only this fixed badge action. Verify the
  // sender is a GM and keep the display duration bounded on every client.
  game.socket.on(`module.${MODULE_ID}`, (message) => {
    if (message?.action !== "flash-new-achievement") return;
    if (!game.users.get(message.senderId)?.isGM) return;
    const overlay = document.createElement("div");
    overlay.className = "carl-new-achievement-flash";
    overlay.setAttribute("role", "status");
    overlay.setAttribute("aria-label", "New Achievement");
    const image = document.createElement("img");
    image.src = "https://assets.forge-vtt.com/6159b90bf8a8402a46d2fadc/DCC%20World/achievement-badge.webp";
    image.alt = "New Achievement";
    overlay.append(image);
    document.body.append(overlay);
    const duration = Math.max(1000, Math.min(5000, Number(message.duration) || 5000));
    overlay.style.setProperty("--carl-achievement-duration", `${duration}ms`);
    window.setTimeout(() => overlay.remove(), duration + 150);
  });

  const addControls = (app, html) => {
    const actor = app?.actor ?? app?.document;
    if (!game.user?.isGM || actor?.type !== "character") return;
    // ApplicationV2 passes an HTMLElement. Legacy sheet render hooks pass a
    // jQuery collection. Some wrappers expose the element as `.element`.
    const root = html?.element ?? html?.[0] ?? app?.element ?? html;
    if (!(root instanceof HTMLElement)) return;
    for (const row of root.querySelectorAll(".carl-achievement-row[data-item-id]")) {
      if (row.querySelector(`.${DELETE_CLASS}`)) continue;
      const button = document.createElement("button");
      button.type = "button";
      button.className = DELETE_CLASS;
      button.dataset.itemId = row.dataset.itemId;
      button.setAttribute("aria-label", "Remove this achievement from the crawler");
      button.title = "Remove achievement from crawler";
      button.innerHTML = '<i class="fa-solid fa-trash" aria-hidden="true"></i>';
      button.textContent = " Remove";
      const icon = document.createElement("i");
      icon.className = "fa-solid fa-trash";
      icon.setAttribute("aria-hidden", "true");
      button.prepend(icon);
      button.addEventListener("click", async (event) => {
        event.preventDefault();
        event.stopPropagation();
        const item = actor.items.get(button.dataset.itemId);
        if (!item || item.type !== "achievement" || item.parent?.id !== actor.id) return;
        const confirmed = await foundry.applications.api.DialogV2.confirm({
          window: { title: "Remove Achievement", icon: "fa-solid fa-trash" },
          content: `<p>Remove <strong>${foundry.utils.escapeHTML(item.name)}</strong> from ${foundry.utils.escapeHTML(actor.name)}?</p><p>This removes the awarded achievement from this crawler. It cannot be undone.</p>`,
        });
        if (confirmed === true) await item.delete();
      });
      row.append(button);
    }
  };

  // The Carl-RPG sheet is an ApplicationV2 sheet. Its generic render hook is
  // the stable event across the system's custom sheet subclasses; retain the
  // actor-specific hooks as compatibility fallbacks.
  Hooks.on("renderApplicationV2", addControls);
  Hooks.on("renderActorSheetV2", addControls);
  Hooks.on("renderActorSheet", addControls);
  console.info(`${MODULE_ID} | Achievement controls and broadcast flash ready.`);
});
