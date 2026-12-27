"""Calculator: a safe expression parser with decimal arithmetic (no GTK, no eval).

    evaluate("0.1 + 0.2")      -> Decimal("0.3")
    format_number(Decimal(1) / 3)  -> "0.3333333333333333"

Grammar (lowest binding first):
    expr    = term { ("+" | "-") term }
    term    = unary { ("*" | "/" | implicit) unary }
    unary   = ("-" | "+") unary | power
    power   = postfix [ "^" unary ]            (right to left: 2^3^2 = 2^9)
    postfix = primary { "%" }
    primary = number | "(" expr ")" | "sqrt" "(" expr ")" | "√" primary | "ans"

A percentage after a plus or minus is a share of the left side: 200 + 10% is
220. On its own, 50% is 0.5.
"""
import locale
import re
from decimal import Context, Decimal, DivisionByZero, InvalidOperation, Overflow, ROUND_HALF_EVEN

CTX = Context(prec=40, rounding=ROUND_HALF_EVEN, Emax=999999, Emin=-999999)
DISPLAY_DIGITS = 16              # as Windows' Calculator shows (it works with more)
MAX_EXPONENT = 100000


class CalcError(Exception):
    """A sum that cannot be answered; the text is for the person."""


_OPS = {"+": "+", "-": "-", "−": "-", "*": "*", "×": "*", "x": "*", "X": "*",
        "/": "/", "÷": "/", ":": "/", "^": "^", "%": "%", "(": "(", ")": ")", "√": "sqrt"}


def decimal_mark():
    """The region's: "," or "." (the few others are read and written as ".")."""
    return "," if locale.localeconv()["decimal_point"] == "," else "."


def number(typed):
    """TYPED, digits with points and commas, as a plain number's text, or None. The other mark parts the thousands:
    1.000 and 1.234,50 where the comma is the decimal mark, 1,000 and 1,234.50 elsewhere. There a point that parts no
    thousands is a decimal point still (1.5; many a keyboard has no other); a comma elsewhere never is one."""
    mark = decimal_mark()
    other = "." if mark == "," else ","
    whole, _mark, rest = typed.partition(mark)
    if re.fullmatch(r"[1-9]\d{0,2}(?:%s\d{3})+" % re.escape(other), whole) and re.fullmatch(r"\d*", rest):
        return whole.replace(other, "") + "." + rest
    if mark == ",":
        typed = typed.replace(",", ".")
    return typed if re.fullmatch(r"\d+\.?\d*|\.\d+", typed) else None


def tokenize(text):
    """Return a list of (kind, value): ("num", Decimal), ("op", str), ("name", str)."""
    tokens = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif c.isdigit() or c in ".,":
            j = i
            while j < n and (text[j].isdigit() or text[j] in ".,"):
                j += 1
            chunk = number(text[i:j])
            if chunk is None:
                raise CalcError("Unexpected '%s'" % c if j == i + 1 else "Not a number: %s" % text[i:j])
            # an exponent such as 1e5 or 2.5E-3
            if j < n and text[j] in "eE" and j + 1 < n and (text[j + 1].isdigit() or (
                    text[j + 1] in "+-" and j + 2 < n and text[j + 2].isdigit())):
                k = j + 2
                while k < n and text[k].isdigit():
                    k += 1
                chunk += text[j:k]
                j = k
            try:
                tokens.append(("num", Decimal(chunk)))
            except InvalidOperation:
                raise CalcError("Not a number: %s" % text[i:j])
            i = j
        elif c == "π":
            tokens.append(("name", "pi"))
            i += 1
        elif c.isalpha() and c not in "xX" or (c in "xX" and i + 1 < n and text[i + 1].isalpha()):
            j = i
            while j < n and text[j].isalpha() and text[j] != "π":
                j += 1
            name = text[i:j].lower()
            if name in ("sqrt", "ans", "pi"):
                tokens.append(("name", name))
            else:
                raise CalcError("Unknown word: %s" % text[i:j])
            i = j
        elif c in _OPS:
            op = _OPS[c]
            tokens.append(("name", "sqrt") if op == "sqrt" else ("op", op))
            i += 1
        else:
            raise CalcError("Unexpected '%s'" % c)
    return tokens


PI = Decimal("3.14159265358979323846264338327950288419716939937510")


