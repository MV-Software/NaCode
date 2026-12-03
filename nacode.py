#!/usr/bin/env python3
"""
NACODE Compiler v1.4.0
Minimalistische Markup- und Konfigurationssprache — NAGON / MV-Software.
"""

from __future__ import annotations
import argparse
import html
import json
import re
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


INLINE_COMMANDS = {"b", "i", "code", "link", "c"}
VAR_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}")


@dataclass
class LintError:
    file_path: str
    line_num: int
    message: str
    line_text: str = ""

    def format(self) -> str:
        loc = f"{self.file_path}:{self.line_num}" if self.file_path else f"Zeile {self.line_num}"
        detail = f" -> '{self.line_text}'" if self.line_text else ""
        return f"[{loc}] {self.message}{detail}"


@dataclass
class ParseContext:
    errors: list[LintError] = field(default_factory=list)
    included_files: set[Path] = field(default_factory=set)
    used_ids: set[str] = field(default_factory=set)
    variables: dict[str, str] = field(default_factory=dict)


def _unescape_text(text: str) -> str:
    return (
        text.replace(r"\(", "(")
        .replace(r"\)", ")")
        .replace(r"\,", ",")
        .replace(r"\|", "|")
        .replace(r"\\", "\\")
    )


def _interpolate_vars(text: str, ctx: ParseContext | None) -> str:
    if not ctx or "{{" not in text:
        return text

    def repl(match: re.Match[str]) -> str:
        key = match.group(1).lower()
        return ctx.variables.get(key, match.group(0))

    return VAR_PATTERN.sub(repl, text)


def _split_first_arg(arg_string: str) -> tuple[str, str]:
    depth = 0
    i = 0
    while i < len(arg_string):
        char = arg_string[i]
        if char == "\\" and i + 1 < len(arg_string):
            i += 2
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        elif char == "," and depth == 0:
            return arg_string[:i].strip(), arg_string[i + 1 :].strip()
        i += 1
    return "", arg_string.strip()


def _sanitize_color(color_val: str) -> str:
    if re.fullmatch(r"#[0-9a-fA-F]{3,8}|[a-zA-Z]{2,20}", color_val):
        return color_val
    return "inherit"


def _sanitize_url(url_value: str, image: bool = False) -> str:
    value = _unescape_text(url_value).strip()
    if not value or any(ord(ch) < 32 for ch in value):
        return "#"
    match = re.match(r"^([a-zA-Z][a-zA-Z0-9+.-]*):", value)
    if match:
        scheme = match.group(1).lower()
        allowed = {"http", "https"} if image else {"http", "https", "mailto", "tel"}
        if scheme not in allowed:
            return "#"
    return value


def _split_table_row(row_text: str) -> list[str]:
    cells = []
    current = []
    i = 0
    while i < len(row_text):
        if row_text[i] == "\\" and i + 1 < len(row_text):
            current.append(row_text[i : i + 2])
            i += 2
            continue
        if row_text[i] == "|":
            cells.append("".join(current).strip())
            current = []
            i += 1
            continue
        current.append(row_text[i])
        i += 1
    cells.append("".join(current).strip())
    return cells


def _slugify(text: str) -> str:
    plain = re.sub(r"<[^>]+>", "", text)
    plain = html.unescape(plain)
    for src, dst in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss"), ("Ä", "ae"), ("Ö", "oe"), ("Ü", "ue")):
        plain = plain.replace(src, dst)
    normalized = unicodedata.normalize("NFKD", plain).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", normalized.lower()).strip("-")
    return slug or "abschnitt"


def _register_unique_id(raw_id: str, ctx: ParseContext) -> str:
    base = _slugify(raw_id)
    candidate = base
    counter = 2
    while candidate in ctx.used_ids:
        candidate = f"{base}-{counter}"
        counter += 1
    ctx.used_ids.add(candidate)
    return candidate


def _split_heading_and_id(rest: str) -> tuple[str, str | None]:
    depth = 0
    i = 0
    n = len(rest)
    while i < n:
        ch = rest[i]
        if ch == "\\" and i + 1 < n:
            i += 2
            continue
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and rest.startswith("->", i):
            title_part = rest[:i].strip()
            id_part = rest[i + 2 :].strip()
            if id_part:
                return title_part, id_part
        i += 1
    return rest, None


