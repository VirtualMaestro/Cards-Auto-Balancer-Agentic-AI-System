# 🎮 Cards Auto-Balancer: Agentic AI System

An intelligent agent-based system that automatically balances card game parameters using **LangGraph** and **LLM reasoning**. The agent iteratively simulates battles, analyzes results, makes strategic decisions, and adjusts card parameters to achieve user-defined balance goals.

---

## 🌟 Key Features

- **🧠 LLM-Powered Reasoning** - Agent uses GPT-4o-mini for context-aware decision making
- **🔄 Adaptive Strategies** - Automatically changes approach when stuck
- **📊 Monte Carlo Simulation** - Runs 1000+ battles per iteration for statistical confidence
- **🎯 Multi-Objective Optimization** - Balances win rates, game duration, and card efficiency
- **🖥️ Web UI** - Intuitive Gradio interface for easy interaction
- **📈 Real-Time Visualization** - Track fitness progression and see changes live

---

## 🚀 Quick Start

### Prerequisites

- Python 3.11+
- OpenAI API key (for LLM mode)

### Installation

```bash
# Clone the repository
git clone <repo-url>
cd CardBattleAutoBalancer

# Install dependencies
pip install -r requirements.txt

# Set up environment variables
cp .env.example .env
# Edit .env and add your OPENAI_API_KEY
```

### Running the UI

```bash
# Launch the web interface
python app.py
```

Then open your browser to **http://localhost:7860**

### Usage via UI

1. **Upload Cards** - Upload your card dataset (CSV format)
2. **Configure Rules** - Set game rules (HP, mana, etc.)
3. **Set Goals** - Define target win rates and game duration
4. **Choose Mode**:
   - **Simple Mode** (LLM off): Fast, rule-based balancing
   - **Agentic Mode** (LLM on): AI-powered reasoning and adaptation
5. **Run Balancing** - Click "Start Balancing" and watch the agent work
6. **Download Results** - Get your balanced cards as CSV

---

## 📋 CSV Format

Your card dataset should be a CSV file with these columns:

```csv
name,cost,damage,healing,armor,card_type,effects
Fireball,3,6,0,0,spell,
Knight,4,4,0,5,minion,taunt
Heal,2,0,8,0,spell,
Dragon,8,12,0,8,minion,
Lightning,2,4,0,0,spell,burn_2
```

**Columns:**
- `name`: Card name
- `cost`: Mana cost to play
- `damage`: Damage dealt
- `healing`: HP restored
- `armor`: Armor/health (for minions)
- `card_type`: `spell` or `minion`
- `effects`: Pipe-separated effects (e.g., `taunt|burn_2`)

**Card Pool Flexibility:**
- ✅ **Minimum:** 5 unique cards (system adapts deck size automatically)
- ✅ **Recommended:** 15+ cards for standard 30-card decks
- ✅ **Maximum:** No limit - works with any card pool size

**Adaptive Deck Building:**
The system automatically adjusts deck parameters based on your card pool:
- **15+ cards** → Builds 30-card decks (standard format)
- **10-14 cards** → Builds 20-card decks (small pool)
- **5-9 cards** → Builds smaller decks (2× card count)
- This allows balancing any card pool without manual configuration!

**Sample dataset:** See `examples/sample_cards.csv`

---

## 🧪 Running Tests

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=src tests/

# Run specific test file
pytest tests/test_agent_nodes.py -v

