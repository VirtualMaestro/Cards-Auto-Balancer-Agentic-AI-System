"""
Schema converters for transforming between API schemas and domain models.

This module provides conversion utilities to transform API request/response
schemas into domain objects used by the service layer and vice versa.
"""

from typing import cast

from fastapi import HTTPException
from pydantic import ValidationError

from src.api.schemas import CardSchema, BalanceGoalsSchema, GameConfigSchema
from src.models.card import Card, CardEffect
from src.models.game_state import BalanceGoals, GameConfig


class SchemaConverter:
    """Utilities for converting between API schemas and domain models."""

    @staticmethod
    def card_schema_to_card(card_schema: CardSchema) -> Card:
        """Convert API CardSchema to domain Card model.

        Args:
            card_schema: API card schema

        Returns:
            Card: Domain card model

        Raises:
            HTTPException: If validation fails (422)
        """
        try:
            return Card(
                name=card_schema.name,
                cost=card_schema.cost,
                damage=card_schema.damage,
                healing=card_schema.healing,
                armor=card_schema.armor,
                card_type=card_schema.card_type,
                effects=cast(list[CardEffect], card_schema.effects.split("|") if card_schema.effects else [])
            )
        except ValidationError as e:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid card data for '{card_schema.name}': {e}",
            )

    @staticmethod
    def cards_schema_to_cards(cards_schema: list[CardSchema]) -> list[Card]:
        """Convert list of API CardSchema to list of domain Card models.

        Args:
            cards_schema: List of API card schemas

        Returns:
            list[Card]: List of domain card models

        Raises:
            HTTPException: If validation fails (422)
        """
        return [SchemaConverter.card_schema_to_card(card) for card in cards_schema]

    @staticmethod
    def card_to_card_schema(card: Card) -> CardSchema:
        """Convert domain Card model to API CardSchema.

        Args:
            card: Domain card model

        Returns:
            CardSchema: API card schema
        """
        return CardSchema(
            name=card.name,
            cost=card.cost,
            damage=card.damage,
            healing=card.healing,
            armor=card.armor,
            card_type=card.card_type,
            effects="|".join(card.effects) if card.effects else "",
        )

    @staticmethod
    def cards_to_cards_schema(cards: list[Card]) -> list[CardSchema]:
        """Convert list of domain Card models to list of API CardSchema.

        Args:
            cards: List of domain card models

        Returns:
            list[CardSchema]: List of API card schemas
        """
        return [SchemaConverter.card_to_card_schema(card) for card in cards]

    @staticmethod
    def game_config_schema_to_game_config(config_schema: GameConfigSchema) -> GameConfig:
        """Convert API GameConfigSchema to domain GameConfig model.

        Args:
            config_schema: API game config schema

        Returns:
            GameConfig: Domain game config model

        Raises:
            HTTPException: If validation fails (422)
        """
        try:
            return GameConfig(
                starting_hp=config_schema.starting_hp,
                starting_mana=config_schema.starting_mana,
                max_mana=config_schema.max_mana,
                mana_per_turn=config_schema.mana_per_turn,
            )
        except ValidationError as e:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid game configuration: {e}",
            )

    @staticmethod
    def balance_goals_schema_to_balance_goals(
        goals_schema: BalanceGoalsSchema,
    ) -> BalanceGoals:
        """Convert API BalanceGoalsSchema to domain BalanceGoals model.

        Args:
            goals_schema: API balance goals schema

        Returns:
            BalanceGoals: Domain balance goals model

        Raises:
            HTTPException: If validation fails (422)
        """
        try:
            return BalanceGoals(
                target_winrate_min=goals_schema.target_winrate_min,
                target_winrate_max=goals_schema.target_winrate_max,
                target_turns_min=goals_schema.target_turns_min,
                target_turns_max=goals_schema.target_turns_max,
            )
        except ValidationError as e:
            raise HTTPException(
                status_code=422,
                detail=f"Invalid balance goals: {e}",
            )
