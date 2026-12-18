"""Calculations inside the real Windows Calculator.

1. expression("25 percent of 800") turns the words into a sum. Python only understands and checks it.
2. WindowsCalculator presses the buttons of the Calculator app and reads the number on its display.
Sera speaks only what the display shows. When the display cannot be read, she says so and gives no answer of her own.
"""
import ast
import math
import operator
import re
import subprocess
import time


class CalculatorError(Exception):
    """A problem in words that Sera can say."""


# ------------------------------------------------------------ from words to a sum
_ONES = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_BIG = {"thousand": 1000, "lakh": 100000, "lakhs": 100000, "million": 10 ** 6, "crore": 10 ** 7, "crores": 10 ** 7, "billion": 10 ** 9}
_NUMBER_WORDS = {*_ONES, *_TENS, *_BIG, "hundred"}


def words_to_digits(text):
    """"two hundred and fifty point five" becomes "250.5". Digits stay as they are."""
    out, total, part, open_, tokens = [], 0, 0, False, re.findall(r"\d+(?:\.\d+)?|[^\W\d_]+|[^\w\s]|_", text)
    last = ""

    def finish():
        nonlocal total, part, open_
        if open_:
            out.append(_plain(total + part))
        total, part, open_ = 0, 0, False
    for i, word in enumerate(tokens):
        following = tokens[i + 1] if i + 1 < len(tokens) else ""
        if re.fullmatch(r"\d+", word) and not open_ and following in {"hundred", *_BIG}:
            part, open_ = int(word), True
        elif word in _ONES and not (open_ and (last in _ONES or last in _TENS and _ONES[word] > 9)):
            part, open_ = part + _ONES[word], True
        elif word in _TENS and not (open_ and (last in _ONES or last in _TENS)):
            part, open_ = part + _TENS[word], True
        elif word == "hundred" and open_:
            part *= 100
        elif word in _BIG and open_:
            total, part = total + part * _BIG[word], 0
        elif word == "and" and open_ and last in {"hundred", *_BIG} and (following in _ONES or following in _TENS):
            continue
        else:
            finish()
            if word in _ONES or word in _TENS:
                part, open_ = (_ONES.get(word) if word in _ONES else _TENS[word]), True
            else:
                out.append(word)
        last = word
    finish()
    joined = " ".join(out)
    # "3 point 1 4" is 3.14
    return re.sub(r"(\d+) point ((?:\d+ ?)+)", lambda m: m.group(1) + "." + m.group(2).replace(" ", "") + (" " if m.group(2).endswith(" ") else ""), joined).strip()


def numbers_in(text):
    """The numbers of a sentence as a sorted list, to compare two versions of it."""
    return sorted(float(n) for n in re.findall(r"\d+(?:\.\d+)?", words_to_digits(re.sub(r"(?<=\d),(?=\d)", "", text.lower()))))


def safe_calculate(expression):
    binary = {
        ast.Add: operator.add, ast.Sub: operator.sub,
        ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
        ast.Pow: operator.pow,
    }
    functions = {
        # Angles are in degrees, like in the Windows Calculator: sin(30) is 0.5
        "sqrt": math.sqrt,
        "sin": lambda x: round(math.sin(math.radians(x)), 14),
        "cos": lambda x: round(math.cos(math.radians(x)), 14),
        "tan": lambda x: round(math.tan(math.radians(x)), 14) if x % 180 != 90 else math.inf,
        "log": math.log10, "ln": math.log,
        "factorial": lambda x: math.factorial(int(x)) if x == int(x) and 0 <= x <= 170 else math.inf, "abs": abs, "round": round,
    }
    constants = {"pi": math.pi, "e": math.e}

    def visit(node):
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                return node.value
            raise ValueError("Invalid number")
        if isinstance(node, ast.Name):
            if node.id in constants:
                return constants[node.id]
            raise ValueError("Unknown constant")
        if isinstance(node, ast.BinOp):
            fn = binary.get(type(node.op))
            if fn is None:
                raise ValueError("Unsupported operator")
            left, right = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Pow) and (abs(right) > 300 or abs(left) > 1e6):
                raise ValueError("Power is too large")
            return fn(left, right)
        if isinstance(node, ast.UnaryOp):
            value = visit(node.operand)
            if isinstance(node.op, ast.USub):
                return -value
            if isinstance(node.op, ast.UAdd):
                return value
            raise ValueError("Unsupported unary operator")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            fn = functions.get(node.func.id)
            if fn is None or node.keywords:
                raise ValueError("Unsupported function")
            return fn(*(visit(arg) for arg in node.args))
        raise ValueError("Invalid mathematical expression")

    result = visit(ast.parse(expression, mode="eval"))
    if isinstance(result, complex) or not math.isfinite(result):
        raise ValueError("Result is outside the supported range")
    return result


