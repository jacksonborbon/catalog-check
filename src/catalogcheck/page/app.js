{
  const data = JSON.parse(document.getElementById("data").textContent);
  const { tables } = data;
  const Checks = CatalogChecks(tables);
  const RULES = new Map(tables.rules.map((rule) => [rule.id, rule]));
  const $ = (id) => document.getElementById(id);
  const narrow = matchMedia("(max-width: 860px)");
  const EXAMPLE = "example";
  const SHOWN = 40; // how many to list before "Show more"

  // Build page elements without ever treating a title as HTML.
  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (key in node && !key.includes("-") && key !== "list") node[key] = value;
      else node.setAttribute(key, value);
    }
    node.append(...children.flat().filter((child) => child !== null && child !== undefined));
    return node;
  }
  const button = (className, text, onclick, more = {}) =>
    el("button", { type: "button", className, onclick, ...more }, text);
  const plural = (n, word) => `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;
  const listed = (words, last = "and") =>
    (words.length < 3 ? words.join(` ${last} `) : `${words.slice(0, -1).join(", ")}, ${last} ${words.at(-1)}`);
  const dot = (status) => el("i", { className: `dot ${status}`, "aria-hidden": "true" });
  const STATUS = { ready: "Ready to send", look: "Worth a look", fix: "Can't go out yet" };
  const TONE = { error: "fix", warning: "look" };

  // ---------- State ----------

  const state = { view: "todo", rule: null, release: null, filter: "all", query: "", more: false, pane: "list" };
  let file; // the open catalog and everything done to it
  let problems;
  let releases;

  function openFile(sheets, name, picks = {}) {
    const catalog = Checks.fromSheets(sheets, picks);
    file = { name, sheets, picks, catalog, done: [], undo: [] };
    Object.assign(state, { rule: null, release: null, filter: "all", query: "", more: false, pane: "list" });
    recheck();
  }
  const openExample = () => openFile([Checks.readCsv(data.catalog)], EXAMPLE);
  const keyOf = (p) => JSON.stringify([p.rule, p.field, p.rows, p.value]);
  const left = () => file.done.filter((one) => one.kind === "left");
  const changed = () => file.done.filter((one) => one.kind === "change");
  function recheck() {
    const skipped = new Set(left().map((one) => one.key));
    problems = Checks.check(file.catalog).filter((p) => !data.skip.includes(p.rule) && !skipped.has(keyOf(p)));
    releases = Checks.standing(file.catalog, problems);
  }
  const ready = () => releases.filter((release) => release.status === "ready").length;
  const rulesLeft = () => tables.rules.filter((rule) => problems.some((p) => p.rule === rule.id));

  // ---------- Changing things ----------

  // Every step keeps a copy of how things were, so it can be undone. `make` returns the
  // changes it made, and `say` turns what happened into the words for the pop-up.
  function step(make, say) {
    const { header, columns, cells } = file.catalog;
    const before = {
      cells: { header: [...header], columns: new Map(columns), cells: cells.map((row) => [...row]) },
      done: file.done,
      rule: state.rule,
    };
    const had = ready();
    const made = make() ?? [];
    file.undo = [...file.undo.slice(-49), before];
    file.done = [...together(made), ...file.done]; // the newest go first
    recheck();
    keepPlace();
    draw();
    const more = ready() - had;
    toast(`${say(made)}${more > 0 ? ` ${plural(more, "more release")} ${more === 1 ? "is" : "are"} ready to send.` : ""}`, { see: true, undo: true });
    return made;
  }
  // One line in the Done list for each problem, even if fixing it changed 12 songs.
  function together(made) {
    const groups = new Map();
    for (const { problem, ...one } of made) {
      if (!groups.has(problem)) groups.set(problem, { kind: "change", rule: one.rule, about: where(problem), cells: [] });
      groups.get(problem).cells.push(one);
    }
    return [...groups.values()];
  }
  function undo() {
    const { cells, done, rule } = file.undo.pop();
    Object.assign(file.catalog, cells);
    file.done = done;
    recheck();
    state.rule = rule;
    draw();
    toast("Undone.");
  }
  function startOver() {
    step(() => {
      const { header, columns, cells } = Checks.fromSheets(file.sheets, file.picks);
      Object.assign(file.catalog, { header, columns, cells });
      file.done = [];
    }, () => "Back to the start.");
  }

  // When the last problem of a kind is gone, move on to the next kind.
  function keepPlace() {
    if (!state.rule || problems.some((p) => p.rule === state.rule)) return;
    const order = tables.rules.map((rule) => rule.id);
    const { level } = RULES.get(state.rule);
    const others = rulesLeft();
    const after = (rule) => order.indexOf(rule.id) > order.indexOf(state.rule);
    const next = others.find((r) => r.level === level && after(r)) ?? others.find((r) => r.level === level) ?? others[0];
    Object.assign(state, { rule: next?.id ?? null, more: false });
  }

  const fixEasy = () => {
    const skipped = new Set(left().map((one) => one.key));
    const wanted = (p) => p.safe && !data.skip.includes(p.rule) && !skipped.has(keyOf(p));
    step(() => Checks.fix(file.catalog, wanted), (made) => `Fixed ${plural(together(made).length, "thing")}.`);
  };
  const leave = (some, said) => step(() => {
    const names = some.map((p) => ({ kind: "left", key: keyOf(p), rule: p.rule, about: where(p) }));
    file.done = [...names, ...file.done];
  }, () => said);

  // Something typed by hand. It gets checked like anything else, so say so if it's still wrong.
  function save(rows, field, value, title, rule = "typed") {
    step(() => Checks.apply(file.catalog, [{ rule, rows, changes: { [field]: value } }]), () => {
      const still = problems.find((p) => p.field === field && p.rows.some((row) => rows.includes(row)));
      return still ? `Saved "${title}", but it still needs work. ${still.message}` : `Saved "${title}".`;
    });
  }

  // Take back one thing from the Done list, along with anything done to the same cell since.
  function putBack(one) {
    step(() => {
      const at = file.done.indexOf(one);
      const cells = one.cells ?? [];
      for (const { row, field, before } of cells) file.catalog.set(row, field, before);
      const touches = (other) => other.cells?.some((a) => cells.some((b) => a.row === b.row && a.field === b.field));
      file.done = file.done.filter((other, i) => other !== one && !(i < at && touches(other)));
    }, () => `"${one.about[0]}" is back on the to-do list.`);
  }

  // ---------- The pop-up that says what just happened ----------

  let timer;
  function toast(text, { see = false, undo: canUndo = false } = {}) {
    const box = $("toast");
    const close = () => box.classList.remove("open");
    box.replaceChildren(el("p", {}, text), el("div", {},
      see && file.done.length && state.view !== "done"
        ? button("quiet", "See it in Done", () => { close(); show("done"); $("detail").focus({ preventScroll: true }); }) : null,
      canUndo ? button("quiet", "Undo", undo) : null));
    box.classList.add("open");
    clearTimeout(timer);
    const wait = () => { clearTimeout(timer); timer = setTimeout(close, 7000); };
    box.onmouseenter = box.onfocusin = () => clearTimeout(timer);
    box.onmouseleave = wait;
    wait();
  }

  // ---------- Top of the page ----------

  function drawTop() {
    const mine = file.name !== EXAMPLE;
    const total = releases.length;
    $("note").textContent = mine ? file.name : data.note;
    $("ready").textContent =
      total === 1 ? (ready() ? "This release is ready to send" : "This release isn't ready to send yet")
        : ready() === total ? `All ${total} releases are ready to send`
        : `${ready()} of ${plural(total, "release")} ${ready() === 1 ? "is" : "are"} ready to send`;
    $("counts").replaceChildren(
      ...Object.entries(STATUS).map(([status, words]) => {
        const count = releases.filter((release) => release.status === status).length;
        const bar = $("bar").querySelector(`.${status}`);
        bar.style.flex = `${count} 1 0`;
        bar.hidden = !count;
        return el("span", { hidden: !count }, dot(status), `${count} ${words.toLowerCase()}`);
      }));

    const simple = problems.filter((p) => p.safe).length;
    $("easy").replaceChildren(...[
      simple ? button("solid", `Fix the ${simple === 1 ? "easy one" : `${simple} easy ones`}`, fixEasy) : null,
      simple ? el("p", {}, "Only the ones with one right answer.") : null,
      !simple && problems.length ? el("p", {}, `The easy ones are done. ${problems.length} left for you to decide.`) : null,
      file.undo.length ? el("div", { className: "row" },
        button("quiet", "Undo", undo),
        file.done.length ? button("quiet", "Start over", startOver) : null) : null,
    ].filter(Boolean));

    const counts = { todo: ["To do", problems.length], releases: ["Releases", total], done: ["Done", file.done.length] };
    for (const [name, [words, count]] of Object.entries(counts)) {
      const tab = $(`tab-${name}`);
      const text = `${words} (${count.toLocaleString("en-US")})`;
      if (name === "done" && tab.textContent !== text && count) {
        tab.classList.remove("bump");
        requestAnimationFrame(() => tab.classList.add("bump"));
      }
      tab.textContent = text;
      tab.setAttribute("aria-selected", state.view === name);
      tab.tabIndex = state.view === name ? 0 : -1;
    }

    const missing = tables.expected.filter((field) => !file.catalog.has(field)).map(fieldName);
    const unknown = file.catalog.unknown();
    $("about").hidden = !mine || !(missing.length || unknown.length);
    $("about").replaceChildren(...[
      missing.length ? `There's no column for ${listed(missing, "or")}, so nothing checked ${missing.length === 1 ? "it" : "them"}. ` : "",
      unknown.length ? `${listed(unknown.map((name) => `"${name}"`))} ${unknown.length === 1 ? "wasn't" : "weren't"} recognized. ` : "",
      unknown.length ? button("quiet", "Match columns", () => toggleOwn(true, () => drawMatch(file.sheets, file.name))) : "",
    ]);
  }

  // ---------- One problem ----------

  const NAMES = { title: "song title", release: "release title", upc: "UPC", isrc: "ISRC", p_line: "P line", c_line: "C line" };
  const fieldName = (field) => NAMES[field] ?? tables.fields[field][0];
  const upper = (text) => text.replace(/^./, (letter) => letter.toUpperCase());
  const columnName = (field) => {
    const { header, columns } = file.catalog;
    return columns.has(field) ? header[columns.get(field)].trim() : upper(fieldName(field));
  };
  const shown = (text) => (Checks.clean(text) ? text : el("span", { className: "blank" }, "blank"));
  const titleOf = (row) => file.catalog.get(row, "title") || "No title";

  function where(p) {
    const { catalog } = file;
    const [first] = p.rows;
    const release = catalog.get(first, "release");
    const byRelease = tables.releaseFields.includes(p.field);
    const title = byRelease ? release : catalog.get(first, "title");
    const place = p.rows.length === 1 ? `row ${catalog.numbers[first]}` : plural(p.rows.length, "song");
    const about = [catalog.mainArtist(first), byRelease || !release || release === title ? "" : `on ${release}`, place];
    return [title || "No title", about.filter(Boolean).join(", ")];
  }

  function card(p) {
    const { catalog } = file;
    const [title, about] = where(p);
    const suggested = Object.entries(p.changes);
    const use = (changes) => step(() => Checks.apply(catalog, [{ ...p, changes }]), () => `Fixed "${title}".`);

    const actions = [];
    if (suggested.length) {
      actions.push(button("solid", "Use this", () => use(p.changes)));
      if (suggested.length === 1) actions.push(button("plain", "Type something else", (event) => typeIt(event.currentTarget)));
    } else actions.push(...choices(p, title, use));
    actions.push(button("quiet", "Leave it", () => leave([p], `Left "${title}" the way it is.`)));

    // Swap the buttons for a box to type in.
    function typeIt(from) {
      const row = from.closest(".row");
      row.replaceChildren(...typing(p, title), button("quiet", "Cancel", draw));
      row.querySelector("input").select();
    }

    return el("section", { className: "card" },
      el("h3", {}, title),
      el("p", { className: "muted" }, about),
      el("p", { className: "says" }, p.message),
      suggested.length || Checks.clean(p.value)
        ? el("dl", { className: "swap" },
          (suggested.length ? suggested : [[p.field, null]]).flatMap(([field, after]) => {
            const before = field === p.field ? p.value : catalog.raw(p.rows[0], field);
            return [
              el("dt", {}, columnName(field)),
              after === null ? el("dd", {}, shown(before)) : el("dd", {}, swap(before, after)),
            ];
          }))
        : null,
      el("div", { className: "row" }, actions));
  }
  const swap = (before, after) => [
    Checks.clean(before) ? el("s", { className: "was" }, before) : null,
    Checks.clean(before) ? " " : null,
    el("span", { className: "now" }, shown(after)),
  ].filter(Boolean);

  // What to offer when there's no suggestion.
  function choices(p, title, use) {
    if (p.field === "explicit") return tables.explicit.map((answer) => button("plain", answer, () => use({ explicit: answer })));
    if (p.rule === "date-format") {
      const dates = Checks.readDate(Checks.clean(p.value));
      if (dates.length > 1) return dates.map((date) => button("plain", Checks.sayDate(date), () => use({ [p.field]: date })));
    }
    if (p.field === "genre") {
      const select = el("select", { "aria-label": "Genre", onchange: () => use({ genre: select.value }) },
        el("option", { value: "", disabled: true, selected: true }, "Pick a genre"),
        tables.genres.map((genre) => el("option", {}, genre)));
      return [select];
    }
    return typing(p, title);
  }
  function typing(p, title) {
    const input = el("input", {
      value: Checks.clean(p.value),
      "aria-label": `${columnName(p.field)} for ${title}`,
      placeholder: p.field === "writers" ? "First and last name" : columnName(p.field),
      autocomplete: "off",
      spellcheck: false,
      onkeydown: (event) => { if (event.key === "Enter") done(); },
    });
    const done = () => {
      if (input.value !== p.value) return save(p.rows, p.field, input.value, title, p.rule);
      input.focus();
      return toast(input.value ? "That's what it already says. Type something new, or leave it." : "Type something first, or leave it.");
    };
    return [input, button("plain", "Save", done)];
  }

  function cards(list) {
    const visible = state.more ? list : list.slice(0, SHOWN);
    return [
      el("div", { className: "cards" }, visible.map(card)),
      list.length > visible.length
        ? button("plain", `Show ${list.length - visible.length} more`, () => { state.more = true; draw(); })
        : null,
    ];
  }

  // ---------- To do ----------

  const up = (words) => button("quiet up", `← ${words}`, () => { state.pane = "list"; draw(); });
  const outside = (words, url) => el("a", { href: url, target: "_blank", rel: "noopener" }, words);

  function drawTodo() {
    const rules = rulesLeft();
    if (!rules.some((rule) => rule.id === state.rule)) state.rule = rules[0]?.id ?? null;
    if (!rules.length) {
      return [[], [el("h2", {}, "Nothing left to do"), el("p", {}, "Every release is ready to send."), ...takeaway()]];
    }
    const items = [];
    for (const [level, heading] of [["error", "Has to be fixed"], ["warning", "Worth a look"]]) {
      const some = rules.filter((rule) => rule.level === level);
      if (!some.length) continue;
      items.push(el("h3", {}, dot(TONE[level]), heading));
      items.push(el("ul", {}, some.map((rule) => el("li", {},
        el("button", {
          type: "button",
          "aria-current": rule.id === state.rule,
          onclick: () => { Object.assign(state, { rule: rule.id, more: false, pane: "detail" }); draw(true); },
        },
        el("strong", {}, rule.title),
        el("span", {}, problems.filter((p) => p.rule === rule.id).length))))));
    }
    items.push(button("plain wide", "Copy as a list for each artist", copyList));

    const rule = RULES.get(state.rule);
    const mine = problems.filter((p) => p.rule === rule.id);
    const safe = mine.filter((p) => p.safe);
    const links = [rule.url ? outside(rule.source, rule.url) : null, rule.toolUrl ? outside("Look up an ISRC", rule.toolUrl) : null];
    const together = [
      safe.length > 1
        ? button("solid", `Fix ${safe.length === mine.length ? "all" : "the easy"} ${safe.length}`, () =>
          step(() => Checks.apply(file.catalog, safe), () => `Fixed all ${safe.length}.`))
        : null,
      mine.length > 1 ? button("plain", `Leave all ${mine.length}`, () => leave(mine, `Left all ${mine.length} the way they are.`)) : null,
    ].filter(Boolean);
    return [items, [
      up("Everything to do"),
      el("div", {},
        el("h2", {}, rule.title),
        el("p", { className: "why" }, rule.why),
        links.some(Boolean) ? el("p", { className: "source" }, links) : null),
      together.length ? el("div", { className: "row" }, together) : null,
      ...cards(mine),
    ]];
  }

  // ---------- Releases ----------

  function drawReleases() {
    const { catalog } = file;
    const count = (status) => releases.filter((release) => release.status === status).length;
    if (state.filter !== "all" && !count(state.filter)) state.filter = "all";
    const nameOf = (row) => catalog.get(row, "release") || titleOf(row);
    const artistOf = (row) => catalog.get(row, "release_artist") || catalog.mainArtist(row);

    const matching = () => {
      const words = Checks.clean(state.query).toLowerCase();
      const fields = ["release", "release_artist", "title", "artist", "isrc", "upc"];
      return releases.filter((release) =>
        (state.filter === "all" || release.status === state.filter) &&
        (!words || release.rows.some((row) => fields.some((field) => catalog.get(row, field).toLowerCase().includes(words)))));
    };
    if (!releases.some((release) => release.rows[0] === state.release)) state.release = (matching()[0] ?? releases[0]).rows[0];
    const results = () => {
      const found = matching();
      return el("ul", {}, found.length ? found.map((release) => {
        const [row] = release.rows;
        return el("li", {}, el("button", {
          type: "button",
          "aria-current": row === state.release,
          onclick: () => { Object.assign(state, { release: row, more: false, pane: "detail" }); draw(true); },
        },
        el("strong", {}, nameOf(row)),
        el("small", {}, [artistOf(row), plural(release.rows.length, "song")].filter(Boolean).join(", ")),
        el("i", { className: `dot ${release.status}`, role: "img", "aria-label": STATUS[release.status] })));
      }) : el("li", { className: "muted" }, "Nothing matches that."));
    };
    let shownNow = results();
    const items = [
      el("input", {
        type: "search", className: "search", placeholder: "Find a song, artist or code", "aria-label": "Find a song, artist or code",
        value: state.query,
        oninput: (event) => {
          state.query = event.target.value;
          const next = results();
          shownNow.replaceWith(next);
          shownNow = next;
        },
      }),
      el("div", { className: "chips" }, [["all", "All"], ...Object.entries(STATUS)]
        .filter(([status]) => status === "all" || count(status))
        .map(([status, words]) => button("chip", words, () => { state.filter = status; draw(); }, { "aria-pressed": state.filter === status }))),
      shownNow,
    ];

    const release = releases.find((one) => one.rows[0] === state.release);
    const mine = problems.filter((p) => p.rows.some((row) => release.rows.includes(row)));
    // A value you can click to change. Release details cover every song that has the same one.
    const cell = (row, field) => {
      const value = catalog.raw(row, field);
      const forAll = tables.releaseFields.includes(field);
      const rows = forAll ? release.rows.filter((r) => catalog.raw(r, field) === value) : [row];
      const found = mine.filter((p) => p.rows.includes(row) && p.field === field);
      const level = found.some((p) => RULES.get(p.rule).level === "error") ? "fix" : "look";
      const title = forAll ? nameOf(row) : titleOf(row);
      const node = button(`cell${found.length ? ` flag ${level}` : ""}`, shown(value), () => {
        const input = el("input", { value, className: "cell", "aria-label": `${columnName(field)} for ${title}`, spellcheck: false, autocomplete: "off" });
        const options = { genre: tables.genres, explicit: tables.explicit, type: ["Single", "EP", "Album"] }[field];
        if (options) input.setAttribute("list", `options-${field}`);
        let over = false;
        const finish = (keep) => {
          if (over) return;
          over = true;
          if (keep && input.value !== value) save(rows, field, input.value, title);
          else input.replaceWith(node);
        };
        input.addEventListener("keydown", (event) => {
          if (event.key === "Enter") finish(true);
          if (event.key === "Escape") { finish(false); node.focus(); }
        });
        input.addEventListener("blur", () => finish(true));
        node.replaceWith(input);
        input.select();
      }, { title: found.length ? found.map((p) => RULES.get(p.rule).title).join(", ") : "Change this" });
      return node;
    };
    const [first] = release.rows;
    const facts = ["release_date", "type", "label", "upc", "genre", "p_line", "c_line"].filter((field) => catalog.has(field));
    const columns = ["track", "title", "version", "artist", "featured", "isrc", "length", "explicit", "writers"].filter(
      (field) => catalog.has(field) && (!["version", "featured"].includes(field) || release.rows.some((row) => catalog.get(row, field))));
    return [items, [
      up("All releases"),
      el("div", {},
        el("h2", {}, nameOf(first)),
        el("p", { className: "muted" }, artistOf(first)),
        el("p", { className: "why row" }, dot(release.status),
          `${STATUS[release.status]}${mine.length ? `, ${plural(mine.length, "thing")} to do` : ""}`)),
      facts.length ? el("dl", { className: "facts" }, facts.map((field) => el("div", {}, el("dt", {}, columnName(field)), el("dd", {}, cell(first, field))))) : null,
      el("p", { className: "muted" }, "Click anything to change it."),
      el("div", { className: "scroll" }, el("table", {},
        el("thead", {}, el("tr", {}, columns.map((field) => el("th", { scope: "col" }, columnName(field))))),
        el("tbody", {}, release.rows.map((row) => el("tr", {}, columns.map((field) => el("td", { className: field }, cell(row, field)))))))),
      ...[["genre", tables.genres], ["explicit", tables.explicit], ["type", ["Single", "EP", "Album"]]].map(([field, options]) =>
        el("datalist", { id: `options-${field}` }, options.map((value) => el("option", { value })))),
      ...(mine.length ? cards(mine) : []),
    ]];
  }

  // ---------- Done ----------

  function drawDone() {
    if (!file.done.length) {
      return [[], [el("h2", {}, "Nothing here yet"),
        el("p", { className: "why" }, "When you fix something or leave it alone, it moves here. You can put it back any time.")]];
    }
    const [some, alone] = [changed(), left()];
    const visible = state.more ? some : some.slice(0, SHOWN * 2);
    const back = (one) => button("quiet", "Put back", () => putBack(one), { "aria-label": `Put back ${one.about[0]}` });
    // Which columns a fix touched, and what each one said before.
    const parts = (one) => [...new Map(one.cells.map((cell) => [cell.field, cell])).values()];
    return [[], [
      el("h2", {}, [some.length ? `${some.length} fixed` : "", alone.length ? `${alone.length} left alone` : ""].filter(Boolean).join(", ")),
      ...takeaway(),
      alone.length ? el("section", {},
        el("h3", {}, "Left alone"),
        el("ul", { className: "alone" }, alone.map((one) => el("li", {},
          el("div", {}, el("strong", {}, one.about[0]), el("p", { className: "muted" }, `${RULES.get(one.rule).title}. ${one.about[1]}`)),
          back(one))))) : null,
      some.length ? el("section", {},
        alone.length ? el("h3", {}, "Fixed") : null,
        el("table", { className: "history" },
          el("thead", {}, el("tr", {}, ["What", "Problem", "Change", ""].map((name) => el("th", { scope: "col" }, name)))),
          el("tbody", {}, visible.map((one) => el("tr", {},
            el("td", {}, el("strong", {}, one.about[0]), el("p", { className: "muted" }, one.about[1])),
            el("td", {}, RULES.get(one.rule)?.title ?? "Typed in"),
            el("td", {}, parts(one).map((cell) => el("p", {}, `${columnName(cell.field)}: `, swap(cell.before, cell.after)))),
            el("td", {}, back(one))))))) : null,
      some.length > visible.length
        ? button("plain", `Show ${some.length - visible.length} more`, () => { state.more = true; draw(); })
        : null,
    ]];
  }

  const VIEWS = { todo: drawTodo, releases: drawReleases, done: drawDone };
  function draw(moved = false) {
    drawTop();
    const [list, detail] = VIEWS[state.view]();
    const scrolled = $("list").scrollTop;
    $("view").dataset.pane = state.pane;
    $("view").dataset.view = state.view;
    $("view").setAttribute("aria-labelledby", `tab-${state.view}`);
    $("list").hidden = !list.length;
    $("list").replaceChildren(...list);
    $("list").scrollTop = scrolled;
    $("detail").replaceChildren(...detail.filter(Boolean));
    if (moved === true) {
      if ($("detail").getBoundingClientRect().top < 0 || narrow.matches) $("view").scrollIntoView();
      $("detail").focus({ preventScroll: true });
    }
  }
  function show(view) {
    Object.assign(state, { view, more: false, pane: "list" });
    draw();
  }

  // ---------- Taking things with you ----------

  function download(name, blob) {
    const url = URL.createObjectURL(blob);
    el("a", { href: url, download: name }).click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const baseName = () => (file.name === EXAMPLE ? "catalog" : file.name.replace(/\.[^.]*$/, ""));
  function changesSheet() {
    const { catalog } = file;
    return [["Row", "Release", "Title", "Column", "Before", "After", "Why"], ...changed().flatMap((one) => one.cells).map((one) => [
      String(catalog.numbers[one.row]), catalog.get(one.row, "release"), catalog.get(one.row, "title"),
      columnName(one.field), one.before, one.after, RULES.get(one.rule)?.title ?? "Typed in",
    ])];
  }
  function takeaway() {
    const { catalog } = file;
    if (!changed().length) return [];
    return [
      el("div", { className: "row" },
        button("solid", "Download for Excel", () =>
          download(`${baseName()}-fixed.xlsx`, Sheets.write([["Catalog", [catalog.header, ...catalog.cells]], ["Changes", changesSheet()]]))),
        // The mark at the front tells Excel the file is UTF-8, so accents survive.
        button("plain", "Download as CSV", () =>
          download(`${baseName()}-fixed.csv`, new Blob([`\ufeff${catalog.toCsv()}`], { type: "text/csv;charset=utf-8" })))),
      el("p", { className: "why" }, "The Excel file keeps every digit of your codes, and lists what changed on a second sheet."),
      el("p", { className: "why" }, "Nothing changes in stores until you send it to your distributor. If a song is already out, keep its ISRC the same so its plays carry over."),
    ];
  }

  // What's left, grouped by who it's about, so each artist can be sent their own part.
  function asText() {
    const { catalog } = file;
    const artists = new Map();
    for (const p of problems) {
      const artist = catalog.get(p.rows[0], "release_artist") || catalog.mainArtist(p.rows[0]) || "No artist";
      const [title] = where(p);
      if (!artists.has(artist)) artists.set(artist, []);
      artists.get(artist).push(`- ${title}: ${RULES.get(p.rule).title}. ${p.message}`);
    }
    return [...artists].map(([artist, lines]) => `${artist}\n${lines.join("\n")}`).join("\n\n");
  }
  async function copyList() {
    try {
      await navigator.clipboard.writeText(asText());
      toast("Copied. Paste it into an email or a message.");
    } catch {
      // Some browsers don't allow copying from here, so give them the file instead.
      download(`${baseName()}-to-do.txt`, new Blob([asText()], { type: "text/plain;charset=utf-8" }));
      toast("Saved the list as a file.");
    }
  }

  // ---------- Your own file ----------

  const own = $("own");
  function drawOwn(wrong = "") {
    const input = el("input", { type: "file", id: "file", accept: ".xlsx,.csv,.tsv,.txt", onchange: () => read(input.files[0]) });
    own.replaceChildren(
      el("h2", {}, "Check your own file"),
      el("p", {}, "Pick an Excel file or CSV with one row per song, or drop it here. It stays on your computer."),
      wrong ? el("p", { className: "wrong", role: "alert" }, wrong) : "",
      el("div", { className: "row" },
        input,
        el("label", { htmlFor: "file", className: "solid" }, "Pick a file"),
        file.name === EXAMPLE ? "" : button("plain", "Go back to the example", () => { openExample(); toggleOwn(false); show("todo"); }),
        button("quiet", "Get a blank one to fill in", () => {
          const names = Object.keys(tables.fields).map((key) => upper(tables.fields[key][0]).replace(/^(Upc|Isrc)$/, (name) => name.toUpperCase()));
          download("catalog-template.xlsx", Sheets.write([["Catalog", [names]]]));
        })));
  }

  // Let somebody say what each column is when the names don't give it away.
  function drawMatch(sheets, name, wrong = "") {
    let rows = file.name === name ? [file.catalog.header, ...file.catalog.cells] : null;
    let asked = rows ? file.catalog.unknown() : null;
    if (!rows) {
      rows = sheets.find((some) => some.some((row) => row.some(Checks.clean))) ?? [[]];
      rows = rows.slice(rows.findIndex((row) => row.filter(Checks.clean).length > 1));
      asked = rows[0].filter(Checks.clean);
    }
    const guesses = Checks.matchColumns(rows[0], {});
    const selects = asked.map((column) => {
      const at = rows[0].indexOf(column);
      const sample = rows.slice(1).map((row) => row[at]).find((value) => value && Checks.clean(value)) ?? "";
      const guess = [...guesses].find(([, index]) => index === at)?.[0] ?? "";
      const select = el("select", { "aria-label": `What is ${column}?` },
        el("option", { value: "" }, "Skip this one"),
        Object.keys(tables.fields).map((key) => el("option", { value: key, selected: key === guess }, upper(fieldName(key)))));
      return { column, select, row: el("li", {}, el("div", {}, el("strong", {}, column), el("p", {}, sample)), select) };
    });
    own.replaceChildren(
      el("h2", {}, "What are these columns?"),
      el("p", {}, asked.length === rows[0].filter(Checks.clean).length
        ? "Some of these names weren't familiar. Pick which one is the song title, and which is the artist, release or ISRC. Anything you skip stays in your file."
        : "These weren't familiar. Anything you skip stays in your file, but nothing checks it."),
      wrong ? el("p", { className: "wrong", role: "alert" }, wrong) : "",
      el("ul", { className: "match" }, selects.map(({ row }) => row)),
      el("div", { className: "row" },
        button("solid", "Check it", () => {
          const picks = { ...(file.name === name ? file.picks : {}) };
          for (const { column, select } of selects) if (select.value) picks[column] = select.value;
          try {
            openFile(sheets, name, picks);
          } catch (error) {
            drawMatch(sheets, name, error.message);
            return;
          }
          opened();
        }),
        button("quiet", "Cancel", () => toggleOwn(false))));
  }
  function toggleOwn(open = own.hidden, make = drawOwn) {
    own.hidden = !open;
    $("open").setAttribute("aria-expanded", open);
    if (!open) return;
    make();
    own.scrollIntoView({ block: "nearest" });
  }
  function opened() {
    toggleOwn(false);
    show("todo");
    toast(`Opened ${file.name}. ${$("ready").textContent}.`);
  }

  async function read(picked) {
    if (!picked) return;
    const bytes = new Uint8Array(await picked.arrayBuffer());
    const starts = (...codes) => codes.every((code, i) => bytes[i] === code);
    let sheets;
    try {
      if (starts(0x50, 0x4b)) sheets = await Sheets.read(bytes);
      else if (starts(0xd0, 0xcf)) throw new Error("That's an older Excel file, or it has a password. Save it as a regular .xlsx and try again.");
      else sheets = [Checks.readCsv(new TextDecoder("utf-8", { fatal: true }).decode(bytes))];
    } catch (error) {
      drawOwn(error.name === "TypeError" ? "That file couldn't be read. Try the Excel version of it." : error.message);
      return;
    }
    try {
      openFile(sheets, picked.name);
    } catch (error) {
      if (error.rows) drawMatch(sheets, picked.name);
      else drawOwn(error.message);
      return;
    }
    opened();
  }
  $("open").addEventListener("click", () => toggleOwn());
  for (const type of ["dragover", "dragleave", "drop"]) {
    addEventListener(type, (event) => {
      if (!event.dataTransfer?.types.includes("Files")) return;
      event.preventDefault();
      if (type === "dragover" && own.hidden) toggleOwn(true);
      own.classList.toggle("over", type === "dragover");
      if (type === "drop") read(event.dataTransfer.files[0]);
    });
  }

  // ---------- Getting around ----------

  const tabs = Object.keys(VIEWS);
  for (const name of tabs) {
    $(`tab-${name}`).addEventListener("click", () => show(name));
    $(`tab-${name}`).addEventListener("keydown", (event) => {
      const move = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!move) return;
      const next = tabs[(tabs.indexOf(name) + move + tabs.length) % tabs.length];
      show(next);
      $(`tab-${next}`).focus();
    });
  }
  narrow.addEventListener("change", () => draw());

  // Links that open the page on one use. Each one starts over from the example.
  const worst = () => {
    const count = (release) => new Set(problems.filter((p) => p.rows.some((row) => release.rows.includes(row))).map((p) => p.rule)).size;
    return releases.reduce((a, b) => (count(b) > count(a) ? b : a)).rows[0];
  };
  const pickRule = (...wanted) => wanted.find((id) => problems.some((p) => p.rule === id)) ?? null;
  const LINKS = {
    "release": () => Object.assign(state, { view: "releases", release: worst(), pane: "detail" }),
    "cleanup": () => { state.view = "done"; fixEasy(); },
    "codes": () => Object.assign(state, { view: "todo", rule: pickRule("isrc-shared", "isrc-split"), pane: "detail" }),
    "names": () => Object.assign(state, { view: "todo", rule: pickRule("artist-style", "artist-typo"), pane: "detail" }),
    "todo": () => { fixEasy(); Object.assign(state, { view: "todo", rule: pickRule("writers-missing"), pane: "detail" }); },
    "yours": () => { state.view = "todo"; toggleOwn(true); },
  };
  function follow() {
    const link = LINKS[location.hash.slice(1)];
    if (!link) return;
    $("toast").classList.remove("open");
    openExample();
    toggleOwn(false);
    link();
    draw();
  }

  openExample();
  state.rule = pickRule("artist-style"); // the easiest one to follow at a glance
  draw();
  follow();
  addEventListener("hashchange", follow);

  // The way back to the site that links here. Inside another page it isn't needed. Someone
  // who came from that site goes back to where they were on it.
  const back = $("back");
  if (back && window.top !== window) back.hidden = true;
  back?.addEventListener("click", (event) => {
    const cameFrom = document.referrer && new URL(document.referrer).origin === location.origin;
    if (!cameFrom || history.length < 2 || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    history.back();
  });
}
