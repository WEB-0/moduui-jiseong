"""수치 전용 수식 해석과 그래프의 점·접선 계산. 파이썬 소스를 실행하지 않는다."""

import ast
import math
from functools import lru_cache

import numpy as np


class SpecError(ValueError):
    """명세의 위치 또는 계산 조건을 명시하는 사용자 오류."""


_FUNCS = {
    name: getattr(np, name)
    for name in (
        "sin cos tan exp log log2 log10 sqrt abs arcsin arccos arctan floor sign cbrt minimum maximum where"
    ).split()
}
_FUNCS["ln"] = np.log
_CONSTS = {"pi": math.pi, "e": math.e}
_OPS = {
    ast.Add: np.add,
    ast.Sub: np.subtract,
    ast.Mult: np.multiply,
    ast.Div: np.divide,
    ast.Pow: np.power,
    ast.FloorDiv: np.floor_divide,
    ast.Mod: np.mod,
    ast.Gt: np.greater,
    ast.GtE: np.greater_equal,
    ast.Lt: np.less,
    ast.LtE: np.less_equal,
    ast.Eq: np.equal,
    ast.NotEq: np.not_equal,
}


def _compile(expr, varnames):
    if isinstance(expr, bool) or not isinstance(expr, (str, int, float)):
        raise SpecError("수식에는 숫자 또는 문자열이 필요합니다.")
    return _parse(str(expr).strip().replace("^", "**"), tuple(varnames))


@lru_cache(maxsize=256)
def _parse(expr, names):
    if not 0 < len(expr) <= 512:
        raise SpecError("수식 길이는 1~512자여야 합니다.")
    try:
        tree = ast.parse(expr, mode="eval").body
    except (SyntaxError, RecursionError, ValueError) as err:
        raise SpecError(f"수식 문법 오류 {expr!r}") from err
    if sum(1 for _ in ast.walk(tree)) > 128:
        raise SpecError("수식이 너무 복잡합니다.")

    def build(node, depth=0):
        if depth > 24:
            raise SpecError("수식 중첩이 너무 깊습니다.")

        def sub(n):
            return build(n, depth + 1)

        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            if abs(node.value) > 1e100:
                raise SpecError("수식 상수가 너무 큽니다.")
            value = np.float64(node.value)
            return lambda env: value
        if isinstance(node, ast.Name):
            if node.id in _CONSTS:
                return lambda env: np.float64(_CONSTS[node.id])
            if node.id in names:
                return lambda env: env[node.id]
            raise SpecError(f"알 수 없는 이름 {node.id!r}")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            op = np.positive if isinstance(node.op, ast.UAdd) else np.negative
            child = sub(node.operand)
            return lambda env: op(child(env))
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            op = _OPS[type(node.op)]
            a, b = sub(node.left), sub(node.right)
            return lambda env: op(a(env), b(env))
        if isinstance(node, ast.Compare) and all(type(o) in _OPS for o in node.ops):
            parts = [sub(n) for n in [node.left, *node.comparators]]

            def compare(env):
                left = parts[0](env)
                result = True
                for op, part in zip(node.ops, parts[1:]):
                    right = part(env)
                    result = np.logical_and(result, _OPS[type(op)](left, right))
                    left = right
                return result

            return compare
        if isinstance(node, ast.BoolOp):
            op = np.logical_and if isinstance(node.op, ast.And) else np.logical_or
            items = [sub(n) for n in node.values]

            def logic(env):
                current = items[0](env)
                for item in items[1:]:
                    current = op(current, item(env))
                return current

            return logic
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _FUNCS
            and not node.keywords
        ):
            name = node.func.id
            arity = {"where": 3, "minimum": 2, "maximum": 2}.get(name, 1)
            if len(node.args) != arity:
                raise SpecError(f"수식 {name}의 인수는 {arity}개여야 합니다.")
            items = [sub(n) for n in node.args]
            return lambda env: _FUNCS[name](*(f(env) for f in items))
        raise SpecError(f"허용되지 않는 수식 요소 {type(node).__name__}")

    calc = build(tree)

    def f(**kw):
        with np.errstate(all="ignore"):
            return calc({k: np.asarray(kw[k], dtype=float) for k in names})

    # 직접 비교한 경계값을 표본에 포함한다. x == c인 한 점은 균일 격자에서 빠지기 쉽다.
    cuts = set()
    if names == ("x",):
        for comp in ast.walk(tree):
            if not isinstance(comp, ast.Compare):
                continue
            terms = [comp.left, *comp.comparators]
            for left, right in zip(terms, terms[1:]):
                if isinstance(right, ast.Name) and right.id == "x":
                    left, right = right, left
                if not isinstance(left, ast.Name) or left.id != "x":
                    continue
                if any(isinstance(n, ast.Name) and n.id == "x" for n in ast.walk(right)):
                    continue
                with np.errstate(all="ignore"):
                    v = float(build(right)({}))
                    if math.isfinite(v):
                        cuts.add(v)
    f.cuts = tuple(sorted(cuts))
    return f


def finite(value, what="수식"):
    val = float(value)
    if not math.isfinite(val):
        raise SpecError(f"{what} 결과가 유한한 실수가 아닙니다. 정의역과 0 나눗셈을 확인하세요.")
    return val


