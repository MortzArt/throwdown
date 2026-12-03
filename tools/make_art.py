#!/usr/bin/env python3
"""
Generates every animation and picture of the Throwdown app (rock paper scissors against the bar), and the numbers
its code is written from. Nothing is read from disk and nothing is random: each pixel is computed here, so two runs
give identical files.

    src/animations/throwdown.anim  every scene of the front display, 72x16 at 25 fps
    src/images/back_legend.png     the three hands and the control that throws each, 136x36, gray + alpha
    src/images/back_you_<h>.png, back_bar_<h>.png
                                   a hand of each player for the back display, 40x28, gray + alpha (h = r, p, s)
    src/images/icon_source.png     16x16 RGBA, the picture the app icons are made from
    tools/game.json                the sections with their frames, the cue times, the layout numbers, the colors,
                                   the sounds and the settings: the same data DESIGN.md prints, for the code
    tools/sheets/*.png             every section enlarged and mock-ups of every screen (not committed)

Run it with the workspace's Python (3.14 + Pillow), from the app folder:

    ../../.tools/venv/bin/python tools/make_art.py            everything
    ../../.tools/venv/bin/python tools/make_art.py --spec     the same, and the tables of DESIGN.md on stdout

The .anim file is packed with the firmware's own encoder (scripts/seq2anim.py). FIRMWARE points at a copy of
busybar-firmware; without it the copy in <workspace>/.tools is used.

Two gloved hands face each other across the display. Yours comes in from the left and is sun yellow with a pink
cuff; the bar's comes in from the right, the same three shapes mirrored, ice blue with a violet cuff. They are
mitts, not skin: nobody's hand and so everybody's. A hand that has to cross the display grows a noodle arm.
The middle of the display belongs to the words of the count and of the result, in the animation's own letters,
and its two bottom rows (x 20..51) to the score pips the code draws: no frame of any section lights a px there.
The sections of throwdown.anim:
  title      loop      the legend: your hand shows rock, paper and scissors in turn, each with the control that
                       throws it (START, WHEEL, OK); the bar's fist waits
  idle       loop      between rounds: two fists, breathing in turn. The middle is free for the score
  count      one-shot  ROCK, PAPER, SCISSORS: three pumps of both fists, a word on each beat, then the fists go up
                       and stay. The bar's cuff turns white on frame 2 and stays white: its hand is sealed
  count_fast one-shot  the same count with shorter beats
  wait       loop      the fists stay up and tremble in turn, SHOOT! blinks: nothing was thrown yet
  throw_<you><bar>     one-shot, nine of them (r, p, s for each player): the fists come down and both hands are
                       open on the same frame, under SHOOT!; a beat to read them, then the winner's move across
                       the display (rock smashes scissors, paper wraps rock, scissors snip paper; equal hands
                       bump), the word WIN!, LOSE or DRAW, the winner's hop, and both hands close to fists again
  slow       one-shot  nothing was thrown in time: the fists sink, TOO SLOW
  champ      one-shot  you took the match: the bar's fist leaves, yours pumps under YOU WIN!
  beaten     one-shot  the bar took the match: your fist leaves, its fist pumps under BAR WINS
title, idle, count, count_fast, champ and beaten start on the frame REST (two fists at home); the throws and slow
end on it. count and count_fast end on the frame RAISED (both fists up, the bar's cuff white), and wait, every
throw and slow start on it. So whatever the code plays next starts without a jump.
Both hands of a throw are open on the same frame, its second, and until the winner moves, your end of the display
depends on your hand only and the bar's end on the bar's only: there is nothing to read early.
The animation only uses fully opaque or fully transparent pixels and a small fixed set of colors: frames are stored
as differences, and a color seen before costs one byte.
"""

import hashlib
import json
import os
import struct
import sys
import tempfile
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
APP = HERE.parent
FIRMWARE = Path(os.environ.get("FIRMWARE", HERE.parents[2] / ".tools/busybar-firmware"))
SHEETS = HERE / "sheets"

W, H = 72, 16
FPS = 25
FRAME_MS = 1000 // FPS
CLEAR = (0, 0, 0, 0)


def rgb(hex_color):
    """An opaque color from '#RRGGBB'."""
    red, green, blue = bytes.fromhex(hex_color.lstrip("#"))
    return (red, green, blue, 255)


def hex_of(color):
    return "#%02X%02X%02X" % color[:3]


class Bitmap:
    """A small picture kept as the pixels that are lit: {(x, y): color}. Everything else is transparent."""

    def __init__(self, width=W, height=H):
        self.width, self.height = width, height
        self.lit = {}

    def plot(self, x, y, color):
        """Lights one pixel; outside the picture nothing happens."""
        if 0 <= x < self.width and 0 <= y < self.height:
            self.lit[(x, y)] = color

    def box(self, x, y, width, height, color):
        for dy in range(height):
            for dx in range(width):
                self.plot(x + dx, y + dy, color)

    def stamp(self, other, dx=0, dy=0):
        for (x, y), color in other.lit.items():
            self.plot(x + dx, y + dy, color)

    def picture(self):
        """The bitmap as an RGBA image."""
        im = Image.new("RGBA", (self.width, self.height), CLEAR)
        for at, color in self.lit.items():
            im.putpixel(at, color)
        return im

    def colors(self):
        return set(self.lit.values())

    def __eq__(self, other):
        return (self.width, self.height, self.lit) == (other.width, other.height, other.lit)


# ------------------------------------------------------------------------------------------------- the rules

HANDS = ("r", "p", "s")
HAND_NAME = {"r": "rock", "p": "paper", "s": "scissors"}
BEATS = {"r": "s", "p": "r", "s": "p"}  # each hand and the one it beats
MOVE = {"r": "smash", "p": "wrap", "s": "snip"}  # what the winning hand does to the other
# The control that throws each hand: thump the big button, stroke the wheel with a flat finger, click it.
GESTURE = {"r": ("start", "press", "START"), "p": ("wheel", "step, either way", "WHEEL"), "s": ("ok", "press", "OK")}


def outcome(you, bar):
    """The round as you see it: win, lose or draw."""
    return "draw" if you == bar else "win" if BEATS[you] == bar else "lose"


# ------------------------------------------------------------------------------------------------ the colors

# Every color of a live hand has one channel near full: on the LEDs a dark color is as good as off.
WHITE = rgb("#FFFFFF")  # the count, SHOOT!, DRAW, the bar's sealed cuff, the heart of a spark
GOLD = rgb("#FFE27A")  # sparks, twinkles, YOU WIN!
PINK = rgb("#FF4FA0")  # SHOOT!, your cuff
GREEN = rgb("#4DFF88")  # WIN!
RED = rgb("#FF4040")  # LOSE, TOO SLOW
# A player's colors: o the mitt, d its shade (and the arm), l its shine, c and b the two columns of the cuff;
# O, D and C are the mitt, the shade and the cuff of a hand that just lost the round.
YOU = {"o": rgb("#FFC421"), "d": rgb("#FF8A1E"), "l": rgb("#FFF0A8"), "c": PINK, "b": PINK, "O": rgb("#C8780F"), "D": rgb("#8A4A08"), "C": rgb("#A8306A")}
BAR = {"o": rgb("#35D0FF"), "d": rgb("#2A7BFF"), "l": rgb("#C4F2FF"), "c": rgb("#9B6BFF"), "b": rgb("#9B6BFF"), "O": rgb("#1E78C8"), "D": rgb("#143C8A"), "C": rgb("#5A3CA8")}
PLAYER = {"you": YOU, "bar": BAR}
PALETTE = {WHITE, GOLD, PINK, GREEN, RED} | set(YOU.values()) | set(BAR.values())

# What the code draws on the front display (DESIGN.md lists them); the mock-ups use the same.
UI = {
    "you": YOU["o"],
    "bar": BAR["o"],
    "you_slot": rgb("#6B5210"),  # a pip not won yet
    "bar_slot": rgb("#14506B"),
    "dash": rgb("#8A8A9A"),
}
LED = {"win": "#00FF60FF", "lose": "#FF2020FF", "draw": "#FFB000FF", "match_won": "#FFD23FFF", "match_lost": "#FF2020FF"}

# ------------------------------------------------------------------------------------------------- the hands

# Your hands, at home: 20 columns from the left edge of the display, 16 rows. `a` is the arm, c and b the cuff,
# l o d the mitt. The bar's are these mirrored (x -> 71 - x) in its colors. The cuff has rows 4..10 and the
# arm rows 6..8 in every shape, so a fist opens without the wrist moving.
SPRITES = {
    # Rock, and the fist of the count: four knuckles with a groove between them, the thumb across the front.
    "r": """
....................
....................
.....llllllll.......
....loooooooooo.....
.cbloooooooo........
.cboooooooooooo.....
acboooooooooooo.....
acbooooooooo........
acboooodddddooo.....
.cbooooodddddoo.....
.cbooooooooo........
....ooooooooooo.....
.....ddddddddd......
....................
....................
....................
""",
    # Paper: a flat hand, four fingers apart and the thumb up.
    "p": """
....................
......ll............
.....loo............
....looo.lllllllll..
.cblooooooooooooooo.
.cboooooo...........
acbooooooooooooooooo
acbooooooooooooooooo
acboooooo...........
.cboooooooooooooooo.
.cboooooooooooooooo.
....ooooo...........
....oooooooooooooo..
.....ddddddddddddd..
....................
....................
""",
    # Scissors: two fingers open in a V like blades, the other two curled under the thumb.
    "s": """
....................
..................ll
................lloo
....llll.....llloo..
.cblooooo..llooo....
.cboooooolloo.......
acbooooooooo........
acboooddooo.........
acbooooooooooo......
.cboooooo..ooooo....
.cb.ooooo....ooooo..
.....ddd........oooo
..................dd
....................
....................
....................
""",
    # Scissors shut: the snip.
    "s_shut": """
....................
....................
....................
....llll............
.cblooooo...........
.cboooooolllllllllll
acbooooooooooooooooo
acboooddoooooooooooo
acboooooodddddddddd.
.cboooooo...........
.cb.ooooo...........
.....ddd............
....................
....................
....................
....................
""",
    # Scissors after a rock: both blades broken, their ends knocked off.
    "s_bent": """
....................
....................
..............l.....
....llll....l.oo....
.cblooooo..loo..o...
.cboooooolloo.......
acbooooooooo........
acboooddooo.........
acboooooooooo.......
.cboooooo..ooo..o...
.cb.ooooo...o.oo....
.....ddd......d.....
....................
....................
....................
....................
""",
}
SPRITES = {name: [row for row in text.strip("\n").split("\n")] for name, text in SPRITES.items()}
HAND_W = 20  # a hand at home has x 0..19 (the bar's 52..71)
FIST_W = 15  # a fist x 0..14 (the bar's 57..71)
ARM_ROWS = (6, 7, 8)


