"""Code intelligence extractor using Tree-sitter (with AST/regex fallback)."""

from __future__ import annotations

import ast
import re

from contextforge.models import (
    CallRecord,
    FileRecord,
    ImportRecord,
    ParsedFile,
    SymbolKind,
    SymbolRecord,
)

# Optional Tree-sitter support
try:
    import tree_sitter_javascript as _tsjs  # type: ignore
    import tree_sitter_python as _tspy  # type: ignore
    import tree_sitter_typescript as _tsts  # type: ignore
    from tree_sitter import Language, Parser  # type: ignore

    _TS_AVAILABLE = True
    _PY_LANG = Language(_tspy.language())
    _TS_LANG = Language(_tsts.language_typescript())
    _TSX_LANG = Language(_tsts.language_tsx())
    _JS_LANG = Language(_tsjs.language())
except Exception:
    _TS_AVAILABLE = False
    Parser = None  # type: ignore
    _PY_LANG = _TS_LANG = _TSX_LANG = _JS_LANG = None


def _make_symbol_id(file_path: str, name: str, start_line: int) -> str:
    return f"{file_path}::{name}:{start_line}"


def _parse_python_ast(file: FileRecord, content: str) -> ParsedFile:
    symbols: list[SymbolRecord] = []
    imports: list[ImportRecord] = []
    calls: list[CallRecord] = []

    try:
        tree = ast.parse(content, filename=file.path)
    except SyntaxError:
        return ParsedFile(file=file, parser="python-ast-error")

    lines = content.splitlines()

    def _visit(node: ast.AST, parent: str | None = None) -> None:
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(
                    ImportRecord(file_path=file.path, module=alias.name, names=[], line=node.lineno)
                )
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            names = [a.name for a in node.names]
            imports.append(
                ImportRecord(file_path=file.path, module=mod, names=names, line=node.lineno)
            )
        elif isinstance(node, ast.ClassDef):
            end = getattr(node, "end_lineno", node.lineno)
            sig = lines[node.lineno - 1].strip() if 0 < node.lineno <= len(lines) else f"class {node.name}:"
            symbols.append(
                SymbolRecord(
                    id=_make_symbol_id(file.path, node.name, node.lineno),
                    file_path=file.path,
                    name=node.name,
                    kind=SymbolKind.class_,
                    signature=sig,
                    start_line=node.lineno,
                    end_line=end,
                    docstring=ast.get_docstring(node),
                    parent=parent,
                )
            )
            for child in node.body:
                _visit(child, parent=node.name)
            return
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end = getattr(node, "end_lineno", node.lineno)
            sig = lines[node.lineno - 1].strip() if 0 < node.lineno <= len(lines) else f"def {node.name}(...):"
            kind = SymbolKind.method if parent else SymbolKind.function
            symbols.append(
                SymbolRecord(
                    id=_make_symbol_id(file.path, node.name, node.lineno),
                    file_path=file.path,
                    name=node.name,
                    kind=kind,
                    signature=sig,
                    start_line=node.lineno,
                    end_line=end,
                    docstring=ast.get_docstring(node),
                    parent=parent,
                )
            )
            caller_name = f"{parent}.{node.name}" if parent else node.name
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    callee = _extract_call_name(sub.func)
                    if callee:
                        calls.append(
                            CallRecord(
                                file_path=file.path,
                                caller=caller_name,
                                callee=callee,
                                line=getattr(sub, "lineno", node.lineno),
                            )
                        )
            return

        for child in ast.iter_child_nodes(node):
            _visit(child, parent=parent)

    _visit(tree)
    return ParsedFile(file=file, symbols=symbols, imports=imports, calls=calls, parser="python-ast")


def _extract_call_name(func: ast.expr) -> str | None:
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


_TS_IMPORT_RE = re.compile(
    r"""^\s*import\s+(?:(?:\{([^}]+)\}|\*\s+as\s+\w+|\w+)\s+from\s+)?['"]([^'"]+)['"]""",
    re.MULTILINE,
)
_TS_FUNC_RE = re.compile(
    r"""^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_]\w*)\s*\([^)]*\)""",
    re.MULTILINE,
)
_TS_CLASS_RE = re.compile(
    r"""^\s*(?:export\s+)?(?:abstract\s+)?class\s+([A-Za-z_]\w*)""",
    re.MULTILINE,
)
_TS_INTERFACE_RE = re.compile(
    r"""^\s*(?:export\s+)?(?:interface|type)\s+([A-Za-z_]\w*)""",
    re.MULTILINE,
)
_TS_ARROW_RE = re.compile(
    r"""^\s*(?:export\s+)?const\s+([A-Za-z_]\w*)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>""",
    re.MULTILINE,
)
_CALL_RE = re.compile(r"\b([A-Za-z_]\w*)\s*\(")
_CALL_SKIP = frozenset({"if", "for", "while", "switch", "catch", "function", "return", "new", "typeof", "import"})


def _line_of_offset(content: str, offset: int) -> int:
    return content.count("\n", 0, offset) + 1