_ASK = r"^(?:(?:please|now|then|and|sera|can you|just)\s+)*(?:(?:calculate|compute|work out|evaluate|solve|find|tell me|what is|what's|whats|how much is|how many is|do)\s+)*(?:the (?:value|result|answer) of\s+)?(?:this\s+)?"
_N = r"(\d+(?:\.\d+)?)"
_MATH_WORD = re.compile(
    r"\b(?:plus|minus|times|multipl\w+|divid\w+|subtract\w*|percent|percentage|square root|cube root|root of|square of|cube of|squared|cubed?|factorial|average of|sum of|product of|"
    r"difference between|modulo|mod|remainder|power|raised? to|discount|sin|sine|cos|cosine|tan|log|ln|sqrt)\b|\badd\b|[%√]")


def looks_like_math(text):
    """Is this a calculation? "How many times should I study" and "a blog about log cabins" are not."""
    t = words_to_digits(re.sub(r"(?<=\d),(?=\d)", "", text.lower()))
    if not re.search(r"\d|\bpi\b", t):
        return False
    if re.search(r"\d\s*\)?\s*(?:[+*/^×÷x-]|into|by|upon|over|power|raised? to)\s*\(?\s*-?\d", t) and (
            re.match(r"^(?:please |now |then )*(?:calculate|compute|what is|what's|how much is|solve|evaluate|work out|multiply|divide|add|subtract|[-(\d])", t)):
        return True
    return bool(_MATH_WORD.search(t)) and (len(re.findall(r"\d+(?:\.\d+)?", t)) > 1 or bool(re.search(r"root|square|cube|factorial|sin|cos|tan|log|ln|percent", t)) or bool(re.match(r"calculate|compute", t)))


