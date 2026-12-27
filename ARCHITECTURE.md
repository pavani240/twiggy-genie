# Architecture

    Browser (static/index.html)
       | REST + Server-Sent Events
    FastAPI (app/main.py) -- Genie (app/agent.py) -- LLM (app/llm.py)
       |                         | MCP over HTTP, user's own token
       |                     /mcp (app/mcp_server.py) <-- Claude, Cursor, Inspector
       |                         |
       +-------- app/services.py + app/guardrails.py
                                 |
                       SQLite locally, Postgres deployed

One process is one deployment: no CORS, no second host, no build step.

## Decisions
- **Rules live in services.** REST, MCP and Genie share them, so no path skips a check.
- **Confirmation id in code.** Random, stored server side, tied to the user and a hash
  of the cart, valid 10 minutes, claimed atomically so it works once.
- **Genie cannot place orders through the model.** place_order is removed from its tool
  list. Code calls it only when the whole user message is a yes. Above ₹2,000 it takes two.
- **The preview text is written by code**, so the user always sees the true cart.
- **Ask or act:** the prompt says act if there is a food, cuisine or constraint to search
  on, and ask one question if there is not.
- **Injection:** restaurant descriptions never reach a model. There is no tool that
  changes the address, and the model has no tool that places an order.
- **Allergens typed in chat** are added to the profile. Chat can tighten rules, never loosen them.
- **Order simulator:** status is computed from elapsed time, so no background worker is needed.

## Limits
- External MCP clients call place_order themselves. The server proves a preview happened,
  but it cannot prove that the client's user said yes.
- Allergen phrases are matched in English and a few Hinglish words only.
- A budget typed in Genie chat is enforced in code (common English and Hinglish phrasings).
  External MCP clients are only warned about the profile budget and held to the ₹2,000 rule.
- A typed delivery time, and the kind of food (such as "dessert"), rely on the model.
- One active token per user: logging in again signs out the other device.
- Open or closed uses `is_open`, not `open_hours`. Travel is straight-line at 3 min per km.
- `POST /api/eval/token` is public because the brief requires it.
- Tables are created at startup; there are no migrations.
- The database drops idle connections, so each pooled connection is pinged before use.
