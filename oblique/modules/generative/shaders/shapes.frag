#version 330 core
/*
shapes.frag
Copies of one shape from signed distances, as linear white light. Lengths are in frame heights.
*/
out vec4 fragColor;

uniform vec2 u_resolution;
uniform int u_shape;        // 0 ring, 1 line, 2 grid, 3 dot, 4 polygon
uniform int u_count;
uniform float u_radius;
uniform float u_spread;
uniform float u_half_width;
uniform float u_rotation;   // degrees, counter-clockwise
uniform float u_glow;
uniform float u_intensity;
uniform int u_sides;
uniform vec2 u_center;
uniform float u_fill;

const float PI = 3.14159265;

float px;

// Share of the pixel that a stroke covers, by distance to its middle. Exact for strokes thinner than a pixel.
float stroke(float d) {
    return clamp((min(d + 0.5 * px, u_half_width) - max(d - 0.5 * px, -u_half_width)) / px, 0.0, 1.0);
}

// Coverage plus the halo, which falls to exactly zero at its reach. d is measured from the edge.
float lit(float coverage, float d) {
    float reach = 0.1 * u_glow;
    float fall = clamp(1.0 - max(d, 0.0) / max(reach, 1e-6), 0.0, 1.0);
    float halo = 0.1 * smoothstep(0.0, 0.15, u_glow) * fall * fall * fall;
    return coverage + (1.0 - coverage) * halo;
}

float line_light(float d) {
    return lit(stroke(d), d - u_half_width);
}

vec2 turn(vec2 p, float degrees) {
    float a = radians(degrees);
    return mat2(cos(a), -sin(a), sin(a), cos(a)) * p;  // turns the figure counter-clockwise
}

// Distance to the outline of a regular polygon with a corner at the top
float polygon(vec2 p, float radius) {
    float half_angle = PI / float(u_sides);
    float a = mod(atan(p.x, p.y), 2.0 * half_angle) - half_angle;  // 0 at the middle of a side
    vec2 q = length(p) * vec2(cos(a), abs(sin(a)));
    return length(q - vec2(radius * cos(half_angle), min(q.y, radius * sin(half_angle))));
}

// How far p lies inside the polygon, from its nearest side
float inside_polygon(vec2 p, float radius) {
    float half_angle = PI / float(u_sides);
    float a = mod(atan(p.x, p.y), 2.0 * half_angle) - half_angle;
    return radius * cos(half_angle) - length(p) * cos(a);
}

void main() {
    px = 1.0 / u_resolution.y;
    vec2 p = (gl_FragCoord.xy - 0.5 * u_resolution) * px - u_center;
    float spread = max(u_spread, 1e-5);
    float middle = 0.5 * float(u_count - 1);
    float light = 0.0;

    if (u_count < 1) {
    } else if (u_shape == 0 || u_shape == 4) {
        for (int i = 0; i < u_count; i++) {
            float radius = u_radius - float(i) * u_spread;
            if (radius <= 0.0) break;
            float d = u_shape == 0 ? abs(length(p) - radius)
                                   : polygon(turn(p, u_rotation * float(i + 1)), radius);
            light = max(light, line_light(d));
            if (u_fill > 0.0 && i == 0) {  // all the others lie inside the first
                float inside = u_shape == 0 ? radius - length(p) : inside_polygon(turn(p, u_rotation), radius);
                light = max(light, u_fill * clamp(inside / px + 0.5, 0.0, 1.0));
            }
        }
    } else {
        vec2 q = turn(p, u_rotation);
        if (u_shape == 1) {
            float i = clamp(floor(q.y / spread + middle + 0.5), 0.0, float(u_count - 1));
            light = line_light(length(vec2(max(abs(q.x) - u_radius, 0.0), q.y - (i - middle) * spread)));
        } else if (u_shape == 2) {
            float cells = float(u_count);
            float edge = 0.5 * cells * spread;
            vec2 i = clamp(floor((q + edge) / spread + 0.5), 0.0, cells);
            vec2 across = q + edge - i * spread;
            vec2 beyond = max(abs(q) - edge, 0.0);
            light = max(line_light(length(vec2(across.x, beyond.y))), line_light(length(vec2(beyond.x, across.y))));
        } else {
            vec2 i = clamp(floor(q / spread + middle + 0.5), 0.0, float(u_count - 1));
            float d = length(q - (i - middle) * spread);
            float radius = 4.0 * u_half_width;
            float coverage = clamp((radius - d) / px + 0.5, 0.0, 1.0) * min(2.0 * radius / px, 1.0);
            light = lit(coverage, d - radius);
        }
    }
    fragColor = vec4(vec3(light * u_intensity), clamp(light * u_intensity, 0.0, 1.0));
}