# Validate example scripts (ensures documentation code works)
python scripts/validate_examples.py --verbose
```

**Example Validation:**
- All example scripts in `examples/` are automatically tested
- Ensures documentation code is executable and up-to-date
- Run `python scripts/validate_examples.py` before committing changes

---

## 🏗️ Project Structure

```
CardBattleAutoBalancer/
├── src/
│   ├── agent/              # Agent system (modular architecture)
│   │   ├── shared/         # Shared infrastructure
│   │   │   ├── state.py    # BalanceState, core types
│   │   │   ├── nodes.py    # Core workflow (initialize, simulate, rollback)
│   │   │   └── helpers.py  # Boundaries, validation, checkpointing
│   │   ├── simple/         # Simple agent (rule-based)
│   │   │   ├── nodes.py    # analyze_simple, apply_changes_simple
│   │   │   └── graph.py    # Simple agent workflow
│   │   ├── llm/            # LLM client (async)
│   │       └── async_client.py  # OpenAI API client with retry logic
│   │   └── orchestrator/   # Multi-agent system (primary)
│   │       ├── base_agent.py    # StrategyAgent abstract base
│   │       ├── registry.py      # Agent registration system
│   │       ├── cost_agent.py    # Cost adjustment specialist
│   │       ├── stats_agent.py   # Stats balancing specialist
│   │       ├── archetype_agent.py # Archetype specialist
│   │       ├── global_agent.py  # Global scaling specialist
│   │       ├── effects_agent.py # Effects specialist
│   │       ├── orchestrator.py  # Multi-agent coordinator
│   │       └── graph.py         # Multi-agent workflow
│   ├── simulation/         # Battle simulation
│   │   ├── simulator.py    # Monte Carlo simulator
│   │   ├── game_rules.py   # Game mechanics
│   │   └── deck_builder.py # Deck archetypes
│   ├── models/             # Data models (Pydantic)
│   ├── ui/                 # Gradio interface
│   │   └── app.py          # Web UI
│   └── utils/              # Utilities (metrics, CSV parser)
├── tests/                  # Test suite (258 tests)
├── examples/               # Sample datasets & scripts
├── docs/                   # Documentation
│   ├── todo.md             # Implementation roadmap
│   ├── TechSpec.md         # Technical specification
│   └── reports/            # Daily reports
├── app.py                  # Main entry point (UI)
└── requirements.txt        # Dependencies
```

### Agent Architecture

The agent system uses a **modular package structure** to separate concerns:

**`src/agent/shared/`** - Core infrastructure used by both agents:
- State management (`BalanceState`, `IterationLog`, `Metrics`)
- Workflow nodes (`initialize`, `simulate`, `rollback`)
- Helper functions (boundaries, validation, checkpointing)

**`src/agent/simple/`** - Rule-based agent (fallback mode):
- Fast, deterministic balancing
- No API calls required
- Good for testing and baseline results

**`src/agent/orchestrator/`** - Multi-agent system (**primary mode**):
- 5 specialized agents: Cost, Stats, Archetype, Global, Effects
- Parallel proposal generation with competitive selection
- Best proposal selected based on predicted fitness
- Extensible architecture (easy to add 6th, 7th agent)
- Full reasoning transparency with extended logs

**Import Examples:**
```python
# Using multi-agent orchestrator (primary)
from src.agent.orchestrator.graph import run_multiagent_orchestrator
from src.agent.shared import BalanceState

result = run_multiagent_orchestrator(cards, game_rules, balance_goals)

# Using simple agent (fallback)
from src.agent.simple import run_simple_agent

result = run_simple_agent(cards, game_rules, balance_goals)
```

---

## 🎯 How It Works

### 1. **Simulation Engine**
- Builds 3 deck archetypes: Aggro, Control, Midrange
- Simulates 1000+ battles between decks
- Tracks win rates, game duration, card usage

### 2. **Agentic Reasoning** (LLM Mode)
The agent makes decisions through 3 LLM-powered steps:

**Analysis:**
```
"What is the PRIMARY balance problem?
 What is the ROOT CAUSE?"
