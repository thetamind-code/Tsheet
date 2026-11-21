// Typed-text validation that mirrors the server's input guard (backend/app/gateway/input_guard.py), so people see
// the message while typing. The server still enforces it: this is only the friendly first line.

const sp = (word: string) => word.split("").join("\\s*"); // browsers ignore tabs/newlines inside a URL scheme: "java\tscript:"

const ACTIVE = new RegExp(
  [
    "<\\s*/?\\s*(?:script|iframe|frame|frameset|object|embed|applet|style|link|meta|base|form|svg|math)\\b",
    "<[^>]*[\\s/\"'`]on[a-z]{3,20}\\s*=", // <img src=x onerror=...>
    `\\b${sp("javascript")}\\s*:\\s*[\\w$.]+\\s*[(.=\\[\`]`, // javascript:alert(1)  (not "JavaScript: Migration")
    `\\b${sp("vbscript")}\\s*:`,
    "\\bdata\\s*:\\s*text/html",
    "&#x?0*(?:60|3c)\\s*;?\\s*/?\\s*script",
  ].join("|"),
  "i",
);
// SQL injection: the server binds every value as a parameter, so typed text can't alter a query. This only refuses text
// shaped like an ATTACK (the same rules as backend/app/gateway/input_guard.py); plain words such as "SELECT" or
// "dropped the table" in a normal sentence are accepted.
const SQLI: RegExp[] = [
  /['"`]\s*\)?\s*\b(?:or|and)\b\s*\(?\s*['"`]?[\w ]{0,20}['"`]?\s*(?:=|<>|!=|\blike\b)\s*\(?\s*['"`]?\w{0,20}/i, // ' OR '1'='1
  /\b(?:or|and)\s+(\d{1,6})\s*=\s*\1\b/i, // OR 1=1
  /\b(?:or|and)\s+(['"`])\w{0,10}\1\s*=\s*\1\w{0,10}\1/i, // OR 'a'='a'
  /\bunion\b(?:\s+all|\s+distinct)?\s+select\b/i,
  /;\s*(?:drop\s+(?:table|database|schema|index|view|user)\b|truncate\s+table\b|delete\s+from\b|insert\s+into\b|update\s+[\w.`"[\]]+\s+set\b|alter\s+(?:table|user)\b|create\s+(?:table|user|database)\b|exec(?:ute)?\s*[\s(]\s*\w|shutdown\b|grant\s+\w+|select\s+[\w*(][^;]{0,60}\bfrom\b)/i, // ; DROP TABLE x
  /\b(?:or|and)\s*\(?\s*(?:sleep|benchmark|pg_sleep|randomblob)\s*\(/i,
  /['";`]\s*(?:sleep|benchmark|pg_sleep)\s*\(\s*\d/i,
  /\bwaitfor\s+delay\b/i, /\bxp_cmdshell\b/i, /\bload_file\s*\(/i, /\binto\s+(?:out|dump)file\b/i,
  /\binformation_schema\b/i, /\b(?:extractvalue|updatexml)\s*\(/i, /\b(?:or|and)\s*\(\s*select\b/i,
  /['"`]\s*\)?\s*(?:--|#)\s*$/i, // admin'--
];

const decodeEntities = (t: string) =>
  t
    .replace(/&nbsp;/gi, " ")
    .replace(/&quot;/gi, '"')
    .replace(/&apos;/gi, "'")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/&#x([0-9a-f]+);/gi, (_m, h) => String.fromCodePoint(parseInt(h, 16)))
    .replace(/&#(\d+);/g, (_m, d) => String.fromCodePoint(Number(d)))
    .replace(/&amp;/gi, "&")
    .replace(/\u00a0/g, " ");

// The text as an attacker would hide it: tags removed (as a space and as nothing), &entities; and %escapes decoded,
// SQL block comments dropped (MySQL's executable /*! ... */ comments keep their content).
function sqlViews(text: string): string[] {
  if (!/[<&%]/.test(text) && !text.includes("/*")) return [text];
  return [" ", ""].map((tagRepl) => {
    let t = decodeEntities(text.replace(/<[^>]{0,2000}>/g, tagRepl));
    if (t.includes("%")) {
      try { t = decodeURIComponent(t); } catch { /* not a valid escape sequence: leave it */ }
    }
    return t.replace(/\/\*!\d{0,6}([\s\S]{0,200}?)\*\//g, " $1 ").replace(/\/\*[\s\S]{0,200}?\*\//g, " ").replace(/\s+/g, " ");
  });
}

export function sqlInjectionLooksLike(text: string): boolean {
  return sqlViews(text).some((v) => SQLI.some((p) => p.test(v)));
}

// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/;
const PLAIN = /[<>\r\n]/;

/**
 * The message to show for a typed value, or null when it is fine.
 * `plain` = a name-like field (project name, client...): no < > or line breaks at all.
 * Other fields only refuse scripts and active HTML; normal rich text is not affected.
 */
export function textProblem(value: string, label: string, plain = true): string | null {
  if (CONTROL.test(value)) return `${label} contains characters that aren't allowed.`;
  if (ACTIVE.test(value)) return `${label} can't contain scripts or HTML code.`;
  if (sqlInjectionLooksLike(value)) return `${label} can't contain SQL commands or injection patterns.`;
  if (plain && PLAIN.test(value)) return `${label} can't contain the characters < or > or line breaks.`;
  return null;
}

// Names (project, client): letters, numbers, spaces and the characters . & _ -
const NAME_OK = /^[\p{L}\p{N}_&.\- ]+$/u;

/** Message when a name uses a character outside letters, numbers, spaces and . & _ -. Empty is not an error here (required is checked separately). */
export function namePatternProblem(value: string, label: string): string | null {
  const v = value.trim();
  if (!v) return null;
  return NAME_OK.test(v) ? null : `${label} can only use letters, numbers, spaces and these characters: . & _ -`;
}

/** Everything a name must satisfy: no scripts / < >, then only the allowed characters. */
export function nameProblem(value: string, label: string): string | null {
  return textProblem(value, label) ?? namePatternProblem(value, label);
}

// People's names (Full name): like names, plus apostrophes (O'Brien, D\u2019Souza).
const PERSON_OK = /^[\p{L}\p{N}_&.\-'\u2019 ]+$/u;

export function personNameProblem(value: string, label: string): string | null {
  const script = textProblem(value, label);
  if (script) return script;
  const v = value.trim();
  if (!v) return null;
  return PERSON_OK.test(v) ? null : `${label} can only use letters, numbers, spaces and these characters: . & _ - '`;
}

// The e-mail shape browsers accept for <input type="email">, plus a real top-level domain.
const EMAIL_OK = /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$/;

export function emailProblem(value: string, label = "Email"): string | null {
  const v = value.trim();
  if (!v) return null;
  const script = textProblem(v, label);
  if (script) return script;
  return v.length <= 254 && EMAIL_OK.test(v) && /\.[A-Za-z]{2,}$/.test(v) ? null : "Enter a valid email address, like jane.doe@company.com.";
}

/** The password policy shown on the template: 10+ characters, upper and lower case, a number and a symbol. Empty = fine (one is generated). */
export function passwordProblem(pw: string): string | null {
  if (!pw) return null;
  if (pw.length < 10) return "Use at least 10 characters.";
  if (!/[a-z]/.test(pw) || !/[A-Z]/.test(pw)) return "Use both upper and lower case letters.";
  if (!/\d/.test(pw)) return "Include a number.";
  if (!/[^A-Za-z0-9]/.test(pw)) return "Include a symbol, such as ! or #.";
  return null;
}

/** For rich-text fields such as the Weekly summary (HTML formatting is allowed; scripts and SQL injection are not). */
export const richTextProblem = (value: string, label: string): string | null => textProblem(value, label, false);
