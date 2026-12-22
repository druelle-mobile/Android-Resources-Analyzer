"""
Minimal lexer for Kotlin and Java sources.

It separates code from comments and string literals so that later phases never
match a class name inside a comment, and never lose real code because of a
"//" or "/*" that lives inside a string. Kotlin string templates are kept as
code: "${Foo.bar}" does use Foo.
"""

import re
from dataclasses import dataclass, field

# Marks the place of a template expression ("$name", "${...}") in a literal.
TEMPLATE = "\0"

_IN_CODE = re.compile(r'//|/\*|"""|"|\'|`[^`\n]*`|[{}]')
_IN_STRING = re.compile(r'\\.|\$\{|\$[A-Za-z_]\w*|"|\n', re.DOTALL)
_IN_RAW_STRING = re.compile(r'"{3,}|\$\{|\$[A-Za-z_]\w*')
_CHAR_LITERAL = re.compile(r"'(?:\\u[0-9a-fA-F]{4}|\\.|[^'\\\n])'")
_COMMENT_EDGE = re.compile(r"/\*|\*/")
_NOT_NEWLINE = re.compile(r"[^\n]")


@dataclass
class LexedSource:
    """`code` has the same length and line breaks as the original text."""
    code: str
    literals: list[tuple[int, str]] = field(default_factory=list)


def _blank(text: str) -> str:
    return _NOT_NEWLINE.sub(" ", text)


def _comment_end(text: str, start: int, nested: bool) -> int:
    if not nested:
        end = text.find("*/", start + 2)
        return len(text) if end == -1 else end + 2
    depth = 0
    for m in _COMMENT_EDGE.finditer(text, start):
        depth += 1 if m.group() == "/*" else -1
        if depth == 0:
            return m.end()
    return len(text)


def lex_source(text: str, is_kotlin: bool) -> LexedSource:
    out: list[str] = []
    literals: list[tuple[int, str]] = []
    # Code frames are [depth]; string frames are (start, raw, pieces).
    stack: list = [[0]]
    i, n = 0, len(text)

    while i < n:
        frame = stack[-1]

        if isinstance(frame, list):
            m = _IN_CODE.search(text, i)
            if not m:
                out.append(text[i:])
                break
            out.append(text[i:m.start()])
            token, i = m.group(), m.end()
            if token == "//":
                end = text.find("\n", i)
                end = n if end == -1 else end
                out.append(_blank(text[m.start():end]))
                i = end
            elif token == "/*":
                i = _comment_end(text, m.start(), nested=is_kotlin)
                out.append(_blank(text[m.start():i]))
            elif token in ('"', '"""'):
                out.append(" " * len(token))
                stack.append((m.start(), token == '"""', []))
            elif token == "'":
                char = _CHAR_LITERAL.match(text, m.start())
                if char:
                    i = char.end()
                    out.append(_blank(char.group()))
                else:
                    out.append(token)
            elif token == "}" and frame[0] == 0 and len(stack) > 1:
                stack.pop()  # end of a ${...} template
                out.append(" ")
            else:
                if token == "{":
                    frame[0] += 1
                elif token == "}":
                    frame[0] = max(0, frame[0] - 1)
                out.append(token)
            continue

        start, raw, pieces = frame
        m = (_IN_RAW_STRING if raw else _IN_STRING).search(text, i)
        end = m.start() if m else n
        pieces.append(text[i:end])
        out.append(_blank(text[i:end]))
        if not m:
            literals.append((start, "".join(pieces)))
            break
        token, i = m.group(), m.end()
        if token.startswith("$") and is_kotlin:
            pieces.append(TEMPLATE)
            if token == "${":
                out.append("  ")
                stack.append([0])
            else:
                out.append(" " + token[1:])
        elif token.startswith("$"):
            pieces.append(token)
            out.append(_blank(token))
        elif token.startswith("\\"):
            pieces.append(token[1])
            out.append(_blank(token))
        else:  # closing quotes, or an unterminated single-line string
            out.append(_blank(token))
            literals.append((start, "".join(pieces)))
            stack.pop()

    literals.sort()
    return LexedSource("".join(out), literals)


def matching_close(code: str, open_pos: int) -> int:
    """Position just after the bracket closing the one at open_pos."""
    pairs = {"(": ")", "{": "}", "[": "]"}
    opening, closing = code[open_pos], pairs[code[open_pos]]
    depth = 0
    for i in range(open_pos, len(code)):
        if code[i] == opening:
            depth += 1
        elif code[i] == closing:
            depth -= 1
            if depth == 0:
                return i + 1
    return len(code)
