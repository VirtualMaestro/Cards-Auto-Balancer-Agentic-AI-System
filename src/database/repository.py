"""Repository pattern for database operations.

This module provides SessionRepository for async database operations
on balancing sessions, iterations, and agent proposals.
"""

import logging
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from src.orchestration.types import AgentType
from src.database.models import BalancingSession, IterationRecord, AgentProposalRecord

logger = logging.getLogger(__name__)


class SessionRepository:
    """Repository for database operations on balancing sessions.

    Encapsulates all database logic for sessions, iterations, and proposals
    using async SQLAlchemy operations.
    """

    def __init__(self, db_session: AsyncSession):
        """Initialize repository with database session.

        Args:
            db_session: Async SQLAlchemy session
        """
        self.db = db_session

    async def create_session(
        self,
        session_id: str,
        user_id: str | None,
        game_rules: dict[str, Any],
        balance_goals: dict[str, Any],
        original_cards: list[dict[str, Any]],
        max_iterations: int,
    ) -> BalancingSession:
        """Create a new balancing session.

        Args:
            session_id: UUID for the session
            user_id: Optional user identifier
            game_rules: Game rules configuration
            balance_goals: Balance goals configuration
            original_cards: Initial card data
            max_iterations: Maximum iterations configured

        Returns:
            Created BalancingSession

        Raises:
            Exception: If database operation fails
        """
        session = BalancingSession(
            id=session_id,
            user_id=user_id,
            status="running",
            game_rules=game_rules,
            balance_goals=balance_goals,
            original_cards=original_cards,
            max_iterations=max_iterations,
        )
        self.db.add(session)
        await self.db.commit()
        await self.db.refresh(session)

        logger.info(f"Created session {session_id}")
        return session

    async def get_session(self, session_id: str) -> BalancingSession | None:
        """Get session by ID with all related data.

        Args:
            session_id: Session UUID

        Returns:
            BalancingSession with iterations and proposals loaded, or None if not found
        """
        result = await self.db.execute(
            select(BalancingSession)
            .options(
                selectinload(BalancingSession.iterations),
                selectinload(BalancingSession.agent_proposals),
            )
            .where(BalancingSession.id == session_id)
        )
        return result.scalar_one_or_none()

    async def update_session_progress(
        self,
        session_id: str,
        iteration: int,
        fitness: float,
        converged: bool,
        stuck_counter: int,
        progressive_boundaries: dict[str, Any] | None = None,
        best_fitness_window: list[float] | None = None,
        iterations_since_last_modification: int | None = None,
    ) -> None:
        """Update session progress after iteration.

        Args:
            session_id: Session UUID
            iteration: Current iteration number
            fitness: Current fitness score
            converged: Whether balancing has converged
            stuck_counter: Iterations without improvement
            progressive_boundaries: Optional progressive boundaries state (Day 41)
            best_fitness_window: Optional last 3 fitness scores (Day 41)
            iterations_since_last_modification: Optional boundary tracking (Day 41)
        """
        update_values: dict[str, Any] = {
            "current_iteration": iteration,
            "current_fitness": fitness,
            "converged": converged,
            "stuck_counter": stuck_counter,
        }

        # Add optional Day 41 fields if provided
        if progressive_boundaries is not None:
            update_values["progressive_boundaries"] = progressive_boundaries
        if best_fitness_window is not None:
            update_values["best_fitness_window"] = best_fitness_window
        if iterations_since_last_modification is not None:
            update_values["iterations_since_last_modification"] = iterations_since_last_modification

        await self.db.execute(
            update(BalancingSession)
            .where(BalancingSession.id == session_id)
            .values(**update_values)
        )
        await self.db.commit()

        logger.debug(
            f"Updated session {session_id}: iteration={iteration}, fitness={fitness:.3f}"
        )

    async def complete_session(
        self,
        session_id: str,
        balanced_cards: list[dict[str, Any]],
        final_fitness: float,
        converged: bool,
        status: str = "completed",
    ) -> None:
        """Mark session as completed.

        Args:
            session_id: Session UUID
            balanced_cards: Final balanced card data
            final_fitness: Final fitness score achieved
            converged: Whether balancing converged
            status: Final status (default: "completed")
        """
        from datetime import datetime, timezone

        await self.db.execute(
            update(BalancingSession)
            .where(BalancingSession.id == session_id)
            .values(
                status=status,
                balanced_cards=balanced_cards,
                current_fitness=final_fitness,
                converged=converged,
                completed_at=datetime.now(timezone.utc),
            )
        )
        await self.db.commit()

        logger.info(
            f"Completed session {session_id} with status: {status}, "
            f"fitness: {final_fitness:.3f}, converged: {converged}"
        )

    async def log_iteration(
        self,
        session_id: str,
        iteration: int,
        cards_snapshot: list[dict[str, Any]],
        fitness_score: float,
        metrics: dict[str, Any],
        selected_agent_id: AgentType | str,
        reasoning: str,
        modifications: list[dict[str, Any]],
    ) -> IterationRecord:
        """Log an iteration.

        Args:
            session_id: Session UUID
            iteration: Iteration number
            cards_snapshot: Cards at this iteration
            fitness_score: Fitness score achieved
            metrics: Full metrics dictionary
            selected_agent_id: ID of selected agent (AgentType enum or string)
            reasoning: LLM-generated reasoning
            modifications: List of CardModification dicts

        Returns:
            Created IterationRecord
        """
        # Convert AgentType enum to string for database storage
        agent_id_str = selected_agent_id.value if isinstance(selected_agent_id, AgentType) else selected_agent_id

        record = IterationRecord(
            session_id=session_id,
            iteration=iteration,
            cards_snapshot=cards_snapshot,
            fitness_score=fitness_score,
            metrics=metrics,
            selected_agent_id=agent_id_str,
            reasoning=reasoning,
            modifications=modifications,
        )
        self.db.add(record)
        await self.db.commit()
        await self.db.refresh(record)

        logger.debug(f"Logged iteration {iteration} for session {session_id}")
        return record

    async def log_agent_proposal(
        self,
        session_id: str,
        iteration: int,
        agent_id: AgentType | str,
        proposed_changes: list[dict[str, Any]],
        predicted_fitness: float,
        reasoning: str,
        confidence: float,
        was_selected: bool,
        actual_fitness: float | None = None,
    ) -> AgentProposalRecord:
        """Log an agent's proposal.

        Args:
            session_id: Session UUID
            iteration: Iteration number
            agent_id: Agent identifier (AgentType enum or string)
            proposed_changes: List of CardModification dicts
            predicted_fitness: Agent's predicted fitness
            reasoning: LLM-generated reasoning
            confidence: Agent's confidence (0.0-1.0)
            was_selected: Whether this proposal was selected
            actual_fitness: Actual fitness if selected

        Returns:
            Created AgentProposalRecord
        """
        # Convert AgentType enum to string for database storage
        agent_id_str = agent_id.value if isinstance(agent_id, AgentType) else agent_id

        record = AgentProposalRecord(
            session_id=session_id,
            iteration=iteration,
            agent_id=agent_id_str,
            proposed_changes=proposed_changes,
            predicted_fitness=predicted_fitness,
            reasoning=reasoning,
            confidence=confidence,
            was_selected=was_selected,
            actual_fitness=actual_fitness,
        )
        self.db.add(record)
        await self.db.commit()
        await self.db.refresh(record)

        logger.debug(
            f"Logged proposal from {agent_id_str} for iteration {iteration} "
            f"(selected={was_selected})"
        )
        return record

    async def get_session_history(
        self,
        session_id: str,
    ) -> list[IterationRecord]:
        """Get all iterations for a session.

        Args:
            session_id: Session UUID

        Returns:
            List of IterationRecords ordered by iteration number
        """
        result = await self.db.execute(
            select(IterationRecord)
            .where(IterationRecord.session_id == session_id)
            .order_by(IterationRecord.iteration)
        )
        return list(result.scalars().all())

    async def get_agent_proposals(
        self,
        session_id: str,
        iteration: int | None = None,
    ) -> list[AgentProposalRecord]:
        """Get agent proposals for a session (optionally filtered by iteration).

        Args:
            session_id: Session UUID
            iteration: Optional iteration number to filter by

        Returns:
            List of AgentProposalRecords ordered by iteration and agent_id
        """
        query = select(AgentProposalRecord).where(
            AgentProposalRecord.session_id == session_id
        )

        if iteration is not None:
            query = query.where(AgentProposalRecord.iteration == iteration)

        query = query.order_by(
            AgentProposalRecord.iteration,
            AgentProposalRecord.agent_id
        )

        result = await self.db.execute(query)
        return list(result.scalars().all())
