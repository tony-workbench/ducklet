// Colours for Python source, as plain pieces of text: never HTML.

const KEYWORDS = new Set(
  (
    'False None True and as assert async await break case class continue def del elif else except finally for ' +
    'from global if import in is lambda match nonlocal not or pass raise return try while with yield'
  ).split(' '),
);
const BUILTINS = new Set(
  (
    'abs all any bool chr dict enumerate filter float input int isinstance iter len list map max min next ' +
    'object open ord print range repr reversed round set sorted str sum super tuple type zip'
  ).split(' '),
);
const TOKEN =
  /(#.*)|("""|''')|("(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?)|(\b\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?\b)|([A-Za-z_]\w*)|(\s+|.)/g;

const nameKind = (name, before) => {
  if (KEYWORDS.has(name)) return 'kw';
  return BUILTINS.has(name) || before === 'def' || before === 'class' ? 'fn' : '';
};

function push(out, kind, text) {
  const last = out[out.length - 1];
  if (last && last[0] === kind) last[1] += text;
  else out.push([kind, text]);
}

/** The end of a triple-quoted string that starts before `from`: its last index, or -1 when it stays open. */
function closes(line, quotes, from) {
  const end = line.indexOf(quotes, from);
  return end < 0 ? -1 : end + 3;
}

/** One line from `at` on. Returns the quotes of a triple-quoted string left open at its end, or ''. */
function readLine(line, at, out) {
  let word = ''; // the word before, so the name after def or class is coloured as a name
  TOKEN.lastIndex = at;
  for (let m = TOKEN.exec(line); m && m[0]; m = TOKEN.exec(line)) {
    const [text, comment, triple, str, num, name] = m;
    if (triple) {
      const end = closes(line, triple, TOKEN.lastIndex);
      push(out, 'str', end < 0 ? line.slice(m.index) : line.slice(m.index, end));
      if (end < 0) return triple;
      TOKEN.lastIndex = end;
    } else if (name) push(out, nameKind(name, word), text);
    else push(out, comment ? 'com' : str ? 'str' : num ? 'num' : '', text);
    if (name) word = name;
    else if (text.trim()) word = '';
  }
  return '';
}

/** Each line of a program as [kind, text] pieces: kw, str, num, com, fn, or '' for the rest. A triple-quoted
 *  string may run over several lines. A pure function. */
export function highlight(lines) {
  let open = '';
  return lines.map((line) => {
    const out = [];
    if (!open) {
      open = readLine(line, 0, out);
      return out;
    }
    const end = closes(line, open, 0);
    if (end < 0) return line ? [['str', line]] : [];
    push(out, 'str', line.slice(0, end));
    open = readLine(line, end, out);
    return out;
  });
}
