// A picture read as numbers, 0 for black and 1 for white, and the lattice of cells that several modules share.
// Cells are counted from the upper left corner of the frame, so that blocks with the same cell line up.

// Brightness. A grey is returned as it is, so that a number written by one module is read back exactly.
float level_of(vec3 c) { return c.r == c.g && c.g == c.b ? c.r : dot(c, vec3(0.2126, 0.7152, 0.0722)); }

// Which cell the unit at is in, column and row, and where in it, from its lower left corner
ivec2 cell_at(ivec2 at, ivec2 cell, ivec2 frame, out ivec2 inside) {
    int y = frame.y - 1 - at.y;
    inside = ivec2(at.x % cell.x, cell.y - 1 - y % cell.y);
    return ivec2(at.x / cell.x, y / cell.y);
}

// Mean brightness of a picture in a cell, without its rim. A cell cut by the frame is read where it can be seen.
float cell_level(sampler2D picture, ivec2 which, ivec2 cell, ivec2 frame) {
    vec2 low = vec2(which * cell), size = min(vec2(cell), vec2(frame) - low);
    if (size.x <= 0.0 || size.y <= 0.0) return 0.0;
    float sum = 0.0, first = 0.0;
    bool same = true;
    for (int j = 0; j < 4; j++)
        for (int i = 0; i < 4; i++) {
            vec2 p = low + size * (0.2 + 0.2 * vec2(i, j));
            float v = level_of(textureLod(picture, vec2(p.x, float(frame.y) - p.y) / vec2(frame), 0.0).rgb);
            if (i + j == 0) first = v;
            same = same && v == first;
            sum += v;
        }
    return same ? first : sum / 16.0;
}

// A 3 by 5 figure. at is the dot inside it, from its lower left corner.
float digit(int value, ivec2 at) {
    const int FIGURES[10] = int[10](31599, 9879, 31183, 31207, 23524, 29671, 29679, 30994, 31727, 31719);
    if (at.x < 0 || at.x > 2 || at.y < 0 || at.y > 4) return 0.0;
    return float((FIGURES[value] >> (at.y * 3 + at.x)) & 1);
}

// 0 to 99 in dots of a given size, 7 by 5 of them, from the lower left corner
float number(int value, ivec2 at, int size) {
    if (at.x < 0 || at.y < 0) return 0.0;
    ivec2 dot_ = at / size;
    return dot_.x < 4 ? digit(value / 10, dot_) : digit(value % 10, dot_ - ivec2(4, 0));
}
