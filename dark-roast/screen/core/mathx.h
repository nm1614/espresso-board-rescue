/* SPDX-License-Identifier: GPL-3.0-or-later */
/* mathx.h - the few float functions the renderer needs, without libm
 * (the WebAssembly build has no C library). Accurate to about 0.001. */
#ifndef MATHX_H
#define MATHX_H

#define M_PIf 3.14159265f
#define M_2PIf 6.28318531f

static inline float m_abs(float x) { return x < 0 ? -x : x; }
static inline int m_floor(float x) { int i = (int)x; return (x < (float)i) ? i - 1 : i; }
static inline float m_sqrt(float x) { return __builtin_sqrtf(x); }
static inline float m_clamp(float x, float a, float b) { return x < a ? a : x > b ? b : x; }

static inline float m_sin(float x)
{
    float k = x * (1.0f / M_2PIf);
    x -= M_2PIf * (float)m_floor(k + 0.5f);                 /* -pi .. pi */
    float y = 1.27323954f * x - 0.405284735f * x * m_abs(x);
    return 0.225f * (y * m_abs(y) - y) + y;
}

static inline float m_cos(float x) { return m_sin(x + 1.57079633f); }

static inline float m_atan2(float y, float x)
{
    float ax = m_abs(x), ay = m_abs(y), mx = ax > ay ? ax : ay, mn = ax > ay ? ay : ax;
    if (mx == 0)
        return 0;
    float a = mn / mx, s = a * a;
    float r = ((-0.0464964749f * s + 0.15931422f) * s - 0.327622764f) * s * a + a;
    if (ay > ax) r = 1.57079637f - r;
    if (x < 0) r = M_PIf - r;
    return y < 0 ? -r : r;
}

static inline float ease_out(float p)
{
    if (p <= 0) return 0;
    if (p >= 1) return 1;
    float q = 1 - p;
    return 1 - q * q * q;
}

#endif