def parse_inline_elements(
    text: str,
    ctx: ParseContext | None = None,
    file_path: str = "<string>",
    line_num: int = 0,
) -> str:
    text = _interpolate_vars(text, ctx)
    result = []
    i = 0
    n = len(text)

    while i < n:
        if text[i] == "\\" and i + 1 < n:
            result.append(html.escape(text[i + 1]))
            i += 2
            continue

        matched_cmd = None
        for cmd in INLINE_COMMANDS:
            if text.startswith(cmd + "(", i) and (i == 0 or not text[i - 1].isalnum()):
                matched_cmd = cmd
                break

        if matched_cmd:
            start_inner = i + len(matched_cmd) + 1
            depth = 1
            j = start_inner
            while j < n and depth > 0:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == "(":
                    depth += 1
                elif text[j] == ")":
                    depth -= 1
                j += 1

            if depth != 0:
                if ctx is not None:
                    ctx.errors.append(
                        LintError(file_path, line_num, f"Ungeschlossener Inline-Befehl '{matched_cmd}('", text.strip())
                    )
                result.append(html.escape(text[i:]))
                break

            inner_raw = text[start_inner : j - 1]
            if matched_cmd == "b":
                result.append(f"<strong>{parse_inline_elements(inner_raw, ctx, file_path, line_num)}</strong>")
            elif matched_cmd == "i":
                result.append(f"<em>{parse_inline_elements(inner_raw, ctx, file_path, line_num)}</em>")
            elif matched_cmd == "code":
                result.append(f"<code>{html.escape(_unescape_text(inner_raw))}</code>")
            elif matched_cmd == "link":
                url, label = _split_first_arg(inner_raw)
                if not url and not label and ctx is not None:
                    ctx.errors.append(LintError(file_path, line_num, "Leerer link()-Befehl", text.strip()))
                safe_url = html.escape(_sanitize_url(url or label), quote=True)
                rendered_label = parse_inline_elements(label, ctx, file_path, line_num) if url and label else safe_url
                result.append(f'<a href="{safe_url}">{rendered_label}</a>')
            elif matched_cmd == "c":
                color, content = _split_first_arg(inner_raw)
                if not color and ctx is not None:
                    ctx.errors.append(LintError(file_path, line_num, "Fehlende Farbangabe in c(farbe, text)", text.strip()))
                safe_color = _sanitize_color(_unescape_text(color))
                result.append(f'<span style="color: {safe_color}">{parse_inline_elements(content, ctx, file_path, line_num)}</span>')

            i = j
            continue

        result.append(html.escape(text[i]))
        i += 1

    return "".join(result)


