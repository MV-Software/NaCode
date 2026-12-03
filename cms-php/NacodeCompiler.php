<?php
namespace App;

/**
 * Bindet den NACODE-Compiler (v1.4.0) an ContentMadeSimple an und cached das Ergebnis per SHA-256.
 */
class NacodeCompiler
{
    private static function compilerPath(): string
    {
        return ROOT_DIR . '/nacode/nacode.py';
    }

    public static function isAvailable(): bool
    {
        if (!function_exists('proc_open')
            || !is_file(self::compilerPath())
            || !is_dir(DATA_DIR . '/pages')
            || !is_writable(DATA_DIR . '/pages')) {
            return false;
        }

        $python = getenv('NACODE_PYTHON') ?: 'python3';
        $descriptors = [0 => ['pipe', 'r'], 1 => ['pipe', 'w'], 2 => ['pipe', 'w']];
        $process = @proc_open([$python, '--version'], $descriptors, $pipes, ROOT_DIR);
        if (!is_resource($process)) return false;
        fclose($pipes[0]);
        stream_get_contents($pipes[1]);
        fclose($pipes[1]);
        stream_get_contents($pipes[2]);
        fclose($pipes[2]);
        return proc_close($process) === 0;
    }

    private static function cacheKey(string $source): string
    {
        $pagesDir = DATA_DIR . '/pages';
        $dependencies = [];
        $iterator = new \RecursiveIteratorIterator(
            new \RecursiveDirectoryIterator($pagesDir, \FilesystemIterator::SKIP_DOTS)
        );
        foreach ($iterator as $file) {
            if (!$file->isFile()) continue;
            $name = $file->getFilename();
            if (str_starts_with($name, '.nacode-source-') || str_starts_with($name, '.nacode-json-')) continue;
            $relative = substr($file->getPathname(), strlen($pagesDir) + 1);
            $dependencies[$relative] = hash_file('sha256', $file->getPathname()) ?: '';
        }
        ksort($dependencies);
        $compilerHash = hash_file('sha256', self::compilerPath()) ?: '';
        return hash('sha256', $source . "\0" . $compilerHash . "\0" . json_encode($dependencies));
    }

