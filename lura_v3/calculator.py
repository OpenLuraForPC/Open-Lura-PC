"""Калькулятор Лури: точні обчислення, щоб навіть проста модель розв'язувала важкі задачі.

Модель не «лічить в умі» — вона викликає інструмент `calculator`, а тут усе рахується точно:
* цілі числа без обмеження розміру, дроби (1/3 + 1/6 = 1/2), десяткове наближення до 50 знаків;
* + - * / // % ** (і ^ як степінь), дужки, відсотки: 15% , змінні: x = 5; x**2;
* функції: sqrt, cbrt, root, abs, round, floor, ceil, factorial, comb, perm, gcd, lcm, fib, isprime, factor, divisors,
  sin cos tan asin acos atan atan2 sinh cosh tanh, ln, log, log10, log2, exp, deg, rad, min, max, sum, mean, median, stdev, powmod;
* якщо встановлено sympy (pip install sympy): solve, diff, integrate, limit, simplify, expand, factor, series, Matrix, Eq, dsolve…

Безпека: вираз розбирається через ast і виконується лише з білого списку — жодного eval довільного коду.
"""
from __future__ import annotations

import ast
import math
import operator
import re
import statistics
from decimal import Decimal, getcontext
from fractions import Fraction

MAX_BITS = 400_000            # результат більший за це — відмовляємо (захист від зависання)
MAX_EXP = 100_000
getcontext().prec = 60


class CalcError(Exception):
    pass


# ───────────────────────── допоміжні
def _num(x):
    if isinstance(x, bool):
        raise CalcError("логічні значення не підтримуються")
    if isinstance(x, (int, Fraction, float, complex)):
        return x
    if isinstance(x, Decimal):
        return x
    raise CalcError(f"не число: {x!r}")


def _guard(v):
    if isinstance(v, int) and v.bit_length() > MAX_BITS:
        raise CalcError("результат надто великий")
    if isinstance(v, Fraction) and (v.numerator.bit_length() > MAX_BITS or v.denominator.bit_length() > MAX_BITS):
        raise CalcError("результат надто великий")
    return v


def _norm(v):
    """Fraction з знаменником 1 → int."""
    if isinstance(v, Fraction) and v.denominator == 1:
        return int(v.numerator)
    return v


def _pow(a, b):
    a, b = _num(a), _num(b)
    if isinstance(b, (int, Fraction)) and not isinstance(b, bool):
        if isinstance(b, Fraction) and b.denominator == 1:
            b = int(b.numerator)
        if isinstance(b, int):
            if abs(b) > MAX_EXP and abs(a) not in (0, 1, -1):
                raise CalcError("надто великий степінь")
            if isinstance(a, int) and b >= 0:
                if abs(a) > 1 and b * a.bit_length() > MAX_BITS:
                    raise CalcError("результат надто великий")
                return a ** b
            if isinstance(a, (int, Fraction)):
                if a == 0 and b < 0:
                    raise CalcError("ділення на нуль")
                if abs(b) * max(1, Fraction(a).numerator.bit_length()) > MAX_BITS:
                    raise CalcError("результат надто великий")
                return _norm(Fraction(a) ** b)
            return a ** b
    try:
        r = float(a) ** float(b) if not isinstance(a, complex) and not isinstance(b, complex) else a ** b
    except (OverflowError, ZeroDivisionError) as e:
        raise CalcError(str(e))
    return r


def _div(a, b):
    a, b = _num(a), _num(b)
    if b == 0:
        raise CalcError("ділення на нуль")
    if isinstance(a, (int, Fraction)) and isinstance(b, (int, Fraction)):
        return _norm(Fraction(a) / Fraction(b))
    return a / b


def _isqrt_exact(n):
    r = math.isqrt(n)
    return r if r * r == n else None


def _sqrt(x):
    x = _num(x)
    if isinstance(x, int) and x >= 0:
        r = _isqrt_exact(x)
        if r is not None:
            return r
        return Decimal(x).sqrt()
    if isinstance(x, Fraction) and x >= 0:
        a, b = _isqrt_exact(x.numerator), _isqrt_exact(x.denominator)
        if a is not None and b is not None:
            return _norm(Fraction(a, b))
        return Decimal(x.numerator).sqrt() / Decimal(x.denominator).sqrt()
    if isinstance(x, Decimal) and x >= 0:
        return x.sqrt()
    if isinstance(x, (int, float, Fraction)) and x < 0:
        return complex(0, 1) * _sqrt(-x) if not isinstance(_sqrt(-x), Decimal) else complex(0, float(_sqrt(-x)))
    return math.sqrt(x)