```
→ LLM identifies: "Aggro too strong because low-cost cards over-efficient"

**Strategy Selection:**
```
"Choose strategy: ADJUST_COST, ADJUST_STATS, ARCHETYPE_SPECIFIC, or GLOBAL_SCALE?"
```
→ LLM selects: "ARCHETYPE_SPECIFIC - nerf low-cost damage"

**Routing:**
```
"Continue, change strategy, or finish?"
```
→ LLM decides: "Continue - fitness improving"

### 3. **Adaptive Iteration**
- Tracks progress over iterations
- Changes strategy if stuck ≥3 iterations
- Converges when fitness >0.90 or max iterations reached

---

## 🧠 Agent Modes

### Simple Mode (Rule-Based)
- **Fast** - No API calls, deterministic
- **Predictable** - Fixed buff/nerf logic
- **Good for** - Quick tests, baseline results

### Agentic Mode (LLM-Powered)
- **Smart** - Context-aware decision making
- **Adaptive** - Changes strategy when stuck
- **Self-Evaluating** - Decides when to stop
- **Good for** - Complex balancing, best results

---

## 📊 Example Results

```
🎯 Balancing Complete!

Agent Mode: 🧠 LLM-Powered (Agentic)
Iterations: 7/10
Final Fitness: 0.923/1.0

Balance Metrics:
- Aggro Win Rate: 48.2% (Target: 45-55%)
- Control Win Rate: 51.5% (Target: 45-55%)
- Midrange Win Rate: 49.8% (Target: 45-55%)
- Average Game Duration: 10.3 turns (Target: 8-12)

Changes Made:
- Fireball: Damage 6→5 (-1) (Iteration 2)
- Lightning: Cost 2→3 (+1) (Iteration 3)
- Knight: Armor 5→6 (+1) (Iteration 5)
```

---

## 🚀 Deployment

### Docker (Local Development)

Run the application with Docker Compose for local testing with PostgreSQL:

```bash
# Build and start services
docker-compose up -d

# Verify deployment
curl http://localhost:8000/api/v1/health

# Access API documentation
open http://localhost:8000/docs

# Optional: Start Gradio UI
docker-compose --profile ui up
```

**See:** [docs/deployment/docker_guide.md](docs/deployment/docker_guide.md) for complete Docker setup guide.

### AWS App Runner (Production)

Deploy to AWS App Runner for fully managed, auto-scaling production environment:

```bash
# Configure deployment script
# Edit scripts/deploy-to-apprunner.sh and set AWS_ACCOUNT_ID

# Deploy to AWS
./scripts/deploy-to-apprunner.sh
```

**Features:**
- ✅ Automatic HTTPS and load balancing
- ✅ Auto-scaling (1-10 instances based on traffic)
- ✅ Built-in monitoring with CloudWatch
- ✅ ~$45-60/month cost (vs ~$80-120 for ECS)

**See:** [docs/deployment/aws_apprunner_guide.md](docs/deployment/aws_apprunner_guide.md) for complete AWS deployment guide.

### Architecture

```
AWS App Runner (Auto-scaling, HTTPS, Load Balancing)
         ↓
  FastAPI API (Port 8000)
         ↓
  AWS RDS PostgreSQL (Managed Database)
         ↓
  AWS Secrets Manager (API Keys)
         ↓
  CloudWatch Logs (Monitoring)
