"""Diagnostic report generator for card balancing sessions.

This module generates comprehensive markdown reports that capture the entire
balancing process, including agent reasoning, metrics evolution, and diagnostic
insights to help debug balancing issues.
"""

from datetime import datetime

from src import config
from src.orchestration.state import BalanceState
from src.models.card import Card


def generate_diagnostic_report(state: BalanceState) -> str:
    """Generate a comprehensive diagnostic report from the balancing session.

    Args:
        state: Final BalanceState after balancing completes

    Returns:
        Markdown-formatted report string
    """
    sections = [
        _format_header(state),
        _format_stopping_reason(state),
        _format_executive_summary(state),
        _format_balance_metrics(state),
        _format_agent_reasoning_log(state),
        _format_card_modifications(state),
        _format_convergence_analysis(state),
        _format_technical_configuration(state),
    ]

    return "\n\n".join(sections)


def _format_header(state: BalanceState) -> str:
    """Format report header with timestamp."""
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    status = "✅ Converged" if state.converged else "⏹️ Stopped"

    return f"""# Card Balance Diagnostic Report
        **Generated:** {timestamp}
        **Status:** {status}
        **Iterations:** {state.iteration}/{state.max_iterations}
        **Final Fitness:** {state.fitness_score:.3f}/1.0

        ---"""


def _format_stopping_reason(state: BalanceState) -> str:
    """Format the stopping reason with detailed explanation.

    Args:
        state: Final BalanceState after balancing completes

    Returns:
        Markdown-formatted stopping reason section
    """
    if not state.stopping_reason:
        return "## 🛑 Why Did Balancing Stop?\n\n*No stopping reason available (older session or manual stop)*"

    # Parse the stopping reason type
    reason_type = "UNKNOWN"
    if state.stopping_reason.startswith("MAX_ITERATIONS_REACHED"):
        reason_type = "MAX_ITERATIONS_REACHED"
        icon = "⏱️"
        title = "Maximum Iterations Reached"
    elif state.stopping_reason.startswith("PERFECT_BALANCE_ACHIEVED"):
        reason_type = "PERFECT_BALANCE_ACHIEVED"
        icon = "✅"
        title = "Perfect Balance Achieved"
    elif state.stopping_reason.startswith("FITNESS_PLATEAU_DETECTED"):
        reason_type = "FITNESS_PLATEAU_DETECTED"
        icon = "📊"
        title = "Fitness Plateau Detected"
    else:
        icon = "ℹ️"
        title = "Balancing Stopped"

    # Format the stopping reason with appropriate styling
    lines = [f"## {icon} Why Did Balancing Stop?\n"]
    lines.append(f"**Reason:** {title}\n")

    # Split the reason into lines and format nicely
    reason_lines = state.stopping_reason.split('\n')
    lines.append("**Details:**")
    for line in reason_lines:
        line = line.strip()
        if line:
            # Indent continuation lines
            if line.startswith("Goals Met") or line.startswith("Goals Failed") or line.startswith("Note:") or line.startswith("Consider:"):
                lines.append(f"  {line}")
            else:
                lines.append(f"{line}")

    # Add recommendations based on reason type
    if reason_type == "FITNESS_PLATEAU_DETECTED":
        lines.append("\n**💡 Recommendations:**")
        lines.append("- **Review agent proposals**: Check if agents are making meaningful changes in the Agent Reasoning section")
        lines.append("- **Analyze agent diversity**: Ensure different agents are being selected (see Convergence Analysis)")
        lines.append("- **Check for agent conflicts**: Multiple agents might be fighting each other, causing oscillation")
        lines.append("- **Compare with baseline**: If previous runs achieved higher fitness, investigate what changed")
    elif reason_type == "MAX_ITERATIONS_REACHED":
        lines.append("\n**💡 Recommendations:**")
        lines.append("- **Review fitness trend**: Check if fitness was still improving steadily (see Convergence Analysis)")
        lines.append("- **Increase iterations**: If progress was steady, extend max_iterations to allow more time")
        lines.append("- **Check for oscillation**: If fitness is bouncing up/down, agents may be fighting each other")

    return "\n".join(lines)