def expression(text):
    """(sum for Python, words for the answer), without the internet. (None, "") when the words are not a clear sum."""
    t = words_to_digits(re.sub(r"(?<=\d),(?=\d)", "", text.lower().strip(" .?!")))
    t = re.sub(_ASK, "", t)
    t = re.sub(r"\b(?:in|on|using|with) (?:the |windows |my )*calculator\b", "", t)
    t = re.sub(r"\s*(?:%|\bper ?cent(?:age)?\b)", " percent", t)
    t = re.sub(r"\s+", " ", t).strip(" ,=")
    t = re.sub(r" (?:equals?|is equal to|is how much|is)$", "", t)
    said = t
    for pattern, sum_, words in (
            (rf"(?:a |the )?{_N} percent (?:discount|off)(?: (?:on|of|for|from))? (?:rupees |rs )?{_N}(?: rupees)?", "{1}-{1}*{0}/100", "{1} after a {0} percent discount"),
            (rf"{_N} (?:rupees )?(?:with|after|minus|less)(?: a)? {_N} percent(?: discount| off)?", "{0}-{0}*{1}/100", "{0} minus {1} percent"),
            (rf"(?:decrease|reduce) {_N} by {_N} percent", "{0}-{0}*{1}/100", "{0} minus {1} percent"),
            (rf"{_N} plus {_N} percent(?: gst| tax)?|increase {_N} by {_N} percent", "{0}+{0}*{1}/100", "{0} plus {1} percent"),
            (rf"add {_N} percent(?: gst| tax)? to {_N}", "{1}+{1}*{0}/100", "{1} plus {0} percent")):
        match = re.fullmatch(pattern, t)
        if match:
            values = [g for g in match.groups() if g]
            return sum_.format(*values), words.format(*values)
    t = re.sub(r"\b(?:open|left) (?:bracket|parenthesis)\b|\b(?:bracket|brackets) open\b", "(", t)
    t = re.sub(r"\bclosed? (?:bracket|parenthesis)\b|\bright (?:bracket|parenthesis)\b|\b(?:bracket|brackets) closed?\b", ")", t)
    t = re.sub(r"\b(?:negative|minus) (?=\d)", lambda m: "-" if not re.search(r"[\d)]\s*$", t[:m.start()]) else m.group(), t)
    inner = r"(\([^()]*\)|-?\d+(?:\.\d+)?)"
    t = re.sub(rf"(?:the )?cube root (?:of )?{inner}", r"(\1**(1/3))", t)
    t = re.sub(rf"(?:the )?(?:(?:square )?root|sqrt|√) ?(?:of )?{inner}", r"sqrt(\1)", t)
    t = re.sub(rf"\b(sin|cos|tan|log|ln)(?:e| of)* {inner}(?: degrees?)?", r"\1(\2)", t)
    t = re.sub(rf"(?:the )?factorial (?:of )?{_N}", r"factorial(\1)", t)
    t = re.sub(rf"{_N} factorial\b", r"factorial(\1)", t)
    t = re.sub(rf"(?:the )?square of {inner}", r"\1**2", t)
    t = re.sub(rf"(?:the )?cube of {inner}", r"\1**3", t)
    t = re.sub(rf"{inner} squared?\b", r"\1**2", t)
    t = re.sub(rf"{inner} cubed?\b", r"\1**3", t)
    t = re.sub(rf"{_N} percent of {inner}", r"(\1/100*\2)", t)
    t = re.sub(rf"{_N} percent\b", r"(\1/100)", t)
    for name, sign in (("sum", "+"), ("product", "*"), ("difference", "-")):
        t = re.sub(rf"(?:the )?{name} (?:of|between) {_N} and {_N}", rf"(\1{sign}\2)", t)
    match = re.fullmatch(rf"(?:the )?average of ({_N}(?:(?:,| and|, and)? {_N})+)", t)
    if match:
        values = re.findall(r"\d+(?:\.\d+)?", match.group(1))
        t = f"({'+'.join(values)})/{len(values)}"
    t = re.sub(rf"^add {_N} (?:and|to|with|plus) {_N}", r"\1+\2", t)
    t = re.sub(rf"^subtract {_N} from {_N}", r"\2-\1", t)
    t = re.sub(rf"^(?:multiply|into) {_N} (?:and|by|with|into|times) {_N}", r"\1*\2", t)
    t = re.sub(rf"^divide {_N} (?:by|with) {_N}", r"\1/\2", t)
    t = re.sub(r"\b(?:to the power(?: of)?|raised? to(?: the power(?: of)?)?|power(?: of)?)(?= ?[-(\d])|\^", "**", t)
    t = re.sub(r"\b(?:multiplied by|multiply by|multiply|multiplied|times|into)\b|×|(?<=[\d)]) ?x ?(?=[\d(s])", "*", t)
    t = re.sub(r"\b(?:divided by|divide by|divided|upon|over|by)\b|÷", "/", t)
    t = re.sub(r"\b(?:modulo|mod)\b", "%", t)
    t = re.sub(r"\bplus\b", "+", t)
    t = re.sub(r"\bminus\b|−|–", "-", t)
    t = re.sub(r"\s+", " ", t).strip()
    if not re.fullmatch(r"(?:[0-9\s.+*/()%\-]|sqrt|sin|cos|tan|log|ln|factorial|pi)+", t) or not re.search(r"\d|pi", t) or re.search(r"\d \d|\) ?\d|\d ?\(", t):
        return None, ""
    try:
        tree = ast.parse(t, mode="eval")
    except (SyntaxError, ValueError):
        return None, ""
    if isinstance(tree.body, ast.Constant):
        return None, ""                         # only one number: nothing to calculate
    return t, _words(said)


def _words(said):
    """The spoken sum without signs, so that the voice reads it well."""
    for sign, word in (("+", "plus"), ("*", "times"), ("×", "times"), ("/", "divided by"), ("÷", "divided by"), ("^", "to the power of"), ("√", "the square root of "), ("(", "("), (" - ", " minus ")):
        said = said.replace(sign, f" {word} " if word != "(" else sign)
    said = re.sub(r"(?<=\d)\s*-\s*(?=\d)", " minus ", said)
    said = re.sub(r"(?<=\d) x (?=\d)", " times ", said)
    return re.sub(r"\s+", " ", said).strip()