class _Parser:
    def __init__(self, tokens, ans, lenient):
        self.t = tokens
        self.i = 0
        self.ans = ans
        self.lenient = lenient       # a missing ")" at the end is closed for you

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else (None, None)

    def take(self):
        tok = self.peek()
        self.i += 1
        return tok

    def is_op(self, *ops):
        kind, val = self.peek()
        return kind == "op" and val in ops

    def parse(self):
        if not self.t:
            raise CalcError("Type a sum")
        value = self.expr()
        kind, val = self.peek()
        if kind is not None:
            if val == ")":
                raise CalcError("Unmatched ')'")
            raise CalcError("Unexpected '%s'" % val)
        return value

    def expr(self):
        left = self.term()
        while self.is_op("+", "-"):
            op = self.take()[1]
            right, is_percent = self.term_percent()
            if is_percent:                       # 200 + 10%  ->  200 + 20
                right = CTX.multiply(left, right)
            left = CTX.add(left, right) if op == "+" else CTX.subtract(left, right)
        return left

    def term_percent(self):
        """A term; when it is just `number%`, give back the fraction and True."""
        start = self.i
        value = self.term()
        end = self.i
        toks = self.t[start:end]
        if len(toks) >= 2 and toks[-1] == ("op", "%") and self._is_simple_percent(toks):
            return value, True
        return value, False

    @staticmethod
    def _is_simple_percent(toks):
        return len(toks) == 2 and toks[0][0] == "num"

    def term(self):
        left = self.unary()
        while True:
            kind, val = self.peek()
            if kind == "op" and val in ("*", "/"):
                self.take()
                right = self.unary()
                if val == "*":
                    left = CTX.multiply(left, right)
                else:
                    if right == 0:
                        raise CalcError("Cannot divide by 0")
                    left = CTX.divide(left, right)
            elif (kind == "op" and val == "(") or (kind == "name"):
                # 2(3), 2pi, 3sqrt(4): multiply without a sign
                right = self.unary()
                left = CTX.multiply(left, right)
            else:
                return left

    def unary(self):
        if self.is_op("-"):
            self.take()
            return CTX.minus(self.unary())
        if self.is_op("+"):
            self.take()
            return self.unary()
        return self.power()

    def power(self):
        base = self.postfix()
        if self.is_op("^"):
            self.take()
            exp = self.unary()
            return self._pow(base, exp)
        return base

    @staticmethod
    def _pow(base, exp):
        if base == 0 and exp < 0:
            raise CalcError("Cannot divide by 0")
        if abs(exp) > MAX_EXPONENT:
            raise CalcError("The result is too large")
        try:
            if base < 0 and exp != exp.to_integral_value():
                raise CalcError("Not a real number")
            result = CTX.power(base, exp)
        except InvalidOperation:
            raise CalcError("Not a real number")
        except (Overflow, DivisionByZero):
            raise CalcError("The result is too large")
        return result

    def postfix(self):
        value = self.primary()
        while self.is_op("%"):
            self.take()
            value = CTX.divide(value, Decimal(100))
        return value

    def primary(self):
        kind, val = self.take()
        if kind == "num":
            return val
        if kind == "op" and val == "(":
            value = self.expr()
            if self.is_op(")"):
                self.take()
            elif not self.lenient:
                raise CalcError("Missing ')'")
            return value
        if kind == "name":
            if val == "ans":
                if self.ans is None:
                    raise CalcError("No previous answer yet")
                return Decimal(self.ans)
            if val == "pi":
                return PI
            if val == "sqrt":
                if self.is_op("("):
                    self.take()
                    arg = self.expr()
                    if self.is_op(")"):
                        self.take()
                    elif not self.lenient:
                        raise CalcError("Missing ')'")
                else:
                    arg = self.primary()
                if arg < 0:
                    raise CalcError("Cannot take the square root of a negative number")
                return CTX.sqrt(arg)
        if kind is None:
            raise CalcError("The sum is not finished")
        raise CalcError("Unexpected '%s'" % (val,))


def evaluate(text, ans=None, lenient=False):
    """Work out TEXT. ANS is the previous answer (Decimal or str) for the word
    `ans`. Raises CalcError."""
    tokens = tokenize(text)
    try:
        return _Parser(tokens, ans, lenient).parse()
    except DivisionByZero:
        raise CalcError("Cannot divide by 0")
    except Overflow:
        raise CalcError("The result is too large")
    except InvalidOperation:
        raise CalcError("That is not a valid sum")


def format_number(value, digits=DISPLAY_DIGITS):
    """A result as the display shows it: DIGITS significant digits, the
    region's decimal mark, no trailing zeros, a minus sign, exponent form only for very big or small."""
    value = Decimal(value)
    if value == 0:
        return "0"
    rounded = Context(prec=digits, rounding=ROUND_HALF_EVEN, Emax=999999, Emin=-999999).plus(value)
    exp10 = rounded.adjusted()
    if exp10 >= digits or exp10 <= -10:
        mant = rounded.scaleb(-exp10)
        mant_text = format(mant.normalize(), "f")
        sign = "+" if exp10 > 0 else "-"
        return "%sE%s%d" % (mant_text.replace(".", decimal_mark()), sign, abs(exp10))
    text = format(rounded, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text.replace(".", decimal_mark())


def to_display(expr):
    """Make an expression pretty for the display: * and / as × and ÷."""
    return (expr.replace("*", "×").replace("/", "÷").replace("-", "−")
            .replace("sqrt", "√"))