def _format_executive_summary(state: BalanceState) -> str:
    """Format executive summary with key findings."""
    metrics = state.current_metrics
    goals = state.balance_goals

    # Determine balance status
    if metrics is None:
        balance_status = "❌ No metrics available"
        issues = ["No simulation data available"]
    else:
        issues = []

        # Check win rates
        target_min = goals.target_winrate_min * 100
        target_max = goals.target_winrate_max * 100

        aggro_ok = target_min <= metrics["aggro_wr"] * 100 <= target_max
        control_ok = target_min <= metrics["control_wr"] * 100 <= target_max
        midrange_ok = target_min <= metrics["midrange_wr"] * 100 <= target_max

        if not aggro_ok:
            issues.append(f"Aggro win rate {metrics['aggro_wr']*100:.1f}% outside target {target_min:.0f}-{target_max:.0f}%")
        if not control_ok:
            issues.append(f"Control win rate {metrics['control_wr']*100:.1f}% outside target {target_min:.0f}-{target_max:.0f}%")
        if not midrange_ok:
            issues.append(f"Midrange win rate {metrics['midrange_wr']*100:.1f}% outside target {target_min:.0f}-{target_max:.0f}%")

        # Check game duration
        duration_ok = goals.target_turns_min <= metrics["avg_turns"] <= goals.target_turns_max
        if not duration_ok:
            issues.append(f"Game duration {metrics['avg_turns']:.1f} turns outside target {goals.target_turns_min}-{goals.target_turns_max}")

        if not issues:
            balance_status = "✅ All balance goals achieved"
        else:
            balance_status = "⚠️ Balance goals not fully met"

    # Convergence status
    if state.converged:
        convergence_info = "✅ Agent converged successfully"
    elif state.iteration >= state.max_iterations:
        convergence_info = "⏱️ Max iterations reached"
    else:
        convergence_info = "⏹️ Manually stopped"

    # Count modifications from reasoning_log
    total_mods = 0
    iterations_with_mods = 0

    for log in state.reasoning_log:
        if isinstance(log, dict):
            selected_agent_id = log.get("selected_agent", "")
            all_proposals_obj = log.get("all_proposals", [])

            if isinstance(all_proposals_obj, list):
                for proposal in all_proposals_obj:
                    if isinstance(proposal, dict) and proposal.get("agent_id") == selected_agent_id:
                        actions_obj = proposal.get("proposed_changes", [])
                        if isinstance(actions_obj, list):
                            num_actions = len(actions_obj)
                            total_mods += num_actions
                            if num_actions > 0:
                                iterations_with_mods += 1
                        break

    iterations_stuck = state.iteration - iterations_with_mods

    summary = f"""## 🎯 Executive Summary
        **Balance Status:** {balance_status}
        **Convergence:** {convergence_info}
        **Modifications:** {total_mods} changes across {iterations_with_mods} iterations
        **Stuck Iterations:** {iterations_stuck} (no modifications made)
        """

    if issues:
        summary += "\n**Issues Identified:**\n"
        for issue in issues:
            summary += f"- {issue}\n"

    return summary