def in_words(sum_):
    """A sum that the AI wrote, in words: "(5+3)*2" becomes "( 5 plus 3 ) times 2"."""
    t = sum_.replace("**", " to the power of ").replace("sqrt", "the square root of ")
    return _words(t.replace("-", " minus "))


def _plain(value):
    """A number without exponent and without a useless .0"""
    if isinstance(value, int) or float(value).is_integer() and abs(value) < 1e15:
        return str(int(value))
    return f"{value:.10f}".rstrip("0").rstrip(".") if 1e-9 < abs(value) < 1e15 else repr(value)


# ------------------------------------------------------------ from the sum to the buttons
_SIGNS = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Pow: "y", ast.Mod: "%"}
_FUNCTIONS = {"sqrt": "@", "sin": "s", "cos": "o", "tan": "t", "log": "l", "ln": "n", "factorial": "!"}
# The same names as keys on the keyboard. The names of the buttons are the ones that Windows gives them in every language.
BUTTONS = {**{str(i): f"num{i}Button" for i in range(10)}, ".": "decimalSeparatorButton", "+": "plusButton", "-": "minusButton", "*": "multiplyButton", "/": "divideButton",
           "=": "equalButton", "(": "openParenthesisButton", ")": "closeParenthesisButton", "f9": "negateButton", "@": "squareRootButton", "y": "powerButton", "%": "modButton",
           "!": "factorialButton", "l": "logBase10Button", "n": "logBaseEButton", "p": "piButton"}
MEMORY = {"store": "memButton", "recall": "MemRecall", "add": "MemPlus", "subtract": "MemMinus", "clear": "ClearMemoryButton"}


def calculator_keys(node, inner=False):
    """Turn a sum into key presses for the Calculator in Scientific mode."""
    if isinstance(node, str):
        node = ast.parse(node, mode="eval")
    if isinstance(node, ast.Expression):
        return calculator_keys(node.body)
    if isinstance(node, ast.Constant):
        return list(_plain(node.value))
    if isinstance(node, ast.Name) and node.id == "pi":
        return ["p"]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return calculator_keys(node.operand, True) + ["f9"]
    if isinstance(node, ast.Call) and node.func.id in _FUNCTIONS:
        return calculator_keys(node.args[0], True) + [_FUNCTIONS[node.func.id]]
    if isinstance(node, ast.BinOp) and type(node.op) in _SIGNS:
        keys = calculator_keys(node.left, True) + [_SIGNS[type(node.op)]] + calculator_keys(node.right, True)
        return ["(", *keys, ")"] if inner else keys
    raise ValueError("Calculator has no key for this.")


