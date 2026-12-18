"""The 28 go_emotion labels (shared table with the emotion host package)."""

MOODS: dict[str, dict[str, float]] = {
    "admiration":      {"hue": 45,  "energy": 0.45, "valence": 0.7},
    "amusement":       {"hue": 35,  "energy": 0.75, "valence": 0.8},
    "anger":           {"hue": 0,   "energy": 0.95, "valence": -0.8},
    "annoyance":       {"hue": 20,  "energy": 0.60, "valence": -0.5},
    "approval":        {"hue": 130, "energy": 0.50, "valence": 0.6},
    "caring":          {"hue": 320, "energy": 0.35, "valence": 0.7},
    "confusion":       {"hue": 260, "energy": 0.40, "valence": -0.2},
    "curiosity":       {"hue": 195, "energy": 0.55, "valence": 0.3},
    "desire":          {"hue": 350, "energy": 0.70, "valence": 0.4},
    "disappointment":  {"hue": 220, "energy": 0.30, "valence": -0.6},
    "disapproval":     {"hue": 275, "energy": 0.45, "valence": -0.5},
    "disgust":         {"hue": 95,  "energy": 0.50, "valence": -0.7},
    "embarrassment":   {"hue": 15,  "energy": 0.50, "valence": -0.3},
    "excitement":      {"hue": 60,  "energy": 0.90, "valence": 0.8},
    "fear":            {"hue": 285, "energy": 0.80, "valence": -0.8},
    "gratitude":       {"hue": 40,  "energy": 0.50, "valence": 0.8},
    "grief":           {"hue": 210, "energy": 0.20, "valence": -0.9},
    "joy":             {"hue": 55,  "energy": 0.85, "valence": 0.9},
    "love":            {"hue": 330, "energy": 0.45, "valence": 0.9},
    "nervousness":     {"hue": 170, "energy": 0.70, "valence": -0.5},
    "optimism":        {"hue": 105, "energy": 0.60, "valence": 0.7},
    "pride":           {"hue": 25,  "energy": 0.65, "valence": 0.7},
    "realization":     {"hue": 200, "energy": 0.60, "valence": 0.5},
    "relief":          {"hue": 150, "energy": 0.40, "valence": 0.6},
    "remorse":         {"hue": 250, "energy": 0.30, "valence": -0.6},
    "sadness":         {"hue": 215, "energy": 0.20, "valence": -0.7},
    "surprise":        {"hue": 180, "energy": 0.75, "valence": 0.2},
    "neutral":         {"hue": 200, "energy": 0.40, "valence": 0.0},
}

NEUTRAL = MOODS["neutral"]


def mood_of(label: str) -> dict[str, float]:
    return MOODS.get(str(label or "").strip().lower(), NEUTRAL)
