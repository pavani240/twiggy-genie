# Twiggy Genie (work in progress)

## Run
    pip install -r requirements.txt
    export GEMINI_API_KEY=your-key      # PowerShell: $env:GEMINI_API_KEY="your-key"
    uvicorn app.main:app --port 8000    # app at /, API docs at /docs
    pytest -q                           # no key needed

## Evals
    python evals/run.py --base http://localhost:8000
Results are written to `evals/results.md`. **Not yet run with a real model.**

## Deploy (Render + Neon)
Create a Neon database, then a Render web service from this repo (`render.yaml`).
Set `DATABASE_URL` and `GEMINI_API_KEY`. The first start loads the dataset.

## Test token
    curl -X POST localhost:8000/api/eval/token -H 'content-type: application/json' \
      -d '{"diet":"veg","allergens":["peanuts"],"city":"Pune","budget":500}'

## MCP
Endpoint: `/mcp` (Streamable HTTP). Get a token as above, then:

    npx @modelcontextprotocol/inspector

Choose "Streamable HTTP", enter `http://localhost:8000/mcp`, and add the header
`Authorization: Bearer <token>`.

## Choices
- Open or closed follows the dataset's `is_open` flag; `open_hours` is not applied.
- Travel time: straight-line distance at 3 minutes per km. Without coordinates,
  the user is placed at the centre of their city's restaurants.
- Restaurant descriptions are stored but never sent to any model.

## Features
Auth and profiles, search with ETA, menus, cart, order lifecycle, 8 MCP tools, Genie chat
with tool trace and live cart, confirmation flow, live order status, recent-order memory,
voice input and spoken replies, Hinglish replies. See ARCHITECTURE.md.
