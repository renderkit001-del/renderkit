/**
 * Worker-side 28-emotion preview: the mood table + a lexicon scorer.
 *
 * The go_emotions model itself cannot run on Workers (ONNX); it runs during
 * every render on the Actions runner and in the local MCP server. This
 * module gives agents an INSTANT design-time preview with the same 28
 * labels and the same mood mapping (hue/energy/valence + BGM hints), so
 * they can probe script lines while writing. The render always re-scores
 * with the real model.
 */

/** The engine's 28-emotion mood table (mirrors emotion/labels.py MOODS). */
export const MOODS: Record<string, { hue: number; energy: number; valence: number; bgm: { tempo: number; key: string; instruments: string[]; drums: string } }> = {
  admiration: { hue: 210, energy: 0.5, valence: 0.7, bgm: { tempo: 92, key: "C", instruments: ["Acoustic Grand", "String Ensemble 2"], drums: "none" } },
  amusement: { hue: 45, energy: 0.75, valence: 0.8, bgm: { tempo: 132, key: "F", instruments: ["Electric Piano 2", "Pizzicato Strings"], drums: "Standard" } },
  anger: { hue: 0, energy: 0.85, valence: -0.7, bgm: { tempo: 150, key: "Dm", instruments: ["Distortion Guitar", "Electric Bass(finger)"], drums: "Power" } },
  annoyance: { hue: 20, energy: 0.5, valence: -0.5, bgm: { tempo: 120, key: "Gm", instruments: ["Overdriven Guitar"], drums: "Room" } },
  approval: { hue: 170, energy: 0.45, valence: 0.65, bgm: { tempo: 104, key: "G", instruments: ["Acoustic Grand", "Pad 2 (warm)"], drums: "none" } },
  caring: { hue: 330, energy: 0.35, valence: 0.75, bgm: { tempo: 76, key: "F", instruments: ["Acoustic Grand", "Pad 4 (choir)"], drums: "none" } },
  confusion: { hue: 275, energy: 0.35, valence: -0.2, bgm: { tempo: 84, key: "B", instruments: ["Vibraphone", "Pad 1 (new age)"], drums: "none" } },
  curiosity: { hue: 195, energy: 0.55, valence: 0.4, bgm: { tempo: 108, key: "Dm", instruments: ["Electric Piano 1", "Marimba"], drums: "none" } },
  desire: { hue: 350, energy: 0.65, valence: 0.4, bgm: { tempo: 100, key: "Am", instruments: ["Acoustic Guitar(nylon)", "String Ensemble 1"], drums: "none" } },
  disappointment: { hue: 225, energy: 0.2, valence: -0.6, bgm: { tempo: 66, key: "Cm", instruments: ["Acoustic Grand"], drums: "none" } },
  disapproval: { hue: 240, energy: 0.35, valence: -0.5, bgm: { tempo: 78, key: "Gm", instruments: ["Contrabass", "Acoustic Grand"], drums: "none" } },
  disgust: { hue: 90, energy: 0.45, valence: -0.7, bgm: { tempo: 72, key: "Dm", instruments: ["Bassoon", "Contrabass"], drums: "none" } },
  embarrassment: { hue: 320, energy: 0.5, valence: -0.5, bgm: { tempo: 80, key: "Em", instruments: ["Music Box"], drums: "none" } },
  excitement: { hue: 25, energy: 0.95, valence: 0.75, bgm: { tempo: 148, key: "A", instruments: ["SynthStrings 1", "Lead 2 (sawtooth)", "Electric Bass(pick)"], drums: "Power" } },
  fear: { hue: 265, energy: 0.8, valence: -0.8, bgm: { tempo: 116, key: "Cm", instruments: ["String Ensemble 2", "Timpani"], drums: "TR-808" } },
  gratitude: { hue: 200, energy: 0.45, valence: 0.9, bgm: { tempo: 88, key: "C", instruments: ["Acoustic Grand", "Flute"], drums: "none" } },
  grief: { hue: 220, energy: 0.1, valence: -1.0, bgm: { tempo: 56, key: "Dm", instruments: ["Acoustic Grand", "String Ensemble 2"], drums: "none" } },
  joy: { hue: 48, energy: 0.8, valence: 1.0, bgm: { tempo: 124, key: "C", instruments: ["Acoustic Grand", "Trumpet", "Pizzicato Strings"], drums: "Standard" } },
  love: { hue: 350, energy: 0.5, valence: 0.95, bgm: { tempo: 72, key: "F", instruments: ["Acoustic Grand", "Pad 2 (warm)", "French Horn"], drums: "none" } },
  nervousness: { hue: 60, energy: 0.7, valence: -0.4, bgm: { tempo: 128, key: "Em", instruments: ["Electric Piano 1", "Pad 1 (new age)"], drums: "TR-808" } },
  optimism: { hue: 150, energy: 0.55, valence: 0.7, bgm: { tempo: 116, key: "G", instruments: ["Acoustic Grand", "String Ensemble 1"], drums: "Standard" } },
  pride: { hue: 15, energy: 0.6, valence: 0.7, bgm: { tempo: 104, key: "D", instruments: ["Brass Section", "Timpani", "Acoustic Grand"], drums: "none" } },
  realization: { hue: 180, energy: 0.5, valence: 0.3, bgm: { tempo: 96, key: "C", instruments: ["Vibraphone", "Acoustic Grand"], drums: "none" } },
  relief: { hue: 185, energy: 0.3, valence: 0.6, bgm: { tempo: 72, key: "C", instruments: ["Pad 1 (new age)", "Flute"], drums: "none" } },
  remorse: { hue: 260, energy: 0.2, valence: -0.7, bgm: { tempo: 62, key: "Am", instruments: ["Acoustic Grand"], drums: "none" } },
  sadness: { hue: 215, energy: 0.15, valence: -0.9, bgm: { tempo: 64, key: "Cm", instruments: ["Acoustic Grand", "Cello"], drums: "none" } },
  surprise: { hue: 300, energy: 0.7, valence: 0.1, bgm: { tempo: 120, key: "G", instruments: ["Orchestra Hit", "Acoustic Grand"], drums: "Standard" } },
  neutral: { hue: 200, energy: 0.4, valence: 0.0, bgm: { tempo: 96, key: "C", instruments: ["Pad 1 (new age)", "Electric Piano 1"], drums: "none" } },
};

