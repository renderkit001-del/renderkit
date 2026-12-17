import assert from "node:assert/strict";
import { test } from "node:test";

// The lexicon preview scorer lives in index.ts next to the mood table; import
// the module (no side effects at import time) and pin its behaviour.
import { lexiconScores, MOODS } from "../src/emotion.ts";

test("the worker emotion preview scores clearly emotional lines", () => {
  const scared = lexiconScores("Something moved in the dark. I am terrified and shaking.");
  assert.equal(scared.dominant, "fear");
  assert.ok((scared.scores.fear ?? 0) >= 0.5, JSON.stringify(scared.scores));
  assert.ok((scared.scores.neutral ?? 1) < 0.5);

  const proud = lexiconScores("I finally did it. I earned this victory.");
  assert.ok(["pride", "joy", "realization"].includes(proud.dominant), proud.dominant);
});

test("scores are keyed by the 28 labels, never by lexicon cue words", () => {
  const out = lexiconScores("I am terrified and shaking");
  const keys = Object.keys(out.scores).sort();
  assert.equal(keys.length, 28, JSON.stringify(keys));
  assert.ok(keys.includes("fear") && keys.includes("neutral"));
  assert.ok(!keys.includes("terrified") && !keys.includes("adore"), JSON.stringify(keys));
});

test("the worker emotion preview keeps expository lines neutral", () => {
  const flat = lexiconScores("HTML for the layout, CSS for the look, JavaScript for the motion.");
  assert.equal(flat.dominant, "neutral");
  assert.ok((flat.scores.neutral ?? 0) > 0.5);
});

test("the mood mapping matches the 28 labels", () => {
  assert.equal(Object.keys(MOODS).length, 28);
  for (const [label, m] of Object.entries(MOODS)) {
    const mood = m as any;
    assert.ok(typeof mood.hue === "number" && mood.hue >= 0 && mood.hue <= 360, label);
    assert.ok(mood.energy >= 0 && mood.energy <= 1, label);
    assert.ok(mood.valence >= -1 && mood.valence <= 1, label);
    assert.ok(mood.bgm && typeof mood.bgm.tempo === "number" && typeof mood.bgm.key === "string", label);
    assert.ok(Array.isArray(mood.bgm.instruments) && mood.bgm.instruments.length > 0, label);
  }
  // tempo actually differentiates moods: excitement is fast, grief is slow
  assert.ok(MOODS.excitement.bgm.tempo > 140);
  assert.ok(MOODS.grief.bgm.tempo < 70);
});
