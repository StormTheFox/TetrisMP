# -*- coding: utf-8 -*-
import pygame
import pygame.joystick
import random
import copy
import time
import threading
import asyncio
import json
import uuid
import hashlib
import socket
from queue import Queue, Empty
from typing import Dict, Any, Optional, List, Tuple, Set
from rich.console import Console
console = Console()

# ================= CONFIG =================
WIDTH = 15
HEIGHT = 30
CELL_SIZE = 10
MINI_BOARD_WIDTH = 100

PIECE_COLORS = {
    "I": (0, 255, 255),
    "O": (255, 255, 0),
    "T": (128, 0, 128),
    "S": (0, 255, 0),
    "Z": (255, 0, 0),
    "L": (255, 165, 0),
    "J": (0, 0, 255),
}

SHAPES = {
    "I": [[1, 1, 1, 1]],
    "O": [[1, 1], [1, 1]],
    "T": [[0, 1, 0], [1, 1, 1]],
    "S": [[0, 1, 1], [1, 1, 0]],
    "Z": [[1, 1, 0], [0, 1, 1]],
    "L": [[1, 0, 0], [1, 1, 1]],
    "J": [[0, 0, 1], [1, 1, 1]],
}

# Базовые бинды клавиатуры (fallback, если игрок не настроил свои)
KEYMAP = {
    1: {"hard_drop": pygame.K_q, "rotate": pygame.K_w, "left": pygame.K_a,
        "right": pygame.K_d, "soft_drop": pygame.K_s, "hold": pygame.K_e},
    2: {"hard_drop": pygame.K_r, "rotate": pygame.K_t, "left": pygame.K_f,
        "right": pygame.K_h, "soft_drop": pygame.K_g, "hold": pygame.K_y},
    3: {"hard_drop": pygame.K_u, "rotate": pygame.K_i, "left": pygame.K_j,
        "right": pygame.K_l, "soft_drop": pygame.K_k, "hold": pygame.K_o},
    4: {"hard_drop": pygame.K_RSHIFT, "rotate": pygame.K_UP, "left": pygame.K_LEFT,
        "right": pygame.K_RIGHT, "soft_drop": pygame.K_DOWN, "hold": pygame.K_RCTRL},
}

# ================= GAMEPAD CONFIG =================
GAMEPAD_AXIS_THRESHOLD = 0.5
GAMEPAD_DPAD_ACTIONS = {
    "left": pygame.CONTROLLER_BUTTON_DPAD_LEFT,
    "right": pygame.CONTROLLER_BUTTON_DPAD_RIGHT,
    "soft_drop": pygame.CONTROLLER_BUTTON_DPAD_DOWN,
}
GAMEPAD_BUTTON_ACTIONS = {
    "rotate": pygame.CONTROLLER_BUTTON_A,
    "hard_drop": pygame.CONTROLLER_BUTTON_X,
    "hold": pygame.CONTROLLER_BUTTON_Y,
    "soft_drop_alt": pygame.CONTROLLER_BUTTON_B,
}
GAMEPAD_VIBRATION_DURATION = 100
GAMEPAD_VIBRATION_STRENGTH = 0.5

DAS_DELAY = 200
DAS_REPEAT = 25
LINE_SCORES = {1: 100, 2: 250, 3: 500, 4: 1000}
GAME_MODES = ["vs", "coop", "2vs2", "lan", "global", "self_learning", "teacher_student"]
SELF_LEARNING_POPULATION = 24
SELF_LEARNING_ELITE_SIZE = 6
SELF_LEARNING_MUTATION_CHANCE = 0.35
SELF_LEARNING_MUTATION_STRENGTH = 0.10
SELF_LEARNING_RANDOM_IMMIGRANT_CHANCE = 0.08
SELF_LEARNING_DEFAULT_ITERATIONS = 20
TEACHER_STUDENT_DELAY = 5


class Log:
    @staticmethod
    def info(msg: str, timestamp: bool = True, **kwargs):
        console.print(f"[cyan]INFO[/cyan]: {msg}")

    @staticmethod
    def error(msg: str, timestamp: bool = True, **kwargs):
        console.print(f"[red]ERROR[/red]: {msg}")

    @staticmethod
    def warning(msg: str, timestamp: bool = True, **kwargs):
        console.print(f"[yellow]WARNING[/yellow]: {msg}")

    @staticmethod
    def debug(msg: str, timestamp: bool = True, **kwargs):
        console.print(f"[green]DEBUG[/green]: {msg}")


# ================= GAMEPAD MANAGER =================
class GamepadManager:
    """Менеджер геймпадов с поддержкой вибрации"""
    def __init__(self):
        pygame.joystick.init()
        self.gamepads = {}
        self.player_gamepad_map = {}
        self.vibration_enabled = True
        self._scan_gamepads()

    def _scan_gamepads(self):
        """Сканирование подключенных геймпадов"""
        self.gamepads.clear()
        for i in range(pygame.joystick.get_count()):
            joy = pygame.joystick.Joystick(i)
            joy.init()
            self.gamepads[i] = {
                "joystick": joy,
                "name": joy.get_name(),
                "id": joy.get_instance_id(),
                "guid": joy.get_guid(),
            }
            Log.info(f"Gamepad detected: {joy.get_name()} (ID: {joy.get_instance_id()})")

    def get_available_gamepads(self) -> list:
        """Возвращает список доступных геймпадов"""
        return [
            {"index": idx, "name": info["name"], "id": info["id"]}
            for idx, info in self.gamepads.items()
        ]

    def assign_gamepad_to_player(self, player_id: int, gamepad_index: int) -> bool:
        """Привязывает геймпад к игроку"""
        if gamepad_index not in self.gamepads:
            return False
        self.player_gamepad_map[player_id] = gamepad_index
        Log.info(f"Player {player_id} assigned to gamepad: {self.gamepads[gamepad_index]['name']}")
        return True

    def get_player_gamepad(self, player_id: int):
        """Возвращает геймпад игрока."""
        if player_id not in self.player_gamepad_map:
            return None
        gamepad_idx = self.player_gamepad_map[player_id]
        return self.gamepads.get(gamepad_idx, {}).get("joystick")

    def get_player_gamepad_guid(self, player_id: int):
        """GUID физического геймпада игрока — нужен для device-specific биндов."""
        if player_id not in self.player_gamepad_map:
            return None
        gamepad_idx = self.player_gamepad_map[player_id]
        return self.gamepads.get(gamepad_idx, {}).get("guid")

    def read_button(self, player_id: int, button: int) -> bool:
        """Читает состояние кнопки геймпада игрока"""
        joy = self.get_player_gamepad(player_id)
        if not joy:
            return False
        try:
            return joy.get_button(button)
        except Exception:
            return False

    def read_hat(self, player_id: int, hat: int):
        """Читает HAT/D-pad геймпада игрока."""
        joy = self.get_player_gamepad(player_id)
        if not joy:
            return (0, 0)
        try:
            return tuple(joy.get_hat(hat))
        except Exception:
            return (0, 0)

    def read_axis(self, player_id: int, axis: int) -> float:
        """Читает значение оси геймпада игрока"""
        joy = self.get_player_gamepad(player_id)
        if not joy:
            return 0.0
        try:
            value = joy.get_axis(axis)
            if abs(value) < GAMEPAD_AXIS_THRESHOLD:
                return 0.0
            return value
        except Exception:
            return 0.0

    def vibrate(self, player_id: int, duration: int = None, strength: float = None):
        """Вибрация геймпада игрока"""
        if not self.vibration_enabled:
            return
        joy = self.get_player_gamepad(player_id)
        if not joy:
            return
        duration = duration or GAMEPAD_VIBRATION_DURATION
        strength = strength or GAMEPAD_VIBRATION_STRENGTH
        try:
            if hasattr(joy, 'rumble'):
                joy.rumble(strength, strength, duration)
            elif hasattr(joy, 'set_vibration'):
                joy.set_vibration(strength, strength)
        except Exception as e:
            Log.debug(f"Vibration not supported: {e}")

    def vibrate_on_line_clear(self, player_id: int, lines: int):
        """Вибрация при очистке линий"""
        if lines == 4:
            self.vibrate(player_id, duration=300, strength=1.0)
        elif lines >= 2:
            self.vibrate(player_id, duration=200, strength=0.7)
        else:
            self.vibrate(player_id, duration=100, strength=0.4)

    def vibrate_on_hard_drop(self, player_id: int):
        """Вибрация при жестком падении"""
        self.vibrate(player_id, duration=80, strength=0.3)

    def vibrate_on_game_over(self, player_id: int):
        """Вибрация при проигрыше"""
        self.vibrate(player_id, duration=500, strength=1.0)

    def update(self):
        """Обновление состояния геймпадов (вызывать каждый кадр)"""
        events = pygame.event.get(pygame.JOYDEVICEADDED)
        if events:
            self._scan_gamepads()
        events = pygame.event.get(pygame.JOYDEVICEREMOVED)
        if events:
            self._scan_gamepads()