    public static function compileContent(string $source, string $slug = 'page'): array
    {
        if (!self::isAvailable()) {
            return ['ok' => false, 'html' => '', 'error' => 'Python 3 / proc_open / NACODE compiler nicht verfügbar.', 'metadata' => []];
        }

        $cacheDir = DATA_DIR . '/cache/nacode';
        if (!is_dir($cacheDir)) @mkdir($cacheDir, 0755, true);
        $cachePath = $cacheDir . '/' . self::cacheKey($source) . '.json';
        if (is_file($cachePath)) {
            $cached = json_decode((string)file_get_contents($cachePath), true);
            if (is_array($cached) && !empty($cached['ok']) && isset($cached['html'])) {
                return $cached;
            }
        }

        $pagesDir = DATA_DIR . '/pages';
        $sourcePath = tempnam($pagesDir, '.nacode-source-');
        $jsonPath = tempnam($pagesDir, '.nacode-json-');

        if ($sourcePath === false || $jsonPath === false) {
            if ($sourcePath && is_file($sourcePath)) @unlink($sourcePath);
            if ($jsonPath && is_file($jsonPath)) @unlink($jsonPath);
            return ['ok' => false, 'html' => '', 'error' => 'Temporäre Dateien konnten nicht erstellt werden.', 'metadata' => []];
        }

        $result = ['ok' => false, 'html' => '', 'error' => 'NACODE-Kompilierung fehlgeschlagen.', 'metadata' => []];
        try {
            if (file_put_contents($sourcePath, $source) === false) {
                return ['ok' => false, 'html' => '', 'error' => 'Quelltext konnte nicht geschrieben werden.', 'metadata' => []];
            }

            $python = getenv('NACODE_PYTHON') ?: 'python3';
            $command = [$python, self::compilerPath(), 'build', $sourcePath, '--json', '-o', $jsonPath];
            $descriptors = [0 => ['pipe', 'r'], 1 => ['pipe', 'w'], 2 => ['pipe', 'w']];
            $process = @proc_open($command, $descriptors, $pipes, ROOT_DIR);
            if (!is_resource($process)) {
                return ['ok' => false, 'html' => '', 'error' => 'Compiler-Prozess konnte nicht gestartet werden.', 'metadata' => []];
            }

            fclose($pipes[0]);
            $stdout = stream_get_contents($pipes[1]);
            fclose($pipes[1]);
            $stderr = stream_get_contents($pipes[2]);
            fclose($pipes[2]);
            $exitCode = proc_close($process);

            if ($exitCode !== 0 || !is_file($jsonPath)) {
                $message = trim((string)$stderr . "\n" . (string)$stdout);
                $message = preg_replace('/\s+/', ' ', $message);
                if (is_string($message) && $message !== '') {
                    $lintPosition = strpos($message, 'Linter-Fehler');
                    $message = $lintPosition !== false ? substr($message, $lintPosition) : substr($message, -1800);
                }
                return ['ok' => false, 'html' => '', 'error' => is_string($message) && $message !== '' ? $message : 'NACODE-Kompilierung fehlgeschlagen.', 'metadata' => []];
            }

            $document = json_decode((string)file_get_contents($jsonPath), true);
            if (!is_array($document) || !isset($document['content']) || !is_array($document['content'])) {
                return ['ok' => false, 'html' => '', 'error' => 'Ungültige JSON-Ausgabe des Compilers.', 'metadata' => []];
            }

            $result = [
                'ok' => true,
                'html' => self::renderDocument($document),
                'error' => '',
                'metadata' => is_array($document['metadata'] ?? null) ? $document['metadata'] : []
            ];
        } finally {
            if (is_file($sourcePath)) @unlink($sourcePath);
            if (is_file($jsonPath)) @unlink($jsonPath);
        }

        if (!empty($result['ok']) && is_dir($cacheDir) && is_writable($cacheDir)) {
            @file_put_contents($cachePath, json_encode($result, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES), LOCK_EX);
        }

        return $result;
    }

    public static function render(string $source, string $slug = 'page'): string
    {
        $compiled = self::compileContent($source, $slug);
        if (!$compiled['ok']) {
            return '<div class="nacode-render-error">Diese NACODE-Seite konnte nicht gerendert werden. Bitte Quelltext prüfen.</div>';
        }
        return $compiled['html'];
    }

    private static function safeUrl(string $url, bool $image = false): string
    {
        $url = html_entity_decode(trim($url), ENT_QUOTES | ENT_HTML5, 'UTF-8');
        if ($url === '' || preg_match('/[\x00-\x1F\x7F]/', $url)) return '#';
        $scheme = parse_url($url, PHP_URL_SCHEME);
        if ($scheme !== null) {
            $allowed = $image ? ['http', 'https'] : ['http', 'https', 'mailto', 'tel'];
            if (!in_array(strtolower($scheme), $allowed, true)) return '#';
        }
        return $url;
    }

