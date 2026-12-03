# NACODE

NACODE ist eine zeilenbasierte Auszeichnungs- und Konfigurationssprache für strukturierte Dokumente, Checklisten und statische Webseiten. Entwickelt nach dem NAGON-Prinzip: lesbarer Klartext ohne Sonderzeichen-Ballast, deterministische Syntax und null externe Abhängigkeiten.

## Grundidee

Während Markdown viele Sonderzeichen am Zeilenanfang oder im Fließtext kombiniert und je nach Parser unterschiedlich interpretiert wird, trennt NACODE strikt zwischen **Block-Schlüsselwörtern** am Zeilenanfang und **funktionalem Inline-Markup** innerhalb einer Zeile.

Jede `.nacode`-Datei bleibt auch ohne Compiler als einfacher Text lesbar und lässt sich in einem Durchlauf nach HTML5 oder JSON übersetzen.

## Beispiel

```
meta
  Title: Server-Wartung
  Author: Marco Voigt
  Version: v1.4.0
  Lang: de
end

var host = srv-01.mv-software.de

head Wartungsprotokoll: {{host}}
lead Monatliche Systemprüfung und Backup-Kontrolle.

action #checks -> Zur Checkliste
action https://mv-software.de -> Projektseite

sub Systemprüfung -> checks
checked SSH-Verbindung zu {{host}} getestet
check Systempakete aktualisiert
check Docker-Container neu gestartet

note Alle Änderungen werden im Wartungslog festgehalten.

```

## Bestandteile im Repository

* `nacode.py` — Referenz-Compiler, Linter und CLI-Werkzeug (Python 3.10+, nur Standardbibliothek).

* `nacode-core.js` — Parser und Linter in JavaScript, 1:1 harmonisiert mit `nacode.py` (läuft im Browser und unter Node.js).

* `test_nacode.py` — Automatisierte Test-Suite mit 46 Testfällen (AST, HTML-Ausgabe, Linter und Cross-Compiler-Abgleich).

* `nacode-studio/nacode-studio.html` — Split-Screen-Editor für den Browser mit Live-Vorschau, Folien-Modus, lokalem Include-Dialog und Export (`.nacode`, `.html`, `.json`, PDF).

* `nacode-reader-pwa/` — Installierbare Offline-PWA (`manifest.webmanifest`, `sw.js`, `index.html`, `icon.svg`) zum Lesen und Abhaken von Checklisten auf dem Smartphone.

* `cms-php/NacodeCompiler.php` — PHP-Anbindung mit SHA-256-Caching für ContentMadeSimple.

* `docs/` — Sprachreferenz und Dokumentation der einzelnen Werkzeuge als `.nacode` und `.html`.

## Installation & CLI-Nutzung

Voraussetzung ist Python 3.10 oder neuer. Es müssen keine Pakete über `pip` installiert werden.

```
# Einzelne Datei nach HTML kompilieren (erzeugt dokument.html)
python3 nacode.py build dokument.nacode

# Zielpfad und eigenes Stylesheet angeben
python3 nacode.py build dokument.nacode -o public/index.html --css style.css

# Gesamtes Verzeichnis kompilieren (ignoriert _partials.nacode) und Index-Seite erzeugen
python3 nacode.py build src/ -o dist/ --index --favicon /icon.svg

# Verzeichnis überwachen und bei Änderungen automatisch neu bauen
python3 nacode.py watch src/ -o dist/ --index

# Strukturiertes JSON statt HTML ausgeben
python3 nacode.py build dokument.nacode --json -o dokument.json

# Nur Syntax- und Linter-Prüfung ausführen
python3 nacode.py check src/

```

## Sprachübersicht

### Block-Schlüsselwörter

| Keyword | Beschreibung | 
| ----- | ----- | 
| `meta ... end` | Dokument-Metadaten (`Title`, `Author`, `Version`, `Lang`, `Description`). Stehen zugleich als `{{schluessel}}` bereit. | 
| `var key = Wert` | Definiert eine Variable für die Platzhalter-Ersetzung via `{{key}}`. | 
| `nav /pfad -> Name` | Navigationseintrag im Kopfbereich (`<nav>`). | 
| `include _datei.nacode` | Bindet eine weitere `.nacode`-Datei rekursiv ein. | 
| `head Titel [-> id]` | Hauptüberschrift (`<h1>`) mit automatischer oder eigener Anker-ID. | 
| `sub Titel [-> id]` | Kapitelüberschrift (`<h2>`) mit automatischer oder eigener Anker-ID. | 
| `lead Text` | Hervorgehobener Einleitungstext. | 
| `action /url -> Text` | Gerahmter Handlungs-Link; aufeinanderfolgende Zeilen werden gruppiert. | 
| `item Text` | Ungeordneter Listenpunkt (`<ul>`). | 
| `step Text` | Nummerierter Schritt (`<ol>`). | 
| `check` / `checked` | Interaktive Checklisten-Einträge (offen bzw. erledigt). | 
| `note` / `warn Text` | Hinweis- oder Warnbox. | 
| `table ... end` | Tabelle mit `|` als Spaltentrenner (erste Zeile ist Tabellenkopf). | 
| `code [lang] ... end` | Vorformatierter Quellcode-Block ohne Inline-Ersetzung. | 
| `img /pfad [Text]` | Bild mit Alternativtext und optionaler Bildunterschrift. | 
| `line` / `slide` | Horizontale Trennlinie bzw. expliziter Folientrenner. | 
| `rem Kommentar` | Kommentarzeile (wird beim Kompilieren ignoriert). | 

### Inline-Befehle & Escapes

* `b(Text)` — Fett (`<strong>`)

* `i(Text)` — Kursiv (`<em>`)

* `code(Text)` — Inline-Code (`<code>`)

* `link(url, Text)` — Hyperlink (`<a href="...">`)

* `c(#2A7B76, Text)` — Textfarbe (`<span style="color: ...">`)

Alle Inline-Befehle lassen sich verschachteln. Bei Bedarf stehen `\(`, `\)`, `\,`, `\|` und `\\` zum Maskieren einzelner Zeichen bereit.

## Tests ausführen

```
python3 test_nacode.py

```

Ist Node.js auf dem System vorhanden, prüft die Test-Suite automatisch alle 46 Fälle auf identische Ausgabe zwischen `nacode.py` und `nacode-core.js`.

## Autor & Lizenz

Entwickelt von Marco Voigt ([MV-Software](https://mv-software.de) / NAGON).