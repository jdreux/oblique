// Drawing by the pixel. A length is a whole number of units, and a unit is a whole number of pixels, so every
// upright edge lies exactly between two pixels at any size of the frame.

// Pixels to a unit: 1 up to 1080 lines, 2 at 4K.
float unit_px(vec2 resolution) {
    return max(1.0, floor(resolution.y / 1080.0 + 0.5));
}

// A 3 by 5 figure. at is the dot inside it, from its lower left corner.
float digit(int value, ivec2 at) {
    const int FIGURES[10] = int[10](31599, 9879, 31183, 31207, 23524, 29671, 29679, 30994, 31727, 31719);
    if (at.x < 0 || at.x > 2 || at.y < 0 || at.y > 4) return 0.0;
    return float((FIGURES[value] >> (at.y * 3 + at.x)) & 1);
}