def parse_nacode(
    source_text: str,
    base_dir: Path | None = None,
    file_path: str = "<string>",
    ctx: ParseContext | None = None,
    include_stack: tuple[Path, ...] = (),
) -> tuple[dict[str, Any], list[LintError]]:
    if ctx is None:
        ctx = ParseContext()

    document: dict[str, Any] = {
        "metadata": {"title": "NAGON Dokument", "author": "NAGON", "lang": "de"},
        "variables": {},
        "navigation": [],
        "content": [],
    }

    lines = source_text.splitlines()
    state = "NORMAL"
    block_start_line = 0
    code_lang = ""
    code_lines: list[str] = []
    table_rows: list[list[str]] = []

    current_paragraph: list[tuple[int, str]] = []
    current_ul: list[str] = []
    current_ol: list[str] = []
    current_checklist: list[dict[str, Any]] = []
    current_actions: list[dict[str, str]] = []

    def flush_paragraph() -> None:
        if current_paragraph:
            first_line = current_paragraph[0][0]
            joined = " ".join(txt for _, txt in current_paragraph)
            document["content"].append({"type": "paragraph", "text": parse_inline_elements(joined, ctx, file_path, first_line)})
            current_paragraph.clear()

    def flush_ul() -> None:
        if current_ul:
            document["content"].append({"type": "list", "ordered": False, "items": list(current_ul)})
            current_ul.clear()

    def flush_ol() -> None:
        if current_ol:
            document["content"].append({"type": "list", "ordered": True, "items": list(current_ol)})
            current_ol.clear()

    def flush_checklist() -> None:
        if current_checklist:
            document["content"].append({"type": "checklist", "items": list(current_checklist)})
            current_checklist.clear()

    def flush_actions() -> None:
        if current_actions:
            document["content"].append({"type": "action_group", "items": list(current_actions)})
            current_actions.clear()

    def flush_all() -> None:
        flush_paragraph()
        flush_ul()
        flush_ol()
        flush_checklist()
        flush_actions()

    for line_num, raw_line in enumerate(lines, 1):
        stripped = raw_line.strip()

        if state == "CODE":
            if raw_line.rstrip("\r\n") == "end":
                document["content"].append({"type": "code_block", "language": code_lang, "code": "\n".join(code_lines)})
                code_lines = []
                code_lang = ""
                state = "NORMAL"
            else:
                code_lines.append(raw_line.rstrip("\r\n"))
            continue

        if state == "TABLE":
            if stripped == "end":
                if table_rows:
                    document["content"].append({"type": "table", "headers": table_rows[0], "rows": table_rows[1:]})
                table_rows = []
                state = "NORMAL"
            elif stripped and stripped != "rem" and not stripped.startswith("rem "):
                table_rows.append([parse_inline_elements(cell, ctx, file_path, line_num) for cell in _split_table_row(stripped)])
            continue

        if state == "META":
            if stripped == "end":
                state = "NORMAL"
            elif stripped and stripped != "rem" and not stripped.startswith("rem "):
                if ":" in stripped:
                    k, v = stripped.split(":", 1)
                    key_clean = k.strip().lower()
                    val_clean = v.strip()
                    document["metadata"][key_clean] = val_clean
                    ctx.variables[key_clean] = val_clean
                    document["variables"][key_clean] = val_clean
                else:
                    ctx.errors.append(LintError(file_path, line_num, "Ungültige Meta-Zeile (erwartet 'Schlüssel: Wert')", stripped))
            continue

        if not stripped:
            flush_all()
            continue

        if stripped == "rem" or stripped.startswith("rem "):
            continue

        parts = stripped.split(" ", 1)
        keyword = parts[0]
        rest = parts[1].strip() if len(parts) > 1 else ""

        if keyword == "meta" and not rest:
            flush_all()
            state = "META"
            block_start_line = line_num
            continue

        if keyword == "var":
            flush_all()
            if "=" in rest:
                vk, vv = rest.split("=", 1)
                var_name = vk.strip().lower()
                var_val = _interpolate_vars(vv.strip(), ctx)
                if re.fullmatch(r"[a-zA-Z0-9_.-]+", var_name):
                    ctx.variables[var_name] = var_val
                    document["variables"][var_name] = var_val
                else:
                    ctx.errors.append(LintError(file_path, line_num, f"Ungültiger Variablenname '{var_name}'", stripped))
            else:
                ctx.errors.append(LintError(file_path, line_num, "Ungültige var-Syntax (erwartet 'var schluessel = Wert')", stripped))
            continue

        if keyword == "code" and not stripped.startswith("code("):
            flush_all()
            state = "CODE"
            block_start_line = line_num
            code_lang = rest
            code_lines = []
            continue

        if keyword == "table" and not rest:
            flush_all()
            state = "TABLE"
            block_start_line = line_num
            table_rows = []
            continue

        if keyword == "include":
            flush_all()
            if not rest:
                ctx.errors.append(LintError(file_path, line_num, "Fehlender Dateipfad bei 'include'", stripped))
                continue
            if base_dir is None:
                ctx.errors.append(LintError(file_path, line_num, "'include' erfordert ein Basisverzeichnis", stripped))
                continue
            inc_path = (base_dir / rest).resolve()
            if not inc_path.is_relative_to(base_dir.resolve()):
                ctx.errors.append(LintError(file_path, line_num, "Include-Pfad darf das Basisverzeichnis nicht verlassen", stripped))
                continue
            if inc_path in include_stack:
                ctx.errors.append(LintError(file_path, line_num, f"Zirkuläres Include erkannt: {rest}", stripped))
                continue
            if not inc_path.is_file():
                ctx.errors.append(LintError(file_path, line_num, f"Include-Datei nicht gefunden: {rest}", stripped))
                continue

            inc_doc, _ = parse_nacode(
                inc_path.read_text(encoding="utf-8"),
                base_dir=inc_path.parent,
                file_path=str(inc_path),
                ctx=ctx,
                include_stack=include_stack + (inc_path,),
            )
            for mk, mv in inc_doc["metadata"].items():
                if mk not in document["metadata"] or document["metadata"][mk] in ("NAGON Dokument", "NAGON"):
                    document["metadata"][mk] = mv
            document["variables"].update(inc_doc.get("variables", {}))
            document["navigation"].extend(inc_doc["navigation"])
            document["content"].extend(inc_doc["content"])
            continue

        if keyword == "nav":
            flush_all()
            if "->" in rest:
                url, label = rest.split("->", 1)
                document["navigation"].append({
                    "url": html.escape(_sanitize_url(_interpolate_vars(url.strip(), ctx)), quote=True),
                    "label": parse_inline_elements(label.strip(), ctx, file_path, line_num),
                })
            else:
                ctx.errors.append(LintError(file_path, line_num, "Ungültige nav-Syntax (erwartet 'nav /url -> Name')", stripped))
            continue

        if keyword == "action":
            flush_paragraph()
            flush_ul()
            flush_ol()
            flush_checklist()
            if "->" in rest:
                url, label = rest.split("->", 1)
                current_actions.append({
                    "url": html.escape(_sanitize_url(_interpolate_vars(url.strip(), ctx)), quote=True),
                    "label": parse_inline_elements(label.strip(), ctx, file_path, line_num),
                })
            else:
                ctx.errors.append(LintError(file_path, line_num, "Ungültige action-Syntax (erwartet 'action /url -> Beschriftung')", stripped))
            continue

        if keyword == "img":
            flush_all()
            if not rest:
                ctx.errors.append(LintError(file_path, line_num, "Fehlende Bild-URL bei 'img'", stripped))
                continue
            img_parts = rest.split(" ", 1)
            img_url = _sanitize_url(_interpolate_vars(img_parts[0], ctx), image=True)
            caption = img_parts[1].strip() if len(img_parts) > 1 else ""
            document["content"].append({
                "type": "image",
                "url": html.escape(img_url, quote=True),
                "alt": html.escape(_unescape_text(_interpolate_vars(caption, ctx)), quote=True),
                "caption": parse_inline_elements(caption, ctx, file_path, line_num),
            })
            continue

        if keyword == "line" and not rest:
            flush_all()
            document["content"].append({"type": "divider"})
            continue

        if keyword == "slide" and not rest:
            flush_all()
            document["content"].append({"type": "slide_break"})
            continue

        if keyword == "item":
            flush_paragraph()
            flush_ol()
            flush_checklist()
            flush_actions()
            current_ul.append(parse_inline_elements(rest, ctx, file_path, line_num))
            continue

        if keyword == "step":
            flush_paragraph()
            flush_ul()
            flush_checklist()
            flush_actions()
            current_ol.append(parse_inline_elements(rest, ctx, file_path, line_num))
            continue

        if keyword in ("check", "checked"):
            flush_paragraph()
            flush_ul()
            flush_ol()
            flush_actions()
            current_checklist.append({
                "checked": keyword == "checked",
                "text": parse_inline_elements(rest, ctx, file_path, line_num),
            })
            continue

        if keyword in ("head", "sub"):
            flush_all()
            heading_raw, explicit_id = _split_heading_and_id(rest)
            parsed_heading = parse_inline_elements(heading_raw, ctx, file_path, line_num)
            heading_id = _register_unique_id(explicit_id or parsed_heading, ctx)
            document["content"].append({"type": keyword, "id": heading_id, "text": parsed_heading})
            continue

        if keyword in ("lead", "note", "warn"):
            flush_all()
            document["content"].append({"type": keyword, "text": parse_inline_elements(rest, ctx, file_path, line_num)})
            continue

        flush_ul()
        flush_ol()
        flush_checklist()
        flush_actions()
        current_paragraph.append((line_num, stripped))

    if state != "NORMAL":
        ctx.errors.append(LintError(file_path, block_start_line, f"Nicht geschlossener '{state.lower()}'-Block (fehlendes 'end')"))

    flush_all()
    return document, ctx.errors