def _parse_ts_js_regex(file: FileRecord, content: str) -> ParsedFile:
    symbols: list[SymbolRecord] = []
    imports: list[ImportRecord] = []
    calls: list[CallRecord] = []
    lines = content.splitlines()
    max_line = max(1, len(lines))

    for m in _TS_IMPORT_RE.finditer(content):
        names_raw = m.group(1) or ""
        names = [n.strip().split(" as ")[0] for n in names_raw.split(",") if n.strip()]
        imports.append(
            ImportRecord(
                file_path=file.path,
                module=m.group(2),
                names=names,
                line=_line_of_offset(content, m.start()),
            )
        )

    for regex, kind in (
        (_TS_CLASS_RE, SymbolKind.class_),
        (_TS_INTERFACE_RE, SymbolKind.interface),
        (_TS_FUNC_RE, SymbolKind.function),
        (_TS_ARROW_RE, SymbolKind.function),
    ):
        for m in regex.finditer(content):
            line = _line_of_offset(content, m.start())
            name = m.group(1)
            sig = lines[line - 1].strip() if 0 < line <= len(lines) else m.group(0).strip()
            symbols.append(
                SymbolRecord(
                    id=_make_symbol_id(file.path, name, line),
                    file_path=file.path,
                    name=name,
                    kind=kind,
                    signature=sig,
                    start_line=line,
                    end_line=min(max_line, line + 12),
                )
            )

    for m in _CALL_RE.finditer(content):
        callee = m.group(1)
        if callee in _CALL_SKIP:
            continue
        calls.append(
            CallRecord(
                file_path=file.path,
                caller="<module>",
                callee=callee,
                line=_line_of_offset(content, m.start()),
            )
        )

    return ParsedFile(file=file, symbols=symbols, imports=imports, calls=calls, parser="ts-regex")


def _parse_with_tree_sitter(file: FileRecord, content: str) -> ParsedFile | None:
    if not _TS_AVAILABLE or Parser is None:
        return None

    if file.language == "python":
        lang = _PY_LANG
    elif file.language == "typescript":
        lang = _TSX_LANG if file.path.endswith(".tsx") else _TS_LANG
    elif file.language == "javascript":
        lang = _JS_LANG
    else:
        return None

    parser = Parser(lang)
    src = content.encode("utf-8")
    tree = parser.parse(src)
    root = tree.root_node
    lines = content.splitlines()

    symbols: list[SymbolRecord] = []
    imports: list[ImportRecord] = []
    calls: list[CallRecord] = []

    def text_of(node: object) -> str:
        return src[node.start_byte : node.end_byte].decode("utf-8", errors="replace")  # type: ignore

    def walk(node: object, parent: str | None = None) -> None:
        ntype = node.type  # type: ignore
        start_line = node.start_point[0] + 1  # type: ignore
        end_line = node.end_point[0] + 1  # type: ignore

        if ntype in ("class_definition", "class_declaration"):
            name_node = node.child_by_field_name("name")  # type: ignore
            if name_node:
                name = text_of(name_node)
                sig = lines[start_line - 1].strip() if 0 < start_line <= len(lines) else f"class {name}"
                symbols.append(
                    SymbolRecord(
                        id=_make_symbol_id(file.path, name, start_line),
                        file_path=file.path,
                        name=name,
                        kind=SymbolKind.class_,
                        signature=sig,
                        start_line=start_line,
                        end_line=end_line,
                        parent=parent,
                    )
                )
                for child in node.children:  # type: ignore
                    walk(child, parent=name)
                return

        elif ntype in ("function_definition", "function_declaration", "method_definition"):
            name_node = node.child_by_field_name("name")  # type: ignore
            if name_node:
                name = text_of(name_node)
                sig = lines[start_line - 1].strip() if 0 < start_line <= len(lines) else name
                kind = SymbolKind.method if parent or ntype == "method_definition" else SymbolKind.function
                symbols.append(
                    SymbolRecord(
                        id=_make_symbol_id(file.path, name, start_line),
                        file_path=file.path,
                        name=name,
                        kind=kind,
                        signature=sig,
                        start_line=start_line,
                        end_line=end_line,
                        parent=parent,
                    )
                )
                for child in node.children:  # type: ignore
                    walk(child, parent=name)
                return

        elif ntype in ("import_statement", "import_from_statement"):
            raw = text_of(node).strip()
            imports.append(ImportRecord(file_path=file.path, module=raw, names=[], line=start_line))

        elif ntype in ("call", "call_expression"):
            fn = node.child_by_field_name("function")  # type: ignore
            if fn:
                callee = text_of(fn).split(".")[-1]
                if callee and callee not in _CALL_SKIP:
                    calls.append(
                        CallRecord(
                            file_path=file.path,
                            caller=parent or "<module>",
                            callee=callee,
                            line=start_line,
                        )
                    )

        for child in node.children:  # type: ignore
            walk(child, parent=parent)

    walk(root)
    return ParsedFile(file=file, symbols=symbols, imports=imports, calls=calls, parser="tree-sitter")


def parse_file(file: FileRecord, content: str) -> ParsedFile:
    """Parse a source file into symbols, imports, and call relationships."""
    ts_result = _parse_with_tree_sitter(file, content)
    if ts_result is not None:
        return ts_result

    if file.language == "python":
        return _parse_python_ast(file, content)
    if file.language in ("typescript", "javascript"):
        return _parse_ts_js_regex(file, content)

    return ParsedFile(file=file, parser="plain")
