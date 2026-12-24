"""Mede o acoplamento de um pacote Python: Ca, Ce, I, A, D por módulo e gráfico A x I.

Uso: python metrics/coupling.py <pasta do pacote> <nome da medição>
Só biblioteca padrão. Grava <nome>.csv e <nome>.svg em metrics/results/.
"""
import argparse
import ast
import re
import sys
from fractions import Fraction
from pathlib import Path
from xml.sax.saxutils import escape

ABSTRACT_BASES = {"typing.Protocol", "abc.ABC"}
HALF = Fraction(1, 2)


class MeasureError(Exception):
    pass


def parse_package(root):
    """Devolve {partes do caminho: árvore} de todos os .py, inclusive os __init__."""
    if not root.is_dir():
        raise MeasureError(f"a pasta do código não existe: {root}")
    trees = {}
    for path in sorted(root.rglob("*.py")):
        try:
            tree = ast.parse(path.read_bytes(), filename=str(path))
        except (SyntaxError, ValueError, OSError) as error:
            line = getattr(error, "lineno", None)
            where = f"{path}, linha {line}" if line else str(path)
            raise MeasureError(f"não foi possível ler {where}: {error}") from error
        trees[path.relative_to(root).with_suffix("").parts] = tree
    return trees


def imported_names(tree, parts, root_name):
    """Para cada import interno, gera os candidatos (partes a partir da raiz), em ordem."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                first, *rest = alias.name.split(".")
                if first == root_name:
                    yield (tuple(rest),)
        elif isinstance(node, ast.ImportFrom):
            module = node.module.split(".") if node.module else []
            if node.level:
                package = parts[:-1]
                if node.level - 1 > len(package):
                    continue
                base = package[:len(package) - node.level + 1] + tuple(module)
            elif module[0] == root_name:
                base = tuple(module[1:])
            else:
                continue
            for alias in node.names:
                # O nome importado pode ser um submódulo ou um nome definido em `base`.
                yield base + (alias.name,), base


def dependencies(tree, parts, root_name, components):
    found = set()
    for candidates in imported_names(tree, parts, root_name):
        names = (".".join(candidate) for candidate in candidates)
        if target := next((name for name in names if name in components), None):
            found.add(target)
    return found


def abstractness(tree):
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    aliases[alias.asname] = alias.name
                else:
                    top = alias.name.split(".")[0]
                    aliases[top] = top
        elif isinstance(node, ast.ImportFrom) and not node.level:
            for alias in node.names:
                if alias.name == "*":
                    for base in ABSTRACT_BASES:
                        if base.startswith(node.module + "."):
                            aliases[base.split(".")[1]] = base
                else:
                    aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"

    def qualified(base):
        if isinstance(base, ast.Subscript):
            return qualified(base.value)
        if isinstance(base, ast.Name):
            return aliases.get(base.id)
        if isinstance(base, ast.Attribute):
            return f"{qualified(base.value)}.{base.attr}"
        return None

    classes = [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
    abstract = sum(any(qualified(base) in ABSTRACT_BASES for base in node.bases) for node in classes)
    return Fraction(abstract, len(classes)) if classes else Fraction(0)


def measure(root):
    """Devolve {componente: (ca, ce, i, a, d)} em ordem de nome, com valores exatos."""
    root = root.resolve()
    trees = parse_package(root)
    components = {".".join(parts): parts for parts in trees if parts[-1] != "__init__"}
    if not components:
        raise MeasureError(f"nenhum componente (.py além de __init__.py) em {root}")
    efferent = {
        name: dependencies(trees[parts], parts, root.name, components) - {name}
        for name, parts in components.items()
    }
    rows = {}
    for name in sorted(components):
        ca = sum(name in targets for targets in efferent.values())
        ce = len(efferent[name])
        i = Fraction(ce, ce + ca) if ce + ca else Fraction(0)
        a = abstractness(trees[components[name]])
        rows[name] = (ca, ce, i, a, abs(a + i - 1))
    return rows


def two_places(value):
    cents = int(value * 100 + HALF)
    return f"{cents // 100}.{cents % 100:02d}"


def to_csv(rows):
    lines = ["component,ca,ce,i,a,d"]
    for name, (ca, ce, i, a, d) in rows.items():
        lines.append(f"{name},{ca},{ce},{two_places(i)},{two_places(a)},{two_places(d)}")
    return "\n".join(lines) + "\n"


def pain_zone(rows):
    return [name for name, (_, _, i, a, d) in rows.items() if a < HALF and i < HALF and d >= HALF]


# Gráfico: área de plotagem quadrada; fonte monoespaçada para estimar a largura dos rótulos.
LEFT, TOP, SIDE = 80, 60, 640
CHAR, LINE = 7.2, 14


def overlaps(box, others):
    x0, y0, x1, y1 = box
    return any(x0 < ox1 and ox0 < x1 and y0 < oy1 and oy0 < y1 for ox0, oy0, ox1, oy1 in others)


def place_labels(points):
    """Para cada (nome, x, y), acha uma posição de rótulo sem sobrepor outro rótulo ou ponto."""
    taken = [(x - 5, y - 5, x + 5, y + 5) for _, x, y in points]
    # Textos fixos das zonas e da Main Sequence.
    taken += [(LEFT + 8, TOP + SIDE - 120, LEFT + 180, TOP + SIDE - 80),
              (LEFT + SIDE - 190, TOP + 80, LEFT + SIDE - 8, TOP + 120),
              (LEFT + SIDE / 2 - 10, TOP + SIDE / 2 - 30, LEFT + SIDE / 2 + 110, TOP + SIDE / 2 - 5)]
    placed = []
    for name, x, y in points:
        width = len(name) * CHAR
        right = x + 9 + width <= LEFT + SIDE
        column = 0
        while True:
            shift = column * (width + 12)
            left = x + 9 + shift if right else x - 9 - width - shift
            heights = [y - 9 - LINE * n for n in range(SIDE // LINE)]
            heights += [y + 9 + LINE * n for n in range(SIDE // LINE)]
            heights.sort(key=lambda h: (abs(h - y), h))
            box = next((
                candidate for h in heights
                if TOP <= h - LINE / 2 and h + LINE / 2 <= TOP + SIDE
                for candidate in [(left, h - LINE / 2, left + width, h + LINE / 2)]
                if not overlaps(candidate, taken)
            ), None)
            if box:
                break
            column += 1
        taken.append(box)
        placed.append((name, x, y, box, right))
    return placed


def to_svg(rows, title):
    def px(i):
        return LEFT + float(i) * SIDE

    def py(a):
        return TOP + (1 - float(a)) * SIDE

    def text(x, y, content, extra=""):
        return f'<text x="{x:.1f}" y="{y:.1f}" {extra}>{escape(content)}</text>'

    def line(x1, y1, x2, y2, extra):
        return f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" {extra}/>'

    width, height = LEFT + SIDE + 40, TOP + SIDE + 60
    middle = 'text-anchor="middle"'
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" font-family="Consolas, Menlo, monospace" font-size="12">',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        # Zonas: os cantos onde A < 0,5 e I < 0,5 (ou o oposto) e D >= 0,5.
        f'<polygon points="{px(0)},{py(0)} {px(0.5)},{py(0)} {px(0)},{py(0.5)}" fill="#fbe0dc"/>',
        f'<polygon points="{px(1)},{py(1)} {px(0.5)},{py(1)} {px(1)},{py(0.5)}" fill="#fdf0cc"/>',
        text(width / 2, 32, f"Acoplamento: {title}", f'{middle} font-size="18"'),
    ]
    for tick in range(5):
        value = tick / 4
        out.append(line(px(value), py(0), px(value), py(1), 'stroke="#dddddd"'))
        out.append(line(px(0), py(value), px(1), py(value), 'stroke="#dddddd"'))
        out.append(text(px(value), py(0) + 18, f"{value:.2f}", middle))
        out.append(text(LEFT - 8, py(value) + 4, f"{value:.2f}", 'text-anchor="end"'))
    out += [
        f'<rect x="{LEFT}" y="{TOP}" width="{SIDE}" height="{SIDE}" fill="none" stroke="#333333"/>',
        line(px(0), py(1), px(1), py(0), 'stroke="#2f6f4f" stroke-width="2" stroke-dasharray="7 5"'),
        text(px(0.5) + 6, py(0.5) - 12, "Main Sequence", 'fill="#2f6f4f"'),
        text(LEFT + 14, TOP + SIDE - 96, "Zona de dor", 'fill="#9c2f1d" font-size="15"'),
        text(LEFT + SIDE - 14, TOP + 105, "Zona de inutilidade",
             'fill="#8a6100" font-size="15" text-anchor="end"'),
        text(px(0.5), py(0) + 42, "I (instabilidade)", middle),
        text(26, py(0.5), "A (abstração)", f'{middle} transform="rotate(-90 26 {py(0.5):.1f})"'),
    ]
    points = [(name, px(i), py(a)) for name, (_, _, i, a, _) in rows.items()]
    for name, x, y, (x0, y0, x1, y1), right in place_labels(points):
        anchor_x = x0 - 2 if right else x1 + 2
        out.append(line(x, y, anchor_x, (y0 + y1) / 2, 'stroke="#999999"'))
        out.append(text(x0 if right else x1, y1 - 3, name,
                        f'class="label" text-anchor="{"start" if right else "end"}"'))
    for name, x, y in points:
        out.append(f'<circle class="point" cx="{x:.1f}" cy="{y:.1f}" r="5" fill="#1f4e99">'
                   f'<title>{escape(name)}</title></circle>')
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")  # no Windows, um pipe sairia em cp1252
    parser = argparse.ArgumentParser(description="Mede o acoplamento de um pacote Python.")
    parser.add_argument("path", type=Path, help="pasta do pacote, ex.: app/helpdesk")
    parser.add_argument("name", help="nome da medição, ex.: v1-coupled")
    parser.add_argument("--out-dir", type=Path, default=Path(__file__).resolve().parent / "results")
    parser.add_argument("--fail-on-pain", action="store_true",
                        help="lista a zona de dor e sai com 1 se houver componente fora de --except")
    parser.add_argument("--except", dest="excepted", default="", metavar="COMPONENTES",
                        help="componentes aceitos na zona de dor, separados por vírgula")
    args = parser.parse_args(argv)
    try:
        if not re.fullmatch(r"[\w-][\w.-]*", args.name):
            raise MeasureError(f"nome de medição inválido: {args.name!r} (use letras, números, . _ -)")
        rows = measure(args.path)
        excepted = {item.strip() for item in args.excepted.split(",") if item.strip()}
        if unknown := sorted(excepted - rows.keys()):
            raise MeasureError(f"exceção que não é componente: {', '.join(unknown)}")
        csv, svg = to_csv(rows), to_svg(rows, args.name)
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / f"{args.name}.csv").write_bytes(csv.encode("utf-8"))
        (args.out_dir / f"{args.name}.svg").write_bytes(svg.encode("utf-8"))
    except (MeasureError, OSError) as error:
        print(f"erro: {error}", file=sys.stderr)
        return 2
    if not args.fail_on_pain:
        return 0
    zone = pain_zone(rows)
    print(f"Zona de dor: {len(zone)} componente(s)")
    for name in zone:
        print(f"  {name} {'(exceção declarada)' if name in excepted else '(fora das exceções)'}")
    return 1 if set(zone) - excepted else 0


if __name__ == "__main__":
    sys.exit(main())
