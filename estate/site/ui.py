"""Copy and version the small public UI without importing collection or ML code."""
import hashlib
import shutil
import zipfile
from pathlib import Path

UI_FILES = ['index.html', 'model.html', 'quantile-validation.html', 'potential-validation.html', 'potential.html', 'research.html', 'research.css',
            'static-location.html', 'static-location.css', 'walk-review.js', 'walk-review.json',
            'research.js', 'release-status.js', 'product.css', 'product.js',
            'styles.css', 'filter-select.js', 'app.js', 'potential.js', 'data-store.js', 'result-pages.js',
            'xlsx-export.js', 'estate-export.js', 'ask-comparison.js', 'listing-route.js', 'navigation.css', 'snapshot-audit.js', 'downloads/estate-excel-helper.zip',
            'model.js', '404.html', 'vendor/leaflet.css', 'vendor/leaflet.js', 'vendor/LICENSE.txt',
            'evidence/index.html', 'evidence/app.mjs', 'evidence/static-api.mjs',
            'evidence/flow.mjs', 'evidence/style.css',
            'trades/index.html', 'trades/app.js', 'trades/trades.css', 'candidate-links.js',
            'data/november-evaluation.json']


HELPER_FILES = ('FillEstate.bas', 'fill.cmd', 'fill_workbook.py', 'naver_routes.py',
                'requirements.txt', '사용법.md')


def compatible_helper(body):
    """The distributed legacy helper may edit the first two sheets only.

    Keep the standalone two-sheet utility untouched. Only change the explicit
    sheet allowlist and unpacking in the packaged helper. This also keeps
    private worktree customisations out of a clean release.
    """
    text = body.decode('utf-8')
    old = "if wb.sheetnames != ['임장 비교', '기준 및 출처']:"
    extra = "if wb.sheetnames not in (['임장 비교', '기준 및 출처'], ['임장 비교', '기준 및 출처', '전용별 호가']):"
    if text.count(old) != 1 or 'ws, notes = wb.worksheets' not in text:
        raise ValueError("Review the Excel helper sheet contract before distribution")
    return (text.replace(old,extra).replace('ws, notes = wb.worksheets','ws, notes = wb.worksheets[:2]')
            .replace('ws,notes=wb.worksheets','ws,notes=wb.worksheets[:2]')).encode('utf-8')


def copy_ui(output, source=Path('web')):
    output, source = Path(output), Path(source)
    for name in UI_FILES:
        (output / name).parent.mkdir(parents=True, exist_ok=True)
        if name == 'downloads/estate-excel-helper.zip':
            with zipfile.ZipFile(output/name, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
                for filename in HELPER_FILES:
                    path = Path('excel_helper') / filename
                    info = zipfile.ZipInfo(path.name, date_time=(2026, 10, 8, 0, 0, 0))
                    info.create_system = 3  # Stable ZIP header on Linux and Windows.
                    info.compress_type = zipfile.ZIP_DEFLATED
                    body = path.read_bytes()
                    if path.name == "fill_workbook.py":
                        body = compatible_helper(body)
                    if path.suffix == '.txt':
                        body = body.replace(b'\r\n', b'\n')
                    if path.suffix in {'.cmd', '.bas'}:
                        body = body.replace(b'\r\n', b'\n').replace(b'\n', b'\r\n')
                    archive.writestr(info, body)
        elif name.endswith('.mjs'):
            # Hash module imports consistently on Windows and the Linux Pages runner.
            (output/name).write_bytes((source/name).read_bytes().replace(b'\r\n', b'\n'))
        else:
            shutil.copy2(source / name, output / name)
    for page in ['index.html', 'model.html', 'potential.html', 'research.html', 'static-location.html',
                 'quantile-validation.html', 'potential-validation.html']:
        html = (output / page).read_text(encoding='utf-8')
        for name in UI_FILES:
            if name.endswith(('.css', '.js')):
                version = hashlib.sha256((output / name).read_bytes()).hexdigest()[:16]
                html = html.replace('"' + name + '"', '"' + name + '?v=' + version + '"')
        (output / page).write_text(html, encoding='utf-8', newline='\n')
    # Version the nested module graph as well as its entry point on GitHub Pages.
    evidence = output / 'evidence'
    module = (evidence / 'app.mjs').read_text(encoding='utf-8')
    for name in ('flow.mjs', 'static-api.mjs'):
        version = hashlib.sha256((evidence / name).read_bytes()).hexdigest()[:16]
        module = module.replace("'./" + name + "'", "'./" + name + '?v=' + version + "'")
    (evidence / 'app.mjs').write_text(module, encoding='utf-8', newline='\n')
    html = (evidence / 'index.html').read_text(encoding='utf-8')
    for name in ('app.mjs', 'style.css'):
        version = hashlib.sha256((evidence / name).read_bytes()).hexdigest()[:16]
        html = html.replace('"./' + name + '"', '"./' + name + '?v=' + version + '"')
    (evidence / 'index.html').write_text(html, encoding='utf-8', newline='\n')
    trades = output / 'trades'
    html = (trades / 'index.html').read_text(encoding='utf-8')
    for name in ('app.js', 'trades.css'):
        version = hashlib.sha256((trades / name).read_bytes()).hexdigest()[:16]
        html = html.replace('"./' + name + '"', '"./' + name + '?v=' + version + '"')
    (trades / 'index.html').write_text(html, encoding='utf-8', newline='\n')
    links_version = hashlib.sha256((output / 'candidate-links.js').read_bytes()).hexdigest()[:16]
    for page in (evidence / 'index.html', trades / 'index.html'):
        html = page.read_text(encoding='utf-8').replace('"../candidate-links.js"', f'"../candidate-links.js?v={links_version}"')
        page.write_text(html, encoding='utf-8', newline='\n')
    nav_version = hashlib.sha256((output/'navigation.css').read_bytes()).hexdigest()[:16]
    for page in (evidence / 'index.html', trades / 'index.html'):
        html = page.read_text(encoding='utf-8').replace('"../navigation.css"', f'"../navigation.css?v={nav_version}"')
        page.write_text(html, encoding='utf-8', newline='\n')
    (output / '.nojekyll').touch()
    return {name: hashlib.sha256((output / name).read_bytes()).hexdigest() for name in UI_FILES}
