// For a pattern with detail as fine as a pixel. On a frame less than 900 pixels high, each pixel
// is the average of the pixels it covers on a 900-high frame, so the picture keeps its look when
// it is small. From 900 pixels up the pattern is drawn directly.
//
// Declare `vec4 reference_colour(vec2 uv)` before the #include.

vec4 reference_average(vec2 frag_px, vec2 resolution) {
    if (resolution.y >= 900.0) {
        return reference_colour(frag_px / resolution);
    }
    float scale = 900.0 / resolution.y;
    vec2 size = resolution * scale;
    vec2 lo = (frag_px - 0.5) * scale;
    vec2 hi = lo + scale;
    vec4 sum = vec4(0.0);
    for (float y = floor(lo.y + 1e-3); y < hi.y - 1e-3; y += 1.0) {
        float wy = min(hi.y, y + 1.0) - max(lo.y, y);
        for (float x = floor(lo.x + 1e-3); x < hi.x - 1e-3; x += 1.0) {
            float wx = min(hi.x, x + 1.0) - max(lo.x, x);
            sum += reference_colour((vec2(x, y) + 0.5) / size) * wx * wy;
        }
    }
    return sum / (scale * scale);
}
