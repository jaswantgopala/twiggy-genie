# Architecture

## The idea

The AI model chooses food. Plain code decides what is allowed.

An AI model can misread a request or be tricked by text it reads. So diet, allergens, spending
limits and the final "yes" are all checked in Python, where a prompt cannot change them.

```mermaid
flowchart LR
    Web[React web page] -->|chat, orders, profile| API[FastAPI]
    Other[Any MCP client] -->|bearer token| MCP[MCP server at /mcp]
    API --> Genie[Genie agent]
    Genie -->|MCP client| MCP
    Genie -->|messages and tools| LLM[AI model on Groq]
    API --> Shop[Search, cart, orders, rules]
    MCP --> Shop
    Shop --> DB[(Neon Postgres)]
    Shop --> Data[Dataset in memory]
```

The web API, the MCP server and Genie all call the same shop functions, so no way in skips a rule.

## Where things are

| File in `backend/app` | Job |
|---|---|
| `rules.py` | Diet, allergen, area, limit and delivery-time rules. No AI and no database |
| `catalog.py`, `search.py` | Loads the dataset; search and menus for one user |
| `cart.py`, `orders.py` | Cart, preview, confirmation, order status, live updates |
| `groups.py` | Group orders: share a link, everyone's dishes, and one order by the host |
| `again.py` | Order again: puts an old order back in the cart after checking every dish |
| `spending.py` | What the user spent in the last 7 days, from their saved orders |
| `ideas.py` | Dishes for the time of day, and the user's usual dish |
| `mcp_server.py` | The 10 MCP tools |
| `genie.py`, `llm.py` | The agent, and the calls to the AI model |
| `auth.py` | Passwords, tokens, rate limits |

## Why the confirmation id lives in code

If a prompt said "always ask first", one bad answer from the model could place an order. Instead:

1. `preview_order` checks the cart and creates a random confirmation id. It lasts 5 minutes.
2. The id is stored with a hash of everything the user saw: dishes, prices, address, diet,
   allergens and budget.
3. `place_order` needs that id. If anything has changed, the order is refused.
4. Above ₹2,000 or the user's usual budget, the first yes places nothing. It returns a second id,
   and the user must say yes again.
5. Sending the same id twice returns the first order, never a second one. The user's row is locked
   while this happens, so two requests at the same moment are safe too.

Genie goes further: its model is **never given** the `place_order` tool. Code places the order, and
only when the message right after a preview is a clear yes. "Yes but no onions" is not a clear yes.
If the model says that an order was placed, code replaces its words with a real preview, or with the
real status of the newest order.

Other MCP clients do get `place_order`. We cannot see their chat, so the server can prove that a
preview was made and is still correct, but the client must be the one to ask its user.

## One Genie turn

1. Load the conversation. If the last thing shown was a preview and the message is a clear yes,
   code places the order. No AI is used.
2. Otherwise the model gets the profile, the cart, the city's cuisines and 9 tools.
3. The model calls tools, up to 7 rounds. Every call goes through the real MCP server.
4. When a preview is ready, code writes the order summary, so prices are never made up.
5. Each step, and each word of a reply, is streamed to the page as it happens. Text that starts to
   look like an order waits, because only code may show an order. If a model stops halfway, the
   next model starts the reply again.

**Ask or act?** Genie acts when it knows any dish, cuisine, taste, meal or diet. It asks one short
question when there is no clue what to eat, such as "I'm hungry". The preview makes acting safe: a
wrong guess costs the user one message, not money.

## Safety

| Risk | What stops it |
|---|---|
| Unsafe dish | Hidden in search, refused by the cart, and checked again at preview and order |
| Allergy of a friend in a group order | Every dish is checked against everyone's allergies, again at preview and order. A change after the preview stops the order |
| Hidden instructions in restaurant text | Descriptions are never loaded, so no model can read them |
| Model invents a price limit | Code removes limits whose number the user never wrote |
| Model invents a cuisine | Code removes cuisines that are not in the dataset |
| Stolen database | Passwords are hashed with Argon2, tokens with SHA-256 |
| One user reading another's data | The user always comes from the token, never from the request |

The dataset never labels fish as an allergen, so we add it to dishes with "fish" in the name.

## Choices and limits

- **The dataset stays in memory.** It has 3,000 dishes that never change. Postgres holds users,
  tokens, carts, previews, orders, group orders and chats.
- **Order status comes from the clock.** The status is worked out from the time of the order, so it
  needs no background job and survives a restart. Orders run 10 times faster than real life so that
  a demo is short.
- **MCP requests are stateless.** A server restart does not break connected clients.
- **Three AI models.** If one is busy or fails, the next is tried. If all fail after the cart is
  ready, code shows the preview anyway.
- **Rate limits are kept in memory.** That is right for one server. Several would need a shared store.
- **Every address uses its city's midpoint**, because there is no map service. Travel is a straight
  line at 20 km/h.
- **Group orders are separate from the cart.** Genie and the MCP tools do not see them. Whoever has the
  link can join, up to 10 people, for 3 hours. The host can remove anyone.
- **Free hosting sleeps.** The first request after a quiet time can take about 30 seconds.