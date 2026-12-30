/* Read and write Excel files in the browser, with nothing uploaded. sheets.py explains why
   that matters for codes. The tests make sure both read the same files the same way. */
const Sheets = (() => {
  "use strict";
  const DATES = new Set([14, 15, 16, 17, 22, 27, 28, 29, 30, 31, 34, 35, 36, 50, 51, 52, 53, 54, 55, 56, 57, 58]);
  const TIMES = new Set([18, 19, 20, 21, 32, 33, 45, 46, 47]);
  const unreadable = () => new Error("This couldn't be read as an Excel file.");

  // ---------- The zip file around it ----------

  async function unzip(bytes) {
    const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    let end = bytes.length - 22;
    while (end >= 0 && view.getUint32(end, true) !== 0x06054b50) end--;
    if (end < 0) throw unreadable();
    const files = new Map();
    let at = view.getUint32(end + 16, true);
    for (let left = view.getUint16(end + 10, true); left > 0; left--) {
      if (view.getUint32(at, true) !== 0x02014b50) throw unreadable();
      const [size, nameSize, extra, comment] = [20, 28, 30, 32].map((i) =>
        i === 20 ? view.getUint32(at + i, true) : view.getUint16(at + i, true));
      const method = view.getUint16(at + 10, true);
      const start = view.getUint32(at + 42, true);
      const name = new TextDecoder().decode(bytes.subarray(at + 46, at + 46 + nameSize));
      const data = start + 30 + view.getUint16(start + 26, true) + view.getUint16(start + 28, true);
      files.set(name, { method, data: bytes.subarray(data, data + size) });
      at += 46 + nameSize + extra + comment;
    }
    return async (name) => {
      const file = files.get(name);
      if (!file) return null;
      if (file.method === 0) return new TextDecoder().decode(file.data);
      if (file.method !== 8) throw unreadable();
      const stream = new Blob([file.data]).stream().pipeThrough(new DecompressionStream("deflate-raw"));
      return new Response(stream).text();
    };
  }

  function crc(bytes) {
    let sum = -1;
    for (const byte of bytes) {
      sum ^= byte;
      for (let bit = 0; bit < 8; bit++) sum = (sum >>> 1) ^ (sum & 1 ? 0xedb88320 : 0);
    }
    return (sum ^ -1) >>> 0;
  }
  function zip(files) {
    const parts = [];
    const index = [];
    let offset = 0;
    const numbers = (...pairs) => {
      const view = new DataView(new ArrayBuffer(pairs.reduce((sum, [size]) => sum + size, 0)));
      let at = 0;
      for (const [size, value] of pairs) {
        if (size === 4) view.setUint32(at, value, true);
        else view.setUint16(at, value, true);
        at += size;
      }
      return new Uint8Array(view.buffer);
    };
    for (const [name, text] of files) {
      const [title, data] = [new TextEncoder().encode(name), new TextEncoder().encode(text)];
      const about = [[2, 20], [2, 0x800], [2, 0], [2, 0], [2, 33], [4, crc(data)], [4, data.length], [4, data.length], [2, title.length], [2, 0]];
      parts.push(numbers([4, 0x04034b50], ...about), title, data);
      index.push(numbers([4, 0x02014b50], [2, 20], ...about, [2, 0], [2, 0], [2, 0], [4, 0], [4, offset]), title);
      offset += 30 + title.length + data.length;
    }
    const size = index.reduce((sum, part) => sum + part.length, 0);
    const end = numbers([4, 0x06054b50], [2, 0], [2, 0], [2, files.length], [2, files.length], [4, size], [4, offset], [2, 0]);
    return new Blob([...parts, ...index, end]);
  }

  // ---------- The XML inside it ----------

  const TAG = /<(\/?)(?:[\w.-]+:)?([\w.-]+)((?:\s+[\w.:-]+\s*=\s*(?:"[^"]*"|'[^']*'))*)\s*(\/?)>([^<]*)/g;
  const NAMED = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" };
  const plain = (text) => text.replace(/&(?:#x([0-9a-f]+)|#([0-9]+)|(\w+));/gi, (whole, hex, number, name) =>
    name ? NAMED[name] ?? whole : String.fromCodePoint(hex ? parseInt(hex, 16) : Number(number)));

  // A small tree of { name, attributes, text, children }.
  function parse(xml) {
    if (xml === null) throw unreadable();
    const root = { name: "", children: [] };
    const open = [root];
    const text = xml.replace(/<!--[\s\S]*?-->/g, "").replace(/\r\n?/g, "\n");
    for (const [, closing, name, attributes, empty, inside] of text.matchAll(TAG)) {
      if (closing) {
        open.pop();
        continue;
      }
      const node = { name, attributes: {}, text: plain(inside), children: [] };
      for (const [, key, one, two] of attributes.matchAll(/([\w.:-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')/g)) {
        node.attributes[key] = plain(one ?? two);
      }
      open.at(-1).children.push(node);
      if (!empty) open.push(node);
    }
    if (open.length !== 1 || !root.children.length) throw unreadable();
    return root.children[0];
  }
  function* find(node, name) {
    if (node.name === name) yield node;
    for (const child of node.children) yield* find(child, name);
  }
  const wordsIn = (node) => node.children.map((child) =>
    (child.name === "t" ? child.text : child.name === "r" ? wordsIn(child) : "")).join("");

  // ---------- Reading ----------

  async function read(bytes) {
    const get = await unzip(bytes);
    const workbook = parse(await get("xl/workbook.xml"));
    const links = parse(await get("xl/_rels/workbook.xml.rels")).children;
    const targets = new Map(links.map(({ attributes }) => [attributes.Id, (attributes.Target ?? "").replace(/^\/xl\//, "")]));
    const strings = await get("xl/sharedStrings.xml");
    const shared = strings === null ? [] : parse(strings).children.map(wordsIn);
    const styles = await get("xl/styles.xml");
    const kinds = styles === null ? [] : kindsOf(parse(styles));
    const properties = [...find(workbook, "workbookPr")][0];
    const from1904 = ["1", "true"].includes(properties?.attributes.date1904);

    const sheets = [];
    for (const { attributes } of find(workbook, "sheet")) {
      const link = Object.entries(attributes).find(([key]) => key.endsWith(":id"));
      const target = targets.get(link?.[1]) ?? "";
      if ((attributes.state ?? "visible") !== "visible" || !target.startsWith("worksheets/")) continue;
      sheets.push(rowsOf(parse(await get(`xl/${target}`)), shared, kinds, from1904));
    }
    return sheets;
  }

  function rowsOf(sheet, shared, kinds, from1904) {
    const rows = [];
    for (const row of find(sheet, "row")) {
      const number = Number(row.attributes.r ?? rows.length + 1);
      while (rows.length < number) rows.push([]); // empty rows are left out of the file
      const cells = rows[number - 1];
      for (const cell of find(row, "c")) {
        const place = /^[A-Z]+/.exec(cell.attributes.r ?? "");
        const column = place ? columnOf(place[0]) : cells.length;
        while (cells.length <= column) cells.push("");
        cells[column] = valueOf(cell, shared, kinds, from1904);
      }
    }
    return rows;
  }

  const two = (number) => String(number).padStart(2, "0");
  function valueOf(cell, shared, kinds, from1904) {
    const kind = cell.attributes.t ?? "n";
    if (kind === "inlineStr") return [...find(cell, "is")].map(wordsIn).join("");
    const value = [...find(cell, "v")][0]?.text ?? "";
    if (kind === "s") return value ? shared[Number(value)] : "";
    if (kind === "b") return value === "1" ? "Yes" : "No";
    if (kind !== "n" || !value) return value;
    const number = Number(value);
    if (Number.isNaN(number)) throw unreadable();
    const shownAs = kinds[Number(cell.attributes.s ?? 0)] ?? "";
    if (shownAs === "date" && number > 0 && number < 2958466) {
      const start = from1904 ? Date.UTC(1904, 0, 1) : Date.UTC(1899, 11, 30);
      return new Date(start + Math.trunc(number) * 86400000).toISOString().slice(0, 10);
    }
    if ((shownAs === "time" || shownAs === "minutes") && number >= 0 && number < 100) {
      const seconds = Math.round(number * 86400);
      const [hours, minutes, left] = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60];
      if (shownAs === "minutes") return `${hours}:${two(minutes)}`;
      return hours ? `${hours}:${two(minutes)}:${two(left)}` : `${minutes}:${two(left)}`;
    }
    return String(number);
  }

  function kindsOf(styles) {
    const codes = new Map([...find(styles, "numFmt")].map(({ attributes }) => [Number(attributes.numFmtId ?? 0), attributes.formatCode ?? ""]));
    const formats = [...find(styles, "cellXfs")][0]?.children.filter((item) => item.name === "xf") ?? [];
    return formats.map((item) => kindOf(Number(item.attributes.numFmtId ?? 0), codes));
  }
  function kindOf(number, codes) {
    if (!codes.has(number)) {
      if (DATES.has(number)) return "date";
      if (number === 18 || number === 20) return "minutes";
      return TIMES.has(number) ? "time" : "";
    }
    const code = codes.get(number).toLowerCase().replace(/"[^"]*"|\\.|_.|\*./g, "");
    const elapsed = /\[(h+|m+|s+)\]/.exec(code)?.[0] ?? "";
    const rest = code.replace(/\[[^\]]*\]/g, "");
    if (/[yd]/.test(rest)) return "date";
    if (elapsed || /[hs]/.test(rest)) return (rest + elapsed).includes("s") ? "time" : "minutes";
    return "";
  }
  const columnOf = (letters) => [...letters].reduce((sum, letter) => sum * 26 + letter.charCodeAt(0) - 64, 0) - 1;

  // ---------- Writing ----------

  const TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml";
  const LINKS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships";
  const MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main";
  const PACKAGE = "http://schemas.openxmlformats.org/package/2006";
  const HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';
  const safe = (text) => text.replace(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g, "")
    .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  function lettersOf(column) {
    let letters = "";
    for (let left = column + 1; left; left = Math.floor((left - 1) / 26)) {
      letters = String.fromCharCode(65 + ((left - 1) % 26)) + letters;
    }
    return letters;
  }

  // An Excel file with a bold first row, where every cell is text.
  function write(sheets) {
    const each = (make) => sheets.map((sheet, i) => make(i + 1, sheet)).join("");
    return zip([
      ["[Content_Types].xml", `<Types xmlns="${PACKAGE}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="${TYPE}.sheet.main+xml"/><Override PartName="/xl/styles.xml" ContentType="${TYPE}.styles+xml"/>${each((n) => `<Override PartName="/xl/worksheets/sheet${n}.xml" ContentType="${TYPE}.worksheet+xml"/>`)}</Types>`],
      ["_rels/.rels", `<Relationships xmlns="${PACKAGE}/relationships"><Relationship Id="rId1" Type="${LINKS}/officeDocument" Target="xl/workbook.xml"/></Relationships>`],
      ["xl/workbook.xml", `<workbook xmlns="${MAIN}" xmlns:r="${LINKS}"><sheets>${each((n, [name]) => `<sheet name="${safe(name)}" sheetId="${n}" r:id="rId${n}"/>`)}</sheets></workbook>`],
      ["xl/_rels/workbook.xml.rels", `<Relationships xmlns="${PACKAGE}/relationships">${each((n) => `<Relationship Id="rId${n}" Type="${LINKS}/worksheet" Target="worksheets/sheet${n}.xml"/>`)}<Relationship Id="rId${sheets.length + 1}" Type="${LINKS}/styles" Target="styles.xml"/></Relationships>`],
      ["xl/styles.xml", STYLES],
      ...sheets.map(([, rows], i) => [`xl/worksheets/sheet${i + 1}.xml`, sheetXml(rows)]),
    ].map(([name, text]) => [name, HEAD + text]));
  }
  // Format 49 is Text. Style 1 is a plain cell and style 2 is the bold first row.
  const cellStyle = (format, font) => `<xf numFmtId="${format}" fontId="${font}" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyFont="1"/>`;
  const STYLES = `<styleSheet xmlns="${MAIN}"><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="3">${cellStyle(0, 0)}${cellStyle(49, 0)}${cellStyle(49, 1)}</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`;

  function sheetXml(rows) {
    const width = Math.max(...rows.map((row) => row.length));
    const columns = Array.from({ length: width }, (_, i) => {
      const longest = rows.reduce((most, row) => Math.max(most, row[i]?.length ?? 0), 0);
      return `<col min="${i + 1}" max="${i + 1}" width="${Math.min(Math.max(longest + 2, 8), 40)}" style="1" customWidth="1"/>`;
    }).join("");
    const body = rows.map((row, r) => {
      const cells = row.map((value, c) => (value
        ? `<c r="${lettersOf(c)}${r + 1}" s="${r ? 1 : 2}" t="inlineStr"><is><t xml:space="preserve">${safe(value)}</t></is></c>` : ""));
      return `<row r="${r + 1}">${cells.join("")}</row>`;
    }).join("");
    // Without ignoredErrors, Excel puts a green warning on every code for being text.
    return `<worksheet xmlns="${MAIN}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>${columns}</cols><sheetData>${body}</sheetData><ignoredErrors><ignoredError sqref="A1:${lettersOf(width - 1)}${rows.length}" numberStoredAsText="1"/></ignoredErrors></worksheet>`;
  }

  return { read, write };
})();

if (typeof module !== "undefined") module.exports = Sheets;
