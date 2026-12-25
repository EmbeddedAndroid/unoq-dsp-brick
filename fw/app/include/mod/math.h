/* SPDX-License-Identifier: Apache-2.0 */
/* What the DSP firmware offers from math.h: float only, double is slow here. */
#ifndef MATH_H_
#define MATH_H_

#define M_PI 3.14159265358979323846
#define M_PI_F 3.14159265f

float sinf(float x);
float cosf(float x);
float tanf(float x);
float asinf(float x);
float acosf(float x);
float atanf(float x);
float atan2f(float y, float x);
float sqrtf(float x);
float hypotf(float x, float y);
float powf(float x, float y);
float expf(float x);
float logf(float x);
float log2f(float x);
float log10f(float x);
float floorf(float x);
float ceilf(float x);
float roundf(float x);
float fmodf(float x, float y);
static inline float fabsf(float x) { return __builtin_fabsf(x); }
static inline float fminf(float a, float b) { return __builtin_fminf(a, b); }
static inline float fmaxf(float a, float b) { return __builtin_fmaxf(a, b); }

#endif
