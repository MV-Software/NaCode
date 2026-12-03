/* NACODE Core v1.4.0 — NAGON / MV-Software */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) {
    module.exports = factory();
  } else {
    root.NacodeCore = factory();
  }
}(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const INLINE_COMMANDS = ['b', 'i', 'code', 'link', 'c'];
  const VAR_PATTERN = /\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}/g;

  function escapeHtml(str, quote = false) {
    let out = String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;');
    if (quote) out = out.replace(/"/g, '&quot;');
    return out;
  }

  function unescapeText(text) {
    return String(text)
      .replace(/\\\(/g, '(')
      .replace(/\\\)/g, ')')
      .replace(/\\,/g, ',')
      .replace(/\\\|/g, '|')
      .replace(/\\\\/g, '\\');
  }

  function interpolateVars(text, variables) {
    if (!variables || String(text).indexOf('{{') === -1) return String(text);
    return String(text).replace(VAR_PATTERN, function (match, key) {
      const lower = key.toLowerCase();
      return Object.prototype.hasOwnProperty.call(variables, lower) ? variables[lower] : match;
    });
  }

  function splitFirstArg(argString) {
    let depth = 0;
    let i = 0;
    while (i < argString.length) {
      const ch = argString[i];
      if (ch === '\\' && i + 1 < argString.length) { i += 2; continue; }
      if (ch === '(') depth += 1;
      else if (ch === ')') depth = Math.max(0, depth - 1);
      else if (ch === ',' && depth === 0) {
        return [argString.slice(0, i).trim(), argString.slice(i + 1).trim()];
      }
      i += 1;
    }
    return ['', argString.trim()];
  }

  function sanitizeColor(colorVal) {
    return /^(#[0-9a-fA-F]{3,8}|[a-zA-Z]{2,20})$/.test(colorVal) ? colorVal : 'inherit';
  }

  function sanitizeUrl(urlValue, image = false) {
    const value = unescapeText(urlValue).trim();
    if (!value || /[\x00-\x1F]/.test(value)) return '#';
    const match = value.match(/^([a-zA-Z][a-zA-Z0-9+.-]*):/);
    if (match) {
      const scheme = match[1].toLowerCase();
      const allowed = image ? ['http', 'https'] : ['http', 'https', 'mailto', 'tel'];
      if (!allowed.includes(scheme)) return '#';
    }
    return value;
  }

  function splitTableRow(rowText) {
    const cells = [];
    let current = '';
    let i = 0;
    while (i < rowText.length) {
      if (rowText[i] === '\\' && i + 1 < rowText.length) {
        current += rowText.slice(i, i + 2);
        i += 2;
        continue;
      }
      if (rowText[i] === '|') {
        cells.push(current.trim());
        current = '';
        i += 1;
        continue;
      }
      current += rowText[i];
      i += 1;
    }
    cells.push(current.trim());
    return cells;
  }

  function slugify(text) {
    let plain = String(text)
      .replace(/<[^>]+>/g, '')
      .replace(/&amp;/g, '&')
      .replace(/&lt;/g, '<')
      .replace(/&gt;/g, '>')
      .replace(/&quot;/g, '"')
      .replace(/&#39;/g, "'");
    const map = { 'ä': 'ae', 'ö': 'oe', 'ü': 'ue', 'ß': 'ss', 'Ä': 'ae', 'Ö': 'oe', 'Ü': 'ue' };
    for (const [src, dst] of Object.entries(map)) {
      plain = plain.split(src).join(dst);
    }
    const slug = plain
      .normalize('NFKD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .replace(/[^a-zA-Z0-9_-]+/g, '-')
      .replace(/^-+|-+$/g, '');
    return slug || 'abschnitt';
  }

  function splitHeadingAndId(rest) {
    let depth = 0;
    let i = 0;
    while (i < rest.length) {
      const ch = rest[i];
      if (ch === '\\' && i + 1 < rest.length) { i += 2; continue; }
      if (ch === '(') depth += 1;
      else if (ch === ')') depth = Math.max(0, depth - 1);
      else if (depth === 0 && rest.startsWith('->', i)) {
        const titlePart = rest.slice(0, i).trim();
        const idPart = rest.slice(i + 2).trim();
        if (idPart) return [titlePart, idPart];
      }
      i += 1;
    }
    return [rest, null];
  }

  function parseInlineElements(text, ctx = null, filePath = '<string>', lineNum = 0) {
    const input = interpolateVars(text, ctx ? ctx.variables : null);
    const result = [];
    let i = 0;

    while (i < input.length) {
      if (input[i] === '\\' && i + 1 < input.length) {
        result.push(escapeHtml(input[i + 1]));
        i += 2;
        continue;
      }

      let matchedCmd = null;
      for (const cmd of INLINE_COMMANDS) {
        if (input.startsWith(cmd + '(', i) && (i === 0 || !/^[a-zA-Z0-9]$/.test(input[i - 1]))) {
          matchedCmd = cmd;
          break;
        }
      }

      if (matchedCmd) {
        const startInner = i + matchedCmd.length + 1;
        let depth = 1;
        let j = startInner;
        while (j < input.length && depth > 0) {
          if (input[j] === '\\' && j + 1 < input.length) { j += 2; continue; }
          if (input[j] === '(') depth += 1;
          else if (input[j] === ')') depth -= 1;
          j += 1;
        }

        if (depth !== 0) {
          if (ctx) {
            ctx.errors.push({
              file_path: filePath,
              line_num: lineNum,
              message: `Ungeschlossener Inline-Befehl '${matchedCmd}('`,
              line_text: input.trim()
            });
          }
          result.push(escapeHtml(input.slice(i)));
          break;
        }

        const innerRaw = input.slice(startInner, j - 1);
        if (matchedCmd === 'b') {
          result.push(`<strong>${parseInlineElements(innerRaw, ctx, filePath, lineNum)}</strong>`);
        } else if (matchedCmd === 'i') {
          result.push(`<em>${parseInlineElements(innerRaw, ctx, filePath, lineNum)}</em>`);
        } else if (matchedCmd === 'code') {
          result.push(`<code>${escapeHtml(unescapeText(innerRaw))}</code>`);
        } else if (matchedCmd === 'link') {
          const [url, label] = splitFirstArg(innerRaw);
          if (!url && !label && ctx) {
            ctx.errors.push({ file_path: filePath, line_num: lineNum, message: 'Leerer link()-Befehl', line_text: input.trim() });
          }
          const safeUrl = escapeHtml(sanitizeUrl(url || label, false), true);
          const renderedLabel = (url && label) ? parseInlineElements(label, ctx, filePath, lineNum) : safeUrl;
          result.push(`<a href="${safeUrl}">${renderedLabel}</a>`);
        } else if (matchedCmd === 'c') {
          const [color, content] = splitFirstArg(innerRaw);
          if (!color && ctx) {
            ctx.errors.push({ file_path: filePath, line_num: lineNum, message: 'Fehlende Farbangabe in c(farbe, text)', line_text: input.trim() });
          }
          const safeColor = sanitizeColor(unescapeText(color));
          result.push(`<span style="color: ${safeColor}">${parseInlineElements(content, ctx, filePath, lineNum)}</span>`);
        }
        i = j;
        continue;
      }

      result.push(escapeHtml(input[i]));
      i += 1;
    }

    return result.join('');
  }

  function parseNacode(sourceText, options = {}) {
    const filePath = options.filePath || '<string>';
    const resolveInclude = typeof options.resolveInclude === 'function' ? options.resolveInclude : null;
    const includeStack = options.includeStack || [filePath];
    const ctx = options.ctx || { errors: [], usedIds: new Set(), variables: {} };

    const registerUniqueId = (rawId) => {
      const base = slugify(rawId);
      let candidate = base;
      let counter = 2;
      while (ctx.usedIds.has(candidate)) {
        candidate = `${base}-${counter}`;
        counter += 1;
      }
      ctx.usedIds.add(candidate);
      return candidate;
    };

    const document = {
      metadata: { title: 'NAGON Dokument', author: 'NAGON', lang: 'de' },
      variables: {},
      navigation: [],
      content: []
    };

    const lines = String(sourceText).split(/\r?\n/);
    let state = 'NORMAL';
    let blockStartLine = 0;
    let codeLang = '';
    let codeLines = [];
    let tableRows = [];

    let currentParagraph = [];
    let currentUl = [];
    let currentOl = [];
    let currentChecklist = [];
    let currentActions = [];

    const flushParagraph = () => {
      if (currentParagraph.length) {
        const firstLine = currentParagraph[0][0];
        const joined = currentParagraph.map((item) => item[1]).join(' ');
        document.content.push({ type: 'paragraph', text: parseInlineElements(joined, ctx, filePath, firstLine) });
        currentParagraph = [];
      }
    };

    const flushUl = () => {
      if (currentUl.length) {
        document.content.push({ type: 'list', ordered: false, items: currentUl.slice() });
        currentUl = [];
      }
    };

    const flushOl = () => {
      if (currentOl.length) {
        document.content.push({ type: 'list', ordered: true, items: currentOl.slice() });
        currentOl = [];
      }
    };

    const flushChecklist = () => {
      if (currentChecklist.length) {
        document.content.push({ type: 'checklist', items: currentChecklist.slice() });
        currentChecklist = [];
      }
    };

    const flushActions = () => {
      if (currentActions.length) {
        document.content.push({ type: 'action_group', items: currentActions.slice() });
        currentActions = [];
      }
    };

    const flushAll = () => {
      flushParagraph();
      flushUl();
      flushOl();
      flushChecklist();
      flushActions();
    };

    for (let idx = 0; idx < lines.length; idx += 1) {
      const lineNum = idx + 1;
      const rawLine = lines[idx];
      const stripped = rawLine.trim();

      if (state === 'CODE') {
        if (rawLine.replace(/\r?\n$/, '') === 'end') {
          document.content.push({ type: 'code_block', language: codeLang, code: codeLines.join('\n') });
          codeLines = [];
          codeLang = '';
          state = 'NORMAL';
        } else {
          codeLines.push(rawLine.replace(/\r?\n$/, ''));
        }
        continue;
      }

      if (state === 'TABLE') {
        if (stripped === 'end') {
          if (tableRows.length) {
            document.content.push({ type: 'table', headers: tableRows[0], rows: tableRows.slice(1) });
          }
          tableRows = [];
          state = 'NORMAL';
        } else if (stripped && stripped !== 'rem' && !stripped.startsWith('rem ')) {
          tableRows.push(splitTableRow(stripped).map((cell) => parseInlineElements(cell, ctx, filePath, lineNum)));
        }
        continue;
      }

      if (state === 'META') {
        if (stripped === 'end') {
          state = 'NORMAL';
        } else if (stripped && stripped !== 'rem' && !stripped.startsWith('rem ')) {
          const colon = stripped.indexOf(':');
          if (colon !== -1) {
            const k = stripped.slice(0, colon).trim().toLowerCase();
            const v = stripped.slice(colon + 1).trim();
            document.metadata[k] = v;
            ctx.variables[k] = v;
            document.variables[k] = v;
          } else {
            ctx.errors.push({ file_path: filePath, line_num: lineNum, message: "Ungültige Meta-Zeile (erwartet 'Schlüssel: Wert')", line_text: stripped });
          }
        }
        continue;
      }

      if (!stripped) { flushAll(); continue; }
      if (stripped === 'rem' || stripped.startsWith('rem ')) continue;

      const spaceIdx = stripped.indexOf(' ');
      const keyword = spaceIdx !== -1 ? stripped.slice(0, spaceIdx) : stripped;
      const rest = spaceIdx !== -1 ? stripped.slice(spaceIdx + 1).trim() : '';

      if (keyword === 'meta' && !rest) { flushAll(); state = 'META'; blockStartLine = lineNum; continue; }

      if (keyword === 'var') {
        flushAll();
        const eqIdx = rest.indexOf('=');
        if (eqIdx !== -1) {
          const varName = rest.slice(0, eqIdx).trim().toLowerCase();
          const varVal = interpolateVars(rest.slice(eqIdx + 1).trim(), ctx.variables);
          if (/^[a-zA-Z0-9_.-]+$/.test(varName)) {
            ctx.variables[varName] = varVal;
            document.variables[varName] = varVal;
          } else {
            ctx.errors.push({ file_path: filePath, line_num: lineNum, message: `Ungültiger Variablenname '${varName}'`, line_text: stripped });
          }
        } else {
          ctx.errors.push({ file_path: filePath, line_num: lineNum, message: "Ungültige var-Syntax (erwartet 'var schluessel = Wert')", line_text: stripped });
        }
        continue;
      }

      if (keyword === 'code' && !stripped.startsWith('code(')) { flushAll(); state = 'CODE'; blockStartLine = lineNum; codeLang = rest; codeLines = []; continue; }
      if (keyword === 'table' && !rest) { flushAll(); state = 'TABLE'; blockStartLine = lineNum; tableRows = []; continue; }

      if (keyword === 'include') {
        flushAll();
        if (!rest) { ctx.errors.push({ file_path: filePath, line_num: lineNum, message: "Fehlender Dateipfad bei 'include'", line_text: stripped }); continue; }
        if (rest.split('/').includes('..')) { ctx.errors.push({ file_path: filePath, line_num: lineNum, message: 'Include-Pfad darf das Basisverzeichnis nicht verlassen', line_text: stripped }); continue; }
        if (includeStack.includes(rest)) { ctx.errors.push({ file_path: filePath, line_num: lineNum, message: `Zirkuläres Include erkannt: ${rest}`, line_text: stripped }); continue; }
        if (!resolveInclude) { ctx.errors.push({ file_path: filePath, line_num: lineNum, message: `Include-Datei nicht verfügbar: ${rest}`, line_text: stripped }); continue; }
        const incSource = resolveInclude(rest);
        if (incSource === null || incSource === undefined) { ctx.errors.push({ file_path: filePath, line_num: lineNum, message: `Include-Datei nicht gefunden: ${rest}`, line_text: stripped }); continue; }

        const incRes = parseNacode(incSource, { filePath: rest, resolveInclude, includeStack: includeStack.concat([rest]), ctx });
        for (const [mk, mv] of Object.entries(incRes.document.metadata)) {
          if (!Object.prototype.hasOwnProperty.call(document.metadata, mk) || document.metadata[mk] === 'NAGON Dokument' || document.metadata[mk] === 'NAGON') {
            document.metadata[mk] = mv;
          }
        }
        Object.assign(document.variables, incRes.document.variables);
        document.navigation.push(...incRes.document.navigation);
        document.content.push(...incRes.document.content);
        continue;
      }

      if (keyword === 'nav') {
        flushAll();
        const arrowIdx = rest.indexOf('->');
        if (arrowIdx !== -1) {
          document.navigation.push({
            url: escapeHtml(sanitizeUrl(interpolateVars(rest.slice(0, arrowIdx).trim(), ctx.variables), false), true),
            label: parseInlineElements(rest.slice(arrowIdx + 2).trim(), ctx, filePath, lineNum)
          });
        } else {
          ctx.errors.push({ file_path: filePath, line_num: lineNum, message: "Ungültige nav-Syntax (erwartet 'nav /url -> Name')", line_text: stripped });
        }
        continue;
      }

      if (keyword === 'action') {
        flushParagraph(); flushUl(); flushOl(); flushChecklist();
        const arrowIdx = rest.indexOf('->');
        if (arrowIdx !== -1) {
          currentActions.push({
            url: escapeHtml(sanitizeUrl(interpolateVars(rest.slice(0, arrowIdx).trim(), ctx.variables), false), true),
            label: parseInlineElements(rest.slice(arrowIdx + 2).trim(), ctx, filePath, lineNum)
          });
        } else {
          ctx.errors.push({ file_path: filePath, line_num: lineNum, message: "Ungültige action-Syntax (erwartet 'action /url -> Beschriftung')", line_text: stripped });
        }
        continue;
      }

      if (keyword === 'img') {
        flushAll();
        if (!rest) { ctx.errors.push({ file_path: filePath, line_num: lineNum, message: "Fehlende Bild-URL bei 'img'", line_text: stripped }); continue; }
        const imgSpace = rest.indexOf(' ');
        const rawUrl = imgSpace !== -1 ? rest.slice(0, imgSpace) : rest;
        const caption = imgSpace !== -1 ? rest.slice(imgSpace + 1).trim() : '';
        document.content.push({
          type: 'image',
          url: escapeHtml(sanitizeUrl(interpolateVars(rawUrl, ctx.variables), true), true),
          alt: escapeHtml(unescapeText(interpolateVars(caption, ctx.variables)), true),
          caption: parseInlineElements(caption, ctx, filePath, lineNum)
        });
        continue;
      }

      if (keyword === 'line' && !rest) { flushAll(); document.content.push({ type: 'divider' }); continue; }
      if (keyword === 'slide' && !rest) { flushAll(); document.content.push({ type: 'slide_break' }); continue; }

      if (keyword === 'item') {
        flushParagraph(); flushOl(); flushChecklist(); flushActions();
        currentUl.push(parseInlineElements(rest, ctx, filePath, lineNum));
        continue;
      }

      if (keyword === 'step') {
        flushParagraph(); flushUl(); flushChecklist(); flushActions();
        currentOl.push(parseInlineElements(rest, ctx, filePath, lineNum));
        continue;
      }

      if (keyword === 'check' || keyword === 'checked') {
        flushParagraph(); flushUl(); flushOl(); flushActions();
        currentChecklist.push({ checked: keyword === 'checked', text: parseInlineElements(rest, ctx, filePath, lineNum) });
        continue;
      }

      if (keyword === 'head' || keyword === 'sub') {
        flushAll();
        const [headingRaw, explicitId] = splitHeadingAndId(rest);
        const parsedHeading = parseInlineElements(headingRaw, ctx, filePath, lineNum);
        document.content.push({ type: keyword, id: registerUniqueId(explicitId || parsedHeading), text: parsedHeading });
        continue;
      }

      if (keyword === 'lead' || keyword === 'note' || keyword === 'warn') {
        flushAll();
        document.content.push({ type: keyword, text: parseInlineElements(rest, ctx, filePath, lineNum) });
        continue;
      }

      flushUl(); flushOl(); flushChecklist(); flushActions();
      currentParagraph.push([lineNum, stripped]);
    }

    if (state !== 'NORMAL') {
      ctx.errors.push({ file_path: filePath, line_num: blockStartLine, message: `Nicht geschlossener '${state.toLowerCase()}'-Block (fehlendes 'end')`, line_text: '' });
    }

    flushAll();
    return { document, errors: ctx.errors };
  }

  return { parseNacode, parseInlineElements, slugify, escapeHtml };
}));