```

---

## 🔧 Configuration

### Game Rules
- **Starting HP** - Initial health for players
- **Starting Mana** - Mana at turn 1
- **Max Mana** - Maximum mana pool
- **Mana Per Turn** - Mana gained each turn

### Balance Goals
- **Target Win Rate Range** - Acceptable win rate (e.g., 45-55%)
- **Target Game Duration** - Ideal game length in turns
- **Cost Efficiency** - Balance damage-per-mana ratios

---

## 🔌 Extensibility

**Designed for Future Game Formats:**

While this PoC demonstrates balancing with a simple Hearthstone-like card game, the architecture is designed to be extensible for:
- **Magic: The Gathering** (60-card decks, 4 duplicates)
- **Pokemon TCG** (60-card decks, 4 duplicates)
- **Yu-Gi-Oh!** (40-60 card decks, 3 duplicates)
- **Custom card games** with complex mechanics

**Extension Points:**
- `DeckBuilder` - Configurable deck size and duplicate limits
- `GameRules` - Pluggable game mechanics (turn structure, win conditions)
- `Card` model - Extensible effects system (any string-based effects)
- `BalanceGoals` - Add custom objectives beyond win rates

**Future Project:** A general-purpose card game balancer supporting any format.

---

## ⚡ Performance Expectations

### sample_cards.csv (15 cards, moderate imbalance)
- **Iterations:** 8-15 iterations
- **Time:** 2-4 minutes total
- **Per iteration:** ~15-20 seconds (1000 simulations)
- **Fitness:** Should reach ≥0.90 for convergence

### Convergence Criteria
- **Target:** Fitness ≥ 0.90 AND stable for 3 iterations
- **Fallback:** max_iterations reached (default: 20, max: 50)
- **Plateau detection:** Stops early if fitness ≥0.85 but stuck

### Scenario Performance
- **Simple imbalance** (1 broken card): 5-8 iterations
- **Moderate imbalance** (archetype imbalance): 8-15 iterations
- **Complex issues** (multiple problems): 15-20 iterations

---

## 🔧 Troubleshooting

### Agent runs but cards aren't modified

**Symptoms:**
- Output CSV identical to input CSV
- Fitness stays flat across iterations
- No modifications in logs

**Solutions:**
1. Check logs for "Applied X modifications" messages
2. If zero modifications, verify `apply_changes_node` is working:
   ```bash
   pytest tests/test_apply_changes.py -v
   ```
3. Check that `next_action` is not empty or "continue"

### Takes too long / Hangs

**Expected:**
- ~15-20 seconds per iteration (1000 simulations)
- Total: 2-5 minutes for typical datasets

**If slower:**
1. Check dataset size (larger card pools take longer)
2. Reduce `max_iterations` in UI settings
3. Use simple mode (LLM off) for faster balancing

### LLM errors

**Error:** `"Missing OPENAI_API_KEY"`
- **Solution:** Create `.env` file with your API key:
  ```bash
  cp .env.example .env
  # Edit .env and add: OPENAI_API_KEY=sk-...
  ```

**Error:** `"Invalid API key"`
- **Solution:** Verify your OpenAI API key is valid and active
- **Workaround:** Use Simple Mode (disable LLM in UI)

**Error:** `"Rate limit exceeded"`
- **Solution:** Wait a few minutes and try again
- **Workaround:** Reduce `max_iterations` to use fewer API calls

### Fitness not improving

**If fitness stays low (<0.70) for many iterations:**
1. Dataset may have fundamental issues:
   - Too few cards (need at least 5 unique cards)
   - All same archetype (need variety)
   - Invalid values (negative costs, etc.)
2. Try different balance goals (adjust target ranges)
3. Check logs for agent reasoning - is it identifying problems?

### Cards over-nerfed or over-buffed

**If modifications are too extreme:**
- Agent uses 10% increments (×0.9 for nerfs, ×1.1 for buffs)
- This is intentional - conservative changes avoid overcorrection
- Convergence may take more iterations but is more stable

---

## 📚 Documentation

- **Technical Spec:** `docs/TechSpec.md`
- **Implementation Roadmap:** `docs/todo.md`
- **Code Conventions:** `docs/CONVENTIONS.md`
- **Daily Reports:** `docs/reports/`

---

## 🎓 Key Technologies

- **LangGraph** - Agent orchestration and workflow
- **OpenAI GPT-4o-mini** - LLM reasoning
- **Gradio** - Web UI framework
- **Pydantic v2** - Data validation
- **NumPy** - Numerical computations
- **Plotly** - Interactive charts
- **pytest** - Testing framework

---

## 🤝 Contributing

This is a Proof of Concept (PoC) project demonstrating agentic AI for game balancing.

---

## 📝 License

MIT License - See LICENSE file for details

---

## 🙏 Acknowledgments

Built with modern Python 3.11+ features:
- Type hints: `list[T]` instead of `List[T]`
- Match-case pattern matching
- Pydantic v2 with `Field(default_factory=...)`

---

## 📞 Support

For issues or questions, please open an issue on GitHub.

---

**🎮 Happy Balancing!**
