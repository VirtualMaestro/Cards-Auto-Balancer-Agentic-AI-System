"""Game mechanics and combat game_config.

This module implements the turn-based card battle game logic including
player state, mana system, spell/minion mechanics, and combat resolution.
"""

import random
from dataclasses import dataclass, field
from enum import StrEnum

from src.models.card import Card, CardEffect, CardType
from src.models.game_state import GameConfig


class GameOutcome(StrEnum):
    """Possible outcomes of a game battle.

    This enum provides type safety for game outcomes used throughout the
    simulation system to track winners and calculate statistics.

    Values:
        PLAYER1: First player won the game
        PLAYER2: Second player won the game
        DRAW: Game ended in a draw (both players dead or turn limit reached)

    Usage:
        >>> GameOutcome.PLAYER1
        'player1'
        >>> GameOutcome("player2")
        <GameOutcome.PLAYER2: 'player2'>
    """
    PLAYER1 = "player1"
    PLAYER2 = "player2"
    DRAW = "draw"


@dataclass
class Minion:
    """A minion on the board.

    Attributes:
        card: The card this minion represents
        current_armor: Current HP of the minion
        has_attacked: Whether minion has attacked this turn
    """
    card: Card
    current_armor: int
    has_attacked: bool = False

    def can_attack(self) -> bool:
        """Check if minion can attack this turn."""
        return not self.has_attacked and self.current_armor > 0

    def has_taunt(self) -> bool:
        """Check if minion has taunt."""
        return CardEffect.TAUNT in self.card.effects

    def take_damage(self, damage: int) -> None:
        """Apply damage to minion."""
        self.current_armor = max(0, self.current_armor - damage)

    def is_alive(self) -> bool:
        """Check if minion is still alive."""
        return self.current_armor > 0


@dataclass
class PlayerState:
    """State of a single player.

    Attributes:
        hp: Current health points
        mana: Current mana available
        max_mana: Maximum mana pool
        deck: Cards remaining in deck
        hand: Cards in hand
        board: Minions on board (persistent units)
        total_damage_dealt: Total damage dealt this game (for stats)
    """
    hp: int
    mana: int
    max_mana: int
    deck: list[Card] = field(default_factory=list)
    hand: list[Card] = field(default_factory=list)
    board: list[Minion] = field(default_factory=list)
    total_damage_dealt: int = 0

    def is_alive(self) -> bool:
        """Check if player is still alive."""
        return self.hp > 0

    def can_afford(self, card: Card) -> bool:
        """Check if player can afford to play a card."""
        return self.mana >= card.cost

    def spend_mana(self, amount: int) -> None:
        """Spend mana (assumes affordability already checked)."""
        self.mana = max(0, self.mana - amount)

    def take_damage(self, damage: int) -> None:
        """Apply damage to player HP."""
        self.hp = max(0, self.hp - damage)

    def heal(self, amount: int) -> None:
        """Heal player HP."""
        self.hp += amount

    def draw_card(self) -> Card | None:
        """Draw a card from deck to hand. Returns None if deck empty."""
        if self.deck:
            card = self.deck.pop(0)
            self.hand.append(card)
            return card
        return None

    def refill_mana(self, game_config: GameConfig) -> None:
        """Refill mana at start of turn."""
        self.max_mana = min(self.max_mana + game_config.mana_per_turn, game_config.max_mana)
        self.mana = self.max_mana

    def reset_minions_attack(self) -> None:
        """Reset all minions' attack status at start of turn."""
        for minion in self.board:
            minion.has_attacked = False

    def remove_dead_minions(self) -> None:
        """Remove dead minions from board."""
        self.board = [m for m in self.board if m.is_alive()]