def cells(shape):
    """The px of a shape of your hand at home: {(x, y): letter}."""
    if shape == "p_cut":
        # Paper after scissors: the upper half slides away from the lower one along the cut.
        out = {}
        for (x, y), ch in cells("p").items():
            if x <= 2:
                out[(x, y)] = ch
            elif y <= 7:
                out[(x + 1, y - 1)] = ch
            elif (x, y) != (3, 8):
                out[(x - 1 if x > 9 else x, y)] = ch
        return out
    rows = SPRITES[shape]
    assert len(rows) == H and all(len(row) == HAND_W for row in rows), shape
    return {(x, y): ch for y, row in enumerate(rows) for x, ch in enumerate(row) if ch != "."}


LOST = {"o": "O", "l": "O", "d": "D", "c": "C", "b": "C", "a": "D"}


def put_hand(canvas, who, shape, dx=0, dy=0, sealed=False, lost=False):
    """A hand on the display. dx is toward the middle for both players, dy is down. A hand away from its edge
    (dx > 0) keeps its arm: three rows from the edge to the cuff. `sealed` turns the cuff white."""
    tones = PLAYER[who]

    def plot(x, y, letter):
        if lost:
            letter = LOST[letter]
        color = WHITE if letter in "cb" and sealed else tones["d" if letter == "a" else letter]
        canvas.plot(x if who == "you" else W - 1 - x, y, color)

    for x in range(max(dx, 0)):
        for y in ARM_ROWS:
            plot(x, y + dy, "a")
    for (x, y), letter in cells(shape).items():
        if x + dx >= 0:
            plot(x + dx, y + dy, letter)


def front_of(shape):
    """The last column a shape reaches at home."""
    return max(x for x, _ in cells(shape))


# ------------------------------------------------------------------------------------------------ the letters

# The animation's own capitals, seven rows tall: four columns, but for I, T, W, Y and the marks.
FONT = {
    "A": (".##.", "#..#", "#..#", "####", "#..#", "#..#", "#..#"),
    "B": ("###.", "#..#", "#..#", "###.", "#..#", "#..#", "###."),
    "C": (".##.", "#..#", "#...", "#...", "#...", "#..#", ".##."),
    "D": ("###.", "#..#", "#..#", "#..#", "#..#", "#..#", "###."),
    "E": ("####", "#...", "#...", "###.", "#...", "#...", "####"),
    "H": ("#..#", "#..#", "#..#", "####", "#..#", "#..#", "#..#"),
    "I": ("###", ".#.", ".#.", ".#.", ".#.", ".#.", "###"),
    "K": ("#..#", "#..#", "#.#.", "##..", "#.#.", "#..#", "#..#"),
    "L": ("#...", "#...", "#...", "#...", "#...", "#...", "####"),
    "N": ("#..#", "##.#", "##.#", "#.##", "#.##", "#..#", "#..#"),
    "O": (".##.", "#..#", "#..#", "#..#", "#..#", "#..#", ".##."),
    "P": ("###.", "#..#", "#..#", "###.", "#...", "#...", "#..."),
    "R": ("###.", "#..#", "#..#", "###.", "#.#.", "#..#", "#..#"),
    "S": (".###", "#...", "#...", ".##.", "...#", "...#", "###."),
    "T": ("#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."),
    "U": ("#..#", "#..#", "#..#", "#..#", "#..#", "#..#", ".##."),
    "W": ("#...#", "#...#", "#...#", "#.#.#", "#.#.#", "#.#.#", ".#.#."),
    "Y": ("#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."),
    "!": ("#", "#", "#", "#", "#", ".", "#"),
    "=": ("...", "...", "###", "...", "###", "...", "..."),
    " ": ("..",) * 7,
}
# The fat letters that would close up if their px were only doubled.
FAT = {
    "N": ("##..##", "###.##", "###.##", "##.###", "##.###", "##..##", "##..##"),
    "W": ("##...##", "##...##", "##...##", "##.#.##", "##.#.##", "#######", ".##.##."),
    "Y": ("##..##", "##..##", "##..##", ".####.", "..##..", "..##..", "..##.."),
}
WORD_Y = 3  # every word of the animation has rows 3..9


def fat_glyph(letter):
    """A letter with strokes two px wide."""
    if letter in FAT:
        return FAT[letter]
    return tuple("".join("#" if "#" in (row + ".")[max(x - 1, 0) : x + 1] else "." for x in range(len(row) + 1)) for row in FONT[letter])


def word_cells(text, fat=False):
    """The lit cells of a word, from x 0, and its width."""
    out, x = [], 0
    for i, letter in enumerate(text):
        glyph = fat_glyph(letter) if fat else FONT[letter]
        out += [(x + dx, dy) for dy, row in enumerate(glyph) for dx, mark in enumerate(row) if mark == "#"]
        x += len(glyph[0]) + (1 if i < len(text) - 1 else 0)
    return out, x


def put_word(canvas, text, color, fat=False, left=None, span=(0, W), dy=0):
    """A word on rows 3..9: from column `left`, or centered in the columns span[0]..span[1]-1. Returns its columns."""
    lit, width = word_cells(text, fat)
    if left is None:
        left = span[0] + (span[1] - span[0] - width) // 2
    for x, y in lit:
        canvas.plot(left + x, WORD_Y + dy + y, color)
    return left, left + width - 1


# The display: a hand's zone at each end, the words between them.
MID = (20, 52)  # x 20..51 between two open hands: the result words, and under them the pips
WIDE = (16, 56)  # x 16..55 between two fists: the words of the count, and the score between rounds
PIP_ROWS = (14, 15)  # x 20..51 of these rows are the code's: the pips


def in_pips(x, y):
    return MID[0] <= x < MID[1] and y in PIP_ROWS


def spark(canvas, cx, cy, size):
    """A burst where two hands meet: 3 the biggest, 0 nothing."""
    if size <= 0:
        return
    for d in range(-size - 1, size + 2):
        canvas.plot(cx + d, cy, GOLD if abs(d) > 1 else WHITE)
        canvas.plot(cx, cy + d, GOLD if abs(d) > 1 else WHITE)
    if size >= 2:
        for d in range(1, size):
            for sx in (-1, 1):
                for sy in (-1, 1):
                    canvas.plot(cx + sx * d, cy + sy * d, WHITE if d == 1 else GOLD)


def twinkle(canvas, x, y, size, color=GOLD):
    """A star that grows and goes: size 0 nothing, 1 a px, 2 a plus."""
    if size <= 0:
        return
    canvas.plot(x, y, WHITE if size == 2 else color)
    if size == 2:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            canvas.plot(x + dx, y + dy, color)


# ------------------------------------------------------------------------------------------------ the sections


def rest():
    """Two fists at home."""
    canvas = Bitmap()
    put_hand(canvas, "you", "r")
    put_hand(canvas, "bar", "r")
    return canvas


RAISED_AT = (-1, -2)  # where a fist is before the throw: back a px and up two


def raised(shoot=None, you_dx=0, bar_dx=0, word=None):
    """Fists up, the bar's cuff white. `shoot` is the color of SHOOT! between them, if it is on; `word` a word of
    the count that is still up."""
    canvas = Bitmap()
    put_hand(canvas, "you", "r", RAISED_AT[0] + you_dx, RAISED_AT[1])
    put_hand(canvas, "bar", "r", RAISED_AT[0] + bar_dx, RAISED_AT[1], sealed=True)
    if shoot:
        put_word(canvas, "SHOOT!", shoot, fat=True, span=WIDE)
    if word:
        put_word(canvas, word, WHITE, span=WIDE)
    return canvas


# Motion is drawn in poses that are held: a frame that changes nothing costs five bytes, one that moves two hands
# two or three hundred.

IDLE_FRAMES = 60


def idle_frame(k):
    """Between rounds: your fist breathes, then the bar's."""
    k %= IDLE_FRAMES
    canvas = Bitmap()
    put_hand(canvas, "you", "r", dy=-1 if 15 <= k < 30 else 0)
    put_hand(canvas, "bar", "r", dy=-1 if 45 <= k < 60 else 0)
    return canvas


TITLE_STEP = 50  # frames a hand of the legend stays
TITLE_FRAMES = 3 * TITLE_STEP
LEGEND_X = 22  # where "= START" starts, right of an open hand