def _root(x, n):
    x, n = _num(x), _num(n)
    if not isinstance(n, int) or n == 0:
        raise CalcError("root(x, n): n — ціле число")
    if isinstance(x, int) and x >= 0:
        lo, hi = 0, 1 << (x.bit_length() // n + 1)
        while lo < hi:
            mid = (lo + hi) // 2
            if mid ** n < x:
                lo = mid + 1
            else:
                hi = mid
        if lo ** n == x:
            return lo
    if x < 0 and n % 2 == 0:
        raise CalcError("парний корінь з від'ємного числа")
    s = -1 if x < 0 else 1
    return s * float(abs(x)) ** (1.0 / n)


def _dec(x):
    if isinstance(x, Decimal):
        return x
    if isinstance(x, (int, Fraction)):
        return Decimal(x.numerator) / Decimal(x.denominator) if isinstance(x, Fraction) else Decimal(x)
    return Decimal(repr(float(x)))


def _ln(x, base=None):
    x = _num(x)
    if x <= 0:
        raise CalcError("логарифм визначений лише для додатних чисел")
    r = _dec(x).ln()
    if base is not None:
        b = _num(base)
        if b <= 0 or b == 1:
            raise CalcError("недопустима основа логарифма")
        r = r / _dec(b).ln()
    return r


def _fact(n):
    n = _num(n)
    if not isinstance(n, int) or n < 0:
        raise CalcError("factorial: потрібне невід'ємне ціле")
    if n > 30000:
        raise CalcError("factorial: надто велике n (макс. 30000)")
    return math.factorial(n)


def _fib(n):
    n = _num(n)
    if not isinstance(n, int) or n < 0 or n > 200000:
        raise CalcError("fib: ціле від 0 до 200000")
    a, b = 0, 1
    for bit in bin(n)[2:]:                       # швидке подвоєння
        c = a * (2 * b - a)
        d = a * a + b * b
        a, b = (d, c + d) if bit == "1" else (c, d)
    return a


def _isprime(n):
    n = _num(n)
    if not isinstance(n, int):
        raise CalcError("isprime: ціле число")
    if n < 2:
        return 0
    for p in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if n % p == 0:
            return 1 if n == p else 0
    d, s = n - 1, 0
    while d % 2 == 0:
        d //= 2
        s += 1
    for a in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        x = pow(a, d, n)
        if x in (1, n - 1):
            continue
        for _ in range(s - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return 0
    return 1


def _rho(n):
    if n % 2 == 0:
        return 2
    import random
    while True:
        c = random.randrange(1, n)
        f = lambda v: (v * v + c) % n
        x = y = random.randrange(2, n)
        d = 1
        for _ in range(2_000_000):
            x = f(x)
            y = f(f(y))
            d = math.gcd(abs(x - y), n)
            if d != 1:
                break
        if 1 < d < n:
            return d


def _factor(n):
    n = _num(n)
    if not isinstance(n, int) or n < 2:
        raise CalcError("factor: ціле число ≥ 2")
    if n.bit_length() > 128:
        raise CalcError("factor: число надто велике")
    out = {}
    stack = [n]
    for p in range(2, 1000):
        while n % p == 0:
            out[p] = out.get(p, 0) + 1
            n //= p
    stack = [n] if n > 1 else []
    while stack:
        m = stack.pop()
        if m == 1:
            continue
        if _isprime(m):
            out[m] = out.get(m, 0) + 1
            continue
        d = _rho(m)
        stack += [d, m // d]
    return " · ".join(f"{p}^{e}" if e > 1 else str(p) for p, e in sorted(out.items()))


def _divisors(n):
    n = _num(n)
    if not isinstance(n, int) or n < 1 or n > 10 ** 12:
        raise CalcError("divisors: ціле від 1 до 10^12")
    small = [i for i in range(1, math.isqrt(n) + 1) if n % i == 0]
    return str(sorted(set(small + [n // i for i in small])))


def _seq(args):
    if len(args) == 1 and isinstance(args[0], (list, tuple)):
        return list(args[0])
    return list(args)


def _round(x, nd=0):
    x = _num(x)
    nd = int(nd)
    if isinstance(x, (int, Fraction)):
        v = Decimal(x.numerator) / Decimal(x.denominator) if isinstance(x, Fraction) else Decimal(x)
        q = Decimal(1).scaleb(-nd)
        return v.quantize(q) if nd > 0 else int(v.quantize(Decimal(1)))
    return round(x, nd) if nd else int(round(x))


def _f(x):
    return float(x)


FUNCS = {
    "sqrt": _sqrt, "root": _root, "cbrt": lambda x: _root(x, 3), "abs": lambda x: abs(_num(x)),
    "round": _round, "floor": lambda x: math.floor(_num(x)), "ceil": lambda x: math.ceil(_num(x)),
    "factorial": _fact, "fact": _fact, "comb": lambda n, k: math.comb(int(n), int(k)), "perm": lambda n, k: math.perm(int(n), int(k)),
    "gcd": lambda *a: math.gcd(*[int(x) for x in a]), "lcm": lambda *a: math.lcm(*[int(x) for x in a]),
    "fib": _fib, "isprime": _isprime, "factor": _factor, "divisors": _divisors,
    "sin": lambda x: math.sin(float(x)), "cos": lambda x: math.cos(float(x)), "tan": lambda x: math.tan(float(x)),
    "asin": lambda x: math.asin(float(x)), "acos": lambda x: math.acos(float(x)), "atan": lambda x: math.atan(float(x)),
    "atan2": lambda y, x: math.atan2(float(y), float(x)),
    "sinh": lambda x: math.sinh(float(x)), "cosh": lambda x: math.cosh(float(x)), "tanh": lambda x: math.tanh(float(x)),
    "ln": _ln, "log": _ln, "log10": lambda x: _ln(x, 10), "log2": lambda x: _ln(x, 2), "exp": lambda x: _dec(x).exp(),
    "deg": lambda x: math.degrees(float(x)), "rad": lambda x: math.radians(float(x)),
    "min": lambda *a: min(_seq(a)), "max": lambda *a: max(_seq(a)), "sum": lambda *a: _norm(sum(Fraction(v) if isinstance(v, (int, Fraction)) else v for v in _seq(a))),
    "mean": lambda *a: statistics.fmean(float(v) for v in _seq(a)), "median": lambda *a: statistics.median(_seq(a)),
    "stdev": lambda *a: statistics.stdev(float(v) for v in _seq(a)), "powmod": lambda a, b, m: pow(int(a), int(b), int(m)),
}
_PI = Decimal("3.14159265358979323846264338327950288419716939937510582097494459")
_E = Decimal("2.71828182845904523536028747135266249775724709369995957496696763")
CONSTS = {"pi": _PI, "e": _E, "tau": 2 * _PI, "inf": math.inf, "phi": (1 + Decimal(5).sqrt()) / 2}

BIN = {ast.Add: lambda a, b: _norm(_num(a) + _num(b)) if not isinstance(a, Decimal) and not isinstance(b, Decimal) else _dec(a) + _dec(b),
       ast.Sub: lambda a, b: _norm(_num(a) - _num(b)) if not isinstance(a, Decimal) and not isinstance(b, Decimal) else _dec(a) - _dec(b),
       ast.Mult: lambda a, b: _guard(_num(a) * _num(b)) if not isinstance(a, Decimal) and not isinstance(b, Decimal) else _dec(a) * _dec(b),
       ast.Div: lambda a, b: _div(a, b) if not isinstance(a, Decimal) and not isinstance(b, Decimal) else _dec(a) / _dec(b),
       ast.Pow: _pow, ast.Mod: lambda a, b: _num(a) % _num(b) if _num(b) != 0 else (_ for _ in ()).throw(CalcError("ділення на нуль")),
       ast.FloorDiv: lambda a, b: _num(a) // _num(b) if _num(b) != 0 else (_ for _ in ()).throw(CalcError("ділення на нуль"))}


class _Eval:
    def __init__(self):
        self.vars = {}

    def ev(self, n):
        if isinstance(n, ast.Expression):
            return self.ev(n.body)
        if isinstance(n, ast.Constant):
            if isinstance(n.value, bool) or not isinstance(n.value, (int, float, complex)):
                raise CalcError("недопустиме значення")
            v = n.value
            return Fraction(repr(v)) if isinstance(v, float) and math.isfinite(v) and len(repr(v)) < 40 and "e" not in repr(v) else v
        if isinstance(n, ast.BinOp):
            op = BIN.get(type(n.op))
            if op is None:
                raise CalcError("оператор не підтримується")
            return _guard(op(self.ev(n.left), self.ev(n.right)))
        if isinstance(n, ast.UnaryOp):
            v = self.ev(n.operand)
            if isinstance(n.op, ast.USub):
                return -v
            if isinstance(n.op, ast.UAdd):
                return v
            raise CalcError("оператор не підтримується")
        if isinstance(n, ast.Name):
            k = n.id
            if k in self.vars:
                return self.vars[k]
            if k in CONSTS:
                return CONSTS[k]
            raise CalcError(f"невідоме ім'я: {k}")
        if isinstance(n, (ast.List, ast.Tuple)):
            return [self.ev(x) for x in n.elts]
        if isinstance(n, ast.Call):
            if not isinstance(n.func, ast.Name) or n.func.id not in FUNCS or n.keywords:
                raise CalcError("невідома функція")
            return _guard(FUNCS[n.func.id](*[self.ev(a) for a in n.args]))
        raise CalcError("конструкція не підтримується")


def _prep(src: str) -> str:
    s = src.strip()
    s = s.replace("×", "*").replace("÷", "/").replace("−", "-").replace("–", "-").replace("^", "**").replace("√", "sqrt")
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)                       # 1,000,000 → 1000000
    s = re.sub(r"(?<=\d),(?=\d)", ".", s) if "(" not in s else s     # 3,14 → 3.14 (лише без викликів функцій)
    s = re.sub(r"(\d+(?:\.\d+)?)\s*%\s*(?:від|от|of)\s+", r"(\1/100)*", s, flags=re.I)
    s = re.sub(r"(?<![\d.*/(])(\d+(?:\.\d+)?)\s*([+\-])\s*(\d+(?:\.\d+)?)\s*%(?=\s*(?:$|\)))", r"\1*(1\2\3/100)", s)   # 100 - 15% = 85
    s = re.sub(r"(\d+(?:\.\d+)?)\s*%(?=\s*(?:$|[+\-*/)]))", r"(\1/100)", s)       # «15%» — відсоток; «7 % 3» — остача
    s = re.sub(r"(\d)\s*(?=[a-zA-Z_(])(?!e\d)", r"\1*", s)          # 2x → 2*x, 3(4+5) → 3*(4+5)
    s = re.sub(r"\)\s*(?=[\d(a-zA-Z_])", r")*", s)
    s = s.replace("**-", "**(-1)*") if False else s
    return s


def fmt(v, digits=30):
    """Людський вигляд: точне значення + наближення."""
    v = _norm(v)
    if isinstance(v, bool):
        return str(int(v))
    if isinstance(v, int):
        s = str(v)
        return s if len(s) <= 4000 else s[:60] + f"…({len(s)} цифр)…" + s[-20:]
    if isinstance(v, Fraction):
        approx = Decimal(v.numerator) / Decimal(v.denominator)
        return f"{v.numerator}/{v.denominator} ≈ {_trim(approx, digits)}"
    if isinstance(v, Decimal):
        return "≈ " + _trim(v, digits)
    if isinstance(v, float):
        return "≈ " + f"{v:.15g}"
    if isinstance(v, complex):
        return f"{v.real:.12g} + {v.imag:.12g}i"
    if isinstance(v, list):
        return "[" + ", ".join(fmt(x, digits) for x in v) + "]"
    return str(v)


def _trim(d: Decimal, digits):
    getcontext().prec = max(digits + 10, 30)
    q = Decimal(1).scaleb(-digits)
    try:
        s = format(d.quantize(q), "f")
    except Exception:
        s = format(d, ".30g")
    return s.rstrip("0").rstrip(".") if "." in s else s


# ───────────────────────── sympy (необов'язково)
SYMPY_FUNCS = ("solve", "dsolve", "diff", "integrate", "limit", "simplify", "expand", "factor", "series", "Matrix", "Eq", "sqrt", "sin", "cos",
               "tan", "asin", "acos", "atan", "exp", "log", "ln", "Rational", "oo", "pi", "E", "I", "symbols", "Function", "summation", "product",
               "binomial", "factorial", "gcd", "lcm", "det", "nsimplify", "N", "apart", "together", "cancel", "trigsimp", "Abs", "floor", "ceiling",
               "sinh", "cosh", "tanh", "atan2", "isprime", "factorint", "divisors", "primerange", "nextprime", "prevprime", "solveset", "linsolve",
               "roots", "poly", "Poly", "collect", "eye", "zeros", "ones", "diag", "Derivative", "Integral", "Sum")
_SYMPY_OK = (ast.Expression, ast.Call, ast.Name, ast.Load, ast.Constant, ast.BinOp, ast.UnaryOp, ast.Tuple, ast.List, ast.Dict,
             ast.Subscript, ast.Slice, ast.keyword, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod, ast.FloorDiv, ast.USub, ast.UAdd,
             ast.Compare, ast.Eq)


def _sympy_eval(expr: str):
    try:
        import sympy as sp
    except Exception:
        raise CalcError("для рівнянь і похідних встанови sympy: pip install sympy")
    tree = ast.parse(expr.replace("^", "**"), mode="eval")
    ns = {k: getattr(sp, k) for k in SYMPY_FUNCS if hasattr(sp, k)}
    ns["ln"] = sp.log
    for ch in "abcdefghijklmnopqrstuvwxyz":
        ns.setdefault(ch, sp.Symbol(ch))
    ns["pi"], ns["e"] = sp.pi, sp.E
    for node in ast.walk(tree):
        if not isinstance(node, _SYMPY_OK):
            raise CalcError("конструкція не підтримується")
        if isinstance(node, ast.Name) and node.id not in ns:
            raise CalcError(f"невідоме ім'я: {node.id}")
        if isinstance(node, ast.Call) and not isinstance(node.func, ast.Name):
            raise CalcError("невідома функція")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float, str, type(None))):
            raise CalcError("недопустиме значення")
    res = eval(compile(tree, "<calc>", "eval"), {"__builtins__": {}}, ns)       # безпечно: AST уже перевірено білим списком
    out = str(res)
    try:
        if hasattr(res, "is_number") and res.is_number and not res.is_Integer:
            out += "  ≈ " + str(sp.N(res, 30))
    except Exception:
        pass
    return out


SYMBOLIC_HINT = re.compile(r"\b(solve|dsolve|diff|integrate|limit|simplify|expand|factor|series|Matrix|Eq|solveset|linsolve|apart|summation|det)\s*\(")


def calculate(expression: str, digits: int = 30) -> str:
    """Головна функція. Кілька виразів — через «;» або новий рядок; присвоєння x = 5 допускаються."""
    src = str(expression or "").strip()
    if not src:
        raise CalcError("порожній вираз")
    if len(src) > 4000:
        raise CalcError("вираз надто довгий")
    m = re.fullmatch(r"\s*factor\(\s*(\d+)\s*\)\s*", src)
    if m:
        return _factor(int(m.group(1)))                       # розклад ЧИСЛА на прості (sympy-factor — для многочленів)
    if SYMBOLIC_HINT.search(src):
        return _sympy_eval(src)
    ev = _Eval()
    results = []
    for part in [p for p in re.split(r"[;\n]+", src) if p.strip()]:
        part = _prep(part.rstrip("=? "))
        try:
            tree = ast.parse(part, mode="exec")
        except SyntaxError:
            raise CalcError(f"не можу розібрати вираз: {part[:80]}")
        for stmt in tree.body:
            if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
                ev.vars[stmt.targets[0].id] = ev.ev(stmt.value)
                results.append(f"{stmt.targets[0].id} = {fmt(ev.vars[stmt.targets[0].id], digits)}")
            elif isinstance(stmt, ast.Expr):
                results.append(fmt(ev.ev(stmt.value), digits))
            else:
                raise CalcError("дозволені лише вирази й присвоєння")
    return "\n".join(results)


def safe_calculate(expression: str, digits: int = 30) -> str:
    """Те саме, але помилки повертаються рядком «ERROR: …» (для інструмента)."""
    try:
        return calculate(expression, digits)
    except CalcError as e:
        return f"ERROR: {e}"
    except (OverflowError, ValueError, ZeroDivisionError) as e:
        return f"ERROR: {e}"
    except RecursionError:
        return "ERROR: вираз надто глибокий"


_PLAIN = re.compile(r"^[\d\s+\-*/^().,%×÷−–√=?]+$")


def looks_like_math(text: str) -> bool:
    """Повідомлення — це просто вираз (напр. «12345*6789=»), і його можна порахувати без моделі."""
    t = str(text or "").strip()
    return bool(t) and bool(_PLAIN.match(t)) and bool(re.search(r"\d", t)) and bool(re.search(r"[+\-*/^×÷√%]", t.lstrip("-+")))