def _format_balance_metrics(state: BalanceState) -> str:
    """Format final balance metrics."""
    metrics = state.current_metrics
    goals = state.balance_goals

    if metrics is None:
        return "## 📊 Balance Metrics\n\n*No metrics available*"

    def format_metric(value: float, min_val: float, max_val: float, is_percentage: bool = True) -> str:
        """Format a metric with target range and status indicator."""
        if is_percentage:
            display = f"{value*100:.1f}%"
            target = f"{min_val:.0f}-{max_val:.0f}%"
        else:
            display = f"{value:.1f}"
            target = f"{min_val:.0f}-{max_val:.0f}"

        in_range = min_val <= (value * 100 if is_percentage else value) <= max_val
        status = "✅" if in_range else "❌"

        return f"{display} (Target: {target}) {status}"

    return f"""## 📊 Balance Metrics
        **Win Rates:**
        - **Aggro:** {format_metric(metrics["aggro_wr"], goals.target_winrate_min * 100, goals.target_winrate_max * 100)}
        - **Control:** {format_metric(metrics["control_wr"], goals.target_winrate_min * 100, goals.target_winrate_max * 100)}
        - **Midrange:** {format_metric(metrics["midrange_wr"], goals.target_winrate_min * 100, goals.target_winrate_max * 100)}

        **Game Duration:**
        - **Average Turns:** {format_metric(metrics["avg_turns"], goals.target_turns_min, goals.target_turns_max, is_percentage=False)}

        **Fitness Score:** {state.fitness_score:.3f}/1.0"""


def _format_agent_reasoning_log(state: BalanceState) -> str:
    """Format iteration-by-iteration agent reasoning and actions."""
    if not state.reasoning_log:
        return "## 🤖 Agent Reasoning & Decision Making\n\n*No history available*"

    log_lines = ["## 🤖 Agent Reasoning & Decision Making\n"]

    for log in state.reasoning_log:
        if not isinstance(log, dict):
            continue

        iteration = log.get("iteration", 0)
        selected_agent_name = log.get("selected_agent_name", "Unknown Agent")
        fitness = log.get("fitness_score", 0.0)

        # Find the selected agent's proposal to get reasoning and actions
        selected_agent_id = log.get("selected_agent", "")
        selected_proposal = None

        all_proposals_obj = log.get("all_proposals", [])
        if isinstance(all_proposals_obj, list):
            for proposal in all_proposals_obj:
                if isinstance(proposal, dict) and proposal.get("agent_id") == selected_agent_id:
                    selected_proposal = proposal
                    break

        if selected_proposal is None:
            continue

        reasoning = selected_proposal.get("reasoning", "No reasoning provided")
        actions_obj = selected_proposal.get("proposed_changes", [])

        # Type check actions
        actions = actions_obj if isinstance(actions_obj, list) else []

        log_lines.append(f"### Iteration {iteration} | Fitness: {fitness:.3f} | Agent: {selected_agent_name}\n")
        log_lines.append("**Agent Reasoning:**\n")
        log_lines.append(f"{reasoning}\n")

        if actions:
            log_lines.append("**Actions Taken:**\n")
            for action in actions:
                if not isinstance(action, dict):
                    continue
                card = action.get("card", "Unknown")
                stat_type = action.get("type", "Unknown")
                old_val = action.get("old_value", "?")
                new_val = action.get("new_value", "?")
                log_lines.append(f"- `{card}` | {stat_type}: {old_val} → {new_val}")
        else:
            log_lines.append("**Actions Taken:** No modifications\n")

        log_lines.append("")  # Blank line between iterations

    return "\n".join(log_lines)