def title_frame(k):
    """The legend: rock = START, paper = WHEEL, scissors = OK."""
    k %= TITLE_FRAMES
    hand, j = HANDS[k // TITLE_STEP], k % TITLE_STEP
    canvas = Bitmap()
    put_hand(canvas, "bar", "r", dy=-1 if 100 <= k < 115 else 0)
    put_hand(canvas, "you", hand, dy=-1 if j < 2 and k >= 2 else 0)
    if 2 <= j < TITLE_STEP - 3:
        put_word(canvas, "=", GOLD, left=LEGEND_X)
        put_word(canvas, GESTURE[hand][2], WHITE, left=LEGEND_X + 5)
    return canvas


COUNT_WORDS = ("ROCK", "PAPER", "SCISSORS")
# A pump of the fists, a beat long: where the fist is (px down from home) on each frame from the beat on. It hits
# on the beat and stays, snaps up, hangs, and comes down in one frame.
PUMP = {12: (3, 3, 3, 0, 0, -2, -2, -2, -2, -2, -2, 1), 8: (3, 3, -2, -2, -2, -2, -2, 1)}
COUNT_LEAD = {12: (0, 0, -2, -2, -2, -2, -2, 1), 8: (0, 0, -2, -2, -2, 1)}  # from rest up, a hang, and down
WORD_FRAMES = {12: 9, 8: 6}  # a word of the count stays this long from its beat
SEAL_FRAME = 2  # from this frame of a count the bar's cuff is white


def count_numbers(beat):
    """A count with beats of `beat` frames: the frames of its three beats, the frame the SHOOT beat would be, and
    its length. The section ends one frame before the SHOOT beat, on RAISED."""
    first = len(COUNT_LEAD[beat])
    shoot = first + 3 * beat
    return [first + beat * i for i in range(3)], shoot, shoot


def count_frame(beat, k):
    """ROCK, PAPER, SCISSORS: three pumps, then up."""
    hits, shoot, frames = count_numbers(beat)
    since = k - hits[0]  # frames since the first beat
    if k < hits[0]:
        dy, word = COUNT_LEAD[beat][k], None
    else:
        beat_no, phase = divmod(since, beat)
        dy = PUMP[beat][phase]
        word = COUNT_WORDS[beat_no] if phase < WORD_FRAMES[beat] else None
        if beat_no == 2 and phase >= PUMP[beat].index(RAISED_AT[1]):
            return raised(word=word)  # after the third beat the fists go up and stay there; SCISSORS has its time
    canvas = Bitmap()
    dx = RAISED_AT[0] if dy == RAISED_AT[1] else 0
    put_hand(canvas, "you", "r", dx, dy)
    put_hand(canvas, "bar", "r", dx, dy, sealed=k >= SEAL_FRAME)
    if k in (SEAL_FRAME, SEAL_FRAME + 1):
        # The seal: two glints beside the bar's cuff as it turns white.
        for y in (2, 12):
            canvas.plot(W - 3, y + dy, WHITE)
    if word:
        put_word(canvas, word, WHITE, span=WIDE)
    if k >= hits[0] and since % beat < 2:
        # The hit: dust at the knuckles of both fists.
        for x in (15, 17 - since % beat):
            canvas.plot(x, 15, GOLD)
            canvas.plot(W - 1 - x, 15, GOLD)
    return canvas


WAIT_FRAMES = 16


def wait_frame(k):
    """Nothing thrown yet: the fists tremble in turn, SHOOT! blinks."""
    k %= WAIT_FRAMES
    if k == 0:
        return raised()
    return raised(PINK if k < 8 else WHITE, you_dx=1 if k in (2, 3, 10, 11) else 0, bar_dx=1 if k in (6, 7, 12, 13) else 0)


# A throw, in frames. It starts on RAISED: a first frame is stored whole, and that costs four bytes a px wherever
# the picture is busy, so the first frame is the plain one and the hit is the second.
THROW_HIT = 1  # the fists are down and both hands are open, under SHOOT!
THROW_SHOUT = 7  # SHOOT! goes
THROW_MOVE = 20  # the winner starts its move
THROW_WORD = 40  # WIN!, LOSE or DRAW comes on: the round is decided on the display
THROW_CLOSE = 68  # the word goes, the hands are fists again
THROW_FRAMES = 72
MOVE_CONTACT = {"smash": 3, "wrap": 3, "snip": 5, "bump": 2}  # frames after THROW_MOVE that the hands meet
CENTER_Y = 7

# The winner's way across, in px toward the other hand, a frame each from THROW_MOVE: back a little, out in two
# strides, the deed, and home in two.
SMASH_WAY = (-1, -1, 19, 38, 38, 38, 19, 19, 0)
WRAP_WAY = (-1, -1, 25, 51, 51, 51, 51, 51, 51, 51, 25, 25, 0)
WRAP_LIFT = (-1, -1, 0, 0, 0, 0, -1, -1, 0, 0, 0, 0, 0)  # the rock under the paper kicks
SNIP_WAY = (-1, -1, 18, 37, 37, 37, 37, 37, 37, 37, 37, 37, 18, 18, 0)
SNIP_SHUT = (5, 6, 8, 9)  # the frames the blades are shut: two snips


def step(way, a):
    return way[a] if a < len(way) else 0


def throw_frame(you, bar, k):
    """A round: the fists come down and both hands are open on the same frame, the winner moves, the word, and
    back to fists."""
    result = outcome(you, bar)
    hand = {"you": you, "bar": bar}
    if k == 0:
        return raised()
    if k >= THROW_CLOSE:
        return rest()
    canvas = Bitmap()

    winner = None if result == "draw" else "you" if result == "win" else "bar"
    loser = None if result == "draw" else "bar" if result == "win" else "you"
    a = k - THROW_MOVE  # frames into the move
    pose = {who: {"shape": hand[who], "dx": 0, "dy": 0, "lost": False} for who in ("you", "bar")}
    burst = None  # (x from the winner's side, y, size)

    if result == "draw" and a >= 0:
        # Equal hands bump in the middle and spring back.
        reach = W // 2 - 1 - front_of(hand["you"])
        way = (-1, -1, reach, reach, reach // 3, reach // 3, 0)
        for who in ("you", "bar"):
            pose[who]["dx"] = step(way, a)
        if a in (2, 3):
            burst = (W // 2, CENTER_Y, 3 if a == 2 else 1)
    elif a >= 0:
        move = MOVE[hand[winner]]
        won, lost = pose[winner], pose[loser]
        meet = MOVE_CONTACT[move]
        if move == "smash":
            won["dx"] = step(SMASH_WAY, a)
            won["dy"] = -1 if a < 2 else 0
            if a >= meet:
                lost["shape"], lost["lost"] = "s_bent", True
                lost["dx"] = -2 if a < meet + 3 else 0
                lost["dy"] = 0 if a < meet + 3 else 1
            if a in (meet, meet + 1):
                burst = (W - HAND_W, CENTER_Y - 1, 3 if a == meet else 1)
        elif move == "wrap":
            won["dx"], won["dy"] = step(WRAP_WAY, a), step(WRAP_LIFT, a)
            if a >= meet + 3:
                lost["lost"] = True
            if a >= 10:
                lost["dy"] = 1
        else:
            won["dx"] = step(SNIP_WAY, a)
            won["dy"] = -1 if a < 2 else 0
            if a in SNIP_SHUT:
                won["shape"] = "s_shut"
            if a >= SNIP_SHUT[2]:
                lost["shape"], lost["lost"] = "p_cut", True
            if a >= 12:
                lost["dy"] = 1
            if a in (SNIP_SHUT[0], SNIP_SHUT[2]):
                burst = (W - HAND_W - 4, 2, 1)
    if winner and THROW_WORD + 2 <= k < THROW_WORD + 6:
        pose[winner]["dy"] = -2  # a hop

    # The loser first: the winner's hand is on top where they meet.
    for who in (loser, winner) if winner else ("you", "bar"):
        p = pose[who]
        put_hand(canvas, who, p["shape"], p["dx"], p["dy"], lost=p["lost"])
    if burst:
        x, y, size = burst
        spark(canvas, x if winner != "bar" else W - 1 - x, y, size)
    if THROW_HIT <= k < THROW_SHOUT:
        put_word(canvas, "SHOOT!", WHITE, span=MID)
    if k >= THROW_WORD:
        text, color = {"win": ("WIN!", GREEN), "lose": ("LOSE", RED), "draw": ("DRAW", WHITE)}[result]
        put_word(canvas, text, color, fat=True, span=MID)
        if winner and k < THROW_WORD + 24:
            # Twinkles beside the winner's hand.
            for i, (x, y) in enumerate(((22, 1), (12, 14))):  # clear of the word and well away from the pips
                size = (1, 2, 1, 0)[((k - THROW_WORD) // 3 + 2 * i) % 4]
                twinkle(canvas, x if winner == "you" else W - 1 - x, y, size)
    return canvas


SLOW_FRAMES = 36
SLOW_WORD = 3  # the frame TOO SLOW comes on


def slow_frame(k):
    """Nothing was thrown: the fists sink, TOO SLOW."""
    if k == 0:
        return raised()
    if k >= SLOW_FRAMES - 4:
        return rest()
    canvas = Bitmap()
    dy = 0 if k < SLOW_WORD else 2
    put_hand(canvas, "you", "r", dy=dy)
    put_hand(canvas, "bar", "r", dy=dy)
    if k >= SLOW_WORD:
        put_word(canvas, "TOO SLOW", RED, span=WIDE)
    return canvas


MATCH_FRAMES = 60
MATCH_BANNER = 8  # the frame the banner comes on
LEAVE = (0, 0, 0, -5, -5, -11, -11)  # the loser's fist goes out at its own edge
BANNER = {"you": ("YOU WIN!", GOLD, 22), "bar": ("BAR WINS", BAR["o"], 5)}  # the words, their color, their first column


def banner_stars(champion):
    """Where the banner twinkles: over its two ends and over the space between its words, on rows 0..2."""
    text, _, left = BANNER[champion]
    first, whole = word_cells(text.split()[0], fat=True)[1], word_cells(text, fat=True)[1]
    return ((left - 3, 1), (left + whole + 2, 1), (left + first + 2, 1))


def match_frame(champion, k):
    """A match is over: the loser's fist leaves, the champion's pumps beside the banner. The last frame stays."""
    loser = "bar" if champion == "you" else "you"
    canvas = Bitmap()
    if k < len(LEAVE):
        put_hand(canvas, loser, "r", LEAVE[k], 1 if k else 0, lost=k > 0)
    put_hand(canvas, champion, "r", dy=-2 if k in range(8, 12) or k in range(20, 24) else 0)
    text, color, left = BANNER[champion]
    if k >= MATCH_BANNER:
        put_word(canvas, text, color, fat=True, left=left)
        for i, (x, y) in enumerate(banner_stars(champion)):
            size = (2, 1, 0)[i] if k >= MATCH_FRAMES - 6 else (1, 2, 1, 0)[((k - MATCH_BANNER) // 3 + i) % 4]
            twinkle(canvas, x, y, size, GOLD if champion == "you" else BAR["l"])
    return canvas


def sections():
    """Every section: (name, frames, loop, starts on, ends on). `starts`/`ends` name the frame REST or RAISED, or
    are None for a frame of the section's own."""
    out = [
        ("title", [title_frame(k) for k in range(TITLE_FRAMES)], True, "rest", None),
        ("idle", [idle_frame(k) for k in range(IDLE_FRAMES)], True, "rest", None),
        ("count", [count_frame(12, k) for k in range(count_numbers(12)[2])], False, "rest", "raised"),
        ("count_fast", [count_frame(8, k) for k in range(count_numbers(8)[2])], False, "rest", "raised"),
        ("wait", [wait_frame(k) for k in range(WAIT_FRAMES)], True, "raised", None),
    ]
    for you in HANDS:
        for bar in HANDS:
            out.append((f"throw_{you}{bar}", [throw_frame(you, bar, k) for k in range(THROW_FRAMES)], False, "raised", "rest"))
    out += [
        ("slow", [slow_frame(k) for k in range(SLOW_FRAMES)], False, "raised", "rest"),
        ("champ", [match_frame("you", k) for k in range(MATCH_FRAMES)], False, "rest", None),
        ("beaten", [match_frame("bar", k) for k in range(MATCH_FRAMES)], False, "rest", None),
    ]
    return out


def check_sections(named):
    """What the code and DESIGN.md rely on."""
    part = {name: frames for name, frames, _, _, _ in named}
    anchor = {"rest": rest(), "raised": raised()}
    for name, frames, loop, starts, ends in named:
        for i, frame in enumerate(frames):
            assert frame.colors() <= PALETTE, f"{name} frame {i}: a color outside the palette: {[hex_of(c) for c in frame.colors() - PALETTE]}"
            assert not any(in_pips(x, y) for x, y in frame.lit), f"{name} frame {i} lights the pips"
        if starts:
            assert frames[0] == anchor[starts], f"{name} must start on {starts}"
        if ends:
            assert frames[-1] == anchor[ends], f"{name} must end on {ends}"
        if loop:
            # Loops close: going from the last frame to the first changes no more than any other step does.
            steps = [len(set(a.lit.items()) ^ set(b.lit.items())) for a, b in zip(frames, frames[1:] + frames[:1])]
            assert steps[-1] <= max(steps[:-1]), f"{name} does not close"
    # Between rounds and in the count the middle is free: fists only, at their ends, and the count's words.
    assert all(x < FIST_W or x >= W - FIST_W for frame in part["idle"] for x, _ in frame.lit)
    for name in ("count", "count_fast", "wait", "slow"):
        for i, frame in enumerate(part[name]):
            assert all(x < FIST_W + 3 or x >= W - FIST_W - 3 or (WIDE[0] <= x < WIDE[1] and WORD_Y <= y < WORD_Y + 7) for x, y in frame.lit), f"{name} frame {i}"

    # The bar's cuff is white from SEAL_FRAME to the end of a count and in wait, and never between rounds.
    def sealed(frame):
        return any(color == WHITE for (x, _), color in frame.lit.items() if x >= W - 4)

    for name in ("count", "count_fast"):
        assert all(sealed(frame) == (i >= SEAL_FRAME) for i, frame in enumerate(part[name])), f"{name}: the seal"
    assert all(sealed(frame) for frame in part["wait"]) and not any(sealed(frame) for frame in part["idle"] + part["title"])
    # The counts: a word on each beat, the fists low on it, and nothing but RAISED from the last rise on.
    for name, beat in (("count", 12), ("count_fast", 8)):
        hits, shoot, frames = count_numbers(beat)
        assert len(part[name]) == frames == shoot and part[name][-2] == raised()
        for hit, word in zip(hits, COUNT_WORDS):
            shown = Bitmap()
            put_word(shown, word, WHITE, span=WIDE)
            assert set(shown.lit) <= set(part[name][hit].lit) and not set(shown.lit) <= set(part[name][hit - 1].lit), word
            # Every word is up just as long, and gone before the next beat.
            lit = [k for k, frame in enumerate(part[name]) if all(frame.lit.get(at) == WHITE for at in shown.lit)]
            assert lit == list(range(hit, hit + WORD_FRAMES[beat])) and lit[-1] < hit + beat - 1, f"{name}: {word}"
            assert (0, ARM_ROWS[2] + 3) in part[name][hit].lit and (0, ARM_ROWS[2] + 3) not in part[name][hit - 1].lit
    # No tell: the nine throws are one and the same until the hands open, both on the same frame; then, until the
    # winner moves, your end of the display shows your hand only and the bar's end the bar's only, whatever the
    # other one is; and the bar's hand is yours mirrored: the same shapes for both players.
    throws = {(you, bar): part[f"throw_{you}{bar}"] for you in HANDS for bar in HANDS}
    first = throws[("r", "r")]
    edge = HAND_W
    for (you, bar), frames in throws.items():
        assert frames[:THROW_HIT] == first[:THROW_HIT], "a throw differs before the hands open"
        assert frames[THROW_HIT - 1] != frames[THROW_HIT]
        for k in range(THROW_HIT, THROW_MOVE):
            mine = {at: c for at, c in frames[k].lit.items() if at[0] < edge}
            its = {at: c for at, c in frames[k].lit.items() if at[0] >= W - edge}
            assert mine == {at: c for at, c in throws[(you, "r")][k].lit.items() if at[0] < edge}
            assert its == {at: c for at, c in throws[("r", bar)][k].lit.items() if at[0] >= W - edge}
            assert {(W - 1 - x, y) for x, y in its} == set(at for at in throws[(bar, "r")][k].lit if at[0] < edge)
            between = {at: c for at, c in frames[k].lit.items() if edge <= at[0] < W - edge}
            assert between == {at: c for at, c in first[k].lit.items() if edge <= at[0] < W - edge}
        # The word of the result is the right one, from THROW_WORD until the hands close.
        text, color = {"win": ("WIN!", GREEN), "lose": ("LOSE", RED), "draw": ("DRAW", WHITE)}[outcome(you, bar)]
        shown = Bitmap()
        left, right = put_word(shown, text, color, fat=True, span=MID)
        assert MID[0] <= left and right < MID[1]
        for k in range(THROW_FRAMES):
            assert all(frames[k].lit.get(at) == color for at in shown.lit) == (THROW_WORD <= k < THROW_CLOSE), f"throw_{you}{bar} frame {k}"
    # A bar that wins is you winning, mirrored: both players' moves are the same drawing.
    for you in HANDS:
        won, lost = throws[(you, BEATS[you])], throws[(BEATS[you], you)]
        for k in range(THROW_FRAMES):
            if not THROW_HIT <= k < THROW_SHOUT and k < THROW_WORD:
                assert {(W - 1 - x, y) for x, y in won[k].lit} == set(lost[k].lit), f"throw_{you}{BEATS[you]} frame {k}"
    # The words fit where they are put.
    for text, fat, span in [(w, False, WIDE) for w in COUNT_WORDS] + [("SHOOT!", True, WIDE), ("SHOOT!", False, MID), ("TOO SLOW", False, WIDE)]:
        left, right = put_word(Bitmap(), text, WHITE, fat=fat, span=span)
        assert span[0] <= left and right < span[1], text
    # A banner and its twinkles keep clear of the champion's fist and of each other.
    for champion, (text, _, left) in BANNER.items():
        shown = Bitmap()
        put_word(shown, text, WHITE, fat=True, left=left)
        stars = Bitmap()
        for x, y in banner_stars(champion):
            twinkle(stars, x, y, 2)
        reach = {x for x, _ in shown.lit} | {x for x, _ in stars.lit}
        assert len(stars.lit) == 15 and not set(stars.lit) & set(shown.lit), text
        assert (min(reach) > FIST_W and max(reach) < W) if champion == "you" else (min(reach) >= 0 and max(reach) < W - FIST_W - 1), text
    for hand in HANDS:
        left, right = put_word(Bitmap(), GESTURE[hand][2], WHITE, left=LEGEND_X + 5)
        assert right < W - FIST_W - 1, GESTURE[hand][2]
    # The rules: every hand beats one and loses to one.
    assert sorted(BEATS.values()) == sorted(HANDS) and all(BEATS[BEATS[BEATS[h]]] == h for h in HANDS)
    assert [outcome(a, b) for a in HANDS for b in HANDS].count("win") == 3
    # The shapes: a fist is the narrow one, an open hand reaches x 19, and every hand keeps its wrist.
    assert front_of("r") == FIST_W - 1 and front_of("p") == HAND_W - 1 and front_of("s") == HAND_W - 1
    wrist = {at: ch for at, ch in cells("r").items() if at[0] <= 2}
    assert all({at: ch for at, ch in cells(shape).items() if at[0] <= 2} == wrist for shape in ("p", "s", "s_shut", "s_bent", "p_cut"))
    assert all(max(color[:3]) >= 0xF0 for who in PLAYER.values() for key, color in who.items() if key in "odlcb"), "a color too dark for the LEDs"


# ------------------------------------------------------------------------------------------- the back display

GRAY_STEPS = 15  # the back display shows 16 grays
# Yours are the bright hands, the bar's the gray ones.
BACK_GRAY = {
    "you": {"o": 255, "l": 255, "d": 170, "c": 119, "b": 119, "a": 170},
    "bar": {"o": 153, "l": 204, "d": 102, "c": 68, "b": 68, "a": 102},
}
BACK_ZOOM = 2
BACK_ROWS = (0, 14)  # the rows of a hand that the back pictures show
BACK_HAND = (HAND_W * BACK_ZOOM, (BACK_ROWS[1] - BACK_ROWS[0]) * BACK_ZOOM)  # 40x28
LEGEND = (136, 36)
LEGEND_CELL = 46  # a hand and its control every 46 px
LEGEND_GRAY = 204


def gray_image(width, height):
    return Image.new("LA", (width, height), (0, 0))


def back_hand(who, hand, zoom=BACK_ZOOM):
    """A hand for the back display: each px `zoom` px wide, in grays. The bar's points left."""
    im = gray_image(HAND_W * zoom, (BACK_ROWS[1] - BACK_ROWS[0]) * zoom)
    for (x, y), letter in cells(hand).items():
        assert BACK_ROWS[0] <= y < BACK_ROWS[1], hand
        gray = BACK_GRAY[who][letter]
        x = x if who == "you" else HAND_W - 1 - x
        for dx in range(zoom):
            for dy in range(zoom):
                im.putpixel((x * zoom + dx, (y - BACK_ROWS[0]) * zoom + dy), (gray, 255))
    return im


def back_legend():
    """Rock, paper, scissors, and under each the control that throws it."""
    im = gray_image(*LEGEND)
    for i, hand in enumerate(HANDS):
        picture = back_hand("you", hand)
        im.paste(picture, (i * LEGEND_CELL + (LEGEND_CELL - 2 - picture.width) // 2, 0))
        lit, width = word_cells(GESTURE[hand][2])
        left = i * LEGEND_CELL + (LEGEND_CELL - 2 - width) // 2
        for x, y in lit:
            im.putpixel((left + x, LEGEND[1] - 7 + y), (LEGEND_GRAY, 255))
    return im


def icon():
    """Your fist and the bar's, knuckle to knuckle, a spark over them: 16x16."""
    canvas = Bitmap(16, 16)
    small = ("..lllll", ".oooooo", "cooooo.", "coooooo", "cooddoo", "cooooo.", ".oooooo", "..ddddd")
    for who in ("you", "bar"):
        for y, row in enumerate(small):
            for x, letter in enumerate(row):
                if letter != ".":
                    canvas.plot(x if who == "you" else 15 - x, 7 + y, PLAYER[who][letter])
    for x in (7, 8):
        for y in range(0, 6):
            canvas.plot(x, y, WHITE if 2 <= y <= 3 else GOLD)
    for x in (4, 5, 6, 9, 10, 11):
        for y in (2, 3):
            canvas.plot(x, y, WHITE if x in (6, 9) else GOLD)
    return canvas


# ----------------------------------------------------------------------------------------------------- output


def firmware_encoder():
    """The firmware's .anim encoder, imported from its scripts folder."""
    scripts = FIRMWARE / "scripts"
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    try:
        from seq2anim import BSBAnimConverter
    except ImportError as problem:
        raise SystemExit(f"Cannot import seq2anim from {scripts}: {problem}. Point FIRMWARE at a busybar-firmware checkout.")
    return BSBAnimConverter()


def encode_anim(frames, named, target):
    """Writes bitmaps and their (name, first, last) sections as one .anim file; returns its size in bytes."""
    encoder = firmware_encoder()
    meta = {"fps": FPS, "color_mode": "argb8888", "sections": [{"name": n, "start": a, "end": b} for n, a, b in named]}
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="throwdown-frames-") as scratch:
        folder = Path(scratch)
        (folder / "meta.json").write_text(json.dumps(meta))
        for index, frame in enumerate(frames):
            frame.picture().save(folder / f"frame_{index}.png")
        encoder.convert_dir(folder, target)
    return target.stat().st_size


def write_anim(named, stem="throwdown"):
    """Packs the sections into src/animations/<stem>.anim and reads the file back: its header, its sections and
    how many bytes each takes."""
    frames, index = [], []
    for name, part, _, _, _ in named:
        index.append((name, len(frames), len(frames) + len(part) - 1))
        frames += part
    anim = APP / f"src/animations/{stem}.anim"
    size = encode_anim(frames, index, anim)

    data = anim.read_bytes()
    head = "<8s BBBB HHBB II II"
    sig, _flags, width, height, mode, _mm, _mp, fps, _pad, _sections_len, _frames_len, section_count, frame_count = struct.unpack_from(head, data)
    assert (sig, width, height, mode, fps, frame_count) == (b"bicycle1", W, H, 2, FPS, len(frames))
    found, offsets, at = [], [], struct.calcsize(head)
    for _ in range(section_count):
        start, end, offset = struct.unpack_from("<III", data, at)
        stop = data.index(b"\0", at + 12)
        found.append((data[at + 12 : stop].decode(), start, end))
        offsets.append(offset)
        at = stop + 1
    assert found == [("default", 0, len(frames) - 1)] + index, found
    ends = offsets[2:] + [len(data)]
    sizes = {name: end - start for (name, _, _), start, end in zip(index, offsets[1:], ends)}

    colors = set().union(*(frame.colors() for frame in frames))
    print(f"src/animations/{stem}.anim: {W}x{H}, {FPS} fps, {len(frames)} frames, {len(index)} sections, {len(colors)} colors, {size} bytes")
    print("  colors: " + " ".join(sorted(hex_of(color) for color in colors)))
    return anim, index, sizes


GUTTER = 4  # px between the tiles of a sheet
SHEET_GROUND = (40, 40, 60)
LABEL = (150, 156, 180)

# 5x7 letters and digits for the captions of the sheets and for the firmware's fonts on the mock-ups.
CAPTION = {
    "0": ".###. #...# #..## #.#.# ##..# #...# .###.", "1": "..#.. .##.. ..#.. ..#.. ..#.. ..#.. .###.",
    "2": ".###. #...# ....# ...#. ..#.. .#... #####", "3": "####. ....# ....# .###. ....# ....# ####.",
    "4": "...#. ..##. .#.#. #..#. ##### ...#. ...#.", "5": "##### #.... ####. ....# ....# #...# .###.",
    "6": ".###. #.... #.... ####. #...# #...# .###.", "7": "##### ....# ...#. ..#.. ..#.. ..#.. ..#..",
    "8": ".###. #...# #...# .###. #...# #...# .###.", "9": ".###. #...# #...# .#### ....# ....# .###.",
    "A": ".###. #...# #...# ##### #...# #...# #...#", "B": "####. #...# #...# ####. #...# #...# ####.",
    "C": ".###. #...# #.... #.... #.... #...# .###.", "D": "####. #...# #...# #...# #...# #...# ####.",
    "E": "##### #.... #.... ####. #.... #.... #####", "F": "##### #.... #.... ####. #.... #.... #....",
    "G": ".###. #...# #.... #.### #...# #...# .###.", "H": "#...# #...# #...# ##### #...# #...# #...#",
    "I": ".###. ..#.. ..#.. ..#.. ..#.. ..#.. .###.", "J": "..### ...#. ...#. ...#. ...#. #..#. .##..",
    "K": "#...# #..#. #.#.. ##... #.#.. #..#. #...#", "L": "#.... #.... #.... #.... #.... #.... #####",
    "M": "#...# ##.## #.#.# #.#.# #...# #...# #...#", "N": "#...# ##..# #.#.# #.#.# #..## #...# #...#",
    "O": ".###. #...# #...# #...# #...# #...# .###.", "P": "####. #...# #...# ####. #.... #.... #....",
    "Q": ".###. #...# #...# #...# #.#.# #..#. .##.#", "R": "####. #...# #...# ####. #.#.. #..#. #...#",
    "S": ".#### #.... #.... .###. ....# ....# ####.", "T": "##### ..#.. ..#.. ..#.. ..#.. ..#.. ..#..",
    "U": "#...# #...# #...# #...# #...# #...# .###.", "V": "#...# #...# #...# #...# #...# .#.#. ..#..",
    "W": "#...# #...# #...# #.#.# #.#.# ##.## #...#", "X": "#...# #...# .#.#. ..#.. .#.#. #...# #...#",
    "Y": "#...# #...# .#.#. ..#.. ..#.. ..#.. ..#..", "Z": "##### ....# ...#. ..#.. .#... #.... #####",
    " ": "..... ..... ..... ..... ..... ..... .....", "-": "..... ..... ..... .###. ..... ..... .....",
    ":": "..... ..#.. ..... ..... ..... ..#.. .....", ".": "..... ..... ..... ..... ..... ..... ..#..",
    "+": "..... ..#.. ..#.. ##### ..#.. ..#.. .....", "=": "..... ..... ##### ..... ##### ..... .....",
    "/": "....# ....# ...#. ..#.. .#... #.... #....", "!": "..#.. ..#.. ..#.. ..#.. ..#.. ..... ..#..",
    "_": "..... ..... ..... ..... ..... ..... #####", "%": "##..# ##.#. ...#. ..#.. .#... .#.## #..##",
    "?": ".###. #...# ....# ...#. ..#.. ..... ..#..", ",": "..... ..... ..... ..... ..... ..#.. .#...",
    "<": "...#. ..#.. .#... #.... .#... ..#.. ...#.", ">": ".#... ..#.. ...#. ....# ...#. ..#.. .#...",
    "(": "...#. ..#.. .#... .#... .#... ..#.. ...#.", ")": ".#... ..#.. ...#. ...#. ...#. ..#.. .#...",
}  # fmt: skip

# 3x5 letters that stand in for the firmware's `small` and `tiny` fonts on the mock-ups.
TINY = {
    "A": ".#. #.# ### #.# #.#", "B": "##. #.# ##. #.# ##.", "C": ".## #.. #.. #.. .##", "D": "##. #.# #.# #.# ##.",
    "E": "### #.. ##. #.. ###", "F": "### #.. ##. #.. #..", "G": ".## #.. #.# #.# .##", "H": "#.# #.# ### #.# #.#",
    "I": "### .#. .#. .#. ###", "J": "..# ..# ..# #.# .#.", "K": "#.# #.# ##. #.# #.#", "L": "#.. #.. #.. #.. ###",
    "M": "#.# ### ### #.# #.#", "N": "##. #.# #.# #.# #.#", "O": ".#. #.# #.# #.# .#.", "P": "##. #.# ##. #.. #..",
    "Q": ".#. #.# #.# ### .##", "R": "##. #.# ##. #.# #.#", "S": ".## #.. .#. ..# ##.", "T": "### .#. .#. .#. .#.",
    "U": "#.# #.# #.# #.# ###", "V": "#.# #.# #.# #.# .#.", "W": "#.# #.# ### ### #.#", "X": "#.# #.# .#. #.# #.#",
    "Y": "#.# #.# .#. .#. .#.", "Z": "### ..# .#. #.. ###", "0": "### #.# #.# #.# ###", "1": ".#. ##. .#. .#. ###",
    "2": "##. ..# .#. #.. ###", "3": "##. ..# .#. ..# ##.", "4": "#.# #.# ### ..# ..#", "5": "### #.. ##. ..# ##.",
    "6": ".## #.. ### #.# ###", "7": "### ..# .#. .#. .#.", "8": "### #.# ### #.# ###", "9": "### #.# ### ..# ##.",
    "+": "... .#. ### .#. ...", "-": "... ... ### ... ...", ".": "... ... ... ... .#.", ":": "... .#. ... .#. ...",
    "/": "..# ..# .#. #.. #..", "=": "... ### ... ### ...", " ": "... ... ... ... ...", "!": ".#. .#. .#. ... .#.",
    "%": "#.# ..# .#. #.. #.#", "?": "##. ..# .#. ... .#.",
}  # fmt: skip


def caption_cells(letter):
    return [(x, y) for y, row in enumerate(CAPTION.get(letter, CAPTION["?"]).split()) for x, mark in enumerate(row) if mark == "#"]


def tile(bitmap, zoom=1, window=None, leds=False):
    """A bitmap as it looks on the unlit display, optionally cut to a window (left, top, right, bottom) and enlarged.
    With `leds` every pixel is a dot with a dark gap around it, as on the matrix."""
    lit = bitmap.picture()
    seen = Image.new("RGB", lit.size, (0, 0, 0))
    seen.paste(lit, mask=lit)
    if window:
        seen = seen.crop(window)
    if zoom == 1:
        return seen
    big = seen.resize((seen.width * zoom, seen.height * zoom), Image.NEAREST)
    if leds:
        for y in range(big.height):
            for x in range(big.width):
                if x % zoom == zoom - 1 or y % zoom == zoom - 1:
                    big.putpixel((x, y), (0, 0, 0))
    return big


def caption(board, text, x, y, color=LABEL):
    """A line of 5x7 text on a sheet."""
    for letter in text.upper():
        for dx, dy in caption_cells(letter):
            if 0 <= x + dx < board.width and 0 <= y + dy < board.height:
                board.putpixel((x + dx, y + dy), color)
        x += 6


def contact_sheet(frames, target, zoom=3, columns=4, marks=None):
    """A section as one picture: its frames in reading order, `columns` to a line, each with its number. `marks`
    names frames: {number: text}."""
    tiles = [tile(frame, zoom) for frame in frames]
    step_x, step_y = tiles[0].width + GUTTER, tiles[0].height + GUTTER + 8
    board = Image.new("RGB", (columns * step_x, -(-len(tiles) // columns) * step_y), SHEET_GROUND)
    for index, picture in enumerate(tiles):
        line, column = divmod(index, columns)
        note = (marks or {}).get(index)
        caption(board, f"{index} {note}" if note else str(index), column * step_x, line * step_y, (255, 226, 122) if note else LABEL)
        board.paste(picture, (column * step_x, line * step_y + 8))
    target.parent.mkdir(parents=True, exist_ok=True)
    board.save(target)


def hands_sheet(target):
    """Every shape of both players as LEDs, and the same at 1x and 2x: the test of what reads at a glance."""
    shapes = ("r", "p", "s", "s_shut", "s_bent", "p_cut")
    zoom = 8
    step, line_h = 22 * zoom + 8, H * zoom + 14
    board = Image.new("RGB", (len(shapes) * step, 3 * line_h + 60), SHEET_GROUND)
    strip = Bitmap(len(shapes) * 44 + W + 4, H)
    for i, shape in enumerate(shapes):
        for line, (who, lost) in enumerate((("you", False), ("bar", False), ("bar", True))):
            wide = Bitmap()
            put_hand(wide, who, shape, lost=lost)
            canvas = Bitmap(22, H)
            canvas.stamp(wide, 0 if who == "you" else 22 - W)
            caption(board, f"{who} {shape}{' lost' if lost else ''}", i * step + 2, line * line_h + 2)
            board.paste(tile(canvas, zoom, leds=True), (i * step, line * line_h + 12))
            if line < 2:
                strip.stamp(canvas, (2 * i + line) * 22)
    pair = Bitmap()
    put_hand(pair, "you", "s")
    put_hand(pair, "bar", "p")
    put_word(pair, "WIN!", GREEN, fat=True, span=MID)
    strip.stamp(pair, len(shapes) * 44 + 4)
    board.paste(tile(strip), (2, 3 * line_h + 4))
    board.paste(tile(strip, 2), (2, 3 * line_h + H + 10))
    board.save(target)


def tiny(canvas, text, x, y, color):
    """Text in the 3x5 letters, 4 px apart; returns the x after it."""
    for letter in text.upper():
        for dy, row in enumerate(TINY.get(letter, TINY["?"]).split()):
            for dx, mark in enumerate(row):
                if mark == "#":
                    canvas.plot(x + dx, y + dy, color)
        x += 4
    return x


def bold(canvas, text, x, y, color, right=False):
    """Stands in for the firmware's `bold` font: 5x7 glyphs a px fatter, 7 px apart, on rows y+2..y+8."""
    if right:
        x -= 7 * len(text) - 1
    for letter in text:
        for dx, dy in caption_cells(letter):
            canvas.plot(x + dx, y + 2 + dy, color)
            canvas.plot(x + dx + 1, y + 2 + dy, color)
        x += 7
    return x


# Where the code draws on the front display.
PIP_W, PIP_H, PIP_STEP = 2, 2, 3
PIP_Y = PIP_ROWS[0]
YOU_PIP_X, BAR_PIP_X = MID[0], MID[1] - PIP_W  # pip i of a player is at YOU_PIP_X + 3 * i, or BAR_PIP_X - 3 * i
SCORE_Y = -2  # the `bold` score between rounds: glyphs on rows 0..6
SCORE_YOU_RIGHT, SCORE_DASH_X, SCORE_BAR_LEFT = 32, 36, 40  # top_right at 32, top_mid at 36, top_left at 40


def with_pips(frame, you, bar, target):
    """A frame with the code's pips under it: `target` slots a player, the won ones lit."""
    canvas = Bitmap()
    for i in range(target):
        canvas.box(YOU_PIP_X + PIP_STEP * i, PIP_Y, PIP_W, PIP_H, UI["you"] if i < you else UI["you_slot"])
        canvas.box(BAR_PIP_X - PIP_STEP * i, PIP_Y, PIP_W, PIP_H, UI["bar"] if i < bar else UI["bar_slot"])
    canvas.stamp(frame)
    return canvas


def with_score(frame, you, bar, target=0):
    """The screen between rounds: the score in the firmware's bold digits, and the pips of a match."""
    canvas = with_pips(frame, you, bar, target) if target else Bitmap()
    bold(canvas, str(you), SCORE_YOU_RIGHT, SCORE_Y, UI["you"], right=True)
    bold(canvas, "-", SCORE_DASH_X - 3, SCORE_Y, UI["dash"])
    bold(canvas, str(bar), SCORE_BAR_LEFT, SCORE_Y, UI["bar"])
    canvas.stamp(frame)
    return canvas


def mock_front(part, target):
    """Every state of the front display, as LEDs, with what the code draws."""
    count, fast = count_numbers(12), count_numbers(8)
    shots = [
        ("title: rock = START (title frame 10)", part["title"][10]),
        ("title: paper = WHEEL (title frame 60)", part["title"][60]),
        ("title: scissors = OK (title frame 110)", part["title"][110]),
        ("ready, first to 3, 1-1 (idle frame 20)", with_score(part["idle"][20], 1, 1, 3)),
        ("ready, first to 5, 4-3 (idle frame 50)", with_score(part["idle"][50], 4, 3, 5)),
        ("ready, endless, 12-9 (idle frame 0)", with_score(part["idle"][0], 12, 9)),
        ("count: the seal (count frame 2)", with_pips(part["count"][2], 1, 1, 3)),
        (f"count: ROCK (count frame {count[0][0]})", with_pips(part["count"][count[0][0]], 1, 1, 3)),
        (f"count: PAPER, fists up (count frame {count[0][1] + 7})", with_pips(part["count"][count[0][1] + 7], 1, 1, 3)),
        (f"count: SCISSORS (count frame {count[0][2] + 1})", with_pips(part["count"][count[0][2] + 1], 1, 1, 3)),
        (f"count ends: RAISED (count frame {count[2] - 1})", with_pips(part["count"][-1], 1, 1, 3)),
        ("wait: SHOOT! blinks (wait frame 10)", with_pips(part["wait"][10], 1, 1, 3)),
        (f"throw: the hit (throw_sp frame {THROW_HIT})", with_pips(part["throw_sp"][THROW_HIT], 1, 1, 3)),
        ("throw: read both hands (throw_sp frame 10)", with_pips(part["throw_sp"][10], 1, 1, 3)),
        (f"scissors snip paper (throw_sp frame {THROW_MOVE + 5})", with_pips(part["throw_sp"][THROW_MOVE + 5], 1, 1, 3)),
        (f"you win the round (throw_sp frame {THROW_WORD + 3})", with_pips(part["throw_sp"][THROW_WORD + 3], 2, 1, 3)),
        (f"rock smashes scissors (throw_rs frame {THROW_MOVE + 3})", with_pips(part["throw_rs"][THROW_MOVE + 3], 0, 0, 5)),
        (f"paper wraps rock (throw_pr frame {THROW_MOVE + 6})", with_pips(part["throw_pr"][THROW_MOVE + 6], 0, 0, 5)),
        (f"the bar's paper wraps your rock (throw_rp frame {THROW_MOVE + 6})", with_pips(part["throw_rp"][THROW_MOVE + 6], 0, 0, 5)),
        (f"you lose the round (throw_rp frame {THROW_WORD + 12})", with_pips(part["throw_rp"][THROW_WORD + 12], 1, 2, 3)),
        (f"the bar's rock smashes your scissors (throw_sr frame {THROW_MOVE + 3})", with_pips(part["throw_sr"][THROW_MOVE + 3], 1, 1, 3)),
        (f"the bar's scissors snip your paper (throw_ps frame {THROW_MOVE + 8})", with_pips(part["throw_ps"][THROW_MOVE + 8], 1, 1, 3)),
        (f"equal hands bump (throw_pp frame {THROW_MOVE + 2})", with_pips(part["throw_pp"][THROW_MOVE + 2], 1, 1, 3)),
        (f"draw (throw_ss frame {THROW_WORD + 6})", with_pips(part["throw_ss"][THROW_WORD + 6], 1, 1, 3)),
        ("too slow (slow frame 12)", with_pips(part["slow"][12], 1, 1, 3)),
        ("you take the match (champ frame 59)", with_pips(part["champ"][59], 3, 1, 3)),
        ("the bar takes the match: its fist pumps (beaten frame 9)", with_pips(part["beaten"][9], 2, 5, 5)),
        ("the bar takes the match (beaten frame 59)", with_pips(part["beaten"][59], 2, 5, 5)),
        (f"fast count: SCISSORS (count_fast frame {fast[0][2]})", with_pips(part["count_fast"][fast[0][2]], 0, 2, 3)),
    ]
    zoom, columns = 8, 2
    step_x, step_y = W * zoom + 16, H * zoom + 22
    board = Image.new("RGB", (columns * step_x, -(-len(shots) // columns) * step_y), SHEET_GROUND)
    for i, (label, canvas) in enumerate(shots):
        line, column = divmod(i, columns)
        caption(board, label, column * step_x + 2, line * step_y + 3)
        board.paste(tile(canvas, zoom, leds=True), (column * step_x, line * step_y + 14))
    board.save(target)
    small = Image.new("RGB", (W + 2, len(shots) * (H + 2)), SHEET_GROUND)
    for i, (_, canvas) in enumerate(shots):
        small.paste(tile(canvas), (1, i * (H + 2) + 1))
    small.resize((small.width * 2, small.height * 2), Image.NEAREST).save(target.with_name("mock-front-2x.png"))


# Where the code draws on the back display (x 0..136; the firmware's status icons are right of that).
BACK = {
    "legend": {"x": 0, "y": 0},
    "lines_x": 0,
    "lines_y": [39, 49, 59, 69],  # four lines of `small` under the legend
    "you_hand": {"x": 0, "y": 2},
    "bar_hand": {"x": 136 - BACK_HAND[0], "y": 2},
    "versus": {"x": 68, "y": 8},  # `bold`, top_mid
    "result": {"x": 68, "y": 32},  # `bold`, top_mid
    "after_y": [49, 59, 69],  # three lines of `small` under the result
}


def mock_back(pictures, target, scale=4):
    """The back display: ready, the count, a round won, a round lost."""
    screens = []

    def screen():
        return Image.new("L", (160, 80), 0)

    def put(base, im, x, y):
        base.paste(im.getchannel("L"), (x, y), im.getchannel("A"))

    def text(base, words, x, y, gray=255, mid=False, big=False):
        canvas = Bitmap(160, 80)
        if big:
            bold(canvas, words, x - (7 * len(words) - 1) // 2 if mid else x, y - 2, (gray, gray, gray, 255))
        else:
            tiny(canvas, words, x - 2 * len(words) if mid else x, y + 2, (gray, gray, gray, 255))
        for at in canvas.lit:
            base.putpixel(at, gray)

    ready = screen()
    put(ready, pictures["back_legend.png"], 0, 0)
    for y, (words, gray) in zip(BACK["lines_y"], (("MATCH 2-1    FIRST TO 3", 255), ("STREAK 2    BEST 7", 170), ("ROUNDS  W 45  L 39  D 20", 170), ("BAR THREW  R 34  P 33  S 33 %", 119))):
        text(ready, words, 0, y, gray)
    screens.append(("ready (and the title)", ready))

    count = screen()
    put(count, pictures["back_legend.png"], 0, 0)
    for y, (words, gray) in zip(BACK["lines_y"], (("BAR    SEALED", 255), ("YOU    PAPER", 255), ("", 0), ("CHANGE IT UNTIL SHOOT", 119))):
        text(count, words, 0, y, gray)
    screens.append(("the count, after a stroke of the wheel", count))

    for label, you, bar, words in (("a round: you win", "s", "p", ("YOU WIN", "SCISSORS CUT PAPER", "MATCH 2-1", "STREAK 3")), ("a round: the bar wins", "r", "p", ("BAR WINS", "PAPER WRAPS ROCK", "MATCH 1-2", "STREAK 0"))):
        shot = screen()
        put(shot, pictures[f"back_you_{you}.png"], BACK["you_hand"]["x"], BACK["you_hand"]["y"])
        put(shot, pictures[f"back_bar_{bar}.png"], BACK["bar_hand"]["x"], BACK["bar_hand"]["y"])
        text(shot, "VS", BACK["versus"]["x"], BACK["versus"]["y"], 119, mid=True, big=True)
        text(shot, words[0], BACK["result"]["x"], BACK["result"]["y"], 255, mid=True, big=True)
        for y, line, gray in zip(BACK["after_y"], words[1:], (255, 170, 170)):
            text(shot, line, 0, y, gray)
        screens.append((label, shot))

    step = 160 * scale + 12
    board = Image.new("RGB", (2 * step, 2 * (80 * scale + 24)), SHEET_GROUND)
    for i, (label, im) in enumerate(screens):
        line, column = divmod(i, 2)
        caption(board, label, column * step + 2, line * (80 * scale + 24) + 3)
        big = im.resize((160 * scale, 80 * scale), Image.NEAREST).convert("RGB")
        for y in range(big.height):  # the firmware's status icons cover the right of the display
            for x in range(137 * scale, big.width):
                if (x + y) % 4 == 0:
                    big.putpixel((x, y), (70, 40, 40))
        board.paste(big, (column * step, line * (80 * scale + 24) + 14))
    board.save(target)


# ------------------------------------------------------------------------------------------- the data for the code

# The clock of a round, in ms (DESIGN.md says why).
LOCK_LEAD_MS = 240  # your hand is locked this long before the SHOOT beat: a redraw takes about 200 ms and the hit is the throw's second frame, so the hit lands on the beat
START_GUARD_MS = 250  # a Start press this soon after the one that began the round is the same thump, not a rock
WHEEL_AFTER_OK_MS = 200  # a wheel step this soon after an OK press is the click's own wobble, not paper
WHEEL_HOLD_MS = 80  # after the lock a wheel step waits this long for an OK press before it is thrown as paper
QUIET_BEFORE_LOCK_MS = 400  # no draw of the code's own in this time before the lock
NUDGE_AFTER_SHOOT_MS = 400  # nothing thrown by then: play `wait`
GIVE_UP_AFTER_SHOOT_MS = 2400  # nothing thrown by then: TOO SLOW

SOUNDS = [
    {"name": "seal", "ms": 90, "when": "Start begins a round: the bar's hand is drawn and sealed", "character": "a small latch closing: one dry click with a short metallic tail"},
    {"name": "beat1", "ms": 70, "when": "ROCK, the first beat of the count", "character": "a wooden knock, low"},
    {"name": "beat2", "ms": 70, "when": "PAPER, the second beat", "character": "the same knock, a tone higher"},
    {"name": "beat3", "ms": 70, "when": "SCISSORS, the third beat", "character": "the same knock, another tone higher"},
    {"name": "pick_r", "ms": 60, "when": "Start pressed during the count: your hand is rock", "character": "a short low thud, a fist on a table"},
    {"name": "pick_p", "ms": 80, "when": "the wheel turned during the count: your hand is paper", "character": "a soft swish of noise, a sheet turned over"},
    {"name": "pick_s", "ms": 60, "when": "OK pressed during the count: your hand is scissors", "character": "one bright metallic snip"},
    {"name": "shoot", "ms": 160, "when": "the hands open (the hit of a throw)", "character": "a punchy slap with a bright accent on top: the loudest sound of the round"},
    {"name": "smash", "ms": 180, "when": "rock lands on scissors", "character": "a heavy crunch: a thump with broken metal in it"},
    {"name": "wrap", "ms": 220, "when": "paper lands on rock", "character": "paper rustling down and a muffled thump"},
    {"name": "snip", "ms": 220, "when": "scissors cut paper", "character": "two quick metallic snips, 120 ms apart"},
    {"name": "bump", "ms": 120, "when": "equal hands meet", "character": "a dull rubbery bonk"},
    {"name": "win", "ms": 350, "when": "WIN! comes on", "character": "three quick rising notes, bright"},
    {"name": "lose", "ms": 350, "when": "LOSE comes on", "character": "two falling notes, soft and round, not harsh"},
    {"name": "draw", "ms": 200, "when": "DRAW comes on", "character": "the same note twice, level"},
    {"name": "slow", "ms": 300, "when": "TOO SLOW", "character": "a slide down, a deflating whistle"},
    {"name": "champ", "ms": 900, "when": "you take the match", "character": "a small fanfare: four rising notes and a held last one"},
    {"name": "beaten", "ms": 700, "when": "the bar takes the match", "character": "three falling notes, the last one long and wobbling"},
]

STORAGE_EXAMPLE = {"v": 1, "you": 2, "bar": 1, "streak": 2, "best": 7, "w": 45, "l": 39, "d": 20, "mw": 6, "ml": 5, "yt": [40, 31, 33], "bt": [35, 34, 35], "last": "WLDWW", "prev": "p", "fav": "s"}

SETTINGS = {
    "match": {
        "type": "enum",
        "label": "Match",
        "description": "How many rounds win a match. A draw is played again.",
        "default": "3",
        "options": [{"value": "2", "label": "First to 2"}, {"value": "3", "label": "First to 3"}, {"value": "5", "label": "First to 5"}, {"value": "0", "label": "Endless (just keep score)"}],
    },
    "speed": {
        "type": "enum",
        "label": "Count",
        "description": "How fast the bar counts rock, paper, scissors.",
        "default": "normal",
        "options": [{"value": "normal", "label": "Playground (1.8 s)"}, {"value": "fast", "label": "Quick (1.2 s)"}],
    },
    "opponent": {
        "type": "enum",
        "label": "The bar plays",
        "description": "The bar always draws its hand at random before the count and never sees yours. A character only bends the odds.",
        "default": "fair",
        "options": [
            {"value": "fair", "label": "Pure luck (1 in 3 each)"},
            {"value": "habit", "label": "Has a favourite (1 in 2, new every match)"},
            {"value": "copycat", "label": "Copycat (your last hand, 1 in 2)"},
        ],
    },
    "sound": {"type": "boolean", "label": "Sound", "description": "The count, the throws and the results.", "default": True},
}
# How the bar draws its hand, always before the count: with `chance` the favoured hand, else one of the other two,
# each as likely. Without a favoured hand (and for "fair") each hand is 1 in 3.
OPPONENTS = {
    "fair": {"favoured": None, "chance": None},
    "habit": {"favoured": "a hand drawn 1 in 3 when a match starts (endless: every 5 rounds)", "chance": 0.5},
    "copycat": {"favoured": "the hand you threw in the round before", "chance": 0.5},
}


def game_data(rows):
    """Everything the code needs, as tools/game.json."""
    cues = {}
    for name, beat in (("count", 12), ("count_fast", 8)):
        hits, shoot, frames = count_numbers(beat)
        cues[name] = {
            "seal_ms": SEAL_FRAME * FRAME_MS,
            "beats_ms": [hit * FRAME_MS for hit in hits],
            "shoot_ms": shoot * FRAME_MS,
            "lock_ms": shoot * FRAME_MS - LOCK_LEAD_MS,
            "end_ms": frames * FRAME_MS,
        }
    cues["throw"] = {
        "hit_ms": THROW_HIT * FRAME_MS,
        "shout_end_ms": THROW_SHOUT * FRAME_MS,
        "move_ms": THROW_MOVE * FRAME_MS,
        "contact_ms": {move: (THROW_MOVE + at) * FRAME_MS for move, at in MOVE_CONTACT.items()},
        "result_ms": THROW_WORD * FRAME_MS,
        "rest_ms": THROW_CLOSE * FRAME_MS,
        "end_ms": THROW_FRAMES * FRAME_MS,
    }
    cues["wait"] = {"nudge_after_shoot_ms": NUDGE_AFTER_SHOOT_MS, "give_up_after_shoot_ms": GIVE_UP_AFTER_SHOOT_MS}
    cues["slow"] = {"word_ms": SLOW_WORD * FRAME_MS, "rest_ms": (SLOW_FRAMES - 4) * FRAME_MS, "end_ms": SLOW_FRAMES * FRAME_MS}
    cues["match"] = {"banner_ms": MATCH_BANNER * FRAME_MS, "end_ms": MATCH_FRAMES * FRAME_MS}
    return {
        "anim": "animations/throwdown.anim",
        "fps": FPS,
        "frame_ms": FRAME_MS,
        "hands": [{"key": hand, "name": HAND_NAME[hand], "beats": BEATS[hand], "move": MOVE[hand], "input": GESTURE[hand][0], "action": GESTURE[hand][1], "label": GESTURE[hand][2]} for hand in HANDS],
        "throw_section": "throw_<you><bar>",
        "sections": rows,
        "cues": cues,
        "input": {"lock_lead_ms": LOCK_LEAD_MS, "start_guard_ms": START_GUARD_MS, "wheel_after_ok_ms": WHEEL_AFTER_OK_MS, "wheel_hold_ms": WHEEL_HOLD_MS, "quiet_before_lock_ms": QUIET_BEFORE_LOCK_MS},
        "front": {
            "anim": {"x": 0, "y": 0, "z_index": 2},
            "pips": {"y": PIP_Y, "width": PIP_W, "height": PIP_H, "step": PIP_STEP, "you_x": YOU_PIP_X, "bar_x": BAR_PIP_X, "z_index": 1},
            "score": {"font": "bold", "y": SCORE_Y, "you_right": SCORE_YOU_RIGHT, "dash_mid": SCORE_DASH_X, "bar_left": SCORE_BAR_LEFT, "z_index": 1},
            "mid": [MID[0], MID[1] - 1],
            "wide": [WIDE[0], WIDE[1] - 1],
        },
        "back": BACK | {"hand": list(BACK_HAND), "legend_size": list(LEGEND), "max_x": 136},
        "colors": {name: hex_of(color) + "FF" for name, color in UI.items()} | {"back_bright": "#FFFFFFFF", "back_plain": "#AAAAAAFF", "back_quiet": "#777777FF"},
        "led": LED,
        "opponents": OPPONENTS,
        "storage": {"key": "throwdown", "example": STORAGE_EXAMPLE},
        "sounds": SOUNDS,
        "settings": SETTINGS,
    }


def section_rows(named, index, sizes):
    """A line per section for the console, DESIGN.md and game.json."""
    rows = []
    for (name, part, loop, starts, ends), (_, first, last) in zip(named, index):
        rows.append({"name": name, "first": first, "last": last, "frames": len(part), "ms": len(part) * FRAME_MS, "loop": loop, "starts": starts, "ends": ends, "bytes": sizes[name]})
    return rows


PALETTE_USES = [(WHITE, "the count's words, SHOOT!, DRAW, the bar's sealed cuff, the heart of a spark"), (GOLD, "sparks, twinkles, dust, YOU WIN!, the legend's ="), (PINK, "your cuff, SHOOT! while it blinks"), (GREEN, "WIN!"), (RED, "LOSE, TOO SLOW")]
TONE_NAMES = {"o": "mitt", "d": "shade, and the arm", "l": "shine", "c": "cuff", "O": "mitt after losing the round", "D": "shade after losing", "C": "cuff after losing"}
for _who, _label in (("you", "your"), ("bar", "the bar's")):
    PALETTE_USES += [(PLAYER[_who][_key], f"{_label} {_name}") for _key, _name in TONE_NAMES.items() if PLAYER[_who][_key] != PINK]


def spec_tables(rows, data):
    """The tables DESIGN.md prints, as Markdown."""
    out = ["### Sections of `throwdown.anim`", "", "| Section | Frames (first..last) | Count | Length | Kind | Starts on | Ends on | Bytes |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for row in rows:
        kind = "loop" if row["loop"] else "one-shot"
        ends = row["ends"].upper() if row["ends"] else "" if row["loop"] else "its own last frame"
        out.append(f"| `{row['name']}` | {row['first']}..{row['last']} | {row['frames']} | {row['ms']} ms | {kind} | {(row['starts'] or '').upper()} | {ends} | {row['bytes']} |")
    out += ["", "### Cues", "", "| Section | Cue | ms from the section's first frame |", "| --- | --- | --- |"]
    for name, cue in data["cues"].items():
        for key, value in cue.items():
            if isinstance(value, dict):
                value = ", ".join(f"{k} {v}" for k, v in value.items())
            elif isinstance(value, list):
                value = ", ".join(str(v) for v in value)
            out.append(f"| `{name}` | `{key}` | {value} |")
    out += ["", "### Palette of the animation", "", "| Color | Use |", "| --- | --- |"]
    for color, use in PALETTE_USES:
        out.append(f"| `{hex_of(color)}FF` | {use} |")
    out += ["", "### Sounds", "", "| File | Length | When | Character |", "| --- | --- | --- | --- |"]
    for sound in SOUNDS:
        out.append(f"| `{sound['name']}.snd` | {sound['ms']} ms | {sound['when']} | {sound['character']} |")
    return "\n".join(out)


def main():
    SHEETS.mkdir(parents=True, exist_ok=True)
    written = []

    named = sections()
    check_sections(named)
    part = {name: frames for name, frames, _, _, _ in named}
    anim, index, sizes = write_anim(named)
    written.append(anim)
    assert {color for color, _ in PALETTE_USES} == PALETTE == set().union(*(frame.colors() for frames in part.values() for frame in frames))
    rows = section_rows(named, index, sizes)
    for row in rows:
        print(f"  {row['name']:<10} frames {row['first']:>4}..{row['last']:<4} {row['frames']:>3} frames  {row['ms']:>4} ms  {'loop    ' if row['loop'] else 'one-shot'}  {row['bytes']:>5} bytes")

    for name, frames, _, _, _ in named:
        marks = None
        if name.startswith("throw_"):
            marks = {0: "raised", THROW_HIT: "hit", THROW_MOVE: "move", THROW_WORD: "word", THROW_CLOSE: "rest"}
        elif name.startswith("count"):
            hits, _, _ = count_numbers(12 if name == "count" else 8)
            marks = {SEAL_FRAME: "seal"} | {hit: f"beat {i + 1}" for i, hit in enumerate(hits)}
        contact_sheet(frames, SHEETS / f"anim-{name}.png", marks=marks)

    images = APP / "src/images"
    images.mkdir(parents=True, exist_ok=True)
    pictures = {"back_legend.png": back_legend()}
    pictures |= {f"back_{who}_{hand}.png": back_hand(who, hand) for who in ("you", "bar") for hand in HANDS}
    for name, im in pictures.items():
        assert im.mode == "LA" and im.size in (LEGEND, BACK_HAND), name
        data = im.tobytes()
        assert all(data[i] % 17 == 0 and data[i + 1] in (0, 255) for i in range(0, len(data), 2)), f"{name}: not one of the 16 grays"
        im.save(images / name, optimize=True)
    picture = icon()
    assert picture.colors() <= PALETTE
    picture.picture().save(images / "icon_source.png", optimize=True)
    for name in [*pictures, "icon_source.png"]:
        with Image.open(images / name) as im:
            print(f"src/images/{name}: {im.size[0]}x{im.size[1]} {im.mode}, {(images / name).stat().st_size} bytes")
        written.append(images / name)

    data = game_data(rows)
    target = HERE / "game.json"
    target.write_text(json.dumps(data, indent=1) + "\n")
    print(f"tools/game.json: {target.stat().st_size} bytes")
    written.append(target)

    hands_sheet(SHEETS / "hands.png")
    mock_front(part, SHEETS / "mock-front.png")
    mock_back(pictures, SHEETS / "mock-back.png")
    tile(picture, 16, leds=True).save(SHEETS / "icon.png")

    digest = hashlib.sha256()
    for path in written:
        digest.update(path.read_bytes())
    print(f"sheets in tools/sheets/; sha256 of the art {digest.hexdigest()[:16]}")
    if "--spec" in sys.argv:
        print()
        print(spec_tables(rows, data))


if __name__ == "__main__":
    main()