/** Compact lexicon for the worker-side 28-emotion preview (label -> cue words). */
export const EMOTION_LEXICON: Record<string, string[]> = {
  love: ["love", "adore", "cherish", "heart", "dear", "beloved", "hug", "kiss", "family", "home"],
  gratitude: ["thank", "thanks", "grateful", "appreciate", "appreciated", "blessed"],
  admiration: ["admire", "amazing", "brilliant", "genius", "masterpiece", "legend", "hero", "stunning", "inspiring", "inspired"],
  approval: ["agree", "right", "correct", "exactly", "true", "well done", "perfect", "approve"],
  caring: ["care", "protect", "gentle", "safe", "warm", "comfort", "nurse", "help", "support", "kind"],
  joy: ["happy", "happiness", "joy", "delight", "wonderful", "celebrate", "smile", "laughing", "delighted", "yay"],
  amusement: ["funny", "hilarious", "joke", "laugh", "silly", "ridiculous", "clown"],
  excitement: ["excited", "thrilling", "incredible", "unbelievable", "amazing", "can't wait", "pumped", "insane", "epic", "wild", "electric"],
  pride: ["proud", "achieved", "accomplished", "earned", "finally did it", "medal", "trophy", "victory", "champion", "mastered", "won"],
  optimism: ["hope", "hopeful", "future", "bright", "better", "believe", "dream", "rise", "grow", "promise", "tomorrow"],
  relief: ["relief", "finally", "phew", "safe now", "survived", "made it", "breathe"],
  curiosity: ["curious", "wonder", "question", "mystery", "discover", "explore", "secret", "what if"],
  desire: ["want", "crave", "wish", "desire", "need it", "must have", "long for", "yearn"],
  realization: ["realize", "realized", "understand", "understood", "now i see", "it clicks", "aha", "truth is", "dawned"],
  surprise: ["suddenly", "unexpected", "shock", "wait what", "no way", "surprise", "out of nowhere", "instantly"],
  confusion: ["confused", "confusing", "lost", "don't understand", "don't know", "puzzled", "nonsense", "makes no sense"],
  fear: ["afraid", "scared", "terrified", "fear", "horror", "nightmare", "creepy", "panic", "shaking", "danger", "monster"],
  nervousness: ["nervous", "anxious", "anxiety", "worried", "stressed", "pressure", "deadline", "sweat", "heartbeat", "trembling", "uneasy"],
  disappointment: ["disappointed", "let down", "failed", "failure", "not enough", "hoped for"],
  sadness: ["sad", "sadness", "cry", "crying", "tears", "lonely", "alone", "empty", "gone", "miss", "sorrow", "broken"],
  grief: ["grief", "mourn", "death", "died", "funeral", "lost him", "lost her", "goodbye", "never see again", "buried"],
  remorse: ["sorry", "regret", "guilt", "guilty", "my fault", "apologize", "shouldn't have"],
  embarrassment: ["embarrassed", "cringe", "awkward", "humiliated", "blush", "shame", "so embarrassing"],
  disapproval: ["wrong", "bad", "shouldn't", "disapprove", "not okay", "unacceptable", "told you no"],
  annoyance: ["annoying", "annoyed", "irritating", "ugh", "frustrating", "frustrated", "seriously", "stop it", "enough"],
  anger: ["angry", "rage", "furious", "hate", "mad", "outraged", "yell", "scream", "unforgivable", "betrayed", "enraged"],
  disgust: ["disgusting", "gross", "revolting", "nasty", "vile", "sickening", "eww"],
};