def _format_card_modifications(state: BalanceState) -> str:
    """Format before/after comparison of all cards."""
    original = {card.name: card for card in state.original_cards}
    current = {card.name: card for card in state.current_cards}

    # Calculate modification counts per card from reasoning_log
    mod_counts: dict[str, int] = {}
    for log in state.reasoning_log:
        if not isinstance(log, dict):
            continue

        selected_agent_id = log.get("selected_agent", "")
        all_proposals_obj = log.get("all_proposals", [])

        if isinstance(all_proposals_obj, list):
            for proposal in all_proposals_obj:
                if isinstance(proposal, dict) and proposal.get("agent_id") == selected_agent_id:
                    actions_obj = proposal.get("proposed_changes", [])
                    if isinstance(actions_obj, list):
                        for action in actions_obj:
                            if isinstance(action, dict):
                                card_name = action.get("card", "")
                                mod_counts[card_name] = mod_counts.get(card_name, 0) + 1
                    break

    lines = ["## 🔧 Card Modification Analysis\n"]

    # Summary statistics
    total_cards = len(state.current_cards)
    modified_cards = sum(1 for name in current if _card_was_modified(original.get(name), current[name]))
    total_mods = sum(mod_counts.values())

    lines.append(f"**Summary:** {modified_cards}/{total_cards} cards modified, {total_mods} total changes\n")

    # Detailed comparison table
    lines.append("### Card Comparison Table\n")
    lines.append("| Card | Stat | Original | Current | Change | Modifications |")
    lines.append("|------|------|----------|---------|--------|---------------|")

    for name in sorted(current.keys()):
        orig = original.get(name)
        curr = current[name]
        mods = mod_counts.get(name, 0)

        if orig is None:
            continue

        # Check each stat
        if orig.cost != curr.cost:
            change = curr.cost - orig.cost
            lines.append(f"| {name} | Cost | {orig.cost} | {curr.cost} | {change:+d} | {mods} |")

        if orig.damage != curr.damage:
            change = curr.damage - orig.damage
            lines.append(f"| {name} | Damage | {orig.damage} | {curr.damage} | {change:+d} | {mods} |")

        if orig.healing != curr.healing:
            change = curr.healing - orig.healing
            lines.append(f"| {name} | Healing | {orig.healing} | {curr.healing} | {change:+d} | {mods} |")

        if orig.armor != curr.armor:
            change = curr.armor - orig.armor
            lines.append(f"| {name} | Armor | {orig.armor} | {curr.armor} | {change:+d} | {mods} |")

    # Most/least modified cards
    if mod_counts:
        most_modified = sorted(mod_counts.items(), key=lambda x: x[1], reverse=True)[:3]
        lines.append("\n### Most Modified Cards\n")
        for card_name, count in most_modified:
            lines.append(f"- **{card_name}**: {count} changes")

    # Outlier cards
    if state.outlier_boundaries:
        lines.append("\n### Outlier Cards (Special Boundaries)\n")
        for card_name, min_ratio in state.outlier_boundaries.items():
            lines.append(f"- **{card_name}**: Custom min_ratio = {min_ratio:.2f}")

    return "\n".join(lines)


def _card_was_modified(original: Card | None, current: Card) -> bool:
    """Check if a card was modified from its original state."""
    if original is None:
        return False

    return (
        original.cost != current.cost
        or original.damage != current.damage
        or original.healing != current.healing
        or original.armor != current.armor
    )


