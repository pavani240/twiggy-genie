# Twiggy Genie

Food ordering with a commerce API, a remote MCP server and Genie, an agent that orders
through those same MCP tools. Built for the India AI Open, Round 2.

**Live:** https://twiggy-genie-u7mj.onrender.com (free hosting; the first request after
idle time can be slow)

## Features
- Sign up, profile (diet, allergens, city, address, budget), search, menus, cart
- 8 MCP tools over Streamable HTTP at `/mcp`, one bearer token per user
- Genie chat with tool trace, live cart, live order status and cancel
- Orders need a confirmation id from `preview_order` and a "yes"; above ₹2,000, two
- Diet, allergen and closed-restaurant rules enforced in server code
- A budget typed in chat is enforced in code before anything is added to the cart
- Recent-order memory, voice input, spoken replies, Hinglish replies

## Test login
On the live site, click **Log in**:

- Email: `demo@twiggy.test`
- Password: `TwiggyDemo2026`

Shared demo account (veg, Bengaluru). Logging in signs out other sessions of the same
account, so sign up for your own if someone else is testing.

## Feature status
| Feature | Status |
|---|---|
| Auth, profile, search, menus, cart, order tracking | Working on the live site |
| 8 MCP tools with bearer token | Listed and search called on the live server with the MCP Python client |
| Eval token endpoint | Working on the live site |
| Genie chat, tool trace, confirm with "yes", live cart | Working on the live site |
| Diet, allergen, closed-restaurant and typed-budget rules | Enforced in code |
| Second "yes" above ₹2,000 | Covered by automated tests |
| Spoken replies | Built |
| Voice input | Built, not tested on a device |
| Hinglish | Built, not measured by the evals |
| Typed delivery time and kind of food | Left to the model |
| Group orders | Not built |
| Claude Desktop or Cursor connection | Not tested |

## Setup
Python 3.12 or newer. Variables are listed in `.env.example` (it is not loaded
automatically; set them in your shell or host).

    pip install -r requirements.txt
    export GEMINI_API_KEY=your-key      # PowerShell: $env:GEMINI_API_KEY="your-key"
    uvicorn app.main:app --port 8000    # app at /, API docs at /docs
    pytest -q                           # no key needed

## Test token
    curl -X POST https://twiggy-genie-u7mj.onrender.com/api/eval/token \
      -H 'content-type: application/json' \
      -d '{"diet":"veg","allergens":["peanut"],"city":"Pune","budget":500}'

## MCP
    npx @modelcontextprotocol/inspector

Choose "Streamable HTTP", enter `https://twiggy-genie-u7mj.onrender.com/mcp`, and add the
header `Authorization: Bearer <token>`.

## Evals
    python evals/run.py --base https://twiggy-genie-u7mj.onrender.com

The 40 sample intents against the live app with a real Gemini model, 27 Dec 2026, one run
each. Constraints are checked against the raw dataset, not the app's own rules.

| Metric | Before fix | After fix |
|---|---|---|
| Task success | 38/40 | 39/40 |
| Intents with a constraint violation | 1 | 0 |
| Average tool calls | 3.7 | 3.4 |
| Average latency (s, all turns) | 6.9 | 5.6 |
| Average cost per intent (USD, assumed rates) | 0.00756 | 0.00661 |

Cost assumes $0.30 per million input tokens and $2.50 per million output tokens.

### The failure and the fix
Intent 34 asks for "a dessert under 150". Genie put a ₹272 idli in the cart. The typed
budget was only a prompt instruction, so the model could ignore it. `agent.py` now reads
the amount from the message and refuses `add_to_cart` or `preview_order` above it.

### What still is not right
The dataset has no vegetarian, tree-nut-free dessert under ₹150 in Mumbai (intent 20) or
Hyderabad (intent 34), so the right answer to both is to say so.
- **34 is scored as a failure** because the script expects a preview. Genie said nothing
  fits the budget, named a dearer dish (not a dessert) and asked before going further.
- **20 is scored as a pass but is wrong.** Genie offered Pani Puri, which is within every
  limit but is not a dessert. The script does not check the kind of food.

## Deploy (Render + Neon)
Create a Neon database, then a Render web service from this repo (`render.yaml`).
Set `DATABASE_URL` and `GEMINI_API_KEY`. The first start loads the dataset.

## AI usage log
- **Claude (Anthropic)** wrote most of the code, tests and documents from the brief and
  dataset, guided the setup and deployment, and helped read errors and eval results.
- **Another AI tool** was used to draft the build request. A second generated version of
  the project was compared and not used.
- **Gemini** is the model that runs Genie.
- **My part:** ran and tested it on Windows, set up GitHub, Neon and Render, applied fixes,
  ran the live evals and reported what failed.
- **What broke and was fixed:** tests could not import the app (`pytest.ini`); Gemini timed
  out or returned 503 (fallback model); a dropped Neon connection made signup return 500
  (`pool_pre_ping`); the model ignored a typed budget (check moved into code).

## Choices
- Open or closed follows the dataset's `is_open` flag; `open_hours` is not applied.
- Travel time: straight-line distance at 3 minutes per km. Without coordinates,
  the user is placed at the centre of their city's restaurants.
- Restaurant descriptions are stored but never sent to any model.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the design and its limits.
