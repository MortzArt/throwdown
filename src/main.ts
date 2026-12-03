import { device } from "@shared/device";
import { loadValues, type SettingsValues } from "@shared/settings";
import manifest from "./appmeta/manifest.json";
import { createScreen, errorText, rect, text, type Element } from "./screen";

/**
 * Throwdown: rock paper scissors against the bar. The design, and every number here, is tools/DESIGN.md (from
 * tools/make_art.py, which also writes tools/game.json). Section numbers below are the design's.
 */

const APP = manifest.id;
const ANIM = "animations/throwdown.anim";

type Hand = "r" | "p" | "s";
const HANDS: Hand[] = ["r", "p", "s"];
const NAME: Record<Hand, string> = { r: "ROCK", p: "PAPER", s: "SCISSORS" };
const BEATS: Record<Hand, Hand> = { r: "s", p: "r", s: "p" };
const MOVE: Record<Hand, "smash" | "wrap" | "snip"> = { r: "smash", p: "wrap", s: "snip" };
const WHY: Record<Hand, string> = { r: "ROCK SMASHES SCISSORS", p: "PAPER WRAPS ROCK", s: "SCISSORS CUT PAPER" };

/** Cues, in ms from the first frame of a section (section 12). */
const COUNT = {
  normal: { section: "count", beats: [320, 800, 1280], shoot: 1760, lock: 1520 },
  fast: { section: "count_fast", beats: [240, 560, 880], shoot: 1200, lock: 960 },
};
const THROW = { contact: { smash: 920, wrap: 920, snip: 1000, bump: 880 }, result: 1600, end: 2880 };
const WAIT_AFTER_SHOOT = 400;
const GIVE_UP_AFTER_SHOOT = 2400;
const SLOW_END = 1440;
const BANNER = 320;
/** A sound starts about 33 ms after it is asked for. */
const SOUND_LEAD = 30;

/** Input (section 2). */
const START_GUARD = 250;
const WHEEL_AFTER_OK = 200;
const WHEEL_HOLD = 80;
const QUIET_BEFORE_LOCK = 400;

const READY_TO_TITLE = 12000;
const MATCH_TO_TITLE = 10000;
const SAVE_WHEN_IDLE = 5000;

const C = {
  you: "#FFC421FF",
  bar: "#35D0FFFF",
  youSlot: "#6B5210FF",
  barSlot: "#14506BFF",
  dash: "#8A8A9AFF",
  bright: "#FFFFFFFF",
  plain: "#AAAAAAFF",
  quiet: "#777777FF",
};
const LED = { win: "#00FF60FF", lose: "#FF2020FF", draw: "#FFB000FF", matchWon: "#FFD23FFF", matchLost: "#FF2020FF" };

// ------------------------------------------------------------------------------------------------- settings

type Opponent = "fair" | "habit" | "copycat";
type Settings = { target: number; fast: boolean; opponent: Opponent; sound: boolean };

function readSettings(v: SettingsValues | null): Settings {
  const target = Number(v?.match ?? 3);
  return {
    target: [0, 2, 3, 5].includes(target) ? target : 3,
    fast: v?.speed === "fast",
    opponent: v?.opponent === "habit" || v?.opponent === "copycat" ? v.opponent : "fair",
    sound: v?.sound !== false,
  };
}

// ------------------------------------------------------------------------------------------------- saved

/** One localStorage key (section 6). `t` is the match setting the score belongs to. */
type Save = {
  v: 1;
  t: number;
  you: number;
  bar: number;
  streak: number;
  best: number;
  w: number;
  l: number;
  d: number;
  mw: number;
  ml: number;
  yt: [number, number, number];
  bt: [number, number, number];
  last: string;
  prev: Hand | "";
  fav: Hand | "";
  /** Rounds played since the favourite was drawn (Endless draws a new one every 5). */
  favRounds: number;
};

const fresh = (target: number): Save => ({
  v: 1, t: target, you: 0, bar: 0, streak: 0, best: 0, w: 0, l: 0, d: 0, mw: 0, ml: 0,
  yt: [0, 0, 0], bt: [0, 0, 0], last: "", prev: "", fav: "", favRounds: 0,
});