class _GameEngine:
    """Core game engine handling combat mechanics.

    This class implements the actual game logic including playing cards,
    combat resolution, and turn processing. This is an internal implementation
    detail of GameState - external code should use GameState instead.
    """

    def __init__(self, game_config: GameConfig):
        """Initialize game engine with game configuration.

        Args:
            game_config: Game game_config configuration
        """
        self.game_config: GameConfig = game_config

    def _play_spell(self, spell: Card, caster: PlayerState, opponent: PlayerState) -> None:
        """Play a spell card (instant effect).

        Args:
            spell: The spell card to play
            caster: The player casting the spell
            opponent: The opponent player
        """
        # Spend mana
        caster.spend_mana(spell.cost)

        # Apply damage to opponent
        if spell.damage > 0:
            opponent.take_damage(spell.damage)
            caster.total_damage_dealt += spell.damage

        # Apply healing to caster
        if spell.healing > 0:
            caster.heal(spell.healing)

        # Note: Other effects (burn, attack_boost) would be implemented here
        # For PoC, focusing on core damage/healing

    def _play_minion(self, minion_card: Card, caster: PlayerState) -> None:
        """Play a minion card (persistent unit).

        Args:
            minion_card: The minion card to play
            caster: The player playing the minion
        """
        # Spend mana
        caster.spend_mana(minion_card.cost)

        # Create minion on board with full armor
        minion = Minion(
            card=minion_card,
            current_armor=minion_card.armor,
            has_attacked=False
        )
        caster.board.append(minion)

    def _minion_attack(self, attacker: Minion, defender: PlayerState) -> None:
        """Execute a minion attack.

        Args:
            attacker: The attacking minion
            defender: The defending player
        """
        # Deal damage to defender's HP
        damage = attacker.card.damage
        defender.take_damage(damage)

        # Mark as attacked
        attacker.has_attacked = True

    def resolve_minion_combat(self, attacker: PlayerState, defender: PlayerState) -> None:
        """Resolve all minion attacks for the active player.

        Implements taunt mechanic: must attack taunt minions first.

        Args:
            attacker: The attacking player
            defender: The defending player
        """
        # Debug validation
        if not isinstance(attacker, PlayerState):
            raise TypeError(f"Expected PlayerState for attacker, got {type(attacker)}: {attacker}")
        if not isinstance(defender, PlayerState):
            raise TypeError(f"Expected PlayerState for defender, got {type(defender)}: {defender}")
        if not isinstance(attacker.board, list):
            raise TypeError(f"Expected list for attacker.board, got {type(attacker.board)}: {attacker.board}")

        # Check if defender has taunt minions
        taunt_minions = [m for m in defender.board if m.has_taunt() and m.is_alive()]

        for minion in attacker.board:
            if not minion.can_attack():
                continue

            if taunt_minions:
                # Must attack taunt minions first
                target = taunt_minions[0]
                self._minion_vs_minion(minion, target, attacker, defender)
                # Remove if dead
                if not target.is_alive():
                    taunt_minions.remove(target)
            else:
                # Attack player directly
                self._minion_attack(minion, defender)
                attacker.total_damage_dealt += minion.card.damage

    def _minion_vs_minion(
        self,
        attacker: Minion,
        defender: Minion,
        attacker_player: PlayerState,
        defender_player: PlayerState
    ) -> None:
        """Resolve combat between two minions.

        Args:
            attacker: Attacking minion
            defender: Defending minion
            attacker_player: Player controlling attacker
            defender_player: Player controlling defender
        """
        # Both minions deal damage to each other
        attacker_damage: int = attacker.card.damage
        defender_damage: int = defender.card.damage

        defender.take_damage(attacker_damage)
        attacker.take_damage(defender_damage)

        # Track damage dealt by both players
        attacker_player.total_damage_dealt += attacker_damage
        defender_player.total_damage_dealt += defender_damage

        # Mark attacker as having attacked
        attacker.has_attacked = True


