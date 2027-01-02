#version 330
/*
Transform shader for Oblique
Author: AI/Oblique
Description: Applies affine transformations (scale, rotate, translate) to UV coordinates
Inputs:
  uniform mat3 u_transform_matrix; // 3x3 affine transformation matrix
  uniform vec2 u_resolution; // Viewport resolution
  uniform sampler2D u_texture; // Input texture 
*/

#ifdef GL_ES
precision mediump float;
#endif

uniform mat3 u_transform_matrix;
uniform vec2 u_resolution;
uniform sampler2D u_texture;
uniform int u_outside; // 0 black, 1 mirror, 2 smear

out vec4 fragColor;
in vec2 v_uv;


void main() {
    
    vec3 homogeneous_uv = vec3(v_uv, 1.0);
    
    // Apply transformation matrix
    vec3 transformed = u_transform_matrix * homogeneous_uv;

    // Return 2D coordinates
    vec2 uv = transformed.xy;
    if (u_outside == 1) uv = 1.0 - abs(1.0 - mod(uv, 2.0));
    fragColor = texture(u_texture, uv);
    if (u_outside == 0) {
        // Black beyond the edge, which is as wide as one pixel of the frame
        vec2 inside = clamp((0.5 - abs(uv - 0.5)) / max(fwidth(uv), 1e-6) + 0.5, 0.0, 1.0);
        fragColor.rgb *= inside.x * inside.y;  // alpha stays: an opaque picture has opaque black around it
    }
}