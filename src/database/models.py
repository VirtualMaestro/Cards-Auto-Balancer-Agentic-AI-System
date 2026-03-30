"""SQLAlchemy database models for session persistence.

This module defines the database schema for:
- BalancingSession: Complete balancing sessions
- IterationRecord: Individual iteration snapshots
- AgentProposalRecord: Agent proposals per iteration
"""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import Column, String, Integer, Float, DateTime, Boolean, Text, JSON, ForeignKey
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


class BalancingSession(Base):
    """Represents a complete balancing session (10-20 iterations).

    Attributes:
        id: UUID session identifier
        user_id: Optional user identifier for multi-user support
        status: Session status (running, completed, failed, paused)
        created_at: Session creation timestamp
        updated_at: Last update timestamp
        completed_at: Completion timestamp
        game_rules: JSON-serialized game game_config configuration
        balance_goals: JSON-serialized balance goals
        original_cards: JSON-serialized initial card data
        balanced_cards: JSON-serialized final card data (when completed)
        current_iteration: Current iteration number
        max_iterations: Maximum iterations configured
        current_fitness: Latest fitness score
        converged: Whether balancing has converged
        stuck_counter: Iterations without improvement
        best_checkpoint_fitness: Best fitness achieved
        best_checkpoint_cards: JSON-serialized cards at best fitness
        best_checkpoint_iteration: Iteration number of best checkpoint
        progressive_boundaries: JSON-serialized progressive boundaries state (Day 41)
        best_fitness_window: JSON-serialized last 3 fitness scores (Day 41)
        iterations_since_last_modification: Boundary adjustment tracking (Day 41)
        iterations: Relationship to IterationRecords
        agent_proposals: Relationship to AgentProposalRecords
    """

    __tablename__ = "balancing_sessions"

    # Primary key
    id = Column(String(36), primary_key=True)  # UUID

    # User tracking (for multi-user support)
    user_id = Column(String(255), nullable=True, index=True)

    # Session status
    status = Column(String(20), nullable=False, index=True)
    # Values: "running", "completed", "failed", "paused"

    # Timestamps
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(
        DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )
    completed_at = Column(DateTime, nullable=True)

    # Configuration (stored as JSON)
    game_rules = Column(JSON, nullable=False)
    balance_goals = Column(JSON, nullable=False)

    # Progress tracking
    current_iteration = Column(Integer, nullable=False, default=0)
    max_iterations = Column(Integer, nullable=False)
    current_fitness = Column(Float, nullable=False, default=0.0)

    # Card data (stored as JSON)
    original_cards = Column(JSON, nullable=False)  # Initial cards
    balanced_cards = Column(JSON, nullable=True)  # Final cards (when completed)

    # Convergence tracking
    converged = Column(Boolean, nullable=False, default=False)
    stuck_counter = Column(Integer, nullable=False, default=0)

    # Best checkpoint (rollback point)
    best_checkpoint_fitness = Column(Float, nullable=False, default=0.0)
    best_checkpoint_cards = Column(JSON, nullable=True)

    # Progressive boundaries state (for resume capability) - Day 41
    progressive_boundaries = Column(JSON, nullable=True)
    # Stores: {
    #   "current_min_ratio": float,
    #   "current_max_ratio": float,
    #   "outlier_boundaries": dict[str, tuple[float, float]],
    #   "boundary_change_history": list[dict]
    # }

    best_fitness_window = Column(JSON, nullable=True)
    # Stores: [float, float, float] - Last 3 fitness scores for convergence detection

    iterations_since_last_modification = Column(Integer, nullable=False, default=0)
    # Tracks iterations without changes for boundary adjustment logic

    # Relationships
    iterations = relationship(
        "IterationRecord",
        back_populates="session",
        cascade="all, delete-orphan"
    )
    agent_proposals = relationship(
        "AgentProposalRecord",
        back_populates="session",
        cascade="all, delete-orphan"
    )

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for API responses.

        Returns:
            Dictionary representation of session
        """
        return {
            "id": self.id,
            "user_id": self.user_id,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at is not None else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at is not None else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at is not None else None,
            "current_iteration": self.current_iteration,
            "max_iterations": self.max_iterations,
            "current_fitness": self.current_fitness,
            "converged": self.converged,
        }


class IterationRecord(Base):
    """Represents one iteration in a balancing session.

    Attributes:
        id: Auto-increment primary key
        session_id: Foreign key to BalancingSession
        iteration: Iteration number (1, 2, 3, ...)
        created_at: Iteration timestamp
        cards_snapshot: JSON-serialized cards at this iteration
        fitness_score: Fitness score achieved
        metrics: JSON-serialized full metrics dictionary
        selected_agent_id: ID of agent selected this iteration
        reasoning: LLM-generated reasoning for changes
        modifications: JSON-serialized list of CardModification dicts
        session: Relationship to BalancingSession
    """

    __tablename__ = "iterations"

    # Primary key
    id = Column(Integer, primary_key=True, autoincrement=True)

    # Foreign key to session
    session_id = Column(String(36), ForeignKey("balancing_sessions.id"), nullable=False, index=True)

    # Iteration number (1, 2, 3, ...)
    iteration = Column(Integer, nullable=False, index=True)

    # Timestamp
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    # Snapshot data
    cards_snapshot = Column(JSON, nullable=False)  # Cards at this iteration
    fitness_score = Column(Float, nullable=False)
    metrics = Column(JSON, nullable=False)  # Full metrics dict

    # Agent decision
    selected_agent_id = Column(String(50), nullable=False)
    reasoning = Column(Text, nullable=False)

    # Modifications applied
    modifications = Column(JSON, nullable=False)  # List of CardModification dicts

    # Relationships
    session = relationship("BalancingSession", back_populates="iterations")

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for API responses.

        Returns:
            Dictionary representation of iteration
        """
        return {
            "id": self.id,
            "session_id": self.session_id,
            "iteration": self.iteration,
            "created_at": self.created_at.isoformat() if self.created_at is not None else None,
            "fitness_score": self.fitness_score,
            "selected_agent_id": self.selected_agent_id,
            "reasoning": self.reasoning,
            "modifications": self.modifications,
        }


