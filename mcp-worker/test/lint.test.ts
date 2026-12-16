import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { KOKORO_VOICES, lintHeuristics, lintProject, lintSchema, voicesFromSchema } from "../src/lint.ts";

const bundle = JSON.parse(readFileSync(new URL("../../docs/schema/project.schema.json", import.meta.url), "utf8"));
const schema = bundle.project;

function base(patch: Record<string, unknown> = {}) {
  return { id: "demo", title: "Demo", scenes: [{ id: "one", narration: "hello" }], ...patch };
}

test("accepts a minimal valid project", () => {
  const result = lintProject(schema, base());
  assert.deepEqual(result.errors, []);
  assert.equal(result.validated, true);
});

test("rejects crf above the engine limit", () => {
  const errors = lintSchema(schema, base({ render: { crf: 31 } }));
  assert.ok(errors.some((e) => e.includes("greater than 30")), JSON.stringify(errors));
});

test("rejects an unknown voice", () => {
  const errors = lintSchema(schema, base({ voice: { voice: "xx_nope" } }));
  assert.ok(errors.some((e) => e.includes("project.voice.voice")), JSON.stringify(errors));
});

test("accepts a real kokoro voice", () => {
  assert.deepEqual(lintSchema(schema, base({ voice: { voice: "bf_emma" } })), []);
});

test("rejects more than 40 sfx events", () => {
  const sfx = Array.from({ length: 41 }, (_, i) => ({ name: `hit-${i}`, prompt: "impact" }));
  const errors = lintSchema(schema, base({ sfx }));
  assert.ok(errors.some((e) => e.includes("too many items")), JSON.stringify(errors));
});

test("rejects unknown properties", () => {
  const errors = lintSchema(schema, base({ nope: true }));
  assert.ok(errors.some((e) => e.includes("project.nope")), JSON.stringify(errors));
});

test("reports every bad field in one pass", () => {
  const sfx = Array.from({ length: 41 }, (_, i) => ({ name: `hit-${i}`, prompt: "impact" }));
  const errors = lintSchema(schema, base({ render: { crf: 31 }, voice: { speed: 2 }, sfx }));
  assert.ok(errors.some((e) => e.includes("greater than 30")), JSON.stringify(errors));
  assert.ok(errors.some((e) => e.includes("greater than 1.6")), JSON.stringify(errors));
  assert.ok(errors.some((e) => e.includes("too many items")), JSON.stringify(errors));
});

test("flags odd dimensions and unsupported fps", () => {
  const { errors } = lintProject(schema, base({ width: 1601, height: 901, fps: 50 }));
  assert.ok(errors.some((e) => e.includes("width: must be even")), JSON.stringify(errors));
  assert.ok(errors.some((e) => e.includes("height: must be even")), JSON.stringify(errors));
  assert.ok(errors.some((e) => e.includes("fps")), JSON.stringify(errors));
});

test("flags duplicate scene ids and silent scenes", () => {
  const project = base({
    scenes: [
      { id: "one", narration: "hello" },
      { id: "one", narration: "again" },
      { id: "two" },
    ],
  });
  const { errors } = lintProject(schema, project);
  assert.ok(errors.some((e) => e.includes("duplicate id 'one'")), JSON.stringify(errors));
  assert.ok(errors.some((e) => e.includes("needs narration, audio or duration")), JSON.stringify(errors));
});

test("flags duplicate sfx names", () => {
  const sfx = [
    { name: "boom", prompt: "impact" },
    { name: "boom", prompt: "impact" },
  ];
  const { errors } = lintProject(schema, base({ sfx }));
  assert.ok(errors.some((e) => e.includes("duplicate name 'boom'")), JSON.stringify(errors));
});

test("still lints when the schema cannot be fetched", () => {
  const { errors, validated } = lintProject(null, base({ fps: 50 }));
  assert.equal(validated, false);
  assert.ok(errors.some((e) => e.includes("fps")), JSON.stringify(errors));
});

test("bundled voice list matches the schema allowlist", () => {
  const fromSchema = voicesFromSchema(schema);
  assert.ok(fromSchema.length > 0, "schema exposes no voice pattern");
  assert.deepEqual([...KOKORO_VOICES].sort(), [...fromSchema].sort());
});

test("every bundled voice is accepted, invented ones are not", () => {
  for (const voice of KOKORO_VOICES) {
    assert.deepEqual(lintSchema(schema, base({ voice: { voice } })), [], voice);
  }
  for (const bogus of ["am_george", "am_cho", "af_nope"]) {
    assert.ok(lintSchema(schema, base({ voice: { voice: bogus } })).length > 0, bogus);
  }
});

test("unknown rk members are suggested away", () => {
  const project = {
    id: "rk-api",
    title: "rk api",
    scenes: [{ id: "a", duration: 2, js: "rk.onFrame((t) => { el.style.opacity = rk.t; });" }],
  };
  const { errors, suggestions } = lintHeuristics(project as any);
  assert.equal(errors.length, 0, "a bad rk member must not block a render");
  assert.ok(
    suggestions.some((s) => s.includes("rk.onFrame does not exist")),
    "expected a suggestion naming rk.onFrame",
  );
  assert.ok(!suggestions.some((s) => s.includes("rk.t does not exist")), "rk.t is real");
});

test("a scene that only uses rk.t raises no rk suggestion", () => {
  const project = { id: "ok", title: "ok", scenes: [{ id: "a", duration: 2, js: "el.style.opacity = rk.t / 2;" }] };
  const { suggestions } = lintHeuristics(project as any);
  assert.ok(!suggestions.some((s) => s.includes("does not exist")));
});

test("a render id renames the spec so the gallery slot matches the release", async () => {
  const { withRenderId } = await import("../src/ids.ts");
  const project = { id: "thirty-seconds", scenes: [] };
  assert.equal(withRenderId(project, "thirty-seconds-v2").id, "thirty-seconds-v2");
  assert.equal(project.id, "thirty-seconds", "the caller's object must not change");
  assert.equal(withRenderId(project, "THIRTY-SECONDS"), project, "an equal id is left alone");
  assert.equal(withRenderId(project, undefined), project);
});
