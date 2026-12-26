"""File patterns: do two lists of files touch each other? Pure functions, used by the collision warning (Trust.collisions).

A pattern is a path from the root of the repository: src/api/users.py, src/api/ (everything in it), src/**/*.css, docs/*.md.
  *  any characters inside one folder      **  any characters, folders too      ?  one character
A name without a wildcard or a dot (src/api) means that file or everything in that folder.
overlaps() errs on the side of a warning: "src/**/x.py" also meets "src/a-x.py".
"""
import re

MAX_PATTERNS, MAX_LEN, MAX_STARS = 30, 160, 6


def clean(items, most=MAX_PATTERNS):
    """A safe list from a list or a text with one pattern per line (commas work too). Raises ValueError with a readable reason."""
    if items in (None, ""):
        return []
    if isinstance(items, str):
        items = re.split(r"[\n,]+", items)
    if not isinstance(items, (list, tuple)):
        raise ValueError("files is a list of paths, like [\"src/api/users.py\", \"src/ui/**\"].")
    out = []
    for x in items:
        if isinstance(x, dict):
            x = x.get("path")
        if not isinstance(x, str):
            raise ValueError("files is a list of paths, like [\"src/api/users.py\", \"src/ui/**\"].")
        p = re.sub(r"/{2,}", "/", re.sub(r"\s+", " ", x).strip().replace("\\", "/"))
        p = re.sub(r"^(\./)+", "", p).lstrip("/")
        p = re.sub(r"\*{3,}", "**", p)
        if not p or p in out:
            continue
        if len(p) > MAX_LEN:
            raise ValueError("A path can have up to %d characters." % MAX_LEN)
        if len(re.findall(r"\*+", p)) > MAX_STARS:
            raise ValueError("Use at most %d wildcards in one pattern." % MAX_STARS)
        out.append(p)
    if len(out) > most:
        raise ValueError("That's %d paths; send at most %d. A folder like src/api/ covers everything in it." % (len(out), most))
    return out


def _variants(p):
    if p.endswith("/"):
        return [p + "**"]
    if "*" not in p and "?" not in p and "." not in p.rsplit("/", 1)[-1]:
        return [p, p + "/**"]
    return [p]


def _tokens(p):
    return re.findall(r"\*\*/?|\*|\?|.", p)


def _meet(a, b):
    """Is there a path both token lists match?"""
    seen, todo = set(), [(0, 0)]
    while todo:
        i, j = todo.pop()
        if (i, j) in seen:
            continue
        seen.add((i, j))
        if i == len(a) and j == len(b):
            return True
        x, y = a[i] if i < len(a) else None, b[j] if j < len(b) else None
        sx, sy = x is not None and x[0] == "*", y is not None and y[0] == "*"
        if sx:
            todo.append((i + 1, j))
            if y is not None and (sy or x.startswith("**") or y != "/"):
                todo.append((i, j + 1))
        if sy:
            todo.append((i, j + 1))
            if x is not None and (sx or y.startswith("**") or x != "/"):
                todo.append((i + 1, j))
        if x is None or y is None or sx or sy:
            continue
        if x == y or (x == "?" and y != "/") or (y == "?" and x != "/"):
            todo.append((i + 1, j + 1))
    return False


def _head(p):
    return re.split(r"[*?]", p, maxsplit=1)[0]


def meets(p, r):
    for a in _variants(p):
        for b in _variants(r):
            if a == b:
                return True
            ha, hb = _head(a), _head(b)
            if (ha == a and hb == b) or not (ha.startswith(hb) or hb.startswith(ha)):
                continue   # two plain names that differ, or different places
            if _meet(_tokens(a), _tokens(b)):
                return True
    return False


def overlaps(mine, theirs, most=6):
    """The places both lists touch, as short texts (the more exact of the two names), or []."""
    same = [p for p in mine if p in set(theirs)]
    out = list(same)
    for p in mine:
        if p in same:
            continue
        for r in theirs:
            if r not in same and meets(p, r):
                exact = r if ("*" in p or p.endswith("/") or r.startswith(p)) else p
                if exact not in out:
                    out.append(exact)
        if len(out) >= most:
            break
    return out[:most]
