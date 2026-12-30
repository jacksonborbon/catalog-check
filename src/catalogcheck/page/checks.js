/* The same checks as the Python package, so a visitor can fix something or open their own
   file and see the result right away. Rules, genres and other lists come from Python. The
   tests run both on hundreds of catalogs and compare every problem, word for word. */
function CatalogChecks(tables) {
  "use strict";
  const RULES = tables.rules;
  const LEVEL = Object.fromEntries(RULES.map((rule) => [rule.id, rule.level]));
  const ORDER = Object.fromEntries(RULES.map((rule, index) => [rule.id, index]));
  const SAME_LENGTH = 10;
  const MANY = 3;
  const PASSES = 10;

  // ---------- Text ----------

  // The spaces Python knows about. A regular \s is slightly different.
  const S = "[\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]";
  const SPACES = new RegExp(`${S}+`, "u");
  const words = (text) => text.split(SPACES).filter(Boolean);
  const clean = (text) => words(text).join(" ");
  const count = (text) => [...text].length;
  const skeleton = (text) => text.normalize("NFKD").replace(/[^\p{L}\p{N}]/gu, "").toLowerCase();
  const capital = (word) => word.replace(/\p{L}/u, (letter) => letter.toUpperCase());
  const windows = new Map(tables.windows);

  function ungarble(text) {
    if (/^[\x00-\x7f]*$/.test(text)) return null;
    const bytes = [];
    for (const char of text) {
      const number = windows.get(char) ?? char.codePointAt(0);
      if (number > 255) return null;
      bytes.push(number);
    }
    try {
      const reader = new TextDecoder("utf-8", { fatal: true, ignoreBOM: true });
      const fixed = reader.decode(new Uint8Array(bytes));
      return fixed === text ? null : fixed;
    } catch {
      return null;
    }
  }

  function titleCase(text) {
    const parts = text.toLowerCase().split(" ");
    return parts
      .map((word, i) =>
        tables.smallWords.includes(word) && i > 0 && i < parts.length - 1 ? word : capital(word))
      .join(" ");
  }

  function distance(one, two, limit) {
    const [a, b] = [[...one], [...two]];
    if (Math.abs(a.length - b.length) > limit) return limit + 1;
    let previous = Array.from({ length: b.length + 1 }, (_, i) => i);
    a.forEach((x, i) => {
      const current = [i + 1];
      b.forEach((y, j) => {
        current.push(Math.min(previous[j + 1] + 1, current[j] + 1, previous[j] + (x === y ? 0 : 1)));
      });
      previous = current;
    });
    return Math.min(previous.at(-1), limit + 1);
  }

  // ---------- Codes, dates and lengths ----------

  function tidyIsrc(text) {
    const code = text.toUpperCase().replace(new RegExp(`${S}|[\\-_.]`, "gu"), "");
    return count(code) === 16 && code.startsWith("ISRC") ? code.slice(4) : code;
  }
  const isIsrc = (code) => /^[A-Z]{2}[A-Z0-9]{3}[0-9]{7}$/.test(code) && !code.endsWith("0000000");
  function repairIsrc(code) {
    if (count(code) !== 12) return null;
    const letters = code.slice(0, 2).replaceAll("0", "O").replaceAll("1", "I");
    const numbers = code.slice(5).replaceAll("O", "0").replace(/[IL]/g, "1");
    const fixed = letters + code.slice(2, 5) + numbers;
    return fixed !== code && isIsrc(fixed) ? fixed : null;
  }
  const tidyUpc = (text) => text.replace(new RegExp(`${S}|[\\-']`, "gu"), "");
  function checkDigit(digits) {
    const total = [...digits].reverse().reduce((sum, d, i) => sum + Number(d) * (i % 2 ? 1 : 3), 0);
    return (10 - (total % 10)) % 10;
  }
  const isUpc = (code) => /^[0-9]{12,13}$/.test(code) && checkDigit(code.slice(0, -1)) === Number(code.at(-1));

  function readLength(text) {
    if (!/^([0-9]{1,2}:)?[0-9]{1,2}:[0-9]{2}$/.test(text)) return null;
    const parts = text.split(":").map(Number);
    if (parts.slice(1).some((part) => part > 59)) return null;
    return parts.reduce((seconds, part) => seconds * 60 + part, 0);
  }
  const two = (number) => String(number).padStart(2, "0");
  function writeLength(seconds) {
    const [hours, minutes, left] = [Math.floor(seconds / 3600), Math.floor((seconds % 3600) / 60), seconds % 60];
    return hours ? `${hours}:${two(minutes)}:${two(left)}` : `${minutes}:${two(left)}`;
  }

  function makeDate(year, month, day) {
    if (year < 1 || month < 1 || month > 12 || day < 1) return null;
    const leap = (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
    const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1];
    return day > days ? null : `${String(year).padStart(4, "0")}-${two(month)}-${two(day)}`;
  }
  function isDate(text) {
    const match = /^([0-9]{4})-([0-9]{2})-([0-9]{2})$/.exec(text);
    return Boolean(match) && makeDate(...match.slice(1).map(Number)) !== null;
  }
  const fullYear = (short) => short + (short < 70 ? 2000 : 1900);
  function readDate(value) {
    const text = value.toLowerCase().replaceAll(",", " ");
    let found;
    let match;
    if ((match = /^([0-9]{4})[-/. ]([0-9]{1,2})[-/. ]([0-9]{1,2})$/.exec(text))) {
      found = [makeDate(...match.slice(1).map(Number))];
    } else if ((match = /^([0-9]{1,2})[-/. ]([0-9]{1,2})[-/. ]([0-9]{4})$/.exec(text))) {
      const [a, b, year] = match.slice(1).map(Number);
      found = [makeDate(year, a, b), makeDate(year, b, a)];
    } else if ((match = /^([0-9]{1,2})[-/. ]([0-9]{1,2})[-/. ]([0-9]{2})$/.exec(text))) {
      const [a, b, c] = match.slice(1).map(Number);
      found = [makeDate(fullYear(c), a, b), makeDate(fullYear(c), b, a)];
      if (match[1].length === 2) found.push(makeDate(fullYear(a), b, c));
    } else {
      const parts = words(text.replace(/([0-9])(st|nd|rd|th)\b/g, "$1")).map((w) => w.replace(/\.+$/, ""));
      const month = tables.months.findIndex((name) => parts.some((w) => count(w) >= 3 && name.startsWith(w))) + 1;
      const numbers = parts.filter((w) => /^[0-9]+$/.test(w)).map(Number);
      if (parts.length !== 3 || !month || numbers.length !== 2) return [];
      const [day, year] = Math.max(...numbers) > 99 ? numbers.sort((a, b) => a - b) : numbers;
      found = [makeDate(year > 99 ? year : fullYear(year), month, day)];
    }
    return [...new Set(found.filter(Boolean))];
  }
  function sayDate(iso) {
    const [year, month, day] = iso.split("-").map(Number);
    return `${capital(tables.months[month - 1])} ${day}, ${year}`;
  }

  // ---------- The catalog ----------

  const split = (value) => value.replaceAll("|", ";").split(";").map(clean).filter(Boolean);
  const join = (names) => [...names].join("; ");
  const group = (map, key, value) => (map.has(key) ? map.get(key).push(value) : map.set(key, [value]));

  function readCsv(text) {
    const firstLine = text.replace(new RegExp(`^${S}+`, "u"), "").split("\n")[0];
    const uses = (char) => firstLine.split(char).length;
    const comma = [",", ";", "\t"].reduce((best, char) => (uses(char) > uses(best) ? char : best));
    const rows = [];
    let row = [];
    let cell = "";
    let quoted = false;
    let started = false; // whether this cell has anything in it yet, even an empty pair of quotes
    const endRow = () => {
      row.push(cell);
      rows.push(row);
      [row, cell, started] = [[], "", false];
    };
    for (let i = 0; i < text.length; i++) {
      const char = text[i];
      if (quoted) {
        if (char !== '"') cell += char;
        else if (text[i + 1] === '"') cell += text[++i];
        else quoted = false;
      } else if (char === '"' && !started) quoted = started = true;
      else if (char === comma) {
        row.push(cell);
        [cell, started] = ["", false];
      } else if (char === "\n" || char === "\r") {
        if (char === "\r" && text[i + 1] === "\n") i++;
        endRow();
      } else {
        cell += char;
        started = true;
      }
    }
    if (cell || started || row.length) endRow();
    return rows;
  }

  function toCsv(rows) {
    const quote = (cell) => (/[",\r\n]/.test(cell) ? `"${cell.replaceAll('"', '""')}"` : cell);
    return rows.map((row) => `${row.map(quote).join(",")}\r\n`).join("");
  }

  const parse = (text, picks) => fromSheets([readCsv(text.replace(/^\ufeff/, ""))], picks);

  // The first sheet that has a catalog in it.
  function fromSheets(all, picks = {}) {
    const sheets = all.filter((rows) => rows.some((row) => row.some(clean)));
    if (!sheets.length) throw new Error("This file is empty.");
    for (const rows of sheets) {
      const start = rows.slice(0, 10).findIndex((row) => usable(matchColumns(row, picks)));
      if (start < 0) continue;
      const header = [...rows[start]];
      const songs = [...rows.keys()].filter((i) => i > start && rows[i].some(clean));
      if (!songs.length) throw new Error("There aren't any songs in it.");
      const cells = songs.map((i) => header.map((_, column) => rows[i][column] ?? ""));
      return new Catalog(header, matchColumns(header, picks), cells, songs.map((i) => i + 1));
    }
    const error = new Error("It needs a column for the song title, and one for the artist, release or ISRC.");
    error.rows = sheets[0]; // so somebody can point out which columns those are
    throw error;
  }
  const usable = (columns) => columns.has("title") && ["isrc", "artist", "release"].some((key) => columns.has(key));

  // A column name without its symbols. "℗ Line" and "(P) Line" come out as "pline".
  const plain = (title) => skeleton(title.replaceAll("℗", "p").replaceAll("©", "c").replaceAll("#", "number"));
  function matchColumns(header, picks) {
    const known = new Map(Object.entries(tables.fields).flatMap(([key, names]) => names.map((name) => [plain(name), key])));
    const chosen = new Map(Object.entries(picks).map(([title, key]) => [plain(title), key]));
    const columns = new Map();
    for (const names of [chosen, known]) {
      header.forEach((title, index) => {
        const key = names.get(plain(title));
        const taken = [...columns.values()].includes(index) || (chosen.has(plain(title)) && names === known);
        if (key && !columns.has(key) && !taken) columns.set(key, index);
      });
    }
    return columns;
  }

  class Catalog {
    constructor(header, columns, cells, numbers) {
      Object.assign(this, { header, columns, cells, numbers });
    }
    get rows() {
      return this.cells.map((_, row) => row);
    }
    has(name) {
      return this.columns.has(name);
    }
    raw(row, name) {
      return this.has(name) ? this.cells[row][this.columns.get(name)] : "";
    }
    get(row, name) {
      return clean(this.raw(row, name));
    }
    mainArtist(row) {
      return split(this.raw(row, "artist"))[0] ?? split(this.raw(row, "release_artist"))[0] ?? "";
    }
    set(row, name, value) {
      if (!this.has(name)) {
        this.columns.set(name, this.header.length);
        this.header.push(capital(tables.fields[name][0]));
        for (const cells of this.cells) cells.push("");
      }
      this.cells[row][this.columns.get(name)] = value;
    }
    unknown() {
      const known = new Set(this.columns.values());
      return this.header.filter((name, i) => !known.has(i) && clean(name));
    }
    releases() {
      const releases = [];
      const known = new Map();
      for (const row of this.rows) {
        const title = skeleton(this.get(row, "release"));
        const barcode = skeleton(this.get(row, "upc"));
        const keys = title ? [JSON.stringify([title, "artist", skeleton(this.get(row, "release_artist"))])] : [];
        if (barcode) keys.push(JSON.stringify([title, "upc", barcode]));
        let release = known.get(keys.find((key) => known.has(key)));
        if (!release) releases.push((release = []));
        release.push(row);
        for (const key of keys) if (!known.has(key)) known.set(key, release);
      }
      return releases;
    }
    units(name) {
      if (!this.has(name)) return [];
      if (!tables.releaseFields.includes(name)) return this.rows.map((row) => [[row], this.raw(row, name)]);
      return this.releases().flatMap((release) => {
        const values = new Map();
        for (const row of release) group(values, this.raw(row, name), row);
        return [...values].map(([value, rows]) => [rows, value]);
      });
    }
    toCsv() {
      return toCsv([this.header, ...this.cells]);
    }
  }

  // ---------- Checks ----------

  const FEAT = "(?:feat\\.?|ft\\.?|featuring)";
  const FEAT_IN_BRACKETS = new RegExp(`${S}*[(\\[]${S}*${FEAT}${S}+([^)\\]]+?)${S}*[)\\]]`, "iu");
  const FEAT_AT_END = new RegExp(`${S}+${FEAT}${S}+([^()\\[\\]]+?)(?=${S}*[(\\[]|${S}-${S}|$)`, "iu");
  const ENDING = new RegExp(`^(.+)${S}*(?:[(\\[]${S}*([^()\\[\\]]+?)${S}*[)\\]]|${S}-${S}(.+))$`, "u");
  const VERSION =
    /^(?:live|live (?:at|in|from|on) .+|(?:.+ )?(?:remix|mix|edit|version|demo|instrumental|acoustic|unplugged|remaster|remastered)|remastered [0-9]{4})$/iu;
  const NUMBERED = new RegExp(`^(?:track|title|untitled)${S}*#?${S}*[0-9]+$`, "iu");
  const SYMBOL = new RegExp(`^(?:℗|©|\\((?:p|c)\\)|copyright)${S}*`, "iu");
  const SHARE = new RegExp(`${S}*[(\\[]?${S}*([0-9]{1,3}(?:\\.[0-9]+)?)${S}*%${S}*[)\\]]?$`, "u");
  const banned = (text) => tables.banned.includes(text.toLowerCase());
  const filler = (text) => tables.filler.includes(text.toLowerCase());

  const problem = (rule, rows, field, value, message, changes = {}, safe = false) =>
    ({ rule, rows, field, value, message, changes, safe });
  const goodIsrc = (catalog, row) => {
    const code = tidyIsrc(catalog.raw(row, "isrc"));
    return isIsrc(code) ? code : "";
  };
  const goodUpc = (catalog, row) => {
    const code = tidyUpc(catalog.raw(row, "upc"));
    return isUpc(code) ? code : "";
  };

  function* isrc(catalog) {
    for (const [rows, value] of catalog.units("isrc")) {
      const found = (rule, ...rest) => problem(rule, rows, "isrc", value, ...rest);
      if (!clean(value)) {
        yield found("isrc-missing", "If it's a new recording, your distributor can assign one.");
        continue;
      }
      const code = tidyIsrc(value);
      if (isIsrc(code)) {
        if (code !== value) yield found("code-style", `It's ${code}.`, { isrc: code }, true);
        continue;
      }
      const fixed = repairIsrc(code);
      if (fixed) {
        const where = fixed.slice(5) !== code.slice(5) ? "number" : "letter";
        const typed = where === "number" ? "letter" : "number";
        yield found("isrc-format", `There's a ${typed} where a ${where} goes.`, { isrc: fixed }, true);
      } else if (count(code) !== 12) {
        yield found("isrc-format", `It has ${count(code)} characters instead of 12.`);
      } else if (code.endsWith("0000000")) {
        yield found("isrc-format", "This is filler, not a real code.");
      } else yield found("isrc-format", "The letters and numbers are in the wrong places.");
    }
  }

  function recording(catalog, row) {
    let [title] = withoutFeat(catalog.get(row, "title"));
    let version = catalog.get(row, "version");
    let censored = [version, catalog.get(row, "explicit")].some((text) => text.toLowerCase() === "clean");
    for (;;) {
      const [base, ending] = endingOf(title);
      censored ||= ["clean", "clean version"].includes(ending.toLowerCase());
      if (VERSION.test(ending)) version ||= ending;
      else if (!banned(ending)) break;
      title = base;
    }
    if (banned(version)) version = "";
    const artist = catalog.mainArtist(row).replace(new RegExp(FEAT_AT_END, "giu"), "");
    return [skeleton(title), skeleton(version) + (censored ? "/clean" : ""), skeleton(artist)];
  }
  const bare = (name) => name.replace(/^the/, "");
  function sameRecording(one, other) {
    if (one[0] !== other[0] || one[1] !== other[1]) return false;
    const [a, b] = [bare(one[2]), bare(other[2])];
    return a.startsWith(b) || b.startsWith(a) || distance(a, b, 2) <= 2;
  }

  function* isrcShared(catalog) {
    const byCode = new Map();
    for (const row of catalog.rows) {
      const code = goodIsrc(catalog, row);
      if (code) group(byCode, code, row);
    }
    for (const rows of byCode.values()) {
      if (rows.length < 2) continue;
      const names = new Map(rows.map((row) => [row, recording(catalog, row)]));
      const owner = earliest(catalog, rows);
      for (const row of rows) {
        if (sameRecording(names.get(owner), names.get(row))) continue;
        const message = `It's also on ${song(catalog, owner)}${andFirst(catalog, owner, row)}`;
        yield problem("isrc-shared", [row], "isrc", catalog.raw(row, "isrc"), message);
      }
    }
  }
  function earliest(catalog, rows) {
    const out = (row) => knownDate(catalog, row, "release_date") ?? "9999";
    return rows.reduce((best, row) => (out(row) < out(best) ? row : best));
  }
  function andFirst(catalog, first, row) {
    const [one, two] = [first, row].map((r) => knownDate(catalog, r, "release_date"));
    return one && two && one < two ? ", which came out first." : ".";
  }

  function* isrcSplit(catalog) {
    const recordings = new Map();
    for (const row of catalog.rows) {
      const key = recording(catalog, row);
      if (key[0] && key[2] && goodIsrc(catalog, row)) group(recordings, JSON.stringify(key), row);
    }
    for (const rows of recordings.values()) {
      const first = earliest(catalog, rows);
      const code = goodIsrc(catalog, first);
      const length = readLength(catalog.get(first, "length"));
      for (const row of rows) {
        const other = readLength(catalog.get(row, "length"));
        const differs = length && other && Math.abs(length - other) > SAME_LENGTH;
        if (goodIsrc(catalog, row) === code || differs) continue;
        const where = catalog.get(first, "release") || "another release";
        const message = `It's ${code} on ${where}${andFirst(catalog, first, row)}`;
        yield problem("isrc-split", [row], "isrc", catalog.raw(row, "isrc"), message, { isrc: code });
      }
    }
  }

  function* upc(catalog) {
    for (const [rows, value] of catalog.units("upc")) {
      const found = (rule, ...rest) => problem(rule, rows, "upc", value, ...rest);
      if (!clean(value)) {
        yield found("upc-missing", "Your distributor can assign one.");
        continue;
      }
      const code = tidyUpc(value);
      if (isUpc(code)) {
        if (code !== value) yield found("code-style", `It's ${code}.`, { upc: code }, true);
      } else if (/^[0-9](\.[0-9]+)?[eE]\+?[0-9]+$/.test(code)) {
        yield found("upc-format", "Excel rounded it to save this CSV. Check the Excel file and you'll get all of it.");
      } else if (!/^[0-9]+$/.test(code)) {
        yield found("upc-format", "It should only have numbers.");
      } else if (code.length === 11 && isUpc(`0${code}`)) {
        yield found("upc-format", "Excel dropped the zero at the front.", { upc: `0${code}` }, true);
      } else if (code.length === 12 || code.length === 13) {
        const digit = checkDigit(code.slice(0, -1));
        yield found("upc-format", `The last number should be ${digit} if the others are right.`);
      } else yield found("upc-format", `It has ${code.length} numbers instead of 12 or 13.`);
    }
  }

  function* upcAcross(catalog) {
    const releases = catalog.releases();
    const users = new Map();
    for (const [index, release] of releases.entries()) {
      if (!catalog.get(release[0], "release")) continue;
      const counts = new Map();
      for (const row of release) {
        const code = goodUpc(catalog, row);
        if (code) group(counts, code, row);
      }
      for (const code of counts.keys()) group(users, code, index);
      if (counts.size < 2) continue;
      const ranked = [...counts].sort((a, b) => b[1].length - a[1].length);
      const most = ranked[0][1].length > ranked[1][1].length ? ranked[0][0] : "";
      for (const [code, rows] of counts) {
        if (code === most) continue;
        const message = most ? `The rest of it has ${most}.` : "Its songs are split between two.";
        yield problem("upc-mixed", rows, "upc", catalog.raw(rows[0], "upc"), message, most ? { upc: most } : {});
      }
    }
    for (const [code, indexes] of users) {
      const owner = earliest(catalog, indexes.map((index) => releases[index][0]));
      for (const index of indexes) {
        const [first] = releases[index];
        if (first === owner) continue;
        const rows = releases[index].filter((row) => goodUpc(catalog, row) === code);
        const message = `It's also on ${catalog.get(owner, "release")}${andFirst(catalog, owner, first)}`;
        yield problem("upc-shared", rows, "upc", catalog.raw(rows[0], "upc"), message);
      }
    }
  }

  function* releaseMixed(catalog) {
    const names = { release: "title", release_date: "date", type: "type", label: "label" };
    for (const release of catalog.releases()) {
      for (const [name, word] of Object.entries(names)) {
        const values = new Map();
        for (const row of release) {
          const value = name === "release_date" ? knownDate(catalog, row, name) : catalog.get(row, name);
          if (value) group(values, value, row);
        }
        if (values.size < 2) continue;
        const ranked = [...values].sort((a, b) => b[1].length - a[1].length);
        const clear = ranked[0][1].length > ranked[1][1].length;
        for (const [value, rows] of values) {
          if (clear && value === ranked[0][0]) continue;
          let other = value === ranked[0][0] ? ranked[1][0] : ranked[0][0];
          if (name === "release_date") other = sayDate(other);
          const where = clear ? "the rest of it" : "some of the other songs";
          const changes = clear ? { [name]: ranked[0][0] } : {};
          const message = `The ${word} is ${other} on ${where}.`;
          yield problem("release-mixed", rows, name, catalog.raw(rows[0], name), message, changes);
        }
      }
    }
  }

  function* names(catalog) {
    for (const [name, label] of Object.entries(tables.fieldNames)) {
      for (const [rows, value] of catalog.units(name)) {
        if (clean(value)) continue;
        const main = name === "artist" ? catalog.get(rows[0], "release_artist") : "";
        yield problem("missing-name", rows, name, value, `There's no ${label}.`, main ? { artist: main } : {});
      }
    }
    for (const name of ["release", "release_artist", "title", "artist", "label", "writers"]) {
      for (const [rows, value] of catalog.units(name)) {
        const numbered = (name === "release" || name === "title") && NUMBERED.test(clean(value));
        if (filler(clean(value)) || numbered) {
          yield problem("placeholder", rows, name, value, "This was never filled in.");
        }
      }
    }
    for (const name of tables.textFields) {
      for (const [rows, value] of catalog.units(name)) {
        const fixed = ungarble(value);
        if (fixed !== null) {
          yield problem("garbled", rows, name, value, `It should read "${clean(fixed)}".`, { [name]: fixed }, true);
        } else if (clean(value) && clean(value) !== value) {
          const message = "There's a space that shouldn't be there.";
          yield problem("spaces", rows, name, value, message, { [name]: clean(value) }, true);
        }
      }
    }
  }

  function withoutFeat(title) {
    for (const pattern of [FEAT_IN_BRACKETS, FEAT_AT_END]) {
      const match = pattern.exec(title);
      if (match && clean(title.slice(0, match.index))) return [cut(title, match), clean(match[1])];
    }
    return [title, ""];
  }
  const cut = (text, match) => clean(text.slice(0, match.index) + text.slice(match.index + match[0].length));
  function endingOf(title) {
    const match = ENDING.exec(title);
    return match ? [clean(match[1]), clean(match[2] || match[3])] : [title, ""];
  }

  function* titles(catalog) {
    const artists = new Set(
      ["release_artist", "artist"].flatMap((name) =>
        catalog.units(name).flatMap(([, value]) => split(value).map(skeleton))));
    for (const name of ["release", "title"]) {
      for (const [rows, value] of catalog.units(name)) {
        const found = (rule, ...rest) => problem(rule, rows, name, value, ...rest);
        const title = clean(value);
        if (withoutFeat(title)[1]) {
          yield feat(catalog, rows, name, value, artists);
          continue;
        }
        const [base, ending] = endingOf(title);
        if (banned(ending)) {
          const changes = { [name]: base };
          const word = ending.toLowerCase().split(" ")[0];
          const blank = catalog.has("explicit") && !catalog.get(rows[0], "explicit");
          if ((word === "explicit" || word === "clean") && name === "title" && blank) {
            changes.explicit = word === "explicit" ? "Yes" : "Clean";
          }
          yield found("title-banned", `"${ending}" has to come out.`, changes, true);
        } else if (name === "title" && ending && VERSION.test(ending)) {
          const version = catalog.get(rows[0], "version");
          if (!version || skeleton(version) === skeleton(ending)) {
            const changes = version ? { title: base } : { title: base, version: ending };
            yield found("title-version", `"${ending}" goes in the version field.`, changes, true);
          } else yield found("title-version", `The version field already says "${version}".`);
        }
        const letters = title.match(/\p{L}/gu) ?? [];
        const loud = title === title.toUpperCase();
        if (letters.length > 4 && (loud || title === title.toLowerCase())) {
          yield found("title-case", `It's in ${loud ? "all caps" : "all lowercase"}.`, { [name]: titleCase(title) });
        }
      }
    }
    for (const [rows, value] of catalog.units("version")) {
      if (!banned(clean(value))) continue;
      yield problem("title-banned", rows, "version", value, `"${clean(value)}" has to come out.`, { version: "" }, true);
    }
  }

  function feat(catalog, rows, name, value, artists) {
    const [without, guest] = withoutFeat(clean(value));
    const certain = FEAT_IN_BRACKETS.test(clean(value)) || artists.has(skeleton(guest));
    const message = `${guest} goes in the featured artist field.`;
    if (name === "release") return problem("title-feat", rows, name, value, message, { [name]: without }, certain);
    const listed = split(catalog.raw(rows[0], "featured"));
    const taken = listed.map(skeleton);
    const guests = guest.split(new RegExp(`,|${S}&${S}|${S}and${S}`, "u")).map(clean).filter(Boolean);
    const fresh = guests.filter((g) => !taken.includes(skeleton(g)));
    const changes = { [name]: without };
    if (fresh.length) changes.featured = join([...listed, ...fresh]);
    return problem("title-feat", rows, name, value, message, changes, certain && guests.length === 1);
  }

  function* artistNames(catalog) {
    const NAMES = tables.nameFields;
    const counts = new Map();
    for (const name of NAMES) {
      for (const [, value] of catalog.units(name)) {
        if (ungarble(value) !== null) continue;
        for (const artist of new Set(split(value))) counts.set(artist, (counts.get(artist) ?? 0) + 1);
      }
    }
    const best = new Map();
    const totals = new Map();
    for (const [artist, uses] of counts) {
      const key = skeleton(artist);
      if (!key) continue;
      if (!best.has(key) || uses > counts.get(best.get(key))) best.set(key, artist);
      totals.set(key, (totals.get(key) ?? 0) + uses);
    }

    for (const name of NAMES) {
      for (const [rows, value] of catalog.units(name)) {
        if (ungarble(value) !== null) continue;
        const artists = split(value);
        const right = (a) => best.get(skeleton(a)) ?? a;
        const wrong = artists.filter((a) => right(a) !== a);
        if (wrong.length) {
          const safe = wrong.every((a) => counts.get(right(a)) > counts.get(a));
          const message = `It's ${right(wrong[0])} everywhere else.`;
          yield problem("artist-style", rows, name, value, message, { [name]: join(artists.map(right)) }, safe);
          continue;
        }
        for (const artist of artists) {
          const close = closeName(skeleton(artist), totals);
          if (close === null) continue;
          const kept = best.get(close);
          const changes = { [name]: join(artists.map((a) => (a === artist ? kept : a))) };
          yield problem("artist-typo", rows, name, value, `It's very close to ${kept}.`, changes);
          break;
        }
      }
    }

    for (const [rows, value] of catalog.units("artist")) {
      const artists = split(value);
      if (artists.length !== 1) continue;
      const guest = FEAT_AT_END.exec(artists[0]);
      if (guest) {
        const listed = split(catalog.raw(rows[0], "featured"));
        const changes = {
          artist: cut(artists[0], guest),
          featured: join(new Set([...listed, clean(guest[1])])),
        };
        const message = `${clean(guest[1])} goes in the featured artist field.`;
        yield problem("artist-combined", rows, "artist", value, message, changes);
        continue;
      }
      const parts = artists[0].split(new RegExp(`,|${S}(?:&|and|x|vs\\.?|/)${S}`, "iu")).map(clean);
      if (parts.length > 1 && parts.every((part) => best.has(skeleton(part)))) {
        const changes = { artist: join(parts.map((part) => best.get(skeleton(part)))) };
        yield problem("artist-combined", rows, "artist", value, "These are both artists in this catalog.", changes);
      }
    }
  }

  function closeName(key, totals) {
    if (count(key) < 6) return null;
    const limit = count(key) < 10 ? 1 : 2;
    for (const [other, uses] of totals) {
      if (other === key || uses < MANY * (totals.get(key) ?? 0)) continue;
      if (bare(other) === bare(key) || distance(key, other, limit) <= limit) return other;
    }
    return null;
  }

  function writerIn(text) {
    const match = SHARE.exec(text);
    return match ? [clean(text.slice(0, match.index)), text.slice(match.index)] : [text, ""];
  }
  function* writers(catalog) {
    const full = new Map();
    for (const row of catalog.rows) {
      for (const [writer] of split(catalog.raw(row, "writers")).map(writerIn)) {
        if (!writer.includes(" ")) continue;
        const key = skeleton(writer.split(" ")[0]);
        if (!full.get(key)?.includes(writer)) group(full, key, writer);
      }
    }
    for (const [rows, value] of catalog.units("writers")) {
      const written = split(value).map(writerIn);
      const listed = written.map(([name]) => name);
      if (!listed.some(Boolean)) {
        yield problem("writers-missing", rows, "writers", value, "Ask the artist who wrote it.");
        continue;
      }
      const shares = written.filter(([, share]) => share).map(([, share]) => Number(SHARE.exec(share)[1]));
      const total = Number(shares.reduce((sum, share) => sum + share, 0).toFixed(2));
      if (shares.length && shares.length < listed.length) {
        yield problem("splits-total", rows, "writers", value, "Some of the writers have a share and some don't.");
      } else if (shares.length && Math.abs(total - 100) > 0.05) {
        yield problem("splits-total", rows, "writers", value, `They add up to ${total}%.`);
      }
      const whole = (w) => !w || w.includes(" ") || filler(w) || tables.oneName.includes(w.toLowerCase());
      const short = listed.filter((w) => !whole(w));
      if (!short.length) continue;
      const matches = new Map(short.map((w) => [w, full.get(skeleton(w)) ?? []]));
      if ([...matches.values()].every((found) => found.length === 1)) {
        const changes = { writers: join(written.map(([w, share]) => (matches.get(w)?.[0] ?? w) + share)) };
        const message = `Probably ${matches.get(short[0])[0]}, who's on other songs here.`;
        yield problem("writers-short", rows, "writers", value, message, changes);
      } else yield problem("writers-short", rows, "writers", value, `${short[0]} needs a last name.`);
    }
  }

  function knownDate(catalog, row, name) {
    const value = catalog.get(row, name);
    if (isDate(value)) return value;
    const options = readDate(value);
    return options.length === 1 ? options[0] : null;
  }

  function* dates(catalog) {
    for (const name of ["release_date", "original_date"]) {
      for (const [rows, value] of catalog.units(name)) {
        const found = (...rest) => problem("date-format", rows, name, value, ...rest);
        const text = clean(value);
        if (!text) {
          if (name === "release_date") yield problem("date-missing", rows, name, value, "Add the day it goes live.");
          continue;
        }
        if (isDate(value) || (name === "original_date" && /^(19|20)[0-9]{2}$/.test(text))) continue;
        const options = isDate(text) ? [text] : readDate(text);
        if (options.length === 1) yield found(`It's ${sayDate(options[0])}.`, { [name]: options[0] }, true);
        else if (options.length) yield found(`It could be ${options.map(sayDate).join(" or ")}.`);
        else yield found("It should be the year, month and day, like 2025-03-14.");
      }
    }
    for (const release of catalog.releases()) {
      if (new Set(release.map((row) => knownDate(catalog, row, "release_date"))).size > 1) continue;
      for (const row of release) {
        const out = knownDate(catalog, row, "release_date");
        const original = knownDate(catalog, row, "original_date");
        if (!out || !original || original <= out) continue;
        const value = catalog.raw(row, "original_date");
        const rows = release.filter((r) => catalog.raw(r, "original_date") === value);
        yield problem("date-order", rows, "original_date", value, `The release date is ${sayDate(out)}.`);
        break;
      }
    }
  }

  function* rights(catalog) {
    for (const name of ["p_line", "c_line"]) {
      for (const [rows, value] of catalog.units(name)) {
        const text = clean(value);
        const out = knownDate(catalog, rows[0], "release_date")?.slice(0, 4);
        const label = catalog.get(rows[0], "label");
        const guess = out && label ? { [name]: `${out} ${label}` } : {};
        if (!text) {
          yield problem("rights-missing", rows, name, value, "It's usually the year and the label.", guess);
          continue;
        }
        const found = (...rest) => problem("rights-format", rows, name, value, ...rest);
        const plain = text.replace(SYMBOL, "");
        const year = /^([0-9]{4}) [^ ]/u.exec(plain)?.[1];
        if (!year) yield found("It doesn't start with a year.", guess);
        else if (out && year > out) yield found(`The year is after the release date (${out}).`);
        else if (plain !== text) yield found("Leave the symbol off.", { [name]: plain }, true);
      }
    }
  }

  function* details(catalog) {
    const genres = new Map(tables.genres.map((genre) => [skeleton(genre), genre]));
    for (const [other, genre] of Object.entries(tables.otherGenres)) genres.set(other, genre);
    for (const [rows, value] of catalog.units("genre")) {
      const text = clean(value);
      if (!text) yield problem("genre-missing", rows, "genre", value, "Pick the closest one.");
      else if (!tables.genres.includes(text)) {
        const known = genres.get(skeleton(text));
        if (known) yield problem("genre-unknown", rows, "genre", value, `Stores call it ${known}.`, { genre: known }, true);
        else yield problem("genre-unknown", rows, "genre", value, "Pick the closest one.");
      }
    }
    const answers = new Map(Object.entries(tables.otherExplicit));
    for (const answer of tables.explicit) answers.set(answer.toLowerCase(), answers.get(answer.toLowerCase()) ?? answer);
    for (const [rows, value] of catalog.units("explicit")) {
      const text = clean(value);
      if (!text) {
        yield problem("explicit-missing", rows, "explicit", value, "Listen for anything a store would label.");
      } else if (!tables.explicit.includes(value)) {
        const known = answers.get(text.toLowerCase());
        const message = known ? `That means ${known.toLowerCase()}.` : "Use Yes, No or Clean.";
        yield problem("explicit-format", rows, "explicit", value, message, known ? { explicit: known } : {}, Boolean(known));
      }
    }
    for (const [rows, value] of catalog.units("language")) {
      if (!clean(value)) yield problem("language-missing", rows, "language", value, "Use Instrumental if nobody sings.");
    }
    for (const [rows, value] of catalog.units("length")) {
      const text = clean(value);
      if (!text) continue;
      const seconds = readLength(text);
      if (seconds === null) {
        let guess = "";
        if (/^[0-9]{1,2}[.;,][0-9]{2}$/.test(text) && Number(text.slice(-2)) < 60) {
          guess = `${text.slice(0, -3)}:${text.slice(-2)}`;
        } else if (/^[0-9]{2,4}$/.test(text)) guess = writeLength(Number(text));
        const message = guess ? `Probably ${guess}.` : "Check it against the audio.";
        yield problem("length-format", rows, "length", value, message, guess ? { length: guess } : {});
      } else if (seconds < 30) {
        yield problem("length-short", rows, "length", value, `It's ${seconds} seconds long.`);
      }
    }
  }

  function* wholeReleases(catalog) {
    for (const release of catalog.releases()) {
      let complete = true;
      if (catalog.has("track")) {
        const wrong = release.filter((row) => !/^[0-9]{1,3}$/.test(catalog.get(row, "track")));
        for (const row of wrong) {
          complete = false;
          yield problem("track-order", [row], "track", catalog.raw(row, "track"), "It should be a plain number.");
        }
        const discs = new Map();
        for (const row of wrong.length ? [] : release) group(discs, catalog.get(row, "disc"), row);
        for (const songs of discs.values()) {
          let expected = 1;
          const numbered = songs.map((row) => [Number(catalog.get(row, "track")), row]);
          for (const [number, row] of numbered.sort((a, b) => a[0] - b[0] || a[1] - b[1])) {
            if (number !== expected) {
              complete = false;
              let message = `Tracks ${expected} to ${number - 1} are missing.`;
              if (number < expected) message = `Two songs are both track ${number}.`;
              else if (number === expected + 1) message = `Track ${expected} is missing.`;
              yield problem("track-order", [row], "track", catalog.raw(row, "track"), message);
            }
            expected = Math.max(expected, number + 1);
          }
        }
      }
      const lengths = release.map((row) => readLength(catalog.get(row, "length")));
      const value = catalog.raw(release[0], "type");
      const typed = clean(value).toLowerCase();
      if (!catalog.has("type") || !tables.types.includes(typed) || !complete || lengths.includes(null)) continue;
      const total = lengths.reduce((sum, length) => sum + length, 0);
      const right =
        lengths.length > 6 || total > 1800 ? "Album"
          : lengths.length < 4 && !lengths.some((length) => length >= 600) ? "Single" : "EP";
      if (typed === right.toLowerCase()) continue;
      const songs = release.length === 1 ? "1 song" : `${release.length} songs`;
      const kind = { Single: "a single", EP: "an EP", Album: "an album" }[right];
      const message = `With ${songs} and ${writeLength(total)} of music, it's ${kind}.`;
      yield problem("type-mismatch", release, "type", value, message, { type: right });
    }
  }

  function song(catalog, row) {
    const artist = catalog.mainArtist(row);
    return `"${catalog.get(row, "title")}"${artist ? ` by ${artist}` : ""}`;
  }

  const CHECKS = [isrc, isrcShared, isrcSplit, upc, upcAcross, releaseMixed, names, titles, artistNames, writers, dates,
    rights, details, wholeReleases];

  const check = (catalog) =>
    CHECKS.flatMap((part) => [...part(catalog)])
      .sort((a, b) => ORDER[a.rule] - ORDER[b.rule] || a.rows[0] - b.rows[0]);

  function standing(catalog, problems) {
    const levels = new Map();
    for (const { rule, rows } of problems) for (const row of rows) group(levels, row, LEVEL[rule]);
    return catalog.releases().map((rows) => {
      const found = rows.flatMap((row) => levels.get(row) ?? []);
      return { rows, status: found.includes("error") ? "fix" : found.length ? "look" : "ready" };
    });
  }

  // ---------- Fixes ----------

  function apply(catalog, problems) {
    const changes = [];
    const touched = new Set();
    for (const problem of problems) {
      const { rule, rows, changes: wanted } = problem;
      const cells = rows.flatMap((row) => Object.keys(wanted).map((name) => `${row} ${name}`));
      if (cells.some((cell) => touched.has(cell))) continue;
      cells.forEach((cell) => touched.add(cell));
      for (const row of rows) {
        for (const [field, after] of Object.entries(wanted)) {
          const before = catalog.raw(row, field);
          if (before === after) continue;
          catalog.set(row, field, after);
          changes.push({ row, field, before, after, rule, problem });
        }
      }
    }
    return changes;
  }

  function fix(catalog, wanted = (found) => found.safe) {
    const changes = [];
    for (let pass = 0; pass < PASSES; pass++) {
      const made = apply(catalog, check(catalog).filter((p) => Object.keys(p.changes).length && wanted(p)));
      if (!made.length) break;
      changes.push(...made);
    }
    return changes;
  }

  return { parse, fromSheets, readCsv, matchColumns, check, standing, apply, fix, toCsv, clean, readDate, sayDate };
}

if (typeof module !== "undefined") module.exports = CatalogChecks;