class CalculatorScreen:
    """The only part that touches Windows. The tests use a copy without Windows."""
    def find(self):
        """The window of the Calculator, also when it is minimized. 0 when it is closed."""
        import ctypes
        import win32gui
        found = []

        def look(hwnd, _):
            if win32gui.IsWindowVisible(hwnd) and win32gui.GetWindowText(hwnd).strip().lower() in ("calculator", "कैलकुलेटर", "కాలిక్యులేటర్", "ಕ್ಯಾಲ್ಕುಲೇಟರ್") and win32gui.GetClassName(hwnd) in ("ApplicationFrameWindow", "CalcFrame", "WinUIDesktopWin32WindowClass"):
                hidden = ctypes.c_int(0)            # Windows keeps invisible rests of closed apps
                ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(hidden), 4)
                if not hidden.value or win32gui.IsIconic(hwnd):
                    found.append(hwnd)
            return True
        win32gui.EnumWindows(look, None)
        return found[0] if found else 0

    def start(self):
        subprocess.Popen(["calc.exe"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def front(self, hwnd):
        import sera_windows
        return sera_windows.to_front(hwnd)

    def controls(self, hwnd):
        """Automation name -> control."""
        from pywinauto import Desktop
        out = {}
        for control in Desktop(backend="uia").window(handle=hwnd).wrapper_object().descendants():
            name = control.element_info.automation_id
            if name:
                out.setdefault(name, control)
        return out

    def press(self, control):
        from pywinauto.uia_defines import get_elem_interface
        for pattern, action in (("Invoke", "Invoke"), ("SelectionItem", "Select"), ("Toggle", "Toggle")):
            try:
                getattr(get_elem_interface(control.element_info.element, pattern), action)()
                return
            except Exception:
                continue
        control.click_input()

    def text(self, control):
        return control.element_info.name or ""

    def keys(self, *names):
        import pyautogui
        for name in names:
            if isinstance(name, tuple):
                pyautogui.hotkey(*name)
            elif len(name) > 1:
                pyautogui.press(name)
            else:
                pyautogui.write(name)
            time.sleep(0.05)

    def close(self, hwnd):
        import win32con
        import win32gui
        win32gui.PostMessage(hwnd, win32con.WM_CLOSE, 0, 0)


class WindowsCalculator:
    def __init__(self, screen=None):
        self.screen = screen or CalculatorScreen()
        self.how = ""                               # "buttons" or "keyboard", for the test report
        self.hwnd, self._controls = 0, {}

    # -------------------------------------------------- window
    def _wait(self, check, seconds, step=0.15):
        end = time.monotonic() + seconds
        while True:
            value = check()
            if value or time.monotonic() > end:
                return value
            time.sleep(step)

    def open(self):
        """Use the Calculator that is open, or start it. True when its window is there."""
        self.hwnd = self.screen.find()
        if not self.hwnd:
            self.screen.start()
            self.hwnd = self._wait(self.screen.find, 12, 0.3)
            if not self.hwnd:
                raise CalculatorError("Windows Calculator did not open.")
            time.sleep(0.6)                         # the buttons appear a moment later
        self.screen.front(self.hwnd)
        self._read_controls(6)
        return True

    def is_open(self):
        return bool(self.screen.find())

    def _read_controls(self, seconds=2):
        def look():
            try:
                self._controls = self.screen.controls(self.hwnd)
            except Exception as error:
                print("[Calculator] The buttons cannot be read:", repr(error)[:120])
                self._controls = {}
            return "CalculatorResults" in self._controls
        return self._wait(look, seconds, 0.3)

    def _need(self):
        self.hwnd = self.screen.find()
        if not self.hwnd:
            raise CalculatorError("Calculator is not open.")
        self.screen.front(self.hwnd)
        if not self._read_controls():
            raise CalculatorError("I cannot read the Calculator window.")

    def _scientific(self):
        """Scientific mode knows brackets, and there 2 + 3 * 4 is 14."""
        if "openParenthesisButton" in self._controls and "powerButton" in self._controls:
            return True
        if self.screen.front(self.hwnd):
            self.screen.keys(("alt", "2"))
            time.sleep(0.5)
            self._read_controls()
        if "openParenthesisButton" not in self._controls and "TogglePaneButton" in self._controls:
            self.screen.press(self._controls["TogglePaneButton"])
            time.sleep(0.5)
            self._read_controls()
            if "Scientific" in self._controls:
                self.screen.press(self._controls["Scientific"])
                time.sleep(0.5)
                self._read_controls()
        return "openParenthesisButton" in self._controls

    # -------------------------------------------------- display
    def display(self):
        """The text of the display without "Display is"."""
        try:
            text = self.screen.text(self._controls["CalculatorResults"])
        except KeyError:
            return ""
        except Exception:
            if not self._read_controls():
                return ""
            text = self.screen.text(self._controls["CalculatorResults"])
        return re.sub(r"^\s*display is\s*", "", text, flags=re.I).strip()

    @staticmethod
    def number(text):
        """The display as a number, or None for a message such as "Cannot divide by zero"."""
        try:
            return float(re.sub(r"[,\s\u00a0\u202f]", "", text.lower().replace("minus ", "-").replace("−", "-")))
        except ValueError:
            return None

    @classmethod
    def spoken(cls, text):
        """The displayed number as Sera says it."""
        value = cls.number(text)
        digits = re.sub(r"[,\s\u00a0\u202f]", "", text.lower().replace("minus ", "-").replace("−", "-"))
        if re.fullmatch(r"-?\d{1,18}", digits):
            return digits
        return _plain(round(value, 8)) if abs(value) >= 1e-6 or value == 0 else digits

    # -------------------------------------------------- pressing
    def _press_all(self, keys):
        """With the buttons of the window. False before anything was pressed when a button is missing."""
        buttons = [self._controls.get(BUTTONS.get(k, "")) for k in keys]
        if not all(buttons):
            return False
        for button in buttons:
            self.screen.press(button)
        self.how = "buttons"
        return True

    def _type_all(self, keys):
        """With the keyboard, only while Calculator is in front."""
        if not self.screen.front(self.hwnd):
            raise CalculatorError("I could not bring Calculator to the front, so I typed nothing.")
        self.screen.keys("f3", *keys)               # f3: degrees. "=" and never Enter: Enter presses the selected button
        self.how = "keyboard"

    def clear(self):
        self._need()
        self._clear()
        if not self._wait(lambda: self.number(self.display()) == 0, 2):
            raise CalculatorError("Calculator did not clear its display.")

    def _clear(self):
        for _ in range(2):
            button = self._controls.get("clearButton") or self._controls.get("clearEntryButton")
            if button is not None:
                self.screen.press(button)
            elif self.screen.front(self.hwnd):
                self.screen.keys("esc")
            self._read_controls(1)                  # C and CE change places

    def calculate(self, sum_, expected):
        """Work it out in the Calculator. Returns the text of its display.

        expected: the result of Python, only to check the display. None: the Calculator should show an error.
        """
        keys = calculator_keys(sum_)
        self.open()
        scientific = self._scientific()
        if not scientific and (set(keys) - set("0123456789.=") - {"f9"}) and len([k for k in keys if k in "+-*/"]) != 1:
            raise CalculatorError("Calculator did not switch to the scientific mode, so I did not start.")
        self._clear()
        ways = [self._press_all, self._type_all]
        for way in ways:
            try:
                if way([*keys, "="]) is False:
                    continue
            except CalculatorError:
                raise
            except Exception as error:
                print("[Calculator] The buttons did not work:", repr(error)[:120])
                self._read_controls()
                self._clear()
                continue
            shown = self._result(expected)
            if shown is not None:
                return shown
            if way is self._press_all:              # nothing is lost: the same sum once more with the keyboard
                print("[Calculator Display]:", self.display(), "expected", expected)
                self._read_controls()
                self._clear()
        shown = self.display()
        if shown:
            raise CalculatorError(f"Calculator shows {shown}, but that does not fit your calculation. Please say it again.")
        raise CalculatorError("I cannot read the display of Calculator, so I do not give you an answer.")

    def _result(self, expected):
        def good():
            text = self.display()
            value = self.number(text)
            if expected is None:
                return text if text and value is None else None
            return text if value is not None and math.isclose(value, expected, rel_tol=1e-7, abs_tol=1e-9) else None
        return self._wait(good, 2.5)

    def go_on(self, sign, number):
        """ "plus 100" after a result: the Calculator goes on with the number on its display."""
        self._need()
        before = self.number(self.display())
        if before is None:
            raise CalculatorError("There is no number on the display.")
        expected = None if sign == "/" and number == 0 else {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}[sign](before, number)
        keys = [sign, *_plain(number), "="]
        if not self._press_all(keys):
            self._type_all(keys)
        shown = self._result(expected)
        if shown is None:
            raise CalculatorError(f"Calculator shows {self.display() or 'nothing'}, but that does not fit your calculation.")
        return self.spoken(str(before)) if not float(before).is_integer() else _plain(before), shown

    # -------------------------------------------------- other buttons
    def result(self):
        self._need()
        text = self.display()
        if not text:
            raise CalculatorError("I cannot read the display of Calculator.")
        return text

    def backspace(self):
        self._need()
        before = self.display()
        if "backSpaceButton" in self._controls:
            self.screen.press(self._controls["backSpaceButton"])
        elif self.screen.front(self.hwnd):
            self.screen.keys("backspace")
        if not self._wait(lambda: self.display() != before, 1.2):
            raise CalculatorError("Calculator does not delete single digits of a finished result.")
        return self.display()

    def memory(self, what):
        self._need()
        button = self._controls.get(MEMORY[what])
        if button is None:
            raise CalculatorError("The memory buttons are not visible in Calculator.")
        if not getattr(getattr(button, "element_info", None), "enabled", True):
            raise CalculatorError("The memory of Calculator is empty.")
        self.screen.press(button)
        time.sleep(0.3)
        return self.display()

    def close(self):
        hwnd = self.screen.find()
        if not hwnd:
            raise CalculatorError("Calculator is not open.")
        self.screen.close(hwnd)
        if not self._wait(lambda: not self.screen.find(), 5, 0.25):
            raise CalculatorError("Calculator did not close.")