/**
 * Score one line against the 28-emotion surface with the lexicon. One
 * matched cue ~0.55, three+ ~1.0; neutral falls as feelings rise. This is a
 * preview, not the model: renders re-score every sentence with go_emotions.
 */
export function lexiconScores(text: string): { scores: Record<string, number>; dominant: string; mood: typeof MOODS[string] } {
  const t = ` ${text.toLowerCase().replace(/[^a-z'\s]/g, " ")} `;
  const scores: Record<string, number> = {};
  for (const labels of Object.values(EMOTION_LEXICON)) for (const l of labels) scores[l] = 0;
  scores.neutral = 0;
  for (const [label, words] of Object.entries(EMOTION_LEXICON)) {
    for (const word of words) {
      const needle = word.includes(" ") ? word : ` ${word}`;
      const stem = word.length > 4 && !word.includes(" ") ? ` ${word.slice(0, -1)}` : null;
      if (t.includes(needle) || (stem && t.includes(stem))) {
        scores[label] = (scores[label] || 0) + (word.includes(" ") ? 1.6 : 1);
      }
    }
  }
  for (const [label, raw] of Object.entries(scores)) {
    if (label === "neutral") continue;
    scores[label] = Math.min(1, raw * 0.55);
  }
  const maxNonNeutral = Math.max(0, ...Object.entries(scores).filter(([k]) => k !== "neutral").map(([, v]) => v));
  scores.neutral = Math.max(0.06, 0.94 - maxNonNeutral);
  const ranked = Object.entries(scores)
    .filter(([k]) => k !== "neutral" && scores[k] > 0)
    .sort((a, b) => b[1] - a[1]);
  const dominant = ranked.length && ranked[0][1] >= 0.5 ? ranked[0][0] : "neutral";
  return { scores, dominant, mood: MOODS[dominant] };
}