def num(v):
    if type(v) in (int, float) or isinstance(v, np.number) or (isinstance(v, np.ndarray) and v.ndim == 0):
        return finite(v)
    return finite(_compile(v, ())())


def pt(p):
    if not isinstance(p, (list, tuple, np.ndarray)) or len(p) != 2:
        raise SpecError("좌표는 [x, y] 두 값으로 적으세요.")
    return (num(p[0]), num(p[1]))


def _solve(h, lo, hi):
    """격자로 한 근을 격리하고, 부호 변화 또는 절댓값의 극소점 부근에서 정밀화한다."""

    def fail(reason):
        raise SpecError(f"교점 탐색 실패: {reason} (구간 [{lo:g}, {hi:g}])")

    if not lo < hi:
        fail("bracket은 증가하는 두 값이어야 합니다")

    def value(x):
        y = float(h(x))
        if not math.isfinite(y):
            fail("구간에 정의되지 않는 값이 있습니다")
        return y

    xs = np.linspace(lo, hi, 129)
    ys = [value(x) for x in xs]
    candidates = [float(x) for x, y in zip(xs, ys) if y == 0]
    if len(candidates) > 1:
        fail("여러 교점이 있습니다. 한 근만 포함하도록 bracket을 좁히세요")
    for a, b, u, v in zip(xs, xs[1:], ys, ys[1:]):
        if u == 0 or v == 0 or (u > 0) == (v > 0):
            continue
        for _ in range(100):
            m = a + (b - a) * 0.5
            if m == a or m == b:
                break
            z = value(m)
            if z == 0:
                a = b = m
                break
            if (z > 0) == (u > 0):
                a = m
            else:
                b = m
        r = min((a, b), key=lambda t: abs(value(t)))
        if abs(value(r)) > min(1e-8, max(abs(u), abs(v)) * 1e-6):
            fail("부호는 바뀌지만 두 함수가 만나지 않습니다")
        candidates.append(float(r))
    # 같은 부호의 구간에서만 중근을 탐색한다. 근처에 양수인 극솟값만 있어도
    # 접점으로 잘못 확정하지 않도록 일반 교점보다 엄격한 잔차 조건을 쓴다.
    for i in range(1, len(ys) - 1):
        l, m, r = ys[i - 1 : i + 2]
        if not ((l > 0 and m > 0 and r > 0) or (l < 0 and m < 0 and r < 0)):
            continue
        if abs(m) > min(abs(l), abs(r)) or abs(l) == abs(m) == abs(r):
            continue
        a, b = xs[i - 1], xs[i + 1]
        for _ in range(85):
            c = a + (b - a) / 3
            d = b - (b - a) / 3
            if abs(value(c)) <= abs(value(d)):
                b = d
            else:
                a = c
        x = float((a + b) / 2)
        if abs(value(x)) <= min(1e-13, max(abs(l), abs(r)) * 1e-12) and all(
            abs(x - y) > 1e-10 * max(1, abs(x)) for y in candidates
        ):
            candidates.append(x)
    if len(candidates) != 1:
        fail("교점을 하나로 확인할 수 없습니다. bracket과 연속성을 확인하세요")
    return candidates[0]


def resolve_point(el):
    if "at" in el:
        return pt(el["at"])
    if "on" in el:
        x = num(el["x"])
        return x, finite(_compile(el["on"], ("x",))(x=x), "점의 y좌표")
    if "intersect" in el:
        if len(el["intersect"]) != 2:
            raise SpecError("intersect에 함수 2개가 필요합니다.")
        f, g = (_compile(expr, ("x",)) for expr in el["intersect"])
        lo, hi = pt(el["bracket"])
        x = _solve(lambda t: float(f(x=t)) - float(g(x=t)), lo, hi)
        y = finite(f(x=x), "교점")
        if not math.isclose(y, finite(g(x=x), "교점"), rel_tol=1e-10, abs_tol=1e-9):
            raise SpecError("교점 탐색 실패: 함수값이 일치하지 않습니다.")
        return (x, y)
    raise SpecError("점에는 at, on과 x, 또는 intersect와 bracket이 필요합니다.")


def derivative(f, a):
    """좌우 2차 전진·후진 차분의 일치와 연속한 두 단계의 수렴을 확인한다."""
    y = finite(f(x=a), "접선")

    def side(h):
        y1 = finite(f(x=a + h), "접선")
        y2 = finite(f(x=a + 2 * h), "접선")
        return finite((4 * (y1 - y) - (y2 - y)) / (2 * h), "접선 기울기")

    prev = None
    for i in range(12):
        h = 1e-4 * max(1.0, abs(a)) / 2**i
        left, right = side(-h), side(h)
        slope = (left + right) / 2
        if (
            prev is not None
            and math.isclose(left, right, rel_tol=1e-6, abs_tol=1e-7)
            and math.isclose(slope, prev, rel_tol=1e-7, abs_tol=1e-8)
        ):
            return slope
        prev = slope
    raise SpecError("접선 기울기를 확인할 수 없습니다. 좌우 미분계수와 정의역을 확인하세요.")
