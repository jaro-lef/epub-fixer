import zipfile
import os
import re
import shutil
import argparse

TEMP_DIR = "temp_epub"

# python3 epub_fixer.py <name>.epub

# ----------------------------------------------------------
# REGEXY
# ----------------------------------------------------------

# puste linie / białe znaki pomiędzy </p> a <p...>
blank_line_between_p = re.compile(
    r'</p>[ \t]*\r?\n(?:[ \t]*\r?\n)+[ \t]*(<p\b[^>]*>)'
)

# scalanie łamanych akapitów (gdy drugi zaczyna się małą literą)
merge_pattern = re.compile(
    r'</p>\s*<p[^>]*>\s*([a-ząćęłńóśźż])'
)

# dialogi — em dash / en dash
dialog_pattern = re.compile(
    r'<p([^>]*)>\s*([—–])\s*'
)

# klasy calibre w HTML
remove_calibre_in_class = re.compile(
    r'\bclass="([^"]*?)\bcalibre[0-9a-zA-Z_-]*\b([^"]*?)"'
)
remove_empty_class = re.compile(r'\sclass=""')

# CSS calibre
remove_calibre_css = re.compile(
    r'\.calibre[^{]*\{[^}]*\}',
    re.DOTALL
)

# puste span bez stylu
empty_span = re.compile(
    r'<span>\s*(.*?)\s*</span>',
    re.DOTALL
)

# wielokrotne spacje
multi_space = re.compile(r'[ \t]{2,}')

# ----------------------------------------------------------
# CSS WYDAWNICZY
# ----------------------------------------------------------

CSS_RULES = """
/* --- typografia pro --- */

p {
    margin-top: 0;
    margin-bottom: 0;
    text-indent: 1.5em;
}

h1 + p,
h2 + p,
h3 + p {
    text-indent: 0;
}

p.dialog {
    text-indent: 0;
}

"""

# ----------------------------------------------------------
# HTML PRZETWARZANIE
# ----------------------------------------------------------

def remove_blank_lines_between_p(html):
    return blank_line_between_p.subn(r'</p>\n\1', html)

def merge_paragraphs(html):
    return merge_pattern.subn(r' \1', html)

def mark_dialogs(html):
    def repl(m):
        attrs = m.group(1)
        dash = m.group(2)
        if "dialog" not in attrs:
            if "class=" in attrs:
                attrs = re.sub(
                    r'class="([^"]*)"',
                    lambda c: f'class="{c.group(1)} dialog"',
                    attrs
                )
            else:
                attrs += ' class="dialog"'
        return f'<p{attrs}>{dash} '
    return dialog_pattern.subn(repl, html)

def remove_calibre_classes(html):
    total = 0
    while True:
        html, count = remove_calibre_in_class.subn(
            lambda m: f'class="{(m.group(1)+m.group(2)).strip()}"',
            html
        )
        total += count
        if count == 0:
            break
    html, empty = remove_empty_class.subn("", html)
    return html, total + empty

def remove_empty_spans(html):
    return empty_span.subn(r'\1', html)

def normalize_spaces(html):
    return multi_space.subn(" ", html)

# ----------------------------------------------------------
# CSS PRZETWARZANIE
# ----------------------------------------------------------

def clean_css2(content):
    content, removed = remove_calibre_css.subn("", content)
    return content, removed

def clean_css(content):
    removed = 0
    pattern = re.compile(r'[^{}]+{[^}]*}', re.DOTALL)
    content, removed = pattern.subn("", content)
    return content, removed

def ensure_css(root_dir):
    added = 0
    removed_rules = 0

    for root, _, files in os.walk(root_dir):
        for file in files:
            if file.endswith(".css"):
                path = os.path.join(root, file)
                with open(path, "r", encoding="utf-8") as f:
                    content = f.read()

                content, removed = clean_css(content)
                removed_rules += removed

                if "typografia pro" not in content:
                    content += "\n" + CSS_RULES

                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)

                added += 1

    return added, removed_rules

# ----------------------------------------------------------
# HTML PLIKI
# ----------------------------------------------------------

def process_html_files(root_dir):
    blank_lines_total = 0
    merged_total = 0
    dialog_total = 0
    removed_classes_total = 0
    removed_spans_total = 0
    normalized_spaces_total = 0

    for root, _, files in os.walk(root_dir):
        for file in files:
            if file.endswith((".html", ".xhtml", ".htm")):
                path = os.path.join(root, file)

                with open(path, "r", encoding="utf-8") as f:
                    content = f.read()

                content, removed_blanks = remove_blank_lines_between_p(content)
                content, merged = merge_paragraphs(content)
                content, dialogs = mark_dialogs(content)
                content, removed_classes = remove_calibre_classes(content)
                content, removed_spans = remove_empty_spans(content)
                content, normalized = normalize_spaces(content)

                blank_lines_total += removed_blanks
                merged_total += merged
                dialog_total += dialogs
                removed_classes_total += removed_classes
                removed_spans_total += removed_spans
                normalized_spaces_total += normalized

                with open(path, "w", encoding="utf-8") as f:
                    f.write(content)

    return (
        blank_lines_total,
        merged_total,
        dialog_total,
        removed_classes_total,
        removed_spans_total,
        normalized_spaces_total
    )

# ----------------------------------------------------------
# EPUB
# ----------------------------------------------------------

def backup_file(path):
    shutil.copy(path, path + ".bak")

def fix_epub(epub_path):
    # backup oryginału
    backup_file(epub_path)

    if os.path.exists(TEMP_DIR):
        shutil.rmtree(TEMP_DIR)
    os.makedirs(TEMP_DIR)

    try:
        # rozpakuj EPUB
        with zipfile.ZipFile(epub_path, 'r') as z:
            z.extractall(TEMP_DIR)

        # przetwarzanie
        stats = process_html_files(TEMP_DIR)
        css_files, removed_css = ensure_css(TEMP_DIR)

        # zapisz NADPISUJĄC oryginalny plik
        with zipfile.ZipFile(epub_path, 'w') as z:
            mimetype = os.path.join(TEMP_DIR, "mimetype")
            if os.path.exists(mimetype):
                z.write(mimetype, "mimetype", compress_type=zipfile.ZIP_STORED)

            for root, _, files in os.walk(TEMP_DIR):
                for file in files:
                    full = os.path.join(root, file)
                    arc = os.path.relpath(full, TEMP_DIR)
                    if arc == "mimetype":
                        continue
                    z.write(full, arc, compress_type=zipfile.ZIP_DEFLATED)

        print("✔ EPUB PRO GOTOWY (nadpisano oryginał)")
        print("   usunięte puste linie między </p> i <p>:", stats[0])
        print("   scalone akapity:", stats[1])
        print("   dialogi:", stats[2])
        print("   usunięte klasy calibre:", stats[3])
        print("   usunięte puste span:", stats[4])
        print("   znormalizowane spacje:", stats[5])
        print("   pliki CSS:", css_files)
        print("   usunięte reguły calibre CSS:", removed_css)
        print("   backup:", epub_path + ".bak")

    finally:
        # 🔥 zawsze usuń katalog tymczasowy
        if os.path.exists(TEMP_DIR):
            shutil.rmtree(TEMP_DIR)


# ----------------------------------------------------------
# CLI
# ----------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Profesjonalne czyszczenie EPUB"
    )
    parser.add_argument("epub", help="plik EPUB")
    args = parser.parse_args()

    if not os.path.exists(args.epub):
        print("Brak pliku:", args.epub)
        exit(1)

    fix_epub(args.epub)