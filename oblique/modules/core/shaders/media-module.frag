#version 330
// Description: Renders an image texture with aspect ratio handling
// Author: AI/Oblique
// Inputs: 
//   - uniform sampler2D u_tex
//   - uniform ivec2 u_resolution
//   - uniform int u_aspect_mode
//   - uniform vec4 u_transform (scale_x, scale_y, offset_x, offset_y)

uniform sampler2D u_tex;
uniform ivec2 u_resolution;
uniform int u_aspect_mode;
uniform vec4 u_transform;

#include "../../../shaders/colour.glsl"

in vec2 v_uv;
out vec4 fragColor;

void main() {
    // Transform UVs according to aspect mode
    vec2 uv = v_uv;
    uv = uv * u_transform.xy + u_transform.zw;

    // PRESERVE and FILL show the whole image; what it does not cover is transparent
    if (u_aspect_mode == 1 || u_aspect_mode == 3) {
        if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) {
            fragColor = vec4(0.0);
            return;
        }
    }

    vec4 image = texture(u_tex, clamp(uv, 0.0, 1.0));
    fragColor = vec4(srgb_to_linear(image.rgb), image.a);  // image files are sRGB
}
