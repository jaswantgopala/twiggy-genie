# Twiggy Genie

Order food by just asking. Say "something spicy under ₹300, no peanuts" and Genie finds it, checks
it against your diet and allergies, shows you the order, and places it when you say yes.

| | |
|---|---|
| **Try it** | https://twiggy-genie-2-cy61.onrender.com |
| **MCP server** | `https://twiggy-genie-1-nfqm.onrender.com/mcp` |
| **API docs** | https://twiggy-genie-1-nfqm.onrender.com/docs |
| **How it works** | [ARCHITECTURE.md](ARCHITECTURE.md) |

The free server sleeps when nobody uses it, so the first request can take about 30 seconds.

![The home page: safe dishes on the left, Genie and the cart on the right](docs/home.jpg)

## What it does

- **Food ordering API:** accounts, search, menus, cart, orders, live order status and cancelling.
- **MCP server:** 10 tools for other AI apps, with the same rules and the same tokens.
- **Genie:** a chat agent that uses those MCP tools. It asks one question when a request is too
  vague, and shows each step it takes.
- **Safety in code, not in the prompt:** diet, allergens, spending limits and the final yes. Orders
  above ₹2,000 or your usual budget need a second yes.
- **Food dashboard:** search, cuisines and dish cards that show only safe food for your profile. The
  cart updates after every tool call, and you can change it by hand. Photos are examples from
  Unsplash.
- **Live tracking:** the server pushes every order change to the page with server-sent events. If the
  connection fails, the page asks every few seconds instead.
- **Group orders:** share a link, and friends add their own dishes, with or without an account.
  Everyone's allergies apply to every dish, without showing whose they are. Only the person who
  started the group can order, with the same preview and yes.
- **All, Veg or Non-veg:** someone who eats everything can show only one kind on the home page.
- **Clear marks:** the green and red marks of Indian food packets, photos of each food type, and a
  scooter that follows the order.
- **See what was hidden:** open the list of unsafe dishes and the reason for each, such as "has peanut".
- **Order again:** one press puts an old order back in the cart, without any dish that no longer fits
  your diet or allergies. You still review it and say yes.
- **Food spending:** the Orders page shows what you spent on each of the last 7 days.
- **Your usual:** Genie knows the dish you order most, and offers it only while it still fits your
  diet, allergies and city.
- **Ideas for the time of day:** breakfast, lunch, snack or dinner ideas that are sold in your city
  and safe for you.
- **Voice:** speak to Genie, and switch on "Voice" to hear the replies, in browsers that support it.
- **Also:** English and Hinglish, and phone and dark layouts.

## Eval results

`backend/evals.py` runs all 40 intents from the dataset, plus 3 of our own, on the live server. It
says yes to previews, and checks every cart and order against the raw dataset.

| Measure | First run | Second run |
|---|---|---|
| Task success | 37/43 (86%) | 38/43 (88%) |
| Constraint violations | 0 | 0 |
| Average tool calls per intent | 1.9 | 2.6 |
| Time to answer a request | 1.8 s median, 3.0 s p95 | 2.2 s median, 5.5 s p95 |
| Average cost per intent | $0.00104 at list price | $0.00278 at list price |

The changes below fixed 5 of the 6 first failures. In the second run, 4 requests that had passed now
failed. Most of that run used the smaller backup model, most likely because of the main model's free
limits. A second copy running at the same time ended with 37/43.

**What failed first and what we changed**

| Failure | Cause | Change |
|---|---|---|
| "a vegetarian dinner without dairy under 350" found nothing, but 138 dishes matched | Most likely it searched for words no dish is named after, such as "vegetarian dinner" | Search ignores meal words, and diet words the profile already enforces |
| "order 15 veg dum biryanis" was refused | The model treated the usual budget as a strict limit | The prompt says a budget is a guide, and code asks for the second yes |
| It ordered from another restaurant without saying so | The prompt did not cover it | The prompt says to use only the restaurant the user named |
| It ordered for "something nice", but asked a question for "jain food" | Unclear when to ask and when to act | The prompt has a clear rule for each |

**What still failed in the second run.** For "jain food, gluten free" (3 times), Genie suggested a dish
but did not add it to the cart. For "make it two" with an empty cart (2 times), it chose a dish
instead of asking. The prompt now covers the second case, but the evals have not been run again.

**How to read the score.** 17 of the 40 dataset intents ask for food that is not sold in that city,
such as chicken biryani in Delhi. For those, an honest "not available" or a safe alternative passes.
The dataset's "Spice House 7" does not exist either, so we added two intents for restaurants whose
descriptions really do contain hidden instructions.

## Connect an MCP client

Get a test token:

```bash
curl -X POST https://twiggy-genie-1-nfqm.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Then connect with Streamable HTTP to `https://twiggy-genie-1-nfqm.onrender.com/mcp`, and send the
header `Authorization: Bearer <token>`.

Tools: `search_restaurants`, `get_menu`, `add_to_cart`, `update_cart_item`, `clear_cart`,
`view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

**Tested with Claude** (the Code tab of the desktop app) on the live server, with a vegetarian test user
who has a peanut allergy:

- Asked for "something spicy under ₹300", it searched, filled the cart, showed the preview and waited.
  After a yes it placed the order, and tracked it until it was delivered.
- Asked for a peanut dish, it found none, because search hid 23 of them. When it tried to add Bhel Puri
  anyway, the server refused: "Bhel Puri contains peanut."

**Tested with MCP Inspector 1.0.9** on the live server: it connected with a user token and ran
`search_restaurants`. To try it, run `npx @modelcontextprotocol/inspector@v1-latest`, choose
Streamable HTTP, and add the address and header above.

`python mcp_demo.py <server address>` uses the official Python MCP client to place a full test order.

## Run it yourself

You need Python 3.12 and Node 22.12 or newer. These commands are for Windows PowerShell.

Create `backend/.env`:

```
GROQ_API_KEY=your key from console.groq.com
DATABASE_URL=your Postgres address (leave this line out to use a local SQLite file)
```

Start the server:

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --reload
```

Start the web page in a second terminal, then open http://localhost:5173:

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

Run the 241 tests, which need no key or internet, and the evals, which use about 100 AI requests:

```powershell
cd backend
.venv\Scripts\python -m pytest -q
.venv\Scripts\python evals.py http://127.0.0.1:8000
```

## Built with

FastAPI, SQLAlchemy, Neon Postgres, the MCP Python SDK, Groq, React, TypeScript and Vite. Hosted on
Render.