    private static function esc(string $value): string
    {
        return htmlspecialchars($value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
    }

    private static function renderDocument(array $document): string
    {
        $html = '';

        if (!empty($document['navigation']) && is_array($document['navigation'])) {
            $html .= '<nav class="nacode-nav"><ul>';
            foreach ($document['navigation'] as $item) {
                $url = self::esc(self::safeUrl((string)($item['url'] ?? '')));
                $html .= '<li><a href="' . $url . '">' . (string)($item['label'] ?? '') . '</a></li>';
            }
            $html .= '</ul></nav>';
        }

        foreach ($document['content'] as $element) {
            if (!is_array($element)) continue;
            $type = $element['type'] ?? '';
            $text = (string)($element['text'] ?? '');
            $rawId = trim((string)($element['id'] ?? ''));
            $idAttr = $rawId !== '' ? ' id="' . self::esc($rawId) . '"' : '';

            switch ($type) {
                case 'paragraph':
                    $html .= '<p>' . $text . '</p>';
                    break;
                case 'lead':
                    $html .= '<p class="lead">' . $text . '</p>';
                    break;
                case 'head':
                    $html .= '<h2' . $idAttr . '>' . $text . '</h2>';
                    break;
                case 'sub':
                    $html .= '<h3' . $idAttr . '>' . $text . '</h3>';
                    break;
                case 'action_group':
                    $items = $element['items'] ?? [];
                    if (is_array($items) && !empty($items)) {
                        $html .= '<div class="nacode-actions">';
                        foreach ($items as $act) {
                            $url = self::esc(self::safeUrl((string)($act['url'] ?? '')));
                            $html .= '<a class="nacode-action" href="' . $url . '">' . (string)($act['label'] ?? '') . '</a>';
                        }
                        $html .= '</div>';
                    }
                    break;
                case 'note':
                case 'warn':
                    $html .= '<div class="' . $type . '">' . $text . '</div>';
                    break;
                case 'divider':
                case 'slide_break':
                    $html .= '<hr>';
                    break;
                case 'list':
                    $tag = !empty($element['ordered']) ? 'ol' : 'ul';
                    $html .= '<' . $tag . '>';
                    foreach (($element['items'] ?? []) as $item) $html .= '<li>' . (string)$item . '</li>';
                    $html .= '</' . $tag . '>';
                    break;
                case 'checklist':
                    $html .= '<ul class="nacode-checklist">';
                    foreach (($element['items'] ?? []) as $chk) {
                        if (!is_array($chk)) continue;
                        $isDone = !empty($chk['checked']);
                        $checkedAttr = $isDone ? ' checked' : '';
                        $doneCls = $isDone ? ' class="is-done"' : '';
                        $html .= '<li' . $doneCls . '><label><input type="checkbox"' . $checkedAttr . ' onchange="this.closest(\'li\').classList.toggle(\'is-done\', this.checked)"><span>' . (string)($chk['text'] ?? '') . '</span></label></li>';
                    }
                    $html .= '</ul>';
                    break;
                case 'code_block':
                    $language = trim((string)($element['language'] ?? ''));
                    $langAttr = $language !== '' ? ' data-lang="' . self::esc($language) . '"' : '';
                    $html .= '<pre' . $langAttr . '><code>' . self::esc((string)($element['code'] ?? '')) . '</code></pre>';
                    break;
                case 'table':
                    $html .= '<div class="table-wrap"><table><thead><tr>';
                    foreach (($element['headers'] ?? []) as $header) $html .= '<th>' . (string)$header . '</th>';
                    $html .= '</tr></thead>';
                    if (!empty($element['rows'])) {
                        $html .= '<tbody>';
                        foreach ($element['rows'] as $row) {
                            $html .= '<tr>';
                            foreach ($row as $cell) $html .= '<td>' . (string)$cell . '</td>';
                            $html .= '</tr>';
                        }
                        $html .= '</tbody>';
                    }
                    $html .= '</table></div>';
                    break;
                case 'image':
                    $url = self::esc(self::safeUrl((string)($element['url'] ?? ''), true));
                    $alt = self::esc(html_entity_decode((string)($element['alt'] ?? ''), ENT_QUOTES | ENT_HTML5, 'UTF-8'));
                    $caption = (string)($element['caption'] ?? '');
                    $html .= '<figure><img src="' . $url . '" alt="' . $alt . '">';
                    if ($caption !== '') $html .= '<figcaption>' . $caption . '</figcaption>';
                    $html .= '</figure>';
                    break;
            }
        }

        return $html;
    }
}
