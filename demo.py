"""Tool calling loop, end to end, with a MOCK model.

The "model" here is a few if statements (deterministic, rule based). It is NOT a
real language model. It needs no API key and no network. Everything around it
(JSON tool calls, validation, error feedback, the step limit) works the same way
it would around a real model.

Run:  python3 demo.py      (matplotlib is used only for the chart)
"""
import json
import os
import textwrap

MAX_STEPS = 5  # one step = one reply from the model

# ---------------------------------------------------------------- tools
UNITS = ["km", "miles", "kg", "lb", "celsius", "fahrenheit"]
CONVERSIONS = {
    ("km", "miles"): lambda v: v * 0.621371,
    ("miles", "km"): lambda v: v / 0.621371,
    ("kg", "lb"): lambda v: v * 2.204623,
    ("lb", "kg"): lambda v: v / 2.204623,
    ("celsius", "fahrenheit"): lambda v: v * 9 / 5 + 32,
    ("fahrenheit", "celsius"): lambda v: (v - 32) * 5 / 9,
}
# Made-up fixed data: this is a stub, not a real forecast.
WEATHER = {"Northport": (18, "cloudy"), "Sunvale": (31, "clear"), "Hillcrest": (9, "rain")}


def calculator(operation, a, b):
    if operation == "divide" and b == 0:
        raise ValueError("cannot divide by zero")
    if operation == "add":
        return a + b
    if operation == "subtract":
        return a - b
    if operation == "multiply":
        return a * b
    return a / b


def unit_converter(value, from_unit, to_unit):
    if (from_unit, to_unit) not in CONVERSIONS:
        # A rule that links two fields, so the schema alone cannot express it.
        raise ValueError(f"cannot convert {from_unit} to {to_unit}")
    return round(CONVERSIONS[(from_unit, to_unit)](value), 3)


def weather_stub(city):
    temp, sky = WEATHER[city]
    return {"source": "STUB (fixed fake data)", "city": city, "temp_c": temp, "sky": sky}


def schema(**properties):
    """Small helper: every listed field is required."""
    return {"required": list(properties), "properties": properties}


TOOLS = {
    "calculator": (calculator, schema(
        operation={"type": "string", "enum": ["add", "subtract", "multiply", "divide"]},
        a={"type": "number"}, b={"type": "number"})),
    "unit_converter": (unit_converter, schema(
        value={"type": "number"},
        from_unit={"type": "string", "enum": UNITS},
        to_unit={"type": "string", "enum": UNITS})),
    "weather_stub": (weather_stub, schema(
        city={"type": "string", "enum": list(WEATHER)})),
}


# ---------------------------------------------------------------- validator
def type_ok(value, expected):
    # In Python True is also an int, so booleans must be excluded by hand.
    if expected == "string":
        return isinstance(value, str)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return False


def validate(args, sch):
    """Return a list of readable error messages. An empty list means valid."""
    if not isinstance(args, dict):
        return ["arguments must be a JSON object"]
    errors = [f"missing required field '{n}'" for n in sch["required"] if n not in args]
    for name, value in args.items():
        rule = sch["properties"].get(name)
        if rule is None:
            errors.append(f"unknown field '{name}'")
        elif not type_ok(value, rule["type"]):
            errors.append(f"field '{name}' must be a {rule['type']}, got {json.dumps(value)}")
        elif "enum" in rule and value not in rule["enum"]:
            errors.append(f"field '{name}' must be one of {rule['enum']}, got {json.dumps(value)}")
    return errors


# ---------------------------------------------------------------- MOCK model
def call(tool, **arguments):
    return json.dumps({"tool": tool, "arguments": arguments})


def answer(text):
    return json.dumps({"final_answer": text})


def mock_model(task, history):
    """MOCK: picks a reply from fixed rules. history holds earlier results."""
    last = history[-1] if history else None
    if task == "multiply":
        if last is None:
            return call("calculator", operation="multiply", a=12, b=7)
        return answer(f"12 times 7 is {last['result']}.")
    if task == "convert":
        if last is None:  # deliberate mistake: a number sent as text
            return call("unit_converter", value="10", from_unit="km", to_unit="miles")
        if "error" in last:  # read the error message, then fix the call
            return call("unit_converter", value=10, from_unit="km", to_unit="miles")
        return answer(f"10 km is about {last['result']} miles.")
    if task == "weather":
        if last is None:
            return call("weather_stub", city="Sunvale")
        r = last["result"]
        return answer(f"STUB DATA, not a real forecast: {r['city']} is "
                      f"{r['temp_c']} C and {r['sky']}.")
    # task == "loop": never satisfied, asks for the same thing forever
    return call("weather_stub", city="Northport")


