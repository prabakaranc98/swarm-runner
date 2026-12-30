(() => {
  "use strict";

  const sections = ["planning", "journal", "vision"];
  const storageKey = "swarm-planner-v1:" + document.title;
  const backupFormat = "swarm-planner";
  const backupVersion = 1;
  const state = { planning: [], journal: [], vision: [] };
  const editors = {};
  const status = document.getElementById("storage-status");
  const taskFilter = document.getElementById("task-filter");
  const dayFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
  const imageLimit = 1048576;
  const imageTypes = new Set(["image/png", "image/jpeg", "image/webp"]);

  const field = (id) => document.getElementById(id);
  const safeImage = (value) => typeof value === "string" && value.length <= 1_400_000
    && /^data:image\/(?:png|jpeg|webp);base64,[a-zA-Z0-9+/]+=*$/.test(value) ? value : "";

  function dateString(value) {
    if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return "";
    const day = new Date(value + "T12:00:00Z");
    return !Number.isNaN(day.getTime()) && day.toISOString().slice(0, 10) === value ? value : "";
  }

  function localDay() {
    const now = new Date();
    return [now.getFullYear(), now.getMonth() + 1, now.getDate()]
      .map((part) => String(part).padStart(2, "0")).join("-");
  }

  function dateLabel(value) {
    const day = new Date(value + "T12:00:00");
    return Number.isNaN(day.getTime()) ? value : dayFormat.format(day);
  }

  function normalizeEntry(section, item) {
    if (!item || typeof item.text !== "string") return null;
    const entry = { text: item.text };
    if (section === "planning") Object.assign(entry, { due: dateString(item.due), done: Boolean(item.done) });
    if (section === "journal") entry.date = dateString(item.date) || localDay();
    if (section === "vision") {
      Object.assign(entry, {
        group: typeof item.group === "string" ? item.group : "",
        next: typeof item.next === "string" ? item.next : "",
        image: safeImage(item.image),
      });
    }
    return entry;
  }

  function restore() {
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey) || "{}") || {};
      for (const section of sections) {
        if (!Array.isArray(saved[section])) continue;
        state[section] = saved[section].map((item) => normalizeEntry(section, item)).filter(Boolean);
      }
    } catch {
      status.textContent = "Browser storage is unavailable. Download a backup to keep your entries.";
    }
  }

  function persist(message, output = status) {
    try {
      localStorage.setItem(storageKey, JSON.stringify(state));
      output.textContent = message + " Saved in this browser.";
    } catch {
      output.textContent = message + " Changes stay in this session. Download a backup to keep them.";
    }
  }

  function downloadBackup() {
    const entries = Object.fromEntries(sections.map((section) => [section,
      state[section].map((item) => normalizeEntry(section, item)),
    ]));
    const text = JSON.stringify({ format: backupFormat, version: backupVersion, title: document.title, entries });
    const url = URL.createObjectURL(new Blob([text], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "planner-backup-" + localDay() + ".json";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function decodeBackup(text) {
    const backup = JSON.parse(text);
    if (backup?.format !== backupFormat || backup.version !== backupVersion) {
      throw new Error("Unsupported planner backup.");
    }
    return Object.fromEntries(sections.map((section) => {
      if (!Array.isArray(backup.entries?.[section])) throw new Error("Missing entries in backup.");
      const entries = backup.entries[section].map((item) => {
        const entry = normalizeEntry(section, item);
        if (!entry || Object.entries(entry).some(([key, value]) => item[key] !== value)) {
          throw new Error("Invalid entry in backup.");
        }
        return entry;
      });
      return [section, entries];
    }));
  }

  function mergeBackup(imported) {
    let added = 0;
    for (const section of sections) {
      const existing = new Map();
      for (const item of state[section]) {
        const key = JSON.stringify(normalizeEntry(section, item));
        existing.set(key, (existing.get(key) || 0) + 1);
      }
      for (const item of imported[section]) {
        const key = JSON.stringify(item);
        const copies = existing.get(key) || 0;
        if (copies > 0) existing.set(key, copies - 1);
        else {
          state[section].push(item);
          added++;
        }
      }
    }
    return added;
  }

  async function restoreBackup(input) {
    const file = input.files[0];
    if (!file || input.disabled) return;
    const result = field("backup-status");
    input.disabled = true;
    result.textContent = "Reading backup…";
    try {
      const imported = decodeBackup(await file.text());
      const added = mergeBackup(imported);
      if (added) {
        for (const section of sections) render(section);
        persist(`Restored ${added} ${added === 1 ? "entry" : "entries"}.`, result);
      } else {
        result.textContent = "No new entries in this backup.";
      }
    } catch {
      result.textContent = "This file could not be restored. Choose a planner backup (.json).";
    } finally {
      input.value = "";
      input.disabled = false;
    }
  }

  function show(section) {
    for (const button of document.querySelectorAll("[data-open]")) {
      const active = button.dataset.open === section;
      button.setAttribute("aria-pressed", String(active));
      field(button.dataset.open + "-panel").hidden = !active;
    }
  }

  function node(tag, className, text) {
    const element = document.createElement(tag);
    element.className = className;
    element.textContent = text;
    return element;
  }

  function button(label, handler) {
    const action = node("button", "secondary", label);
    action.type = "button";
    action.addEventListener("click", handler);
    return action;
  }

  function visibleEntries(section) {
    const entries = state[section];
    if (section === "journal") return [...entries].reverse().sort((a, b) => b.date.localeCompare(a.date));
    if (section !== "planning") return entries;
    const filtered = entries.filter((item) => taskFilter.value === "all" || (taskFilter.value === "done") === item.done);
    if (document.body.dataset.taskOrder === "deadline") {
      filtered.sort((a, b) => (a.due || "9999").localeCompare(b.due || "9999"));
    }
    return filtered;
  }

  function render(section, focusTask = null) {
    const list = field(section + "-items");
    const entries = visibleEntries(section);
    list.replaceChildren();
    field(section + "-empty").hidden = entries.length > 0;
    let focus = null;

    for (const item of entries) {
      const row = node("li", "entry", "");
      const actions = node("div", "entry-actions", "");
      const metadata = section === "planning" ? item.due && "Due " + dateLabel(item.due)
        : section === "journal" ? dateLabel(item.date) : item.group;
      if (metadata) row.append(node("p", "entry-meta", metadata));
      if (section === "vision" && item.image) {
        const image = document.createElement("img");
        image.src = item.image;
        image.alt = "Image for " + item.text;
        row.append(image);
      }
      row.append(node("p", "entry-text", item.text));

      if (section === "planning") {
        row.classList.toggle("done", item.done);
        const toggle = button(item.done ? "Reopen" : "Mark done", () => {
          item.done = !item.done;
          persist(item.done ? "Task completed." : "Task reopened.");
          render(section, item);
        });
        actions.append(toggle);
        if (item === focusTask) focus = toggle;
      }
      if (section === "vision" && item.next) {
        row.append(node("p", "next-step", "Next step · " + item.next));
        actions.append(button("Add to plan", () => {
          const exists = state.planning.some((task) => task.text === item.next && !task.done);
          if (!exists) state.planning.push({ text: item.next, due: "", done: false });
          persist(exists ? "That task is already in your plan." : "Next step added to your plan.");
          taskFilter.value = "all";
          render("planning");
          show("planning");
          field("planning").focus();
        }));
      }
      actions.append(button("Edit", () => edit(section, item)), button("Delete", () => {
        state[section].splice(state[section].indexOf(item), 1);
        if (editors[section].item === item) reset(section);
        persist("Entry deleted.");
        render(section);
        field(section).focus();
      }));
      row.append(actions);
      list.append(row);
    }
    const openCount = state.planning.filter((item) => !item.done).length;
    field("task-count").textContent = openCount + (openCount === 1 ? " open task" : " open tasks");
    if (focusTask) (focus || taskFilter).focus();
  }

  function reset(section) {
    const editor = editors[section];
    editor.item = null;
    editor.error.hidden = true;
    editor.form.reset();
    editor.save.textContent = editor.save.dataset.label;
    editor.cancel.hidden = true;
    if (section === "journal") field("journal-date").value = localDay();
    if (section === "vision") {
      field("vision-remove-image").hidden = true;
      field("vision-group")?.querySelector("[data-imported]")?.remove();
    }
  }

  function edit(section, item) {
    reset(section);
    const editor = editors[section];
    editor.item = item;
    editor.save.textContent = "Save changes";
    editor.cancel.hidden = false;
    field(section).value = item.text;
    if (section === "planning") field("task-due").value = item.due;
    if (section === "journal") field("journal-date").value = item.date;
    if (section === "vision") {
      field("vision-next").value = item.next;
      const group = field("vision-group");
      if (group) {
        if (item.group && !Array.from(group.options).some((option) => option.value === item.group)) {
          const option = new Option(item.group, item.group);
          option.dataset.imported = "";
          group.append(option);
        }
        group.value = item.group;
      }
      field("vision-remove-image").hidden = !item.image;
    }
    field(section).focus();
  }

  function readImage(file) {
    if (!imageTypes.has(file.type) || file.size > imageLimit) {
      throw new Error("Choose a JPEG, PNG or WebP image up to 1 MB.");
    }
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const image = safeImage(reader.result);
        if (image) resolve(image);
        else reject(new Error("This image could not be read."));
      };
      reader.onerror = () => reject(new Error("This image could not be read."));
      reader.readAsDataURL(file);
    });
  }

  async function submit(section) {
    const editor = editors[section];
    const text = field(section).value.trim();
    if (!text) {
      field(section).value = "";
      field(section).reportValidity();
      return;
    }
    const current = editor.item;
    const entry = { text };
    editor.error.hidden = true;
    editor.save.disabled = true;
    editor.cancel.disabled = true;
    try {
      if (section === "planning") Object.assign(entry, { due: dateString(field("task-due").value), done: current?.done ?? false });
      if (section === "journal") entry.date = dateString(field("journal-date").value) || localDay();
      if (section === "vision") {
        const file = field("vision-image").files[0];
        entry.next = field("vision-next").value.trim();
        entry.group = field("vision-group")?.value ?? current?.group ?? "";
        entry.image = file ? await readImage(file) : field("remove-image").checked ? "" : current?.image ?? "";
      }
      if (current && !state[section].includes(current)) return;
      if (current) Object.assign(current, entry);
      else state[section].push(entry);
      persist(current ? "Entry updated." : "Entry added.");
      if (section === "planning" && taskFilter.value === "done" && !entry.done) taskFilter.value = "all";
      reset(section);
      render(section);
      field(section).focus();
    } catch (error) {
      editor.error.textContent = error.message;
      editor.error.hidden = false;
    } finally {
      editor.save.disabled = false;
      editor.cancel.disabled = false;
    }
  }

  const today = field("today");
  today.dateTime = localDay();
  today.textContent = dateLabel(today.dateTime);
  restore();

  for (const open of document.querySelectorAll("[data-open]")) {
    open.addEventListener("click", () => show(open.dataset.open));
  }
  for (const cue of document.querySelectorAll("[data-cue]")) {
    cue.addEventListener("click", () => {
      const journal = field("journal");
      const prefix = journal.value ? journal.value.trimEnd() + "\n\n" : "";
      if (prefix.length + cue.dataset.cue.length + 1 <= journal.maxLength) {
        journal.value = prefix + cue.dataset.cue + "\n";
        journal.setSelectionRange(journal.value.length, journal.value.length);
      }
      journal.focus();
    });
  }
  for (const form of document.querySelectorAll("form[data-section]")) {
    const section = form.dataset.section;
    const cancel = form.querySelector("[data-cancel]");
    editors[section] = { form, cancel, save: form.querySelector("[data-save]"), error: field(section + "-error"), item: null };
    cancel.addEventListener("click", () => { reset(section); field(section).focus(); });
    form.addEventListener("submit", (event) => { event.preventDefault(); void submit(section); });
    reset(section);
    render(section);
  }
  taskFilter.addEventListener("change", () => render("planning"));
  field("backup-download").addEventListener("click", downloadBackup);
  field("backup-file").addEventListener("change", (event) => { void restoreBackup(event.currentTarget); });
  show(document.body.dataset.start);
})();
