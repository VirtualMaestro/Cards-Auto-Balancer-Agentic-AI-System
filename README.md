# 🎮 Cards Auto-Balancer: Agentic AI System

A multi-agent system that balances card game parameters with **LangGraph**, **LLM reasoning** and **Monte Carlo simulation**. You upload a card set and set the balance goals. Five specialized agents then propose changes, every proposal is tested in simulated battles, and the best one is applied. This repeats until the goals are met.

---

## 🌟 Key Features

- **Five specialized agents** work in parallel, each with its own view of the problem
- **Simulation decides, not the LLM** - proposals are ranked mainly by the fitness measured in simulated games
- **Explainable** - every proposal and its reasoning is logged and included in a diagnostic report
- **Web UI** with live progress, charts, and CSV/report download
- **Pause and resume** - sessions are stored in a database
- **REST and WebSocket API** built with FastAPI
- **Plugin interface** for other card games

---

## 🧠 How It Works

```
Card set + balance goals
        ↓
Orchestrator
   ├─ Cost Adjustment     mana costs
   ├─ Stats Balancing     damage, healing, armor
   ├─ Archetype           aggro / control / midrange balance
   ├─ Global Scaling      system-wide adjustments
   └─ Effects Specialist  card effects
        ↓  (proposals generated in parallel)
Simulate battles for every proposal
        ↓
Apply the best proposal
        ↓
All goals met? ── no ──→ next iteration
        ↓ yes
Balanced cards + report
```

A run stops when:

- all three win rates and the average game length are within the target ranges, or
- the iteration limit is reached, or
- the LLM is unavailable to every agent (the UI shows the reason).

The orchestrator also detects card parameters that oscillate between values and stops the agents from changing them back and forth.

---

## 🚀 Quick Start

You need Python 3.11+ and an [OpenAI API key](https://platform.openai.com/api-keys) with available credits.

```bash
git clone https://github.com/VirtualMaestro/Cards-Auto-Balancer-Agentic-AI-System.git
cd Cards-Auto-Balancer-Agentic-AI-System

pip install -r requirements.txt

cp .env.template .env
# Edit .env and set OPENAI_API_KEY

python app.py
```

Open **http://localhost:7860**, then:

1. Upload a card set, for example `examples/sample_cards_15.csv`.
2. Adjust the game rules, balance goals and maximum iterations if needed.
3. Start balancing and watch the charts update after each iteration.
4. Download the balanced cards (CSV) and the diagnostic report (Markdown).

> ⚠️ The app is meant to run locally. The UI has no authentication or spending limit, so anyone who can open it uses your OpenAI credits.

---

## 📊 Example Result

One run on `examples/sample_cards_15.csv` with the default rules and goals:

| Metric | Result | Target |
|---|---|---|
| Aggro win rate | 52.7% | 45-55% |
| Control win rate | 48.3% | 45-55% |
| Midrange win rate | 49.8% | 45-55% |
| Average game length | 8.2 turns | 8-12 |

Changes: Fireball damage 40→20, Lightning damage 60→20, Tank armor 50→10, Dragon damage 50→20 and armor 60→10.

The run needed 1 iteration and 29 seconds. It made 5 LLM calls (about 6,900 input and 3,500 output tokens), which cost about $0.0024 at December 2026 prices.

Results vary between runs. Larger card sets use more tokens, and small sets are harder to balance: `examples/sample_cards_random_8.csv` did not reach the goals in 5 iterations.

---

## 📋 CSV Format

```csv
card_name,cost,damage,healing,armor,card_type,effects
Fireball,3,40,0,0,spell,
Heal,2,0,30,0,spell,
Tank,4,10,0,50,minion,taunt
Pyromancer,5,30,0,30,minion,burn_3|taunt
```

| Column | Description |
|---|---|
| `card_name` | Card name (required) |
| `cost` | Mana cost (required) |
| `damage` | Damage dealt |
| `healing` | HP restored |
| `armor` | Minion durability; spells cannot have armor |
| `card_type` | `spell` or `minion` (required) |
| `effects` | `taunt`, `lifesteal`, `burn_1` to `burn_8`, separated by `\|` |

At least 5 cards are needed. Use 15 or more for full 30-card decks; smaller sets get smaller decks.

---

## 🔌 REST API

```bash
uvicorn src.api.main:app
```

Interactive documentation is at **http://localhost:8000/docs**. All paths start with `/api/v1`:

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Health check |
| GET | `/games` | List registered game plugins |
| POST | `/sessions` | Start a balancing session |
| GET | `/sessions/{session_id}` | Session status |
| GET | `/sessions/{session_id}/results` | Results |
| GET | `/sessions/{session_id}/export` | Export results |
| POST | `/sessions/{session_id}/pause` | Pause |
| POST | `/sessions/{session_id}/resume` | Resume |
| WebSocket | `/ws/sessions/{session_id}` | Live updates |

---

## 🔧 Configuration

The model (`gpt-6-luna` with low reasoning effort), limits and defaults are in `src/config.py`.

Environment variables (`OPENAI_API_KEY` can be in `.env`; set the others in the shell):

| Variable | Purpose |
|---|---|
| `OPENAI_API_KEY` | OpenAI API key |
| `PROPOSAL_EVALUATION_SIMULATIONS` | Simulations per proposal (default 2000); lower is faster but less accurate |
| `DATABASE_TYPE` | `sqlite` (default) or `postgresql` |
| `SQLITE_DB_PATH` | SQLite file (default `data/balancer.db`) |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB` | PostgreSQL connection |

---

## 📁 Project Structure

```
app.py               Web UI entry point
src/
├── orchestration/   LangGraph workflow, orchestrator, agents, LLM client
├── simulation/      Deck building, game rules, battle simulator
├── service/         Session management and export
├── api/             FastAPI application
├── ui/              Gradio interface
├── database/        SQLAlchemy models and repository
├── plugins/         Game plugins
├── models/          Pydantic models
└── utils/           CSV parsing, metrics, reports
examples/            Sample card sets
```

---

## 🧩 Extending

- **New agent:** subclass `StrategyAgent` and register it with `AgentRegistry`.
- **New game:** implement the `GamePlugin` protocol in `src/plugins/protocol.py`.

The Hearthstone-like plugin is complete. The Magic: The Gathering and Pokemon plugins are stubs that show the required structure.

---

## 🛠️ Troubleshooting

- **"The OpenAI account has no credits left"** - add credits in the OpenAI [billing settings](https://platform.openai.com/settings/organization/billing/).
- **"Missing API Key"** - set `OPENAI_API_KEY` in `.env`, or enter the key in the UI.
- **Balancing is slow** - lower `PROPOSAL_EVALUATION_SIMULATIONS` or the maximum iterations.
- **Goals are not reached** - use 15 or more varied cards, raise the maximum iterations, or widen the target ranges.

---

## 🎓 Built With

LangGraph, OpenAI API, Gradio, FastAPI, SQLAlchemy, Pydantic v2, NumPy, Plotly

---

## 📝 License

[MIT](LICENSE)
