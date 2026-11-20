// Converts relevance_qlora.py (cells split by "# %%") into relevance_qlora.ipynb. Run: node make_notebook.js
const fs = require("fs");
const src = fs.readFileSync(__dirname + "/relevance_qlora.py", "utf8").replace(/\r\n/g, "\n");
const cells = src.split(/^# %%/m).slice(1).map((chunk) => {
  const [head, ...rest] = chunk.split("\n");
  const md = head.trim().startsWith("[markdown]");
  let lines = rest;
  if (md) lines = lines.map((l) => l.replace(/^# ?/, ""));
  else {
    if (head.trim()) lines = ["# " + head.trim(), ...lines];
    lines = lines.map((l) => l.replace(/^# !pip/, "!pip"));  // un-comment installs
  }
  const text = lines.join("\n").replace(/^\n+|\n+$/g, "");
  const source = text.split("\n").map((l, i, a) => (i < a.length - 1 ? l + "\n" : l));
  return md ? { cell_type: "markdown", metadata: {}, source }
            : { cell_type: "code", metadata: {}, execution_count: null, outputs: [], source };
});
const nb = { cells, nbformat: 4, nbformat_minor: 5,
  metadata: { kernelspec: { name: "python3", display_name: "Python 3", language: "python" } } };
fs.writeFileSync(__dirname + "/relevance_qlora.ipynb", JSON.stringify(nb, null, 1));
console.log(cells.length + " cells written");