def generate_html(
    doc: dict[str, Any],
    custom_css: str | None = None,
    favicon: str | None = None,
) -> str:
    meta = doc["metadata"]
    title = html.escape(meta.get("title", "NAGON Dokument"))
    author = html.escape(meta.get("author", "NAGON"))
    description = html.escape(meta.get("description", ""), quote=True)
    lang = html.escape(meta.get("lang", "de"), quote=True)
    version = html.escape(meta.get("version", ""))

    default_css = """
    :root {
        --bg: #F8F7F4;
        --surface: #EFECE6;
        --text: #1A1D21;
        --text-muted: #4A515B;
        --border: #D5D2CA;
        --primary: #2A7B76;
        --signal: #D95D39;
    }
    @media (prefers-color-scheme: dark) {
        :root {
            --bg: #14171A;
            --surface: #1D2126;
            --text: #F0EFEA;
            --text-muted: #9BA3AE;
            --border: #2E343C;
            --primary: #3A9E98;
            --signal: #E06D4B;
        }
    }
    * { box-sizing: border-box; }
    html { scroll-behavior: smooth; }
    body {
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
        background: var(--bg);
        color: var(--text);
        line-height: 1.7;
        max-width: 860px;
        margin: 0 auto;
        padding: 2.5rem 1.25rem;
    }
    header {
        border-bottom: 1px solid var(--text);
        padding-bottom: 1.25rem;
        margin-bottom: 2.5rem;
        display: flex;
        flex-wrap: wrap;
        justify-content: space-between;
        align-items: baseline;
        gap: 1rem;
    }
    .brand-group { display: flex; align-items: baseline; gap: 0.75rem; }
    .site-title {
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        font-size: 0.95rem; font-weight: 700; letter-spacing: 0.04em;
        text-transform: uppercase; color: var(--text);
    }
    .site-version {
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        font-size: 0.75rem; color: var(--primary); border: 1px solid var(--border);
        background: var(--surface); padding: 0.1rem 0.4rem;
    }
    nav { display: flex; flex-wrap: wrap; gap: 1.25rem; }
    nav a {
        color: var(--text-muted); text-decoration: none; font-size: 0.92rem;
        border-bottom: 1px solid transparent;
    }
    nav a:hover { color: var(--primary); border-bottom-color: var(--primary); }
    h1 {
        font-size: 2.15rem; line-height: 1.18; letter-spacing: -0.025em;
        margin: 0 0 1rem 0; scroll-margin-top: 2rem;
    }
    h1 + h2 {
        margin-top: 0.35rem; margin-bottom: 1.5rem; padding-top: 0; border-top: none;
        font-size: 1.2rem; font-weight: 400; color: var(--text-muted);
    }
    h1 + h2::before { display: none; }
    .lead {
        font-size: 1.14rem; line-height: 1.65; color: var(--text); max-width: 62ch;
        padding-bottom: 1.5rem; margin: 0 0 2rem 0; border-bottom: 1px solid var(--text);
    }
    h2 {
        position: relative; font-size: 1.35rem; line-height: 1.3;
        margin: 2.75rem 0 0.85rem 0; padding-top: 1.25rem;
        border-top: 1px solid var(--border); scroll-margin-top: 2rem;
    }
    h2::before {
        content: ""; position: absolute; top: -1px; left: 0;
        width: 2.5rem; height: 2px; background: var(--primary);
    }
    p { margin: 0 0 1.25rem 0; max-width: 65ch; color: var(--text-muted); }
    .nacode-actions { display: flex; flex-wrap: wrap; gap: 0.65rem; margin: 1.15rem 0 1.75rem 0; }
    .nacode-action {
        display: inline-flex; align-items: center; gap: 0.45rem;
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        font-size: 0.84rem; text-decoration: none; color: var(--text);
        background: var(--surface); border: 1px solid var(--border); padding: 0.45rem 0.85rem;
    }
    .nacode-action::after { content: "->"; color: var(--primary); }
    .nacode-action:hover { border-color: var(--primary); color: var(--primary); }
    ul, ol { margin: 0 0 1.5rem 0; padding-left: 1.35rem; }
    li { margin-bottom: 0.45rem; }
    ul li::marker { color: var(--primary); }
    ol li::marker {
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        font-size: 0.88em; color: var(--primary);
    }
    .nacode-checklist {
        list-style: none; padding-left: 0; margin: 0 0 1.5rem 0;
        border-top: 1px solid var(--border);
    }
    .nacode-checklist li {
        display: flex; align-items: flex-start; gap: 0.65rem;
        padding: 0.55rem 0; margin: 0; border-bottom: 1px solid var(--border);
    }
    .nacode-checklist input[type="checkbox"] {
        margin-top: 0.3rem; accent-color: var(--primary); width: 1rem; height: 1rem;
    }
    .nacode-checklist li.is-done span {
        text-decoration: line-through; color: var(--text-muted);
    }
    .note, .warn {
        background: var(--surface); border: 1px solid var(--border);
        border-left: 3px solid var(--primary); padding: 0.95rem 1.2rem; margin: 1.5rem 0;
    }
    .warn { border-left-color: var(--signal); }
    .table-wrap { width: 100%; overflow-x: auto; margin: 1.75rem 0; border: 1px solid var(--border); }
    table { width: 100%; border-collapse: collapse; font-size: 0.92rem; text-align: left; }
    th {
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        font-size: 0.8rem; text-transform: uppercase; letter-spacing: 0.03em;
        background: var(--surface); color: var(--text); padding: 0.7rem 0.9rem;
        border-bottom: 1px solid var(--text);
    }
    td { padding: 0.65rem 0.9rem; border-bottom: 1px solid var(--border); vertical-align: top; }
    tr:last-child td { border-bottom: none; }
    pre {
        background: var(--surface); border: 1px solid var(--border);
        padding: 1rem 1.15rem; margin: 1.25rem 0 1.75rem 0; overflow-x: auto;
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        font-size: 0.86rem; line-height: 1.5;
    }
    pre[data-lang]::before {
        content: attr(data-lang); display: block; font-size: 0.72rem;
        text-transform: uppercase; letter-spacing: 0.05em; color: var(--text-muted);
        border-bottom: 1px solid var(--border); padding-bottom: 0.4rem; margin-bottom: 0.75rem;
    }
    code {
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        background: var(--surface); border: 1px solid var(--border);
        padding: 0.1rem 0.35rem; font-size: 0.88em;
    }
    pre code { background: none; border: none; padding: 0; font-size: inherit; }
    hr { border: none; border-top: 1px solid var(--border); margin: 2.25rem 0; }
    figure { margin: 1.5rem 0; border: 1px solid var(--border); background: var(--surface); }
    figure img { display: block; width: 100%; height: auto; }
    figcaption {
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        font-size: 0.82rem; color: var(--text-muted); padding: 0.6rem 0.9rem;
        border-top: 1px solid var(--border);
    }
    a { color: var(--primary); text-underline-offset: 3px; }
    footer {
        margin-top: 4rem; padding-top: 1.25rem; border-top: 1px solid var(--border);
        font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
        font-size: 0.78rem; color: var(--text-muted);
        display: flex; justify-content: space-between; flex-wrap: wrap; gap: 0.5rem;
    }
    @media print {
        :root { --bg: #FFF !important; --surface: #EFECE6 !important; --text: #1A1D21 !important; --text-muted: #4A515B !important; --border: #D5D2CA !important; --primary: #2A7B76 !important; }
        * { -webkit-print-color-adjust: exact !important; print-color-adjust: exact !important; }
        @page { size: A4; margin: 18mm 16mm; }
        body { max-width: none; padding: 0; }
        h1, h2, h3 { break-after: avoid; page-break-after: avoid; }
        pre, table, figure, .note, .warn, .nacode-checklist { break-inside: avoid; page-break-inside: avoid; }
    }
    """

    css = custom_css if custom_css is not None else default_css

    html_lines = [
        "<!DOCTYPE html>",
        f'<html lang="{lang}">',
        "<head>",
        '  <meta charset="UTF-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1.0">',
    ]
    if description:
        html_lines.append(f'  <meta name="description" content="{description}">')
    if favicon:
        html_lines.append(f'  <link rel="icon" href="{html.escape(favicon, quote=True)}">')
    html_lines.extend([
        f"  <title>{title}</title>",
        f"  <style>{css}</style>",
        "</head>",
        "<body>",
        "  <header>",
        '    <div class="brand-group">',
        f'      <div class="site-title">{title}</div>',
    ])
    if version:
        html_lines.append(f'      <span class="site-version">{version}</span>')
    html_lines.append("    </div>")

    if doc["navigation"]:
        html_lines.append("    <nav>")
        for nav_item in doc["navigation"]:
            html_lines.append(f'      <a href="{nav_item["url"]}">{nav_item["label"]}</a>')
        html_lines.append("    </nav>")

    html_lines.append("  </header>")
    html_lines.append("  <main>")

    for element in doc["content"]:
        etype = element["type"]
        if etype == "paragraph":
            html_lines.append(f'    <p>{element["text"]}</p>')
        elif etype == "lead":
            html_lines.append(f'    <p class="lead">{element["text"]}</p>')
        elif etype == "head":
            id_attr = f' id="{html.escape(element["id"], quote=True)}"' if element.get("id") else ""
            html_lines.append(f'    <h1{id_attr}>{element["text"]}</h1>')
        elif etype == "sub":
            id_attr = f' id="{html.escape(element["id"], quote=True)}"' if element.get("id") else ""
            html_lines.append(f'    <h2{id_attr}>{element["text"]}</h2>')
        elif etype == "action_group":
            html_lines.append('    <div class="nacode-actions">')
            for act in element["items"]:
                html_lines.append(f'      <a class="nacode-action" href="{act["url"]}">{act["label"]}</a>')
            html_lines.append("    </div>")
        elif etype == "list":
            tag = "ol" if element.get("ordered") else "ul"
            html_lines.append(f"    <{tag}>")
            for item in element["items"]:
                html_lines.append(f"      <li>{item}</li>")
            html_lines.append(f"    </{tag}>")
        elif etype == "checklist":
            html_lines.append('    <ul class="nacode-checklist">')
            for chk in element["items"]:
                checked_attr = " checked" if chk.get("checked") else ""
                done_cls = ' class="is-done"' if chk.get("checked") else ""
                html_lines.append(
                    f'      <li{done_cls}><label style="display:flex;gap:0.65rem;align-items:flex-start;cursor:pointer;width:100%;">'
                    f'<input type="checkbox"{checked_attr} onchange="this.closest(\'li\').classList.toggle(\'is-done\', this.checked)">'
                    f'<span>{chk["text"]}</span></label></li>'
                )
            html_lines.append("    </ul>")
        elif etype in ("note", "warn"):
            html_lines.append(f'    <div class="{etype}">{element["text"]}</div>')
        elif etype in ("divider", "slide_break"):
            html_lines.append("    <hr>")
        elif etype == "code_block":
            lang_attr = f' data-lang="{html.escape(element["language"], quote=True)}"' if element.get("language") else ""
            html_lines.append(f"    <pre{lang_attr}><code>{html.escape(element['code'])}</code></pre>")
        elif etype == "table":
            html_lines.append('    <div class="table-wrap"><table><thead><tr>')
            for th in element["headers"]:
                html_lines.append(f"      <th>{th}</th>")
            html_lines.append("    </tr></thead>")
            if element["rows"]:
                html_lines.append("    <tbody>")
                for row in element["rows"]:
                    html_lines.append("      <tr>")
                    for td in row:
                        html_lines.append(f"        <td>{td}</td>")
                    html_lines.append("      </tr>")
                html_lines.append("    </tbody>")
            html_lines.append("    </table></div>")
        elif etype == "image":
            html_lines.append("    <figure>")
            html_lines.append(f'      <img src="{element["url"]}" alt="{element["alt"]}">')
            if element["caption"]:
                html_lines.append(f'      <figcaption>{element["caption"]}</figcaption>')
            html_lines.append("    </figure>")

    html_lines.extend([
        "  </main>",
        "  <footer>",
        "    <span>Generiert mit NACODE</span>",
        f"    <span>{author}</span>",
        "  </footer>",
        "</body>",
        "</html>",
    ])
    return "\n".join(html_lines)


