{
  const data = JSON.parse(document.getElementById("data").textContent);
  const { tables } = data;
  const Checks = CatalogChecks(tables);
  const RULES = new Map(tables.rules.map((rule) => [rule.id, rule]));
  const $ = (id) => document.getElementById(id);
  const narrow = matchMedia("(max-width: 860px)");
  const EXAMPLE = "example";
  const SHOWN = 40; // cards on screen before "Show more"

  // Build page elements without ever treating a title as HTML.
  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(props)) {
      if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (key in node && !key.includes("-")) node[key] = value;
      else node.setAttribute(key, value);
    }
    node.append(...children.flat().filter((child) => child !== null && child !== undefined));
    return node;
  }
  const button = (className, text, onclick, more = {}) =>
    el("button", { type: "button", className, onclick, ...more }, text);
  const plural = (n, word) => `${n.toLocaleString("en-US")} ${word}${n === 1 ? "" : "s"}`;
  const dot = (status) => el("i", { className: `dot ${status}`, "aria-hidden": "true" });
  const STATUS = { ready: "Ready to send", look: "Worth a look", fix: "Can't go out yet" };
  const TONE = { error: "fix", warning: "look" };

  // ---------- State ----------

  const state = { view: "problems", rule: null, release: null, filter: "all", more: false, note: "", pane: "list" };
  let file; // the open catalog, everything done to it, and what that leaves
  let problems;
  let releases;

  function openFile(text, name) {
    const catalog = Checks.parse(text);
    file = { name, text, catalog, changes: [], undo: [], left: new Set() };
    Object.assign(state, { rule: null, release: null, filter: "all", more: false, note: "", pane: "list" });
    recheck();
  }
  const keyOf = (p) => JSON.stringify([p.rule, p.field, p.rows, p.value]);
  function recheck() {
    const found = Checks.check(file.catalog).filter((p) => !data.skip.includes(p.rule));
    problems = found.filter((p) => !file.left.has(keyOf(p)));
    releases = Checks.standing(file.catalog, problems);
  }

  // Every change keeps a copy of how things were, so it can be undone.
  const copyOf = ({ header, columns, cells }) =>
    ({ header: [...header], columns: new Map(columns), cells: cells.map((row) => [...row]) });
  function change(make, said) {
    const before = { ...copyOf(file.catalog), changes: file.changes, left: new Set(file.left), rule: state.rule };
    const had = ready();
    const made = make() ?? [];
    file.undo = [...file.undo.slice(-49), before];
    file.changes = [...made, ...file.changes]; // the newest go first
    recheck();
    keepPlace();
    const more = ready() - had;
    const news = more > 0 ? ` ${plural(more, "more release")} ready to send.` : "";
    state.note = (said ?? "") + (said ? news : "");
    draw();
    $("said").textContent = `${said ?? "Done."}${news}`;
  }
  function undo() {
    const { changes, left, rule, ...cells } = file.undo.pop();
    Object.assign(file.catalog, cells);
    Object.assign(file, { changes, left });
    recheck();
    Object.assign(state, { rule, note: "" });
    draw();
    $("said").textContent = "Undone.";
  }
  const ready = () => releases.filter((release) => release.status === "ready").length;
  const easy = () => problems.filter((p) => p.safe);
  const rulesLeft = () => tables.rules.filter((rule) => problems.some((p) => p.rule === rule.id));

  // When the last problem of a kind is gone, move on to the next kind.
  function keepPlace() {
    if (state.rule && !problems.some((p) => p.rule === state.rule)) {
      const order = tables.rules.map((rule) => rule.id);
      const level = RULES.get(state.rule).level;
      const left = rulesLeft();
      const after = (rule) => order.indexOf(rule.id) > order.indexOf(state.rule);
      const next = left.find((r) => r.level === level && after(r)) ?? left.find((r) => r.level === level) ?? left[0];
      state.rule = next?.id ?? null;
      state.more = false;
    }
  }

  function fixEasy() {
    const wanted = (p) => p.safe && !data.skip.includes(p.rule) && !file.left.has(keyOf(p));
    change(() => Checks.fix(file.catalog, wanted), "Fixed the easy ones.");
  }

  // ---------- Top of the page ----------

  function drawTop() {
    const mine = file.name !== EXAMPLE;
    const total = releases.length;
    $("note").textContent = mine ? file.name : data.note;
    $("ready").textContent =
      ready() === total ? (total === 1 ? "It's ready to send" : `All ${total} releases are ready to send`)
        : `${ready()} of ${plural(total, "release")} ${ready() === 1 ? "is" : "are"} ready to send`;
    $("counts").replaceChildren(
      ...Object.entries(STATUS).map(([status, words]) => {
        const count = releases.filter((release) => release.status === status).length;
        const bar = $("bar").querySelector(`.${status}`);
        bar.style.flex = `${count} 1 0`;
        bar.hidden = !count;
        return el("span", {}, dot(status), `${count} ${words.toLowerCase()}`);
      }));

    const simple = easy().length;
    const parts = [];
    if (simple) {
      parts.push(button("solid", `Fix the ${simple === 1 ? "easy one" : `${simple} easy ones`}`, () => {
        fixEasy();
        $("ready").scrollIntoView({ block: "center" });
      }));
      parts.push(el("p", {}, "The ones with only one right answer."));
    } else if (problems.length) {
      parts.push(el("p", {}, `The easy ones are done. ${plural(problems.length, "problem")} left that ${problems.length === 1 ? "needs" : "need"} a person.`));
    }
    if (file.undo.length) parts.push(button("quiet", "Undo", undo));
    $("easy").replaceChildren(...parts);

    const counts = { problems: problems.length, releases: total, changes: file.changes.length };
    for (const [name, count] of Object.entries(counts)) {
      const tab = $(`tab-${name}`);
      tab.textContent = `${name[0].toUpperCase()}${name.slice(1)} (${count.toLocaleString("en-US")})`;
      tab.setAttribute("aria-selected", state.view === name);
      tab.tabIndex = state.view === name ? 0 : -1;
    }
  }

  // ---------- One problem ----------

  const columnName = (field) => {
    const { header, columns } = file.catalog;
    if (columns.has(field)) return header[columns.get(field)].trim();
    return tables.fields[field][0].replace(/^./, (letter) => letter.toUpperCase());
  };
  const shown = (text) => (Checks.clean(text) ? text : el("span", { className: "blank" }, "blank"));

  function where(p) {
    const { catalog } = file;
    const [first] = p.rows;
    const release = catalog.get(first, "release");
    const byRelease = tables.releaseFields.includes(p.field);
    const artist = catalog.get(first, byRelease ? "release_artist" : "artist") || catalog.get(first, "artist");
    const row = p.rows.length === 1 ? `row ${first + 2}` : plural(p.rows.length, "song");
    const title = byRelease ? release : catalog.get(first, "title");
    const about = [artist, byRelease || release === title ? "" : `on ${release}`, row];
    return [title || "No title", about.filter((part) => part && part !== "on ").join(", ")];
  }

  function card(p) {
    const { catalog } = file;
    const [title, about] = where(p);
    const suggested = Object.entries(p.changes);
    const use = (changes, said) =>
      change(() => Checks.apply(catalog, [{ ...p, changes }]), said ?? `Fixed "${title}".`);

    const actions = [];
    if (suggested.length) {
      actions.push(button("solid", "Use this", () => use(p.changes)));
      if (suggested.length === 1) actions.push(button("plain", "Type something else", (event) => typeIt(event.currentTarget)));
    } else actions.push(...choices(p, use));
    actions.push(button("quiet", "Leave it", () => change(() => { file.left.add(keyOf(p)); }, `Left "${title}" the way it is.`)));

    // Swap the buttons for a box to type in.
    function typeIt(from) {
      const row = from.closest(".row");
      row.replaceChildren(...typing(p, use), button("quiet", "Cancel", draw));
      row.querySelector("input").select();
    }

    return el("section", { className: "card" },
      el("h3", {}, title),
      el("p", { className: "about" }, about),
      el("p", { className: "says" }, p.message),
      suggested.length || Checks.clean(p.value)
        ? el("dl", { className: "swap" },
          (suggested.length ? suggested : [[p.field, null]]).flatMap(([field, after]) => {
            const before = field === p.field ? p.value : catalog.raw(p.rows[0], field);
            if (after === null) return [el("dt", {}, columnName(field)), el("dd", {}, shown(before))];
            return [
              el("dt", {}, columnName(field)),
              el("dd", {},
                Checks.clean(before) ? [el("s", { className: "was" }, before), " "] : null,
                el("span", { className: "now" }, shown(after))),
            ];
          }))
        : null,
      el("div", { className: "row" }, actions));
  }

  // What to offer when there's no suggestion.
  function choices(p, use) {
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
    return typing(p, use);
  }
  function typing(p, use) {
    const input = el("input", {
      value: Checks.clean(p.value),
      "aria-label": columnName(p.field),
      placeholder: p.field === "writers" ? "First and last, separated by semicolons" : columnName(p.field),
      autocomplete: "off",
      spellcheck: false,
      onkeydown: (event) => { if (event.key === "Enter") save(); },
    });
    const save = () => {
      if (input.value === p.value) return input.focus();
      use({ [p.field]: input.value }, `Saved "${where(p)[0]}".`);
    };
    return [input, button("plain", "Save", save)];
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

  // ---------- Views ----------

  const up = (words) => button("quiet up", `← ${words}`, () => { state.pane = "list"; draw(); });
  const note = () => (state.note ? el("p", { className: "note" }, state.note) : null);

  function drawProblems() {
    const left = rulesLeft();
    if (!left.some((rule) => rule.id === state.rule)) state.rule = left[0]?.id ?? null;
    const items = [];
    for (const [level, heading] of [["error", "Has to be fixed"], ["warning", "Worth a look"]]) {
      const rules = left.filter((rule) => rule.level === level);
      if (!rules.length) continue;
      items.push(el("h3", {}, dot(TONE[level]), heading));
      items.push(el("ul", {}, rules.map((rule) => el("li", {},
        el("button", {
          type: "button",
          "aria-current": rule.id === state.rule,
          onclick: () => { Object.assign(state, { rule: rule.id, more: false, note: "", pane: "detail" }); draw(true); },
        },
        el("strong", {}, rule.title),
        el("span", {}, problems.filter((p) => p.rule === rule.id).length))))));
    }
    if (left.length) items.push(button("quiet", "Copy this list", copyList));
    if (file.left.size) items.push(el("p", { className: "muted" }, `${file.left.size} left as is. `,
      button("quiet", "Bring back", () => change(() => { file.left.clear(); }, "They're back on the list."))));

    const rule = RULES.get(state.rule);
    if (!rule) {
      return [items, [note(), el("h2", {}, "Nothing left to fix"),
        el("p", {}, "Every release is ready to send."), ...downloads()]];
    }
    const mine = problems.filter((p) => p.rule === rule.id);
    const safe = mine.filter((p) => p.safe);
    return [items, [
      up("All problems"),
      note(),
      el("div", {},
        el("h2", {}, rule.title),
        el("p", { className: "why" }, rule.why),
        rule.url
          ? el("p", { className: "source" }, el("a", { href: rule.url, target: "_blank", rel: "noopener" }, rule.source))
          : null),
      safe.length > 1
        ? button("solid", `Fix ${safe.length === mine.length ? "all" : "the easy"} ${safe.length}`, () =>
          change(() => Checks.apply(file.catalog, safe), `Fixed ${safe.length}.`))
        : null,
      ...cards(mine),
    ]];
  }

  function drawReleases() {
    const count = (status) => releases.filter((release) => release.status === status).length;
    if (state.filter !== "all" && !count(state.filter)) state.filter = "all";
    const visible = releases.filter((release) => state.filter === "all" || release.status === state.filter);
    if (!releases.some((release) => release.rows[0] === state.release)) state.release = visible[0].rows[0];
    const { catalog } = file;
    const items = [
      el("div", { className: "chips" }, [["all", "All"], ...Object.entries(STATUS)]
        .filter(([status]) => status === "all" || count(status))
        .map(([status, words]) => button("chip", words, () => { state.filter = status; draw(); }, { "aria-pressed": state.filter === status }))),
      el("ul", {}, visible.map((release) => {
        const [row] = release.rows;
        return el("li", {}, el("button", {
          type: "button",
          "aria-current": row === state.release,
          onclick: () => { Object.assign(state, { release: row, more: false, note: "", pane: "detail" }); draw(true); },
        },
        el("strong", {}, catalog.get(row, "release") || catalog.get(row, "title") || "No title"),
        el("small", {}, [catalog.get(row, "release_artist") || catalog.get(row, "artist"), plural(release.rows.length, "song")].filter(Boolean).join(", ")),
        el("i", { className: `dot ${release.status}`, role: "img", "aria-label": STATUS[release.status] })));
      })),
    ];

    const release = releases.find((one) => one.rows[0] === state.release);
    const mine = problems.filter((p) => p.rows.some((row) => release.rows.includes(row)));
    const flag = (row, field) => {
      const found = mine.filter((p) => p.rows.includes(row) && p.field === field);
      const value = shown(catalog.raw(row, field));
      if (!found.length) return value;
      const level = found.some((p) => RULES.get(p.rule).level === "error") ? "fix" : "look";
      return el("span", { className: `flag ${level}`, title: found.map((p) => RULES.get(p.rule).title).join(", ") }, value);
    };
    const [first] = release.rows;
    const facts = ["release_date", "type", "label", "upc", "genre", "p_line"].filter((field) => catalog.has(field));
    const columns = ["track", "title", "version", "artist", "featured", "isrc", "length", "writers"].filter(
      (field) => catalog.has(field) && (!["version", "featured"].includes(field) || release.rows.some((row) => catalog.get(row, field))));
    return [items, [
      up("All releases"),
      note(),
      el("div", {},
        el("h2", {}, catalog.get(first, "release") || catalog.get(first, "title") || "No title"),
        el("p", { className: "about" }, catalog.get(first, "release_artist") || catalog.get(first, "artist")),
        el("p", { className: "why row" }, dot(release.status),
          `${STATUS[release.status]}${mine.length ? `, ${plural(mine.length, "problem")}` : ""}`)),
      facts.length ? el("dl", { className: "facts" }, facts.map((field) => el("div", {}, el("dt", {}, columnName(field)), el("dd", {}, flag(first, field))))) : null,
      el("div", { className: "scroll", tabIndex: 0, role: "region", "aria-label": "Songs" }, el("table", {},
        el("thead", {}, el("tr", {}, columns.map((field) => el("th", { scope: "col" }, columnName(field))))),
        el("tbody", {}, release.rows.map((row) => el("tr", {}, columns.map((field) => el("td", { className: field }, flag(row, field)))))))),
      ...(mine.length ? cards(mine) : []),
    ]];
  }

  function drawChanges() {
    if (!file.changes.length) {
      return [[], [note(), el("h2", {}, "Nothing's been changed yet"),
        el("p", { className: "why" }, "Anything you fix gets listed here, with what it said before. You can download the list along with the fixed catalog.")]];
    }
    const visible = state.more ? file.changes : file.changes.slice(0, SHOWN * 2);
    const { catalog } = file;
    return [[], [
      note(),
      el("div", {},
        el("h2", {}, plural(file.changes.length, "change")),
        el("p", { className: "why" }, "Your original file stays the way it was. The newest changes are at the top.")),
      ...downloads(),
      el("table", { className: "history" },
        el("thead", {}, el("tr", {}, ["Row", "Song", "Column", "Before", "After"].map((name) => el("th", { scope: "col" }, name)))),
        el("tbody", {}, visible.map((made) => el("tr", {},
          el("td", {}, narrow.matches ? `Row ${made.row + 2}` : made.row + 2),
          el("td", {}, catalog.get(made.row, "title") || "No title"),
          el("td", {}, columnName(made.field)),
          el("td", {}, Checks.clean(made.before) ? el("s", { className: "was" }, made.before) : shown("")),
          el("td", {}, el("span", { className: "now" }, shown(made.after))))))),
      file.changes.length > visible.length
        ? button("plain", `Show ${file.changes.length - visible.length} more`, () => { state.more = true; draw(); })
        : null,
    ]];
  }

  const VIEWS = { problems: drawProblems, releases: drawReleases, changes: drawChanges };
  function draw(moved = false) {
    drawTop();
    const main = $("view");
    const [list, detail] = VIEWS[state.view]();
    const scrolled = $("list").scrollTop;
    main.dataset.pane = state.pane;
    main.classList.toggle("wide", !list.length);
    main.setAttribute("aria-labelledby", `tab-${state.view}`);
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
    Object.assign(state, { view, more: false, note: "", pane: "list" });
    draw();
  }

  // ---------- Taking things with you ----------

  function download(name, text) {
    // The mark at the front tells Excel the file is UTF-8, so accents survive.
    const url = URL.createObjectURL(new Blob([`\ufeff${text}`], { type: "text/csv;charset=utf-8" }));
    el("a", { href: url, download: name }).click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  const sheet = (header, rows) => Checks.toCsv([header, ...rows]);
  const baseName = () => (file.name === EXAMPLE ? "catalog" : file.name.replace(/\.[^.]*$/, ""));
  function downloads() {
    const { catalog, changes } = file;
    if (!changes.length) return [];
    return [el("div", { className: "row" },
      button("solid", "Download the fixed catalog", () => download(`${baseName()}-fixed.csv`, catalog.toCsv())),
      button("plain", "Download the list of changes", () =>
        download(`${baseName()}-changes.csv`, sheet(
          ["Row", "Release", "Title", "Column", "Before", "After", "Why"],
          changes.map((made) => [
            String(made.row + 2), catalog.get(made.row, "release"), catalog.get(made.row, "title"),
            columnName(made.field), made.before, made.after, made.rule,
          ])))))];
  }

  function asText() {
    return rulesLeft().map((rule) => {
      const lines = problems.filter((p) => p.rule === rule.id).map((p) => {
        const [title, about] = where(p);
        return `- ${title} (${about}). ${p.message}`;
      });
      return `${rule.title}\n${lines.join("\n")}`;
    }).join("\n\n");
  }
  async function copyList(event) {
    const from = event.currentTarget;
    try {
      await navigator.clipboard.writeText(asText());
      from.textContent = "Copied";
    } catch {
      // Some browsers don't allow copying from here, so give them the file instead.
      const url = URL.createObjectURL(new Blob([asText()], { type: "text/plain;charset=utf-8" }));
      el("a", { href: url, download: `${baseName()}-to-do.txt` }).click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      from.textContent = "Saved as a file";
    }
    setTimeout(() => { from.textContent = "Copy this list"; }, 2000);
  }

  // ---------- Your own file ----------

  function drawYours(wrong = "") {
    const input = el("input", { type: "file", id: "file", accept: ".csv,.tsv,.txt,text/csv", onchange: () => read(input.files[0]) });
    $("own").replaceChildren(
      el("h2", {}, "Check your own file"),
      el("p", {}, "Pick a CSV with one row per song, or drop it here. It stays in your browser, so nothing gets uploaded."),
      wrong ? el("p", { className: "wrong", role: "alert" }, wrong) : "",
      el("div", { className: "row" },
        input,
        el("label", { htmlFor: "file", className: "solid" }, "Pick a file"),
        button("plain", "Get a blank one to fill in", () =>
          download("catalog-template.csv", sheet(Object.values(tables.fields).map(([name]) => name.replace(/\b[a-z]/g, (c) => c.toUpperCase()).replace(/^(Upc|Isrc)$/, (c) => c.toUpperCase())), []))),
        file.name === EXAMPLE ? null : button("plain", "Go back to the example", () => { openFile(data.catalog, EXAMPLE); toggleYours(false); show("problems"); })));
  }
  function toggleYours(open = $("own").hidden) {
    $("own").hidden = !open;
    $("open").setAttribute("aria-expanded", open);
    if (open) drawYours();
  }
  async function read(picked) {
    if (!picked) return;
    let text;
    try {
      text = new TextDecoder("utf-8", { fatal: true }).decode(await picked.arrayBuffer());
    } catch {
      return drawYours('That file isn\'t a UTF-8 CSV. In Excel, use Save As and pick "CSV UTF-8".');
    }
    try {
      openFile(text, picked.name);
    } catch (error) {
      return drawYours(error.message);
    }
    toggleYours(false);
    show("problems");
    $("said").textContent = $("ready").textContent;
  }
  $("open").addEventListener("click", () => toggleYours());
  for (const type of ["dragover", "dragleave", "drop"]) {
    addEventListener(type, (event) => {
      if (!event.dataTransfer?.types.includes("Files")) return;
      event.preventDefault();
      if (type === "dragover" && $("own").hidden) toggleYours(true);
      $("own").classList.toggle("over", type === "dragover");
      if (type === "drop") read(event.dataTransfer.files[0]);
    });
  }

  // ---------- Getting around ----------

  const tabs = Object.keys(VIEWS);
  for (const name of tabs) {
    $(`tab-${name}`).addEventListener("click", () => show(name));
    $(`tab-${name}`).addEventListener("keydown", (event) => {
      const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!step) return;
      const next = tabs[(tabs.indexOf(name) + step + tabs.length) % tabs.length];
      show(next);
      $(`tab-${next}`).focus();
    });
  }
  narrow.addEventListener("change", () => draw());

  // Links that open the page on one use. Each one starts over from the original file.
  const worst = () => {
    const blocked = releases.filter((release) => release.status === "fix");
    const count = (release) => problems.filter((p) => p.rows.some((row) => release.rows.includes(row))).length;
    return (blocked.length ? blocked : releases).reduce((a, b) => (count(b) > count(a) ? b : a)).rows[0];
  };
  const pickRule = (...wanted) => wanted.find((id) => problems.some((p) => p.rule === id)) ?? null;
  const LINKS = {
    "release": () => Object.assign(state, { view: "releases", release: worst(), pane: "detail" }),
    "cleanup": () => { fixEasy(); Object.assign(state, { view: "changes" }); },
    "codes": () => Object.assign(state, { view: "problems", rule: pickRule("isrc-shared", "isrc-split"), pane: "detail" }),
    "names": () => Object.assign(state, { view: "problems", rule: pickRule("artist-style", "artist-typo"), pane: "detail" }),
    "todo": () => { fixEasy(); Object.assign(state, { view: "problems", rule: pickRule("writers-missing"), pane: "list" }); },
    "yours": () => { Object.assign(state, { view: "problems" }); toggleYours(true); },
  };
  function follow() {
    const link = LINKS[location.hash.slice(1)];
    if (!link) return;
    openFile(data.catalog, EXAMPLE);
    toggleYours(false);
    link();
    draw();
  }

  openFile(data.catalog, EXAMPLE);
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
