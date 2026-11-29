# Classifier: plugging in an LLM

For every task, the scheduler needs two answers: how long it takes, and whether you can do it at a computer or have to be somewhere. Labels and the built-in rules answer most tasks ([scheduling-rules.md](scheduling-rules.md)). An LLM is optional and gives better answers for the rest, such as "Sort out the insurance thing", where no rule has an opinion.

The scheduler does not talk to any model provider itself. You give it a command that takes a prompt and prints the model's reply. Any agent harness or LLM command-line tool with a one-shot mode works.

Task titles, descriptions and labels are sent to whatever model your command calls.

## Turning it on

```toml
[llm]
command = ["llm", "-m", "{model}", "{prompt}"]
model = "gpt-4o-mini"
```

With no `command`, no model is ever called. `TODOIST_AUTOSCHEDULER_LLM=0` in the environment skips the model for one run.

To check it works, run `todoist-autoscheduler --dry-run` and look at the brackets on each scheduled line: `llm` there means the model's verdict was used, `heuristic` means a rule decided, and `fallback` means the model call failed.

## The command contract

**Input.** `command` is a list of arguments, run directly (no shell). Before running:

- `{prompt}` in any argument is replaced with the prompt;
- `{model}` is replaced with the `model` setting;
- if no argument contains `{prompt}`, the prompt is written to the command's stdin instead.

**Output.** The command prints the model's reply on stdout and exits 0. The reply must contain JSON; text or a code fence around it is fine, the first JSON value is used.

For one task, the reply is an object:

```json
{"estimated_minutes": 45, "internet_capable": true, "needs_physical_presence": false,
 "confidence": 0.8, "reason": "A phone call."}
```

When a run has two or more unclassified tasks, they are sent in one call, and the reply is an array of such objects, each with the task's `id` copied from the prompt. The prompt tells the model which shape to return, so a command that simply passes the prompt through and prints the reply handles both.

`internet_capable` and `needs_physical_presence` must be real booleans, not strings. A reply that is missing fields or has the wrong types is discarded.

**Failure.** A non-zero exit, a timeout (`timeout_seconds`, plus 5 seconds per task for a batch), or an unusable reply is not fatal. A failed batch falls back to one call per task; a failed single call falls back to the built-in rules, except that a task no rule has an opinion on is treated as physical for that run. Nothing is cached from a failure, so the next run asks again.

## Recipes

The OpenClaw recipe is the one this project has been run with day to day. The others follow each tool's documented one-shot mode and have not been run against this project; if you use one, a note in an issue saying whether it worked is welcome.

### OpenClaw

```toml
[llm]
command = ["openclaw", "infer", "model", "run", "--local", "--json", "--model", "{model}",
           "--thinking", "low", "--prompt", "{prompt}"]
model = "anthropic/claude-sonnet-4-6"
```

`--json` wraps the reply in an envelope with the text at `outputs[0].text`; the scheduler unwraps that. `--local` refuses to run while an OpenClaw Gateway owns the state directory; drop `--local` to go through the Gateway. ([docs](https://docs.openclaw.ai/cli/infer))

### Hermes Agent

```toml
[llm]
command = ["hermes", "-z", "{prompt}"]
```

`-z` is Hermes's one-shot mode: one prompt in, the final response on stdout. ([docs](https://hermes-agent.nousresearch.com/docs/reference/cli-commands))

### Claude Code

```toml
[llm]
command = ["claude", "-p", "{prompt}"]
```

([docs](https://code.claude.com/docs/en/headless))

### llm

```toml
[llm]
command = ["llm", "-m", "{model}", "{prompt}"]
model = "gpt-4o-mini"
```

([docs](https://llm.datasette.io/en/stable/usage.html))

### Any OpenAI-compatible API

Save this as a script, make it executable, and point `command` at it. It reads the prompt on stdin and needs `curl` and `jq`.

```sh
#!/bin/sh
jq -Rs '{model: "gpt-4o-mini", messages: [{role: "user", content: .}]}' |
  curl -fsS "${OPENAI_BASE_URL:-https://api.openai.com/v1}/chat/completions" \
    -H "Authorization: Bearer $OPENAI_API_KEY" -H "Content-Type: application/json" -d @- |
  jq -r '.choices[0].message.content'
```

```toml
[llm]
command = ["/home/you/bin/classify.sh"]
```

### NanoClaw and other agents without a one-shot mode

NanoClaw's command-line chat keeps a session between calls and needs its service running, so it is not a good fit as a classifier command. Have the agent classify by labelling instead: it adds labels such as `45m` and `offline` to tasks in Todoist, then runs `todoist-autoscheduler`. See [automation.md](automation.md#running-it-from-an-ai-agent).

## Caching

Each verdict from the model is cached in `cache_file`, keyed by the task's title, description, labels and the `model` setting. A task is sent to the model once, and again only if one of those changes. Dry runs do not write the cache.

Delete the file to start over.

## How the verdict is used

The model does not get the last word:

- A duration or online/offline label on the task overrides the model.
- A task the built-in rules call physical stays physical even if the model says it is online.
- A plain "buy X" with no store named is treated as an online order even if the model imagines a trip to a shop.

Task text is passed to the model as data, with an instruction not to follow anything written in it, and every reply is checked against the expected shape. Even so, with batching, one task's text is in the same prompt as the others. If you schedule tasks written by other people, keep that in mind.