def compile_file(
    input_path: Path,
    output_path: Path | None = None,
    as_json: bool = False,
    check_only: bool = False,
    custom_css: str | None = None,
    favicon: str | None = None,
) -> tuple[bool, dict[str, Any] | None]:
    if not input_path.is_file():
        print(f"Fehler: Datei nicht gefunden -> {input_path}", file=sys.stderr)
        return False, None

    doc, errors = parse_nacode(
        input_path.read_text(encoding="utf-8"),
        base_dir=input_path.parent.resolve(),
        file_path=str(input_path),
        include_stack=(input_path.resolve(),),
    )

    if errors:
        print(f"Linter-Fehler in {input_path}:", file=sys.stderr)
        for err in errors:
            print(f"  - {err.format()}", file=sys.stderr)
        return False, None

    if check_only:
        print(f"OK: {input_path}")
        return True, doc

    if output_path is None:
        output_path = input_path.with_suffix(".json" if as_json else ".html")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    if as_json:
        output_path.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    else:
        output_path.write_text(generate_html(doc, custom_css=custom_css, favicon=favicon), encoding="utf-8")

    print(f"Kompiliert: {input_path} -> {output_path}")
    return True, doc


def run_build(
    source: Path,
    out: Path | None = None,
    as_json: bool = False,
    check_only: bool = False,
    custom_css: str | None = None,
    favicon: str | None = None,
    write_index: bool = False,
) -> bool:
    if source.is_file():
        ok, _ = compile_file(source, out, as_json=as_json, check_only=check_only, custom_css=custom_css, favicon=favicon)
        return ok

    if source.is_dir():
        nacode_files = sorted(source.rglob("*.nacode"))
        if not nacode_files:
            print(f"Keine .nacode-Dateien in {source} gefunden.", file=sys.stderr)
            return False

        out_dir = out or Path("dist")
        all_ok = True
        manifest_entries: list[dict[str, str]] = []

        for f in nacode_files:
            if f.name.startswith("_"):
                continue
            rel = f.relative_to(source)
            suffix = ".json" if as_json else ".html"
            target = (out_dir / rel).with_suffix(suffix)
            ok, doc = compile_file(f, target, as_json=as_json, check_only=check_only, custom_css=custom_css, favicon=favicon)
            if not ok:
                all_ok = False
            elif doc is not None:
                manifest_entries.append({
                    "source": str(rel).replace("\\", "/"),
                    "output": str(rel.with_suffix(suffix)).replace("\\", "/"),
                    "title": doc["metadata"].get("title", rel.stem),
                    "author": doc["metadata"].get("author", "NAGON"),
                    "description": doc["metadata"].get("description", ""),
                })

        if write_index and not check_only and all_ok:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "nacode-manifest.json").write_text(json.dumps(manifest_entries, ensure_ascii=False, indent=2), encoding="utf-8")
            if not as_json:
                index_lines = [
                    "meta",
                    "  Title: Dokumenten-Übersicht",
                    "  Author: NAGON",
                    "end",
                    "",
                    "head Dokumenten-Übersicht",
                    "lead Verzeichnis aller kompilierten NACODE-Seiten.",
                    "",
                ]
                for entry in manifest_entries:
                    desc = f" — {entry['description']}" if entry["description"] else ""
                    index_lines.append(f"item link({entry['output']}, b({entry['title']})){desc}")
                idx_doc, _ = parse_nacode("\n".join(index_lines))
                (out_dir / "index.html").write_text(generate_html(idx_doc, custom_css=custom_css, favicon=favicon), encoding="utf-8")
        return all_ok

    print(f"Fehler: Pfad existiert nicht -> {source}", file=sys.stderr)
    return False


