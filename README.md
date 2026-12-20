# Tool Calling Loop

A small, runnable demo of the tool calling loop in Python: a model asks for a tool, your code validates the request, runs the tool, and sends the result back.

The model here is a deterministic, rule-based **mock**, clearly labelled in the code and in every run. There is no API key and no network call. That is deliberate: the loop, the validation, and the failure handling are the lesson, and they behave the same on every run.

## Run it

```bash
pip install -r requirements.txt
python3 demo.py
```

The demo itself uses only the Python standard library. Matplotlib is needed only to draw `results.png`.

## What it shows

- A JSON-schema-like spec per tool, with required fields, types, and `enum` values.
- A validator written from scratch that rejects bad calls with a readable error.
- Three tools: `calculator`, `unit_converter`, and `weather_stub` (fixed fake data, labelled stub in the output).
- Four scenarios: a valid call, an invalid call that is rejected and then retried correctly, a weather stub call, and a deliberately endless loop stopped by a `max_steps=5` guard.
- A printed trace table for every scenario: step, actor or event, detail, outcome.

## Real output

From an actual run of `python3 demo.py`:

```text
NOTE: the model in this demo is a rule-based MOCK, not a real language model.

=== Invalid call, retry ===
step | actor/event        | detail                                                            | outcome
------------------------------------------------------------------------------------------------------------
0    | user               | Convert 10 km to miles.                                           | start
1    | mock model         | {"tool": "unit_converter", "arguments": {"value": "10",           | replied
     |                    | "from_unit": "km", "to_unit": "miles"}}                           |
1    | validator          | field 'value' must be a number, got "10"                          | rejected
2    | mock model         | {"tool": "unit_converter", "arguments": {"value": 10,             | replied
     |                    | "from_unit": "km", "to_unit": "miles"}}                           |
2    | tool:unit_converter| 6.214                                                             | ok
3    | mock model         | {"final_answer": "10 km is about 6.214 miles."}                   | replied
3    | agent              | 10 km is about 6.214 miles.                                       | final answer

=== Summary ===
Valid calculator       steps=2  outcome=answered
Invalid call, retry    steps=3  outcome=answered
Weather stub           steps=2  outcome=answered
Endless loop           steps=5  outcome=stopped by guard
```

## Screenshot

![Steps and outcomes for the four scenarios](results.png)

## Limits

- The mock model follows fixed rules. A real model chooses tools and arguments itself, and can fail in ways this mock does not: malformed JSON, the wrong tool, or a confident call with invented values that still pass validation.
- The validator covers required fields, basic types, and enums only. Real JSON Schema also supports nested objects, arrays, patterns, and numeric ranges.
- The weather tool returns fixed stub data for three made-up cities. It is not a forecast.
- There is no timeout, retry budget, or permission check on tools. A production loop needs all three, especially for tools that write data or spend money.

## Sources

- OpenAI, Function calling guide: https://platform.openai.com/docs/guides/function-calling
- Anthropic, Tool use documentation: https://docs.anthropic.com/en/docs/build-with-claude/tool-use