# ---------------------------------------------------------------- agent loop
def run_agent(task, question, max_steps=MAX_STEPS):
    """Return (trace rows, list of step kinds, final outcome)."""
    trace = [(0, "user", question, "start")]
    history, kinds = [], []
    for step in range(1, max_steps + 1):
        raw = mock_model(task, history)
        trace.append((step, "mock model", raw, "replied"))
        try:
            message = json.loads(raw)
        except json.JSONDecodeError as exc:
            history.append({"error": f"invalid JSON: {exc}"})
            trace.append((step, "validator", history[-1]["error"], "rejected"))
            kinds.append("rejected")
            continue

        if "final_answer" in message:
            trace.append((step, "agent", message["final_answer"], "final answer"))
            kinds.append("answer")
            return trace, kinds, "answered"

        name, args = message.get("tool"), message.get("arguments")
        if name not in TOOLS:
            errors = [f"unknown tool {name!r}"]
        else:
            errors = validate(args, TOOLS[name][1])
        if not errors:
            try:
                result = TOOLS[name][0](**args)
            except ValueError as exc:
                errors = [str(exc)]
        if errors:  # feed the error back so the model can correct itself
            history.append({"error": "; ".join(errors)})
            trace.append((step, "validator", history[-1]["error"], "rejected"))
            kinds.append("rejected")
        else:
            history.append({"result": result})
            trace.append((step, f"tool:{name}", json.dumps(result), "ok"))
            kinds.append("tool ok")

    trace.append((max_steps, "guard",
                  f"max_steps={max_steps} reached with no final answer. Loop stopped.",
                  "stopped"))
    return trace, kinds, "stopped by guard"


# ---------------------------------------------------------------- output
def print_trace(title, trace):
    print(f"\n=== {title} ===")
    print(f"{'step':<5}| {'actor/event':<19}| {'detail':<66}| outcome")
    print("-" * 108)
    for step, actor, detail, outcome in trace:
        lines = textwrap.wrap(detail, 64) or [""]
        print(f"{step:<5}| {actor:<19}| {lines[0]:<66}| {outcome}")
        for extra in lines[1:]:
            print(f"{'':<5}| {'':<19}| {extra:<66}|")


def draw_chart(results, path):
    import matplotlib
    matplotlib.use("Agg")  # draw to a file, no window needed
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch

    bg, gold, text, grey = "#111111", "#d4af37", "#f2f2f2", "#8a8a8a"
    colors = {"tool ok": gold, "rejected": "#d9534f", "answer": "#f3e5ab"}
    labels = {"tool ok": "tool ok", "rejected": "rejected", "answer": "answer"}
    fig, ax = plt.subplots(figsize=(12.8, 7.2), dpi=100)
    fig.patch.set_facecolor(bg)
    ax.set_facecolor(bg)
    for row, (_, kinds, outcome) in enumerate(results):
        for i, kind in enumerate(kinds):
            # The thick background edge leaves a small gap between steps.
            ax.barh(row, 1, left=i, height=0.62, color=colors[kind], edgecolor=bg, linewidth=3)
            ax.text(i + 0.5, row, labels[kind], ha="center", va="center",
                    fontsize=14, color="white" if kind == "rejected" else bg)
        stopped = outcome != "answered"
        ax.text(len(kinds) + 0.12, row, "STOPPED by guard" if stopped else "answered",
                va="center", fontsize=16, fontweight="bold",
                color="#ff7b72" if stopped else gold)
    ax.axvline(MAX_STEPS, color=grey, linestyle="--", linewidth=1.5)
    ax.text(MAX_STEPS, -0.6, f"max_steps = {MAX_STEPS}", color=text, fontsize=13, ha="center")
    ax.set_yticks(range(len(results)), [r[0] for r in results], fontsize=16, color=text)
    ax.set_ylim(len(results) - 0.45, -0.85)  # first scenario on top
    ax.set_xlim(0, MAX_STEPS + 1.9)  # room for the outcome text
    ax.set_xticks(range(MAX_STEPS + 1))
    ax.tick_params(colors=text, labelsize=14, length=0)
    ax.set_xlabel("model steps used", color=text, fontsize=16)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_title("Tool calling loop with a MOCK model: steps and outcomes",
                 color=gold, fontsize=22, pad=50)
    ax.legend(handles=[Patch(color=colors["tool ok"], label="valid tool call"),
                       Patch(color=colors["rejected"], label="rejected by validator"),
                       Patch(color=colors["answer"], label="final answer")],
              loc="lower center", bbox_to_anchor=(0.45, 1.0), ncol=3,
              frameon=False, labelcolor=text, fontsize=14)
    fig.tight_layout()
    fig.savefig(path, facecolor=bg)
    plt.close(fig)


def main():
    scenarios = [
        ("Valid calculator", "multiply", "What is 12 times 7?"),
        ("Invalid call, retry", "convert", "Convert 10 km to miles."),
        ("Weather stub", "weather", "Weather in Sunvale?"),
        ("Endless loop", "loop", "Keep checking Northport weather."),
    ]
    print("NOTE: the model in this demo is a rule-based MOCK, not a real language model.")
    results = []
    for title, task, question in scenarios:
        trace, kinds, outcome = run_agent(task, question)
        print_trace(title, trace)
        results.append((title, kinds, outcome))

    print("\n=== Summary ===")
    for title, kinds, outcome in results:
        print(f"{title:<22} steps={len(kinds)}  outcome={outcome}")

    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results.png")
    draw_chart(results, path)
    print(f"\nChart saved to {path}")


if __name__ == "__main__":
    main()