def watch_source(
    source: Path,
    out: Path | None = None,
    as_json: bool = False,
    custom_css: str | None = None,
    favicon: str | None = None,
    write_index: bool = False,
    interval: float = 0.8,
) -> int:
    def snapshot() -> dict[str, float]:
        if source.is_file():
            return {str(source): source.stat().st_mtime} if source.exists() else {}
        if source.is_dir():
            return {str(p): p.stat().st_mtime for p in sorted(source.rglob("*.nacode"))}
        return {}

    last_state = snapshot()
    print(f"Überwache {source} (Beenden mit Strg+C)...")
    run_build(source, out=out, as_json=as_json, custom_css=custom_css, favicon=favicon, write_index=write_index)

    try:
        while True:
            time.sleep(interval)
            current_state = snapshot()
            if current_state != last_state:
                print("Änderung erkannt — kompiliere neu...")
                run_build(source, out=out, as_json=as_json, custom_css=custom_css, favicon=favicon, write_index=write_index)
                last_state = current_state
    except KeyboardInterrupt:
        print("\nWatch-Modus beendet.")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="nacode", description="NACODE Compiler v1.4.0")
    subparsers = parser.add_subparsers(dest="command", required=True)

    for cmd_name, help_txt in [
        ("build", "Kompiliert eine Datei oder ein Verzeichnis"),
        ("watch", "Überwacht Dateien und kompiliert bei Änderungen automatisch neu"),
    ]:
        p = subparsers.add_parser(cmd_name, help=help_txt)
        p.add_argument("source", type=Path, help="Pfad zur .nacode-Datei oder zum Quellordner")
        p.add_argument("-o", "--out", type=Path, help="Zieldatei oder Zielverzeichnis")
        p.add_argument("--json", action="store_true", help="Gibt strukturiertes JSON statt HTML aus")
        p.add_argument("--css", type=Path, help="Optionales externes Stylesheet einbetten")
        p.add_argument("--favicon", type=str, help="Optionaler Favicon-Pfad")
        p.add_argument("--index", action="store_true", help="Erzeugt index.html & nacode-manifest.json bei Ordner-Builds")

    check_p = subparsers.add_parser("check", help="Prüft Syntax ohne Ausgabedatei zu schreiben")
    check_p.add_argument("source", type=Path, help="Pfad zur .nacode-Datei oder zum Quellordner")

    args = parser.parse_args()
    custom_css = None
    if getattr(args, "css", None):
        if not args.css.is_file():
            print(f"Fehler: CSS-Datei nicht gefunden -> {args.css}", file=sys.stderr)
            return 1
        custom_css = args.css.read_text(encoding="utf-8")

    if args.command == "check":
        return 0 if run_build(args.source, check_only=True) else 1

    if args.command == "watch":
        return watch_source(args.source, out=args.out, as_json=args.json, custom_css=custom_css, favicon=args.favicon, write_index=args.index)

    ok = run_build(args.source, out=args.out, as_json=args.json, custom_css=custom_css, favicon=args.favicon, write_index=args.index)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
