"""
Service layer for Card Battle Auto-Balancer.

This module provides the business logic layer that decouples the UI from the
orchestrator and database layers. It enables multiple frontend types (Gradio,
CLI, REST API) to share the same core business logic.

Classes:
    BalancingService: Core balancing orchestration and state management
    SessionManager: Session lifecycle and in-memory tracking
    ExportService: CSV and diagnostic report export utilities
"""

from src.service.balancing_service import BalancingService
from src.service.export_service import ExportService
from src.service.session_manager import SessionManager

__all__ = [
    "BalancingService",
    "ExportService",
    "SessionManager",
]