function loadSave(target: number): Save {
  try {
    const raw = JSON.parse(localStorage.getItem("throwdown") ?? "null") as Partial<Save> | null;
    if (!raw || raw.v !== 1) return fresh(target);
    const s = { ...fresh(target), ...raw } as Save;
    // A changed match setting starts a new match; the stats stay.
    if (s.t !== target) Object.assign(s, { t: target, you: 0, bar: 0, fav: "", favRounds: 0 });
    return s;
  } catch {
    return fresh(target);
  }
}

// ------------------------------------------------------------------------------------------------- the bar's hand

const pick = (): Hand => HANDS[Math.floor(Math.random() * 3)]!;

/** One hand at `chance`, the other two sharing the rest. */
function weighted(favoured: Hand, chance: number): Hand {
  const r = Math.random();
  if (r < chance) return favoured;
  const others = HANDS.filter((h) => h !== favoured);
  return r < chance + (1 - chance) / 2 ? others[0]! : others[1]!;
}

/**
 * The bar's hand for the round about to start (section 4). It is drawn before the count, from earlier rounds only:
 * this round's hand of yours does not exist yet, and nothing here could read it.
 */
function drawBarHand(opponent: Opponent, save: Save): Hand {
  if (opponent === "habit" && save.fav) return weighted(save.fav, 0.5);
  if (opponent === "copycat" && save.prev) return weighted(save.prev, 0.5);
  return pick();
}

// ------------------------------------------------------------------------------------------------- the app

type Mode = "title" | "ready" | "count" | "open" | "throw" | "slow" | "match";
type Outcome = "win" | "lose" | "draw";