class GameState:
    """Complete game state for a battle.

    Attributes:
        player1: First player state
        player2: Second player state
        turn: Current turn number
        game_config: Game game_config
        engine: Game engine for mechanics
    """

    def __init__(
        self,
        deck1: list[Card],
        deck2: list[Card],
        game_config: GameConfig
    ):
        """Initialize game state with two decks.

        Args:
            deck1: Player 1's deck (will be shuffled)
            deck2: Player 2's deck (will be shuffled)
            game_config: Game game_config configuration
        """
        self.game_config: GameConfig = game_config
        self.engine: _GameEngine = _GameEngine(game_config)
        self.turn: int = 0

        # Shuffle decks
        deck1_shuffled = deck1.copy()
        deck2_shuffled = deck2.copy()
        random.shuffle(deck1_shuffled)
        random.shuffle(deck2_shuffled)

        # Initialize player states
        self.player1: PlayerState = PlayerState(
            hp=game_config.starting_hp,
            mana=game_config.starting_mana,
            max_mana=game_config.starting_mana,
            deck=deck1_shuffled,
            hand=[],
            board=[],
            total_damage_dealt=0
        )

        self.player2: PlayerState = PlayerState(
            hp=game_config.starting_hp,
            mana=game_config.starting_mana,
            max_mana=game_config.starting_mana,
            deck=deck2_shuffled,
            hand=[],
            board=[],
            total_damage_dealt=0
        )

        # Draw starting hands (3 cards each)
        for _ in range(3):
            _ = self.player1.draw_card()
            _ = self.player2.draw_card()

    def is_game_over(self) -> bool:
        """Check if game is over."""
        # Debug validation
        if not isinstance(self.player1, PlayerState):
            raise TypeError(f"Expected PlayerState for self.player1, got {type(self.player1)}: {self.player1}")
        if not isinstance(self.player2, PlayerState):
            raise TypeError(f"Expected PlayerState for self.player2, got {type(self.player2)}: {self.player2}")

        return not self.player1.is_alive() or not self.player2.is_alive()

    def get_winner(self) -> GameOutcome:
        """Get winner of the game.

        Returns:
            GameOutcome enum: PLAYER1, PLAYER2, or DRAW
        """
        p1_alive = self.player1.is_alive()
        p2_alive = self.player2.is_alive()

        if p1_alive and not p2_alive:
            return GameOutcome.PLAYER1
        elif p2_alive and not p1_alive:
            return GameOutcome.PLAYER2
        else:
            return GameOutcome.DRAW  # Both dead or both alive (turn limit)

    def play_turn(self, active_player: PlayerState, opponent: PlayerState) -> None:
        """Execute one player's turn.

        Args:
            active_player: The player taking their turn
            opponent: The opponent player
        """

        # 1. Refill mana
        active_player.refill_mana(self.game_config)

        # 2. Draw card
        _ = active_player.draw_card()

        # 3. Reset minions
        active_player.reset_minions_attack()

        # 4. Play cards (greedy AI: play highest cost cards possible)
        self._play_cards_greedy(active_player, opponent)

        # 5. Minions attack
        self.engine.resolve_minion_combat(active_player, opponent)

        # 6. Remove dead minions
        active_player.remove_dead_minions()
        opponent.remove_dead_minions()

    def _play_cards_greedy(self, player: PlayerState, opponent: PlayerState) -> None:
        """Play cards using greedy strategy (highest cost first).

        Args:
            player: The player playing cards
            opponent: The opponent player
        """
        # Sort hand by cost (descending)
        player.hand.sort(key=lambda c: c.cost, reverse=True)

        # Play cards while we can afford them
        cards_to_remove: list[Card] = []
        for card in player.hand:
            if not player.can_afford(card):
                continue

            match card.card_type:
                case CardType.SPELL:
                    self.engine._play_spell(card, player, opponent)
                    _ = cards_to_remove.append(card)
                case CardType.MINION:
                    self.engine._play_minion(card, player)
                    _ = cards_to_remove.append(card)

        # Remove played cards from hand
        for card in cards_to_remove:
            player.hand.remove(card)

    def advance_turn(self) -> None:
        """Advance to next turn."""
        self.turn += 1

        # Alternate turns: odd turns = player1, even turns = player2
        if self.turn % 2 == 1:
            self.play_turn(self.player1, self.player2)
        else:
            self.play_turn(self.player2, self.player1)
