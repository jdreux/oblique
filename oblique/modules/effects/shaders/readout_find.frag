#version 330 core
/*
readout_find.frag
A single pixel that remembers which cell was found: column, row, its level, and 1 once there is one.
*/
out vec4 fragColor;

uniform sampler2D u_cells;
uniform sampler2D u_previous;
uniform int u_new;      // a hit in this frame: forget the last cell
uniform int u_looking;
uniform int u_change;   // only cells that got brighter count

void main() {
    vec4 best = texelFetch(u_previous, ivec2(0), 0);
    if (u_new == 1) best = vec4(0.0);
    if (u_looking == 1) {
        ivec2 size = textureSize(u_cells, 0);
        for (int y = 0; y < size.y; y++)
            for (int x = 0; x < size.x; x++) {
                vec2 level = texelFetch(u_cells, ivec2(x, y), 0).rg;
                if (level.r > best.z && (u_change == 0 || level.r > max(level.g, 0.0) + 0.01))
                    best = vec4(x, y, level.r, 1.0);
            }
    }
    fragColor = best;
}