class GamepadConfig:
    """Конфигурация биндов геймпада"""
    def __init__(self):
        self.binds = {
            "left": {"type": "button", "value": pygame.CONTROLLER_BUTTON_DPAD_LEFT},
            "right": {"type": "button", "value": pygame.CONTROLLER_BUTTON_DPAD_RIGHT},
            "soft_drop": {"type": "button", "value": pygame.CONTROLLER_BUTTON_DPAD_DOWN},
            "rotate": {"type": "button", "value": pygame.CONTROLLER_BUTTON_A},
            "hard_drop": {"type": "button", "value": pygame.CONTROLLER_BUTTON_X},
            "hold": {"type": "button", "value": pygame.CONTROLLER_BUTTON_Y},
        }
        self.axis_binds = {
            "left": {"axis": 0, "direction": -1},
            "right": {"axis": 0, "direction": 1},
            "soft_drop": {"axis": 1, "direction": 1},
        }
        self.use_axes = True

    def to_dict(self) -> dict:
        return {
            "binds": self.binds,
            "axis_binds": self.axis_binds,
            "use_axes": self.use_axes,
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'GamepadConfig':
        config = cls()
        if not data:
            return config
        if "binds" in data:
            config.binds = data["binds"]
        if "axis_binds" in data:
            config.axis_binds = data["axis_binds"]
        if "use_axes" in data:
            config.use_axes = data["use_axes"]
        return config


# ================= PIECE & BOARD =================
class Piece:
    def __init__(self, shape_name, color):
        self.shape_name = shape_name
        self.shape = [row[:] for row in SHAPES[shape_name]]
        self.color = color
        self.x = WIDTH // 2 - len(self.shape[0]) // 2
        self.y = 0
        self.rotation = 0

    def rotate(self):
        self.shape = [list(row) for row in zip(*self.shape[::-1])]
        self.rotation = (self.rotation + 1) % 4

    def move(self, dx, dy):
        self.x += dx
        self.y += dy

    def get_cells(self):
        cells = []
        for r, row in enumerate(self.shape):
            for c, val in enumerate(row):
                if val:
                    cells.append((self.x + c, self.y + r))
        return cells


class Board:
    def __init__(self, width, height, player_color=None):
        self.width = width
        self.height = height
        self.grid = [[None for _ in range(width)] for _ in range(height)]
        self.player_color = player_color
        self.lines_cleared_total = 0
        self.score = 0

    def is_valid_position(self, piece, ignore_active_pieces=True):
        for x, y in piece.get_cells():
            if x < 0 or x >= self.width or y >= self.height:
                return False
            if y >= 0 and self.grid[y][x] is not None:
                return False
        return True

    def place_piece(self, piece):
        for x, y in piece.get_cells():
            if y >= 0:
                self.grid[y][x] = piece.color
        lines = self.clear_lines()
        self.lines_cleared_total += lines
        self.score += LINE_SCORES.get(lines, 0)
        return lines

    def clear_lines(self):
        lines_cleared = 0
        y = self.height - 1
        while y >= 0:
            if all(self.grid[y][x] is not None for x in range(self.width)):
                for yy in range(y, 0, -1):
                    self.grid[yy] = self.grid[yy - 1][:]
                self.grid[0] = [None] * self.width
                lines_cleared += 1
            else:
                y -= 1
        return lines_cleared

    def drop_height(self, piece):
        y = piece.y
        while self.is_valid_position(piece):
            y += 1
            piece.y = y
        piece.y = y - 1
        return piece.y


# ================= AI ARCHITECTURE =================
class BaseAI:
    """Универсальный ИИ для соло и кооперативного режима."""
    def __init__(self, player, config=None):
        self.player = player
        self.config = config or {}
        self.rotations = self._precompute_rotations()
        self.weights = {
            "height": -0.510066,
            "lines": 0.760666,
            "holes": -0.356630,
            "bumpiness": -0.184483,
            "well_depth": -0.15,
            "max_height": -0.35,
            "transitions": -0.03,
            "zone_penalty": -0.20,
            "collision_penalty": -0.80,
            "cooperation_bonus": 0.55,
        }
        self._plan = None
        self._is_computing = False
        self._result_queue = Queue()
        self._compute_thread = None
        self._last_move_x = None
        self._last_rotate = None
        self._stuck_counter = 0
        self._warned_none = False

    def _precompute_rotations(self):
        rotations = {}
        for name, shape in SHAPES.items():
            rots = [shape]
            s = [row[:] for row in shape]
            for _ in range(3):
                s = [list(row) for row in zip(*s[::-1])]
                rots.append(s)
            rotations[name] = rots
        return rotations

    def _grid_signature(self) -> str:
        board = self.player.board
        data = []
        for row in board.grid:
            for cell in row:
                data.append(1 if cell is not None else 0)
        piece = self.player.current_piece
        if piece:
            data.append(piece.shape_name)
            data.append(piece.rotation)
        hold = self.player.hold_piece
        if hold:
            data.append(hold.shape_name)
        for p in self.player.next_pieces[:1]:
            data.append(p.shape_name)
        return hashlib.md5(str(data).encode()).hexdigest()

    def _get_zone_range(self, player=None) -> Tuple[int, int]:
        target = player or self.player
        board_w = target.board.width
        game = getattr(target, "game", None)
        if game and game.game_mode == "coop":
            zone_w = WIDTH
            idx = getattr(target, "zone_index", max(0, target.id - 1))
            start = idx * zone_w
            end = min(board_w, start + zone_w)
            return start, end
        return 0, board_w

    def _get_other_active_cells(self) -> Set[Tuple[int, int]]:
        cells = set()
        game = getattr(self.player, "game", None)
        if not game or game.game_mode != "coop":
            return cells
        for other in game.players:
            if other is self.player or not other.alive or not other.current_piece:
                continue
            try:
                for c in other.current_piece.get_cells():
                    if 0 <= c[1] < self.player.board.height:
                        cells.add(c)
            except Exception:
                pass
        return cells

    def _predict_other_landing_cells(self) -> Set[Tuple[int, int]]:
        cells = set()
        game = getattr(self.player, "game", None)
        if not game or game.game_mode != "coop":
            return cells
        board = self.player.board
        for other in game.players:
            if other is self.player or not other.alive or not other.current_piece:
                continue
            try:
                sim = copy.deepcopy(other.current_piece)
                guard = 0
                while guard < board.height + 5:
                    sim.move(0, 1)
                    if not board.is_valid_position(sim):
                        sim.move(0, -1)
                        break
                    guard += 1
                for c in sim.get_cells():
                    if 0 <= c[1] < board.height:
                        cells.add(c)
            except Exception:
                pass
        return cells

    def _fast_drop(self, shape, grid, width, height, offset_x):
        sh = len(shape)
        y = 0
        while y + sh <= height:
            collides = False
            for r, row in enumerate(shape):
                for c, val in enumerate(row):
                    if val:
                        nx = offset_x + c
                        ny = y + r
                        if nx < 0 or nx >= width or grid[ny][nx] is not None:
                            collides = True
                            break
                if collides:
                    break
            if collides:
                break
            y += 1
        return y - 1

    def _place_on_grid(self, shape, x, y, grid, width, height):
        """Создаёт копию сетки с размещённой фигурой без изменения исходной."""
        sim_grid = [row[:] for row in grid]
        for r, row in enumerate(shape):
            for c, val in enumerate(row):
                if not val:
                    continue
                gy, gx = y + r, x + c
                if 0 <= gy < height and 0 <= gx < width:
                    sim_grid[gy][gx] = 1
        return sim_grid

    def _best_placement_score(self, shape_name, grid, width, height):
        """Возвращает лучшую оценку следующей фигуры на указанной сетке."""
        best = float("-inf")
        for shape in self.rotations.get(shape_name, []):
            sw = len(shape[0]) if shape else 0
            if sw <= 0 or sw > width:
                continue
            for x in range(0, width - sw + 1):
                y = self._fast_drop(shape, grid, width, height, x)
                if y < 0:
                    continue
                score = self.evaluate(shape, x, y, grid, width, height)
                if score > best:
                    best = score
        return best

    def evaluate(self, shape, x, drop_y, grid, width, height,
                 forbidden: Set[Tuple[int, int]] = None,
                 predicted: Set[Tuple[int, int]] = None,
                 player=None):
        forbidden = forbidden or set()
        predicted = predicted or set()
        zone_start, zone_end = self._get_zone_range(player)
        sim_grid = [row[:] for row in grid]
        cells = []
        outside_zone = 0
        forbidden_hits = 0
        predicted_hits = 0
        for r, row in enumerate(shape):
            for c, val in enumerate(row):
                if val:
                    cx = x + c
                    cy = drop_y + r
                    cells.append((cx, cy))
                    if cx < 0 or cx >= width or cy < 0 or cy >= height:
                        return float("-inf")
                    if (cx, cy) in forbidden:
                        forbidden_hits += 1
                    if (cx, cy) in predicted:
                        predicted_hits += 1
                    if cx < zone_start or cx >= zone_end:
                        outside_zone += 1
                    sim_grid[cy][cx] = 1
        heights = [0] * width
        holes = 0
        lines = 0
        bumpiness = 0
        transitions = 0
        well_depth = 0
        for col in range(width):
            top_row = None
            for row in range(height):
                if sim_grid[row][col] is not None:
                    top_row = row
                    break
            if top_row is not None:
                heights[col] = height - top_row
                for row in range(top_row + 1, height):
                    if sim_grid[row][col] is None:
                        holes += 1
            prev_filled = False
            for row in range(height):
                filled = sim_grid[row][col] is not None
                if filled != prev_filled:
                    transitions += 1
                prev_filled = filled
        for row in range(height):
            if all(sim_grid[row][col] is not None for col in range(width)):
                lines += 1
        for col in range(width - 1):
            bumpiness += abs(heights[col] - heights[col + 1])
        for col in range(1, width - 1):
            cur = heights[col]
            lft = heights[col - 1]
            rgt = heights[col + 1]
            if cur < lft and cur < rgt:
                well_depth += min(lft, rgt) - cur
        max_h = max(heights) if heights else 0
        avg_h = (sum(heights) / width) if width else 0
        w = self.weights
        score = (
            w.get("height", -0.51) * avg_h
            + w.get("lines", 0.76) * lines
            + w.get("holes", -0.36) * holes
            + w.get("bumpiness", -0.18) * bumpiness
            + w.get("well_depth", -0.15) * well_depth
            + w.get("max_height", -0.35) * max_h
            + w.get("transitions", -0.03) * transitions
            + w.get("zone_penalty", -0.20) * outside_zone
            + w.get("collision_penalty", -0.80) * forbidden_hits
            + w.get("collision_penalty", -0.80) * 0.35 * predicted_hits
        )
        if lines > 0 and outside_zone > 0:
            score += w.get("cooperation_bonus", 0.55) * lines * outside_zone
        return score

    def get_coop_hint(self, target_player):
        """Вернуть лучшую посадку текущей фигуры союзника для визуальной подсказки.

        Подсказка считается лениво и кэшируется по состоянию доски/фигуры, поэтому
        она не запускает тяжёлый AI-расчёт каждый кадр.
        """
        if not target_player or not target_player.current_piece or not target_player.alive:
            return None
        game = getattr(target_player, "game", None)
        if not game or game.game_mode != "coop":
            return None
        signature_data = [
            tuple(tuple(1 if c is not None else 0 for c in row) for row in target_player.board.grid),
            target_player.current_piece.shape_name, target_player.current_piece.rotation,
            target_player.current_piece.x, target_player.current_piece.y,
        ]
        signature = hashlib.md5(repr(signature_data).encode()).hexdigest()
        cache = getattr(self, "_hint_cache", None)
        if cache and cache.get("signature") == signature:
            return cache.get("hint")

        board = target_player.board
        piece_name = target_player.current_piece.shape_name
        best = None
        for rot_idx, shape in enumerate(self.rotations[piece_name]):
            sw = len(shape[0])
            if sw > board.width:
                continue
            for x in range(0, board.width - sw + 1):
                y = self._fast_drop(shape, board.grid, board.width, board.height, x)
                if y < 0:
                    continue
                score = BaseAI.evaluate(self, shape, x, y, board.grid, board.width, board.height, player=target_player)
                if best is None or score > best["score"]:
                    best = {"target_x": x, "target_y": y, "target_rot": rot_idx, "score": score, "shape": shape}
        self._hint_cache = {"signature": signature, "hint": best}
        return best

    def _capture_state(self):
        return {
            "grid": [row[:] for row in self.player.board.grid],
            "width": self.player.board.width,
            "height": self.player.board.height,
            "curr_shape": self.player.current_piece.shape_name if self.player.current_piece else None,
            "hold_shape": self.player.hold_piece.shape_name if self.player.hold_piece else None,
            "hold_used": self.player.hold_used,
            "next_shapes": [p.shape_name for p in self.player.next_pieces],
            "signature": self._grid_signature(),
            # В coop активные падающие фигуры не являются препятствиями: они не
            # записаны в Board.grid и могут пересекаться в воздухе.
            "forbidden": [] if getattr(getattr(self.player, "game", None), "game_mode", None) == "coop"
                         else list(self._get_other_active_cells()),
            "predicted": list(self._predict_other_landing_cells()),
        }

    def _compute_in_background(self, state):
        t0 = time.time()
        try:
            if not state.get("curr_shape"):
                self._result_queue.put(None)
                return
            forbidden = set(tuple(c) for c in state.get("forbidden", []))
            predicted = set(tuple(c) for c in state.get("predicted", []))
            candidates = [("current", state["curr_shape"], False)]
            coop_bot = (
                getattr(self.player, "is_bot", False)
                and getattr(getattr(self.player, "game", None), "game_mode", None) == "coop"
            )
            if not state["hold_used"] or coop_bot:
                if state["hold_shape"]:
                    candidates.append(("hold", state["hold_shape"], True))
                elif state["next_shapes"]:
                    candidates.append(("next", state["next_shapes"][0], True))
            best_score = float("-inf")
            best_plan = None
            w, h, grid = state["width"], state["height"], state["grid"]
            for src, shape_name, use_hold in candidates:
                for rot_idx, shape in enumerate(self.rotations[shape_name]):
                    sw = len(shape[0])
                    if sw > w:
                        continue
                    for x in range(0, w - sw + 1):
                        y = self._fast_drop(shape, grid, w, h, x)
                        if y < 0:
                            continue
                        score = self.evaluate(shape, x, y, grid, w, h,
                                              forbidden=forbidden,
                                              predicted=predicted)
                        if score > best_score:
                            best_score = score
                            best_plan = {
                                "use_hold": use_hold,
                                "target_x": x,
                                "target_rot": rot_idx,
                                "score": score,
                                "signature": state["signature"],
                            }
            elapsed = (time.time() - t0) * 1000
            Log.debug(
                f"AI P{self.player.id}: compute {elapsed:.1f}ms | "
                f"score={best_score:.2f} | plan={best_plan}"
            )
            self._result_queue.put(best_plan)
        except Exception as e:
            Log.error(f"AI P{self.player.id}: compute crash -> {e}")
            self._result_queue.put(None)

    def _start_compute(self):
        if self._is_computing:
            return
        self._is_computing = True
        state = self._capture_state()
        self._compute_thread = threading.Thread(
            target=self._compute_in_background,
            args=(state,),
            daemon=True,
        )
        self._compute_thread.start()

    def _apply_plan(self, plan):
        if not plan:
            return
        self._plan = {
            "use_hold": plan.get("use_hold", False),
            "hold_done": False,
            "target_x": plan.get("target_x", self.player.current_piece.x if self.player.current_piece else 0),
            "target_rot": plan.get("target_rot", 0),
            "piece_id": id(self.player.current_piece) if self.player.current_piece else None,
            "signature": plan.get("signature"),
        }
        self._stuck_counter = 0
        self._last_move_x = None
        self._last_rotate = None

    def _plan_invalid(self):
        self._plan = None
        self._stuck_counter = 0
        self._last_move_x = None
        self._last_rotate = None

    def _next_plan_action(self):
        plan = self._plan
        player = self.player
        if not plan or not player.alive or player.current_piece is None:
            self._plan_invalid()
            return None
        if plan.get("piece_id") != id(player.current_piece):
            self._plan_invalid()
            return None
        if plan.get("use_hold") and not plan.get("hold_done"):
            plan["hold_done"] = True
            plan["piece_id"] = None
            return "hold"
        piece = player.current_piece
        if piece.rotation != plan["target_rot"]:
            if self._last_rotate == piece.rotation:
                self._stuck_counter += 1
                if self._stuck_counter > 4:
                    self._plan_invalid()
                    return None
            else:
                self._stuck_counter = 0
            self._last_rotate = piece.rotation
            return "rotate"
        target_x = plan["target_x"]
        if piece.x != target_x:
            dx = 1 if target_x > piece.x else -1
            test = copy.deepcopy(piece)
            test.move(dx, 0)
            if not player.board.is_valid_position(test):
                self._stuck_counter += 1
                if self._stuck_counter > 4:
                    self._plan_invalid()
                    return None
                return "rotate"
            self._stuck_counter = 0
            self._last_rotate = None
            return "right" if dx > 0 else "left"
        return "hard_drop"

    def get_action(self):
        if not self.player.alive:
            return None
        if self._plan is not None:
            action = self._next_plan_action()
            if action is not None:
                return action
            self._plan = None
        try:
            plan = self._result_queue.get_nowait()
            self._is_computing = False
            if plan is not None:
                self._apply_plan(plan)
                action = self._next_plan_action()
                if action is not None:
                    return action
                self._plan = None
        except Empty:
            pass
        if not self._is_computing:
            self._start_compute()
        return None


# ================= PRESET AIS =================
class DeepSeekAI(BaseAI):
    """Продвинутый ИИ с адаптивными весами и 2-ply lookahead."""
    CALM_WEIGHTS = {
        "height": -0.51, "lines": 0.76, "holes": -0.36, "hole_depth": -0.08,
        "bumpiness": -0.18, "well_depth": -0.12, "max_height": -0.30,
        "row_transitions": -0.15, "col_transitions": -0.02,
        "zone_penalty": -0.20, "collision_penalty": -0.80, "cooperation_bonus": 0.55,
    }
    CRITICAL_WEIGHTS = {
        "height": -0.85, "lines": 1.55, "holes": -1.35, "hole_depth": -0.20,
        "bumpiness": -0.35, "well_depth": -0.03, "max_height": -1.60,
        "row_transitions": -0.40, "col_transitions": -0.04,
        "zone_penalty": -0.10, "collision_penalty": -0.80, "cooperation_bonus": 0.30,
    }

    def __init__(self, player, config=None):
        super().__init__(player, config)
        self.weights.update(self.CALM_WEIGHTS)
        config = config or {}
        self.enable_lookahead = bool(config.get("lookahead", True))
        try:
            self.lookahead_topk = max(1, int(config.get("lookahead_topk", 6)))
        except Exception:
            self.lookahead_topk = 6

    def _adaptive_weights(self, max_height: int, height: int) -> Dict[str, float]:
        fill_ratio = min(1.0, max_height / max(1.0, height * 0.7))
        keys = set(self.CALM_WEIGHTS) | set(self.CRITICAL_WEIGHTS)
        w = {}
        for key in keys:
            calm = self.CALM_WEIGHTS.get(key, self.weights.get(key, 0.0))
            crit = self.CRITICAL_WEIGHTS.get(key, calm)
            w[key] = calm + (crit - calm) * fill_ratio
        return w

    def evaluate(self, shape, x, drop_y, grid, width, height,
                 forbidden: Set[Tuple[int, int]] = None,
                 predicted: Set[Tuple[int, int]] = None,
                 player=None):
        forbidden = forbidden or set()
        predicted = predicted or set()
        zone_start, zone_end = self._get_zone_range(player)
        sim_grid = [row[:] for row in grid]
        outside_zone = 0
        forbidden_hits = 0
        predicted_hits = 0
        for r, row in enumerate(shape):
            for c, val in enumerate(row):
                if not val:
                    continue
                cx = x + c
                cy = drop_y + r
                if cx < 0 or cx >= width or cy < 0 or cy >= height:
                    return float("-inf")
                if (cx, cy) in forbidden:
                    forbidden_hits += 1
                if (cx, cy) in predicted:
                    predicted_hits += 1
                if cx < zone_start or cx >= zone_end:
                    outside_zone += 1
                sim_grid[cy][cx] = 1
        heights = [0] * width
        for col in range(width):
            for row in range(height):
                if sim_grid[row][col] is not None:
                    heights[col] = height - row
                    break
        holes = 0
        hole_depth = 0
        for col in range(width):
            top_row = None
            for row in range(height):
                if sim_grid[row][col] is not None:
                    top_row = row
                    break
            if top_row is None:
                continue
            depth = 0
            for row in range(top_row + 1, height):
                if sim_grid[row][col] is None:
                    holes += 1
                    depth += 1
                else:
                    depth = 0
                hole_depth += depth
        lines = 0
        for row in range(height):
            if all(sim_grid[row][col] is not None for col in range(width)):
                lines += 1
        bumpiness = 0
        for col in range(width - 1):
            bumpiness += abs(heights[col] - heights[col + 1])
        well_depth = 0
        for col in range(1, width - 1):
            cur = heights[col]
            lft = heights[col - 1]
            rgt = heights[col + 1]
            if cur < lft and cur < rgt:
                well_depth += min(lft, rgt) - cur
        row_transitions = 0
        for row in range(height):
            prev = True
            for col in range(width):
                cur = sim_grid[row][col] is not None
                if cur != prev:
                    row_transitions += 1
                prev = cur
            if not prev:
                row_transitions += 1
        col_transitions = 0
        for col in range(width):
            prev = False
            for row in range(height):
                cur = sim_grid[row][col] is not None
                if cur != prev:
                    col_transitions += 1
                prev = cur
            if prev:
                col_transitions += 1
        max_h = max(heights) if heights else 0
        avg_h = sum(heights) / width if width else 0
        w = self._adaptive_weights(max_h, height)
        score = (
            w["height"] * avg_h
            + w["lines"] * lines
            + w["holes"] * holes
            + w["hole_depth"] * hole_depth
            + w["bumpiness"] * bumpiness
            + w["well_depth"] * well_depth
            + w["max_height"] * max_h
            + w["row_transitions"] * row_transitions
            + w["col_transitions"] * col_transitions
            + w["zone_penalty"] * outside_zone
            + w["collision_penalty"] * forbidden_hits
            + w["collision_penalty"] * 0.35 * predicted_hits
        )
        if lines > 0 and outside_zone > 0:
            score += w["cooperation_bonus"] * lines * outside_zone
        return score

    def _sim_lock(self, shape, x, y, grid, width, height):
        sim = [row[:] for row in grid]
        for r, row in enumerate(shape):
            for c, val in enumerate(row):
                if val:
                    yy, xx = y + r, x + c
                    if 0 <= yy < height and 0 <= xx < width:
                        sim[yy][xx] = 1
        new_grid = []
        for row in sim:
            if not all(cell is not None for cell in row):
                new_grid.append(row)
        cleared = height - len(new_grid)
        while len(new_grid) < height:
            new_grid.insert(0, [None] * width)
        return new_grid, cleared

    @staticmethod
    def _second_piece(state: dict, use_hold: bool) -> Optional[str]:
        next_shapes = state.get("next_shapes") or []
        hold_shape = state.get("hold_shape")
        if not use_hold:
            return next_shapes[0] if next_shapes else None
        if hold_shape:
            return next_shapes[0] if next_shapes else None
        return next_shapes[1] if len(next_shapes) > 1 else None

    def _compute_in_background(self, state):
        if not self.enable_lookahead:
            return super()._compute_in_background(state)
        t0 = time.time()
        try:
            if not state.get("curr_shape"):
                self._result_queue.put(None)
                return
            forbidden = set(tuple(c) for c in state.get("forbidden", []))
            predicted = set(tuple(c) for c in state.get("predicted", []))
            w, h, grid = state["width"], state["height"], state["grid"]
            candidates = [("current", state["curr_shape"], False)]
            if not state["hold_used"]:
                if state["hold_shape"]:
                    candidates.append(("hold", state["hold_shape"], True))
                elif state["next_shapes"]:
                    candidates.append(("next", state["next_shapes"][0], True))
            level1 = []
            for _src, shape_name, use_hold in candidates:
                next_for_2ply = self._second_piece(state, use_hold)
                for rot_idx, shape in enumerate(self.rotations[shape_name]):
                    sw = len(shape[0])
                    if sw > w:
                        continue
                    for x in range(0, w - sw + 1):
                        y = self._fast_drop(shape, grid, w, h, x)
                        if y < 0:
                            continue
                        score = self.evaluate(
                            shape, x, y, grid, w, h,
                            forbidden=forbidden, predicted=predicted,
                        )
                        if score == float("-inf"):
                            continue
                        level1.append({
                            "score": score,
                            "shape": shape,
                            "rot_idx": rot_idx,
                            "x": x,
                            "y": y,
                            "use_hold": use_hold,
                            "next_shape": next_for_2ply,
                        })
            if not level1:
                self._result_queue.put(None)
                return
            level1.sort(key=lambda p: p["score"], reverse=True)
            topk = level1[: self.lookahead_topk]
            best_combined = float("-inf")
            best_plan = None
            for cand in topk:
                combined = cand["score"]
                next_shape_name = cand["next_shape"]
                if next_shape_name:
                    sim_grid, _cleared = self._sim_lock(
                        cand["shape"], cand["x"], cand["y"], grid, w, h
                    )
                    best_next = float("-inf")
                    for nrot in self.rotations[next_shape_name]:
                        nsw = len(nrot[0])
                        if nsw > w:
                            continue
                        for nx in range(0, w - nsw + 1):
                            ny = self._fast_drop(nrot, sim_grid, w, h, nx)
                            if ny < 0:
                                continue
                            nscore = self.evaluate(
                                nrot, nx, ny, sim_grid, w, h,
                                forbidden=forbidden, predicted=predicted,
                            )
                            if nscore > best_next:
                                best_next = nscore
                    if best_next != float("-inf"):
                        combined = cand["score"] * 0.55 + best_next * 0.45
                if combined > best_combined:
                    best_combined = combined
                    best_plan = {
                        "use_hold": cand["use_hold"],
                        "target_x": cand["x"],
                        "target_rot": cand["rot_idx"],
                        "score": combined,
                        "signature": state["signature"],
                    }
            elapsed = (time.time() - t0) * 1000
            Log.debug(
                f"DeepSeekAI P{self.player.id}: 2-ply {elapsed:.1f}ms | "
                f"cand={len(level1)} | score={best_combined:.2f}"
            )
            self._result_queue.put(best_plan)
        except Exception as e:
            Log.error(f"DeepSeekAI P{self.player.id}: compute crash -> {e}")
            self._result_queue.put(None)


class QwenAI(BaseAI):
    """Улучшенный ИИ с lookahead и расширенными эвристиками."""
    def __init__(self, player, config=None):
        super().__init__(player, config)
        self.weights.update({
            "height": -0.45, "lines": 0.90, "holes": -1.10,
            "bumpiness": -0.25, "well_depth": -0.10, "max_height": -0.60,
            "smoothness": 0.15, "blocked_holes": -1.50, "well_bonus": 0.30,
        })
        self.lookahead_depth = 1
        self.top_n_candidates = 5

    def _compute_in_background(self, state):
        t0 = time.time()
        try:
            if not state.get("curr_shape"):
                self._result_queue.put(None)
                return
            forbidden = set(tuple(c) for c in state.get("forbidden", []))
            predicted = set(tuple(c) for c in state.get("predicted", []))
            candidates = [("current", state["curr_shape"], False)]
            if not state["hold_used"]:
                if state["hold_shape"]:
                    candidates.append(("hold", state["hold_shape"], True))
                elif state["next_shapes"]:
                    candidates.append(("next", state["next_shapes"][0], True))
            w, h, grid = state["width"], state["height"], state["grid"]
            next_shape = state["next_shapes"][0] if state["next_shapes"] else None
            best_score = float("-inf")
            best_plan = None
            for src, shape_name, use_hold in candidates:
                placements = []
                for rot_idx, shape in enumerate(self.rotations[shape_name]):
                    sw = len(shape[0])
                    if sw > w:
                        continue
                    for x in range(0, w - sw + 1):
                        y = self._fast_drop(shape, grid, w, h, x)
                        if y < 0:
                            continue
                        score = self.evaluate(
                            shape, x, y, grid, w, h,
                            forbidden=forbidden, predicted=predicted
                        )
                        placements.append((score, shape, rot_idx, x, y, use_hold))
                if not placements:
                    continue
                placements.sort(key=lambda t: t[0], reverse=True)
                top = placements[:self.top_n_candidates]
                for base_score, shape, rot_idx, x, y, use_hold in top:
                    if self.lookahead_depth > 0 and next_shape:
                        sim_grid = self._place_on_grid(shape, x, y, grid, w, h)
                        next_best = self._best_placement_score(next_shape, sim_grid, w, h)
                        combined = base_score * 0.6 + next_best * 0.4
                    else:
                        combined = base_score
                    if combined > best_score:
                        best_score = combined
                        best_plan = {
                            "use_hold": use_hold, "target_x": x,
                            "target_rot": rot_idx, "score": combined,
                            "signature": state["signature"],
                        }
            elapsed = (time.time() - t0) * 1000
            Log.debug(
                f"QwenAI P{self.player.id}: {elapsed:.1f}ms | "
                f"score={best_score:.2f} | plan={best_plan}"
            )
            self._result_queue.put(best_plan)
        except Exception as e:
            Log.error(f"QwenAI P{self.player.id}: compute crash -> {e}")
            self._result_queue.put(None)

    def evaluate(self, shape, x, drop_y, grid, width, height,
                 forbidden=None, predicted=None):
        forbidden = forbidden or set()
        predicted = predicted or set()
        zone_start, zone_end = self._get_zone_range()
        sim_grid = [row[:] for row in grid]
        outside_zone = 0
        forbidden_hits = 0
        predicted_hits = 0
        for r, row in enumerate(shape):
            for c, val in enumerate(row):
                if val:
                    cx, cy = x + c, drop_y + r
                    if cx < 0 or cx >= width or cy < 0 or cy >= height:
                        return float("-inf")
                    if (cx, cy) in forbidden:
                        forbidden_hits += 1
                    if (cx, cy) in predicted:
                        predicted_hits += 1
                    if cx < zone_start or cx >= zone_end:
                        outside_zone += 1
                    sim_grid[cy][cx] = 1
        heights = [0] * width
        holes = 0
        blocked_holes = 0
        lines = 0
        transitions = 0
        for col in range(width):
            top_row = None
            for row in range(height):
                if sim_grid[row][col] is not None:
                    top_row = row
                    break
            if top_row is not None:
                heights[col] = height - top_row
                below_top = False
                for row in range(top_row, height):
                    if sim_grid[row][col] is not None:
                        below_top = True
                    elif below_top:
                        holes += 1
                        blocks_above = sum(
                            1 for rr in range(row) if sim_grid[rr][col] is not None
                        )
                        if blocks_above >= 2:
                            blocked_holes += 1
            prev_filled = False
            for row in range(height):
                filled = sim_grid[row][col] is not None
                if filled != prev_filled:
                    transitions += 1
                prev_filled = filled
        for row in range(height):
            if all(sim_grid[row][col] is not None for col in range(width)):
                lines += 1
        bumpiness = 0
        smoothness = 0
        for col in range(width - 1):
            diff = abs(heights[col] - heights[col + 1])
            bumpiness += diff
            smoothness += max(0, 2 - diff)
        well_depth = 0
        for col in range(1, width - 1):
            if heights[col] < heights[col - 1] and heights[col] < heights[col + 1]:
                depth = min(heights[col - 1], heights[col + 1]) - heights[col]
                well_depth += depth
        well_bonus = 0
        for col in (0, width - 1):
            adj = heights[1] if col == 0 else heights[width - 2]
            if adj - heights[col] >= 4:
                well_bonus += 1
        max_h = max(heights) if heights else 0
        avg_h = (sum(heights) / width) if width else 0
        wd = self.weights
        score = (
            wd["height"] * avg_h
            + wd["lines"] * lines
            + wd["holes"] * holes
            + wd["bumpiness"] * bumpiness
            + wd["well_depth"] * well_depth
            + wd["max_height"] * max_h
            + wd["smoothness"] * smoothness
            + wd["blocked_holes"] * blocked_holes
            + wd["well_bonus"] * well_bonus
            + wd.get("transitions", -0.03) * transitions
            + wd.get("zone_penalty", -0.20) * outside_zone
            + wd.get("collision_penalty", -0.80) * forbidden_hits
            + wd.get("collision_penalty", -0.80) * 0.35 * predicted_hits
        )
        if lines > 0 and outside_zone > 0:
            score += wd.get("cooperation_bonus", 0.55) * lines * outside_zone
        return score

    def _place_on_grid(self, shape, x, y, grid, width, height):
        g = [row[:] for row in grid]
        for r, row in enumerate(shape):
            for c, val in enumerate(row):
                if val:
                    gy, gx = y + r, x + c
                    if 0 <= gy < height and 0 <= gx < width:
                        g[gy][gx] = 1
        return g

    def _best_placement_score(self, shape_name, grid, width, height):
        best = float("-inf")
        for shape in self.rotations[shape_name]:
            sw = len(shape[0])
            if sw > width:
                continue
            for x in range(0, width - sw + 1):
                y = self._fast_drop(shape, grid, width, height, x)
                if y < 0:
                    continue
                s = self.evaluate(shape, x, y, grid, width, height)
                if s > best:
                    best = s
        return best


class ChatGPT_AI(BaseAI):
    """Собственный стратегический AI: beam-search + 2-ply + coop coordination.

    Название не означает сетевой вызов API: алгоритм полностью локальный и не
    требует ключа/интернета. Он перебирает несколько лучших первых ходов,
    смотрит следующий тетрамино и отдельно учитывает совместную доску.
    """
    def __init__(self, player, config=None):
        super().__init__(player, config)
        self.weights.update({
            "height": -0.56, "lines": 1.15, "holes": -1.15,
            "bumpiness": -0.30, "well_depth": -0.10, "max_height": -0.70,
            "transitions": -0.05, "zone_penalty": -0.08,
            "collision_penalty": -0.20, "cooperation_bonus": 0.90,
        })
        self.beam_width = 8
        self.lookahead_depth = 2

    def _compute_in_background(self, state):
        try:
            if not state.get("curr_shape"):
                self._result_queue.put(None)
                return
            forbidden = set(tuple(c) for c in state.get("forbidden", []))
            predicted = set(tuple(c) for c in state.get("predicted", []))
            w, h, grid = state["width"], state["height"], state["grid"]

            candidates = [("current", state["curr_shape"], False)]
            # В coop hold можно повторять, поэтому он остаётся доступным и после hold_used.
            if state.get("hold_shape"):
                candidates.append(("hold", state["hold_shape"], True))
            elif state.get("next_shapes"):
                candidates.append(("next", state["next_shapes"][0], True))

            level = []
            for src, shape_name, use_hold in candidates:
                for rot_idx, shape in enumerate(self.rotations[shape_name]):
                    sw = len(shape[0])
                    if sw > w:
                        continue
                    for x in range(max(0, 0), w - sw + 1):
                        y = self._fast_drop(shape, grid, w, h, x)
                        if y < 0:
                            continue
                        score = self.evaluate(shape, x, y, grid, w, h, forbidden=forbidden, predicted=predicted)
                        level.append((score, shape_name, shape, rot_idx, x, y, use_hold))
            level.sort(key=lambda c: c[0], reverse=True)
            level = level[:self.beam_width]

            next_name = state.get("next_shapes", [None])[0] if state.get("next_shapes") else None
            best = None
            for base_score, shape_name, shape, rot_idx, x, y, use_hold in level:
                combined = base_score
                if next_name and self.lookahead_depth >= 1:
                    sim = self._place_on_grid(shape, x, y, grid, w, h)
                    next_score = self._best_placement_score(next_name, sim, w, h)
                    combined += next_score * 0.35
                if combined > (best["score"] if best else float("-inf")):
                    best = {
                        "use_hold": use_hold, "target_x": x, "target_rot": rot_idx,
                        "score": combined, "signature": state["signature"],
                    }
            self._result_queue.put(best)
        except Exception as e:
            Log.error(f"ChatGPT_AI P{self.player.id}: compute crash -> {e}")
            self._result_queue.put(None)


class CustomAI(BaseAI):
    def __init__(self, player, config=None):
        super().__init__(player, config)
        config = config or {}
        for key, value in config.items():
            try:
                self.weights[key] = float(value)
            except Exception:
                continue


class StudentAI(BaseAI):
    def __init__(self, player, teacher_player, delay=5, config=None):
        super().__init__(player, config)
        self.teacher = teacher_player
        self.delay = max(0, int(delay))
        self.action_log = []
        self.tick = 0

    def log_teacher_action(self, action: str):
        self.action_log.append((self.tick + self.delay, action))

    def get_action(self):
        self.tick += 1
        while self.action_log and self.action_log[0][0] <= self.tick:
            return self.action_log.pop(0)[1]
        return None

    def export_learned_weights(self):
        counts = {
            "left": 0, "right": 0, "rotate": 0,
            "soft_drop": 0, "hard_drop": 0, "hold": 0,
        }
        for _, action in getattr(self, "action_log", []):
            if action in counts:
                counts[action] += 1
        total = max(1, sum(counts.values()))
        rotate_ratio = counts["rotate"] / total
        move_ratio = (counts["left"] + counts["right"]) / total
        soft_ratio = counts["soft_drop"] / total
        hold_ratio = counts["hold"] / total
        weights = dict(self.weights)
        weights["height"] = float(weights.get("height", -0.51)) - (soft_ratio * 0.20)
        weights["lines"] = float(weights.get("lines", 0.76)) + (rotate_ratio * 0.30)
        weights["holes"] = float(weights.get("holes", -0.36)) - (move_ratio * 0.25)
        weights["bumpiness"] = float(weights.get("bumpiness", -0.18)) - (move_ratio * 0.12)
        weights["well_depth"] = float(weights.get("well_depth", -0.15)) - (hold_ratio * 0.08)
        result = {}
        for key, value in weights.items():
            try:
                result[key] = max(-2.0, min(2.0, float(value)))
            except Exception:
                continue
        return result


# ================= SELF-LEARNING ENGINE =================
class SelfLearningEngine:
    def __init__(self, iterations: int, ai_type: str, base_config: dict,
                 start_from_zero: bool = False, show_gameplay_callback=None):
        try:
            iterations = int(iterations)
        except Exception:
            iterations = SELF_LEARNING_DEFAULT_ITERATIONS
        if iterations == 0:
            iterations = 1
        self.iterations = iterations
        self.ai_type = ai_type
        self.start_from_zero = start_from_zero
        self.show_gameplay_callback = show_gameplay_callback
        default_weights = {
            "height": -0.51, "lines": 0.76, "holes": -0.36,
            "bumpiness": -0.18, "well_depth": -0.15,
        }
        if self.start_from_zero:
            base = {k: 0.0 for k in default_weights}
        else:
            base = dict(base_config) if base_config else {}
            for key, value in default_weights.items():
                base.setdefault(key, value)
        self.base_weights = self._sanitize_weights(base)
        self.weights = dict(self.base_weights)
        self.best_weights = dict(self.base_weights)
        self.best_score = -1
        self.best_lines = 0
        self.population = []
        self.population_size = max(4, int(SELF_LEARNING_POPULATION))
        self.elite_size = max(1, min(int(SELF_LEARNING_ELITE_SIZE), self.population_size // 3))
        self.stats = []
        self.stats_limit = 1000
        self.iterations_done = 0
        self.rotations = self._precompute_rotations()

    def _sanitize_weights(self, weights: dict) -> dict:
        result = {}
        for key, value in (weights or {}).items():
            try:
                result[str(key)] = max(-2.0, min(2.0, float(value)))
            except Exception:
                continue
        if not result:
            result = {
                "height": -0.51, "lines": 0.76, "holes": -0.36,
                "bumpiness": -0.18, "well_depth": -0.15,
            }
        return result

    def run(self, on_iter_callback=None, stop_event=None):
        infinite = self.iterations < 0
        i = 0
        while True:
            if stop_event is not None and stop_event.is_set():
                break
            i += 1
            if not infinite and i > self.iterations:
                break
            candidate_weights = self._next_candidate()
            score, lines, elapsed = self._evaluate_candidate(candidate_weights, stop_event=stop_event)
            self._add_candidate(candidate_weights, score, lines)
            if score > self.best_score or (score == self.best_score and lines > self.best_lines):
                self.best_score = score
                self.best_lines = lines
                self.best_weights = dict(candidate_weights)
            entry = {
                "iter": i,
                "score": int(round(score)),
                "lines": int(lines),
                "time": round(elapsed, 2),
                "best": int(round(self.best_score)),
                "top": int(round(self.population[0]["score"])) if self.population else int(round(score)),
            }
            self.stats.append(entry)
            if len(self.stats) > self.stats_limit * 2:
                self.stats = self.stats[-self.stats_limit:]
            self.iterations_done += 1
            if on_iter_callback:
                try:
                    if on_iter_callback(entry) is False:
                        break
                except Exception:
                    pass
            if i % 25 == 0:
                Log.info(
                    f"Self-learning iter {i}{'/inf' if infinite else f'/{self.iterations}'}: "
                    f"score={entry['score']}, lines={entry['lines']}, best={entry['best']}"
                )
        if self.best_score < 0:
            self.best_score = 0
        self.weights = dict(self.best_weights)
        return {
            "best_score": self.best_score,
            "best_weights": self.best_weights,
            "stats": self.stats,
            "iterations_done": self.iterations_done,
            "stopped": bool(stop_event is not None and stop_event.is_set()),
        }

    def _next_candidate(self) -> dict:
        if not self.population:
            return dict(self.base_weights)
        if random.random() < SELF_LEARNING_RANDOM_IMMIGRANT_CHANCE:
            return self._random_exploration_weights()
        if len(self.population) < self.population_size and random.random() < 0.25:
            return self._random_exploration_weights()
        parent = self._select_parent()
        return self._mutate_weights(parent["weights"])

    def _select_parent(self) -> dict:
        top_n = max(1, min(self.elite_size, len(self.population)))
        top = self.population[:top_n]
        weights = list(range(top_n, 0, -1))
        return random.choices(top, weights=weights, k=1)[0]

    def _add_candidate(self, weights: dict, score: float, lines: int):
        self.population.append({
            "weights": self._sanitize_weights(weights),
            "score": float(score),
            "lines": int(lines),
        })
        self.population.sort(key=lambda item: (item["score"], item["lines"]), reverse=True)
        if len(self.population) > self.population_size:
            self.population.pop()

    def _random_exploration_weights(self) -> dict:
        if self.best_score > -1 and random.random() < 0.65:
            source = self.best_weights
        else:
            source = self.base_weights
        return self._mutate_weights(source, chance=0.75, strength=SELF_LEARNING_MUTATION_STRENGTH * 2.5)

    def _mutate_weights(self, src: dict, chance=None, strength=None) -> dict:
        if chance is None:
            chance = SELF_LEARNING_MUTATION_CHANCE
        if strength is None:
            strength = SELF_LEARNING_MUTATION_STRENGTH
        src = self._sanitize_weights(src)
        child = {}
        mutated = False
        keys = list(src.keys())
        if not keys:
            return dict(self.base_weights)
        for key in keys:
            value = float(src[key])
            if random.random() < chance:
                value += random.uniform(-strength, strength)
                mutated = True
            child[key] = max(-2.0, min(2.0, value))
        if not mutated:
            key = random.choice(keys)
            child[key] = max(-2.0, min(2.0, float(src[key]) + random.uniform(-strength, strength)))
        return child

    def _evaluate_candidate(self, weights: dict, stop_event=None):
        self.weights = dict(weights)
        return self._run_one(stop_event=stop_event)

    def _precompute_rotations(self):
        rotations = {}
        for name, shape in SHAPES.items():
            rots = [shape]
            current = [row[:] for row in shape]
            for _ in range(3):
                current = [list(row) for row in zip(*current[::-1])]
                rots.append(current)
            rotations[name] = rots
        return rotations

    def _fast_drop(self, shape, grid, width, height, offset_x):
        shape_height = len(shape)
        y = 0
        while y + shape_height <= height:
            collides = False
            for r, row in enumerate(shape):
                for c, val in enumerate(row):
                    if val:
                        nx = offset_x + c
                        ny = y + r
                        if nx < 0 or nx >= width or grid[ny][nx] is not None:
                            collides = True
                            break
                if collides:
                    break
            if collides:
                break
            y += 1
        return y - 1

    def _evaluate(self, shape, x, drop_y, grid, width, height):
        sim_grid = [row[:] for row in grid]
        for r, row in enumerate(shape):
            for c, val in enumerate(row):
                if val:
                    yy = drop_y + r
                    xx = x + c
                    if yy < 0 or yy >= height or xx < 0 or xx >= width:
                        return float("-inf")
                    sim_grid[yy][xx] = 1
        heights = [0] * width
        holes = 0
        lines = 0
        bumpiness = 0
        for col in range(width):
            top_row = None
            for row in range(height):
                if sim_grid[row][col] is not None:
                    top_row = row
                    break
            if top_row is not None:
                heights[col] = height - top_row
                for row in range(top_row + 1, height):
                    if sim_grid[row][col] is None:
                        holes += 1
        for row in range(height):
            if all(sim_grid[row][col] is not None for col in range(width)):
                lines += 1
        for col in range(width - 1):
            bumpiness += abs(heights[col] - heights[col + 1])
        well_depth = 0
        for col in range(1, width - 1):
            current = heights[col]
            left = heights[col - 1]
            right = heights[col + 1]
            if current < left and current < right:
                well_depth += min(left, right) - current
        avg_height = sum(heights) / width if width else 0
        max_height = max(heights) if heights else 0
        return (
            self.weights.get("height", -0.51) * avg_height
            + self.weights.get("lines", 0.76) * lines
            + self.weights.get("holes", -0.36) * holes
            + self.weights.get("bumpiness", -0.18) * bumpiness
            + self.weights.get("well_depth", -0.15) * well_depth
            + self.weights.get("max_height", 0.0) * max_height
        )

    def _run_one(self, stop_event=None):
        start_time = time.time()
        board = Board(WIDTH, HEIGHT)
        shape_names = list(SHAPES.keys())
        piece = Piece(random.choice(shape_names), (255, 255, 255))
        max_pieces = 350
        placed_pieces = 0
        while placed_pieces < max_pieces:
            if stop_event is not None and stop_event.is_set():
                break
            if not board.is_valid_position(piece):
                break
            best_score = float("-inf")
            best_placement = None
            for shape in self.rotations[piece.shape_name]:
                shape_width = len(shape[0])
                if shape_width > board.width:
                    continue
                for x in range(0, board.width - shape_width + 1):
                    y = self._fast_drop(shape, board.grid, board.width, board.height, x)
                    if y < 0:
                        continue
                    score = self._evaluate(shape, x, y, board.grid, board.width, board.height)
                    if score > best_score or (score == best_score and random.random() < 0.3):
                        best_score = score
                        best_placement = (shape, x, y)
            if best_placement is None:
                break
            shape, x, y = best_placement
            for r, row in enumerate(shape):
                for c, val in enumerate(row):
                    if val and y + r >= 0:
                        board.grid[y + r][x + c] = piece.color
            lines = board.clear_lines()
            board.lines_cleared_total += lines
            board.score += LINE_SCORES.get(lines, 0)
            if self.show_gameplay_callback:
                self.show_gameplay_callback(
                    grid=[row[:] for row in board.grid],
                    width=board.width,
                    height=board.height,
                    score=board.score,
                    lines=board.lines_cleared_total,
                    piece_name=piece.shape_name,
                    placed_pieces=placed_pieces + 1,
                )
                time.sleep(0.01)
            placed_pieces += 1
            piece = Piece(random.choice(shape_names), piece.color)
        elapsed = time.time() - start_time
        return board.score, board.lines_cleared_total, elapsed


# ================= PLAYER =================
class Player:
    def __init__(self, player_id, settings, board):
        self.id = player_id
        self.nickname = settings.get("nickname", f"Player {player_id}")
        self.color = pygame.Color(settings["color"])
        self.speed = settings["speed"]
        self.is_bot = settings.get("is_bot", False)
        self.board = board

        # --- Настройки ввода ---
        self.input_type = settings.get("input_type", "keyboard")
        self.gamepad_config = settings.get("gamepad_config", {})
        self.gamepad_manager = settings.get("gamepad_manager")

        self.hold_piece = None
        self.hold_used = False
        self.next_pieces = []
        self.current_piece = None
        self.alive = True
        self.fall_timer = 0
        self.level = 1
        self.game_over_time = None
        self.game = None
        self.zone_index = max(0, player_id - 1)

        # Состояние клавиатуры (DAS)
        self.key_state = {action: False for action in ["left", "right", "soft_drop", "hard_drop", "rotate", "hold"]}
        self.key_timers = {action: 0 for action in ["left", "right", "soft_drop"]}
        self.das_triggered = {action: False for action in ["left", "right", "soft_drop"]}

        # Состояние геймпада (DAS для осей/кнопок)
        self.gamepad_prev_state = {action: False for action in ["left", "right", "soft_drop", "hard_drop", "rotate", "hold"]}
        self.gamepad_timers = {action: 0 for action in ["left", "right", "soft_drop"]}
        self.gamepad_das_triggered = {action: False for action in ["left", "right", "soft_drop"]}

        self.bot = None
        if self.is_bot:
            ai_type = settings.get("ai_type", "qwen")
            ai_config = settings.get("ai_config", {})
            if ai_type == "custom":
                self.bot = CustomAI(self, ai_config)
            elif ai_type == "student":
                self.bot = None
            elif ai_type == "deepseek":
                self.bot = DeepSeekAI(self, ai_config)
            elif ai_type == "chatgpt":
                self.bot = ChatGPT_AI(self, ai_config)
            else:
                self.bot = QwenAI(self, ai_config)

        self.generate_next_pieces()
        self.spawn_piece()

    def generate_next_pieces(self, count=3):
        shapes = list(SHAPES.keys())
        for _ in range(count):
            self.next_pieces.append(Piece(random.choice(shapes), self.color))

    def _spawn_x(self, shape_width: int) -> int:
        game = getattr(self, "game", None)
        if game and game.game_mode == "coop":
            zone_w = WIDTH
            offset = self.zone_index * zone_w
            return offset + zone_w // 2 - shape_width // 2
        return WIDTH // 2 - shape_width // 2

    def spawn_piece(self):
        if not self.next_pieces:
            self.generate_next_pieces()
        self.current_piece = self.next_pieces.pop(0)
        self.current_piece.x = self._spawn_x(len(self.current_piece.shape[0]))
        self.current_piece.y = 0
        self.generate_next_pieces(1)
        self.hold_used = False
        if not self.board.is_valid_position(self.current_piece):
            self.alive = False
            self.game_over_time = time.time()
            if self.gamepad_manager:
                self.gamepad_manager.vibrate_on_game_over(self.id)

    def hold_current(self):
        if self.hold_piece is None:
            self.hold_piece = Piece(self.current_piece.shape_name, self.color)
            self.spawn_piece()
        else:
            temp = self.hold_piece
            self.hold_piece = Piece(self.current_piece.shape_name, self.color)
            self.current_piece = temp
            self.current_piece.x = self._spawn_x(len(self.current_piece.shape[0]))
            self.current_piece.y = 0
            if not self.board.is_valid_position(self.current_piece):
                self.alive = False
                self.game_over_time = time.time()
                if self.gamepad_manager:
                    self.gamepad_manager.vibrate_on_game_over(self.id)
        # В кооперативе бот может намеренно использовать Hold повторно до фиксации
        # фигуры. Это оставляет за ним возможность пользоваться общим воздушным
        # пространством и переставлять текущую/удерживаемую фигуру перед hard drop.
        coop_bot = (
            self.is_bot
            and getattr(getattr(self, "game", None), "game_mode", None) == "coop"
        )
        self.hold_used = False if coop_bot else True
        return True

    def update(self, dt, current_time):
        if not self.alive:
            return
        if self.is_bot:
            if self.bot:
                action = self.bot.get_action()
                if action:
                    self.handle_action(action)
            return

        # Обработка ввода в зависимости от типа
        if self.input_type == "gamepad" and self.gamepad_manager:
            self._handle_gamepad_input(dt)
        else:
            self._handle_keyboard_input(dt)

        # Падение фигуры
        self.fall_timer += dt
        effective_speed = min(10.0, self.speed + (self.level - 1) * 0.15)
        fall_interval = max(10, 1000 / (effective_speed * 10))
        while self.fall_timer >= fall_interval:
            self.move_piece(0, 1)
            self.fall_timer -= fall_interval

    def _handle_keyboard_input(self, dt):
        """Обработка ввода с клавиатуры (DAS)"""
        for action in ["left", "right", "soft_drop"]:
            if self.key_state[action]:
                if not self.das_triggered[action]:
                    self.handle_action(action)
                    self.das_triggered[action] = True
                    self.key_timers[action] = 0
                else:
                    self.key_timers[action] += dt
                    if self.key_timers[action] >= DAS_DELAY:
                        while self.key_timers[action] >= DAS_DELAY + DAS_REPEAT:
                            self.handle_action(action)
                            self.key_timers[action] -= DAS_REPEAT
            else:
                self.das_triggered[action] = False
                self.key_timers[action] = 0

    def _handle_gamepad_input(self, dt):
        """Обработка ввода с геймпада с поддержкой DAS"""
        if not self.gamepad_manager:
            return
        config = self.gamepad_config
        if not config:
            return
        binds = config.get("binds", {})
        axis_binds = config.get("axis_binds", {})
        use_axes = config.get("use_axes", True)

        # Опрос кнопок и осей
        current_state = {action: False for action in self.key_state}
        for action, bind in binds.items():
            bind_type = bind.get("type", "button")
            if bind_type == "button":
                btn_idx = bind.get("value")
                if btn_idx is not None and self.gamepad_manager.read_button(self.id, btn_idx):
                    current_state[action] = True
            elif bind_type == "hat":
                hat_idx = bind.get("hat", 0)
                direction = tuple(bind.get("direction", (0, 0)))
                if tuple(self.gamepad_manager.read_hat(self.id, hat_idx)) == direction:
                    current_state[action] = True
            elif bind_type == "axis":
                axis_idx = bind.get("axis")
                direction = bind.get("direction", 1)
                if axis_idx is not None:
                    axis_val = self.gamepad_manager.read_axis(self.id, axis_idx)
                    if (axis_val * direction) > 0:
                        current_state[action] = True

        # Опрос осей для движения
        if use_axes:
            for action, bind in axis_binds.items():
                axis_idx = bind.get("axis")
                direction = bind.get("direction", 1)
                if axis_idx is not None:
                    axis_val = self.gamepad_manager.read_axis(self.id, axis_idx)
                    if (axis_val * direction) > 0:
                        current_state[action] = True

        # Применение состояния с DAS
        for action in ["left", "right", "soft_drop"]:
            if current_state[action]:
                if not self.gamepad_das_triggered[action]:
                    self.handle_action(action)
                    self.gamepad_das_triggered[action] = True
                    self.gamepad_timers[action] = 0
                else:
                    self.gamepad_timers[action] += dt
                    if self.gamepad_timers[action] >= DAS_DELAY:
                        while self.gamepad_timers[action] >= DAS_DELAY + DAS_REPEAT:
                            self.handle_action(action)
                            self.gamepad_timers[action] -= DAS_REPEAT
            else:
                self.gamepad_das_triggered[action] = False
                self.gamepad_timers[action] = 0

        # Однократные действия (rotate, hard_drop, hold)
        for action in ["rotate", "hard_drop", "hold"]:
            if current_state[action] and not self.gamepad_prev_state[action]:
                self.handle_action(action)

        self.gamepad_prev_state = current_state.copy()

    def handle_action(self, action):
        """Обработка действия с вибрацией"""
        if not self.alive or self.current_piece is None:
            return
        if action == "left":
            self.move_piece(-1, 0)
        elif action == "right":
            self.move_piece(1, 0)
        elif action == "soft_drop":
            self.move_piece(0, 1)
        elif action == "hard_drop":
            self.hard_drop()
            if self.gamepad_manager:
                self.gamepad_manager.vibrate_on_hard_drop(self.id)
        elif action == "rotate":
            self.rotate_piece()
        elif action == "hold":
            self.hold_current()

    def move_piece(self, dx, dy):
        self.current_piece.move(dx, dy)
        if not self.board.is_valid_position(self.current_piece):
            self.current_piece.move(-dx, -dy)
            if dy == 1:
                self.lock_piece()

    def rotate_piece(self):
        self.current_piece.rotate()
        if not self.board.is_valid_position(self.current_piece):
            for dx in [-1, 1, -2, 2]:
                self.current_piece.move(dx, 0)
                if self.board.is_valid_position(self.current_piece):
                    return
                self.current_piece.move(-dx, 0)
            for _ in range(3):
                self.current_piece.rotate()

    def hard_drop(self):
        while self.board.is_valid_position(self.current_piece):
            self.current_piece.move(0, 1)
        self.current_piece.move(0, -1)
        self.lock_piece()

    def lock_piece(self):
        old_lines = self.board.lines_cleared_total
        self.board.place_piece(self.current_piece)
        new_lines = self.board.lines_cleared_total
        # Вибрация при очистке линий
        if new_lines > old_lines and self.gamepad_manager:
            self.gamepad_manager.vibrate_on_line_clear(self.id, new_lines - old_lines)
        new_level = 1 + self.board.lines_cleared_total // 10
        if new_level > self.level:
            self.level = new_level
        self.spawn_piece()


# ================= GAME =================
class Game:
    def __init__(self, settings):
        pygame.init()
        pygame.joystick.init()

        self.settings = settings
        self.current_user = settings.get("current_user", "Guest")
        self.game_mode = settings["game_mode"]
        self.players_data = settings["players"]
        self.dynamic_keymap = settings.get("dynamic_keymap", {})
        self.is_spectator = settings.get("is_spectator", False)
        self.num_players = len([p for p in self.players_data.values() if p.get("enabled", False)])
        self.players = []
        self.client_id = None

        # Менеджер геймпадов
        self.gamepad_manager = GamepadManager()

        if self.game_mode == "self_learning":
            self.running = False
            return

        self.running = True
        self.paused = False
        self.clock = pygame.time.Clock()
        self.start_time = time.time()
        self.font = pygame.font.Font(None, 24)
        self.small_font = pygame.font.Font(None, 18)
        self.big_font = pygame.font.Font(None, 48)

        # Создание игроков
        if self.game_mode == "coop":
            total_width = WIDTH * self.num_players
            self.shared_board = Board(total_width, HEIGHT)
            idx = 0
            for pid, pdata in self.players_data.items():
                if pdata.get("enabled"):
                    pdata["gamepad_manager"] = self.gamepad_manager
                    p = Player(pid, pdata, self.shared_board)
                    p.zone_index = idx
                    idx += 1
                    self.players.append(p)
        elif self.game_mode == "2vs2":
            t1, t2 = [], []
            for pid, pdata in self.players_data.items():
                if pdata.get("enabled"):
                    if len(t1) < 2:
                        t1.append((pid, pdata))
                    else:
                        t2.append((pid, pdata))
            self.team_board_w = WIDTH * 2
            self.team1_board = Board(self.team_board_w, HEIGHT)
            self.team2_board = Board(self.team_board_w, HEIGHT)
            self.teams = [
                {"board": self.team1_board, "players": []},
                {"board": self.team2_board, "players": []},
            ]
            for pid, pdata in t1:
                pdata["gamepad_manager"] = self.gamepad_manager
                p = Player(pid, pdata, self.team1_board)
                self.players.append(p)
                self.teams[0]["players"].append(p)
            for pid, pdata in t2:
                pdata["gamepad_manager"] = self.gamepad_manager
                p = Player(pid, pdata, self.team2_board)
                self.players.append(p)
                self.teams[1]["players"].append(p)
        else:
            for pid, pdata in self.players_data.items():
                if pdata.get("enabled"):
                    pdata["gamepad_manager"] = self.gamepad_manager
                    self.players.append(Player(pid, pdata, Board(WIDTH, HEIGHT, pdata["color"])))

        for p in self.players:
            p.game = self

        # Привязка геймпадов к игрокам
        for p in self.players:
            if p.input_type == "gamepad":
                assigned_gp = self.players_data.get(p.id, {}).get("assigned_gamepad")
                if assigned_gp is not None and assigned_gp >= 0:
                    self.gamepad_manager.assign_gamepad_to_player(p.id, assigned_gp)
                    Log.info(f"Player {p.id} ({p.nickname}) -> gamepad index {assigned_gp}")

        # Teacher-Student
        if self.game_mode == "teacher_student":
            teacher = next((p for p in self.players if p.id == 1), None)
            student = next((p for p in self.players if p.id == 2), None)
            if student is not None:
                delay = int(settings.get("teacher_student_delay", TEACHER_STUDENT_DELAY))
                student_config = settings.get("players", {}).get(2, {}).get("ai_config", {})
                student.bot = StudentAI(student, teacher, delay=delay, config=student_config)
                student.is_bot = True

        self.layout_positions = self.calculate_layout()
        self.remote_player_boards = {}
        self.network_client = None

        # Сеть
        if self.game_mode in ["lan", "global"] or self.settings.get("network_mode") in ["lan", "online"]:
            host = settings.get("server_host", "127.0.0.1")
            port = settings.get("server_port", 8888)
            room_name = settings.get("room_name", "default_room")
            is_host = settings.get("is_host", True)
            self.client_id = uuid.uuid4().hex[:8]
            self._own_state_keys = set()
            player_info = {
                f"{self.client_id}:{p.id}": {
                    "client_id": self.client_id,
                    "nickname": p.nickname,
                    "color": f"#{p.color.r:02x}{p.color.g:02x}{p.color.b:02x}",
                    "is_spectator": False,
                }
                for p in self.players
            }
            network_mode = self.settings.get("network_mode")
            self.network_start_error = ""
            if network_mode == "lan" and is_host:
                self.embedded_server = EmbeddedRoomServer(port=port)
                try:
                    self.embedded_server.start()
                    port = self.embedded_server.port
                    self.settings["server_port"] = port
                    host = "127.0.0.1"
                except Exception as exc:
                    self.embedded_server = None
                    self.network_start_error = f"Не удалось запустить LAN-хост: {exc}"
                    Log.error(self.network_start_error)
            else:
                self.embedded_server = None
            self.network_client = NetworkClient(
                host, port, room_name, is_host, player_info,
                client_id=self.client_id,
                auto_discover=(network_mode == "lan" and not is_host),
            )
            if not self.network_start_error:
                self.network_client.start()
            self.remote_player_boards = {}
            self._network_page_started = time.time()
            self._network_page = 0

        self.screen = pygame.display.set_mode((self.layout_width, self.layout_height))
        pygame.display.set_caption("Tetris MP")

        # Информация о подключённых геймпадах
        available = self.gamepad_manager.get_available_gamepads()
        if available:
            Log.info(f"Available gamepads: {len(available)}")
            for gp in available:
                Log.info(f"  - {gp['name']} (ID: {gp['id']})")
        else:
            Log.info("No gamepads detected")

    def calculate_layout(self):
        board_px_w, board_px_h = WIDTH * CELL_SIZE, HEIGHT * CELL_SIZE
        spacing, info_top = 20, 30
        info_bottom = 100 if self.game_mode != "coop" else 140
        if self.game_mode == "coop":
            total_w = (WIDTH * self.num_players * CELL_SIZE) + 40
            total_h = info_top + board_px_h + info_bottom + 40
            self.layout_width, self.layout_height = total_w, total_h
            self.board_position = (20, info_top + 20)
            self.board_width_px = WIDTH * self.num_players * CELL_SIZE
            self.board_height_px = board_px_h
            return []
        elif self.game_mode == "2vs2":
            board_px_w = self.team_board_w * CELL_SIZE
            total_w = (board_px_w * 2) + (spacing * 3)
            total_h = info_top + board_px_h + info_bottom + spacing * 2
            self.layout_width, self.layout_height = total_w, total_h
            self.board_width_px, self.board_height_px = board_px_w, board_px_h
            self.team_positions = [
                (spacing, info_top + spacing),
                (spacing + board_px_w + spacing, info_top + spacing),
            ]
            return self.team_positions
        elif self.game_mode in ["lan", "global", "multiplayer"] or self.settings.get("network_mode") in ["lan", "online"]:
            board_px_w = WIDTH * CELL_SIZE
            board_px_h = HEIGHT * CELL_SIZE
            mini_w = 100
            info_w = 150
            side_gap = 20
            spacing = 20
            total_w = (mini_w + info_w) + side_gap + board_px_w + side_gap + (mini_w + info_w) + spacing
            total_h = board_px_h + 120
            self.layout_width, self.layout_height = total_w, total_h
            self.board_width_px, self.board_height_px = board_px_w, board_px_h
            return []
        else:
            cols = min(self.num_players, 4)
            rows = (self.num_players + cols - 1) // cols
            total_w = cols * (board_px_w + spacing) + spacing
            total_h = rows * (board_px_h + info_bottom + spacing) + info_top
            self.layout_width, self.layout_height = total_w, total_h
            self.board_width_px, self.board_height_px = board_px_w, board_px_h
            positions = []
            for idx in range(self.num_players):
                col, row = idx % cols, idx // cols
                positions.append((
                    spacing + col * (board_px_w + spacing),
                    info_top + spacing + row * (board_px_h + info_bottom + spacing),
                ))
            return positions

    def run(self):
        Log.info(f"Game started. Mode: {self.game_mode}, Players: {self.num_players}")
        if self.game_mode == "self_learning":
            return
        try:
            while self.running:
                dt = self.clock.tick(60)
                current_time = time.time()

                # Обновление геймпадов
                self.gamepad_manager.update()

                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        self.running = False
                    elif event.type == pygame.KEYDOWN:
                        if event.key in (pygame.K_p, pygame.K_SPACE, pygame.K_ESCAPE):
                            self.paused = not self.paused
                        elif not self.paused and not self.is_spectator:
                            self.handle_keydown(event.key)
                    elif event.type == pygame.KEYUP:
                        if not self.paused and not self.is_spectator:
                            self.handle_keyup(event.key)
                    elif event.type == pygame.MOUSEBUTTONDOWN and self.paused:
                        mouse_pos = pygame.mouse.get_pos()
                        if hasattr(self, "btn_resume") and self.btn_resume.collidepoint(mouse_pos):
                            self.paused = False
                        elif hasattr(self, "btn_quit") and self.btn_quit.collidepoint(mouse_pos):
                            self.running = False
                    # События геймпадов
                    elif event.type == pygame.JOYBUTTONDOWN:
                        if not self.paused and not self.is_spectator:
                            self._handle_joy_button(event.joy, event.button, pressed=True)
                    elif event.type == pygame.JOYBUTTONUP:
                        if not self.paused and not self.is_spectator:
                            self._handle_joy_button(event.joy, event.button, pressed=False)

                if not self.paused:
                    for player in self.players:
                        if not getattr(player, "is_spectator", False):
                            player.update(dt, current_time)
                    self.check_game_over()

                if self.network_client:
                    self.remote_player_boards = dict(self.network_client.remote_players)
                    if not self.paused:
                        local_state = {}
                        for p in self.players:
                            key = f"{self.network_client.client_id}:{p.id}"
                            local_state[key] = {
                                "client_id": self.network_client.client_id,
                                "nickname": p.nickname,
                                "color": f"#{p.color.r:02x}{p.color.g:02x}{p.color.b:02x}",
                                "score": p.board.score,
                                "lines": p.board.lines_cleared_total,
                                "alive": p.alive,
                                "level": p.level,
                                "speed": min(10.0, p.speed + (p.level - 1) * 0.15),
                                "time": int(
                                    (p.game_over_time - self.start_time)
                                    if (not p.alive and p.game_over_time)
                                    else (time.time() - self.start_time)
                                ),
                                "grid": [
                                    [1 if cell is not None else 0 for cell in row]
                                    for row in p.board.grid
                                ],
                                "next_shape": p.next_pieces[0].shape_name if p.next_pieces else None,
                                "next_color": (
                                    f"#{p.next_pieces[0].color.r:02x}"
                                    f"{p.next_pieces[0].color.g:02x}"
                                    f"{p.next_pieces[0].color.b:02x}"
                                    if p.next_pieces else "#FFFFFF"
                                ),
                                "hold_shape": p.hold_piece.shape_name if p.hold_piece else None,
                                "hold_color": (
                                    f"#{p.hold_piece.color.r:02x}"
                                    f"{p.hold_piece.color.g:02x}"
                                    f"{p.hold_piece.color.b:02x}"
                                    if p.hold_piece else "#FFFFFF"
                                ),
                            }
                        self._own_state_keys = set(local_state.keys())
                        self.network_client.send_state(local_state)

                self.draw()
                if self.paused:
                    self.draw_pause_overlay()
                pygame.display.flip()
        finally:
            if self.network_client:
                self.network_client.stop()
                self.network_client = None
            if getattr(self, "embedded_server", None):
                self.embedded_server.stop()
                self.embedded_server = None
            pygame.display.quit()
            pygame.quit()
            Log.info("Game stopped, resources released.")

    def _handle_joy_button(self, joy_idx, button, pressed):
        """Обрабатывает только специальный Gamepad Menu/Start.

        Обычные configurable binds намеренно НЕ обрабатываются здесь: они
        читаются через Player._handle_gamepad_input(), иначе A/B/X/Y получают
        двойное срабатывание (polling + JOYBUTTONDOWN).
        """
        if not pressed or self.paused or self.is_spectator:
            return
        # pygame 2 обычно передаёт instance_id, а настройки хранят device index.
        gp_index = None
        gp_info = None
        for idx, info in self.gamepad_manager.gamepads.items():
            if idx == joy_idx or info.get("id") == joy_idx:
                gp_index = idx
                gp_info = info
                break
        if gp_index is None or gp_info is None:
            return

        for player in self.players:
            if player.is_bot or not player.alive or player.input_type != "gamepad":
                continue
            assigned = self.players_data.get(player.id, {}).get("assigned_gamepad")
            if assigned != gp_index:
                continue
            config = player.gamepad_config or {}
            menu_bindings = config.get("menu_bindings", {})
            guid = gp_info.get("guid")
            if guid is not None and str(menu_bindings.get(str(guid))) == str(button):
                self.running = False
                return

    def handle_keydown(self, key):
        for player in self.players:
            if player.is_bot or not player.alive:
                continue
            if player.input_type == "gamepad":
                continue  # Геймпад обрабатывается отдельно

            # Берём бинды конкретного игрока из dynamic_keymap
            custom_keymap = self.dynamic_keymap.get(player.id, {})
            base_keymap = KEYMAP.get(player.id, {})
            active_keymap = {**base_keymap, **custom_keymap}
            for action, k in active_keymap.items():
                if isinstance(k, int):
                    match = key == k
                else:
                    event_name = pygame.key.name(key).lower().replace(" ", "")
                    map_name = str(k).lower().replace(" ", "")
                    match = event_name == map_name
                if match:
                    if action in ["rotate", "hard_drop", "hold"]:
                        player.handle_action(action)
                    else:
                        player.key_state[action] = True
                    if self.game_mode == "teacher_student" and player.id == 1:
                        student = next((p for p in self.players if p.id == 2), None)
                        if student and student.bot and isinstance(student.bot, StudentAI):
                            student.bot.log_teacher_action(action)

    def handle_keyup(self, key):
        for player in self.players:
            if player.is_bot:
                continue
            if player.input_type == "gamepad":
                continue
            custom_keymap = self.dynamic_keymap.get(player.id, {})
            base_keymap = KEYMAP.get(player.id, {})
            active_keymap = {**base_keymap, **custom_keymap}
            for action, k in active_keymap.items():
                if isinstance(k, int):
                    match = key == k
                else:
                    event_name = pygame.key.name(key).lower().replace(" ", "")
                    map_name = str(k).lower().replace(" ", "")
                    match = event_name == map_name
                if match and action not in ["rotate", "hard_drop", "hold"]:
                    player.key_state[action] = False

    def check_game_over(self):
        if self.game_mode == "2vs2":
            t1_alive = any(p.alive for p in self.teams[0]["players"])
            t2_alive = any(p.alive for p in self.teams[1]["players"])
            if not t1_alive or not t2_alive:
                self.running = False
        elif self.game_mode == "teacher_student":
            teacher = next((p for p in self.players if p.id == 1), None)
            student = next((p for p in self.players if p.id == 2), None)
            if teacher and not teacher.alive:
                self.running = False
            if student and not student.alive:
                self.running = False
        else:
            if not any(p.alive for p in self.players):
                self.running = False

    # === Методы отрисовки ===
    def draw(self):
        self.screen.fill((30, 30, 30))
        if self.game_mode in ["lan", "global"] or self.settings.get("network_mode") in ["lan", "online"]:
            self.draw_network()
        elif self.game_mode == "coop":
            self.draw_coop()
        elif self.game_mode == "2vs2":
            self.draw_2vs2()
        else:
            self.draw_vs()
        connection_error = getattr(self, "network_start_error", "") or (
            self.network_client.connection_error
            if self.network_client and self.network_client.connection_status == "failed" else ""
        )
        if connection_error:
            message = self.small_font.render(f"Сеть: {connection_error[:100]}", True, (255, 220, 220))
            banner = pygame.Surface((min(self.layout_width - 20, message.get_width() + 18), 24), pygame.SRCALPHA)
            banner.fill((105, 25, 35, 220))
            self.screen.blit(banner, (10, 6))
            self.screen.blit(message, (18, 10))

    def _parse_hex_color(self, color_str):
        if isinstance(color_str, str) and color_str.startswith("#") and len(color_str) == 7:
            try:
                return int(color_str[1:3], 16), int(color_str[3:5], 16), int(color_str[5:7], 16)
            except ValueError:
                return (255, 255, 255)
        return (255, 255, 255)

    def _draw_remote_piece_preview(self, shape_name, color, x, y):
        if not shape_name or shape_name not in SHAPES:
            return
        shape = SHAPES[shape_name]
        cell_size = 6
        for r, row in enumerate(shape):
            for c, val in enumerate(row):
                if val:
                    pygame.draw.rect(self.screen, color, (x + c * cell_size, y + r * cell_size, cell_size, cell_size))

    def draw_minimized_board(self, board, x, y, player_color, nickname="", mini_h=150):
        mini_cell_x = MINI_BOARD_WIDTH / board.width
        mini_cell_y = mini_h / board.height
        w = int(mini_cell_x * board.width)
        h = int(mini_cell_y * board.height)
        pygame.draw.rect(self.screen, (80, 80, 80), (x - 1, y - 1, w + 2, h + 2), 1)
        for row in range(board.height):
            for col in range(board.width):
                color = board.grid[row][col]
                if color:
                    rect = pygame.Rect(
                        x + int(col * mini_cell_x),
                        y + int(row * mini_cell_y),
                        max(1, int(mini_cell_x)),
                        max(1, int(mini_cell_y)),
                    )
                    pygame.draw.rect(self.screen, color, rect)
        if nickname:
            nick_surf = self.small_font.render(nickname[:10], True, player_color)
            self.screen.blit(nick_surf, (x, y - 12))

    def draw_network(self):
        if not self.players:
            return
        local_player = next((p for p in self.players if not p.is_bot), self.players[0])
        others = []
        for p in self.players:
            if p is not local_player:
                others.append(("local", p, None))
        prefix = f"{self.client_id}:" if getattr(self, "client_id", None) else None
        own_state_keys = getattr(self, "_own_state_keys", set())
        own_identity = set()
        for p in self.players:
            own_identity.add((p.nickname, f"#{p.color.r:02x}{p.color.g:02x}{p.color.b:02x}"))
        for pid, pdata in self.remote_player_boards.items():
            if not isinstance(pdata, dict):
                continue
            if prefix and isinstance(pid, str) and pid.startswith(prefix):
                continue
            if pid in own_state_keys:
                continue
            remote_client_id = pdata.get("client_id")
            if remote_client_id is not None:
                if remote_client_id == self.client_id:
                    continue
            else:
                identity = (pdata.get("nickname"), pdata.get("color"))
                if identity in own_identity:
                    continue
            others.append(("remote", pid, pdata))
        main_x = (self.layout_width - self.board_width_px) // 2
        main_y = max(20, (self.layout_height - self.board_height_px) // 2)
        self.draw_board(local_player.board, main_x, main_y, local_player)
        info_x = main_x
        info_y = main_y + self.board_height_px + 10
        self.draw_player_info(local_player, info_x, info_y)
        if not others:
            hint = self.font.render("Waiting for other players...", True, (200, 200, 200))
            self.screen.blit(hint, hint.get_rect(center=(self.layout_width // 2, 20)))
            return
        mini_w = 100
        info_w = 150
        side_gap = 20
        left_x = max(10, main_x - side_gap - mini_w - info_w)
        right_x = min(self.layout_width - mini_w - info_w - 10, main_x + self.board_width_px + side_gap)
        per_side = 4
        page_size = per_side * 2
        page_count = max(1, (len(others) + page_size - 1) // page_size)
        if time.time() - getattr(self, "_network_page_started", 0) >= 5.0:
            self._network_page = (getattr(self, "_network_page", 0) + 1) % page_count
            self._network_page_started = time.time()
        page = getattr(self, "_network_page", 0) % page_count
        first = page * page_size
        visible = others[first:first + page_size]
        max_per_side = max(min(per_side, len(visible)), 1)
        available_height = max(120, self.layout_height - main_y - 35)
        mini_h = min(120, max(42, available_height // max_per_side))
        for i, item in enumerate(visible):
            if i < per_side:
                self._draw_other_player(item, left_x, main_y + i * mini_h, mini_h)
            else:
                self._draw_other_player(item, right_x, main_y + (i - per_side) * mini_h, mini_h)
        if page_count > 1:
            page_label = self.small_font.render(
                f"Players {first + 1}-{first + len(visible)} / {len(others)}  (auto page {page + 1}/{page_count})",
                True, (220, 220, 220))
            self.screen.blit(page_label, (10, self.layout_height - 22))

    def _draw_other_player(self, item, x, y, mini_h):
        kind, payload, pdata = item
        if kind == "local":
            p = payload
            self.draw_minimized_board(p.board, x, y, p.color, p.nickname, mini_h)
        else:
            self._draw_remote_minimized_board(pdata, x, y, mini_h)

    def _draw_remote_minimized_board(self, pdata, x, y, mini_h=150):
        grid = pdata.get("grid") or []
        color_str = pdata.get("color", "#FFFFFF")
        nickname = pdata.get("nickname", "Remote")
        color = self._parse_hex_color(color_str)
        mini_cell_x = MINI_BOARD_WIDTH / WIDTH
        mini_cell_y = mini_h / HEIGHT
        w = int(mini_cell_x * WIDTH)
        h = int(mini_cell_y * HEIGHT)
        pygame.draw.rect(self.screen, (80, 80, 80), (x - 1, y - 1, w + 2, h + 2), 1)
        for row in range(min(len(grid), HEIGHT)):
            row_data = grid[row]
            for col in range(min(len(row_data), WIDTH)):
                if row_data[col]:
                    rect = pygame.Rect(
                        x + int(col * mini_cell_x),
                        y + int(row * mini_cell_y),
                        max(1, int(mini_cell_x)),
                        max(1, int(mini_cell_y)),
                    )
                    pygame.draw.rect(self.screen, color, rect)
        text_x = x + w + 10
        text_y = y
        self.screen.blit(self.small_font.render(str(nickname)[:12], True, color), (text_x, text_y))
        self.screen.blit(self.small_font.render(f"Score: {pdata.get('score', 0)}", True, (255, 255, 255)), (text_x, text_y + 20))
        self.screen.blit(self.small_font.render(f"Lines: {pdata.get('lines', 0)}", True, (200, 200, 200)), (text_x, text_y + 38))
        time_val = pdata.get("time", 0)
        self.screen.blit(self.small_font.render(f"Time: {time_val}s", True, (255, 255, 255)), (text_x, text_y + 56))
        self.screen.blit(self.small_font.render("Next:", True, (255, 255, 255)), (text_x, text_y + 80))
        if pdata.get("next_shape"):
            next_color = self._parse_hex_color(pdata.get("next_color", "#FFFFFF"))
            self._draw_remote_piece_preview(pdata["next_shape"], next_color, text_x + 45, text_y + 82)
        self.screen.blit(self.small_font.render("Hold:", True, (255, 255, 255)), (text_x, text_y + 105))
        if pdata.get("hold_shape"):
            hold_color = self._parse_hex_color(pdata.get("hold_color", "#FFFFFF"))
            self._draw_remote_piece_preview(pdata["hold_shape"], hold_color, text_x + 45, text_y + 107)

    def draw_vs(self):
        for idx, player in enumerate(self.players):
            x, y = self.layout_positions[idx]
            nick_surf = self.font.render(player.nickname, True, player.color)
            self.screen.blit(nick_surf, (x + self.board_width_px // 2 - nick_surf.get_width() // 2, y - 30))
            self.draw_board(player.board, x, y, player)
            self.draw_player_info(player, x, y + self.board_height_px + 5)

    def draw_coop(self):
        x, y = self.board_position
        spacing = 150
        start_x = (self.layout_width - spacing * self.num_players) // 2 + 20
        for i, player in enumerate(self.players):
            px = start_x + i * spacing
            nick_surf = self.font.render(player.nickname, True, player.color)
            self.screen.blit(nick_surf, (px, 10))
        self.draw_board(self.shared_board, x, y, active_player=None)
        for player in self.players:
            if player.alive and player.current_piece:
                self.draw_active_piece(player, x, y)

        # Полупрозрачная подсказка от AI-союзника: цвет совпадает с цветом игрока.
        coop_bots = [p for p in self.players if p.is_bot and p.alive and getattr(p, "bot", None)]
        for target in self.players:
            if target.is_bot or not target.alive or not target.current_piece:
                continue
            hint = None
            for bot_player in coop_bots:
                if bot_player is target:
                    continue
                try:
                    hint = bot_player.bot.get_coop_hint(target)
                except Exception as e:
                    Log.debug(f"Coop hint P{bot_player.id}->P{target.id} failed: {e}")
                if hint:
                    break
            if not hint:
                continue
            shape = hint.get("shape")
            if not shape:
                continue
            for r, row in enumerate(shape):
                for c, val in enumerate(row):
                    if not val:
                        continue
                    cx = hint["target_x"] + c
                    cy = hint["target_y"] + r
                    if 0 <= cx < self.shared_board.width and 0 <= cy < self.shared_board.height:
                        surf = pygame.Surface((CELL_SIZE, CELL_SIZE), pygame.SRCALPHA)
                        surf.fill((target.color.r, target.color.g, target.color.b, 128))
                        self.screen.blit(surf, (x + cx * CELL_SIZE, y + cy * CELL_SIZE))
                        pygame.draw.rect(self.screen, target.color,
                                         (x + cx * CELL_SIZE, y + cy * CELL_SIZE, CELL_SIZE, CELL_SIZE), 1)

        info_y = y + self.board_height_px + 10
        for i, player in enumerate(self.players):
            px = start_x + i * spacing
            self.draw_player_info(player, px, info_y)

    def draw_2vs2(self):
        for i in range(2):
            x, y = self.team_positions[i]
            team_label = self.font.render(f"TEAM {i + 1}", True, (200, 200, 200))
            self.screen.blit(team_label, (x + self.board_width_px // 2 - team_label.get_width() // 2, y - 25))
            board = self.teams[i]["board"]
            active = next((p for p in self.teams[i]["players"] if p.alive and p.current_piece), None)
            self.draw_board(board, x, y, active)
            info_y = y + self.board_height_px + 5
            for j, p in enumerate(self.teams[i]["players"]):
                self.draw_player_info(p, x + j * 150, info_y)

    def draw_board(self, board, x, y, active_player=None):
        pygame.draw.rect(self.screen, (100, 100, 100),
                         (x - 2, y - 2, board.width * CELL_SIZE + 4, board.height * CELL_SIZE + 4), 2)
        for row in range(board.height):
            for col in range(board.width):
                color = board.grid[row][col]
                rect = pygame.Rect(x + col * CELL_SIZE, y + row * CELL_SIZE, CELL_SIZE, CELL_SIZE)
                if color:
                    pygame.draw.rect(self.screen, color, rect)
                pygame.draw.rect(self.screen, (60, 60, 60), rect, 1)
        if active_player and active_player.current_piece and active_player.alive:
            self.draw_active_piece(active_player, x, y)

    def draw_active_piece(self, player, offset_x, offset_y):
        piece = player.current_piece
        board = player.board
        ghost = copy.deepcopy(piece)
        board.drop_height(ghost)
        for cx, cy in ghost.get_cells():
            if 0 <= cy < board.height:
                s = pygame.Surface((CELL_SIZE, CELL_SIZE), pygame.SRCALPHA)
                s.fill((*player.color[:3], 80))
                self.screen.blit(s, (offset_x + cx * CELL_SIZE, offset_y + cy * CELL_SIZE))
        for cx, cy in piece.get_cells():
            if 0 <= cy < board.height:
                pygame.draw.rect(self.screen, player.color, (offset_x + cx * CELL_SIZE, offset_y + cy * CELL_SIZE, CELL_SIZE, CELL_SIZE))
                pygame.draw.rect(self.screen, (255, 255, 255), (offset_x + cx * CELL_SIZE, offset_y + cy * CELL_SIZE, CELL_SIZE, CELL_SIZE), 1)

    def draw_player_info(self, player, x, y):
        self.screen.blit(self.small_font.render("Next:", True, (255, 255, 255)), (x, y))
        if player.next_pieces:
            self.draw_piece_preview(player.next_pieces[0], x, y + 15)
        self.screen.blit(self.small_font.render("Hold:", True, (255, 255, 255)), (x + 60, y))
        if player.hold_piece:
            self.draw_piece_preview(player.hold_piece, x + 60, y + 15)
        self.screen.blit(self.small_font.render(f"Score: {player.board.score}", True, (255, 255, 255)), (x, y + 50))
        self.screen.blit(self.small_font.render(f"Lines: {player.board.lines_cleared_total}", True, (200, 200, 200)), (x, y + 68))
        self.screen.blit(self.small_font.render(
            f"Lvl: {player.level} | Spd: {min(10.0, player.speed + (player.level - 1) * 0.15):.1f}",
            True, (200, 200, 200)), (x, y + 86))
        time_val = (
            (player.game_over_time - self.start_time)
            if (not player.alive and player.game_over_time)
            else (time.time() - self.start_time)
        )
        self.screen.blit(self.small_font.render(f"Time: {int(time_val)}s", True, (255, 255, 255)), (x, y + 104))

    def draw_piece_preview(self, piece, x, y):
        for r, row in enumerate(piece.shape):
            for c, val in enumerate(row):
                if val:
                    pygame.draw.rect(self.screen, piece.color, (x + c * CELL_SIZE, y + r * CELL_SIZE, CELL_SIZE, CELL_SIZE))
                    pygame.draw.rect(self.screen, (255, 255, 255), (x + c * CELL_SIZE, y + r * CELL_SIZE, CELL_SIZE, CELL_SIZE), 1)

    def draw_pause_overlay(self):
        overlay = pygame.Surface((self.layout_width, self.layout_height), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 180))
        self.screen.blit(overlay, (0, 0))
        pause_text = self.big_font.render("PAUSE", True, (255, 255, 255))
        text_rect = pause_text.get_rect(center=(self.layout_width // 2, self.layout_height // 2 - 60))
        self.screen.blit(pause_text, text_rect)
        btn_w, btn_h = 220, 50
        self.btn_resume = pygame.Rect(self.layout_width // 2 - btn_w // 2, self.layout_height // 2, btn_w, btn_h)
        self.btn_quit = pygame.Rect(self.layout_width // 2 - btn_w // 2, self.layout_height // 2 + 70, btn_w, btn_h)
        mouse_pos = pygame.mouse.get_pos()
        color_resume = (0, 220, 0) if self.btn_resume.collidepoint(mouse_pos) else (0, 180, 0)
        pygame.draw.rect(self.screen, color_resume, self.btn_resume, border_radius=8)
        text_resume = self.font.render("Resume", True, (255, 255, 255))
        self.screen.blit(text_resume, text_resume.get_rect(center=self.btn_resume.center))
        color_quit = (220, 0, 0) if self.btn_quit.collidepoint(mouse_pos) else (180, 0, 0)
        pygame.draw.rect(self.screen, color_quit, self.btn_quit, border_radius=8)
        text_quit = self.font.render("Quit game", True, (255, 255, 255))
        self.screen.blit(text_quit, text_quit.get_rect(center=self.btn_quit.center))



# ================= EMBEDDED LAN SERVER =================
class _RoomDiscoveryProtocol(asyncio.DatagramProtocol):
    def __init__(self, server, tcp_port):
        self.server = server
        self.tcp_port = tcp_port

    def connection_made(self, transport):
        self.transport = transport

    def datagram_received(self, data, addr):
        try:
            request = json.loads(data.decode("utf-8"))
            if request.get("action") != "discover" or request.get("app") != "TETRISMP":
                return
            room_id = str(request.get("room_id", ""))
            if room_id not in self.server.rooms:
                return
            payload = json.dumps({
                "app": "TETRISMP", "room_id": room_id, "port": self.tcp_port
            }).encode("utf-8")
            self.transport.sendto(payload, addr)
        except Exception:
            return


class EmbeddedRoomServer:
    """LAN room host embedded in the game process; no server.py process needed."""
    def __init__(self, port=8888, discovery_port=8889):
        self.port = int(port)
        self.discovery_port = int(discovery_port)
        self.rooms = {}
        self.clients = {}
        self.loop = None
        self.thread = None
        self.server = None
        self.transport = None
        self.ready = threading.Event()
        self.error = ""

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(target=self._thread_main, name="Tetris-LAN-Server", daemon=True)
        self.thread.start()
        self.ready.wait(2.5)
        if self.error:
            raise OSError(self.error)

    def _thread_main(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self._start())
            self.ready.set()
            self.loop.run_forever()
        except Exception as exc:
            self.error = str(exc)
            self.ready.set()
        finally:
            try:
                self.loop.run_until_complete(self._cleanup())
            except Exception:
                pass
            self.loop.close()

    async def _start(self):
        try:
            self.server = await asyncio.start_server(self._handle_client, "0.0.0.0", self.port)
        except OSError:
            # If the preferred port is occupied, let the OS allocate a free TCP port.
            self.server = await asyncio.start_server(self._handle_client, "0.0.0.0", 0)
        sockets = self.server.sockets or []
        if sockets:
            self.port = sockets[0].getsockname()[1]
        transport, _ = await self.loop.create_datagram_endpoint(
            lambda: _RoomDiscoveryProtocol(self, self.port),
            local_addr=("0.0.0.0", self.discovery_port),
            allow_broadcast=True,
        )
        self.transport = transport

    async def _handle_client(self, reader, writer):
        client_id = uuid.uuid4().hex[:12]
        self.clients[client_id] = writer
        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                try:
                    msg = json.loads(line.decode("utf-8"))
                    await self._process(client_id, msg)
                except Exception as exc:
                    await self._send(client_id, {"action": "error", "message": str(exc)})
        finally:
            for room_id, room in list(self.rooms.items()):
                removed = [pid for pid, p in room["players"].items() if p.get("connection_id") == client_id]
                for pid in removed:
                    room["players"].pop(pid, None)
                    room["state"].pop(pid, None)
                if not room["players"]:
                    self.rooms.pop(room_id, None)
                elif removed:
                    await self._broadcast(room_id, {"action": "player_left", "players": room["players"]})
            self.clients.pop(client_id, None)
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:
                pass

    async def _send(self, client_id, msg):
        writer = self.clients.get(client_id)
        if writer:
            try:
                writer.write((json.dumps(msg) + "\n").encode("utf-8"))
                await writer.drain()
            except (ConnectionError, OSError):
                pass

    async def _broadcast(self, room_id, msg):
        room = self.rooms.get(room_id)
        if not room:
            return
        ids = {p["connection_id"] for p in room["players"].values()}
        for cid in ids:
            await self._send(cid, msg)

    async def _process(self, cid, msg):
        action = msg.get("action")
        room_id = str(msg.get("room_id", ""))
        if action == "create_room":
            if room_id in self.rooms:
                await self._send(cid, {"action": "error", "message": f'Комната "{room_id}" уже существует'})
                return
            self.rooms[room_id] = {"host": cid, "players": {}, "state": {}}
            await self._register_and_reply(cid, room_id, msg.get("player_info", {}), "room_created", True)
        elif action == "join_room":
            room = self.rooms.get(room_id)
            if not room:
                await self._send(cid, {"action": "error", "message": "Комната не найдена"})
                return
            if len(room["players"]) + len(msg.get("player_info", {})) > 17:
                await self._send(cid, {"action": "error", "message": "Комната переполнена (макс. 17 игроков)."})
                return
            await self._register_and_reply(cid, room_id, msg.get("player_info", {}), "room_joined", False)
            await self._broadcast(room_id, {"action": "player_joined", "players": room["players"]})
        elif action == "update_state":
            room = self.rooms.get(room_id)
            if not room:
                return
            changed = False
            for local_id, state in msg.get("state", {}).items():
                gid = f"{cid}:{local_id}"
                if gid in room["players"] and room["state"].get(gid) != state:
                    room["state"][gid] = state
                    changed = True
            if changed:
                for target in {p["connection_id"] for p in room["players"].values()}:
                    prefix = f"{target}:"
                    remote = {k: v for k, v in room["state"].items() if not k.startswith(prefix)}
                    await self._send(target, {"action": "state_update", "state": remote})

    async def _register_and_reply(self, cid, room_id, player_info, action, is_host):
        room = self.rooms[room_id]
        your_ids = {}
        for local_id, info in player_info.items():
            gid = f"{cid}:{local_id}"
            room["players"][gid] = {
                "client_id": info.get("client_id", cid), "connection_id": cid,
                "local_id": local_id,
                "nickname": info.get("nickname", f"Player {local_id}"),
                "color": info.get("color", "#FFFFFF"),
                "is_spectator": info.get("is_spectator", False)
            }
            your_ids[str(local_id)] = gid
        await self._send(cid, {
            "action": action, "room_id": room_id, "is_host": is_host,
            "is_spectator": False, "your_player_ids": your_ids, "players": room["players"]
        })

    async def _cleanup(self):
        if self.transport:
            self.transport.close()
            self.transport = None
        if self.server:
            self.server.close()
            self.server = None
        for writer in list(self.clients.values()):
            try:
                writer.close()
            except Exception:
                pass

    def stop(self):
        if self.loop and self.loop.is_running():
            try:
                asyncio.run_coroutine_threadsafe(self._cleanup(), self.loop).result(timeout=2)
            except Exception:
                pass
            self.loop.call_soon_threadsafe(self.loop.stop)
        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=2)


# ================= NETWORK CLIENT =================
class NetworkClient:
    def __init__(self, host: str, port: int, room_name: str, is_host: bool,
                 player_info: Dict[str, Any], client_id: Optional[str] = None,
                 auto_discover: bool = False):
        self.host = host
        self.port = port
        self.room_name = room_name
        self.is_host = is_host
        self.auto_discover = bool(auto_discover)
        self.player_info = player_info
        self.client_id = client_id or uuid.uuid4().hex[:8]
        self.room_id: Optional[str] = None
        self.is_spectator: bool = False
        self.remote_players: Dict[str, Any] = {}
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._running = False
        self._writer: Optional[asyncio.StreamWriter] = None
        self._reader: Optional[asyncio.StreamReader] = None
        self.connection_status = "connecting"
        self.connection_error = ""

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._run_asyncio, daemon=True)
        self._thread.start()

    def _run_asyncio(self) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._connect_and_listen())

    async def _connect_and_listen(self) -> None:
        try:
            if self.auto_discover and not self.is_host:
                discovered = await self._discover_room()
                if discovered:
                    self.host, self.port = discovered
            self._reader, self._writer = await asyncio.open_connection(self.host, self.port)
            self.connection_status = "connected"
            if self.is_host:
                msg = {
                    "action": "create_room",
                    "room_id": self.room_name,
                    "game_mode": "coop",
                    "player_info": self.player_info,
                }
            else:
                msg = {
                    "action": "join_room",
                    "room_id": self.room_name,
                    "player_info": self.player_info,
                }
            self._writer.write((json.dumps(msg) + "\n").encode("utf-8"))
            await self._writer.drain()
            if not self.room_id:
                self.room_id = self.room_name
            while self._running and self._reader and not self._reader.at_eof():
                line = await self._reader.readline()
                if not line:
                    break
                msg = json.loads(line.decode("utf-8").strip())
                self._process_message(msg)
        except Exception as e:
            self.connection_status = "failed"
            self.connection_error = str(e)
            Log.error(f"Network error: {e}")
        finally:
            self._running = False
            if self._writer:
                self._writer.close()

    async def _discover_room(self):
        """Find the requested LAN room by UDP broadcast, avoiding manual IP entry."""
        loop = asyncio.get_running_loop()
        found = loop.create_future()
        class Listener(asyncio.DatagramProtocol):
            def connection_made(inner, transport):
                inner.transport = transport
                request = json.dumps({"app": "TETRISMP", "action": "discover",
                                      "room_id": self.room_name}).encode("utf-8")
                for target in ("255.255.255.255", "127.0.0.1"):
                    try:
                        transport.sendto(request, (target, 8889))
                    except OSError:
                        pass
            def datagram_received(inner, data, addr):
                try:
                    response = json.loads(data.decode("utf-8"))
                    if response.get("app") == "TETRISMP" and response.get("room_id") == self.room_name:
                        if not found.done():
                            found.set_result((addr[0], int(response.get("port", self.port))))
                except Exception:
                    pass
        transport = None
        try:
            transport, _ = await loop.create_datagram_endpoint(
                Listener, local_addr=("0.0.0.0", 0), allow_broadcast=True)
            return await asyncio.wait_for(found, timeout=1.5)
        except (asyncio.TimeoutError, OSError):
            return None
        finally:
            if transport:
                transport.close()

    def _process_message(self, msg: Dict[str, Any]) -> None:
        action = msg.get("action")
        if action in ("room_created", "room_joined"):
            self.room_id = msg.get("room_id", self.room_name)
            self.is_spectator = msg.get("is_spectator", False)
            for pid, pinfo in msg.get("players", {}).items():
                if self._is_own_entry(pid, pinfo):
                    continue
                if pid not in self.remote_players:
                    self.remote_players[pid] = pinfo
        elif action == "state_update":
            incoming = msg.get("state", {})
            incoming = {pid: info for pid, info in incoming.items() if not self._is_own_entry(pid, info)}
            self.remote_players.update(incoming)
            for pid in list(self.remote_players.keys()):
                if self._is_own_entry(pid, self.remote_players[pid]):
                    self.remote_players.pop(pid, None)
        elif action in ("player_joined", "player_left"):
            players = msg.get("players", {})
            if action == "player_joined":
                for pid, pinfo in players.items():
                    if self._is_own_entry(pid, pinfo):
                        continue
                    if pid not in self.remote_players:
                        self.remote_players[pid] = pinfo
            else:
                players = {pid: info for pid, info in players.items() if not self._is_own_entry(pid, info)}
                self.remote_players = {k: v for k, v in self.remote_players.items() if k in players}
        elif action == "error":
            self.connection_status = "failed"
            self.connection_error = msg.get("message", "Unknown error")
            Log.error(f"Server error: {self.connection_error}")

    def _is_own_entry(self, pid: str, pinfo: Dict[str, Any]) -> bool:
        if isinstance(pid, str) and pid.startswith(f"{self.client_id}:"):
            return True
        if isinstance(pinfo, dict) and pinfo.get("client_id") == self.client_id:
            return True
        return False

    def send_state(self, state: Dict[str, Any]) -> None:
        if self._loop and self._running and self.room_id and not self.is_spectator:
            msg = {"action": "update_state", "room_id": self.room_id, "state": state}
            asyncio.run_coroutine_threadsafe(self._send_msg(msg), self._loop)

    async def _send_msg(self, msg: Dict[str, Any]) -> None:
        if self._writer:
            try:
                self._writer.write((json.dumps(msg) + "\n").encode("utf-8"))
                await self._writer.drain()
            except Exception:
                pass

    def stop(self) -> None:
        if self._thread is None:
            return
        self._running = False
        if self._loop and self._writer:
            try:
                asyncio.run_coroutine_threadsafe(self._shutdown_writer(), self._loop)
            except RuntimeError:
                pass
        if self._thread.is_alive():
            self._thread.join(timeout=2.0)
        if self._thread.is_alive() and self._loop and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(timeout=1.0)
        if self._thread.is_alive():
            Log.warning("Network thread did not stop in 3s")
        self._thread = None
        self._writer = None

    async def _shutdown_writer(self):
        try:
            if self._writer:
                self._writer.close()
                await self._writer.wait_closed()
        except Exception:
            pass