def _format_convergence_analysis(state: BalanceState) -> str:
    """Format convergence and stuckness diagnostic information."""
    lines = ["## 🔍 Convergence & Stuckness Analysis\n"]

    # Agent strategy changes (from reasoning_log)
    agent_names = []
    has_actions_list = []

    for log in state.reasoning_log:
        if isinstance(log, dict):
            agent_name = log.get("selected_agent_name", "Unknown")
            agent_names.append(agent_name)

            # Check if there were actions
            selected_agent_id = log.get("selected_agent", "")
            has_actions = False
            all_proposals_obj = log.get("all_proposals", [])
            if isinstance(all_proposals_obj, list):
                for proposal in all_proposals_obj:
                    if isinstance(proposal, dict) and proposal.get("agent_id") == selected_agent_id:
                        actions_obj = proposal.get("proposed_changes", [])
                        has_actions = isinstance(actions_obj, list) and len(actions_obj) > 0
                        break
            has_actions_list.append(has_actions)

    unique_agents = set(agent_names)
    agent_changes = sum(1 for i in range(1, len(agent_names)) if agent_names[i] != agent_names[i-1])

    lines.append(f"**Agent Changes:** {agent_changes} times")
    lines.append(f"**Unique Agents Used:** {len(unique_agents)}")
    lines.append(f"**Agents:** {', '.join(sorted(unique_agents))}\n")

    # Stuck iterations analysis
    iterations_with_mods = sum(1 for has_actions in has_actions_list if has_actions)
    iterations_stuck = sum(1 for has_actions in has_actions_list if not has_actions)

    lines.append(f"**Productive Iterations:** {iterations_with_mods}")
    lines.append(f"**Stuck Iterations:** {iterations_stuck}\n")

    if iterations_stuck > 0:
        # Find longest stuck streak
        stuck_streaks = []
        current_streak = 1
        for i in range(1, len(has_actions_list)):
            if not has_actions_list[i] and not has_actions_list[i-1]:
                current_streak += 1
            else:
                if current_streak > 1:
                    stuck_streaks.append(current_streak)
                current_streak = 1
        if current_streak > 1:
            stuck_streaks.append(current_streak)

        if stuck_streaks:
            max_streak = max(stuck_streaks)
            lines.append(f"**Longest Stuck Streak:** {max_streak} consecutive iterations\n")

    # Boundary progression
    if state.boundary_change_history:
        lines.append("### Progressive Boundary Adjustments\n")
        for i, change in enumerate(state.boundary_change_history):
            iteration = change.get("iteration", "?")
            old_ratio = change.get("old_min_ratio", "?")
            new_ratio = change.get("new_min_ratio", "?")
            reason = change.get("reason", "")

            # Format ratios as floats if available, otherwise as strings
            old_str = f"{old_ratio:.2f}" if isinstance(old_ratio, (int, float)) else str(old_ratio)
            new_str = f"{new_ratio:.2f}" if isinstance(new_ratio, (int, float)) else str(new_ratio)

            lines.append(f"{i+1}. **Iteration {iteration}:** {old_str} → {new_str} ({reason})")
        lines.append("")
    else:
        lines.append("**Boundary Adjustments:** None (boundaries remained at initial values)\n")

    # Regression/checkpoint events
    checkpoint_created = state.best_checkpoint_cards is not None
    lines.append(f"**Best Fitness Checkpoint:** {state.best_checkpoint_fitness:.3f}")
    lines.append(f"**Checkpoint Created:** {'Yes' if checkpoint_created else 'No'}")

    if state.fitness_score < state.best_checkpoint_fitness - config.REGRESSION_THRESHOLD:
        lines.append("⚠️ **Warning:** Current fitness significantly lower than best checkpoint (potential regression)")

    return "\n".join(lines)


def _format_technical_configuration(state: BalanceState) -> str:
    """Format technical configuration details."""
    rules = state.game_config
    goals = state.balance_goals

    return f"""## ⚙️ Technical Configuration
        ### Game Rules
        - **Starting Health:** {rules.starting_hp} HP
        - **Starting Mana:** {rules.starting_mana}
        - **Max Mana:** {rules.max_mana}
        - **Mana Gained Per Turn:** {rules.mana_per_turn}
        - **Game Type:** {rules.game_type}
        - **Taunt Enabled:** {rules.taunt_enabled}

        ### Balance Goals
        - **Target Win Rate Range:** {goals.target_winrate_min*100:.0f}-{goals.target_winrate_max*100:.0f}%
        - **Target Game Duration:** {goals.target_turns_min}-{goals.target_turns_max} turns
        - **Win Rate Weight:** {goals.winrate_weight}
        - **Duration Weight:** {goals.duration_weight}

        ### Simulation Parameters
        - **Simulations Per Matchup:** {config.NUM_SIMULATIONS}
        - **Max Turns Per Game:** {config.MAX_TURNS}
        - **Deck Size:** {config.DECK_SIZE}
        - **Max Card Duplicates:** {config.MAX_DUPLICATES}

        ### Progressive Boundaries
        - **Initial Min Ratio:** 0.50 (50% of original)
        - **Final Min Ratio:** {state.current_min_ratio:.2f}
        - **Max Ratio:** {state.current_max_ratio:.2f}
        - **Boundary Adjustments Made:** {len(state.boundary_change_history)}"""