function main(): void {
  const screen = createScreen(APP);
  let settings = readSettings(null);
  let save = fresh(3);
  let dirty = false;
  let mode: Mode = "title";
  let ready = false;
  let stopped = false;

  // The animation on the front: a new section, or the same again, gets a new id (section 8).
  let section = "title";
  let loop = true;
  let take = 0;

  // The round.
  let bar: Hand = "r";
  let you: Hand | null = null;
  let roundPressAt = 0;
  let lastOkAt = 0;
  let t0 = 0;
  let lockAt = 0;
  let outcome: Outcome | null = null;
  let decided = false;
  let matchStartAt = 0;
  let matchWon = false;

  const roundTimers: ReturnType<typeof setTimeout>[] = [];
  let wheelTimer: ReturnType<typeof setTimeout> | undefined;
  let idleTimer: ReturnType<typeof setTimeout> | undefined;
  let saveTimer: ReturnType<typeof setTimeout> | undefined;

  const report = (err: unknown) => console.error(`${APP}: ${errorText(err)}`);

  function play(name: string): void {
    if (settings.sound) void device.AudioPlay({ application_name: APP, path: `sounds/${name}.snd` } as never).catch(report);
  }

  /** A timer of the round. Once it has fired it leaves the list: clearing a fired timer is an error on the bar. */
  function later(ms: number, fn: () => void): void {
    const id = setTimeout(() => {
      const i = roundTimers.indexOf(id);
      if (i >= 0) roundTimers.splice(i, 1);
      fn();
    }, Math.max(0, ms));
    roundTimers.push(id);
  }

  function clearRound(): void {
    for (const t of roundTimers.splice(0)) clearTimeout(t);
    if (wheelTimer !== undefined) clearTimeout(wheelTimer);
    wheelTimer = undefined;
  }

  function clearIdle(): void {
    for (const t of [idleTimer, saveTimer]) if (t !== undefined) clearTimeout(t);
    idleTimer = saveTimer = undefined;
  }

  function store(): void {
    if (!dirty) return;
    localStorage.setItem("throwdown", JSON.stringify(save));
    dirty = false;
  }

  function anim(name: string, isLoop: boolean): void {
    section = name;
    loop = isLoop;
    take++;
  }

  // --------------------------------------------------------------------------------------------- drawing

  const matchOn = () => settings.target > 0;

  function front(): Element[] {
    const out: Element[] = [{ id: `a${take}`, type: "animation", path: ANIM, section, loop, x: 0, y: 0, z_index: 2 }];
    // The pips: rows 14..15 of x 20..51 belong to the code in every frame (section 8).
    if (matchOn() && (mode !== "title" || save.you + save.bar > 0)) {
      for (let i = 0; i < settings.target; i++) {
        out.push(rect(`yp${i}`, 20 + 3 * i, 14, 2, 2, i < save.you ? C.you : C.youSlot, { z_index: 1 }));
        out.push(rect(`bp${i}`, 50 - 3 * i, 14, 2, 2, i < save.bar ? C.bar : C.barSlot, { z_index: 1 }));
      }
    }
    if (mode === "ready") {
      const n = (v: number) => String(Math.min(99, v));
      out.push(text("sy", n(save.you), "bold", C.you, 32, -2, { align: "top_right", z_index: 1 }));
      out.push(text("sd", "-", "bold", C.dash, 36, -2, { align: "top_mid", z_index: 1 }));
      out.push(text("sb", n(save.bar), "bold", C.bar, 40, -2, { align: "top_left", z_index: 1 }));
    }
    return out;
  }

  function back(): Element[] {
    const on = { display: "back" };
    const out: Element[] = [];
    const Y = [39, 49, 59, 69];
    const left = (i: number, s: string, color: string) => s && out.push(text(`b_l${i + 1}`, s, "small", color, 0, Y[i]!, on));
    const right = (i: number, s: string, color: string) => s && out.push(text(`b_r${i + 1}`, s, "small", color, 136, Y[i]!, { ...on, align: "top_right" }));
    const score = `${save.you}-${save.bar}`;

    if (mode === "throw" || mode === "match") {
      const yours = you ?? "r";
      out.push({ id: "b_hy", type: "image", path: `images/back_you_${yours}.png`, x: 0, y: 2, align: "top_left", display: "back" });
      out.push({ id: "b_hb", type: "image", path: `images/back_bar_${bar}.png`, x: 96, y: 2, align: "top_left", display: "back" });
      out.push(text("b_vs", "VS", "bold", C.quiet, 68, 8, { ...on, align: "top_mid" }));
      if (mode === "match") {
        out.push(text("b_res", matchWon ? "YOU WIN" : "BAR WINS", "bold", C.bright, 68, 32, { ...on, align: "top_mid" }));
        left(1, "THE MATCH", C.bright);
        left(2, `MATCHES WON ${save.mw}  LOST ${save.ml}`, C.plain);
        left(3, "START = NEW MATCH", C.quiet);
      } else if (outcome) {
        out.push(text("b_res", outcome === "win" ? "YOU WIN" : outcome === "lose" ? "BAR WINS" : "DRAW", "bold", C.bright, 68, 32, { ...on, align: "top_mid" }));
        left(1, outcome === "draw" ? `BOTH THREW ${NAME[yours]}` : WHY[outcome === "win" ? yours : bar], C.bright);
        if (matchOn()) {
          left(2, `MATCH ${score}`, C.plain);
          right(2, `FIRST TO ${settings.target}`, C.plain);
        } else left(2, `SCORE ${score}`, C.plain);
        left(3, `STREAK ${save.streak}`, C.plain);
        right(3, `BEST ${save.best}`, C.plain);
      }
      return out;
    }

    out.push({ id: "b_leg", type: "image", path: "images/back_legend.png", x: 0, y: 0, align: "top_left", display: "back" });
    if (mode === "count" || mode === "open") {
      left(0, "BAR", C.bright);
      right(0, "SEALED", C.bright);
      left(1, "YOU", C.bright);
      right(1, mode === "open" && !you ? "THROW NOW" : you ? NAME[you] : "?", C.bright);
      if (mode === "count") left(3, "CHANGE IT UNTIL SHOOT", C.quiet);
      return out;
    }
    if (mode === "slow") {
      left(0, "TOO SLOW", C.bright);
      left(1, "NO ROUND PLAYED", C.plain);
      left(3, "START = AGAIN", C.quiet);
      return out;
    }
    // Title and ready.
    if (matchOn()) {
      left(0, `MATCH ${score}`, C.bright);
      right(0, `FIRST TO ${settings.target}`, C.plain);
    } else {
      left(0, `SCORE ${score}`, C.bright);
      right(0, "ENDLESS", C.plain);
    }
    left(1, `STREAK ${save.streak}`, C.plain);
    right(1, `BEST ${save.best}`, C.plain);
    left(2, `WON ${save.w}  LOST ${save.l}  DRAWN ${save.d}`, C.plain);
    const thrown = save.bt[0] + save.bt[1] + save.bt[2];
    const pct = (i: number) => (thrown ? Math.round((save.bt[i]! * 100) / thrown) : 0);
    left(3, thrown ? `BAR THREW R ${pct(0)} P ${pct(1)} S ${pct(2)} %` : "THE BAR NEVER SEES YOURS", C.quiet);
    return out;
  }

  function render(led?: string): Promise<void> {
    if (stopped || !ready) return Promise.resolve();
    return screen.show([...front(), ...back()], led);
  }

  // --------------------------------------------------------------------------------------------- states

  function toTitle(): void {
    clearRound();
    clearIdle();
    if (mode === "match") Object.assign(save, { you: 0, bar: 0 });
    mode = "title";
    anim("title", true);
    void render();
    store();
  }

  function toReady(): void {
    clearRound();
    clearIdle();
    mode = "ready";
    anim("idle", true);
    void render();
    idleTimer = setTimeout(() => {
      idleTimer = undefined;
      if (mode === "ready") toTitle();
    }, READY_TO_TITLE);
    saveTimer = setTimeout(() => {
      saveTimer = undefined;
      store();
    }, SAVE_WHEN_IDLE);
  }

  /** A new match: the score back to 0-0, a new favourite. The stats stay. */
  function newMatch(): void {
    Object.assign(save, { you: 0, bar: 0, fav: settings.opponent === "habit" ? pick() : "", favRounds: 0 });
    dirty = true;
  }

  async function startRound(): Promise<void> {
    if (mode === "match") newMatch();
    if (settings.opponent === "habit" && (!save.fav || (!matchOn() && save.favRounds >= 5))) {
      save.fav = pick();
      save.favRounds = 0;
    }
    // Fairness (section 4): the bar's hand first, before anything else of the round, and never again.
    bar = drawBarHand(settings.opponent, save);
    you = null;
    roundPressAt = Date.now();
    outcome = null;
    decided = false;
    clearRound();
    clearIdle();
    mode = "count";
    play("seal");
    const count = settings.fast ? COUNT.fast : COUNT.normal;
    anim(count.section, false);
    console.log(`${APP}: round, bar sealed`);
    await render();
    if (mode !== "count" || stopped) return;
    t0 = Date.now();
    lockAt = t0 + count.lock;
    count.beats.forEach((ms, i) => later(t0 + ms - SOUND_LEAD - Date.now(), () => play(`beat${i + 1}`)));
    later(lockAt - Date.now(), lock);
  }

  /** The lock, 240 ms before the shoot beat: throw what you hold, or wait for it (OPEN). */
  function lock(): void {
    if (mode !== "count") return;
    if (you) return void throwRound();
    mode = "open";
    const shootAt = t0 + (settings.fast ? COUNT.fast : COUNT.normal).shoot;
    later(shootAt + WAIT_AFTER_SHOOT - Date.now(), () => {
      if (mode !== "open") return;
      anim("wait", true);
      void render();
    });
    later(shootAt + GIVE_UP_AFTER_SHOOT - Date.now(), tooSlow);
  }

  function tooSlow(): void {
    if (mode !== "open") return;
    clearRound();
    mode = "slow";
    anim("slow", false);
    play("slow");
    void render();
    later(SLOW_END, toReady);
  }

  /** Your hand from a gesture: the last one wins until the lock; in OPEN the first one throws at once. */
  function gesture(hand: Hand): void {
    if (mode === "count") {
      if (hand === you) return;
      you = hand;
      play(`pick_${hand}`);
      // Show it on the back only well before the lock: nothing of the code's own may delay the throw's draw.
      if (t0 && Date.now() < lockAt - QUIET_BEFORE_LOCK) void render();
    } else if (mode === "open") {
      you = hand;
      play(`pick_${hand}`);
      void throwRound();
    }
  }

  async function throwRound(): Promise<void> {
    clearRound();
    const yours = you!;
    mode = "throw";
    save.yt[HANDS.indexOf(yours)]!++;
    save.bt[HANDS.indexOf(bar)]!++;
    save.prev = yours;
    save.favRounds++;
    dirty = true;
    anim(`throw_${yours}${bar}`, false);
    console.log(`${APP}: you ${yours}, bar ${bar}`);
    await render();
    if (mode !== "throw" || stopped) return;
    const t1 = Date.now();
    play("shoot");
    const result: Outcome = yours === bar ? "draw" : BEATS[yours] === bar ? "win" : "lose";
    const move = result === "draw" ? "bump" : MOVE[result === "win" ? yours : bar];
    later(t1 + THROW.contact[move] - SOUND_LEAD - Date.now(), () => play(move));
    later(t1 + THROW.result - Date.now(), () => showResult(result));
    later(t1 + THROW.end - Date.now(), () => (decided ? matchOver() : toReady()));
  }

  /** At the result word (1600 ms): the score, the pips, the LED and the back, in one draw. */
  function showResult(result: Outcome): void {
    outcome = result;
    if (result === "win") {
      save.you++;
      save.w++;
      save.streak++;
      save.best = Math.max(save.best, save.streak);
    } else if (result === "lose") {
      save.bar++;
      save.l++;
      save.streak = 0;
    } else save.d++;
    save.last = (save.last + (result === "win" ? "W" : result === "lose" ? "L" : "D")).slice(-8);
    decided = matchOn() && (save.you >= settings.target || save.bar >= settings.target);
    dirty = true;
    play(result);
    void render(result === "win" ? LED.win : result === "lose" ? LED.lose : LED.draw);
  }

  function matchOver(): void {
    clearRound();
    matchWon = save.you > save.bar;
    if (matchWon) save.mw++;
    else save.ml++;
    dirty = true;
    mode = "match";
    matchStartAt = Date.now();
    anim(matchWon ? "champ" : "beaten", false);
    play(matchWon ? "champ" : "beaten");
    console.log(`${APP}: match ${matchWon ? "won" : "lost"} ${save.you}-${save.bar}`);
    void render(matchWon ? LED.matchWon : LED.matchLost);
    store();
    later(MATCH_TO_TITLE, toTitle);
  }

  // --------------------------------------------------------------------------------------------- input

  function quit(): void {
    stopped = true;
    clearRound();
    clearIdle();
    store();
    setTimeout(unbind, 0);
  }

  const unbind = listen("input", (event) => {
    if (stopped || !ready) return;
    const now = Date.now();
    if (event.key === "back") {
      if (event.action === "short") quit();
      return;
    }
    if (event.key === "encoder") {
      if (mode !== "count" && mode !== "open") return;
      // A click of OK may turn the wheel a step: not paper.
      if (now - lastOkAt < WHEEL_AFTER_OK) return;
      if (mode === "count") return gesture("p");
      if (wheelTimer === undefined && !you) {
        wheelTimer = setTimeout(() => {
          wheelTimer = undefined;
          if (mode === "open" && !you) gesture("p");
        }, WHEEL_HOLD);
      }
      return;
    }
    if (event.key === "ok") {
      if (event.action === "long" && (mode === "title" || mode === "ready" || mode === "match")) {
        newMatch();
        console.log(`${APP}: new match`);
        return mode === "ready" ? toReady() : toTitle();
      }
      if (event.action !== "press") return;
      lastOkAt = now;
      if (wheelTimer !== undefined) {
        clearTimeout(wheelTimer);
        wheelTimer = undefined;
      }
      gesture("s");
      return;
    }
    if (event.key === "start" && event.action === "press") {
      if (mode === "title" || mode === "ready") void startRound();
      else if (mode === "count" || mode === "open") {
        if (now - roundPressAt >= START_GUARD) gesture("r");
      } else if (mode === "throw") {
        // After the result word, Start goes on at once; never in the round that decided the match.
        if (outcome && !decided) void startRound();
      } else if (mode === "match" && now - matchStartAt >= BANNER) void startRound();
    }
  });

  void loadValues()
    .catch((err: unknown) => {
      report(err);
      return null;
    })
    .then((values) => {
      if (stopped) return;
      settings = readSettings(values);
      save = loadSave(settings.target);
      if (settings.opponent === "habit" && !save.fav) save.fav = pick();
      ready = true;
      if (save.you + save.bar > 0) toReady();
      else toTitle();
    });
}

main();