class AgentProposalRecord(Base):
    """Represents one agent's proposal during an iteration.

    Attributes:
        id: Auto-increment primary key
        session_id: Foreign key to BalancingSession
        iteration: Iteration number
        agent_id: Agent identifier
        created_at: Proposal timestamp
        proposed_changes: JSON-serialized list of CardModification dicts
        predicted_fitness: Agent's predicted fitness after changes
        reasoning: LLM-generated reasoning
        confidence: Agent's confidence score (0.0-1.0)
        was_selected: Whether this proposal was selected
        actual_fitness: Actual fitness if selected (None otherwise)
        session: Relationship to BalancingSession
    """

    __tablename__ = "agent_proposals"

    # Primary key
    id = Column(Integer, primary_key=True, autoincrement=True)

    # Foreign key to session
    session_id = Column(String(36), ForeignKey("balancing_sessions.id"), nullable=False, index=True)

    # Iteration and agent
    iteration = Column(Integer, nullable=False, index=True)
    agent_id = Column(String(50), nullable=False, index=True)

    # Timestamp
    created_at = Column(DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))

    # Proposal data
    proposed_changes = Column(JSON, nullable=False)  # List of CardModification dicts
    predicted_fitness = Column(Float, nullable=False)
    reasoning = Column(Text, nullable=False)
    confidence = Column(Float, nullable=False)

    # Selection tracking
    was_selected = Column(Boolean, nullable=False, default=False, index=True)
    actual_fitness = Column(Float, nullable=True)  # Only set if selected

    # Relationships
    session = relationship("BalancingSession", back_populates="agent_proposals")

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for API responses.

        Returns:
            Dictionary representation of agent proposal
        """
        return {
            "id": self.id,
            "session_id": self.session_id,
            "iteration": self.iteration,
            "agent_id": self.agent_id,
            "created_at": self.created_at.isoformat() if self.created_at is not None else None,
            "proposed_changes": self.proposed_changes,
            "predicted_fitness": self.predicted_fitness,
            "reasoning": self.reasoning,
            "confidence": self.confidence,
            "was_selected": self.was_selected,
            "actual_fitness": self.actual_fitness,
        }
